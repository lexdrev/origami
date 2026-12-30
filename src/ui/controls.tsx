// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { Focusable, GamepadButton, type GamepadEvent } from "@decky/ui";
import { type CSSProperties, Fragment, type MouseEvent, type ReactNode } from "react";

import { playSound, UISound } from "../sounds";
import { CheckIcon, ChevronIcon, WarningIcon } from "./icons";
import { slide } from "./slider";

interface PressableProps {
  className: string;
  onPress: () => void;
  /** Shown by Steam next to the A button while the element has focus. */
  action: string;
  label?: string;
  pressed?: boolean;
  /** Played on activation; screen changes play their own sound in navigation. */
  sound?: UISound;
  /** Stays focusable, so the D-pad path does not jump, but does nothing. */
  disabled?: boolean;
  /** Takes the focus when it comes into the panel, from the quick access tabs for one. */
  preferredFocus?: boolean;
  /** What the X button does while the element has focus, shown by Steam next to it. */
  secondary?: SecondaryAction;
  /** What the B button does while the element has focus, in place of going a screen back. */
  cancel?: SecondaryAction;
  /** Takes the D-pad while the element has focus; false leaves a direction to Steam. */
  onDirection?: (event: GamepadEvent) => boolean;
  style?: CSSProperties;
  children?: ReactNode;
}

interface SecondaryAction {
  action: string;
  onPress: () => void;
}

/** Base of every interactive element: reachable with the D-pad, activated with A or a tap. */
export function Pressable(props: PressableProps) {
  const { className, onPress, action, label, pressed, sound, disabled = false, preferredFocus = false } = props;
  const { secondary, cancel, onDirection, style, children } = props;
  return (
    <Focusable
      className={disabled ? `${className} og-disabled` : className}
      style={style}
      focusClassName="og-focused"
      noFocusRing
      preferredFocus={preferredFocus}
      role="button"
      aria-label={label}
      aria-pressed={pressed}
      aria-disabled={disabled}
      onActivate={() => {
        if (disabled) return;
        if (sound !== undefined) playSound(sound);
        onPress();
      }}
      onOKActionDescription={action}
      {...(secondary !== undefined && {
        onSecondaryButton: secondary.onPress,
        onSecondaryActionDescription: secondary.action,
      })}
      {...(cancel !== undefined && {
        onCancelButton: (event: GamepadEvent) => {
          event.stopPropagation();
          cancel.onPress();
        },
        onCancelActionDescription: cancel.action,
      })}
      {...(onDirection !== undefined && { onGamepadDirection: onDirection })}
    >
      {children}
    </Focusable>
  );
}

export function IconButton(props: Omit<PressableProps, "className">) {
  return <Pressable className="og-icon-button" {...props} />;
}

// Four and more cells share a narrow strip: a smaller font keeps long words off the edges.
const DENSE_CHOICES = 4;

export interface Choice<T extends string> {
  value: T;
  label: string;
  /** A second line under the label, such as the value a preset sets. */
  detail?: string;
}

/** The last cell of the strip, which is no choice: what the control holds off the choices. */
interface CustomCell {
  label: string;
  /** A second line, such as the value the control holds; one line without it, as the choices. */
  detail?: string;
  selected: boolean;
}

interface ChoiceGroupProps<T extends string> {
  label: string;
  choices: readonly Choice<T>[];
  value: T | undefined;
  action: string;
  onChange: (value: T) => void;
  custom?: CustomCell;
  /** Beside the strip and as wide as one of its cells: a button of its own, such as a test. */
  after?: ReactNode;
}

