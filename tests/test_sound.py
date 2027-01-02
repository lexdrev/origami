# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import json
import os
import re
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from origami import clock
from origami.blocks import Context
from origami.blocks import sound as sound_block
from origami.blocks.sound import CONFIG, UNIT, SoundBlock
from origami.decky_plugins import Conflicts
from origami.journal import ChangeJournal
from origami.jsonio import JsonValue
from origami.proc import CommandError
from origami.settings import Settings
from origami.sound import (
    NODE,
    ROG_ALLY,
    ROG_ALLY_X,
    SPEAKER_ZONES,
    XBOX_ALLY,
    XBOX_ALLY_X20,
    GameSound,
    Profile,
    Sound,
    Speakers,
    Voicing,
    Width,
    Zone,
    chain_config,
    controls,
    filter_node,
    find_speakers,
    foreign_filter,
    regulator_controls,
    set_param_props,
)

HDA_SINK = "alsa_output.pci-0000_64_00.6.analog-stereo"
X20_SINK = "alsa_output.pci-0000_c4_00.5-platform-amd_sdw.HiFi__Speaker__sink"


def hda_dump(
    route: str = "analog-output-speaker", *, filter_running: bool = False
) -> list[JsonValue]:
    """pw-dump's objects as on the Xbox Ally X: the speakers and the jack are routes of one sink."""
    objects: list[JsonValue] = [
        {
            "id": 44,
            "type": "PipeWire:Interface:Device",
            "info": {
                "props": {"device.api": "alsa", "device.name": "alsa_card.pci-0000_64_00.6"},
                "params": {
                    "EnumRoute": [
                        {"direction": "Input", "name": "analog-input-internal-mic"},
                        {"direction": "Output", "name": "analog-output-speaker"},
                        {"direction": "Output", "name": "analog-output-headphones"},
                    ],
                    "Route": [
                        {"direction": "Input", "name": "analog-input-internal-mic"},
                        {"direction": "Output", "name": route},
                    ],
                },
            },
        },
        {
            "id": 52,
            "type": "PipeWire:Interface:Node",
            "info": {
                "props": {"media.class": "Audio/Sink", "node.name": HDA_SINK, "device.id": 44}
            },
        },
    ]
    if filter_running:
        objects.append(
            {
                "id": 90,
                "type": "PipeWire:Interface:Node",
                "info": {
                    "props": {"media.class": "Audio/Sink", "node.name": f"effect_input.{NODE}"}
                },
            }
        )
    return objects


def test_sound_settings_parse_and_keep_their_defaults() -> None:
    assert Sound.from_json({}) == Sound()
    sound = Sound.from_json({"enabled": False, "volume_db": 6, "width": "strong", "voices": False})
    assert sound == Sound(enabled=False, volume_db=6, width=Width.STRONG, voices=False)
    assert Sound.from_json(sound.to_json()) == sound


@pytest.mark.parametrize(
    "value",
    [
        {"volume_db": 5},
        {"volume_db": True},
        {"volume_db": "4"},
        {"width": "wide"},
        {"voices": 1},
        {"profile": "stereo"},
        {"voicing": "bright"},
        {"leveler": 1},
        [],
    ],
)
def test_sound_settings_refuse_bad_values(value: object) -> None:
    with pytest.raises(ValueError):
        Sound.from_json(value)


def test_sound_settings_carry_the_profile_voicing_and_leveler() -> None:
    sound = Sound.from_json(
        {"profile": "game", "voicing": "warm", "leveler": False, "volume_db": 0}
    )
    assert sound == Sound(volume_db=0, profile=Profile.GAME, voicing=Voicing.WARM, leveler=False)
    assert Sound.from_json(sound.to_json()) == sound


def test_settings_keep_sound_and_the_clock_fix() -> None:
    settings = Settings().updated({"sound": {"volume_db": 0}, "clock_fix": True})
    assert settings.sound == Sound(volume_db=0)
    assert settings.clock_fix is True
    saved = settings.to_json()
    del saved["version"]
    assert Settings().updated(saved) == settings
    restored = settings.restored()
    assert restored.sound is None
    assert restored.clock_fix is None


def test_controls_follow_the_settings() -> None:
    assert controls(Sound(volume_db=0, width=Width.OFF, voices=False)) == {
        "dc_g:Add": 1.0,
        "dc_k:Add": 0.0,
        "dc_w:Add": 0.0,
        "dc_d:Add": 0.0,
        "dc_c:Add": 0.0,
        "dc_v:Add": 0.0,
    }
    values = controls(Sound(volume_db=6, width=Width.STRONG, voices=True))
    assert values["dc_g:Add"] == pytest.approx(10 ** (6 / 20))
    assert values["dc_k:Add"] > controls(Sound(width=Width.MODERATE))["dc_k:Add"]
    assert values["dc_d:Add"] > 0
    assert values["dc_c:Add"] > 0
    assert values["dc_v:Add"] > 0


