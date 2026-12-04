# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""What FSR 4 needs from the network, fetched when the user asks: AMD's library and GE-Proton.

The library is a part of AMD's Windows driver and is AMD's to give out, so ORIGAMI neither
carries it nor copies it from anywhere else. The driver's installer is a 7-Zip archive that
unpacks itself, 1.7 GB of solid blocks. One piece of it, which starts where the packer reset
its dictionary, holds the library: that piece alone is asked for, unpacked on the way and
checked against the sums of the file AMD shipped.

GE-Proton comes as its release's archive from GitHub, checked against the sum GitHub tells of it.

These are the only requests the backend makes. They block: run them off the event loop.
"""

import hashlib
import lzma
import re
import ssl
import urllib.request
from collections.abc import Callable, Generator
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPResponse
from pathlib import Path
from typing import Self, cast

import certifi

from origami.fsr4 import LIBRARY_SIZE
from origami.fsutil import open_new

URL = "https://drivers.amd.com/drivers/whql-amd-software-adrenalin-edition-26.10.1-win11-c.exe"
"""AMD Software: Adrenalin Edition 26.10.1, the first driver with FSR 4.1.2."""
PIECE_START = 857_273_233
PIECE_SIZE = 44_843_008
PIECE_SHA256 = "820aeb5ad7e077e5a380551d9e604d0cae413c08c3576fa9002dfedf33b84be7"
UNPACKED_START = 1_610_612_736
"""Where the piece's data stands in its block: the x86 filter counts jumps from there."""
DICTIONARY = 1 << 24
LIBRARY_START = 124_861_144
"""Where the library begins in what the piece unpacks to."""
LIBRARY_SHA256 = "c33a287f3048bf02311cae430b6a977500b94ca7b315cd7bff751e6b03e483e3"
AMD_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.amd.com/"}
"""AMD's server refuses a request that does not come from its own pages."""
BUILD_HEADERS = {"User-Agent": "Mozilla/5.0"}
BUILDS = "https://github.com/GloriousEggroll/proton-ge-custom/releases/download/"
"""Where GE-Proton's releases keep their archives."""
BUILD_NAME = re.compile(r"GE-Proton\d+-\d+")
ARCHIVES = ("{}-x86_64.tar.gz", "{}.tar.gz")
"""A release's archive for this processor; releases before 11 had one archive, named plainly."""
SHA256 = re.compile(r"[0-9a-f]{64}")
MAX_ARCHIVE = 4 << 30
"""No release is near this big; a bigger number is not a release's size."""
WHOLE = 200
PARTIAL = 206
TIMEOUT_S = 60
STEP = 1 << 20

type Opener = Callable[[urllib.request.Request], HTTPResponse]


class FetchError(Exception):
    """The file could not be fetched; nothing is left at its place."""


class DamagedError(FetchError):
    """What came is not the file that was asked for."""


@dataclass(frozen=True, slots=True)
class Release:
    """A release of GE-Proton, as GitHub tells of it."""

    name: str
    url: str
    size: int
    """Bytes of the archive."""
    sha256: str

    @classmethod
    def from_json(cls, value: object) -> Self:
        """Raise ValueError for anything but a release of GE-Proton on GitHub."""
        if not isinstance(value, dict):
            raise ValueError("A release must be an object")
        fields = cast("dict[str, object]", value)
        name, url, size, sha256 = (fields.get(key) for key in ("name", "url", "size", "sha256"))
        if not isinstance(name, str) or BUILD_NAME.fullmatch(name) is None:
            raise ValueError(f"Not a release of GE-Proton: {name!r}")
        start = f"{BUILDS}{name}/"
        if (
            not isinstance(url, str)
            or not url.startswith(start)
            or url.removeprefix(start) not in [archive.format(name) for archive in ARCHIVES]
        ):
            raise ValueError(f"Not the archive of {name} on GitHub: {url!r}")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_ARCHIVE:
            raise ValueError(f"Not an archive's size: {size!r}")
        if not isinstance(sha256, str) or SHA256.fullmatch(sha256) is None:
            raise ValueError("A release needs the SHA-256 of its archive")
        return cls(name, url, size, sha256)


