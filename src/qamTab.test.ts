// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterPatch } from "@decky/ui";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createOwnTab, KNOWN_ARRANGERS, placeTab, quickAccessOpen, repairDeckyTabs } from "./qamTab";
import { ORIGAMI_TAB } from "./quickAccess";
import type { Store } from "./store";
import { FIRST_TAB, quickAccessColumn } from "./tabPosition";

type TreeHandler = (args: unknown[], tree: unknown) => unknown;
interface Entry {
  key: number;
  title?: unknown;
  tab?: ReactNode;
  panel?: ReactNode;
  decky?: boolean;
}

// Stand-ins for the parts of @decky/ui that only work inside Steam.
const decky = vi.hoisted(() => ({
  unpatch: vi.fn(),
  menuHandler: null as TreeHandler | null,
  renderer: { type: (): string => "QuickAccessMenuBrowserView" },
  /** Where Steam keeps the menu's renderer: among a module's exports (webpack) or its variables. */
  rendererAmong: { exports: true, variables: false },
  /** The fibers of a menu Steam rendered before ORIGAMI started, or null when there is none. */
  root: null as object | null,
  /** Steam's menu store: the side menu that is open, the quick access tab, and the tabs opened by code. */
  menus: {
    side: 0,
    tab: 999,
    opened: [] as number[],
    GetOpenSideMenu(): number {
      return this.side;
    },
    GetQuickAccessTab(): number {
      return this.tab;
    },
    OpenQuickAccessMenu(tab: number) {
      this.opened.push(tab);
      this.tab = tab;
      this.side = 2;
    },
  },
}));
const browserView = decky.renderer;

vi.mock("@decky/ui", () => {
  // Searches a node and the fibers under it, as @decky/ui does through `child` and `sibling`.
  const find = (node: unknown, filter: (node: unknown) => boolean): unknown => {
    if (typeof node !== "object" || node === null) return undefined;
    if (filter(node)) return node;
    const { child, sibling } = node as { child?: unknown; sibling?: unknown };
    return find(child, filter) ?? find(sibling, filter);
  };
  return {
    afterPatch: vi.fn(() => ({ unpatch: decky.unpatch })),
    createReactTreePatcher: vi.fn((_steps: unknown, handler: TreeHandler) => {
      decky.menuHandler = handler;
      return handler;
    }),
    findInReactTree: find,
    findModuleExport: (test: (value: unknown) => boolean) =>
      decky.rendererAmong.exports && test(decky.renderer) ? decky.renderer : undefined,
    findVar: (test: (value: unknown) => boolean) =>
      decky.rendererAmong.variables && test(decky.renderer) ? decky.renderer : undefined,
    getReactRoot: () => decky.root,
    Router: { WindowStore: { GamepadUIMainWindowInstance: { MenuStore: decky.menus } } },
  };
});

// The column is rendered by calling it, outside React, so its store hook just reads the store.
vi.mock("./store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./store")>()),
  useStore: <T,>(store: Store<T>) => store.get(),
}));

// The column is called as a plain function here, so its effect runs right away.
vi.mock("react", async (importOriginal) => ({
  ...(await importOriginal<typeof import("react")>()),
  useEffect: (effect: () => void) => {
    effect();
  },
}));

const QUICK_SETTINGS = 4;
const SOUNDTRACKS = 7;
const DECKY_TAB = 999;
const QUICK_ACCESS_MENU = 2;
// Steam's column on the console (2026-10-26): Notifications, Friends, Quick settings,
// Performance, Soundtracks, Help, then Decky's tab.
const steamColumn = (): Entry[] => [
  ...[0, 3, 4, 5, 7, 6].map((key) => ({ key })),
  { key: DECKY_TAB, decky: true },
];
const keys = (tabs: Entry[]) => tabs.map((tab) => tab.key);
const content = { title: null, icon: null, content: null };

