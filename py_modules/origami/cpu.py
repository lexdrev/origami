# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The CPU's frequency boost and the ceiling it leaves (BUGS.md, B02 and B03).

With the boost off, amd-pstate caps the cores at their nominal 2.0 GHz. After the charger is
plugged in or out, or a game starts, the fast cores may run far above the cap, up to 5 GHz, while
the boost flags and every scaling_max_freq still read capped (probes 20 and 21): the cap did not
reach the CPU. Switching the boost on and off again does not help, and neither does lowering the
cap and raising it back at once. ORIGAMI lowers it on every core, waits a moment, and raises it
back.

With the boost on, the user may cap the cores between those 2.0 GHz and the top: ORIGAMI writes the
cap to every core's scaling_max_freq, and takes it away by writing the top the boost allows.
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from origami.sysfs import read_int, read_text

BOOST = Path("sys/devices/system/cpu/cpufreq/boost")
NOMINAL = Path("sys/devices/system/cpu/cpu0/acpi_cppc/nominal_freq")
CPUFREQ = Path("sys/devices/system/cpu/cpufreq")
THERMAL = Path("sys/class/thermal")
KICK_KHZ = 30_000
"""How far the cap is lowered for a moment to program it again."""
KICK_HOLD_SECONDS = 0.2
"""How long the lowered cap stays."""


@dataclass(frozen=True, slots=True)
class CpuRange:
    """How fast the cores may run, for the caps the Power screen offers."""

    nominal_mhz: int | None
    """The top without the boost; None where the firmware does not tell."""
    top_mhz: int
    """The top the boost gives the fastest cores."""


def read_range(root: Path) -> CpuRange | None:
    """The cores' range of frequencies; None where the driver does not tell the boosted top."""
    tops = [top for policy in _policies(root) if (top := read_int(policy / "amd_pstate_max_freq"))]
    if not tops:
        return None
    return CpuRange(nominal_mhz=read_int(root / NOMINAL), top_mhz=round(max(tops) / 1000))


def read_boost(root: Path) -> bool | None:
    raw = read_int(root / BOOST)
    return None if raw is None else raw != 0


def write_boost(root: Path, *, on: bool) -> None:
    (root / BOOST).write_text("1\n" if on else "0\n", encoding="utf-8")
    if on:
        renew_thermal_caps(root)


def spread_boost(root: Path, *, on: bool) -> int:
    """Have every core follow the boost flag; return how many did not.

    A core keeps the boost it had when it went offline: switched on again after the flag changed,
    as the system's menu and other plugins switch cores, it still runs without the boost, capped
    at 2.0 GHz whatever is written to it (kernel 7.3.5-ogc3.1). Each core has a flag of its own
    that sets it right.
    """
    behind = 0
    for policy in _policies(root):
        flag = read_int(policy / "boost")
        if flag is not None and (flag != 0) != on:
            (policy / "boost").write_text("1\n" if on else "0\n", encoding="utf-8")
            behind += 1
    return behind


def renew_thermal_caps(root: Path) -> None:
    """Have the CPU's cooling devices work their caps out again from the top the boost gives.

    Each one caps the cores at a share of the top they had when its state was last set, and the
    kernel sets it again on waking from sleep: woken with the boost off, the cores stayed at
    2.0 GHz once the boost was on (kernel 7.2.11-ogc4.1). Its state written back as it is renews
    the cap.
    """
    for device in sorted((root / THERMAL).glob("cooling_device*")):
        state = read_int(device / "cur_state")
        if read_text(device / "type") == "Processor" and state is not None:
            (device / "cur_state").write_text(f"{state}\n", encoding="utf-8")


def cores_under_top(root: Path) -> bool:
    """Whether some core's cap stays under the top the boost allows it."""
    return any(
        cap < top
        for policy in _policies(root)
        if (cap := read_int(policy / "scaling_max_freq")) is not None
        and (top := read_int(policy / "cpuinfo_max_freq")) is not None
    )


