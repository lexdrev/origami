// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useState } from "react";

import type { BatteryPower, BatteryTelemetry, CpuRange, Limits, Power, Settings, Telemetry } from "../backend";
import { chooseOwn, profileOf, withBatteryPower, withPower, type Game } from "../gameProfiles";
import { openedProfile, runningGame } from "../games";
import { useMessages } from "../i18n";
import { formatNumber, withUnit } from "../i18n/format";
import { back, navigate } from "../navigation";
import {
  batteryTakesMore,
  batteryTexts,
  capChoices,
  formatWatts,
  limitsFor,
  MIN_TDP,
  powerOn,
  presetOf,
  steamTdpSlider,
  supplyInUse,
  TDP_PRESETS,
  TDP_STEP,
  tdpScale,
  tdpTop,
  type PowerSets,
  type Supply,
} from "../power";
import { unset } from "../problems";
import { mainWindow, QuickAccessTab, steamTab } from "../quickAccess";
import { UISound } from "../sounds";
import {
  conflicts,
  heldPower,
  info,
  refreshConflicts,
  setGamePower,
  setPower,
  setPowerOnBattery,
  updateSettings,
} from "../state";
import { settings } from "../state";
import { useStore } from "../store";
import { Alert, Card, CardTitles, Header, Screen, SwitchLine } from "../ui/blocks";
import { ChoiceGroup, filledTrack, NavRow, Pressable, Slider, ToggleRow } from "../ui/controls";
import { Dial, DialFace, DialReadout, type DialStatus } from "../ui/dial";
import { useTelemetry } from "../useTelemetry";
import { LoadFailed } from "./LoadFailed";
import { OwnedBy } from "./OwnedBy";
import { VideoMemoryCard } from "./VideoMemoryCard";

/** Drawing less than this share of the limit, the SoC has nothing to do that needs it. */
const NO_LOAD_SHARE = 0.5;

type PowerReadings = Telemetry["power"];

/** The Power screen: the running game's profile switch on top, or the way to the game profiles while none runs. */
export function PowerScreen() {
  const t = useMessages();
  return <PowerView title={t.power.title} game={useStore(runningGame)} memory />;
}

/** A game's profile opened from the list: the Power screen as it is while that game runs. */
export function GameProfileScreen() {
  const t = useMessages();
  const game = useStore(openedProfile);
  const running = useStore(runningGame);
  if (game === null) return <PowerView title={t.power.title} game={null} memory />;
  return (
    <PowerView
      title={game.name}
      subtitle={running?.appId === game.appId ? undefined : t.power.profileSub}
      game={game}
    />
  );
}

interface PowerViewProps {
  title: string;
  subtitle?: string | undefined;
  game: Game | null;
  /** With the video memory, which is one for the whole console: a profile opened from the list has none. */
  memory?: boolean;
}

function PowerView({ title, subtitle, game, memory = false }: PowerViewProps) {
  const t = useMessages();
  const current = useStore(settings);
  const owners = useStore(conflicts);
  const plugin = useStore(info);
  const readings = useTelemetry();

  useEffect(() => {
    void refreshConflicts();
  }, []);

  if (current.status !== "ready" || owners.status !== "ready") {
    return (
      <Screen onBack={back}>
        <Header onBack={back} title={title} subtitle={subtitle} />
        <LoadFailed loads={[current, owners]} />
      </Screen>
    );
  }
  const power = readings.status === "ready" ? readings.value.power : null;
  const owner = owners.value.power;
  const boostOwner = owners.value.boost;
  const cpu = plugin.status === "ready" ? plugin.value.cpu : null;
  return (
    <Screen onBack={back}>
      <Header onBack={back} title={title} subtitle={subtitle} />
      {owner !== null ? (
        <>
          <DrawnDial power={power} />
          <OwnedBy title={t.power.ownedBy(owner)} text={t.power.ownedText(owner)} />
        </>
      ) : current.value.manageTdp ? (
        <OwnPower setting={current.value} power={power} game={game} boostOwner={boostOwner} cpu={cpu} />
      ) : (
        <>
          <DrawnDial power={power} />
          {/* Switched off by the user, it is their choice; left to Steam by "restore everything", a problem. */}
          <Alert title={t.power.steamSets} problem={unset(current.value.manageTdp)}>
            {t.power.steamSetsText}
          </Alert>
          {boostOwner !== null ? (
            <BoostOwnedBy owner={boostOwner} />
          ) : (
            <OwnBoost setting={current.value} power={power} cpu={cpu} />
          )}
        </>
      )}
      {memory && <VideoMemoryCard />}
      {power?.battery && <BatteryLine battery={power.battery} />}
    </Screen>
  );
}

