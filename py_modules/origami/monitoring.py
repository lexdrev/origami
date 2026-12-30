# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The monitoring in the games: what level 2 of Steam's performance overlay shows, in one line.

The overlay is MangoHud's mangoapp. It takes what each level shows from the user's presets.conf,
a file of sections named after the levels, and a level the file does not have stays as MangoHud
draws it. ORIGAMI writes the section of level 2 alone, the horizontal one, and leaves every other
line of the file as it is. MangoHud draws the values in the order the section lists them.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import cast

from origami.jsonio import JsonValue, expect_bool

HEADING = "[preset 2]"
MARK = "# Written by ORIGAMI, which puts the file back as its own monitoring is switched off."
"""The first line of ORIGAMI's section, by which it knows its own."""
SIZES = (20, 24, 28)
"""The heights of the text ORIGAMI offers, in pixels; 24 is MangoHud's own."""
SCALES = {20: "1.0001", 24: "1.0002", 28: "1.0003"}
"""A hair over 1 for each height. MangoHud 0.8.4 counts how wide its columns are only as the scale
changes: with a new height alone the numbers stand in the columns of the old one."""
BACKGROUNDS = (0, 15, 30, 50)
"""How dark the background is, in percent; 50 is MangoHud's own."""
SCALE = "font_scale="
LOOK = (
    "legacy_layout=0",
    "horizontal",
    "hud_no_margin",
    # On unless told otherwise, as a value beside the graph.
    "frametime=0",
    # MangoHud 0.8.3 and 0.8.4 write GAMESCOPE there, and a small FPS after every number.
    "fps_text=FPS",
    "hide_fps_superscript",
    "hide_fsr_sharpness",
    # Yellow at a cap of 40 and green at one of 60, whose numbers fall a frame short at times.
    "fps_color_change",
    "fps_color=ff5a5a,ffd65a,62ff84",
    "fps_value=38,58",
)


class Block(StrEnum):
    """One thing the monitoring shows."""

    FPS = "fps"
    GPU = "gpu"
    CPU = "cpu"
    RAM = "ram"
    VRAM = "vram"
    BATTERY = "battery"
    FSR = "fsr"
    CLOCK = "clock"
    REFRESH = "refresh"
    HDR = "hdr"