def test_set_param_props() -> None:
    assert set_param_props({"dc_g:Add": 1.584893192, "dc_k:Add": 0.0}) == (
        '{ params = [ "dc_g:Add" 1.58489319 "dc_k:Add" 0 ] }'
    )


def test_the_xbox_ally_protection_holds_the_band_around_1_khz() -> None:
    values = regulator_controls(XBOX_ALLY)
    assert [values[f"ce_{band}"] for band in range(8)] == [1, 1, 1, 0, 0, 0, 0, 0]
    assert [values[f"cbe_{band}"] for band in range(1, 8)] == [1, 1, 0, 0, 0, 0, 0]
    assert values["sf_1"] == 932.8
    assert values["sf_2"] == 1163.5
    assert values["al_0"] == pytest.approx(1.0)
    assert values["al_1"] == pytest.approx(0.177827941)
    assert values["cr_1"] == 100
    assert values["kn_1"] == pytest.approx(0.5956621435)
    assert values["sla_1"] == 1
    # Each band goes by its louder channel, so a sound in one speaker is held like one in both.
    assert values["scs_1"] == 5


def test_the_x20_protection_has_eight_bands() -> None:
    values = regulator_controls(XBOX_ALLY_X20)
    assert all(values[f"ce_{band}"] == 1 for band in range(8))
    assert [values[f"sf_{band}"] for band in range(1, 8)] == [
        zone.up_to_hz for zone in XBOX_ALLY_X20[:-1]
    ]


def test_the_protection_takes_at_most_eight_bands() -> None:
    with pytest.raises(ValueError):
        regulator_controls(tuple(Zone(float(100 * index), -6.0) for index in range(9)))


def test_every_rog_ally_is_supported() -> None:
    assert set(SPEAKER_ZONES) == {"RC71L", "RC72LA", "RC73XA", "RC73YA", "RC74XA"}


@pytest.mark.parametrize("zones", [ROG_ALLY, ROG_ALLY_X, XBOX_ALLY, XBOX_ALLY_X20])
def test_the_zones_of_a_console_fit_the_protection(zones: tuple[Zone, ...]) -> None:
    crossovers = [zone.up_to_hz for zone in zones[:-1] if zone.up_to_hz is not None]
    assert len(crossovers) == len(zones) - 1
    assert crossovers == sorted(set(crossovers))
    assert zones[-1].up_to_hz is None
    assert all(-60.0 <= zone.threshold_db <= 0.0 for zone in zones)
    values = regulator_controls(zones)
    assert [values[f"ce_{band}"] for band in range(8)] == [1] * len(zones) + [0] * (8 - len(zones))


def test_the_rog_ally_x_protection_merges_two_of_asus_bands_at_the_lower_threshold() -> None:
    values = regulator_controls(ROG_ALLY_X)
    assert values["sf_3"] == pytest.approx(392.2)
    assert values["sf_4"] == pytest.approx(744.1)
    assert values["al_3"] == pytest.approx(10 ** (-21.3125 / 20))


@pytest.mark.parametrize("zones", [ROG_ALLY, ROG_ALLY_X, XBOX_ALLY, XBOX_ALLY_X20])
def test_chain_config_links_only_its_own_nodes(zones: tuple[Zone, ...]) -> None:
    text = chain_config(zones, HDA_SINK, Sound(), Path("/plugin/assets/audio"))
    names = set(re.findall(r'name = "([a-z_0-9]+)"', text))
    for endpoint in re.findall(r'(?:output|input) = "([a-z_0-9]+):', text):
        assert endpoint in names
    assert f'filter.smart.target = {{ node.name = "{HDA_SINK}" }}' in text
    assert f'node.name = "effect_input.{NODE}"' in text
    assert '"Add" = 1.58489319' in text
    assert text.count("{") == text.count("}")


