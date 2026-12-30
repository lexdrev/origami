# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
from pathlib import Path

import pytest

from origami.blocks import Context
from origami.blocks import monitoring as monitoring_block
from origami.blocks.monitoring import (
    JOURNAL,
    MANGOAPP,
    PRESETS,
    MonitoringBlock,
    MonitoringState,
)
from origami.decky_plugins import Conflicts
from origami.journal import ChangeJournal
from origami.monitoring import (
    FIRST_BLOCKS,
    MARK,
    SCALES,
    SIZES,
    Block,
    BlockChoice,
    Monitoring,
    Place,
    given_back,
    own_preset,
    preset_text,
    users_monitoring,
    with_preset,
    with_scale,
    without_scale,
)
from origami.settings import Settings, describe_changes

from fakes import FakeUser

USERS = """[preset 2]
legacy_layout=0
horizontal
hud_no_margin
background_alpha=0.15
fps
fps_metrics=avg,0.01
fps_color_change
fps_color=ff5a5a,ffd65a,62ff84
fps_value=46,61
frametime=0
frame_timing
gpu_stats
gpu_power
gpu_temp
cpu_stats
cpu_power
ram
vram
battery
battery_time
fsr
hide_fsr_sharpness
custom_text=TIME
time
"""
"""A level 2 written by hand, as on the console."""
OTHERS = "# my levels\n[preset 1]\nfps_only\n\n{}[preset 4]\ninherit\nfan\n"


def options(text: str) -> list[str]:
    """The lines of ORIGAMI's section after what is the same in every one."""
    lines = text.splitlines()
    return lines[lines.index("fps_value=38,58") + 1 :]


def test_the_monitoring_parses_and_keeps_its_defaults() -> None:
    assert Monitoring.from_json({}) == Monitoring()
    chosen = Monitoring(
        enabled=False,
        blocks=(
            BlockChoice(Block.CLOCK, extras=("seconds",)),
            BlockChoice(Block.FPS, shown=False, extras=("graph",)),
        ),
        own=(BlockChoice(Block.HDR),),
        size=28,
        background=0,
        place=Place.BOTTOM,
    )
    assert Monitoring.from_json(chosen.to_json()) == chosen
    assert Settings().updated({"monitoring": chosen.to_json()}).monitoring == chosen
    assert Settings().updated({"monitoring": None}).monitoring is None


def test_the_values_of_a_block_stand_in_one_order() -> None:
    parsed = BlockChoice.from_json({"block": "gpu", "extras": ["power", "temperature"]})
    assert parsed.extras == ("temperature", "power")


@pytest.mark.parametrize(
    "value",
    [
        "on",
        {"enabled": 1},
        {"size": 21},
        {"size": 24.0},
        {"background": True},
        {"place": "left"},
        {"blocks": "fps"},
        {"blocks": ["fps"]},
        {"blocks": [{"block": "wine"}]},
        {"blocks": [{"block": "ram", "extras": ["power"]}]},
        {"blocks": [{"block": "gpu", "extras": "power"}]},
        {"blocks": [{"block": "gpu", "extras": [None]}]},
        {"blocks": [{"block": "ram"}, {"block": "ram"}]},
        {"own": [{"block": "ram"}, {"block": "ram"}]},
    ],
)
def test_the_monitoring_refuses_bad_values(value: object) -> None:
    with pytest.raises(ValueError):
        Monitoring.from_json(value)


def test_the_first_set_as_mangohud_reads_it() -> None:
    text = preset_text(Monitoring())
    assert text.startswith(f"[preset 2]\n{MARK}\nlegacy_layout=0\nhorizontal\nhud_no_margin\n")
    assert options(text) == [
        "position=top-left",
        "font_size=24",
        "font_scale=1.0002",
        "background_alpha=0.15",
        "fps",
        "fps_metrics=avg,0.01",
        "frame_timing",
        "gpu_stats",
        "gpu_temp",
        "gpu_power",
        "cpu_stats",
        "cpu_temp",
        "cpu_power",
        "ram",
        "vram",
        "battery",
        "battery_time",
        "fsr",
        "time",
        "time_format=%H:%M",
    ]


