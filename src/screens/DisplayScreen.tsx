// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { Focusable } from "@decky/ui";
import { useEffect } from "react";

import type { Lighting, Settings } from "../backend";
import { chooseOwnLighting, profileOf, withLighting, type Game } from "../gameProfiles";
import { colourGame, openedProfile, runningGame } from "../games";
import { useMessages } from "../i18n";
import {
  BRIGHTNESS,
  CONTROLLER_LIGHTING,
  DEFAULT_LIGHTING,
  hasLevels,
  hasSpeed,
  hex,
  LIGHT_LEVELS,
  levelOf,
  LIGHT_MODES,
  LIGHT_SPEEDS,
  PALETTE,
  paletteColour,
  SPECTRUM_SWATCH,
  usesColour,
} from "../lighting";
import { back, navigate } from "../navigation";
import {
  DEFAULT_SATURATION,
  presetOf,
  refreshSaturation,
  saturation,
  SATURATION_STEP,
  saturationScale,
  setSaturation,
} from "../saturation";
import { UISound } from "../sounds";
import { conflicts, info, refreshConflicts, setGameLighting, setLighting, settings } from "../state";
import { useStore } from "../store";
import { Card, Header, Screen } from "../ui/blocks";
import { ChoiceGroup, filledTrack, NavRow, Pressable, Slider, ToggleRow } from "../ui/controls";
import { Rings } from "../ui/rings";
import { LoadFailed } from "./LoadFailed";
import { OwnedBy } from "./OwnedBy";

/** The Display screen: over the lighting, the running game's own switch, or the way to the games' lighting while none runs. */
export function DisplayScreen() {
  const t = useMessages();
  return <DisplayView title={t.display.title} game={useStore(runningGame)} />;
}

/** A game's lighting opened from the list: the lighting of the Display screen as it is while that game runs. */
export function GameLightingScreen() {
  const t = useMessages();
  const game = useStore(openedProfile);
  const running = useStore(runningGame);
  if (game === null) return <DisplayView title={t.display.title} game={null} />;
  return (
    <DisplayView
      title={game.name}
      subtitle={running?.appId === game.appId ? undefined : t.power.profileSub}
      game={game}
    />
  );
}

interface DisplayViewProps {
  title: string;
  subtitle?: string | undefined;
  /** The game whose lighting switch stands over the card; null for the general lighting and the way to the games'. */
  game: Game | null;
}

function DisplayView({ title, subtitle, game }: DisplayViewProps) {
  const t = useMessages();
  const current = useStore(settings);
  const owners = useStore(conflicts);
  const running = useStore(runningGame);

  useEffect(() => {
    void refreshConflicts();
    void refreshSaturation();
  }, []);

  if (owners.status !== "ready") {
    return (
      <Screen onBack={back}>
        <Header onBack={back} title={title} subtitle={subtitle} />
        <LoadFailed loads={[owners]} />
      </Screen>
    );
  }
  const { saturation: saturationOwner, lighting: lightingOwner } = owners.value;
  // The saturation is the screen's, not a game's: a profile opened from the list leaves it out.
  const elsewhere = game !== null && running?.appId !== game.appId;
  return (
    <Screen onBack={back}>
      <Header onBack={back} title={title} subtitle={subtitle} />
      {!elsewhere &&
        (saturationOwner === null ? (
          <SaturationSettings />
        ) : (
          <OwnedBy
            section={t.display.saturation}
            title={t.display.saturationOwnedBy(saturationOwner)}
            text={t.display.saturationOwnedText(saturationOwner)}
          />
        ))}
      <LoadFailed loads={[current]} />
      {lightingOwner === null ? (
        current.status === "ready" && <OwnLighting setting={current.value} game={game} />
      ) : (
        <OwnedBy
          section={t.display.lighting}
          title={t.display.ownedBy(lightingOwner)}
          text={t.display.ownedText(lightingOwner)}
        />
      )}
    </Screen>
  );
}

/**
 * The profile row and the lighting card. With a game, the card sets its own lighting while it has
 * an active profile, else the general one.
 */
function OwnLighting({ setting, game }: { setting: Settings; game: Game | null }) {
  const t = useMessages();
  const profile = game === null ? undefined : profileOf(setting.gameLighting, game.appId);
  const own = profile?.active === true;
  const save = (next: Lighting) => {
    if (game !== null && own) setGameLighting(withLighting(setting.gameLighting, game.appId, next));
    else setLighting(next);
  };
  return (
    <>
      {game === null ? (
        <NavRow
          title={t.power.profiles}
          count={setting.gameLighting.length}
          subtitle={t.power.profilesSub}
          action={t.actions.open}
          onPress={() => {
            navigate("lightingProfiles");
          }}
        />
      ) : (
        <GameLightingRow setting={setting} game={game} own={own} />
      )}
      <LightingSettings
        lighting={profile !== undefined && own ? profile.lighting : setting.lighting}
        colourOf={own ? game : null}
        onChange={save}
      />
    </>
  );
}

