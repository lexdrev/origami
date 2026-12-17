// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterPatch, createReactTreePatcher, findInReactTree, getReactRoot, type Patch } from "@decky/ui";
import { Component, createElement, useEffect, type ElementType, type ReactNode } from "react";

import { runningPlugins } from "./deckyPlugins";
import { mainWindow, ORIGAMI_TAB, QuickAccessTab, SideMenu, steamTab } from "./quickAccess";
import { findInSteam } from "./steamModules";
import { createStore, useStore } from "./store";
import { FIRST_TAB, quickAccessColumn, type Arranger, type TabPosition } from "./tabPosition";

/** Entry of Steam's quick access tab list; Decky marks the entries it adds with `decky`. */
interface SteamTab {
  key: number;
  title?: unknown;
  /** The tab's icon in the column. */
  tab?: ReactNode;
  panel?: ReactNode;
  decky?: boolean;
}

export interface TabContent {
  title: ReactNode;
  icon: ReactNode;
  content: ReactNode;
}

/**
 * Whether the quick access menu is open, as Steam renders it. Decky tells its tabs through a state of
 * its own, which a plugin that replaces Decky's tab render can leave unset for ORIGAMI's tab: then
 * the screen there took the menu for closed and its readings stood still (2026-11-05, with Panel de
 * Control). The column ORIGAMI wraps gets the menu's own flag on every render.
 */
export const quickAccessOpen = createStore<boolean>(false);

export interface OwnTab {
  /** Shows or hides ORIGAMI's tab and moves it to `position`. */
  apply: (enabled: boolean, position: TabPosition) => void;
  /** Whether ORIGAMI's tab is switched on: the column has it from its next render. */
  shown: () => boolean;
  dispose: () => void;
}

// The tabs hook of Decky Loader 3.3 (frontend/src/tabs-hook.tsx): the list of plugin tabs, and a
// render anyone can call to have them added to Steam's list. Decky Loader 4 has neither.
interface DeckyTabsHook {
  tabs: readonly { id: number }[];
  add: (tab: TabContent & { id: number }) => void;
  removeById: (id: number) => void;
  render: (tabs: SteamTab[], visible: boolean) => void;
}

declare global {
  interface Window {
    DeckyPluginLoader?: { tabsHook?: unknown; deckyState?: unknown };
  }
}

function isTabsHook(value: unknown): value is DeckyTabsHook {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    Array.isArray(candidate.tabs) &&
    typeof candidate.add === "function" &&
    typeof candidate.removeById === "function" &&
    typeof candidate.render === "function"
  );
}

/** Whether Decky's own render fills Steam's list rather than another plugin's replacement. */
function deckyRendersTabs(hook: DeckyTabsHook): boolean {
  const prototype: unknown = Object.getPrototypeOf(hook);
  return (
    typeof prototype === "object" && prototype !== null && "render" in prototype && prototype.render === hook.render
  );
}

// Plugins known to replace Decky's render, by the global symbol each leaves on the hook while its
// replacement is in place, with their names as Decky lists them.
export const KNOWN_ARRANGERS = [{ marker: Symbol.for("panel-de-control.qam-render-adapter"), name: "Panel de Control" }];

/** The plugin that arranges the column, or null when Decky's own render is in place. */
function arrangerOf(hook: DeckyTabsHook): Arranger | null {
  if (deckyRendersTabs(hook)) return null;
  const name = KNOWN_ARRANGERS.find(({ marker }) => marker in hook)?.name ?? null;
  const running = runningPlugins();
  return { name, running: name === null || running === null || running.includes(name) };
}

const isOwnTab = (tab: SteamTab) => tab.key === ORIGAMI_TAB;

/** Moves the tab `key` to `position`; a position before a tab that is not there means the end. */
export function placeTab(tabs: SteamTab[], key: number, position: TabPosition): void {
  const from = tabs.findIndex((tab) => tab.key === key);
  if (from < 0) return;
  const [moved] = tabs.splice(from, 1);
  if (moved === undefined) return;
  const anchor = position === FIRST_TAB ? 0 : tabs.findIndex((tab) => tab.key === position);
  tabs.splice(anchor < 0 ? tabs.length : anchor, 0, moved);
}

