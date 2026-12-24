# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The rear buttons Steam knows, L4, L5, R4 and R5, and which of them the Xbox Ally itself sends.

InputPlumber's capability map says that, and its versions differ: on Bazzite (0.86.1) the two rear
buttons are L4 and R4 and the upper left button held down is L5; on SteamOS (0.78.0) the rear ones
are L5 and R5, and the held button is LeftTop, which the virtual Steam Deck does not pass on.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from origami.sysfs import read_text

CAPABILITY_MAP = Path("usr/share/inputplumber/capability_maps/ally_type2.yaml")
"""The map of the ROG Xbox Allys, the consoles whose upper left button ORIGAMI drives."""

REAR_KEYS = ("KeyF14", "KeyF15")
"""What the kernel makes of the left and the right rear button."""
HELD_KEY = "KeyF21"
"""What it makes of the upper left button held down."""

_MAPPING = re.compile(
    r"^ *- keyboard: (\w+)\n *target_event:\n *gamepad:\n *button: (\w+)$", re.MULTILINE
)


class SteamButton(StrEnum):
    L4 = "l4"
    L5 = "l5"
    R4 = "r4"
    R5 = "r5"


PADDLES = {
    "LeftPaddle1": SteamButton.L4,
    "LeftPaddle2": SteamButton.L5,
    "RightPaddle1": SteamButton.R4,
    "RightPaddle2": SteamButton.R5,
}
"""InputPlumber's names of the buttons, as its virtual Steam Deck takes them."""


@dataclass(frozen=True, slots=True)
class SteamButtons:
    """The buttons the system sends Steam by itself; nothing where its map cannot be read."""

    rear: tuple[SteamButton, ...] = ()
    held: SteamButton | None = None
    """What Steam gets from the upper left button held down."""


def read_steam_buttons(root: Path) -> SteamButtons:
    targets = dict(_MAPPING.findall(read_text(root / CAPABILITY_MAP) or ""))
    rear = (PADDLES.get(targets.get(key, "")) for key in REAR_KEYS)
    return SteamButtons(
        rear=tuple(button for button in rear if button is not None),
        held=PADDLES.get(targets.get(HELD_KEY, "")),
    )
