# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import threading

import pytest

from origami import inputplumber
from origami.magnifier import STICK_AS_MOUSE, Magnifier
from origami.proc import CommandError
from origami.stock_keyboard import OWN_NAME, StockKeyboard, with_steam_x, without_steam_x

from fakes import (
    EMPTIED_MAPPING,
    SILENT_PROFILE,
    STEAM_X_MAPPING,
    STOCK_PROFILE,
    STOCK_PROFILE_PATH,
    FakeInputPlumber,
    FakeRoot,
)

OPENGAMEPADUI_PATH = "/home/deck/.local/share/opengamepadui/data/gamepad/profiles/global.json"
# OpenGamepadUI's profile on the console, shortened.
OPENGAMEPADUI = """version: 1
kind: DeviceProfile
name: OpenGamepadUI Default
mapping:
- name: Keyboard
  source_event:
    gamepad:
      button: Keyboard
  target_events:
  - dbus: ui_osk
- name: QuickAccess2
  source_event:
    gamepad:
      button: QuickAccess2
  target_events:
  - gamepad:
      button: Guide
  - gamepad:
      button: East
"""


@pytest.fixture
def plumber(ally_x: FakeRoot, monkeypatch: pytest.MonkeyPatch) -> FakeInputPlumber:
    """InputPlumber with its own profile on the built-in controller, as on SteamOS."""
    ally_x.ally_controller()
    fake = FakeInputPlumber({STOCK_PROFILE_PATH: STOCK_PROFILE, OPENGAMEPADUI_PATH: OPENGAMEPADUI})
    monkeypatch.setattr(inputplumber, "run_blocking", fake.run_blocking)
    return fake


def silent_keyboard(root: FakeRoot) -> StockKeyboard:
    keyboard = StockKeyboard(root.path)
    keyboard.want(silent=True)
    return keyboard


def test_the_stock_profile_loses_steam_x_and_gets_it_back() -> None:
    assert without_steam_x(STOCK_PROFILE) == SILENT_PROFILE
    assert with_steam_x(SILENT_PROFILE) == STOCK_PROFILE


def test_the_last_mapping_of_a_profile_is_found_too() -> None:
    profile = f"version: 1\nmapping:\n{STEAM_X_MAPPING}"

    assert without_steam_x(profile) == f"version: 1\nmapping:\n{EMPTIED_MAPPING}"


@pytest.mark.parametrize(
    "profile",
    [
        OPENGAMEPADUI,
        # Another chord that starts as Steam + X does.
        STOCK_PROFILE.replace(
            "button: North\n", "button: North\n  - gamepad:\n      button: East\n"
        ),
        STOCK_PROFILE.replace(STEAM_X_MAPPING, STEAM_X_MAPPING.replace("North", "East")),
        SILENT_PROFILE,
    ],
)
def test_a_button_without_steam_x_is_left_alone(profile: str) -> None:
    assert without_steam_x(profile) is None


@pytest.mark.parametrize(
    "profile",
    [
        STOCK_PROFILE,
        OPENGAMEPADUI,
        # Emptied by someone else: the name tells ORIGAMI's own.
        SILENT_PROFILE.replace(OWN_NAME, "Keyboard"),
    ],
)
def test_steam_x_comes_back_only_where_origami_emptied_the_mapping(profile: str) -> None:
    assert with_steam_x(profile) is None