interface OwnPowerProps {
  setting: Settings;
  power: PowerReadings | null;
  /** The game whose profile switch is on top; null for the general settings and the way to the profiles. */
  game: Game | null;
  /** Another plugin that holds the CPU boost alone; ORIGAMI keeps the TDP then. */
  boostOwner: string | null;
  /** How fast the cores may run; null where that is not known: no cap to choose. */
  cpu: CpuRange | null;
}

/**
 * ORIGAMI holds the TDP: the TDP card with its dial, then the headroom and the switches. With a game,
 * they set its own profile while it has an active one, else the general settings.
 */
function OwnPower({ setting, power, game, boostOwner, cpu }: OwnPowerProps) {
  const t = useMessages();
  const held = useStore(heldPower);
  const running = useStore(runningGame);
  const steamSlider = useStore(steamTdpSlider) === true;
  const [picked, setPicked] = useState<Supply | null>(null);
  const profile = game === null ? undefined : profileOf(setting.gamePower, game.appId);
  const own = profile?.active === true;
  const generalSets: PowerSets = { power: setting.power, onBattery: setting.powerOnBattery };
  const sets: PowerSets =
    profile !== undefined && own ? { power: profile.power, onBattery: profile.onBattery } : generalSets;
  const inUse = supplyInUse(power);
  const supply = shownSupply(sets, picked ?? inUse);
  const shownPower = powerOn(sets, supply);
  const general = own ? powerOn(generalSets, supply) : null;
  // The readings and the held limits belong to what applies now: the running game's own settings
  // while it has an active profile, else the general ones, and of them those of the supply in use.
  const runningProfile = running === null ? undefined : profileOf(setting.gamePower, running.appId);
  const appliedGame = runningProfile?.active === true ? runningProfile.appId : null;
  const applied = appliedGame === (own ? game?.appId : null) && powerOn(sets, inUse ?? "charger") === shownPower;
  const saveBattery = (next: BatteryPower | null) => {
    if (game !== null && own) setGamePower(withBatteryPower(setting.gamePower, game.appId, next));
    else setPowerOnBattery(next);
  };
  const save = (next: Power) => {
    if (supply === "battery" && sets.onBattery !== null) saveBattery({ ...sets.onBattery, power: next });
    else if (game !== null && own) setGamePower(withPower(setting.gamePower, game.appId, next));
    else setPower(next);
  };

  const holding = held.status === "ready" ? held.value : null;
  const heldLimits = applied ? (holding?.limits ?? null) : null;
  // One set for both supplies has the scale of the supply in use: a TDP chosen on the charger stays,
  // and on the battery the screen shows the 25 W held. Kept apart, each set has its own supply's.
  const apart = sets.onBattery?.active === true;
  const { top, highest } = tdpScale(power, setting.batteryHighTdp, apart ? supply : (inUse ?? "charger"));
  const shown = Math.min(shownPower.tdp, highest);
  const limits = heldLimits?.spl === shown ? heldLimits : limitsFor({ ...shownPower, tdp: shown });
  const drawn = applied ? (power?.packagePowerW ?? null) : null;
  const status: DialStatus | null = steamSlider
    ? { text: t.power.steamSliderIdle, problem: true }
    : holding?.contested
      ? { text: t.power.contested, problem: true }
      : drawn !== null && drawn < shown * NO_LOAD_SHARE
        ? { text: t.power.noLoad, problem: false }
        : null;

  return (
    <>
      {game === null ? (
        <NavRow
          title={t.power.profiles}
          count={setting.gamePower.length}
          subtitle={t.power.profilesSub}
          action={t.actions.open}
          onPress={() => {
            navigate("gameProfiles");
          }}
        />
      ) : (
        <GameProfileRow setting={setting} game={game} own={own} />
      )}
      {steamSlider && <SteamSliderPlate />}
      {holding?.contested && <Alert title={t.power.contested}>{t.power.contestedText}</Alert>}
      <BatteryCard sets={sets} inUse={inUse} shown={supply} watts onShow={setPicked} onChange={saveBattery} />
      <TdpCard
        power={shownPower}
        general={general}
        highest={highest}
        top={top}
        batteryHighTdp={batteryTakesMore(power) && !(apart && supply === "charger") ? setting.batteryHighTdp : null}
        drawn={drawn}
        status={status}
        onChange={save}
      />
      <HeadroomCard power={shownPower} general={general} limits={limits} onChange={save} />
      {boostOwner !== null ? (
        <BoostOwnedBy owner={boostOwner} />
      ) : (
        <BoostCard
          power={shownPower}
          general={general}
          readings={applied ? power : null}
          cpu={cpu}
          onChange={save}
        />
      )}
    </>
  );
}