/**
 * The game's own lighting, switched on and off like its own sound. Nothing is made until it is
 * switched on: the first time copies the general lighting, and switched off, the profile is kept
 * for the next time.
 */
function GameLightingRow({ setting, game, own }: { setting: Settings; game: Game; own: boolean }) {
  const t = useMessages();
  const kept = profileOf(setting.gameLighting, game.appId) !== undefined;
  return (
    <ToggleRow
      title={t.display.gameLighting}
      subtitle={own ? t.power.gameProfileOn(game.name) : t.power.gameProfileOff(game.name)}
      {...(!own && kept ? { note: t.power.gameProfileKept } : {})}
      value={own}
      action={t.actions.toggle}
      onChange={(on) => {
        setGameLighting(
          chooseOwnLighting(setting.gameLighting, game, setting.lighting ?? CONTROLLER_LIGHTING, on),
        );
      }}
    />
  );
}

/**
 * The screen saturation ORIGAMI writes to gamescope: the scale and its presets in one card. 100% is
 * what the system shows by itself; on SteamOS that is the top, so the scale only goes down from it.
 */
function SaturationSettings() {
  const t = useMessages();
  const value = useStore(saturation);
  const plugin = useStore(info);
  if (value === null) return null;
  const scale = saturationScale(plugin.status === "ready" ? plugin.value.versions.os.id : null);
  const shown = Math.min(value, scale.max);
  const preset = presetOf(shown, scale.presets);
  const set = (percent: number) => {
    setSaturation(percent, scale.max);
  };

  return (
    <Card
      title={t.display.saturation}
      subtitle={scale.steamos ? `${t.display.saturationSub} · ${t.display.saturationSteamOs}` : t.display.saturationSub}
      aside={<span className="og-card__value">{`${shown}%`}</span>}
    >
      <Slider
        label={t.display.saturation}
        value={shown}
        min={0}
        max={scale.max}
        step={SATURATION_STEP}
        track={filledTrack(shown, 0, scale.max)}
        thumb="var(--og-accent)"
        notch={DEFAULT_SATURATION}
        lessLabel={t.actions.less}
        moreLabel={t.actions.more}
        onChange={set}
      />
      <div className="og-slider__ends" aria-hidden="true">
        <span>0</span>
        <span>{scale.max / 2}</span>
        <span>{scale.max}</span>
      </div>
      <ChoiceGroup
        label={t.display.saturation}
        choices={scale.presets.map((choice) => ({
          value: choice.id,
          label: t.display.presets[choice.id],
          detail: `${choice.value}%`,
        }))}
        value={preset?.id}
        action={t.actions.select}
        onChange={(id) => {
          set(scale.presets.find((choice) => choice.id === id)?.value ?? DEFAULT_SATURATION);
        }}
        custom={{
          label: t.display.presets.custom,
          detail: preset === undefined ? `${shown}%` : "+",
          selected: preset === undefined,
        }}
      />
    </Card>
  );
}

interface LightingSettingsProps {
  lighting: Lighting | null;
  /** The game whose own lighting the card shows; null for the general one. */
  colourOf: Game | null;
  /** Saves the lighting: the game's own while the card shows one, else the general. */
  onChange: (lighting: Lighting) => void;
}

/** One card: the switch in its head, then the mode, the colour, the speed and the brightness. */
function LightingSettings({ lighting, colourOf, onChange }: LightingSettingsProps) {
  const t = useMessages();
  // Until the lighting is first switched on, ORIGAMI leaves the rings to the controller.
  const change = (changes: Partial<Lighting>) => {
    onChange({ ...(lighting ?? DEFAULT_LIGHTING), ...changes });
  };
  const enabled = lighting?.enabled ?? false;

  return (
    <Card
      title={t.display.lighting}
      subtitle={lighting === null ? t.display.lightingUnset : enabled ? t.display.lightingOn : t.display.lightingOff}
      toggle={{
        value: enabled,
        action: t.actions.toggle,
        onChange: (on) => {
          change({ enabled: on });
        },
      }}
    >
      {lighting !== null && (
        <>
          <span className="og-card__label">{t.display.mode}</span>
          <Rings lighting={lighting} />
          <ChoiceGroup
            label={t.display.mode}
            choices={LIGHT_MODES.map((mode) => ({ value: mode, label: t.display.modes[mode] }))}
            value={lighting.mode}
            action={t.actions.select}
            onChange={(mode) => {
              change({ mode });
            }}
          />
          {usesColour(lighting.mode) && (
            <Colours
              lighting={lighting}
              onPick={(rgb) => {
                change({ left: rgb, right: rgb });
              }}
              onCustom={() => {
                colourGame.set(colourOf);
                navigate("customColour");
              }}
            />
          )}
          {hasSpeed(lighting.mode) && (
            <>
              <span className="og-card__label">{t.display.speed}</span>
              <ChoiceGroup
                label={t.display.speed}
                choices={LIGHT_SPEEDS.map((speed) => ({ value: speed, label: t.display.speeds[speed] }))}
                value={lighting.speed}
                action={t.actions.select}
                onChange={(speed) => {
                  change({ speed });
                }}
              />
            </>
          )}
          <Brightness
            lighting={lighting}
            onChange={(brightness) => {
              change({ brightness });
            }}
          />
        </>
      )}
    </Card>
  );
}

