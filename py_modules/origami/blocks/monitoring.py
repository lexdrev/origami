# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Overlay tile: the user's own monitoring in place of level 2 of Steam's overlay."""

import asyncio
import contextlib
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from origami.blocks import Context
from origami.monitoring import (
    Monitoring,
    given_back,
    own_preset,
    preset_text,
    users_file,
    users_monitoring,
    with_preset,
    with_scale,
    without_scale,
)
from origami.proc import CommandError
from origami.settings import Settings
from origami.tasks import BackgroundTask
from origami.userfiles import Runner, UserFiles

log = logging.getLogger(__name__)

MANGOAPP = Path("usr/bin/mangoapp")
"""The program that draws Steam's overlay in a game session."""
CONFIG_FILE = b"MANGOHUD_CONFIGFILE="
"""In mangoapp's environment: the file Steam writes the level into, which mangoapp watches."""
PRESETS = Path(".config/MangoHud/presets.conf")
JOURNAL = ("monitoring", "presets")
"""The file in the journal of changes while ORIGAMI's section is in it; the original is the whole
file from before, None when there was none."""
TIMEOUT_SECONDS = 5.0
PAUSE_SECONDS = 0.7
"""How long the choice stays as it is before the overlay reads it: longer than between two steps of
a block moved with the D-pad."""
COLUMNS_SECONDS = 0.6
"""mangoapp looks at its file every 0.1 s and waits as long before it reads it."""
GIVE_BACK_SECONDS = 1.0
"""Decky ends a plugin 5 s into its removal, and the sound's filter may take 3 s of them."""


@dataclass(frozen=True, slots=True)
class MonitoringState:
    """What the Overlay screen shows besides the settings."""

    found: Monitoring | None
    """A level 2 the user has of their own, as ORIGAMI's blocks; None while ORIGAMI's is there."""
    failed: bool
    """The file did not take what was last chosen."""