/** Decky's tabs hook: its render is on the prototype and only counts Decky's entries. */
class DeckyTabsHook {
  tabs: { id: number }[] = [{ id: DECKY_TAB }];

  add(tab: { id: number }) {
    this.tabs.push(tab);
  }

  removeById(id: number) {
    this.tabs = this.tabs.filter((tab) => tab.id !== id);
  }

  render(existing: Entry[]) {
    if (existing.filter((tab) => tab.decky).length === this.tabs.length) return;
    for (const { id } of this.tabs) existing.push({ key: id, decky: true });
  }
}

/**
 * Decky's hook with its render replaced by another plugin's reconciler, which keeps Decky's
 * entries in line with the list and, like the known ones, fails for good once anyone else
 * has changed them since its last render.
 */
function reconcilingHook() {
  const hook = new DeckyTabsHook();
  const state = { failed: false, rendered: [] as number[] };
  hook.render = function (existing: Entry[]) {
    const deckyKeys = keys(existing.filter((tab) => tab.decky)).sort();
    if (state.failed || (state.rendered.length > 0 && deckyKeys.join() !== state.rendered.join())) {
      state.failed = true;
      return;
    }
    const native = existing.filter((tab) => !tab.decky);
    existing.splice(0, existing.length, ...native, ...this.tabs.map(({ id }) => ({ key: id, decky: true })));
    state.rendered = this.tabs.map(({ id }) => id).sort();
  };
  return { hook, state };
}

function setUp(hook: DeckyTabsHook = new DeckyTabsHook()) {
  vi.stubGlobal("window", { DeckyPluginLoader: { tabsHook: hook } });
  return { hook, ownTab: createOwnTab(content) };
}

interface ColumnElement {
  type: unknown;
  props: Record<string, unknown>;
}

function SteamColumn() {
  return null;
}

/** Renders the column as React would: the wrapped component is called with its props. */
function renderColumn(column: ColumnElement) {
  const render = column.type as (props: Record<string, unknown>) => unknown;
  render(column.props);
}

/** A menu Steam has on screen already: its outer part, the inner one with its visibility, and the column. */
function menuOnScreen(tabs: Entry[], visible = true) {
  const column = { memoizedProps: { tabs } };
  const inner = { memoizedProps: { onFocusNavDeactivated: () => undefined, visible }, child: column };
  decky.root = { elementType: decky.renderer, type: decky.renderer.type, alternate: null, child: inner };
  vi.stubGlobal("document", { getElementById: () => ({}) });
}

/** That menu, open on a tab, as the owner has it while Decky installs ORIGAMI. */
function openMenuOnScreen(tabs: Entry[], tab: number) {
  menuOnScreen(tabs);
  decky.menus.side = QUICK_ACCESS_MENU;
  decky.menus.tab = tab;
}

/** One render of the menu: Decky's patch fills the list, then ORIGAMI's runs and the column renders. */
function renderMenu(tabs: Entry[], hook: DeckyTabsHook, visible = true): ColumnElement {
  hook.render(tabs);
  const column: ColumnElement = { type: SteamColumn, props: { tabs, activeTab: 0 } };
  decky.menuHandler?.([{ visible }], column);
  renderColumn(column);
  return column;
}

beforeEach(() => {
  vi.stubGlobal("document", { getElementById: () => null });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(afterPatch).mockClear();
  decky.unpatch.mockClear();
  decky.menuHandler = null;
  decky.renderer = browserView;
  decky.rendererAmong = { exports: true, variables: false };
  decky.root = null;
  Object.assign(decky.menus, { side: 0, tab: DECKY_TAB, opened: [] });
  quickAccessColumn.set({ tabs: [], arranger: null });
  quickAccessOpen.set(false);
  vi.useRealTimers();
});

