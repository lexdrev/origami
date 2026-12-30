// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { Focusable } from "@decky/ui";
import { useEffect } from "react";

import { runningPlugins } from "../deckyPlugins";
import { curveHere } from "../fans";
import { fansFor, lightingFor, sharpnessFor, soundFor, vibrationFor } from "../gameProfiles";
import { soundOwner } from "../sound";
import { runningGame } from "../games";
import { useMessages } from "../i18n";
import { navigate } from "../navigation";
import { readNotices } from "../notices";
import { steamTdpSlider } from "../power";
import { tileProblems } from "../problems";
import { ENTER_PREFERRED_CHILD } from "../quickAccess";
import { refreshSaturation, saturation } from "../saturation";
import { takenNotice } from "../sharpness";
import {
  conflicts,
  gyro,
  heldPower,
  info,
  refreshConflicts,
  refreshGyro,
  refreshSharpness,
  refreshSound,
  refreshStorage,
  refreshTriggerState,
  settings,
  sharpnessState,
  soundState,
  storage,
  triggerState,
} from "../state";
import { useStore } from "../store";
import { Alert, Screen, Tile } from "../ui/blocks";
import { IconButton } from "../ui/controls";
import {
  DisplayIcon,
  FansIcon,
  GamepadIcon,
  GearIcon,
  OverlayIcon,
  PowerIcon,
  ServiceIcon,
  SoundIcon,
} from "../ui/icons";
import { ROWS, scrollByRows } from "../ui/scrollTop";
import { usePoll } from "../usePoll";
import { useTelemetry } from "../useTelemetry";
import { deviceName, systemName } from "./system";
import { offeredRelease, updateState } from "../updates";
import { tileTexts } from "./tiles";

const SOUND_POLL_INTERVAL_MS = 2000;
/** A game's launch options may keep the sharpness; a game starts and ends while the menu is open. */
const SHARPNESS_POLL_INTERVAL_MS = 3000;
const nothing = () => Promise.resolve();

