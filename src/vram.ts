// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { VideoMemory } from "./backend";

/** The scale: Auto, then whole gigabytes up to the most the console's firmware offers (origami.vram). */
export const AUTO = 0;
const MB_PER_GB = 1024;
/** The step the amounts are shown in. */
const MB_PER_TENTH = MB_PER_GB / 10;
/** Memory chips come in these steps, and the firmware keeps a part for itself. */
const FITTED_STEP_GB = 4;

/** From this size on, the system and a heavy game are short of memory: a console with 16 GB offers up to 8. */
function tightGb(topGb: number): number {
  return topGb > 8 ? 13 : 8;
}

export interface MemoryView {
  /** Where the slider stands, on the scale. */
  position: number;
  /** The size on show in MB; null for Auto, whose size only the next start tells. */
  shownMb: number | null;
  /** The size on show is Auto. */
  auto: boolean;
  /** The user picked another size than the next start has. */
  changed: boolean;
  /** A written size waits for the console to restart. */
  waiting: boolean;
  /** What the graphics take now past the size set apart, in MB: it comes out of the system's part. */
  borrowedMb: number;
  /** What the system and the games have now, without what the graphics borrow. */
  systemNowMb: number;
  /** The same with the size on show, in MB; null for an Auto not seen yet. */
  systemMb: number | null;
  /** The size on show leaves the system short. */
  tight: boolean;
}

/** What the card shows, with the size the user picked and has not applied yet, or null. */
export function memoryView(memory: VideoMemory, picked: number | null): MemoryView {
  const now = memory.auto ? AUTO : memory.nowMb / MB_PER_GB;
  const next = memory.writtenGb ?? now;
  const shown = picked ?? next;
  // The size this start has keeps its real numbers, Auto's own among them.
  const shownMb = shown === now ? memory.nowMb : shown === AUTO ? null : shown * MB_PER_GB;
  // Counted in the tenths on show, so that the two parts of the use add up to it.
  const borrowedTenths = Math.round(memory.usedMb / MB_PER_TENTH) - Math.round(memory.nowMb / MB_PER_TENTH);
  const borrowedMb = Math.max(borrowedTenths, 0) * MB_PER_TENTH;
  const systemNowMb = memory.systemMb - borrowedMb;
  return {
    position: shown === AUTO ? AUTO : Math.min(Math.max(Math.round(shown), 1), memory.topGb),
    shownMb,
    auto: shown === AUTO,
    changed: shown !== next,
    waiting: shown === next && next !== now,
    borrowedMb,
    systemNowMb,
    systemMb: shownMb === null ? null : shown === now ? systemNowMb : memory.nowMb + memory.systemMb - shownMb,
    tight: shown >= tightGb(memory.topGb),
  };
}

/** The memory the console is sold with, in GB: what Linux counts is a little less. */
export function fittedGb(memory: VideoMemory): number {
  const counted = (memory.nowMb + memory.systemMb) / MB_PER_GB;
  return Math.ceil(counted / FITTED_STEP_GB) * FITTED_STEP_GB;
}

/** Megabytes as gigabytes, for a text. */
export function gigabytes(mb: number): number {
  return mb / MB_PER_GB;
}

/** Restarts the console through Steam, as its power menu does. */
export function restartConsole(): void {
  window.SteamClient.System.RestartPC();
}
