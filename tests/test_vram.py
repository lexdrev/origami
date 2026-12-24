# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest

from origami import vram
from origami.vram import DEVICE_TEST, MODELS, VideoMemory, VideoMemoryControl, blocks

from fakes import FakeRoot

DEBUG = "sys/kernel/debug/asus-nb-wmi"
GPU = "sys/class/hwmon/hwmon5/device"
BOOT = "proc/sys/kernel/random/boot_id"
ATTRIBUTE = "sys/class/firmware-attributes/asus-armoury/attributes/apu_mem"


def if_block(body: bytes) -> bytes:
    """An If block of AML on the video memory's device, its length written as a compiler does."""
    inside = DEVICE_TEST + body
    if len(inside) + 1 < 0x40:
        return bytes([0xA0, len(inside) + 1]) + inside
    length = len(inside) + 2
    return bytes([0xA0, 0x40 | (length & 0x0F), length >> 4]) + inside


READS, WRITES = if_block(b"read" * 200), if_block(b"write")


@pytest.fixture
def console(ally_x: FakeRoot, monkeypatch: pytest.MonkeyPatch) -> FakeRoot:
    """The Ally X with 10 GB for the graphics, as it was before the first write on the console."""
    known = frozenset(hashlib.sha256(block).hexdigest() for block in (READS, WRITES))
    models = {
        board: model if model.wmi is None else replace(model, wmi=replace(model.wmi, code=known))
        for board, model in MODELS.items()
    }
    monkeypatch.setattr(vram, "MODELS", models)
    table = ally_x.write("sys/firmware/acpi/tables/DSDT", "")
    table.write_bytes(b"DSDT\xa0\x05" + READS + b"other code" + WRITES + b"end")
    ally_x.write("sys/class/dmi/id/bios_version", "RC73XA.319")
    ally_x.write(f"{GPU}/device", "0x150e")
    ally_x.write(f"{GPU}/mem_info_vram_used", 866_271_232)
    ally_x.write(f"{GPU}/mem_info_gtt_used", 0)
    ally_x.write(BOOT, "first")
    ally_x.write(f"{DEBUG}/dev_id", "0x00000000")
    ally_x.write(f"{DEBUG}/ctrl_param", "0x00000000")
    ally_x.write(f"{DEBUG}/devs", "DEVS(0x600c4, 0x2000) = 0x1")
    split(ally_x, 10)
    return ally_x


def split(root: FakeRoot, size_gb: int) -> None:
    root.write(f"{GPU}/mem_info_vram_total", size_gb * 1024**3)
    root.write("proc/meminfo", f"MemTotal: {(23_805 - size_gb * 1024) * 1024} kB\nMemFree: 1 kB")


@pytest.fixture
def record(tmp_path: Path) -> Path:
    return tmp_path / "data" / "vram.json"


def test_the_memory_as_the_console_has_it(console: FakeRoot, record: Path) -> None:
    memory = VideoMemoryControl(console.path, record).read()

    assert memory == VideoMemory(
        now_mb=10_240, used_mb=826, system_mb=13_565, auto=False, top_gb=16, written_gb=None
    )
    assert not record.exists()


def test_memory_borrowed_past_the_size_counts_as_used(console: FakeRoot, record: Path) -> None:
    # A game on the console with Auto, which gave 512 MB; the overlay showed 3.6 GB.
    console.write(f"{GPU}/mem_info_vram_total", 512 * 1024**2)
    console.write(f"{GPU}/mem_info_vram_used", 504 * 1024**2)
    console.write(f"{GPU}/mem_info_gtt_used", 3134 * 1024**2)

    memory = VideoMemoryControl(console.path, record).read()

    assert memory is not None
    assert (memory.now_mb, memory.used_mb) == (512, 3638)


