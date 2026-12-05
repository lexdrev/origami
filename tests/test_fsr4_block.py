# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import json
import os
import tarfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from origami import fsr4
from origami.blocks import Context
from origami.blocks import fsr4 as fsr4_block
from origami.blocks.fsr4 import Enabled, Failure, Fetch, Fsr4Block, ProtonBuild, Running, Step
from origami.decky_plugins import Conflicts
from origami.fsr4 import Game, Run
from origami.fsr4_fetch import PIECE_SIZE, DamagedError, FetchError, Release
from origami.journal import ChangeJournal

from fakes import FakeSteam, FakeUser, proton_build, steam_client, steam_game_process

BUILD = "GE-Proton11-16-x86_64"
RELEASE = Release(
    "GE-Proton11-16",
    "https://github.com/GloriousEggroll/proton-ge-custom/releases/download/"
    f"GE-Proton11-16/{BUILD}.tar.gz",
    4000,
    "ab" * 32,
)
MAPPED = "7f00-7f01 r--p 0 0:0 1 /pfx/drive_c/windows/system32/amdxcffx64.dll\n"
WITH_FSR4 = ("FSR4_UPGRADE=1", "FSR4_MODEL=int8_lite")


async def no_conflicts() -> Conflicts:
    return Conflicts(
        lighting=None,
        saturation=None,
        vibration=None,
        triggers=None,
        power=None,
        boost=None,
        fans=None,
        sound=None,
        sharpness=None,
    )


class Console:
    """A console with Steam in the user's home, and the block on it."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "root"
        self.home = self.root / "home" / "user"
        self.data = tmp_path / "data"
        self.steam = FakeSteam(self.home)
        self.user = FakeUser()
        self.changes = tmp_path / "changes.json"
        self.journal = ChangeJournal(self.changes)
        self.journal.load()
        self.block = self.make()

    def make(self) -> Fsr4Block:
        context = Context(self.root, self.journal, no_conflicts)
        return Fsr4Block(context, home=self.home, data=self.data, runner=self.user)

    def game(self, app_id: int, name: str) -> None:
        self.steam.install(app_id, name)
        folder = self.steam.folder / "steamapps" / "common" / name
        (folder / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")

    def steam_started(self, seconds_ago: float) -> None:
        """Steam runs, started this long before now."""
        boot = int(time.time()) - 100_000
        ticks = int((100_000 - seconds_ago) * 100)
        steam_client(self.root, self.home, name="steam", ticks=ticks, boot=boot)


@pytest.fixture
def console(tmp_path: Path) -> Console:
    return Console(tmp_path)


async def settled(block: Fsr4Block, fetch: Callable[[fsr4_block.Fsr4State], Fetch]) -> Fetch:
    """How a fetch stands once it is over."""
    for _ in range(500):
        now = fetch(await block.state())
        if now.step not in (Step.LOADING, Step.UNPACKING):
            return now
        await asyncio.sleep(0.01)
    raise AssertionError("the fetch did not end")


def archive_of(folder: Path, target: Path) -> None:
    """Pack a build's folder as a release of GE-Proton is packed."""
    with tarfile.open(target, "w:gz") as packed:
        packed.add(folder, arcname=folder.name)


def fake_release(
    console: Console, monkeypatch: pytest.MonkeyPatch, *, picks: bool = True
) -> list[int]:
    """GitHub that sends a build; returns the steps the fetch told of."""
    packed = console.root / "github"
    source = proton_build(packed, BUILD, BUILD, "1796087067 GE-Proton11-16", picks=picks)
    steps: list[int] = []

    def fetch(
        release: Release,
        target: Path,
        progress: Callable[[int], None],
        _stopped: Callable[[], bool],
    ) -> None:
        assert release == RELEASE
        target.parent.mkdir(parents=True, exist_ok=True)
        archive_of(source, target)
        progress(release.size)
        steps.append(release.size)

    monkeypatch.setattr(fsr4_block, "fetch_build", fetch)
    return steps


def test_fsr_4_is_offered_on_the_consoles_with_the_graphics_for_it(tmp_path: Path) -> None:
    console = Console(tmp_path)

    assert console.block.supported("RC73XA")
    assert console.block.supported("RC74XA")
    assert not console.block.supported("RC71L")
    assert not console.block.supported(None)


