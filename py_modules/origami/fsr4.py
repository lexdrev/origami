# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""FSR 4 in games: AMD's newer upscaler, with the model made for a handheld's graphics.

FSR 4 is in a library of AMD's Windows driver. A game that carries AMD's signed FSR 3.1 library
for DirectX 12 asks the driver for a newer upscaler, and Proton can answer with that library. The
library picks its model by the graphics chip the driver names. Wine names none, so GE-Proton,
from 11-16 on, names one after the FSR4_MODEL variable. The Radeon 890M runs the light model,
"int8_lite", which is only in the library of FSR 4.1.2 and newer.

So a game gets FSR 4 from three things: a Proton build that knows FSR4_MODEL, AMD's library on
the disk and variables in the game's launch options. Here ORIGAMI finds the games and the builds
and tells what a running game does; the frontend writes the launch options and tells Steam.

A non-Steam game is one of the games when its shortcut runs a Windows program of a game
with AMD's library: its Proton build and launch options are set as a Steam game's are.
"""

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from origami.gameprocs import STEAM_GAME, game_processes
from origami.steamfiles import (
    Shortcut,
    block,
    child,
    parse_vdf,
    read_libraries,
    read_manifest,
    read_shortcuts,
)

BOARDS = frozenset({"RC71L", "RC72LA", "RC73YA", "RC73XA", "RC74XA"})
"""The ROG Ally consoles. AMD made the light model for the Radeon 890M of the Xbox Ally X and the
X20. GE-Proton names the model to AMD's library whatever the chip is, so the older consoles are
offered it as well; it was checked on the Xbox Ally X alone."""
GAME_LIBRARIES = frozenset(
    {
        "amd_fidelityfx_dx12.dll",
        "amd_fidelityfx_loader_dx12.dll",
        "amd_fidelityfx_upscaler_dx12.dll",
    }
)
"""AMD's signed FSR library in a game's folder: of FSR 3.1, or the loader and the upscaler of the
later kits. A game for Vulkan carries others, which the driver's library does not replace."""
SEARCH_DEPTH = 10
"""How deep in a game's folder the library is looked for. Unreal keeps an upscaler with its plugin,
as far as eight folders down: Engine/Plugins/Runtime/Nvidia/DLSS/Binaries/ThirdParty/Win64."""
WINDOWS_PROGRAM = ".exe"
"""What the shortcut of a Windows game runs. Another shortcut's program is a launcher or a script,
and its folder is not a game's."""
UNREAL_FOLDERS = (Path("Engine/Binaries"), Path("Engine/Plugins"))
"""What a game on Unreal has at its top, beside the folder its program is in."""
UNREAL_CLIMB = 3
"""How far above its program's folder the top of such a game can be: Game/Binaries/Win64."""
ANTICHEATS = (
    "easyanticheat",
    "battleye",
    "beservice",
    "start_protected_game",
    "eac_launcher",
    "xigncode",
    "gameguard",
    "punkbuster",
    "equ8",
)
"""What the files and folders of the common anti-cheats are named by, in lower case."""
LIBRARY = "amdxcffx64.dll"
LIBRARY_SIZE = 85_684_104
"""AMD's library of FSR 4.1.2, from Adrenalin 26.10.1 (file version 2.4.0.4370)."""
TOOLS = Path("compatibilitytools.d")
BUILD_MANIFEST = "compatibilitytool.vdf"
MODEL_PICKER = Path("files/lib/wine/x86_64-unix/win32u.so")
MODEL_VARIABLE = b"FSR4_MODEL"
"""The part of Wine that names the graphics chip to AMD's library reads this variable; a build
without the word in that file cannot pick the model."""
OWN_MARK = ".origami"
"""A file ORIGAMI leaves in a build it unpacked itself: only such a build is its to remove."""
ASSIGNED = Path("config/config.vdf")
"""Where Steam keeps the Proton build of every game that was given one by hand."""
ASSIGNED_BLOCKS = ("installconfigstore", "software", "valve", "steam", "compattoolmapping")
PREFIX_LIBRARY = Path("pfx/drive_c/windows/system32") / LIBRARY
PREFIX_RECORD = "upscaler_files"
PREFIX_RECORD_PART = "fsr4_files"
RUNS_FSR4 = (b"FSR4_UPGRADE=1", b"FSR4_MODEL=int8_lite")
"""In the environment of a game GE-Proton started with ORIGAMI's launch options."""
STEAM_PID = Path(".steam/steam.pid")
"""Where Steam writes down its own process, in the user's home."""
STEAM_PROGRAM = "steam"
START_FIELD = 19
"""When a process started, among the fields of its "stat" that follow its name."""
BOOT_TIME = "btime "


@dataclass(frozen=True, slots=True)
class Game:
    """An installed game that can run FSR 4."""

    app_id: int
    name: str
    anticheat: bool


