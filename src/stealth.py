import ctypes
import os
from ctypes import wintypes

# Enable per-monitor DPI awareness on Windows for pixel-perfect coordinates
if os.name == "nt":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

# Win32 constants for taskbar removal, capture exclusion, and click-through
GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def get_hwnd(window) -> int:
    """Resolve the underlying Win32 HWND for a Tk/Toplevel window."""
    try:
        window.update_idletasks()
        frame_hex = window.wm_frame() if hasattr(window, "wm_frame") else ""
        if frame_hex:
            return int(frame_hex, 16)
        return int(window.winfo_id())
    except Exception:
        return 0


def make_window_invisible_to_capture(window) -> bool:
    """Exclude a window from screen recordings, screenshots, and screen shares."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.SetWindowDisplayAffinity.restype = wintypes.BOOL

        hwnd = get_hwnd(window)
        if hwnd:
            return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    except Exception as e:
        print(f"SetWindowDisplayAffinity warning: {e}")
    return False


def hide_from_windows_taskbar(root_window, overlay_window) -> int:
    """
    Permanently remove root and overlay windows from the Windows Taskbar and Alt+Tab switcher.
    1. Both root and overlay windows carry WS_EX_TOOLWINDOW and lack WS_EX_APPWINDOW.
    2. Root window is set as the Win32 OWNER (GWLP_HWNDPARENT) of the overlay window.
    3. SetWindowPos with SWP_FRAMECHANGED flushes Windows Explorer's shell cache.
    4. SetWindowDisplayAffinity (WDA_EXCLUDEFROMCAPTURE) excludes both from screen capture.
    Returns the resolved overlay HWND (or 0 on failure / non-Windows).
    """
    if os.name != "nt":
        return 0
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED

        root_hwnd = get_hwnd(root_window)
        win_hwnd = get_hwnd(overlay_window)

        if root_hwnd:
            r_style = user32.GetWindowLongW(root_hwnd, GWL_EXSTYLE)
            r_style = (r_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            user32.SetWindowLongW(root_hwnd, GWL_EXSTYLE, r_style)
            user32.SetWindowPos(root_hwnd, 0, 0, 0, 0, 0, flags)

        if win_hwnd and root_hwnd:
            user32.SetWindowLongPtrW(win_hwnd, GWLP_HWNDPARENT, root_hwnd)

        if win_hwnd:
            w_style = user32.GetWindowLongW(win_hwnd, GWL_EXSTYLE)
            w_style = (w_style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            user32.SetWindowLongW(win_hwnd, GWL_EXSTYLE, w_style)
            user32.SetWindowPos(win_hwnd, 0, 0, 0, 0, 0, flags)

            make_window_invisible_to_capture(overlay_window)
            make_window_invisible_to_capture(root_window)

        return win_hwnd or 0
    except Exception as e:
        print(f"Taskbar removal warning: {e}")
        return 0


def apply_click_through_style(window, enabled: bool) -> bool:
    """Toggle Win32 WS_EX_TRANSPARENT so mouse clicks pass through to underlying windows."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = get_hwnd(window)
        if not hwnd:
            return False
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enabled:
            style |= WS_EX_TRANSPARENT
        else:
            style &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)
        return True
    except Exception as e:
        print(f"Click-through warning: {e}")
        return False


def move_window_fast(window, hwnd: int, x: int, y: int) -> None:
    """Move window cleanly via Win32 SetWindowPos (falls back to Tk geometry off-Windows)."""
    if os.name == "nt" and hwnd:
        try:
            ctypes.windll.user32.SetWindowPos(
                hwnd, 0, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
            )
            return
        except Exception:
            pass
    window.geometry(f"+{x}+{y}")


def apply_rounded_corners(window, radius: int = 14, width: int | None = None, height: int | None = None) -> bool:
    """
    Apply smooth rounded corners to a borderless Tk/Toplevel window on Windows.
    Uses Win11 DWMWA_WINDOW_CORNER_PREFERENCE when available and Win32 CreateRoundRectRgn
    so borderless overrideredirect(True) windows are cleanly rounded on both Win10 and Win11.
    """
    if os.name != "nt":
        return False
    try:
        hwnd = get_hwnd(window)
        if not hwnd:
            return False

        # 1. Windows 11 DWM smooth corner preference (DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2)
        try:
            dwmapi = ctypes.windll.dwmapi
            preference = ctypes.c_int(2)
            dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                ctypes.c_uint(33),
                ctypes.byref(preference),
                ctypes.sizeof(preference),
            )
        except Exception:
            pass

        # 2. Win32 SetWindowRgn with CreateRoundRectRgn for guaranteed borderless rounding
        w = int(width if width is not None else window.winfo_width())
        h = int(height if height is not None else window.winfo_height())
        if w > 10 and h > 10:
            gdi32 = ctypes.windll.gdi32
            user32 = ctypes.windll.user32
            rgn = gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius * 2, radius * 2)
            if rgn:
                user32.SetWindowRgn(wintypes.HWND(hwnd), rgn, True)
        return True
    except Exception as e:
        print(f"Rounded corners warning: {e}")
        return False