def test_the_profile_and_voicing_choose_the_chain_nodes() -> None:
    audio = Path("/plugin/assets/audio")
    movie = chain_config(XBOX_ALLY, HDA_SINK, Sound(profile=Profile.MOVIE), audio)
    assert 'filename = "/plugin/assets/audio/balanced.irs"' in movie
    assert 'plugin = "http://lsp-plug.in/plugins/lv2/para_equalizer_x16_lr"' in movie
    assert 'plugin = "http://lsp-plug.in/plugins/lv2/autogain_stereo"' in movie
    assert "gl_0 = 1.24165231" in movie
    assert "tfall_l = 4000" in movie
    assert 'output = "conv_l:Out" input = "dialog:in_l"' in movie
    assert 'output = "dialog:out_l" input = "autogain:in_l"' in movie

    game_off = chain_config(
        XBOX_ALLY,
        HDA_SINK,
        Sound(profile=Profile.GAME, voicing=Voicing.DETAILED, leveler=False),
        audio,
    )
    assert "detailed.irs" in game_off
    assert "para_equalizer_x16_lr" not in game_off
    assert "autogain_stereo" not in game_off

    dynamic = chain_config(XBOX_ALLY, HDA_SINK, Sound(profile=Profile.DYNAMIC), audio)
    assert "para_equalizer_x16_lr" in dynamic
    assert "autogain_stereo" not in dynamic
    voice = chain_config(XBOX_ALLY, HDA_SINK, Sound(profile=Profile.VOICE), audio)
    assert "gl_0 = 1.41253754" in voice
    assert "autogain_stereo" not in voice
    music = chain_config(XBOX_ALLY, HDA_SINK, Sound(profile=Profile.MUSIC), audio)
    assert "para_equalizer_x16_lr" not in music
    assert "autogain_stereo" not in music
    warm = chain_config(XBOX_ALLY, HDA_SINK, Sound(voicing=Voicing.WARM), audio)
    assert "warm.irs" in warm


def test_the_speakers_of_an_hda_console() -> None:
    assert find_speakers(hda_dump()) == Speakers(HDA_SINK, playing=True)
    assert find_speakers(hda_dump("analog-output-headphones")) == Speakers(HDA_SINK, playing=False)


def test_the_speakers_of_a_soundwire_console_have_their_own_sink() -> None:
    objects: list[JsonValue] = [
        {
            "id": 61,
            "type": "PipeWire:Interface:Node",
            "info": {"props": {"media.class": "Audio/Sink", "node.name": X20_SINK}},
        },
        {
            "id": 62,
            "type": "PipeWire:Interface:Node",
            "info": {
                "props": {
                    "media.class": "Audio/Sink",
                    "node.name": X20_SINK.replace("Speaker", "Headphones"),
                }
            },
        },
    ]
    assert find_speakers(objects) == Speakers(X20_SINK, playing=True)


def test_a_usb_speaker_is_not_the_speakers_of_the_console() -> None:
    usb: list[JsonValue] = [
        {
            "id": 70,
            "type": "PipeWire:Interface:Device",
            "info": {
                "params": {
                    "EnumRoute": [{"direction": "Output", "name": "analog-output-speaker"}],
                    "Route": [{"direction": "Output", "name": "analog-output-speaker"}],
                }
            },
        },
        {
            "id": 71,
            "type": "PipeWire:Interface:Node",
            "info": {
                "props": {
                    "media.class": "Audio/Sink",
                    "node.name": "alsa_output.usb-Generic_USB_Speaker-00.analog-stereo",
                    "device.id": 70,
                }
            },
        },
    ]
    assert find_speakers(usb) is None
    assert find_speakers(usb + hda_dump()) == Speakers(HDA_SINK, playing=True)


def test_no_speakers_without_a_speaker_sink() -> None:
    assert find_speakers([]) is None
    assert find_speakers(hda_dump()[1:]) is None


def node(name: str, **props: JsonValue) -> JsonValue:
    """A PipeWire node as pw-dump prints it, with these properties besides its name."""
    return {
        "id": 120,
        "type": "PipeWire:Interface:Node",
        "info": {"props": {"node.name": name, **props}},
    }


def smart_filter(name: str, sink: str, description: str = "") -> JsonValue:
    """A smart filter aimed at `sink`; pw-dump prints the target as text."""
    return node(
        f"effect_input.{name}",
        **{
            "filter.smart": True,
            "filter.smart.name": name,
            "filter.smart.target": f'{{ node.name = "{sink}" }}',
            "node.description": description,
        },
    )


def test_other_programs_that_process_the_speakers_are_found_in_pipewire() -> None:
    alone = [*hda_dump(), smart_filter(NODE, HDA_SINK, "ORIGAMI sound")]
    assert foreign_filter(alone, HDA_SINK) is None
    # A program known by its node: an equaliser inside a bigger plugin, an app outside Decky.
    assert foreign_filter([*alone, node("effect_output.pdc_eq")], HDA_SINK) == "Panel de Control"
    assert foreign_filter([*alone, node("allydsp_in")], HDA_SINK) == "Ally Audio"
    assert foreign_filter([*alone, node("easyeffects_sink")], HDA_SINK) == "EasyEffects"
    # Any other smart filter aimed at the speakers, by its description or else its node.
    other = smart_filter("someone", HDA_SINK, "Someone's equaliser")
    assert foreign_filter([*alone, other], HDA_SINK) == "Someone's equaliser"
    assert foreign_filter([smart_filter("someone", HDA_SINK)], HDA_SINK) == "effect_input.someone"
    # One aimed at another sink, or seen while the speaker sink is unknown, does not count.
    assert (
        foreign_filter([*alone, smart_filter("someone", "alsa_output.usb-dock")], HDA_SINK) is None
    )
    assert foreign_filter([other], None) is None
    assert foreign_filter([node("easyeffects_sink")], None) == "EasyEffects"


