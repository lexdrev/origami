// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";

import type { Fetch, ProtonBuild, ProtonRelease } from "./backend";
import {
  buildNeed,
  buildTitle,
  fetchedPart,
  gameRow,
  isNewer,
  hasFsr4,
  libraryFailure,
  megabyteCount,
  megabytes,
  readBuildRelease,
  readSetup,
  spareBuilds,
  setsFsr4,
  unpackedSize,
  waitingBuild,
  withFsr4,
  withoutFsr4,
  type GameSetup,
  type GitHubBuild,
} from "./fsr4";
import { en } from "./i18n/en";
import { withUnit } from "./i18n/format";

const LIBRARY = "/home/deck/homebrew/data/Origami/fsr4/amdxcffx64.dll";
const OWN = `PROTON_FSR4_UPGRADE=${LIBRARY} FSR4_MODEL=int8_lite`;
const MARK = "PROTON_FSR4_INDICATOR=1";

describe("launch options with FSR 4", () => {
  it("puts ORIGAMI's words in front of the game's command", () => {
    expect(withFsr4("", LIBRARY, false)).toBe(`${OWN} %command%`);
    expect(withFsr4("%command%", LIBRARY, false)).toBe(`${OWN} %command%`);
  });

  it("keeps what the user wrote, around the command too", () => {
    expect(withFsr4("MANGOHUD=1 %command% -novid", LIBRARY, false)).toBe(`${OWN} MANGOHUD=1 %command% -novid`);
    expect(withFsr4("~/.local/share/wrapper/run %command%", LIBRARY, false)).toBe(
      `${OWN} ~/.local/share/wrapper/run %command%`,
    );
  });

  it("gives the game's own arguments a command to follow", () => {
    // Without %command% Steam takes the whole text for arguments, the variables with them.
    expect(withFsr4("-novid -dx12", LIBRARY, false)).toBe(`${OWN} %command% -novid -dx12`);
  });

  it("has its words once however often it is switched on", () => {
    const once = withFsr4("MANGOHUD=1 %command%", LIBRARY, false);
    expect(withFsr4(once, LIBRARY, false)).toBe(once);
  });

  it("adds AMD's mark and takes it out again", () => {
    const marked = withFsr4("MANGOHUD=1 %command%", LIBRARY, true);
    expect(marked).toBe(`${OWN} ${MARK} MANGOHUD=1 %command%`);
    expect(withFsr4(marked, LIBRARY, false)).toBe(`${OWN} MANGOHUD=1 %command%`);
  });
});

describe("launch options without FSR 4", () => {
  it("are empty again for a game that had none", () => {
    expect(withoutFsr4(withFsr4("", LIBRARY, true), LIBRARY)).toBe("");
  });

  it("are the user's own again", () => {
    const own = "MANGOHUD=1 %command% -novid";
    expect(withoutFsr4(withFsr4(own, LIBRARY, true), LIBRARY)).toBe(own);
  });

  it("keep the command that the game's arguments were given", () => {
    expect(withoutFsr4(withFsr4("-novid", LIBRARY, false), LIBRARY)).toBe("%command% -novid");
  });

  it("lose ORIGAMI's words wherever the user moved them", () => {
    const moved = `MANGOHUD=1 FSR4_MODEL=int8_lite PROTON_FSR4_UPGRADE=${LIBRARY} %command%`;
    expect(withoutFsr4(moved, LIBRARY)).toBe("MANGOHUD=1 %command%");
  });

  it("keep variables that only look like ORIGAMI's", () => {
    const own = "PROTON_FSR4_UPGRADE=1 MY_FSR4_MODEL=int8_lite_x %command%";
    expect(withoutFsr4(own, LIBRARY)).toBe(own);
  });
});

describe("whose FSR 4 the launch options have", () => {
  it("is ORIGAMI's by the path of its library", () => {
    expect(hasFsr4(withFsr4("", LIBRARY, false), LIBRARY)).toBe(true);
    expect(hasFsr4("PROTON_FSR4_UPGRADE=1 %command%", LIBRARY)).toBe(false);
    expect(hasFsr4(`PROTON_FSR4_UPGRADE=${LIBRARY}.old %command%`, LIBRARY)).toBe(false);
    expect(hasFsr4("", LIBRARY)).toBe(false);
  });

  it.each([
    "PROTON_FSR4_UPGRADE=1 %command%",
    "PROTON_FSR4_RDNA3_UPGRADE=1 %command%",
    "FSR4_UPGRADE=1 %command%",
    "MANGOHUD=1 FSR4_MODEL=int8 %command%",
  ])("is the user's own in %s", (options) => {
    expect(setsFsr4(options, LIBRARY)).toBe(true);
  });

  it("is nobody's without one of Proton's FSR 4 variables", () => {
    expect(setsFsr4("MANGOHUD=1 %command% -fsr4", LIBRARY)).toBe(false);
    // ORIGAMI's own words are not the user's.
    expect(setsFsr4(withFsr4("MANGOHUD=1 %command%", LIBRARY, true), LIBRARY)).toBe(false);
  });
});

