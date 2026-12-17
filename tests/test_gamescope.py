# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import ast

import pytest

from origami import gamescope
from origami.gamescope import (
    CENTER_POINTER,
    POINTER_DISPLAY,
    center_pointer_blocking,
    pointer_display_blocking,
)
from origami.proc import CommandError

from fakes import FakeDisplay, FakeRoot


def stored(characters: bytes) -> int:
    """A display's name as the first of gamescope's numbers holds it."""
    return int.from_bytes(characters, "little")


@pytest.mark.usefixtures("display")
@pytest.mark.parametrize(
    ("printed", "name"),
    [
        # What xprop printed on the console while a game had the pointer (2026-12-17).
        ("GAMESCOPE_MOUSE_FOCUS_DISPLAY(CARDINAL) = 12602, 0, 74\n", ":1"),
        (f"GAMESCOPE_MOUSE_FOCUS_DISPLAY(CARDINAL) = {stored(b':0')}, 0, 74\n", ":0"),
        (f"GAMESCOPE_MOUSE_FOCUS_DISPLAY(CARDINAL) = {stored(b':10')}\n", ":10"),
        # The byte after the name's end is whatever lay in gamescope's memory.
        (f"GAMESCOPE_MOUSE_FOCUS_DISPLAY(CARDINAL) = {stored(b':1\0\x7f')}, 5\n", ":1"),
        ("GAMESCOPE_MOUSE_FOCUS_DISPLAY:  not found.\n", None),
        ("GAMESCOPE_MOUSE_FOCUS_DISPLAY(CARDINAL) = 0\n", None),
        (f"GAMESCOPE_MOUSE_FOCUS_DISPLAY(CARDINAL) = {stored(b'home')}\n", None),
    ],
)
def test_the_pointers_display_is_read_from_the_numbers_gamescope_stores_its_name_in(
    fake_root: FakeRoot, monkeypatch: pytest.MonkeyPatch, printed: str, name: str | None
) -> None:
    asked: list[tuple[str, ...]] = []

    def xprop(*args: str, timeout: float, user: tuple[int, int] | None = None) -> str:
        assert timeout > 0
        assert user is not None
        asked.append(args)
        return printed

    monkeypatch.setattr(gamescope, "run_blocking", xprop)

    assert pointer_display_blocking(fake_root.path) == name
    assert asked == [("xprop", "-display", ":0", "-root", POINTER_DISPLAY)]


def test_no_pointers_display_without_gamescope(fake_root: FakeRoot) -> None:
    with pytest.raises(CommandError):
        pointer_display_blocking(fake_root.path)


def test_the_pointer_program_is_fed_to_the_systems_python_as_the_displays_owner(
    fake_root: FakeRoot, display: FakeDisplay
) -> None:
    center_pointer_blocking(fake_root.path, ":1")

    socket = (fake_root.path / "tmp/.X11-unix/X0").stat()
    assert display.calls == [(("python3", "-I", "-", ":1"), (socket.st_uid, socket.st_gid))]
    assert display.programs == [CENTER_POINTER.read_text(encoding="utf-8")]


def test_the_pointer_program_keeps_to_what_an_older_python_understands() -> None:
    # It runs under the system's Python, which need not be as new as Decky's.
    ast.parse(CENTER_POINTER.read_text(encoding="utf-8"), feature_version=(3, 11))
