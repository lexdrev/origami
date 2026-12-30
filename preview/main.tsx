// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { ReactNode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "../src/App";
import { watchBackendStart } from "../src/backendStart";
import { recordFanHistory } from "../src/fanHistory";
import { LATEST_BUILD, withFsr4 } from "../src/fsr4";
import { watchRunningGame } from "../src/games";
import { I18nProvider, LANGUAGES, messagesFor, type Language } from "../src/i18n";
import { readNotices } from "../src/notices";
import { ArmouryCrateScreen } from "../src/screens/ArmouryCrateScreen";
import { ChangesScreen } from "../src/screens/ChangesScreen";
import { CleanupScreen } from "../src/screens/CleanupScreen";
import { DisplayScreen } from "../src/screens/DisplayScreen";
import { Fsr4Screen } from "../src/screens/Fsr4Screen";
import { GamepadScreen } from "../src/screens/GamepadScreen";
import { LanguageScreen } from "../src/screens/LanguageScreen";
import { MainScreen } from "../src/screens/MainScreen";
import { OverlayBlocksScreen, OverlayScreen } from "../src/screens/OverlayScreen";
import { PowerScreen } from "../src/screens/PowerScreen";
import { QamTabScreen } from "../src/screens/QamTabScreen";
import { ServiceScreen } from "../src/screens/ServiceScreen";
import { SettingsScreen } from "../src/screens/SettingsScreen";
import { SoundScreen } from "../src/screens/SoundScreen";
import { PluginTitle } from "../src/PluginTitle";
import { takenNotice } from "../src/sharpness";
import { loadAll } from "../src/state";
import { quickAccessColumn } from "../src/tabPosition";
import { styles } from "../src/ui/styles";
import {
  buildAssigned,
  FSR4_BUILD,
  FSR4_GAMES,
  FSR4_LIBRARY,
  FSR4_NEWER,
  fsr4On,
  fsr4Runs,
  steamRestarted,
} from "./mocks/decky-api";

// Steam reports its interface language through SteamClient; the stand pretends to be Russian unless
// "?lang=english" says otherwise. Interface sounds go through Steam; the stand stays silent. Decky
// reports its version as 3.3.1, or as "?decky=v3.2.10" says.
const params = new URLSearchParams(location.search);
/** The removed games Steam's library still knows by name, and whose saves its cloud keeps. */
const NAMES: Record<number, string | undefined> = {
  617290: "Remnant: From the Ashes",
  1172710: "Dune: Awakening",
  292030: "The Witcher 3: Wild Hunt",
  ...Object.fromEntries(FSR4_GAMES.map((game) => [game.appId, game.name])),
};
const CLOUD: Record<number, boolean | undefined> = { 617290: true, 292030: false };

/** What the stand's Steam has of the games FSR 4 fits: their launch options and Proton builds. */
interface Setup {
  strLaunchOptions: string;
  strCompatToolName: string;
  strCompatToolDisplayName: string;
  nCompatToolPriority: number;
}
const STEAMS_OWN: Omit<Setup, "strLaunchOptions"> = {
  strCompatToolName: "proton_11",
  strCompatToolDisplayName: "Proton 11.0-3",
  nCompatToolPriority: 85,
};
// Steam picks a build for a shortcut to a Windows program as it does for a game of its store.
const setups = new Map<number, Setup>(FSR4_GAMES.map((game) => [game.appId, { strLaunchOptions: "", ...STEAMS_OWN }]));
const [first, , , , owned] = FSR4_GAMES;
// The fifth game's launch options set FSR 4 themselves; in the first one ORIGAMI switched it on.
if (owned !== undefined) {
  setups.set(owned.appId, { strLaunchOptions: "PROTON_FSR4_UPGRADE=1 %command%", ...STEAMS_OWN });
}
if (first !== undefined && fsr4On) {
  setups.set(first.appId, {
    strLaunchOptions: withFsr4("", FSR4_LIBRARY, false),
    strCompatToolName: fsr4Runs,
    strCompatToolDisplayName: fsr4Runs,
    nCompatToolPriority: 250,
  });
}
const watchers = new Map<number, Set<(details: object) => void>>();
function change(appId: number, changed: Partial<Setup>) {
  const setup = setups.get(appId);
  if (setup === undefined) return;
  const next = { ...setup, ...changed };
  setups.set(appId, next);
  setTimeout(() => {
    watchers.get(appId)?.forEach((tell) => {
      tell(next);
    });
  }, 50);
}

