// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { findModuleExport, findVar } from "@decky/ui";

// Steam's interface came as webpack modules, and what ORIGAMI takes from it was among their exports.
// The client of December 2026 comes as ES modules that export little: the same classes and components
// are variables at the top of a module there. Decky Loader 4 searches those too, Decky Loader 3 cannot.

/** Decky Loader 3 has no search of variables. */
const findVariable: typeof findVar | undefined = findVar;

/** A value of Steam's interface code that passes `test`: an export of a module, or a variable at its top. */
export function findInSteam(test: (value: unknown) => boolean): unknown {
  const exported: unknown = findModuleExport(test);
  return exported ?? findVariable?.(test);
}