/**
 * The game's own profile, switched on and off like Steam's per-game profile. Nothing is made
 * until it is switched on: the first time copies the general settings, and switched off, the profile
 * is kept for the next time.
 */
function GameProfileRow({ setting, game, own }: { setting: Settings; game: Game; own: boolean }) {
  const t = useMessages();
  const kept = profileOf(setting.gamePower, game.appId) !== undefined;
  return (
    <ToggleRow
      title={t.power.gameProfile}
      subtitle={own ? t.power.gameProfileOn(game.name) : t.power.gameProfileOff(game.name)}
      {...(!own && kept ? { note: t.power.gameProfileKept } : {})}
      value={own}
      action={t.actions.toggle}
      onChange={(on) => {
        setGamePower(chooseOwn(setting.gamePower, game, setting.power, on, setting.powerOnBattery));
      }}
    />
  );
}

/** Whose settings a Power screen shows: the battery's own only while they are switched on. */
function shownSupply(sets: PowerSets, wanted: Supply | null): Supply {
  return sets.onBattery?.active === true && wanted === "battery" ? "battery" : "charger";
}

interface BatteryCardProps {
  sets: PowerSets;
  /** The supply the console runs from; null while the readings are not in. */
  inUse: Supply | null;
  shown: Supply;
  /** The cells tell each supply's TDP, where ORIGAMI sets it. */
  watts?: boolean;
  onShow: (supply: Supply) => void;
  onChange: (onBattery: BatteryPower | null) => void;
}

/**
 * The battery's own settings: the switch in the head and, while it is on, the strip that picks whose
 * settings the cards below show. The screen opens on those of the supply in use. Switched on the first
 * time, the battery's start as a copy of the charger's; switched off, they wait.
 */
function BatteryCard({ sets, inUse, shown, watts = false, onShow, onChange }: BatteryCardProps) {
  const t = useMessages();
  const kept = sets.onBattery;
  const apart = kept?.active === true;
  const subtitle = apart
    ? [inUse !== null && t.power.nowOn[inUse], t.power.shownFor[shown]].filter((part) => part !== false).join(" · ")
    : t.power.ownBatteryOff;
  const detail = (supply: Supply) => {
    const tdp = withUnit(String(powerOn(sets, supply).tdp), t.units.watts);
    return supply === inUse ? `${tdp} · ${t.power.supplyNow}` : tdp;
  };
  return (
    <Card
      title={t.power.ownBattery}
      subtitle={subtitle}
      toggle={{
        value: apart,
        action: t.actions.toggle,
        onChange: (on) => {
          if (on) onChange({ power: kept?.power ?? sets.power, active: true });
          else onChange(kept === null ? null : { ...kept, active: false });
        },
      }}
    >
      <ChoiceGroup
        label={t.power.ownBattery}
        choices={(["charger", "battery"] as const).map((supply) => ({
          value: supply,
          label: t.power.supplies[supply],
          ...(watts ? { detail: detail(supply) } : {}),
        }))}
        value={shown}
        action={t.actions.select}
        onChange={onShow}
      />
    </Card>
  );
}

interface OwnBoostProps {
  setting: Settings;
  power: PowerReadings | null;
  cpu: CpuRange | null;
}

/** Steam sets the TDP and ORIGAMI keeps the CPU boost alone: the general one, for each supply where kept apart. */
function OwnBoost({ setting, power, cpu }: OwnBoostProps) {
  const [picked, setPicked] = useState<Supply | null>(null);
  const sets: PowerSets = { power: setting.power, onBattery: setting.powerOnBattery };
  const inUse = supplyInUse(power);
  const supply = shownSupply(sets, picked ?? inUse);
  const shownPower = powerOn(sets, supply);
  const applied = powerOn(sets, inUse ?? "charger") === shownPower;
  return (
    <>
      <BatteryCard sets={sets} inUse={inUse} shown={supply} onShow={setPicked} onChange={setPowerOnBattery} />
      <BoostCard
        power={shownPower}
        general={null}
        readings={applied ? power : null}
        cpu={cpu}
        onChange={(next) => {
          if (supply === "battery" && sets.onBattery !== null) setPowerOnBattery({ ...sets.onBattery, power: next });
          else setPower(next);
        }}
      />
    </>
  );
}

