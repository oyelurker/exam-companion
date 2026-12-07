import ctypes
import os
import tkinter as tk
from PIL import Image, ImageGrab

from src.stealth import make_window_invisible_to_capture

try:
    import mss
    import mss.tools
    HAS_MSS = True
except ImportError:
    mss = None
    HAS_MSS = False


def capture_fullscreen() -> Image.Image | None:
    """Capture the full active screen across all monitors."""
    if HAS_MSS and mss is not None:
        try:
            with mss.MSS() as sct:
                monitor = sct.monitors[0]
                sct_img = sct.grab(monitor)
                return Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        except Exception:
            pass

    try:
        return ImageGrab.grab(all_screens=True)
    except Exception:
        try:
            return ImageGrab.grab()
        except Exception as e:
            print(f"Fullscreen grab failed: {e}")
            return None


def capture_region(bbox: tuple[int, int, int, int]) -> Image.Image | None:
    """Capture a specific screen region (left, top, right, bottom)."""
    x1, y1, x2, y2 = bbox
    width = x2 - x1
    height = y2 - y1

    if width < 5 or height < 5:
        return None

    if HAS_MSS and mss is not None:
        try:
            with mss.MSS() as sct:
                region = {"left": int(x1), "top": int(y1), "width": int(width), "height": int(height)}
                sct_img = sct.grab(region)
                return Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
        except Exception:
            pass

    try:
        return ImageGrab.grab(bbox=(x1, y1, x2, y2))
    except Exception as e:
        print(f"Region grab failed: {e}")
        return None


def capture_from_clipboard() -> Image.Image | None:
    """Fetch an image directly from the Windows clipboard (e.g., after Win+Shift+S)."""
    try:
        content = ImageGrab.grabclipboard()
        if isinstance(content, Image.Image):
            return content
        if isinstance(content, list) and len(content) > 0:
            file_path = content[0]
            if os.path.exists(file_path) and file_path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp")):
                with Image.open(file_path) as im:
                    return im.copy()
    except Exception as e:
        print(f"Clipboard grab error: {e}")
    return None


class SnipSelector:
    """Full-screen semi-transparent overlay for click-and-drag region selection."""

    def __init__(self, on_snip_complete):
        self.on_snip_complete = on_snip_complete
        self.start_x = 0
        self.start_y = 0
        self.current_x = 0
        self.current_y = 0
        self.rect_id = None

        self.root = tk.Toplevel()
        try:
            self.root.wm_attributes("-toolwindow", True)
        except Exception:
            pass
        self.root.attributes("-alpha", 0.3)
        self.root.attributes("-topmost", True)
        self.root.config(cursor="cross")

        # Multi-monitor DPI virtual screen handling
        try:
            user32 = ctypes.windll.user32
            vx = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
            vy = user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
            vw = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
            vh = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
            self.offset_x = int(vx)
            self.offset_y = int(vy)
            self.root.geometry(f"{vw}x{vh}+{vx}+{vy}")
            self.root.overrideredirect(True)
            screen_w = vw
        except Exception:
            self.offset_x = 0
            self.offset_y = 0
            self.root.attributes("-fullscreen", True)
            screen_w = self.root.winfo_screenwidth()

        make_window_invisible_to_capture(self.root)

        self.canvas = tk.Canvas(self.root, cursor="cross", bg="#111111", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        self.canvas.create_text(
            screen_w // 2, 40,
            text="✂️ Drag mouse to select quiz question | ESC to cancel",
            fill="#FFFFFF",
            font=("Segoe UI", 14, "bold"),
        )

        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.root.bind("<Escape>", lambda e: self._cancel())

        self.root.focus_force()

    def _on_press(self, event):
        self.start_x = event.x
        self.start_y = event.y
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        self.rect_id = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline="#00E5FF", width=2, fill="#00E5FF", stipple="gray25",
        )

    def _on_drag(self, event):
        self.current_x = event.x
        self.current_y = event.y
        if self.rect_id:
            self.canvas.coords(self.rect_id, self.start_x, self.start_y, self.current_x, self.current_y)

    def _on_release(self, event):
        self.current_x = event.x
        self.current_y = event.y

        x1 = min(self.start_x, self.current_x)
        y1 = min(self.start_y, self.current_y)
        x2 = max(self.start_x, self.current_x)
        y2 = max(self.start_y, self.current_y)

        self.root.destroy()

        real_x1 = int(x1 + getattr(self, "offset_x", 0))
        real_y1 = int(y1 + getattr(self, "offset_y", 0))
        real_x2 = int(x2 + getattr(self, "offset_x", 0))
        real_y2 = int(y2 + getattr(self, "offset_y", 0))

        if (real_x2 - real_x1) > 10 and (real_y2 - real_y1) > 10:
            img = capture_region((real_x1, real_y1, real_x2, real_y2))
            self.on_snip_complete(img)
        else:
            self.on_snip_complete(None)

    def _cancel(self):
        self.root.destroy()
        self.on_snip_complete(None)
