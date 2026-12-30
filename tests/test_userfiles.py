# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path

import pytest

from origami.proc import CommandError
from origami.userfiles import MAX_BYTES, UserFiles

from fakes import FakeUser


def test_a_file_is_written_read_and_removed_as_the_user(tmp_path: Path) -> None:
    user = FakeUser()
    files = UserFiles(tmp_path, user)
    path = tmp_path / ".config" / "app" / "app.conf"

    files.write(path, "one = 1\n", 5)
    assert files.read(path, 5) == "one = 1\n"
    assert list(path.parent.iterdir()) == [path]
    files.remove(path, timeout=5)

    assert not path.exists()
    owner = tmp_path.stat()
    assert set(user.users) == {(owner.st_uid, owner.st_gid)}


def test_a_write_that_fails_leaves_the_old_file(tmp_path: Path) -> None:
    user = FakeUser()
    path = tmp_path / "app.conf"
    path.write_text("old\n", encoding="utf-8")
    user.failing = "mv"

    with pytest.raises(CommandError):
        UserFiles(tmp_path, user).write(path, "new\n", 5)

    assert path.read_text(encoding="utf-8") == "old\n"
    assert list(tmp_path.iterdir()) == [path]


def test_a_file_too_big_to_be_a_configuration_is_not_read_in_part(tmp_path: Path) -> None:
    path = tmp_path / "app.conf"
    files = UserFiles(tmp_path, FakeUser())
    path.write_text("x" * MAX_BYTES, encoding="utf-8")
    assert len(files.read(path, 5)) == MAX_BYTES
    path.write_text("x" * (MAX_BYTES + 1), encoding="utf-8")
    with pytest.raises(OSError, match="too large"):
        files.read(path, 5)


def test_a_file_that_is_not_utf_8_is_not_read_with_its_bytes_lost(tmp_path: Path) -> None:
    path = tmp_path / "app.conf"
    path.write_bytes("имя = 1\n".encode("cp1251"))
    with pytest.raises(OSError, match="multibyte"):
        UserFiles(tmp_path, FakeUser()).read(path, 5)


def test_a_file_keeps_its_mode(tmp_path: Path) -> None:
    files = UserFiles(tmp_path, FakeUser())
    path = tmp_path / "app.conf"
    files.write(path, "one = 1\n", 5)
    assert path.stat().st_mode & 0o777 == 0o644
    path.chmod(0o600)
    files.write(path, "one = 2\n", 5)
    assert path.stat().st_mode & 0o777 == 0o600


def test_without_the_home_nothing_runs(tmp_path: Path) -> None:
    user = FakeUser()
    with pytest.raises(FileNotFoundError):
        UserFiles(tmp_path / "gone", user).read(tmp_path / "gone" / "app.conf", 5)
    assert user.calls == []
