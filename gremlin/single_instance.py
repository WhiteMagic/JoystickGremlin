# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import ctypes
from typing import TYPE_CHECKING

import win32api
import win32con
import win32event
import win32gui
import win32process
import winerror

if TYPE_CHECKING:
    from _win32typing import PyHANDLE

# Class name of the tray icon's helper window, used to find the running instance.
TRAY_WINDOW_CLASS = "JoystickGremlinSystemTray"
# Private message asking the helper window to restore the main window.
WM_RESTORE_WINDOW = win32con.WM_USER + 21

_MUTEX_NAME = "JoystickGremlinSingleInstance"


def acquire_instance_lock(name: str = _MUTEX_NAME) -> PyHANDLE | None:
    """Attempts to become the only running Gremlin instance.

    The lock is held until the returned handle is closed or garbage collected, the
    system releases it if Gremlin crashes.

    Args:
        name: name of the system wide mutex representing the lock

    Returns:
        Handle holding the lock, None if another instance already holds it
    """
    try:
        handle = win32event.CreateMutex(None, False, name)
    except win32event.error as e:
        # The mutex of an instance running as administrator exists but cannot be
        # opened by one running without these privileges.
        if e.winerror == winerror.ERROR_ACCESS_DENIED:
            return None
        raise
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        handle.Close()
        return None
    return handle


def show_running_instance() -> None:
    """Brings the window of the already running instance to the foreground.

    Informs the user via a message box if the running instance cannot be reached,
    i.e. it is still starting, has no tray icon, or runs as administrator.
    """
    try:
        hwnd = win32gui.FindWindow(TRAY_WINDOW_CLASS, None)
        # Windows only lets the process the user just launched change the foreground
        # window, this passes that permission on to the running instance.
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        ctypes.windll.user32.AllowSetForegroundWindow(pid)
        win32gui.PostMessage(hwnd, WM_RESTORE_WINDOW, 0, 0)
    except win32gui.error:
        win32api.MessageBox(
            0,
            "Joystick Gremlin is already running.",
            "Joystick Gremlin",
            win32con.MB_OK | win32con.MB_ICONINFORMATION,
        )
