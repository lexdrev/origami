# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The part of the memory the firmware sets apart for the graphics, as Armoury Crate sets it.

ASUS's WMI device 0x000600C4 takes the size, and the firmware splits the memory by it at the next
start. The kernel's asus-armoury knows only the older 0x000600C1, which the ROG Xbox Ally X does not
have, so the size goes through the debugfs files of asus-nb-wmi (8 GB written and seen after a
restart on the console, 2026-12-22).

The unit differs between models, megabytes here and blocks of 512 MB on the ROG Flow Z13, and the
firmware checks nothing it is sent. The size is therefore written only with a BIOS it was tried on:
the table alone does not tell the unit, which hangs on a flag the BIOS sets as it starts.
"""

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from origami.device import DMI
from origami.fsutil import atomic_write_text
from origami.jsonio import JsonValue, expect_bool, parse_object
from origami.sysfs import HWMON, read_int, read_text

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1

GPUS = {"RC73XA": "0x150e"}
"""The consoles whose size ORIGAMI sets, with the PCI device of their own graphics: a second AMD
card may be plugged in."""

DEVICE = 0x000600C4
AUTO = 0
"""The firmware picks the size itself."""
TOP_GB = 16
MB_PER_GB = 1024

BIOSES = frozenset({"RC73XA.319"})
"""The BIOS versions a size was written with and seen after a restart."""
DSDT = Path("sys/firmware/acpi/tables/DSDT")
KNOWN_CODE = frozenset(
    {
        # Reads the size and lists the sizes there are, in MB.
        "cb631ef94532ceda31c769ce2a32b27e38a252ce86dd279f3b73e59e4596406a",
        # Takes a new size.
        "81108ddb9d21bf8dda585e353f80a4a2d21e4ab8ec2dbc8c958096bfff21dcbd",
    }
)
"""SHA-256 of the DSDT's two blocks for the device in those versions."""
IF_OP = 0xA0
DEVICE_TEST = b"\x93IIA0\x0c" + DEVICE.to_bytes(4, "little")
"""AML of "IIA0 == 0x000600C4", which both blocks start with."""

DEBUG = Path("sys/kernel/debug/asus-nb-wmi")
ACCEPTED = re.compile(r"= 0x1$")
"""The end of "DEVS(0x600c4, 0x2000) = 0x1"."""

BOOT_ID = Path("proc/sys/kernel/random/boot_id")
MEMINFO = Path("proc/meminfo")


@dataclass(frozen=True, slots=True)
class VideoMemory:
    now_mb: int
    """The size this start of the console has."""
    used_mb: int
    """What the graphics take now, with what they borrow from the shared memory once the size is
    not enough: it may be more than now_mb, and is what performance overlays show."""
    system_mb: int
    """What the system and the games have besides."""
    auto: bool
    """ORIGAMI wrote Auto, and the size is still the one the firmware picked for it."""
    written_gb: int | None
    """The size written since the start, 0 for Auto; None while the next start changes nothing."""


@dataclass(frozen=True, slots=True)
class Written:
    """The last size ORIGAMI wrote. The firmware does not tell it through the kernel."""

    size_gb: int
    boot: str
    """The start of the console it was written in."""
    was_auto: bool
    auto_mb: int | None = None
    """What the firmware picked for Auto, once a start has shown it."""


