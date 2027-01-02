// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

// Browser stand-in for @decky/api with readings taken from the console (HARDWARE.md).

import type {
  BlockChoice,
  Cleaned,
  CleanupItem,
  CleanupScan,
  Change,
  Conflicts,
  Fetch,
  Fsr4Game,
  Fsr4State,
  ProtonRelease,
  HeldPower,
  HoldFans,
  Info,
  Monitoring,
  MonitoringState,
  Settings,
  SharpnessGameState,
  SharpnessState,
  SoundState,
  Telemetry,
  VideoMemory,
} from "../../src/backend";

// The fans as the backend knows them (origami.fans): the Xbox Ally X's and the first ROG Ally's.
const XBOX_ALLY_X: HoldFans = {
  slowest: 8,
  rpm: [
    [0, 0],
    [8, 3700],
    [15, 4000],
    [30, 4735],
    [45, 5460],
    [60, 6100],
    [70, 6600],
    [100, 8000],
  ],
  floor: null,
};
const ROG_ALLY: HoldFans = {
  slowest: 15,
  rpm: [
    [0, 0],
    [10, 3300],
    [15, 3500],
    [25, 4100],
    [30, 4400],
    [45, 5200],
    [60, 6000],
    [75, 6800],
    [90, 7400],
    [100, 7700],
  ],
  floor: { at: 60, back: 56, percent: 50 },
};

const info: Info = {
  version: "1.0.0",
  device: { board: "RC73XA", product: "ROG Xbox Ally X RC73XA_RC73XA", model: "ROG Xbox Ally X" },
  versions: {
    os: {
      id: "bazzite",
      name: "Bazzite",
      versionId: "45",
      imageVersion: "45.20261104",
      buildId: "Stable (F45.20261104)",
    },
    kernel: "7.2.15-ogc1.1.fc45.x86_64",
    inputplumber: "0.83.1",
    decky: "v3.3.1",
  },
  buttons: ["armoury_crate", "armoury_crate_hold", "quick_access"],
  steamButtons: { rear: ["l4", "r4"], held: "l5" },
  sound: true,
  fanHold: XBOX_ALLY_X,
  overlayMenu: true,
  sharpness: true,
  cleanup: true,
  fsr4: true,
  monitoring: true,
  // The Z2 Extreme of the Ally X: 2.0 GHz without the boost, up to 5.1 GHz with it.
  cpu: { nominalMhz: 2000, topMhz: 5091 },
};
const query = new URLSearchParams(location.search);
// "?nohold" is a console whose fans hold no temperature: the Fans screen has the curve alone.
if (query.has("nohold")) info.fanHold = null;
// "?ally" is the first ROG Ally: its firmware runs the fans at a floor of its own from 60 °C.
const ally = query.has("ally");
const atFloor = query.get("ally") === "floor";
if (ally) {
  info.device = { board: "RC71L", product: "ROG Ally RC71L_RC71L", model: "ROG Ally" };
  info.fanHold = ROG_ALLY;
  // Its Z1 Extreme runs at 3.3 GHz without the boost.
  info.cpu = { nominalMhz: 3301, topMhz: 5135 };
}
// "?nocpu" is a CPU that does not tell its range: the Power screen has the switch of the boost alone.
if (query.has("nocpu")) info.cpu = null;
// "?nosharpness" is ORIGAMI without its sharpening layer: the Service screen has no sharpness.
if (query.has("nosharpness")) info.sharpness = false;
// "?nocleanup" is a home without Steam's folders: the Service screen has no Cleanup row.
if (query.has("nocleanup")) info.cleanup = false;
// "?nofsr4" is a console FSR 4 is not offered on: the Service screen has no row for it.
if (query.has("nofsr4")) info.fsr4 = false;

// "?steamos" is SteamOS on the same console: other rear buttons in Steam, and no menu of the system's.
if (query.has("steamos")) {
  info.steamButtons = { rear: ["l5", "r5"], held: null };
  info.overlayMenu = false;
}

// "?monitoring" starts with the monitoring on, "?monitoring=full" with that set too large to fit.
const line = (names: string): BlockChoice[] =>
  names.split(" ").map((name) => {
    const [block, extras] = name.split(":");
    return { block, shown: true, extras: extras?.split(",") ?? [] } as BlockChoice;
  });
