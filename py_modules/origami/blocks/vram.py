# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""The video memory card of the Power screen.

The size is the firmware's own setting, as in the BIOS: it is not among ORIGAMI's settings, and it
stays when the plugin is removed.
"""

import asyncio
from pathlib import Path

from origami.blocks import Context
from origami.vram import VideoMemory, VideoMemoryControl


class VideoMemoryBlock:
    def __init__(self, context: Context, record: Path) -> None:
        self._control = VideoMemoryControl(context.root, record)
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Look once as the console starts: what the firmware picked for Auto is learned then,
        before another size is chosen in the BIOS."""
        await self.state()

    async def state(self) -> VideoMemory | None:
        """The memory now, for the screen; None where ORIGAMI cannot set its size."""
        async with self._lock:
            return await asyncio.to_thread(self._control.read)

    async def write(self, size_gb: int) -> VideoMemory | None:
        """Set the size from the next start of the console on; 0 leaves it to the firmware."""
        async with self._lock:
            await asyncio.to_thread(self._control.write, size_gb)
            return await asyncio.to_thread(self._control.read)