def test_the_blocks_are_written_in_the_user_s_order_and_the_hidden_ones_are_not() -> None:
    chosen = Monitoring(
        blocks=(
            BlockChoice(Block.CLOCK, extras=("seconds", "label")),
            BlockChoice(Block.RAM, shown=False),
            BlockChoice(Block.REFRESH),
            BlockChoice(Block.FPS, extras=("low",)),
        ),
        size=20,
        background=0,
        place=Place.BOTTOM,
    )
    assert options(preset_text(chosen)) == [
        "position=bottom-left",
        "font_size=20",
        "font_scale=1.0001",
        "background_alpha=0.00",
        "custom_text=TIME",
        "time",
        "time_format=%T",
        "refresh_rate",
        "fps",
        "fps_metrics=0.01",
    ]


def test_only_level_2_of_the_file_is_replaced() -> None:
    section = preset_text(Monitoring())
    theirs = OTHERS.format(USERS)

    ours = with_preset(theirs, section)

    assert ours == OTHERS.format(section)
    assert own_preset(ours) and not own_preset(theirs)
    # Written again with another choice, it takes the place of the one before.
    larger = preset_text(Monitoring(size=28))
    assert with_preset(ours, larger) == OTHERS.format(larger)


@pytest.mark.parametrize(
    "original",
    [
        USERS,
        USERS.rstrip("\n"),
        OTHERS.format(USERS),
        OTHERS.format(""),
        OTHERS.format("").rstrip("\n"),
        USERS.replace("\n", "\r\n"),
        "",
        None,
    ],
)
def test_the_file_comes_back_as_it_was(original: str | None) -> None:
    ours = with_preset(original or "", preset_text(Monitoring()))
    assert own_preset(ours)
    assert given_back(ours, original) == original


def test_a_level_written_twice_is_one_as_mangohud_reads_it() -> None:
    twice = "[preset 2]\nfps\n[preset 2]\nram\n[preset 3]\nfps\n"
    ours = with_preset(twice, preset_text(Monitoring()))
    assert ours == preset_text(Monitoring()) + "[preset 3]\nfps\n"
    assert given_back(ours, twice) == twice
    found = users_monitoring(twice)
    assert found is not None
    assert [choice.block for choice in found.blocks] == [Block.FPS, Block.RAM]


def test_another_level_changed_meanwhile_stays() -> None:
    section = preset_text(Monitoring())
    changed = with_preset(USERS, section) + "[preset 3]\nfps\n"
    assert given_back(changed, USERS) == USERS + "[preset 3]\nfps\n"
    assert given_back(changed, USERS.rstrip("\n")) == USERS + "[preset 3]\nfps\n"
    assert given_back(changed, None) == "[preset 3]\nfps\n"


def test_the_user_s_own_level_is_read_into_blocks() -> None:
    found = users_monitoring(OTHERS.format(USERS))
    fps, gpu, _, *others, _ = FIRST_BLOCKS
    cpu = BlockChoice(Block.CPU, extras=("power",))
    clock = BlockChoice(Block.CLOCK, extras=("seconds", "label"))
    blocks = (fps, gpu, cpu, *others, clock)
    assert found == Monitoring(blocks=blocks, own=blocks, size=24, background=15)


def test_what_origami_does_not_offer_is_left_out_or_becomes_the_nearest() -> None:
    text = """[preset 2]
position = bottom-right # under the picture
font_size=19
time
time_format=%H:%M
gpu_stats
gpu_temp=0
gpu_fan
cpu_stats=0
fps
fps_metrics=0.001
wine
"""
    found = users_monitoring(text)
    assert found is not None
    assert found.blocks == tuple(map(BlockChoice, (Block.CLOCK, Block.GPU, Block.FPS)))
    # MangoHud's own background, as the section names none.
    assert (found.size, found.background, found.place) == (20, 50, Place.BOTTOM)


@pytest.mark.parametrize("text", ["", "[preset 1]\nfps\n", "[preset 2]\ninherit\nfps=0\n"])
def test_a_file_without_a_level_2_of_the_user_s(text: str) -> None:
    assert users_monitoring(text) is None


