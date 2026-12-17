// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterEach, describe, expect, it, vi } from "vitest";

type Test = (value: unknown) => boolean;

const isAnswer: Test = (value) => value === 42;

/** ORIGAMI's search over a Steam whose code holds these exports and top-level variables. */
async function searchIn(exports: unknown[], variables: unknown[] | null) {
  vi.doMock("@decky/ui", () => ({
    findModuleExport: (test: Test) => exports.find(test),
    // Decky Loader 3 has no such function.
    findVar: variables === null ? undefined : (test: Test) => variables.find(test),
  }));
  return (await import("./steamModules")).findInSteam;
}

afterEach(() => {
  vi.doUnmock("@decky/ui");
  vi.resetModules();
});

describe("findInSteam", () => {
  it("takes what a module exports, as Steam's webpack client had it", async () => {
    const findInSteam = await searchIn([41, 42], null);

    expect(findInSteam(isAnswer)).toBe(42);
  });

  it("takes a variable at the top of a module, as the ES module client has it", async () => {
    const findInSteam = await searchIn([41], [40, 42]);

    expect(findInSteam(isAnswer)).toBe(42);
  });

  it("finds nothing where the loader cannot search variables", async () => {
    const findInSteam = await searchIn([41], null);

    expect(findInSteam(isAnswer)).toBeUndefined();
  });
});
