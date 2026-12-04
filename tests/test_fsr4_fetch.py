# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import hashlib
import lzma
import urllib.request
from http.client import HTTPResponse
from pathlib import Path
from typing import Self, cast

import pytest

from origami import fsr4_fetch
from origami.fsr4_fetch import DamagedError, FetchError, Release, fetch_build, fetch_library

LIBRARY = bytes(range(256)) * 40
BEFORE = b"\xe8\x00\x10\x00\x00 other files of the installer " * 30
AFTER = b" and what comes after the library " * 10
BLOCK_START = 4096


class Reply:
    """What AMD's server sends back: a status and the piece, read in steps."""

    def __init__(self, data: bytes, status: int = 206) -> None:
        self.data = data
        self.status = status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_error: object) -> None:
        return None

    def read(self, size: int) -> bytes:
        step, self.data = self.data[:size], self.data[size:]
        return step


class Server:
    def __init__(self, data: bytes, status: int = 206) -> None:
        self.reply = Reply(data, status)
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request) -> HTTPResponse:
        self.requests.append(request)
        return cast("HTTPResponse", self.reply)


@pytest.fixture
def piece(monkeypatch: pytest.MonkeyPatch) -> bytes:
    """A small piece packed as AMD's installer is, with the module told its sizes and sums."""
    packed = lzma.compress(
        BEFORE + LIBRARY + AFTER,
        format=lzma.FORMAT_RAW,
        filters=[
            {"id": lzma.FILTER_X86, "start_offset": BLOCK_START},
            {"id": lzma.FILTER_LZMA2, "dict_size": 1 << 16},
        ],
    )
    monkeypatch.setattr(fsr4_fetch, "PIECE_SIZE", len(packed))
    monkeypatch.setattr(fsr4_fetch, "PIECE_SHA256", hashlib.sha256(packed).hexdigest())
    monkeypatch.setattr(fsr4_fetch, "UNPACKED_START", BLOCK_START)
    monkeypatch.setattr(fsr4_fetch, "DICTIONARY", 1 << 16)
    monkeypatch.setattr(fsr4_fetch, "LIBRARY_START", len(BEFORE))
    monkeypatch.setattr(fsr4_fetch, "LIBRARY_SIZE", len(LIBRARY))
    monkeypatch.setattr(fsr4_fetch, "LIBRARY_SHA256", hashlib.sha256(LIBRARY).hexdigest())
    monkeypatch.setattr(fsr4_fetch, "STEP", 100)
    return packed


def nothing_left(folder: Path) -> bool:
    return not folder.exists() or not list(folder.iterdir())


def test_the_library_is_cut_out_of_the_piece_amd_s_server_sends(
    tmp_path: Path, piece: bytes
) -> None:
    server = Server(piece)
    target = tmp_path / "fsr4" / "amdxcffx64.dll"
    came: list[int] = []

    fetch_library(target, came.append, lambda: False, server)

    assert target.read_bytes() == LIBRARY
    assert list(target.parent.iterdir()) == [target]
    assert came[-1] == len(piece)
    assert came == sorted(came)
    request = server.requests[0]
    assert request.full_url == fsr4_fetch.URL
    start = fsr4_fetch.PIECE_START
    assert request.get_header("Range") == f"bytes={start}-{start + len(piece) - 1}"
    assert request.get_header("Referer") == "https://www.amd.com/"


def test_an_older_library_at_the_place_stays_until_the_new_one_is_whole(
    tmp_path: Path, piece: bytes
) -> None:
    target = tmp_path / "amdxcffx64.dll"
    target.write_bytes(b"old")

    with pytest.raises(FetchError, match="not AMD's"):
        fetch_library(target, lambda _came: None, lambda: False, Server(piece[:-50]))

    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]


def test_a_whole_file_in_place_of_a_piece_is_refused(tmp_path: Path, piece: bytes) -> None:
    target = tmp_path / "fsr4" / "amdxcffx64.dll"

    with pytest.raises(FetchError, match="answered 200"):
        fetch_library(target, lambda _came: None, lambda: False, Server(piece, status=200))

    assert nothing_left(target.parent)


def test_a_piece_that_is_not_amd_s_is_refused(tmp_path: Path, piece: bytes) -> None:
    spoiled = piece[:-1] + bytes([piece[-1] ^ 1])
    target = tmp_path / "fsr4" / "amdxcffx64.dll"

    with pytest.raises(FetchError):
        fetch_library(target, lambda _came: None, lambda: False, Server(spoiled))

    assert nothing_left(target.parent)


def test_a_library_that_is_not_amd_s_is_refused(
    tmp_path: Path, piece: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4_fetch, "LIBRARY_SHA256", hashlib.sha256(b"another").hexdigest())
    target = tmp_path / "fsr4" / "amdxcffx64.dll"

    with pytest.raises(FetchError, match="library"):
        fetch_library(target, lambda _came: None, lambda: False, Server(piece))

    assert nothing_left(target.parent)


