from __future__ import annotations

import ctypes
import io
import math
import re
import sys
import time
import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk
from PIL import Image, ImageOps

BG = "#313131"
PANEL = "#1d1c1c"
PANEL_DARK = "#1a1a1a"
PANEL_DEEP = "#121212"
BUTTON = "#333333"
BUTTON_LIGHT = "#4b4b4b"
FIELD = "#f1f1f1"
FIELD_TEXT = "#2b2b2b"
FIELD_HINT = "#8f8f8f"
STROKE = "#000000"
TEXT = "#ffffff"
TEXT_DIM = "#9a9a9a"
TEXT_FAINT = "#6b6b6b"
ACCENT = "#b85c5c"
ACCENT_DARK = "#6e2b2b"
OK = "#6fcf8f"
WARN = "#e6b84f"
ERR = "#ef7b7b"
INFO = "#8fa3b8"
DRY = "#b194e0"
UPDATE = "#2e7d32"
DANGER = "#c62828"

FONT_FAMILY = "Segoe UI"
DISPLAY_FAMILY = "Schueler SuperHyperXP Plus"
_display_ready = False


def load_display_font(path) -> bool:
    global _display_ready
    if not path or sys.platform != "win32":
        return False
    try:
        _display_ready = ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0) > 0
    except Exception:
        _display_ready = False
    return _display_ready