Object.assign(window, {
  SteamClient: {
    Settings: { GetCurrentLanguage: () => Promise.resolve(params.get("lang") ?? "russian") },
    // Steam's interface comes back by itself; on the stand it only learns of the new builds.
    User: { StartRestart: steamRestarted },
    Apps: {
      RegisterForGameActionStart: () => ({ unregister: () => undefined }),
      // Steam tells of the cloud of two of the stand's removed games, and of the launch options and
      // the Proton builds of the games FSR 4 fits; of the others it says nothing.
      RegisterForAppDetails: (appId: number, tell: (details: object) => void) => {
        const cloud = CLOUD[appId];
        if (cloud !== undefined) {
          setTimeout(() => {
            const saves = { bCloudAvailable: cloud, bCloudEnabledForApp: cloud, bCloudEnabledForAccount: true };
            tell({ strLaunchOptions: "", ...saves });
          }, 50);
        }
        const setup = setups.get(appId);
        if (setup === undefined) return { unregister: () => undefined };
        const told = watchers.get(appId) ?? new Set();
        watchers.set(appId, told.add(tell));
        setTimeout(() => {
          const now = setups.get(appId);
          if (now !== undefined && told.has(tell)) tell(now);
        }, 50);
        return { unregister: () => told.delete(tell) };
      },
      SetAppLaunchOptions: (appId: number, options: string) => {
        change(appId, { strLaunchOptions: options });
      },
      SetShortcutLaunchOptions: (appId: number, options: string) => {
        change(appId, { strLaunchOptions: options });
      },
      // An empty name gives the choice back to Steam.
      SpecifyCompatTool: (appId: number, name: string) => {
        const chosen = { strCompatToolName: name, strCompatToolDisplayName: name, nCompatToolPriority: 250 };
        change(appId, name === "" ? STEAMS_OWN : chosen);
        buildAssigned(appId, name);
      },
    },
  },
  appStore: {
    GetAppOverviewByAppID: (appId: number) => (NAMES[appId] === undefined ? null : { display_name: NAMES[appId] }),
  },
  SteamUIStore: { GamepadUIAudio: { PlayNavSound: () => undefined } },
  DeckyBackend: { call: () => Promise.resolve({ current: params.get("decky") ?? "v3.3.1" }) },
});
// "?release=1.2.0" stands for the latest release on GitHub and "?release=none" for no answer; without
// it, "Check for updates" asks GitHub itself. GE-Proton's latest release is always the stand's own:
// 11-16, 11-17 with "?fsr4=update" and "?fsr4=spare", or no answer with "?fsr4fail".
const release = params.get("release");
const askGitHub = window.fetch.bind(window);
window.fetch = (input, init) => {
  const address = input instanceof Request ? input.url : String(input);
  if (address === LATEST_BUILD) {
    const newer = ["update", "spare"].includes(params.get("fsr4") ?? "");
    const tag = newer ? FSR4_NEWER : FSR4_BUILD.replace("-x86_64", "");
    const archive = `${tag}-x86_64.tar.gz`;
    const sums = archive.replace(".tar.gz", ".sha512sum");
    const arm = archive.replace("x86_64", "aarch64");
    const digest = `sha256:${"0".repeat(64)}`;
    const page = `https://github.com/GloriousEggroll/proton-ge-custom/releases/download/${tag}`;
    return params.has("fsr4fail")
      ? Promise.reject(new TypeError("Failed to fetch"))
      : Promise.resolve(
          Response.json({
            tag_name: tag,
            assets: [
              // As GitHub lists them: the archive for ARM comes first.
              { name: arm, browser_download_url: `${page}/${arm}`, size: 682_489_250, digest },
              { name: sums, browser_download_url: `${page}/${sums}`, size: 163, digest: null },
              { name: archive, browser_download_url: `${page}/${archive}`, size: 598_727_793, digest },
            ],
          }),
        );
  }
  if (release === null) return askGitHub(input, init);
  const page = `https://github.com/lexdrev/origami/releases/tag/v${release}`;
  return release === "none"
    ? Promise.reject(new TypeError("Failed to fetch"))
    : Promise.resolve(
        Response.json({
          tag_name: `v${release}`,
          html_url: page,
          assets: [{ name: "ORIGAMI.zip", browser_download_url: `${page}/ORIGAMI.zip`, digest: `sha256:${"0".repeat(64)}` }],
        }),
      );
};

// "?sharpread" is the Service screen's notice read before: with "?sharpblocked" or "?sharplaunch"
// the Service tile counts nothing.
if (params.has("sharpread")) readNotices.set([takenNotice("Frame Plugin"), takenNotice(null)]);