/** The choices as one framed strip of cells (style B2, draft A): the picked one tinted and underlined. */
export function ChoiceGroup<T extends string>(props: ChoiceGroupProps<T>) {
  const { label, choices, value, action, onChange, custom, after } = props;
  const cells = choices.length + (custom === undefined ? 0 : 1);
  return (
    <Focusable className="og-choices" flow-children="row" role="group" aria-label={label}>
      <div className={cells >= DENSE_CHOICES ? "og-strip og-strip--dense" : "og-strip"} style={{ flexGrow: cells }}>
        {choices.map((choice) => {
          const selected = choice.value === value;
          return (
            <Pressable
              key={choice.value}
              className={choiceClass(selected, choice.detail !== undefined)}
              pressed={selected}
              sound={UISound.Press}
              action={action}
              onPress={() => {
                onChange(choice.value);
              }}
            >
              <span className="og-choice__label">{choice.label}</span>
              {choice.detail !== undefined && <span className="og-choice__detail">{choice.detail}</span>}
            </Pressable>
          );
        })}
        {custom !== undefined && (
          <span className={`${choiceClass(custom.selected, custom.detail !== undefined)} og-choice--static`}>
            {custom.label}
            {custom.detail !== undefined && <span className="og-choice__detail">{custom.detail}</span>}
          </span>
        )}
      </div>
      {after}
    </Focusable>
  );
}

function choiceClass(selected: boolean, twoLines: boolean): string {
  return ["og-choice", twoLines && "og-choice--two-lines", selected && "og-choice--selected"]
    .filter(Boolean)
    .join(" ");
}

export interface Option<T extends string> {
  value: T;
  name: string;
  /** A line of explanation under the name, where the name needs one. */
  detail?: string;
  /** Joined to the option while it is the picked one, such as a choice of its own. */
  below?: ReactNode;
}

interface OptionListProps<T extends string> {
  label: string;
  options: readonly Option<T>[];
  value: T;
  action: string;
  onChange: (value: T) => void;
}

/** One of several choices in a column, each with a line of explanation where it needs one (style B2). */
export function OptionList<T extends string>({ label, options, value, action, onChange }: OptionListProps<T>) {
  return (
    <Focusable className="og-options" role="group" aria-label={label}>
      {options.map((option) => {
        const selected = option.value === value;
        const open = selected && option.below !== undefined;
        // The option keeps its place in the tree as it opens, or it would lose the focus.
        return (
          <Fragment key={option.value}>
            <Pressable
              className={optionClass(selected, open)}
              pressed={selected}
              sound={UISound.Press}
              action={action}
              onPress={() => {
                onChange(option.value);
              }}
            >
              <span className="og-option__mark" aria-hidden="true" />
              <span className="og-option__text">
                <span className="og-option__name">{option.name}</span>
                {option.detail !== undefined && <span className="og-option__detail">{option.detail}</span>}
              </span>
            </Pressable>
            {open && <div className="og-option__below">{option.below}</div>}
          </Fragment>
        );
      })}
    </Focusable>
  );
}

function optionClass(selected: boolean, open: boolean): string {
  return ["og-option", selected && "og-option--selected", open && "og-option--open"].filter(Boolean).join(" ");
}

interface ToggleRowProps {
  title: string;
  /** Beside the title, such as how a game's setting differs from the general one. */
  badge?: string | undefined;
  subtitle: string;
  value: boolean;
  action: string;
  /** The subtitle names a problem the switch fixes (style B2: red frame, triangle and text). */
  problem?: boolean;
  /** A grey line under the subtitle about what switching does, problem or not. */
  note?: string | undefined;
  /** The subtitle tells what works right now: amber. */
  live?: boolean;
  /** The switch cannot be flipped now: what it needs is not there yet. */
  disabled?: boolean;
  onChange: (value: boolean) => void;
}

/** The B2 switch itself; the row or the card head around it takes the presses. */
export function Switch({ on }: { on: boolean }) {
  return (
    <span className={on ? "og-switch og-switch--on" : "og-switch"} aria-hidden="true">
      <span className="og-switch__knob" />
    </span>
  );
}