def _open(request: urllib.request.Request) -> HTTPResponse:
    # Decky's Python comes with certifi and trusts servers by its certificates.
    context = ssl.create_default_context(cafile=certifi.where())
    # The addresses are AMD's constant above and GitHub's, checked in Release: always https.
    reply = urllib.request.urlopen(request, timeout=TIMEOUT_S, context=context)  # nosec B310
    return cast("HTTPResponse", reply)


def _pieces(
    request: urllib.request.Request,
    status: int,
    progress: Callable[[int], None],
    stopped: Callable[[], bool],
    opener: Opener,
) -> Generator[bytes]:
    """What the server sends, a step at a time; `progress` is told how many bytes have come."""
    with opener(request) as reply:
        if reply.status != status:
            raise FetchError(f"the server answered {reply.status}")
        came = 0
        while piece := reply.read(STEP):
            if stopped():
                raise FetchError("stopped")
            came += len(piece)
            progress(came)
            yield piece


def fetch_library(
    target: Path,
    progress: Callable[[int], None],
    stopped: Callable[[], bool],
    opener: Opener = _open,
) -> None:
    """Fetch AMD's library to `target`; raise FetchError when that fails or is stopped.

    `progress` is told how many bytes of the piece have come.
    """
    request = urllib.request.Request(
        URL,
        headers={**AMD_HEADERS, "Range": f"bytes={PIECE_START}-{PIECE_START + PIECE_SIZE - 1}"},
    )
    unpacker = lzma.LZMADecompressor(
        format=lzma.FORMAT_RAW,
        filters=[
            {"id": lzma.FILTER_X86, "start_offset": UNPACKED_START},
            {"id": lzma.FILTER_LZMA2, "dict_size": DICTIONARY},
        ],
    )
    piece_sum, library_sum = hashlib.sha256(), hashlib.sha256()
    end = LIBRARY_START + LIBRARY_SIZE
    came = unpacked = 0
    part = target.with_name(target.name + ".part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with (
            closing(_pieces(request, PARTIAL, progress, stopped, opener)) as pieces,
            open_new(part) as out,
        ):
            for packed in pieces:
                came += len(packed)
                piece_sum.update(packed)
                if unpacked >= end:
                    continue
                data = unpacker.decompress(packed)
                kept = data[max(0, LIBRARY_START - unpacked) : max(0, end - unpacked)]
                unpacked += len(data)
                library_sum.update(kept)
                out.write(kept)
        if came != PIECE_SIZE or piece_sum.hexdigest() != PIECE_SHA256:
            raise DamagedError(f"the piece that came is not AMD's: {came} bytes")
        if library_sum.hexdigest() != LIBRARY_SHA256:
            raise DamagedError("the library that came is not AMD's")
        part.replace(target)
    except (lzma.LZMAError, EOFError) as error:
        raise DamagedError(str(error) or type(error).__name__) from error
    except OSError as error:
        raise FetchError(str(error) or type(error).__name__) from error
    finally:
        part.unlink(missing_ok=True)


def fetch_build(
    release: Release,
    target: Path,
    progress: Callable[[int], None],
    stopped: Callable[[], bool],
    opener: Opener = _open,
) -> None:
    """Fetch the archive of a GE-Proton release to `target`; raise FetchError as fetch_library.

    `progress` is told how many bytes of the archive have come.
    """
    request = urllib.request.Request(release.url, headers=BUILD_HEADERS)
    archive_sum = hashlib.sha256()
    came = 0
    part = target.with_name(target.name + ".part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with (
            closing(_pieces(request, WHOLE, progress, stopped, opener)) as pieces,
            open_new(part) as out,
        ):
            for piece in pieces:
                came += len(piece)
                if came > release.size:
                    raise DamagedError(f"more came than the {release.size} bytes of {release.name}")
                archive_sum.update(piece)
                out.write(piece)
        if came != release.size or archive_sum.hexdigest() != release.sha256:
            raise DamagedError(f"the archive that came is not {release.name}: {came} bytes")
        part.replace(target)
    except OSError as error:
        raise FetchError(str(error) or type(error).__name__) from error
    finally:
        part.unlink(missing_ok=True)