/** The power drawn now on the dial, where ORIGAMI does not set the TDP. */
function DrawnDial({ power }: { power: PowerReadings | null }) {
  const t = useMessages();
  const drawn = power?.packagePowerW ?? null;
  return (
    <Dial
      top={tdpTop(power)}
      value={drawn === null ? t.unknown : formatNumber(drawn, t.locale, 1)}
      unit={t.units.watts}
      label={t.power.now}
      fill={{ watts: drawn ?? 0, kind: "drawn" }}
    />
  );
}

interface PowerCardProps {
  power: Power;
  /** The general settings while a game's own are shown, to tag what the game sets otherwise. */
  general: Power | null;
  onChange: (power: Power) => void;
}

interface TdpCardProps extends PowerCardProps {
  highest: number;
  /** The firmware's top, where the scale ends. */
  top: number;
  /** null where the battery takes no more than 25 W anyway: no switch then. */
  batteryHighTdp: boolean | null;
  drawn: number | null;
  status: DialStatus | null;
}

/**
 * The sustained limit in one card: the dial with the title and the power drawn beside it, then the
 * scale up to its top and the presets, as the saturation. The dial shows the scale's ends; under the
 * presets the switch that unlocks the top of the scale on the battery, next to the lock it opens. It
 * is one for the general settings and every game.
 */
function TdpCard({ power, general, highest, top, batteryHighTdp, drawn, status, onChange }: TdpCardProps) {
  const t = useMessages();
  const tdp = Math.min(power.tdp, highest);
  const preset = presetOf(tdp);
  const watts = (value: number) => withUnit(String(value), t.units.watts);
  return (
    <Card>
      <div className="og-tdp">
        <DialFace
          value={String(tdp)}
          unit={t.units.watts}
          label={general === null ? t.power.limit : t.power.gameLimit}
          fill={{ watts: tdp, kind: "on" }}
          top={top}
          locked={highest < top ? highest : undefined}
        />
        <div className="og-tdp__side">
          <CardTitles
            title={t.power.tdp}
            badge={general !== null && general.tdp !== power.tdp ? t.power.differs(String(general.tdp)) : undefined}
            subtitle={t.power.tdpSub}
          />
          {drawn !== null && <DialReadout now={{ label: t.power.now, value: formatWatts(drawn, t) }} status={status} />}
        </div>
      </div>
      <Slider
        label={t.power.tdp}
        value={tdp}
        min={MIN_TDP}
        max={highest}
        step={TDP_STEP}
        track={filledTrack(tdp, MIN_TDP, highest)}
        thumb="var(--og-accent)"
        lessLabel={t.actions.less}
        moreLabel={t.actions.more}
        onChange={(tdp) => {
          onChange({ ...power, tdp });
        }}
      />
      <ChoiceGroup
        label={t.power.tdp}
        choices={TDP_PRESETS.map((choice) => ({
          value: choice.id,
          label: t.power.presets[choice.id],
          detail: watts(choice.watts),
        }))}
        value={preset?.id}
        action={t.actions.select}
        onChange={(id) => {
          const choice = TDP_PRESETS.find((candidate) => candidate.id === id);
          if (choice !== undefined) onChange({ ...power, tdp: choice.watts });
        }}
        custom={{
          label: t.power.presets.custom,
          detail: preset === undefined ? watts(tdp) : "+",
          selected: preset === undefined,
        }}
      />
      {batteryHighTdp !== null && (
        <>
          <span className="og-card__divider" aria-hidden="true" />
          <SwitchLine
            title={t.power.batteryHigh}
            subtitle={batteryHighTdp ? t.power.batteryHighOn : t.power.batteryHighOff}
            value={batteryHighTdp}
            action={t.actions.toggle}
            onChange={(on) => void updateSettings({ batteryHighTdp: on })}
          />
        </>
      )}
    </Card>
  );
}

/** Short boosts over the TDP: the switch in the head, the three limits inside while it is on. */
function HeadroomCard({ power, general, limits, onChange }: PowerCardProps & { limits: Limits }) {
  const t = useMessages();
  return (
    <Card
      title={t.power.headroom}
      badge={general !== null && general.headroom !== power.headroom ? t.power.differs() : undefined}
      subtitle={power.headroom ? t.power.headroomOn : t.power.headroomOff}
      toggle={{
        value: power.headroom,
        action: t.actions.toggle,
        onChange: (headroom) => {
          onChange({ ...power, headroom });
        },
      }}
    >
      <div className="og-limits">
        {(["spl", "sppt", "fppt"] as const).map((key) => (
          <span key={key} className="og-limit">
            <span className={key === "spl" ? "og-limit__value" : "og-limit__value og-limit__value--boost"}>
              {withUnit(String(limits[key]), t.units.watts)}
            </span>
            <span className="og-limit__code">{key.toUpperCase()}</span>
            <span className="og-limit__label">{t.power.limits[key]}</span>
          </span>
        ))}
      </div>
    </Card>
  );
}

