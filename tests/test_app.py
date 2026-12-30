# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import json
import logging
import os
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from pathlib import Path

import pytest

from origami import app as app_module
from origami import gyro as gyro_module
from origami import inputplumber as inputplumber_module
from origami import power as power_module
from origami import userfiles, versions
from origami.app import Emit, Environment, Origami
from origami.blocks import buttons as buttons_block
from origami.blocks import cleanup as cleanup_block
from origami.blocks import display as display_block
from origami.blocks import fans as fans_block
from origami.blocks import gamepad as gamepad_block
from origami.blocks import power as power_block
from origami.blocks.buttons import BUTTON_ACTION, QAM_PRESSED
from origami.blocks.monitoring import PRESETS
from origami.blocks.sharpness import CONFIG as SHARPNESS_CONFIG
from origami.blocks.sharpness import MANIFEST as SHARPNESS_MANIFEST
from origami.blocks.sharpness import VKBASALT_DIR
from origami.buttons import Button, ButtonAction
from origami.cpu import CpuRange
from origami.decky_plugins import (
    BOOST_OWNERS,
    FAN_OWNERS,
    LIGHTING_OWNERS,
    POWER_OWNERS,
    SATURATION_OWNERS,
    SHARPNESS_COMPANION,
    SHARPNESS_LAUNCHERS,
    SHARPNESS_OWNERS,
    TRIGGER_OWNERS,
    VIBRATION_OWNERS,
)
from origami.fans import HOLD_SLOWEST, ROG_ALLY, XBOX_ALLY_X, Curve, hold_curve
from origami.gyro import GyroState
from origami.inputplumber import PASTE, Chord, NoKeyboardError
from origami.journal import Change
from origami.jsonio import JsonValue
from origami.lighting import CONTROLLER_LIGHTING, Lighting, LightMode
from origami.magnifier import Magnifier
from origami.monitoring import Block, Monitoring, own_preset
from origami.power import Power, PowerKeeper
from origami.proc import CommandError
from origami.rumble import SETTINGS_MAP
from origami.settings import Language, Settings, SettingsStore
from origami.sharpness import GameState
from origami.steam_buttons import CAPABILITY_MAP
from origami.tdp import Limits
from origami.triggers import TriggerLevel, TriggerRumble, Triggers, TriggerState
from origami.vibration import Vibration

from fakes import (
    SILENT_PROFILE,
    STOCK_PROFILE,
    STOCK_PROFILE_PATH,
    FakeHidBpf,
    FakeInputPlumber,
    FakeRoot,
    FakeSteam,
    FakeUser,
    capability_map,
    own_layer,
)


@pytest.fixture(autouse=True)
def no_busctl(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_run(*_args: str) -> str:
        return '{"type":"s","data":"0.83.1"}'

    def no_inputplumber(*_args: str, timeout: float) -> str:
        assert timeout > 0
        raise CommandError("busctl exited with 1: The name is not activatable")

    monkeypatch.setattr(versions, "run", fake_run)
    monkeypatch.setattr(inputplumber_module, "run_blocking", no_inputplumber)


async def no_events(_event: str, *_args: JsonValue) -> None:
    pass


def make_app(
    root: FakeRoot,
    tmp_path: Path,
    emit: Emit = no_events,
    bpf: FakeHidBpf | None = None,
    *,
    first_start: bool = False,
) -> Origami:
    settings = tmp_path / "settings" / "settings.json"
    if not first_start and not settings.exists():
        # The handles' strength not set, as after "restore everything": the controller keeps
        # its own, so a test sees only what it sets itself.
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text('{"vibration": null}\n', encoding="utf-8")
    environment = Environment(
        root=root.path,
        settings_dir=tmp_path / "settings",
        data_dir=tmp_path / "data",
        decky_home=tmp_path / "decky",
        plugin_dir=tmp_path / "plugin",
        user_home=root.path / "home" / "user",
        version="0.1.0",
        decky_version="v3.3.1",
    )
    return Origami(environment, emit=emit, attach_bpf=bpf or FakeHidBpf())


def install_plugin(tmp_path: Path, name: str) -> None:
    manifest = tmp_path / "decky" / "plugins" / name / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"name": name}), encoding="utf-8")


def disable_plugin(tmp_path: Path, name: str) -> None:
    """Switch a plugin off in Decky's settings, as its list of plugins does."""
    loader = tmp_path / "decky" / "settings" / "loader.json"
    loader.parent.mkdir(parents=True, exist_ok=True)
    disabled: list[str] = []
    if loader.exists():
        disabled = json.loads(loader.read_text(encoding="utf-8"))["disabled_plugins"]
    loader.write_text(json.dumps({"disabled_plugins": [*disabled, name]}), encoding="utf-8")


@pytest.fixture
def sent_lighting(monkeypatch: pytest.MonkeyPatch) -> list[Lighting]:
    """Lighting the app sends to the controller, in order."""
    sent: list[Lighting] = []

    def apply(_root: Path, lighting: Lighting) -> None:
        sent.append(lighting)

    monkeypatch.setattr(display_block, "apply_lighting", apply)
    return sent


@pytest.fixture
def sent_vibration(monkeypatch: pytest.MonkeyPatch) -> list[Vibration]:
    """Vibration strengths the app sent to the controller."""
    sent: list[Vibration] = []

    def apply(_root: Path, vibration: Vibration) -> None:
        sent.append(vibration)

    monkeypatch.setattr(gamepad_block, "apply_vibration", apply)
    return sent


def test_info_after_start(ally_x: FakeRoot, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        info = await app.info()

        assert info.version == "0.1.0"
        assert info.device.model == "ROG Xbox Ally X"
        assert info.versions.inputplumber == "0.83.1"
        assert set(info.buttons) == {
            Button.QUICK_ACCESS,
            Button.ARMOURY_CRATE,
            Button.ARMOURY_CRATE_HOLD,
        }
        assert await app.changes() == []

    asyncio.run(scenario())


def test_the_rog_ally_reads_none_of_its_buttons(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ally_x.write("sys/class/dmi/id/board_name", "RC71L")
    read: list[frozenset[Button]] = []

    async def presses(
        _root: Path, buttons: frozenset[Button], **_options: object
    ) -> AsyncGenerator[Button]:
        read.append(buttons)
        await asyncio.Event().wait()
        yield Button.QUICK_ACCESS

    monkeypatch.setattr(buttons_block, "button_presses", presses)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"qam_assist": True})

        assert (await app.info()).buttons == ()
        app.stop()

    asyncio.run(scenario())
    assert read == []


def test_calls_wait_for_start(ally_x: FakeRoot, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        pending = asyncio.create_task(app.settings())
        await asyncio.sleep(0)
        assert not pending.done()

        await app.start()

        assert await pending == Settings(vibration=None)

    asyncio.run(scenario())


def test_info_tells_inputplumbers_version_once_it_answers(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[bool] = []
    restarting = True

    async def fake_run(*_args: str) -> str:
        asked.append(restarting)
        if restarting:
            raise CommandError("busctl exited with 1: The name is not activatable")
        return '{"type":"s","data":"0.84.0"}'

    monkeypatch.setattr(versions, "run", fake_run)

    async def scenario() -> None:
        nonlocal restarting
        app = make_app(ally_x, tmp_path)
        # After an install through Decky the plugin starts while InputPlumber restarts.
        await app.start()
        assert (await app.info()).versions.inputplumber is None
        restarting = False
        assert (await app.info()).versions.inputplumber == "0.84.0"
        # Once told, it is not asked for again.
        told = len(asked)
        assert (await app.info()).versions.inputplumber == "0.84.0"
        assert len(asked) == told
        app.stop()

    asyncio.run(scenario())


def test_info_offers_the_overlay_menu_once_the_session_has_started_it(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        # At boot Decky starts the plugin seconds before the session and its menu.
        assert not (await app.info()).overlay_menu
        ally_x.write("usr/bin/xwininfo", "")
        ally_x.write("proc/4464/comm", "opengamepad-ui.")
        assert (await app.info()).overlay_menu
        app.stop()

    asyncio.run(scenario())


def test_failed_start_is_reported_to_callers(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_root: Path) -> None:
        raise PermissionError("dmi")

    monkeypatch.setattr(app_module, "read_device", broken)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        with pytest.raises(RuntimeError, match="failed to start"):
            await app.info()

    asyncio.run(scenario())


def test_settings_are_saved(ally_x: FakeRoot, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert await app.update_settings({"language": "en"}) == Settings(
            language=Language.EN, vibration=None
        )

        restarted = make_app(ally_x, tmp_path)
        await restarted.start()
        assert await restarted.settings() == Settings(language=Language.EN, vibration=None)

    asyncio.run(scenario())


def test_telemetry(ally_x: FakeRoot, tmp_path: Path) -> None:
    telemetry = asyncio.run(make_app(ally_x, tmp_path).telemetry())

    assert telemetry.power.tdp_limit_w == 17


def test_video_memory_is_not_offered_on_a_firmware_it_does_not_know(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert await app.video_memory() is None
        with pytest.raises(RuntimeError, match="cannot be set"):
            await app.set_video_memory(8)
        app.stop()

    asyncio.run(scenario())


def test_qam_assist_forwards_presses_while_it_is_on(ally_x: FakeRoot, tmp_path: Path) -> None:
    press = bytes.fromhex("5a9300000000")
    node = ally_x.hidraw(5, driver="asus_rog_ally", phys="usb-0000:66:00.0-4/input2")

    async def scenario() -> None:
        events: list[str] = []
        received = asyncio.Event()

        async def emit(event: str, *_args: JsonValue) -> None:
            events.append(event)
            received.set()

        writer = os.open(node, os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path, emit)
        await app.start()
        assert (await app.settings()).qam_assist is None

        await app.update_settings({"qam_assist": True})
        await asyncio.sleep(0.05)
        os.write(writer, press)
        async with asyncio.timeout(1):
            await received.wait()
        assert events == [QAM_PRESSED]

        await app.update_settings({"qam_assist": False})
        os.write(writer, press)
        await asyncio.sleep(0.05)
        assert events == [QAM_PRESSED]

        app.stop()
        os.close(writer)

    asyncio.run(scenario())


def test_qam_assist_starts_with_the_plugin_when_it_was_on(ally_x: FakeRoot, tmp_path: Path) -> None:
    press = bytes.fromhex("5a9300000000")
    node = ally_x.hidraw(5, driver="asus_rog_ally", phys="usb-0000:66:00.0-4/input2")

    async def scenario() -> None:
        events: list[str] = []
        received = asyncio.Event()

        async def emit(event: str, *_args: JsonValue) -> None:
            events.append(event)
            received.set()

        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"qam_assist": True})
        first.stop()

        writer = os.open(node, os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path, emit)
        await app.start()
        await asyncio.sleep(0.05)
        os.write(writer, press)
        async with asyncio.timeout(1):
            await received.wait()
        assert events == [QAM_PRESSED]
        app.stop()
        os.close(writer)

    asyncio.run(scenario())


RAINBOW = {"mode": "rainbow", "left": 0xFF0000, "right": 0xFF0000, "speed": "fast"}


def test_lighting_is_sent_kept_and_journaled(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert sent_lighting == []

        settings = await app.update_settings({"lighting": RAINBOW})

        assert sent_lighting == [Lighting.from_json(RAINBOW)]
        assert settings.lighting is not None and settings.lighting.mode is LightMode.RAINBOW
        assert await app.changes() == [Change("lighting", "rings", None)]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.parametrize("plugin", LIGHTING_OWNERS)
def test_lighting_is_left_alone_while_a_lighting_plugin_runs(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting], plugin: str
) -> None:
    install_plugin(tmp_path, plugin)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert (await app.conflicts()).lighting == plugin

        with pytest.raises(RuntimeError, match=plugin):
            await app.update_settings({"lighting": RAINBOW})

        assert sent_lighting == []
        assert (await app.settings()).lighting is None
        assert await app.changes() == []

    asyncio.run(scenario())


def test_a_lighting_plugin_switched_on_and_off_takes_the_rings_and_gives_them_back(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_lighting: list[Lighting],
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"lighting": RAINBOW})
        sent_lighting.clear()

        install_plugin(tmp_path, LIGHTING_OWNERS[0])
        with caplog.at_level(logging.WARNING):
            assert (await app.follow_owners()).lighting == LIGHTING_OWNERS[0]
        assert sent_lighting == []
        assert caplog.records == []

        disable_plugin(tmp_path, LIGHTING_OWNERS[0])
        assert (await app.follow_owners()).lighting is None
        assert [lighting.mode for lighting in sent_lighting] == [LightMode.RAINBOW]

        # Asked again with nothing changed, ORIGAMI sends nothing.
        await app.follow_owners()
        assert len(sent_lighting) == 1
        app.stop()

    asyncio.run(scenario())


def test_what_other_plugins_drive_is_not_restored_and_not_warned_about(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_lighting: list[Lighting],
    sent_vibration: list[Vibration],
    caplog: pytest.LogCaptureFixture,
) -> None:
    ally_x.ally_controller()

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"lighting": RAINBOW, "vibration": {"left": 80, "right": 80}})
        first.stop()
        sent_lighting.clear()
        sent_vibration.clear()
        install_plugin(tmp_path, LIGHTING_OWNERS[0])
        install_plugin(tmp_path, VIBRATION_OWNERS[0])

        app = make_app(ally_x, tmp_path)
        with caplog.at_level(logging.WARNING):
            await app.start()

        assert sent_lighting == []
        assert sent_vibration == []
        assert caplog.records == []
        app.stop()

    asyncio.run(scenario())