def test_a_size_that_is_no_number_is_mangohud_s_own() -> None:
    found = users_monitoring("[preset 2]\nram\nfont_size=big\nbackground_alpha=\n")
    assert found is not None
    assert (found.size, found.background) == (24, 50)


def test_the_log_tells_the_monitoring_in_short() -> None:
    before = Settings()
    after = before.updated({"monitoring": {"blocks": [{"block": "gpu", "extras": ["power"]}]}})
    assert describe_changes(before, after) == "monitoring on, 24 px, 15%, top: gpu(power)"
    assert describe_changes(after, before) == "monitoring null"


def make_block(
    tmp_path: Path, user: FakeUser, owner: list[str | None] | None = None
) -> tuple[MonitoringBlock, Path]:
    """A block and the user's presets.conf, which is not there yet."""
    root, home = tmp_path / "root", tmp_path / "root" / "home" / "user"
    home.mkdir(parents=True, exist_ok=True)

    async def conflicts() -> Conflicts:
        return Conflicts(
            lighting=None,
            saturation=None,
            vibration=None,
            triggers=None,
            power=None,
            boost=None,
            fans=None,
            sound=None,
            sharpness=None,
            monitoring=None if owner is None else owner[0],
        )

    journal = ChangeJournal(tmp_path / "changes.json")
    journal.load()
    block = MonitoringBlock(Context(root, journal, conflicts), home=home, runner=user)
    return block, home / PRESETS


def original(tmp_path: Path) -> object:
    """What the journal keeps of the user's file; "no entry" when it keeps nothing."""
    journal = ChangeJournal(tmp_path / "changes.json")
    journal.load()
    return journal.original(*JOURNAL) if journal.recorded(*JOURNAL) else "no entry"


def test_the_monitoring_needs_mangoapp_and_a_home(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    assert not block.supported()
    mangoapp = tmp_path / "root" / MANGOAPP
    mangoapp.parent.mkdir(parents=True)
    mangoapp.touch()
    assert block.supported()
    presets.parents[2].rmdir()
    assert not block.supported()


def test_the_file_is_there_while_the_monitoring_is_on(tmp_path: Path) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)

    async def scenario() -> None:
        await block.follow(Settings())
        assert user.calls == []

        await block.follow(Settings(monitoring=Monitoring()))
        assert presets.read_text(encoding="utf-8") == preset_text(Monitoring())
        assert original(tmp_path) is None

        # Any other setting changed leaves the file alone.
        done = len(user.calls)
        await block.follow(Settings(monitoring=Monitoring(), saturation=120))
        assert len(user.calls) == done

        await block.follow(Settings(monitoring=Monitoring(size=20)))
        assert "font_size=20\n" in presets.read_text(encoding="utf-8")

        await block.follow(Settings(monitoring=Monitoring(enabled=False)))
        assert not presets.parent.exists()
        assert original(tmp_path) == "no entry"

    asyncio.run(scenario())


def overlay(tmp_path: Path) -> Path:
    """mangoapp as it runs in a game session, and a process that ended; returns Steam's file."""
    steams = tmp_path / "mangohud.8zK1"
    for pid, name in ((7, "steam"), (8, "mangoapp")):
        process = tmp_path / "root" / "proc" / str(pid)
        process.mkdir(parents=True)
        (process / "comm").write_text(f"{name}\n", encoding="utf-8")
        (process / "environ").write_bytes(b"HOME=/home\0MANGOHUD_CONFIGFILE=%b\0" % bytes(steams))
    (tmp_path / "root" / "proc" / "9").mkdir()
    (tmp_path / "root" / "proc" / "9" / "comm").symlink_to("gone")
    return steams


class Overlay(FakeUser):
    """A user whose overlay notes the size and the scale each time it reads its levels."""

    def __init__(self, presets: Path) -> None:
        super().__init__()
        self.presets = presets
        self.read: list[tuple[str, str | None]] = []

    def __call__(
        self,
        *args: str,
        timeout: float,
        user: tuple[int, int] | None = None,
        feed: str | None = None,
    ) -> str:
        before = len(self.rereads)
        output = super().__call__(*args, timeout=timeout, user=user, feed=feed)
        if len(self.rereads) > before:
            text = self.presets.read_text(encoding="utf-8") if self.presets.exists() else ""
            found = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
            self.read.append((found.get("font_size", ""), found.get("font_scale")))
        return output