class Place(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"


OPTIONS = {
    Block.FPS: "fps",
    Block.GPU: "gpu_stats",
    Block.CPU: "cpu_stats",
    Block.RAM: "ram",
    Block.VRAM: "vram",
    Block.BATTERY: "battery",
    Block.FSR: "fsr",
    Block.CLOCK: "time",
    Block.REFRESH: "refresh_rate",
    Block.HDR: "hdr",
}
"""MangoHud's option for each block."""
EXTRAS: Mapping[Block, Mapping[str, str]] = {
    Block.FPS: {"average": "fps_metrics", "low": "fps_metrics", "graph": "frame_timing"},
    Block.GPU: {"temperature": "gpu_temp", "power": "gpu_power", "clock": "gpu_core_clock"},
    Block.CPU: {"temperature": "cpu_temp", "power": "cpu_power", "clock": "cpu_mhz"},
    Block.BATTERY: {"time": "battery_time", "power": "battery_watt"},
    Block.CLOCK: {"seconds": "time_format", "label": "custom_text"},
}
"""The values a block may add to its main one, and MangoHud's option for each."""
METRICS = {"average": "avg", "low": "0.01"}
"""The averages of the frame rate, as fps_metrics names them: over the session, and of its slowest
hundredth of the frames."""
CLOCK_LABEL = "TIME"


@dataclass(frozen=True, slots=True)
class BlockChoice:
    """A block in its place among the others, with the values it adds."""

    block: Block
    shown: bool = True
    extras: tuple[str, ...] = ()

    @classmethod
    def from_json(cls, value: object) -> BlockChoice:
        if not isinstance(value, dict):
            raise ValueError("a block of the monitoring must be an object")
        data = cast("dict[str, object]", value)
        block = Block(data.get("block"))
        given = data.get("extras", [])
        known = EXTRAS.get(block, {})
        if not isinstance(given, list) or not all(
            isinstance(name, str) and name in known for name in cast("list[object]", given)
        ):
            raise ValueError(f"{block} can add only {', '.join(known) or 'nothing'}")
        return cls(
            block=block,
            shown=expect_bool("shown", data.get("shown", True)),
            extras=tuple(name for name in known if name in given),
        )

    def to_json(self) -> dict[str, JsonValue]:
        return {"block": self.block.value, "shown": self.shown, "extras": list(self.extras)}


FIRST_BLOCKS = (
    BlockChoice(Block.FPS, extras=("average", "low", "graph")),
    BlockChoice(Block.GPU, extras=("temperature", "power")),
    BlockChoice(Block.CPU, extras=("temperature", "power")),
    BlockChoice(Block.RAM),
    BlockChoice(Block.VRAM),
    BlockChoice(Block.BATTERY, extras=("time",)),
    BlockChoice(Block.FSR),
    BlockChoice(Block.CLOCK),
)


@dataclass(frozen=True, slots=True)
class Monitoring:
    """What the user chose for the monitoring; the defaults are its first values."""

    enabled: bool = True
    blocks: tuple[BlockChoice, ...] = FIRST_BLOCKS
    """The blocks in the order they stand in; one that is not shown keeps its place."""
    own: tuple[BlockChoice, ...] | None = None
    """The user's own blocks, kept for later while one of the ready sets is shown."""
    own_size: int | None = None
    """The text's height those blocks had; a ready set brings its own."""
    size: int = 24
    background: int = 15
    place: Place = Place.TOP

    @classmethod
    def from_json(cls, value: object) -> Monitoring:
        """Parse the monitoring sent by the frontend or saved; raise ValueError on bad input."""
        if not isinstance(value, dict):
            raise ValueError("monitoring must be an object")
        data = cast("dict[str, object]", value)
        first = cls()
        own, own_size = data.get("own"), data.get("own_size")
        return cls(
            enabled=expect_bool("enabled", data.get("enabled", first.enabled)),
            blocks=_blocks(data["blocks"]) if "blocks" in data else first.blocks,
            own=None if own is None else _blocks(own),
            own_size=None if own_size is None else _one_of("own_size", own_size, SIZES),
            size=_one_of("size", data.get("size", first.size), SIZES),
            background=_one_of("background", data.get("background", first.background), BACKGROUNDS),
            place=Place(data.get("place", first.place)),
        )

    def to_json(self) -> dict[str, JsonValue]:
        return {
            "enabled": self.enabled,
            "blocks": [choice.to_json() for choice in self.blocks],
            "own": None if self.own is None else [choice.to_json() for choice in self.own],
            "own_size": self.own_size,
            "size": self.size,
            "background": self.background,
            "place": self.place.value,
        }

    def describe(self) -> str:
        """The choice in one line of the log."""
        blocks = " ".join(
            choice.block + (f"({','.join(choice.extras)})" if choice.extras else "")
            for choice in self.blocks
            if choice.shown
        )
        state = "on" if self.enabled else "off"
        return f"{state}, {self.size} px, {self.background}%, {self.place}: {blocks or 'nothing'}"


def preset_text(monitoring: Monitoring) -> str:
    """The section of level 2 that shows this monitoring."""
    lines = [
        HEADING,
        MARK,
        *LOOK,
        f"position={monitoring.place}-left",
        f"font_size={monitoring.size}",
        f"{SCALE}{SCALES[monitoring.size]}",
        f"background_alpha={monitoring.background / 100:.2f}",
    ]
    for choice in monitoring.blocks:
        if choice.shown:
            lines += _lines(choice)
    return "\n".join(lines) + "\n"


def with_preset(text: str, section: str) -> str:
    """The file with this section for level 2, in the place of the one it had or at its end."""
    before, _, after = _split(text)
    return _ended(before) + (_ended(section) if after else section) + after


def without_scale(text: str) -> str:
    """The file with ORIGAMI's section at MangoHud's own scale."""
    before, section, after = _split(text)
    lines = section.splitlines(keepends=True)
    return before + "".join(line for line in lines if not line.startswith(SCALE)) + after


def with_scale(text: str) -> str:
    """The file with ORIGAMI's section at the scale of its size again."""
    before, section, after = _split(without_scale(text))
    for size, scale in SCALES.items():
        line = f"font_size={size}\n"
        section = section.replace(line, f"{line}{SCALE}{scale}\n")
    return before + section + after


def own_preset(text: str) -> bool:
    """Whether ORIGAMI wrote the section of level 2, also where its comment is gone."""
    lines = {line.strip() for line in _split(text)[1].splitlines()}
    return MARK in lines or lines.issuperset(LOOK)


def users_file(text: str | None) -> bool:
    """Whether the file is one somebody made without ORIGAMI. A missing or an empty one is not:
    it is what a crash or a cleaning leaves."""
    return text is not None and text.strip() != "" and not own_preset(text)


def given_back(current: str, original: str | None) -> str | None:
    """The file without ORIGAMI's section; None when nothing is left to keep.

    `original` is the file before ORIGAMI, None when there was none. It comes back as it was
    unless another section changed meanwhile: then only level 2 goes back to what it had.
    """
    section = _split(current)[1]
    if original is not None and (not current.strip() or with_preset(original, section) == current):
        return original
    users = "" if original is None else _split(original)[1]
    return with_preset(current, users) or None


def users_monitoring(text: str) -> Monitoring | None:
    """The user's own level 2 as ORIGAMI's blocks; None when it has none ORIGAMI knows.

    What ORIGAMI does not offer is left out, and a size or a background between the ones it
    offers becomes the nearest.
    """
    options = _parse(_split(text)[1])
    names = [name for name, value in options.items() if value != "0"]
    blocks = tuple(
        BlockChoice(block, extras=tuple(_extras(block, options)))
        for block in sorted(
            (block for block, option in OPTIONS.items() if option in names),
            key=lambda block: names.index(OPTIONS[block]),
        )
    )
    if not blocks:
        return None
    size = _number(options.get("font_size"), 24)
    background = _number(options.get("background_alpha"), 0.5) * 100
    place = Place.BOTTOM if options.get("position", "").startswith("bottom") else Place.TOP
    return Monitoring(
        blocks=blocks,
        own=blocks,
        size=min(SIZES, key=lambda offered: abs(offered - size)),
        background=min(BACKGROUNDS, key=lambda offered: abs(offered - background)),
        place=place,
    )


def _lines(choice: BlockChoice) -> list[str]:
    """MangoHud's options for a block, in the order it draws them."""
    main, extras = OPTIONS[choice.block], choice.extras
    if choice.block is Block.CLOCK:
        label = [f"custom_text={CLOCK_LABEL}"] if "label" in extras else []
        return [*label, main, f"time_format={'%T' if 'seconds' in extras else '%H:%M'}"]
    if choice.block is Block.FPS:
        metrics = ",".join(METRICS[name] for name in extras if name in METRICS)
        graph = [EXTRAS[choice.block]["graph"]] if "graph" in extras else []
        return [main, *([f"fps_metrics={metrics}"] if metrics else []), *graph]
    return [main, *(EXTRAS[choice.block][name] for name in extras)]


def _extras(block: Block, options: Mapping[str, str]) -> list[str]:
    """The values a section of the user's adds to a block."""
    if block is Block.CLOCK:
        shown = options.get("time_format", "%T")
        found = {
            "seconds": any(code in shown for code in ("%T", "%S", "%X", "%r")),
            "label": options.get("custom_text", "").upper() == CLOCK_LABEL,
        }
        return [name for name, there in found.items() if there]
    metrics = [item.strip().lower() for item in options.get("fps_metrics", "").split(",")]
    return [
        name
        for name, option in EXTRAS.get(block, {}).items()
        if (METRICS[name] in metrics if name in METRICS else options.get(option, "0") != "0")
    ]


def _split(text: str) -> tuple[str, str, str]:
    """The file before the section of level 2, the section and the file after it.

    As MangoHud reads it: a second heading of the same level goes on with the section.
    """
    lines = text.splitlines(keepends=True)
    bare = [line.strip() for line in lines]
    if HEADING not in bare:
        return text, "", ""
    start = bare.index(HEADING)
    end = next(
        (
            number
            for number in range(start + 1, len(bare))
            if bare[number] != HEADING
            and bare[number].startswith("[")
            and bare[number].endswith("]")
        ),
        len(bare),
    )
    return "".join(lines[:start]), "".join(lines[start:end]), "".join(lines[end:])


def _ended(text: str) -> str:
    return text if not text or text.endswith("\n") else text + "\n"


def _parse(section: str) -> dict[str, str]:
    """The options of a section, as MangoHud reads them: a bare name is 1, # starts a comment."""
    options: dict[str, str] = {}
    for line in section.splitlines()[1:]:
        name, equals, value = line.partition("#")[0].partition("=")
        if name.strip():
            options[name.strip()] = value.strip() if equals else "1"
    return options


def _number(text: str | None, otherwise: float) -> float:
    try:
        return otherwise if text is None else float(text)
    except ValueError:
        return otherwise


def _blocks(value: object) -> tuple[BlockChoice, ...]:
    if not isinstance(value, list):
        raise ValueError("the blocks of the monitoring must be a list")
    blocks = tuple(BlockChoice.from_json(item) for item in cast("list[object]", value))
    if len({choice.block for choice in blocks}) != len(blocks):
        raise ValueError("a block can stand in the monitoring only once")
    return blocks


def _one_of(key: str, value: object, offered: tuple[int, ...]) -> int:
    # bool is an int in Python; true/false here is a client bug.
    if isinstance(value, int) and not isinstance(value, bool) and value in offered:
        return value
    raise ValueError(f"{key} must be one of {', '.join(map(str, offered))}")