def test_the_filter_node() -> None:
    assert filter_node(hda_dump()) is None
    assert filter_node(hda_dump(filter_running=True)) == 90


def test_local_rtc(tmp_path: Path) -> None:
    assert not clock.local_rtc(tmp_path)
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/adjtime").write_text("0.0 1 0.0\n1\nUTC\n", encoding="utf-8")
    assert not clock.local_rtc(tmp_path)
    (tmp_path / "etc/adjtime").write_text("0.0 1 0.0\n1\nLOCAL\n", encoding="utf-8")
    assert clock.local_rtc(tmp_path)


def test_the_crackle_needs_a_local_rtc_a_zone_and_chrony(tmp_path: Path) -> None:
    (tmp_path / "etc").mkdir()
    (tmp_path / "etc/adjtime").write_text("0.0 1 0.0\n1\nLOCAL\n", encoding="utf-8")
    assert not clock.crackles_after_sleep(tmp_path, offset_seconds=3600)
    (tmp_path / "usr/bin").mkdir(parents=True)
    (tmp_path / "usr/bin/chronyc").touch()
    assert clock.crackles_after_sleep(tmp_path, offset_seconds=3600)
    assert not clock.crackles_after_sleep(tmp_path, offset_seconds=0)


# chronyc -c tracking on the console: Ref time, then System time, negative while the clock is fast.
TRACKING = (
    "C3FA7269,195.250.114.105,3,{},{},0.000521504,0.018085383,-10.323,0.007,0.206,0.014,0.005,"
    "1034.1,Normal\n"
)


class FakeChrony:
    """chronyc: one tracking answer after another, the last again and again; makestep."""

    def __init__(self, *tracking: tuple[float, float]) -> None:
        self.tracking = list(tracking)
        self.calls: list[tuple[str, ...]] = []

    async def __call__(
        self, *args: str, user: tuple[int, int] | None = None, env: Mapping[str, str] | None = None
    ) -> str:
        assert user is None and env is None
        self.calls.append(args)
        if args == ("chronyc", "-c", "tracking"):
            measured, offset = self.tracking.pop(0) if len(self.tracking) > 1 else self.tracking[0]
            return TRACKING.format(measured, offset)
        return ""

    @property
    def stepped(self) -> bool:
        return ("chronyc", "makestep") in self.calls


def test_chrony_tracking() -> None:
    tracking = clock.Tracking.parse(TRACKING.format("1794174174.232582072", "-0.000158642"))
    assert tracking == clock.Tracking(measured=1794174174.232582072, offset=-0.000158642)
    with pytest.raises(ValueError, match="Cannot talk"):
        clock.Tracking.parse("506 Cannot talk to daemon\n")


def test_the_clock_is_stepped_once_chrony_finds_it_off(caplog: pytest.LogCaptureFixture) -> None:
    # The wake: chrony slews nothing until its first measurement finds the clock an hour fast.
    chrony = FakeChrony((100.0, -0.0001), (100.0, -0.0001), (4000.0, -3599.31))
    caplog.set_level("INFO")

    asyncio.run(clock.step_when_off(chrony, poll_seconds=0))

    assert chrony.calls[-1] == ("chronyc", "makestep")
    assert "3599.3 s off" in caplog.text


def test_the_clock_is_left_alone_when_the_measurement_after_the_wake_finds_it_right() -> None:
    chrony = FakeChrony((100.0, -0.0001), (130.0, 0.002))

    asyncio.run(clock.step_when_off(chrony, poll_seconds=0))

    assert not chrony.stepped
    assert len(chrony.calls) == 2


def test_the_wait_for_chrony_ends_without_the_network(caplog: pytest.LogCaptureFixture) -> None:
    chrony = FakeChrony((100.0, 0.0))
    caplog.set_level("INFO")

    asyncio.run(
        clock.step_when_off(
            chrony,
            watch_seconds=0.03,
            poll_seconds=0.01,
            late_watch_seconds=0.03,
            late_poll_seconds=0.01,
        )
    )

    assert not chrony.stepped
    assert "measured nothing" in caplog.text