const MAIN_LINE = "fps:average,low,graph gpu:temperature,power cpu:temperature,power ram vram battery:time fsr clock";
const FULL_LINE =
  "fps:average,low,graph gpu:temperature,power,clock cpu:temperature,power,clock ram vram battery:time,power fsr clock";
const monitoring: Monitoring = {
  enabled: true,
  blocks: line(query.get("monitoring") === "full" ? FULL_LINE : MAIN_LINE),
  own: null,
  ownSize: null,
  size: 24,
  background: 15,
  place: "top",
};

let settings: Settings = {
  language: "auto",
  qamTab: true,
  qamTabBefore: 7,
  updateCheck: false,
  qamAssist: null,
  gyroFix: null,
  clockFix: null,
  overlayFix: null,
  lighting: null,
  gameLighting: [
    {
      appId: 1920490,
      name: "The Outer Worlds: Spacer's Choice Edition",
      lighting: { enabled: true, mode: "static", left: 0xff0000, right: 0xff0000, speed: "medium", brightness: 70 },
      active: true,
    },
    {
      appId: 1091500,
      name: "Cyberpunk 2077",
      lighting: { enabled: true, mode: "breathing", left: 0x00c8ff, right: 0xff1a8c, speed: "slow", brightness: 100 },
      active: true,
    },
    {
      appId: 990080,
      name: "Hogwarts Legacy",
      lighting: { enabled: false, mode: "spiral", left: 0xffd200, right: 0xffd200, speed: "medium", brightness: 70 },
      active: false,
    },
  ],
  saturation: null,
  vibration: null,
  triggerRumble: null,
  gameVibration: [
    {
      appId: 1920490,
      name: "The Outer Worlds: Spacer's Choice Edition",
      vibration: { enabled: true, left: 75, right: 75 },
      triggerRumble: { enabled: true, triggers: "both", level: "medium", taps: true },
      active: true,
    },
    {
      appId: 1091500,
      name: "Cyberpunk 2077",
      vibration: { enabled: true, left: 40, right: 60 },
      triggerRumble: { enabled: true, triggers: "right", level: "strong", taps: false },
      active: true,
    },
    {
      appId: 990080,
      name: "Hogwarts Legacy",
      vibration: { enabled: false, left: 50, right: 50 },
      triggerRumble: null,
      active: false,
    },
  ],
  armouryCrate: null,
  armouryCrateHold: null,
  manageTdp: true,
  power: { tdp: 17, headroom: true, cpuBoost: null, cpuMaxMhz: null },
  // "?apart" starts with the battery's own power settings switched on.
  powerOnBattery: query.has("apart")
    ? { power: { tdp: 13, headroom: false, cpuBoost: false, cpuMaxMhz: null }, active: true }
    : null,
  batteryHighTdp: false,
  gamePower: [
    {
      appId: 1920490,
      name: "The Outer Worlds: Spacer's Choice Edition",
      power: { tdp: 15, headroom: true, cpuBoost: true, cpuMaxMhz: null },
      active: true,
      onBattery: null,
    },
    { appId: 1091500, name: "Cyberpunk 2077", power: { tdp: 25, headroom: true, cpuBoost: null, cpuMaxMhz: null }, active: true, onBattery: null },
    { appId: 990080, name: "Hogwarts Legacy", power: { tdp: 20, headroom: false, cpuBoost: false, cpuMaxMhz: null }, active: false, onBattery: null },
  ],
  // "?hold" starts with the fans holding a temperature.
  fans: { enabled: true, points: [0, 10, 25, 40, 55, 75, 100], hold: query.has("hold"), target: 60 },
  gameFans: [
    {
      appId: 1920490,
      name: "The Outer Worlds: Spacer's Choice Edition",
      fans: { enabled: true, points: [0, 0, 15, 25, 40, 60, 90], hold: false, target: 60 },
      active: true,
    },
    {
      appId: 1091500,
      name: "Cyberpunk 2077",
      fans: { enabled: true, points: [0, 10, 25, 40, 55, 75, 100], hold: true, target: 68 },
      active: true,
    },
    {
      appId: 990080,
      name: "Hogwarts Legacy",
      fans: { enabled: false, points: [0, 10, 25, 40, 55, 75, 100], hold: false, target: 60 },
      active: false,
    },
  ],
  // "?novoices" keeps the voices as they are in the speakers' sound.
  sound: {
    enabled: true,
    volumeDb: 4,
    width: "moderate",
    voices: !query.has("novoices"),
    profile: "movie",
    voicing: "balanced",
    leveler: true,
  },
  micEnhancement: false,
  gameSound: [
    {
      appId: 1920490,
      name: "The Outer Worlds: Spacer's Choice Edition",
      sound: {
        enabled: true,
        volumeDb: 6,
        width: "off",
        voices: true,
        profile: "game",
        voicing: "detailed",
        leveler: true,
      },
      active: true,
    },
    {
      appId: 990080,
      name: "Hogwarts Legacy",
      sound: {
        enabled: false,
        volumeDb: 4,
        width: "moderate",
        voices: true,
        profile: "movie",
        voicing: "warm",
        leveler: false,
      },
      active: false,
    },
  ],
  sharpness: { enabled: true, strength: 40 },
  gameSharpness: [
    {
      appId: 1920490,
      name: "The Outer Worlds: Spacer's Choice Edition",
      sharpness: { enabled: true, strength: 70 },
      active: true,
    },
    { appId: 1091500, name: "Cyberpunk 2077", sharpness: { enabled: false, strength: 40 }, active: true },
  ],
  fsr4Mark: false,
  monitoring: query.has("monitoring") ? monitoring : null,
};
// Steam's value, as gamescope shows it on the console while nothing else sets it.
const STEAM_SATURATION = 100;
const conflicts: Conflicts = {
  lighting: null,
  saturation: null,
  vibration: null,
  triggers: null,
  power: null,
  boost: null,
  fans: null,
  // "?soundplugin" stands for another plugin with a filter in front of the speakers.
  sound: query.has("soundplugin") ? "Sound Plugin" : null,
  // "?sharpplugin" stands for another plugin that sets the sharpening layer itself.
  sharpness: query.has("sharpplugin") ? "Sharpness Plugin" : null,
  // "?overlayplugin" stands for another plugin that writes the levels of Steam's overlay itself.
  monitoring: query.has("overlayplugin") ? "Overlay Plugin" : null,
};
const changes: Change[] = [
  { module: "power", key: "tdp", original: null },
  { module: "fans", key: "curve", original: null },
  { module: "gamepad", key: "vibration", original: [100, 100] },
];

