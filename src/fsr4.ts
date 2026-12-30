// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { Fetch, FetchFailure, Fsr4Run, ProtonBuild, ProtonRelease } from "./backend";
import type { Messages } from "./i18n";
import { formatNumber, withUnit } from "./i18n/format";

// FSR 4 in games (origami.fsr4). A game gets it from three things: a Proton build that can pick
// the model of AMD's library, the library on the disk, and words in the game's launch options that
// name both to Proton. The words and the build are set here, through Steam's own interface: only it
// can change a game's launch options and its Proton. The backend finds the games and the builds,
// fetches what is missing and tells what a running game does.

const UPGRADE = "PROTON_FSR4_UPGRADE";
/** The light model, made for this console's graphics. */
const MODEL = "FSR4_MODEL=int8_lite";
/** AMD's mark in a corner of the game's picture: it names the upscaler that works. */
const MARK = "PROTON_FSR4_INDICATOR=1";
const COMMAND = "%command%";
/** An assignment of one of Proton's own FSR 4 variables. */
const SETS_FSR4 = /\b(?:PROTON_)?FSR4_(?:UPGRADE|RDNA3_UPGRADE|MODEL)=/;
/** Steam's priority of a Proton build the user chose for the game by hand; its own choices rank lower. */
const CHOSEN_BY_USER = 250;
const MIB = 2 ** 20;
const GIB = 2 ** 30;
/** A build of GE-Proton on the disk against its archive, as release 11-16 unpacks. */
const UNPACKED = 2.9;

/** What ORIGAMI puts in front of a game's launch options. */
function ownWords(library: string, mark: boolean): string[] {
  const words = [`${UPGRADE}=${library}`, MODEL];
  return mark ? [...words, MARK] : words;
}

