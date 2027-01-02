// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { callable } from "@decky/api";

// Mirrors the dataclasses in py_modules/origami (origami.wire converts keys to camelCase).

export interface Device {
  board: string | null;
  product: string | null;
  model: string | null;
}

export interface Versions {
  os: {
    id: string | null;
    name: string | null;
    versionId: string | null;
    imageVersion: string | null;
    buildId: string | null;
  };
  kernel: string | null;
  inputplumber: string | null;
  decky: string | null;
}

/** A button of the console ORIGAMI may drive (origami.buttons.Button). */
export type ConsoleButton = "quick_access" | "armoury_crate" | "armoury_crate_hold";

/** A speed the firmware runs the fans at by itself, whatever the curve asks (origami.fans.Floor). */
export interface FanFloor {
  /** °C from which the fans run at the floor at least. */
  at: number;
  /** °C the chip cools to before the firmware lets the fans go. */
  back: number;
  /** About the floor, in the curve's percent. */
  percent: number;
}

/** A console's fans as measured on it (origami.fans.HoldFans). */
export interface HoldFans {
  /** Percent the fans are never asked less than: asked for nothing, they stop. */
  slowest: number;
  /** How fast fan 1 turns at a speed asked: percent and rpm, from nothing to full speed. */
  rpm: [number, number][];
  floor: FanFloor | null;
}

export interface Info {
  version: string;
  device: Device;
  versions: Versions;
  /** The buttons ORIGAMI may drive here; the system keeps the others (both of the ROG Ally's). */
  buttons: ConsoleButton[];
  steamButtons: SteamButtons;
  /** ORIGAMI processes this console's speakers: it has their protection. */
  sound: boolean;
  /** What the hold knows of this console's fans; null where they hold no temperature. */
  fanHold: HoldFans | null;
  /** The system has an overlay menu of its own that ORIGAMI can keep in sight. */
  overlayMenu: boolean;
  /** ORIGAMI has its layer to sharpen the games with, and the user a home for its files. */
  sharpness: boolean;
  /** Steam keeps its games in the user's home, where ORIGAMI can clean up after them. */
  cleanup: boolean;
  /** The console has the graphics FSR 4's light model is for, and Steam its games here. */
  fsr4: boolean;
  /** Steam's performance overlay is MangoHud's here, whose level 2 ORIGAMI can make its own. */
  monitoring: boolean;
  /** How fast the cores may run; null where the driver does not tell the top the boost gives. */
  cpu: CpuRange | null;
}

/** How fast the cores may run, for the caps of the boost (origami.cpu.CpuRange). */
export interface CpuRange {
  /** The top without the boost, in MHz; null where the firmware does not tell. */
  nominalMhz: number | null;
  /** The top the boost gives the fastest cores. */
  topMhz: number;
}

export interface BatteryTelemetry {
  percent: number | null;
  charging: boolean;
  /** Until the charge is down to `untilPct`; null on the charger or while nothing tells. */
  minutesLeft: number | null;
  /** The charge the minutes count down to: a tenth, or zero once the charge is under it. */
  untilPct: number | null;
  /** What the console draws from the battery, as the minutes were counted. */
  drainW: number | null;
  /** Full charge now against the design's: the battery's wear. */
  capacityPct: number | null;
}

export interface Telemetry {
  power: {
    /** What asus-armoury shows for the supply in use: what was written last, not what the firmware applies. */
    tdpLimitW: number | null;
    /** The highest sustained limit the firmware takes on the supply in use: 35 W on the Ally X. */
    tdpTopW: number | null;
    /** The highest on the battery, where known: 25 W on the ROG Ally, so no more to allow there. */
    batteryTdpTopW: number | null;
    packagePowerW: number | null;
    cpuBoost: boolean | null;
    onBattery: boolean;
    battery: BatteryTelemetry | null;
  };
  fans: {
    speedsRpm: number[];
    cpuTempC: number | null;
    gpuTempC: number | null;
    /** The curve in the firmware while ORIGAMI holds a temperature with it: °C and percent. */
    holdCurve: [number, number][] | null;
  };
  gamepad: { vibrationPct: [number, number] | null };
}

export type LanguageSetting = "auto" | "de" | "en" | "es" | "fr" | "ru" | "zh";

export type LightMode = "static" | "breathing" | "rainbow" | "spiral";
export type LightSpeed = "slow" | "medium" | "fast";