def test_the_overlay_reads_its_levels_once_the_changes_have_paused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(monitoring_block, "PAUSE_SECONDS", 0.05)
    monkeypatch.setattr(monitoring_block, "COLUMNS_SECONDS", 0.01)
    steams = overlay(tmp_path)
    user = Overlay(tmp_path / "root" / "home" / "user" / PRESETS)
    block, presets = make_block(tmp_path, user)

    async def scenario() -> None:
        for size in SIZES:
            await block.follow(Settings(monitoring=Monitoring(size=size)))
        assert user.rereads == []
        await asyncio.sleep(0.3)
        # The columns are counted once the font of the new size is there.
        assert user.read == [("28", None), ("28", SCALES[28])]
        assert set(user.rereads) == {steams}
        assert presets.read_text(encoding="utf-8") == preset_text(Monitoring(size=28))

        # The size stays: the columns do too.
        await block.follow(Settings(monitoring=Monitoring(size=28, background=50)))
        await asyncio.sleep(0.3)
        assert user.read[2:] == [("28", SCALES[28])]

        # The same file again leaves the overlay's averages alone.
        again, _ = make_block(tmp_path, user)
        await again.follow(Settings(monitoring=Monitoring(size=28, background=50)))
        await asyncio.sleep(0.3)
        assert len(user.read) == 3

        await block.follow(Settings())
        block.stop()
        await asyncio.sleep(0.3)
        assert len(user.read) == 3

    asyncio.run(scenario())


def test_the_users_file_comes_back_into_the_overlay_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(monitoring_block, "PAUSE_SECONDS", 0.05)
    monkeypatch.setattr(monitoring_block, "COLUMNS_SECONDS", 0.01)
    overlay(tmp_path)
    user = Overlay(tmp_path / "root" / "home" / "user" / PRESETS)
    block, _ = make_block(tmp_path, user)

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        await asyncio.sleep(0.3)
        await block.follow(Settings())
        await asyncio.sleep(0.3)
        assert user.read[2:] == [("", None)]

    asyncio.run(scenario())


def test_a_size_that_could_not_be_drawn_is_told_and_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(monitoring_block, "PAUSE_SECONDS", 0.05)
    monkeypatch.setattr(monitoring_block, "COLUMNS_SECONDS", 0.01)
    overlay(tmp_path)
    user = Overlay(tmp_path / "root" / "home" / "user" / PRESETS)
    block, _ = make_block(tmp_path, user)

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        user.failing = "mv"
        await asyncio.sleep(0.3)
        assert "Monitoring not drawn for the new size" in caplog.text
        user.failing = None
        await block.follow(Settings(monitoring=Monitoring(background=0)))
        await asyncio.sleep(0.3)
        assert user.read == [("24", None), ("24", SCALES[24])]

    asyncio.run(scenario())


def test_only_origamis_section_changes_its_scale() -> None:
    text = with_preset("[preset 1]\nfont_scale=1.2\n", preset_text(Monitoring()))
    bare = without_scale(text)
    assert bare == text.replace(f"font_scale={SCALES[24]}\n", "")
    assert "font_scale=1.2\n" in bare
    assert with_scale(bare) == with_scale(text) == text


def test_the_next_start_finds_its_own_file_and_leaves_it(tmp_path: Path) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)
    presets.parent.mkdir(parents=True)
    presets.write_text(USERS, encoding="utf-8")
    asyncio.run(block.follow(Settings(monitoring=Monitoring())))
    user.calls.clear()

    again, _ = make_block(tmp_path, user)
    asyncio.run(again.follow(Settings(monitoring=Monitoring())))

    assert [call[0] for call in user.calls] == ["head"]
    assert original(tmp_path) == USERS
    asyncio.run(again.follow(Settings()))
    assert presets.read_text(encoding="utf-8") == USERS


