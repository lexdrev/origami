// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

// Browser stand-in for Steam's Focusable: Tab moves focus, Enter or a click activates, Escape stands
// for the B button and X for the X button. The arrows are the D-pad for an element that takes it,
// and move no focus. Focus gets focusClassName, like on the console.

import type { FocusableProps, GamepadEvent } from "@decky/ui";
import { forwardRef, useState, type KeyboardEvent } from "react";

// ORIGAMI reads only the D-pad's button from the event details.
function gamepadEvent(button = 0): GamepadEvent {
  // Steam's numbers, which @decky/ui types as its enums.
  // eslint-disable-next-line @typescript-eslint/no-unsafe-enum-assignment
  return new CustomEvent("vgp_onbuttondown", { detail: { button, source: 0 } });
}

const ARROWS: Partial<Record<string, number>> = { ArrowUp: 9, ArrowDown: 10, ArrowLeft: 11, ArrowRight: 12 };

/** Steam's navigation properties ORIGAMI passes that @decky/ui does not type (src/ui/scrollTop.ts). */
interface Navigation {
  scrollIntoViewWhenChildFocused?: boolean;
  fnScrollIntoViewHandler?: unknown;
}

export const Focusable = forwardRef<HTMLDivElement, FocusableProps & Navigation>(function Focusable(props, ref) {
  const {
    children,
    className,
    focusClassName,
    onActivate,
    onCancelButton,
    noFocusRing,
    onOKActionDescription,
    onCancelActionDescription,
    onSecondaryButton,
    onSecondaryActionDescription,
    focusWithinClassName,
    onGamepadDirection,
    // Steam's navigation tree; the browser moves focus and scrolls by itself.
    preferredFocus: _preferredFocus,
    navEntryPreferPosition: _navEntryPreferPosition,
    scrollIntoViewWhenChildFocused: _scrollIntoViewWhenChildFocused,
    fnScrollIntoViewHandler: _fnScrollIntoViewHandler,
    ...attributes
  } = props;
  const [focused, setFocused] = useState(false);
  const interactive = onActivate !== undefined;

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (interactive && event.target === event.currentTarget && event.key === "Enter") {
      onActivate(gamepadEvent());
    } else if (event.key === "Escape" && onCancelButton) {
      event.stopPropagation();
      onCancelButton(gamepadEvent());
    } else if (event.key === "x" && onSecondaryButton) {
      onSecondaryButton(gamepadEvent());
    } else if (onGamepadDirection && ARROWS[event.key] !== undefined) {
      onGamepadDirection(gamepadEvent(ARROWS[event.key]));
      event.preventDefault();
    }
  };

  return (
    <div
      ref={ref}
      {...attributes}
      className={[className, focused && focusClassName].filter(Boolean).join(" ")}
      tabIndex={interactive ? 0 : undefined}
      onFocus={(event) => {
        if (event.target === event.currentTarget) setFocused(true);
      }}
      onBlur={() => {
        setFocused(false);
      }}
      onClick={
        interactive
          ? () => {
              onActivate(gamepadEvent());
            }
          : undefined
      }
      onKeyDown={onKeyDown}
    >
      {children}
    </div>
  );
});

// The D-pad buttons ORIGAMI reads, with Steam's numbers; Tab stands in for them on the stand.
export const GamepadButton = { DIR_UP: 9, DIR_DOWN: 10, DIR_LEFT: 11, DIR_RIGHT: 12 } as const;

// Steam's window store and navigation; the stand has no quick access menu or routes. "?game" in the
// address stands for a game Steam runs.
export const Router = {
  get MainRunningApp() {
    return new URLSearchParams(location.search).has("game")
      ? { appid: 1920490, display_name: "The Outer Worlds: Spacer's Choice Edition" }
      : undefined;
  },
};
export const Navigation = {
  Navigate: () => undefined,
  NavigateToExternalWeb: () => undefined,
  CloseSideMenus: () => undefined,
};

// Steam's own code; the stand has none, so Steam's stores read as missing. "?steamlevel=2" gives it
// the store of the performance overlay, at that level of Steam's EGraphicsPerfOverlayLevel.
export const findModuleExport = () => undefined;
const steamLevel = new URLSearchParams(location.search).get("steamlevel");
class PerfSettings {
  static store = new PerfSettings();
  static Get() {
    return PerfSettings.store;
  }

  msgSettingsGlobal = { perf_overlay_level: Number(steamLevel) };

  SetPerfOverlayLevel(level: number) {
    this.msgSettingsGlobal = { perf_overlay_level: level };
  }
}
export const findVar = (test: (value: unknown) => boolean) =>
  steamLevel !== null && test(PerfSettings) ? PerfSettings : undefined;

// Steam's quick access menu, which ORIGAMI patches to place its own tab; the stand never places it.
export const afterPatch = () => ({ unpatch: () => undefined });
export const createReactTreePatcher = () => () => undefined;
export const findInReactTree = () => undefined;
export const getReactRoot = () => null;
