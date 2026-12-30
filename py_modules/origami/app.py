# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The plugin backend: the settings, the journal of changes, and the blocks that drive hardware."""

import asyncio
import logging
from collections.abc import Mapping
from contextlib import aclosing
from dataclasses import dataclass, replace
from pathlib import Path

from origami.blocks import Context, Emit
from origami.blocks.battery import BatteryBlock
from origami.blocks.buttons import ButtonsBlock
from origami.blocks.cleanup import Cleaned, CleanupBlock, CleanupScan, Storage
from origami.blocks.display import DisplayBlock
from origami.blocks.fans import FansBlock
from origami.blocks.fsr4 import Fsr4Block, Fsr4State
from origami.blocks.gamepad import GamepadBlock
from origami.blocks.monitoring import MonitoringBlock, MonitoringState
from origami.blocks.overlay import OverlayBlock
from origami.blocks.overlay import offered as overlay_offered
from origami.blocks.power import PowerBlock, power_settings_changed
from origami.blocks.sharpness import VKBASALT_DIR, SharpnessBlock, SharpnessState
from origami.blocks.sound import LV2_DIR, SoundBlock, SoundState
from origami.blocks.vram import VideoMemoryBlock
from origami.buttons import Button, layout_for
from origami.cpu import CpuRange, read_range
from origami.decky_plugins import SHARPNESS_COMPANION, Conflicts, describe, read_conflicts
from origami.device import Device, read_device
from origami.fans import HoldFans, hold_fans
from origami.fsr4_fetch import Release
from origami.gyro import GyroState
from origami.hid_bpf import HidBpfProgram
from origami.inputplumber import PASTE, NoKeyboardError, press_keys
from origami.journal import Change, ChangeJournal
from origami.lighting import Lighting
from origami.power import HeldPower, resumes
from origami.proc import CommandError
from origami.rumble import PROGRAM, Attach
from origami.saturation import max_percent
from origami.settings import Settings, SettingsStore, describe_changes
from origami.sound import SPEAKER_ZONES
from origami.steam_buttons import SteamButtons, read_steam_buttons
from origami.tasks import BackgroundTask
from origami.telemetry import Telemetry, read_telemetry
from origami.triggers import TriggerState
from origami.versions import Versions, read_inputplumber_version, read_versions
from origami.vram import VideoMemory

log = logging.getLogger(__name__)

RESUME_SETTLE_SECONDS = 2.0
"""The driver resets the controller on resume; ORIGAMI sends its settings after that."""
SATURATION_RETRY_SECONDS = 3.0
SATURATION_TRIES = 10
"""A saturation gamescope did not take is sent again every 3 s for 30 s."""


@dataclass(frozen=True, slots=True)
class Environment:
    """Where the backend runs: the filesystem root, Decky's folders and the versions."""

    root: Path
    settings_dir: Path
    data_dir: Path
    decky_home: Path
    plugin_dir: Path
    """ORIGAMI's own folder, with the HID-BPF programs in bin/."""
    user_home: Path
    """The home of the user Steam runs as; ORIGAMI itself runs as root."""
    version: str
    decky_version: str | None


@dataclass(frozen=True, slots=True)
class Info:
    version: str
    device: Device
    versions: Versions
    buttons: tuple[Button, ...]
    """The buttons ORIGAMI may drive here; the system keeps the others (both on the ROG Ally)."""
    steam_buttons: SteamButtons
    """The rear buttons Steam gets from the system, for the screen of the Armoury Crate button."""
    sound: bool
    """ORIGAMI processes this console's speakers: it has their protection."""
    fan_hold: HoldFans | None
    """What the hold knows of this console's fans; None where they hold no temperature."""
    overlay_menu: bool
    """The system has an overlay menu of its own that ORIGAMI can keep in sight (B18)."""
    sharpness: bool
    """ORIGAMI has its layer to sharpen the games with, and the user a home for its files."""
    cleanup: bool
    """Steam keeps its games in the user's home, where ORIGAMI can clean up after them."""
    fsr4: bool
    """The console has the graphics FSR 4's light model is for, and Steam its games here."""
    monitoring: bool
    """Steam's overlay reads its levels from a file of the user's that ORIGAMI can write."""
    cpu: CpuRange | None = None
    """How fast the cores may run, for the caps of the boost; None where the driver tells no top."""