/** A row with the B2 switch; plays Steam's toggle sounds. */
export function ToggleRow(props: ToggleRowProps) {
  const { title, badge, subtitle, value, action, problem = false, note, live = false, disabled = false } = props;
  const { onChange } = props;
  return (
    <Pressable
      className={problem ? "og-row og-toggle og-row--problem" : "og-row og-toggle"}
      action={action}
      pressed={value}
      sound={value ? UISound.ToggleOff : UISound.ToggleOn}
      disabled={disabled}
      onPress={() => {
        onChange(!value);
      }}
    >
      <span className="og-row__title">
        {title}
        {badge !== undefined && <Badge text={badge} />}
      </span>
      <span className={live ? "og-row__sub og-row__sub--live" : "og-row__sub"}>
        {problem && <WarningIcon size={12} />}
        {subtitle}
      </span>
      {note !== undefined && <span className="og-row__note">{note}</span>}
      <Switch on={value} />
    </Pressable>
  );
}

interface CheckRowProps {
  title: string;
  subtitle: string;
  /** A line under the subtitle; red with `danger`, for what picking the row costs. */
  note?: string | undefined;
  danger?: boolean;
  value: boolean;
  action: string;
  /** The row cannot be picked now; its note says why. */
  disabled?: boolean;
  onChange: (value: boolean) => void;
}

/** A row of a list to pick from, with a check box. */
export function CheckRow(props: CheckRowProps) {
  const { title, subtitle, note, danger = false, value, action, disabled = false, onChange } = props;
  return (
    <Pressable
      className="og-row og-check"
      action={action}
      pressed={value}
      sound={value ? UISound.ToggleOff : UISound.ToggleOn}
      disabled={disabled}
      onPress={() => {
        onChange(!value);
      }}
    >
      <span className="og-row__title">{title}</span>
      <span className="og-row__sub">{subtitle}</span>
      {note !== undefined && (
        <span className={danger ? "og-row__note og-row__note--danger" : "og-row__note"}>{note}</span>
      )}
      <span className={value ? "og-check__box og-check__box--on" : "og-check__box"} aria-hidden="true">
        {value && <CheckIcon />}
      </span>
    </Pressable>
  );
}

interface FoldRowProps {
  title: string;
  /** Beside the title in amber: how many rows the list holds. */
  count: number;
  subtitle: string;
  /** A line under the subtitle, such as what is picked in the list. */
  note?: string | undefined;
  open: boolean;
  action: string;
  /** An empty list: its subtitle says so, and there is nothing to open. */
  disabled?: boolean;
  onToggle: () => void;
}

/** The head of a list that folds: it opens the rows under itself and closes them again. */
export function FoldRow(props: FoldRowProps) {
  const { title, count, subtitle, note, open, action, disabled = false, onToggle } = props;
  return (
    <Pressable
      className={open ? "og-row og-fold og-fold--open" : "og-row og-fold"}
      action={action}
      pressed={open}
      sound={UISound.Press}
      disabled={disabled}
      onPress={onToggle}
    >
      <span className="og-row__title">
        {title}
        <span className="og-row__count">{count}</span>
      </span>
      <span className="og-row__sub">{subtitle}</span>
      {note !== undefined && <span className="og-row__note">{note}</span>}
      <span className="og-row__chevron">
        <ChevronIcon />
      </span>
    </Pressable>
  );
}

interface NavRowProps {
  title: string;
  /** Beside the title in amber: how many things the next screen holds. */
  count?: number;
  /** Under the title; a row whose title says it all has none. */
  subtitle?: ReactNode;
  /** A grey line under the subtitle. */
  note?: string | undefined;
  action: string;
  /** The subtitle names a problem the next screen fixes (style B2: red frame, triangle and text). */
  problem?: boolean;
  secondary?: SecondaryAction;
  onPress: () => void;
}

/** A row that opens another screen. */
export function NavRow(props: NavRowProps) {
  const { title, count, subtitle, note, action, problem = false, secondary, onPress } = props;
  return (
    <Pressable
      className={problem ? "og-row og-row--problem" : "og-row"}
      action={action}
      {...(secondary !== undefined && { secondary })}
      onPress={onPress}
    >
      <span className="og-row__title">
        {title}
        {count !== undefined && <span className="og-row__count">{count}</span>}
      </span>
      {subtitle !== undefined && (
        <span className="og-row__sub">
          {problem && <WarningIcon size={12} />}
          {subtitle}
        </span>
      )}
      {note !== undefined && <span className="og-row__note">{note}</span>}
      <span className="og-row__chevron">
        <ChevronIcon />
      </span>
    </Pressable>
  );
}

