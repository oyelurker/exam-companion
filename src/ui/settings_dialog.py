import threading
import tkinter as tk

from src.solver import DEFAULT_GEMINI_MODEL, GEMINI_MODEL_PRESETS, GeminiQuizSolver
from src.stealth import apply_rounded_corners, hide_from_windows_taskbar, make_window_invisible_to_capture


def _round_rect_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    """Return polygon points for a smooth rounded rectangle on a Tk Canvas."""
    r = max(2.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


def draw_round_rect(canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float, r: float, **kwargs) -> int:
    """Draw a smooth rounded rectangle on a Tk Canvas."""
    return canvas.create_polygon(_round_rect_points(x1, y1, x2, y2, r), smooth=True, **kwargs)


def draw_gemini_sparkle(canvas: tk.Canvas, cx: float, cy: float, size: float = 11.0, bg: str = "#111520") -> None:
    """Draw a crisp 4-point Gemini-inspired sparkle logo on a Tk Canvas."""
    r = size
    inner = size * 0.28
    canvas.create_oval(cx - r * 0.9, cy - r * 0.9, cx + r * 0.9, cy + r * 0.9, fill=bg, outline="")
    pts = [
        cx, cy - r,
        cx + inner, cy - inner,
        cx + r, cy,
        cx + inner, cy + inner,
        cx, cy + r,
        cx - inner, cy + inner,
        cx - r, cy,
        cx - inner, cy - inner,
    ]
    canvas.create_polygon(pts, fill="#60A5FA", outline="#93C5FD", width=1, smooth=True)
    c_r = size * 0.36
    c_in = size * 0.14
    core_pts = [
        cx, cy - c_r,
        cx + c_in, cy - c_in,
        cx + c_r, cy,
        cx + c_in, cy + c_in,
        cx, cy + c_r,
        cx - c_in, cy + c_in,
        cx - c_r, cy,
        cx - c_in, cy - c_in,
    ]
    canvas.create_polygon(core_pts, fill="#E0F2FE", outline="")
    sx, sy, sr = cx + size * 0.72, cy - size * 0.65, size * 0.28
    si = sr * 0.3
    canvas.create_polygon(
        [sx, sy - sr, sx + si, sy - si, sx + sr, sy, sx + si, sy + si,
         sx, sy + sr, sx - si, sy + si, sx - sr, sy, sx - si, sy - si],
        fill="#A78BFA", outline="",
    )


class RoundedButton(tk.Canvas):
    """Smooth rounded pill/card button drawn on a Tk Canvas."""

    def __init__(
        self,
        parent,
        text: str,
        command,
        width: int = 120,
        height: int = 32,
        radius: int = 10,
        parent_bg: str = "#131824",
        fill: str = "#1E2536",
        hover_fill: str = "#2A344B",
        outline: str = "",
        fg: str = "#F8FAFC",
        font: tuple = ("Segoe UI", 9, "bold"),
    ):
        super().__init__(
            parent, width=width, height=height, bg=parent_bg,
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self._text = text
        self._command = command
        self._btn_w = width
        self._btn_h = height
        self._r = radius
        self._fill = fill
        self._hover_fill = hover_fill
        self._outline = outline
        self._fg = fg
        self._font = font
        self._disabled = False
        self._hovered = False

        self._redraw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _redraw(self):
        self.delete("all")
        bg_c = self._hover_fill if (self._hovered and not self._disabled) else self._fill
        draw_round_rect(
            self, 1, 1, self._btn_w - 1, self._btn_h - 1, self._r,
            fill=bg_c, outline=self._outline or bg_c, width=1,
        )
        self.create_text(
            self._btn_w / 2, self._btn_h / 2,
            text=self._text,
            fill="#64748B" if self._disabled else self._fg,
            font=self._font,
        )

    def _on_enter(self, _e=None):
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e=None):
        self._hovered = False
        self._redraw()

    def _on_click(self, _e=None):
        if not self._disabled and self._command:
            self._command()

    def set_style(self, fill: str, hover_fill: str, fg: str, font: tuple | None = None):
        self._fill = fill
        self._hover_fill = hover_fill
        self._fg = fg
        if font is not None:
            self._font = font
        self._redraw()

    def set_disabled(self, disabled: bool):
        self._disabled = disabled
        self.config(cursor="arrow" if disabled else "hand2")
        self._redraw()


class RoundedEntry(tk.Canvas):
    """Smooth rounded text input field."""

    def __init__(
        self,
        parent,
        height: int = 34,
        radius: int = 10,
        parent_bg: str = "#131824",
        fill: str = "#0A0D13",
        border: str = "#243047",
        focus_border: str = "#3B82F6",
        fg: str = "#F8FAFC",
        font: tuple = ("Segoe UI", 9),
        show: str = "",
    ):
        super().__init__(parent, height=height, bg=parent_bg, highlightthickness=0, bd=0)
        self._r = radius
        self._fill = fill
        self._border = border
        self._focus_border = focus_border
        self._focused = False

        self.entry = tk.Entry(
            self, bg=fill, fg=fg, insertbackground=fg,
            font=font, show=show, relief="flat", bd=0, highlightthickness=0,
        )
        self._win_id = self.create_window(12, height / 2, window=self.entry, anchor="w")

        self.bind("<Configure>", self._on_resize)
        self.entry.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._set_focus(False))

    def _set_focus(self, focused: bool):
        self._focused = focused
        self._draw_bg()

    def _on_resize(self, event):
        w, h = event.width, event.height
        self.coords(self._win_id, 12, h / 2)
        self.itemconfigure(self._win_id, width=max(40, w - 24))
        self._draw_bg()

    def _draw_bg(self):
        w = max(20, self.winfo_width())
        h = max(20, self.winfo_height())
        super().delete("bg")
        outline = self._focus_border if self._focused else self._border
        draw_round_rect(self, 1, 1, w - 1, h - 1, self._r, fill=self._fill, outline=outline, width=1, tags="bg")
        self.tag_lower("bg")

    def get(self) -> str:
        return self.entry.get()

    def insert(self, index, value: str):
        self.entry.insert(index, value)

    def delete(self, first, last):
        self.entry.delete(first, last)

    def cget(self, key: str):
        return self.entry.cget(key)

    def config(self, **kwargs):
        self.entry.config(**kwargs)