class Origami:
    """The plugin backend, independent of Decky: it keeps the settings and calls the blocks.

    Every tile has its block in origami.blocks, and the buttons have one too. A change goes to the
    blocks before the settings keep it, so a change the hardware did not take is not kept.

    Decky starts `start()` as a separate task and may forward frontend calls
    before it finishes, so calls that need the loaded state wait for it.
    """

    def __init__(
        self, environment: Environment, *, emit: Emit, attach_bpf: Attach = HidBpfProgram
    ) -> None:
        self._env = environment
        self._settings_store = SettingsStore(environment.settings_dir / "settings.json")
        self._journal = ChangeJournal(environment.data_dir / "changes.json")
        context = Context(environment.root, self._journal, self.conflicts)
        self._settings = Settings()
        self._settings_lock = asyncio.Lock()
        self._controller_lock = asyncio.Lock()
        """Taken around every report to the controller's MCU, by the display and gamepad blocks."""
        self._info: Info | None = None
        self._owners: Conflicts | None = None
        """The plugins that drove the hardware when ORIGAMI last followed its settings."""
        self._ready = asyncio.Event()
        self._start_error: Exception | None = None
        self._after_resume = BackgroundTask("origami-after-resume", self._follow_resumes)
        self._saturation_again = BackgroundTask(
            "origami-saturation-again", self._saturation_retries
        )
        self._power = PowerBlock(context)
        self._battery = BatteryBlock(context, environment.data_dir / "battery.json")
        self._fans = FansBlock(
            context,
            limits_again=self._power.write_again,
            look=self._power.look,
            board=self._board_now,
        )
        self._display = DisplayBlock(
            context, self._controller_lock, saturation_top=self._saturation_top
        )
        self._gamepad = GamepadBlock(
            context,
            self._controller_lock,
            program=environment.plugin_dir / PROGRAM,
            attach_bpf=attach_bpf,
            board=self._board,
        )
        self._buttons = ButtonsBlock(context, emit=emit, board=self._board_now)
        self._overlay = OverlayBlock(context)
        self._sound = SoundBlock(
            context, lv2_dir=environment.plugin_dir / LV2_DIR, board=self._board_now
        )
        self._sharpness = SharpnessBlock(
            context,
            home=environment.user_home,
            layer=environment.plugin_dir / VKBASALT_DIR,
            companion=SHARPNESS_COMPANION,
        )
        self._monitoring = MonitoringBlock(context, home=environment.user_home)
        self._video_memory = VideoMemoryBlock(context, environment.data_dir / "vram.json")
        self._cleanup = CleanupBlock(environment.root, home=environment.user_home)
        self._fsr4 = Fsr4Block(context, home=environment.user_home, data=environment.data_dir)

    async def start(self) -> None:
        try:
            self._settings = await asyncio.to_thread(self._settings_store.load)
            await asyncio.to_thread(self._journal.load)
            device = await asyncio.to_thread(read_device, self._env.root)
            versions = await read_versions(self._env.root, decky=self._env.decky_version)
            buttons = sorted(layout_for(device.board).buttons, key=lambda button: button.value)
            self._info = Info(
                version=self._env.version,
                device=device,
                versions=versions,
                buttons=tuple(buttons),
                steam_buttons=await asyncio.to_thread(read_steam_buttons, self._env.root),
                sound=device.board in SPEAKER_ZONES,
                fan_hold=hold_fans(device.board),
                overlay_menu=await asyncio.to_thread(overlay_offered, self._env.root),
                sharpness=await asyncio.to_thread(self._sharpness.supported),
                cleanup=await asyncio.to_thread(self._cleanup.supported),
                fsr4=await asyncio.to_thread(self._fsr4.supported, device.board),
                monitoring=await asyncio.to_thread(self._monitoring.supported),
                cpu=await asyncio.to_thread(read_range, self._env.root),
            )
            log.info("ORIGAMI %s started, board %s", self._env.version, device.board)
        except Exception as error:
            # Surfaced to every frontend call instead of leaving them waiting forever.
            log.exception("ORIGAMI failed to start")
            self._start_error = error
            return
        finally:
            self._ready.set()
        await self._battery.start()
        await self._video_memory.start()
        # Frontend calls may come in as soon as the settings are loaded: they wait for these.
        async with self._settings_lock:
            # The sharpness files of a run that ended while its game was on go first: the
            # session that starts now would load the layer from them.
            await self._sharpness.follow(self._settings)
            self._owners = await self.conflicts()
            await self._restore_controller("at start")
            await self._gamepad.restore_gyro(self._settings)
            await self._follow_settings()

    async def info(self) -> Info:
        await self._started()
        if self._info is None:
            raise RuntimeError("Startup did not produce device information")
        if not self._info.overlay_menu:
            # At boot the plugin starts before the session and its menu.
            there = await asyncio.to_thread(overlay_offered, self._env.root)
            self._info = replace(self._info, overlay_menu=there)
        if self._info.versions.inputplumber is None:
            # InputPlumber restarts as the gyroscope fix is written, and Decky starts the plugin
            # twice in a second after an install: the second start finds InputPlumber down.
            version = await read_inputplumber_version()
            if version is not None:
                versions = replace(self._info.versions, inputplumber=version)
                self._info = replace(self._info, versions=versions)
        return self._info

    async def telemetry(self) -> Telemetry:
        return await asyncio.to_thread(
            read_telemetry, self._env.root, self._battery.forecast(), self._fans.held()
        )

    async def settings(self) -> Settings:
        await self._started()
        return self._settings

    async def update_settings(self, changes: Mapping[str, object]) -> Settings:
        await self._started()
        async with self._settings_lock:
            updated = self._settings.updated(changes)
            if updated == self._settings:
                return self._settings
            if power_settings_changed(self._settings, updated):
                owner = (await self.conflicts()).power
                if owner is not None:
                    raise RuntimeError(f"{owner} sets the power, so ORIGAMI leaves it alone")
            # Sent before saving: a change the hardware did not take is not kept.
            await self._display.send_changed_lighting(self._settings, updated)
            if updated.saturation is not None and updated.saturation != self._settings.saturation:
                await self._display.send_saturation(updated.saturation)
            await self._gamepad.send(self._settings, updated)
            await self._fans.send(self._settings, updated)
            await self._gamepad.send_gyro(self._settings, updated)
            await asyncio.to_thread(self._settings_store.save, updated)
            log.info("Settings changed: %s", describe_changes(self._settings, updated))
            gave_up_tdp = self._settings.manage_tdp is True and updated.manage_tdp is not True
            clock_fix_on = self._settings.clock_fix is not True and updated.clock_fix is True
            gyro_changed = bool(self._settings.gyro_fix) != bool(updated.gyro_fix)
            self._settings = updated
            await self._follow_settings()
            if gyro_changed:
                # InputPlumber restarted for the axes and holds its own profile again.
                self._buttons.settle_keyboard()
            if clock_fix_on:
                # A clock that chrony slews right now is stepped without waiting for a sleep.
                await self._sound.watch_clock(updated)
            if gave_up_tdp:
                owner = (await self.conflicts()).power
                await asyncio.to_thread(self._power.give_back_tdp, owner)
            return self._settings

    async def preview_lighting(self, lighting: Lighting) -> None:
        """Show lighting on the rings without keeping it, while the user picks a colour.

        Applying keeps it through update_settings; cancelling sends the saved lighting back.
        """
        await self._started()
        await self._display.send_lighting(lighting)

    async def gyro(self) -> GyroState:
        """Whether the gyroscope's axes need ORIGAMI here, and what ORIGAMI has done about them."""
        return await self._gamepad.gyro_state()

    async def trigger_state(self) -> TriggerState:
        """Whether the triggers here have motors ORIGAMI can rumble."""
        return await self._gamepad.trigger_state()

    async def test_vibration(self, game: int | None = None) -> None:
        """Rumble the handles for a second, so the strength can be felt without a game.

        `game` is the game whose vibration the screen shows, its own while its profile is active;
        None for the general one.
        """
        await self._gamepad.test_vibration(lambda: self._settings, game)

    async def test_trigger_rumble(self, game: int | None = None) -> None:
        """Rumble the triggers at their level as a game's full rumble would: a second, or taps.

        `game` is the game whose vibration the screen shows; None for the general one.
        """
        await self._started()
        await self._gamepad.test_trigger_rumble(self._settings.trigger_rumble_for(game))

    async def paste(self) -> bool:
        """Press Ctrl+V for the paste key of Steam's on-screen keyboard, through InputPlumber.

        Steam's own Ctrl+V loses its Ctrl in gamescope and types a "v". False where InputPlumber
        has no keyboard for the controller (0.78 on SteamOS): Steam pastes its way then. Raise
        CommandError or TimeoutError when InputPlumber fails otherwise, so Steam tries its way too.
        """
        try:
            await asyncio.to_thread(press_keys, self._env.root, PASTE)
        except NoKeyboardError:
            return False
        return True

    async def saturation(self) -> int | None:
        """The saturation gamescope shows now, ORIGAMI's or not; None without gamescope."""
        return await self._display.saturation()

    async def restore_saturation(self) -> None:
        """Send the saved saturation again; the frontend calls it whenever Steam's interface loads.

        gamescope forgets the property when it restarts, Steam sets its own value as it starts, and
        within a tenth of a second of every resume the property is back at sRGB (watched on the
        console), so it is also sent after each resume.
        """
        await self._started()
        async with self._settings_lock:
            await self._restore_saturation()

    async def sound(self) -> SoundState:
        """Whether the speakers play, the filter runs and the clock fix applies, for the screen."""
        await self._started()
        return await self._sound.state()

    async def power(self) -> HeldPower:
        """The limits ORIGAMI holds now, for the Power screen."""
        return self._power.held()

    async def video_memory(self) -> VideoMemory | None:
        """The memory set apart for the graphics; None where ORIGAMI cannot set its size."""
        await self._started()
        return await self._video_memory.state()

    async def set_video_memory(self, size_gb: int) -> VideoMemory | None:
        """Set its size from the next start of the console on; 0 leaves it to the firmware."""
        await self._started()
        return await self._video_memory.write(size_gb)

    async def set_steam_tdp_limit(self, *, on: bool) -> None:
        """Steam's TDP slider was switched on or off; see PowerBlock.set_steam_tdp_limit."""
        await self._started()
        async with self._settings_lock:
            await self._power.set_steam_tdp_limit(self._settings, on=on)

    async def sharpness(self) -> SharpnessState:
        """How the sharpness stands in the running game and whose it is there, for the screen."""
        await self._started()
        return await self._sharpness.state()

    async def monitoring(self) -> MonitoringState:
        """Whether the user has a level 2 of the overlay of their own, for the screen."""
        await self._started()
        return await self._monitoring.state()

    async def storage(self) -> Storage:
        """The disk the user's home is on, for the Service tile and the Cleanup screen."""
        await self._started()
        return await asyncio.to_thread(self._cleanup.storage)

    async def scan_cleanup(self) -> CleanupScan:
        """What Steam's folders hold that can go, measured now."""
        await self._started()
        return await self._cleanup.scan()

    async def clean_up(self, keys: list[str]) -> Cleaned:
        """Remove the items of the last scan with these keys."""
        await self._started()
        return await self._cleanup.clean(keys)

    async def fsr4(self) -> Fsr4State:
        """What FSR 4 has to work with here, and what it does in the games that run."""
        await self._started()
        return await self._fsr4.state()

    async def scan_fsr4(self) -> Fsr4State:
        """The same, after looking anew for the games that can run FSR 4 and for the builds."""
        await self._started()
        return await self._fsr4.scan()

    async def fetch_fsr4_library(self) -> None:
        """Start fetching AMD's library from AMD's server; the state tells how it goes."""
        await self._started()
        self._fsr4.fetch_library()

    async def fetch_fsr4_build(self, release: Release) -> None:
        """Start fetching a release of GE-Proton from GitHub and unpacking it."""
        await self._started()
        self._fsr4.fetch_build(release)

    async def remove_fsr4_build(self, name: str) -> None:
        """Remove an older GE-Proton that ORIGAMI unpacked and no game runs."""
        await self._started()
        await self._fsr4.remove_build(name)

    async def fsr4_enabled(self, app_id: int, tool: str | None) -> None:
        """The frontend switched FSR 4 on in a game; `tool` is the build to give it back."""
        await self._started()
        self._fsr4.enabled(app_id, tool)

    async def fsr4_disabled(self, app_id: int) -> None:
        """The frontend switched FSR 4 off in a game and gave it its build back."""
        await self._started()
        await self._fsr4.disabled(app_id)

    async def set_game(self, app_id: int | None) -> None:
        """Steam runs this game now, or none: the power, the fans, the lighting, the vibration,
        the sound and the sharpness follow its own profiles."""
        await self._started()
        self._battery.set_game(app_id)
        async with self._settings_lock:
            await self._power.set_game(self._settings, app_id)
            await self._fans.set_game(self._settings, app_id)
            await self._display.set_game(self._settings, app_id)
            await self._gamepad.set_game(self._settings, app_id)
            await self._sound.set_game(self._settings, app_id)
            await self._sharpness.set_game(self._settings, app_id)
        await self._fsr4.set_game(app_id)

    async def game_starting(self, app_id: int, launch_options: str | None = None) -> None:
        """Steam launches this game: the sharpness is ready before the game loads its layers.

        `launch_options` are the game's own in Steam, None where the frontend could not read them.
        """
        await self._started()
        async with self._settings_lock:
            await self._sharpness.game_starting(self._settings, app_id, launch_options)

    async def game_started(self) -> None:
        """Steam started a game: it writes its own limits meanwhile, so ORIGAMI writes again."""
        self._power.game_started()

    async def changes(self) -> list[Change]:
        await self._started()
        return self._journal.entries()

    async def conflicts(self) -> Conflicts:
        return await asyncio.to_thread(self._read_conflicts)

    async def follow_owners(self) -> Conflicts:
        """The plugins that drive the hardware now; what one of them took or left follows at once.

        Plugins are installed, switched on and off and removed while ORIGAMI runs, and the frontend
        asks then. A part another plugin took is left to it; a part it left gets ORIGAMI's settings
        again, as at start.
        """
        await self._started()
        async with self._settings_lock:
            owners = await self.conflicts()
            if owners == self._owners:
                return owners
            self._owners = owners
            log.info("Other plugins drive now: %s", describe(owners))
            await self._follow_settings()
            await self._restore_controller("as plugins changed")
            await self._restore_saturation()
            return owners

    async def restore_all(self) -> Settings:
        """Give the system back as it was before ORIGAMI, as uninstalling does, and keep running.

        The settings drop all ORIGAMI drives (Settings.restored), so nothing comes back; its file
        goes and InputPlumber restarts with the stock axes. What could not be given back stays in
        the journal, so the screen still lists it.
        """
        await self._started()
        async with self._settings_lock:
            restored = self._settings.restored()
            await asyncio.to_thread(self._settings_store.save, restored)
            self._settings = restored
            # The keeper leaves the TDP and the boost from now on, and the fans go back.
            await self._follow_settings()
            await self._gamepad.close_rumble()
            owners = await self.conflicts()
            await asyncio.to_thread(self._power.give_back_tdp, owners.power)
            await asyncio.to_thread(self._power.give_back_boost, owners.boost)
            async with self._controller_lock:
                await asyncio.to_thread(self._give_back_controller, owners)
            await self._display.give_back_saturation(owners.saturation)
            try:
                await self._gamepad.set_gyro(on=False)
            except (CommandError, OSError, RuntimeError, TimeoutError) as error:
                log.warning("Gyroscope not given back: %s", error)
            log.info("Everything given back, %d changes left", len(self._journal.entries()))
            return self._settings

    def _read_conflicts(self) -> Conflicts:
        return read_conflicts(self._env.decky_home)

    def uninstall(self) -> None:
        """Give the system back as it was, when Decky removes the plugin; the settings stay.

        Decky also removes and installs the plugin to update it. Nothing here may wait (see stop),
        so InputPlumber is not restarted: it takes the stock axes when it starts next. The firmware
        gets its platform profile's own power back, and the CPU boost what it was before ORIGAMI,
        without ORIGAMI's cap;
        gamescope gets its saturation back through a blocking xprop, as the magnifier is switched
        off. What another plugin drives now stays as it set it. A part that fails is logged, and
        the rest is given back all the same.
        """
        owners = self._read_conflicts()
        self._gamepad.remove_gyro_fix()
        self._fans.give_back(owners.fans)
        self._power.give_back_tdp(owners.power)
        self._power.give_back_boost(owners.boost)
        self._power.give_back_cap(owners.boost)
        self._give_back_controller(owners)
        self._display.give_back_saturation_now(owners.saturation)
        self._sharpness.give_back()
        self._monitoring.give_back()
        self._sound.give_back()
        log.info("ORIGAMI uninstalled")

    def stop(self) -> None:
        """Cancel background work before Decky unloads the plugin, without waiting for it.

        Decky ends the process right after unloading, and while the unload waits, Decky 3.3.0's
        own socket listener spins on the closed socket and freezes the event loop, so a waiting
        unload never returns and Decky kills the plugin after 5 s. A vibration test still running
        is stopped right away, the rumble program leaves the controller, the magnifier goes
        off with the right stick given back to the game, and the Armoury Crate button gets
        the system's keyboard back. The buttons go last: they ask InputPlumber, and the
        rest is stopped by then if it is slow to answer.
        """
        self._after_resume.cancel()
        self._saturation_again.cancel()
        self._fans.stop()
        self._power.stop()
        self._battery.stop()
        self._gamepad.stop()
        self._overlay.stop()
        self._sound.stop()
        self._sharpness.stop()
        self._monitoring.stop()
        self._fsr4.stop()
        self._buttons.stop()
        log.info("ORIGAMI stopped")

    async def _follow_settings(self) -> None:
        settings = self._settings
        await self._power.follow(settings)
        await self._fans.follow(settings)
        await self._buttons.follow(settings)
        await self._overlay.follow(settings)
        await self._sound.follow(settings)
        await self._sharpness.follow(settings)
        await self._monitoring.follow(settings)
        # The controller forgets ORIGAMI's lighting and vibration in sleep, and may come back as
        # new devices without the rumble program; the saturation goes back to Steam's on resume,
        # and the clock comes back off where the hardware clock keeps local time.
        await self._after_resume.run_while(
            on=settings.lighting is not None
            or any(profile.active for profile in settings.game_lighting)
            or settings.vibration is not None
            or settings.trigger_rumble is not None
            or any(profile.active for profile in settings.game_vibration)
            or settings.saturation is not None
            or settings.clock_fix is True
        )

    def _give_back_controller(self, owners: Conflicts) -> None:
        """The rings and the handles' strength as they were before ORIGAMI; blocks briefly.

        A plugin that drives them now keeps them as it set them: only ORIGAMI's record goes.
        """
        self._display.give_back_lighting(owners.lighting)
        self._gamepad.give_back_vibration(owners.vibration)

    async def _restore_controller(self, when: str) -> None:
        """Send the saved lighting, vibration and rumble program again, at start and after sleep.

        What was sent is told in one line. Failures are only logged: the controller may be gone,
        or another plugin drives it now.
        """
        restored = ["lighting"] if await self._display.restore_lighting(self._settings) else []
        restored += await self._gamepad.restore(self._settings)
        if restored:
            log.info("Restored %s: %s", when, ", ".join(restored))

    async def _follow_resumes(self) -> None:
        async with aclosing(resumes()) as wakes:
            async for _ in wakes:
                await self._sound.watch_clock(self._settings)
                await asyncio.sleep(RESUME_SETTLE_SECONDS)
                # A change saved meanwhile is not overwritten by what was set before it.
                async with self._settings_lock:
                    await self._restore_controller("after sleep")
                    await self._restore_saturation()

    async def _restore_saturation(self) -> None:
        """Send the saved saturation, and keep trying a while when gamescope is not ready yet.

        Called with the settings lock held; the tries after the first run apart, without it.
        """
        self._saturation_again.cancel()
        if not await self._display.restore_saturation(self._settings, last_try=False):
            self._saturation_again.start()

    async def _saturation_retries(self) -> None:
        for attempt in range(1, SATURATION_TRIES + 1):
            await asyncio.sleep(SATURATION_RETRY_SECONDS)
            async with self._settings_lock:
                last_try = attempt == SATURATION_TRIES
                if await self._display.restore_saturation(self._settings, last_try=last_try):
                    return

    def _saturation_top(self) -> int:
        return max_percent(self._info.versions.os.id if self._info else None)

    async def _board(self) -> str | None:
        return (await self.info()).device.board

    def _board_now(self) -> str | None:
        return self._info.device.board if self._info else None

    async def _started(self) -> None:
        await self._ready.wait()
        if self._start_error is not None:
            raise RuntimeError("ORIGAMI failed to start, see the plugin log") from self._start_error