def sent_sizes(console: FakeRoot, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What ctrl_param holds each time "devs" is read, which is what calls the firmware."""
    sent: list[str] = []
    read_text = Path.read_text

    def read(path: Path, encoding: str | None = None) -> str:
        if path == console.path / DEBUG / "devs":
            assert console.read(f"{DEBUG}/dev_id") == "0x600c4"
            sent.append(console.read(f"{DEBUG}/ctrl_param"))
        return read_text(path, encoding=encoding)

    monkeypatch.setattr(Path, "read_text", read)
    return sent


def test_a_size_waits_for_the_next_start(
    console: FakeRoot, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = VideoMemoryControl(console.path, record)

    sent = sent_sizes(console, monkeypatch)

    control.write(8)

    assert sent == ["0x2000"]
    assert (console.read(f"{DEBUG}/dev_id"), console.read(f"{DEBUG}/ctrl_param")) == ("0", "0")
    memory = control.read()
    assert memory is not None
    assert (memory.now_mb, memory.written_gb) == (10_240, 8)

    console.write(BOOT, "second")
    split(console, 8)
    memory = VideoMemoryControl(console.path, record).read()
    assert memory is not None
    assert (memory.now_mb, memory.system_mb, memory.written_gb) == (8_192, 15_613, None)


def test_auto_is_told_until_the_bios_sets_another_size(console: FakeRoot, record: Path) -> None:
    VideoMemoryControl(console.path, record).write(0)

    starts = (("second", 4, True), ("third", 4, True), ("fourth", 6, False), ("fifth", 4, False))
    for boot, size, auto in starts:
        console.write(BOOT, boot)
        split(console, size)
        memory = VideoMemoryControl(console.path, record).read()
        assert memory is not None
        assert (memory.auto, memory.written_gb) == (auto, None)


def test_a_size_written_under_auto_leaves_auto_for_now(console: FakeRoot, record: Path) -> None:
    control = VideoMemoryControl(console.path, record)
    control.write(0)
    console.write(BOOT, "second")
    control.read()

    control.write(8)

    memory = control.read()
    assert memory is not None
    assert (memory.auto, memory.written_gb) == (True, 8)


@pytest.mark.parametrize("size", [-1, 17, 8192])
def test_only_the_sizes_of_the_scale_are_written(
    console: FakeRoot, record: Path, size: int
) -> None:
    with pytest.raises(ValueError, match="No such size"):
        VideoMemoryControl(console.path, record).write(size)

    assert console.read(f"{DEBUG}/dev_id") == "0x00000000"


def test_a_refused_size_is_not_remembered(console: FakeRoot, record: Path) -> None:
    console.write(f"{DEBUG}/devs", "DEVS(0x600c4, 0x2000) = 0x0")

    with pytest.raises(RuntimeError, match="refused"):
        VideoMemoryControl(console.path, record).write(8)

    assert not record.exists()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("sys/class/dmi/id/board_name", "RC75XA"),
        (f"{GPU}/device", "0x7480"),
        ("sys/firmware/acpi/tables/DSDT", "another firmware"),
        (f"{DEBUG}/dev_id", ""),
        (f"{GPU}/mem_info_vram_total", ""),
    ],
)
def test_nothing_is_offered_or_written_where_the_firmware_is_not_known(
    console: FakeRoot, record: Path, path: str, value: str
) -> None:
    console.write(path, value)
    control = VideoMemoryControl(console.path, record)

    assert control.read() is None
    with pytest.raises(RuntimeError, match="cannot be set"):
        control.write(8)
    assert console.read(f"{DEBUG}/ctrl_param") == "0x00000000"


@pytest.mark.parametrize(
    ("model", "sizes"),
    [
        (("RC72LA", "RC72LA.313", "0x15bf"), {0: "0x0", 1: "0x400", 16: "0x4000"}),
        (("RC73YA", "RC73YA.321", "0x163f"), {0: "0x0", 1: "0x2", 8: "0x10"}),
        (("RC73XA", "RC73XA.303", "0x150e"), {0: "0x0", 1: "0x400", 16: "0x4000"}),
        (("RC74XA", "RC74XA.303", "0x150e"), {0: "0x0", 1: "0x2", 16: "0x20"}),
    ],
)
def test_each_model_takes_the_size_in_its_own_unit(
    console: FakeRoot,
    record: Path,
    monkeypatch: pytest.MonkeyPatch,
    model: tuple[str, str, str],
    sizes: dict[int, str],
) -> None:
    board, bios, gpu = model
    console.write("sys/class/dmi/id/board_name", board)
    console.write("sys/class/dmi/id/bios_version", bios)
    console.write(f"{GPU}/device", gpu)
    control = VideoMemoryControl(console.path, record)
    sent = sent_sizes(console, monkeypatch)

    for size in sizes:
        control.write(size)
    with pytest.raises(ValueError, match="No such size"):
        control.write(max(sizes) + 1)

    assert sent == list(sizes.values())


def test_a_firmware_that_checks_nothing_is_written_only_in_the_versions_read(
    console: FakeRoot, record: Path
) -> None:
    console.write("sys/class/dmi/id/board_name", "RC73YA")
    console.write("sys/class/dmi/id/bios_version", "RC73YA.322")
    console.write(f"{GPU}/device", "0x163f")

    assert VideoMemoryControl(console.path, record).read() is None


@pytest.fixture
def rog_ally(console: FakeRoot) -> FakeRoot:
    """The first ROG Ally as in its owner's reports: 4 GB, set through the kernel's attribute."""
    console.write("sys/class/dmi/id/board_name", "RC71L")
    console.write("sys/class/dmi/id/bios_version", "RC71L.342")
    console.write("sys/firmware/acpi/tables/DSDT", "another firmware")
    console.write(f"{GPU}/device", "0x15bf")
    console.write(f"{ATTRIBUTE}/possible_values", "0;1;2;3;4;5;6;7;8")
    console.write(f"{ATTRIBUTE}/current_value", 4)
    split(console, 4)
    return console


def test_the_rog_ally_is_set_through_the_kernel(rog_ally: FakeRoot, record: Path) -> None:
    control = VideoMemoryControl(rog_ally.path, record)

    control.write(6)

    assert rog_ally.read(f"{ATTRIBUTE}/current_value") == "6"
    assert rog_ally.read(f"{DEBUG}/dev_id") == "0x00000000"
    memory = control.read()
    assert memory is not None
    assert (memory.now_mb, memory.top_gb, memory.written_gb) == (4096, 8, 6)
    with pytest.raises(ValueError, match="No such size"):
        control.write(9)


@pytest.mark.parametrize(("name", "value"), [("possible_values", "0;1;2;3"), ("current_value", "")])
def test_the_rog_ally_needs_the_attribute_as_it_is_known(
    rog_ally: FakeRoot, record: Path, name: str, value: str
) -> None:
    rog_ally.write(f"{ATTRIBUTE}/{name}", value)

    assert VideoMemoryControl(rog_ally.path, record).read() is None


@pytest.mark.parametrize(("bios", "offered"), [("RC71L.322", False), ("RC71L.323", True)])
def test_the_rog_ally_needs_a_bios_that_knows_every_size(
    rog_ally: FakeRoot, record: Path, bios: str, offered: bool
) -> None:
    rog_ally.write("sys/class/dmi/id/bios_version", bios)
    rog_ally.write(f"{ATTRIBUTE}/current_value", 0)

    assert (VideoMemoryControl(rog_ally.path, record).read() is not None) == offered


def test_a_size_the_kernel_refuses_is_not_remembered(
    rog_ally: FakeRoot, record: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> int:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(Path, "write_text", refuse)

    with pytest.raises(RuntimeError, match="refused"):
        VideoMemoryControl(rog_ally.path, record).write(6)

    assert not record.exists()


def test_a_failed_call_leaves_nothing_to_send(console: FakeRoot, record: Path) -> None:
    (console.path / DEBUG / "devs").unlink()

    with pytest.raises(FileNotFoundError):
        VideoMemoryControl(console.path, record).write(8)

    assert (console.read(f"{DEBUG}/dev_id"), console.read(f"{DEBUG}/ctrl_param")) == ("0", "0")
    assert not record.exists()


def test_a_size_waits_though_its_record_cannot_be_saved(console: FakeRoot, tmp_path: Path) -> None:
    (tmp_path / "file").write_text("", encoding="utf-8")
    control = VideoMemoryControl(console.path, tmp_path / "file" / "vram.json")

    control.write(8)

    memory = control.read()
    assert memory is not None
    assert memory.written_gb == 8


def test_a_changed_block_is_not_the_known_firmware(console: FakeRoot, record: Path) -> None:
    table = console.path / "sys/firmware/acpi/tables/DSDT"
    table.write_bytes(READS + if_block(b"wrote"))

    assert VideoMemoryControl(console.path, record).read() is None


@pytest.mark.parametrize("text", ["{", "[]", '{"version": 2}', '{"version": 1, "size_gb": "8"}'])
def test_a_damaged_record_is_none(console: FakeRoot, record: Path, text: str) -> None:
    record.parent.mkdir()
    record.write_text(text, encoding="utf-8")

    memory = VideoMemoryControl(console.path, record).read()

    assert memory is not None
    assert memory.written_gb is None


def test_blocks_are_cut_by_their_own_length() -> None:
    assert blocks(b"\xa0" + READS + b"tail" + WRITES + b"tail") == [READS, WRITES]
    assert blocks(DEVICE_TEST) == []
