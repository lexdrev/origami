// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { Focusable } from "@decky/ui";
import { useEffect, useState } from "react";

import type { VideoMemory } from "../backend";
import { runningGame } from "../games";
import { useMessages } from "../i18n";
import { formatNumber, withUnit } from "../i18n/format";
import { UISound } from "../sounds";
import { refreshVideoMemory, setVideoMemory, videoMemory } from "../state";
import { useStore } from "../store";
import { Card } from "../ui/blocks";
import { filledTrack, Pressable, Slider } from "../ui/controls";
import { usePoll } from "../usePoll";
import { AUTO, fittedGb, gigabytes, memoryView, restartConsole } from "../vram";

const POLL_INTERVAL_MS = 2000;
/** How long the restart waits for its second press. */
const RESTART_WINDOW_MS = 4000;

/** The memory set apart for the graphics; nothing where ORIGAMI cannot set its size. */
export function VideoMemoryCard() {
  const state = useStore(videoMemory);
  usePoll(refreshVideoMemory, POLL_INTERVAL_MS);
  if (state.status !== "ready" || state.value === null) return null;
  return <MemoryCard memory={state.value} />;
}

/**
 * The size moves on the slider alone until it is applied, and the console takes it as it starts next.
 * What the system has left is counted at once, so a size is not picked blind.
 */
function MemoryCard({ memory }: { memory: VideoMemory }) {
  const t = useMessages();
  const texts = t.power.memory;
  const [picked, setPicked] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const view = memoryView(memory, picked);

  const number = (mb: number) => {
    const gb = gigabytes(mb);
    return formatNumber(gb, t.locale, Number.isInteger(gb) ? 0 : 1);
  };
  const size = (mb: number) => withUnit(number(mb), t.units.gb);
  const exact = (mb: number) => withUnit(formatNumber(gigabytes(mb), t.locale, 1), t.units.gb);
  const now = size(memory.nowMb);
  const stays = !view.changed && !view.waiting;
  const subtitle = view.changed ? texts.changed(now) : view.waiting ? texts.waiting : view.auto ? texts.autoSubtitle : texts.subtitle;
  const usedNote =
    view.borrowedMb > 0
      ? texts.borrowed(number(memory.nowMb), formatNumber(gigabytes(view.borrowedMb), t.locale, 1))
      : texts.reserved(now);
  const systemNote =
    view.systemMb === null
      ? texts.systemAuto
      : stays
        ? texts.systemOf(withUnit(String(fittedGb(memory)), t.units.gb))
        : texts.systemThen(exact(view.systemNowMb));

  return (
    <Card
      title={texts.title}
      subtitle={subtitle}
      aside={
        <span className="og-card__value">{view.auto || view.shownMb === null ? texts.auto : size(view.shownMb)}</span>
      }
    >
      <div className="og-limits og-limits--two">
        <Amount label={texts.used} value={exact(memory.usedMb)} note={usedNote} />
        <Amount
          label={texts.system}
          value={view.systemMb === null ? t.unknown : exact(view.systemMb)}
          note={systemNote}
        />
      </div>
      <Slider
        label={texts.title}
        value={view.position}
        min={AUTO}
        max={memory.topGb}
        step={1}
        track={filledTrack(view.position, AUTO, memory.topGb)}
        thumb="var(--og-accent)"
        lessLabel={t.actions.less}
        moreLabel={t.actions.more}
        onChange={(position) => {
          if (!busy) setPicked(position);
        }}
      />
      <div className="og-slider-ends" aria-hidden="true">
        <span>{texts.auto}</span>
        <span>{withUnit(String(memory.topGb), t.units.gb)}</span>
      </div>
      {view.tight && <span className="og-card__text">{texts.tight}</span>}
      {view.changed && (
        <Focusable className="og-actions" flow-children="row">
          <Pressable
            className="og-button"
            action={texts.cancel}
            sound={UISound.Press}
            disabled={busy}
            onPress={() => {
              setPicked(null);
            }}
          >
            {texts.cancel}
          </Pressable>
          <Pressable
            className="og-button og-button--primary"
            action={texts.apply}
            sound={UISound.Press}
            disabled={busy}
            onPress={() => {
              setBusy(true);
              void setVideoMemory(view.position).then((written) => {
                setBusy(false);
                if (written) setPicked(null);
              });
            }}
          >
            {texts.apply}
          </Pressable>
        </Focusable>
      )}
      {view.waiting && <RestartButton />}
    </Card>
  );
}

/** One of the two amounts over the slider. */
function Amount({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <span className="og-limit">
      <span className="og-limit__label">{label}</span>
      <span className="og-limit__value">{value}</span>
      <span className="og-limit__label">{note}</span>
    </span>
  );
}

/** Restarts the console on the second press; a running game is closed by the user first. */
function RestartButton() {
  const t = useMessages();
  const texts = t.power.memory;
  const gameRuns = useStore(runningGame) !== null;
  const [asked, setAsked] = useState(false);

  useEffect(() => {
    if (!asked) return undefined;
    const timer = setTimeout(() => {
      setAsked(false);
    }, RESTART_WINDOW_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [asked]);

  return (
    <>
      <span className="og-card__text">{texts.firstStart}</span>
      {gameRuns && <span className="og-card__hint">{texts.restartGame}</span>}
      <Pressable
        className="og-button"
        action={texts.restart}
        sound={UISound.Press}
        disabled={gameRuns}
        onPress={() => {
          if (asked) restartConsole();
          else setAsked(true);
        }}
      >
        {asked ? texts.restartAgain : texts.restart}
      </Pressable>
    </>
  );
}