def test_fsr_4_is_not_offered_without_steam_or_with_a_path_options_cannot_name(
    tmp_path: Path,
) -> None:
    journal = ChangeJournal(tmp_path / "changes.json")
    context = Context(tmp_path / "root", journal, no_conflicts)
    home = tmp_path / "root" / "home" / "user"

    assert not Fsr4Block(context, home=home, data=tmp_path / "data").supported("RC73XA")
    FakeSteam(home)
    assert Fsr4Block(context, home=home, data=tmp_path / "data").supported("RC73XA")
    assert not Fsr4Block(context, home=home, data=tmp_path / "my data").supported("RC73XA")


def test_the_games_and_the_builds_are_told_once_looked_for(console: Console) -> None:
    console.game(1817070, "Spider-Man")
    console.steam.install(620, "Portal 2")
    proton_build(console.steam.folder, BUILD, BUILD, "1796087067 GE-Proton11-16")

    async def scenario() -> None:
        before = await console.block.state()
        assert before.games is None and before.builds == ()
        assert not before.library and before.library_fetch == Fetch(size=PIECE_SIZE)
        assert before.library_path == str(console.data / "fsr4" / "amdxcffx64.dll")

        found = await console.block.scan()
        assert found.games == (Game(1817070, "Spider-Man", False),)
        # Nothing tells which builds the games run, so the build counts as used.
        assert found.builds == (
            ProtonBuild(BUILD, f"{BUILD} title", seen=True, own=False, used=True, size=0),
        )
        assert (await console.block.state()).games == found.games

    asyncio.run(scenario())


def test_a_build_that_appeared_after_steam_started_is_not_seen_yet(console: Console) -> None:
    proton_build(console.steam.folder, BUILD, BUILD, "1796087067 GE-Proton11-16")

    async def scenario() -> None:
        console.steam_started(seconds_ago=3600)
        assert [item.seen for item in (await console.block.scan()).builds] == [False]
        # Steam restarted: the poll alone tells, without another look for the builds.
        console.steam_started(seconds_ago=-5)
        assert [item.seen for item in (await console.block.state()).builds] == [True]

    asyncio.run(scenario())


def test_amd_s_library_is_fetched_into_origami_s_data(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4, "LIBRARY_SIZE", 8)
    release = threading.Event()

    def fetch(target: Path, progress: Callable[[int], None], _stopped: Callable[[], bool]) -> None:
        progress(1000)
        assert release.wait(10)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(bytes(8))

    monkeypatch.setattr(fsr4_block, "fetch_library", fetch)

    async def scenario() -> None:
        console.block.fetch_library()
        now = Fetch()
        for _ in range(200):
            now = (await console.block.state()).library_fetch
            if now.came:
                break
            await asyncio.sleep(0.005)
        assert now == Fetch(Step.LOADING, 1000, PIECE_SIZE)
        # A second press while it loads starts nothing new.
        console.block.fetch_library()
        release.set()
        assert await settled(console.block, lambda state: state.library_fetch) == Fetch(
            size=PIECE_SIZE
        )
        assert (await console.block.state()).library

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "failure"),
    [(FetchError("timed out"), Failure.SERVER), (DamagedError("not AMD's"), Failure.DAMAGED)],
)
def test_a_library_that_did_not_come_is_told_with_its_reason(
    console: Console, monkeypatch: pytest.MonkeyPatch, error: FetchError, failure: Failure
) -> None:
    def fetch(
        _target: Path, _progress: Callable[[int], None], _stopped: Callable[[], bool]
    ) -> None:
        raise error

    monkeypatch.setattr(fsr4_block, "fetch_library", fetch)

    async def scenario() -> None:
        console.block.fetch_library()
        failed = await settled(console.block, lambda state: state.library_fetch)
        assert failed == Fetch(Step.FAILED, 0, PIECE_SIZE, failure)
        assert not (await console.block.state()).library

    asyncio.run(scenario())


