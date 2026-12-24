# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from origami.steam_buttons import CAPABILITY_MAP, SteamButton, SteamButtons, read_steam_buttons

from fakes import FakeRoot, capability_map


@pytest.mark.parametrize(
    ("left", "right", "held", "expected"),
    [
        # InputPlumber 0.86.1 on Bazzite, then 0.78.0 on SteamOS.
        (
            "LeftPaddle1",
            "RightPaddle1",
            "LeftPaddle2",
            SteamButtons((SteamButton.L4, SteamButton.R4), SteamButton.L5),
        ),
        (
            "LeftPaddle2",
            "RightPaddle2",
            "LeftTop",
            SteamButtons((SteamButton.L5, SteamButton.R5), None),
        ),
    ],
)
def test_the_map_tells_what_steam_gets(
    fake_root: FakeRoot, left: str, right: str, held: str, expected: SteamButtons
) -> None:
    fake_root.write(str(CAPABILITY_MAP), capability_map(left=left, right=right, held=held))

    assert read_steam_buttons(fake_root.path) == expected


def test_nothing_is_told_without_the_map(fake_root: FakeRoot) -> None:
    assert read_steam_buttons(fake_root.path) == SteamButtons()
