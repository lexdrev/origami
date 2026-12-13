// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Fsr4State, ProtonBuild } from "./backend";
import { hasFsr4, LATEST_BUILD, withFsr4, type SetupDetails } from "./fsr4";
import {
  askLatestBuild,
  gameSetups,
  latestBuild,
  moveToNewest,
  ownGames,
  restartSteam,
  setMark,
  turnOff,
  turnOffEverywhere,
  turnOn,
} from "./fsr4Steam";

const LIBRARY = "/home/deck/homebrew/data/Origami/fsr4/amdxcffx64.dll";
const BUILD = "GE-Proton11-16-x86_64";
const GAME = 1817070;
const OTHER = 2420110;

// The backend, which Decky reaches only inside Steam: it keeps the games it is told of. What it and
// Steam are asked to do goes into one list, in the order it was asked.
const fake = vi.hoisted(() => {
  const state: { calls: string[]; enabled: { appId: number; tool: string | null }[] } = { calls: [], enabled: [] };
  return state;
});

const build = (name: string, seen = true): ProtonBuild => ({
  name,
  title: name,
  seen,
  own: false,
  used: false,
  size: 0,
});

function state(more: Partial<Fsr4State> = {}): Fsr4State {
  const idle = { step: "idle", came: 0, size: 0, failure: null } as const;
  return {
    games: [
      { appId: GAME, name: "Marvel's Spider-Man Remastered", anticheat: false },
      { appId: OTHER, name: "Horizon Forbidden West", anticheat: false },
    ],
    builds: [build(BUILD)],
    library: true,
    libraryPath: LIBRARY,
    librarySize: 85_684_104,
    enabled: fake.enabled,
    running: [],
    libraryFetch: idle,
    buildFetch: idle,
    ...more,
  };
}

vi.mock("./backend", () => ({
  backend: {
    fsr4Enabled: (appId: number, tool: string | null) => {
      fake.calls.push(`backend: on in ${appId}, had ${tool}`);
      fake.enabled.push({ appId, tool });
      return Promise.resolve();
    },
    fsr4Disabled: (appId: number) => {
      fake.calls.push(`backend: off in ${appId}`);
      fake.enabled = fake.enabled.filter((game) => game.appId !== appId);
      return Promise.resolve();
    },
    getFsr4: () => Promise.resolve(state()),
  },
}));

const STEAMS_OWN = {
  strCompatToolName: "proton_11",
  strCompatToolDisplayName: "Proton 11.0-3",
  nCompatToolPriority: 85,
};
/** Steam gives its shortcuts to non-Steam games ids from here up. */
const FIRST_SHORTCUT = 2 ** 31;

/** Steam with the given games; `deaf` takes no change, as Steam does for a build it does not know. */
function steam(games: Record<number, SetupDetails>, deaf: "tool" | "all" | null = null) {
  const watchers = new Map<number, Set<(details: SetupDetails) => void>>();
  const change = (appId: number, changed: Partial<SetupDetails>) => {
    const details = games[appId];
    if (details === undefined) return;
    const next = { ...details, ...changed };
    games[appId] = next;
    watchers.get(appId)?.forEach((tell) => {
      tell(next);
    });
  };
  vi.stubGlobal("window", {
    SteamClient: {
      User: {
        StartRestart: (force: boolean) => {
          fake.calls.push(`steam: restart, forced ${force}`);
        },
      },
      Apps: {
        RegisterForAppDetails: (appId: number, tell: (details: SetupDetails) => void) => {
          const details = games[appId];
          if (details === undefined) return { unregister: () => undefined };
          const told = watchers.get(appId) ?? new Set();
          watchers.set(appId, told.add(tell));
          tell(details);
          return { unregister: () => told.delete(tell) };
        },
        SetAppLaunchOptions: (appId: number, options: string) => {
          fake.calls.push(`steam: options of ${appId}`);
          if (deaf !== "all") change(appId, { strLaunchOptions: options });
        },
        SetShortcutLaunchOptions: (appId: number, options: string) => {
          fake.calls.push(`steam: options of shortcut ${appId}`);
          if (deaf !== "all") change(appId, { strLaunchOptions: options });
        },
        SpecifyCompatTool: (appId: number, name: string) => {
          fake.calls.push(`steam: build of ${appId} is "${name}"`);
          if (deaf !== null) return;
          const chosen = { strCompatToolName: name, strCompatToolDisplayName: name, nCompatToolPriority: 250 };
          const next = name === "" ? STEAMS_OWN : chosen;
          if (appId < FIRST_SHORTCUT) {
            change(appId, next);
            return;
          }
          // As seen on the console: a shortcut's watchers are told at once, of the build it had. The
          // new one comes a moment later, and only who asks then learns of it.
          const had = games[appId];
          if (had === undefined) return;
          watchers.get(appId)?.forEach((tell) => {
            tell(had);
          });
          setTimeout(() => {
            const now = games[appId];
            if (now !== undefined) games[appId] = { ...now, ...next };
          }, 100);
        },
      },
    },
    // The library of the user this Steam runs for: the games it was given, and no other.
    appStore: {
      GetAppOverviewByAppID: (appId: number) => (games[appId] === undefined ? null : { display_name: `Game ${appId}` }),
    },
  });
  return games;
}

