# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Decky entry point: a thin adapter over the backend in py_modules/origami."""

from pathlib import Path
from typing import TypeIs, cast

import decky

from origami.app import Environment, Origami
from origami.fsr4_fetch import Release
from origami.jsonio import JsonValue
from origami.lighting import Lighting
from origami.wire import from_wire, to_wire


class Plugin:
    def __init__(self) -> None:
        environment = Environment(
            root=Path("/"),
            settings_dir=Path(decky.DECKY_PLUGIN_SETTINGS_DIR),
            data_dir=Path(decky.DECKY_PLUGIN_RUNTIME_DIR),
            decky_home=Path(decky.DECKY_HOME),
            plugin_dir=Path(decky.DECKY_PLUGIN_DIR),
            user_home=Path(decky.DECKY_USER_HOME),
            version=decky.DECKY_PLUGIN_VERSION,
            decky_version=decky.DECKY_VERSION or None,
        )
        self._app = Origami(environment, emit=decky.emit)

    async def _main(self) -> None:
        await self._app.start()

    async def _unload(self) -> None:
        # Must not await anything: see Origami.stop.
        self._app.stop()

    async def _uninstall(self) -> None:
        # Runs right after _unload, under the same rule.
        self._app.uninstall()

    async def get_info(self) -> JsonValue:
        return to_wire(await self._app.info())

    async def get_telemetry(self) -> JsonValue:
        return to_wire(await self._app.telemetry())

    async def get_settings(self) -> JsonValue:
        return to_wire(await self._app.settings())

    async def update_settings(self, changes: object) -> JsonValue:
        if not isinstance(changes, dict):
            raise TypeError("Settings changes must be an object")
        settings = await self._app.update_settings(from_wire(cast("dict[str, object]", changes)))
        return to_wire(settings)

    async def preview_lighting(self, lighting: object) -> None:
        if not isinstance(lighting, dict):
            raise TypeError("Lighting must be an object")
        await self._app.preview_lighting(
            Lighting.from_json(from_wire(cast("dict[str, object]", lighting)))
        )

    async def get_gyro(self) -> JsonValue:
        return (await self._app.gyro()).value

    async def get_trigger_state(self) -> JsonValue:
        return (await self._app.trigger_state()).value

    async def test_trigger_rumble(self, app_id: object = None) -> None:
        if app_id is not None and not _app_id(app_id):
            raise TypeError("The game whose vibration is tested is a Steam app id or none")
        await self._app.test_trigger_rumble(app_id)

    async def test_vibration(self, app_id: object = None) -> None:
        if app_id is not None and not _app_id(app_id):
            raise TypeError("The game whose vibration is tested is a Steam app id or none")
        await self._app.test_vibration(app_id)

    async def paste(self) -> bool:
        return await self._app.paste()

    async def get_sound(self) -> JsonValue:
        return to_wire(await self._app.sound())

    async def get_power(self) -> JsonValue:
        return to_wire(await self._app.power())

    async def get_video_memory(self) -> JsonValue:
        return to_wire(await self._app.video_memory())

    async def set_video_memory(self, size_gb: object) -> JsonValue:
        if not isinstance(size_gb, int) or isinstance(size_gb, bool):
            raise TypeError("The video memory is set in whole gigabytes")
        return to_wire(await self._app.set_video_memory(size_gb))

    async def game_started(self) -> None:
        await self._app.game_started()

    async def set_steam_tdp_limit(self, on: object) -> None:
        if not isinstance(on, bool):
            raise TypeError("Steam's TDP slider is on or off")
        await self._app.set_steam_tdp_limit(on=on)

    async def set_game(self, app_id: object) -> None:
        if app_id is not None and not _app_id(app_id):
            raise TypeError("The running game is a Steam app id or none")
        await self._app.set_game(app_id)

    async def game_starting(self, app_id: object, launch_options: object = None) -> None:
        if not _app_id(app_id):
            raise TypeError("The game Steam launches is a Steam app id")
        if launch_options is not None and not isinstance(launch_options, str):
            raise TypeError("Launch options are text or none")
        await self._app.game_starting(app_id, launch_options)

    async def get_sharpness(self) -> JsonValue:
        return to_wire(await self._app.sharpness())

    async def get_monitoring(self) -> JsonValue:
        return to_wire(await self._app.monitoring())

    async def get_storage(self) -> JsonValue:
        return to_wire(await self._app.storage())

    async def scan_cleanup(self) -> JsonValue:
        return to_wire(await self._app.scan_cleanup())

    async def clean_up(self, keys: object) -> JsonValue:
        if not isinstance(keys, list) or not all(
            isinstance(key, str) for key in cast("list[object]", keys)
        ):
            raise TypeError("The items to clean up are a list of their keys")
        return to_wire(await self._app.clean_up(cast("list[str]", keys)))

    async def get_fsr4(self) -> JsonValue:
        return to_wire(await self._app.fsr4())

    async def scan_fsr4(self) -> JsonValue:
        return to_wire(await self._app.scan_fsr4())

    async def fetch_fsr4_library(self) -> None:
        await self._app.fetch_fsr4_library()

    async def fetch_fsr4_build(self, release: object) -> None:
        await self._app.fetch_fsr4_build(Release.from_json(release))

    async def remove_fsr4_build(self, name: object) -> None:
        if not isinstance(name, str):
            raise TypeError("A Proton build is its name")
        await self._app.remove_fsr4_build(name)

    async def fsr4_enabled(self, app_id: object, tool: object = None) -> None:
        if not _app_id(app_id):
            raise TypeError("The game is a Steam app id")
        if tool is not None and not isinstance(tool, str):
            raise TypeError("A Proton build is its name or none")
        await self._app.fsr4_enabled(app_id, tool)

    async def fsr4_disabled(self, app_id: object) -> None:
        if not _app_id(app_id):
            raise TypeError("The game is a Steam app id")
        await self._app.fsr4_disabled(app_id)

    async def get_changes(self) -> JsonValue:
        return to_wire(await self._app.changes())

    async def get_saturation(self) -> JsonValue:
        return await self._app.saturation()

    async def restore_saturation(self) -> None:
        await self._app.restore_saturation()

    async def get_conflicts(self) -> JsonValue:
        return to_wire(await self._app.follow_owners())

    async def restore_all(self) -> JsonValue:
        return to_wire(await self._app.restore_all())


def _app_id(value: object) -> TypeIs[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