/**
 * Undoes what Decky's own render does to a list it filled before a tab was added or removed:
 * the first entry of each registered tab stays (its panel is the mounted one), the copies appended
 * after it go, and so does ORIGAMI's entry once ORIGAMI is no longer registered. Entries Decky
 * does not know about are left alone.
 */
export function repairDeckyTabs(tabs: SteamTab[], registered: ReadonlySet<number>): void {
  const seen = new Set<number>();
  const kept = tabs.filter((tab) => {
    if (tab.decky !== true) return true;
    if (isOwnTab(tab) && !registered.has(ORIGAMI_TAB)) return false;
    if (!registered.has(tab.key)) return true;
    if (seen.has(tab.key)) return false;
    seen.add(tab.key);
    return true;
  });
  if (kept.length !== tabs.length) tabs.splice(0, tabs.length, ...kept);
}

/** How ORIGAMI's entry gets into Steam's list and out of it. */
interface TabSource {
  /** Whether the tab is to be in the column. */
  wanted: () => boolean;
  want: (enabled: boolean) => void;
  /** Brings one of Steam's lists in line with that, the tab at `position`; returns who arranges the column. */
  settle: (tabs: SteamTab[], visible: boolean, position: TabPosition) => Arranger | null;
  /** Takes the tab out for good, also out of the lists that still hold its entry. */
  release: (columns: Iterable<SteamTab[]>) => void;
}

// Decky Loader 3.3 adds its plugins' tabs to Steam's list whenever the menu renders, with its error
// boundary and the visibility state @decky/api reads. Steam memoizes that list, and Decky's render
// only counts its own entries in it: when the count is off it appends every tab again, and it never
// takes one out. Plugins that change tabs at runtime may replace the render with a reconciler of
// their own, which fails once anyone else edits Decky's entries. ORIGAMI never replaces the render
// and edits Decky's entries only while Decky's own render is in place.
function throughDecky(hook: DeckyTabsHook, tab: TabContent): TabSource {
  const registered = () => hook.tabs.some((entry) => entry.id === ORIGAMI_TAB);
  return {
    wanted: registered,
    want(enabled) {
      if (enabled && !registered()) hook.add({ id: ORIGAMI_TAB, ...tab });
      else if (!enabled && registered()) hook.removeById(ORIGAMI_TAB);
    },
    settle(tabs, visible, position) {
      // Decky adds tabs to Steam's list only while the menu renders, so a change made since then
      // is handed to it, or to the plugin that replaced its render, here.
      if (registered() !== tabs.some(isOwnTab)) hook.render(tabs, visible);
      const arranger = arrangerOf(hook);
      if (arranger === null) {
        repairDeckyTabs(tabs, new Set(hook.tabs.map((entry) => entry.id)));
        placeTab(tabs, ORIGAMI_TAB, position);
      }
      return arranger;
    },
    release(columns) {
      if (!registered()) return;
      hook.removeById(ORIGAMI_TAB);
      // Decky's own render never takes a tab out of a list it has filled; a plugin that replaced
      // the render takes ORIGAMI's entry out itself on the next render.
      if (!deckyRendersTabs(hook)) return;
      for (const tabs of columns) {
        const index = tabs.findIndex(isOwnTab);
        if (index >= 0) tabs.splice(index, 1);
      }
    },
  };
}

/** Steam's menu has nothing around a tab's content: an error thrown there would take the menu down. */
class PanelBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override componentDidCatch(error: unknown) {
    console.error("ORIGAMI: its quick access tab failed", error);
  }

  override render() {
    return this.state.failed ? null : this.props.children;
  }
}

