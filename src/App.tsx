// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect, useRef, type ComponentType } from "react";

import { missingBackend } from "./backendStart";
import { I18nProvider, messagesFor, useMessages } from "./i18n";
import { useCurrentScreen, type ScreenId } from "./navigation";
import { ArmouryCrateScreen } from "./screens/ArmouryCrateScreen";
import { ChangesScreen } from "./screens/ChangesScreen";
import { CustomColourScreen } from "./screens/CustomColourScreen";
import { DisplayScreen, GameLightingScreen } from "./screens/DisplayScreen";
import { FansScreen, GameFansScreen } from "./screens/FansScreen";
import { Fsr4Screen } from "./screens/Fsr4Screen";
import { GamepadScreen, GameVibrationScreen } from "./screens/GamepadScreen";
import { LanguageScreen } from "./screens/LanguageScreen";
import { MainScreen } from "./screens/MainScreen";
import { OverlayBlocksScreen, OverlayScreen } from "./screens/OverlayScreen";
import {
  FanProfilesScreen,
  GameProfilesScreen,
  GameSoundsScreen,
  LightingProfilesScreen,
  SharpnessProfilesScreen,
  VibrationProfilesScreen,
} from "./screens/GameProfilesScreen";
import { GameProfileScreen, PowerScreen } from "./screens/PowerScreen";
import { QamTabScreen } from "./screens/QamTabScreen";
import { CleanupScreen } from "./screens/CleanupScreen";
import { ServiceScreen, SharpnessProfileScreen } from "./screens/ServiceScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import { GameSoundScreen, SoundScreen } from "./screens/SoundScreen";
import { actionError, reloadFailed, settings, useLanguage } from "./state";
import { useStore } from "./store";
import { checkDaily } from "./updates";
import { Alert } from "./ui/blocks";
import { ScrollBar } from "./ui/scrollbar";
import { useScreenPlace } from "./ui/screenPlace";
import { styles } from "./ui/styles";

const screens: Record<ScreenId, ComponentType> = {
  main: MainScreen,
  power: PowerScreen,
  fans: FansScreen,
  fanProfiles: FanProfilesScreen,
  fanProfile: GameFansScreen,
  sound: SoundScreen,
  gameProfiles: GameProfilesScreen,
  gameProfile: GameProfileScreen,
  gameSounds: GameSoundsScreen,
  gameSound: GameSoundScreen,
  service: ServiceScreen,
  cleanup: CleanupScreen,
  fsr4: Fsr4Screen,
  sharpnessProfiles: SharpnessProfilesScreen,
  sharpnessProfile: SharpnessProfileScreen,
  display: DisplayScreen,
  lightingProfiles: LightingProfilesScreen,
  lightingProfile: GameLightingScreen,
  customColour: CustomColourScreen,
  gamepad: GamepadScreen,
  vibrationProfiles: VibrationProfilesScreen,
  vibrationProfile: GameVibrationScreen,
  armouryCrate: ArmouryCrateScreen,
  overlay: OverlayScreen,
  overlayBlocks: OverlayBlocksScreen,
  settings: SettingsScreen,
  language: LanguageScreen,
  qamTab: QamTabScreen,
  changes: ChangesScreen,
};

export function App() {
  const CurrentScreen = screens[useCurrentScreen()];
  const current = useStore(settings);
  const daily = current.status === "ready" && current.value.updateCheck;
  const root = useRef<HTMLDivElement>(null);
  const language = useLanguage();
  useScreenPlace(root);
  // The quick access menu mounts the view each time it opens: what failed then gets another try.
  useEffect(() => {
    void reloadFailed();
  }, []);
  // The daily update check asks GitHub as ORIGAMI opens, once a day; switched on, it asks at once.
  useEffect(() => {
    if (daily) void checkDaily();
  }, [daily]);

  return (
    <I18nProvider language={language}>
      {/* The style element renders inside the quick access window, which is a separate document. */}
      <style>{styles}</style>
      {/* The language is told to the browser: it picks the Chinese shapes of the characters by it. */}
      <div className="og-root" lang={messagesFor(language).locale} ref={root}>
        <ScrollBar />
        <MissingBackend />
        <ActionError />
        <CurrentScreen />
      </div>
    </I18nProvider>
  );
}

/** Without the backend the screens stay empty; this says why, until its first answer comes. */
function MissingBackend() {
  const t = useMessages();
  const missing = useStore(missingBackend);
  const loaded = useStore(settings).status === "ready";
  if (missing === null || loaded) return null;
  return missing.reason === "oldDecky" ? (
    <Alert title={t.errors.notStarted}>{t.errors.oldDecky(missing.deckyVersion)}</Alert>
  ) : (
    <Alert title={t.errors.notResponding}>{t.errors.restart}</Alert>
  );
}

function ActionError() {
  const t = useMessages();
  const error = useStore(actionError);
  return error === null ? null : <Alert title={t.errors.backend}>{error}</Alert>;
}
