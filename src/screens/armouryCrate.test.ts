// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";

import type { Info, SteamButtons } from "../backend";
import { en } from "../i18n/en";
import { ru } from "../i18n/ru";
import {
  actionOf,
  armouryCrateSummary,
  freeSteamButton,
  holdOptions,
  optionOf,
  pressOptions,
  steamButtonOf,
  systemActions,
} from "./armouryCrate";

const bazzite: SteamButtons = { rear: ["l4", "r4"], held: "l5" };
const steamos: SteamButtons = { rear: ["l5", "r5"], held: null };
const onBazzite = systemActions({ overlayMenu: true, steamButtons: bazzite } as Info);
const onSteamos = systemActions({ overlayMenu: false, steamButtons: steamos } as Info);

describe("Armoury Crate button summary", () => {
  it("names both presses", () => {
    expect(armouryCrateSummary("origami", "none", onBazzite, ru)).toBe("Коротко: ORIGAMI · долго: L5 в Steam");
    expect(armouryCrateSummary("none", "quick_access", onBazzite, en)).toBe("Short: Nothing · long: Steam quick access");
    expect(armouryCrateSummary("l4", "r4", onSteamos, en)).toBe("Short: L4 in Steam · long: R4 in Steam");
  });

  it("promises no L5 on a long press where Steam gets none", () => {
    expect(armouryCrateSummary("origami", "none", onSteamos, ru)).toBe("Коротко: ORIGAMI · долго: Ничего");
  });

  it("names the keyboard SteamOS shows on a short press left alone", () => {
    expect(armouryCrateSummary("none", "r4", onSteamos, ru)).toBe("Коротко: Экранная клавиатура · долго: R4 в Steam");
  });

  it("is a problem while nothing is assigned", () => {
    expect(armouryCrateSummary("none", "none", onBazzite, ru)).toBeNull();
    expect(armouryCrateSummary("l5", "none", onBazzite, ru)).toBe("Коротко: L5 в Steam · долго: L5 в Steam");
  });
});

describe("a short press left alone", () => {
  it("is nothing on Bazzite and the one keyboard of the list on SteamOS", () => {
    expect(pressOptions(onBazzite.press)).toContain("none");
    expect(optionOf("none", onBazzite.press)).toBe("none");
    expect(pressOptions(onSteamos.press)).not.toContain("none");
    expect(pressOptions(onSteamos.press)).toContain(optionOf("none", onSteamos.press));
    expect(optionOf("none", onSteamos.press)).toBe("keyboard");
  });
});

describe("Steam's rear buttons", () => {
  it("start with one the console does not send itself", () => {
    expect(freeSteamButton(bazzite, "l5")).toBe("r5");
    expect(freeSteamButton(steamos, null)).toBe("l4");
    expect(freeSteamButton(steamos, "l4")).toBe("r4");
    expect(freeSteamButton(bazzite, "r5")).toBe("r5");
  });

  it("leave the held button's own to the system", () => {
    expect(actionOf("l5", bazzite.held)).toBe("none");
    expect(actionOf("r5", bazzite.held)).toBe("r5");
    expect(actionOf("l5", steamos.held)).toBe("l5");
  });

  it("are one option of the list", () => {
    expect(optionOf("none", bazzite.held)).toBe("steam");
    expect(steamButtonOf("none", bazzite.held)).toBe("l5");
    expect(optionOf("none", steamos.held)).toBe("none");
    expect(optionOf("r4", steamos.held)).toBe("steam");
    expect(steamButtonOf("overlay", bazzite.held)).toBeNull();
  });

  it("stand in for nothing on a long press only where the system sends one", () => {
    expect(holdOptions(bazzite.held)).not.toContain("none");
    expect(holdOptions(steamos.held)).toContain("none");
  });
});