function asPattern(word: string): string {
  return word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Launch options without ORIGAMI's words; the rest stays as the user wrote it. */
export function withoutFsr4(options: string, library: string): string {
  let rest = options;
  for (const word of ownWords(library, true)) {
    rest = rest.replace(new RegExp(`(?<!\\S)${asPattern(word)}(?:\\s+|$)`, "g"), "");
  }
  rest = rest.trim();
  return rest === COMMAND ? "" : rest;
}

/** Launch options with ORIGAMI's words in front, once, whatever was there. */
export function withFsr4(options: string, library: string, mark: boolean): string {
  let rest = withoutFsr4(options, library);
  if (rest === "") rest = COMMAND;
  // Without %command% Steam takes the whole text for the game's own arguments.
  else if (!rest.includes(COMMAND)) rest = `${COMMAND} ${rest}`;
  return [...ownWords(library, mark), rest].join(" ");
}

/** Whether ORIGAMI's words are in the launch options. */
export function hasFsr4(options: string, library: string): boolean {
  const [upgrade = ""] = ownWords(library, false);
  return new RegExp(`(?<!\\S)${asPattern(upgrade)}(?!\\S)`).test(options);
}

/** Whether launch options set FSR 4 by themselves, apart from ORIGAMI's words. */
export function setsFsr4(options: string, library: string): boolean {
  return SETS_FSR4.test(withoutFsr4(options, library));
}

/** What Steam has of a game that FSR 4 changes. */
export interface GameSetup {
  options: string;
  /** The Proton build the game runs, by the name Steam knows it by, and as Steam shows it. */
  tool: string;
  toolTitle: string;
  /** The user chose the build for this game; else it is Steam's own choice. */
  chosen: boolean;
}

/** The part of Steam's details of a game that makes its setup. */
export interface SetupDetails {
  strLaunchOptions: string;
  strCompatToolName: string;
  strCompatToolDisplayName: string;
  nCompatToolPriority: number;
}

export function readSetup(details: SetupDetails): GameSetup {
  return {
    options: details.strLaunchOptions,
    tool: details.strCompatToolName,
    toolTitle: details.strCompatToolDisplayName,
    chosen: details.nCompatToolPriority === CHOSEN_BY_USER,
  };
}

/** The build a game gets FSR 4 with, or what stands in the way of one. */
export type BuildNeed =
  | { kind: "ready"; build: ProtonBuild }
  /** A build is there, but Steam started before it: Steam learns of it when it starts next. */
  | { kind: "restart"; build: ProtonBuild }
  | { kind: "missing" };

/** The newest build Steam knows; else the newest one there. */
export function buildNeed(builds: readonly ProtonBuild[]): BuildNeed {
  const seen = builds.find((build) => build.seen);
  if (seen !== undefined) return { kind: "ready", build: seen };
  const [newest] = builds;
  return newest === undefined ? { kind: "missing" } : { kind: "restart", build: newest };
}

/** A build unpacked since Steam started, while the games run an older one: Steam learns of it as it starts. */
export function waitingBuild(builds: readonly ProtonBuild[]): ProtonBuild | null {
  const [newest] = builds;
  return newest !== undefined && !newest.seen && builds.some((build) => build.seen) ? newest : null;
}

/** The older builds ORIGAMI unpacked that Steam has given to no game: nothing needs them any more. */
export function spareBuilds(builds: readonly ProtonBuild[]): ProtonBuild[] {
  const need = buildNeed(builds);
  if (need.kind !== "ready") return [];
  return builds.slice(builds.indexOf(need.build) + 1).filter((build) => build.own && !build.used);
}

/** What a game's row says under its name. */
export type GameStatus =
  | "off"
  /** Switched on; the game takes it as it starts. */
  | "starts"
  /** The game runs and has loaded AMD's library; only its own menu tells which upscaler draws. */
  | "works"
  /** The game runs with FSR 4 at hand, but has not loaded it yet. */
  | "other"
  | "on_restart"
  | "off_restart"
  /** The launch options set FSR 4 themselves, so the game is left to them. */
  | "owned";

export interface GameRow {
  status: GameStatus;
  /** ORIGAMI's words are in the game's launch options. */
  on: boolean;
}

/**
 * How FSR 4 stands in a game. `setup` is null while Steam has not told of the game, `run` while the
 * game does not run.
 */
export function gameRow(setup: GameSetup | null, library: string, run: Fsr4Run | null): GameRow {
  const options = setup?.options ?? "";
  const on = hasFsr4(options, library);
  if (!on && setsFsr4(options, library)) return { status: "owned", on };
  if (run === null) return { status: on ? "starts" : "off", on };
  // A game takes its launch options as it starts: a switch flipped since waits for the next start.
  if (on) return { status: run === "works" ? "works" : run === "ready" ? "other" : "on_restart", on };
  return { status: run === "absent" ? "off" : "off_restart", on };
}

/** AMD's page of the games its technologies work in; FSR 4 is its first list. */
export const AMD_GAMES_PAGE =
  "https://www.amd.com/en/products/graphics/technologies/fidelityfx/supported-games.html";

/** The address GitHub tells of GE-Proton's latest release at. */
export const LATEST_BUILD = "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases/latest";
const BUILD_TAG = /^GE-Proton(\d+)-(\d+)$/;
const BUILD_VERSION = /^GE-Proton(\d+)-(\d+)/;
/** The first release that picks the model. */
const FIRST_BUILD = [11, 16] as const;

/** The part of GitHub's answer ORIGAMI reads. */
export interface GitHubBuild {
  tag_name: string;
  assets: { name: string; browser_download_url: string; size: number; digest: string | null }[];
}

/** The release's archive, with the SHA-256 GitHub computed when it was uploaded. */
export function readBuildRelease(release: GitHubBuild): ProtonRelease {
  const tag = BUILD_TAG.exec(release.tag_name);
  const [major, minor] = [Number(tag?.[1]), Number(tag?.[2])];
  if (tag === null || major < FIRST_BUILD[0] || (major === FIRST_BUILD[0] && minor < FIRST_BUILD[1])) {
    throw new Error(`Release ${release.tag_name} is not a GE-Proton that picks the model of FSR 4`);
  }
  // A release holds an archive for each processor; releases before 11 had one, named plainly.
  const names = [`${release.tag_name}-x86_64.tar.gz`, `${release.tag_name}.tar.gz`];
  const archive = names.map((name) => release.assets.find((asset) => asset.name === name)).find(Boolean);
  const digest = archive?.digest ?? "";
  if (archive === undefined || !digest.startsWith("sha256:")) {
    throw new Error(`Release ${release.tag_name} has no archive with a SHA-256`);
  }
  return {
    name: release.tag_name,
    url: archive.browser_download_url,
    size: archive.size,
    sha256: digest.slice("sha256:".length),
  };
}

/** The numbers of a GE-Proton, a release or a build: 11 and 16 of "GE-Proton11-16-x86_64". */
function buildVersion(name: string): number[] | null {
  const version = BUILD_VERSION.exec(name);
  return version === null ? null : [Number(version[1]), Number(version[2])];
}

/**
 * Whether a release is newer than every GE-Proton that is here. Without one here there is nothing to
 * update: the games run a build of another kind, which the user put there.
 */
export function isNewer(release: ProtonRelease, builds: readonly ProtonBuild[]): boolean {
  const offered = buildVersion(release.name);
  const here = builds.map((build) => buildVersion(build.name)).filter((version) => version !== null);
  if (offered === null || here.length === 0) return false;
  const [major = 0, minor = 0] = offered;
  return here.every(([hasMajor = 0, hasMinor = 0]) => major > hasMajor || (major === hasMajor && minor > hasMinor));
}

/** A release or a build as the screen names it: "GE-Proton 11-16", in one line, for "GE-Proton11-16-x86_64". */
export function buildTitle(name: string): string {
  const version = /^GE-Proton(\d+)-(\d+)/.exec(name);
  return version === null ? name : `GE-\u2060Proton\u00a0${version[1]}-\u2060${version[2]}`;
}

/** Megabytes, whole: what a button names before a download. */
export function megabytes(bytes: number, t: Messages): string {
  return withUnit(megabyteCount(bytes, t), t.units.mb);
}

/** The same without the unit, for "240 of 571 MB". */
export function megabyteCount(bytes: number, t: Messages): string {
  return formatNumber(Math.round(bytes / MIB), t.locale);
}

/** About what a build takes on the disk once its archive is unpacked. */
export function unpackedSize(archive: number, t: Messages): string {
  return withUnit(formatNumber((archive * UNPACKED) / GIB, t.locale, 1), t.units.gb);
}

/** What a build on the disk weighs, as the button that removes it says. */
export function gigabytes(bytes: number, t: Messages): string {
  return withUnit(formatNumber(bytes / GIB, t.locale, 1), t.units.gb);
}

/** How far a fetch has come, for its bar. */
export function fetchedPart(fetch: Fetch): number {
  if (fetch.step === "unpacking") return 1;
  return fetch.size > 0 ? Math.min(1, fetch.came / fetch.size) : 0;
}

/** What a failed fetch of AMD's library says: it has no archive to unpack and needs little room. */
export function libraryFailure(failure: FetchFailure | null): "server" | "damaged" {
  return failure === "damaged" ? "damaged" : "server";
}