def test_saved_lighting_comes_back_at_start_and_after_sleep(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting], monkeypatch: pytest.MonkeyPatch
) -> None:
    woke = asyncio.Event()

    async def one_resume() -> AsyncGenerator[None]:
        yield
        woke.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(app_module, "resumes", one_resume)
    monkeypatch.setattr(app_module, "RESUME_SETTLE_SECONDS", 0)

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"lighting": RAINBOW})
        first.stop()
        sent_lighting.clear()

        app = make_app(ally_x, tmp_path)
        await app.start()
        async with asyncio.timeout(1):
            await woke.wait()

        assert sent_lighting == [Lighting.from_json(RAINBOW)] * 2
        app.stop()

    asyncio.run(scenario())


def test_previewed_lighting_is_shown_but_not_kept(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        preview = Lighting(mode=LightMode.STATIC, left=0x8CFFE2, right=0x8CFFE2)

        await app.preview_lighting(preview)

        assert sent_lighting == [preview]
        assert (await app.settings()).lighting is None

    asyncio.run(scenario())


RED = Lighting(mode=LightMode.STATIC, left=0xFF0000, right=0xFF0000)
RED_GAME = {"app_id": 1920490, "name": "The Outer Worlds", "lighting": RED.to_json()}


def test_a_running_game_gets_its_own_lighting_while_its_profile_is_active(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting]
) -> None:
    other = {"app_id": 7, "name": "Other", "lighting": {"enabled": False}}

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"lighting": RAINBOW, "game_lighting": [RED_GAME, other]})
        # The lighting of the games that do not run waits for them.
        assert sent_lighting == [Lighting.from_json(RAINBOW)]

        await app.set_game(1920490)
        assert sent_lighting[-1] == RED

        # Changed while its game runs, it goes to the rings at once, and the general one waits.
        blue = {**RED_GAME, "lighting": {**RED.to_json(), "left": 0x0000FF}}
        await app.update_settings({"lighting": {"mode": "spiral"}, "game_lighting": [blue, other]})
        assert sent_lighting[-1] == replace(RED, left=0x0000FF)

        # Back on the general lighting, the profile waits.
        await app.update_settings({"game_lighting": [{**blue, "active": False}, other]})
        assert sent_lighting[-1] == Lighting(mode=LightMode.SPIRAL)

        await app.update_settings({"game_lighting": [blue, other]})
        await app.set_game(None)
        assert sent_lighting[-1] == Lighting(mode=LightMode.SPIRAL)
        assert len(sent_lighting) == 6
        app.stop()

    asyncio.run(scenario())


def test_after_a_game_with_its_own_lighting_the_rings_go_back_to_the_controllers_own(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"game_lighting": [RED_GAME]})
        assert sent_lighting == []

        await app.set_game(1920490)
        assert sent_lighting == [RED]
        assert await app.changes() == [Change("lighting", "rings", None)]

        # The general lighting was never set: the rings get their own animation back.
        await app.set_game(None)
        assert sent_lighting == [RED, CONTROLLER_LIGHTING]
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


def test_a_games_own_lighting_is_left_alone_while_a_lighting_plugin_runs(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"game_lighting": [RED_GAME]})
        install_plugin(tmp_path, LIGHTING_OWNERS[0])

        await app.set_game(1920490)
        await app.set_game(None)

        assert sent_lighting == []
        app.stop()

    asyncio.run(scenario())


def test_the_running_games_own_lighting_comes_back_after_sleep(
    ally_x: FakeRoot, tmp_path: Path, sent_lighting: list[Lighting], monkeypatch: pytest.MonkeyPatch
) -> None:
    wake, woke = asyncio.Event(), asyncio.Event()

    async def one_resume() -> AsyncGenerator[None]:
        await wake.wait()
        yield
        woke.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(app_module, "resumes", one_resume)
    monkeypatch.setattr(app_module, "RESUME_SETTLE_SECONDS", 0)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"game_lighting": [RED_GAME]})
        await app.set_game(1920490)
        sent_lighting.clear()

        wake.set()
        async with asyncio.timeout(1):
            await woke.wait()

        assert sent_lighting == [RED]
        app.stop()

    asyncio.run(scenario())


def test_stop_cancels_background_work_without_waiting(ally_x: FakeRoot, tmp_path: Path) -> None:
    press = bytes.fromhex("5a9300000000")
    node = ally_x.hidraw(5, driver="asus_rog_ally", phys="usb-0000:66:00.0-4/input2")

    async def scenario() -> None:
        events: list[str] = []

        async def emit(event: str, *_args: JsonValue) -> None:
            events.append(event)

        writer = os.open(node, os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path, emit)
        await app.start()
        await app.update_settings({"qam_assist": True})
        await asyncio.sleep(0.05)

        # Decky unloads synchronously: the call returns at once, the work stops on the next turn.
        assert app.stop() is None
        await asyncio.sleep(0)
        os.write(writer, press)
        await asyncio.sleep(0.05)

        assert events == []
        os.close(writer)

    asyncio.run(scenario())


def test_a_saturation_plugin_owns_the_saturation(ally_x: FakeRoot, tmp_path: Path) -> None:
    install_plugin(tmp_path, SATURATION_OWNERS[0])

    conflicts = asyncio.run(make_app(ally_x, tmp_path).conflicts())

    assert (conflicts.lighting, conflicts.saturation) == (None, SATURATION_OWNERS[0])


@pytest.mark.parametrize("plugin", VIBRATION_OWNERS)
def test_vibration_plugins_own_the_vibration(ally_x: FakeRoot, tmp_path: Path, plugin: str) -> None:
    install_plugin(tmp_path, plugin)

    assert asyncio.run(make_app(ally_x, tmp_path).conflicts()).vibration == plugin


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[int] | int]:
    """gamescope's saturation as the app reads and writes it."""
    state: dict[str, list[int] | int] = {"now": 100, "written": []}

    async def read(_root: Path, **_options: object) -> int:
        now = state["now"]
        assert isinstance(now, int)
        return now

    def write_blocking(_root: Path, percent: int, **_options: object) -> None:
        written = state["written"]
        assert isinstance(written, list)
        written.append(percent)
        state["now"] = percent

    async def write(root: Path, percent: int, **_options: object) -> None:
        write_blocking(root, percent)

    monkeypatch.setattr(display_block, "read_saturation", read)
    monkeypatch.setattr(display_block, "write_saturation", write)
    monkeypatch.setattr(display_block, "write_saturation_blocking", write_blocking)
    return state


def test_on_steamos_the_scale_tops_at_what_the_system_shows(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ally_x.write(
        "usr/lib/os-release", 'NAME="SteamOS"\nID=steamos\nVERSION_ID=3.9.5\nBUILD_ID=20261023.100'
    )
    tops: list[int] = []

    async def read(_root: Path, *, top: int) -> int:
        tops.append(top)
        return 100

    async def write(_root: Path, _percent: int, *, top: int) -> None:
        tops.append(top)

    monkeypatch.setattr(display_block, "read_saturation", read)
    monkeypatch.setattr(display_block, "write_saturation", write)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"saturation": 100})

    asyncio.run(scenario())
    assert tops == [100, 100]  # the original read and the value written, both on SteamOS's scale


@pytest.mark.usefixtures("screen")
def test_a_settings_change_is_one_line_of_the_log(
    ally_x: FakeRoot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        with caplog.at_level(logging.INFO, logger="origami.app"):
            await app.update_settings({"saturation": 150})
            await app.update_settings({"saturation": 150})  # unchanged: nothing to tell

    asyncio.run(scenario())
    told = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Settings changed")]
    assert told == ["Settings changed: saturation 150"]


def test_saturation_is_written_kept_journaled_and_restored(
    ally_x: FakeRoot, tmp_path: Path, screen: dict[str, list[int] | int]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.restore_saturation()
        assert screen["written"] == []

        settings = await app.update_settings({"saturation": 150})

        assert settings.saturation == 150
        assert screen["written"] == [150]
        assert await app.changes() == [Change("display", "saturation", 100)]

        # gamescope restarts and Steam sets its own value; the frontend asks for ORIGAMI's again.
        screen["now"] = 100
        await app.restore_saturation()
        assert screen["written"] == [150, 150]

    asyncio.run(scenario())


def test_no_saturation_is_given_back_without_gamescope(
    ally_x: FakeRoot,
    tmp_path: Path,
    screen: dict[str, list[int] | int],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Steam in desktop mode loads ORIGAMI too; display :0 is the desktop's there."""

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"saturation": 150})
        written = screen["written"]
        assert isinstance(written, list)
        written.clear()
        ally_x.write("proc/4242/comm", "plasmashell")

        await app.restore_saturation()

        assert screen["written"] == []
        app.stop()

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())
    assert not any("Saturation" in record.message for record in caplog.records)


