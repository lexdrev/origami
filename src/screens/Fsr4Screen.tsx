// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { useCallback, useEffect, useMemo, useState } from "react";

import { backend, type Fetch, type Fsr4Game, type Fsr4State, type ProtonBuild } from "../backend";
import {
  AMD_GAMES_PAGE,
  buildNeed,
  buildTitle,
  fetchedPart,
  gameRow,
  gigabytes,
  isNewer,
  libraryFailure,
  megabyteCount,
  megabytes,
  spareBuilds,
  unpackedSize,
  waitingBuild,
  type BuildNeed,
  type GameSetup,
} from "../fsr4";
import {
  askLatestBuild,
  gameSetups,
  latestBuild,
  moveToNewest,
  ownGames,
  restartSteam,
  setMark,
  turnOff,
  turnOn,
} from "../fsr4Steam";
import { runningGame } from "../games";
import { useMessages } from "../i18n";
import { back } from "../navigation";
import { UISound } from "../sounds";
import { steamName } from "../steamApps";
import { actionError, fsr4State, refreshFsr4, scanFsr4, settings, updateSettings } from "../state";
import { errorMessage, useStore } from "../store";
import { usePoll } from "../usePoll";
import { Alert, Card, Header, Screen, SectionLabel } from "../ui/blocks";
import { NavRow, Pressable, Switch, ToggleRow } from "../ui/controls";
import { CheckIcon } from "../ui/icons";
import { openPage } from "../webPage";

/** A download moves and games start while the screen is open. */
const POLL_INTERVAL_MS = 2000;

/** The FSR 4 screen: what the games need for it, and the games it can be switched on in. */
export function Fsr4Screen() {
  const t = useMessages();
  const state = useStore(fsr4State);

  // Games and Proton builds come and go between visits, so they are looked for as the screen opens.
  useEffect(() => {
    void scanFsr4();
  }, []);
  usePoll(refreshFsr4, POLL_INTERVAL_MS);

  return (
    <Screen onBack={back}>
      <Header onBack={back} title={t.fsr4.title} subtitle={t.fsr4.subtitle} />
      <p className="og-note">{t.fsr4.intro}</p>
      {state.status === "failed" && <Alert title={t.errors.backend}>{state.error}</Alert>}
      {state.status === "ready" && <Found state={state.value} />}
    </Screen>
  );
}

function Found({ state }: { state: Fsr4State }) {
  const t = useMessages();
  const current = useStore(settings);
  const running = useStore(runningGame);
  const [setups, setSetups] = useState<Record<number, GameSetup | null>>({});
  const [busy, setBusy] = useState(false);
  const found = state.games;
  const games = useMemo(() => (found === null ? null : ownGames(found)), [found]);
  // The builds are looked for with the games: before the first look since ORIGAMI started none is known,
  // and the cards would offer to fetch a build that is there and ask GitHub of it unbidden.
  const looked = games !== null;
  const listed = (games ?? []).map((game) => game.appId).join(",");

  // Steam tells of each game's launch options and Proton build; asked again after every switch.
  const readSetups = useCallback(() => gameSetups(listed === "" ? [] : listed.split(",").map(Number)), [listed]);
  useEffect(() => {
    let current = true;
    void readSetups().then((read) => {
      if (current) setSetups(read);
    });
    return () => {
      current = false;
    };
  }, [readSetups]);

  const need = buildNeed(state.builds);
  const ready = need.kind === "ready" && state.library;
  const newest = need.kind === "ready" ? need.build.name : null;
  // After an update of GE-Proton the games ORIGAMI had put on the older build go over to the newest.
  useEffect(() => {
    const shown = fsr4State.get();
    if (newest === null || shown.status !== "ready") return;
    void moveToNewest(shown.value).then((moved) => {
      if (moved === 0) return;
      void readSetups().then(setSetups);
      // Which builds the games run is read as the builds are looked for.
      void scanFsr4();
    });
  }, [newest, readSetups]);
  const mark = current.status === "ready" && current.value.fsr4Mark;
  // One switch at a time: each waits for Steam to take it.
  const act = (change: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    change()
      .then(() => {
        actionError.set(null);
      })
      .catch((error: unknown) => {
        actionError.set(errorMessage(error));
      })
      .finally(() => {
        void Promise.all([readSetups().then(setSetups), refreshFsr4()]).finally(() => {
          setBusy(false);
        });
      });
  };

  return (
    <>
      {looked && <BuildCard need={need} fetch={state.buildFetch} gameRuns={running !== null} />}
      {looked && !state.library && <LibraryCard fetch={state.libraryFetch} size={state.librarySize} />}
      {looked && (need.kind === "ready" || state.library) && (
        <div className="og-checks">
          {need.kind === "ready" && <Check>{buildTitle(need.build.name)}</Check>}
          {state.library && <Check>{t.fsr4.library.ready}</Check>}
        </div>
      )}
      {!looked && <p className="og-note">{t.fsr4.searching}</p>}
      {games !== null && games.length === 0 && (
        <>
          <p className="og-note">{t.fsr4.noGames}</p>
          <AmdPageRow />
        </>
      )}
      {games !== null && games.length > 0 && (
        <>
          <SectionLabel>
            {t.fsr4.games}
            <span className="og-row__count">{games.length}</span>
          </SectionLabel>
          <span className="og-card__hint">{t.fsr4.gamesHint}</span>
          <span className="og-card__hint">{t.fsr4.gamesWhich}</span>
          <AmdPageRow />
          {games.map((game) => (
            <GameLine
              key={game.appId}
              game={game}
              state={state}
              setup={setups[game.appId] ?? null}
              ready={ready && !busy}
              onChange={(on) => {
                act(() => (on ? turnOn(game.appId, state, mark) : turnOff(game.appId, state)));
              }}
            />
          ))}
          <span className="og-divider" aria-hidden="true" />
          <SectionLabel>{t.fsr4.check}</SectionLabel>
          <Pressable
            className="og-plain-switch"
            action={t.actions.toggle}
            pressed={mark}
            sound={mark ? UISound.ToggleOff : UISound.ToggleOn}
            disabled={!ready || busy}
            onPress={() => {
              act(async () => {
                await setMark(state, !mark);
                if (!(await updateSettings({ fsr4Mark: !mark }))) throw new Error(actionError.get() ?? "");
              });
            }}
          >
            <span className="og-plain-switch__text">{t.fsr4.mark}</span>
            <Switch on={mark} />
          </Pressable>
          {mark && <span className="og-card__hint">{t.fsr4.markNote}</span>}
        </>
      )}
      {need.kind === "ready" && (
        <>
          <span className="og-divider" aria-hidden="true" />
          <BuildUpdate state={state} gameRuns={running !== null} busy={busy} act={act} />
        </>
      )}
    </>
  );
}