const plain = (options = ""): SetupDetails => ({ strLaunchOptions: options, ...STEAMS_OWN });
const chosen = (tool: string, options = ""): SetupDetails => ({
  strLaunchOptions: options,
  strCompatToolName: tool,
  strCompatToolDisplayName: tool,
  nCompatToolPriority: 250,
});

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Object.assign(fake, { calls: [], enabled: [] });
  latestBuild.set({ status: "idle" });
});

/** Lets a switch run to its end, past the time it gives Steam. */
async function settled<T>(work: Promise<T>): Promise<T> {
  const outcome = work.then(
    (value) => ({ value }),
    (error: unknown) => ({ error }),
  );
  await vi.advanceTimersByTimeAsync(10_000);
  const result = await outcome;
  if ("error" in result) throw result.error;
  return result.value;
}

describe("switching FSR 4 on in a game", () => {
  it("tells the backend first, then gives the game the build and the words", async () => {
    const games = steam({ [GAME]: plain("MANGOHUD=1 %command%") });

    await settled(turnOn(GAME, state(), false));

    expect(fake.calls).toEqual([
      `backend: on in ${GAME}, had null`,
      `steam: build of ${GAME} is "${BUILD}"`,
      `steam: options of ${GAME}`,
    ]);
    expect(games[GAME]?.strCompatToolName).toBe(BUILD);
    expect(games[GAME]?.strLaunchOptions).toBe(withFsr4("MANGOHUD=1 %command%", LIBRARY, false));
  });

  it("remembers the build the user had chosen for the game", async () => {
    steam({ [GAME]: chosen("GE-Proton11-11") });

    await settled(turnOn(GAME, state(), true));

    expect(fake.enabled).toEqual([{ appId: GAME, tool: "GE-Proton11-11" }]);
  });

  it("leaves a build that picks the model already", async () => {
    const newer = "GE-Proton11-17";
    const games = steam({ [GAME]: chosen(newer) });
    const builds = [build(newer), build(BUILD)];

    await settled(turnOn(GAME, state({ builds }), true));

    expect(fake.calls).toEqual([`backend: on in ${GAME}, had ${newer}`, `steam: options of ${GAME}`]);
    expect(games[GAME]?.strLaunchOptions).toBe(withFsr4("", LIBRARY, true));
  });

  it("puts the game back when Steam does not take the build", async () => {
    const games = steam({ [GAME]: plain("-novid") }, "tool");

    await expect(settled(turnOn(GAME, state(), false))).rejects.toThrow("Steam did not take");

    expect(hasFsr4(games[GAME]?.strLaunchOptions ?? "", LIBRARY)).toBe(false);
    expect(games[GAME]?.strCompatToolName).toBe("proton_11");
    expect(fake.enabled).toEqual([]);
  });

  it("refuses while the build or the library is missing", async () => {
    steam({ [GAME]: plain() });

    await expect(settled(turnOn(GAME, state({ library: false }), false))).rejects.toThrow("not all it needs");
    const unseen = [build(BUILD, false)];
    await expect(settled(turnOn(GAME, state({ builds: unseen }), false))).rejects.toThrow("not all it needs");

    expect(fake.calls).toEqual([]);
  });

  it("refuses a game Steam does not tell of", async () => {
    steam({});

    await expect(settled(turnOn(GAME, state(), false))).rejects.toThrow("Steam did not tell of the game");

    expect(fake.calls).toEqual([]);
  });
});

