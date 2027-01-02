# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import stat
from pathlib import Path

import pytest

from origami.buttons import ButtonAction
from origami.fans import FanCurve, GameFans
from origami.lighting import GameLighting, Lighting, LightMode
from origami.power import BatteryPower, GamePower, Power
from origami.settings import (
    FIRST_TAB,
    SOUNDTRACKS_TAB,
    Language,
    Settings,
    SettingsStore,
    describe_changes,
)
from origami.sound import GameSound, Sound
from origami.triggers import TriggerLevel, TriggerRumble, Triggers
from origami.vibration import GameVibration, Vibration


def test_defaults_when_there_is_no_file(tmp_path: Path) -> None:
    assert SettingsStore(tmp_path / "settings.json").load() == Settings()


def test_saved_settings_load_back(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")

    store.save(Settings(language=Language.RU))

    assert SettingsStore(tmp_path / "settings.json").load() == Settings(language=Language.RU)
    assert [path.name for path in tmp_path.iterdir()] == ["settings.json"]


def test_saved_settings_are_readable_without_root(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"

    SettingsStore(path).save(Settings())

    assert stat.S_IMODE(path.stat().st_mode) == 0o644


def test_keys_from_a_newer_version_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"version": 9, "language": "en", "future": True}), encoding="utf-8")

    assert SettingsStore(path).load() == Settings(language=Language.EN)


@pytest.mark.parametrize("content", ["{", "[]"])
def test_unreadable_file_is_set_aside_and_defaults_apply(
    tmp_path: Path, content: str, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "settings.json"
    path.write_text(content, encoding="utf-8")

    assert SettingsStore(path).load() == Settings()
    assert "Unreadable settings" in caplog.text
    assert not path.exists()
    assert (tmp_path / "settings.json.bad").read_text(encoding="utf-8") == content


@pytest.mark.parametrize("language", ["it", 1])
def test_a_bad_value_costs_only_its_own_setting(
    tmp_path: Path, language: object, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"language": language, "manage_tdp": False, "vibration": None}),
        encoding="utf-8",
    )

    assert SettingsStore(path).load() == Settings(manage_tdp=False, vibration=None)
    assert "Ignoring the setting language" in caplog.text


@pytest.mark.parametrize("language", ["auto", "de", "en", "es", "fr", "ru", "zh"])
def test_every_language_of_the_interface_is_kept(tmp_path: Path, language: str) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    store.save(Settings().updated({"language": language}))

    assert SettingsStore(tmp_path / "settings.json").load().language.value == language


def test_update_changes_only_the_given_field() -> None:
    assert Settings().updated({"language": "ru"}) == Settings(language=Language.RU)
    assert Settings(language=Language.RU).updated({}) == Settings(language=Language.RU)


def test_own_tab_is_on_above_soundtracks_by_default() -> None:
    assert Settings().qam_tab is True
    assert Settings().qam_tab_before == SOUNDTRACKS_TAB


@pytest.mark.parametrize("before", [FIRST_TAB, 0, 999, 5260355, None])
def test_own_tab_position(before: int | None) -> None:
    assert Settings().updated({"qam_tab_before": before}).qam_tab_before == before


@pytest.mark.parametrize(
    "changes",
    [
        {"language": "it"},
        {"theme": "light"},
        {"qam_tab": 1},
        {"qam_tab_before": -2},
        {"qam_tab_before": True},
        {"qam_tab_before": "7"},
        {"qam_assist": "yes"},
        {"saturation": 201},
        {"saturation": True},
        {"armoury_crate": "dance"},
        {"armoury_crate_hold": "l6"},
    ],
)
def test_update_rejects_invalid_changes(changes: dict[str, object]) -> None:
    with pytest.raises(
        ValueError, match=r"theme|Language|qam_tab|position|qam_assist|Saturation|ButtonAction"
    ):
        Settings().updated(changes)