/** Lighting of the stick rings (origami.lighting.Lighting); colours are 0xRRGGBB. */
export interface Lighting {
  /** Off keeps the rings dark; the other fields wait for the next time it is on. */
  enabled: boolean;
  mode: LightMode;
  left: number;
  right: number;
  speed: LightSpeed;
  /** Percent, 5–100: smooth for ORIGAMI's colours, three levels for rainbow and spiral. */
  brightness: number;
}

/** A game's own lighting, made as a copy of the general one (origami.lighting.GameLighting). */
export interface GameLighting {
  /** Steam's app id; non-Steam shortcuts have one as well. */
  appId: number;
  /** The game's name as Steam showed it, for the list while the game is not running. */
  name: string;
  lighting: Lighting;
  /** The rings show this while the game runs; off, they show the general one and this waits. */
  active: boolean;
}

/** ORIGAMI's curve for both fans (origami.fans.FanCurve); speeds in percent at 30–90 °C. */
export interface FanCurve {
  /** Off gives the fans back to the firmware; the rest waits for the next time it is on. */
  enabled: boolean;
  points: number[];
  /** Hold the chip at `target` °C instead of following the points. */
  hold: boolean;
  target: number;
}

/** A game's own fan curve, made as a copy of the general one (origami.fans.GameFans). */
export interface GameFans {
  /** Steam's app id; non-Steam shortcuts have one as well. */
  appId: number;
  /** The game's name as Steam showed it, for the list while the game is not running. */
  name: string;
  fans: FanCurve;
  /** The game runs with this curve; off, it runs with the general one and this waits. */
  active: boolean;
}

/** Handle vibration (origami.vibration.Vibration); strengths in percent. */
export interface Vibration {
  /** Off keeps the handles still; the strengths wait for the next time it is on. */
  enabled: boolean;
  left: number;
  right: number;
}

/** Which impulse triggers follow a game's rumble (origami.triggers.Triggers). */
export type Triggers = "right" | "both";

/** How strongly the triggers rumble (origami.triggers.TriggerLevel). */
export type TriggerLevel = "soft" | "medium" | "strong";

/** Rumble of the impulse triggers (origami.triggers.TriggerRumble). */
export interface TriggerRumble {
  /** Off keeps the motors still; the triggers and the level wait until it is on again. */
  enabled: boolean;
  triggers: Triggers;
  level: TriggerLevel;
  /** One short tap on each shot instead of steady rumble. */
  taps: boolean;
}

/**
 * A game's own vibration, the handles' and the triggers', made as a copy of the general ones
 * (origami.vibration.GameVibration).
 */
export interface GameVibration {
  /** Steam's app id; non-Steam shortcuts have one as well. */
  appId: number;
  /** The game's name as Steam showed it, for the list while the game is not running. */
  name: string;
  /** Null where the general strength was never set either: the controller keeps its own. */
  vibration: Vibration | null;
  /** Null until the user chooses, as the general one; the triggers stay still until then. */
  triggerRumble: TriggerRumble | null;
  /** The controller rumbles like this while the game runs; off, as the general settings have it, and this waits. */
  active: boolean;
}

/** Whether the triggers here have motors ORIGAMI can rumble (origami.triggers.TriggerState). */
export type TriggerState = "unavailable" | "available";

/** A rear button as Steam knows it (origami.steam_buttons.SteamButton). */
export type SteamButton = "l4" | "l5" | "r4" | "r5";

/** The rear buttons Steam gets from the system by itself (origami.steam_buttons.SteamButtons). */
export interface SteamButtons {
  /** The console's own rear buttons, left and right; empty where the system does not tell. */
  rear: SteamButton[];
  /** What Steam gets from the upper left button held down. */
  held: SteamButton | null;
}

/** What ORIGAMI does on a press of a button it may drive (origami.buttons.ButtonAction). */
export type ButtonAction =
  | "none"
  | "origami"
  | "quick_access"
  | "performance"
  | "overlay"
  | "lighting"
  | "screenshot"
  | "keyboard"
  | SteamButton
  | "magnifier"
  | "close_game";

/** What the user chose on the Power screen (origami.power.Power). */
export interface Power {
  /** The sustained limit in watts, 7–35. */
  tdp: number;
  /** Short boosts above the TDP, as from the factory; off, all three limits are the TDP. */
  headroom: boolean;
  /** Null until the user chooses; ORIGAMI leaves the boost flag alone until then. */
  cpuBoost: boolean | null;
  /** The frequency the cores are capped at while the boost is on, in MHz; null leaves them their top. */
  cpuMaxMhz: number | null;
}

