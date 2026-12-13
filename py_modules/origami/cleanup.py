# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Steam leaves on the disk that can go: shader caches, and the leftovers of removed games.

A game's shader cache is rebuilt as the game runs, so it can go for any game. A game's prefix
(the Windows folders Proton keeps for it) holds its saves and settings: it is offered only for a
game that is not installed any more, as are a shader cache and a game folder left behind.

"Not installed" must be certain. A game counts as installed when any library has its manifest or
Steam's own list of libraries names it, so a library on a card that is not in the slot keeps its
games. While a library cannot be read, nothing is taken for a leftover, and a library with a
manifest that cannot be read keeps its game folders. A shader cache is listed all the same, as
some game's: it can go whoever's it is.

A non-Steam game has no manifest. It may lie in a folder among Steam's games or in the prefix of
whatever set it up, so a folder or a prefix a shortcut runs something from is no leftover.
"""

import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from origami.steamfiles import (
    FIRST_SHORTCUT_ID,
    Library,
    Shortcut,
    read_libraries,
    read_manifest,
    read_shortcuts,
)

SHADER_CACHES = "shadercache"
PREFIXES = "compatdata"
GAME_FOLDERS = "common"
DOWNLOADS = "downloading"
USER_PART = Path("pfx/drive_c/users/steamuser")
"""The part of a prefix the game writes for the player: saves, settings."""
NAMED_PARTS = ("AppData/Local", "AppData/LocalLow", "AppData/Roaming", "Documents", "Saved Games")
"""Where games make a folder of their own, by whose name a prefix can be recognised."""
EVERY_PREFIX_HAS = frozenset(
    {
        "CrashReportClient",
        "Desktop",
        "Downloads",
        "Microsoft",
        "Music",
        "My Games",
        "Pictures",
        "Temp",
        "Templates",
        "UnrealEngine",
        "Videos",
        "dxvk",
    }
)
MAX_HINTS = 3
STEAM_OWN_FOLDERS = frozenset({"Steam Controller Configs"})
"""Folders among the games' that are Steam's own and have no manifest."""


class Kind(StrEnum):
    SHADERS = "shaders"
    PREFIX = "prefix"
    FOLDER = "folder"


class Owner(StrEnum):
    INSTALLED = "installed"
    REMOVED = "removed"
    """A game of Steam's store that is not installed any more."""
    SHORTCUT = "shortcut"
    """A non-Steam game whose shortcut was removed from Steam."""
    UNKNOWN = "unknown"
    """A shader cache's game, while what Steam has installed cannot be told for certain."""


class TroubleKind(StrEnum):
    MISSING = "missing"
    """A library of Steam's list is not where the list has it: a card out of the slot."""
    UNREADABLE = "unreadable"
    """A library is there, and the system does not let it be read."""
    MANIFEST = "manifest"
    """A game's manifest cannot be read."""


@dataclass(frozen=True, slots=True)
class Trouble:
    """What kept the survey from telling everything, for the screen to name."""

    kind: TroubleKind
    path: str
    """The library's folder, or the manifest."""


@dataclass(frozen=True, slots=True)
class Item:
    """Something the Cleanup screen lists and can remove."""

    key: str
    """What the frontend names the item by; the path stays in the backend."""
    kind: Kind
    owner: Owner
    app_id: int | None
    """None for a game folder: without a manifest nothing tells whose it was."""
    name: str | None
    """The installed game's name, or the folder's; None where only Steam's interface can name
    the game."""
    size: int
    """Bytes on the disk."""
    user_size: int | None = None
    """A prefix: the bytes of the player's own part."""
    hints: tuple[str, ...] = ()
    """A prefix: folders the game made in it, to recognise a game nothing names."""
    busy: bool = False
    """Steam works with the game's files now: not to be removed."""


@dataclass(frozen=True, slots=True)
class Found:
    item: Item
    path: Path


@dataclass(frozen=True, slots=True)
class Survey:
    found: tuple[Found, ...]
    complete: bool
    """Every library was read: what is not installed is known."""
    troubles: tuple[Trouble, ...] = ()