def test_fetching_stops_when_told(tmp_path: Path, piece: bytes) -> None:
    target = tmp_path / "fsr4" / "amdxcffx64.dll"
    came: list[int] = []

    with pytest.raises(FetchError, match="stopped"):
        fetch_library(target, came.append, lambda: len(came) >= 2, Server(piece))

    assert len(came) == 2
    assert nothing_left(target.parent)


def test_a_server_that_does_not_answer_is_an_error_of_the_fetch(tmp_path: Path) -> None:
    def silent(_request: urllib.request.Request) -> HTTPResponse:
        raise TimeoutError("timed out")

    target = tmp_path / "fsr4" / "amdxcffx64.dll"

    with pytest.raises(FetchError, match="timed out"):
        fetch_library(target, lambda _came: None, lambda: False, silent)

    assert nothing_left(target.parent)


ARCHIVE = b"\x1f\x8b a release of GE-Proton " * 40
ADDRESS = (
    "https://github.com/GloriousEggroll/proton-ge-custom/releases/download/"
    "GE-Proton11-16/GE-Proton11-16-x86_64.tar.gz"
)


def release(data: bytes = ARCHIVE) -> Release:
    return Release("GE-Proton11-16", ADDRESS, len(data), hashlib.sha256(data).hexdigest())


def test_a_release_s_archive_is_fetched_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4_fetch, "STEP", 100)
    server = Server(ARCHIVE, status=200)
    target = tmp_path / "fsr4" / "GE-Proton11-16.tar.gz"
    came: list[int] = []

    fetch_build(release(), target, came.append, lambda: False, server)

    assert target.read_bytes() == ARCHIVE
    assert list(target.parent.iterdir()) == [target]
    assert came[-1] == len(ARCHIVE)
    assert server.requests[0].full_url == ADDRESS
    assert server.requests[0].get_header("Range") is None


@pytest.mark.parametrize("data", [ARCHIVE[:-1], ARCHIVE + b"more", ARCHIVE[:-1] + b"!"])
def test_an_archive_that_is_not_the_release_s_is_refused(tmp_path: Path, data: bytes) -> None:
    target = tmp_path / "fsr4" / "GE-Proton11-16.tar.gz"

    with pytest.raises(DamagedError):
        fetch_build(release(), target, lambda _came: None, lambda: False, Server(data, status=200))

    assert nothing_left(target.parent)


def test_fetching_an_archive_stops_when_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4_fetch, "STEP", 100)
    target = tmp_path / "fsr4" / "GE-Proton11-16.tar.gz"
    came: list[int] = []

    with pytest.raises(FetchError, match="stopped"):
        fetch_build(release(), target, came.append, lambda: len(came) >= 2, Server(ARCHIVE, 200))

    assert nothing_left(target.parent)


def test_a_new_file_takes_the_place_of_a_link_left_at_its_name(tmp_path: Path) -> None:
    target = tmp_path / "fsr4" / "GE-Proton11-16.tar.gz"
    target.parent.mkdir()
    other = tmp_path / "another file"
    other.write_bytes(b"not to be written over")
    (target.parent / (target.name + ".part")).symlink_to(other)

    fetch_build(release(), target, lambda _came: None, lambda: False, Server(ARCHIVE, 200))

    assert other.read_bytes() == b"not to be written over"
    assert target.read_bytes() == ARCHIVE
    assert target.stat().st_mode & 0o777 == 0o644


def test_a_release_is_read_from_what_the_frontend_sends() -> None:
    sent = {"name": "GE-Proton11-16", "url": ADDRESS, "size": 598_727_793, "sha256": "ab" * 32}

    assert Release.from_json(sent) == Release("GE-Proton11-16", ADDRESS, 598_727_793, "ab" * 32)


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Proton-Other-1"},
        {"name": "GE-Proton11-17"},
        {"url": "https://example.com/GE-Proton11-16/GE-Proton11-16-x86_64.tar.gz"},
        {"url": ADDRESS.replace("https://github.com/", "http://github.com/")},
        {"url": ADDRESS + "/../../other.tar.gz"},
        {"url": ADDRESS.removesuffix(".tar.gz") + ".zip"},
        # The same release's archive for another processor.
        {"url": ADDRESS.replace("x86_64", "aarch64")},
        {"size": 0},
        {"size": True},
        {"size": 5 << 30},
        {"sha256": "AB" * 32},
        {"sha256": "ab" * 31},
        {"sha256": None},
    ],
)
def test_anything_but_a_release_of_ge_proton_is_refused(change: dict[str, object]) -> None:
    sent = {"name": "GE-Proton11-16", "url": ADDRESS, "size": 598_727_793, "sha256": "ab" * 32}

    with pytest.raises(ValueError, match=r"release|archive|size"):
        Release.from_json({**sent, **change})
    with pytest.raises(ValueError, match="object"):
        Release.from_json([sent])
