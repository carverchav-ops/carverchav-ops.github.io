"""Windows toast notifications. Does nothing on other systems."""

from __future__ import annotations

import sys

APP_ID = "Carver.APPLN"  # must match the AppUserModelID on the Start Menu shortcut


def set_app_id() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def notify(title: str, body: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        from windows_toasts import InteractableWindowsToaster, Toast

        toast = Toast()
        toast.text_fields = [title, body]
        InteractableWindowsToaster("APPLN", APP_ID).show_toast(toast)
        return True
    except Exception:
        try:  # not started from the installed shortcut: fall back to a generic sender
            from windows_toasts import Toast, WindowsToaster

            toast = Toast()
            toast.text_fields = [title, body]
            WindowsToaster("APPLN").show_toast(toast)
            return True
        except Exception:
            return False