def test_saturation_is_sent_again_while_gamescope_refuses(
    ally_x: FakeRoot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Right after the session starts, xprop is refused at first; ORIGAMI keeps trying a while."""
    written: list[int] = []
    refusals = [0]
    sent = asyncio.Event()

    async def read(_root: Path, **_options: object) -> int:
        return 100

    async def write(_root: Path, percent: int, **_options: object) -> None:
        if refusals[0] > 0:
            refusals[0] -= 1
            raise CommandError("xprop exited with 1: Authorization required")
        written.append(percent)
        sent.set()

    monkeypatch.setattr(display_block, "read_saturation", read)
    monkeypatch.setattr(display_block, "write_saturation", write)
    monkeypatch.setattr(app_module, "SATURATION_RETRY_SECONDS", 0.01)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"saturation": 150})
        written.clear()
        sent.clear()
        refusals[0] = 2

        await app.restore_saturation()
        assert written == []
        async with asyncio.timeout(1):
            await sent.wait()

        assert written == [150]
        app.stop()

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())
    assert not any("Saturation" in record.message for record in caplog.records)


def test_saturation_tries_end_with_one_warning(
    ally_x: FakeRoot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    refusing = [False]
    tries: list[int] = []
    given_up = asyncio.Event()

    async def read(_root: Path, **_options: object) -> int:
        return 100

    async def write(_root: Path, _percent: int, **_options: object) -> None:
        if refusing[0]:
            tries.append(1)
            if len(tries) == 1 + app_module.SATURATION_TRIES:
                given_up.set()
            raise CommandError("xprop:  unable to open display ':0'")

    monkeypatch.setattr(display_block, "read_saturation", read)
    monkeypatch.setattr(display_block, "write_saturation", write)
    monkeypatch.setattr(app_module, "SATURATION_RETRY_SECONDS", 0.001)
    monkeypatch.setattr(app_module, "SATURATION_TRIES", 3)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"saturation": 150})
        refusing[0] = True

        await app.restore_saturation()
        async with asyncio.timeout(1):
            await given_up.wait()
        app.stop()

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())
    assert [r.message for r in caplog.records if "Saturation" in r.message] == [
        "Saturation not restored: xprop:  unable to open display ':0'"
    ]


def test_uninstalling_gives_the_saturation_back_without_waiting(
    ally_x: FakeRoot, tmp_path: Path, screen: dict[str, list[int] | int]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"saturation": 150})
        app.stop()

        assert app.uninstall() is None

        assert screen["written"] == [150, 100]
        assert await app.changes() == []
        # The setting stays for an update, which installs the plugin again.
        assert (await app.settings()).saturation == 150

    asyncio.run(scenario())


def test_saturation_is_not_set_while_gamescope_cannot_be_read(
    ally_x: FakeRoot,
    tmp_path: Path,
    screen: dict[str, list[int] | int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unreachable(_root: Path, **_options: object) -> int:
        raise CommandError("gamescope's display is not there")

    monkeypatch.setattr(display_block, "read_saturation", unreachable)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()

        with pytest.raises(CommandError):
            await app.update_settings({"saturation": 150})

        assert screen["written"] == []
        assert await app.changes() == []
        assert await app.saturation() is None
        app.stop()

    asyncio.run(scenario())


def test_a_saturation_nobody_had_set_is_given_back_as_srgb(
    ally_x: FakeRoot,
    tmp_path: Path,
    screen: dict[str, list[int] | int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unset(_root: Path, **_options: object) -> None:
        return None

    monkeypatch.setattr(display_block, "read_saturation", unset)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert await app.saturation() == 100

        await app.update_settings({"saturation": 150})
        assert await app.changes() == [Change("display", "saturation", None)]

        await app.restore_all()

        assert screen["written"] == [150, 100]
        app.stop()

    asyncio.run(scenario())


def test_saturation_comes_back_after_sleep(
    ally_x: FakeRoot,
    tmp_path: Path,
    screen: dict[str, list[int] | int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    woke = asyncio.Event()

    async def one_resume() -> AsyncGenerator[None]:
        yield
        woke.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(app_module, "resumes", one_resume)
    monkeypatch.setattr(app_module, "RESUME_SETTLE_SECONDS", 0)

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"saturation": 150})
        first.stop()
        screen["now"] = 100  # the property is back at sRGB right after a resume

        app = make_app(ally_x, tmp_path)
        await app.start()
        async with asyncio.timeout(1):
            await woke.wait()

        assert screen["written"] == [150, 150]
        app.stop()

    asyncio.run(scenario())


def test_saturation_is_left_alone_while_a_saturation_plugin_runs(
    ally_x: FakeRoot, tmp_path: Path, screen: dict[str, list[int] | int]
) -> None:
    install_plugin(tmp_path, SATURATION_OWNERS[0])

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()

        with pytest.raises(RuntimeError, match=SATURATION_OWNERS[0]):
            await app.update_settings({"saturation": 150})

        assert screen["written"] == []
        assert (await app.settings()).saturation is None

    asyncio.run(scenario())


def test_vibration_is_sent_kept_and_journaled_with_the_driver_strength(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert sent_vibration == []

        settings = await app.update_settings({"vibration": {"left": 25, "right": 75}})
        await app.update_settings({"vibration": {"left": 30, "right": 30}})

        assert sent_vibration == [Vibration(left=25, right=75), Vibration(left=30, right=30)]
        assert settings.vibration == Vibration(left=25, right=75)
        assert await app.changes() == [Change("gamepad", "vibration", [50, 50])]
        app.stop()

    asyncio.run(scenario())


def test_the_first_start_sets_the_handles_to_the_middle_level(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, first_start=True)
        await app.start()

        assert sent_vibration == [Vibration(left=50, right=50)]
        assert (await app.settings()).vibration == Vibration(left=50, right=50)
        assert await app.changes() == [Change("gamepad", "vibration", [50, 50])]
        app.stop()

    asyncio.run(scenario())


def test_the_first_start_leaves_the_vibration_to_a_vibration_plugin(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    install_plugin(tmp_path, VIBRATION_OWNERS[0])

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, first_start=True)
        await app.start()

        assert sent_vibration == []
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


def test_vibration_is_left_alone_while_a_vibration_plugin_runs(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    install_plugin(tmp_path, VIBRATION_OWNERS[0])

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()

        with pytest.raises(RuntimeError, match=VIBRATION_OWNERS[0]):
            await app.update_settings({"vibration": {"left": 30, "right": 30}})

        assert sent_vibration == []
        assert (await app.settings()).vibration is None
        assert await app.changes() == []

    asyncio.run(scenario())


def test_saved_vibration_comes_back_at_start_and_after_sleep(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_vibration: list[Vibration],
    sent_lighting: list[Lighting],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    woke = asyncio.Event()

    async def one_resume() -> AsyncGenerator[None]:
        yield
        woke.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(app_module, "resumes", one_resume)
    monkeypatch.setattr(app_module, "RESUME_SETTLE_SECONDS", 0)

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"vibration": {"left": 20, "right": 20}})
        first.stop()
        sent_vibration.clear()

        app = make_app(ally_x, tmp_path)
        await app.start()
        async with asyncio.timeout(1):
            await woke.wait()

        assert sent_vibration == [Vibration(left=20, right=20)] * 2
        assert sent_lighting == []
        app.stop()

    asyncio.run(scenario())


@pytest.fixture
def rumbles(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the app told the motors, with a pulse of a few milliseconds."""
    told: list[str] = []

    def pulse(_root: Path) -> None:
        told.append("pulse")

    def stop(_root: Path) -> None:
        told.append("stop")

    monkeypatch.setattr(gamepad_block, "start_pulse", pulse)
    monkeypatch.setattr(gamepad_block, "stop_rumble", stop)
    monkeypatch.setattr(gamepad_block, "PULSE_SECONDS", 0.02)
    return told


def test_trigger_rumble_attaches_the_program_and_keeps_the_setting(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        assert await app.trigger_state() is TriggerState.AVAILABLE
        assert bpf.programs == []

        settings = await app.update_settings(
            {"trigger_rumble": {"enabled": True, "triggers": "right"}}
        )

        assert settings.trigger_rumble == TriggerRumble(True, Triggers.RIGHT, TriggerLevel.MEDIUM)
        [program] = bpf.attached()
        assert program.path == tmp_path / "plugin/bin/rumble.bpf.o"
        assert program.maps[SETTINGS_MAP] == [bytes([0, 60, 0, 0])]

        await app.update_settings({"trigger_rumble": {"enabled": True, "taps": True}})
        assert program.maps[SETTINGS_MAP][-1] == bytes([0, 60, 0, 1])
        # Nothing stays in the system: the program goes with the plugin.
        assert await app.changes() == []

        app.stop()
        assert bpf.attached() == []

    asyncio.run(scenario())


def test_saved_trigger_rumble_comes_back_at_start(ally_x: FakeRoot, tmp_path: Path) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path, bpf=bpf)
        await first.start()
        await first.update_settings(
            {"trigger_rumble": {"enabled": True, "triggers": "both", "level": "strong"}}
        )
        first.stop()

        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()

        [program] = bpf.attached()
        assert program.maps[SETTINGS_MAP] == [bytes([100, 100, 0, 0])]
        app.stop()

    asyncio.run(scenario())


def test_a_trigger_plugin_owns_the_triggers(ally_x: FakeRoot, tmp_path: Path) -> None:
    ally_x.ally_controller()
    install_plugin(tmp_path, TRIGGER_OWNERS[0])
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        assert (await app.conflicts()).triggers == TRIGGER_OWNERS[0]

        with pytest.raises(RuntimeError, match=TRIGGER_OWNERS[0]):
            await app.update_settings({"trigger_rumble": {"enabled": True, "triggers": "right"}})

        assert bpf.programs == []
        assert (await app.settings()).trigger_rumble is None

    asyncio.run(scenario())


def test_grips_are_lifted_under_origamis_own_strength(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        assert bpf.programs == []  # before the user sets a strength, games rumble as before

        await app.update_settings({"vibration": {"left": 80, "right": 80}})
        await app.update_settings({"trigger_rumble": {"enabled": True, "triggers": "right"}})

        assert sent_vibration == [Vibration(left=80, right=80)]
        [program] = bpf.attached()
        assert program.maps[SETTINGS_MAP] == [bytes([0, 0, 70, 0]), bytes([0, 60, 70, 0])]
        app.stop()

    asyncio.run(scenario())


def test_switched_off_handles_get_zero_and_no_lift(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        await app.update_settings({"vibration": {"left": 80, "right": 80}})

        settings = await app.update_settings(
            {"vibration": {"enabled": False, "left": 80, "right": 80}}
        )

        assert settings.vibration == Vibration(enabled=False, left=80, right=80)
        assert bpf.attached() == []
        app.stop()

    asyncio.run(scenario())
    assert sent_vibration == [
        Vibration(left=80, right=80),
        Vibration(enabled=False, left=80, right=80),
    ]


def test_grips_are_left_alone_while_another_plugin_sets_the_strength(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path, bpf=bpf)
        await first.start()
        await first.update_settings({"vibration": {"left": 80, "right": 80}})
        first.stop()
        install_plugin(tmp_path, VIBRATION_OWNERS[0])

        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()

        assert bpf.attached() == []
        app.stop()

    asyncio.run(scenario())
    assert sent_vibration == [Vibration(left=80, right=80)]


def test_the_strength_is_kept_when_the_grips_cannot_be_lifted(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    # Without the controller's gamepad interface the program has nowhere to go.
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()

        settings = await app.update_settings({"vibration": {"left": 80, "right": 80}})

        assert settings.vibration == Vibration(left=80, right=80)

    asyncio.run(scenario())
    assert sent_vibration == [Vibration(left=80, right=80)]


LOUD_GAME = {
    "app_id": 1920490,
    "name": "The Outer Worlds",
    "vibration": {"left": 80, "right": 80},
    "trigger_rumble": {"enabled": True, "triggers": "both", "level": "strong"},
}
LOUD = Vibration(left=80, right=80)


def test_a_running_game_gets_its_own_vibration_while_its_profile_is_active(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        await app.update_settings(
            {"vibration": {"left": 30, "right": 30}, "game_vibration": [LOUD_GAME]}
        )
        # The vibration of a game that does not run waits for it.
        assert sent_vibration == [Vibration(left=30, right=30)]
        [program] = bpf.attached()
        assert program.maps[SETTINGS_MAP] == [bytes([0, 0, 70, 0])]

        await app.set_game(1920490)
        assert sent_vibration[-1] == LOUD
        assert program.maps[SETTINGS_MAP][-1] == bytes([100, 100, 70, 0])

        # Changed while its game runs, it reaches the controller at once, and the general waits.
        softer = {**LOUD_GAME, "vibration": {"left": 60, "right": 60}}
        await app.update_settings(
            {"vibration": {"left": 10, "right": 10}, "game_vibration": [softer]}
        )
        assert sent_vibration[-1] == Vibration(left=60, right=60)

        # Back on the general vibration, the profile waits.
        await app.update_settings({"game_vibration": [{**softer, "active": False}]})
        assert sent_vibration[-1] == Vibration(left=10, right=10)
        assert program.maps[SETTINGS_MAP][-1] == bytes([0, 0, 70, 0])

        await app.update_settings({"game_vibration": [softer]})
        assert program.maps[SETTINGS_MAP][-1] == bytes([100, 100, 70, 0])
        await app.set_game(None)
        assert sent_vibration[-1] == Vibration(left=10, right=10)
        assert program.maps[SETTINGS_MAP][-1] == bytes([0, 0, 70, 0])
        app.stop()

    asyncio.run(scenario())


def test_after_a_game_with_its_own_vibration_the_handles_go_back_to_the_controllers_own(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        await app.update_settings({"game_vibration": [LOUD_GAME]})
        assert sent_vibration == []
        assert bpf.programs == []

        await app.set_game(1920490)
        assert sent_vibration == [LOUD]
        assert await app.changes() == [Change("gamepad", "vibration", [50, 50])]
        assert bpf.attached()[0].maps[SETTINGS_MAP] == [bytes([100, 100, 70, 0])]

        # The general strength was never set: the handles get back what the driver held, and
        # games rumble them as before ORIGAMI.
        await app.set_game(None)
        assert sent_vibration == [LOUD, Vibration(left=50, right=50)]
        assert await app.changes() == []
        assert bpf.attached() == []
        app.stop()

    asyncio.run(scenario())


def test_a_games_own_strength_is_left_alone_while_a_vibration_plugin_runs(
    ally_x: FakeRoot, tmp_path: Path, sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    waiting = {**LOUD_GAME, "trigger_rumble": None, "active": False}

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"game_vibration": [waiting]})
        install_plugin(tmp_path, VIBRATION_OWNERS[0])
        await app.set_game(1920490)

        # Its switch goes on all the same: the profile may hold triggers the plugin leaves alone.
        settings = await app.update_settings({"game_vibration": [{**waiting, "active": True}]})
        await app.set_game(None)
        await app.set_game(1920490)

        assert settings.own_vibration(1920490) is not None
        assert sent_vibration == []
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


def test_the_running_games_own_vibration_comes_back_after_sleep(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_vibration: list[Vibration],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wake, woke = asyncio.Event(), asyncio.Event()

    async def one_resume() -> AsyncGenerator[None]:
        await wake.wait()
        yield
        woke.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(app_module, "resumes", one_resume)
    monkeypatch.setattr(app_module, "RESUME_SETTLE_SECONDS", 0)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"game_vibration": [{**LOUD_GAME, "trigger_rumble": None}]})
        await app.set_game(1920490)
        sent_vibration.clear()

        wake.set()
        async with asyncio.timeout(1):
            await woke.wait()

        assert sent_vibration == [LOUD]
        app.stop()

    asyncio.run(scenario())


def test_the_handle_test_of_a_game_that_does_not_run_lends_it_the_controller(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str], sent_vibration: list[Vibration]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()
    general = Vibration(enabled=False, left=30, right=30)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        await app.update_settings({"vibration": general.to_json(), "game_vibration": [LOUD_GAME]})
        sent_vibration.clear()
        assert bpf.attached() == []

        await app.test_vibration(1920490)

        # The game's strength with its lift for the pulse, then what the controller had.
        assert sent_vibration == [LOUD, general]
        [program] = bpf.programs
        assert program.maps[SETTINGS_MAP][0] == bytes([0, 0, 70, 0])
        assert bpf.attached() == []

        await app.test_vibration()  # the general one is on the controller already
        await app.set_game(1920490)
        sent_vibration.clear()
        await app.test_vibration(1920490)  # and so is the game's own while it runs
        assert sent_vibration == []
        app.stop()

    asyncio.run(scenario())
    assert rumbles == ["pulse", "stop"] * 3


def test_the_trigger_test_of_a_game_pulses_its_own_triggers(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ally_x.ally_controller()
    pulses: list[TriggerRumble] = []

    def pulse(_root: Path, trigger_rumble: TriggerRumble) -> None:
        pulses.append(trigger_rumble)

    monkeypatch.setattr(gamepad_block, "start_trigger_pulse", pulse)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"game_vibration": [LOUD_GAME]})

        await app.test_trigger_rumble()  # the general triggers were never chosen
        await app.test_trigger_rumble(1920490)

        app.stop()

    asyncio.run(scenario())
    assert pulses == [TriggerRumble(True, Triggers.BOTH, TriggerLevel.STRONG)]
    assert rumbles == ["stop"]


def test_paste_presses_ctrl_v_through_inputplumber(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pressed: list[tuple[Path, tuple[str, ...]]] = []

    def press_keys(root: Path, keys: tuple[str, ...]) -> None:
        pressed.append((root, keys))

    monkeypatch.setattr(app_module, "press_keys", press_keys)

    assert asyncio.run(make_app(ally_x, tmp_path).paste()) is True
    assert pressed == [(ally_x.path, PASTE)]


def test_paste_is_left_to_steam_where_inputplumber_has_no_keyboard(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def press_keys(_root: Path, _keys: tuple[str, ...]) -> None:
        raise NoKeyboardError("InputPlumber has no keyboard for the Ally controller")

    monkeypatch.setattr(app_module, "press_keys", press_keys)

    assert asyncio.run(make_app(ally_x, tmp_path).paste()) is False


def test_vibration_test_is_a_pulse_that_ends_with_a_stop(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        first = asyncio.create_task(app.test_vibration())
        await asyncio.sleep(0)
        await app.test_vibration()  # pressed again during the pulse
        await first

    asyncio.run(scenario())

    assert rumbles == ["pulse", "stop"]


def test_the_handle_test_keeps_the_triggers_still(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str]
) -> None:
    ally_x.ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        await app.update_settings({"trigger_rumble": {"enabled": True, "triggers": "right"}})

        await app.test_vibration()

        assert bpf.attached()[0].maps[SETTINGS_MAP] == [
            bytes([0, 60, 0, 0]),
            bytes(4),
            bytes([0, 60, 0, 0]),
        ]
        app.stop()

    asyncio.run(scenario())
    assert rumbles == ["pulse", "stop"]


def test_the_rog_allys_handle_test_rumbles_through_inputplumber(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ally_x.rog_ally_controller()
    told: list[tuple[str, ...]] = []

    def builtin_device(root: Path) -> str:
        assert root == ally_x.path
        return "/org/shadowblip/InputPlumber/CompositeDevice0"

    def start(device: str, strength: float) -> None:
        told.append(("rumble", device, f"{strength:g}"))

    def stop(device: str) -> None:
        told.append(("stop", device))

    monkeypatch.setattr(gamepad_block.inputplumber, "builtin_device", builtin_device)
    monkeypatch.setattr(gamepad_block.inputplumber, "start_rumble", start)
    monkeypatch.setattr(gamepad_block.inputplumber, "stop_rumble", stop)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.test_vibration()
        app.stop()

    asyncio.run(scenario())

    device = "/org/shadowblip/InputPlumber/CompositeDevice0"
    assert told == [("rumble", device, "1"), ("stop", device)]  # a game's full rumble there
    assert rumbles == []  # nothing went to the gamepad interface the ROG Ally has not


def test_the_rog_ally_has_no_rumble_program_and_no_warnings(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_vibration: list[Vibration],
    caplog: pytest.LogCaptureFixture,
) -> None:
    ally_x.rog_ally_controller()
    bpf = FakeHidBpf()

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path, bpf=bpf)
        await app.start()
        await app.update_settings({"vibration": {"left": 80, "right": 80}})
        app.stop()

    with caplog.at_level(logging.WARNING):
        asyncio.run(scenario())

    assert sent_vibration == [Vibration(left=80, right=80)]  # the strength still reaches its MCU
    assert bpf.programs == []
    assert [
        r.message for r in caplog.records if "lifted" in r.message or "Rumble" in r.message
    ] == []


def test_trigger_test_is_a_pulse_of_the_chosen_triggers(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ally_x.ally_controller()
    pulses: list[TriggerRumble] = []

    def pulse(_root: Path, trigger_rumble: TriggerRumble) -> None:
        pulses.append(trigger_rumble)

    monkeypatch.setattr(gamepad_block, "start_trigger_pulse", pulse)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.test_trigger_rumble()  # the triggers are off: nothing to feel
        await app.update_settings(
            {"trigger_rumble": {"enabled": True, "triggers": "both", "level": "soft"}}
        )

        await app.test_trigger_rumble()

        app.stop()

    asyncio.run(scenario())
    assert pulses == [TriggerRumble(True, Triggers.BOTH, TriggerLevel.SOFT)]
    assert rumbles == ["stop"]


def test_trigger_test_taps_when_the_triggers_tap(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ally_x.ally_controller()
    pulses: list[TriggerRumble] = []

    def pulse(_root: Path, trigger_rumble: TriggerRumble) -> None:
        pulses.append(trigger_rumble)
        rumbles.append("tap")

    monkeypatch.setattr(gamepad_block, "start_trigger_pulse", pulse)
    monkeypatch.setattr(gamepad_block, "TAP_SECONDS", 0.01)
    monkeypatch.setattr(gamepad_block, "TAP_GAP_SECONDS", 0.01)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"trigger_rumble": {"enabled": True, "taps": True}})

        await app.test_trigger_rumble()

        app.stop()

    asyncio.run(scenario())
    assert len(pulses) == 3
    assert rumbles == ["tap", "stop"] * 3


def test_a_cancelled_or_unloaded_vibration_test_still_stops_the_motors(
    ally_x: FakeRoot, tmp_path: Path, rumbles: list[str]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        cancelled = asyncio.create_task(app.test_vibration())
        await asyncio.sleep(0.005)
        cancelled.cancel()
        await asyncio.gather(cancelled, return_exceptions=True)
        assert rumbles == ["pulse", "stop"]

        unloaded = asyncio.create_task(app.test_vibration())
        await asyncio.sleep(0.005)
        app.stop()
        # Decky unloads synchronously: the stop is out before anything else runs.
        assert rumbles == ["pulse", "stop", "pulse", "stop"]
        await unloaded
        assert rumbles == ["pulse", "stop", "pulse", "stop"]

    asyncio.run(scenario())


def test_armoury_crate_presses_bring_their_actions(ally_x: FakeRoot, tmp_path: Path) -> None:
    short_press = bytes.fromhex("5aa600000000")
    hold = bytes.fromhex("0100007000000000")

    async def scenario() -> None:
        config = ally_x.ally_controller()
        events: asyncio.Queue[tuple[str, ...]] = asyncio.Queue()

        async def emit(event: str, *args: JsonValue) -> None:
            events.put_nowait((event, *(str(arg) for arg in args)))

        config_writer = os.open(config, os.O_RDWR | os.O_NONBLOCK)
        keyboard_writer = os.open(ally_x.path / "dev" / "hidraw2", os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path, emit)
        await app.start()
        settings = await app.update_settings({"armoury_crate": "origami"})
        assert settings.armoury_crate is ButtonAction.ORIGAMI
        await asyncio.sleep(0.05)

        os.write(config_writer, short_press)
        assert await asyncio.wait_for(events.get(), 1) == (BUTTON_ACTION, "origami")

        # Holding the button comes from the keyboard interface: the reader starts again with it.
        await app.update_settings({"armoury_crate_hold": "performance"})
        await asyncio.sleep(0.05)
        os.write(keyboard_writer, hold)
        assert await asyncio.wait_for(events.get(), 1) == (BUTTON_ACTION, "performance")

        # Another action for a button already read takes effect with the next press.
        await app.update_settings({"armoury_crate": "quick_access"})
        os.write(config_writer, short_press)
        assert await asyncio.wait_for(events.get(), 1) == (BUTTON_ACTION, "quick_access")

        app.stop()
        os.close(config_writer)
        os.close(keyboard_writer)

    asyncio.run(scenario())


def test_buttons_are_not_read_until_something_is_assigned(ally_x: FakeRoot, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        settings = await app.settings()

        assert (settings.armoury_crate, settings.armoury_crate_hold) == (None, None)
        assert not any(task.get_name() == "origami-buttons" for task in asyncio.all_tasks())

        await app.update_settings({"armoury_crate": "none"})
        assert not any(task.get_name() == "origami-buttons" for task in asyncio.all_tasks())

    asyncio.run(scenario())


def test_steam_buttons_are_pressed_and_other_actions_go_to_the_frontend(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    short_press = bytes.fromhex("5aa600000000")
    pressed: list[Chord] = []

    def press(_root: Path, chord: Chord) -> None:
        pressed.append(chord)

    monkeypatch.setattr(buttons_block, "press_chord", press)

    async def scenario() -> None:
        config = ally_x.ally_controller()
        events: asyncio.Queue[tuple[str, ...]] = asyncio.Queue()

        async def emit(event: str, *args: JsonValue) -> None:
            events.put_nowait((event, *(str(arg) for arg in args)))

        writer = os.open(config, os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path, emit)
        await app.start()
        await app.update_settings({"armoury_crate": "screenshot"})
        await asyncio.sleep(0.05)

        os.write(writer, short_press)
        await asyncio.sleep(0.05)
        await app.update_settings({"armoury_crate": "l5"})
        os.write(writer, short_press)
        await asyncio.sleep(0.05)
        assert pressed == [Chord.SCREENSHOT, Chord.L5]
        assert events.empty()

        await app.update_settings({"armoury_crate": "overlay"})
        os.write(writer, short_press)
        assert await asyncio.wait_for(events.get(), 1) == (BUTTON_ACTION, "overlay")
        assert pressed == [Chord.SCREENSHOT, Chord.L5]

        app.stop()
        os.close(writer)

    asyncio.run(scenario())


def test_a_hold_leaves_the_button_steam_gets_anyway_to_the_system(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pressed: list[Chord] = []

    def press(_root: Path, chord: Chord) -> None:
        pressed.append(chord)

    monkeypatch.setattr(buttons_block, "press_chord", press)
    hold = bytes.fromhex("0100007000000000")
    release = bytes.fromhex("0100000000000000")

    async def scenario() -> None:
        ally_x.ally_controller()
        writer = os.open(ally_x.path / "dev" / "hidraw2", os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path)
        await app.start()

        async def held_with(action: str, given: str) -> None:
            text = capability_map(left="LeftPaddle1", right="RightPaddle1", held=given)
            ally_x.write(str(CAPABILITY_MAP), text)
            await app.update_settings({"armoury_crate_hold": action})
            await asyncio.sleep(0.05)
            # One at a time: the node here is a pipe, which would run two reports together.
            for report in (hold, release):
                os.write(writer, report)
                await asyncio.sleep(0.05)

        await held_with("l5", "LeftTop")
        assert pressed == [Chord.L5]
        await held_with("l5", "LeftPaddle2")
        assert pressed == [Chord.L5]
        await held_with("r5", "LeftPaddle2")
        assert pressed == [Chord.L5, Chord.R5]

        app.stop()
        os.close(writer)

    asyncio.run(scenario())


def test_the_button_switches_the_magnifier(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    switched: list[Magnifier] = []

    def toggle(magnifier: Magnifier) -> bool:
        switched.append(magnifier)
        return True

    monkeypatch.setattr(Magnifier, "toggle", toggle)

    async def scenario() -> None:
        config = ally_x.ally_controller()
        writer = os.open(config, os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "magnifier"})
        await asyncio.sleep(0.05)

        os.write(writer, bytes.fromhex("5aa600000000"))
        await asyncio.sleep(0.05)

        assert len(switched) == 1
        app.stop()
        os.close(writer)

    asyncio.run(scenario())


@pytest.fixture
def stock_profile(ally_x: FakeRoot, monkeypatch: pytest.MonkeyPatch) -> FakeInputPlumber:
    """InputPlumber with its own profile, which shows Steam's keyboard on the upper left button."""
    ally_x.ally_controller()
    plumber = FakeInputPlumber({STOCK_PROFILE_PATH: STOCK_PROFILE})
    monkeypatch.setattr(inputplumber_module, "run_blocking", plumber.run_blocking)
    monkeypatch.setattr(buttons_block, "KEYBOARD_RETRY_SECONDS", 0.01)
    return plumber


async def eventually(happened: Callable[[], bool]) -> None:
    """Wait for what the settling thread does, five seconds at most."""
    for _ in range(500):
        if happened():
            return
        await asyncio.sleep(0.01)
    pytest.fail("It never happened")


async def profile_becomes(plumber: FakeInputPlumber, text: str) -> None:
    await eventually(lambda: plumber.text == text)


def test_steams_keyboard_is_off_the_button_while_its_short_press_has_an_action(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        # Holding the button is not what shows the keyboard.
        await app.update_settings({"armoury_crate_hold": "origami"})
        await asyncio.sleep(0.05)
        assert stock_profile.calls == 0

        await app.update_settings({"armoury_crate": "overlay"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        # Another action, the keyboard itself too, leaves the profile as it is.
        await app.update_settings({"armoury_crate": "keyboard"})
        await asyncio.sleep(0.05)
        assert stock_profile.loaded == [SILENT_PROFILE]

        await app.update_settings({"armoury_crate": "none"})
        await profile_becomes(stock_profile, STOCK_PROFILE)
        assert stock_profile.loaded == [SILENT_PROFILE, STOCK_PROFILE_PATH]
        app.stop()

    asyncio.run(scenario())


def test_unloading_gives_steams_keyboard_back_to_the_button(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        # Decky unloads synchronously: the keyboard is back before anything else runs.
        app.stop()
        assert (stock_profile.path, stock_profile.text) == (STOCK_PROFILE_PATH, STOCK_PROFILE)

    asyncio.run(scenario())


def test_steams_keyboard_is_taken_off_once_inputplumber_answers(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    settings = tmp_path / "settings" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"vibration": null, "armoury_crate": "overlay"}\n', encoding="utf-8")
    # At boot the plugin may start before InputPlumber has the controller.
    stock_profile.down = True

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await eventually(lambda: stock_profile.calls >= 2)
        assert stock_profile.loaded == []

        stock_profile.down = False
        await profile_becomes(stock_profile, SILENT_PROFILE)
        app.stop()

    asyncio.run(scenario())


def test_settling_steams_keyboard_gives_up_after_a_while(
    ally_x: FakeRoot,
    tmp_path: Path,
    stock_profile: FakeInputPlumber,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(buttons_block, "KEYBOARD_TRIES", 3)
    stock_profile.down = True

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay"})
        await eventually(lambda: "not settled" in caplog.text)
        await asyncio.sleep(0.05)
        app.stop()

    asyncio.run(scenario())
    assert stock_profile.calls == 3
    assert caplog.text.count("not settled") == 1


def test_a_press_mends_the_profile_inputplumber_loaded_as_it_restarted(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    async def scenario() -> None:
        writer = os.open(ally_x.path / "dev" / "hidraw5", os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        stock_profile.restart()
        os.write(writer, bytes.fromhex("5aa600000000"))
        await profile_becomes(stock_profile, SILENT_PROFILE)

        assert stock_profile.loaded == [SILENT_PROFILE, SILENT_PROFILE]
        app.stop()
        os.close(writer)

    asyncio.run(scenario())


def test_holding_the_button_mends_the_profile_too(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    async def scenario() -> None:
        writer = os.open(ally_x.path / "dev" / "hidraw2", os.O_RDWR | os.O_NONBLOCK)
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay", "armoury_crate_hold": "origami"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        stock_profile.restart()
        os.write(writer, bytes.fromhex("0100007000000000"))
        await profile_becomes(stock_profile, SILENT_PROFILE)

        app.stop()
        os.close(writer)

    asyncio.run(scenario())


def test_the_profile_is_mended_after_inputplumber_restarts_for_the_gyroscope(
    ally_x: FakeRoot,
    tmp_path: Path,
    stock_profile: FakeInputPlumber,
    inputplumber: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def restart() -> None:
        inputplumber.append("inputplumber")
        stock_profile.restart()

    monkeypatch.setattr(gamepad_block, "restart_inputplumber", restart)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        await app.update_settings({"gyro_fix": True})
        assert inputplumber == ["inputplumber"]
        await profile_becomes(stock_profile, SILENT_PROFILE)

        assert stock_profile.loaded == [SILENT_PROFILE, SILENT_PROFILE]
        app.stop()

    asyncio.run(scenario())


def test_restoring_everything_gives_steams_keyboard_back(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        settings = await app.restore_all()

        assert settings.armoury_crate is None
        await profile_becomes(stock_profile, STOCK_PROFILE)
        assert stock_profile.path == STOCK_PROFILE_PATH
        app.stop()

    asyncio.run(scenario())


def test_unloading_goes_on_when_inputplumber_does_not_answer(
    ally_x: FakeRoot,
    tmp_path: Path,
    stock_profile: FakeInputPlumber,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay"})
        await profile_becomes(stock_profile, SILENT_PROFILE)

        stock_profile.down = True
        app.stop()

    asyncio.run(scenario())
    assert "keyboard not given back" in caplog.text
    assert "ORIGAMI stopped" in caplog.text


def test_the_rog_ally_xs_button_is_the_systems_with_its_keyboard(
    ally_x: FakeRoot, tmp_path: Path, stock_profile: FakeInputPlumber
) -> None:
    ally_x.write("sys/class/dmi/id/board_name", "RC72LA")

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"armoury_crate": "overlay", "qam_assist": True})
        await asyncio.sleep(0.05)
        app.stop()

    asyncio.run(scenario())
    assert stock_profile.calls == 0


@pytest.fixture
def inputplumber(ally_x: FakeRoot, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """InputPlumber's stock device file on the console; restarts of InputPlumber are counted."""
    stock = ally_x.path / gyro_module.STOCK
    stock.parent.mkdir(parents=True)
    stock.write_text(
        "source_devices:\n  - group: imu\n          y: [0, 0, 1]\n          z: [0, 1, 0]\n",
        encoding="utf-8",
    )
    (ally_x.path / gyro_module.OVERRIDE).parent.mkdir(parents=True)
    restarts: list[str] = []

    async def restart() -> None:
        restarts.append("inputplumber")

    monkeypatch.setattr(gamepad_block, "restart_inputplumber", restart)
    return restarts


def test_the_gyroscope_fix_is_written_and_taken_back(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str]
) -> None:
    override = ally_x.path / gyro_module.OVERRIDE

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert await app.gyro() is GyroState.WRONG
        assert inputplumber == []

        settings = await app.update_settings({"gyro_fix": True})

        assert settings.gyro_fix is True
        assert override.exists()
        assert await app.gyro() is GyroState.FIXED
        assert await app.changes() == [Change("gamepad", "gyro", None)]
        assert inputplumber == ["inputplumber"]

        await app.update_settings({"gyro_fix": False})

        assert not override.exists()
        assert await app.changes() == []
        assert inputplumber == ["inputplumber"] * 2

    asyncio.run(scenario())


def test_switching_off_a_gyroscope_fix_never_set_leaves_inputplumber_alone(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()

        settings = await app.update_settings({"gyro_fix": False})

        assert settings.gyro_fix is False
        assert not (ally_x.path / gyro_module.OVERRIDE).exists()
        assert inputplumber == []

    asyncio.run(scenario())


def test_the_gyroscope_fix_follows_inputplumber_updates_at_start(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str]
) -> None:
    async def scenario() -> None:
        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"gyro_fix": True})
        first.stop()
        stock = ally_x.path / gyro_module.STOCK
        stock.write_text(stock.read_text(encoding="utf-8") + "# 0.84\n", encoding="utf-8")

        app = make_app(ally_x, tmp_path)
        await app.start()

        assert await app.gyro() is GyroState.FIXED
        assert inputplumber == ["inputplumber"] * 2
        app.stop()

    asyncio.run(scenario())


def test_a_gyroscope_fix_made_for_an_older_inputplumber_is_removed_at_start(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    override = ally_x.path / gyro_module.OVERRIDE

    async def scenario() -> None:
        first = make_app(ally_x, tmp_path)
        await first.start()
        await first.update_settings({"gyro_fix": True})
        first.stop()
        # InputPlumber 0.85 and later: another matrix, and the old rows would swap yaw and roll.
        stock = ally_x.path / gyro_module.STOCK
        stock.write_text(
            "source_devices:\n  - group: imu\n          y: [0, -1, 0]\n          z: [0, 0, -1]\n",
            encoding="utf-8",
        )

        app = make_app(ally_x, tmp_path)
        await app.start()

        assert not override.exists()
        assert await app.gyro() is GyroState.FIXED_IN_SYSTEM
        assert await app.changes() == []
        assert inputplumber == ["inputplumber"] * 2
        assert (await app.settings()).gyro_fix is True
        assert "Gyroscope fix removed" in caplog.text
        app.stop()

        # The setting stays on, and the next start has nothing left to do or to complain about.
        caplog.clear()
        again = make_app(ally_x, tmp_path)
        await again.start()

        assert inputplumber == ["inputplumber"] * 2
        assert "Gyroscope" not in caplog.text
        again.stop()

    with caplog.at_level(logging.INFO):
        asyncio.run(scenario())


def test_switching_the_gyroscope_fix_on_where_inputplumber_needs_none_writes_nothing(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str]
) -> None:
    stock = ally_x.path / gyro_module.STOCK
    stock.write_text(
        "source_devices:\n  - group: imu\n          y: [0, -1, 0]\n          z: [0, 0, -1]\n",
        encoding="utf-8",
    )

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()

        settings = await app.update_settings({"gyro_fix": True})

        assert settings.gyro_fix is True
        assert not (ally_x.path / gyro_module.OVERRIDE).exists()
        assert await app.changes() == []
        assert inputplumber == []
        app.stop()

    asyncio.run(scenario())


def test_uninstalling_removes_the_gyroscope_fix_without_waiting(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str]
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"gyro_fix": True})
        app.stop()

        assert app.uninstall() is None

        assert not (ally_x.path / gyro_module.OVERRIDE).exists()
        assert await app.changes() == []
        # InputPlumber takes the stock axes when it starts next; the settings stay for an update.
        assert inputplumber == ["inputplumber"]
        assert (await app.settings()).gyro_fix is True

    asyncio.run(scenario())


def test_another_programs_gyroscope_file_is_left_alone(
    ally_x: FakeRoot, tmp_path: Path, inputplumber: list[str]
) -> None:
    (ally_x.path / gyro_module.OVERRIDE).write_text("# another program's axes\n", encoding="utf-8")

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert await app.gyro() is GyroState.FOREIGN

        with pytest.raises(RuntimeError, match="gyroscope"):
            await app.update_settings({"gyro_fix": True})

        assert (await app.settings()).gyro_fix is None
        assert inputplumber == []

    asyncio.run(scenario())


ARMOURY = "sys/class/firmware-attributes/asus-armoury/attributes"


async def no_supply_changes() -> AsyncGenerator[None]:
    await asyncio.Event().wait()
    yield


@pytest.fixture(autouse=True)
def quiet_supplies(monkeypatch: pytest.MonkeyPatch) -> None:
    """No kernel events about the charger; tests that need one send their own."""
    monkeypatch.setattr(power_block, "supply_changes", no_supply_changes)


@pytest.fixture
def quick_power(monkeypatch: pytest.MonkeyPatch) -> None:
    """The power keeper looks every few milliseconds instead of every two seconds."""
    monkeypatch.setattr(power_module, "POLL_SECONDS", 0.005)


def written_limits(root: FakeRoot) -> list[int]:
    return [
        int(root.read(f"{ARMOURY}/{name}/current_value"))
        for name in ("ppt_pl1_spl", "ppt_pl2_sppt", "ppt_pl3_fppt")
    ]


async def limits_become(root: FakeRoot, wanted: list[int]) -> None:
    """Wait for the keeper's thread to write the limits, five seconds at most."""
    for _ in range(500):
        if written_limits(root) == wanted:
            return
        await asyncio.sleep(0.01)
    pytest.fail(f"the limits stayed at {written_limits(root)}")


@pytest.mark.usefixtures("quick_power")
def test_origami_holds_the_tdp_from_the_start_and_journals_it(
    powered: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()

        await app.update_settings({"power": {"tdp": 20, "headroom": True, "cpu_boost": None}})
        await asyncio.sleep(0.05)

        assert written_limits(powered) == [20, 24, 29]
        assert (await app.power()).limits == Limits(20, 24, 29)
        assert await app.changes() == [Change("power", "tdp", None)]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_letting_go_of_the_tdp_gives_the_firmware_its_profile_back(
    powered: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given_back: list[Path] = []

    def reset(root: Path) -> bool:
        given_back.append(root)
        return True

    monkeypatch.setattr(power_block, "reset_to_profile", reset)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"tdp": 20}})
        await asyncio.sleep(0.05)

        await app.update_settings({"manage_tdp": False})
        powered.write(f"{ARMOURY}/ppt_pl1_spl/current_value", 35)
        await asyncio.sleep(0.05)

        # The profile was written again, and ORIGAMI no longer answers other writes.
        assert given_back == [powered.path]
        assert written_limits(powered)[0] == 35
        assert (await app.power()).limits is None
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_the_chosen_boost_is_journaled_and_given_back_on_uninstall(
    powered: FakeRoot, tmp_path: Path
) -> None:
    boost = powered.path / "sys/devices/system/cpu/cpufreq/boost"

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"cpu_boost": True}})
        await asyncio.sleep(0.05)
        assert boost.read_text(encoding="utf-8") == "1\n"
        assert Change("power", "cpu_boost", False) in await app.changes()
        app.stop()

        assert app.uninstall() is None

        assert boost.read_text(encoding="utf-8") == "0\n"
        assert await app.changes() == []

    asyncio.run(scenario())


@pytest.fixture
def fan_curves(powered: FakeRoot, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The firmware's curve device on its own curve; the fan keeper looks every few milliseconds."""
    monkeypatch.setattr(fans_block, "POLL_SECONDS", 0.005)
    return powered.hwmon(8, "asus_custom_fan_curve", pwm1_enable=2, pwm2_enable=2)


def fan_mode(device: Path) -> list[int]:
    return [int((device / f"pwm{fan}_enable").read_text(encoding="utf-8")) for fan in (1, 2)]


def fan_speeds(device: Path, fan: int = 1) -> list[int]:
    return [
        int((device / f"pwm{fan}_auto_point{index}_pwm").read_text(encoding="utf-8"))
        for index in range(1, 9)
    ]


@pytest.mark.usefixtures("quick_power")
def test_origami_holds_its_fan_curve_and_gives_the_fans_back(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        assert fan_mode(fan_curves) == [2, 2]

        await app.update_settings(
            {"fans": {"enabled": True, "points": [20, 30, 45, 60, 75, 90, 100]}}
        )
        assert fan_mode(fan_curves) == [1, 1]
        assert fan_speeds(fan_curves, 2) == [51, 77, 115, 153, 191, 230, 255, 255]
        assert await app.changes() == [Change("power", "tdp", None), Change("fans", "curve", None)]

        # A platform profile written by Steam switches the curve off; ORIGAMI switches it on again.
        powered.write(f"sys/class/hwmon/{fan_curves.name}/pwm1_enable", 2)
        await asyncio.sleep(0.05)
        assert fan_mode(fan_curves) == [1, 1]

        await app.update_settings(
            {"fans": {"enabled": False, "points": [20, 30, 45, 60, 75, 90, 100]}}
        )
        assert fan_mode(fan_curves) == [2, 2]
        assert Change("fans", "curve", None) not in await app.changes()
        await asyncio.sleep(0.05)
        assert fan_mode(fan_curves) == [2, 2]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_the_fans_hold_a_temperature_only_on_the_consoles_whose_fans_are_known(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path
) -> None:
    async def scenario(board: str) -> Origami:
        powered.write("sys/class/dmi/id/board_name", board)
        app = make_app(powered, tmp_path / board)
        await app.start()
        await app.update_settings({"fans": {"enabled": True, "hold": True, "target": 55}})
        return app

    async def scenarios() -> None:
        # Nothing is measured of the ROG Ally X's fans: there the curve follows its points.
        other = await scenario("RC72LA")
        assert (await other.info()).fan_hold is None
        assert fan_speeds(fan_curves) == [0, 26, 64, 102, 140, 191, 255, 255]
        assert (await other.telemetry()).fans.hold_curve is None
        other.stop()

        for board, fans in (("RC73XA", XBOX_ALLY_X), ("RC74XA", XBOX_ALLY_X), ("RC71L", ROG_ALLY)):
            app = await scenario(board)
            assert (await app.info()).fan_hold == fans
            assert (await app.telemetry()).fans.hold_curve is not None
            app.stop()

    asyncio.run(scenarios())


@pytest.mark.usefixtures("fan_curves")
def test_on_the_rog_ally_the_hold_stays_under_the_firmwares_floor_while_it_can(
    powered: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        powered.write("sys/class/dmi/id/board_name", "RC71L")
        powered.write("sys/class/hwmon/hwmon7/temp1_input", 50000)
        powered.write("sys/class/hwmon/hwmon5/temp1_input", 49000)
        app = make_app(powered, tmp_path)

        async def held_is(wanted: Curve) -> None:
            for _ in range(500):
                if (await app.telemetry()).fans.hold_curve == wanted:
                    return
                await asyncio.sleep(0.01)
            pytest.fail(f"the fans stayed at {(await app.telemetry()).fans.hold_curve}")

        await app.start()
        await app.update_settings({"fans": {"enabled": True, "hold": True, "target": 65}})

        # A cool SoC: the fans at this console's slowest, and the net two degrees under the floor.
        await held_is(hold_curve(58, ROG_ALLY.slowest))

        # At the floor all the same, the target itself is held, with the floor's speed at least.
        powered.write("sys/class/hwmon/hwmon7/temp1_input", 62000)
        await held_is(hold_curve(65, 50))
        app.stop()

    asyncio.run(scenario())


def test_origami_holds_a_temperature_with_the_fans(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(powered, tmp_path)

        async def held_is(wanted: Curve) -> None:
            for _ in range(500):
                if (await app.telemetry()).fans.hold_curve == wanted:
                    return
                await asyncio.sleep(0.01)
            pytest.fail(f"the fans stayed at {(await app.telemetry()).fans.hold_curve}")

        await app.start()
        assert (await app.telemetry()).fans.hold_curve is None

        # The SoC at 61.6 °C is warmer than asked: the slope goes up as far as it can.
        await app.update_settings({"fans": {"enabled": True, "hold": True, "target": 55}})
        assert fan_mode(fan_curves) == [1, 1]
        await held_is(hold_curve(55, 100))

        # A cool SoC lets the fans down to their slowest.
        powered.write("sys/class/hwmon/hwmon7/temp1_input", 40000)
        powered.write("sys/class/hwmon/hwmon5/temp1_input", 39000)
        await held_is(hold_curve(55, HOLD_SLOWEST))

        # A platform profile written switches the slope off; ORIGAMI switches it on again.
        powered.write(f"sys/class/hwmon/{fan_curves.name}/pwm2_enable", 2)
        for _ in range(500):
            if fan_mode(fan_curves) == [1, 1]:
                break
            await asyncio.sleep(0.01)
        assert fan_mode(fan_curves) == [1, 1]

        # Another target moves the slope with the level found.
        await app.update_settings({"fans": {"enabled": True, "hold": True, "target": 60}})
        assert (await app.telemetry()).fans.hold_curve == hold_curve(60, HOLD_SLOWEST)
        assert fan_speeds(fan_curves, 2) == [20, 89, 128, 166, 204, 230, 255, 255]

        await app.update_settings({"fans": {"enabled": True, "hold": False}})
        assert fan_speeds(fan_curves) == [0, 26, 64, 102, 140, 191, 255, 255]
        assert (await app.telemetry()).fans.hold_curve is None

        # A hold switched on again starts afresh, not from the level the last one was left at.
        powered.write("sys/class/hwmon/hwmon7/temp1_input", 45000)
        await app.update_settings({"fans": {"enabled": True, "hold": True, "target": 45}})
        await held_is(hold_curve(45, 40))
        await app.update_settings({"fans": {"enabled": False, "hold": True, "target": 45}})
        assert fan_mode(fan_curves) == [2, 2]
        await asyncio.sleep(0.05)
        assert fan_mode(fan_curves) == [2, 2]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_uninstalling_goes_on_when_the_gyroscope_file_cannot_go(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_root: Path) -> bool:
        raise PermissionError("read-only")

    monkeypatch.setattr(gamepad_block, "remove_fix", refuse)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"fans": {"enabled": True}})
        app.stop()

        app.uninstall()

        assert fan_mode(fan_curves) == [2, 2]

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_uninstalling_gives_the_fans_back(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"fans": {"enabled": True}})
        app.stop()

        app.uninstall()

        assert fan_mode(fan_curves) == [2, 2]
        assert Change("fans", "curve", None) not in await app.changes()

    asyncio.run(scenario())


@pytest.mark.parametrize("plugin", FAN_OWNERS)
@pytest.mark.usefixtures("quick_power")
def test_fan_plugins_own_the_fans(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path, plugin: str
) -> None:
    install_plugin(tmp_path, plugin)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        assert (await app.conflicts()).fans == plugin

        with pytest.raises(RuntimeError, match=plugin):
            await app.update_settings({"fans": {"enabled": True}})

        assert fan_mode(fan_curves) == [2, 2]
        assert (await app.settings()).fans is None
        app.stop()

    asyncio.run(scenario())


@pytest.mark.parametrize("plugin", POWER_OWNERS)
@pytest.mark.usefixtures("quick_power")
def test_power_plugins_own_the_power(powered: FakeRoot, tmp_path: Path, plugin: str) -> None:
    install_plugin(tmp_path, plugin)
    powered.write(f"{ARMOURY}/ppt_pl1_spl/current_value", 20)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await asyncio.sleep(0.05)
        assert (await app.conflicts()).power == plugin

        with pytest.raises(RuntimeError, match=plugin):
            await app.update_settings({"power": {"tdp": 25}})

        assert written_limits(powered)[0] == 20
        assert (await app.settings()).power == Power()
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_a_power_plugin_switched_on_and_off_takes_the_power_and_gives_it_back(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path
) -> None:
    plugin = next(name for name in POWER_OWNERS if name in FAN_OWNERS)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"tdp": 20}, "fans": {"enabled": True}})
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [20, 24, 29]

        install_plugin(tmp_path, plugin)
        owners = await app.follow_owners()
        assert (owners.power, owners.fans) == (plugin, plugin)
        assert (await app.power()).limits is None
        # The plugin writes its own; ORIGAMI no longer writes over it.
        powered.write(f"{ARMOURY}/ppt_pl1_spl/current_value", 25)
        powered.write(f"sys/class/hwmon/{fan_curves.name}/pwm1_enable", 2)
        await asyncio.sleep(0.05)
        assert written_limits(powered)[0] == 25
        assert fan_mode(fan_curves)[0] == 2

        disable_plugin(tmp_path, plugin)
        owners = await app.follow_owners()
        assert (owners.power, owners.fans) == (None, None)
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [20, 24, 29]
        assert fan_mode(fan_curves) == [1, 1]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.parametrize("plugin", BOOST_OWNERS)
@pytest.mark.usefixtures("quick_power")
def test_a_boost_plugin_leaves_origami_the_tdp_only(
    powered: FakeRoot, tmp_path: Path, plugin: str
) -> None:
    install_plugin(tmp_path, plugin)
    boost = powered.path / "sys/devices/system/cpu/cpufreq/boost"

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        conflicts = await app.conflicts()
        assert (conflicts.power, conflicts.boost) == (None, plugin)

        await app.update_settings({"power": {"tdp": 20, "cpu_boost": True}})
        await asyncio.sleep(0.05)

        assert written_limits(powered) == [20, 24, 29]
        assert boost.read_text(encoding="utf-8") == "0\n"
        assert await app.changes() == [Change("power", "tdp", None)]

        await app.restore_all()
        assert boost.read_text(encoding="utf-8") == "0\n"
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_a_game_start_reaches_the_keeper(
    powered: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    starts: list[PowerKeeper] = []

    def game_started(keeper: PowerKeeper) -> None:
        starts.append(keeper)

    monkeypatch.setattr(PowerKeeper, "game_started", game_started)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.game_started()
        app.stop()

    asyncio.run(scenario())
    assert len(starts) == 1


def test_a_charger_event_has_the_keeper_write_at_once(
    powered: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without the event the keeper would not look again for a minute.
    monkeypatch.setattr(power_module, "POLL_SECONDS", 60)
    plugged = asyncio.Event()

    async def one_change() -> AsyncGenerator[None]:
        await plugged.wait()
        yield
        await asyncio.Event().wait()

    monkeypatch.setattr(power_block, "supply_changes", one_change)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"tdp": 20}})
        await asyncio.sleep(0.05)

        powered.write("sys/class/power_supply/AC0/online", 1)
        powered.write(f"{ARMOURY}/ppt_pl1_spl/current_value", 35)
        plugged.set()
        await asyncio.sleep(0.2)

        assert written_limits(powered) == [20, 24, 29]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_origami_keeps_the_tdp_over_steams_slider_while_it_manages_it(
    powered: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"tdp": 20}})
        await app.set_steam_tdp_limit(on=True)
        await asyncio.sleep(0.05)

        for watts in (12, 15, 22, 18, 25):
            powered.write(f"{ARMOURY}/ppt_pl1_spl/current_value", watts)
            await limits_become(powered, [20, 24, 29])
        assert (await app.power()).contested is False

        # With "Manage TDP" off, the slider sets the TDP.
        await app.update_settings({"manage_tdp": False})
        powered.write(f"{ARMOURY}/ppt_pl1_spl/current_value", 15)
        await asyncio.sleep(0.05)
        assert written_limits(powered)[0] == 15
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_a_running_game_gets_its_own_power_while_its_profile_is_active(
    powered: FakeRoot, tmp_path: Path
) -> None:
    game = {"app_id": 1920490, "name": "The Outer Worlds", "power": {"tdp": 13, "headroom": False}}

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"tdp": 20}, "game_power": [game]})
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [20, 24, 29]

        await app.set_game(1920490)
        await asyncio.sleep(0.05)
        # The firmware keeps the short limits above its minimums.
        assert written_limits(powered) == [13, 13, 19]

        # Back on the general settings, the profile waits.
        await app.update_settings({"game_power": [{**game, "active": False}]})
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [20, 24, 29]

        await app.update_settings({"game_power": [game]})
        await app.set_game(None)
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [20, 24, 29]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_the_battery_and_the_charger_each_get_their_own_power(
    powered: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # After a change of the supply the keeper looks this often for a while, and no event wakes it.
    monkeypatch.setattr(power_module, "WATCH_LOOK_SECONDS", 0.005)
    game = {
        "app_id": 1920490,
        "name": "The Outer Worlds",
        "power": {"tdp": 30},
        "on_battery": {"power": {"tdp": 10}},
    }

    def plug(*, online: bool) -> None:
        powered.write("sys/class/power_supply/AC0/online", int(online))

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        own = {"power": {"tdp": 15}}
        await app.update_settings({"power": {"tdp": 25}, "power_on_battery": own})
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [15, 19, 24]

        plug(online=True)
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [25, 29, 34]

        # The running game's profile brings both of its own.
        await app.update_settings({"game_power": [game]})
        await app.set_game(1920490)
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [30, 34, 39]
        plug(online=False)
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [10, 14, 19]

        # A profile that keeps nothing apart runs the game the same on both supplies.
        await app.update_settings({"game_power": [{**game, "on_battery": None}]})
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [25, 29, 34]

        # Switched off, the battery's own settings wait: the general ones hold on both supplies.
        await app.set_game(None)
        await app.update_settings({"power_on_battery": {**own, "active": False}})
        await asyncio.sleep(0.05)
        assert written_limits(powered) == [25, 29, 34]
        app.stop()

    asyncio.run(scenario())


def test_the_cap_is_given_back_only_when_neither_supply_keeps_one(
    hybrid: FakeRoot, tmp_path: Path
) -> None:
    capped = {"tdp": 17, "cpu_boost": True, "cpu_max_mhz": 3500}
    free = {"tdp": 17, "cpu_boost": True}

    async def scenario() -> None:
        app = make_app(hybrid, tmp_path)
        await app.start()
        await app.update_settings({"power": free, "power_on_battery": {"power": capped}})
        assert Change("power", "cpu_cap", None) in await app.changes()

        await app.update_settings({"power_on_battery": {"power": free}})
        assert Change("power", "cpu_cap", None) not in await app.changes()
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_a_running_game_gets_its_own_fan_curve_while_its_profile_is_active(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path
) -> None:
    loud = {"points": [20, 30, 45, 60, 75, 90, 100]}
    quiet = {"points": [0, 0, 15, 25, 40, 60, 90]}
    game = {"app_id": 1920490, "name": "The Outer Worlds", "fans": loud}
    other = {"app_id": 7, "name": "Other", "fans": {"hold": True}}

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"game_fans": [game, other]})
        # No game runs and the general curve was never switched on: the fans are the firmware's.
        assert fan_mode(fan_curves) == [2, 2]

        await app.set_game(1920490)
        assert fan_mode(fan_curves) == [1, 1]
        assert fan_speeds(fan_curves) == [51, 77, 115, 153, 191, 230, 255, 255]

        # Changed while its game runs, the curve goes to the fans at once.
        await app.update_settings({"game_fans": [{**game, "fans": quiet}, other]})
        assert fan_speeds(fan_curves) == [0, 0, 38, 64, 102, 153, 230, 255]

        # Back on the general settings, the profile waits: the firmware has the fans again.
        await app.update_settings({"game_fans": [{**game, "fans": quiet, "active": False}, other]})
        assert fan_mode(fan_curves) == [2, 2]

        await app.update_settings({"fans": {}, "game_fans": [{**game, "fans": quiet}, other]})
        assert fan_speeds(fan_curves) == [0, 0, 38, 64, 102, 153, 230, 255]
        await app.set_game(None)
        assert fan_mode(fan_curves) == [1, 1]
        assert fan_speeds(fan_curves) == [0, 26, 64, 102, 140, 191, 255, 255]
        app.stop()

    asyncio.run(scenario())


def test_new_settings_reach_the_hardware_before_the_next_look(
    powered: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without being woken the keeper would not look again for a minute.
    monkeypatch.setattr(power_module, "POLL_SECONDS", 60)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await asyncio.sleep(0.05)

        await app.update_settings({"power": {"tdp": 25}})
        await asyncio.sleep(0.05)

        assert written_limits(powered) == [25, 29, 34]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_restoring_everything_gives_the_power_fans_and_gyroscope_back(
    powered: FakeRoot,
    fan_curves: Path,
    tmp_path: Path,
    inputplumber: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boost = powered.path / "sys/devices/system/cpu/cpufreq/boost"
    given_back: list[Path] = []

    def reset(root: Path) -> bool:
        given_back.append(root)
        return True

    monkeypatch.setattr(power_block, "reset_to_profile", reset)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings(
            {"power": {"tdp": 20, "cpu_boost": True}, "fans": {"enabled": True}, "gyro_fix": True}
        )
        await asyncio.sleep(0.05)
        assert boost.read_text(encoding="utf-8") == "1\n"

        await app.restore_all()

        assert given_back == [powered.path]
        assert boost.read_text(encoding="utf-8") == "0\n"
        assert fan_mode(fan_curves) == [2, 2]
        assert not (powered.path / gyro_module.OVERRIDE).exists()
        assert inputplumber == ["inputplumber"] * 2
        assert await app.changes() == []
        # Nothing comes back: Steam sets the TDP, and the boost is the system's.
        await asyncio.sleep(0.05)
        assert (await app.power()).limits is None
        assert boost.read_text(encoding="utf-8") == "0\n"
        assert fan_mode(fan_curves) == [2, 2]
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_after_restoring_the_cpu_cap_is_left_to_the_system(
    powered: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    caps: list[Path] = []

    async def program(root: Path) -> None:
        caps.append(root)

    def reset(_root: Path) -> bool:
        return True

    monkeypatch.setattr(power_block, "program_cap", program)
    monkeypatch.setattr(power_block, "reset_to_profile", reset)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"cpu_boost": False}})
        await asyncio.sleep(0.05)
        caps.clear()

        await app.restore_all()
        await asyncio.sleep(0.05)

        # Neither the TDP nor the boost is ORIGAMI's now, so the cap is not ORIGAMI's either.
        assert caps == []
        app.stop()

    asyncio.run(scenario())


def test_restoring_everything_gives_the_controller_and_screen_back_and_unsets_the_fixes(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_lighting: list[Lighting],
    sent_vibration: list[Vibration],
    screen: dict[str, list[int] | int],
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings(
            {
                "language": "ru",
                "power": {"tdp": 20},
                "lighting": RAINBOW,
                "vibration": {"left": 25, "right": 75},
                "saturation": 150,
                "qam_assist": True,
                "armoury_crate": "origami",
            }
        )

        settings = await app.restore_all()

        assert settings == Settings(
            language=Language.RU, vibration=None, manage_tdp=None, power=Power(tdp=20)
        )
        assert SettingsStore(tmp_path / "settings" / "settings.json").load() == settings
        assert sent_lighting[-1] == CONTROLLER_LIGHTING
        # The driver held 50 / 50 before ORIGAMI.
        assert sent_vibration[-1] == Vibration(left=50, right=50)
        assert screen["written"] == [150, 100]
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_restoring_leaves_the_power_and_fans_another_plugin_drives_now(
    powered: FakeRoot, fan_curves: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    boost = powered.path / "sys/devices/system/cpu/cpufreq/boost"
    given_back: list[Path] = []

    def reset(root: Path) -> bool:
        given_back.append(root)
        return True

    monkeypatch.setattr(power_block, "reset_to_profile", reset)
    owner = next(plugin for plugin in POWER_OWNERS if plugin in FAN_OWNERS)

    async def scenario() -> None:
        app = make_app(powered, tmp_path)
        await app.start()
        await app.update_settings({"power": {"tdp": 20, "cpu_boost": True}})
        await app.update_settings({"fans": {"enabled": True}})
        await asyncio.sleep(0.05)
        install_plugin(tmp_path, owner)

        await app.restore_all()

        # The other plugin's TDP, boost and fan curve stay; ORIGAMI only forgets its own.
        assert given_back == []
        assert boost.read_text(encoding="utf-8") == "1\n"
        assert fan_mode(fan_curves) == [1, 1]
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


def test_restoring_leaves_what_another_plugin_drives_now(
    ally_x: FakeRoot,
    tmp_path: Path,
    sent_lighting: list[Lighting],
    screen: dict[str, list[int] | int],
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"lighting": RAINBOW, "saturation": 150})
        install_plugin(tmp_path, LIGHTING_OWNERS[0])
        install_plugin(tmp_path, SATURATION_OWNERS[0])

        await app.restore_all()

        assert sent_lighting == [Lighting.from_json(RAINBOW)]
        assert screen["written"] == [150]
        assert await app.changes() == []

    asyncio.run(scenario())


@pytest.fixture
def sharpened(ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A console with the user's home, and ORIGAMI with its layer; returns the home."""
    monkeypatch.setattr(userfiles, "run_blocking", FakeUser())
    own_layer(tmp_path / "plugin" / VKBASALT_DIR)
    return ally_x.home()


def test_the_sharpness_is_offered_where_origami_has_its_layer_and_the_user_a_home(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        own_layer(tmp_path / "plugin" / VKBASALT_DIR)
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert not (await app.info()).sharpness

        ally_x.home()
        again = make_app(ally_x, tmp_path)
        await again.start()
        assert (await again.info()).sharpness

    asyncio.run(scenario())


def test_the_sharpness_is_ready_for_a_game_that_starts_and_goes_as_it_ends(
    ally_x: FakeRoot, tmp_path: Path, sharpened: Path
) -> None:
    manifest, config = sharpened / SHARPNESS_MANIFEST, sharpened / SHARPNESS_CONFIG

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"sharpness": {"strength": 70}})
        assert not manifest.exists()
        assert (await app.sharpness()).game is GameState.NO_GAME

        await app.game_starting(1920490)
        assert manifest.exists()
        assert "casSharpness = 0.70" in config.read_text(encoding="utf-8")
        assert await app.changes() == [Change("sharpness", "layer", None)]

        # The game's own profile, chosen while it runs, is written for its next start.
        await app.set_game(1920490)
        softer = {"app_id": 1920490, "name": "Game", "sharpness": {"strength": 20}}
        await app.update_settings({"game_sharpness": [softer]})
        assert "casSharpness = 0.20" in config.read_text(encoding="utf-8")

        await app.set_game(None)
        assert not manifest.exists() and not config.exists()
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


def test_a_game_run_by_another_plugin_names_it_and_the_plugin_the_sharpness_goes_with(
    ally_x: FakeRoot, tmp_path: Path, sharpened: Path
) -> None:
    launcher = SHARPNESS_LAUNCHERS[0]
    wrapper = sharpened / ".local" / "bin" / launcher.wrapper
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text("export DISABLE_VKBASALT=1\n", encoding="utf-8")

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"sharpness": {}})

        await app.game_starting(1920490, f"~/.local/bin/{launcher.wrapper} %command%")
        await app.set_game(1920490)

        # The frame generation to have with the sharpness is named though it is not installed.
        state = await app.sharpness()
        assert (state.game, state.owner) == (GameState.MANAGED, launcher.plugin)
        assert state.companion == SHARPNESS_COMPANION
        assert not (sharpened / SHARPNESS_MANIFEST).exists()
        app.stop()

    asyncio.run(scenario())