// Settings.restored in the backend: nothing of the system is left to ORIGAMI.
function restoreAll(): Settings {
  const withoutBoost = (power: Settings["power"]) => ({ ...power, cpuBoost: null, cpuMaxMhz: null });
  const apartWithoutBoost = (apart: Settings["powerOnBattery"]) =>
    apart === null ? null : { ...apart, power: withoutBoost(apart.power) };
  settings = {
    ...settings,
    qamAssist: null,
    gyroFix: null,
    clockFix: null,
    overlayFix: null,
    lighting: null,
    gameLighting: settings.gameLighting.map((game) => ({ ...game, active: false })),
    saturation: null,
    vibration: null,
    triggerRumble: null,
    gameVibration: settings.gameVibration.map((game) => ({ ...game, active: false })),
    armouryCrate: null,
    armouryCrateHold: null,
    manageTdp: null,
    power: withoutBoost(settings.power),
    powerOnBattery: apartWithoutBoost(settings.powerOnBattery),
    gamePower: settings.gamePower.map((game) => ({
      ...game,
      power: withoutBoost(game.power),
      onBattery: apartWithoutBoost(game.onBattery),
    })),
    fans: null,
    gameFans: settings.gameFans.map((game) => ({ ...game, active: false })),
    sound: null,
    gameSound: settings.gameSound.map((game) => ({ ...game, active: false })),
    sharpness: null,
    gameSharpness: settings.gameSharpness.map((game) => ({ ...game, active: false })),
    monitoring: settings.monitoring === null ? null : { ...settings.monitoring, enabled: false },
  };
  // The games with FSR 4 are switched off by the frontend, through Steam, before this.
  changes.splice(0, changes.length, ...changes.filter((change) => change.module === "fsr4"));
  return settings;
}