def test_the_clock_is_stepped_when_the_network_comes_back_late(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Nothing measured during the early watch; the measurement comes in the late one.
    chrony = FakeChrony(*[(100.0, -0.0001)] * 12, (4000.0, -3599.31))
    caplog.set_level("INFO")

    asyncio.run(
        clock.step_when_off(
            chrony,
            watch_seconds=0.03,
            poll_seconds=0.01,
            late_watch_seconds=5.0,
            late_poll_seconds=0.01,
        )
    )

    assert chrony.stepped
    assert "measured nothing" not in caplog.text


def test_a_chrony_that_does_not_answer_is_no_failure(caplog: pytest.LogCaptureFixture) -> None:
    async def silent(*args: str) -> str:
        raise CommandError(f"{args[0]} exited with 1: 506 Cannot talk to daemon", 1)

    asyncio.run(clock.step_when_off(silent, poll_seconds=0))

    assert "Clock not checked" in caplog.text


def test_a_wake_steps_the_clock_only_with_the_fix_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def crackles(_root: Path) -> bool:
        return True

    monkeypatch.setattr(clock, "crackles_after_sleep", crackles)
    chrony = FakeChrony((100.0, -3599.31))

    async def conflicts() -> Conflicts:
        return no_conflicts()

    context = Context(tmp_path, ChangeJournal(tmp_path / "changes.json"), conflicts)
    block = SoundBlock(
        context,
        plugin_dir=Path("/plugin"),
        board=lambda: "RC73XA",
        runner=chrony,
    )

    async def wake(settings: Settings) -> None:
        await block.watch_clock(settings)
        await asyncio.sleep(0.05)

    asyncio.run(wake(Settings(clock_fix=False)))
    assert chrony.calls == []
    asyncio.run(wake(Settings(clock_fix=True)))
    assert chrony.stepped


RUNTIME = Path("run/user") / str(os.getuid())
"""The session user's runtime folder in the fake root. The block takes the user from the owner of
the PipeWire socket there, and the test's socket belongs to whoever runs the tests: 1000 on the
console and in WSL, another user on GitHub's runners."""


class FakeSession:
    """The session user's commands: PipeWire's objects, and the filter's service."""

    def __init__(self) -> None:
        self.route = "analog-output-speaker"
        self.running = False
        """The node of the filter shows in pw-dump."""
        self.active = False
        """The service of the filter exists."""
        self.comes_up = True
        """A started filter shows its node; False for one PipeWire cannot load."""
        self.failing: str | None = None
        """A command that fails."""
        self.foreign: str | None = None
        """The node of another program that processes the speakers."""
        self.dumps = 0
        self.calls: list[tuple[str, ...]] = []
        self.users: list[tuple[int, int] | None] = []
        self.mic_loaded = False
        self.load_args: tuple[str, ...] = ()
        self.raw_source = "alsa_input.pci-0000_64_00.6.analog-stereo"
        self.default_source = self.raw_source

    async def __call__(
        self, *args: str, user: tuple[int, int] | None = None, env: Mapping[str, str] | None = None
    ) -> str:
        assert env is not None and env["XDG_RUNTIME_DIR"].startswith("/run/user/")
        self.users.append(user)
        if args[0] == "pw-dump":
            self.dumps += 1
            objects = hda_dump(self.route, filter_running=self.running)
            if self.foreign is not None:
                objects.append(node(self.foreign))
            return json.dumps(objects)
        self.calls.append(args)
        if args[0] == self.failing:
            raise CommandError(f"{args[0]} exited with 1: no", 1)
        if args[0] == "pactl":
            return self._pactl(*args[1:])
        if args[0] == "systemd-run":
            self.active = True
            self.running = self.comes_up
        elif args[:3] == ("systemctl", "--user", "stop"):
            if not self.active:
                # systemd collects the stopped service, and stopping what is not there fails so.
                raise CommandError(
                    "systemctl exited with 5: Unit origami-sound.service not loaded.", 5
                )
            self.running = self.active = False
        return ""

    def _pactl(self, *args: str) -> str:
        result = ""
        if args[:3] == ("list", "short", "modules"):
            if self.mic_loaded:
                result = (
                    "77\tmodule-echo-cancel\tsource_name=origami_mic "
                    f"source_master={self.raw_source} aec_method=webrtc\n"
                )
        elif args[:3] == ("list", "short", "sources"):
            result = f"0\t{self.raw_source}\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n"
        elif args[:1] == ("load-module",):
            assert args[1] == "module-echo-cancel"
            self.mic_loaded = True
            self.load_args = args
            result = "77\n"
        elif args[:1] == ("unload-module",):
            self.mic_loaded = False
        elif args[:1] == ("set-default-source",):
            self.default_source = args[1]
        elif args[:1] == ("get-default-source",):
            result = self.default_source + "\n"
        elif args[:4] == ("-f", "json", "list", "sink-inputs"):
            result = json.dumps([{"index": 5, "properties": {"node.name": "echo-cancel-playback"}}])
        return result

    def started(self) -> int:
        return sum(call[0] == "systemd-run" for call in self.calls)


def in_journal(tmp_path: Path) -> bool:
    """Whether the journal on disk holds the filter, as the changes screen would list it."""
    journal = ChangeJournal(tmp_path / "changes.json")
    journal.load()
    return journal.recorded("sound", "filter")


def no_conflicts(sound: str | None = None) -> Conflicts:
    return Conflicts(
        lighting=None,
        saturation=None,
        vibration=None,
        triggers=None,
        power=None,
        boost=None,
        fans=None,
        sound=sound,
        sharpness=None,
        monitoring=None,
    )


def make_block(
    tmp_path: Path,
    session: FakeSession,
    owner: list[str | None],
    board: str = "RC73XA",
    now: Callable[[], float] = time.monotonic,
) -> SoundBlock:
    socket = tmp_path / RUNTIME / "pipewire-0"
    socket.parent.mkdir(parents=True)
    socket.touch()

    async def conflicts() -> Conflicts:
        return no_conflicts(owner[0])

    context = Context(tmp_path, ChangeJournal(tmp_path / "changes.json"), conflicts)
    return SoundBlock(
        context,
        plugin_dir=Path("/plugin"),
        board=lambda: board,
        runner=session,
        now=now,
    )


@pytest.fixture(autouse=True)
def no_detached_programs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    started: list[tuple[str, ...]] = []

    def start(*args: str, **_: object) -> None:
        started.append(args)

    monkeypatch.setattr(sound_block, "start_detached", start)
    return started


def test_the_filter_starts_changes_live_and_stops(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    owner: list[str | None] = [None]
    block = make_block(tmp_path, session, owner)

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound()))
        config = tmp_path / RUNTIME / CONFIG
        assert config.exists()
        assert HDA_SINK in config.read_text(encoding="utf-8")
        assert session.calls[-1][:3] == ("systemd-run", "--user", f"--unit={UNIT}")
        assert "--setenv=LV2_PATH=/plugin/bin/lv2" in session.calls[-1]
        assert in_journal(tmp_path)
        # A change goes into the running filter, only what changed.
        await block.follow(Settings(sound=Sound(volume_db=6)))
        assert session.calls[-1] == (
            "pw-cli",
            "set-param",
            "90",
            "Props",
            '{ params = [ "dc_g:Add" 1.99526231 ] }',
        )
        # Headphones on the speakers' sink stop it, the speakers start it again.
        session.route = "analog-output-headphones"
        await block.follow(Settings(sound=Sound(volume_db=6)))
        assert session.calls[-1] == ("systemctl", "--user", "stop", UNIT)
        # The filter only waits, so the journal keeps it.
        assert in_journal(tmp_path)
        session.route = "analog-output-speaker"
        await block.follow(Settings(sound=Sound(volume_db=6)))
        assert session.calls[-1][0] == "systemd-run"
        # Switched off, it stops; another plugin's filter keeps it stopped.
        await block.follow(Settings(sound=Sound(enabled=False)))
        assert session.calls[-1] == ("systemctl", "--user", "stop", UNIT)
        assert not in_journal(tmp_path)
        await block.follow(Settings(sound=Sound()))
        assert in_journal(tmp_path)
        owner[0] = "Sound Plugin"
        await block.follow(Settings(sound=Sound()))
        assert not session.running
        assert not in_journal(tmp_path)
        block.stop()
        await asyncio.sleep(0)

    asyncio.run(scenario())
    assert set(session.users) == {(tmp_path.stat().st_uid, tmp_path.stat().st_gid)}
    # Stopping before the first start finds no service, which is no failure.
    assert "not stopped" not in caplog.text


