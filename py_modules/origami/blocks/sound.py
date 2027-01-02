# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Sound tile: ORIGAMI's filter in front of the speakers, and the clock fix after sleep."""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from origami import clock
from origami.blocks import Context
from origami.fsutil import atomic_write_text
from origami.jsonio import JsonValue
from origami.proc import CommandError, run, run_blocking, start_detached
from origami.settings import Settings
from origami.sound import (
    AUDIO_DIR,
    SPEAKER_ZONES,
    Profile,
    Sound,
    Speakers,
    Voicing,
    chain_config,
    controls,
    filter_node,
    find_speakers,
    foreign_filter,
    parse_dump,
    set_param_props,
)
from origami.tasks import BackgroundTask

log = logging.getLogger(__name__)

UNIT = "origami-sound"
"""The session user's transient service that runs the filter's pipewire process."""
UNIT_NOT_LOADED = 5
"""systemctl's exit code for a unit that does not exist: a filter that is not running."""
JOURNAL = ("sound", "filter")
"""The filter in the journal of changes, while ORIGAMI processes the speakers."""
CONFIG = "origami-sound.conf"
"""The filter's configuration, in the session user's runtime directory."""
POLL_SECONDS = 2.0
"""How often ORIGAMI looks whether the speakers play and the filter runs, while it is on."""
TIMEOUT_SECONDS = 10
GIVE_BACK_SECONDS = 3
"""Decky ends a plugin 5 s into its removal, so the last stop waits less than that."""
START_GRACE_SECONDS = 8.0
"""How long a started filter may take to show its node: under 2 s on a console at rest."""
STEADY_SECONDS = 60.0
"""A filter that ran this long and then went is started again at once, as after a PipeWire
restart; one that went sooner did not stay up."""
RETRY_SECONDS = (4.0, 15.0, 60.0, 300.0)
"""The waits before starting again a filter that did not stay up: the last one from then on."""
RUN_USER = Path("run/user")
LV2_DIR = Path("bin/lv2")
"""The LSP plugins the filter runs, in ORIGAMI's folder."""
MIC_SOURCE = "origami_mic"
"""The microphone source ORIGAMI's echo cancellation creates."""
ECHO_CANCEL = "module-echo-cancel"
"""The PipeWire module bringing noise suppression, automatic gain and a high-pass."""


def _timbre(sound: Sound) -> tuple[Profile, Voicing, bool]:
    """The settings that change the filter's nodes, so a change restarts it."""
    return sound.profile, sound.voicing, sound.leveler


def _mic_module_ids(listing: str) -> list[str]:
    """Ids of ORIGAMI's echo-cancel modules in `pactl list short modules`."""
    found: list[str] = []
    for line in listing.splitlines():
        index, name, args = ([*line.split("\t", 2), "", "", ""])[:3]
        if name == ECHO_CANCEL and f"source_name={MIC_SOURCE}" in args:
            found.append(index)
    return found


def _raw_input_source(listing: str) -> str | None:
    """Name of the console's raw microphone in `pactl list short sources`."""
    for line in listing.splitlines():
        name = ([*line.split(), "", ""])[1]
        if name.startswith("alsa_input.") and "monitor" not in name:
            return name
    return None


class Runner(Protocol):
    """origami.proc.run, as the block calls it."""

    def __call__(
        self, *args: str, user: tuple[int, int] | None = None, env: Mapping[str, str] | None = None
    ) -> Awaitable[str]: ...


@dataclass(frozen=True, slots=True)
class SoundState:
    """What the Sound screen shows besides the settings."""

    speakers: bool
    """There is a speaker sink: PipeWire runs and the console has its speakers."""
    headphones: bool
    """Headphones play on the speakers' sink, so the filter waits for the speakers."""
    running: bool
    """The filter runs in front of the speakers now."""
    owner: str | None
    """Another program whose filter processes the speakers now, found in PipeWire; None when
    none. A Decky plugin known to own the sound is among the conflicts as well."""
    failed: bool
    """The filter did not stay up after its last start, and ORIGAMI waits to try again."""
    clock_fix: bool
    """The crackle after sleep happens here, so the screen offers its fix. Where it does not
    (the hardware clock went to UTC, or the zone is UTC+0 for the winter) a fix switched on
    earlier does nothing, and the screen does not show it."""


