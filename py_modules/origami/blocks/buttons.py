# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The buttons ORIGAMI drives on the Gamepad screen: the Armoury Crate button and QAM assist.

Their presses are read from the controller (origami.buttons) while a setting needs them. The
system's own keyboard stays off the Armoury Crate button while ORIGAMI has an action for its
short press (origami.stock_keyboard).
"""

import asyncio
import logging
import threading
from collections.abc import Callable
from contextlib import aclosing

from origami.blocks import Context, Emit
from origami.buttons import Button, ButtonAction, button_presses, layout_for
from origami.inputplumber import Chord, press_chord
from origami.magnifier import Magnifier
from origami.proc import CommandError
from origami.settings import Settings
from origami.steam_buttons import read_steam_buttons
from origami.stock_keyboard import StockKeyboard
from origami.tasks import BackgroundTask

log = logging.getLogger(__name__)

KEYBOARD_RETRY_SECONDS = 3.0
KEYBOARD_TRIES = 10
"""InputPlumber may not answer yet: it starts beside the plugin, and restarts for the
gyroscope's axes."""
ARMOURY_CRATE_BUTTONS = frozenset({Button.ARMOURY_CRATE, Button.ARMOURY_CRATE_HOLD})

QAM_PRESSED = "qam_pressed"
"""Event sent to the frontend on every press of the quick access button while QAM assist is on."""
BUTTON_ACTION = "button_action"
"""Event sent to the frontend with the action of a button ORIGAMI drives, on every press of it."""

CHORDS = {
    ButtonAction.SCREENSHOT: Chord.SCREENSHOT,
    ButtonAction.KEYBOARD: Chord.KEYBOARD,
    ButtonAction.L4: Chord.L4,
    ButtonAction.L5: Chord.L5,
    ButtonAction.R4: Chord.R4,
    ButtonAction.R5: Chord.R5,
}
"""Actions that are buttons Steam knows, which ORIGAMI presses through InputPlumber."""


def driven_buttons(settings: Settings) -> frozenset[Button]:
    """The buttons whose presses ORIGAMI needs with these settings."""
    driven = {
        Button.QUICK_ACCESS: settings.qam_assist is True,
        Button.ARMOURY_CRATE: settings.armoury_crate not in {None, ButtonAction.NONE},
        Button.ARMOURY_CRATE_HOLD: settings.armoury_crate_hold not in {None, ButtonAction.NONE},
    }
    return frozenset(button for button, needed in driven.items() if needed)


class ButtonsBlock:
    """Reads the presses the settings need and carries out their actions.

    The backend does what it can itself (Steam's chords, the magnifier) and has the frontend do
    the rest in Steam's interface through events. `board` names the console's board, or None.
    """

    def __init__(self, context: Context, *, emit: Emit, board: Callable[[], str | None]) -> None:
        self._root = context.root
        self._emit = emit
        self._board = board
        # Both change the profile InputPlumber holds for the controller, one at a time.
        profile = threading.Lock()
        self._magnifier = Magnifier(context.root, profile)
        self._keyboard = StockKeyboard(context.root, profile)
        self._settings = Settings()
        self._read: frozenset[Button] = frozenset()
        self._reader = BackgroundTask("origami-buttons", self._forward)
        self._settling = BackgroundTask("origami-stock-keyboard", self._settle)

    async def follow(self, settings: Settings) -> None:
        self._settings = settings
        buttons = driven_buttons(settings) & layout_for(self._board()).buttons
        silent = Button.ARMOURY_CRATE in buttons
        changed = silent != (Button.ARMOURY_CRATE in self._read)
        if buttons != self._read:
            # The reader opens only the interfaces its buttons come from.
            await self._reader.stop()
            self._read = buttons
        await self._reader.run_while(on=bool(buttons))
        if changed:
            self._keyboard.want(silent=silent)
            self.settle_keyboard()

    def settle_keyboard(self) -> None:
        """Look at the profile InputPlumber holds now and mend it, in the background.

        Also for when InputPlumber has restarted and holds its own profile again.
        """
        self._settling.cancel()
        self._settling.start()

    def stop(self) -> None:
        """Stop reading, switch the magnifier off, giving the game its right stick back, and
        give the system's keyboard back to the Armoury Crate button."""
        self._reader.cancel()
        self._settling.cancel()
        try:
            self._magnifier.close()
        except (CommandError, TimeoutError) as error:
            log.warning("Magnifier not switched off: %s", error)
        try:
            # After the magnifier: it loads the profile it found, which may be the silent one.
            self._keyboard.close()
        except (CommandError, TimeoutError) as error:
            log.warning("Steam's keyboard not given back to the upper left button: %s", error)

    async def _forward(self) -> None:
        presses = button_presses(self._root, self._read, layout=layout_for(self._board()))
        async with aclosing(presses):
            async for button in presses:
                match button:
                    case Button.QUICK_ACCESS:
                        # Steam misses some presses while a game runs (B16). The frontend sees
                        # whether Steam registered this one and opens the menu itself if not.
                        await self._emit(QAM_PRESSED)
                    case Button.ARMOURY_CRATE:
                        await self._act(self._settings.armoury_crate or ButtonAction.NONE)
                    case Button.ARMOURY_CRATE_HOLD:
                        await self._act_on_hold(
                            self._settings.armoury_crate_hold or ButtonAction.NONE
                        )
                if button in ARMOURY_CRATE_BUTTONS:
                    # InputPlumber loads its own profile again when it restarts, and the
                    # magnifier the one it found: the press that shows it also mends it.
                    self._settling.start()

    async def _settle(self) -> None:
        for attempt in range(1, KEYBOARD_TRIES + 1):
            try:
                await asyncio.to_thread(self._keyboard.settle)
            except (CommandError, TimeoutError) as error:
                if attempt == KEYBOARD_TRIES:
                    log.warning("Steam's keyboard on the upper left button not settled: %s", error)
                    return
                await asyncio.sleep(KEYBOARD_RETRY_SECONDS)
            else:
                return

    async def _act_on_hold(self, action: ButtonAction) -> None:
        # Chosen where the system sent nothing: with InputPlumber's map changed by an update,
        # Steam would get the button twice.
        given = await asyncio.to_thread(read_steam_buttons, self._root)
        if given.held is None or action.value != given.held.value:
            await self._act(action)

    async def _act(self, action: ButtonAction) -> None:
        """Do what the backend can do itself; have the frontend do the rest in Steam's interface."""
        chord = CHORDS.get(action)
        try:
            if chord is not None:
                await asyncio.to_thread(press_chord, self._root, chord)
            elif action is ButtonAction.MAGNIFIER:
                await asyncio.to_thread(self._magnifier.toggle)
            elif action is not ButtonAction.NONE:
                await self._emit(BUTTON_ACTION, action.value)
        except (CommandError, TimeoutError, ValueError) as error:
            log.warning("%s not done: %s", action.value, error)
