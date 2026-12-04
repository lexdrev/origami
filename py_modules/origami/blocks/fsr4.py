# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Service tile's FSR 4: what the games need for it, and what it does in the one that runs."""

import asyncio
import logging
import os
import threading
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from origami.blocks import Context
from origami.fsr4 import (
    BOARDS,
    LIBRARY,
    LIBRARY_SIZE,
    TOOLS,
    Build,
    Game,
    Run,
    carried,
    clear_prefix,
    find_builds,
    find_games,
    library_ready,
    prefixes,
    read_build,
    runs,
    steam_started,
)
from origami.fsr4_fetch import (
    PIECE_SIZE,
    DamagedError,
    FetchError,
    Release,
    fetch_build,
    fetch_library,
)
from origami.proc import WITH_PARENT, CommandError, run_blocking
from origami.steamfiles import steam_folder
from origami.tasks import BackgroundTask

log = logging.getLogger(__name__)

FOLDER = "fsr4"
"""Where AMD's library lies in ORIGAMI's data: a folder every user reads, so a game can too."""
JOURNAL = "fsr4"
"""The games with FSR 4 in the journal of changes, each by its Steam app id. The original is the
Proton build the user had chosen for the game, None where the game ran Steam's own choice."""
PART = ".origami-part"
"""Where a build is unpacked, in Steam's folder of builds: Steam takes no build from a folder
without a manifest of its own."""
SPACE_FACTOR = 4
"""A build takes 2.7 times its archive, and the archive lies beside it until it is unpacked."""
UNPACK_SECONDS = 900.0
"""1.6 GB of small files: a minute on the console's own disk, more on a memory card."""
TIDY_SECONDS = 120.0
WATCH_SECONDS = 5.0
WATCH_LOOKS = 120
"""How often and how many times ORIGAMI looks, after a game's start, whether FSR 4 works in it:
a game loads AMD's library when it first draws with the upscaler, minutes after its start."""
REMOVE = ("rm", "-rf", "--one-file-system", "--")
WRITE_SECONDS = 5.0


class Runner(Protocol):
    """origami.proc.run_blocking, as the block calls it."""

    def __call__(
        self,
        *args: str,
        timeout: float,
        user: tuple[int, int] | None = None,
        feed: str | None = None,
    ) -> str: ...


class Step(StrEnum):
    IDLE = "idle"
    LOADING = "loading"
    UNPACKING = "unpacking"
    FAILED = "failed"


class Failure(StrEnum):
    """Why a fetch failed, for the screen to say."""

    SERVER = "server"
    """The server did not answer, or the link broke off."""
    DAMAGED = "damaged"
    """What came is not the file its sums tell of."""
    SPACE = "space"
    BUILD = "build"
    """The archive did not unpack into a build that can pick FSR 4's model."""


@dataclass(frozen=True, slots=True)
class Fetch:
    """How fetching a file stands."""

    step: Step = Step.IDLE
    came: int = 0
    size: int = 0
    """Bytes to come in all; 0 for a build nobody asked for yet."""
    failure: Failure | None = None


@dataclass(frozen=True, slots=True)
class ProtonBuild:
    name: str
    """The name Steam knows the build by."""
    title: str
    seen: bool
    """Steam started after the build appeared, so it has it in its list."""


@dataclass(frozen=True, slots=True)
class Enabled:
    """A game ORIGAMI switched FSR 4 on in."""

    app_id: int
    tool: str | None
    """The Proton build the user had chosen for it; None where it ran Steam's own choice."""


@dataclass(frozen=True, slots=True)
class Running:
    app_id: int
    run: Run