// Decky Loader 4 (frontend/src/hooks/tabs.tsx) fills Steam's list from a component of its own, which
// nothing outside can call, and still appends every tab again when the count of its entries is off.
// There ORIGAMI stays out of that count: its entry is its own, without Decky's mark, and ORIGAMI
// alone puts it into Steam's list and takes it out.
function ownEntry(tab: TabContent): TabSource {
  const entry: SteamTab = {
    key: ORIGAMI_TAB,
    title: tab.title,
    tab: tab.icon,
    panel: createElement(PanelBoundary, null, tab.content),
  };
  let wanted = false;
  const settle = (tabs: SteamTab[]) => {
    // Any other entry with ORIGAMI's key was left by a copy of ORIGAMI that is gone.
    const kept = tabs.filter((other) => !isOwnTab(other) || (other === entry && wanted));
    if (kept.length !== tabs.length) tabs.splice(0, tabs.length, ...kept);
    if (wanted && !tabs.includes(entry)) tabs.push(entry);
  };
  return {
    wanted: () => wanted,
    want(enabled) {
      wanted = enabled;
    },
    settle(tabs, _visible, position) {
      settle(tabs);
      placeTab(tabs, ORIGAMI_TAB, position);
      return null;
    },
    release(columns) {
      wanted = false;
      for (const tabs of columns) settle(tabs);
    },
  };
}

function propsOf(node: unknown): Record<string, unknown> | undefined {
  if (typeof node !== "object" || node === null || !("props" in node)) return undefined;
  const props = node.props;
  return typeof props === "object" && props !== null ? (props as Record<string, unknown>) : undefined;
}

interface ReactElementLike {
  type: unknown;
  props: Record<string, unknown>;
}

function isElement(node: unknown): node is ReactElementLike {
  return typeof node === "object" && node !== null && "type" in node && propsOf(node) !== undefined;
}

function isComponent(value: unknown): value is ElementType {
  return typeof value === "function" || (typeof value === "object" && value !== null);
}

function componentSource(value: unknown): string {
  if (typeof value !== "object" || value === null || !("type" in value)) return "";
  // The function's own toString on purpose: Decky has already patched the menu, and its patcher
  // makes the wrapper report the original component's source.
  return typeof value.type === "function" ? value.type.toString() : "";
}

/** Steam renders the menu in a browser view and an embedded variant; Decky patches both. */
function quickAccessRenderers(): object[] {
  const found = ["QuickAccessMenuBrowserView", "QuickAccessMenuEmbedded"]
    .map((name) => findInSteam((value) => componentSource(value).includes(name)))
    .filter((renderer): renderer is object => typeof renderer === "object" && renderer !== null);
  // One component may name both variants; it is patched once.
  return [...new Set(found)];
}

interface Fiber {
  elementType: unknown;
  type: unknown;
  alternate: Fiber | null;
}

function isFiber(value: unknown): value is Fiber {
  return typeof value === "object" && value !== null && "elementType" in value && "type" in value;
}

/** The menu Steam has on screen, once it has rendered one. */
function mountedMenu(renderers: object[]): Fiber | null {
  const container = document.getElementById("root");
  if (container === null) return null;
  const node: unknown = findInReactTree(getReactRoot(container), (candidate: Fiber | null) =>
    renderers.includes(candidate?.elementType as object),
  );
  return isFiber(node) ? node : null;
}

/** A menu already on screen keeps the component it was created with; point it at the patched one. */
function refreshMountedMenu(renderers: object[]): void {
  const node = mountedMenu(renderers);
  if (node === null) return;
  node.type = (node.elementType as { type: unknown }).type;
  if (node.alternate) node.alternate.type = node.type;
}

function renderedProps(node: unknown): Record<string, unknown> | undefined {
  if (typeof node !== "object" || node === null || !("memoizedProps" in node)) return undefined;
  const props = node.memoizedProps;
  return typeof props === "object" && props !== null ? (props as Record<string, unknown>) : undefined;
}

const isTabList = (value: unknown): value is SteamTab[] =>
  Array.isArray(value) &&
  value.length > 0 &&
  value.every((entry: unknown) => typeof (entry as SteamTab | null)?.key === "number");

