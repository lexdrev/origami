# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Gamepad tile: the handles' vibration strength, the trigger rumble and the gyroscope; the
running game's own vibration instead while it has a profile."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from origami import inputplumber
from origami.blocks import Context
from origami.controller import gamepad_over_xpad
from origami.decky_plugins import Conflicts
from origami.gyro import GyroState, read_gyro_state, remove_fix, restart_inputplumber, write_fix
from origami.proc import CommandError
from origami.rumble import Attach, RumbleProgram, RumbleSettings
from origami.settings import Settings
from origami.triggers import (
    TAP_GAP_SECONDS,
    TAP_SECONDS,
    TAPS_IN_TEST,
    TriggerRumble,
    TriggerState,
    read_trigger_state,
    start_trigger_pulse,
)
from origami.vibration import (
    GRIP_AT_GAME_FULL,
    PULSE_SECONDS,
    XPAD_PULSE_STRENGTH,
    Vibration,
    apply_vibration,
    original_vibration,
    read_driver_strength,
    start_pulse,
    stop_rumble,
)

log = logging.getLogger(__name__)


class GamepadBlock:
    """Sends the vibration and the rumble program to the controller, and fixes the gyroscope.

    The display block talks to the controller's MCU too, so reports to it are sent under the
    shared `controller_lock`. `board` names the console's board once ORIGAMI has started.
    """

    def __init__(
        self,
        context: Context,
        controller_lock: asyncio.Lock,
        *,
        program: Path,
        attach_bpf: Attach,
        board: Callable[[], Awaitable[str | None]],
    ) -> None:
        self._context = context
        self._controller_lock = controller_lock
        self._board = board
        self._rumble = RumbleProgram(context.root, program, attach_bpf)
        self._game: int | None = None
        """The game Steam runs now, whose own vibration applies while it has an active profile."""
        self._pulsing = False
        self._pulse_device: str | None = None
        """InputPlumber's device a test pulse went through, where the gamepad is an Xbox 360 one."""

    async def send(self, before: Settings, after: Settings) -> None:
        """Send a changed vibration strength and rumble program before the settings keep them.

        Only what applies now is sent: the running game's own while it has an active profile, else
        the general. The vibration of a game that does not run waits for it. When the change is
        the game's profile going on or off, what another plugin drives is left to that plugin.
        """
        game = self._game
        vibration, triggers = after.vibration_for(game), after.trigger_rumble_for(game)
        vibration_changed = vibration != before.vibration_for(game)
        triggers_changed = triggers != before.trigger_rumble_for(game)
        if not vibration_changed and not triggers_changed:
            return
        switched = (before.own_vibration(game) is None) != (after.own_vibration(game) is None)
        owners = await self._context.conflicts()
        if vibration_changed and not (switched and owners.vibration is not None):
            await self._show_vibration(vibration)
        if await self._over_xpad():
            return
        if switched and _triggers_taken(owners, triggers):
            await asyncio.to_thread(self._rumble.close)
            return
        try:
            await self._send_rumble(vibration, triggers)
        except (OSError, RuntimeError) as error:
            # The grips' lift is extra: their strength has reached the MCU already.
            if triggers_changed:
                raise
            log.warning("Grips not lifted: %s", error)

    async def send_gyro(self, before: Settings, after: Settings) -> None:
        # Unset and off are the same axes: switching off a fix never set changes nothing.
        if bool(after.gyro_fix) != bool(before.gyro_fix):
            await self.set_gyro(on=bool(after.gyro_fix))

    async def set_game(self, settings: Settings, app_id: int | None) -> None:
        """Steam runs this game now, or none: the handles and the triggers rumble as the game's own
        profile has them, if it has one.

        Failures are only logged; what another plugin drives is left to it, without a word.
        """
        if app_id == self._game:
            return
        was = settings.vibration_for(self._game), settings.trigger_rumble_for(self._game)
        self._game = app_id
        vibration, triggers = settings.vibration_for(app_id), settings.trigger_rumble_for(app_id)
        if (vibration, triggers) == was:
            return
        try:
            await self._rumble_as(vibration, triggers)
        except (OSError, RuntimeError) as error:
            log.warning("Vibration not changed for the game: %s", error)
            return
        own = settings.own_vibration(app_id) is not None
        log.info("Vibration: %s", f"the profile of game {app_id}" if own else "general again")

    async def restore(self, settings: Settings) -> list[str]:
        """Send the vibration and the rumble program that apply again, at start and after sleep.

        Return what was sent. Failures are only logged, as the controller may be gone; what another
        plugin drives is left to it without a word.
        """
        owners = await self._context.conflicts()
        restored: list[str] = []
        vibration = settings.vibration_for(self._game)
        triggers = settings.trigger_rumble_for(self._game)
        if vibration is not None and owners.vibration is None:
            try:
                await self._send_vibration(vibration)
                restored.append("vibration")
            except (OSError, RuntimeError) as error:
                log.warning("Vibration not restored: %s", error)
        wants_program = vibration is not None or triggers is not None
        if wants_program and not await self._over_xpad():
            if _triggers_taken(owners, triggers):
                await asyncio.to_thread(self._rumble.close)
                return restored
            try:
                await self._send_rumble(vibration, triggers)
                restored.append("rumble program")
            except (OSError, RuntimeError) as error:
                log.warning("Rumble program not restored: %s", error)
        return restored

    def give_back_vibration(self, owner: str | None) -> None:
        """The handles' strength as it was before ORIGAMI; blocks briefly.

        A plugin that sets it now keeps it as it set it: only ORIGAMI's record goes.
        """
        journal = self._context.journal
        if not journal.recorded("gamepad", "vibration"):
            return
        original = original_vibration(journal.original("gamepad", "vibration"))
        try:
            if owner is None:
                apply_vibration(self._context.root, original)
            journal.forget("gamepad", "vibration")
        except OSError as error:
            log.warning("Vibration strength not given back: %s", error)

    async def close_rumble(self) -> None:
        """Take the rumble program off the controller: games rumble as before ORIGAMI."""
        await asyncio.to_thread(self._rumble.close)

    async def gyro_state(self) -> GyroState:
        """Whether the gyroscope's axes need ORIGAMI here, and what ORIGAMI has done about them."""
        board = await self._board()
        return await asyncio.to_thread(read_gyro_state, self._context.root, board)

    async def trigger_state(self) -> TriggerState:
        """Whether the triggers here have motors ORIGAMI can rumble."""
        board = await self._board()
        return await asyncio.to_thread(read_trigger_state, self._context.root, board)

    async def set_gyro(self, *, on: bool) -> None:
        """Make the gyroscope's axes follow the setting; InputPlumber restarts for a new file."""
        journal, root = self._context.journal, self._context.root
        state = await self.gyro_state()
        match on, state:
            case True, GyroState.WRONG | GyroState.OUTDATED:
                await asyncio.to_thread(journal.record, "gamepad", "gyro", None)
                await asyncio.to_thread(write_fix, root)
            case False, GyroState.FIXED | GyroState.OUTDATED:
                await asyncio.to_thread(remove_fix, root)
                await asyncio.to_thread(journal.forget, "gamepad", "gyro")
            case _, GyroState.FIXED_IN_SYSTEM:
                # A file made for an older InputPlumber would hide the axes this one ships.
                if not await asyncio.to_thread(remove_fix, root):
                    return
                await asyncio.to_thread(journal.forget, "gamepad", "gyro")
                log.info("Gyroscope fix removed: InputPlumber has axes of its own now")
            case True, GyroState.FIXED:
                return
            case True, _:
                raise RuntimeError(f"ORIGAMI cannot fix the gyroscope here ({state})")
            case _:
                return
        await restart_inputplumber()

    async def restore_gyro(self, settings: Settings) -> None:
        """Keep the axes as set: InputPlumber may have been updated, or the file may be gone."""
        try:
            await self.set_gyro(on=bool(settings.gyro_fix))
        except (CommandError, OSError, RuntimeError, TimeoutError) as error:
            log.warning("Gyroscope not restored: %s", error)

    def remove_gyro_fix(self) -> None:
        """Remove ORIGAMI's axes for uninstall; InputPlumber takes the stock ones when it starts."""
        try:
            if remove_fix(self._context.root):
                self._context.journal.forget("gamepad", "gyro")
        except OSError as error:
            log.warning("Gyroscope fix not removed: %s", error)

    async def test_vibration(self, settings: Callable[[], Settings], game: int | None) -> None:
        """Rumble the handles for a second, so the strength can be felt without a game.

        `game` is the game whose vibration the screen shows. While that is not what the controller
        has now, as with a profile opened while its game does not run, the controller takes it
        for the pulse and gets back what `settings` have for it by then.

        The controller keeps a rumble until it is told to stop, so the pulse always ends with a
        stop, also when the call is cancelled or the plugin unloads. A press during it is ignored.
        The rumble program would rumble the triggers with the handles, so they keep still meanwhile.
        Where the gamepad is a separate Xbox 360 controller, the pulse goes through InputPlumber.
        """
        if self._pulsing:
            return
        device = None
        if await self._over_xpad():
            device = await asyncio.to_thread(inputplumber.builtin_device, self._context.root)
        if self._pulsing:  # pressed again while InputPlumber answered
            return
        self._pulsing = True
        self._pulse_device = device
        shown = settings().vibration_for(game)
        lent = shown is not None and shown != settings().vibration_for(self._game)
        log.info(
            "Vibration test%s%s",
            f" of game {game}" if lent else "",
            "" if device is None else " through InputPlumber",
        )
        try:
            if lent:
                await self._rumble_as(shown, settings().trigger_rumble_for(self._game))
            await asyncio.to_thread(self._start_handle_pulse)
            await asyncio.sleep(PULSE_SECONDS)
        finally:
            self._end_pulse()
            await asyncio.to_thread(self._rumble.unmute)
            if lent:
                now = settings()
                await self._rumble_as(
                    now.vibration_for(self._game), now.trigger_rumble_for(self._game)
                )

    async def test_trigger_rumble(self, trigger_rumble: TriggerRumble | None) -> None:
        """Rumble the triggers at their level as a game's full rumble would: a second, or taps."""
        if self._pulsing or trigger_rumble is None or not trigger_rumble.enabled:
            return
        root = self._context.root
        self._pulsing = True
        log.info("Trigger vibration test: %s", "taps" if trigger_rumble.taps else "a second")
        try:
            if trigger_rumble.taps:
                # Taps as a game's shots give them, not one long rumble.
                # The last tap ends with the test.
                for tap in range(TAPS_IN_TEST):
                    if tap:
                        await asyncio.to_thread(stop_rumble, root)
                        await asyncio.sleep(TAP_GAP_SECONDS)
                    await asyncio.to_thread(start_trigger_pulse, root, trigger_rumble)
                    await asyncio.sleep(TAP_SECONDS)
            else:
                await asyncio.to_thread(start_trigger_pulse, root, trigger_rumble)
                await asyncio.sleep(PULSE_SECONDS)
        finally:
            self._end_pulse()

    def stop(self) -> None:
        """Stop a vibration test at once and take the rumble program off the controller."""
        self._end_pulse()
        self._rumble.close()

    async def _send_vibration(self, vibration: Vibration) -> None:
        owner = (await self._context.conflicts()).vibration
        if owner is not None:
            raise RuntimeError(f"{owner} sets the vibration strength, so ORIGAMI leaves it alone")
        async with self._controller_lock:
            await asyncio.to_thread(self._record_vibration)
            await asyncio.to_thread(apply_vibration, self._context.root, vibration)

    async def _rumble_as(self, vibration: Vibration | None, triggers: TriggerRumble | None) -> None:
        """Have the controller rumble like this; raise OSError when the strength does not reach it.

        None for the strength is the controller's own, as before ORIGAMI: it comes when a game's
        own vibration ends and the general one was never set. What another plugin drives is left
        to it. The rumble program is extra, so its failure is only logged.
        """
        owners = await self._context.conflicts()
        if owners.vibration is None:
            await self._show_vibration(vibration)
        if await self._over_xpad():
            return
        if _triggers_taken(owners, triggers):
            await asyncio.to_thread(self._rumble.close)
            return
        try:
            await self._send_rumble(vibration, triggers)
        except (OSError, RuntimeError) as error:
            log.warning("Rumble program not changed: %s", error)

    async def _show_vibration(self, vibration: Vibration | None) -> None:
        """Send the strength to the handles; None gives them back as they were before ORIGAMI."""
        if vibration is not None:
            await self._send_vibration(vibration)
            return
        owner = (await self._context.conflicts()).vibration
        async with self._controller_lock:
            await asyncio.to_thread(self.give_back_vibration, owner)

    async def _send_rumble(
        self, vibration: Vibration | None, triggers: TriggerRumble | None
    ) -> None:
        """Have the rumble program fill the triggers as chosen and lift the grips ORIGAMI drives.

        The grips are lifted only under ORIGAMI's own strength: with another plugin setting it, or
        before the user sets one, games rumble the grips as before.
        """
        owners = await self._context.conflicts()
        trigger_rumble = triggers or TriggerRumble()
        own_grips = vibration is not None and vibration.enabled and owners.vibration is None
        rumble = RumbleSettings(
            *trigger_rumble.strengths(),
            grips=GRIP_AT_GAME_FULL if own_grips else 0,
            taps=trigger_rumble.enabled and trigger_rumble.taps,
        )
        async with self._controller_lock:
            if _triggers_taken(owners, triggers):
                await asyncio.to_thread(self._rumble.close)
                raise RuntimeError(
                    f"{owners.triggers} rumbles the triggers, so ORIGAMI leaves them alone"
                )
            await asyncio.to_thread(self._rumble.apply, rumble)

    def _record_vibration(self) -> None:
        journal = self._context.journal
        if journal.recorded("gamepad", "vibration"):
            return
        # The MCU cannot be asked, so the original is what the driver last took.
        strength = read_driver_strength(self._context.root)
        journal.record("gamepad", "vibration", None if strength is None else list(strength))

    async def _over_xpad(self) -> bool:
        return await asyncio.to_thread(gamepad_over_xpad, self._context.root)

    def _start_handle_pulse(self) -> None:
        if self._pulse_device is not None:
            inputplumber.start_rumble(self._pulse_device, XPAD_PULSE_STRENGTH)
            return
        self._rumble.mute_triggers()
        start_pulse(self._context.root)

    def _end_pulse(self) -> None:
        # Sent at once, without awaiting: an await could be cut short and leave the motors running.
        if not self._pulsing:
            return
        self._pulsing = False
        device, self._pulse_device = self._pulse_device, None
        try:
            if device is not None:
                inputplumber.stop_rumble(device)
            else:
                stop_rumble(self._context.root)
        except (CommandError, OSError, TimeoutError) as error:
            log.warning("Vibration test not stopped: %s", error)


def _triggers_taken(owners: Conflicts, triggers: TriggerRumble | None) -> bool:
    """Another plugin's program rumbles the triggers, and ORIGAMI's would rumble them as well."""
    return owners.triggers is not None and (triggers or TriggerRumble()).enabled