@dataclass(frozen=True, slots=True)
class Fsr4State:
    """What the FSR 4 screen shows."""

    games: tuple[Game, ...] | None
    """The installed games that can run FSR 4; None until they are looked for."""
    builds: tuple[ProtonBuild, ...]
    """The Proton builds that can pick the model, the newest first, as of the last look."""
    library: bool
    library_path: str
    """Where AMD's library lies, for the games' launch options."""
    library_size: int
    enabled: tuple[Enabled, ...]
    running: tuple[Running, ...]
    worked: tuple[int, ...]
    """The games FSR 4 worked in when they last ran, as far as ORIGAMI saw."""
    library_fetch: Fetch
    build_fetch: Fetch


class NoSpaceError(Exception):
    """The disk has no room for a build."""


def free_space(folder: Path) -> int:
    disk = os.statvfs(folder)
    return disk.f_bavail * disk.f_frsize


class Fsr4Block:
    """Fetches what FSR 4 needs, remembers the games it is on in and tells what it does there.

    The switch itself is the frontend's: a game's Proton build and launch options are Steam's, and
    only Steam's own interface can set them. ORIGAMI is told of every switch and keeps the game's
    former build in the journal, to give it back.

    A build is unpacked into the user's folder by a program run as the user, as ORIGAMI itself
    runs as root: it can write there only what the user can, whatever the archive holds.
    """

    def __init__(
        self,
        context: Context,
        *,
        home: Path,
        data: Path,
        runner: Runner | None = None,
    ) -> None:
        self._context = context
        self._home = home
        self._folder = data / FOLDER
        self._library = self._folder / LIBRARY
        self._run: Runner = run_blocking if runner is None else runner
        self._games: tuple[Game, ...] | None = None
        self._builds: tuple[Build, ...] = ()
        self._library_fetch = Fetch(size=PIECE_SIZE)
        self._build_fetch = Fetch()
        self._release: Release | None = None
        self._game: int | None = None
        self._worked: set[int] = set()
        self._untidy: set[int] = set()
        """Games switched off while they ran: their prefixes are tidied once they end."""
        self._stopped = threading.Event()
        self._lock = asyncio.Lock()
        self._library_task = BackgroundTask("origami-fsr4-library", self._fetch_library)
        self._build_task = BackgroundTask("origami-fsr4-build", self._fetch_build)
        self._watch = BackgroundTask("origami-fsr4-watch", self._watch_game)

    def supported(self, board: str | None) -> bool:
        """The console has the graphics the light model is for, and Steam its games in a home
        whose path launch options can name."""
        return board in BOARDS and carried(self._library) and steam_folder(self._home) is not None

    async def state(self) -> Fsr4State:
        running = await asyncio.to_thread(runs, self._context.root)
        self._note(running)
        return await asyncio.to_thread(self._describe, running)

    async def scan(self) -> Fsr4State:
        """Look for the games and the builds again, and tell the state.

        Raise OSError or ValueError when Steam's list of libraries cannot be read.
        """
        async with self._lock:
            self._games, self._builds = await asyncio.to_thread(self._look)
        return await self.state()

    def fetch_library(self) -> None:
        """Start fetching AMD's library, unless it is on its way."""
        self._library_task.start()

    def fetch_build(self, release: Release) -> None:
        """Start fetching and unpacking this release of GE-Proton, unless one is on its way."""
        if self._build_fetch.step in (Step.LOADING, Step.UNPACKING):
            return
        self._release = release
        self._build_fetch = Fetch(Step.LOADING, 0, release.size)
        self._build_task.start()

    def enabled(self, app_id: int, tool: str | None) -> None:
        """The frontend switched FSR 4 on in this game, which ran `tool` by the user's choice."""
        self._context.journal.record(JOURNAL, str(app_id), tool)
        self._untidy.discard(app_id)
        self._worked.discard(app_id)
        log.info("FSR 4 on in game %d, which had %s", app_id, tool or "Steam's own Proton")

    async def disabled(self, app_id: int) -> None:
        """The frontend switched FSR 4 off in this game and gave it its build back."""
        self._context.journal.forget(JOURNAL, str(app_id))
        self._worked.discard(app_id)
        self._untidy.add(app_id)
        log.info("FSR 4 off in game %d", app_id)
        await self._tidy()

    async def set_game(self, app_id: int | None) -> None:
        """Steam runs this game now, or none."""
        if app_id == self._game:
            return
        self._game = app_id
        self._watch.cancel()
        if app_id is None:
            await self._tidy()
        elif self._context.journal.recorded(JOURNAL, str(app_id)):
            # What it did the last time says nothing of this run.
            self._worked.discard(app_id)
            self._watch.start()

    def stop(self) -> None:
        """Decky is unloading ORIGAMI: a fetch on its way ends at its next step."""
        self._stopped.set()
        self._library_task.cancel()
        self._build_task.cancel()
        self._watch.cancel()

    def _look(self) -> tuple[tuple[Game, ...], tuple[Build, ...]]:
        steam = steam_folder(self._home)
        if steam is None:
            raise ValueError("Steam's folder is not in the user's home")
        return tuple(find_games(steam)), tuple(find_builds(steam))

    def _note(self, running: dict[int, Run]) -> None:
        journal = self._context.journal
        for app_id, run in running.items():
            if run is Run.WORKS and journal.recorded(JOURNAL, str(app_id)):
                self._worked.add(app_id)

    def _describe(self, running: dict[int, Run]) -> Fsr4State:
        started = steam_started(self._context.root, self._home)
        enabled = [
            Enabled(int(change.key), change.original if isinstance(change.original, str) else None)
            for change in self._context.journal.entries()
            if change.module == JOURNAL and change.key.isdecimal()
        ]
        return Fsr4State(
            games=self._games,
            builds=tuple(
                ProtonBuild(build.name, build.title, started is None or build.appeared <= started)
                for build in self._builds
            ),
            library=library_ready(self._library),
            library_path=str(self._library),
            library_size=LIBRARY_SIZE,
            enabled=tuple(enabled),
            running=tuple(Running(app_id, run) for app_id, run in sorted(running.items())),
            worked=tuple(sorted(self._worked)),
            library_fetch=self._library_fetch,
            build_fetch=self._build_fetch,
        )

    async def _watch_game(self) -> None:
        """Note that FSR 4 works in the game that started, whether or not a screen asks."""
        for _ in range(WATCH_LOOKS):
            await asyncio.sleep(WATCH_SECONDS)
            running = await asyncio.to_thread(runs, self._context.root)
            self._note(running)
            if self._game is None or self._game in self._worked:
                return

    async def _tidy(self) -> None:
        """Clear the prefixes of the games switched off, once they do not run."""
        if not self._untidy:
            return
        running = await asyncio.to_thread(runs, self._context.root)
        ended = self._untidy - running.keys()
        self._untidy -= ended
        for app_id in sorted(ended):
            try:
                await asyncio.to_thread(self._clear, app_id)
            except (CommandError, TimeoutError, OSError) as error:
                log.warning("The prefix of game %d is not tidied: %s", app_id, error)

    def _clear(self, app_id: int) -> None:
        steam = steam_folder(self._home)
        if steam is None:
            return
        user = self._user()
        for prefix in prefixes(steam, app_id):
            clear_prefix(prefix, lambda path, text: self._write(path, text, user))

    def _write(self, path: Path, text: str, user: tuple[int, int]) -> None:
        """Replace a file of the user's with this text, as the user."""
        fresh = path.with_name(f".{path.name}.tmp")
        try:
            # dd reads the input it was started with: see SharpnessBlock._write.
            self._run(
                "dd", f"of={fresh}", "status=none", timeout=WRITE_SECONDS, user=user, feed=text
            )
            self._run("mv", "-f", str(fresh), str(path), timeout=WRITE_SECONDS, user=user)
        except CommandError, TimeoutError:
            self._run("rm", "-f", str(fresh), timeout=WRITE_SECONDS, user=user)
            raise

    async def _fetch_library(self) -> None:
        self._library_fetch = Fetch(Step.LOADING, 0, PIECE_SIZE)

        def progress(came: int) -> None:
            self._library_fetch = Fetch(Step.LOADING, came, PIECE_SIZE)

        try:
            await asyncio.to_thread(fetch_library, self._library, progress, self._stopped.is_set)
        except FetchError as error:
            log.warning("AMD's library is not fetched: %s", error)
            self._library_fetch = Fetch(Step.FAILED, 0, PIECE_SIZE, _failure(error))
            return
        self._library_fetch = Fetch(size=PIECE_SIZE)
        log.info("AMD's library of FSR 4 is fetched")

    async def _fetch_build(self) -> None:
        release = self._release
        if release is None:
            return
        try:
            self._builds = await asyncio.to_thread(self._install, release)
        except NoSpaceError as error:
            failure = Failure.SPACE
            log.warning("%s is not fetched: %s", release.name, error)
        except FetchError as error:
            failure = _failure(error)
            log.warning("%s is not fetched: %s", release.name, error)
        except (CommandError, TimeoutError, OSError, ValueError) as error:
            failure = Failure.BUILD
            log.warning("%s is not unpacked: %s", release.name, error)
        else:
            self._build_fetch = Fetch()
            log.info("%s is unpacked beside the user's builds", release.name)
            return
        self._build_fetch = Fetch(Step.FAILED, 0, release.size, failure)

    def _install(self, release: Release) -> tuple[Build, ...]:
        """Fetch a release and unpack it; returns the builds that are there then."""
        steam = steam_folder(self._home)
        if steam is None:
            raise ValueError("Steam's folder is not in the user's home")
        if free_space(steam) < release.size * SPACE_FACTOR:
            raise NoSpaceError(f"less than {release.size * SPACE_FACTOR} bytes are free")

        def progress(came: int) -> None:
            self._build_fetch = Fetch(Step.LOADING, came, release.size)

        archive = self._folder / f"{release.name}.tar.gz"
        try:
            fetch_build(release, archive, progress, self._stopped.is_set)
            self._build_fetch = Fetch(Step.UNPACKING, release.size, release.size)
            self._unpack(archive, steam / TOOLS)
        finally:
            archive.unlink(missing_ok=True)
        return tuple(find_builds(steam))

    def _unpack(self, archive: Path, tools: Path) -> None:
        """Unpack a build beside the user's own; raise ValueError when it is not a build that can
        pick FSR 4's model, and CommandError or TimeoutError when a program fails."""
        user = self._user()
        part = tools / PART
        try:
            self._run(*REMOVE, str(part), timeout=TIDY_SECONDS, user=user)
            self._run("mkdir", "-p", str(part), timeout=TIDY_SECONDS, user=user)
            self._run(
                *WITH_PARENT,
                *("tar", "--no-same-owner", "-xzf", str(archive), "-C", str(part)),
                timeout=UNPACK_SECONDS,
                user=user,
            )
            folders = list(part.iterdir())
            if len(folders) != 1 or folders[0].is_symlink() or not folders[0].is_dir():
                raise ValueError("the archive holds more than one folder")
            build = tools / folders[0].name
            if os.path.lexists(build):
                raise ValueError(f"{build.name} is there already")
            self._run(
                "mv", "-T", "--", str(folders[0]), str(build), timeout=TIDY_SECONDS, user=user
            )
            if read_build(build) is None:
                self._run(*REMOVE, str(build), timeout=TIDY_SECONDS, user=user)
                raise ValueError(f"{build.name} cannot pick FSR 4's model")
        finally:
            self._run(*REMOVE, str(part), timeout=TIDY_SECONDS, user=user)

    def _user(self) -> tuple[int, int]:
        """The user, by the owner of their home; OSError when the home is not there."""
        owner = self._home.stat()
        return owner.st_uid, owner.st_gid


def _failure(error: FetchError) -> Failure:
    return Failure.DAMAGED if isinstance(error, DamagedError) else Failure.SERVER