/**
 * One slider for every mode: 5–100% for ORIGAMI's colours; rainbow and spiral, which only the
 * controller's three levels dim, stop at three places named under it.
 */
function Brightness({ lighting, onChange }: { lighting: Lighting; onChange: (brightness: number) => void }) {
  const t = useMessages();
  const { brightness } = lighting;

  if (hasLevels(lighting.mode)) {
    const level = levelOf(brightness);
    const top = LIGHT_LEVELS.length - 1;
    return (
      <>
        <span className="og-card__label">{t.display.brightness}</span>
        {/* Above the slider: below the card's last stop Steam's scrolling never gets there. */}
        <span className="og-card__hint">{t.display.brightnessSteps}</span>
        <Slider
          label={t.display.brightness}
          value={level}
          min={0}
          max={top}
          step={1}
          track={filledTrack(level, 0, top)}
          thumb="var(--og-accent)"
          notch={1}
          lessLabel={t.actions.less}
          moreLabel={t.actions.more}
          onChange={(index) => {
            onChange(LIGHT_LEVELS[index]?.brightness ?? BRIGHTNESS.max);
          }}
        />
        <div className="og-slider__ends" aria-hidden="true">
          {LIGHT_LEVELS.map((step, index) => (
            <span key={step.id} className={index === level ? "og-slider__end--on" : undefined}>
              {t.display.levels[step.id]}
            </span>
          ))}
        </div>
      </>
    );
  }
  return (
    <>
      <div className="og-card__head">
        <span className="og-card__label">{t.display.brightness}</span>
        <span className="og-card__value">{`${brightness}%`}</span>
      </div>
      <Slider
        label={t.display.brightness}
        value={brightness}
        min={BRIGHTNESS.min}
        max={BRIGHTNESS.max}
        step={BRIGHTNESS.step}
        track={filledTrack(brightness, BRIGHTNESS.min, BRIGHTNESS.max)}
        thumb="var(--og-accent)"
        lessLabel={t.actions.less}
        moreLabel={t.actions.more}
        onChange={onChange}
      />
      <div className="og-slider__ends" aria-hidden="true">
        <span>{`${BRIGHTNESS.min}%`}</span>
        <span>{`${BRIGHTNESS.max}%`}</span>
      </div>
    </>
  );
}

interface ColoursProps {
  lighting: Lighting;
  onPick: (rgb: number) => void;
  /** Opens the screen that mixes a colour of the user's own. */
  onCustom: () => void;
}

function Colours({ lighting, onPick, onCustom }: ColoursProps) {
  const t = useMessages();
  const picked = paletteColour(lighting);
  const colours = lighting.left === lighting.right ? hex(lighting.left) : `${hex(lighting.left)} ${hex(lighting.right)}`;
  const name = picked ? t.display.colours[picked.id] : t.display.customColour;

  return (
    <>
      <div className="og-card__head">
        <span className="og-card__label">{t.display.colour}</span>
        <span className="og-card__aside">{`${name} · ${colours}`}</span>
      </div>
      <Focusable className="og-swatches" flow-children="row" role="group" aria-label={t.display.colour}>
        {PALETTE.map((colour) => (
          <Pressable
            key={colour.id}
            className={colour === picked ? "og-swatch og-swatch--selected" : "og-swatch"}
            style={{ background: hex(colour.rgb) }}
            label={t.display.colours[colour.id]}
            pressed={colour === picked}
            action={t.actions.select}
            sound={UISound.Press}
            onPress={() => {
              onPick(colour.rgb);
            }}
          />
        ))}
        <Pressable
          className={picked === null ? "og-swatch og-swatch--selected" : "og-swatch"}
          style={{ background: SPECTRUM_SWATCH }}
          label={t.display.customColour}
          pressed={picked === null}
          action={t.actions.open}
          onPress={onCustom}
        />
      </Focusable>
    </>
  );
}