def test_restoring_everything_takes_the_sharpness_out_of_the_games(
    ally_x: FakeRoot, tmp_path: Path, sharpened: Path
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        own = {"app_id": 1920490, "name": "Game", "sharpness": {"strength": 20}}
        await app.update_settings({"sharpness": {}, "game_sharpness": [own]})
        await app.game_starting(1920490)
        await app.set_game(1920490)

        restored = await app.restore_all()

        assert restored.sharpness is None
        assert [profile.active for profile in restored.game_sharpness] == [False]
        assert not (sharpened / SHARPNESS_MANIFEST).exists()
        assert await app.changes() == []
        app.stop()

    asyncio.run(scenario())


def test_uninstalling_takes_the_sharpness_away_without_waiting(
    ally_x: FakeRoot, tmp_path: Path, sharpened: Path
) -> None:
    async def scenario() -> Origami:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"sharpness": {}})
        await app.game_starting(1920490)
        assert (sharpened / SHARPNESS_MANIFEST).exists()
        # Unloaded, ORIGAMI could not take the files away when the game ends.
        app.stop()
        return app

    app = asyncio.run(scenario())
    assert not (sharpened / SHARPNESS_MANIFEST).exists()
    assert not (sharpened / SHARPNESS_CONFIG).exists()

    app.uninstall()

    assert not (sharpened / SHARPNESS_MANIFEST).exists()
    assert not (sharpened / SHARPNESS_CONFIG).exists()