def test_a_running_game_gets_its_own_sound(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None])
    louder = GameSound(1920490, "The Outer Worlds", Sound(volume_db=6, voices=False))
    silent = GameSound(7, "Other", Sound(enabled=False))
    waiting = GameSound(42, "Waiting", Sound(volume_db=0), active=False)
    settings = Settings(sound=Sound(), game_sound=(louder, silent, waiting))
    caplog.set_level("INFO")

    async def scenario() -> None:
        await block.follow(settings)
        await block.follow(settings)
        started = session.started()
        # Its own volume and voices go into the running filter.
        await block.set_game(settings, 1920490)
        assert session.calls[-1][:4] == ("pw-cli", "set-param", "90", "Props")
        assert '"dc_g:Add" 1.99526231' in session.calls[-1][4]
        assert '"dc_d:Add" 0' in session.calls[-1][4]
        # A game whose own sound is off stops the filter; without a game the general one is back.
        await block.set_game(settings, 7)
        assert session.calls[-1] == ("systemctl", "--user", "stop", UNIT)
        await block.set_game(settings, None)
        assert session.started() == started + 1
        # A profile that waits changes nothing, and neither does the same game told twice.
        calls = len(session.calls)
        await block.set_game(settings, 42)
        await block.set_game(settings, 42)
        assert [call for call in session.calls[calls:] if call[0] != "pw-dump"] == []
        # Its switch going on while the game runs is told like a game starting.
        chosen = GameSound(42, "Waiting", Sound(volume_db=0))
        await block.follow(Settings(sound=Sound(), game_sound=(chosen,)))
        block.stop()

    asyncio.run(scenario())
    assert "Sound: the profile of game 1920490" in caplog.text
    assert "Sound: the profile of game 7" in caplog.text
    assert caplog.text.count("Sound: general again") == 1
    assert "Sound: the profile of game 42" in caplog.text