/**
 * Steam's list in the menu on screen, and whether the menu is open, as its last render left them.
 * ORIGAMI's column wrapper reaches such a menu only when the menu's outer part renders again, which
 * happens as it opens or closes; Decky updating ORIGAMI in place, with the menu open, gets no such
 * render (2026-11-08).
 */
function mountedList(renderers: object[]): { tabs: SteamTab[]; visible: boolean } | null {
  const menu: unknown = (mountedMenu(renderers) as { child?: unknown } | null)?.child;
  if (menu === undefined || menu === null) return null;
  const inner: unknown = findInReactTree(
    menu,
    (node: unknown) => renderedProps(node)?.onFocusNavDeactivated !== undefined,
  );
  const column: unknown = findInReactTree(menu, (node: unknown) => isTabList(renderedProps(node)?.tabs));
  const tabs = renderedProps(column)?.tabs;
  return isTabList(tabs) ? { tabs, visible: renderedProps(inner)?.visible === true } : null;
}

const sameArranger = (a: Arranger | null, b: Arranger | null) =>
  a === null || b === null ? a === b : a.name === b.name && a.running === b.running;

function publishColumn(tabs: SteamTab[], arranger: Arranger | null): void {
  const column = tabs
    .filter((tab) => !isOwnTab(tab))
    .map((tab) => ({ key: tab.key, title: typeof tab.title === "string" ? tab.title : null }));
  const current = quickAccessColumn.get();
  const changed =
    !sameArranger(arranger, current.arranger) ||
    column.length !== current.tabs.length ||
    column.some((tab, i) => tab.key !== current.tabs[i]?.key);
  // The menu is rendering right now; the settings screen re-renders after it, not inside it.
  if (changed) {
    queueMicrotask(() => {
      quickAccessColumn.set({ tabs: column, arranger });
    });
  }
}

/** How long ORIGAMI stays on the tab it passes through when the column does not render there. */
const PASSING_MS = 1000;

/**
 * Steam renders the menu as it opens, closes or changes its tab, and nothing outside can make it
 * render: a tab added to a menu that is open stays undrawn until the owner moves (2026-12-18,
 * ORIGAMI installed over a version without a tab). So ORIGAMI shows another tab of that menu for a
 * moment. Returns the way back, or null where no menu is open or it has no tab to pass through.
 */
function passThroughAnotherTab(tabs: readonly SteamTab[]): (() => void) | null {
  const menus = mainWindow().MenuStore;
  const open = () => {
    const sideMenu: number = menus.GetOpenSideMenu();
    return sideMenu === SideMenu.QuickAccess;
  };
  if (!open()) return null;
  const from: number = menus.GetQuickAccessTab();
  const through = from === ORIGAMI_TAB ? QuickAccessTab.Decky : ORIGAMI_TAB;
  if (!tabs.some((tab) => tab.key === through)) return null;
  menus.OpenQuickAccessMenu(steamTab(through));
  return () => {
    // The owner may have closed the menu or moved to another tab meanwhile.
    const tab: number = menus.GetQuickAccessTab();
    if (open() && tab === through) menus.OpenQuickAccessMenu(steamTab(from));
  };
}

/** Prop under which the wrapped column keeps Steam's component and the menu's visibility. */
const OWN_COLUMN = "origamiColumn";

interface ColumnStash {
  column: ElementType;
  visible: boolean;
}

interface OwnColumnProps {
  tabs: SteamTab[];
  [OWN_COLUMN]: ColumnStash;
  [prop: string]: unknown;
}

interface Placement {
  enabled: boolean;
  position: TabPosition;
}

/**
 * Prepares ORIGAMI's own tab in the quick access menu. Returns null when the menu cannot be
 * extended; ORIGAMI then lives only inside the Decky tab.
 */
