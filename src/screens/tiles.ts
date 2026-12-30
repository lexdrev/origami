// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type {
  FanCurve,
  Monitoring,
  Sharpness,
  Sound,
  SoundState,
  Storage,
  Telemetry,
  TriggerRumble,
  Vibration,
} from "../backend";
import { formatSize } from "../cleanup";
import { curveName, heldTarget } from "../fans";
import type { Messages } from "../i18n";
import { formatNumber, withUnit } from "../i18n/format";
import { setOf, shownBlocks } from "../monitoring";
import { soundStatus } from "../sound";
import { triggerMode } from "../triggers";
import { currentVibration, formatVibration } from "../vibration";

export interface TileText {
  value: string;
  subtitle: string;
}

export interface TileTexts {
  power: TileText;
  fans: TileText;
  display: TileText;
  gamepad: TileText;
  sound: TileText;
  service: TileText;
  overlay: TileText;
}

/** What ORIGAMI sets itself and reads apart from the telemetry. */
export interface OwnValues {
  /** The saturation gamescope shows. */
  saturation: number | null;
  /**
   * The saved strength, null until set: the controller's own is not on ORIGAMI's scale, so the tile
   * shows a dash. Undefined while another plugin drives it, and the tile shows the driver's.
   */
  vibration: Vibration | null | undefined;
  /** The sustained limit ORIGAMI holds; while it holds none, the tile shows what asus-armoury shows. */
  tdp: number | null;
  /**
   * Whether the stick lighting is on; undefined while another plugin drives it or it was never set,
   * as "not set" does not fit the tile on its line.
   */
  lighting: boolean | undefined;
  /** The trigger rumble as chosen, null until then; undefined where ORIGAMI rumbles no triggers. */
  triggers: TriggerRumble | null | undefined;
  /** ORIGAMI's fan curve, null until switched on; undefined while another plugin drives the fans. */
  fanCurve: FanCurve | null | undefined;
  /**
   * ORIGAMI's speaker sound, null until switched on; undefined while another plugin processes it,
   * "program" while a program outside Decky does, "unknown" until the settings and the other
   * plugins are read.
   */
  sound: Sound | null | undefined | "unknown" | "program";
  /** Whether the speakers play and the filter runs; null until read. */
  soundState: SoundState | null;
  /**
   * The sharpness the next game starts with, null until switched on; undefined while another
   * plugin sets it, "launch" while the running game's launch options do, "unknown" until the
   * settings and the other plugins are read, "none" where ORIGAMI has no layer to sharpen with.
   */
  sharpness: Sharpness | null | undefined | "unknown" | "launch" | "none";
  /** The disk of the user's home, where ORIGAMI can clean up after Steam; null elsewhere and until read. */
  storage: Storage | null;
  /**
   * The monitoring in the games, null until switched on; undefined while another plugin sets it,
   * "unknown" until the settings and the other plugins are read.
   */
  monitoring: Monitoring | null | undefined | "unknown";
}

const SEPARATOR = " · ";

const line = (...parts: (string | false)[]) => parts.filter((part) => part !== false).join(SEPARATOR);

/**
 * Current values of the tiles; unknown readings show as a dash. Under the tile's name, what the value
 * is and the next thing worth a glance; the tiles keep room for two lines, so all stand as tall.
 */