def test_a_release_is_unpacked_beside_the_user_s_builds(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = fake_release(console, monkeypatch)
    tools = console.steam.folder / "compatibilitytools.d"
    proton_build(
        console.steam.folder, "GE-Proton11-11", "GE-Proton11-11", "1792432585 GE", picks=False
    )
    console.steam_started(seconds_ago=3600)

    async def scenario() -> None:
        console.block.fetch_build(RELEASE)
        assert (await console.block.state()).build_fetch.step is Step.LOADING
        assert await settled(console.block, lambda state: state.build_fetch) == Fetch()
        state = await console.block.state()
        # Steam has not started since: it does not know the build yet.
        # And it is ORIGAMI's own: the mark is in its folder.
        assert state.builds == (
            ProtonBuild(BUILD, f"{BUILD} title", seen=False, own=True, used=True, size=0),
        )

    asyncio.run(scenario())

    assert steps == [RELEASE.size]
    assert sorted(path.name for path in tools.iterdir()) == ["GE-Proton11-11", BUILD]
    assert (tools / BUILD / ".origami").is_file()
    assert not list((console.data / "fsr4").iterdir())
    # Everything in the user's folder is done as the user.
    owner = console.home.stat()
    assert set(console.user.users) == {(owner.st_uid, owner.st_gid)}


def test_a_release_that_cannot_pick_the_model_does_not_stay(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_release(console, monkeypatch, picks=False)
    tools = console.steam.folder / "compatibilitytools.d"

    async def scenario() -> None:
        console.block.fetch_build(RELEASE)
        failed = await settled(console.block, lambda state: state.build_fetch)
        assert failed == Fetch(Step.FAILED, 0, RELEASE.size, Failure.BUILD)
        assert (await console.block.state()).builds == ()

    asyncio.run(scenario())

    assert not list(tools.iterdir())
    assert not list((console.data / "fsr4").iterdir())


def test_a_build_already_there_is_not_written_over(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_release(console, monkeypatch)
    mine = proton_build(console.steam.folder, BUILD, BUILD, "1 mine", picks=False)

    async def scenario() -> None:
        console.block.fetch_build(RELEASE)
        failed = await settled(console.block, lambda state: state.build_fetch)
        assert failed.failure is Failure.BUILD

    asyncio.run(scenario())

    assert (mine / "version").read_text(encoding="utf-8") == "1 mine"
    assert sorted(path.name for path in mine.parent.iterdir()) == [BUILD]


def test_a_failing_program_leaves_no_half_of_a_build(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_release(console, monkeypatch)
    console.user.failing = "setpriv"
    tools = console.steam.folder / "compatibilitytools.d"

    async def scenario() -> None:
        console.block.fetch_build(RELEASE)
        failed = await settled(console.block, lambda state: state.build_fetch)
        assert failed.failure is Failure.BUILD
        # The next press tries again.
        console.user.failing = None
        console.block.fetch_build(RELEASE)
        assert await settled(console.block, lambda state: state.build_fetch) == Fetch()

    asyncio.run(scenario())

    assert sorted(path.name for path in tools.iterdir()) == [BUILD]


NEWER = "GE-Proton11-17-x86_64"


def two_builds(console: Console, *, own: bool = True) -> Path:
    """A newer build beside an older one, which ORIGAMI unpacked if `own`; returns the older."""
    older = proton_build(console.steam.folder, BUILD, BUILD, "1796087067 GE-Proton11-16")
    proton_build(console.steam.folder, NEWER, NEWER, "1797000000 GE-Proton11-17")
    # Big enough for the disk to count blocks for it.
    (older / "files" / "wine.bin").write_bytes(b"w" * 100_000)
    if own:
        (older / ".origami").touch()
    return older


def test_an_older_build_of_origami_s_own_that_no_game_runs_is_removed(console: Console) -> None:
    older = two_builds(console)
    console.steam.assign({1817070: NEWER, 620: "proton_11"})

    async def scenario() -> None:
        newest, old = (await console.block.scan()).builds
        assert (newest.name, newest.own, newest.used, newest.size) == (NEWER, False, True, 0)
        # Only the older one is weighed: it is the one that may go.
        assert (old.name, old.own, old.used) == (BUILD, True, False)
        assert old.size > 0

        await console.block.remove_build(BUILD)

        assert [item.name for item in (await console.block.state()).builds] == [NEWER]

    asyncio.run(scenario())

    assert not older.exists()
    owner = console.home.stat()
    assert set(console.user.users) == {(owner.st_uid, owner.st_gid)}


def test_a_build_the_games_left_is_free_once_steam_writes_its_settings(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    older = two_builds(console)
    console.steam.assign({1817070: BUILD})
    settings = console.steam.folder / "config" / "config.vdf"
    reads: list[Path] = []

    def assigned(steam: Path) -> frozenset[str]:
        reads.append(steam)
        return fsr4.assigned_builds(steam)

    monkeypatch.setattr(fsr4_block, "assigned_builds", assigned)

    async def scenario() -> None:
        assert (await console.block.scan()).builds[1].used
        # Steam's settings as they were are not read again on every look of the screen.
        assert (await console.block.state()).builds[1].used
        assert len(reads) == 1

        # The frontend moved the game to the newest build; Steam writes it down a moment later.
        console.steam.assign({1817070: NEWER})
        later = settings.stat().st_mtime_ns + 1_000_000_000
        os.utime(settings, ns=(later, later))

        assert not (await console.block.state()).builds[1].used
        await console.block.remove_build(BUILD)

    asyncio.run(scenario())

    assert not older.exists()


NOT_FREE: list[tuple[bool, dict[int, str] | None, int | None, str, str]] = [
    # ORIGAMI's own or not, what Steam gave to games, the game that runs, the build, the reason.
    (False, {1817070: NEWER}, None, BUILD, "not a build ORIGAMI unpacked"),
    (True, {1817070: NEWER}, None, "GE-Proton10-1", "not a build ORIGAMI unpacked"),
    (True, {1817070: NEWER, 620: BUILD}, None, BUILD, f"given {BUILD} to a game"),
    # Steam's settings are not there: nothing tells that the build is free.
    (True, None, None, BUILD, f"given {BUILD} to a game"),
    (True, {1817070: NEWER}, 620, BUILD, "A game runs"),
]


@pytest.mark.parametrize("case", NOT_FREE)
def test_a_build_that_is_not_free_stays(
    console: Console, case: tuple[bool, dict[int, str] | None, int | None, str, str]
) -> None:
    own, assigned, game, name, reason = case
    older = two_builds(console, own=own)
    if assigned is not None:
        console.steam.assign(assigned)

    async def scenario() -> None:
        await console.block.scan()
        await console.block.set_game(game)
        with pytest.raises(ValueError, match=reason):
            await console.block.remove_build(name)

    asyncio.run(scenario())

    assert older.is_dir()
    assert not console.user.calls


def test_the_newest_build_is_never_removed(console: Console) -> None:
    proton_build(console.steam.folder, BUILD, BUILD, "1796087067 GE-Proton11-16")
    newest = proton_build(console.steam.folder, NEWER, NEWER, "1797000000 GE-Proton11-17")
    (newest / ".origami").touch()
    console.steam.assign({620: "proton_11"})

    async def scenario() -> None:
        with pytest.raises(ValueError, match="newest build"):
            await console.block.remove_build(NEWER)

    asyncio.run(scenario())

    assert newest.is_dir()


def test_a_release_is_not_fetched_onto_a_full_disk(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = fake_release(console, monkeypatch)

    def nearly_enough(_folder: Path) -> int:
        return RELEASE.size * 4 - 1

    monkeypatch.setattr(fsr4_block, "free_space", nearly_enough)

    async def scenario() -> None:
        console.block.fetch_build(RELEASE)
        failed = await settled(console.block, lambda state: state.build_fetch)
        assert failed == Fetch(Step.FAILED, 0, RELEASE.size, Failure.SPACE)

    asyncio.run(scenario())

    assert steps == []


@pytest.mark.parametrize(
    ("error", "failure"),
    [(FetchError("timed out"), Failure.SERVER), (DamagedError("not it"), Failure.DAMAGED)],
)
def test_a_release_that_did_not_come_is_told_with_its_reason(
    console: Console, monkeypatch: pytest.MonkeyPatch, error: FetchError, failure: Failure
) -> None:
    def fetch(*_arguments: object) -> None:
        raise error

    monkeypatch.setattr(fsr4_block, "fetch_build", fetch)

    async def scenario() -> None:
        console.block.fetch_build(RELEASE)
        failed = await settled(console.block, lambda state: state.build_fetch)
        assert failed == Fetch(Step.FAILED, 0, RELEASE.size, failure)

    asyncio.run(scenario())

    assert console.user.calls == []


def test_a_stopped_plugin_tells_its_fetch_to_end(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[bool] = []
    pause = threading.Event()

    def fetch(_target: Path, _progress: Callable[[int], None], stopped: Callable[[], bool]) -> None:
        while not stopped():
            pause.wait(0.005)
        told.append(True)

    monkeypatch.setattr(fsr4_block, "fetch_library", fetch)

    async def scenario() -> None:
        console.block.fetch_library()
        await asyncio.sleep(0.05)
        console.block.stop()
        for _ in range(200):
            if told:
                return
            await asyncio.sleep(0.005)

    asyncio.run(scenario())

    assert told == [True]


def test_the_games_with_fsr_4_are_kept_in_the_journal_with_their_builds(console: Console) -> None:
    async def scenario() -> None:
        console.block.enabled(1817070, None)
        console.block.enabled(2420110, "GE-Proton11-11")
        # A second switch of the same game keeps what the game had at first.
        console.block.enabled(2420110, BUILD)
        assert (await console.block.state()).enabled == (
            Enabled(1817070, None),
            Enabled(2420110, "GE-Proton11-11"),
        )

        # Another run of the plugin knows them from the journal.
        again = console.make()
        assert len((await again.state()).enabled) == 2
        await again.disabled(1817070)
        assert (await again.state()).enabled == (Enabled(2420110, "GE-Proton11-11"),)

    asyncio.run(scenario())

    kept = ChangeJournal(console.changes)
    kept.load()
    assert [(change.module, change.key) for change in kept.entries()] == [("fsr4", "2420110")]


def prefix_with_fsr4(console: Console, app_id: int) -> tuple[Path, Path]:
    """A game's prefix as GE-Proton leaves it: AMD's library and the record of it."""
    prefix = console.steam.prefix(app_id)
    system = prefix / "pfx" / "drive_c" / "windows" / "system32"
    system.mkdir()
    (system / "amdxcffx64.dll").write_bytes(bytes(8))
    record = prefix / "upscaler_files"
    record.write_text(
        json.dumps({"fsr4_files": {"a": {}}, "dlss_files": {"b": {}}}), encoding="utf-8"
    )
    return system / "amdxcffx64.dll", record


def test_a_game_switched_off_has_its_prefix_tidied(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4, "LIBRARY_SIZE", 8)
    library, record = prefix_with_fsr4(console, 1817070)

    async def scenario() -> None:
        console.block.enabled(1817070, None)
        await console.block.disabled(1817070)

    asyncio.run(scenario())

    assert not library.exists()
    assert json.loads(record.read_text(encoding="utf-8")) == {"dlss_files": {"b": {}}}
    # The record is the user's file, written anew as the user.
    assert (
        "mv",
        "-f",
        str(record.with_name(".upscaler_files.tmp")),
        str(record),
    ) in console.user.calls
    assert console.user.users[0] is not None


def test_a_running_game_keeps_its_prefix_until_it_ends(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4, "LIBRARY_SIZE", 8)
    library, _record = prefix_with_fsr4(console, 1817070)
    steam_game_process(console.root, 100, "SteamAppId=1817070", *WITH_FSR4, maps=MAPPED)

    async def scenario() -> None:
        console.block.enabled(1817070, None)
        await console.block.set_game(1817070)
        await console.block.disabled(1817070)
        assert library.exists()

        (console.root / "proc" / "100" / "environ").unlink()
        await console.block.set_game(None)
        assert not library.exists()

    asyncio.run(scenario())


def test_what_fsr_4_does_in_the_running_games_is_told_and_remembered(console: Console) -> None:
    steam_game_process(console.root, 100, "SteamAppId=1817070", *WITH_FSR4, maps=MAPPED)
    steam_game_process(console.root, 200, "SteamAppId=2420110", *WITH_FSR4)
    steam_game_process(console.root, 300, "SteamAppId=620", *WITH_FSR4, maps=MAPPED)

    async def scenario() -> None:
        console.block.enabled(1817070, None)
        console.block.enabled(2420110, None)
        state = await console.block.state()
        assert state.running == (
            Running(620, Run.WORKS),
            Running(1817070, Run.WORKS),
            Running(2420110, Run.READY),
        )
        # Only a game ORIGAMI switched it on in is remembered.
        assert state.worked == (1817070,)

        (console.root / "proc" / "100" / "environ").unlink()
        after = await console.block.state()
        assert after.worked == (1817070,) and Running(1817070, Run.WORKS) not in after.running

        # The next start of the game says nothing until FSR 4 is seen in it again.
        await console.block.set_game(1817070)
        assert (await console.block.state()).worked == ()
        console.block.stop()

    asyncio.run(scenario())


def test_a_game_is_watched_after_its_start_without_a_screen_asking(
    console: Console, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4_block, "WATCH_SECONDS", 0.01)

    async def scenario() -> None:
        console.block.enabled(1817070, None)
        steam_game_process(console.root, 100, "SteamAppId=1817070", *WITH_FSR4)
        await console.block.set_game(1817070)
        await asyncio.sleep(0.05)
        (console.root / "proc" / "100" / "maps").write_text(MAPPED, encoding="utf-8")
        await asyncio.sleep(0.1)
        (console.root / "proc" / "100" / "environ").unlink()
        await console.block.set_game(None)
        assert (await console.block.state()).worked == (1817070,)

    asyncio.run(scenario())