describe("a game's setup in Steam", () => {
  const details = {
    strLaunchOptions: "%command%",
    strCompatToolName: "proton_11",
    strCompatToolDisplayName: "Proton 11.0-3",
    nCompatToolPriority: 85,
  };

  it("names the build and tells Steam's choice from the user's", () => {
    expect(readSetup(details)).toEqual({
      options: "%command%",
      tool: "proton_11",
      toolTitle: "Proton 11.0-3",
      chosen: false,
    });
    expect(readSetup({ ...details, nCompatToolPriority: 250 }).chosen).toBe(true);
  });
});

describe("the build FSR 4 needs", () => {
  const build = (name: string, seen: boolean, more: Partial<ProtonBuild> = {}): ProtonBuild => ({
    name,
    title: name,
    seen,
    own: false,
    used: true,
    size: 0,
    ...more,
  });
  const release = (name: string): ProtonRelease => ({ name, url: "", size: 1, sha256: "" });

  it("is missing while no build picks the model", () => {
    expect(buildNeed([])).toEqual({ kind: "missing" });
  });

  it("waits for Steam to restart while Steam has not seen it", () => {
    const fresh = build("GE-Proton11-17", false);
    expect(buildNeed([fresh])).toEqual({ kind: "restart", build: fresh });
  });

  it("has a newer one waiting for Steam while the games run an older one", () => {
    const fresh = build("GE-Proton11-17-x86_64", false);
    const old = build("GE-Proton11-16-x86_64", true);

    expect(waitingBuild([fresh, old])).toBe(fresh);
    // Steam knows the newest: nothing waits.
    expect(waitingBuild([build("GE-Proton11-17-x86_64", true), old])).toBeNull();
    // The first build ever is not an update: the screen asks for the restart above the games.
    expect(waitingBuild([fresh])).toBeNull();
    expect(waitingBuild([])).toBeNull();
  });

  it("is updated by a release newer than every GE-Proton here", () => {
    const here = [build("GE-Proton11-16-x86_64", true), build("proton-cachyos", true)];

    expect(isNewer(release("GE-Proton11-17"), here)).toBe(true);
    expect(isNewer(release("GE-Proton12-1"), here)).toBe(true);
    expect(isNewer(release("GE-Proton11-16"), here)).toBe(false);
    expect(isNewer(release("GE-Proton10-34"), here)).toBe(false);
    // Unpacked already, though Steam has not seen it yet.
    expect(isNewer(release("GE-Proton11-17"), [build("GE-Proton11-17-x86_64", false), ...here])).toBe(false);
    // The games run a build of another kind: there is no GE-Proton to update.
    expect(isNewer(release("GE-Proton11-17"), [build("proton-cachyos", true)])).toBe(false);
  });

  it("leaves spare the older builds of ORIGAMI's own that no game runs", () => {
    const newest = build("GE-Proton11-17-x86_64", true, { own: true, used: true });
    const spare = build("GE-Proton11-16-x86_64", true, { own: true, used: false, size: 1_700_000_000 });
    const theirs = build("GE-Proton11-15-custom", true, { own: false, used: false });
    const busy = build("GE-Proton11-14-x86_64", true, { own: true, used: true });

    expect(spareBuilds([newest, spare, theirs, busy])).toEqual([spare]);
    // The build the games get is never spare, whoever runs it.
    expect(spareBuilds([{ ...newest, used: false }])).toEqual([]);
    // Until Steam knows the new build the games run the older one.
    expect(spareBuilds([{ ...newest, seen: false }, spare])).toEqual([]);
    expect(spareBuilds([])).toEqual([]);
  });

  it("is the newest one Steam knows", () => {
    const fresh = build("GE-Proton11-17", false);
    const known = build("GE-Proton11-16-x86_64", true);
    expect(buildNeed([fresh, known])).toEqual({ kind: "ready", build: known });
  });
});

describe("a game's row", () => {
  const steams = { tool: "proton_11", toolTitle: "Proton 11.0-3", chosen: false };
  const setup = (options: string): GameSetup => ({ options, ...steams });
  const on = setup(withFsr4("", LIBRARY, false));
  const off = setup("");

  it("is off until Steam tells of the game", () => {
    expect(gameRow(null, LIBRARY, null, false)).toEqual({ status: "off", on: false });
  });

  it("tells a game that waits for its start from one FSR 4 worked in", () => {
    expect(gameRow(off, LIBRARY, null, false)).toEqual({ status: "off", on: false });
    expect(gameRow(on, LIBRARY, null, false)).toEqual({ status: "starts", on: true });
    expect(gameRow(on, LIBRARY, null, true)).toEqual({ status: "worked", on: true });
  });

  it("tells what FSR 4 does in the running game", () => {
    expect(gameRow(on, LIBRARY, "works", false).status).toBe("works");
    expect(gameRow(on, LIBRARY, "ready", false).status).toBe("other");
  });

  it("waits for the game's next start after a switch in a running game", () => {
    expect(gameRow(on, LIBRARY, "absent", false)).toEqual({ status: "on_restart", on: true });
    expect(gameRow(off, LIBRARY, "works", false)).toEqual({ status: "off_restart", on: false });
    expect(gameRow(off, LIBRARY, "ready", false)).toEqual({ status: "off_restart", on: false });
    expect(gameRow(off, LIBRARY, "absent", false)).toEqual({ status: "off", on: false });
  });

  it("leaves a game to launch options that set FSR 4 themselves", () => {
    const owned = setup("PROTON_FSR4_UPGRADE=1 %command%");
    expect(gameRow(owned, LIBRARY, null, false)).toEqual({ status: "owned", on: false });
    // Switched on by ORIGAMI all the same, the game can be switched off here.
    const both = setup(withFsr4("FSR4_MODEL=int8 %command%", LIBRARY, false));
    expect(gameRow(both, LIBRARY, null, false)).toEqual({ status: "starts", on: true });
  });
});