// The curve the backend keeps in the firmware (origami.fans.hold_curve), at the level it starts from.
// Where the firmware has a floor, a target over it is held two degrees under the floor's start.
function holdCurve(asked: number): [number, number][] {
  const floor = info.fanHold?.floor ?? null;
  const target = floor === null || atFloor ? asked : Math.min(asked, floor.at - 2);
  const level = floor !== null && atFloor ? floor.percent : 40;
  const net = [35, 50, 65, 80, 90].map((least, step): [number, number] => [target + 4 + step, Math.max(level, least)]);
  return [[30, level], ...net, [target + 10, 100], [100, 100]];
}

// The curve the fans follow: the running game's own ("?game") while it has an active profile.
function fansNow(): Settings["fans"] {
  const own = query.has("game") ? settings.gameFans.find((game) => game.appId === 1920490 && game.active) : undefined;
  return own?.fans ?? settings.fans;
}

function holding(): boolean {
  const fans = fansNow();
  return fans !== null && fans.enabled && fans.hold;
}

// The ROG Ally in a game: on a curve its firmware has the fans at the floor, 5400 rpm at 64 °C; with
// a temperature held the fans turn slower, under the floor's start. "?ally=floor" is a heavier game:
// the chip at the floor all the same, two degrees cooler there than the target asks.
function allyFans(): Telemetry["fans"] | null {
  if (!ally) return null;
  if (!holding()) return { speedsRpm: [5400, 5200], cpuTempC: 64, gpuTempC: 63, holdCurve: null };
  const target = fansNow()?.target ?? 60;
  if (atFloor) return { speedsRpm: [5400, 5200], cpuTempC: target - 2, gpuTempC: target - 4, holdCurve: holdCurve(target) };
  return { speedsRpm: [4900, 4900], cpuTempC: 58.2, gpuTempC: 56, holdCurve: holdCurve(target) };
}

/** The general power settings in use: the battery's own with "?battery" while they are switched on. */
function powerNow(): Settings["power"] {
  const apart = settings.powerOnBattery;
  return query.has("battery") && apart?.active === true ? apart.power : settings.power;
}

// "?battery" takes the charger away: the battery tells how long it lasts.
function telemetry(): Telemetry {
  const wobble = Math.sin(Date.now() / 4000);
  const onBattery = query.has("battery");
  const power = powerNow();
  return {
    power: {
      tdpLimitW: power.tdp,
      tdpTopW: 35,
      batteryTdpTopW: 35,
      packagePowerW: power.tdp - 0.1 + wobble * 0.3,
      cpuBoost: power.cpuBoost ?? false,
      onBattery,
      battery: onBattery
        ? { percent: 54, charging: false, minutesLeft: 95, untilPct: 10, drainW: 29.4 + wobble * 0.2, capacityPct: 93 }
        : { percent: 68, charging: true, minutesLeft: null, untilPct: null, drainW: null, capacityPct: 93 },
    },
    fans: allyFans() ?? {
      speedsRpm: [5200 + Math.round(wobble * 80), 5300],
      cpuTempC: 63.4,
      gpuTempC: 61,
      holdCurve: holding() ? holdCurve(fansNow()?.target ?? 60) : null,
    },
    gamepad: { vibrationPct: [100, 100] },
  };
}

// The memory as on the console with 10 GB for the graphics. "?vram=6" has 6 GB written and waiting for
// a restart, "?vramauto" is Auto with a game that takes more than it gave, 
// "?vram16" is a console with 16 GB, "?novram" one whose firmware ORIGAMI does not know.
let videoMemory: VideoMemory | null = { nowMb: 10240, usedMb: 826, systemMb: 13565, auto: false, topGb: 16, writtenGb: null };
if (query.has("vramauto")) videoMemory = { ...videoMemory, nowMb: 512, usedMb: 3638, systemMb: 23117, auto: true };
if (query.has("vram16")) videoMemory = { ...videoMemory, nowMb: 4096, usedMb: 1210, systemMb: 11600, topGb: 8 };
if (query.has("vram")) videoMemory.writtenGb = Number(query.get("vram"));
if (query.has("novram")) videoMemory = null;

