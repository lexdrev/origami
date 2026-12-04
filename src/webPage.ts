// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { Navigation } from "@decky/ui";

/** Opens a page in Steam's browser, which shows over the closed side menus. */
export function openPage(url: string) {
  Navigation.NavigateToExternalWeb(url);
  Navigation.CloseSideMenus();
}
