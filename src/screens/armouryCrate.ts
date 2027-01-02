// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { ButtonAction, Info, SteamButton, SteamButtons } from "../backend";
import type { ActionText, Messages } from "../i18n";

export const STEAM_BUTTONS: readonly SteamButton[] = ["l4", "l5", "r4", "r5"];

/** An option of the lists: an action, or Steam's rear buttons together, with a strip to pick one. */
export type ActionOption = Exclude<ButtonAction, SteamButton> | "steam";

const COMMON: readonly ActionOption[] = [
  "origami",
  "steam",
  "magnifier",
  "screenshot",
  "lighting",
  "quick_access",
  "performance",
  "monitoring",
  "overlay",
  "keyboard",
];

/** What a press does with nothing assigned, by the system itself; null where it does nothing. */
export type SystemAction = SteamButton | "keyboard" | null;

export interface SystemActions {
  press: SystemAction;
  hold: SystemAction;
}

/** Bazzite's overlay menu takes the short press from Steam's keyboard, which has it on SteamOS. */
export function systemActions({ overlayMenu, steamButtons }: Info): SystemActions {
  return { press: overlayMenu ? null : "keyboard", hold: steamButtons.held };
}

/** Where the system does something by itself, that is what "none" shows as, so "nothing" is no choice. */
function withNothing(options: readonly ActionOption[], given: SystemAction): readonly ActionOption[] {
  return given === null ? [...options, "none"] : options;
}

export function pressOptions(given: SystemAction): readonly ActionOption[] {
  return withNothing(COMMON, given);
}

/** Closing the game is here only: it waits for the button to be held a second time. */
export function holdOptions(given: SystemAction): readonly ActionOption[] {
  return withNothing([...COMMON, "close_game"], given);
}

function isSteamButton(action: ButtonAction | null): action is SteamButton {
  return STEAM_BUTTONS.some((button) => button === action);
}

/** The rear button Steam gets with this action; `given` is what the system sends by itself. */
export function steamButtonOf(action: ButtonAction, given: SystemAction): SteamButton | null {
  const done = action === "none" ? given : action;
  return isSteamButton(done) ? done : null;
}

export function optionOf(action: ButtonAction, given: SystemAction): ActionOption {
  const done = action === "none" ? (given ?? "none") : action;
  return isSteamButton(done) ? "steam" : done;
}

/** ORIGAMI leaves the button the system sends to the system, or Steam would get it twice. */
export function actionOf(button: SteamButton, given: SystemAction): ButtonAction {
  return button === given ? "none" : button;
}

/** A button nothing else on the console sends, for the first pick; `other` is what the other press has. */
export function freeSteamButton({ rear, held }: SteamButtons, other: SteamButton | null): SteamButton {
  const free = STEAM_BUTTONS.filter((button) => button !== held && !rear.includes(button));
  return free.find((button) => button !== other) ?? free[0] ?? "l5";
}

export function buttonName(button: SteamButton): string {
  return button.toUpperCase();
}

export function optionText(option: ActionOption, t: Messages): ActionText {
  if (option === "steam") return t.armouryCrate.steamButton;
  return option === "none" ? t.armouryCrate.nothing : t.armouryCrate.actions[option];
}

function summaryName(action: ButtonAction, given: SystemAction, t: Messages): string {
  const button = steamButtonOf(action, given);
  if (button !== null) return t.armouryCrate.steamButtonNamed(buttonName(button));
  return optionText(optionOf(action, given), t).name;
}

/** The line under the button on the Gamepad screen; null while nothing is assigned, which is a problem. */
export function armouryCrateSummary(
  press: ButtonAction,
  hold: ButtonAction,
  system: SystemActions,
  t: Messages,
): string | null {
  if (press === "none" && hold === "none") return null;
  return t.armouryCrate.summary(summaryName(press, system.press, t), summaryName(hold, system.hold, t));
}