class VideoMemoryControl:
    """Reads and writes the size; every method blocks briefly."""

    def __init__(self, root: Path, record: Path) -> None:
        self._root = root
        self._record = record
        self._known: bool | None = None
        self._written: Written | None = None
        self._loaded = False

    def read(self) -> VideoMemory | None:
        """The memory now, or None where ORIGAMI cannot set the size."""
        gpu = self._gpu()
        boot = read_text(self._root / BOOT_ID)
        if gpu is None or boot is None or not self._known_firmware() or not self._writable():
            return None
        now = _megabytes(gpu / "mem_info_vram_total")
        own, borrowed = (_megabytes(gpu / f"mem_info_{kind}_used") for kind in ("vram", "gtt"))
        system = _system_megabytes(self._root)
        if now is None or own is None or borrowed is None or system is None:
            return None
        used = own + borrowed
        written = self._last()
        if written is not None and written.boot == boot:
            return VideoMemory(now, used, system, written.was_auto, written.size_gb)
        return VideoMemory(now, used, system, self._is_auto(written, now), None)

    def write(self, size_gb: int) -> None:
        """Have the next start of the console set `size_gb` apart, or as much as the firmware picks.

        Raise ValueError for a size off the scale and RuntimeError where it cannot be written.
        """
        if not AUTO <= size_gb <= TOP_GB:
            raise ValueError(f"No such size of the video memory: {size_gb} GB")
        memory = self.read()
        boot = read_text(self._root / BOOT_ID)
        if memory is None or boot is None:
            raise RuntimeError("The video memory cannot be set on this console")
        reply = self._send(size_gb * MB_PER_GB)
        log.info("Video memory: %s", reply)
        if not ACCEPTED.search(reply):
            raise RuntimeError(f"The firmware refused the size: {reply}")
        self._save(Written(size_gb, boot, memory.auto))

    def _send(self, size: int) -> str:
        debug = self._root / DEBUG
        try:
            (debug / "dev_id").write_text(f"{DEVICE:#x}\n", encoding="utf-8")
            (debug / "ctrl_param").write_text(f"{size:#x}\n", encoding="utf-8")
            if (_hex(debug / "dev_id"), _hex(debug / "ctrl_param")) != (DEVICE, size):
                raise RuntimeError("The driver did not take the size, so nothing was sent")
            # Reading "devs" is what calls the firmware.
            return (debug / "devs").read_text(encoding="utf-8").strip()
        finally:
            # Left set, the size would be sent again by anything that reads the folder.
            (debug / "dev_id").write_text("0\n", encoding="utf-8")
            (debug / "ctrl_param").write_text("0\n", encoding="utf-8")

    def _gpu(self) -> Path | None:
        device = GPUS.get(read_text(self._root / DMI / "board_name") or "")
        if device is None:
            return None
        return next(
            (
                gpu
                for hwmon in sorted((self._root / HWMON).glob("hwmon*"))
                if read_text((gpu := hwmon / "device") / "device") == device
            ),
            None,
        )

    def _known_firmware(self) -> bool:
        # The table stays as it is until the console restarts, and the plugin with it.
        if self._known is None:
            if read_text(self._root / DMI / "bios_version") not in BIOSES:
                log.info("The video memory is not offered: ORIGAMI does not know this BIOS")
                self._known = False
                return False
            try:
                table = (self._root / DSDT).read_bytes()
            except OSError as error:
                log.warning("Cannot read the firmware's table: %s", error)
                return False
            code = frozenset(hashlib.sha256(block).hexdigest() for block in blocks(table))
            self._known = code == KNOWN_CODE
            if not self._known:
                log.warning("The firmware sets the video memory in a way ORIGAMI does not know")
        return self._known

    def _writable(self) -> bool:
        """With Secure Boot on, the kernel keeps debugfs closed even to root."""
        return _hex(self._root / DEBUG / "dev_id") is not None

    def _is_auto(self, written: Written | None, now: int) -> bool:
        if written is None or written.size_gb != AUTO:
            return False
        if written.auto_mb is None:
            # The first start since: this is what the firmware picked.
            self._save(Written(AUTO, written.boot, written.was_auto, now))
            return True
        if written.auto_mb != now:
            # Chosen in the BIOS since, and so is Auto's own size should it come back.
            self._save(Written(now // MB_PER_GB, written.boot, was_auto=False))
            return False
        return True

    def _last(self) -> Written | None:
        if not self._loaded:
            self._written, self._loaded = self._load(), True
        return self._written

    def _load(self) -> Written | None:
        text = read_text(self._record)
        if text is None:
            return None
        try:
            return _parse(parse_object(text))
        except ValueError as error:
            log.warning("Video memory record not read: %s", error)
            return None

    def _save(self, written: Written) -> None:
        self._written, self._loaded = written, True
        document: dict[str, JsonValue] = {
            "version": SCHEMA_VERSION,
            "size_gb": written.size_gb,
            "boot": written.boot,
            "was_auto": written.was_auto,
            "auto_mb": written.auto_mb,
        }
        try:
            atomic_write_text(self._record, json.dumps(document, indent=2) + "\n")
        except OSError as error:
            # The firmware has the size all the same; only the next start forgets who set it.
            log.warning("Video memory record not saved: %s", error)


def blocks(table: bytes) -> list[bytes]:
    """The DSDT's If blocks that serve the video memory's device, whole."""
    found: list[bytes] = []
    for match in re.finditer(re.escape(DEVICE_TEST), table):
        # An If block is its opcode, its length in one to four bytes, the condition and the body.
        # The length counts itself.
        for width in range(1, 5):
            start = match.start() - width - 1
            if start < 0 or table[start] != IF_OP:
                continue
            length = _package_length(table[start + 1 : match.start()])
            if length is not None:
                found.append(table[start : start + 1 + length])
                break
    return found


def _package_length(encoded: bytes) -> int | None:
    """An AML PkgLength; None when the first byte tells another width than the bytes given."""
    lead, rest = encoded[0], encoded[1:]
    if lead >> 6 != len(rest):
        return None
    if not rest:
        return lead & 0x3F
    return (lead & 0x0F) | int.from_bytes(rest, "little") << 4


def _parse(data: dict[str, JsonValue]) -> Written:
    size, boot, auto = data.get("size_gb"), data.get("boot"), data.get("auto_mb")
    if data.get("version") != SCHEMA_VERSION or type(size) is not int or not isinstance(boot, str):
        raise ValueError("unknown format")
    if auto is not None and type(auto) is not int:
        raise ValueError("auto_mb must be a number")
    return Written(size, boot, expect_bool("was_auto", data.get("was_auto")), auto)


def _megabytes(path: Path) -> int | None:
    size = read_int(path)
    return None if size is None else size // MB_PER_GB**2


def _system_megabytes(root: Path) -> int | None:
    match = re.search(r"^MemTotal:\s+(\d+) kB$", read_text(root / MEMINFO) or "", re.MULTILINE)
    return None if match is None else int(match[1]) // 1024


def _hex(path: Path) -> int | None:
    text = read_text(path)
    try:
        return None if text is None else int(text, 0)
    except ValueError:
        return None