/** A grey tag beside a title, such as "≠ general" in a game's settings. */
export function Badge({ text }: { text: string }) {
  return <span className="og-badge">{text}</span>;
}

interface SliderProps {
  label: string;
  /** Shown before the slider, when there are several of them. */
  caption?: string | undefined;
  value: number;
  min: number;
  max: number;
  step: number;
  /** The value runs in a circle, like the hue: past the end it starts again. */
  wrap?: boolean;
  /** CSS background of the track. */
  track: string;
  /** CSS colour of the thumb. */
  thumb: string;
  /** A tick on the track at this value, such as the default. */
  notch?: number | undefined;
  lessLabel: string;
  moreLabel: string;
  onChange: (value: number) => void;
}

/**
 * A B2 slider. With the D-pad the track is the whole control: focus lands on it from above or
 * below and left and right move it (holding repeats). The − and + buttons and a tap on the track
 * are for the touch screen, so the buttons stay out of the D-pad path.
 */
export function Slider(props: SliderProps) {
  const { label, caption, value, min, max, step, wrap = false, track, thumb, notch, lessLabel, moreLabel, onChange } =
    props;
  const span = max - min;
  // Every step clicks as Steam's own sliders do, held D-pad or not; an end that stops it is silent.
  const set = (next: number, direction: -1 | 1) => {
    const move = slide({ min, max, wrap }, value, next, direction);
    if (move.sound === null) return;
    playSound(move.sound);
    onChange(move.value);
  };
  // Steam takes any result but false as "handled" and then moves no focus at all, so up and
  // down must answer false to leave the slider.
  const onDirection = (event: GamepadEvent): boolean => {
    const { button } = event.detail;
    if (button !== GamepadButton.DIR_LEFT && button !== GamepadButton.DIR_RIGHT) return false;
    const direction = button === GamepadButton.DIR_LEFT ? -1 : 1;
    set(value + direction * step, direction);
    return true;
  };
  // A tap lands on the nearest step, as the D-pad would, so presets and the notch stay reachable.
  const onTap = (event: MouseEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const next = min + Math.round((((event.clientX - box.left) / box.width) * span) / step) * step;
    set(next, next < value ? -1 : 1);
  };
  const stepButton = (direction: -1 | 1, buttonLabel: string) => (
    <div
      className="og-icon-button og-slider__step"
      role="button"
      aria-label={buttonLabel}
      onClick={() => {
        set(value + direction * step, direction);
      }}
    >
      {direction < 0 ? "−" : "+"}
    </div>
  );

  return (
    <div className="og-slider" role="group" aria-label={label}>
      {caption !== undefined && <span className="og-slider__caption">{caption}</span>}
      {stepButton(-1, lessLabel)}
      <Focusable
        className="og-slider__track"
        focusClassName="og-focused"
        noFocusRing
        role="slider"
        aria-valuemin={min}
        aria-valuemax={max}
        aria-valuenow={value}
        style={{ background: track }}
        onActivate={() => undefined}
        onGamepadDirection={onDirection}
        onClick={onTap}
      >
        {notch !== undefined && (
          <span className="og-slider__notch" style={{ left: `${((notch - min) / span) * 100}%` }} />
        )}
        <span className="og-slider__thumb" style={{ left: `calc(${((value - min) / span) * 100}% - 6px)`, background: thumb }} />
      </Focusable>
      {stepButton(1, moreLabel)}
    </div>
  );
}

/** Track background filled with the accent up to the value. */
export function filledTrack(value: number, min: number, max: number): string {
  const fill = `${((value - min) / (max - min)) * 100}%`;
  return `linear-gradient(90deg, var(--og-accent) ${fill}, var(--og-track) ${fill})`;
}