def test_a_plugin_that_manages_vkbasalt_keeps_it(
    ally_x: FakeRoot, tmp_path: Path, sharpened: Path
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.update_settings({"sharpness": {}})
        install_plugin(tmp_path, SHARPNESS_OWNERS[0])

        assert (await app.follow_owners()).sharpness == SHARPNESS_OWNERS[0]
        await app.game_starting(1920490)
        assert not (sharpened / SHARPNESS_MANIFEST).exists()
        app.stop()

    asyncio.run(scenario())


def test_the_monitoring_is_offered_where_steam_s_overlay_is_mangohud_s(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        ally_x.home()
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert not (await app.info()).monitoring

        ally_x.write("usr/bin/mangoapp", "")
        again = make_app(ally_x, tmp_path)
        await again.start()
        assert (await again.info()).monitoring

    asyncio.run(scenario())


def test_the_monitoring_is_written_and_the_user_s_own_file_comes_back(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(userfiles, "run_blocking", FakeUser())
    presets = ally_x.home() / PRESETS
    presets.parent.mkdir(parents=True)
    presets.write_text("[preset 2]\nfps\n", encoding="utf-8")

    async def scenario() -> Origami:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert (found := (await app.monitoring()).found) is not None
        assert [choice.block for choice in found.blocks] == [Block.FPS]

        await app.update_settings({"monitoring": {}})
        assert own_preset(presets.read_text(encoding="utf-8"))
        assert (await app.monitoring()).found is None
        assert await app.changes() == [Change("monitoring", "presets", "[preset 2]\nfps\n")]

        # The blocks the user put together wait for the next time.
        await app.update_settings({"monitoring": {"size": 28}})
        restored = await app.restore_all()
        assert restored.monitoring == Monitoring(enabled=False, size=28)
        assert presets.read_text(encoding="utf-8") == "[preset 2]\nfps\n"
        assert await app.changes() == []

        await app.update_settings({"monitoring": {}})
        app.stop()
        return app

    app = asyncio.run(scenario())
    # The overlay needs no plugin to show it: only removing ORIGAMI takes it away.
    assert own_preset(presets.read_text(encoding="utf-8"))
    app.uninstall()
    assert presets.read_text(encoding="utf-8") == "[preset 2]\nfps\n"


def test_the_cleanup_is_offered_where_steam_keeps_its_games(
    ally_x: FakeRoot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = FakeUser()
    monkeypatch.setattr(cleanup_block, "run_blocking", user)

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert not (await app.info()).cleanup
        app.stop()

        steam = FakeSteam(ally_x.path / "home" / "user")
        cache = steam.shaders(1172710)
        again = make_app(ally_x, tmp_path)
        await again.start()
        assert (await again.info()).cleanup

        found = await again.scan_cleanup()
        assert [(item.app_id, item.size > 0) for item in found.items] == [(1172710, True)]
        assert (await again.storage()).total == found.storage.total

        cleaned = await again.clean_up([found.items[0].key])
        # The test's own disk tells the gain: never more than the cache took.
        assert 0 < cleaned.freed <= found.items[0].size and cleaned.failed == ()
        assert not cache.exists()
        assert (await again.scan_cleanup()).items == ()
        again.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_the_frequency_cap_follows_the_boost_and_goes_with_it(
    hybrid: FakeRoot, tmp_path: Path
) -> None:
    cpufreq = hybrid.path / "sys/devices/system/cpu/cpufreq"

    def caps() -> set[int]:
        return {
            int((policy / "scaling_max_freq").read_text(encoding="utf-8"))
            for policy in cpufreq.glob("policy*")
        }

    async def scenario() -> None:
        app = make_app(hybrid, tmp_path)
        await app.start()
        await app.update_settings({"power": {"cpu_boost": True, "cpu_max_mhz": 3500}})
        await asyncio.sleep(0.05)
        assert (cpufreq / "boost").read_text(encoding="utf-8") == "1\n"
        assert caps() == {3_500_000, 3_324_676}
        assert Change("power", "cpu_cap", None) in await app.changes()

        # Without the cap every core may reach the top the boost gives it.
        await app.update_settings({"power": {"cpu_boost": True}})
        assert caps() == {5_090_910, 3_324_676}
        assert Change("power", "cpu_cap", None) not in await app.changes()

        # A boost nobody chose keeps its own top: the cap waits for the switch.
        await app.update_settings({"power": {"cpu_max_mhz": 3000}})
        await asyncio.sleep(0.05)
        assert caps() == {5_090_910, 3_324_676}
        app.stop()

    asyncio.run(scenario())


def test_the_cores_range_is_told_for_the_caps(hybrid: FakeRoot, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = make_app(hybrid, tmp_path)
        await app.start()
        assert (await app.info()).cpu == CpuRange(nominal_mhz=2000, top_mhz=5091)
        app.stop()

    asyncio.run(scenario())


def test_without_the_boosted_top_there_is_no_range(ally_x: FakeRoot, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert (await app.info()).cpu is None
        app.stop()

    asyncio.run(scenario())


@pytest.mark.usefixtures("quick_power")
def test_restoring_everything_and_uninstalling_take_the_cap_away(
    hybrid: FakeRoot, tmp_path: Path
) -> None:
    cpufreq = hybrid.path / "sys/devices/system/cpu/cpufreq"
    capped = {"power": {"cpu_boost": True, "cpu_max_mhz": 3000}}

    def caps() -> set[int]:
        return {
            int((policy / "scaling_max_freq").read_text(encoding="utf-8"))
            for policy in cpufreq.glob("policy*")
        }

    async def scenario() -> None:
        app = make_app(hybrid, tmp_path)
        await app.start()
        await app.update_settings(
            {**capped, "game_power": [{"app_id": 7, "name": "Game", **capped}]}
        )
        await asyncio.sleep(0.05)
        assert caps() == {3_000_000}

        restored = await app.restore_all()

        assert caps() == {5_090_910, 3_324_676}
        assert (restored.power.cpu_boost, restored.power.cpu_max_mhz) == (None, None)
        assert restored.game_power[0].power.cpu_max_mhz is None
        assert await app.changes() == []

        await app.update_settings({"manage_tdp": True, **capped})
        await asyncio.sleep(0.05)
        assert caps() == {3_000_000}
        app.stop()
        # Unloaded, the plugin leaves the cap as it leaves the boost; removed, it takes both away.
        assert caps() == {3_000_000}

        assert app.uninstall() is None
        assert caps() == {5_090_910, 3_324_676}
        assert Change("power", "cpu_cap", None) not in await app.changes()

    asyncio.run(scenario())


def test_fsr_4_is_offered_where_the_console_and_steam_have_what_it_needs(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        assert not (await app.info()).fsr4
        app.stop()

        steam = FakeSteam(ally_x.path / "home" / "user")
        steam.install(1817070, "Spider-Man")
        game = steam.folder / "steamapps" / "common" / "Spider-Man"
        (game / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")
        again = make_app(ally_x, tmp_path)
        await again.start()
        assert (await again.info()).fsr4

        found = await again.scan_fsr4()
        assert [(item.app_id, item.name) for item in found.games or ()] == [(1817070, "Spider-Man")]
        assert found.library_path == str(tmp_path / "data" / "fsr4" / "amdxcffx64.dll")
        again.stop()

    asyncio.run(scenario())


def test_the_games_with_fsr_4_stay_in_the_journal_until_the_frontend_switches_them_off(
    ally_x: FakeRoot, tmp_path: Path
) -> None:
    FakeSteam(ally_x.path / "home" / "user")

    async def scenario() -> None:
        app = make_app(ally_x, tmp_path)
        await app.start()
        await app.fsr4_enabled(1817070, "GE-Proton11-11")
        await app.set_game(1817070)
        assert Change("fsr4", "1817070", "GE-Proton11-11") in await app.changes()

        # Only Steam's interface can give a game its build and launch options back: the backend
        # keeps the record through "restore everything" and through its own removal.
        await app.restore_all()
        assert await app.changes() == [Change("fsr4", "1817070", "GE-Proton11-11")]
        assert [item.app_id for item in (await app.fsr4()).enabled] == [1817070]
        app.stop()
        app.uninstall()
        assert await app.changes() == [Change("fsr4", "1817070", "GE-Proton11-11")]

        await app.fsr4_disabled(1817070)
        assert await app.changes() == []

    asyncio.run(scenario())
