import ctypes
import os
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import messagebox
from PIL import Image, ImageStat

from src.capture import SnipSelector, capture_from_clipboard, capture_fullscreen
from src.clipboard import clear_windows_clipboard, set_windows_clipboard
from src.config import load_config, save_config
from src.solver import DEFAULT_GEMINI_MODEL, GeminiQuizSolver
from src.stealth import (
    apply_click_through_style,
    apply_rounded_corners,
    hide_from_windows_taskbar,
    make_window_invisible_to_capture,
    move_window_fast,
)
from src.ui.settings_dialog import SettingsDialog

try:
    from pynput import keyboard as pynput_keyboard
    HAS_PYNPUT = True
except ImportError:
    pynput_keyboard = None
    HAS_PYNPUT = False

# Color key for 100% ghost transparency on Windows
CHROMA_KEY = "#000001"
CORNER_RADIUS = 18


class ExamCompanionApp:
    """Stealthy, screen-capture-excluded AI overlay HUD powered by Gemini."""

    def __init__(self):
        self.config = load_config()
        self.solver = GeminiQuizSolver(
            api_key=self.config.get("gemini_api_key", ""),
            model=self.config.get("gemini_model", DEFAULT_GEMINI_MODEL),
            math_code_mode=self.config.get("math_code_mode", False),
        )

        # 1. Root Tkinter window: toolwindow + withdrawn
        self.root = tk.Tk()
        try:
            self.root.wm_attributes("-toolwindow", True)
        except Exception:
            pass
        self.root.withdraw()

        # 2. Main overlay: Borderless Toplevel window
        self.win = tk.Toplevel(self.root)
        self.win.withdraw()  # Withdraw before applying styles to prevent initial taskbar registration
        try:
            self.win.wm_attributes("-toolwindow", True)
        except Exception:
            pass
        self.win.title("Exam Companion")

        # Modern Obsidian & Gemini Slate Palette
        self.COLOR_BG = "#0B0E14"
        self.COLOR_HEADER = "#111622"
        self.COLOR_SURFACE = "#0E121B"
        self.COLOR_BORDER = "#1E2638"
        self.COLOR_BTN_HOVER = "#1E293B"
        self.COLOR_CLOSE_HOVER = "#3B1822"
        self.COLOR_TEXT = "#F8FAFC"
        self.COLOR_TEXT_DIM = "#CBD5E1"
        self.COLOR_MUTED = "#94A3B8"
        self.COLOR_ACCENT = "#60A5FA"
        self.COLOR_SUCCESS = "#34D399"

        # State tracking
        self.is_ghost_mode = self.config.get("glass_mode", False)
        self.is_ghost_dark_text = self.config.get("ghost_dark_text", False)
        self.ghost_auto_contrast = self.config.get("ghost_auto_contrast", True)
        self._ghost_poll_id = None
        self.is_click_through = self.config.get("click_through", False)
        self.is_visible = True
        self.is_solving = False
        self.solve_generation = 0
        self.active_cancel_event = None
        self._active_snipper = None
        self._active_settings = None
        self.last_answer = ""
        self.last_copy_text = ""
        self.last_explanation = ""
        self.last_full_text = ""
        self.history = []
        self.history_index = -1
        self._win_hwnd = 0
        self._drag_start_root_x = 0
        self._drag_start_root_y = 0
        self._drag_win_x = 0
        self._drag_win_y = 0
        self._pending_move_pos = None
        self._move_timer_id = None
        self._last_move_ts = 0.0
        self._resize_start_x = 0
        self._resize_start_y = 0
        self._resize_start_w = 0
        self._resize_start_h = 0
        self._pending_resize_size = None
        self._resize_timer_id = None
        self._last_resize_ts = 0.0

        # Square Geometry (default 200x200)
        x = self.config.get("window_x", 120)
        y = self.config.get("window_y", 120)
        size = max(160, self.config.get("window_width", 200))
        self.win.geometry(f"{size}x{size}+{x}+{y}")
        self.win.overrideredirect(True)  # Borderless, no OS chrome
        self.win.attributes("-topmost", self.config.get("always_on_top", True))

        # Explicitly remove from Windows Taskbar and establish root ownership
        self._hide_from_windows_taskbar()

        # Apply transparency
        self._apply_transparency()

        # Build rounded HUD UI
        self._build_ui()
        self._bind_events()
        self._start_global_hotkeys()

        # Deiconify after stealth styles and ownership are established
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", self.config.get("always_on_top", True))
        self._hide_from_windows_taskbar()
        apply_rounded_corners(self.win, radius=CORNER_RADIUS, width=size, height=size)
        if self.is_click_through:
            self._apply_click_through_style(update_status=True)
        if self.is_ghost_mode:
            self._sync_ghost_contrast()
            self._schedule_ghost_contrast_poll()

        # Check for Gemini API key on first run
        if not self.config.get("gemini_api_key"):
            self.root.after(700, self._show_first_run_hint)

    def _hide_from_windows_taskbar(self):
        hwnd = hide_from_windows_taskbar(self.root, self.win)
        if hwnd:
            self._win_hwnd = hwnd

    def _chroma_key(self) -> str:
        """Use near-white chroma key for dark-ink ghost mode (crisp on white pages) and near-black for light-ink."""
        return "#FEFEFE" if self.is_ghost_dark_text else CHROMA_KEY

    def _apply_transparency(self):
        """Configure transparency: 1% to 100% opacity (1% floor preserves Windows mouse hit-testing)."""
        alpha = max(0.01, min(1.0, float(self.config.get("opacity", 0.50))))
        if self.is_ghost_mode:
            chroma = self._chroma_key()
            self.win.configure(bg=chroma)
            try:
                self.win.wm_attributes("-transparentcolor", chroma)
            except Exception:
                pass
            # Keep Ghost Mode text crisp & readable instead of washed out at low HUD opacity
            self.win.attributes("-alpha", max(0.88, alpha))
        else:
            try:
                self.win.wm_attributes("-transparentcolor", "")
            except Exception:
                pass
            self.win.configure(bg=self.COLOR_BG)
            self.win.attributes("-alpha", alpha)
        make_window_invisible_to_capture(self.win)

    def _header_bg(self) -> str:
        return self._chroma_key() if self.is_ghost_mode else self.COLOR_HEADER

    def _surface_bg(self) -> str:
        return self._chroma_key() if self.is_ghost_mode else self.COLOR_SURFACE

    # --- Crisp Vector Canvas Icons ---
    def _create_vector_button(
        self,
        parent,
        draw_fn,
        base_color: str,
        hover_color: str = "#FFFFFF",
        hover_bg: str | None = None,
        size: int = 26,
        cursor: str = "hand2",
        bg_fn=None,
    ) -> tk.Canvas:
        bg_getter = bg_fn or self._header_bg
        hover_fill = hover_bg or self.COLOR_BTN_HOVER
        canvas = tk.Canvas(
            parent,
            width=size,
            height=size,
            bg=bg_getter(),
            highlightthickness=0,
            bd=0,
            cursor=cursor,
        )
        canvas.pack(side="right", padx=(1, 1), pady=1)

        def redraw(color: str, bg_c: str):
            canvas.configure(bg=bg_c)
            canvas.delete("all")
            draw_fn(canvas, size, color)

        redraw(base_color, bg_getter())
        canvas.bind("<Enter>", lambda e: redraw(hover_color, hover_fill))
        canvas.bind("<Leave>", lambda e: redraw(base_color, bg_getter()))
        self._vector_buttons.append((canvas, draw_fn, base_color, size, bg_getter))
        return canvas

    @staticmethod
    def _draw_close_icon(c: tk.Canvas, s: int, color: str):
        p = s * 0.32
        c.create_line(p, p, s - p, s - p, fill=color, width=1.6, capstyle="round")
        c.create_line(s - p, p, p, s - p, fill=color, width=1.6, capstyle="round")

    @staticmethod
    def _draw_settings_icon(c: tk.Canvas, s: int, color: str):
        # Clean 3-slider settings icon (crisper than unicode gear at small sizes)
        x1, x2 = s * 0.24, s * 0.76
        for idx, (y_frac, knob_frac) in enumerate(((0.30, 0.38), (0.50, 0.65), (0.70, 0.44))):
            y = s * y_frac
            kx = s * knob_frac
            c.create_line(x1, y, x2, y, fill=color, width=1.3, capstyle="round")
            c.create_oval(kx - 2, y - 2, kx + 2, y + 2, fill=color, outline=color)

    @staticmethod
    def _draw_copy_icon(c: tk.Canvas, s: int, color: str):
        # Overlapping sheets icon
        c.create_rectangle(s * 0.36, s * 0.24, s * 0.74, s * 0.64, outline=color, width=1.3)
        c.create_rectangle(s * 0.24, s * 0.36, s * 0.62, s * 0.76, outline=color, width=1.3, fill=c["bg"])

    @staticmethod
    def _draw_check_icon(c: tk.Canvas, s: int, color: str):
        c.create_line(s * 0.26, s * 0.52, s * 0.44, s * 0.70, s * 0.76, s * 0.32, fill=color, width=1.8, capstyle="round", joinstyle="round")

    @staticmethod
    def _draw_snip_icon(c: tk.Canvas, s: int, color: str):
        # Clean crop/capture frame with center dot
        m, k = s * 0.24, s * 0.40
        e = s - m
        ke = s - k
        c.create_line(m, k, m, m, k, m, fill=color, width=1.5, capstyle="round", joinstyle="round")
        c.create_line(ke, m, e, m, e, k, fill=color, width=1.5, capstyle="round", joinstyle="round")
        c.create_line(m, ke, m, e, k, e, fill=color, width=1.5, capstyle="round", joinstyle="round")
        c.create_line(ke, e, e, e, e, ke, fill=color, width=1.5, capstyle="round", joinstyle="round")
        c.create_oval(s * 0.44, s * 0.44, s * 0.56, s * 0.56, fill=color, outline="")

    @staticmethod
    def _draw_ink_icon(c: tk.Canvas, s: int, color: str):
        # Half-filled contrast circle (Light / Dark ink toggle)
        m = s * 0.25
        c.create_oval(m, m, s - m, s - m, outline=color, width=1.5)
        c.create_arc(m, m, s - m, s - m, start=90, extent=180, fill=color, outline=color)
    @staticmethod
    def _draw_grip_icon(c: tk.Canvas, s: int, color: str):
        c.create_line(s * 0.45, s * 0.78, s * 0.78, s * 0.45, fill=color, width=1.3, capstyle="round")
        c.create_line(s * 0.62, s * 0.78, s * 0.78, s * 0.62, fill=color, width=1.3, capstyle="round")

    def _set_copy_feedback(self, copied: bool):
        self.btn_copy.delete("all")
        if copied:
            self._draw_check_icon(self.btn_copy, 28, self.COLOR_SUCCESS)
        else:
            self._draw_copy_icon(self.btn_copy, 28, self.COLOR_MUTED)

    def _apply_surface_colors(self):
        """Synchronize all overlay surface, text, and vector icon colors with ghost mode & ink theme."""
        bg_color = self._chroma_key() if self.is_ghost_mode else self.COLOR_BG
        header_color = self._header_bg()
        surface_color = self._surface_bg()
        dark_ink = self.is_ghost_mode and self.is_ghost_dark_text

        self.container.config(bg=bg_color)
        self.header_frame.config(bg=header_color)
        self.lbl_status.config(bg=header_color, fg="#0F172A" if dark_ink else self.COLOR_TEXT_DIM)
        self.txt_answer.config(bg=surface_color, fg="#09090B" if dark_ink else self.COLOR_TEXT)
        self.bottom_bar.config(bg=surface_color)
        for canvas, draw_fn, base_color, size, bg_getter in getattr(self, "_vector_buttons", []):
            canvas.configure(bg=bg_getter())
            canvas.delete("all")
            icon_color = "#1E293B" if dark_ink else base_color
            draw_fn(canvas, size, icon_color)
        self._configure_answer_tags()

    def _configure_answer_tags(self):
        """Configure typography tags for clean Answer + Explanation layout."""
        base_size = int(self.config.get("font_size", 8))
        ans_family = "Consolas" if self.config.get("math_code_mode", False) else "Segoe UI"
        body_family = "Consolas" if self.config.get("math_code_mode", False) else "Segoe UI"
        dark_ink = self.is_ghost_mode and self.is_ghost_dark_text

        self.txt_answer.tag_configure(
            "answer_badge",
            font=("Segoe UI", max(8, base_size + 1), "bold"),
            foreground="#059669" if dark_ink else self.COLOR_SUCCESS,
        )
        self.txt_answer.tag_configure(
            "answer_text",
            font=(ans_family, max(9, base_size + 1), "bold"),
            foreground="#09090B" if dark_ink else "#FFFFFF",
            spacing3=4,
        )
        self.txt_answer.tag_configure(
            "explanation_text",
            font=(body_family, base_size),
            foreground="#1E293B" if dark_ink else self.COLOR_TEXT_DIM,
            spacing1=2,
        )
        self.txt_answer.tag_configure(
            "ready_title",
            font=("Segoe UI", max(9, base_size + 1), "bold"),
            foreground="#1D4ED8" if dark_ink else self.COLOR_ACCENT,
            spacing3=3,
        )
        self.txt_answer.tag_configure(
            "ready_hint",
            font=("Segoe UI", base_size),
            foreground="#334155" if dark_ink else self.COLOR_MUTED,
        )
        self.txt_answer.tag_configure(
            "error_text",
            font=("Segoe UI", base_size),
            foreground="#DC2626" if dark_ink else "#FCA5A5",
        )

    def _show_ready_state(self):
        self.txt_answer.delete("1.0", "end")
        self.txt_answer.insert("end", "✦ Exam Companion\n", "ready_title")
        self.txt_answer.insert("end", "Alt+S or click crop to snip", "ready_hint")

    def _build_ui(self):
        """Construct the rounded answer HUD with crisp vector icon hit targets."""
        self._vector_buttons = []
        bg_color = CHROMA_KEY if self.is_ghost_mode else self.COLOR_BG
        header_color = self._header_bg()
        surface_color = self._surface_bg()

        self.container = tk.Frame(
            self.win, bg=bg_color,
            bd=0, highlightthickness=0,
        )
        self.container.pack(fill="both", expand=True)

        # Header Strip
        self.header_frame = tk.Frame(self.container, bg=header_color, height=32)
        self.header_frame.pack(fill="x", side="top")
        self.header_frame.pack_propagate(False)

        # Right-side crisp vector action buttons
        self.btn_close = self._create_vector_button(
            self.header_frame, self._draw_close_icon,
            base_color=self.COLOR_MUTED, hover_color="#F87171", hover_bg=self.COLOR_CLOSE_HOVER,
            size=28, bg_fn=self._header_bg,
        )
        self.btn_close.bind("<Button-1>", lambda e: self.quit())

        self.btn_settings = self._create_vector_button(
            self.header_frame, self._draw_settings_icon,
            base_color=self.COLOR_MUTED, hover_color="#FFFFFF",
            size=28, bg_fn=self._header_bg,
        )
        self.btn_settings.bind("<Button-1>", lambda e: self._open_settings())

        self.btn_copy = self._create_vector_button(
            self.header_frame, self._draw_copy_icon,
            base_color=self.COLOR_MUTED, hover_color="#FFFFFF",
            size=28, bg_fn=self._header_bg,
        )
        self.btn_copy.bind("<Button-1>", lambda e: self._copy_entire_output_to_clipboard())
        self.btn_copy.bind("<Button-2>", lambda e: self._copy_explanation_to_clipboard())
        self.btn_copy.bind("<Button-3>", lambda e: self._copy_answer_to_clipboard())

        self.btn_snip = self._create_vector_button(
            self.header_frame, self._draw_snip_icon,
            base_color=self.COLOR_ACCENT, hover_color="#FFFFFF",
            size=28, bg_fn=self._header_bg,
        )
        self.btn_snip.bind("<Button-1>", lambda e: self._start_snip())

        self.btn_ink = self._create_vector_button(
            self.header_frame, self._draw_ink_icon,
            base_color=self.COLOR_MUTED, hover_color="#FFFFFF",
            size=28, bg_fn=self._header_bg,
        )
        self.btn_ink.bind("<Button-1>", lambda e: self._toggle_ghost_text_theme())

        # Title / Drag Region
        self.lbl_status = tk.Label(
            self.header_frame,
            text=" ✦ Exam Companion",
            bg=header_color,
            fg=self.COLOR_TEXT_DIM,
            font=("Segoe UI", 8, "bold"),
            cursor="fleur",
            anchor="w",
        )
        self.lbl_status.pack(side="left", fill="both", expand=True, padx=(4, 2))

        # Bottom bar packed BEFORE txt_answer so resize grip is never clipped off-screen
        self.bottom_bar = tk.Frame(self.container, bg=surface_color, height=24)
        self.bottom_bar.pack(fill="x", side="bottom")
        self.bottom_bar.pack_propagate(False)

        self.grip = self._create_vector_button(
            self.bottom_bar, self._draw_grip_icon,
            base_color=self.COLOR_MUTED, hover_color="#FFFFFF",
            size=22, cursor="size_nw_se", bg_fn=self._surface_bg,
        )
        self.grip.bind("<ButtonPress-1>", self._start_resize)
        self.grip.bind("<B1-Motion>", self._on_resize)
        self.grip.bind("<ButtonRelease-1>", self._end_resize)

        # Pure Answer Area
        current_font_size = self.config.get("font_size", 8)
        self.txt_answer = tk.Text(
            self.container,
            wrap="word",
            bg=surface_color,
            fg=self.COLOR_TEXT,
            insertbackground="#FFFFFF",
            selectbackground="#2563EB",
            selectforeground="#FFFFFF",
            font=("Segoe UI", current_font_size),
            tabs=("24p",),
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=8,
            cursor="xterm",
        )
        self.txt_answer.pack(fill="both", expand=True)
        self._configure_answer_tags()
        self._show_ready_state()

        def _on_txt_key(event):
            if event.state & 4:
                k = event.keysym.lower()
                if k == "a":
                    self.txt_answer.tag_add("sel", "1.0", "end")
                    return "break"
                if k == "c":
                    self._copy_selection_or_full()
                    return "break"
                return None

            if event.state & 8 or event.state & 0x20000 or event.keysym.startswith("Alt"):
                return None

            if event.keysym in ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next", "Escape", "Tab", "Pause", "Cancel", "Break"):
                return None

            return "break"

        self.txt_answer.bind("<Key>", _on_txt_key)
        self.txt_answer.bind("<<Paste>>", lambda e: "break")
        self.txt_answer.bind("<<Clear>>", lambda e: "break")
        self.txt_answer.bind("<<Cut>>", lambda e: (self._copy_selection_or_full(), "break")[1])

    def _bind_events(self):
        """Bind dragging, shortcuts, and context menu."""
        for widget in (self.header_frame, self.lbl_status):
            widget.bind("<ButtonPress-1>", self._start_move)
            widget.bind("<B1-Motion>", self._on_move)
            widget.bind("<ButtonRelease-1>", self._end_move)

        self.context_menu = tk.Menu(self.win, tearoff=0, bg=self.COLOR_SURFACE, fg=self.COLOR_TEXT)
        self.context_menu.add_command(label="✂ Snip Question (Alt+S)", command=self._start_snip)
        self.context_menu.add_command(label="📋 Paste from Clipboard (Ctrl+V)", command=self._solve_from_clipboard)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="📑 Copy Entire Text (Ctrl+C)", command=self._copy_entire_output_to_clipboard)
        self.context_menu.add_command(label="📄 Copy Answer Only (Ctrl+1)", command=self._copy_answer_to_clipboard)
        self.context_menu.add_command(label="📄 Copy Explanation Only (Ctrl+2)", command=self._copy_explanation_to_clipboard)
        self.context_menu.add_command(label="✂ Copy Selection (if highlighted)", command=self._copy_selection_or_full)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🖥 Solve Fullscreen (Alt+F)", command=self._solve_fullscreen)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="◀ Previous Answer (Ctrl+←)", command=self._history_prev)
        self.context_menu.add_command(label="▶ Next Answer (Ctrl+→)", command=self._history_next)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🗚 Increase Font (Ctrl++)", command=lambda: self._adjust_font_size(+1))
        self.context_menu.add_command(label="🗛 Decrease Font (Ctrl+-)", command=lambda: self._adjust_font_size(-1))
        self.context_menu.add_command(label="🖱 Toggle Click-Through (Ctrl+T)", command=self._toggle_click_through)
        self.context_menu.add_command(label="∑ Toggle Math & Code Mode (Ctrl+M)", command=self._toggle_math_code_mode)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="👻 Toggle Ghost Mode (Ctrl+Q)", command=self._toggle_ghost_mode)
        self.context_menu.add_command(label="🌓 Ghost Text: Dark/Light (Ctrl+I)", command=self._toggle_ghost_text_theme)
        self.context_menu.add_command(label="➕ More Transparent (Ctrl+<)", command=lambda: self._adjust_opacity(-0.04))
        self.context_menu.add_command(label="➖ Less Transparent (Ctrl+>)", command=lambda: self._adjust_opacity(+0.04))
        self.context_menu.add_separator()
        self.context_menu.add_command(label="⚙ Settings (Gemini)", command=self._open_settings)
        self.context_menu.add_command(label="🚨 Panic Wipe & Hide (Ctrl+Shift+H / Pause)", command=self._panic_wipe)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="✕ Close Overlay (Esc)", command=self.quit)

        for widget in (self.win, self.container, self.header_frame, self.txt_answer, self.bottom_bar):
            widget.bind("<Button-3>", self._show_context_menu)

        for widget in (self.win, self.container, self.header_frame, self.lbl_status, self.bottom_bar):
            widget.bind("<Button-1>", lambda e: self.win.focus_force(), add="+")

        def _wrap(fn):
            def handler(e=None):
                fn()
                return "break"
            return handler

        shortcuts = {
            "<Control-v>": _wrap(self._solve_from_clipboard),
            "<Control-V>": _wrap(self._solve_from_clipboard),
            "<Control-c>": _wrap(self._copy_selection_or_full),
            "<Control-C>": _wrap(self._copy_selection_or_full),
            "<Control-Shift-c>": _wrap(self._copy_entire_output_to_clipboard),
            "<Control-Shift-C>": _wrap(self._copy_entire_output_to_clipboard),
            "<Control-Key-1>": _wrap(self._copy_answer_to_clipboard),
            "<Control-Key-2>": _wrap(self._copy_explanation_to_clipboard),
            "<Control-1>": _wrap(self._copy_answer_to_clipboard),
            "<Control-2>": _wrap(self._copy_explanation_to_clipboard),
            "<Control-e>": _wrap(self._copy_explanation_to_clipboard),
            "<Control-E>": _wrap(self._copy_explanation_to_clipboard),
            "<Alt-s>": _wrap(self._start_snip),
            "<Alt-S>": _wrap(self._start_snip),
            "<Alt-f>": _wrap(self._solve_fullscreen),
            "<Alt-F>": _wrap(self._solve_fullscreen),
            "<Control-f>": _wrap(self._solve_fullscreen),
            "<Control-F>": _wrap(self._solve_fullscreen),
            "<Escape>": _wrap(self.quit),
            "<Control-less>": _wrap(lambda: self._adjust_opacity(-0.04)),
            "<Control-Shift-less>": _wrap(lambda: self._adjust_opacity(-0.04)),
            "<Control-greater>": _wrap(lambda: self._adjust_opacity(+0.04)),
            "<Control-Shift-greater>": _wrap(lambda: self._adjust_opacity(+0.04)),
            "<Control-q>": _wrap(self._toggle_ghost_mode),
            "<Control-Q>": _wrap(self._toggle_ghost_mode),
            "<Control-i>": _wrap(self._toggle_ghost_text_theme),
            "<Control-I>": _wrap(self._toggle_ghost_text_theme),
            "<Control-Left>": _wrap(self._history_prev),
            "<Control-Right>": _wrap(self._history_next),
            "<Control-plus>": _wrap(lambda: self._adjust_font_size(+1)),
            "<Control-equal>": _wrap(lambda: self._adjust_font_size(+1)),
            "<Control-KP_Add>": _wrap(lambda: self._adjust_font_size(+1)),
            "<Control-minus>": _wrap(lambda: self._adjust_font_size(-1)),
            "<Control-underscore>": _wrap(lambda: self._adjust_font_size(-1)),
            "<Control-KP_Subtract>": _wrap(lambda: self._adjust_font_size(-1)),
            "<Control-0>": _wrap(self._reset_font_size),
            "<Control-Key-0>": _wrap(self._reset_font_size),
            "<Control-t>": _wrap(self._toggle_click_through),
            "<Control-T>": _wrap(self._toggle_click_through),
            "<Control-m>": _wrap(self._toggle_math_code_mode),
            "<Control-M>": _wrap(self._toggle_math_code_mode),
            "<Control-Shift-h>": _wrap(self._panic_wipe),
            "<Control-Shift-H>": _wrap(self._panic_wipe),
            "<Pause>": _wrap(self._panic_wipe),
            "<Cancel>": _wrap(self._panic_wipe),
            "<Control-Break>": _wrap(self._panic_wipe),
            "<Control-comma>": _wrap(self._open_settings),
            "<Control-p>": _wrap(self._open_settings),
            "<Control-P>": _wrap(self._open_settings),
        }

        for target in (self.win, self.txt_answer, self.container):
            for seq, handler in shortcuts.items():
                target.bind(seq, handler)

        for w in (self.win, self.container, self.header_frame, self.txt_answer, self.bottom_bar):
            w.bind("<Control-MouseWheel>", self._on_ctrl_wheel)

    def _adjust_opacity(self, delta: float):
        cur = float(self.config.get("opacity", 0.50))
        new_val = max(0.01, min(1.0, round(cur + delta, 2)))
        self.config["opacity"] = new_val
        self._apply_transparency()
        save_config(self.config)
        self._flash_status(f" ✦ {int(round(new_val * 100))}%")

    def _on_ctrl_wheel(self, event):
        delta = 0.04 if event.delta > 0 else -0.04
        self._adjust_opacity(delta)
        return "break"

    def _detect_light_background(self) -> bool | None:
        """Sample screen pixels just outside the HUD bounds using Win32 GetWindowRect + GetPixel."""
        try:
            if os.name == "nt" and self._win_hwnd:
                user32 = ctypes.windll.user32
                gdi32 = ctypes.windll.gdi32
                rect = wintypes.RECT()
                if user32.GetWindowRect(self._win_hwnd, ctypes.byref(rect)):
                    left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
                else:
                    left = self.win.winfo_x()
                    top = self.win.winfo_y()
                    right = left + max(40, self.win.winfo_width())
                    bottom = top + max(40, self.win.winfo_height())

                cx = (left + right) // 2
                cy = (top + bottom) // 2
                sw = user32.GetSystemMetrics(0)
                sh = user32.GetSystemMetrics(1)
                sample_pts = [
                    (cx, max(0, top - 10)),
                    (cx, min(sh - 1, bottom + 10)),
                    (max(0, left - 10), cy),
                    (min(sw - 1, right + 10), cy),
                ]
                dc = user32.GetDC(0)
                if dc:
                    lumas = []
                    try:
                        for px, py in sample_pts:
                            col = gdi32.GetPixel(dc, int(px), int(py))
                            if col != -1 and col != 0xFFFFFFFF:
                                r = col & 0xFF
                                g = (col >> 8) & 0xFF
                                b = (col >> 16) & 0xFF
                                lumas.append(0.299 * r + 0.587 * g + 0.114 * b)
                    finally:
                        user32.ReleaseDC(0, dc)
                    if lumas:
                        lumas.sort()
                        median_luma = lumas[len(lumas) // 2]
                        return median_luma >= 140.0

            # Fallback to capture_region
            x = self.win.winfo_x()
            y = self.win.winfo_y()
            w = max(40, self.win.winfo_width())
            h = max(40, self.win.winfo_height())
            bbox = (max(0, x), max(0, y - 12), max(10, x + w), max(10, y - 2))
            bg_img = capture_region(bbox)
            if bg_img is None:
                return None
            small = bg_img.resize((24, 8), Image.Resampling.BILINEAR).convert("L")
            mean_luma = ImageStat.Stat(small).mean[0]
            return mean_luma >= 140.0
        except Exception:
            return None

    def _sync_ghost_contrast(self):
        """Auto-switch Ghost Mode ink between Light (dark bg) and Dark (light bg)."""
        if not (self.is_ghost_mode and self.is_visible and self.ghost_auto_contrast):
            return
        is_light = self._detect_light_background()
        if is_light is None or is_light == self.is_ghost_dark_text:
            return
        self.is_ghost_dark_text = is_light
        self.config["ghost_dark_text"] = is_light
        self._apply_transparency()
        self._apply_surface_colors()

    def _schedule_ghost_contrast_poll(self):
        """Periodically adapt Ghost Mode ink when moving between dark/light windows."""
        if getattr(self, "_ghost_poll_id", None) is not None:
            try:
                self.root.after_cancel(self._ghost_poll_id)
            except Exception:
                pass
            self._ghost_poll_id = None
        if self.is_ghost_mode and self.ghost_auto_contrast:
            self._sync_ghost_contrast()
            self._ghost_poll_id = self.root.after(1200, self._schedule_ghost_contrast_poll)

    def _toggle_ghost_mode(self):
        self.is_ghost_mode = not self.is_ghost_mode
        self.config["glass_mode"] = self.is_ghost_mode
        if self.is_ghost_mode:
            self.ghost_auto_contrast = True
            self.config["ghost_auto_contrast"] = True
            is_light = self._detect_light_background()
            if is_light is not None:
                self.is_ghost_dark_text = is_light
                self.config["ghost_dark_text"] = is_light
        save_config(self.config)
        self._apply_transparency()
        self._apply_surface_colors()
        self._schedule_ghost_contrast_poll()
        status_txt = "Ghost ON" if self.is_ghost_mode else "Ghost OFF"
        self._flash_status(f" ✦ {status_txt}")

    def _toggle_ghost_text_theme(self):
        """Manually toggle Ghost Mode ink between Light and Dark (locks until Ghost Mode is re-toggled)."""
        self.ghost_auto_contrast = False
        self.config["ghost_auto_contrast"] = False
        self.is_ghost_dark_text = not self.is_ghost_dark_text
        self.config["ghost_dark_text"] = self.is_ghost_dark_text
        save_config(self.config)
        self._apply_transparency()
        self._apply_surface_colors()
        ink_label = "Dark Ink" if self.is_ghost_dark_text else "Light Ink"
        self._flash_status(f" ✦ {ink_label}")

    def _default_status_text(self) -> str:
        if self.is_click_through:
            return " ✦ Pass-Thru"
        return " ✦ Exam Companion"

    def _flash_status(self, text: str, duration_ms: int = 1200):
        self.lbl_status.config(text=text)
        self.root.after(duration_ms, lambda: self.lbl_status.config(text=self._default_status_text()))

    def _adjust_font_size(self, delta: int):
        cur = int(self.config.get("font_size", 8))
        new_size = max(6, min(24, cur + delta))
        if new_size != cur:
            self.config["font_size"] = new_size
            save_config(self.config)
            self._configure_answer_tags()
            self._flash_status(f" ✦ Font {new_size}pt")

    def _reset_font_size(self):
        self.config["font_size"] = 8
        save_config(self.config)
        self._configure_answer_tags()
        self._flash_status(" ✦ Font 8pt")

    def _apply_click_through_style(self, update_status: bool = True):
        apply_click_through_style(self.win, self.is_click_through)
        if update_status:
            self.lbl_status.config(text=self._default_status_text())

    def _toggle_click_through(self):
        self.is_click_through = not self.is_click_through
        self.config["click_through"] = self.is_click_through
        save_config(self.config)
        self._apply_click_through_style(update_status=True)

    def _toggle_math_code_mode(self):
        new_mode = not bool(self.config.get("math_code_mode", False))
        self.config["math_code_mode"] = new_mode
        self.solver.math_code_mode = new_mode
        save_config(self.config)
        self._configure_answer_tags()
        self._flash_status(" ✦ Math/Code ON" if new_mode else " ✦ Math/Code OFF")

    def _panic_wipe(self):
        """Emergency Panic / Boss Key: hide HUD, cancel active requests, clear state & clipboard."""
        self.solve_generation += 1
        self.is_solving = False
        if self.active_cancel_event:
            self.active_cancel_event.set()
            self.active_cancel_event = None
        self.solver.cancel_active_requests()

        if self._active_snipper is not None:
            try:
                if self._active_snipper.root.winfo_exists():
                    self._active_snipper.root.destroy()
            except Exception:
                pass
            self._active_snipper = None

        if self._active_settings is not None:
            try:
                if self._active_settings.win.winfo_exists():
                    self._active_settings.win.destroy()
            except Exception:
                pass
            self._active_settings = None

        try:
            self.win.withdraw()
            self.is_visible = False
        except Exception:
            pass

        self.last_answer = ""
        self.last_copy_text = ""
        self.last_explanation = ""
        self.last_full_text = ""
        self.history.clear()
        self.history_index = -1

        self.lbl_status.config(text=self._default_status_text())
        self._show_ready_state()

        if not clear_windows_clipboard():
            try:
                self.win.clipboard_clear()
                self.win.update()
            except Exception:
                pass

    def _history_prev(self):
        if not self.history:
            self._flash_status(" ✦ No History")
            return
        if self.history_index <= 0:
            self._flash_status(" ✦ Oldest")
            return
        self.history_index -= 1
        self._display_history_entry(self.history[self.history_index])

    def _history_next(self):
        if not self.history:
            self._flash_status(" ✦ No History")
            return
        if self.history_index >= len(self.history) - 1:
            self._flash_status(" ✦ Latest")
            return
        self.history_index += 1
        self._display_history_entry(self.history[self.history_index])

    def _render_result(self, entry: dict, status_label: str):
        correct_ans = entry.get("correct_answer", "").strip()
        copy_txt = entry.get("copy_text", correct_ans)
        explanation = entry.get("explanation", "").strip()

        self.last_answer = correct_ans
        self.last_copy_text = copy_txt
        self.last_explanation = explanation

        plain_parts = [correct_ans]
        if explanation:
            plain_parts.append(f"\n{explanation}")
        self.last_full_text = "\n".join(plain_parts).strip()

        self.txt_answer.delete("1.0", "end")
        self.txt_answer.insert("end", "✓ ", "answer_badge")
        self.txt_answer.insert("end", f"{correct_ans}\n", "answer_text")
        if explanation:
            self.txt_answer.insert("end", f"\n{explanation}", "explanation_text")

        self.lbl_status.config(text=status_label)

        if self.config.get("auto_copy", True):
            self._copy_to_system_clipboard(self.last_full_text)
            self._set_copy_feedback(True)
            self.root.after(1600, lambda: self._set_copy_feedback(False))

    def _display_history_entry(self, entry: dict):
        idx_str = f"[{self.history_index + 1}/{len(self.history)}]"
        self._render_result(entry, status_label=f" ✦ {idx_str}")

    def _show_context_menu(self, event):
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def _start_global_hotkeys(self):
        if not HAS_PYNPUT or pynput_keyboard is None or not self.config.get("global_hotkey_enabled", True):
            return

        try:
            hotkeys = {
                "<ctrl>+<alt>+s": lambda: self.root.after(0, self._start_snip),
                "<ctrl>+<alt>+f": lambda: self.root.after(0, self._solve_fullscreen),
                "<ctrl>+<alt>+c": lambda: self.root.after(0, self._copy_selection_or_full),
                "<ctrl>+<alt>+a": lambda: self.root.after(0, self._copy_entire_output_to_clipboard),
                "<ctrl>+<alt>+e": lambda: self.root.after(0, self._copy_explanation_to_clipboard),
                "<ctrl>+<alt>+v": lambda: self.root.after(0, self._solve_from_clipboard),
                "<ctrl>+<alt>+h": lambda: self.root.after(0, self._toggle_visibility),
                "<ctrl>+<shift>+h": lambda: self.root.after(0, self._panic_wipe),
                "<pause>": lambda: self.root.after(0, self._panic_wipe),
                "<ctrl>+<alt>+<left>": lambda: self.root.after(0, self._history_prev),
                "<ctrl>+<alt>+<right>": lambda: self.root.after(0, self._history_next),
                "<ctrl>+<alt>+t": lambda: self.root.after(0, self._toggle_click_through),
                "<ctrl>+<alt>+m": lambda: self.root.after(0, self._toggle_math_code_mode),
                "<ctrl>+<alt>+q": lambda: self.root.after(0, self._toggle_ghost_mode),
                "<ctrl>+<alt>+i": lambda: self.root.after(0, self._toggle_ghost_text_theme),
                "<ctrl>+<alt>+<shift>+,": lambda: self.root.after(0, lambda: self._adjust_opacity(-0.04)),
                "<ctrl>+<alt>+,": lambda: self.root.after(0, lambda: self._adjust_opacity(-0.04)),
                "<ctrl>+<alt>+<shift>+.": lambda: self.root.after(0, lambda: self._adjust_opacity(+0.04)),
                "<ctrl>+<alt>+.": lambda: self.root.after(0, lambda: self._adjust_opacity(+0.04)),
                "<ctrl>+<alt>+=": lambda: self.root.after(0, lambda: self._adjust_font_size(+1)),
                "<ctrl>+<alt>+-": lambda: self.root.after(0, lambda: self._adjust_font_size(-1)),
                "<ctrl>+<alt>+p": lambda: self.root.after(0, self._open_settings),
            }
            self.hotkey_listener = pynput_keyboard.GlobalHotKeys(hotkeys)
            self.hotkey_listener.daemon = True
            self.hotkey_listener.start()
        except Exception as e:
            print(f"Warning: Global hotkey listener: {e}")

    # --- Drag & Square Resize ---
    def _cancel_timer(self, attr: str):
        timer_id = getattr(self, attr, None)
        if timer_id is not None:
            try:
                self.root.after_cancel(timer_id)
            except Exception:
                pass
            setattr(self, attr, None)

    def _schedule_coalesced(self, timer_attr: str, last_ts_attr: str, interval_ms: int, flush_fn):
        if (time.perf_counter() - getattr(self, last_ts_attr)) >= (interval_ms / 1000.0):
            self._cancel_timer(timer_attr)
            flush_fn()
        elif getattr(self, timer_attr) is None:
            setattr(self, timer_attr, self.root.after(interval_ms, flush_fn))

    def _start_move(self, event):
        self._cancel_timer("_move_timer_id")
        if os.name == "nt":
            try:
                frame_hex = self.win.wm_frame() if hasattr(self.win, "wm_frame") else ""
                if frame_hex:
                    self._win_hwnd = int(frame_hex, 16)
            except Exception:
                pass
        self._drag_start_root_x = event.x_root
        self._drag_start_root_y = event.y_root
        self._drag_win_x = self.win.winfo_x()
        self._drag_win_y = self.win.winfo_y()
        self._pending_move_pos = None
        self._last_move_ts = 0.0

    def _flush_move(self):
        self._move_timer_id = None
        pos = self._pending_move_pos
        if pos is None:
            return
        self._pending_move_pos = None
        x, y = pos
        self._last_move_ts = time.perf_counter()
        move_window_fast(self.win, self._win_hwnd, x, y)
        self.config["window_x"] = x
        self.config["window_y"] = y

    def _on_move(self, event):
        x = self._drag_win_x + (event.x_root - self._drag_start_root_x)
        y = self._drag_win_y + (event.y_root - self._drag_start_root_y)
        self._pending_move_pos = (x, y)
        self._schedule_coalesced("_move_timer_id", "_last_move_ts", 8, self._flush_move)

    def _end_move(self, event=None):
        self._cancel_timer("_move_timer_id")
        if self._pending_move_pos is not None:
            self._flush_move()
        self._sync_ghost_contrast()
        save_config(self.config)

    def _start_resize(self, event):
        self._cancel_timer("_resize_timer_id")
        self._resize_start_x = event.x_root
        self._resize_start_y = event.y_root
        self._resize_start_w = self.win.winfo_width()
        self._resize_start_h = self.win.winfo_height()
        self._pending_resize_size = None
        self._last_resize_ts = 0.0

    def _flush_resize(self):
        self._resize_timer_id = None
        new_size = self._pending_resize_size
        if new_size is None:
            return
        self._pending_resize_size = None
        self._last_resize_ts = time.perf_counter()
        self.win.geometry(f"{new_size}x{new_size}")
        apply_rounded_corners(self.win, radius=CORNER_RADIUS, width=new_size, height=new_size)
        self.config["window_width"] = new_size
        self.config["window_height"] = new_size

    def _on_resize(self, event):
        dx = event.x_root - self._resize_start_x
        dy = event.y_root - self._resize_start_y
        new_size = max(140, max(self._resize_start_w + dx, self._resize_start_h + dy))
        self._pending_resize_size = new_size
        self._schedule_coalesced("_resize_timer_id", "_last_resize_ts", 12, self._flush_resize)

    def _end_resize(self, event=None):
        self._cancel_timer("_resize_timer_id")
        if self._pending_resize_size is not None:
            self._flush_resize()
        save_config(self.config)

    def _restore_overlay(self):
        """Show and raise the overlay while preserving topmost, taskbar, rounded corners, and capture exclusion."""
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", self.config.get("always_on_top", True))
        self._hide_from_windows_taskbar()
        apply_rounded_corners(self.win, radius=CORNER_RADIUS)
        if self.is_click_through:
            self._apply_click_through_style(update_status=False)
        self.is_visible = True

    def _toggle_visibility(self):
        if self.is_visible:
            self.win.withdraw()
            self.is_visible = False
        else:
            self._restore_overlay()

    # --- Screen Capture ---
    def _start_snip(self):
        if self.is_solving:
            self.lbl_status.config(text=" ✦ Busy...")
            self.root.after(800, lambda: self.lbl_status.config(text=" ✦ Thinking..."))
            return
        gen_at_start = self.solve_generation
        self.win.withdraw()

        def _launch_snip():
            if gen_at_start != self.solve_generation:
                return
            self._active_snipper = SnipSelector(self._on_snip_done)

        self.root.after(150, _launch_snip)

    def _on_snip_done(self, pil_image):
        self._active_snipper = None
        self._restore_overlay()

        if pil_image:
            self.lbl_status.config(text=" ✦ Thinking...")
            self._process_image_async(pil_image)
        else:
            self.is_solving = False
            self.lbl_status.config(text=self._default_status_text())

    def _solve_fullscreen(self):
        if self.is_solving:
            self.lbl_status.config(text=" ✦ Busy...")
            self.root.after(800, lambda: self.lbl_status.config(text=" ✦ Thinking..."))
            return
        gen_at_start = self.solve_generation
        self.win.withdraw()
        self.root.after(150, lambda: self._do_fullscreen_capture(gen_at_start))

    def _do_fullscreen_capture(self, gen_at_start=None):
        if gen_at_start is not None and gen_at_start != self.solve_generation:
            return
        img = capture_fullscreen()
        self._restore_overlay()
        if img:
            self.lbl_status.config(text=" ✦ Thinking...")
            self._process_image_async(img)
        else:
            self.is_solving = False
            self.lbl_status.config(text=" ✦ Failed")

    def _solve_from_clipboard(self):
        if self.is_solving:
            self.lbl_status.config(text=" ✦ Busy...")
            self.root.after(800, lambda: self.lbl_status.config(text=" ✦ Thinking..."))
            return
        img = capture_from_clipboard()
        if img:
            self.lbl_status.config(text=" ✦ Thinking...")
            self._process_image_async(img)
        else:
            self.is_solving = False
            self._show_error("No image in clipboard.\nPress Win+Shift+S first.")

    # --- Async Solver Execution ---
    def _process_image_async(self, pil_image: Image.Image):
        self.is_solving = True
        self.solve_generation += 1
        gen_id = self.solve_generation
        cancel_event = threading.Event()
        self.active_cancel_event = cancel_event

        def worker():
            try:
                result = self.solver.solve_question(pil_image, cancel_event=cancel_event)
            except Exception as e:
                result = {"success": False, "error": str(e)}
            self.root.after(0, lambda: self._on_solve_complete(result, gen_id))

        threading.Thread(target=worker, daemon=True).start()

    def _on_solve_complete(self, result: dict, gen_id: int | None = None):
        if gen_id is not None and gen_id != self.solve_generation:
            return
        if result.get("cancelled"):
            self.is_solving = False
            return

        self.is_solving = False
        self.active_cancel_event = None
        if not result.get("success", False):
            self._show_error(result.get("error", "Error"))
            return

        q_type = result.get("type", "MCQ")
        history_entry = {
            "type": q_type,
            "correct_answer": result.get("correct_answer", ""),
            "copy_text": result.get("copy_text", result.get("correct_answer", "")),
            "explanation": result.get("explanation", ""),
        }
        self.history.append(history_entry)
        if len(self.history) > 20:
            self.history.pop(0)
        self.history_index = len(self.history) - 1

        if len(self.history) > 1:
            status_label = f" ✦ Exam Companion [{self.history_index + 1}/{len(self.history)}]"
        else:
            status_label = " ✦ Exam Companion"

        self._render_result(history_entry, status_label=status_label)

    # --- Clipboard Operations ---
    def _get_selected_text(self) -> str:
        try:
            if self.txt_answer.tag_ranges("sel"):
                return self.txt_answer.get("sel.first", "sel.last").strip()
        except Exception:
            pass
        return ""

    def _copy_selection_or_full(self):
        sel = self._get_selected_text()
        if sel:
            self._copy_to_system_clipboard(sel)
            self._set_copy_feedback(True)
            self._flash_status(" ✦ Copied Sel!")
            self.root.after(1600, lambda: self._set_copy_feedback(False))
        else:
            self._copy_entire_output_to_clipboard()

    def _copy_answer_to_clipboard(self):
        text_to_copy = self.last_copy_text or self.last_answer
        if not text_to_copy:
            full = self.txt_answer.get("1.0", "end-1c").strip()
            parts = full.split("\n\n", 1)
            text_to_copy = parts[0].strip() if parts else full

        if text_to_copy:
            self._copy_to_system_clipboard(text_to_copy)
            self._set_copy_feedback(True)
            self._flash_status(" ✦ Copied Ans!")
            self.root.after(1600, lambda: self._set_copy_feedback(False))
        else:
            self._flash_status(" ✦ Empty")

    def _copy_explanation_to_clipboard(self):
        expl = getattr(self, "last_explanation", "")
        if not expl:
            full = self.txt_answer.get("1.0", "end-1c").strip()
            parts = full.split("\n\n", 1)
            if len(parts) > 1:
                expl = parts[1].strip()

        if expl:
            self._copy_to_system_clipboard(expl)
            self._set_copy_feedback(True)
            self._flash_status(" ✦ Copied Expl!")
            self.root.after(1600, lambda: self._set_copy_feedback(False))
        else:
            self._flash_status(" ✦ No Expl")

    def _copy_entire_output_to_clipboard(self):
        full_text = getattr(self, "last_full_text", "").strip()
        if not full_text:
            full_text = self.txt_answer.get("1.0", "end-1c").strip()
        if full_text:
            self._copy_to_system_clipboard(full_text)
            self._set_copy_feedback(True)
            self._flash_status(" ✦ Copied All!")
            self.root.after(1600, lambda: self._set_copy_feedback(False))
        else:
            self._flash_status(" ✦ Empty")

    def _copy_to_system_clipboard(self, text: str):
        if set_windows_clipboard(text):
            return
        try:
            self.win.clipboard_clear()
            self.win.clipboard_append(text)
            self.win.update_idletasks()
        except Exception:
            pass

    def _show_error(self, message: str):
        self.is_solving = False
        self.last_full_text = message
        self.lbl_status.config(text=" ✦ Error")
        self.txt_answer.delete("1.0", "end")
        self.txt_answer.insert("1.0", message, "error_text")

    def _show_first_run_hint(self):
        res = messagebox.askyesno(
            "Gemini Configuration",
            "Welcome to Exam Companion!\n\n"
            "Would you like to enter your Gemini API key now?",
        )
        if res:
            self._open_settings()

    def _open_settings(self):
        if self._active_settings is not None:
            try:
                if self._active_settings.win.winfo_exists():
                    self._active_settings.win.lift()
                    return
            except Exception:
                pass
        self._active_settings = SettingsDialog(self.win, self.config, self._on_settings_saved)

    def _on_settings_saved(self, new_config: dict):
        self._active_settings = None
        self.config = new_config
        save_config(self.config)
        self.is_ghost_mode = self.config.get("glass_mode", False)

        self.solver.update_credentials(
            api_key=self.config.get("gemini_api_key", ""),
            model=self.config.get("gemini_model", DEFAULT_GEMINI_MODEL),
            math_code_mode=self.config.get("math_code_mode", False),
        )
        self.win.attributes("-topmost", self.config.get("always_on_top", True))
        self._apply_transparency()

        self._configure_answer_tags()
        self.lbl_status.config(text=self._default_status_text())
        self._apply_surface_colors()

    def quit(self):
        try:
            if hasattr(self, "hotkey_listener") and self.hotkey_listener:
                self.hotkey_listener.stop()
        except Exception:
            pass
        cur_x = self.win.winfo_x()
        cur_y = self.win.winfo_y()
        if cur_x > -1000 and cur_y > -1000:
            self.config["window_x"] = cur_x
            self.config["window_y"] = cur_y
            save_config(self.config)
        try:
            self.win.destroy()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def run(self):
        self.root.mainloop()