const routes: Record<string, (...args: never[]) => unknown> = {
  get_info: () => info,
  get_telemetry: telemetry,
  get_settings: () => settings,
  update_settings: (update: Partial<Settings>) => (settings = { ...settings, ...update }),
  get_changes: () => changes,
  get_conflicts: () => conflicts,
  restore_all: restoreAll,
  get_saturation: () => settings.saturation ?? STEAM_SATURATION,
  restore_saturation: () => undefined,
  test_vibration: () => undefined,
  get_trigger_state: () => "available",
  test_trigger_rumble: () => undefined,
  get_gyro: () => (settings.gyroFix ? "fixed" : "wrong"),
  get_power: heldPower,
  get_video_memory: () => videoMemory,
  set_video_memory: (sizeGb: number) => (videoMemory &&= { ...videoMemory, writtenGb: sizeGb }),
  get_sound: soundState,
  game_started: () => undefined,
  set_game: () => undefined,
  game_starting: () => undefined,
  get_sharpness: sharpnessState,
  // "?ownline" is a level 2 the user has made without ORIGAMI, "?linefailed" a file that takes no change.
  get_monitoring: (): MonitoringState => ({
    found: query.has("ownline") ? { ...monitoring, blocks: line("fps:average,low gpu cpu clock:seconds,label") } : null,
    failed: query.has("linefailed"),
  }),
  get_storage: () => STORAGE,
  scan_cleanup: scanCleanup,
  clean_up: cleanUp,
  // As the backend: it looks for the builds with the games, and before its first look knows of neither.
  get_fsr4: () => (fsr4.looked ? fsr4State() : { ...fsr4State(), games: null, builds: [] }),
  scan_fsr4: () => {
    fsr4.looked = true;
    return fsr4State();
  },
  fetch_fsr4_library: () => {
    fsr4.libraryFailed = false;
    fsr4.libraryStarted = Date.now();
  },
  fetch_fsr4_build: (release: ProtonRelease) => {
    fsr4.buildFailed = false;
    fsr4.buildStarted = Date.now();
    fsr4.release = release.name;
  },
  remove_fsr4_build: (name: string) => {
    fsr4.builds = fsr4.builds.filter((item) => item.name !== name);
  },
  fsr4_enabled: fsr4Enabled,
  fsr4_disabled: fsr4Disabled,
  set_steam_tdp_limit: () => undefined,
};

// FSR 4 on the stand. "?fsr4=nobuild" has no GE-Proton that picks the model, "?fsr4=restart" one
// Steam has not seen yet, "?fsr4=nolibrary" no library of AMD's, "?fsr4=nothing" neither of the two,
// "?fsr4=off" all it needs and no game with it, "?fsr4=nogames" no game that fits. With "?game",
// "?fsr4=works" and "?fsr4=other" are the running game with FSR 4 at work and with another upscaler
// picked in it. "?fsr4fail" makes the downloads fail, and GitHub silent about the latest GE-Proton.
// "?fsr4=update" has a newer GE-Proton out on GitHub, for the check at the foot of the screen;
// "?fsr4=spare" has it unpacked and the games on it, and the older build left to remove.
// "?nofsr4" is a console FSR 4 is not offered on.
export const FSR4_LIBRARY = "/home/deck/homebrew/data/Origami/fsr4/amdxcffx64.dll";
export const FSR4_BUILD = "GE-Proton11-16-x86_64";
/** What the stand's GitHub names as the latest release with "?fsr4=update" and "?fsr4=spare". */
export const FSR4_NEWER = "GE-Proton11-17";
/** The game the stand runs with "?game" (mocks/decky-ui.tsx) comes first: FSR 4 is on in it. */
export const FSR4_GAMES: Fsr4Game[] = [
  { appId: 1920490, name: "The Outer Worlds: Spacer's Choice Edition", anticheat: false },
  { appId: 1817070, name: "Marvel's Spider-Man Remastered", anticheat: false },
  { appId: 2420110, name: "Horizon Forbidden West", anticheat: false },
  { appId: 2073850, name: "THE FINALS", anticheat: true },
  { appId: 1091500, name: "Cyberpunk 2077", anticheat: false },
  // A non-Steam game: Steam gives its shortcuts ids from 2^31 up.
  { appId: 3293947715, name: "The Alters", anticheat: false },
];
const FSR4_RUNNING = 1920490;
const fsr4Query = query.get("fsr4");
const fsr4Fails = query.has("fsr4fail");
/** Whether the stand starts with FSR 4 on in its first game: it has all it needs for that. */
export const fsr4On =
  fsr4Query === null || ["works", "other", "update", "spare"].includes(fsr4Query);
