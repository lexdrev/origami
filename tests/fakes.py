# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import tarfile
import time
from pathlib import Path

from origami.proc import CommandError


class FakeRoot:
    """Fake filesystem root; attribute values end with a newline, as in sysfs."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.product = "1B4C"
        """USB product of the controller whose interfaces hidraw() adds."""

    def write(self, relative: str, value: object) -> Path:
        target = self.path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"{value}\n", encoding="utf-8")
        return target

    def read(self, relative: str) -> str:
        """An attribute's value. Sysfs never shows one half written; this file reads empty while
        another thread writes it anew, so it is read again, for a second at most."""
        target = self.path / relative
        deadline = time.monotonic() + 1
        text = target.read_text(encoding="utf-8").strip()
        while not text and time.monotonic() < deadline:
            text = target.read_text(encoding="utf-8").strip()
        return text

    def hwmon(self, index: int, name: str, **attributes: object) -> Path:
        device = f"sys/class/hwmon/hwmon{index}"
        self.write(f"{device}/name", name)
        for attribute, value in attributes.items():
            self.write(f"{device}/{attribute}", value)
        return self.path / device

    def hidraw(
        self,
        index: int,
        *,
        driver: str,
        phys: str,
        hid_id: int | None = None,
        descriptor: bytes = b"",
    ) -> Path:
        """Add a hidraw device; its node is a FIFO the test writes reports into.

        As in sysfs, hidrawN/device links to the HID device's folder, named by its id.
        """
        number = 0x100 + index if hid_id is None else hid_id
        device = self.path / "sys/devices/hid" / f"0003:0B05:{self.product}.{number:04X}"
        self.write(f"{device.relative_to(self.path)}/uevent", f"DRIVER={driver}\nHID_PHYS={phys}")
        (device / "report_descriptor").write_bytes(descriptor)
        hidraw = self.path / "sys/class/hidraw" / f"hidraw{index}"
        hidraw.mkdir(parents=True)
        (hidraw / "device").symlink_to(device)
        node = self.path / "dev" / f"hidraw{index}"
        node.parent.mkdir(parents=True, exist_ok=True)
        os.mkfifo(node)
        return node

    def ally_controller(self) -> Path:
        """The controller's hidraw devices as on the console; returns the configuration node."""
        self.hidraw(0, driver="asus", phys="usb-0000:66:00.0-4/input0", hid_id=1)
        self.hidraw(2, driver="asus", phys="usb-0000:66:00.0-4/input3", hid_id=5)
        node = self.hidraw(5, driver="asus_rog_ally", phys="usb-0000:66:00.0-4/input2", hid_id=3)
        self.hidraw(
            6,
            driver="asus_rog_ally",
            phys="usb-0000:66:00.0-4/input5",
            hid_id=7,
            descriptor=ALLY_X_GAMEPAD_DESCRIPTOR,
        )
        self.hidraw(7, driver="hid-generic", phys="", hid_id=8)
        return node

    def rog_ally_controller(self) -> Path:
        """The ROG Ally (RC71L) controller as its owner's report shows it: interfaces 0-2 only.

        Its gamepad is a separate Xbox 360 controller (xpad). Returns the configuration node.
        """
        self.product = "1ABE"
        phys = "usb-0000:09:00.3-3/input"
        self.hidraw(0, driver="asus", phys=f"{phys}0", hid_id=1)
        self.hidraw(1, driver="asus", phys=f"{phys}1", hid_id=2)
        return self.hidraw(2, driver="asus_rog_ally", phys=f"{phys}2", hid_id=3)

    def cpus(self, fast: int = 3, dense: int = 5, *, dense_top: int = 3_324_676) -> None:
        """The cores as the Ally X has them: the fast ones first, two threads a core, the second
        threads numbered after all the first ones, each CPU with a cpufreq policy. The boost is off.
        """
        count = fast + dense
        base = "sys/devices/system/cpu"
        self.write(f"{base}/cpu0/acpi_cppc/nominal_freq", 2000)
        for core in range(count):
            for cpu in (core, core + count):
                policy = f"{base}/cpufreq/policy{cpu}"
                self.write(f"{policy}/scaling_max_freq", 2_000_000)
                self.write(f"{policy}/cpuinfo_max_freq", 2_000_000)
                self.write(f"{policy}/amd_pstate_max_freq", 5_090_910 if core < fast else dense_top)
                self.write(f"{policy}/scaling_cur_freq", 1_990_000)

    def home(self) -> Path:
        """Add the user's home; returns it."""
        home = self.path / "home" / "user"
        home.mkdir(parents=True, exist_ok=True)
        return home


