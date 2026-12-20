# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Steam's screen magnifier, kept on until switched off and moved with the right stick.

Steam magnifies the screen only while Steam + L1 is held: it sets STEAM_SCREEN_MAGNIFICATION on
gamescope's root window to 1.5x and back to 1x on release (measured on the console 2026-10-27).
gamescope magnifies around the mouse pointer, which Steam moves with the right stick meanwhile; a
game gets that motion too and turns its camera (watched 2026-10-28). ORIGAMI sets the property
itself, so one press switches the magnifier on and the next off, and while it is on, the built-in
controller's InputPlumber profile has the right stick move the mouse.

The magnifier starts in the middle of the game: ORIGAMI puts the pointer there first. Left
alone, a game's hidden pointer stays where the stick last pushed it, a corner as often as not:
gamescope puts it in the middle only where Steam's windows share a display with others, and
games have a display of their own (gamescope 3.17.0; watched on the console 2026-12-17).

The calls block: the plugin runs them in a thread, and switches the magnifier off as it unloads,
when nothing can be awaited.
"""

import logging
import threading
from pathlib import Path

from origami.gamescope import (
    DISPLAY,
    center_pointer_blocking,
    pointer_display_blocking,
    write_cardinal_blocking,
)
from origami.inputplumber import (
    Profile,
    builtin_device,
    current_profile,
    load_profile,
    load_profile_text,
    profile_path,
)
from origami.proc import CommandError

log = logging.getLogger(__name__)

ATOM = "STEAM_SCREEN_MAGNIFICATION"
UNMAGNIFIED = 65535
"""1x; the property counts in 65535ths."""
MAGNIFIED = 98302
"""1.5x, what Steam sets."""
STICK_SPEED = 2000
"""Pointer pixels a second at full tilt; Steam's 4500 (230 px in 50 ms) is too fast to aim."""
STICK_AS_MOUSE = f"""- name: Right stick as the mouse (ORIGAMI magnifier)
  source_event:
    gamepad:
      axis:
        name: RightStick
  target_events:
  - mouse:
      motion:
        speed_pps: {STICK_SPEED}
"""


def with_stick_as_mouse(profile: str) -> str:
    """The profile with the right stick moving the mouse.

    InputPlumber writes the mapping last, as its DeviceProfile declares it, and `[]` when it is
    empty. Raise ValueError for a profile laid out otherwise.
    """
    text = profile.rstrip("\n")
    if text.endswith("\nmapping: []"):
        text = text.removesuffix(" []")
    keys = [line for line in text.splitlines() if line[:1].isalpha()]
    if not keys or keys[-1] != "mapping:":
        raise ValueError("InputPlumber's profile does not end with its mapping")
    return f"{text}\n{STICK_AS_MOUSE}"


class Magnifier:
    """`lock` is held through every switch; whatever else changes the profile shares it."""

    def __init__(self, root: Path, lock: threading.Lock | None = None) -> None:
        self._root = root
        self._lock = lock or threading.Lock()
        self._on = False
        self._before: Profile | None = None
        """The profile from before the right stick became the mouse; None while it is not."""

    def toggle(self) -> bool:
        """Switch the magnifier on or off; return whether it is on now.

        Raise CommandError or TimeoutError when gamescope or InputPlumber cannot be reached, and
        ValueError for a profile the stick cannot be added to. The pointer goes to the middle
        and the screen is magnified before the stick is given to the mouse: without gamescope
        nothing changes, and a press switches off whatever was switched on.
        """
        with self._lock:
            if self._on:
                self._switch_off()
                return False
            self._aim()
            write_cardinal_blocking(self._root, ATOM, MAGNIFIED)
            self._on = True
            before = current_profile(builtin_device(self._root))
            load_profile_text(before.device, with_stick_as_mouse(before.text))
            self._before = before
            return True

    def close(self) -> None:
        """Switch ORIGAMI's magnifier off, if it is on."""
        with self._lock:
            if self._on:
                self._switch_off()

    def _aim(self) -> None:
        """Put a game's pointer in the middle of its window, where the magnifier then starts."""
        display = pointer_display_blocking(self._root)
        if display is None or display == DISPLAY:
            # Steam's own interface has the pointer, and a pointer moved there would point at
            # what is under it.
            return
        try:
            center_pointer_blocking(self._root, display)
        except (CommandError, TimeoutError) as error:
            # A system without Python or its X libraries: the magnifier works all the same,
            # from wherever the pointer is.
            log.warning("Pointer not put in the middle for the magnifier: %s", error)

    def _switch_off(self) -> None:
        before, self._before, self._on = self._before, None, False
        try:
            # A profile loaded from text has no path. One with a path was loaded meanwhile, as
            # OpenGamepadUI does for a game that starts, and stays.
            if before is not None and not profile_path(before.device):
                load_profile(before)
        finally:
            write_cardinal_blocking(self._root, ATOM, UNMAGNIFIED)