def test_a_file_written_over_origami_s_is_the_one_to_put_back(tmp_path: Path) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        presets.write_text(USERS, encoding="utf-8")
        await block.follow(Settings(monitoring=Monitoring(size=28)))
        assert own_preset(presets.read_text(encoding="utf-8"))
        assert original(tmp_path) == USERS

        # Written over once more and switched off then, it stays as it is.
        presets.write_text("[preset 1]\nfps\n", encoding="utf-8")
        await block.follow(Settings())
        assert presets.read_text(encoding="utf-8") == "[preset 1]\nfps\n"
        assert original(tmp_path) == "no entry"

    asyncio.run(scenario())


@pytest.mark.parametrize("left", [None, "", "\n"])
def test_a_file_gone_or_emptied_meanwhile_does_not_lose_the_user_s(
    tmp_path: Path, left: str | None
) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    presets.parent.mkdir(parents=True)
    presets.write_text(USERS, encoding="utf-8")

    def lose() -> None:
        presets.unlink()
        if left is not None:
            presets.write_text(left, encoding="utf-8")

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        lose()
        await block.follow(Settings(monitoring=Monitoring(size=28)))
        ours = with_preset(USERS, preset_text(Monitoring(size=28)))
        assert presets.read_text(encoding="utf-8") == ours
        assert original(tmp_path) == USERS

        lose()
        await block.follow(Settings())
        assert presets.read_text(encoding="utf-8") == USERS
        assert original(tmp_path) == "no entry"

    asyncio.run(scenario())


