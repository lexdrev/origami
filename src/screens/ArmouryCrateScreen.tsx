// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { useEffect } from "react";

import type { ButtonAction, SteamButton, SteamButtons } from "../backend";
import { useMessages } from "../i18n";
import { back } from "../navigation";
import { info, refreshOverlayMenu, settings, updateSettings } from "../state";
import { useStore } from "../store";
import { Header, Screen, SectionLabel } from "../ui/blocks";
import { ChoiceGroup, type Option, OptionList } from "../ui/controls";
import {
  actionOf,
  type ActionOption,
  buttonName,
  freeSteamButton,
  holdOptions,
  optionOf,
  optionText,
  pressOptions,
  STEAM_BUTTONS,
  steamButtonOf,
  type SystemAction,
  systemActions,
} from "./armouryCrate";
import { LoadFailed } from "./LoadFailed";

export function ArmouryCrateScreen() {
  const t = useMessages();
  const current = useStore(settings);
  const plugin = useStore(info);

  useEffect(() => {
    void refreshOverlayMenu();
  }, []);

  if (current.status !== "ready" || plugin.status !== "ready") {
    return (
      <Screen onBack={back}>
        <Header onBack={back} title={t.armouryCrate.title} subtitle={t.armouryCrate.subtitle} />
        <LoadFailed loads={[current, plugin]} />
      </Screen>
    );
  }
  const { steamButtons } = plugin.value;
  const { held } = steamButtons;
  const system = systemActions(plugin.value);
  const press = current.value.armouryCrate ?? "none";
  const hold = current.value.armouryCrateHold ?? "none";
  return (
    <Screen onBack={back}>
      <Header onBack={back} title={t.armouryCrate.title} subtitle={t.armouryCrate.subtitle} />
      <SectionLabel>{t.armouryCrate.press}</SectionLabel>
      <ActionList
        label={t.armouryCrate.press}
        options={pressOptions(system.press)}
        action={press}
        given={system.press}
        steamButtons={steamButtons}
        other={steamButtonOf(hold, system.hold)}
        onChange={(armouryCrate) => void updateSettings({ armouryCrate })}
      />
      <SectionLabel>{t.armouryCrate.hold}</SectionLabel>
      {/* Above the choices: below the last one Steam's scrolling, which follows focus, never gets there. */}
      {held !== null && <span className="og-hint">{t.armouryCrate.holdHint(buttonName(held))}</span>}
      <ActionList
        label={t.armouryCrate.hold}
        options={holdOptions(system.hold)}
        action={hold}
        given={system.hold}
        steamButtons={steamButtons}
        other={steamButtonOf(press, system.press)}
        onChange={(armouryCrateHold) => void updateSettings({ armouryCrateHold })}
      />
    </Screen>
  );
}

interface ActionListProps {
  label: string;
  options: readonly ActionOption[];
  action: ButtonAction;
  /** What the system does on this press by itself. */
  given: SystemAction;
  steamButtons: SteamButtons;
  /** The rear button of the other press. */
  other: SteamButton | null;
  onChange: (action: ButtonAction) => void;
}

function ActionList(props: ActionListProps) {
  const { label, options, action, given, steamButtons, other, onChange } = props;
  const t = useMessages();
  const picked = steamButtonOf(action, given);
  const [left, right] = steamButtons.rear;

  const option = (value: ActionOption): Option<ActionOption> => {
    const text = optionText(value, t);
    if (value !== "steam") return { value, ...text };
    return {
      value,
      ...text,
      below: (
        <>
          <ChoiceGroup
            label={text.name}
            choices={STEAM_BUTTONS.map((button) => ({ value: button, label: buttonName(button) }))}
            value={picked ?? undefined}
            action={t.actions.select}
            onChange={(button) => {
              onChange(actionOf(button, given));
            }}
          />
          {left !== undefined && right !== undefined && (
            <span className="og-choices__note">{t.armouryCrate.rearButtons(buttonName(left), buttonName(right))}</span>
          )}
        </>
      ),
    };
  };

  return (
    <OptionList
      label={label}
      options={options.map(option)}
      value={optionOf(action, given)}
      action={t.actions.select}
      onChange={(value) => {
        onChange(value === "steam" ? actionOf(picked ?? steamButtonOf("none", given) ?? freeSteamButton(steamButtons, other), given) : value);
      }}
    />
  );
}