def write_caps(root: Path, cap_khz: int) -> bool:
    """Cap every core at this frequency, or at its own top where that is lower; tell if one changed.

    A core that is offline has no cap to read and is skipped; it gets its cap once it is back.
    """
    changed = False
    for policy in _policies(root):
        cap, top = read_int(policy / "scaling_max_freq"), read_int(policy / "amd_pstate_max_freq")
        if cap is None or top is None:
            continue
        wanted = min(cap_khz, top)
        if cap != wanted:
            (policy / "scaling_max_freq").write_text(f"{wanted}\n", encoding="utf-8")
            changed = True
    return changed


def clear_caps(root: Path) -> None:
    """Take ORIGAMI's cap off every core: each may run up to the top the boost allows it."""
    for policy in _policies(root):
        cap, top = read_int(policy / "scaling_max_freq"), read_int(policy / "amd_pstate_max_freq")
        if cap is not None and top is not None and cap != top:
            (policy / "scaling_max_freq").write_text(f"{top}\n", encoding="utf-8")


def over_cap(root: Path, margin_khz: int) -> tuple[int, int] | None:
    """A core that runs over its own cap by more than the margin: its frequency and the cap."""
    worst: tuple[int, int] | None = None
    for policy in _policies(root):
        cap, speed = _applied_cap(policy), read_int(policy / "scaling_cur_freq")
        if not cap or speed is None or speed <= cap + margin_khz:
            continue
        if worst is None or speed - cap > worst[0] - worst[1]:
            worst = (speed, cap)
    return worst


def frequency_cap(root: Path) -> int | None:
    """The lowest cap of the cores in kHz, as the kernel applies it; None without cpufreq."""
    caps = [cap for policy in _policies(root) if (cap := _applied_cap(policy))]
    return min(caps, default=None)


def fastest_core(root: Path) -> int | None:
    """The frequency of the fastest core now, in kHz."""
    speeds = [
        speed for policy in _policies(root) if (speed := read_int(policy / "scaling_cur_freq"))
    ]
    return max(speeds, default=None)


async def program_cap(root: Path) -> None:
    """Have every core's cap reach the CPU again: lower it on all cores a moment, then raise it.

    The caps are written at once, without awaiting, so a cancelled call never leaves them lowered.
    """
    lowered = lower_caps(root)
    try:
        await asyncio.sleep(KICK_HOLD_SECONDS)
    finally:
        raise_caps(lowered)


def lower_caps(root: Path) -> list[tuple[Path, int]]:
    """Lower every core's cap a step; return where each goes back to, for raise_caps.

    A cap written to scaling_max_freq stays as a limit of its own, also once the boost is on. So a
    cap lower than the hardware's top is someone's choice and goes back as it was; any other goes
    back to the top with the boost, and the boost flag alone caps the cores, as before ORIGAMI.
    """
    lowered: list[tuple[Path, int]] = []
    try:
        for policy in _policies(root):
            cap, top = read_int(policy / "scaling_max_freq"), read_int(policy / "cpuinfo_max_freq")
            if cap is None or top is None:
                continue
            target = policy / "scaling_max_freq"
            restore = cap if cap < top else read_int(policy / "amd_pstate_max_freq") or top
            target.write_text(f"{cap - KICK_KHZ}\n", encoding="utf-8")
            lowered.append((target, restore))
    except OSError:
        raise_caps(lowered)
        raise
    return lowered


def raise_caps(lowered: list[tuple[Path, int]]) -> None:
    for target, restore in lowered:
        target.write_text(f"{restore}\n", encoding="utf-8")


def _applied_cap(policy: Path) -> int | None:
    cap, top = read_int(policy / "scaling_max_freq"), read_int(policy / "cpuinfo_max_freq")
    if cap is None:
        return None
    return cap if top is None else min(cap, top)


def _policies(root: Path) -> list[Path]:
    return sorted((root / CPUFREQ).glob("policy*"))