/** Opens AMD's list of the games FSR 4 works in: a game off the list may fit too, by its files. */
function AmdPageRow() {
  const t = useMessages();
  return (
    <NavRow
      title={t.fsr4.amdPage}
      subtitle={t.fsr4.amdPageSub}
      action={t.actions.open}
      onPress={() => {
        openPage(AMD_GAMES_PAGE);
      }}
    />
  );
}

function Check({ children }: { children: string }) {
  return (
    <span className="og-checks__line">
      <CheckIcon />
      {children}
    </span>
  );
}

interface GameLineProps {
  game: Fsr4Game;
  state: Fsr4State;
  setup: GameSetup | null;
  /** FSR 4 has all it needs, and no other switch is on its way. */
  ready: boolean;
  onChange: (on: boolean) => void;
}

/** A game with its switch; a game whose launch options set FSR 4 themselves has none. */
function GameLine({ game, state, setup, ready, onChange }: GameLineProps) {
  const t = useMessages();
  const run = state.running.find((item) => item.appId === game.appId)?.run ?? null;
  const { status, on } = gameRow(setup, state.libraryPath, run);
  const tool = buildTitle(setup?.toolTitle ?? "");
  // As the library shows the game, in the language of Steam; the name of its files while Steam has none.
  const name = steamName(game.appId) ?? game.name;
  const texts = t.fsr4.status;
  const subtitle = status === "off" ? texts.off(tool) : status === "starts" ? texts.starts(tool) : texts[status];
  if (status === "owned") {
    return (
      <div className="og-row">
        <span className="og-row__title">{name}</span>
        <span className="og-row__sub">{subtitle}</span>
        <span className="og-row__note">{t.fsr4.ownedNote}</span>
      </div>
    );
  }
  // The game picks its upscaler in its own menu, which may still call FSR 4 by the name FSR 3.
  const pick = status === "works" || status === "other";
  const note = pick ? t.fsr4.pickNote : game.anticheat ? t.fsr4.anticheat : undefined;
  return (
    <ToggleRow
      title={name}
      subtitle={subtitle}
      note={note}
      live={status === "works"}
      value={on}
      action={t.actions.toggle}
      // A game that has FSR 4 can always give it up, whatever is missing by now.
      disabled={!ready && !on}
      onChange={onChange}
    />
  );
}