describe("placeTab", () => {
  it("puts the tab right above Soundtracks", () => {
    const tabs = [...steamColumn(), { key: ORIGAMI_TAB }];

    placeTab(tabs, ORIGAMI_TAB, SOUNDTRACKS);

    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
  });

  it("puts the tab on top or at the end", () => {
    const tabs = [...steamColumn(), { key: ORIGAMI_TAB }];

    placeTab(tabs, ORIGAMI_TAB, FIRST_TAB);
    expect(keys(tabs)[0]).toBe(ORIGAMI_TAB);

    placeTab(tabs, ORIGAMI_TAB, null);
    expect(keys(tabs).at(-1)).toBe(ORIGAMI_TAB);
  });

  it("falls back to the end when its neighbour is gone", () => {
    const tabs = [{ key: ORIGAMI_TAB }, { key: 0 }, { key: DECKY_TAB }];

    placeTab(tabs, ORIGAMI_TAB, SOUNDTRACKS);

    expect(keys(tabs)).toEqual([0, DECKY_TAB, ORIGAMI_TAB]);
  });
});

describe("repairDeckyTabs", () => {
  it("drops the copies Decky appends when a tab is added to a filled list", () => {
    const deckyTab = { key: DECKY_TAB, decky: true };
    const tabs = [{ key: 0 }, deckyTab, { key: DECKY_TAB, decky: true }, { key: ORIGAMI_TAB, decky: true }];

    repairDeckyTabs(tabs, new Set([DECKY_TAB, ORIGAMI_TAB]));

    expect(keys(tabs)).toEqual([0, DECKY_TAB, ORIGAMI_TAB]);
    expect(tabs[1]).toBe(deckyTab);
  });

  it("takes ORIGAMI's entry out once it is no longer registered", () => {
    const tabs = [{ key: 0 }, { key: DECKY_TAB, decky: true }, { key: ORIGAMI_TAB, decky: true }];

    repairDeckyTabs(tabs, new Set([DECKY_TAB]));

    expect(keys(tabs)).toEqual([0, DECKY_TAB]);
  });

  it("leaves entries Decky does not know about alone", () => {
    const tabs = [{ key: 0 }, { key: 42, decky: true }, { key: DECKY_TAB, decky: true }];

    repairDeckyTabs(tabs, new Set([DECKY_TAB]));

    expect(keys(tabs)).toEqual([0, 42, DECKY_TAB]);
  });
});

