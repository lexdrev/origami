# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import tempfile
from pathlib import Path
from typing import BinaryIO

READABLE = 0o644
"""Readable by everyone, written by root only: ORIGAMI's files hold no secrets, and the user and the
report script read the settings and the journal of changes without sudo."""


def atomic_write_text(path: Path, text: str) -> None:
    """Replace a file so readers see either the old or the new content.

    The plugin runs as root in folders the user owns: the temporary file is
    created with O_EXCL | O_NOFOLLOW (tempfile does this), and rename() replaces
    a symlink at the target instead of writing through it. tempfile makes it
    readable by root only, so it gets READABLE before it takes the file's place.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        os.fchmod(fd, READABLE)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    _fsync_directory(path.parent)


def open_new(path: Path) -> BinaryIO:
    """Open a new file for writing in place of whatever has the name, READABLE from the start.

    For a file too big to hold in memory. A link left at the name is removed, not written
    through: the file is created with O_EXCL | O_NOFOLLOW, as atomic_write_text's is.
    """
    path.unlink(missing_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, READABLE)
    # The mode asked for above is cut by the process's umask.
    os.fchmod(fd, READABLE)
    return os.fdopen(fd, "wb")


def set_aside(path: Path) -> Path:
    """Move a file ORIGAMI cannot read next to itself as <name>.bad, so the next save keeps it."""
    aside = path.with_name(f"{path.name}.bad")
    path.replace(aside)
    return aside


def _fsync_directory(directory: Path) -> None:
    # Makes the rename durable on power loss. O_DIRECTORY is POSIX-only;
    # the plugin runs on Linux, the check keeps the tests runnable on Windows.
    flag = getattr(os, "O_DIRECTORY", None)
    if flag is None:
        return
    fd = os.open(directory, os.O_RDONLY | flag)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
