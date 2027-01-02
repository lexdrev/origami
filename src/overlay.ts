// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { perfSettingsStore, type PerfSettingsStore } from "./steamPerf";
import { createStore } from "./store";

// Steam's performance overlay, the "Overlay level" of the Performance tab. Steam keeps the level in
// its performance settings store (steamPerf), which reads msgSettingsGlobal.perf_overlay_level and
// sets it with SetPerfOverlayLevel. The level is Steam's EGraphicsPerfOverlayLevel, where Minimal
// came last. Steam makes the store when it is first asked for and fills it a moment later, so
// ORIGAMI asks at its start: a press then finds the level in it.

const HIDDEN_LEVEL = 0;

/** The levels as the tab's slider shows them, off to the most detailed: Hidden, Minimal, Basic, Medium, Full. */
export const OVERLAY_LEVELS = [HIDDEN_LEVEL, 4, 1, 2, 3] as const;

/** Steam takes a new level a moment after it is set; a press within this time goes on from it. */
const SETTLE_MS = 1000;

/** One level more detailed; after the most detailed one, off. */
export function nextOverlayLevel(level: number): number {
  const index = OVERLAY_LEVELS.findIndex((known) => known === level);
  return OVERLAY_LEVELS[(index + 1) % OVERLAY_LEVELS.length] ?? HIDDEN_LEVEL;
}

/** The level whose one line ORIGAMI can make its own: Basic, which the slider calls level 2. */
export const MONITORING_LEVEL = 1;
/** Where the level Steam had before the monitoring is kept, in Steam's localStorage. */
const LEVEL_BEFORE = "origami.overlayLevel";

/** The level Steam shows, as readOverlayLevel found it; null while Steam has not told. */
export const overlayLevel = createStore<number | null>(null);

let lastSet: { level: number; at: number } | null = null;

function currentLevel(store: PerfSettingsStore): number | null {
  if (lastSet !== null && performance.now() - lastSet.at < SETTLE_MS) return lastSet.level;
  return store.msgSettingsGlobal?.perf_overlay_level ?? null;
}

function setLevel(store: PerfSettingsStore, level: number): void {
  store.SetPerfOverlayLevel(level);
  lastSet = { level, at: performance.now() };
  overlayLevel.set(level);
}

/** Has Steam make its store ahead of the first press. */
export function prepareOverlay(): void {
  perfSettingsStore();
}

/** Shows the overlay one level more detailed; false when Steam's store is not there. */
export function cycleOverlay(): boolean {
  const store = perfSettingsStore();
  if (store === null) return false;
  setLevel(store, nextOverlayLevel(currentLevel(store) ?? 0));
  return true;
}

/** Shows the monitoring's level, or hides the overlay when it is on it; false when Steam's store is not there. */
export function toggleMonitoring(): boolean {
  const store = perfSettingsStore();
  if (store === null) return false;
  setLevel(store, currentLevel(store) === MONITORING_LEVEL ? HIDDEN_LEVEL : MONITORING_LEVEL);
  return true;
}

/** Reads the level Steam shows: its slider, a button and a game's profile change it. */
export function readOverlayLevel(): Promise<void> {
  const store = perfSettingsStore();
  overlayLevel.set(store === null ? null : currentLevel(store));
  return Promise.resolve();
}

/** Has Steam show the level the monitoring is, and keeps the one it had. */
export function showMonitoring(): void {
  const store = perfSettingsStore();
  if (store === null) return;
  const level = currentLevel(store);
  if (level === MONITORING_LEVEL) return;
  if (level !== null) localStorage.setItem(LEVEL_BEFORE, String(level));
  setLevel(store, MONITORING_LEVEL);
}

/** Gives Steam the level it had before the monitoring, unless the user has picked another since. */
export function hideMonitoring(): void {
  const before = localStorage.getItem(LEVEL_BEFORE);
  if (before === null) return;
  localStorage.removeItem(LEVEL_BEFORE);
  const store = perfSettingsStore();
  if (store !== null && currentLevel(store) === MONITORING_LEVEL) setLevel(store, Number(before));
}