def test_another_program_s_filter_stops_origami_s_until_it_goes(tmp_path: Path) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None])
    settings = Settings(sound=Sound())

    async def scenario() -> None:
        await block.follow(settings)
        assert (await block.state()).owner is None
        # The equaliser of a plugin Decky does not list as the sound's owner is switched on.
        session.foreign = "effect_output.pdc_eq"
        await block.follow(settings)
        assert session.calls[-1] == ("systemctl", "--user", "stop", UNIT)
        assert not in_journal(tmp_path)
        state = await block.state()
        assert (state.owner, state.running) == ("Panel de Control", False)
        await block.follow(settings)
        assert not session.active
        # Switched off again, ORIGAMI's filter is back.
        session.foreign = None
        await block.follow(settings)
        assert session.active
        assert (await block.state()).owner is None
        block.stop()

    asyncio.run(scenario())


def test_a_filter_that_does_not_come_up_is_tried_again_after_longer_waits(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    session.comes_up = False
    clock_now = [0.0]
    block = make_block(tmp_path, session, [None], now=lambda: clock_now[0])
    settings = Settings(sound=Sound())

    async def scenario() -> None:
        async def look_at(seconds: float) -> int:
            clock_now[0] = seconds
            await block.follow(settings)
            return session.started()

        assert await look_at(0) == 1
        # Still coming up: left alone.
        assert await look_at(2) == 1
        assert await look_at(6) == 1
        assert not (await block.state()).failed
        # It did not come up: the next try waits 4 s, the one after it 15 s.
        assert await look_at(9) == 1
        assert (await block.state()).failed
        assert await look_at(12) == 1
        assert await look_at(13) == 2
        assert await look_at(22) == 2
        assert await look_at(30) == 2
        assert await look_at(37) == 3
        # Switched off and on, it is tried at once.
        await block.follow(Settings(sound=Sound(enabled=False)))
        assert await look_at(38) == 4
        block.stop()

    asyncio.run(scenario())
    assert caplog.text.count("did not stay up") == 2
    assert "Sound filter started" not in caplog.text


def test_the_state_tells_a_running_filter_and_offers_the_clock_fix_only_where_it_applies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None])
    crackles = [False]

    def crackles_here(_root: Path) -> bool:
        return crackles[0]

    monkeypatch.setattr(clock, "crackles_after_sleep", crackles_here)

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound(), clock_fix=True))
        state = await block.state()
        assert (state.speakers, state.headphones, state.running, state.failed) == (
            True,
            False,
            True,
            False,
        )
        # Switched on earlier, the fix is not shown where the crackle no longer happens.
        assert not state.clock_fix
        crackles[0] = True
        assert (await block.state()).clock_fix
        session.route = "analog-output-headphones"
        assert (await block.state()).headphones
        block.stop()

    asyncio.run(scenario())


def test_a_filter_that_ran_and_went_starts_again_at_once(tmp_path: Path) -> None:
    session = FakeSession()
    clock_now = [0.0]
    block = make_block(tmp_path, session, [None], now=lambda: clock_now[0])
    settings = Settings(sound=Sound())

    async def scenario() -> None:
        await block.follow(settings)
        clock_now[0] = 2.0
        await block.follow(settings)
        # PipeWire restarts an hour later and takes the filter with it.
        clock_now[0] = 3600.0
        session.running = session.active = False
        await block.follow(settings)
        assert session.started() == 2
        block.stop()

    asyncio.run(scenario())


def test_switching_off_stops_a_filter_that_has_not_shown_its_node_yet(tmp_path: Path) -> None:
    session = FakeSession()
    session.comes_up = False
    block = make_block(tmp_path, session, [None])

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound()))
        await block.follow(Settings(sound=Sound(enabled=False)))

    asyncio.run(scenario())
    assert session.calls[-1] == ("systemctl", "--user", "stop", UNIT)
    assert not session.active


def test_a_command_that_fails_is_logged_once_and_the_watching_goes_on(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    session.failing = "systemd-run"
    block = make_block(tmp_path, session, [None])
    settings = Settings(sound=Sound())

    async def scenario() -> None:
        await block.follow(settings)
        await block.follow(settings)
        session.failing = None
        await block.follow(settings)
        block.stop()

    asyncio.run(scenario())
    assert caplog.text.count("Sound filter not set") == 1
    assert session.active


def test_switched_off_the_sound_asks_pipewire_only_once(tmp_path: Path) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None])

    async def scenario() -> None:
        for _ in range(3):
            await block.follow(Settings(sound=None))

    asyncio.run(scenario())
    assert session.dumps == 1
    assert session.calls == []