def test_the_keyboard_is_taken_off_once_and_given_back_from_the_stock_file(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    keyboard = silent_keyboard(ally_x)

    keyboard.settle()
    keyboard.settle()
    assert plumber.loaded == [SILENT_PROFILE]

    keyboard.want(silent=False)
    keyboard.settle()
    assert plumber.loaded == [SILENT_PROFILE, STOCK_PROFILE_PATH]
    assert (plumber.path, plumber.text) == (STOCK_PROFILE_PATH, STOCK_PROFILE)


def test_nothing_is_asked_of_inputplumber_until_the_keyboard_is_wanted_silent(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    keyboard = StockKeyboard(ally_x.path)

    keyboard.settle()
    keyboard.close()

    assert plumber.calls == 0


def test_opengamepaduis_profile_stays_as_it_is(ally_x: FakeRoot, plumber: FakeInputPlumber) -> None:
    plumber.path, plumber.text = OPENGAMEPADUI_PATH, OPENGAMEPADUI
    keyboard = silent_keyboard(ally_x)

    keyboard.settle()
    calls = plumber.calls
    keyboard.close()

    assert plumber.loaded == []
    # Nothing was emptied, so nothing is looked for as the plugin unloads.
    assert plumber.calls == calls


def test_the_profile_inputplumber_loads_as_it_restarts_is_emptied_again(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    keyboard = silent_keyboard(ally_x)
    keyboard.settle()

    plumber.restart()
    keyboard.settle()

    assert plumber.loaded == [SILENT_PROFILE, SILENT_PROFILE]


def test_a_mapping_a_run_left_emptied_is_given_back_when_the_action_goes(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    plumber.path, plumber.text = "", SILENT_PROFILE
    keyboard = silent_keyboard(ally_x)

    keyboard.settle()
    assert plumber.loaded == []

    keyboard.want(silent=False)
    keyboard.settle()
    # This run never saw the file the profile came from.
    assert plumber.loaded == [STOCK_PROFILE]


def test_closing_gives_the_keyboard_back_for_good(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    keyboard = silent_keyboard(ally_x)
    keyboard.settle()

    keyboard.close()
    # A settling that was already on its way to a thread when the plugin unloaded.
    keyboard.settle()

    assert plumber.loaded == [SILENT_PROFILE, STOCK_PROFILE_PATH]


def test_failures_of_inputplumber_are_the_callers(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    plumber.down = True

    with pytest.raises(CommandError, match="not activatable"):
        silent_keyboard(ally_x).settle()


def test_a_profile_comes_back_from_its_file_with_the_name_its_mapping_had(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    named = STOCK_PROFILE.replace("- name: Keyboard\n", "- name: Show the keyboard\n")
    plumber.files[STOCK_PROFILE_PATH] = plumber.text = named
    keyboard = silent_keyboard(ally_x)
    keyboard.settle()
    assert plumber.text == SILENT_PROFILE

    keyboard.want(silent=False)
    keyboard.settle()

    assert (plumber.path, plumber.text) == (STOCK_PROFILE_PATH, named)


def test_a_load_that_failed_is_made_from_the_file_again(
    ally_x: FakeRoot, plumber: FakeInputPlumber, monkeypatch: pytest.MonkeyPatch
) -> None:
    keyboard = silent_keyboard(ally_x)
    keyboard.settle()
    keyboard.want(silent=False)
    failed: list[str] = []

    def run_blocking(*args: str, timeout: float) -> str:
        if "LoadProfilePath" in args and not failed:
            failed.append(args[-1])
            raise CommandError("busctl exited with 1: Failed to load the profile")
        return plumber.run_blocking(*args, timeout=timeout)

    monkeypatch.setattr(inputplumber, "run_blocking", run_blocking)

    with pytest.raises(CommandError):
        keyboard.settle()
    keyboard.settle()

    assert failed == [STOCK_PROFILE_PATH]
    assert (plumber.path, plumber.text) == (STOCK_PROFILE_PATH, STOCK_PROFILE)


def test_settling_waits_for_whoever_holds_the_profile(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    profile = threading.Lock()
    keyboard = StockKeyboard(ally_x.path, profile)
    keyboard.want(silent=True)
    settling = threading.Thread(target=keyboard.settle)

    with profile:
        settling.start()
        settling.join(0.05)
        assert plumber.calls == 0
    settling.join(5)

    assert plumber.loaded == [SILENT_PROFILE]


@pytest.mark.usefixtures("display")
def test_the_magnifier_waits_for_whoever_holds_the_profile(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    profile = threading.Lock()
    magnifier = Magnifier(ally_x.path, profile)
    switching = threading.Thread(target=magnifier.toggle)

    with profile:
        switching.start()
        switching.join(0.05)
        assert plumber.calls == 0
    switching.join(5)

    assert plumber.loaded == [STOCK_PROFILE + STICK_AS_MOUSE]


@pytest.mark.usefixtures("display")
def test_the_magnifier_keeps_the_keyboard_off_and_both_give_the_stock_profile_back(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    keyboard = silent_keyboard(ally_x)
    magnifier = Magnifier(ally_x.path)
    keyboard.settle()

    magnifier.toggle()
    keyboard.settle()
    assert plumber.text == SILENT_PROFILE + STICK_AS_MOUSE

    # As the plugin unloads: the magnifier first, with the profile it found.
    magnifier.close()
    keyboard.close()
    assert (plumber.path, plumber.text) == (STOCK_PROFILE_PATH, STOCK_PROFILE)


@pytest.mark.usefixtures("display")
def test_a_mapping_the_magnifier_loads_emptied_again_is_mended_by_the_next_settling(
    ally_x: FakeRoot, plumber: FakeInputPlumber
) -> None:
    keyboard = silent_keyboard(ally_x)
    magnifier = Magnifier(ally_x.path)
    keyboard.settle()
    magnifier.toggle()

    # The button loses its action while the magnifier is on: the stick stays the mouse.
    keyboard.want(silent=False)
    keyboard.settle()
    assert plumber.text == STOCK_PROFILE + STICK_AS_MOUSE

    # The magnifier loads the profile it found, the emptied one; the next settling mends it.
    magnifier.toggle()
    assert plumber.text == SILENT_PROFILE
    keyboard.settle()
    assert plumber.text == STOCK_PROFILE