class MonitoringBlock:
    """Keeps ORIGAMI's section in the user's presets.conf while the monitoring is on.

    The section stays when ORIGAMI stops: it is a plain setting of MangoHud's that needs no
    plugin to work, and taking it away with every restart of Decky would show Steam's own level
    in between. It goes when the monitoring is switched off and when ORIGAMI is removed.
    """

    def __init__(self, context: Context, *, home: Path, runner: Runner | None = None) -> None:
        self._context = context
        self._home = home
        self._user_files = UserFiles(home, runner)
        self._followed: tuple[Monitoring | None, str | None] | None = None
        """The monitoring and the other plugin that writes the file, as they were last done."""
        self._failed = False
        self._size: int | None = None
        """The height of the text in ORIGAMI's section, once this run has written it."""
        self._drawn_size: int | None = None
        """The height the overlay last counted its columns for."""
        self._rereading = BackgroundTask("origami-monitoring", self._reread)
        self._lock = asyncio.Lock()
        self._files = threading.Lock()

    def supported(self) -> bool:
        """Steam's overlay is MangoHud's here, and the user has a home."""
        return (self._context.root / MANGOAPP).is_file() and self._home.is_dir()

    async def follow(self, settings: Settings) -> None:
        """Write ORIGAMI's section for these settings, or put the user's own file back."""
        monitoring = settings.monitoring
        wanted = monitoring if monitoring is not None and monitoring.enabled else None
        async with self._lock:
            owner = None if wanted is None else (await self._context.conflicts()).monitoring
            if self._followed == (wanted, owner):
                return
            # Tried anew with the next change where this one fails.
            self._followed = None
            try:
                changed = await asyncio.to_thread(self._set, wanted, owner)
            except (CommandError, TimeoutError, OSError) as error:
                # Without an entry nothing of ORIGAMI's is known to be in the file.
                self._failed = wanted is not None or self._context.journal.recorded(*JOURNAL)
                done = "taken away" if wanted is None else "set"
                log.warning("Monitoring not %s: %s", done, error)
                return
            self._followed, self._failed = (wanted, owner), False
            if changed:
                self._rereading.cancel()
                self._rereading.start()

    async def state(self) -> MonitoringState:
        """Whether the user has a level 2 of their own, for the screen."""
        try:
            _, text = await asyncio.to_thread(self._presets, TIMEOUT_SECONDS)
        except (CommandError, TimeoutError, OSError) as error:
            log.warning("The user's levels of the overlay are not readable: %s", error)
            return MonitoringState(found=None, failed=self._failed)
        found = None if text is None or own_preset(text) else users_monitoring(text)
        return MonitoringState(found=found, failed=self._failed)

    def give_back(self) -> None:
        """Put the user's own file back, without waiting long."""
        try:
            with self._files:
                if self._take_away(GIVE_BACK_SECONDS):
                    self._reload(GIVE_BACK_SECONDS)
        except (CommandError, TimeoutError, OSError) as error:
            log.warning("Monitoring not taken away: %s", error)

    def stop(self) -> None:
        self._rereading.cancel()

    def _set(self, wanted: Monitoring | None, owner: str | None) -> bool:
        """Bring the file to what is wanted; whether that changed it."""
        # One at a time, also when the task that asked before was cancelled while its thread ran.
        with self._files:
            if wanted is None:
                return self._take_away(TIMEOUT_SECONDS)
            if owner is None:
                return self._put(wanted)
            return self._leave_to_another()

    def _put(self, monitoring: Monitoring) -> bool:
        journal = self._context.journal
        path, current = self._presets(TIMEOUT_SECONDS)
        if users_file(current):
            # The user's file, or one they wrote over ORIGAMI's: it is the one to put back.
            journal.forget(*JOURNAL)
            journal.record(*JOURNAL, current)
        elif not journal.recorded(*JOURNAL):
            known = given_back(current, None) if current and own_preset(current) else current
            journal.record(*JOURNAL, known)
        # A file gone or emptied meanwhile starts from the one the journal keeps.
        base = current if current is not None and current.strip() else self._original()
        text = with_preset(base or "", preset_text(monitoring))
        if text == current:
            return False
        self._user_files.write(path, text, TIMEOUT_SECONDS)
        self._size = monitoring.size
        log.info("Monitoring written: %s", monitoring.describe())
        return True

    def _take_away(self, timeout: float) -> bool:
        """Put the file back as it was. One somebody wrote over ORIGAMI's is their own and stays; a
        section of ORIGAMI's the journal does not know goes too, as another plugin may have kept it.
        """
        journal = self._context.journal
        path, current = self._presets(timeout)
        ours = own_preset(current or "")
        if journal.recorded(*JOURNAL):
            ours = not users_file(current)
        changed = ours and self._restore(path, current, timeout)
        journal.forget(*JOURNAL)
        return changed

    def _leave_to_another(self) -> bool:
        """Another plugin writes the file now. Where it already has, the journal keeps the user's:
        the plugin may put ORIGAMI's section back as it goes."""
        journal = self._context.journal
        if not journal.recorded(*JOURNAL):
            return False
        path, current = self._presets(TIMEOUT_SECONDS)
        if not own_preset(current or ""):
            return False
        changed = self._restore(path, current, TIMEOUT_SECONDS)
        journal.forget(*JOURNAL)
        return changed

    def _restore(self, path: Path, current: str | None, timeout: float) -> bool:
        """Write the file without ORIGAMI's section, or remove it; whether that changed it."""
        back = given_back(current or "", self._original())
        if back == current:
            return False
        if back is None:
            self._user_files.remove(path, timeout=timeout)
            # The folder came with the file unless something else is in it.
            with contextlib.suppress(CommandError):
                self._user_files.run("rmdir", str(path.parent), timeout=timeout)
        else:
            self._user_files.write(path, back, timeout)
        self._size = self._drawn_size = None
        log.info("Monitoring taken away: level 2 is the user's or Steam's again")
        return True

    def _original(self) -> str | None:
        """The file from before ORIGAMI, as the journal keeps it."""
        journal = self._context.journal
        original = journal.original(*JOURNAL) if journal.recorded(*JOURNAL) else None
        return original if isinstance(original, str) else None

    async def _reread(self) -> None:
        """Have the overlay read its levels anew once the changes have paused: it starts its
        averages over each time."""
        await asyncio.sleep(PAUSE_SECONDS)
        if self._size == self._drawn_size:
            await asyncio.to_thread(self._reload, TIMEOUT_SECONDS)
            return
        size, self._drawn_size = self._size, None
        try:
            # The font of the new size first, and the columns counted for it after that.
            await asyncio.to_thread(self._rescale, without_scale)
            await asyncio.sleep(COLUMNS_SECONDS)
            await asyncio.to_thread(self._rescale, with_scale)
        except (CommandError, TimeoutError, OSError) as error:
            log.warning("Monitoring not drawn for the new size: %s", error)
            return
        self._drawn_size = size

    def _rescale(self, scaled: Callable[[str], str]) -> None:
        """Change the scale of ORIGAMI's section, and have the overlay read it."""
        with self._files:
            path, text = self._presets(TIMEOUT_SECONDS)
            if text is not None and own_preset(text):
                self._user_files.write(path, scaled(text), TIMEOUT_SECONDS)
                self._reload(TIMEOUT_SECONDS)

    def _reload(self, timeout: float) -> None:
        """Have the overlay read its levels anew, as when Steam changes the level: mangoapp watches
        Steam's file, and its first byte written over itself is a change.

        MangoHud's own way, mangohudctl, ends mangoapp 0.8.4 now and then: the order clears the
        buffer a frame's message is being read from, and the overlay's window gets a size of 0.
        """
        steams = self._steams_file()
        if steams is None:
            return
        same = (f"if={steams}", f"of={steams}", "bs=1", "count=1", "conv=notrunc,nocreat")
        try:
            self._user_files.run("dd", *same, "status=none", timeout=timeout)
        except (CommandError, TimeoutError, OSError) as error:
            log.info("The overlay reads its levels as Steam's level changes: %s", error)

    def _steams_file(self) -> str | None:
        """The file mangoapp watches; None while it does not run, as it reads it at its start."""
        for name in (self._context.root / "proc").glob("[0-9]*/comm"):
            try:
                if name.read_bytes().strip() != MANGOAPP.name.encode():
                    continue
                variables = (name.parent / "environ").read_bytes().split(b"\0")
            except OSError:
                # The process ended meanwhile.
                continue
            for item in variables:
                if item.startswith(CONFIG_FILE):
                    return os.fsdecode(item.removeprefix(CONFIG_FILE))
        return None

    def _presets(self, timeout: float) -> tuple[Path, str | None]:
        """The user's file, or the one their link leads to, and its text; None where it is not."""
        path = (self._home / PRESETS).resolve()
        return path, self._user_files.read(path, timeout) if os.path.lexists(path) else None