@dataclass(frozen=True, slots=True)
class _Known:
    """What Steam's files tell of the games it has."""

    installed: frozenset[int]
    names: dict[int, str]
    folders: tuple[frozenset[str] | None, ...]
    """The installed games' folders, library by library; None where a manifest tells none."""
    shortcut_paths: tuple[str, ...] | None
    """Where the shortcuts' programs and their folders lie, links followed; None when a list of
    shortcuts cannot be read."""
    complete: bool
    troubles: tuple[Trouble, ...]

    def owner(self, app_id: int) -> Owner | None:
        """Whose a cache or a prefix with this id is; None where that cannot be told."""
        if app_id in self.installed:
            return Owner.INSTALLED
        if app_id < FIRST_SHORTCUT_ID:
            return Owner.REMOVED if self.complete else None
        # Without the list of shortcuts a shortcut's files cannot be told from a removed one's.
        return Owner.SHORTCUT if self.shortcut_paths is not None else None


def survey(steam: Path, *, sizes: bool = True) -> Survey:
    """Look through Steam's libraries; raise OSError or ValueError when their list is unreadable.

    Without `sizes` nothing is measured: enough to check an item again before it is removed.
    """
    libraries = read_libraries(steam)
    known = _read(steam, libraries)
    found: list[Found] = []
    for index, library in enumerate(libraries):
        apps = library.path / "steamapps"
        if apps.is_dir():
            found += _caches(index, apps, known, sizes=sizes)
            found += _game_folders(index, apps, known, sizes=sizes)
    return Survey(tuple(found), known.complete, known.troubles)


def _read(steam: Path, libraries: list[Library]) -> _Known:
    installed: set[int] = set()
    names: dict[int, str] = {}
    folders: list[frozenset[str] | None] = []
    troubles: list[Trouble] = []
    states = [_look(library.path / "steamapps") for library in libraries]
    here = {
        library.content_id
        for library, state in zip(libraries, states, strict=True)
        if state is None and library.content_id is not None
    }
    for library, state in zip(libraries, states, strict=True):
        installed |= library.apps
        if state is not None:
            # Steam's list keeps a library under the path it had before as well: the library
            # itself is here, mounted elsewhere, and was read.
            if state is not TroubleKind.MISSING or library.content_id not in here:
                troubles.append(Trouble(state, str(library.path)))
            folders.append(None)
            continue
        own: set[str] = set()
        told = True
        for path in sorted((library.path / "steamapps").glob("appmanifest_*.acf")):
            try:
                manifest = read_manifest(path)
            except OSError, ValueError:
                # The file's name still tells the game: it stays installed. Its folder among
                # the games is not known, so none of this library's is taken for a leftover.
                told = False
                troubles.append(Trouble(TroubleKind.MANIFEST, str(path)))
                number = path.stem.removeprefix("appmanifest_")
                if number.isascii() and number.isdecimal():
                    installed.add(int(number))
                continue
            installed.add(manifest.app_id)
            names[manifest.app_id] = manifest.name
            own.add(manifest.folder)
        folders.append(frozenset(own) if told else None)
    shortcuts = _shortcuts(steam)
    for shortcut in shortcuts or ():
        installed.add(shortcut.app_id)
        names.setdefault(shortcut.app_id, shortcut.name)
    # Steam's folder has two names in a home, one a link to the other, and a shortcut may be
    # written with either.
    paths = (
        None
        if shortcuts is None
        else tuple(os.path.realpath(path) for shortcut in shortcuts for path in shortcut.paths)
    )
    complete = all(trouble.kind is TroubleKind.MANIFEST for trouble in troubles)
    return _Known(frozenset(installed), names, tuple(folders), paths, complete, tuple(troubles))


def _look(apps: Path) -> TroubleKind | None:
    """What keeps a library's folder from being read; None when it can be."""
    try:
        with os.scandir(apps):
            return None
    except FileNotFoundError, NotADirectoryError:
        return TroubleKind.MISSING
    except OSError:
        return TroubleKind.UNREADABLE