export function MainScreen() {
  const t = useMessages();
  const telemetry = useTelemetry();
  const level = useStore(saturation);
  const current = useStore(settings);
  const held = useStore(heldPower);
  const owners = useStore(conflicts);
  const motors = useStore(triggerState);
  const axes = useStore(gyro);
  const plugin = useStore(info);
  const slider = useStore(steamTdpSlider) === true;
  const sound = useStore(soundState);
  const sharp = useStore(sharpnessState);
  const running = useStore(runningGame);
  const speakers = plugin.status === "ready" && plugin.value.sound;
  const fanHold = plugin.status === "ready" && plugin.value.fanHold !== null;
  const sharpening = plugin.status === "ready" && plugin.value.sharpness;
  const cleaning = plugin.status === "ready" && plugin.value.cleanup;
  const monitoring = plugin.status === "ready" && plugin.value.monitoring;
  const disk = useStore(storage);
  // Steam's own setting, changed from Steam's settings page too; other plugins and the controller
  // can change between visits as well.
  useEffect(() => {
    void refreshSaturation();
    void refreshConflicts();
    void refreshTriggerState();
    void refreshGyro();
  }, []);
  // Whether the speakers play and the filter runs, and whether the crackle after sleep happens
  // here, for the Sound tile and its count; headphones come and go while the menu is open.
  usePoll(speakers ? refreshSound : nothing, SOUND_POLL_INTERVAL_MS);
  usePoll(sharpening ? refreshSharpness : nothing, SHARPNESS_POLL_INTERVAL_MS);
  // The Service tile shows the space left on the disk, which a cleanup has just changed.
  useEffect(() => {
    if (cleaning) void refreshStorage();
  }, [cleaning]);
  // In the running game the sharpness is another plugin's, or its launch options' own: the tile
  // counts that until the Service screen has said whose it is.
  const sharpnessTaken = sharp.status === "ready" && sharp.value.game === "managed";
  const read = useStore(readNotices);
  const sharpnessNotice = sharpnessTaken && !read.includes(takenNotice(sharp.value.owner));
  const setting = current.status === "ready" ? current.value : null;
  const soundNow = sound.status === "ready" ? sound.value : null;
  // The sound's owner is a plugin ORIGAMI knows or a program whose filter stands in PipeWire.
  const soundTaken = soundOwner(
    owners.status === "ready" ? owners.value.sound : null,
    soundNow,
    runningPlugins(),
  );
  const others = owners.status === "ready" ? { ...owners.value, sound: soundTaken?.name ?? null } : null;
  const ownTriggers = others?.triggers === null && motors.status === "ready" && motors.value === "available";
  const tiles = tileTexts(
    telemetry.status === "ready" ? telemetry.value : null,
    {
      saturation: level,
      vibration: setting && others?.vibration === null ? vibrationFor(setting, running).vibration : undefined,
      tdp: held.status === "ready" ? (held.value.limits?.spl ?? null) : null,
      lighting: setting && others?.lighting === null ? lightingFor(setting, running)?.enabled : undefined,
      triggers: setting && ownTriggers ? vibrationFor(setting, running).triggerRumble : undefined,
      fanCurve: setting && others?.fans === null ? curveHere(fansFor(setting, running), fanHold) : undefined,
      sound:
        setting && others
          ? soundTaken === null
            ? soundFor(setting, running)
            : soundTaken.inDecky
              ? undefined
              : "program"
          : "unknown",
      soundState: soundNow,
      storage: cleaning && disk.status === "ready" ? disk.value : null,
      sharpness:
        !sharpening && cleaning
          ? "none"
          : setting && others
            ? others.sharpness !== null
              ? undefined
              : sharpnessTaken
                ? // A plugin's wrapper keeps it, or the game's launch options by themselves.
                  sharp.value.owner === null
                  ? "launch"
                  : undefined
                : sharpnessFor(setting, running)
            : "unknown",
      monitoring: setting && others ? (others.monitoring === null ? setting.monitoring : undefined) : "unknown",
    },
    t,
  );
  // Each tile counts what its screen shows red; nothing while the settings or the owners are unknown.
  const problems =
    setting && others
      ? tileProblems({
          settings: setting,
          running,
          conflicts: others,
          gyro: axes.status === "ready" ? axes.value : null,
          triggers: motors.status === "ready" ? motors.value : null,
          buttons: plugin.status === "ready" ? plugin.value.buttons : null,
          overlayMenu: plugin.status === "ready" ? plugin.value.overlayMenu : null,
          steamTdpSlider: slider,
          contested: held.status === "ready" && held.value.contested,
          clockCrackle: soundNow?.clockFix ?? null,
          sharpnessNotice,
        })
      : null;

  return (
    <Screen>
      <DeviceHeader />
      {telemetry.status === "failed" && <Alert title={t.errors.backend}>{telemetry.error}</Alert>}
      {/* Steam moves focus up and down a screen by default; the tiles go every way. Coming in from
          the quick access tabs, the focus lands on the Power tile beside them, not on the gear.
          The panel stands still while the rows beside the one in focus show. */}
      <Focusable
        className={`og-tiles ${ROWS}`}
        flow-children="grid"
        preferredFocus
        navEntryPreferPosition={ENTER_PREFERRED_CHILD}
        {...scrollByRows}
      >
        <Tile
          icon={<PowerIcon />}
          name={t.main.tiles.power}
          preferredFocus
          {...tiles.power}
          problems={problems?.power}
          onOpen={() => {
            navigate("power");
          }}
        />
        <Tile
          icon={<FansIcon />}
          name={t.main.tiles.fans}
          {...tiles.fans}
          problems={problems?.fans}
          onOpen={() => {
            navigate("fans");
          }}
        />
        <Tile
          icon={<DisplayIcon />}
          name={t.main.tiles.display}
          {...tiles.display}
          problems={problems?.display}
          onOpen={() => {
            navigate("display");
          }}
        />
        <Tile
          icon={<GamepadIcon />}
          name={t.main.tiles.gamepad}
          {...tiles.gamepad}
          problems={problems?.gamepad}
          onOpen={() => {
            navigate("gamepad");
          }}
        />
        {/* Only the consoles whose speaker protection ORIGAMI has. */}
        {speakers && (
          <Tile
            icon={<SoundIcon />}
            name={t.main.tiles.sound}
            {...tiles.sound}
            problems={problems?.sound}
            onOpen={() => {
              navigate("sound");
            }}
          />
        )}
        {/* Only where the Service screen has something: the sharpening layer or Steam's folders. */}
        {(sharpening || cleaning) && (
          <Tile
            icon={<ServiceIcon />}
            name={t.main.tiles.service}
            {...tiles.service}
            problems={problems?.service}
            onOpen={() => {
              navigate("service");
            }}
          />
        )}
        {/* Only where Steam's performance overlay is MangoHud's. */}
        {monitoring && (
          <Tile
            icon={<OverlayIcon />}
            name={t.main.tiles.overlay}
            {...tiles.overlay}
            problems={problems?.overlay}
            onOpen={() => {
              navigate("overlay");
            }}
          />
        )}
      </Focusable>
    </Screen>
  );
}

/** Under the title row: the console, its system and the way to the settings. */
function DeviceHeader() {
  const t = useMessages();
  const plugin = useStore(info);
  const current = useStore(settings);
  const update = useStore(updateState);
  const device = plugin.status === "ready" ? deviceName(plugin.value) : null;
  const system = plugin.status === "ready" ? systemName(plugin.value) : null;
  // What the daily update check found: marked here until it is installed or the check is switched off.
  const offered = current.status === "ready" && current.value.updateCheck ? offeredRelease(update) : null;

  return (
    <header className="og-header">
      <span className="og-header__titles">
        <span className="og-header__title">{device ?? t.unknown}</span>
        <span className="og-header__subtitle">{system ?? t.unknown}</span>
        {offered && <span className="og-header__update">{t.main.updateAvailable(offered.version)}</span>}
      </span>
      <IconButton
        label={t.main.settings}
        action={t.actions.open}
        onPress={() => {
          navigate("settings");
        }}
      >
        <GearIcon size={18} />
        {offered && <span className="og-icon-button__dot" aria-hidden="true" />}
      </IconButton>
    </header>
  );
}