describe("ORIGAMI's own tab with Decky's own render", () => {
  it("appears above Soundtracks without a second Decky tab", () => {
    const { hook, ownTab } = setUp();
    const tabs = steamColumn();
    renderMenu(tabs, hook);

    ownTab?.apply(true, SOUNDTRACKS);
    renderMenu(tabs, hook);

    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
  });

  it("moves at once, without waiting for the menu to render", () => {
    const { hook, ownTab } = setUp();
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    const column = renderMenu(tabs, hook);

    ownTab?.apply(true, FIRST_TAB);
    renderColumn(column);

    expect(keys(tabs)).toEqual([ORIGAMI_TAB, 0, 3, 4, 5, 7, 6, DECKY_TAB]);
  });

  it("is hidden and comes back", () => {
    const { hook, ownTab } = setUp();
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    const column = renderMenu(tabs, hook);

    ownTab?.apply(false, SOUNDTRACKS);
    renderColumn(column);
    expect(keys(tabs)).toEqual(keys(steamColumn()));

    ownTab?.apply(true, SOUNDTRACKS);
    renderColumn(column);
    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);

    renderMenu(tabs, hook);
    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
  });

  it("leaves the list as Decky expects it when the plugin unloads", () => {
    const { hook, ownTab } = setUp();
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    renderMenu(tabs, hook);

    ownTab?.dispose();
    hook.render(tabs);

    expect(decky.unpatch).toHaveBeenCalled();
    expect(hook.tabs).toEqual([{ id: DECKY_TAB }]);
    expect(keys(tabs)).toEqual(keys(steamColumn()));
  });

  it("arranges a menu already on screen, which its column wrapper reaches only when the menu opens again", () => {
    const tabs = steamColumn();
    menuOnScreen(tabs);
    const { hook, ownTab } = setUp();

    ownTab?.apply(true, SOUNDTRACKS);
    hook.render(tabs);

    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
  });

  it("survives an update in place with the menu open, where Decky appended its tabs on every render", () => {
    const tabs = steamColumn();
    menuOnScreen(tabs);
    const { hook, ownTab: before } = setUp();
    before?.apply(true, SOUNDTRACKS);
    renderMenu(tabs, hook);

    // Decky unloads the old ORIGAMI and starts the new one; the menu stays open, so its outer part
    // does not render and only Decky's patch runs on the next renders.
    before?.dispose();
    const after = createOwnTab(content);
    after?.apply(true, SOUNDTRACKS);
    for (let render = 0; render < 3; render++) hook.render(tabs);

    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
  });

  it("has an open menu draw the tab at once, passing through it and coming back", () => {
    const tabs = steamColumn();
    openMenuOnScreen(tabs, DECKY_TAB);
    const { hook, ownTab } = setUp();

    ownTab?.apply(true, SOUNDTRACKS);
    renderMenu(tabs, hook);

    expect(decky.menus.opened).toEqual([ORIGAMI_TAB, DECKY_TAB]);
  });

  it("tells the settings screen what the column looks like", async () => {
    const { hook, ownTab } = setUp();
    const tabs: Entry[] = [{ key: 5260355, title: "Панель управления" }, ...steamColumn()];
    ownTab?.apply(true, SOUNDTRACKS);

    renderMenu(tabs, hook);
    await Promise.resolve();

    expect(quickAccessColumn.get()).toEqual({
      tabs: [
        { key: 5260355, title: "Панель управления" },
        ...keys(steamColumn()).map((key) => ({ key, title: null })),
      ],
      arranger: null,
    });
  });

  it("tells ORIGAMI's screens whether the menu is open, as Steam renders it", () => {
    const { hook, ownTab } = setUp();
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);

    renderMenu(tabs, hook);
    expect(quickAccessOpen.get()).toBe(true);
    renderMenu(tabs, hook, false);
    expect(quickAccessOpen.get()).toBe(false);
  });

  it("keeps Decky's render in place", () => {
    const { hook, ownTab } = setUp();

    ownTab?.apply(true, SOUNDTRACKS);
    renderMenu(steamColumn(), hook);

    expect(Object.hasOwn(hook, "render")).toBe(false);
  });
});

describe("ORIGAMI's own tab when another plugin replaced Decky's render", () => {
  it("is shown, hidden and shown again by that plugin, which never fails", () => {
    const { hook, state } = reconcilingHook();
    const { ownTab } = setUp(hook);
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    const column = renderMenu(tabs, hook);
    expect(keys(tabs)).toContain(ORIGAMI_TAB);

    ownTab?.apply(false, SOUNDTRACKS);
    renderColumn(column);
    expect(keys(tabs)).not.toContain(ORIGAMI_TAB);

    ownTab?.apply(true, SOUNDTRACKS);
    renderColumn(column);
    renderMenu(tabs, hook);

    expect(keys(tabs)).toContain(ORIGAMI_TAB);
    expect(state.failed).toBe(false);
  });

  it("leaves the order to that plugin and says so", async () => {
    const { hook } = reconcilingHook();
    const { ownTab } = setUp(hook);
    const tabs = steamColumn();
    ownTab?.apply(true, FIRST_TAB);

    renderMenu(tabs, hook);
    await Promise.resolve();

    expect(keys(tabs)).toEqual([...keys(steamColumn()), ORIGAMI_TAB]);
    expect(quickAccessColumn.get().arranger).toEqual({ name: null, running: true });
  });

  it.each(KNOWN_ARRANGERS)("names $name by the mark it leaves on Decky's hook", async (known) => {
    const { hook } = reconcilingHook();
    Object.defineProperty(hook, known.marker, { value: {} });
    setUp(hook);

    renderMenu(steamColumn(), hook);
    await Promise.resolve();

    expect(quickAccessColumn.get().arranger).toEqual({ name: known.name, running: true });
  });

  it.each(KNOWN_ARRANGERS)("tells when $name is switched off but its render stays", async (known) => {
    const { hook } = reconcilingHook();
    Object.defineProperty(hook, known.marker, { value: {} });
    setUp(hook);
    const eventBus = new EventTarget();
    vi.stubGlobal("window", {
      DeckyPluginLoader: { tabsHook: hook, deckyState: { publicState: () => ({ plugins: [] }), eventBus } },
    });

    renderMenu(steamColumn(), hook);
    await Promise.resolve();

    expect(quickAccessColumn.get().arranger).toEqual({ name: known.name, running: false });
  });

  it("leaves taking its entry out to that plugin when the plugin unloads", () => {
    const { hook, state } = reconcilingHook();
    const { ownTab } = setUp(hook);
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    renderMenu(tabs, hook);

    ownTab?.dispose();
    hook.render(tabs);

    expect(keys(tabs)).toEqual(keys(steamColumn()));
    expect(state.failed).toBe(false);
  });
});

