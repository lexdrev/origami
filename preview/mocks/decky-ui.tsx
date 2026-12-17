// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

// Browser stand-in for Steam's Focusable: Tab moves focus, Enter or a click activates,
// Escape stands for the B button. Focus gets focusClassName, like on the console.

import type { FocusableProps, GamepadEvent } from "@decky/ui";
import { forwardRef, useState, type KeyboardEvent } from "react";

// ORIGAMI does not read the event details, so the stand sends none.
function gamepadEvent(): GamepadEvent {
  return new CustomEvent("vgp_onbuttondown");
}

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
    focusWithinClassName,
    // The stand has no D-pad; Tab and the keyboard stand in for it.
    onGamepadDirection: _onGamepadDirection,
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
export const GamepadButton = { DIR_LEFT: 11, DIR_RIGHT: 12 } as const;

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

// Steam's own code; the stand has none, so Steam's stores read as missing.
export const findModuleExport = () => undefined;
export const findVar = () => undefined;

// Steam's quick access menu, which ORIGAMI patches to place its own tab; the stand never places it.
export const afterPatch = () => ({ unpatch: () => undefined });
export const createReactTreePatcher = () => () => undefined;
export const findInReactTree = () => undefined;
export const getReactRoot = () => null;
