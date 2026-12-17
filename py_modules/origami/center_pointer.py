# SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Put the hidden pointer of an X display in the middle of the window it is over.

A program for the system's Python, not a module of the plugin: ORIGAMI feeds this file to
python3 as the user who owns the display, as it runs xprop, and Decky's own Python cannot be
started for it. It keeps to what an older Python understands.

gamescope magnifies around its pointer and takes no place for it from outside. Xwayland turns
the warp of a pointer whose cursor is hidden into a pointer lock with a position hint, and
gamescope goes by the hint: on the console the magnifier moved to the middle and the game's
camera stayed (2026-12-17, Xwayland 26.0.99.903, gamescope 3.17.0). A pointer whose cursor shows
is left alone: Xwayland does not pass its warp on, and the game would see the pointer jump.

Usage: python3 -I - <display>
"""

import ctypes
import sys

ALPHA = 0xFF000000
"""The bits of a cursor's pixel that say how much of it shows."""


class CursorImage(ctypes.Structure):
    """XFixesCursorImage of libXfixes."""

    _fields_ = (
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
        ("xhot", ctypes.c_ushort),
        ("yhot", ctypes.c_ushort),
        ("cursor_serial", ctypes.c_ulong),
        ("pixels", ctypes.POINTER(ctypes.c_ulong)),
        ("atom", ctypes.c_ulong),
        ("name", ctypes.c_char_p),
    )


def load_xlib() -> ctypes.CDLL:
    """libX11 with the calls used here declared, so that a display and a window keep all 64 bits."""
    xlib = ctypes.CDLL("libX11.so.6")
    # A window's id is an XID.
    display, xid = ctypes.c_void_p, ctypes.c_ulong
    number, count = ctypes.c_int, ctypes.c_uint
    xid_p, number_p, count_p = (ctypes.POINTER(kind) for kind in (xid, number, count))
    xlib.XOpenDisplay.restype = display
    xlib.XOpenDisplay.argtypes = (ctypes.c_char_p,)
    xlib.XDefaultRootWindow.restype = xid
    xlib.XDefaultRootWindow.argtypes = (display,)
    xlib.XQueryPointer.argtypes = (display, xid, xid_p, xid_p, *[number_p] * 4, count_p)
    xlib.XGetGeometry.argtypes = (display, xid, xid_p, number_p, number_p, *[count_p] * 4)
    xlib.XWarpPointer.argtypes = (display, xid, xid, number, number, count, count, number, number)
    xlib.XFree.argtypes = (ctypes.c_void_p,)
    xlib.XCloseDisplay.argtypes = (display,)
    return xlib


def load_xfixes() -> ctypes.CDLL:
    xfixes = ctypes.CDLL("libXfixes.so.3")
    xfixes.XFixesGetCursorImage.restype = ctypes.POINTER(CursorImage)
    xfixes.XFixesGetCursorImage.argtypes = (ctypes.c_void_p,)
    return xfixes


def window_under_pointer(xlib: ctypes.CDLL, display: int) -> int:
    """The top window the pointer is over, 0 when the display's windows do not have the pointer.

    Xwayland names none while the pointer is with a window of another display.
    """
    root, child = ctypes.c_ulong(), ctypes.c_ulong()
    root_x, root_y, x, y = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
    buttons = ctypes.c_uint()
    xlib.XQueryPointer(
        display,
        xlib.XDefaultRootWindow(display),
        ctypes.byref(root),
        ctypes.byref(child),
        ctypes.byref(root_x),
        ctypes.byref(root_y),
        ctypes.byref(x),
        ctypes.byref(y),
        ctypes.byref(buttons),
    )
    return child.value


def cursor_shows(xlib: ctypes.CDLL, xfixes: ctypes.CDLL, display: int) -> bool:
    """Whether the display's cursor has a pixel to see; a game hides its own with an empty one."""
    image = xfixes.XFixesGetCursorImage(display)
    if not image:
        return False
    cursor = image.contents
    shows = any(cursor.pixels[index] & ALPHA for index in range(cursor.width * cursor.height))
    xlib.XFree(image)
    return shows


def middle(xlib: ctypes.CDLL, display: int, window: int) -> tuple[int, int]:
    root = ctypes.c_ulong()
    x, y = ctypes.c_int(), ctypes.c_int()
    width, height = ctypes.c_uint(), ctypes.c_uint()
    border, depth = ctypes.c_uint(), ctypes.c_uint()
    xlib.XGetGeometry(
        display,
        window,
        ctypes.byref(root),
        ctypes.byref(x),
        ctypes.byref(y),
        ctypes.byref(width),
        ctypes.byref(height),
        ctypes.byref(border),
        ctypes.byref(depth),
    )
    return width.value // 2, height.value // 2


def main(name: str) -> None:
    try:
        xlib, xfixes = load_xlib(), load_xfixes()
    except OSError as error:
        sys.exit(f"No X libraries for the system's Python: {error}")
    display = xlib.XOpenDisplay(name.encode())
    if not display:
        sys.exit(f"Cannot open display {name}")
    window = window_under_pointer(xlib, display)
    if window and not cursor_shows(xlib, xfixes, display):
        x, y = middle(xlib, display, window)
        xlib.XWarpPointer(display, 0, window, 0, 0, 0, 0, x, y)
    # Closing sends what Xlib still holds; an X error ends the program with Xlib's message.
    xlib.XCloseDisplay(display)


if __name__ == "__main__":
    main(sys.argv[1])