/**
 * The tabs hook of Decky Loader 4: no list to read and no render to call. Its own component fills
 * Steam's list while the menu renders, `fill` here, and appends every tab when its count is off.
 */
class DeckyFourTabsHook {
  private registered: { id: number }[] = [{ id: DECKY_TAB }];
  add = vi.fn();
  removeById = vi.fn();
  addPatch = vi.fn();
  removePatch = vi.fn();

  fill(existing: Entry[]) {
    if (existing.filter((tab) => tab.decky).length === this.registered.length) return;
    for (const { id } of this.registered) existing.push({ key: id, decky: true });
  }
}

describe("ORIGAMI's own tab on Decky Loader 4", () => {
  function setUpFour() {
    decky.rendererAmong = { exports: false, variables: true };
    const hook = new DeckyFourTabsHook();
    vi.stubGlobal("window", { DeckyPluginLoader: { tabsHook: hook } });
    return { hook, ownTab: createOwnTab(content) };
  }

  /** One render of the menu: Decky's component fills the list, then ORIGAMI's column renders. */
  function renderMenuFour(tabs: Entry[], hook: DeckyFourTabsHook, visible = true): ColumnElement {
    hook.fill(tabs);
    const column: ColumnElement = { type: SteamColumn, props: { tabs, activeTab: 0 } };
    decky.menuHandler?.([{ visible }], column);
    renderColumn(column);
    return column;
  }

  it("appears above Soundtracks as an entry of ORIGAMI's own, outside Decky's count", () => {
    const { hook, ownTab } = setUpFour();
    const tabs = steamColumn();
    renderMenuFour(tabs, hook);

    ownTab?.apply(true, SOUNDTRACKS);
    for (let render = 0; render < 3; render++) renderMenuFour(tabs, hook);

    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
    expect(tabs.find((tab) => tab.key === ORIGAMI_TAB)?.decky).toBeUndefined();
    expect(hook.add).not.toHaveBeenCalled();
    expect(ownTab?.shown()).toBe(true);
  });

  it("is in the list of a menu already on screen before that menu renders", () => {
    const tabs = steamColumn();
    menuOnScreen(tabs);
    const { ownTab } = setUpFour();

    ownTab?.apply(true, FIRST_TAB);

    expect(keys(tabs)).toEqual([ORIGAMI_TAB, ...keys(steamColumn())]);
    expect(decky.menus.opened).toEqual([]);
  });

  describe("in a menu that is open when ORIGAMI starts", () => {
    beforeEach(() => {
      vi.useFakeTimers();
    });

    it("is drawn at once: ORIGAMI passes through its tab, the menu renders, and the open tab is back", () => {
      const tabs = steamColumn();
      openMenuOnScreen(tabs, DECKY_TAB);
      const { hook, ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      expect(decky.menus.tab).toBe(ORIGAMI_TAB);
      renderMenuFour(tabs, hook);

      expect(decky.menus.opened).toEqual([ORIGAMI_TAB, DECKY_TAB]);
    });

    it("passes through Decky's tab when the open one is its own, left by a copy of ORIGAMI that is gone", () => {
      const tabs = [...steamColumn(), { key: ORIGAMI_TAB }];
      openMenuOnScreen(tabs, ORIGAMI_TAB);
      const { hook, ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      renderMenuFour(tabs, hook);

      expect(decky.menus.opened).toEqual([DECKY_TAB, ORIGAMI_TAB]);
    });

    it("comes back even when the menu does not render", () => {
      openMenuOnScreen(steamColumn(), DECKY_TAB);
      const { ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      vi.advanceTimersByTime(1000);

      expect(decky.menus.opened).toEqual([ORIGAMI_TAB, DECKY_TAB]);
    });

    it("comes back before the plugin unloads", () => {
      openMenuOnScreen(steamColumn(), DECKY_TAB);
      const { ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      ownTab?.dispose();
      vi.advanceTimersByTime(1000);

      expect(decky.menus.opened).toEqual([ORIGAMI_TAB, DECKY_TAB]);
    });

    it("stays on the tab the owner moved to meanwhile", () => {
      const tabs = steamColumn();
      openMenuOnScreen(tabs, DECKY_TAB);
      const { hook, ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      decky.menus.tab = QUICK_SETTINGS;
      renderMenuFour(tabs, hook);

      expect(decky.menus.opened).toEqual([ORIGAMI_TAB]);
    });

    it("does not open a menu the owner closed meanwhile", () => {
      const tabs = steamColumn();
      openMenuOnScreen(tabs, DECKY_TAB);
      const { hook, ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      decky.menus.side = 0;
      renderMenuFour(tabs, hook, false);

      expect(decky.menus.opened).toEqual([ORIGAMI_TAB]);
    });

    it("passes through once, whatever the settings do later", () => {
      openMenuOnScreen(steamColumn(), DECKY_TAB);
      const { ownTab } = setUpFour();

      ownTab?.apply(true, SOUNDTRACKS);
      vi.advanceTimersByTime(1000);
      ownTab?.apply(true, FIRST_TAB);

      expect(decky.menus.opened).toEqual([ORIGAMI_TAB, DECKY_TAB]);
    });

    it("leaves alone a menu that has drawn the tab already", () => {
      const { hook, ownTab } = setUpFour();
      const tabs = steamColumn();
      ownTab?.apply(true, SOUNDTRACKS);
      renderMenuFour(tabs, hook);

      openMenuOnScreen(tabs, DECKY_TAB);
      ownTab?.apply(true, FIRST_TAB);

      expect(decky.menus.opened).toEqual([]);
    });

    it("leaves the menu alone while the tab is switched off", () => {
      openMenuOnScreen(steamColumn(), DECKY_TAB);
      const { ownTab } = setUpFour();

      ownTab?.apply(false, SOUNDTRACKS);

      expect(decky.menus.opened).toEqual([]);
    });
  });

  it("is hidden and comes back as the same entry, so its panel stays the mounted one", () => {
    const { hook, ownTab } = setUpFour();
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    const column = renderMenuFour(tabs, hook);
    const entry = tabs.find((tab) => tab.key === ORIGAMI_TAB);

    ownTab?.apply(false, SOUNDTRACKS);
    renderColumn(column);
    expect(keys(tabs)).toEqual(keys(steamColumn()));
    expect(ownTab?.shown()).toBe(false);

    ownTab?.apply(true, null);
    renderColumn(column);
    expect(keys(tabs)).toEqual([...keys(steamColumn()), ORIGAMI_TAB]);
    expect(tabs.at(-1)).toBe(entry);
  });

  it("takes the place of the entry a copy of ORIGAMI that is gone has left", () => {
    const { hook, ownTab } = setUpFour();
    const left = { key: ORIGAMI_TAB };
    const tabs = [left, ...steamColumn()];

    ownTab?.apply(true, SOUNDTRACKS);
    renderMenuFour(tabs, hook);

    expect(keys(tabs)).toEqual([0, 3, 4, 5, ORIGAMI_TAB, 7, 6, DECKY_TAB]);
    expect(tabs).not.toContain(left);
  });

  it("takes its entry out when the plugin unloads and leaves Decky's hook alone", () => {
    const { hook, ownTab } = setUpFour();
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    renderMenuFour(tabs, hook);

    ownTab?.dispose();
    hook.fill(tabs);

    expect(decky.unpatch).toHaveBeenCalled();
    expect(keys(tabs)).toEqual(keys(steamColumn()));
    expect(hook.removeById).not.toHaveBeenCalled();
  });

  it("takes its entry out of an older list Steam still holds, too", () => {
    const { hook, ownTab } = setUpFour();
    const older = steamColumn();
    const newer = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    renderMenuFour(older, hook);
    renderMenuFour(newer, hook);

    ownTab?.dispose();

    expect(keys(older)).toEqual(keys(steamColumn()));
    expect(keys(newer)).toEqual(keys(steamColumn()));
  });

  it("gives Steam its icon and title, and its screens behind a boundary of their own", () => {
    decky.rendererAmong = { exports: false, variables: true };
    const hook = new DeckyFourTabsHook();
    vi.stubGlobal("window", { DeckyPluginLoader: { tabsHook: hook } });
    const ownTab = createOwnTab({ title: "ORIGAMI", icon: "fox", content: "screens" });
    const tabs = steamColumn();
    ownTab?.apply(true, SOUNDTRACKS);
    renderMenuFour(tabs, hook);

    const entry = tabs.find((tab) => tab.key === ORIGAMI_TAB);
    expect([entry?.title, entry?.tab]).toEqual(["ORIGAMI", "fox"]);

    interface Boundary {
      state: unknown;
      render: () => unknown;
    }
    const panel = entry?.panel as unknown as {
      type: (new (props: unknown) => Boundary) & { getDerivedStateFromError: (error: unknown) => unknown };
      props: unknown;
    };
    const boundary = new panel.type(panel.props);
    expect(boundary.render()).toBe("screens");

    // What React does when a screen under the boundary throws: Steam's menu stays up, the tab is empty.
    boundary.state = panel.type.getDerivedStateFromError(new Error("a screen failed"));
    expect(boundary.render()).toBeNull();
  });

  it("patches a renderer that names both variants of the menu once", () => {
    decky.renderer = { type: () => "QuickAccessMenuBrowserView and QuickAccessMenuEmbedded" };

    setUpFour();

    expect(afterPatch).toHaveBeenCalledTimes(1);
  });

  it("tells the settings screen that ORIGAMI places the tab itself", async () => {
    const { hook, ownTab } = setUpFour();
    ownTab?.apply(true, SOUNDTRACKS);

    renderMenuFour(steamColumn(), hook);
    await Promise.resolve();

    expect(quickAccessColumn.get()).toEqual({
      tabs: keys(steamColumn()).map((key) => ({ key, title: null })),
      arranger: null,
    });
    expect(quickAccessOpen.get()).toBe(true);
  });
});

describe("where Steam's menu is not found", () => {
  it("there is no own tab", () => {
    decky.rendererAmong = { exports: false, variables: false };
    vi.stubGlobal("window", { DeckyPluginLoader: { tabsHook: new DeckyTabsHook() } });
    vi.spyOn(console, "warn").mockImplementation(() => undefined);

    expect(createOwnTab(content)).toBeNull();
  });
});