ALLY_X_GAMEPAD_DESCRIPTOR = bytes.fromhex(
    "05010905a101850ba10009300931150026ffff350046ffff950275108102c0a10009330934150026"
    "ffff950275108102c005010932150026ff039501750a810215002500750695018103050109351500"
    "26ff039501750a81021500250075069501810305091901290e150025017501950e81029501750281"
    "0105010939150125083500463b016514750495018102950175048101050f0921850da10209971500"
    "2501750495019102150025007504950191030970150025647508950491020950660110550e150026"
    "ff0075089501910209a7150026ff0075089501910265005500097c150026ff00750895019102c0c0"
)
"""Report descriptor of the Ally X gamepad interface (input5), read on the console."""


class FakeBpfProgram:
    """A HID-BPF program as the kernel would hold it: where it is attached and its map values."""

    def __init__(self, path: Path, ops: str, hid_id: int) -> None:
        self.path = path
        self.ops = ops
        self.hid_id = hid_id
        self.maps: dict[str, list[bytes]] = {}
        self.closed = False

    def update(self, map_name: str, key: bytes, value: bytes) -> None:
        assert not self.closed
        assert key == bytes(4)
        self.maps.setdefault(map_name, []).append(value)

    def close(self) -> None:
        self.closed = True


class FakeHidBpf:
    """Attaches fake HID-BPF programs, in place of libbpf."""

    def __init__(self) -> None:
        self.programs: list[FakeBpfProgram] = []

    def __call__(self, path: Path, ops: str, hid_id: int) -> FakeBpfProgram:
        program = FakeBpfProgram(path, ops, hid_id)
        self.programs.append(program)
        return program

    def attached(self) -> list[FakeBpfProgram]:
        return [program for program in self.programs if not program.closed]


class FakeDisplay:
    """gamescope's root window as xprop sees it: CARDINAL properties by name, and every call.

    A program fed to an interpreter is kept as text, and runs without a word.
    """

    def __init__(self) -> None:
        self.properties: dict[str, int] = {}
        self.calls: list[tuple[tuple[str, ...], tuple[int, int] | None]] = []
        self.programs: list[str] = []

    async def run(self, *args: str, user: tuple[int, int] | None = None) -> str:
        return self._answer(args, user)

    def run_blocking(
        self,
        *args: str,
        timeout: float,
        user: tuple[int, int] | None = None,
        feed: str | None = None,
    ) -> str:
        assert timeout > 0
        if feed is None:
            return self._answer(args, user)
        self.calls.append((args, user))
        self.programs.append(feed)
        return ""

    def _answer(self, args: tuple[str, ...], user: tuple[int, int] | None) -> str:
        self.calls.append((args, user))
        if "-set" in args:
            self.properties[args[-2]] = int(args[-1])
            return ""
        atom = args[-1]
        if atom not in self.properties:
            return f"{atom}:  not found.\n"
        return f"{atom}(CARDINAL) = {self.properties[atom]}\n"


def capability_map(*, left: str, right: str, held: str) -> str:
    """InputPlumber's map of the ROG Xbox Allys, cut to what ORIGAMI reads."""
    keys = {"KeyF16": "Keyboard", "KeyF21": held, "KeyF14": left, "KeyF15": right}
    return "id: aly2\nmapping:\n" + "".join(
        f"  - name: {key}\n"
        f"    source_events:\n"
        f"      - keyboard: {key}\n"
        f"    target_event:\n"
        f"      gamepad:\n"
        f"        button: {button}\n"
        for key, button in keys.items()
    )


STOCK_PROFILE_PATH = "/usr/share/inputplumber/profiles/default.yaml"
STEAM_X_MAPPING = """- name: Keyboard
  source_event:
    gamepad:
      button: Keyboard
  target_events:
  - gamepad:
      button: Guide
  - gamepad:
      button: North
"""
EMPTIED_MAPPING = """- name: Keyboard (ORIGAMI has the button)
  source_event:
    gamepad:
      button: Keyboard
  target_events: []
"""
# InputPlumber's own profile as GetProfileYaml gives it (0.86.1 on the console, 2026-12-19),
# without its mappings for the other dials.
STOCK_PROFILE = f"""version: 1
kind: DeviceProfile
name: Default
mapping:
- name: LeftTop
  source_event:
    gamepad:
      button: LeftTop
  target_events:
  - gamepad:
      button: LeftPaddle1
{STEAM_X_MAPPING}- name: QuickAccess2
  source_event:
    gamepad:
      button: QuickAccess2
  target_events:
  - gamepad:
      button: Screenshot
- name: Left Dial Clockwise
  source_event:
    gamepad:
      dial:
        name: LeftStickDial
        direction: clockwise
  target_events:
  - keyboard: KeyVolumeUp
"""
# The same as InputPlumber gave it back with the mapping ORIGAMI empties (the console again).
SILENT_PROFILE = STOCK_PROFILE.replace(STEAM_X_MAPPING, EMPTIED_MAPPING)