/** The Power screen's settings for the battery, kept apart from the charger's (origami.power.BatteryPower). */
export interface BatteryPower {
  power: Power;
  /** Off, the battery runs with the charger's settings and these wait. */
  active: boolean;
}

/** A game's own power settings, made as a copy of the general ones (origami.power.GamePower). */
export interface GamePower {
  /** Steam's app id; non-Steam shortcuts have one as well. */
  appId: number;
  /** The game's name as Steam showed it, for the list while the game is not running. */
  name: string;
  power: Power;
  /** The game runs with this profile; off, it runs with the general settings and this waits. */
  active: boolean;
  /** The game's settings for the battery; null until its switch first goes on. */
  onBattery: BatteryPower | null;
}

/** The SoC's three power limits in watts (origami.tdp.Limits). */
export interface Limits {
  spl: number;
  sppt: number;
  fppt: number;
}

/** What ORIGAMI holds now (origami.power.HeldPower). */
export interface HeldPower {
  /** ORIGAMI's limits for the supply in use; null while it does not write the TDP. */
  limits: Limits | null;
  /** On the battery the TDP is held at 25 W instead of the one chosen. */
  batteryCapped: boolean;
  /** Something else keeps writing the TDP, so ORIGAMI stopped until the settings change. */
  contested: boolean;
}

export type SoundVolume = 0 | 4 | 6;
export type SoundWidth = "off" | "moderate" | "strong";
export type SoundProfile = "game" | "dynamic" | "movie" | "music" | "voice";
export type SoundVoicing = "balanced" | "detailed" | "warm";

/** ORIGAMI's filter in front of the speakers (origami.sound.Sound). */
export interface Sound {
  enabled: boolean;
  volumeDb: SoundVolume;
  width: SoundWidth;
  voices: boolean;
  profile: SoundProfile;
  voicing: SoundVoicing;
  leveler: boolean;
}

/** A game's own sound, made as a copy of the general one (origami.sound.GameSound). */
export interface GameSound {
  /** Steam's app id; non-Steam shortcuts have one as well. */
  appId: number;
  /** The game's name as Steam showed it, for the list while the game is not running. */
  name: string;
  sound: Sound;
  /** The game runs with this sound; off, it runs with the general one and this waits. */
  active: boolean;
}

/** What the Sound screen shows besides the settings (origami.blocks.sound.SoundState). */
export interface SoundState {
  /** There is a speaker sink: PipeWire runs and the console has its speakers. */
  speakers: boolean;
  /** Headphones play on the speakers' sink, so the filter waits for the speakers. */
  headphones: boolean;
  running: boolean;
  /** Another program whose filter processes the speakers now, found in PipeWire; null when none. */
  owner: string | null;
  /** The filter did not stay up after its last start, and ORIGAMI waits to try again. */
  failed: boolean;
  /** The crackle after sleep happens here, so the screen offers its fix. */
  clockFix: boolean;
}

/** Sharpening of the games' picture (origami.sharpness.Sharpness). */
export interface Sharpness {
  enabled: boolean;
  /** Percent of the sharpening's range, 0-100. */
  strength: number;
}

/** A game's own sharpness, made as a copy of the general one (origami.sharpness.GameSharpness). */
export interface GameSharpness {
  /** Steam's app id; non-Steam shortcuts have one as well. */
  appId: number;
  /** The game's name as Steam showed it, for the list while the game is not running. */
  name: string;
  sharpness: Sharpness;
  /** The game starts with this sharpness; off, it starts with the general one and this waits. */
  active: boolean;
}

/** How the sharpness stands in the game that runs now (origami.sharpness.GameState). */
export type SharpnessGameState =
  | "no_game"
  | "working"
  | "off"
  | "turning_on"
  | "turning_off"
  | "new_strength"
  | "missing"
  | "managed";

/** What the Service screen shows of the sharpness besides the settings (origami.blocks.sharpness.SharpnessState). */
export interface SharpnessState {
  game: SharpnessGameState;
  /** The plugin whose launch wrapper keeps the sharpness in the running game; null where the launch options do it themselves. */
  owner: string | null;
  /** Where that plugin has a sharpening of its own: a key of the texts. */
  sharpening: string | null;
  /** An enabled frame generation plugin in whose games ORIGAMI's sharpness works. */
  companion: string | null;
}