class SoundBlock:
    """Runs the filter while the sound is on, the speakers play and no plugin processes them.

    The filter is a pipewire process of the session user, in a transient user service, so it lives
    in the user's PipeWire session and goes when that does. ORIGAMI looks every POLL_SECONDS while
    the sound is on: headphones on the speakers' sink stop the filter, and a PipeWire restart that
    took it away starts it again. A changed setting goes into the running filter through set-param.

    The journal of changes holds the filter from its first start until the sound is switched
    off or another plugin takes it: headphones only make it wait.

    A filter that does not stay up (PipeWire cannot load it) is started again after longer and
    longer waits, not every time ORIGAMI looks. A command that fails is logged and the watching
    goes on: the next look puts things right.
    """

    def __init__(
        self,
        context: Context,
        *,
        plugin_dir: Path,
        board: Callable[[], str | None],
        runner: Runner = run,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._context = context
        self._lv2_dir = plugin_dir / LV2_DIR
        self._audio_dir = plugin_dir / AUDIO_DIR
        self._board = board
        self._run = runner
        self._now = now
        self._sound: Sound | None = None
        self._game: int | None = None
        """The game Steam runs now, whose own sound applies while it has an active profile."""
        self._own: int | None = None
        """The game whose profile is the sound in use; None while the general one is."""
        self._applied: dict[str, float] | None = None
        """The controls the running filter has; None until ORIGAMI started it in this run."""
        self._timbre: tuple[Profile, Voicing, bool] | None = None
        """The profile, voicing and leveler of the running filter."""
        self._sink: str | None = None
        self._started_at = 0.0
        self._seen = False
        """The filter ORIGAMI started has shown its node."""
        self._failures = 0
        """Starts in a row after which the filter did not stay up."""
        self._retry_at = 0.0
        self._clean = False
        """ORIGAMI has seen that no filter of its own runs: switched off, nothing is to stop."""
        self._problem: str | None = None
        """The last failure logged, so one that repeats every look is logged once."""
        self._lock = asyncio.Lock()
        self._watch = BackgroundTask("origami-sound", self._keep)
        self._clock = BackgroundTask("origami-clock", lambda: clock.step_when_off(self._run))
        self._mic = False
        """The user wants ORIGAMI's microphone enhancement."""
        self._mic_clean = True
        """No module of ORIGAMI's runs for the microphone."""
        self._mic_module: int | None = None
        """The module id ORIGAMI loaded, for unload without waiting."""
        self._mic_problem: str | None = None

    def supported(self) -> bool:
        board = self._board()
        return board is not None and board in SPEAKER_ZONES

    async def follow(self, settings: Settings) -> None:
        """Start, change or stop the filter for these settings, and keep watching while it is on."""
        supported = self.supported()
        self._sound = settings.sound_for(self._game) if supported else None
        self._mic = settings.mic_enhancement and supported
        # Told once each time the sound in use changes hands, by a game starting or by its switch.
        own = self._game if supported and self._sound is not settings.sound else None
        if own != self._own:
            log.info("Sound: %s", "general again" if own is None else f"the profile of game {own}")
            self._own = own
        on = (self._sound is not None and self._sound.enabled) or self._mic
        await self._look()
        await self._watch.run_while(on=on)

    async def set_game(self, settings: Settings, app_id: int | None) -> None:
        """Steam runs this game now, or none: the sound follows the game's own profile, if any."""
        if app_id == self._game:
            return
        self._game = app_id
        await self.follow(settings)

    async def state(self) -> SoundState:
        root = self._context.root
        offered = await asyncio.to_thread(clock.crackles_after_sleep, root)
        objects = await self._dump()
        speakers = find_speakers(objects) if objects is not None else None
        running = objects is not None and filter_node(objects) is not None
        return SoundState(
            speakers=speakers is not None,
            headphones=speakers is not None and not speakers.playing,
            owner=None if objects is None else _foreign(objects, speakers),
            running=running,
            failed=not running and self._failures > 0,
            clock_fix=offered,
        )

    async def watch_clock(self, settings: Settings) -> None:
        """Watch chrony a while and step the clock as soon as it is off.

        Called as the console wakes and as the fix is switched on.
        """
        if settings.clock_fix and await asyncio.to_thread(
            clock.crackles_after_sleep, self._context.root
        ):
            # A new call starts the wait for chrony's measurement over.
            self._clock.cancel()
            self._clock.start()

    def stop(self) -> None:
        """Stop watching, and the filter with it, without waiting: Decky is unloading ORIGAMI."""
        self._watch.cancel()
        self._clock.cancel()
        user = self._user()
        if user is None:
            return
        try:
            start_detached("systemctl", "--user", "stop", UNIT, user=user, env=_session(user))
        except CommandError as error:
            log.warning("Sound filter not stopped: %s", error)
        if self._mic_module is not None:
            try:
                start_detached(
                    "pactl", "unload-module", str(self._mic_module), user=user, env=_session(user)
                )
            except CommandError as error:
                log.warning("Microphone enhancement not stopped: %s", error)
            self._mic_module = None

    def give_back(self) -> None:
        """Stop the filter for good, waiting a few seconds at most, and remove its configuration.

        Decky removes ORIGAMI.
        """
        user = self._user()
        if user is None:
            # Without the user's session there is no filter in it either.
            self._context.journal.forget(*JOURNAL)
            return
        stopped = True
        try:
            run_blocking(
                "systemctl",
                "--user",
                "stop",
                UNIT,
                timeout=GIVE_BACK_SECONDS,
                user=user,
                env=_session(user),
            )
        except TimeoutError as error:
            stopped = False
            log.warning("Sound filter not stopped: %s", error)
        except CommandError as error:
            if error.returncode != UNIT_NOT_LOADED:
                stopped = False
                log.warning("Sound filter not stopped: %s", error)
        if stopped:
            # A filter that could not be stopped stays in the journal, for the screen to list.
            self._context.journal.forget(*JOURNAL)
        try:
            (self._context.root / RUN_USER / str(user[0]) / CONFIG).unlink(missing_ok=True)
        except OSError as error:
            log.warning("Sound filter configuration not removed: %s", error)
        if self._mic_module is not None or not self._mic_clean:
            self._release_mic_blocking(user)

    async def _keep(self) -> None:
        while True:
            await asyncio.sleep(POLL_SECONDS)
            await self._look()

    async def _look(self) -> None:
        """One look at the filter; a failed command is logged, once while it repeats."""
        try:
            await self._sync()
        except (CommandError, TimeoutError, OSError) as error:
            problem = str(error) or type(error).__name__
            if problem != self._problem:
                log.warning("Sound filter not set: %s", problem)
            self._problem = problem
        else:
            self._problem = None

    async def _sync(self) -> None:
        async with self._lock:
            sound = self._sound
            wanted = sound is not None and sound.enabled
            mic = self._mic
            if not wanted and self._clean and not mic and self._mic_clean:
                return
            owner = (await self._context.conflicts()).sound
            objects = await self._dump()
            if objects is None:
                # The session's PipeWire does not answer: nothing to go by, except switched off.
                if not wanted and self._applied is not None:
                    await self._stop()
                if mic or not self._mic_clean:
                    await self._sync_mic(enabled=mic, speakers=None)
                return
            speakers = find_speakers(objects)
            if wanted or not self._clean:
                await self._sync_filter(
                    sound, wanted=wanted, owner=owner, objects=objects, speakers=speakers
                )
            if mic or not self._mic_clean:
                await self._sync_mic(enabled=mic, speakers=speakers)

    async def _sync_filter(
        self,
        sound: Sound | None,
        *,
        wanted: bool,
        owner: str | None,
        objects: list[JsonValue],
        speakers: Speakers | None,
    ) -> None:
        """Start, change or stop the speaker filter for one look at PipeWire."""
        owner = owner or _foreign(objects, speakers)
        node = filter_node(objects)
        if not _want_filter(sound, owner, speakers):
            await self._release_filter(wanted=wanted, owner=owner, node=node)
            return
        if sound is None or speakers is None:
            return
        await self._apply_filter(sound, speakers, node)

    async def _release_filter(self, *, wanted: bool, owner: str | None, node: int | None) -> None:
        """Stop the filter while it is off, waiting for headphones or another owner."""
        # A filter just started shows no node yet and is stopped all the same.
        stopped = True
        if node is not None or self._applied is not None:
            stopped = await self._stop()
            if stopped and wanted and owner is not None:
                log.info("Sound is left to %s, which processes the speakers", owner)
        if stopped and (not wanted or owner is not None):
            # Headphones and missing speakers keep the entry: the filter comes back.
            await asyncio.to_thread(self._context.journal.forget, *JOURNAL)
        self._clean = stopped
        # Switched on again, the filter starts at once.
        self._failures = 0
        self._retry_at = 0.0

    async def _apply_filter(self, sound: Sound, speakers: Speakers, node: int | None) -> None:
        """Run the filter, start it again after a change, or send it the changed controls live."""
        applied = self._applied
        if node is None:
            await self._start_again(sound, speakers)
            return
        if applied is None or speakers.sink != self._sink or self._timbre != _timbre(sound):
            await self._start(sound, speakers)
            return
        if not self._seen:
            self._seen = True
            log.info("Sound filter started in front of %s: %s", speakers.sink, sound.to_json())
        values = controls(sound)
        changed = {name: value for name, value in values.items() if applied.get(name) != value}
        if changed:
            props = set_param_props(changed)
            await self._user_run("pw-cli", "set-param", str(node), "Props", props)
            self._applied = values

    async def _sync_mic(self, *, enabled: bool, speakers: Speakers | None) -> None:
        """Load ORIGAMI's echo-cancel module while mic enhancement is on, or unload it."""
        if not enabled and self._mic_clean:
            return
        modules = await self._pactl("list", "short", "modules")
        ours = _mic_module_ids(modules)
        if enabled:
            if ours and not self._mic_clean:
                return
            await self._enable_mic(ours, speakers)
            return
        await self._disable_mic(ours)

    async def _enable_mic(self, ours: list[str], speakers: Speakers | None) -> None:
        if not ours:
            raw = _raw_input_source(await self._pactl("list", "short", "sources"))
            if raw is None:
                if self._mic_problem != "no-input":
                    log.warning("Microphone enhancement: no input source found")
                    self._mic_problem = "no-input"
                return
            args = [
                "load-module",
                "module-echo-cancel",
                f"source_name={MIC_SOURCE}",
                f"source_master={raw}",
                "aec_method=webrtc",
                "aec_args=noise_suppression=1 digital_gain_control=1 high_pass_filter=1",
            ]
            if speakers is not None:
                args.insert(4, f"sink_master={speakers.sink}")
            loaded = (await self._pactl(*args)).strip()
            self._mic_module = int(loaded) if loaded.isdecimal() else None
            log.info("Microphone enhancement on: %s from %s", MIC_SOURCE, raw)
        elif ours[0].isdecimal():
            self._mic_module = int(ours[0])
        await self._move_echo_playback(speakers)
        await self._pactl("set-default-source", MIC_SOURCE)
        self._mic_clean = False
        self._mic_problem = None

    async def _disable_mic(self, ours: list[str]) -> None:
        for module in ours:
            await self._pactl("unload-module", module)
        if ours:
            current = (await self._pactl("get-default-source")).strip()
            if current == MIC_SOURCE:
                raw = _raw_input_source(await self._pactl("list", "short", "sources"))
                if raw is not None:
                    await self._pactl("set-default-source", raw)
            log.info("Microphone enhancement off")
        self._mic_module = None
        self._mic_clean = True
        self._mic_problem = None

    async def _move_echo_playback(self, speakers: Speakers | None) -> None:
        """Keep the echo-cancel playback stream on the physical speakers of the console."""
        if speakers is None:
            return
        try:
            data = await self._pactl("-f", "json", "list", "sink-inputs")
            items = cast("JsonValue", json.loads(data))
        except CommandError, TimeoutError, ValueError:
            return
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            props = item.get("properties")
            if not isinstance(props, dict) or props.get("node.name") != "echo-cancel-playback":
                continue
            index = item.get("index")
            if isinstance(index, int):
                with contextlib.suppress(CommandError, TimeoutError):
                    await self._pactl("move-sink-input", str(index), speakers.sink)
                return

    async def _pactl(self, *args: str) -> str:
        return await self._user_run("pactl", *args)

    def _release_mic_blocking(self, user: tuple[int, int]) -> None:
        """Unload ORIGAMI's microphone module while Decky removes the plugin, blocking a moment."""
        env = _session(user)
        try:
            listing = run_blocking(
                "pactl", "list", "short", "modules", timeout=GIVE_BACK_SECONDS, user=user, env=env
            )
        except (CommandError, TimeoutError) as error:
            log.warning("Microphone enhancement not stopped: %s", error)
            return
        ours = _mic_module_ids(listing)
        if not ours:
            return
        try:
            current = run_blocking(
                "pactl", "get-default-source", timeout=GIVE_BACK_SECONDS, user=user, env=env
            ).strip()
            raw = None
            if current == MIC_SOURCE:
                sources = run_blocking(
                    "pactl",
                    "list",
                    "short",
                    "sources",
                    timeout=GIVE_BACK_SECONDS,
                    user=user,
                    env=env,
                )
                raw = _raw_input_source(sources)
            for module in ours:
                try:
                    run_blocking(
                        "pactl",
                        "unload-module",
                        module,
                        timeout=GIVE_BACK_SECONDS,
                        user=user,
                        env=env,
                    )
                except (CommandError, TimeoutError) as error:
                    log.warning("Microphone enhancement not stopped: %s", error)
            if raw is not None:
                run_blocking(
                    "pactl",
                    "set-default-source",
                    raw,
                    timeout=GIVE_BACK_SECONDS,
                    user=user,
                    env=env,
                )
        except (CommandError, TimeoutError) as error:
            log.warning("Microphone enhancement not stopped: %s", error)

    async def _start_again(self, sound: Sound, speakers: Speakers) -> None:
        """No node: start the filter, unless it is still coming up or a failed start waits."""
        now = self._now()
        if self._applied is not None:
            age = now - self._started_at
            if not self._seen and age < START_GRACE_SECONDS:
                return
            if self._seen and age >= STEADY_SECONDS:
                self._failures = 0
                self._retry_at = now
            else:
                wait = RETRY_SECONDS[min(self._failures, len(RETRY_SECONDS) - 1)]
                self._failures += 1
                self._retry_at = now + wait
                log.warning(
                    "Sound filter did not stay up (%d in a row); the next try is in %d s",
                    self._failures,
                    wait,
                )
            self._applied = None
            self._seen = False
        if now >= self._retry_at:
            await self._start(sound, speakers)

    async def _start(self, sound: Sound, speakers: Speakers) -> None:
        user = self._user()
        board = self._board()
        if user is None or board is None:
            return
        config = self._context.root / RUN_USER / str(user[0]) / CONFIG
        text = chain_config(SPEAKER_ZONES[board], speakers.sink, sound, self._audio_dir)
        await asyncio.to_thread(atomic_write_text, config, text)
        await self._stop()
        # The speakers played as the system has them before ORIGAMI, not a value.
        await asyncio.to_thread(self._context.journal.record, *JOURNAL, None)
        await self._user_run(
            "systemd-run",
            "--user",
            f"--unit={UNIT}",
            "--collect",
            "--quiet",
            f"--setenv=LV2_PATH={self._lv2_dir}",
            "/usr/bin/pipewire",
            "-c",
            str(config),
        )
        self._applied = controls(sound)
        self._timbre = _timbre(sound)
        self._sink = speakers.sink
        self._started_at = self._now()
        self._seen = False
        self._clean = False

    async def _stop(self) -> bool:
        """Stop the filter's service; False when it could not be stopped."""
        try:
            await self._user_run("systemctl", "--user", "stop", UNIT)
        except CommandError as error:
            if error.returncode != UNIT_NOT_LOADED:
                log.warning("Sound filter not stopped: %s", error)
                return False
        except TimeoutError:
            log.warning("Sound filter not stopped: systemctl did not answer")
            return False
        if self._seen:
            log.info("Sound filter stopped")
        self._applied = None
        self._seen = False
        return True

    async def _dump(self) -> list[JsonValue] | None:
        """pw-dump's objects, or None while the session's PipeWire does not answer."""
        try:
            return parse_dump(await self._user_run("pw-dump"))
        except (CommandError, TimeoutError, ValueError) as error:
            log.debug("No PipeWire objects: %s", error)
            return None

    async def _user_run(self, *args: str) -> str:
        user = self._user()
        if user is None:
            raise CommandError("No session user runs PipeWire")
        async with asyncio.timeout(TIMEOUT_SECONDS):
            return await self._run(*args, user=user, env=_session(user))

    def _user(self) -> tuple[int, int] | None:
        """The session user, by the owner of their PipeWire socket."""
        for socket in sorted((self._context.root / RUN_USER).glob("*/pipewire-0")):
            try:
                owner = socket.stat()
            except OSError:
                continue
            if owner.st_uid != 0:
                return owner.st_uid, owner.st_gid
        return None


def _want_filter(sound: Sound | None, owner: str | None, speakers: Speakers | None) -> bool:
    """Whether the speaker filter should run now: switched on, no owner, speakers playing."""
    return (
        sound is not None
        and sound.enabled
        and owner is None
        and speakers is not None
        and speakers.playing
    )


def _foreign(objects: list[JsonValue], speakers: Speakers | None) -> str | None:
    return foreign_filter(objects, None if speakers is None else speakers.sink)


def _session(user: tuple[int, int]) -> dict[str, str]:
    """What systemctl --user, systemd-run --user and the PipeWire tools need to find the session."""
    runtime = f"/run/user/{user[0]}"
    return {"XDG_RUNTIME_DIR": runtime, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus"}