class FakeInputPlumber:
    """InputPlumber as busctl shows it: the built-in controller's device and the profile it holds.

    `files` are the profiles it loads from their paths; it starts with the one at `path`. While
    `down`, as when it restarts, every call fails.
    """

    DEVICE = "/org/shadowblip/InputPlumber/CompositeDevice0"

    def __init__(self, files: dict[str, str], path: str = STOCK_PROFILE_PATH) -> None:
        self.files = files
        self.path = path
        self.text = files[path]
        self.loaded: list[str] = []
        """What it was told to load, in order: a path, or a profile's text."""
        self.calls = 0
        self.down = False

    def restart(self) -> None:
        """It holds its own profile again, as whenever it starts."""
        self.path, self.text = STOCK_PROFILE_PATH, self.files[STOCK_PROFILE_PATH]

    def run_blocking(self, *args: str, timeout: float) -> str:
        assert timeout > 0
        self.calls += 1
        if self.down:
            raise CommandError("busctl exited with 1: The name is not activatable")
        if "tree" in args:
            return f"/org/shadowblip/InputPlumber\n{self.DEVICE}\n"
        if "get-property" in args:
            # Its sources are the nodes of FakeRoot.ally_controller().
            sources = ["/dev/hidraw5", "/dev/hidraw6"]
            values = {"SourceDevicePaths": sources, "ProfilePath": self.path}
            return json.dumps({"data": values[args[-1]]})
        match args[-3:]:
            case (_, _, "GetProfileYaml"):
                return json.dumps({"data": [self.text]})
            case ("LoadProfileFromYaml", "s", text):
                self.path, self.text = "", text
            case ("LoadProfilePath", "s", path):
                self.path, self.text = path, self.files[path]
            case _:
                raise AssertionError(f"Unexpected call to InputPlumber: {args}")
        self.loaded.append(args[-1])
        return ""


def _remove_tree(target: Path) -> None:
    if target.is_symlink():
        target.unlink()
    else:
        shutil.rmtree(target, ignore_errors=True)


def _remove_empty(folder: Path) -> None:
    if any(folder.iterdir()):
        raise CommandError("rmdir exited with 1: Directory not empty", 1)
    folder.rmdir()


def _unlink(targets: list[str]) -> None:
    for target in targets:
        Path(target).unlink(missing_ok=True)


class FakeUser:
    """The programs ORIGAMI runs as the user to write into their home, done on the test's files."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.users: list[tuple[int, int] | None] = []
        self.failing: str | None = None
        self.rereads: list[Path] = []
        """The files of Steam's whose first byte was written over itself, for the overlay to see."""

    def __call__(
        self,
        *args: str,
        timeout: float,
        user: tuple[int, int] | None = None,
        feed: str | None = None,
    ) -> str:
        assert timeout > 0
        self.calls.append(args)
        self.users.append(user)
        if args[0] == self.failing:
            raise CommandError(f"{args[0]} exited with 1: no", 1)
        match args:
            case ("mkdir", "-p", folder):
                Path(folder).mkdir(parents=True, exist_ok=True)
            case ("dd", target, "status=none") | ("dd", target, "conv=fsync", "status=none"):
                assert feed is not None
                Path(target.removeprefix("of=")).write_text(feed, encoding="utf-8")
            case ("chmod", mode, target):
                Path(target).chmod(int(mode, 8))
            case ("mv", "-f", source, target):
                Path(source).replace(target)
            case ("rm", "-f", *targets):
                _unlink(targets)
            case ("rmdir", folder):
                _remove_empty(Path(folder))
            case ("sync", "-f", _):
                pass
            case ("dd", source, target, "bs=1", "count=1", "conv=notrunc,nocreat", "status=none"):
                assert source.removeprefix("if=") == target.removeprefix("of=")
                self.rereads.append(Path(source.removeprefix("if=")))
            case ("rm", "-rf", "--one-file-system", "--", target):
                _remove_tree(Path(target))
            case ("head", "-c", size, source):
                return Path(source).read_bytes()[: int(size)].decode(errors="replace")
            case _:
                assert self._unpacks(args), f"Unexpected command: {args}"
        return ""

    @staticmethod
    def _unpacks(args: tuple[str, ...]) -> bool:
        """Do what unpacks a Proton build; False for any other program."""
        match args:
            case ("setpriv", "--pdeathsig", "TERM", "tar", "--no-same-owner", "-xzf", archive, *to):
                assert to[0] == "-C"
                with tarfile.open(archive) as packed:
                    packed.extractall(to[1], filter="data")
            case ("mv", "-T", "--", source, target):
                Path(source).rename(target)
            case _:
                return False
        return True


