# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Steam's keyboard, which InputPlumber's own profile puts on the upper left button.

InputPlumber's capability map turns a short press of the button into its Keyboard button, and
the profile it loads by itself presses Steam + X for that: Steam shows its keyboard. With
OpenGamepadUI the button goes elsewhere, in a profile of its own, and nothing reaches Steam
(B17). SteamOS has the stock profile, so a press there showed the keyboard and brought the
action ORIGAMI has for the button as well (two owners, 2026-12-19).

While ORIGAMI has an action for the short press, the mapping presses nothing and carries a name
that tells it is ORIGAMI's doing; InputPlumber drops a press whose mapping has no target events
(translate_event, the same in 0.78.0 and 0.86.1). Only the profile InputPlumber holds in memory
changes: it loads its own again whenever it starts.

The calls block: the plugin runs them in a thread, and gives the keyboard back as it unloads,
when nothing can be awaited.
"""

import logging
import re
import threading
from pathlib import Path

from origami.inputplumber import (
    Profile,
    builtin_device,
    current_profile,
    load_profile,
    load_profile_text,
)

log = logging.getLogger(__name__)

STOCK_NAME = "Keyboard"
OWN_NAME = "Keyboard (ORIGAMI has the button)"

# The mapping as InputPlumber writes it in GetProfileYaml (serde_yaml 0.9 in 0.78.0 and 0.86.1;
# read on the console 2026-12-19).
_SOURCE = """  source_event:
    gamepad:
      button: Keyboard
"""
_STEAM_X = """  target_events:
  - gamepad:
      button: Guide
  - gamepad:
      button: North
"""
_NOTHING = "  target_events: []\n"
# A third target event would be indented as the two are: then it is another chord, left alone.
_PRESSING = re.compile(rf"^- name: .*\n{re.escape(_SOURCE + _STEAM_X)}(?! )", re.MULTILINE)
_EMPTIED = re.compile(
    rf"^- name: {re.escape(OWN_NAME)}\n{re.escape(_SOURCE + _NOTHING)}", re.MULTILINE
)


def without_steam_x(profile: str) -> str | None:
    """The profile with nothing on the Keyboard button; None unless it presses Steam + X there."""
    text, count = _PRESSING.subn(f"- name: {OWN_NAME}\n{_SOURCE}{_NOTHING}", profile)
    return text if count else None


def with_steam_x(profile: str) -> str | None:
    """The profile with Steam + X on the Keyboard button again; None unless ORIGAMI emptied it."""
    text, count = _EMPTIED.subn(f"- name: {STOCK_NAME}\n{_SOURCE}{_STEAM_X}", profile)
    return text if count else None


class StockKeyboard:
    """Keeps Steam's keyboard off the upper left button while ORIGAMI wants it silent.

    `lock` is held from a look at the profile until its change is loaded. The magnifier
    changes the same profile and shares the lock, so neither loads over the other.
    """

    def __init__(self, root: Path, lock: threading.Lock | None = None) -> None:
        self._root = root
        self._lock = lock or threading.Lock()
        self._silent = False
        self._closed = False
        self._emptied = False
        """ORIGAMI emptied the mapping since it started, or found it emptied. The magnifier may
        load such a profile again after the keyboard was given back, so this stays."""
        self._swap: tuple[Profile, Profile] | None = None
        """The profile ORIGAMI emptied the mapping in, and what it loaded in its place."""

    def want(self, *, silent: bool) -> None:
        """What the next `settle` brings about. Nothing is sent to InputPlumber yet."""
        self._silent = silent

    def settle(self) -> None:
        """Take the keyboard off the button, or give it back, as wanted when this runs.

        It looks at the profile InputPlumber holds now, so it also mends one loaded meanwhile.
        Raise CommandError or TimeoutError when InputPlumber cannot be reached.
        """
        with self._lock:
            if self._closed:
                return
            if self._silent:
                self._take_off()
            elif self._emptied:
                self._give_back()

    def close(self) -> None:
        """Give the keyboard back for good, if ORIGAMI took it off."""
        with self._lock:
            self._closed = True
            if self._emptied:
                self._give_back()

    def _take_off(self) -> None:
        current = current_profile(builtin_device(self._root))
        text = without_steam_x(current.text)
        if text is None:
            # Nothing to take off: another profile, as OpenGamepadUI's, or the mapping is
            # empty already, also from a run that did not unload.
            self._emptied = self._emptied or with_steam_x(current.text) is not None
            return
        load_profile_text(current.device, text)
        self._swap = (current, Profile(current.device, "", text))
        self._emptied = True
        log.info("Steam's keyboard taken off the upper left button")

    def _give_back(self) -> None:
        current = current_profile(builtin_device(self._root))
        text = with_steam_x(current.text)
        if text is not None:
            if self._swap is not None and current == self._swap[1]:
                # Still as ORIGAMI loaded it: the profile from before comes back whole,
                # from its file if it had one.
                load_profile(self._swap[0])
            else:
                load_profile_text(current.device, text)
            log.info("Steam's keyboard given back to the upper left button")
        self._swap = None