/** What the gyroscope's axes need here (origami.gyro.GyroState). */
export type GyroState = "unavailable" | "fixed_in_system" | "foreign" | "wrong" | "fixed" | "outdated";

export interface Settings {
  language: LanguageSetting;
  /** ORIGAMI has its own quick access tab besides its place inside Decky. */
  qamTab: boolean;
  /** Steam tab that ORIGAMI's tab stands before; -1 on top, null at the end. */
  qamTabBefore: number | null;
  /** Once a day, as ORIGAMI opens, it asks GitHub for a newer release; off, only on a press. */
  updateCheck: boolean;
  /** ORIGAMI opens the quick access menu when Steam misses a press of its button; null until the user sets it. */
  qamAssist: boolean | null;
  /** ORIGAMI turns the gyroscope's yaw the right way for Steam; null until the user sets it. */
  gyroFix: boolean | null;
  /** ORIGAMI steps the clock after sleep where the hardware clock keeps local time; null until set. */
  clockFix: boolean | null;
  /** ORIGAMI keeps the system's overlay menu in sight after its first time; null until set. */
  overlayFix: boolean | null;
  /** Null until the user sets it; the controller keeps its own lighting until then. */
  lighting: Lighting | null;
  /** Games with a lighting of their own, one profile each. */
  gameLighting: GameLighting[];
  /** Screen saturation in percent (100 = sRGB); null until the user sets it. */
  saturation: number | null;
  /** Null until the user sets it; the controller keeps its own strength until then. */
  vibration: Vibration | null;
  /** Null until the user chooses; the triggers stay still until then. */
  triggerRumble: TriggerRumble | null;
  /** Games with a vibration of their own, one profile each. */
  gameVibration: GameVibration[];
  /** What a short press of the upper left button does; nothing reaches Steam from it. Null until set: nothing. */
  armouryCrate: ButtonAction | null;
  /** What holding the upper left button does, besides the button Steam may get from it. Null until set: nothing. */
  armouryCrateHold: ButtonAction | null;
  /**
   * ORIGAMI owns the TDP and writes it again whenever it drops; off, Steam sets it. Null after
   * "restore everything" until the user decides: off all the same, but a problem.
   */
  manageTdp: boolean | null;
  power: Power;
  /** The same settings for the battery, kept apart while their switch is on; null until it first goes on. */
  powerOnBattery: BatteryPower | null;
  /** The TDP may go over 25 W on the battery too. */
  batteryHighTdp: boolean;
  /** Games with power settings of their own, one profile each. */
  gamePower: GamePower[];
  /** Null until the user switches it on; the fans run the firmware's own curve until then. */
  fans: FanCurve | null;
  /** Games with a fan curve of their own, one profile each. */
  gameFans: GameFans[];
  /** Null until the user switches it on; the speakers play as the system has them until then. */
  sound: Sound | null;
  gameSound: GameSound[];
  /** ORIGAMI filters the microphone: WebRTC noise suppression, automatic gain and a high-pass. */
  micEnhancement: boolean;
  /** Null until the user switches it on; the games show as they draw until then. */
  sharpness: Sharpness | null;
  gameSharpness: GameSharpness[];
  /** The games with FSR 4 show AMD's mark, which names the upscaler that works. */
  fsr4Mark: boolean;
  /** Null until the user switches it on; level 2 of Steam's overlay stays as it is until then. */
  monitoring: Monitoring | null;
}

/** One thing the monitoring in the games shows (origami.monitoring.Block). */
export type MonitoringBlock =
  | "fps"
  | "gpu"
  | "cpu"
  | "ram"
  | "vram"
  | "battery"
  | "fsr"
  | "clock"
  | "refresh"
  | "hdr";

/** A value a block may add to its main one. */
export type MonitoringExtra =
  | "average"
  | "low"
  | "graph"
  | "temperature"
  | "power"
  | "clock"
  | "time"
  | "seconds"
  | "label";

/** A block in its place among the others; one that is not shown keeps its place. */
export interface BlockChoice {
  block: MonitoringBlock;
  shown: boolean;
  extras: readonly MonitoringExtra[];
}

/** The monitoring in the games: level 2 of Steam's overlay (origami.monitoring.Monitoring). */
export interface Monitoring {
  enabled: boolean;
  blocks: BlockChoice[];
  /** The user's own blocks, kept while a ready set is shown; null until they make some. */
  own: BlockChoice[] | null;
  /** The text's height those blocks had. */
  ownSize: Monitoring["size"] | null;
  /** The height of the text, in pixels. */
  size: 20 | 24 | 28;
  /** How dark the background is, in percent. */
  background: 0 | 15 | 30 | 50;
  place: "top" | "bottom";
}