/** The build the stand's first game runs with FSR 4 on. */
export const fsr4Runs = fsr4Query === "spare" ? `${FSR4_NEWER}-x86_64` : FSR4_BUILD;
const LIBRARY_PIECE = 44_843_008;
const BUILD_ARCHIVE = 598_727_793;
const LOAD_MS = 5000;
const UNPACK_MS = 2500;
const BUILD_ON_DISK = 1_720_000_000;
/** A build as the backend tells of it; whether a game runs it is told from `assigned`. */
const build = (name: string, seen: boolean, own: boolean) => ({ name, title: name, seen, own });
const fsr4 = {
  looked: false,
  builds:
    fsr4Query === "nobuild" || fsr4Query === "nothing"
      ? []
      : fsr4Query === "spare"
        ? [build(fsr4Runs, true, true), build(FSR4_BUILD, true, true)]
        : [build(FSR4_BUILD, fsr4Query !== "restart", true)],
  /** The builds Steam has given to games, by app id, as the stand's Steam tells of them. */
  assigned: new Map<number, string>(fsr4On ? [[FSR4_RUNNING, fsr4Runs]] : []),
  release: FSR4_BUILD,
  library: fsr4Query !== "nolibrary" && fsr4Query !== "nothing",
  enabled: fsr4On ? [{ appId: FSR4_RUNNING, tool: null as string | null }] : [],
  libraryStarted: null as number | null,
  libraryFailed: false,
  buildStarted: null as number | null,
  buildFailed: false,
};
if (fsr4On) changes.push({ module: "fsr4", key: String(FSR4_RUNNING), original: null });

/** Steam on the stand has started anew: it knows every build that is there. */
export function steamRestarted(): void {
  fsr4.builds = fsr4.builds.map((item) => ({ ...item, seen: true }));
}

/** The stand's Steam gave a game this build; an empty name is Steam's own choice. */
export function buildAssigned(appId: number, name: string): void {
  if (name === "") fsr4.assigned.delete(appId);
  else fsr4.assigned.set(appId, name);
}

// A download moves with the clock: the library comes in five seconds, a build in five and unpacks
// in two and a half more.
function libraryFetch(now: number): Fetch {
  if (fsr4.libraryStarted !== null) {
    const part = (now - fsr4.libraryStarted) / LOAD_MS;
    const came = Math.round(part * LIBRARY_PIECE);
    if (part < 1) return { step: "loading", came, size: LIBRARY_PIECE, failure: null };
    fsr4.libraryStarted = null;
    fsr4.library = !fsr4Fails;
    fsr4.libraryFailed = fsr4Fails;
  }
  const failed = fsr4.libraryFailed;
  return { step: failed ? "failed" : "idle", came: 0, size: LIBRARY_PIECE, failure: failed ? "server" : null };
}

function buildFetch(now: number): Fetch {
  if (fsr4.buildStarted !== null) {
    const passed = now - fsr4.buildStarted;
    const came = Math.round((passed / LOAD_MS) * BUILD_ARCHIVE);
    if (passed < LOAD_MS) return { step: "loading", came, size: BUILD_ARCHIVE, failure: null };
    if (!fsr4Fails && passed < LOAD_MS + UNPACK_MS) {
      return { step: "unpacking", came: BUILD_ARCHIVE, size: BUILD_ARCHIVE, failure: null };
    }
    fsr4.buildStarted = null;
    fsr4.buildFailed = fsr4Fails;
    // The release comes to stand beside the builds that are there, the newest first.
    if (!fsr4Fails) fsr4.builds = [build(`${fsr4.release}-x86_64`, false, true), ...fsr4.builds];
  }
  if (fsr4.buildFailed) return { step: "failed", came: 0, size: BUILD_ARCHIVE, failure: "server" };
  return { step: "idle", came: 0, size: 0, failure: null };
}