def test_removing_origami_stops_the_filter_and_removes_its_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped: list[tuple[str, ...]] = []

    def run_blocking(*args: str, **_: object) -> str:
        stopped.append(args)
        return ""

    monkeypatch.setattr(sound_block, "run_blocking", run_blocking)
    block = make_block(tmp_path, FakeSession(), [None])
    config = tmp_path / RUNTIME / CONFIG

    async def started() -> None:
        await block.follow(Settings(sound=Sound()))
        block.stop()

    asyncio.run(started())
    assert config.exists()
    assert in_journal(tmp_path)

    block.give_back()

    assert stopped == [("systemctl", "--user", "stop", UNIT)]
    assert not config.exists()
    assert not in_journal(tmp_path)


def test_changing_the_profile_or_voicing_restarts_the_filter(tmp_path: Path) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None])
    config = tmp_path / RUNTIME / CONFIG

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound(profile=Profile.MOVIE)))
        assert session.started() == 1
        assert "para_equalizer_x16_lr" in config.read_text(encoding="utf-8")
        await block.follow(Settings(sound=Sound(profile=Profile.MUSIC)))
        assert session.started() == 2
        assert "para_equalizer_x16_lr" not in config.read_text(encoding="utf-8")
        await block.follow(Settings(sound=Sound(profile=Profile.MUSIC, voicing=Voicing.WARM)))
        assert session.started() == 3
        assert "warm.irs" in config.read_text(encoding="utf-8")
        # A live control still goes in without a restart.
        await block.follow(
            Settings(sound=Sound(profile=Profile.MUSIC, voicing=Voicing.WARM, volume_db=6))
        )
        assert session.started() == 3
        assert session.calls[-1][:3] == ("pw-cli", "set-param", "90")
        block.stop()

    asyncio.run(scenario())


def test_the_microphone_enhancement_loads_and_restores_the_raw_source(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None])
    caplog.set_level("INFO")

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound(enabled=False), mic_enhancement=True))
        assert session.mic_loaded
        assert session.started() == 0
        assert session.default_source == "origami_mic"
        assert "source_name=origami_mic" in session.load_args
        assert f"source_master={session.raw_source}" in session.load_args
        assert f"sink_master={HDA_SINK}" in session.load_args
        assert "aec_method=webrtc" in session.load_args
        assert (
            "aec_args=noise_suppression=1 digital_gain_control=1 high_pass_filter=1"
            in session.load_args
        )
        assert ("pactl", "move-sink-input", "5", HDA_SINK) in session.calls
        await block.follow(Settings(sound=Sound(enabled=False), mic_enhancement=True))
        assert sum(call[:2] == ("pactl", "load-module") for call in session.calls) == 1
        await block.follow(Settings(sound=Sound(enabled=False), mic_enhancement=False))
        assert not session.mic_loaded
        assert session.default_source == session.raw_source
        assert session.started() == 0
        block.stop()

    asyncio.run(scenario())
    assert "Microphone enhancement on" in caplog.text
    assert "Microphone enhancement off" in caplog.text


def test_removing_origami_unloads_the_microphone_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped: list[tuple[str, ...]] = []

    def run_blocking(*args: str, **_: object) -> str:
        stopped.append(args)
        if args[:3] == ("pactl", "list", "short") and args[3] == "modules":
            return "77\tmodule-echo-cancel\tsource_name=origami_mic source_master=raw\n"
        if args[:3] == ("pactl", "list", "short") and args[3] == "sources":
            return "0\talsa_input.pci-0000_64_00.6.analog-stereo\tPipeWire\tSUSPENDED\n"
        if args[:2] == ("pactl", "get-default-source"):
            return "origami_mic\n"
        return ""

    monkeypatch.setattr(sound_block, "run_blocking", run_blocking)
    session = FakeSession()
    block = make_block(tmp_path, session, [None])

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound(enabled=False), mic_enhancement=True))
        block.stop()
        await asyncio.sleep(0)

    asyncio.run(scenario())
    # The module was loaded before the uninstall; the detached stop does not wait.
    session.mic_loaded = True
    block.give_back()

    assert ("pactl", "unload-module", "77") in stopped
    assert (
        "pactl",
        "set-default-source",
        "alsa_input.pci-0000_64_00.6.analog-stereo",
    ) in stopped


def test_nothing_runs_on_a_console_without_its_protection(tmp_path: Path) -> None:
    session = FakeSession()
    block = make_block(tmp_path, session, [None], board="GA403UV")

    async def scenario() -> None:
        await block.follow(Settings(sound=Sound()))
        block.stop()

    asyncio.run(scenario())
    assert session.calls == []
