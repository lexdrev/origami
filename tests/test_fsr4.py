# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
from pathlib import Path

import pytest

from origami import fsr4
from origami.fsr4 import (
    Game,
    Run,
    assigned_builds,
    carried,
    clear_prefix,
    find_builds,
    find_games,
    library_ready,
    prefixes,
    read_build,
    runs,
    steam_started,
)

from fakes import FakeSteam, proton_build, shortcuts_vdf, steam_client, steam_game_process

SHORTCUT = 3293947715
"""A non-Steam game's id: Steam gives those from 2^31 up."""


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_games_with_amd_s_library_for_directx_12_are_found_by_name(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    card = steam.library(tmp_path / "card")
    steam.install(10, "Spider", folder="Spider Game")
    steam.install(20, "ghost", card)
    steam.install(30, "Old upscaler")
    steam.install(40, "Vulkan only")
    common = steam.folder / "steamapps" / "common"
    (common / "Spider Game" / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")
    deep = card / "steamapps" / "common" / "ghost" / "Game" / "Binaries" / "Win64" / "a" / "b"
    deep.mkdir(parents=True)
    (deep / "AMD_FidelityFX_Upscaler_DX12.dll").write_bytes(b"MZ")
    (common / "Old upscaler" / "ffx_fsr2_api_x64.dll").write_bytes(b"MZ")
    (common / "Vulkan only" / "amd_fidelityfx_vk.dll").write_bytes(b"MZ")

    assert find_games(steam.folder) == [Game(20, "ghost", False), Game(10, "Spider", False)]


def test_a_library_in_a_plugin_of_unreal_is_found(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    steam.install(10, "Unreal")
    plugins = steam.folder / "steamapps" / "common" / "Unreal" / "Engine" / "Plugins"
    folder = plugins / "Runtime" / "AMD" / "FSR" / "Binaries" / "ThirdParty" / "Win64"
    folder.mkdir(parents=True)
    (folder / "amd_fidelityfx_loader_dx12.dll").write_bytes(b"MZ")

    assert find_games(steam.folder) == [Game(10, "Unreal", False)]


def test_a_library_deeper_than_the_search_goes_is_not_found(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    steam.install(10, "Deep")
    deep = steam.folder / "steamapps" / "common" / "Deep"
    for level in range(11):
        deep /= str(level)
    deep.mkdir(parents=True)
    (deep / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")

    assert find_games(steam.folder) == []


def test_a_game_with_an_anti_cheat_is_marked(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    steam.install(10, "Online")
    folder = steam.folder / "steamapps" / "common" / "Online"
    (folder / "amd_fidelityfx_loader_dx12.dll").write_bytes(b"MZ")
    (folder / "EasyAntiCheat").mkdir()

    assert find_games(steam.folder) == [Game(10, "Online", True)]


def test_a_library_that_is_not_mounted_has_no_games_to_look_in(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    card = steam.library(tmp_path / "card", mounted=False)
    steam.install(20, "On the card", card)

    assert find_games(steam.folder) == []


def test_a_non_steam_game_is_found_by_the_folder_of_its_shortcut_s_program(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    steam.install(10, "Spider")
    spider = steam.folder / "steamapps" / "common" / "Spider"
    (spider / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")
    games = tmp_path / "games"
    deep = games / "Other" / "Engine" / "Plugins" / "FSR"
    deep.mkdir(parents=True)
    (deep / "amd_fidelityfx_upscaler_dx12.dll").write_bytes(b"MZ")
    (games / "Other" / "BattlEye").mkdir()
    (games / "Old").mkdir()
    # A launcher's program is no game's: its folder may hold anything.
    (games / "launcher").write_bytes(b"#!")
    (games / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")
    steam.shortcuts(
        shortcuts_vdf(
            (SHORTCUT, "other game", f"{games}/Other/Run.EXE"),
            (SHORTCUT + 1, "Old Game", f"{games}/Old/old.exe"),
            (SHORTCUT + 2, "Launcher", f"{games}/launcher"),
            (SHORTCUT + 3, "Nowhere", "run.exe"),
        )
    )

    spider_game = Game(10, "Spider", False)
    assert find_games(steam.folder) == [Game(SHORTCUT, "other game", True), spider_game]

    # Steam's own games are found whatever becomes of the shortcuts.
    steam.shortcuts(b"not the list")
    assert find_games(steam.folder) == [spider_game]


@pytest.mark.parametrize(
    "program", ["Run.exe", "platform/shop/Run.exe", "Game/Binaries/Win64/Run.exe"]
)
def test_a_non_steam_game_on_unreal_is_looked_through_from_its_top(
    tmp_path: Path, program: str
) -> None:
    steam = FakeSteam(tmp_path / "home")
    games = tmp_path / "games"
    plugin = games / "Unreal" / "Engine" / "Plugins" / "FSR" / "Binaries" / "ThirdParty" / "Win64"
    plugin.mkdir(parents=True)
    (plugin / "amd_fidelityfx_loader_dx12.dll").write_bytes(b"MZ")
    steam.shortcuts(shortcuts_vdf((SHORTCUT, "Unreal", f"{games}/Unreal/{program}")))

    assert find_games(steam.folder) == [Game(SHORTCUT, "Unreal", False)]


def test_a_non_steam_game_does_not_take_the_library_of_the_game_beside_it(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home")
    games = tmp_path / "games"
    (games / "Plain" / "bin").mkdir(parents=True)
    (games / "Unreal" / "Engine" / "Plugins").mkdir(parents=True)
    (games / "Unreal" / "amd_fidelityfx_dx12.dll").write_bytes(b"MZ")
    steam.shortcuts(shortcuts_vdf((SHORTCUT, "Plain", f"{games}/Plain/bin/plain.exe")))

    assert find_games(steam.folder) == []


def test_the_builds_that_pick_the_model_come_newest_first(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home").folder
    proton_build(
        steam, "GE-Proton11-16-x86_64", "GE-Proton11-16-x86_64", "1796087067 GE-Proton11-16"
    )
    proton_build(
        steam, "GE-Proton11-11", "GE-Proton11-11", "1792432585 GE-Proton11-11", picks=False
    )
    proton_build(steam, "Nightly", "proton-cachyos-nightly", "1796200000 cachyos")
    proton_build(steam, "Broken", "Broken", "")
    (steam / "compatibilitytools.d" / "Broken" / "compatibilitytool.vdf").write_text("{", "utf-8")
    (steam / "compatibilitytools.d" / "Unnamed").mkdir()

    found = find_builds(steam)

    assert [(item.name, item.title, item.built) for item in found] == [
        ("proton-cachyos-nightly", "proton-cachyos-nightly title", 1796200000),
        ("GE-Proton11-16-x86_64", "GE-Proton11-16-x86_64 title", 1796087067),
    ]


def test_a_build_tells_when_its_folder_came_to_stand_there(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home").folder
    folder = proton_build(steam, "GE-Proton11-16-x86_64", "GE-Proton11-16-x86_64", "1796087067 GE")
    # The archive's own dates say when the build was made, not when it was unpacked here.
    os.utime(folder, (1_000_000, 1_000_000))

    found = read_build(folder)

    assert found is not None
    assert found.appeared == folder.stat().st_ctime > 1_000_000
    assert read_build(steam / "compatibilitytools.d" / "Missing") is None


def test_what_steam_leaves_in_a_build_does_not_make_it_new(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home").folder
    folder = proton_build(steam, "GE-Proton11-16-x86_64", "GE-Proton11-16-x86_64", "1796087067 GE")
    os.utime(folder, (1_000_000, 1_000_000))
    unpacked = read_build(folder)
    assert unpacked is not None
    # The clock of the files goes in steps: the next change has to fall into a later one.
    clock = tmp_path / "clock"
    clock.touch()
    while clock.stat().st_ctime_ns <= folder.stat().st_ctime_ns:
        clock.write_bytes(b"")

    # Steam runs the build's script once it knows the build, and Python caches it there.
    (folder / "__pycache__").mkdir()

    found = read_build(folder)
    assert found is not None
    assert folder.stat().st_ctime > unpacked.appeared
    assert found.appeared == (folder / "compatibilitytool.vdf").stat().st_ctime <= unpacked.appeared


def test_a_build_origami_unpacked_carries_its_mark(tmp_path: Path) -> None:
    steam = FakeSteam(tmp_path / "home").folder
    theirs = proton_build(steam, "GE-Proton11-16-x86_64", "GE-Proton11-16-x86_64", "1796087067 GE")
    ours = proton_build(steam, "GE-Proton11-17-x86_64", "GE-Proton11-17-x86_64", "1797000000 GE")
    (ours / ".origami").touch()
    # A link to ORIGAMI's build is the user's: removing it would leave the build itself.
    (steam / "compatibilitytools.d" / "Latest").symlink_to(ours, target_is_directory=True)

    found = {item.folder: item.own for item in find_builds(steam)}

    assert found == {theirs.name: False, ours.name: True, "Latest": False}


def test_the_builds_steam_gave_to_games_are_read_from_its_settings(tmp_path: Path) -> None:
    fake = FakeSteam(tmp_path / "home")
    with pytest.raises(OSError):
        assigned_builds(fake.folder)

    fake.assign({1817070: "GE-Proton11-16-x86_64", 620: "proton_11", 730: "GE-Proton11-16-x86_64"})

    assert assigned_builds(fake.folder) == {"GE-Proton11-16-x86_64", "proton_11"}
    (fake.folder / "config" / "config.vdf").write_text('"InstallConfigStore"\n{\n}\n', "utf-8")
    with pytest.raises(ValueError, match="software"):
        assigned_builds(fake.folder)


def test_steam_without_own_builds_has_none(tmp_path: Path) -> None:
    assert find_builds(FakeSteam(tmp_path / "home").folder) == []


@pytest.mark.parametrize("path", ["/home/my deck/amdxcffx64.dll", "/run/media/a:b/x.dll", "x.dll"])
def test_a_path_the_launch_options_cannot_carry_is_told(path: str) -> None:
    assert not carried(Path(path))


def test_a_plain_path_is_carried() -> None:
    assert carried(Path("/home/deck/homebrew/data/Origami/fsr4/amdxcffx64.dll"))


def test_the_library_is_ready_only_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fsr4, "LIBRARY_SIZE", 8)
    library = tmp_path / "amdxcffx64.dll"

    assert not library_ready(library)
    library.write_bytes(b"MZ")
    assert not library_ready(library)
    library.write_bytes(b"MZ" + bytes(6))
    assert library_ready(library)


def test_ge_proton_s_copy_and_its_record_leave_the_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4, "LIBRARY_SIZE", 8)
    steam = FakeSteam(tmp_path / "home")
    prefix = steam.prefix(10)
    other = steam.prefix(20)
    for folder in (prefix, other):
        (folder / "pfx" / "drive_c" / "windows" / "system32").mkdir()
    copy = prefix / "pfx" / "drive_c" / "windows" / "system32" / "amdxcffx64.dll"
    copy.write_bytes(bytes(8))
    record = {"fsr4_files": {"drive_c/windows/system32/amdxcffx64.dll": {"version": "unknown"}}}
    (prefix / "upscaler_files").write_text(json.dumps(record), encoding="utf-8")
    kept = other / "pfx" / "drive_c" / "windows" / "system32" / "amdxcffx64.dll"
    kept.write_bytes(bytes(5))
    (other / "upscaler_files").write_text(json.dumps(record), encoding="utf-8")

    assert prefixes(steam.folder, 10) == [prefix]
    clear_prefix(prefix, write)
    clear_prefix(other, write)

    assert not copy.exists()
    assert not (prefix / "upscaler_files").exists()
    assert kept.exists()
    assert (other / "upscaler_files").exists()


def test_other_upscalers_stay_in_the_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fsr4, "LIBRARY_SIZE", 8)
    prefix = FakeSteam(tmp_path / "home").prefix(10)
    system = prefix / "pfx" / "drive_c" / "windows" / "system32"
    system.mkdir()
    (system / "amdxcffx64.dll").write_bytes(bytes(8))
    (prefix / "upscaler_files").write_text(
        json.dumps({"fsr4_files": {}, "dlss_files": {"nvngx_dlss.dll": {}}}), encoding="utf-8"
    )

    clear_prefix(prefix, write)

    assert json.loads((prefix / "upscaler_files").read_text(encoding="utf-8")) == {
        "dlss_files": {"nvngx_dlss.dll": {}}
    }


def test_the_running_games_tell_what_fsr_4_does_in_them(tmp_path: Path) -> None:
    mapped = "7f00-7f01 r--p 0 0:0 1 /pfx/drive_c/windows/system32/amdxcffx64.dll\n"
    steam_game_process(tmp_path, 100, "SteamAppId=10", "FSR4_UPGRADE=0")
    steam_game_process(tmp_path, 200, "SteamAppId=20", "FSR4_UPGRADE=1", "FSR4_MODEL=int8_lite")
    steam_game_process(tmp_path, 300, "SteamAppId=30", "FSR4_UPGRADE=1", "FSR4_MODEL=int8_lite")
    steam_game_process(
        tmp_path, 301, "SteamAppId=30", "FSR4_UPGRADE=1", "FSR4_MODEL=int8_lite", maps=mapped
    )
    steam_game_process(tmp_path, 302, "SteamAppId=30", "FSR4_UPGRADE=1", "FSR4_MODEL=int8_lite")
    steam_game_process(
        tmp_path, 400, "SteamAppId=40", "FSR4_UPGRADE=1", "FSR4_MODEL=int8", maps=mapped
    )
    steam_game_process(tmp_path, 500, "HOME=/home/deck", maps=mapped)
    steam_game_process(tmp_path, 600, "SteamAppId=")

    assert runs(tmp_path) == {10: Run.ABSENT, 20: Run.READY, 30: Run.WORKS, 40: Run.ABSENT}


def test_a_running_non_steam_game_is_told_by_its_shortcut_s_id(tmp_path: Path) -> None:
    mapped = "7f00-7f01 r--p 0 0:0 1 /pfx/drive_c/windows/system32/amdxcffx64.dll\n"
    # As a shortcut's process has them on the console: the shortcut's own id for the app's, and
    # Steam's long id with it in the upper half.
    steam_game_process(
        tmp_path,
        700,
        f"SteamAppId={SHORTCUT}",
        f"SteamGameId={(SHORTCUT << 32) | 0x02000000}",
        "STEAM_COMPAT_APP_ID=0",
        "FSR4_UPGRADE=1",
        "FSR4_MODEL=int8_lite",
        maps=mapped,
    )

    assert runs(tmp_path) == {SHORTCUT: Run.WORKS}


def test_steam_tells_when_it_started(tmp_path: Path) -> None:
    home = tmp_path / "home"
    steam_client(tmp_path, home, name="steam", ticks=12_300, boot=1_796_000_000)

    assert steam_started(tmp_path, home) == 1_796_000_000 + 12_300 / os.sysconf("SC_CLK_TCK")


def test_nothing_tells_of_a_steam_that_does_not_run(tmp_path: Path) -> None:
    home = tmp_path / "home"

    assert steam_started(tmp_path, home) is None
    # The number Steam wrote down is another program's by now.
    steam_client(tmp_path, home, name="bash", ticks=12_300, boot=1_796_000_000)
    assert steam_started(tmp_path, home) is None
    (home / ".steam" / "steam.pid").write_text("not a number\n", encoding="ascii")
    assert steam_started(tmp_path, home) is None