describe("GE-Proton's latest release", () => {
  const SHA256 = "df5705f97384a3fd61d057e8a44a5b006000a42d324685f4e20fccc78e535023";
  const page = "https://github.com/GloriousEggroll/proton-ge-custom/releases/download";
  const release = (tag: string, digest: string | null = `sha256:${SHA256}`): GitHubBuild => ({
    tag_name: tag,
    assets: [
      { name: `${tag}.sha512sum`, browser_download_url: `${page}/${tag}/${tag}.sha512sum`, size: 163, digest: null },
      { name: `${tag}.tar.gz`, browser_download_url: `${page}/${tag}/${tag}.tar.gz`, size: 598_727_793, digest },
    ],
  });

  it("is its archive, with the size and the SHA-256 GitHub tells", () => {
    expect(readBuildRelease(release("GE-Proton11-16"))).toEqual({
      name: "GE-Proton11-16",
      url: `${page}/GE-Proton11-16/GE-Proton11-16.tar.gz`,
      size: 598_727_793,
      sha256: SHA256,
    });
    expect(readBuildRelease(release("GE-Proton12-1")).name).toBe("GE-Proton12-1");
  });

  it("is the archive for this processor, wherever the release lists it", () => {
    const tag = "GE-Proton11-16";
    const asset = (name: string, size: number) => ({
      name,
      browser_download_url: `${page}/${tag}/${name}`,
      size,
      digest: `sha256:${SHA256}`,
    });
    const arm = asset(`${tag}-aarch64.tar.gz`, 682_489_250);
    const both = { tag_name: tag, assets: [arm, asset(`${tag}-x86_64.tar.gz`, 598_727_793)] };

    expect(readBuildRelease(both)).toMatchObject({
      url: `${page}/${tag}/${tag}-x86_64.tar.gz`,
      size: 598_727_793,
    });
    expect(() => readBuildRelease({ tag_name: tag, assets: [arm] })).toThrow("no archive with a SHA-256");
  });

  it.each(["GE-Proton11-15", "GE-Proton10-34", "v1.0", "GE-Proton11-16-rc1"])("is not %s", (tag) => {
    expect(() => readBuildRelease(release(tag))).toThrow("not a GE-Proton that picks the model");
  });

  it("is refused without a SHA-256 to check the download by", () => {
    expect(() => readBuildRelease(release("GE-Proton11-16", null))).toThrow("no archive with a SHA-256");
    expect(() => readBuildRelease({ tag_name: "GE-Proton11-16", assets: [] })).toThrow("no archive with a SHA-256");
  });
});

describe("what the screen says of builds and downloads", () => {
  const fetch = (step: Fetch["step"], came: number, size: number): Fetch => ({ step, came, size, failure: null });

  it("names a build without its architecture", () => {
    expect(buildTitle("GE-Proton11-16-x86_64")).toBe("GE-Proton 11-16");
    expect(buildTitle("GE-Proton11-16")).toBe("GE-Proton 11-16");
    expect(buildTitle("proton-cachyos-11.0")).toBe("proton-cachyos-11.0");
  });

  it("gives a download in whole megabytes", () => {
    expect(megabytes(598_727_793, en)).toBe(withUnit("571", "MB"));
    expect(megabyteCount(44_843_008, en)).toBe("43");
  });

  it("tells about how much an unpacked build takes", () => {
    expect(unpackedSize(598_727_793, en)).toBe(withUnit("1.6", "GB"));
  });

  it("fills the bar with what has come", () => {
    expect(fetchedPart(fetch("loading", 250, 1000))).toBe(0.25);
    expect(fetchedPart(fetch("loading", 0, 0))).toBe(0);
    expect(fetchedPart(fetch("loading", 1200, 1000))).toBe(1);
    expect(fetchedPart(fetch("unpacking", 0, 0))).toBe(1);
  });

  it("blames AMD's server for a library that did not come, unless a wrong file came", () => {
    expect(libraryFailure("damaged")).toBe("damaged");
    expect(libraryFailure("server")).toBe("server");
    expect(libraryFailure("space")).toBe("server");
    expect(libraryFailure(null)).toBe("server");
  });
});