export function createOwnTab(tab: TabContent): OwnTab | null {
  const renderers = quickAccessRenderers();
  if (renderers.length === 0) {
    console.warn("ORIGAMI: the quick access menu cannot be extended; ORIGAMI stays inside the Decky tab");
    return null;
  }
  const hook = window.DeckyPluginLoader?.tabsHook;
  const source = isTabsHook(hook) ? throughDecky(hook, tab) : ownEntry(tab);

  const placement = createStore<Placement>({ enabled: false, position: null });
  // Lists Steam has given the menu that still hold ORIGAMI's entry; dispose takes it out of them.
  const columns = new Set<SteamTab[]>();

  // Whether the menu has rendered its column through ORIGAMI's wrapper yet.
  let drawn = false;
  let passed = false;
  // The way back to the tab that was open, while ORIGAMI is passing through another one.
  let back: (() => void) | null = null;
  const comeBack = () => {
    const way = back;
    back = null;
    way?.();
  };
  const drawInOpenMenu = (tabs: SteamTab[]) => {
    if (drawn || passed) return;
    const way = passThroughAnotherTab(tabs);
    if (way === null) return;
    passed = true;
    const givingUp = setTimeout(comeBack, PASSING_MS);
    back = () => {
      clearTimeout(givingUp);
      way();
    };
  };

  const arrange = (tabs: SteamTab[], visible: boolean) => {
    const arranger = source.settle(tabs, visible, placement.get().position);
    for (const known of columns) if (!known.some(isOwnTab)) columns.delete(known);
    if (tabs.some(isOwnTab)) columns.add(tabs);
    publishColumn(tabs, arranger);
  };

  // Steam's tab column, re-rendered on its own when ORIGAMI's tab is switched or moved, so the
  // change shows at once instead of on the menu's next render.
  function OwnTabColumn({ [OWN_COLUMN]: { column, visible }, ...props }: OwnColumnProps) {
    useStore(placement);
    useEffect(() => {
      quickAccessOpen.set(visible);
    }, [visible]);
    useEffect(() => {
      drawn = true;
      comeBack();
    }, []);
    arrange(props.tabs, visible);
    return createElement(column, props);
  }

  // Runs after Decky's patch, which on Decky Loader 3 has already filled Steam's list for this render.
  const findMenu = (tree: unknown): unknown =>
    findInReactTree(tree, (node: unknown) => propsOf(node)?.onFocusNavDeactivated !== undefined);
  const wrapColumn = createReactTreePatcher(
    [findMenu],
    (args: unknown[], tree: unknown) => {
      const node: unknown = findInReactTree(tree, (candidate: unknown) => Array.isArray(propsOf(candidate)?.tabs));
      if (isElement(node) && node.type !== OwnTabColumn && isComponent(node.type)) {
        // The menu's renderer is called with its props, as Decky's patch reads them too.
        const menuProps = args[0];
        const open =
          typeof menuProps === "object" && menuProps !== null && "visible" in menuProps && menuProps.visible === true;
        const stash: ColumnStash = { column: node.type, visible: open };
        node.props = { ...node.props, [OWN_COLUMN]: stash };
        node.type = OwnTabColumn;
      }
      return tree;
    },
    "ORIGAMI tab",
  );
  const patches: Patch[] = renderers.map((renderer) => afterPatch(renderer, "type", wrapColumn));
  refreshMountedMenu(renderers);

  return {
    apply(enabled, position) {
      source.want(enabled);
      const current = placement.get();
      if (current.enabled !== enabled || current.position !== position) placement.set({ enabled, position });
      // A menu on screen that the column wrapper has not reached yet is arranged from here: otherwise
      // Decky Loader 3, finding more of its tabs in Steam's list than it has registered, appends them
      // all again on each of its renders until the menu is closed.
      const mounted = mountedList(renderers);
      if (mounted === null) return;
      arrange(mounted.tabs, mounted.visible);
      if (enabled) drawInOpenMenu(mounted.tabs);
    },
    shown: source.wanted,
    dispose() {
      comeBack();
      for (const patch of patches) patch.unpatch();
      refreshMountedMenu(renderers);
      source.release(columns);
    },
  };
}