describe("switching FSR 4 off in a game", () => {
  it("takes its words out and gives the choice of the build back to Steam", async () => {
    const games = steam({ [GAME]: chosen(BUILD, withFsr4("MANGOHUD=1 %command%", LIBRARY, true)) });
    fake.enabled = [{ appId: GAME, tool: null }];

    await settled(turnOff(GAME, state()));

    expect(games[GAME]).toEqual(plain("MANGOHUD=1 %command%"));
    expect(fake.calls.at(-1)).toBe(`backend: off in ${GAME}`);
    expect(fake.enabled).toEqual([]);
  });

  it("gives back the build the user had chosen", async () => {
    const games = steam({ [GAME]: chosen(BUILD, withFsr4("", LIBRARY, false)) });
    fake.enabled = [{ appId: GAME, tool: "GE-Proton11-11" }];

    await settled(turnOff(GAME, state()));

    expect(games[GAME]).toEqual(chosen("GE-Proton11-11"));
  });

  it("keeps the build of a game it has no record of", async () => {
    const games = steam({ [GAME]: chosen(BUILD, withFsr4("", LIBRARY, false)) });

    await settled(turnOff(GAME, state()));

    expect(games[GAME]).toEqual(chosen(BUILD));
    expect(fake.calls).toEqual([`steam: options of ${GAME}`, `backend: off in ${GAME}`]);
  });

  it("keeps the record while Steam does not take the launch options", async () => {
    steam({ [GAME]: chosen(BUILD, withFsr4("", LIBRARY, false)) }, "all");
    fake.enabled = [{ appId: GAME, tool: null }];

    await expect(settled(turnOff(GAME, state()))).rejects.toThrow("Steam did not give the game");

    expect(fake.enabled).toEqual([{ appId: GAME, tool: null }]);
  });

  it("keeps the record while Steam does not give the build back", async () => {
    const games = steam({ [GAME]: chosen(BUILD, withFsr4("", LIBRARY, false)) }, "tool");
    fake.enabled = [{ appId: GAME, tool: null }];

    await expect(settled(turnOff(GAME, state()))).rejects.toThrow("Steam did not give the game");

    expect(games[GAME]).toEqual(chosen(BUILD));
    expect(fake.enabled).toEqual([{ appId: GAME, tool: null }]);
  });
});

describe("a non-Steam game", () => {
  const SHORTCUT = 3293947715;

  // Steam picks a build for a shortcut to a Windows program as for a game, and tells of a change
  // of it only to who asks afterwards: the switch has to ask again to see the build taken.
  it("gets its build, and its launch options by the call Steam has for shortcuts", async () => {
    const games = steam({ [SHORTCUT]: plain() });

    await settled(turnOn(SHORTCUT, state(), false));

    expect(fake.calls).toEqual([
      `backend: on in ${SHORTCUT}, had null`,
      `steam: build of ${SHORTCUT} is "${BUILD}"`,
      `steam: options of shortcut ${SHORTCUT}`,
    ]);
    expect(games[SHORTCUT]).toEqual(chosen(BUILD, withFsr4("", LIBRARY, false)));

    await settled(turnOff(SHORTCUT, state()));

    expect(fake.calls.slice(3)).toEqual([
      `steam: options of shortcut ${SHORTCUT}`,
      `steam: build of ${SHORTCUT} is ""`,
      `backend: off in ${SHORTCUT}`,
    ]);
    expect(games[SHORTCUT]).toEqual(plain());
  });

  it("is listed only while this Steam has its shortcut", () => {
    steam({ [SHORTCUT]: plain() });
    const found = [
      { appId: GAME, name: "A game of the store", anticheat: false },
      { appId: SHORTCUT, name: "This user's", anticheat: false },
      { appId: SHORTCUT + 1, name: "Another user's", anticheat: false },
    ];

    expect(ownGames(found).map((game) => game.appId)).toEqual([GAME, SHORTCUT]);
  });
});

describe("after an update of GE-Proton", () => {
  const NEWER = "GE-Proton11-17-x86_64";
  const on = withFsr4("", LIBRARY, false);

  it("moves the games ORIGAMI had put on the older build to the newest", async () => {
    const games = steam({ [GAME]: chosen(BUILD, on), [OTHER]: chosen(BUILD, on) });
    fake.enabled = [
      { appId: GAME, tool: null },
      { appId: OTHER, tool: "proton_experimental" },
    ];

    const moved = await settled(moveToNewest(state({ builds: [build(NEWER), build(BUILD)] })));

    expect(moved).toBe(2);
    expect(fake.calls).toEqual([`steam: build of ${GAME} is "${NEWER}"`, `steam: build of ${OTHER} is "${NEWER}"`]);
    expect(games[GAME]?.strCompatToolName).toBe(NEWER);
    // The launch options and what the game goes back to stay as they were.
    expect(games[GAME]?.strLaunchOptions).toBe(on);
    expect(fake.enabled[1]).toEqual({ appId: OTHER, tool: "proton_experimental" });
  });

  it("leaves a game on the build its user chose, and one that is not on a build of FSR 4", async () => {
    steam({ [GAME]: chosen(BUILD, on), [OTHER]: chosen("proton_experimental", on) });
    fake.enabled = [
      // The user had this very build before FSR 4 was switched on.
      { appId: GAME, tool: BUILD },
      { appId: OTHER, tool: null },
    ];

    expect(await settled(moveToNewest(state({ builds: [build(NEWER), build(BUILD)] })))).toBe(0);
    expect(fake.calls).toEqual([]);
  });

  it("moves nothing until Steam knows the newer build", async () => {
    steam({ [GAME]: chosen(BUILD, on) });
    fake.enabled = [{ appId: GAME, tool: null }];

    expect(await settled(moveToNewest(state({ builds: [build(NEWER, false), build(BUILD)] })))).toBe(0);
    expect(await settled(moveToNewest(state({ builds: [build(NEWER, false)] })))).toBe(0);
    expect(fake.calls).toEqual([]);
  });

  it("does not count a game Steam did not move", async () => {
    const games = steam({ [GAME]: chosen(BUILD, on) }, "tool");
    fake.enabled = [{ appId: GAME, tool: null }];

    expect(await settled(moveToNewest(state({ builds: [build(NEWER), build(BUILD)] })))).toBe(0);
    expect(games[GAME]?.strCompatToolName).toBe(BUILD);
  });
});