interface BuildCardProps {
  need: BuildNeed;
  fetch: Fetch;
  gameRuns: boolean;
}

/**
 * GE-Proton while no build here picks the model: its latest release with the size of the download,
 * the download and the unpacking, and then the restart Steam needs to learn of the build.
 */
function BuildCard({ need, fetch, gameRuns }: BuildCardProps) {
  const t = useMessages();
  const latest = useStore(latestBuild);
  const missing = need.kind === "missing";
  const idle = fetch.step === "idle" || fetch.step === "failed";

  // The button names the release and its size, so GitHub is asked as the card shows.
  useEffect(() => {
    if (missing && idle && latest.status === "idle") void askLatestBuild();
  }, [missing, idle, latest.status]);

  if (need.kind === "ready") return null;
  const texts = t.fsr4.build;
  if (need.kind === "restart") {
    return (
      <Card title={texts.title} subtitle={texts.installed(buildTitle(need.build.name))} offer>
        <span className="og-card__divider" aria-hidden="true" />
        <span className="og-card__text">{texts.restartText}</span>
        {gameRuns && <span className="og-card__hint">{texts.restartGame}</span>}
        <Pressable
          className="og-button"
          action={texts.restart}
          sound={UISound.Press}
          disabled={gameRuns}
          onPress={restartSteam}
        >
          {texts.restart}
        </Pressable>
      </Card>
    );
  }
  const release = latest.status === "known" ? latest.release : null;
  const unknown = latest.status === "failed";
  const size = release === null ? fetch.size : release.size;
  const subtitle =
    fetch.step === "loading"
      ? texts.loading(megabyteCount(fetch.came, t), megabytes(fetch.size, t))
      : fetch.step === "unpacking"
        ? texts.unpacking
        : fetch.step === "failed" && fetch.failure !== null
          ? texts.failed[fetch.failure]
          : unknown
            ? texts.unknown
            : latest.status === "known"
              ? texts.missing
              : texts.asking;
  return (
    <Card title={texts.title} subtitle={subtitle} failed={fetch.step === "failed" || (idle && unknown)}>
      <span className="og-card__divider" aria-hidden="true" />
      <span className="og-card__text">{texts.text}</span>
      {size > 0 && <span className="og-card__hint">{texts.disk(unpackedSize(size, t))}</span>}
      {!idle && <Bar part={fetchedPart(fetch)} />}
      {idle && release !== null && (
        <Pressable
          className="og-button"
          action={t.actions.select}
          sound={UISound.Press}
          onPress={() => {
            void backend.fetchFsr4Build(release).then(refreshFsr4);
          }}
        >
          {fetch.step === "failed"
            ? texts.again(megabytes(release.size, t))
            : texts.fetch(buildTitle(release.name), megabytes(release.size, t))}
        </Pressable>
      )}
      {idle && unknown && (
        <Pressable
          className="og-button"
          action={t.actions.select}
          sound={UISound.Press}
          onPress={() => {
            void askLatestBuild();
          }}
        >
          {texts.ask}
        </Pressable>
      )}
    </Card>
  );
}

interface BuildUpdateProps {
  state: Fsr4State;
  gameRuns: boolean;
  busy: boolean;
  act: (change: () => Promise<void>) => void;
}

/**
 * GE-Proton once a build is there: asking GitHub for a newer release, fetching it, the restart Steam
 * needs to learn of it, and removing the older build that no game runs any more. One button keeps
 * its place while its words follow the steps, as Steam cannot move the focus to a new button.
 */