function Frame({ title, children }: { title: string; children: ReactNode }) {
  return (
    <figure className="frame">
      <figcaption>{title}</figcaption>
      <div className="panel">{children}</div>
    </figure>
  );
}

/** Decky's frame around an open plugin: its title row with the back button and ORIGAMI's title, then the content. */
function DeckyPluginView({ children }: { children: ReactNode }) {
  return (
    <>
      <div className="decky-title">
        <span className="decky-back" aria-hidden="true">
          ←
        </span>
        <PluginTitle />
      </div>
      <div className="decky-content">{children}</div>
    </>
  );
}

// "?frames=de" shows every frame below in that language, whatever it is made for: all the screens
// of a language side by side.
const framesIn = LANGUAGES.find((language) => language === params.get("frames"));

function Static({ language, children }: { language: Language; children: ReactNode }) {
  return (
    <I18nProvider language={framesIn ?? language}>
      <div className="decky-content">
        <div className="og-root" lang={messagesFor(framesIn ?? language).locale}>
          {children}
        </div>
      </div>
    </I18nProvider>
  );
}

function Stand() {
  return (
    <>
      <style>{styles}</style>
      <main className="frames">
        <Frame title="Interactive (Tab, Enter, Esc)">
          <DeckyPluginView>
            <App />
          </DeckyPluginView>
        </Frame>
        <Frame title="Main · EN">
          <Static language="en">
            <MainScreen />
          </Static>
        </Frame>
        <Frame title="Power · RU">
          <Static language="ru">
            <PowerScreen />
          </Static>
        </Frame>
        <Frame title="Display & Light · RU">
          <Static language="ru">
            <DisplayScreen />
          </Static>
        </Frame>
        <Frame title="Gamepad · RU">
          <Static language="ru">
            <GamepadScreen />
          </Static>
        </Frame>
        <Frame title="Sound · RU">
          <Static language="ru">
            <SoundScreen />
          </Static>
        </Frame>
        <Frame title="Sound · EN">
          <Static language="en">
            <SoundScreen />
          </Static>
        </Frame>
        <Frame title="Service · RU">
          <Static language="ru">
            <ServiceScreen />
          </Static>
        </Frame>
        <Frame title="Service · EN">
          <Static language="en">
            <ServiceScreen />
          </Static>
        </Frame>
        <Frame title="Cleanup · RU">
          <Static language="ru">
            <CleanupScreen />
          </Static>
        </Frame>
        <Frame title="Cleanup · EN">
          <Static language="en">
            <CleanupScreen />
          </Static>
        </Frame>
        <Frame title="FSR 4 · RU">
          <Static language="ru">
            <Fsr4Screen />
          </Static>
        </Frame>
        <Frame title="FSR 4 · EN">
          <Static language="en">
            <Fsr4Screen />
          </Static>
        </Frame>
        <Frame title="Overlay · RU">
          <Static language="ru">
            <OverlayScreen />
          </Static>
        </Frame>
        <Frame title="Overlay · EN">
          <Static language="en">
            <OverlayScreen />
          </Static>
        </Frame>
        <Frame title="What to show · RU">
          <Static language="ru">
            <OverlayBlocksScreen />
          </Static>
        </Frame>
        <Frame title="What to show · EN">
          <Static language="en">
            <OverlayBlocksScreen />
          </Static>
        </Frame>
        <Frame title="Armoury Crate · RU">
          <Static language="ru">
            <ArmouryCrateScreen />
          </Static>
        </Frame>
        <Frame title="Settings · RU">
          <Static language="ru">
            <SettingsScreen />
          </Static>
        </Frame>
        <Frame title="Language · RU">
          <Static language="ru">
            <LanguageScreen />
          </Static>
        </Frame>
        <Frame title="Quick access tab · RU">
          <Static language="ru">
            <QamTabScreen />
          </Static>
        </Frame>
        <Frame title="System changes · RU">
          <Static language="ru">
            <ChangesScreen />
          </Static>
        </Frame>
      </main>
    </>
  );
}

// The quick access column as on the console: Notifications, Friends, Quick settings, Performance,
// Soundtracks, Help, Decky.
quickAccessColumn.set({
  tabs: [0, 3, 4, 5, 7, 6, 999].map((key) => ({ key, title: null })),
  arranger: null,
});
void loadAll();
watchBackendStart();
// "?game" in the address stands for a game Steam runs (mocks/decky-ui.tsx).
watchRunningGame();
recordFanHistory();
const container = document.getElementById("root");
if (container === null) throw new Error("No #root element");
createRoot(container).render(<Stand />);