describe("AMD's mark", () => {
  it("goes into the games with FSR 4 and into no other", async () => {
    const on = chosen(BUILD, withFsr4("", LIBRARY, false));
    const games = steam({ [GAME]: on, [OTHER]: plain("MANGOHUD=1 %command%") });

    await settled(setMark(state(), true));

    expect(games[GAME]?.strLaunchOptions).toBe(withFsr4("", LIBRARY, true));
    expect(games[OTHER]?.strLaunchOptions).toBe("MANGOHUD=1 %command%");

    await settled(setMark(state(), false));

    expect(games[GAME]?.strLaunchOptions).toBe(withFsr4("", LIBRARY, false));
  });
});

describe("restoring everything", () => {
  it("switches FSR 4 off in every game, and goes on past one Steam does not tell of", async () => {
    const games = steam({ [OTHER]: chosen(BUILD, withFsr4("", LIBRARY, false)) });
    fake.enabled = [
      { appId: GAME, tool: null },
      { appId: OTHER, tool: null },
    ];

    await settled(turnOffEverywhere());

    expect(games[OTHER]).toEqual(plain());
    // The game Steam is silent about stays in the journal, and so on the list of changes.
    expect(fake.enabled).toEqual([{ appId: GAME, tool: null }]);
  });
});

describe("what Steam is asked beside the switches", () => {
  it("tells of every game's setup, and of none for a game it does not know", async () => {
    steam({ [GAME]: chosen(BUILD, "%command%") });

    expect(await settled(gameSetups([GAME, OTHER]))).toEqual({
      [GAME]: { options: "%command%", tool: BUILD, toolTitle: BUILD, chosen: true },
      [OTHER]: null,
    });
  });

  it("restarts without closing a game by force", () => {
    steam({});

    restartSteam();

    expect(fake.calls).toEqual(["steam: restart, forced false"]);
  });
});

describe("GE-Proton's latest release", () => {
  const SHA256 = "df5705f97384a3fd61d057e8a44a5b006000a42d324685f4e20fccc78e535023";
  const page = "https://github.com/GloriousEggroll/proton-ge-custom/releases/download";
  const archive = `${page}/GE-Proton11-16/GE-Proton11-16.tar.gz`;
  const answer = (tag: string) => ({
    tag_name: tag,
    assets: [{ name: `${tag}.tar.gz`, browser_download_url: archive, size: 598_727_793, digest: `sha256:${SHA256}` }],
  });

  it("is asked of GitHub and kept", async () => {
    const asked: string[] = [];
    vi.stubGlobal("fetch", (address: string) => {
      asked.push(address);
      return Promise.resolve(Response.json(answer("GE-Proton11-16")));
    });

    await askLatestBuild();

    expect(asked).toEqual([LATEST_BUILD]);
    expect(latestBuild.get()).toEqual({
      status: "known",
      release: { name: "GE-Proton11-16", url: archive, size: 598_727_793, sha256: SHA256 },
    });
  });

  it("is unknown when GitHub does not answer, refuses, or names a release that is too old", async () => {
    vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
    await askLatestBuild();
    expect(latestBuild.get()).toEqual({ status: "failed" });

    vi.stubGlobal("fetch", () => Promise.resolve(new Response("rate limit exceeded", { status: 403 })));
    await askLatestBuild();
    expect(latestBuild.get()).toEqual({ status: "failed" });

    vi.stubGlobal("fetch", () => Promise.resolve(Response.json(answer("GE-Proton11-11"))));
    await askLatestBuild();
    expect(latestBuild.get()).toEqual({ status: "failed" });
  });
});