function BuildUpdate({ state, gameRuns, busy, act }: BuildUpdateProps) {
  const t = useMessages();
  const texts = t.fsr4.build;
  const latest = useStore(latestBuild);
  const need = buildNeed(state.builds);
  if (need.kind !== "ready") return null;
  const fetch = state.buildFetch;
  const waiting = waitingBuild(state.builds);
  const offered = latest.status === "known" && isNewer(latest.release, state.builds) ? latest.release : null;
  const loading = fetch.step === "loading" || fetch.step === "unpacking";
  const failed = fetch.step === "failed" && fetch.failure !== null && offered !== null;
  const have = buildTitle(need.build.name);

  let subtitle = latest.status === "known" ? texts.latest(have) : texts.installed(have);
  let step: { label: string; disabled: boolean; press: () => void } | null = {
    label: latest.status === "failed" ? texts.ask : texts.check,
    disabled: latest.status === "asking",
    press: () => void askLatestBuild(),
  };
  if (latest.status === "asking") subtitle = texts.asking;
  if (latest.status === "failed") subtitle = texts.unknown;
  if (offered !== null) {
    const size = megabytes(offered.size, t);
    subtitle = failed && fetch.failure !== null ? texts.failed[fetch.failure] : texts.newer(buildTitle(offered.name));
    step = {
      label: failed ? texts.again(size) : texts.fetch(buildTitle(offered.name), size),
      disabled: false,
      press: () => void backend.fetchFsr4Build(offered).then(refreshFsr4),
    };
  }
  if (loading) {
    subtitle =
      fetch.step === "unpacking"
        ? texts.unpacking
        : texts.loading(megabyteCount(fetch.came, t), megabytes(fetch.size, t));
    step = null;
  }
  if (waiting !== null) {
    subtitle = texts.installed(buildTitle(waiting.name));
    step = { label: texts.restart, disabled: gameRuns, press: restartSteam };
  }
  const offers = waiting !== null || (offered !== null && !failed && !loading);
  const wrong = waiting === null && !loading && (failed || (offered === null && latest.status === "failed"));

  return (
    <Card title={texts.title} subtitle={subtitle} offer={offers} failed={wrong}>
      {(waiting !== null || offered !== null || loading) && (
        <span className="og-card__divider" aria-hidden="true" />
      )}
      {waiting !== null && <span className="og-card__text">{texts.restartText}</span>}
      {waiting !== null && gameRuns && <span className="og-card__hint">{texts.restartGame}</span>}
      {waiting === null && (offered !== null || loading) && (
        <>
          <span className="og-card__text">{texts.updateText}</span>
          <span className="og-card__hint">{texts.disk(unpackedSize(offered?.size ?? fetch.size, t))}</span>
        </>
      )}
      {step === null ? (
        <Bar part={fetchedPart(fetch)} />
      ) : (
        <Pressable
          className="og-button"
          action={t.actions.select}
          sound={UISound.Press}
          disabled={step.disabled}
          onPress={step.press}
        >
          {step.label}
        </Pressable>
      )}
      {spareBuilds(state.builds).map((build) => (
        <SpareBuild key={build.name} build={build} blocked={gameRuns || busy} gameRuns={gameRuns} act={act} />
      ))}
    </Card>
  );
}

interface SpareBuildProps {
  build: ProtonBuild;
  blocked: boolean;
  gameRuns: boolean;
  act: (change: () => Promise<void>) => void;
}

/** An older build ORIGAMI unpacked that no game runs any more, with the button that removes it. */
function SpareBuild({ build, blocked, gameRuns, act }: SpareBuildProps) {
  const t = useMessages();
  const texts = t.fsr4.build;
  const name = buildTitle(build.name);
  return (
    <>
      <span className="og-card__divider" aria-hidden="true" />
      <span className="og-card__text">{texts.spare(name)}</span>
      {gameRuns && <span className="og-card__hint">{texts.restartGame}</span>}
      <Pressable
        className="og-button"
        action={t.actions.select}
        sound={UISound.Press}
        disabled={blocked}
        onPress={() => {
          act(() => backend.removeFsr4Build(build.name));
        }}
      >
        {texts.remove(name, gigabytes(build.size, t))}
      </Pressable>
    </>
  );
}

/** AMD's library while it is not on the disk: what it is, where it comes from and how much it weighs. */
function LibraryCard({ fetch, size }: { fetch: Fetch; size: number }) {
  const t = useMessages();
  const texts = t.fsr4.library;
  const subtitle =
    fetch.step === "loading"
      ? texts.loading(megabyteCount(fetch.came, t), megabytes(fetch.size, t))
      : fetch.step === "failed"
        ? texts.failed[libraryFailure(fetch.failure)]
        : texts.missing;
  return (
    <Card title={texts.title} subtitle={subtitle} failed={fetch.step === "failed"}>
      <span className="og-card__divider" aria-hidden="true" />
      <span className="og-card__text">{texts.text}</span>
      <span className="og-card__hint">{texts.disk(megabytes(size, t))}</span>
      {fetch.step === "loading" ? (
        <Bar part={fetchedPart(fetch)} />
      ) : (
        <Pressable
          className="og-button"
          action={t.actions.select}
          sound={UISound.Press}
          onPress={() => {
            void backend.fetchFsr4Library().then(refreshFsr4);
          }}
        >
          {fetch.step === "failed" ? texts.again(megabytes(fetch.size, t)) : texts.fetch(megabytes(fetch.size, t))}
        </Pressable>
      )}
    </Card>
  );
}

function Bar({ part }: { part: number }) {
  return (
    <div className="og-progress" aria-hidden="true">
      <div className="og-progress__done" style={{ width: `${Math.round(part * 100)}%` }} />
    </div>
  );
}
