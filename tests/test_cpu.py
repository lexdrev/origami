# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
from pathlib import Path

import pytest

from origami.cpu import (
    CpuRange,
    clear_caps,
    fastest_core,
    frequency_cap,
    over_cap,
    program_cap,
    read_boost,
    read_range,
    spread_boost,
    write_boost,
    write_caps,
)

from fakes import FakeRoot

CPUFREQ = "sys/devices/system/cpu/cpufreq"


def test_the_boost_flag(powered: FakeRoot) -> None:
    assert read_boost(powered.path) is False

    write_boost(powered.path, on=True)

    assert read_boost(powered.path) is True
    assert (powered.path / CPUFREQ / "boost").read_text(encoding="utf-8") == "1\n"


def test_switching_the_boost_on_renews_the_cpu_cooling_caps(
    powered: FakeRoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    for index, kind, state in ((0, "Fan", 1), (7, "Processor", 0), (8, "Processor", 2)):
        powered.write(f"sys/class/thermal/cooling_device{index}/type", kind)
        powered.write(f"sys/class/thermal/cooling_device{index}/cur_state", state)
    writes: list[tuple[str, str]] = []
    write_text = Path.write_text

    def recorded(path: Path, text: str, encoding: str | None = None) -> int:
        writes.append((path.parent.name, text))
        return write_text(path, text, encoding=encoding)

    monkeypatch.setattr(Path, "write_text", recorded)

    write_boost(powered.path, on=False)
    write_boost(powered.path, on=True)

    # Only the processors, each with the state it has; the fan is not the CPU's.
    assert writes == [
        ("cpufreq", "0\n"),
        ("cpufreq", "1\n"),
        ("cooling_device7", "0\n"),
        ("cooling_device8", "2\n"),
    ]


def test_the_cap_and_the_fastest_core(powered: FakeRoot) -> None:
    powered.write(f"{CPUFREQ}/policy2/scaling_cur_freq", 3_500_000)

    assert frequency_cap(powered.path) == 2_000_000
    assert fastest_core(powered.path) == 3_500_000


def test_without_cpufreq_there_is_nothing_to_read(fake_root: FakeRoot) -> None:
    assert frequency_cap(fake_root.path) is None
    assert fastest_core(fake_root.path) is None


def test_the_cap_is_lowered_on_every_core_and_raised_back_to_the_boosted_top(
    powered: FakeRoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes: list[tuple[str, str]] = []
    write_text = Path.write_text

    def recorded(path: Path, text: str, encoding: str | None = None) -> int:
        writes.append((path.parent.name, text))
        return write_text(path, text, encoding=encoding)

    monkeypatch.setattr(Path, "write_text", recorded)

    asyncio.run(program_cap(powered.path))

    # All four cores go down first, then all come back, past the 2.0 GHz the boost flag keeps.
    assert writes == [(f"policy{cpu}", "1970000\n") for cpu in range(4)] + [
        (f"policy{cpu}", "5090910\n") for cpu in range(4)
    ]
    assert frequency_cap(powered.path) == 2_000_000


def test_a_cap_someone_chose_comes_back_as_it_was(powered: FakeRoot) -> None:
    for cpu in range(4):
        powered.write(f"{CPUFREQ}/policy{cpu}/scaling_max_freq", 1_600_000)

    asyncio.run(program_cap(powered.path))

    assert (powered.path / CPUFREQ / "policy3" / "scaling_max_freq").read_text(
        encoding="utf-8"
    ) == "1600000\n"


def caps(root: FakeRoot) -> list[int]:
    return [
        int(cap.read_text(encoding="utf-8"))
        for cap in sorted((root.path / CPUFREQ).glob("policy*/scaling_max_freq"))
    ]


def test_a_cap_goes_to_every_core_no_higher_than_its_own_top(powered: FakeRoot) -> None:
    # A dense core tops out under the cap, and a core that is offline has nothing to read.
    powered.write(f"{CPUFREQ}/policy2/amd_pstate_max_freq", 3_324_676)
    (powered.path / CPUFREQ / "policy3" / "scaling_max_freq").unlink()

    assert write_caps(powered.path, 3_500_000) is True
    assert caps(powered) == [3_500_000, 3_500_000, 3_324_676]
    # Capped already, nothing is written.
    assert write_caps(powered.path, 3_500_000) is False

    clear_caps(powered.path)
    assert caps(powered) == [5_090_910, 5_090_910, 3_324_676]


def test_a_core_is_over_the_cap_only_over_its_own(powered: FakeRoot) -> None:
    for cpu in range(4):
        powered.write(f"{CPUFREQ}/policy{cpu}/cpuinfo_max_freq", 5_090_910)
    powered.write(f"{CPUFREQ}/policy2/amd_pstate_max_freq", 3_324_676)
    write_caps(powered.path, 3_500_000)
    powered.write(f"{CPUFREQ}/policy0/scaling_cur_freq", 3_490_000)
    powered.write(f"{CPUFREQ}/policy2/scaling_cur_freq", 3_320_000)

    assert over_cap(powered.path, 150_000) is None

    # The dense core runs as fast as the fast ones may: over its own cap.
    powered.write(f"{CPUFREQ}/policy2/scaling_cur_freq", 3_500_000)
    powered.write(f"{CPUFREQ}/policy1/scaling_cur_freq", 4_800_000)

    assert over_cap(powered.path, 150_000) == (4_800_000, 3_500_000)


def test_the_range_runs_from_the_nominal_frequency_to_the_fastest_cores_top(
    powered: FakeRoot,
) -> None:
    assert read_range(powered.path) == CpuRange(nominal_mhz=None, top_mhz=5091)

    powered.cpus()
    assert read_range(powered.path) == CpuRange(nominal_mhz=2000, top_mhz=5091)


def test_no_range_without_the_boosted_top(ally_x: FakeRoot) -> None:
    assert read_range(ally_x.path) is None


def test_cores_follow_the_boost_flag_they_missed(powered: FakeRoot) -> None:
    # A core without a flag of its own, as with another cpufreq driver, is left alone.
    for cpu, flag in ((0, 1), (1, 0), (2, 0)):
        powered.write(f"{CPUFREQ}/policy{cpu}/boost", flag)

    assert spread_boost(powered.path, on=True) == 2
    assert spread_boost(powered.path, on=True) == 0
    assert spread_boost(powered.path, on=False) == 3

    flags = [
        (powered.path / CPUFREQ / f"policy{cpu}" / "boost").read_text(encoding="utf-8")
        for cpu in range(3)
    ]
    assert flags == ["0\n", "0\n", "0\n"]
    assert not (powered.path / CPUFREQ / "policy3" / "boost").exists()
