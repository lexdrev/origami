// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterEach, describe, expect, it, vi } from "vitest";

import type { Lighting, Settings, Vibration } from "./backend";
import { actionError, reloadFailed, setVibration, settings, toggleLighting } from "./state";

// The backend, which Decky reaches only inside Steam; it keeps what it accepts.
const fake = vi.hoisted(() => {
  const state: {
    refuse: boolean;
    sent: (Vibration | null | undefined)[];
    changes: Partial<Settings>[];
    kept: Vibration | null;
  } = {
    refuse: false,
    sent: [],
    changes: [],
    kept: null,
  };
  return state;
});

vi.mock("./backend", () => ({
  backend: {
    updateSettings: (changes: Partial<Settings>) => {
      fake.sent.push(changes.vibration);
      fake.changes.push(changes);
      if (fake.refuse) return Promise.reject(new Error("Vibration Plugin sets the vibration strength"));
      fake.kept = changes.vibration ?? null;
      return Promise.resolve({ vibration: fake.kept });
    },
    getSettings: () => Promise.resolve({ vibration: fake.kept }),
  },
}));

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
const shown = () => {
  const current = settings.get();
  return current.status === "ready" ? current.value.vibration : undefined;
};

afterEach(() => {
  settings.set({ status: "loading" });
  actionError.set(null);
  Object.assign(fake, { refuse: false, sent: [], changes: [], kept: null });
});

describe("the lighting switched by a button", () => {
  const spiral: Lighting = { enabled: true, mode: "spiral", left: 0xffd200, right: 0xffd200, speed: "medium", brightness: 70 };
  const red: Lighting = { ...spiral, mode: "static", left: 0xff0000, right: 0xff0000 };
  const own = { appId: 1920490, name: "The Outer Worlds", lighting: red, active: true };
  const loaded = (gameLighting: Settings["gameLighting"]) => {
    settings.set({ status: "ready", value: { lighting: spiral, gameLighting } as Settings });
  };

  it("is the general one while no game runs or the running game has none of its own", async () => {
    for (const running of [null, 7, 42]) {
      loaded([own, { ...own, appId: 7, active: false }]);
      await toggleLighting(running);
    }

    expect(fake.changes).toEqual(Array(3).fill({ lighting: { ...spiral, enabled: false } }));
  });

  it("is the running game's own while its profile is active", async () => {
    loaded([own, { ...own, appId: 7 }]);

    await toggleLighting(1920490);

    expect(fake.changes).toEqual([
      { gameLighting: [{ ...own, lighting: { ...red, enabled: false } }, { ...own, appId: 7 }] },
    ]);
  });
});

describe("vibration strength", () => {
  const loaded = () => {
    settings.set({ status: "ready", value: { vibration: null } as Settings });
  };

  it("shows a change at once and saves only the newest of quick ones", async () => {
    loaded();

    setVibration({ enabled: true, left: 55, right: 55 });
    setVibration({ enabled: true, left: 60, right: 60 });
    setVibration({ enabled: true, left: 65, right: 65 });

    expect(shown()).toEqual({ enabled: true, left: 65, right: 65 });
    await settle();
    await settle();
    expect(fake.sent).toEqual([
      { enabled: true, left: 55, right: 55 },
      { enabled: true, left: 65, right: 65 },
    ]);
    expect(shown()).toEqual({ enabled: true, left: 65, right: 65 });
  });

  it("never shows a strength the user has left while a newer one waits", async () => {
    loaded();
    const lefts: (number | undefined)[] = [];
    const unsubscribe = settings.subscribe(() => lefts.push(shown()?.left));

    setVibration({ enabled: true, left: 55, right: 55 });
    setVibration({ enabled: true, left: 60, right: 60 });
    await settle();
    await settle();
    unsubscribe();

    // The answer for 55 came while 60 waited: it is not shown, only the answer for 60.
    expect(lefts).toEqual([55, 60, 60]);
  });

  it("goes back to the saved strength when the backend refuses a change", async () => {
    loaded();
    fake.refuse = true;

    setVibration({ enabled: true, left: 30, right: 30 });
    await settle();
    await settle();

    expect(shown()).toBeNull();
    expect(actionError.get()).toMatch("Vibration Plugin");
  });

  it("waits for the settings to load", () => {
    setVibration({ enabled: true, left: 30, right: 30 });

    expect(settings.get()).toEqual({ status: "loading" });
    expect(fake.sent).toEqual([]);
  });
});

describe("loading again", () => {
  it("loads the settings again when they failed, as the plugin opens", async () => {
    settings.set({ status: "failed", error: "ORIGAMI failed to start" });

    await reloadFailed();

    expect(settings.get()).toEqual({ status: "ready", value: { vibration: null } });
  });
});
