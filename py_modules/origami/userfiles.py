# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Files in the user's home, read and written by programs that run as the user.

ORIGAMI runs as root there. A program run as the user can do only what the user can, whatever
links the home holds, and the files it makes are the user's own.
"""

import errno
import os
from pathlib import Path
from typing import Protocol

from origami.proc import CommandError, run_blocking

MAX_BYTES = 65536
"""As much of a configuration as ORIGAMI reads: far over any real one."""


class Runner(Protocol):
    """origami.proc.run_blocking, as the blocks call it."""

    def __call__(
        self,
        *args: str,
        timeout: float,
        user: tuple[int, int] | None = None,
        feed: str | None = None,
    ) -> str: ...


class UserFiles:
    """Every call blocks for up to `timeout` seconds a program, and raises CommandError,
    TimeoutError or OSError when it did not do its work, a missing home included."""

    def __init__(self, home: Path, runner: Runner | None = None) -> None:
        self._home = home
        self._run: Runner = run_blocking if runner is None else runner

    def run(self, *args: str, timeout: float, feed: str | None = None) -> str:
        """Run a program as the user, who is the owner of the home."""
        owner = self._home.stat()
        return self._run(*args, timeout=timeout, user=(owner.st_uid, owner.st_gid), feed=feed)

    def read(self, path: Path, timeout: float) -> str:
        """The whole file; OSError for one too big to be a configuration, or not in UTF-8."""
        text = self.run("head", "-c", str(MAX_BYTES + 1), str(path), timeout=timeout)
        if len(text.encode()) > MAX_BYTES:
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG), str(path))
        # What stands for the bytes that are no UTF-8: written back, they would be lost.
        if "\ufffd" in text:
            raise OSError(errno.EILSEQ, os.strerror(errno.EILSEQ), str(path))
        return text

    def write(self, path: Path, text: str, timeout: float) -> None:
        """Put a file into the home, whole or not at all, with the mode of the one before it."""
        fresh = path.with_name(f".{path.name}.tmp")
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
        self.run("mkdir", "-p", str(path.parent), timeout=timeout)
        # dd reads the input it was started with: a program that opens /dev/stdin anew is refused,
        # as the pipe is root's.
        try:
            # On the disk before it takes the old one's place: a power cut would leave it empty.
            self.run("dd", f"of={fresh}", "conv=fsync", "status=none", timeout=timeout, feed=text)
            self.run("chmod", f"{mode:o}", str(fresh), timeout=timeout)
            self.run("mv", "-f", str(fresh), str(path), timeout=timeout)
        except CommandError, TimeoutError:
            self.run("rm", "-f", str(fresh), timeout=timeout)
            raise

    def remove(self, *paths: Path, timeout: float) -> None:
        self.run("rm", "-f", *map(str, paths), timeout=timeout)