/** What the Overlay screen shows besides the settings (origami.blocks.monitoring.MonitoringState). */
export interface MonitoringState {
  /** A level 2 the user has of their own, as ORIGAMI's blocks; null while ORIGAMI's is there. */
  found: Monitoring | null;
  /** The file did not take what was last chosen. */
  failed: boolean;
}

/** An installed game that can run FSR 4 (origami.fsr4.Game). */
export interface Fsr4Game {
  appId: number;
  name: string;
  /** The game's folder holds an anti-cheat. */
  anticheat: boolean;
}

/** A Proton build that can pick FSR 4's model (origami.blocks.fsr4.ProtonBuild). */
export interface ProtonBuild {
  /** The name Steam knows the build by. */
  name: string;
  title: string;
  /** Steam started after the build appeared, so it has it in its list. */
  seen: boolean;
  /** ORIGAMI unpacked it, so ORIGAMI may remove it. */
  own: boolean;
  /** Steam has given it to a game, as of the last look; also when nothing tells. */
  used: boolean;
  /** Bytes it takes on the disk, weighed for an older build of ORIGAMI's own; else 0. */
  size: number;
}

/** What FSR 4 does in a running game (origami.fsr4.Run). */
export type Fsr4Run = "absent" | "ready" | "works";

export type FetchFailure = "server" | "damaged" | "space" | "build";

/** How fetching a file stands (origami.blocks.fsr4.Fetch). */
export interface Fetch {
  step: "idle" | "loading" | "unpacking" | "failed";
  /** Bytes that have come, and bytes to come in all. */
  came: number;
  size: number;
  failure: FetchFailure | null;
}

/** A release of GE-Proton, as GitHub tells of it (origami.fsr4_fetch.Release). */
export interface ProtonRelease {
  /** The release's tag, such as "GE-Proton11-16". */
  name: string;
  url: string;
  /** Bytes of the archive. */
  size: number;
  sha256: string;
}

/** What the FSR 4 screen shows (origami.blocks.fsr4.Fsr4State). */
export interface Fsr4State {
  /** The installed games that can run FSR 4; null until they are looked for. */
  games: Fsr4Game[] | null;
  /** The Proton builds that can pick the model, the newest first. */
  builds: ProtonBuild[];
  /** AMD's library is on the disk. */
  library: boolean;
  /** Where it lies, for the games' launch options. */
  libraryPath: string;
  /** Bytes it takes on the disk. */
  librarySize: number;
  /** The games ORIGAMI switched FSR 4 on in, each with the Proton build the user had chosen for it. */
  enabled: { appId: number; tool: string | null }[];
  running: { appId: number; run: Fsr4Run }[];
  libraryFetch: Fetch;
  buildFetch: Fetch;
}

/** The disk the user's home is on (origami.blocks.cleanup.Storage), in bytes. */
export interface Storage {
  free: number;
  total: number;
}

export type CleanupKind = "shaders" | "prefix" | "folder";

/** Something the Cleanup screen lists and can remove (origami.cleanup.Item). */
export interface CleanupItem {
  /** What the backend knows the item by; its path stays there. */
  key: string;
  kind: CleanupKind;
  /**
   * An installed game, a game of Steam's store that is removed, or a removed non-Steam shortcut;
   * "unknown" is a shader cache's game while what is installed cannot be told.
   */
  owner: "installed" | "removed" | "shortcut" | "unknown";
  /** Null for a game folder: nothing tells whose it was. */
  appId: number | null;
  /** The installed game's name or the folder's; null where only Steam can name the game. */
  name: string | null;
  /** Bytes on the disk. */
  size: number;
  /** A prefix: the bytes of the player's own part. */
  userSize: number | null;
  /** A prefix: folders the game made in it. */
  hints: string[];
  /** Steam works with the game's files now. */
  busy: boolean;
}

/** What kept the scan from telling everything (origami.cleanup.Trouble). */
export interface CleanupTrouble {
  /** A library that is not where Steam lists it, one the system keeps closed, a game's manifest. */
  kind: "missing" | "unreadable" | "manifest";
  /** The library's folder, or the manifest. */
  path: string;
}