class SmoothSlider(tk.Canvas):
    """Sleek rounded track + circular thumb slider."""

    def __init__(
        self,
        parent,
        from_: int,
        to: int,
        initial: int,
        parent_bg: str = "#131824",
        track_bg: str = "#0A0D13",
        fill_color: str = "#3B82F6",
        knob_color: str = "#F8FAFC",
        height: int = 24,
        on_change=None,
    ):
        super().__init__(parent, height=height, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self._min = from_
        self._max = to
        self._val = max(from_, min(to, initial))
        self._track_bg = track_bg
        self._fill_color = fill_color
        self._knob_color = knob_color
        self._on_change = on_change

        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Button-1>", self._on_pointer)
        self.bind("<B1-Motion>", self._on_pointer)

    def get(self) -> int:
        return int(round(self._val))

    def _on_pointer(self, event):
        w = max(40, self.winfo_width())
        pad = 10
        ratio = (event.x - pad) / max(1, w - pad * 2)
        ratio = max(0.0, min(1.0, ratio))
        new_val = int(round(self._min + ratio * (self._max - self._min)))
        if new_val != self._val:
            self._val = new_val
            self._redraw()
            if self._on_change:
                self._on_change(self._val)

    def _redraw(self):
        self.delete("all")
        w = max(40, self.winfo_width())
        h = max(16, self.winfo_height())
        cy = h / 2
        pad = 10
        usable = max(1, w - pad * 2)
        ratio = (self._val - self._min) / max(1, self._max - self._min)
        kx = pad + ratio * usable

        # Background track
        draw_round_rect(self, pad, cy - 3, w - pad, cy + 3, 3, fill=self._track_bg, outline="")
        # Active fill track
        if kx > pad + 2:
            draw_round_rect(self, pad, cy - 3, kx, cy + 3, 3, fill=self._fill_color, outline="")
        # Smooth circular thumb
        r = 7
        self.create_oval(kx - r, cy - r, kx + r, cy + r, fill=self._knob_color, outline=self._fill_color, width=2)


class SmoothToggle(tk.Frame):
    """Modern pill toggle switch + label."""

    def __init__(
        self,
        parent,
        text: str,
        variable: tk.BooleanVar,
        parent_bg: str = "#131824",
        on_color: str = "#3B82F6",
        off_color: str = "#1E293B",
        text_color: str = "#F8FAFC",
    ):
        super().__init__(parent, bg=parent_bg, cursor="hand2")
        self._var = variable
        self._on_color = on_color
        self._off_color = off_color

        self._switch = tk.Canvas(self, width=36, height=20, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self._switch.pack(side="left", padx=(0, 10))

        self._label = tk.Label(
            self, text=text, bg=parent_bg, fg=text_color,
            font=("Segoe UI", 9), anchor="w", cursor="hand2",
        )
        self._label.pack(side="left", fill="x", expand=True)

        self._draw_switch()
        for w in (self, self._switch, self._label):
            w.bind("<Button-1>", self._toggle)

    def _toggle(self, _e=None):
        self._var.set(not self._var.get())
        self._draw_switch()

    def _draw_switch(self):
        self._switch.delete("all")
        is_on = bool(self._var.get())
        track_color = self._on_color if is_on else self._off_color
        draw_round_rect(self._switch, 1, 2, 35, 18, 8, fill=track_color, outline="")
        kx = 26 if is_on else 10
        self._switch.create_oval(kx - 6, 4, kx + 6, 16, fill="#FFFFFF", outline="")


def create_rounded_card(parent, parent_bg: str, card_bg: str, border: str, radius: int = 14) -> tuple[tk.Canvas, tk.Frame]:
    """Create a Canvas-backed rounded card whose inner frame automatically sizes the card."""
    canvas = tk.Canvas(parent, bg=parent_bg, highlightthickness=0, bd=0)
    inner = tk.Frame(canvas, bg=card_bg, bd=0, highlightthickness=0)
    win_id = canvas.create_window(0, 0, window=inner, anchor="nw")

    def _sync(_event=None):
        w = canvas.winfo_width()
        req_h = inner.winfo_reqheight()
        if w > 10 and req_h > 10:
            canvas.configure(height=req_h)
            canvas.itemconfigure(win_id, width=w)
            canvas.delete("card_bg")
            draw_round_rect(canvas, 1, 1, w - 1, req_h - 1, radius, fill=card_bg, outline=border, width=1, tags="card_bg")
            canvas.tag_lower("card_bg")

    canvas.bind("<Configure>", _sync)
    inner.bind("<Configure>", _sync)
    return canvas, inner


class SettingsDialog:
    """Modern, fully rounded, Gemini-branded Settings modal excluded from screen capture."""

    BG_ROOT = "#0B0E14"
    BG_HEADER = "#111520"
    BG_CARD = "#131824"
    BG_INPUT = "#0A0D13"
    BG_BTN = "#1E2536"
    BG_BTN_HOVER = "#2A344B"
    ACCENT_BLUE = "#3B82F6"
    ACCENT_BLUE_HOVER = "#2563EB"
    ACCENT_PURPLE = "#8B5CF6"
    BORDER = "#243047"
    TEXT_PRIMARY = "#F8FAFC"
    TEXT_SECONDARY = "#94A3B8"
    TEXT_MUTED = "#64748B"

    def __init__(self, parent, current_config: dict, on_save_callback):
        self.on_save = on_save_callback
        self.config = current_config.copy()
        self.parent = parent
        self._preset_buttons: dict[str, RoundedButton] = {}
        self._drag_x = 0
        self._drag_y = 0

        width, height = 460, 700
        radius = 20

        self.win = tk.Toplevel(parent)
        self.win.withdraw()
        self.win.title("Exam Companion Settings")
        try:
            self.win.wm_attributes("-toolwindow", True)
        except Exception:
            pass
        self.win.overrideredirect(True)
        self.win.configure(bg=self.BG_ROOT)
        self.win.attributes("-topmost", True)

        try:
            px = parent.winfo_x()
            py = parent.winfo_y()
            sx = max(40, min(self.win.winfo_screenwidth() - width - 40, px + 30))
            sy = max(30, min(self.win.winfo_screenheight() - height - 40, py + 15))
        except Exception:
            sx, sy = 160, 80
        self.win.geometry(f"{width}x{height}+{sx}+{sy}")

        outer = tk.Frame(self.win, bg=self.BG_ROOT, bd=0, highlightthickness=0)
        outer.pack(fill="both", expand=True)

        # 1. Header (packed top)
        header = tk.Frame(outer, bg=self.BG_HEADER, height=58)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        logo_canvas = tk.Canvas(header, width=36, height=36, bg=self.BG_HEADER, highlightthickness=0)
        logo_canvas.pack(side="left", padx=(16, 8), pady=11)
        draw_gemini_sparkle(logo_canvas, 18, 18, size=12.0, bg=self.BG_HEADER)

        title_box = tk.Frame(header, bg=self.BG_HEADER)
        title_box.pack(side="left", fill="y", pady=8)

        lbl_title = tk.Label(
            title_box, text="Exam Companion",
            bg=self.BG_HEADER, fg=self.TEXT_PRIMARY, font=("Segoe UI", 11, "bold"),
        )
        lbl_title.pack(anchor="w")

        lbl_sub = tk.Label(
            title_box, text="Powered by Google Gemini",
            bg=self.BG_HEADER, fg="#60A5FA", font=("Segoe UI", 8),
        )
        lbl_sub.pack(anchor="w")

        btn_close = tk.Label(
            header, text="✕", bg=self.BG_HEADER, fg=self.TEXT_MUTED,
            font=("Segoe UI", 11, "bold"), width=4, cursor="hand2",
        )
        btn_close.pack(side="right", fill="y", padx=(0, 8))
        btn_close.bind("<Enter>", lambda e: btn_close.config(fg="#F87171", bg="#1F1622"))
        btn_close.bind("<Leave>", lambda e: btn_close.config(fg=self.TEXT_MUTED, bg=self.BG_HEADER))
        btn_close.bind("<Button-1>", lambda e: self.win.destroy())

        for w in (header, logo_canvas, title_box, lbl_title, lbl_sub):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)

        # 2. Footer packed BEFORE body so Save/Cancel are never clipped
        btn_frame = tk.Frame(outer, bg=self.BG_ROOT, height=56)
        btn_frame.pack(side="bottom", fill="x", padx=16, pady=(4, 14))
        btn_frame.pack_propagate(False)

        btn_cancel = RoundedButton(
            btn_frame, text="Cancel", command=self.win.destroy,
            width=96, height=36, radius=10, parent_bg=self.BG_ROOT,
            fill=self.BG_BTN, hover_fill=self.BG_BTN_HOVER, fg=self.TEXT_SECONDARY,
            font=("Segoe UI", 9, "bold"),
        )
        btn_cancel.pack(side="right", padx=(10, 0), pady=8)

        btn_save = RoundedButton(
            btn_frame, text="Save Settings", command=self._save_and_close,
            width=126, height=36, radius=10, parent_bg=self.BG_ROOT,
            fill=self.ACCENT_BLUE, hover_fill=self.ACCENT_BLUE_HOVER, fg="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
        )
        btn_save.pack(side="right", pady=8)

        # 3. Body
        body = tk.Frame(outer, bg=self.BG_ROOT)
        body.pack(fill="both", expand=True, padx=16, pady=(12, 4))

        # --- Card 1: Gemini API & Model ---
        api_canvas, api_card = create_rounded_card(body, self.BG_ROOT, self.BG_CARD, self.BORDER, radius=14)
        api_canvas.pack(fill="x", pady=(0, 12))

        tk.Label(
            api_card, text="GEMINI API KEY",
            bg=self.BG_CARD, fg=self.TEXT_SECONDARY, font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(12, 4))

        key_row = tk.Frame(api_card, bg=self.BG_CARD)
        key_row.pack(fill="x", padx=14, pady=(0, 8))

        self.entry_key = RoundedEntry(
            key_row, height=34, radius=10, parent_bg=self.BG_CARD,
            fill=self.BG_INPUT, border=self.BORDER, fg=self.TEXT_PRIMARY,
            font=("Segoe UI", 9), show="•",
        )
        self.entry_key.pack(side="left", fill="x", expand=True)
        self.entry_key.insert(0, self.config.get("gemini_api_key", ""))

        self.btn_show = RoundedButton(
            key_row, text="👁", command=self._toggle_show_key,
            width=38, height=34, radius=10, parent_bg=self.BG_CARD,
            fill=self.BG_BTN, hover_fill=self.BG_BTN_HOVER, fg=self.TEXT_PRIMARY,
            font=("Segoe UI", 9),
        )
        self.btn_show.pack(side="right", padx=(8, 0))

        test_row = tk.Frame(api_card, bg=self.BG_CARD)
        test_row.pack(fill="x", padx=14, pady=(0, 10))

        self.btn_test = RoundedButton(
            test_row, text="⚡ Test Connection", command=self._test_api_key,
            width=136, height=32, radius=10, parent_bg=self.BG_CARD,
            fill=self.BG_BTN, hover_fill=self.BG_BTN_HOVER, fg="#93C5FD",
            font=("Segoe UI", 9, "bold"),
        )
        self.btn_test.pack(side="left")

        self.lbl_test_result = tk.Label(
            test_row, text="", bg=self.BG_CARD, fg=self.TEXT_SECONDARY, font=("Segoe UI", 9),
        )
        self.lbl_test_result.pack(side="left", padx=10)

        tk.Label(
            api_card, text="GEMINI VISION MODEL",
            bg=self.BG_CARD, fg=self.TEXT_SECONDARY, font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(2, 4))

        self.entry_model = RoundedEntry(
            api_card, height=34, radius=10, parent_bg=self.BG_CARD,
            fill=self.BG_INPUT, border=self.BORDER, fg=self.TEXT_PRIMARY,
            font=("Segoe UI", 9),
        )
        self.entry_model.pack(fill="x", padx=14, pady=(0, 8))
        current_model = self.config.get("gemini_model", DEFAULT_GEMINI_MODEL)
        self.entry_model.insert(0, current_model)

        presets_row = tk.Frame(api_card, bg=self.BG_CARD)
        presets_row.pack(fill="x", padx=14, pady=(0, 12))
        for m_name in GEMINI_MODEL_PRESETS:
            is_active = (m_name == current_model)
            btn_w = 136 if len(m_name) > 16 else 118
            btn = RoundedButton(
                presets_row, text=m_name,
                command=lambda name=m_name: self._set_model_text(name),
                width=btn_w, height=30, radius=9, parent_bg=self.BG_CARD,
                fill=self.ACCENT_BLUE if is_active else self.BG_BTN,
                hover_fill=self.ACCENT_BLUE_HOVER if is_active else self.BG_BTN_HOVER,
                fg="#FFFFFF" if is_active else self.TEXT_SECONDARY,
                font=("Segoe UI", 8, "bold" if is_active else "normal"),
            )
            btn.pack(side="left", padx=(0, 6))
            self._preset_buttons[m_name] = btn

        # --- Card 2: Appearance & Stealth Preferences ---
        pref_canvas, pref_card = create_rounded_card(body, self.BG_ROOT, self.BG_CARD, self.BORDER, radius=14)
        pref_canvas.pack(fill="x", pady=(0, 8))

        tk.Label(
            pref_card, text="OVERLAY OPACITY",
            bg=self.BG_CARD, fg=self.TEXT_SECONDARY, font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(12, 2))

        initial_opacity = max(1, min(100, int(round(float(self.config.get("opacity", 0.50)) * 100))))
        op_frame = tk.Frame(pref_card, bg=self.BG_CARD)
        op_frame.pack(fill="x", padx=14, pady=(0, 6))

        self.lbl_opacity = tk.Label(
            op_frame, text=f"{initial_opacity}%",
            bg=self.BG_CARD, fg="#60A5FA", font=("Segoe UI", 9, "bold"), width=5, anchor="e",
        )
        self.lbl_opacity.pack(side="right")

        self.scale_opacity = SmoothSlider(
            op_frame, from_=1, to=100, initial=initial_opacity,
            parent_bg=self.BG_CARD, track_bg=self.BG_INPUT, fill_color=self.ACCENT_BLUE,
            on_change=self._on_opacity_change,
        )
        self.scale_opacity.pack(side="left", fill="x", expand=True)

        tk.Label(
            pref_card, text="ANSWER TEXT SIZE",
            bg=self.BG_CARD, fg=self.TEXT_SECONDARY, font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(4, 2))

        initial_font = max(6, min(24, int(self.config.get("font_size", 8))))
        font_frame = tk.Frame(pref_card, bg=self.BG_CARD)
        font_frame.pack(fill="x", padx=14, pady=(0, 8))

        self.lbl_font = tk.Label(
            font_frame, text=f"{initial_font}pt",
            bg=self.BG_CARD, fg="#A78BFA", font=("Segoe UI", 9, "bold"), width=5, anchor="e",
        )
        self.lbl_font.pack(side="right")

        self.scale_font = SmoothSlider(
            font_frame, from_=6, to=24, initial=initial_font,
            parent_bg=self.BG_CARD, track_bg=self.BG_INPUT, fill_color=self.ACCENT_PURPLE,
            on_change=lambda v: self.lbl_font.config(text=f"{v}pt"),
        )
        self.scale_font.pack(side="left", fill="x", expand=True)

        self.var_ghost = tk.BooleanVar(value=self.config.get("glass_mode", False))
        self.var_autocopy = tk.BooleanVar(value=self.config.get("auto_copy", True))
        self.var_topmost = tk.BooleanVar(value=self.config.get("always_on_top", True))
        self.var_math_code = tk.BooleanVar(value=self.config.get("math_code_mode", False))

        toggles = [
            (self.var_ghost, "Ghost Mode (100% Invisible Background)"),
            (self.var_autocopy, "Auto-copy answer to clipboard on solve"),
            (self.var_topmost, "Always keep overlay on top"),
            (self.var_math_code, "Math & Code Mode (Unicode math + code indent)"),
        ]
        for idx, (var, label) in enumerate(toggles):
            pad_bottom = 14 if idx == len(toggles) - 1 else 6
            SmoothToggle(
                pref_card, text=label, variable=var,
                parent_bg=self.BG_CARD, on_color=self.ACCENT_BLUE,
                off_color=self.BG_BTN, text_color=self.TEXT_PRIMARY,
            ).pack(fill="x", padx=14, pady=(2, pad_bottom))

        self.win.bind("<Escape>", lambda e: self.win.destroy())

        hide_from_windows_taskbar(parent, self.win)
        make_window_invisible_to_capture(self.win)
        self.win.deiconify()
        self.win.update_idletasks()
        self.win.lift()
        make_window_invisible_to_capture(self.win)
        apply_rounded_corners(self.win, radius=radius, width=width, height=height)
        self.win.grab_set()

    def _start_drag(self, event):
        self._drag_x = event.x_root - self.win.winfo_x()
        self._drag_y = event.y_root - self.win.winfo_y()

    def _on_drag(self, event):
        x = event.x_root - self._drag_x
        y = event.y_root - self._drag_y
        self.win.geometry(f"+{x}+{y}")

    def _set_model_text(self, name: str):
        self.entry_model.delete(0, "end")
        self.entry_model.insert(0, name)
        for m_name, btn in self._preset_buttons.items():
            active = (m_name == name)
            btn.set_style(
                fill=self.ACCENT_BLUE if active else self.BG_BTN,
                hover_fill=self.ACCENT_BLUE_HOVER if active else self.BG_BTN_HOVER,
                fg="#FFFFFF" if active else self.TEXT_SECONDARY,
                font=("Segoe UI", 8, "bold" if active else "normal"),
            )

    def _on_opacity_change(self, val: int):
        self.lbl_opacity.config(text=f"{val}%")
        try:
            self.parent.attributes("-alpha", float(val) / 100.0)
        except Exception:
            pass

    def _toggle_show_key(self):
        if self.entry_key.cget("show") == "":
            self.entry_key.config(show="•")
        else:
            self.entry_key.config(show="")

    def _test_api_key(self):
        key = self.entry_key.get().strip()
        model = self.entry_model.get().strip() or DEFAULT_GEMINI_MODEL

        self.lbl_test_result.config(text="Testing...", fg=self.TEXT_SECONDARY)
        self.btn_test.set_disabled(True)

        def worker():
            solver = GeminiQuizSolver(api_key=key, model=model)
            ok, msg = solver.test_connection()

            def update_ui():
                try:
                    if not self.win.winfo_exists():
                        return
                    self.btn_test.set_disabled(False)
                    if ok:
                        self.lbl_test_result.config(text="✓ Connected!", fg="#34D399")
                    else:
                        self.lbl_test_result.config(text=f"✕ {msg[:26]}", fg="#F87171")
                except Exception:
                    pass

            try:
                if self.win.winfo_exists():
                    self.win.after(0, update_ui)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _save_and_close(self):
        key = self.entry_key.get().strip()
        model = self.entry_model.get().strip() or DEFAULT_GEMINI_MODEL

        self.config["gemini_api_key"] = key
        self.config["gemini_model"] = model
        self.config["opacity"] = float(self.scale_opacity.get()) / 100.0
        self.config["font_size"] = int(self.scale_font.get())
        self.config["glass_mode"] = self.var_ghost.get()
        self.config["auto_copy"] = self.var_autocopy.get()
        self.config["always_on_top"] = self.var_topmost.get()
        self.config["math_code_mode"] = self.var_math_code.get()
        self.on_save(self.config)
        self.win.destroy()