export function tileTexts(telemetry: Telemetry | null, own: OwnValues, t: Messages): TileTexts {
  const number = (value: number, digits = 0) => formatNumber(value, t.locale, digits);
  const power = telemetry?.power;
  const fans = telemetry?.fans;
  const vibration = own.vibration === undefined ? currentVibration(null, telemetry) : own.vibration;
  const tdp = own.tdp ?? power?.tdpLimitW ?? null;

  const temperatures = [fans?.cpuTempC, fans?.gpuTempC].filter((value) => value != null);
  const hottest = temperatures.length > 0 ? Math.max(...temperatures) : null;
  const fastestFan = fans && fans.speedsRpm.length > 0 ? Math.max(...fans.speedsRpm) : null;
  const fanTarget = heldTarget(own.fanCurve ?? null);

  return {
    power: {
      value: tdp !== null ? withUnit(number(tdp), t.units.watts) : t.unknown,
      subtitle: line(
        power?.packagePowerW != null && t.main.powerNow(withUnit(number(power.packagePowerW, 1), t.units.watts)),
        power?.cpuBoost != null && t.main.boost(power.cpuBoost),
      ),
    },
    fans: {
      value: fastestFan !== null ? number(fastestFan) : t.unknown,
      subtitle: line(
        t.units.rpm,
        hottest !== null && withUnit(number(hottest), t.units.celsius),
        own.fanCurve !== undefined &&
          (fanTarget !== null
            ? t.main.target(withUnit(String(fanTarget), t.units.celsius))
            : t.main.curve(curveName(own.fanCurve, t))),
      ),
    },
    display: {
      value: own.saturation !== null ? `${own.saturation}%` : t.unknown,
      subtitle: line(t.main.displaySub, own.lighting !== undefined && t.main.lighting(own.lighting)),
    },
    gamepad: {
      value: vibration !== null ? formatVibration(vibration, t.gamepad.off) : t.unknown,
      subtitle: line(t.main.gamepadSub, own.triggers !== undefined && t.main.triggers[triggerMode(own.triggers)]),
    },
    sound: soundText(own.sound, own.soundState, t),
    service: serviceText(own.sharpness, own.storage, t),
    overlay: overlayText(own.monitoring, t),
  };
}

function overlayText(monitoring: OwnValues["monitoring"], t: Messages): TileText {
  if (monitoring === "unknown") return { value: t.unknown, subtitle: "" };
  if (monitoring === undefined) return { value: t.unknown, subtitle: t.main.monitoringOther };
  // Steam's own name, the same in every language.
  if (!monitoring?.enabled) return { value: "Steam", subtitle: t.main.monitoringSteam };
  return {
    value: t.monitoring.sets[setOf(monitoring.blocks)],
    subtitle: t.main.monitoringBlocks(shownBlocks(monitoring.blocks).length),
  };
}

/**
 * The Service tile shows the sharpness, the one setting of its screen that has a value, and after
 * it the free space its cleanup is about; without the sharpness, the free space alone.
 */
function serviceText(sharpness: OwnValues["sharpness"], storage: Storage | null, t: Messages): TileText {
  if (sharpness === "unknown") return { value: t.unknown, subtitle: "" };
  const free = storage === null ? null : formatSize(storage.free, t);
  if (sharpness === "none") return { value: free ?? t.unknown, subtitle: t.main.storageSub };
  // Whose the sharpness is where it is not ORIGAMI's fills the two lines by itself.
  if (sharpness === undefined) return { value: t.unknown, subtitle: t.main.sharpnessOther };
  if (sharpness === "launch") return { value: t.unknown, subtitle: t.main.sharpnessLaunch };
  return {
    value: sharpness?.enabled ? `${sharpness.strength}%` : t.main.sharpnessOff,
    subtitle: line(t.main.sharpnessSub, free !== null && t.main.storageFree(free)),
  };
}

function soundText(sound: OwnValues["sound"], state: SoundState | null, t: Messages): TileText {
  if (sound === "unknown") return { value: t.unknown, subtitle: "" };
  if (sound === undefined) return { value: t.unknown, subtitle: t.main.soundOther };
  if (sound === "program") return { value: t.unknown, subtitle: t.main.soundOtherProgram };
  if (!sound?.enabled) return { value: t.main.soundOff, subtitle: t.main.soundOffSub };
  // A filter still coming up shows as one at work: it takes a second or two.
  const status = soundStatus(state);
  if (status === "headphones") return { value: t.main.soundPaused, subtitle: t.main.soundHeadphones };
  if (status === "noSpeakers") return { value: t.unknown, subtitle: t.main.soundNoSpeakers };
  if (status === "failed") return { value: t.unknown, subtitle: t.main.soundFailed };
  return {
    value: t.sound.volumes[sound.volumeDb],
    subtitle: line(t.main.soundWidths[sound.width], t.main.soundVoicesNow(sound.voices)),
  };
}