function fsr4State(): Fsr4State {
  const now = Date.now();
  const fetches = { libraryFetch: libraryFetch(now), buildFetch: buildFetch(now) };
  const run = fsr4Query === "works" ? "works" : fsr4Query === "other" ? "ready" : "absent";
  return {
    games: fsr4Query === "nogames" ? [] : FSR4_GAMES,
    builds: fsr4.builds.map((item, index) => {
      const used = [...fsr4.assigned.values()].includes(item.name);
      return { ...item, used, size: index > 0 && item.own ? BUILD_ON_DISK : 0 };
    }),
    library: fsr4.library,
    libraryPath: FSR4_LIBRARY,
    librarySize: 85_684_104,
    enabled: fsr4.enabled,
    running: query.has("game") ? [{ appId: FSR4_RUNNING, run }] : [],
    ...fetches,
  };
}

function fsr4Enabled(appId: number, tool: string | null): void {
  if (fsr4.enabled.some((game) => game.appId === appId)) return;
  fsr4.enabled = [...fsr4.enabled, { appId, tool }];
  changes.push({ module: "fsr4", key: String(appId), original: tool });
}

function fsr4Disabled(appId: number): void {
  fsr4.enabled = fsr4.enabled.filter((game) => game.appId !== appId);
  const entry = changes.findIndex((change) => change.module === "fsr4" && change.key === String(appId));
  if (entry >= 0) changes.splice(entry, 1);
}

const GB = 2 ** 30;
const STORAGE = { free: 191.4 * GB, total: 698 * GB };

function left(
  kind: CleanupItem["kind"],
  owner: CleanupItem["owner"],
  id: number | string,
  gb: number,
  more: Partial<CleanupItem> = {},
): CleanupItem {
  const game = typeof id === "number";
  return {
    key: `${kind}:0:${id}`,
    kind,
    owner,
    appId: game ? id : null,
    name: game ? null : id,
    size: gb * GB,
    userSize: kind === "prefix" ? 12 * 2 ** 20 : null,
    hints: [],
    busy: false,
    ...more,
  };
}

// What the console's own disk held when the feature was made, and a prefix without Steam Cloud.
// "?cleanempty" is a disk with nothing to clean, "?cleanbusy" a game whose shaders Steam compiles
// now, "?cleancard" a Steam library that is not mounted ("?cleancard=closed": one the system does
// not let be read), "?cleanmanifest" a game's manifest that cannot be read; with "?game" a game
// runs and nothing is listed.
let cleanupItems: CleanupItem[] = query.has("cleanempty")
  ? []
  : [
      left("shaders", "installed", 2344520, 1.76, { name: "Diablo IV" }),
      left("shaders", "installed", 668580, 1.21, { name: "Atomic Heart" }),
      left("prefix", "removed", 617290, 0.92, { hints: ["Remnant"] }),
      left("prefix", "shortcut", 3293947715, 0.71, { hints: ["BB3"] }),
      left("shaders", "removed", 1172710, 0.66),
      left("shaders", "installed", 597820, 0.61, { name: "BIOMUTANT", busy: query.has("cleanbusy") }),
      left("prefix", "removed", 292030, 0.4, { hints: ["CD Projekt Red"] }),
      left("folder", "removed", "SubnauticaZero", 0.19),
      left("shaders", "installed", 2717880, 0.17, { name: "The Rogue Prince of Persia" }),
      left("folder", "removed", "Pumpkin Jack", 0.0003),
    ];

function scanCleanup(): CleanupScan {
  if (query.has("game")) return { items: [], storage: STORAGE, complete: true, game: true, troubles: [] };
  if (query.has("cleancard")) {
    // Without the library a removed game's cache is some game's, and nothing else is told.
    const items = cleanupItems
      .filter((item) => item.kind === "shaders" && item.owner !== "shortcut")
      .map((item): CleanupItem => (item.owner === "removed" ? { ...item, owner: "unknown" } : item));
    const kind = query.get("cleancard") === "closed" ? "unreadable" : "missing";
    const troubles = [{ kind, path: "/run/media/deck/a1b2c3d4-0e5f-4a6b-9c7d-8e9f0a1b2c3d" } as const];
    return { items, storage: STORAGE, complete: false, game: false, troubles };
  }
  if (query.has("cleanmanifest")) {
    const path = "/home/deck/.local/share/Steam/steamapps/appmanifest_1172710.acf";
    const items = cleanupItems.filter((item) => item.kind !== "folder");
    return { items, storage: STORAGE, complete: true, game: false, troubles: [{ kind: "manifest", path }] };
  }
  return { items: cleanupItems, storage: STORAGE, complete: true, game: false, troubles: [] };
}

