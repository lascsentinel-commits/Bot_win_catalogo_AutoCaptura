"""Utilidades de detección y enfoque de Universal Gcode Sender sin pywin32."""

import ctypes
import os
import re
import subprocess
from typing import List, Tuple

_UGS_REGEX = re.compile(r"\bugs\b", re.IGNORECASE)


def _is_ugs_title(title: str) -> bool:
    """Retorna True si el título de ventana pertenece a Universal Gcode Sender."""
    if not title:
        return False
    low = title.lower()
    if "universal gcode sender" in low or "ugsplatform" in low or "ugs platform" in low:
        return True
    return bool(_UGS_REGEX.search(title))


def _find_windows_ugs_hwnds() -> List[Tuple[int, str]]:
    """Lista las ventanas visibles en Windows cuyo título corresponda a UGS."""
    if os.name != "nt":
        return []

    user32 = ctypes.windll.user32
    found: List[Tuple[int, str]] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if _is_ugs_title(title):
            found.append((int(hwnd), title))
        return True

    user32.EnumWindows(EnumWindowsProc(_callback), 0)
    return found


def find_ugs_running() -> bool:
    """Indica si hay una instancia de UGS abierta en el sistema actual."""
    if os.name == "nt":
        return bool(_find_windows_ugs_hwnds())

    for cmd in (["pgrep", "-fi", "ugsplatform"], ["wmctrl", "-l"]):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
            if proc.returncode != 0:
                continue
            if cmd[0] == "pgrep" and proc.stdout.strip():
                return True
            if cmd[0] == "wmctrl":
                for line in proc.stdout.splitlines():
                    if _is_ugs_title(line):
                        return True
        except Exception:
            continue
    return False


def bring_ugs_to_front() -> bool:
    """Trae la ventana de Universal Gcode Sender al frente sin romper si falla."""
    if os.name == "nt":
        matches = _find_windows_ugs_hwnds()
        if not matches:
            return False
        user32 = ctypes.windll.user32
        hwnd = matches[0][0]
        try:
            SW_RESTORE = 9
            SW_SHOW = 5
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            else:
                user32.ShowWindow(hwnd, SW_SHOW)

            # Desbloqueo suave del foco en Windows enviando pulsación vacía de Alt
            fg_hwnd = user32.GetForegroundWindow()
            kernel32 = ctypes.windll.kernel32
            cur_tid = kernel32.GetCurrentThreadId()
            fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
            attached = False
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                if attached:
                    user32.AttachThreadInput(cur_tid, fg_tid, False)
            return True
        except Exception:
            return False

    for cmd in (
        ["wmctrl", "-a", "Universal Gcode Sender"],
        ["xdotool", "search", "--name", "Universal Gcode Sender", "windowactivate"],
    ):
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=2)
            if proc.returncode == 0:
                return True
        except Exception:
            continue
    return False