def test_origami_s_level_is_known_without_its_comment(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    presets.parent.mkdir(parents=True)
    presets.write_text(USERS, encoding="utf-8")

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        ours = presets.read_text(encoding="utf-8")
        presets.write_text(ours.replace(f"{MARK}\n", ""), encoding="utf-8")
        await block.follow(Settings(monitoring=Monitoring(size=28)))
        assert original(tmp_path) == USERS
        await block.follow(Settings())
        assert presets.read_text(encoding="utf-8") == USERS

    asyncio.run(scenario())


def test_a_level_of_origami_s_nobody_recorded_goes_too(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    presets.parent.mkdir(parents=True)
    ours = with_preset("[preset 1]\nfps\n", preset_text(Monitoring()))
    presets.write_text(ours, encoding="utf-8")
    asyncio.run(block.follow(Settings()))
    assert presets.read_text(encoding="utf-8") == "[preset 1]\nfps\n"

    # And a file without one stays as it is.
    presets.write_text(USERS, encoding="utf-8")
    block.give_back()
    assert presets.read_text(encoding="utf-8") == USERS


def test_a_folder_with_other_files_stays(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    presets.parent.mkdir(parents=True)
    other = presets.with_name("MangoHud.conf")
    other.write_text("fps\n", encoding="utf-8")
    asyncio.run(block.follow(Settings(monitoring=Monitoring())))
    block.give_back()
    assert list(presets.parent.iterdir()) == [other]


def test_a_journal_lost_meanwhile_starts_from_the_file_without_origami_s_level(
    tmp_path: Path,
) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    presets.parent.mkdir(parents=True)
    ours = with_preset("[preset 1]\nfps\n", preset_text(Monitoring()))
    presets.write_text(ours, encoding="utf-8")

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        assert original(tmp_path) == "[preset 1]\nfps\n"
        await block.follow(Settings())
        assert presets.read_text(encoding="utf-8") == "[preset 1]\nfps\n"

    asyncio.run(scenario())


def test_a_link_in_the_home_stays_a_link(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    kept = tmp_path / "root" / "home" / "user" / "dotfiles" / "presets.conf"
    kept.parent.mkdir()
    kept.write_text(USERS, encoding="utf-8")
    presets.parent.mkdir(parents=True)
    presets.symlink_to(kept)

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        assert presets.is_symlink() and own_preset(kept.read_text(encoding="utf-8"))
        await block.follow(Settings())
        assert presets.is_symlink() and kept.read_text(encoding="utf-8") == USERS

    asyncio.run(scenario())


def test_another_plugin_s_levels_are_left_alone(tmp_path: Path) -> None:
    owner: list[str | None] = ["Overlay Plugin"]
    user = FakeUser()
    block, presets = make_block(tmp_path, user, owner)
    presets.parent.mkdir(parents=True)
    presets.write_text(USERS, encoding="utf-8")
    settings = Settings(monitoring=Monitoring())

    async def scenario() -> None:
        await block.follow(settings)
        assert user.calls == []

        owner[0] = None
        await block.follow(settings)
        ours = presets.read_text(encoding="utf-8")
        assert own_preset(ours)

        # Switched on, the plugin finds the user's own file.
        owner[0] = "Overlay Plugin"
        await block.follow(settings)
        assert presets.read_text(encoding="utf-8") == USERS
        assert original(tmp_path) == "no entry"

        # One quicker than ORIGAMI writes over its section and puts it back in the end.
        owner[0] = None
        await block.follow(settings)
        presets.write_text("[preset 2]\nfps\n", encoding="utf-8")
        owner[0] = "Overlay Plugin"
        await block.follow(settings)
        presets.write_text(ours, encoding="utf-8")
        owner[0] = None
        await block.follow(settings)
        await block.follow(Settings())
        assert presets.read_text(encoding="utf-8") == USERS

    asyncio.run(scenario())


def test_the_user_s_own_level_is_told_until_origami_s_is_there(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())

    async def scenario() -> None:
        assert (await block.state()).found is None
        presets.parent.mkdir(parents=True)
        presets.write_text(USERS, encoding="utf-8")
        assert (await block.state()).found == users_monitoring(USERS)
        await block.follow(Settings(monitoring=Monitoring()))
        assert (await block.state()).found is None

    asyncio.run(scenario())


def test_a_file_that_is_not_readable_is_no_level_of_the_user_s(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)
    presets.parent.mkdir(parents=True)
    presets.write_text(USERS, encoding="utf-8")
    user.failing = "head"
    assert asyncio.run(block.state()) == MonitoringState(found=None, failed=False)
    assert "not readable" in caplog.text

    # Switched off all the while, the monitoring has not failed at anything.
    asyncio.run(block.follow(Settings()))
    assert not asyncio.run(block.state()).failed


def test_a_file_in_another_encoding_is_left_alone(tmp_path: Path) -> None:
    block, presets = make_block(tmp_path, FakeUser())
    presets.parent.mkdir(parents=True)
    theirs = "[preset 2]\ncustom_text=Время\n".encode("cp1251")
    presets.write_bytes(theirs)

    async def scenario() -> None:
        await block.follow(Settings(monitoring=Monitoring()))
        assert (await block.state()).failed
        await block.follow(Settings())
        assert not (await block.state()).failed

    asyncio.run(scenario())
    assert presets.read_bytes() == theirs
    assert original(tmp_path) == "no entry"


def test_a_failed_write_is_logged_and_the_next_change_tries_again(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)
    presets.parent.mkdir(parents=True)
    presets.write_text(USERS, encoding="utf-8")
    settings = Settings(monitoring=Monitoring())

    async def scenario() -> None:
        user.failing = "mv"
        await block.follow(settings)
        assert "Monitoring not set" in caplog.text
        assert presets.read_text(encoding="utf-8") == USERS
        assert (await block.state()).failed
        user.failing = None
        await block.follow(settings)
        assert not (await block.state()).failed
        assert own_preset(presets.read_text(encoding="utf-8"))
        assert original(tmp_path) == USERS

    asyncio.run(scenario())


def test_without_the_overlay_the_file_is_written_all_the_same(tmp_path: Path) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)
    asyncio.run(block.follow(Settings(monitoring=Monitoring())))
    assert own_preset(presets.read_text(encoding="utf-8"))
    block.give_back()
    assert not presets.exists()
    assert user.rereads == []


def test_giving_back_does_not_raise(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    user = FakeUser()
    block, presets = make_block(tmp_path, user)
    asyncio.run(block.follow(Settings(monitoring=Monitoring())))
    user.failing = "rm"
    block.give_back()
    assert "Monitoring not taken away" in caplog.text
    assert presets.exists()
    assert original(tmp_path) is None