@dataclass(frozen=True, slots=True)
class Build:
    """A Proton build that can pick FSR 4's model."""

    name: str
    """The name Steam knows the build by."""
    title: str
    built: int
    """When it was built, as its "version" file says; 0 where it says nothing."""
    appeared: float
    """When it came to stand where Steam looks for it, in seconds of the clock."""
    folder: str
    """Its folder among Steam's builds."""
    own: bool
    """ORIGAMI unpacked it, so ORIGAMI may remove it."""


class Run(StrEnum):
    """What FSR 4 does in a running game."""

    ABSENT = "absent"
    """The game was started without the variables."""
    READY = "ready"
    """The variables are there, but the game has not loaded AMD's library: it runs another
    upscaler."""
    WORKS = "works"


RUN_ORDER = (Run.ABSENT, Run.READY, Run.WORKS)
"""A game has several processes; it is told by the one that got furthest."""


def find_games(steam: Path) -> list[Game]:
    """The games that carry AMD's FSR library for DirectX 12, by name: the installed ones of
    Steam's store and the non-Steam ones its shortcuts run.

    Raise OSError or ValueError when Steam's list of libraries cannot be read.
    """
    games: dict[int, Game] = {}
    for library in read_libraries(steam):
        apps = library.path / "steamapps"
        for path in apps.glob("appmanifest_*.acf"):
            try:
                manifest = read_manifest(path)
            except OSError, ValueError:
                continue
            upscaler, anticheat = _survey(apps / "common" / manifest.folder)
            if upscaler:
                games[manifest.app_id] = Game(manifest.app_id, manifest.name, anticheat)
    for shortcut in _windows_games(steam):
        upscaler, anticheat = _survey(_game_folder(Path(shortcut.exe)))
        if upscaler:
            games[shortcut.app_id] = Game(shortcut.app_id, shortcut.name, anticheat)
    return sorted(games.values(), key=lambda game: game.name.casefold())


def _windows_games(steam: Path) -> list[Shortcut]:
    """The shortcuts that run a Windows program; none while a list of shortcuts cannot be read."""
    try:
        shortcuts = read_shortcuts(steam)
    except OSError, ValueError:
        return []
    return [
        shortcut
        for shortcut in shortcuts
        if shortcut.exe.lower().endswith(WINDOWS_PROGRAM) and Path(shortcut.exe).is_absolute()
    ]


def _game_folder(program: Path) -> Path:
    """The folder of a non-Steam game. Nothing tells where it begins but Unreal's own folders;
    without them it is the program's: the one above may hold other games."""
    for folder in program.parents[: UNREAL_CLIMB + 1]:
        if any((folder / part).is_dir() for part in UNREAL_FOLDERS):
            return folder
    return program.parent


def _survey(folder: Path) -> tuple[bool, bool]:
    """Whether a game's folder holds AMD's FSR library, and whether it holds an anti-cheat."""
    upscaler = anticheat = False
    level = [folder]
    for _ in range(SEARCH_DEPTH + 1):
        deeper: list[Path] = []
        for directory in level:
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        name = entry.name.lower()
                        upscaler = upscaler or name in GAME_LIBRARIES
                        anticheat = anticheat or any(word in name for word in ANTICHEATS)
                        if entry.is_dir(follow_symlinks=False):
                            deeper.append(Path(entry.path))
            except OSError:
                continue
        level = deeper
    return upscaler, anticheat


def find_builds(steam: Path) -> list[Build]:
    """The Proton builds in Steam's folder that can pick FSR 4's model, the newest first."""
    folders = (manifest.parent for manifest in (steam / TOOLS).glob(f"*/{BUILD_MANIFEST}"))
    builds = [build for build in map(read_build, folders) if build is not None]
    return sorted(builds, key=lambda build: build.built, reverse=True)


def read_build(folder: Path) -> Build | None:
    """The Proton build in a folder; None for a folder without one that can pick the model."""
    try:
        if MODEL_VARIABLE not in (folder / MODEL_PICKER).read_bytes():
            return None
        manifest = parse_vdf((folder / BUILD_MANIFEST).read_text(encoding="utf-8"))
        tools = block(block(manifest, "compatibilitytools"), "compat_tools")
        appeared = _appeared(folder)
    except OSError, ValueError:
        return None
    name, tool = next(iter(tools.items()), ("", None))
    if not name or not isinstance(tool, dict):
        return None
    title = child(tool, "display_name")
    # A link to a build is not the build: removing it would leave the build where it lies.
    own = not folder.is_symlink() and (folder / OWN_MARK).is_file()
    shown = title if isinstance(title, str) else name
    return Build(name, shown, _built(folder), appeared, folder.name, own)


def _appeared(folder: Path) -> float:
    """When a build came to stand in its folder: unpacked there, or moved there whole.

    The folder alone does not tell. Steam runs a build's script once it knows the build, and
    Python leaves its cache in the folder: the folder changes then, though the build has stood
    there all along. A change of what a folder holds sets both of its times alike, and a move
    sets one, so the folder's time counts only while the two differ; the manifest's time is
    that of the unpacking.
    """
    unpacked = (folder / BUILD_MANIFEST).stat().st_ctime
    times = folder.stat()
    moved = times.st_ctime_ns != times.st_mtime_ns
    return max(unpacked, times.st_ctime) if moved else unpacked


