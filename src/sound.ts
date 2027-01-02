// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { Sound, SoundProfile, SoundState, SoundVoicing, SoundWidth, SoundVolume } from "./backend";

/** The volume steps: the speakers as the system has them, and ASUS's two louder ones. */
export const SOUND_VOLUMES: readonly SoundVolume[] = [0, 4, 6];
export const SOUND_WIDTHS: readonly SoundWidth[] = ["off", "moderate", "strong"];

/** The Dolby profiles and voicings of the Ally Audio chain (origami.sound.Profile, Voicing). */
export const SOUND_PROFILES: readonly SoundProfile[] = ["game", "dynamic", "movie", "music", "voice"];
export const SOUND_VOICINGS: readonly SoundVoicing[] = ["balanced", "detailed", "warm"];
/** The profiles that use the autogain leveler. */
export const LEVELER_PROFILES: ReadonlySet<SoundProfile> = new Set<SoundProfile>(["game", "movie"]);

/** What the sound starts with the first time it is switched on (origami.sound.Sound). */
export const DEFAULT_SOUND: Sound = {
  enabled: true,
  volumeDb: 4,
  width: "moderate",
  voices: true,
  profile: "movie",
  voicing: "balanced",
  leveler: true,
};
/** What the card shows, and a game's own sound starts from, until the sound is first switched on. */
export const UNSET_SOUND: Sound = { ...DEFAULT_SOUND, enabled: false };

/** What the filter does while the sound is switched on. */
export type SoundStatus = "on" | "starting" | "headphones" | "noSpeakers" | "failed";

/** Why a switched-on filter is not at work; "on" until the state is read, so nothing flickers. */
export function soundStatus(state: SoundState | null): SoundStatus {
  if (state === null) return "on";
  if (state.headphones) return "headphones";
  if (!state.speakers) return "noSpeakers";
  if (state.running) return "on";
  return state.failed ? "failed" : "starting";
}

/** Who else processes the speakers, so ORIGAMI leaves them alone. */
export interface SoundOwner {
  name: string;
  /** A plugin whose whole job is the sound: switching it off in Decky gives the sound back. */
  plugin: boolean;
  /** One of Decky's plugins, so Decky's list is the way to it; else a program outside Decky. */
  inDecky: boolean;
}

/**
 * The plugin ORIGAMI knows as the sound's owner, else the program whose filter stands in PipeWire:
 * an equaliser inside a bigger plugin Decky runs (`running`), or an app outside Decky. Null when
 * neither.
 */
export function soundOwner(
  plugin: string | null,
  state: SoundState | null,
  running: readonly string[] | null,
): SoundOwner | null {
  if (plugin !== null) return { name: plugin, plugin: true, inDecky: true };
  if (state?.owner == null) return null;
  return { name: state.owner, plugin: false, inDecky: running?.includes(state.owner) ?? false };
}