def test_own_tab_settings_are_saved(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    settings = Settings(qam_tab=False, qam_tab_before=None)

    store.save(settings)

    assert store.load() == settings


def test_qam_assist_is_off_until_switched_on(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().qam_assist is None

    store.save(Settings().updated({"qam_assist": True}))

    assert store.load() == Settings(qam_assist=True)


def test_fixes_stay_unset_until_the_user_sets_them_and_off_is_kept(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    unset = Settings()
    fixes = (unset.qam_assist, unset.gyro_fix, unset.armoury_crate, unset.armoury_crate_hold)
    assert fixes == (None, None, None, None)
    store.save(unset)
    assert store.load() == unset

    store.save(unset.updated({"qam_assist": False, "gyro_fix": False, "armoury_crate": "none"}))

    loaded = store.load()
    assert (loaded.qam_assist, loaded.gyro_fix, loaded.armoury_crate) == (
        False,
        False,
        ButtonAction.NONE,
    )
    assert loaded.armoury_crate_hold is None


def test_restored_settings_leave_the_system_and_keep_the_interface_and_tdp() -> None:
    game = GamePower(1091500, "Cyberpunk 2077", Power(tdp=25, cpu_boost=True))
    chosen = Settings().updated(
        {
            "language": "en",
            "qam_tab_before": FIRST_TAB,
            "update_check": True,
            "qam_assist": True,
            "gyro_fix": False,
            "armoury_crate": "origami",
            "lighting": {"mode": "static"},
            "saturation": 150,
            "trigger_rumble": {"enabled": True},
            "power": {"tdp": 20, "cpu_boost": False},
            "battery_high_tdp": True,
            "game_power": [game.to_json()],
            "fans": {"enabled": True},
        }
    )

    assert chosen.restored() == Settings(
        language=Language.EN,
        qam_tab_before=FIRST_TAB,
        update_check=True,
        vibration=None,
        manage_tdp=None,
        power=Power(tdp=20),
        battery_high_tdp=True,
        game_power=(GamePower(1091500, "Cyberpunk 2077", Power(tdp=25)),),
    )


def test_lighting_is_unset_until_chosen_and_then_saved(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().lighting is None

    store.save(Settings().updated({"lighting": {"mode": "breathing", "left": 0xFF0000}}))

    assert store.load() == Settings(lighting=Lighting(mode=LightMode.BREATHING, left=0xFF0000))


def test_bad_lighting_is_rejected() -> None:
    with pytest.raises(ValueError, match="mode"):
        Settings().updated({"lighting": {"mode": "disco"}})


def test_vibration_starts_at_the_middle_and_is_saved(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().vibration == Vibration(enabled=True, left=50, right=50)
    # Saved before the default: the controller keeps its own strength.
    assert Settings().updated({"vibration": None}).vibration is None

    store.save(Settings().updated({"vibration": {"left": 25, "right": 75}}))

    assert store.load() == Settings(vibration=Vibration(left=25, right=75))


def test_bad_vibration_is_rejected() -> None:
    with pytest.raises(ValueError, match="left"):
        Settings().updated({"vibration": {"left": 101, "right": 50}})


def test_trigger_rumble_is_unset_until_chosen_and_then_saved(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().trigger_rumble is None

    store.save(
        Settings().updated(
            {"trigger_rumble": {"enabled": True, "triggers": "both", "level": "strong"}}
        )
    )

    assert store.load() == Settings(
        trigger_rumble=TriggerRumble(True, Triggers.BOTH, TriggerLevel.STRONG)
    )


def test_bad_trigger_rumble_is_rejected() -> None:
    with pytest.raises(ValueError, match="TriggerLevel"):
        Settings().updated({"trigger_rumble": {"triggers": "right", "level": "loud"}})


def test_armoury_crate_actions_are_saved(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    changes = {"armoury_crate": "origami", "armoury_crate_hold": "quick_access"}

    store.save(Settings().updated(changes))

    loaded = store.load()
    assert (loaded.armoury_crate, loaded.armoury_crate_hold) == (
        ButtonAction.ORIGAMI,
        ButtonAction.QUICK_ACCESS,
    )


def test_origami_owns_the_tdp_at_the_factorys_limits_until_changed(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().manage_tdp is True
    assert Settings().power == Power(17, headroom=True, cpu_boost=None)
    assert Settings().battery_high_tdp is False

    changes = {
        "power": {"tdp": 25, "headroom": False, "cpu_boost": False},
        "manage_tdp": False,
        "battery_high_tdp": True,
    }
    store.save(Settings().updated(changes))

    assert store.load() == Settings(
        manage_tdp=False, power=Power(25, headroom=False, cpu_boost=False), battery_high_tdp=True
    )


def test_the_daily_update_check_is_off_until_switched_on_and_then_saved(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().update_check is False

    store.save(Settings().updated({"update_check": True}))

    assert store.load() == Settings(update_check=True)


def test_the_daily_update_check_takes_only_true_or_false() -> None:
    with pytest.raises(ValueError, match="update_check"):
        Settings().updated({"update_check": "yes"})


def test_the_mark_of_fsr_4_is_off_until_switched_on_and_stays_through_a_restore(
    tmp_path: Path,
) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().fsr4_mark is False

    store.save(Settings().updated({"fsr4_mark": True}))

    assert store.load() == Settings(fsr4_mark=True)
    # The games that still have FSR 4 carry the mark in their launch options.
    assert store.load().restored().fsr4_mark is True
    with pytest.raises(ValueError, match="fsr4_mark"):
        Settings().updated({"fsr4_mark": 1})


def test_the_tdp_left_to_steam_by_restoring_stays_undecided_until_the_user_sets_it(
    tmp_path: Path,
) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    store.save(Settings().restored())

    assert store.load().manage_tdp is None
    assert store.load().updated({"manage_tdp": False}).manage_tdp is False


def test_games_keep_their_own_power_through_a_save(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    game = {
        "app_id": 1920490,
        "name": "  The Outer Worlds  ",
        "power": {"tdp": 15, "cpu_boost": True},
    }
    waiting = {"app_id": 7, "name": "Other", "power": {"tdp": 25}, "active": False}

    store.save(Settings(power=Power(20)).updated({"game_power": [game, waiting]}))
    loaded = store.load()

    assert loaded.game_power == (
        GamePower(1920490, "The Outer Worlds", Power(15, headroom=True, cpu_boost=True)),
        GamePower(7, "Other", Power(25), active=False),
    )
    assert loaded.power_for(1920490) == Power(15, headroom=True, cpu_boost=True)
    # A game whose profile waits, a game without one and no game at all run the general settings.
    assert loaded.power_for(7) == loaded.power_for(42) == loaded.power_for(None) == Power(20)


def test_bad_game_power_is_rejected() -> None:
    game = {"app_id": 1, "name": "Game", "power": {"tdp": 15}}
    with pytest.raises(ValueError, match="list"):
        Settings().updated({"game_power": game})
    with pytest.raises(ValueError, match="only one"):
        Settings().updated({"game_power": [game, game]})
    with pytest.raises(ValueError, match="app id"):
        Settings().updated({"game_power": [{**game, "app_id": True}]})
    with pytest.raises(ValueError, match="name"):
        Settings().updated({"game_power": [{**game, "name": " "}]})
    with pytest.raises(ValueError, match="tdp"):
        Settings().updated({"game_power": [{**game, "power": {"tdp": 50}}]})


def test_a_game_keeps_its_own_sound_and_restoring_leaves_it_waiting(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    game = {
        "app_id": 1920490,
        "name": "  The Outer Worlds  ",
        "sound": {"volume_db": 6, "voices": False},
    }
    waiting = {"app_id": 7, "name": "Other", "sound": {"enabled": False}, "active": False}

    store.save(Settings().updated({"sound": {"volume_db": 0}, "game_sound": [game, waiting]}))
    loaded = store.load()

    assert loaded.game_sound == (
        GameSound(1920490, "The Outer Worlds", Sound(volume_db=6, voices=False)),
        GameSound(7, "Other", Sound(enabled=False), active=False),
    )
    assert loaded.sound_for(1920490) == Sound(volume_db=6, voices=False)
    # A game whose profile waits, a game without one and no game at all get the general sound.
    assert (
        loaded.sound_for(7) == loaded.sound_for(42) == loaded.sound_for(None) == Sound(volume_db=0)
    )
    # After "restore everything" no game switches the filter on by itself.
    restored = loaded.restored()
    assert [profile.active for profile in restored.game_sound] == [False, False]
    assert restored.sound_for(1920490) is None


def test_bad_game_sound_is_rejected() -> None:
    game = {"app_id": 1, "name": "Game", "sound": {"volume_db": 4}}
    with pytest.raises(ValueError, match="list"):
        Settings().updated({"game_sound": game})
    with pytest.raises(ValueError, match="only one sound"):
        Settings().updated({"game_sound": [game, game]})
    with pytest.raises(ValueError, match="name"):
        Settings().updated({"game_sound": [{**game, "name": ""}]})
    with pytest.raises(ValueError, match="volume_db"):
        Settings().updated({"game_sound": [{**game, "sound": {"volume_db": 5}}]})
    with pytest.raises(ValueError, match="sound must be an object"):
        Settings().updated({"game_sound": [{"app_id": 1, "name": "Game"}]})


def test_a_game_sound_is_told_by_itself() -> None:
    kept = GameSound(1091500, "Cyberpunk 2077", Sound(volume_db=6))
    gone = GameSound(1245620, "Elden Ring", Sound())
    before = Settings(game_sound=(kept, gone))

    after = Settings(game_sound=(kept, GameSound(7, "Other", Sound(enabled=False), active=False)))

    assert describe_changes(before, after) == (
        'game sound 7 {"app_id":7,"name":"Other","sound":{"enabled":false,"volume_db":4,'
        '"width":"moderate","voices":true,"profile":"movie","voicing":"balanced","leveler":true},'
        '"active":false}; game sound 1245620 removed'
    )


def test_a_game_keeps_its_own_fan_curve_and_restoring_leaves_it_waiting(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    quiet = [0, 0, 15, 25, 40, 60, 90]
    game = {"app_id": 1920490, "name": "  The Outer Worlds  ", "fans": {"points": quiet}}
    waiting = {"app_id": 7, "name": "Other", "fans": {"hold": True, "target": 70}, "active": False}

    store.save(Settings().updated({"fans": {"hold": True}, "game_fans": [game, waiting]}))
    loaded = store.load()

    assert loaded.game_fans == (
        GameFans(1920490, "The Outer Worlds", FanCurve(points=tuple(quiet))),
        GameFans(7, "Other", FanCurve(hold=True, target=70), active=False),
    )
    assert loaded.fans_for(1920490) == FanCurve(points=tuple(quiet))
    # A game whose profile waits, a game without one and no game at all get the general curve.
    assert loaded.fans_for(7) == loaded.fans_for(42) == loaded.fans_for(None) == FanCurve(hold=True)
    # After "restore everything" no game takes the fans from the firmware by itself.
    restored = loaded.restored()
    assert [profile.active for profile in restored.game_fans] == [False, False]
    assert restored.fans_for(1920490) is None


def test_bad_game_fans_are_rejected() -> None:
    game = {"app_id": 1, "name": "Game", "fans": {"hold": True}}
    with pytest.raises(ValueError, match="list"):
        Settings().updated({"game_fans": game})
    with pytest.raises(ValueError, match="only one fans"):
        Settings().updated({"game_fans": [game, game]})
    with pytest.raises(ValueError, match="name"):
        Settings().updated({"game_fans": [{**game, "name": ""}]})
    with pytest.raises(ValueError, match="must not fall"):
        Settings().updated({"game_fans": [{**game, "fans": {"points": [9, 8, 7, 6, 60, 60, 60]}}]})
    with pytest.raises(ValueError, match="fans must be an object"):
        Settings().updated({"game_fans": [{"app_id": 1, "name": "Game"}]})


def test_a_game_keeps_its_own_lighting_and_restoring_leaves_it_waiting(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    red = {"mode": "static", "left": 0xFF0000, "right": 0xFF0000}
    game = {"app_id": 1920490, "name": "  The Outer Worlds  ", "lighting": red}
    waiting = {"app_id": 7, "name": "Other", "lighting": {"enabled": False}, "active": False}

    store.save(
        Settings().updated({"lighting": {"mode": "rainbow"}, "game_lighting": [game, waiting]})
    )
    loaded = store.load()

    own = Lighting(mode=LightMode.STATIC, left=0xFF0000, right=0xFF0000)
    assert loaded.game_lighting == (
        GameLighting(1920490, "The Outer Worlds", own),
        GameLighting(7, "Other", Lighting(enabled=False), active=False),
    )
    assert loaded.lighting_for(1920490) == own
    # A game whose profile waits, a game without one and no game at all get the general lighting.
    general = Lighting(mode=LightMode.RAINBOW)
    assert loaded.lighting_for(7) == loaded.lighting_for(42) == loaded.lighting_for(None) == general
    # After "restore everything" no game takes the rings from the controller by itself.
    restored = loaded.restored()
    assert [profile.active for profile in restored.game_lighting] == [False, False]
    assert restored.lighting_for(1920490) is None


def test_bad_game_lighting_is_rejected() -> None:
    game = {"app_id": 1, "name": "Game", "lighting": {"mode": "static"}}
    with pytest.raises(ValueError, match="list"):
        Settings().updated({"game_lighting": game})
    with pytest.raises(ValueError, match="only one lighting"):
        Settings().updated({"game_lighting": [game, game]})
    with pytest.raises(ValueError, match="mode"):
        Settings().updated({"game_lighting": [{**game, "lighting": {"mode": "disco"}}]})
    with pytest.raises(ValueError, match="lighting must be an object"):
        Settings().updated({"game_lighting": [{"app_id": 1, "name": "Game"}]})


def test_a_game_keeps_its_own_vibration_and_restoring_leaves_it_waiting(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    game = {
        "app_id": 1920490,
        "name": "  The Outer Worlds  ",
        "vibration": {"left": 80, "right": 80},
        "trigger_rumble": {"enabled": True, "triggers": "both", "taps": True},
    }
    # Made while nothing general was set: the controller's own strength, the triggers not chosen.
    unset = {"app_id": 7, "name": "Other", "vibration": None, "trigger_rumble": None}
    waiting = {"app_id": 8, "name": "Third", "vibration": {"enabled": False}, "active": False}

    store.save(
        Settings().updated(
            {"vibration": {"left": 30, "right": 30}, "game_vibration": [game, unset, waiting]}
        )
    )
    loaded = store.load()

    own = GameVibration(
        1920490,
        "The Outer Worlds",
        Vibration(left=80, right=80),
        TriggerRumble(enabled=True, triggers=Triggers.BOTH, taps=True),
    )
    assert loaded.game_vibration == (
        own,
        GameVibration(7, "Other", None, None),
        GameVibration(8, "Third", Vibration(enabled=False), None, active=False),
    )
    assert loaded.own_vibration(1920490) == own
    assert loaded.vibration_for(1920490) == own.vibration
    assert loaded.trigger_rumble_for(1920490) == own.trigger_rumble
    # A profile that leaves the handles to the controller does so while its game runs.
    assert loaded.vibration_for(7) is None
    # A game whose profile waits, a game without one and no game at all rumble as the general says.
    general = Vibration(left=30, right=30)
    assert loaded.vibration_for(8) == loaded.vibration_for(42) == loaded.vibration_for(None)
    assert loaded.vibration_for(None) == general
    assert loaded.trigger_rumble_for(8) is None
    # After "restore everything" no game takes the handles from the controller by itself.
    restored = loaded.restored()
    assert [profile.active for profile in restored.game_vibration] == [False, False, False]
    assert restored.vibration_for(1920490) is None


def test_bad_game_vibration_is_rejected() -> None:
    game = {"app_id": 1, "name": "Game", "vibration": {"left": 50, "right": 50}}
    with pytest.raises(ValueError, match="list"):
        Settings().updated({"game_vibration": game})
    with pytest.raises(ValueError, match="only one vibration"):
        Settings().updated({"game_vibration": [game, game]})
    with pytest.raises(ValueError, match="strength"):
        Settings().updated({"game_vibration": [{**game, "vibration": {"left": 101}}]})
    with pytest.raises(ValueError, match="trigger rumble must be an object"):
        Settings().updated({"game_vibration": [{**game, "trigger_rumble": "taps"}]})


def test_a_games_vibration_is_told_by_itself() -> None:
    game = GameVibration(1245620, "Elden Ring", Vibration(left=80, right=80), None)

    assert describe_changes(Settings(), Settings(game_vibration=(game,))) == (
        'game vibration 1245620 {"app_id":1245620,"name":"Elden Ring",'
        '"vibration":{"enabled":true,"left":80,"right":80},"trigger_rumble":null,"active":true}'
    )


def test_a_games_fans_and_lighting_are_told_by_themselves() -> None:
    curve = GameFans(1091500, "Cyberpunk 2077", FanCurve(hold=True, target=70))
    rings = GameLighting(1245620, "Elden Ring", Lighting())
    before = Settings(game_fans=(curve,), game_lighting=(rings,))

    after = Settings(game_fans=(GameFans(1091500, "Cyberpunk 2077", FanCurve(), active=False),))

    assert describe_changes(before, after) == (
        'game lighting 1245620 removed; game fans 1091500 {"app_id":1091500,'
        '"name":"Cyberpunk 2077","fans":{"enabled":true,"points":[0,10,25,40,55,75,100],'
        '"hold":false,"target":60},"active":false}'
    )


def test_the_fan_curve_stays_off_until_switched_on_and_keeps_its_points(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json")
    assert Settings().fans is None

    store.save(
        Settings().updated({"fans": {"enabled": False, "points": [20, 30, 45, 60, 75, 90, 100]}})
    )

    assert store.load().fans == FanCurve(enabled=False, points=(20, 30, 45, 60, 75, 90, 100))


def test_bad_power_settings_are_rejected() -> None:
    with pytest.raises(ValueError, match="tdp"):
        Settings().updated({"power": {"tdp": 40}})
    with pytest.raises(ValueError, match="manage_tdp"):
        Settings().updated({"manage_tdp": 1})


def test_a_change_is_told_with_its_new_value_only() -> None:
    before = Settings(saturation=100, power=Power(17))

    after = before.updated({"saturation": 150, "power": {"tdp": 20}})

    assert describe_changes(before, after) == (
        'saturation 150; power {"tdp":20,"headroom":true,"cpu_boost":null,"cpu_max_mhz":null}'
    )


def test_a_game_profile_is_told_by_itself() -> None:
    kept = GamePower(1091500, "Cyberpunk 2077", Power(tdp=25))
    gone = GamePower(1245620, "Elden Ring", Power(tdp=20))
    before = Settings(game_power=(kept, gone))

    after = Settings(game_power=(kept, GamePower(1920490, "The Outer Worlds", Power(tdp=15))))

    assert describe_changes(before, after) == (
        'game 1920490 {"app_id":1920490,"name":"The Outer Worlds",'
        '"power":{"tdp":15,"headroom":true,"cpu_boost":null,"cpu_max_mhz":null},'
        '"active":true,"on_battery":null}; game 1245620 removed'
    )


def test_the_battery_keeps_power_settings_of_its_own_until_they_are_taken_away() -> None:
    settings = Settings(power=Power(25))
    assert settings.power_on_battery is None
    assert settings.battery_power_for(None) is None

    own = {"power": {"tdp": 15, "headroom": False}}
    apart = settings.updated({"power_on_battery": own})
    assert apart.power == Power(25)
    assert apart.battery_power_for(None) == Power(15, headroom=False)
    assert apart.to_json()["power_on_battery"] == {
        "power": Power(15, headroom=False).to_json(),
        "active": True,
    }

    # Switched off, they wait, and the battery runs with the charger's.
    waiting = apart.updated({"power_on_battery": {**own, "active": False}})
    assert waiting.power_on_battery == BatteryPower(Power(15, headroom=False), active=False)
    assert waiting.battery_power_for(None) is None
    with pytest.raises(ValueError, match="tdp"):
        settings.updated({"power_on_battery": {"power": {"tdp": 50}}})
    with pytest.raises(ValueError, match="active"):
        settings.updated({"power_on_battery": {**own, "active": 1}})


def test_a_games_profile_has_its_own_settings_for_the_battery_or_none() -> None:
    apart = {
        "app_id": 1920490,
        "name": "The Outer Worlds",
        "power": {"tdp": 30},
        "on_battery": {"power": {"tdp": 10}},
    }
    same = {"app_id": 7, "name": "Other", "power": {"tdp": 20}}
    waiting = {**apart, "app_id": 8, "active": False}
    settings = Settings(power=Power(25), power_on_battery=BatteryPower(Power(15))).updated(
        {"game_power": [apart, same, waiting]}
    )

    assert settings.battery_power_for(1920490) == Power(10)
    # A profile that keeps nothing apart runs its game the same on both supplies.
    assert settings.power_for(7) == Power(20)
    assert settings.battery_power_for(7) is None
    # A waiting profile, a game without one and no game run the general settings.
    assert settings.battery_power_for(8) == settings.battery_power_for(42) == Power(15)
    assert settings.game_power[0].to_json()["on_battery"] == BatteryPower(Power(10)).to_json()
    with pytest.raises(ValueError, match="tdp"):
        Settings().updated({"game_power": [{**apart, "on_battery": {"power": {"tdp": 50}}}]})


def test_restoring_leaves_the_cpu_to_the_system_on_the_battery_too() -> None:
    boosted = BatteryPower(Power(15, cpu_boost=True, cpu_max_mhz=3500))
    game = GamePower(7, "Game", Power(20, cpu_boost=False), on_battery=boosted)

    restored = Settings(power_on_battery=boosted, game_power=(game,)).restored()

    assert restored.power_on_battery == BatteryPower(Power(15))
    assert restored.game_power == (
        GamePower(7, "Game", Power(20), on_battery=BatteryPower(Power(15))),
    )
