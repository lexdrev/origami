// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { Focusable, GamepadButton, type GamepadEvent } from "@decky/ui";
import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";

import type { BlockChoice, Monitoring, MonitoringBlock, MonitoringExtra } from "../backend";
import { useMessages, type Messages } from "../i18n";
import {
  allBlocks,
  BACKGROUNDS,
  EXTRAS,
  FIRST_MONITORING,
  hasOwnSet,
  lineOf,
  MONITORING_SETS,
  moved,
  setOf,
  shownBlocks,
  SIZES,
  withExtra,
  withOwnBlocks,
  withSet,
  withShown,
} from "../monitoring";
import { back, navigate } from "../navigation";
import {
  hideMonitoring,
  MONITORING_LEVEL,
  OVERLAY_LEVELS,
  overlayLevel,
  readOverlayLevel,
  showMonitoring,
} from "../overlay";
import { UISound } from "../sounds";
import { conflicts, monitoringState, refreshConflicts, refreshMonitoring, setMonitoring, settings } from "../state";
import { useStore } from "../store";
import { usePoll } from "../usePoll";
import { Card, Header, Screen } from "../ui/blocks";
import { ChoiceGroup, NavRow, Pressable } from "../ui/controls";
import { CheckIcon, DownIcon, GripIcon, OverlayIcon, UpIcon } from "../ui/icons";
import { Monitor, PinnedMonitor } from "../ui/monitor";
import { ROWS, scrollToMiddle } from "../ui/scrollTop";
import { LoadFailed } from "./LoadFailed";
import { OwnedBy } from "./OwnedBy";

/** Steam's slider, a button and a game's profile change the level while the screen is open. */
const LEVEL_POLL_INTERVAL_MS = 1000;

/** The Overlay screen: the user's own monitoring in place of level 2 of Steam's overlay. */
export function OverlayScreen() {
  const t = useMessages();
  const current = useStore(settings);
  const owners = useStore(conflicts);
  const users = useStore(monitoringState);

  useEffect(() => {
    void refreshConflicts();
    void refreshMonitoring();
  }, []);
  usePoll(readOverlayLevel, LEVEL_POLL_INTERVAL_MS);

  const owner = owners.status === "ready" ? owners.value.monitoring : null;
  return (
    <Screen onBack={back}>
      <Header onBack={back} title={t.monitoring.title} icon={<OverlayIcon />} />
      <LoadFailed loads={[current, owners]} />
      {current.status === "ready" &&
        owners.status === "ready" &&
        (owner !== null ? (
          <OwnedBy title={t.monitoring.ownedBy(owner)} text={t.monitoring.ownedText(owner)} />
        ) : (
          <MonitoringCard
            saved={current.value.monitoring}
            found={users.status === "ready" ? users.value.found : null}
            failed={users.status === "ready" && users.value.failed}
          />
        ))}
    </Screen>
  );
}

interface MonitoringCardProps {
  /** Null until the user first switches it on. */
  saved: Monitoring | null;
  /** A level 2 the user has made without ORIGAMI, which the first switching on starts from. */
  found: Monitoring | null;
  /** The overlay's file did not take the last change. */
  failed: boolean;
}