interface BoostCardProps extends PowerCardProps {
  readings: PowerReadings | null;
  cpu: CpuRange | null;
}

/** No cap: each core runs up to its own top. */
const NO_CAP = "max";

/**
 * The CPU boost as chosen, or as it is until the user chooses. On, the card has the frequency the
 * cores are capped at: the whole top of the boost is hot, and a part of it is often enough. Where the
 * CPU does not tell its range there is no cap to offer, and the boost is a row with its switch alone.
 */
function BoostCard({ power, general, readings, cpu, onChange }: BoostCardProps) {
  const t = useMessages();
  const boost = power.cpuBoost ?? readings?.cpuBoost ?? false;
  const caps = capChoices(cpu);
  const differs =
    general !== null && (general.cpuBoost !== power.cpuBoost || (boost && general.cpuMaxMhz !== power.cpuMaxMhz));
  const badge = differs ? t.power.differs() : undefined;
  const subtitle = boost ? t.power.cpuBoostOn : t.power.cpuBoostOff;
  const toggle = (cpuBoost: boolean) => {
    onChange({ ...power, cpuBoost });
  };
  if (cpu === null || caps.length === 0) {
    return (
      <ToggleRow
        title={t.power.cpuBoost}
        badge={badge}
        subtitle={subtitle}
        value={boost}
        action={t.actions.toggle}
        onChange={toggle}
      />
    );
  }
  const gigahertz = (mhz: number) => formatNumber(mhz / 1000, t.locale, 1);
  return (
    <Card
      title={t.power.cpuBoost}
      badge={badge}
      subtitle={subtitle}
      toggle={{ value: boost, action: t.actions.toggle, onChange: toggle }}
    >
      <span className="og-card__label">{t.power.cpuCap}</span>
      <ChoiceGroup
        label={t.power.cpuCap}
        choices={[
          ...caps.map((mhz) => ({ value: String(mhz), label: gigahertz(mhz), detail: t.units.gigahertz })),
          { value: NO_CAP, label: t.power.cpuCapMax, detail: gigahertz(cpu.topMhz) },
        ]}
        value={power.cpuMaxMhz === null ? NO_CAP : String(power.cpuMaxMhz)}
        action={t.actions.select}
        onChange={(value) => {
          // A cap is for the boost ORIGAMI holds: choosing one chooses the boost too.
          onChange({ ...power, cpuBoost: true, cpuMaxMhz: value === NO_CAP ? null : Number(value) });
        }}
      />
    </Card>
  );
}

/** In place of the boost switch: another plugin holds the boost and its cap, and ORIGAMI the TDP. */
function BoostOwnedBy({ owner }: { owner: string }) {
  const t = useMessages();
  return (
    <OwnedBy section={t.power.cpuBoost} title={t.power.boostOwnedBy(owner)} text={t.power.boostOwnedText(owner)} />
  );
}

/** Steam's TDP slider is on but does nothing while ORIGAMI keeps the TDP; the way to switch it off. */
function SteamSliderPlate() {
  const t = useMessages();
  return (
    <>
      <Alert title={t.power.steamSlider}>{t.power.steamSliderText}</Alert>
      <Pressable
        className="og-button"
        action={t.actions.open}
        sound={UISound.Press}
        onPress={() => {
          mainWindow().MenuStore.OpenQuickAccessMenu(steamTab(QuickAccessTab.Performance));
        }}
      >
        {t.power.openPerformance}
      </Pressable>
    </>
  );
}

/** The charge and the capacity; on the battery, a second line: how long it lasts and what it loses. */
function BatteryLine({ battery }: { battery: BatteryTelemetry }) {
  const t = useMessages();
  const texts = batteryTexts(battery, t);
  return (
    <div className="og-battery">
      <div className="og-battery__row">
        <span>
          {t.power.battery} <b>{texts.percent}</b>
          {texts.charging && ` · ${t.power.charging}`}
        </span>
        {texts.capacity !== null && (
          <span>
            {t.power.capacity} <b>{texts.capacity}</b>
          </span>
        )}
      </div>
      {texts.left !== null && (
        <div className="og-battery__row">
          <span>
            <b>{texts.left.time}</b> {texts.left.until}
          </span>
          {texts.drain !== null && (
            <span>
              {t.power.drain} <b>{texts.drain}</b>
            </span>
          )}
        </div>
      )}
    </div>
  );
}