def own_layer(folder: Path) -> Path:
    """ORIGAMI's own builds of vkBasalt, as the plugin's zip has them; returns their folder."""
    for build in ("lib64", "lib32"):
        (folder / build).mkdir(parents=True, exist_ok=True)
        (folder / build / "libvkbasalt.so").touch()
    return folder


def shortcuts_vdf(*shortcuts: tuple[int, str, str]) -> bytes:
    """Steam's binary list of shortcuts: each one's app id, name and program."""
    body = b""
    for index, (app_id, name, program) in enumerate(shortcuts):
        body += b"\x00" + str(index).encode() + b"\x00"
        body += b"\x02appid\x00" + app_id.to_bytes(4, "little")
        body += b"\x01AppName\x00" + name.encode() + b"\x00"
        body += b"\x01Exe\x00" + f'"{program}"'.encode() + b"\x00"
        body += b"\x01StartDir\x00" + f'"{Path(program).parent}"'.encode() + b"\x00"
        body += b"\x08"
    return b"\x00shortcuts\x00" + body + b"\x08\x08"


class FakeSteam:
    """Steam's folder in a user's home: its libraries, games, caches and prefixes."""

    def __init__(self, home: Path) -> None:
        self.folder = home / ".local" / "share" / "Steam"
        self.libraries: dict[Path, list[int]] = {}
        self.content: dict[Path, str] = {}
        self.library(self.folder)

    def library(self, path: Path, *, mounted: bool = True, content_id: str = "") -> Path:
        """Add a library; one that is not mounted stays in Steam's list with its games."""
        self.libraries[path] = []
        self.content[path] = content_id
        if mounted:
            (path / "steamapps").mkdir(parents=True, exist_ok=True)
        self._list()
        return path

    def install(
        self, app_id: int, name: str, library: Path | None = None, folder: str | None = None
    ) -> None:
        """A game Steam has installed: in its list, and with a manifest in a mounted library."""
        library = library or self.folder
        self.libraries[library].append(app_id)
        self._list()
        apps = library / "steamapps"
        if not apps.is_dir():
            return
        folder = folder or name
        text = (
            f'"AppState"\n{{\n\t"appid"\t\t"{app_id}"\n\t"name"\t\t"{name}"\n'
            f'\t"installdir"\t\t"{folder}"\n\t"UserConfig"\n\t{{\n\t\t"language"\t\t"english"\n\t}}\n}}\n'
        )
        (apps / f"appmanifest_{app_id}.acf").write_text(text, encoding="utf-8")
        self.game_folder(folder, library)

    def assign(self, builds: dict[int, str]) -> None:
        """Steam's settings with the Proton builds given to games by hand."""
        games = "".join(
            f'\t\t\t\t\t"{app}"\n\t\t\t\t\t{{\n\t\t\t\t\t\t"name"\t\t"{name}"\n'
            '\t\t\t\t\t\t"config"\t\t""\n\t\t\t\t\t\t"priority"\t\t"250"\n\t\t\t\t\t}\n'
            for app, name in builds.items()
        )
        text = (
            '"InstallConfigStore"\n{\n\t"Software"\n\t{\n\t\t"Valve"\n\t\t{\n\t\t\t"Steam"\n\t\t\t{\n'
            f'\t\t\t\t"CompatToolMapping"\n\t\t\t\t{{\n{games}\t\t\t\t}}\n'
            "\t\t\t}\n\t\t}\n\t}\n}\n"
        )
        (self.folder / "config").mkdir(exist_ok=True)
        (self.folder / "config" / "config.vdf").write_text(text, encoding="utf-8")

    def game_folder(self, name: str, library: Path | None = None, size: int = 5000) -> Path:
        folder = (library or self.folder) / "steamapps" / "common" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "game.bin").write_bytes(b"g" * size)
        return folder

    def shaders(self, app_id: int | str, library: Path | None = None, size: int = 9000) -> Path:
        cache = (library or self.folder) / "steamapps" / "shadercache" / str(app_id)
        (cache / "fozpipelinesv6").mkdir(parents=True, exist_ok=True)
        (cache / "fozpipelinesv6" / "steamapp_pipeline_cache.foz").write_bytes(b"s" * size)
        return cache

    def prefix(
        self, app_id: int | str, library: Path | None = None, saves: str | None = "Game"
    ) -> Path:
        """A game's prefix: Windows itself and, with `saves`, a folder the game made for them."""
        prefix = (library or self.folder) / "steamapps" / "compatdata" / str(app_id)
        windows = prefix / "pfx" / "drive_c" / "windows"
        windows.mkdir(parents=True, exist_ok=True)
        (windows / "system32.dll").write_bytes(b"w" * 20000)
        local = prefix / "pfx" / "drive_c" / "users" / "steamuser" / "AppData" / "Local"
        (local / "Microsoft").mkdir(parents=True, exist_ok=True)
        if saves is not None:
            (local / saves).mkdir()
            (local / saves / "save.sav").write_bytes(b"v" * 3000)
        return prefix

    def shortcuts(self, data: bytes, user: str = "1001") -> None:
        config = self.folder / "userdata" / user / "config"
        config.mkdir(parents=True, exist_ok=True)
        (config / "shortcuts.vdf").write_bytes(data)

    def _list(self) -> None:
        text = '"libraryfolders"\n{\n'
        for index, (path, apps) in enumerate(self.libraries.items()):
            games = "".join(f'\t\t\t"{app}"\t\t"1000"\n' for app in apps)
            text += f'\t"{index}"\n\t{{\n\t\t"path"\t\t"{path}"\n\t\t"label"\t\t""\n'
            text += f'\t\t"contentid"\t\t"{self.content[path]}"\n'
            text += f'\t\t"apps"\n\t\t{{\n{games}\t\t}}\n\t}}\n'
        text += "}\n"
        (self.folder / "steamapps").mkdir(parents=True, exist_ok=True)
        (self.folder / "steamapps" / "libraryfolders.vdf").write_text(text, encoding="utf-8")