function MonitoringCard({ saved, found, failed }: MonitoringCardProps) {
  const t = useMessages();
  const level = useStore(overlayLevel);
  const monitoring = saved ?? found ?? FIRST_MONITORING;
  const on = saved?.enabled === true;
  const users = saved === null && found !== null;
  const change = (changes: Partial<Monitoring>) => {
    setMonitoring({ ...monitoring, ...changes });
  };
  const elsewhere = level !== null && level !== MONITORING_LEVEL;
  const state = on ? levelText(level, t) : users ? t.monitoring.found : t.monitoring.off;
  const blocks = shownBlocks(monitoring.blocks);
  return (
    <Card
      title={t.monitoring.card}
      subtitle={failed ? t.monitoring.failed : state}
      failed={failed}
      toggle={{
        value: on,
        action: t.actions.toggle,
        onChange: (enabled) => {
          if (enabled) showMonitoring();
          else hideMonitoring();
          change({ enabled });
        },
      }}
      offNote={users ? t.monitoring.foundNote : saved === null ? t.monitoring.offNote : undefined}
    >
      {elsewhere && (
        <Pressable className="og-button" action={t.actions.select} sound={UISound.Press} onPress={showMonitoring}>
          {t.monitoring.show}
        </Pressable>
      )}
      <Monitor monitoring={monitoring} />
      <span className="og-card__label">{t.monitoring.set}</span>
      <ChoiceGroup
        label={t.monitoring.set}
        choices={MONITORING_SETS.map((set) => ({ value: set, label: t.monitoring.sets[set] }))}
        value={setOf(monitoring.blocks)}
        action={t.actions.select}
        onChange={(set) => {
          // Nothing of the user's own yet: the list, where any change makes it.
          if (set === "own" && !hasOwnSet(monitoring)) navigate("overlayBlocks");
          else setMonitoring(withSet(monitoring, set));
        }}
      />
      <NavRow
        title={t.monitoring.blocks}
        count={blocks.length}
        subtitle={blocks.map(({ block }) => t.monitoring.names[block]).join(" · ")}
        action={t.actions.open}
        onPress={() => {
          navigate("overlayBlocks");
        }}
      />
      <span className="og-card__label">{t.monitoring.text}</span>
      <ChoiceGroup
        label={t.monitoring.text}
        choices={SIZES.map((size) => ({ value: String(size), label: t.monitoring.sizes[size], detail: String(size) }))}
        value={String(monitoring.size)}
        action={t.actions.select}
        onChange={(value) => {
          const size = SIZES.find((known) => String(known) === value);
          if (size !== undefined) change({ size });
        }}
      />
      <span className="og-card__label">{t.monitoring.background}</span>
      <ChoiceGroup
        label={t.monitoring.background}
        choices={BACKGROUNDS.map((percent) => ({
          value: String(percent),
          label: t.monitoring.backgrounds[percent],
          detail: `${percent}%`,
        }))}
        value={String(monitoring.background)}
        action={t.actions.select}
        onChange={(value) => {
          const background = BACKGROUNDS.find((known) => String(known) === value);
          if (background !== undefined) change({ background });
        }}
      />
      <span className="og-card__label">{t.monitoring.place}</span>
      <ChoiceGroup
        label={t.monitoring.place}
        choices={(["top", "bottom"] as const).map((place) => ({ value: place, label: t.monitoring.places[place] }))}
        value={monitoring.place}
        action={t.actions.select}
        onChange={(place) => {
          change({ place });
        }}
      />
    </Card>
  );
}

/** Where the monitoring shows now, by the level Steam is on; null while Steam has not told. */
function levelText(level: number | null, t: Messages): string {
  if (level === null) return t.monitoring.level;
  if (level === MONITORING_LEVEL) return t.monitoring.shown;
  // The levels stand as the slider counts them, from 0 for hidden.
  const number = OVERLAY_LEVELS.findIndex((known) => known === level);
  return number > 0 ? t.monitoring.otherLevel(number) : t.monitoring.hidden;
}

/** What the monitoring shows and in which order: every change makes the set the user's own. */
export function OverlayBlocksScreen() {
  const t = useMessages();
  const current = useStore(settings);
  const monitoring = current.status === "ready" ? (current.value.monitoring ?? FIRST_MONITORING) : null;
  return (
    <Screen onBack={back}>
      <Header onBack={back} title={t.monitoring.blocks} subtitle={t.monitoring.blocksSub} />
      <LoadFailed loads={[current]} />
      {monitoring !== null && (
        <>
          <PinnedMonitor monitoring={monitoring} />
          <Blocks
            blocks={allBlocks(monitoring.blocks)}
            onChange={(blocks) => {
              setMonitoring(withOwnBlocks(monitoring, blocks));
            }}
          />
        </>
      )}
    </Screen>
  );
}

interface BlocksProps {
  blocks: BlockChoice[];
  onChange: (blocks: BlockChoice[]) => void;
}

/**
 * The blocks in the order they stand in the line. X takes one, up and down move it, and A or B
 * leaves it there. The rows keep their places on the screen and the blocks change under them, so
 * the focus goes to the row the taken block comes to.
 */
function Blocks({ blocks, onChange }: BlocksProps) {
  const list = useRef<HTMLDivElement>(null);
  /** The row of the block being moved. */
  const [taken, setTaken] = useState<number | null>(null);

  useLayoutEffect(() => {
    if (taken === null) return;
    list.current?.children[taken]?.querySelector<HTMLElement>(".og-block__head")?.focus({ preventScroll: true });
  }, [taken]);

  const move = (row: number, step: -1 | 1) => {
    const to = row + step;
    if (to < 0 || to >= blocks.length) return;
    onChange(moved(blocks, row, step));
    setTaken(to);
  };
  return (
    <Focusable className={`og-blocks ${ROWS}`} {...scrollToMiddle} ref={list}>
      {blocks.map((choice, row) => (
        <BlockRow
          key={row}
          choice={choice}
          taken={taken === row}
          onTake={(on) => {
            setTaken(on ? row : null);
          }}
          onMove={(step) => {
            move(row, step);
          }}
          onShow={(on) => {
            onChange(withShown(blocks, choice.block, on));
          }}
          onExtra={(extra, on) => {
            onChange(withExtra(blocks, choice.block, extra, on));
          }}
        />
      ))}
    </Focusable>
  );
}