def font(size: int, bold: bool = False, display: bool = False) -> ctk.CTkFont:
    if display and _display_ready:
        return ctk.CTkFont(family=DISPLAY_FAMILY, size=size, weight="normal")
    return ctk.CTkFont(family=FONT_FAMILY, size=size, weight="bold" if bold else "normal")


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def blend(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


def format_seconds(value: float) -> str:
    value = max(0, int(round(value)))
    hours, rest = divmod(value, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def format_eta(value: float) -> str:
    value = max(0, int(round(value)))
    if value < 60:
        return f"{value} с"
    minutes, seconds = divmod(value, 60)
    if minutes < 60:
        return f"{minutes} мин {seconds:02d} с"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} ч {minutes:02d} мин"


class HoverButton(ctk.CTkButton):
    def __init__(self, master, fg_color: str = BUTTON, radius: int = 16, hover_amount: float = 0.14, **kwargs):
        kwargs.setdefault("corner_radius", radius)
        kwargs.setdefault("border_width", 2)
        kwargs.setdefault("border_color", STROKE)
        kwargs.setdefault("text_color", TEXT)
        kwargs.setdefault("text_color_disabled", TEXT_FAINT)
        kwargs.setdefault("font", font(15))
        super().__init__(master, fg_color=fg_color, hover=False, **kwargs)
        self._hv_base = fg_color
        self._hv_shown = fg_color
        self._hv_amount = hover_amount
        self._hv_inside = False
        self._hv_job: Optional[str] = None
        self._hv_leave_job: Optional[str] = None
        self.bind("<Enter>", self._hv_enter, add="+")
        self.bind("<Leave>", self._hv_leave, add="+")
        self.bind("<ButtonPress-1>", self._hv_press, add="+")
        self.bind("<ButtonRelease-1>", self._hv_release, add="+")

    def set_base(self, color: str) -> None:
        self._hv_base = color
        self._hv_tween(self._hv_hover_color() if self._hv_inside else color)

    def _hv_hover_color(self) -> str:
        return blend(self._hv_base, "#ffffff", self._hv_amount)

    def _hv_enabled(self) -> bool:
        return str(self.cget("state")) != "disabled"

    def _hv_enter(self, _event=None) -> None:
        if self._hv_leave_job is not None:
            self.after_cancel(self._hv_leave_job)
            self._hv_leave_job = None
        self._hv_inside = True
        if self._hv_enabled():
            self._hv_tween(self._hv_hover_color())

    def _hv_leave(self, _event=None) -> None:
        if self._hv_leave_job is not None:
            self.after_cancel(self._hv_leave_job)
        self._hv_leave_job = self.after(30, self._hv_leave_now)

    def _hv_leave_now(self) -> None:
        self._hv_leave_job = None
        self._hv_inside = False
        self._hv_tween(self._hv_base)

    def _hv_press(self, _event=None) -> None:
        if self._hv_enabled():
            self._hv_tween(blend(self._hv_base, "#000000", 0.18), steps=2)

    def _hv_release(self, _event=None) -> None:
        if self._hv_inside and self._hv_enabled():
            self._hv_tween(self._hv_hover_color(), steps=3)

    def _hv_tween(self, color: str, steps: int = 6) -> None:
        if self._hv_job is not None:
            try:
                self.after_cancel(self._hv_job)
            except Exception:
                pass
            self._hv_job = None
        start = self._hv_shown
        if start == color:
            return

        def step(i: int) -> None:
            value = blend(start, color, i / steps)
            self._hv_shown = value
            try:
                self.configure(fg_color=value)
            except Exception:
                return
            if i < steps:
                self._hv_job = self.after(16, step, i + 1)
            else:
                self._hv_job = None

        step(1)


class Chip(ctk.CTkLabel):
    def __init__(self, master, text: str, fg_color: str = PANEL_DARK, size: int = 15, bold: bool = False,
                 display: bool = False, **kwargs):
        kwargs.setdefault("corner_radius", 14)
        kwargs.setdefault("text_color", TEXT)
        super().__init__(master, text=text, fg_color=fg_color, font=font(size, bold, display), **kwargs)


class FormatToggle(ctk.CTkFrame):
    def __init__(self, master, values: list[str], value: str, on_change: Optional[Callable[[str], None]] = None,
                 seg_width: int = 84, height: int = 48):
        count = len(values)
        super().__init__(master, width=seg_width * count + 10, height=height, fg_color=BG, corner_radius=16,
                         border_width=2, border_color=STROKE)
        self.grid_propagate(False)
        self.pack_propagate(False)
        self._values = list(values)
        self._value = value if value in values else values[0]
        self._on_change = on_change
        self._levels = [1.0 if name == self._value else 0.0 for name in self._values]
        self._job: Optional[str] = None
        self._buttons: list[ctk.CTkButton] = []
        for index, name in enumerate(self._values):
            button = ctk.CTkButton(
                self, text=name, width=seg_width, height=height - 12, corner_radius=12, border_width=0, hover=False,
                font=font(20, display=True), fg_color=BG, text_color=TEXT_FAINT, command=lambda n=name: self.set(n, notify=True),
            )
            button.place(x=5 + index * seg_width, y=6)
            self._buttons.append(button)
        self._paint()

    def _paint(self) -> None:
        for level, button in zip(self._levels, self._buttons):
            button.configure(fg_color=blend(BG, PANEL, level), text_color=blend(TEXT_FAINT, TEXT, level))

    def _animate(self) -> None:
        self._job = None
        settled = True
        for index, name in enumerate(self._values):
            target = 1.0 if name == self._value else 0.0
            level = self._levels[index]
            if abs(target - level) > 0.02:
                level += (target - level) * 0.34
                settled = False
            else:
                level = target
            self._levels[index] = level
        self._paint()
        if not settled:
            self._job = self.after(16, self._animate)

    def get(self) -> str:
        return self._value

    def set(self, value: str, notify: bool = False) -> None:
        if value not in self._values or value == self._value:
            return
        self._value = value
        if self._job is None:
            self._job = self.after(0, self._animate)
        if notify and self._on_change:
            self._on_change(value)


class Equalizer(tk.Canvas):
    def __init__(self, master, width: int = 120, height: int = 80, bars: int = 5, color: str = ACCENT, bg: str = PANEL_DEEP):
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self._cw = width
        self._ch = height
        self._bars = bars
        self._color = color
        self._running = False
        self._job: Optional[str] = None
        self._t0 = time.time()
        self._draw(0.0, idle=True)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._tick()

    def stop(self) -> None:
        self._running = False
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._draw(0.0, idle=True)

    def _tick(self) -> None:
        if not self._running:
            return
        self._draw(time.time() - self._t0)
        self._job = self.after(60, self._tick)

    def _draw(self, t: float, idle: bool = False) -> None:
        self.delete("all")
        gap = 8
        bar_w = (self._cw - gap * (self._bars - 1)) / self._bars
        for i in range(self._bars):
            if idle:
                level = 0.18 + 0.05 * i % 3
            else:
                level = 0.5 + 0.45 * math.sin(t * (3.2 + i * 0.7) + i * 1.3)
                level = max(0.12, min(1.0, level))
            bar_h = max(6, level * (self._ch - 6))
            x0 = i * (bar_w + gap)
            tone = blend(ACCENT_DARK, self._color, 0.35 + 0.65 * level)
            self.create_rectangle(x0, self._ch - bar_h, x0 + bar_w, self._ch, fill=tone, outline="")


class CoverView(ctk.CTkFrame):
    def __init__(self, master, size: int = 140):
        super().__init__(master, width=size, height=size, fg_color=PANEL_DEEP, corner_radius=12,
                         border_width=2, border_color=STROKE)
        self.grid_propagate(False)
        self._size = size
        self._image: Optional[ctk.CTkImage] = None
        self._label = ctk.CTkLabel(self, text="", fg_color="transparent", corner_radius=10)
        self._label.place(relx=0.5, rely=0.5, anchor="center")
        self._eq = Equalizer(self, width=size - 44, height=size - 60)
        self._eq.place(relx=0.5, rely=0.5, anchor="center")

    def show_placeholder(self, animate: bool = False) -> None:
        self._label.configure(image=None)
        self._image = None
        self._label.place_forget()
        self._eq.place(relx=0.5, rely=0.5, anchor="center")
        if animate:
            self._eq.start()
        else:
            self._eq.stop()

    def show_bytes(self, data: Optional[bytes]) -> None:
        if not data:
            self.show_placeholder(animate=False)
            return
        try:
            pil = Image.open(io.BytesIO(data)).convert("RGB")
            inner = self._size - 8
            pil = ImageOps.fit(pil, (inner, inner), Image.LANCZOS)
            self._image = ctk.CTkImage(light_image=pil, dark_image=pil, size=(inner, inner))
        except Exception:
            self.show_placeholder(animate=False)
            return
        self._eq.stop()
        self._eq.place_forget()
        self._label.configure(image=self._image)
        self._label.place(relx=0.5, rely=0.5, anchor="center")

    def stop_animation(self) -> None:
        self._eq.stop()


class SmoothBar(ctk.CTkProgressBar):
    def __init__(self, master, **kwargs):
        kwargs.setdefault("corner_radius", 8)
        kwargs.setdefault("fg_color", PANEL)
        kwargs.setdefault("progress_color", ACCENT)
        kwargs.setdefault("border_width", 0)
        super().__init__(master, **kwargs)
        self._value = 0.0
        self._target = 0.0
        super().set(0.0)

    def set_target(self, value: float, instant: bool = False) -> None:
        self._target = max(0.0, min(1.0, value))
        if instant:
            self._value = self._target
            super().set(self._value)

    def step(self) -> None:
        diff = self._target - self._value
        if abs(diff) < 0.0015:
            if self._value != self._target:
                self._value = self._target
                super().set(self._value)
            return
        self._value += diff * 0.22
        super().set(self._value)


_LOG_RE = re.compile(r"^\[(?P<stamp>[^\]]+)\]\s+\[(?P<level>[^\]]+)\]\s?(?P<msg>.*)$", re.S)

_LEVEL_STYLE = {
    "INFO": ("•", INFO),
    "OK": ("✓", OK),
    "WARN": ("⚠", WARN),
    "ERROR": ("✕", ERR),
    "DRY": ("◌", DRY),
}


class LogView(ctk.CTkTextbox):
    MAX_LINES = 3000

    def __init__(self, master, **kwargs):
        kwargs.setdefault("fg_color", PANEL)
        kwargs.setdefault("text_color", "#d8d8d8")
        kwargs.setdefault("corner_radius", 16)
        kwargs.setdefault("border_width", 2)
        kwargs.setdefault("border_color", STROKE)
        kwargs.setdefault("font", font(13))
        kwargs.setdefault("wrap", "word")
        super().__init__(master, **kwargs)
        text = self._textbox
        text.configure(spacing1=3, spacing3=3, padx=12, pady=10, cursor="arrow")
        text.tag_config("time", foreground=TEXT_FAINT)
        text.tag_config("msg", foreground="#d8d8d8")
        text.tag_config("sub", foreground=TEXT_DIM)
        text.tag_config("err_msg", foreground="#f3b3b3")
        for level, (_, color) in _LEVEL_STYLE.items():
            text.tag_config(f"badge_{level}", foreground=color)
        self.configure(state="disabled")

    def add_line(self, raw: str, level: str = "INFO") -> None:
        stamp = time.strftime("%H:%M:%S")
        message = raw
        match = _LOG_RE.match(raw.strip("\n"))
        if match:
            level = match.group("level").strip().upper()
            message = match.group("msg")
            full = match.group("stamp").strip()
            stamp = full.split(" ")[-1] if " " in full else full
        level = level if level in _LEVEL_STYLE else "INFO"
        icon, _ = _LEVEL_STYLE[level]
        sub = message.startswith("  ")
        message = message.strip() if sub else message
        body_tag = "err_msg" if level == "ERROR" else ("sub" if sub else "msg")
        text = self._textbox
        self.configure(state="normal")
        text.insert("end", f"{stamp}  ", "time")
        text.insert("end", f"{icon}  ", f"badge_{level}")
        if sub:
            text.insert("end", "   ", "sub")
        text.insert("end", message + "\n", body_tag)
        lines = int(text.index("end-1c").split(".")[0])
        if lines > self.MAX_LINES:
            text.delete("1.0", f"{lines - self.MAX_LINES + 1}.0")
        text.see("end")
        self.configure(state="disabled")

    def clear(self) -> None:
        self.configure(state="normal")
        self._textbox.delete("1.0", "end")
        self.configure(state="disabled")