def proton_build(steam: Path, folder: str, name: str, version: str, *, picks: bool = True) -> Path:
    """A Proton build in Steam's folder; one that `picks` knows the variable of FSR 4's model."""
    tool = steam / "compatibilitytools.d" / folder
    wine = tool / "files" / "lib" / "wine" / "x86_64-unix"
    wine.mkdir(parents=True)
    words = b"\0FSR4_UPGRADE\0FSR4_MODEL\0int8_lite\0" if picks else b"\0FSR4_UPGRADE\0"
    (wine / "win32u.so").write_bytes(b"\x7fELF" + words)
    (tool / "version").write_text(version, encoding="utf-8")
    (tool / "compatibilitytool.vdf").write_text(
        '"compatibilitytools"\n{\n  "compat_tools"\n  {\n'
        f'    "{name}" // Internal name of this tool\n    {{\n'
        f'      "install_path" "."\n      "display_name" "{name} title"\n    }}\n  }}\n}}\n',
        encoding="utf-8",
    )
    return tool


def steam_game_process(root: Path, pid: int, *variables: str, maps: str = "") -> None:
    """A process as /proc shows it, with its environment and the files it has mapped."""
    folder = root / "proc" / str(pid)
    folder.mkdir(parents=True)
    (folder / "environ").write_bytes(b"\0".join(item.encode() for item in variables) + b"\0")
    (folder / "maps").write_text(maps, encoding="utf-8")


STEAM_PROCESS = 4321


def steam_client(root: Path, home: Path, *, name: str, ticks: int, boot: int) -> None:
    """Steam as /proc shows it, started `ticks` of the clock after the system booted at `boot`.

    `name` is the program that has the number Steam wrote down: "steam" while Steam runs.
    """
    (home / ".steam").mkdir(parents=True, exist_ok=True)
    (home / ".steam" / "steam.pid").write_text(f"{STEAM_PROCESS}\n", encoding="ascii")
    folder = root / "proc" / str(STEAM_PROCESS)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comm").write_text(f"{name}\n", encoding="utf-8")
    before = "S 1 2 2 0 -1 4194560 100 0 0 0 5 6 0 0 20 0 30 0"
    stat = f"{STEAM_PROCESS} (st (e) am) {before} {ticks} 1000\n"
    (folder / "stat").write_text(stat, encoding="utf-8")
    (root / "proc" / "stat").write_text(f"cpu 1 2 3\nbtime {boot}\nprocesses 5\n", encoding="ascii")