function cleanUp(keys: string[]): Cleaned {
  const gone = cleanupItems.filter((item) => keys.includes(item.key) && !item.busy);
  cleanupItems = cleanupItems.filter((item) => !gone.includes(item));
  return {
    freed: gone.reduce((total, item) => total + item.size, 0),
    failed: keys.filter((key) => !gone.some((item) => item.key === key)),
  };
}

// The limits as asus-armoury takes them on the charger: the boost from 14 W, the peak from 19 W.
function heldPower(): HeldPower {
  const { tdp, headroom } = powerNow();
  if (!settings.manageTdp) return { limits: null, batteryCapped: false, contested: false };
  const sppt = Math.min(Math.max(headroom ? tdp + 4 : tdp, 14), 45);
  const fppt = Math.min(Math.max(headroom ? tdp + 9 : tdp, 19), 55);
  return { limits: { spl: tdp, sppt, fppt }, batteryCapped: false, contested: false };
}

// "?headphones" puts headphones on the speakers' sink, "?localclock" a hardware clock in local time;
// "?nospeakers" takes the speaker sink away, "?soundfailed" is a filter that did not stay up and
// "?soundstarting" one that still comes up; "?soundfilter" is a program outside Decky that processes
// the speakers.
function soundState(): SoundState {
  const speakers = !query.has("nospeakers");
  const headphones = speakers && query.has("headphones");
  const failed = query.has("soundfailed");
  const wanted = settings.sound?.enabled === true && conflicts.sound === null && speakers && !headphones;
  const running = wanted && !failed && !query.has("soundstarting");
  const owner = query.has("soundfilter") ? "EasyEffects" : null;
  return {
    speakers,
    headphones,
    running: running && owner === null,
    owner,
    failed: wanted && failed,
    clockFix: query.has("localclock"),
  };
}

// With "?game" the stand runs the game of the first profile. "?sharppending" is a sharpness changed
// since that game started (its strength, or switched off), "?sharpstarting" one switched on since, "?sharpmissing" a game that did not load the layer, "?sharpblocked" one whose
// launch options set the layer themselves.
// "?sharpblocked" is a game started through another plugin's wrapper, "?sharplaunch" one whose launch
// options set the layer by themselves; either way the sharpness there is not ORIGAMI's.
function sharpnessState(): SharpnessState {
  const taken = query.has("game") && (query.has("sharpblocked") || query.has("sharplaunch"));
  if (!taken) return { game: sharpnessGame(), owner: null, sharpening: null, companion: null };
  const owner = query.has("sharpblocked") ? "Frame Plugin" : null;
  return { game: "managed", owner, sharpening: owner && "shaders", companion: "Other Frame Plugin" };
}

function sharpnessGame(): SharpnessGameState {
  if (!query.has("game")) return "no_game";
  const own = settings.gameSharpness.find((game) => game.appId === 1920490 && game.active);
  const used = own?.sharpness ?? settings.sharpness;
  if (query.has("sharppending")) return used?.enabled ? "new_strength" : "turning_off";
  if (query.has("sharpstarting") && used?.enabled) return "turning_on";
  if (!used?.enabled) return "off";
  return query.has("sharpmissing") ? "missing" : "working";
}

// "?nobackend" in the address stands for a backend that never answers, as on a Decky Loader too old for it.
const silent = query.has("nobackend");

export function callable(route: string) {
  return async (...args: never[]): Promise<unknown> => {
    if (silent) return new Promise(() => undefined);
    await new Promise((resolve) => setTimeout(resolve, 30));
    const handler = routes[route];
    if (handler === undefined) throw new Error(`No mock for ${route}`);
    return handler(...args);
  };
}

export const useQuickAccessVisible = () => true;

// The stand has no backend events; QAM assist never hears a press.
export const addEventListener = <T>(_event: string, listener: T) => listener;
export const removeEventListener = () => undefined;

export const definePlugin = <T>(factory: () => T) => factory;