interface BlockRowProps {
  choice: BlockChoice;
  taken: boolean;
  onTake: (on: boolean) => void;
  onMove: (step: -1 | 1) => void;
  onShow: (on: boolean) => void;
  onExtra: (extra: MonitoringExtra, on: boolean) => void;
}

function BlockRow({ choice, taken, onTake, onMove, onShow, onExtra }: BlockRowProps) {
  const t = useMessages();
  const { block, shown, extras } = choice;
  const colour = lineOf([{ ...choice, shown: true }], FIRST_MONITORING.size).parts[0]?.columns[0]?.colour;
  const leave = () => {
    onTake(false);
  };
  // Steam moves the focus for the directions this answers false to; a taken block keeps it.
  const direct = (event: GamepadEvent): boolean => {
    const { button } = event.detail;
    if (button === GamepadButton.DIR_UP) onMove(-1);
    if (button === GamepadButton.DIR_DOWN) onMove(1);
    return true;
  };
  // Beside the row's own press, for the touch screen: the D-pad does not stop there.
  const tapped = (action: () => void) => (event: MouseEvent) => {
    event.stopPropagation();
    action();
  };
  const arrow = (step: -1 | 1) => (
    <div
      className="og-icon-button"
      role="button"
      aria-label={step < 0 ? t.qamTab.up : t.qamTab.down}
      onClick={tapped(() => {
        onMove(step);
      })}
    >
      {step < 0 ? <UpIcon /> : <DownIcon />}
    </div>
  );
  return (
    <div className={taken ? "og-block og-block--lifted" : "og-block"}>
      <Pressable
        className="og-block__head"
        action={taken ? t.monitoring.leave : t.actions.toggle}
        pressed={shown}
        sound={taken ? UISound.Press : shown ? UISound.ToggleOff : UISound.ToggleOn}
        onPress={() => {
          if (taken) leave();
          else onShow(!shown);
        }}
        secondary={{
          action: taken ? t.monitoring.leave : t.monitoring.move,
          onPress: () => {
            onTake(!taken);
          },
        }}
        {...(taken && { cancel: { action: t.monitoring.leave, onPress: leave }, onDirection: direct })}
      >
        <span
          className="og-block__grip"
          onClick={tapped(() => {
            onTake(!taken);
          })}
        >
          <GripIcon />
        </span>
        <span className="og-block__titles">
          <span className="og-block__name" style={shown ? { color: colour } : undefined}>
            {t.monitoring.names[block]}
          </span>
          <span className="og-block__about">{t.monitoring.about[block]}</span>
        </span>
        {taken ? (
          <span className="og-block__arrows">
            {arrow(-1)}
            {arrow(1)}
          </span>
        ) : (
          <span className={shown ? "og-check__box og-check__box--on" : "og-check__box"} aria-hidden="true">
            {shown && <CheckIcon />}
          </span>
        )}
      </Pressable>
      {shown && !taken && EXTRAS[block].length > 0 && (
        <Extras block={block} extras={extras} onChange={onExtra} />
      )}
    </div>
  );
}

interface ExtrasProps {
  block: MonitoringBlock;
  extras: readonly MonitoringExtra[];
  onChange: (extra: MonitoringExtra, on: boolean) => void;
}

/** The values a block adds to its main one. */
function Extras({ block, extras, onChange }: ExtrasProps) {
  const t = useMessages();
  return (
    <Focusable className="og-block__extras" flow-children="row" role="group" aria-label={t.monitoring.names[block]}>
      {EXTRAS[block].map((extra) => {
        const on = extras.includes(extra);
        return (
          <Pressable
            key={extra}
            className={on ? "og-extra og-extra--on" : "og-extra"}
            action={t.actions.toggle}
            pressed={on}
            sound={on ? UISound.ToggleOff : UISound.ToggleOn}
            onPress={() => {
              onChange(extra, !on);
            }}
          >
            {t.monitoring.extras[extra]}
          </Pressable>
        );
      })}
    </Focusable>
  );
}