def _built(folder: Path) -> int:
    try:
        stamp = (folder / "version").read_text(encoding="utf-8").split(maxsplit=1)[0]
    except OSError, IndexError:
        return 0
    return int(stamp) if stamp.isdecimal() else 0


def assigned_builds(steam: Path) -> frozenset[str]:
    """The Proton builds Steam has given to games, by the names it knows them by.

    Raise OSError or ValueError when Steam's settings do not tell: then no build is known to
    be free.
    """
    games = parse_vdf((steam / ASSIGNED).read_text(encoding="utf-8", errors="replace"))
    for name in ASSIGNED_BLOCKS:
        games = block(games, name)
    names = (child(game, "name") for game in games.values() if isinstance(game, dict))
    return frozenset(name for name in names if isinstance(name, str))


def assigned_stamp(steam: Path) -> tuple[int, int, int] | None:
    """What changes whenever Steam writes the settings assigned_builds reads; None without them."""
    try:
        settings = (steam / ASSIGNED).stat()
    except OSError:
        return None
    return settings.st_ino, settings.st_size, settings.st_mtime_ns


def carried(library: Path) -> bool:
    """Whether launch options can name this path: their words are split at spaces, and Proton
    takes a value with a colon for a list."""
    path = str(library)
    return library.is_absolute() and ":" not in path and not any(sign.isspace() for sign in path)


def library_ready(library: Path) -> bool:
    """Whether AMD's library is on the disk, whole; its sum is checked as it is fetched."""
    try:
        return library.stat().st_size == LIBRARY_SIZE
    except OSError:
        return False


def prefixes(steam: Path, app_id: int) -> list[Path]:
    """A game's Proton prefixes; a game moved between libraries can leave more than one."""
    try:
        libraries = read_libraries(steam)
    except OSError, ValueError:
        return []
    folders = (library.path / "steamapps" / "compatdata" / str(app_id) for library in libraries)
    return [folder for folder in folders if folder.is_dir()]


def clear_prefix(prefix: Path, write: Callable[[Path, str], None]) -> None:
    """Take out of a game's prefix what GE-Proton put there for FSR 4: it never does it itself.

    Only the library of ORIGAMI's size goes: another Proton keeps its own copy at the same place.
    Proton's record of what it put there keeps its other parts, written anew through `write`: the
    file is the user's, and stays so.
    """
    library = prefix / PREFIX_LIBRARY
    if not library_ready(library):
        return
    library.unlink()
    record = prefix / PREFIX_RECORD
    try:
        kept: object = json.loads(record.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return
    if not isinstance(kept, dict) or PREFIX_RECORD_PART not in kept:
        return
    del kept[PREFIX_RECORD_PART]
    if kept:
        write(record, json.dumps(kept))
    else:
        record.unlink()


def runs(root: Path) -> dict[int, Run]:
    """What FSR 4 does in the games that run now, by the ids Steam knows them by."""
    found: dict[int, Run] = {}
    for process, variables in game_processes(root):
        app = next(item for item in variables if item.startswith(STEAM_GAME))[len(STEAM_GAME) :]
        if not app.isdigit():
            continue
        run = Run.ABSENT
        if all(variable in variables for variable in RUNS_FSR4):
            run = Run.READY
            try:
                maps = (process / "maps").read_text(encoding="utf-8", errors="replace")
            except OSError:
                # The process ended meanwhile.
                continue
            if LIBRARY in maps:
                run = Run.WORKS
        app_id = int(app)
        found[app_id] = max(found.get(app_id, Run.ABSENT), run, key=RUN_ORDER.index)
    return found


def steam_started(root: Path, home: Path) -> float | None:
    """When the Steam that runs now started, in seconds of the clock; None when nothing tells.

    Steam reads its list of Proton builds as it starts: a build that appeared later is not in it.
    """
    try:
        process = root / "proc" / str(int((home / STEAM_PID).read_text(encoding="ascii")))
        name = (process / "comm").read_text(encoding="utf-8", errors="replace").strip()
        if name != STEAM_PROGRAM:
            # Steam does not run, and the number is another program's by now.
            return None
        # The name may hold spaces and brackets; the fields are counted after it.
        fields = (process / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")[2]
        ticks = int(fields.split()[START_FIELD])
        system = (root / "proc/stat").read_text(encoding="ascii", errors="replace")
        boot = next(line for line in system.splitlines() if line.startswith(BOOT_TIME))
        return int(boot.removeprefix(BOOT_TIME)) + ticks / os.sysconf("SC_CLK_TCK")
    except OSError, ValueError, IndexError, StopIteration:
        return None