def _caches(index: int, apps: Path, known: _Known, *, sizes: bool) -> list[Found]:
    """The shader caches and the prefixes in a library that can go."""
    found: list[Found] = []
    for kind, folder in ((Kind.SHADERS, SHADER_CACHES), (Kind.PREFIX, PREFIXES)):
        for entry in _folders(apps / folder):
            if not entry.name.isascii() or not entry.name.isdecimal() or int(entry.name) == 0:
                continue
            app_id = int(entry.name)
            owner = known.owner(app_id)
            # A prefix holds saves: it stays with an installed game, and with a game that may
            # be installed. A cache holds nothing a game cannot build again.
            if kind is Kind.PREFIX and (owner is None or owner is Owner.INSTALLED):
                continue
            owner = owner or Owner.UNKNOWN
            path = Path(entry.path)
            # A game set up from within another's prefix lies there, and its own shortcut runs
            # it from there after the other one is removed.
            if kind is Kind.PREFIX and _may_be_used(path, known.shortcut_paths):
                continue
            prefix = kind is Kind.PREFIX and sizes
            item = Item(
                _key(kind, index, entry.name),
                kind,
                owner,
                app_id,
                known.names.get(app_id) if owner is Owner.INSTALLED else None,
                disk_usage(path) if sizes else 0,
                user_size=disk_usage(path / USER_PART) if prefix else None,
                hints=_hints(path) if prefix else (),
                busy=_downloading(apps / DOWNLOADS / entry.name),
            )
            found.append(Found(item, path))
    return found


def _game_folders(index: int, apps: Path, known: _Known, *, sizes: bool) -> list[Found]:
    """The folders among a library's games that no installed game and no shortcut has."""
    own = known.folders[index]
    if own is None or not known.complete:
        return []
    found: list[Found] = []
    for entry in _folders(apps / GAME_FOLDERS):
        path = Path(entry.path)
        if entry.name in own or entry.name in STEAM_OWN_FOLDERS:
            continue
        if _may_be_used(path, known.shortcut_paths):
            continue
        size = disk_usage(path) if sizes else 0
        item = Item(
            _key(Kind.FOLDER, index, entry.name), Kind.FOLDER, Owner.REMOVED, None, entry.name, size
        )
        found.append(Found(item, path))
    return found


def _downloading(folder: Path) -> bool:
    """Whether Steam downloads the game now: it keeps the game's folder among the downloads
    afterwards, empty."""
    try:
        with os.scandir(folder) as entries:
            return next(entries, None) is not None
    except OSError:
        return False


def _key(kind: Kind, library: int, name: str) -> str:
    return f"{kind.value}:{library}:{name}"


def _folders(parent: Path) -> list[os.DirEntry[str]]:
    """The plain folders in a folder that is itself no link: what was moved elsewhere and linked
    back is somebody's arrangement, and stays."""
    if parent.is_symlink():
        return []
    try:
        with os.scandir(parent) as entries:
            return sorted(
                (entry for entry in entries if entry.is_dir(follow_symlinks=False)),
                key=lambda entry: entry.name,
            )
    except OSError:
        return []


def _shortcuts(steam: Path) -> tuple[Shortcut, ...] | None:
    """The shortcuts of every Steam user here; None when a list of them cannot be read."""
    try:
        return tuple(read_shortcuts(steam))
    except OSError, ValueError:
        return None


def _may_be_used(folder: Path, shortcut_paths: tuple[str, ...] | None) -> bool:
    """Whether a shortcut runs something in this folder, a game kept there that no manifest
    tells of; also while the shortcuts cannot be read, when nothing rules it out."""
    if shortcut_paths is None:
        return True
    real = os.path.realpath(folder)
    inside = real + os.sep
    return any(path == real or path.startswith(inside) for path in shortcut_paths)


def _hints(prefix: Path) -> tuple[str, ...]:
    hints: list[str] = []
    for part in NAMED_PARTS:
        try:
            names = sorted(entry.name for entry in (prefix / USER_PART / part).iterdir())
        except OSError:
            continue
        hints += [name for name in names if name not in EVERY_PREFIX_HAS and name not in hints]
    return tuple(hints[:MAX_HINTS])


def disk_usage(path: Path) -> int:
    """The bytes a folder takes on the disk, links not followed; 0 where it cannot be read."""
    total = 0
    pending = [str(path)]
    while pending:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    try:
                        status = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    total += status.st_blocks * 512
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
        except OSError:
            continue
    return total