/** What the Cleanup screen shows (origami.blocks.cleanup.CleanupScan). */
export interface CleanupScan {
  /** The biggest first. */
  items: CleanupItem[];
  storage: Storage;
  /** Every Steam library was read; else the leftovers of removed games are not told. */
  complete: boolean;
  /** A game runs: nothing is listed, and nothing can be removed. */
  game: boolean;
  /** What could not be read, for the screen to name. */
  troubles: CleanupTrouble[];
}

export interface Cleaned {
  /** Bytes the removed items took. */
  freed: number;
  /** The keys of the items that stay. */
  failed: string[];
}

/** The memory set apart for the graphics (origami.vram.VideoMemory). */
export interface VideoMemory {
  /** The size this start of the console has. */
  nowMb: number;
  /** With what the graphics borrow from the shared memory: it may be more than nowMb. */
  usedMb: number;
  /** What the system and the games have besides. */
  systemMb: number;
  /** ORIGAMI wrote Auto, and the size is the one the firmware picked for it. */
  auto: boolean;
  /** The largest size the console's firmware offers. */
  topGb: number;
  /** The size written since the start, 0 for Auto; null while the next start changes nothing. */
  writtenGb: number | null;
}

/** Enabled plugins that drive hardware ORIGAMI also drives. */
export interface Conflicts {
  lighting: string | null;
  saturation: string | null;
  vibration: string | null;
  triggers: string | null;
  power: string | null;
  /** The plugin that holds the CPU boost: one that sets the whole power, or the boost alone (Ally Fix). */
  boost: string | null;
  fans: string | null;
  /** A plugin with a filter of its own in front of the speakers. */
  sound: string | null;
  /** A plugin that writes the sharpening layer's configuration itself. */
  sharpness: string | null;
  /** A plugin that writes the levels of Steam's overlay itself. */
  monitoring: string | null;
}

export interface Change {
  module: string;
  key: string;
  original: unknown;
}

export const backend = {
  getInfo: callable<[], Info>("get_info"),
  getTelemetry: callable<[], Telemetry>("get_telemetry"),
  getSettings: callable<[], Settings>("get_settings"),
  updateSettings: callable<[changes: Partial<Settings>], Settings>("update_settings"),
  getChanges: callable<[], Change[]>("get_changes"),
  getConflicts: callable<[], Conflicts>("get_conflicts"),
  restoreAll: callable<[], Settings>("restore_all"),
  previewLighting: callable<[lighting: Lighting]>("preview_lighting"),
  testVibration: callable<[appId: number | null]>("test_vibration"),
  paste: callable<[], boolean>("paste"),
  getTriggerState: callable<[], TriggerState>("get_trigger_state"),
  testTriggerRumble: callable<[appId: number | null]>("test_trigger_rumble"),
  getGyro: callable<[], GyroState>("get_gyro"),
  getSaturation: callable<[], number | null>("get_saturation"),
  restoreSaturation: callable("restore_saturation"),
  getPower: callable<[], HeldPower>("get_power"),
  /** Null where ORIGAMI cannot set the size. */
  getVideoMemory: callable<[], VideoMemory | null>("get_video_memory"),
  setVideoMemory: callable<[sizeGb: number], VideoMemory | null>("set_video_memory"),
  getSound: callable<[], SoundState>("get_sound"),
  gameStarted: callable("game_started"),
  setGame: callable<[appId: number | null]>("set_game"),
  gameStarting: callable<[appId: number, launchOptions: string | null]>("game_starting"),
  getSharpness: callable<[], SharpnessState>("get_sharpness"),
  getStorage: callable<[], Storage>("get_storage"),
  scanCleanup: callable<[], CleanupScan>("scan_cleanup"),
  cleanUp: callable<[keys: string[]], Cleaned>("clean_up"),
  getFsr4: callable<[], Fsr4State>("get_fsr4"),
  scanFsr4: callable<[], Fsr4State>("scan_fsr4"),
  fetchFsr4Library: callable("fetch_fsr4_library"),
  fetchFsr4Build: callable<[release: ProtonRelease]>("fetch_fsr4_build"),
  removeFsr4Build: callable<[name: string]>("remove_fsr4_build"),
  fsr4Enabled: callable<[appId: number, tool: string | null]>("fsr4_enabled"),
  fsr4Disabled: callable<[appId: number]>("fsr4_disabled"),
  getMonitoring: callable<[], MonitoringState>("get_monitoring"),
  setSteamTdpLimit: callable<[on: boolean]>("set_steam_tdp_limit"),
};
