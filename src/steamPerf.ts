// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { findInSteam } from "./steamModules";

// Steam's performance settings store, behind its Performance tab: a class that hands out its one
// instance from a static Get(). The store hands out the global settings, the overlay level among
// them (read from the Steam client on 2026-10-26, and from the ES module client on 2026-12-17).

export interface PerfSettingsStore {
  msgSettingsGlobal?: { perf_overlay_level?: number };
  SetPerfOverlayLevel: (level: number) => void;
}

function isPerfSettingsStore(value: unknown): value is PerfSettingsStore {
  return (
    typeof value === "object" &&
    value !== null &&
    "SetPerfOverlayLevel" in value &&
    typeof value.SetPerfOverlayLevel === "function"
  );
}

interface StoreClass {
  Get: () => unknown;
}

function isPerfStoreClass(value: unknown): value is StoreClass {
  if (typeof value !== "function" || !("Get" in value) || typeof value.Get !== "function") return false;
  const prototype: unknown = value.prototype;
  return isPerfSettingsStore(prototype);
}

let found: PerfSettingsStore | undefined;

/** Steam's performance settings store; null when this Steam has none ORIGAMI knows. */
export function perfSettingsStore(): PerfSettingsStore | null {
  if (found !== undefined) return found;
  const storeClass = findInSteam(isPerfStoreClass);
  if (!isPerfStoreClass(storeClass)) return null;
  const store = storeClass.Get();
  if (!isPerfSettingsStore(store)) return null;
  found = store;
  return store;
}
