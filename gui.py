from __future__ import annotations

import math
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import requests

import sync_music as core
import ui_widgets as ui

APP_VERSION = "1.0.4"
GITHUB_REPO = "raku6ka/Ymusic-playlists-downloader"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def resource_path(name: str) -> Path | None:
    bases = [Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)), Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        bases.append(Path(sys.executable).resolve().parent)
    for base in bases:
        candidate = base / name
        if candidate.exists():
            return candidate
    return None


ui.load_display_font(resource_path("fonts/SchuelerSuperHyperXPPlus-Regular.ttf"))


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, app: "YTMusicSyncApp"):
        super().__init__(app)
        self.title("Настройки")
        self.configure(fg_color=ui.BG)
        self.geometry("520x740")
        self.resizable(False, False)
        self.transient(app)
        icon = resource_path("icon.ico")
        if icon:
            self.after(250, lambda: self._set_icon(icon))
        self.grid_columnconfigure(0, weight=1)

        def section(row: int, title: str) -> ctk.CTkFrame:
            frame = ctk.CTkFrame(self, fg_color=ui.PANEL, corner_radius=16, border_width=2, border_color=ui.STROKE)
            frame.grid(row=row, column=0, padx=18, pady=(14 if row == 0 else 6, 6), sticky="ew")
            frame.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(frame, text=title, font=ui.font(18, display=True), text_color=ui.TEXT).grid(
                row=0, column=0, columnspan=2, padx=16, pady=(12, 6), sticky="w")
            frame.grid_rowconfigure(9, minsize=8)
            return frame

        def entry(parent: ctk.CTkFrame, row: int, label: str, var, hint: str) -> None:
            ctk.CTkLabel(parent, text=label, font=ui.font(13), text_color=ui.TEXT_DIM, justify="left").grid(
                row=row, column=0, padx=(16, 8), pady=6, sticky="w")
            ctk.CTkEntry(
                parent, textvariable=var, placeholder_text=hint, fg_color=ui.FIELD, text_color=ui.FIELD_TEXT,
                placeholder_text_color=ui.FIELD_HINT, border_width=0, corner_radius=12, height=32, font=ui.font(13),
            ).grid(row=row, column=1, padx=(0, 16), pady=6, sticky="ew")

        def check(parent: ctk.CTkFrame, row: int, text: str, var, color: str = ui.TEXT) -> None:
            ctk.CTkCheckBox(
                parent, text=text, variable=var, font=ui.font(13), text_color=color, fg_color=ui.ACCENT,
                hover_color=ui.ACCENT_DARK, border_color=ui.TEXT_FAINT, checkmark_color=ui.TEXT,
            ).grid(row=row, column=0, columnspan=2, padx=16, pady=5, sticky="w")

        sources = section(0, "Источники и сеть")
        entry(sources, 1, "AcoustID API Key\n(необязательно)", app.var_acoustid, "")
        entry(sources, 2, "Proxy URL\n(необязательно)", app.var_proxy, "")

        auto = section(1, "Автоматизация")
        check(auto, 1, "Проверять новинки при запуске", app.var_auto_check)
        check(auto, 2, "Автоматически докачивать новинки", app.var_auto_dl)

        modes = section(2, "Режимы")
        check(modes, 1, "Пробный режим (Dry Run): ничего не изменять", app.var_dry)
        check(modes, 2, "Исправление: перезаписывать альбом и обложку", app.var_overwrite, ui.WARN)
        ctk.CTkLabel(
            modes, text="Действует для кнопки «Дополнить теги». Название и исполнитель\nне меняются, прежние значения остальных полей будут потеряны.",
            font=ui.font(12), text_color=ui.TEXT_FAINT, justify="left",
        ).grid(row=3, column=0, columnspan=2, padx=16, pady=(0, 12), sticky="w")

        parts = section(3, "Компоненты")
        check(parts, 1, "Проверять обновления yt-dlp при запуске", app.var_auto_update)
        buttons = ctk.CTkFrame(parts, fg_color="transparent")
        buttons.grid(row=2, column=0, columnspan=2, padx=16, pady=(4, 12), sticky="ew")
        buttons.grid_columnconfigure((0, 1), weight=1, uniform="parts")
        ui.HoverButton(buttons, text="Проверить компоненты", fg_color=ui.BUTTON_LIGHT, height=36, radius=14,
                       font=ui.font(15, display=True), command=app._check_components).grid(
            row=0, column=0, padx=(0, 4), sticky="ew")
        ui.HoverButton(buttons, text="Обновить yt-dlp", fg_color=ui.BUTTON_LIGHT, height=36, radius=14,
                       font=ui.font(15, display=True), command=app._update_ytdlp).grid(
            row=0, column=1, padx=(4, 0), sticky="ew")
        ui.HoverButton(buttons, text="Установить deno", fg_color=ui.BUTTON_LIGHT, height=36, radius=14,
                       font=ui.font(15, display=True), command=app._install_deno).grid(
            row=1, column=0, columnspan=2, pady=(8, 0), sticky="ew")

        ui.HoverButton(self, text="Готово", fg_color=ui.BUTTON_LIGHT, height=40, font=ui.font(18, display=True),
                       command=self.destroy).grid(row=4, column=0, padx=18, pady=(10, 16), sticky="ew")
        self.after(120, self._take_focus)

    def _set_icon(self, icon: Path) -> None:
        try:
            self.iconbitmap(str(icon))
        except Exception:
            pass

    def _take_focus(self) -> None:
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass


class YTMusicSyncApp(ctk.CTk):
    STAGES = [("download", "Скачивание"), ("tags", "Теги"), ("cover", "Обложка"), ("done", "Готово")]

    def __init__(self) -> None:
        super().__init__()
        try:
            self.attributes("-alpha", 0.0)
        except Exception:
            pass
        self.title(f"YTMusicSync v{APP_VERSION}")
        self.configure(fg_color=ui.BG)
        self.geometry("1180x730")
        self.minsize(1040, 690)
        icon = resource_path("icon.ico")
        if icon:
            try:
                self.iconbitmap(str(icon))
            except Exception:
                pass

        self.cfg = core.load_config(create_if_missing=True)
        self.stop_event = threading.Event()
        self.worker_thread: threading.Thread | None = None
        self.latest_release_url: str | None = None

        self.var_acoustid = ctk.StringVar(value=self.cfg.get("ACOUSTID_API_KEY", ""))
        self.var_proxy = ctk.StringVar(value=self.cfg.get("PROXY_URL", ""))
        self.var_auto_check = ctk.BooleanVar(value=bool(self.cfg.get("AUTO_CHECK_ON_START", True)))
        self.var_auto_dl = ctk.BooleanVar(value=bool(self.cfg.get("AUTO_DOWNLOAD_ON_START", False)))
        self.var_auto_update = ctk.BooleanVar(value=bool(self.cfg.get("AUTO_UPDATE_YTDLP", False)))
        self.var_dry = ctk.BooleanVar(value=False)
        self.var_overwrite = ctk.BooleanVar(value=False)

        self._running = False
        self._job_mode = "sync"
        self._started_at = 0.0
        self._done = 0
        self._total = 0
        self._status_base = "Готов к работе"
        self._status_dots = False
        self._dots_phase = 0
        self._last_dots = 0.0
        self._last_timing = 0.0
        self._stage_index = -1
        self._settings_window: SettingsDialog | None = None
        self._side_task = False

        self._build_ui()
        core.set_gui_logger(self._on_log_message)
        core.set_event_callback(self._on_core_event)
        self.log_view.add_line("Готов к работе. Укажите плейлист и папку, затем нажмите «Синхронизировать плейлист».", "INFO")

        self.after(30, self._center)
        self.after(60, self._fade_in)
        self.after(40, self._tick)
        self.after(2000, self._start_background_checks)

    def _center(self) -> None:
        self.update_idletasks()
        width, height = self.winfo_width(), self.winfo_height()
        x = max(0, (self.winfo_screenwidth() - width) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 2 - 20)
        self.geometry(f"+{x}+{y}")

    def _fade_in(self, alpha: float = 0.0) -> None:
        alpha = min(1.0, alpha + 0.14)
        try:
            self.attributes("-alpha", alpha)
        except Exception:
            return
        if alpha < 1.0:
            self.after(16, self._fade_in, alpha)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=5, minsize=580)
        self.grid_columnconfigure(1, weight=3, minsize=380)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, padx=(16, 8), pady=14, sticky="nsew")
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(5, weight=1)

        card = ctk.CTkFrame(left, fg_color=ui.PANEL, corner_radius=18, border_width=2, border_color=ui.STROKE)
        card.grid(row=0, column=0, sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text="Плейлист на YouTube:", font=ui.font(16, display=True), text_color=ui.TEXT).grid(
            row=0, column=0, padx=(16, 10), pady=(14, 7), sticky="w")
        self.url_entry = ctk.CTkEntry(
            card, placeholder_text="Вставьте ссылку сюда", fg_color=ui.FIELD, text_color=ui.FIELD_TEXT,
            placeholder_text_color=ui.FIELD_HINT, border_width=0, corner_radius=14, height=36, font=ui.font(14))
        self.url_entry.grid(row=0, column=1, padx=(0, 8), pady=(14, 7), sticky="ew")
        self.url_entry.insert(0, self.cfg.get("YOUTUBE_PLAYLIST_URL", ""))
        ui.HoverButton(card, text="Вставить", width=92, height=36, fg_color=ui.PANEL_DARK, radius=14,
                       font=ui.font(15, display=True), command=self._paste_url).grid(row=0, column=2, padx=(0, 14), pady=(14, 7))

        ctk.CTkLabel(card, text="Папка для музыки:", font=ui.font(16, display=True), text_color=ui.TEXT).grid(
            row=1, column=0, padx=(16, 10), pady=(7, 14), sticky="w")
        self.dir_entry = ctk.CTkEntry(
            card, placeholder_text="Путь до папки", fg_color=ui.FIELD, text_color=ui.FIELD_TEXT,
            placeholder_text_color=ui.FIELD_HINT, border_width=0, corner_radius=14, height=36, font=ui.font(14))
        self.dir_entry.grid(row=1, column=1, padx=(0, 8), pady=(7, 14), sticky="ew")
        self.dir_entry.insert(0, self.cfg.get("MUSIC_DIR", ""))
        ui.HoverButton(card, text="Обзор...", width=92, height=36, fg_color=ui.PANEL_DARK, radius=14,
                       font=ui.font(15, display=True), command=self._browse_dir).grid(row=1, column=2, padx=(0, 14), pady=(7, 14))

        row1 = ctk.CTkFrame(left, fg_color="transparent")
        row1.grid(row=1, column=0, pady=(10, 0), sticky="ew")
        row1.grid_columnconfigure(1, weight=1)
        self.format_toggle = ui.FormatToggle(row1, ["MP3", "FLAC"], str(self.cfg.get("OUTPUT_FORMAT", "mp3")).upper())
        self.format_toggle.grid(row=0, column=0, padx=(0, 10))
        self.main_btn = ui.HoverButton(row1, text="Синхронизировать плейлист", fg_color=ui.PANEL, height=48,
                                       font=ui.font(23, display=True), command=self._on_main_button)
        self.main_btn.grid(row=0, column=1, sticky="ew")

        row2 = ctk.CTkFrame(left, fg_color="transparent")
        row2.grid(row=2, column=0, pady=(10, 0), sticky="ew")
        row2.grid_columnconfigure(3, weight=1)
        ui.HoverButton(row2, text="Сохранить настройки", fg_color=ui.BUTTON_LIGHT, height=40, width=190,
                       font=ui.font(16, display=True), command=self._save_settings).grid(row=0, column=0, padx=(0, 8))
        ui.HoverButton(row2, text="Загрузить Cookies", fg_color=ui.BUTTON_LIGHT, height=40, width=170,
                       font=ui.font(16, display=True), command=self._import_cookies).grid(row=0, column=1, padx=(0, 8))
        self.cookies_chip = ui.Chip(row2, text="", height=40, width=130, size=15, display=True)
        self.cookies_chip.grid(row=0, column=2, padx=(0, 8))
        self._refresh_cookies_chip()
        ui.HoverButton(row2, text="⚙", fg_color=ui.PANEL_DARK, height=40, width=44, font=ui.font(18),
                       command=self._open_settings).grid(row=0, column=4, sticky="e")

        row3 = ctk.CTkFrame(left, fg_color="transparent")
        row3.grid(row=3, column=0, pady=(10, 0), sticky="ew")
        row3.grid_columnconfigure((0, 1), weight=1, uniform="big")
        self.meta_btn = ui.HoverButton(row3, text="Дополнить теги", fg_color=ui.BUTTON, height=62, radius=20,
                                       font=ui.font(24, display=True), command=self._start_meta_enrich)
        self.meta_btn.grid(row=0, column=0, padx=(0, 6), sticky="ew")
        self.cover_btn = ui.HoverButton(row3, text="Проверить обложки", fg_color=ui.BUTTON, height=62, radius=20,
                                        font=ui.font(24, display=True), command=self._start_cover_check)
        self.cover_btn.grid(row=0, column=1, padx=(6, 0), sticky="ew")

        row4 = ctk.CTkFrame(left, fg_color="transparent")
        row4.grid(row=4, column=0, pady=(12, 8), sticky="ew")
        row4.grid_columnconfigure((0, 2), weight=1, uniform="side")
        self.now_chip = ui.Chip(row4, text="Что скачивается", size=21, width=240, height=38, display=True)
        self.now_chip.grid(row=0, column=1)
        self.update_btn = ui.HoverButton(row4, text="Доступна новая версия! Скачать", fg_color=ui.UPDATE, height=34,
                                         font=ui.font(13, True), command=self._open_release_page)
        self.alert_btn = ui.HoverButton(row4, text="⚠ Обновить yt-dlp", fg_color="#7a5a1a", height=34,
                                        font=ui.font(13, True), command=self._update_ytdlp)

        bottom = ctk.CTkFrame(left, fg_color="transparent")
        bottom.grid(row=5, column=0, sticky="nsew")
        bottom.grid_columnconfigure(1, weight=1)
        bottom.grid_rowconfigure(0, weight=1)

        info = ctk.CTkFrame(bottom, fg_color=ui.PANEL_DARK, corner_radius=18, border_width=2, border_color=ui.STROKE,
                            width=230)
        info.grid(row=0, column=0, padx=(0, 8), sticky="ns")
        info.grid_propagate(False)
        info.grid_columnconfigure(0, weight=1)
        self.cover = ui.CoverView(info, size=128)
        self.cover.grid(row=0, column=0, padx=18, pady=(18, 10))
        self.track_title = ctk.CTkLabel(info, text="Название трека", font=ui.font(16, display=True), text_color=ui.TEXT,
                                        wraplength=200, justify="center")
        self.track_title.grid(row=1, column=0, padx=10, pady=(2, 0))
        self.track_artist = ctk.CTkLabel(info, text="Исполнитель", font=ui.font(13), text_color=ui.TEXT_DIM,
                                         wraplength=200, justify="center")
        self.track_artist.grid(row=2, column=0, padx=10, pady=(0, 6))
        self.track_duration = ctk.CTkLabel(info, text="--:--", font=ui.font(26, display=True), text_color=ui.TEXT)
        self.track_duration.grid(row=3, column=0, padx=10, pady=(2, 2))
        self.track_info = ctk.CTkLabel(info, text="Формат, герц, kbps", font=ui.font(11), text_color=ui.TEXT_FAINT)
        self.track_info.grid(row=4, column=0, padx=10, pady=(0, 10))

        prog = ctk.CTkFrame(bottom, fg_color=ui.PANEL_DEEP, corner_radius=18, border_width=2, border_color=ui.STROKE)
        prog.grid(row=0, column=1, sticky="nsew")
        prog.grid_columnconfigure(0, weight=1)
        self.progress_title = ctk.CTkLabel(prog, text="Прогресс скачивания", font=ui.font(24, display=True),
                                           text_color=ui.TEXT, anchor="w")
        self.progress_title.grid(row=0, column=0, padx=20, pady=(16, 2), sticky="w")

        status_row = ctk.CTkFrame(prog, fg_color="transparent")
        status_row.grid(row=1, column=0, padx=20, pady=(2, 10), sticky="ew")
        self.status_dot = ctk.CTkLabel(status_row, text="●", font=ui.font(14), text_color=ui.TEXT_FAINT)
        self.status_dot.pack(side="left")
        self.status_label = ctk.CTkLabel(status_row, text=self._status_base, font=ui.font(17, display=True), text_color=ui.TEXT_DIM,
                                         anchor="w")
        self.status_label.pack(side="left", padx=(8, 0))

        counters = ctk.CTkFrame(prog, fg_color="transparent")
        counters.grid(row=2, column=0, padx=20, sticky="ew")
        counters.grid_columnconfigure(0, weight=1)
        self.counter_label = ctk.CTkLabel(counters, text="Трек — из —", font=ui.font(14), text_color=ui.TEXT_DIM,
                                          anchor="w")
        self.counter_label.grid(row=0, column=0, sticky="w")
        self.percent_label = ctk.CTkLabel(counters, text="0%", font=ui.font(14, True), text_color=ui.TEXT, anchor="e")
        self.percent_label.grid(row=0, column=1, sticky="e")

        self.progress = ui.SmoothBar(prog, height=16)
        self.progress.grid(row=3, column=0, padx=20, pady=(6, 14), sticky="ew")

        stages = ctk.CTkFrame(prog, fg_color="transparent")
        stages.grid(row=4, column=0, padx=20, sticky="ew")
        stages.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="stage")
        self.stage_chips: dict[str, ui.Chip] = {}
        for index, (key, label) in enumerate(self.STAGES):
            chip = ui.Chip(stages, text=label, fg_color=ui.PANEL, size=15, display=True, height=32, text_color=ui.TEXT_FAINT)
            chip.grid(row=0, column=index, padx=(0 if index == 0 else 4, 0 if index == 3 else 4), sticky="ew")
            self.stage_chips[key] = chip

        self.hint_label = ctk.CTkLabel(
            prog, text="Остановка сработает после завершения текущего шага.", font=ui.font(12),
            text_color=ui.TEXT_FAINT, anchor="w")
        self.hint_label.grid(row=5, column=0, padx=20, pady=(16, 0), sticky="w")

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, padx=(8, 16), pady=14, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ui.Chip(right, text="Логи выполнения", size=27, height=48, display=True).grid(row=0, column=0, padx=30, pady=(0, 10), sticky="ew")
        self.log_view = ui.LogView(right)
        self.log_view.grid(row=1, column=0, sticky="nsew")

        footer = ctk.CTkFrame(right, fg_color="transparent")
        footer.grid(row=2, column=0, pady=(8, 0), sticky="ew")
        footer.grid_columnconfigure(0, weight=1)
        self.eta_label = ctk.CTkLabel(footer, text="Ожидание запуска", font=ui.font(12), text_color=ui.TEXT_DIM, anchor="w")
        self.eta_label.grid(row=0, column=0, sticky="w")
        self.elapsed_label = ctk.CTkLabel(footer, text="", font=ui.font(12), text_color=ui.TEXT_FAINT, anchor="e")
        self.elapsed_label.grid(row=0, column=1, sticky="e")
        self.mini_bar = ui.SmoothBar(footer, height=6, corner_radius=3)
        self.mini_bar.grid(row=1, column=0, columnspan=2, pady=(5, 0), sticky="ew")

    def _refresh_cookies_chip(self) -> None:
        exists = (core.get_app_data_dir() / core.COOKIES_FILE).exists()
        if exists:
            self.cookies_chip.configure(text="✓ Загружено", text_color=ui.OK)
        else:
            self.cookies_chip.configure(text="Не загружено", text_color=ui.TEXT_FAINT)

    def _paste_url(self) -> None:
        try:
            text = self.clipboard_get().strip()
        except Exception:
            return
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, text)

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(title="Выберите папку для музыки")
        if chosen:
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, os.path.normpath(chosen))

    def _import_cookies(self) -> None:
        src = filedialog.askopenfilename(
            title="Выберите экспортированный файл cookies.txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not src:
            return
        try:
            shutil.copy2(src, core.get_app_data_dir() / core.COOKIES_FILE)
        except OSError as exc:
            messagebox.showerror("Ошибка", f"Не удалось скопировать cookies.txt:\n{exc}")
            return
        self._refresh_cookies_chip()
        core.log("Файл cookies.txt сохранён в настройки приложения.", "OK")

    def _open_settings(self) -> None:
        if self._settings_window is not None and self._settings_window.winfo_exists():
            self._settings_window.focus_force()
            return
        self._settings_window = SettingsDialog(self)

    def _collect_cfg(self) -> dict:
        self.cfg["YOUTUBE_PLAYLIST_URL"] = self.url_entry.get().strip()
        self.cfg["MUSIC_DIR"] = self.dir_entry.get().strip()
        self.cfg["OUTPUT_FORMAT"] = self.format_toggle.get().lower()
        self.cfg["ACOUSTID_API_KEY"] = self.var_acoustid.get().strip()
        self.cfg["PROXY_URL"] = self.var_proxy.get().strip()
        self.cfg["AUTO_CHECK_ON_START"] = bool(self.var_auto_check.get())
        self.cfg["AUTO_DOWNLOAD_ON_START"] = bool(self.var_auto_dl.get())
        self.cfg["AUTO_UPDATE_YTDLP"] = bool(self.var_auto_update.get())
        return self.cfg

    def _save_settings(self) -> None:
        core.save_config(self._collect_cfg())
        self._set_status("Настройки сохранены")
        core.log("Настройки сохранены в %APPDATA%\\YTMusicSync\\config.json", "OK")

    def _on_log_message(self, line: str, level: str) -> None:
        try:
            self.after(0, self.log_view.add_line, line, level)
        except Exception:
            pass

    def _on_core_event(self, kind: str, data: dict) -> None:
        try:
            self.after(0, self._handle_event, kind, data)
        except Exception:
            pass

    def _on_progress(self, current: int, total: int) -> None:
        try:
            self.after(0, self._apply_progress, current, total)
        except Exception:
            pass

    def _set_status(self, text: str, dots: bool = False) -> None:
        self._status_base = text
        self._status_dots = dots
        self.status_label.configure(text=text)

    def _apply_progress(self, current: int, total: int) -> None:
        self._done, self._total = current, total
        value = (current / total) if total > 0 else 0.0
        self.progress.set_target(value)
        self.mini_bar.set_target(value)
        self.percent_label.configure(text=f"{int(round(value * 100))}%")
        if total > 0:
            shown = min(total, current + 1) if self._running and current < total else current
            self.counter_label.configure(text=f"Трек {shown} из {total}")

    def _set_stage(self, name: str) -> None:
        keys = [key for key, _ in self.STAGES]
        if name not in keys:
            return
        index = keys.index(name)
        self._stage_index = index
        for position, key in enumerate(keys):
            chip = self.stage_chips[key]
            if name == "done" or position < index:
                chip.configure(fg_color="#2c4636", text_color=ui.OK)
            elif position == index:
                chip.configure(fg_color=ui.ACCENT_DARK, text_color=ui.TEXT)
            else:
                chip.configure(fg_color=ui.PANEL, text_color=ui.TEXT_FAINT)

    def _reset_stages(self) -> None:
        self._stage_index = -1
        for chip in self.stage_chips.values():
            chip.configure(fg_color=ui.PANEL, text_color=ui.TEXT_FAINT)

    def _apply_mode_labels(self, mode: str) -> None:
        if mode == "sync":
            self.now_chip.configure(text="Что скачивается")
            self.progress_title.configure(text="Прогресс скачивания")
            self.stage_chips["download"].configure(text="Скачивание")
        else:
            self.now_chip.configure(text="Что обрабатывается")
            self.progress_title.configure(text="Прогресс обработки")
            self.stage_chips["download"].configure(text="Поиск")

    def _handle_event(self, kind: str, data: dict) -> None:
        if kind == "track_start":
            mode = data.get("mode", "sync")
            self._apply_mode_labels(mode)
            self.track_title.configure(text=data.get("title") or "—")
            self.track_artist.configure(text=data.get("artist") or "—")
            duration = float(data.get("duration") or 0)
            self.track_duration.configure(text=ui.format_seconds(duration) if duration > 0 else "--:--")
            self.track_info.configure(text="Определяется...")
            self.cover.show_placeholder(animate=True)
            self._reset_stages()
            self._set_stage("download")
            index, total = data.get("index"), data.get("total")
            if index and total:
                self.counter_label.configure(text=f"Трек {index} из {total}")
        elif kind == "component_alert":
            self.alert_btn.grid(row=0, column=0, sticky="w")
        elif kind == "stage":
            self._set_stage(data.get("name", ""))
        elif kind == "track_ready":
            self.cover.show_bytes(data.get("cover"))
            self.track_info.configure(text=data.get("info") or "—")
            duration = float(data.get("duration") or 0)
            if duration > 0:
                self.track_duration.configure(text=ui.format_seconds(duration))
            self._set_stage("done")

    def _refresh_timing(self) -> None:
        if not self._running:
            return
        elapsed = time.time() - self._started_at
        self.elapsed_label.configure(text=f"Прошло {ui.format_seconds(elapsed)}")
        if self._done > 0 and self._total > self._done:
            eta = elapsed / self._done * (self._total - self._done)
            self.eta_label.configure(text=f"Осталось ≈ {ui.format_eta(eta)}")
        elif self._total == 0:
            self.eta_label.configure(text="Подготовка...")
        else:
            self.eta_label.configure(text="Расчёт времени...")

    def _tick(self) -> None:
        now = time.time()
        self.progress.step()
        self.mini_bar.step()
        if self._running:
            pulse = 0.5 + 0.5 * math.sin(now * 4.0)
            self.status_dot.configure(text_color=ui.blend(ui.ACCENT_DARK, ui.ACCENT, pulse))
            if self._status_dots and now - self._last_dots > 0.4:
                self._last_dots = now
                self._dots_phase = (self._dots_phase + 1) % 4
                self.status_label.configure(text=self._status_base + "." * self._dots_phase)
            if now - self._last_timing > 0.5:
                self._last_timing = now
                self._refresh_timing()
        self.after(40, self._tick)

    def _on_main_button(self) -> None:
        if self._running:
            self._stop_job()
        else:
            self._start_sync()

    def _begin_job(self, mode: str, status: str) -> None:
        self._running = True
        self._job_mode = mode
        self._started_at = time.time()
        self._done = 0
        self._total = 0
        self.stop_event.clear()
        self.progress.set_target(0.0, instant=True)
        self.mini_bar.set_target(0.0, instant=True)
        self.percent_label.configure(text="0%")
        self.counter_label.configure(text="Трек — из —")
        self._reset_stages()
        self._apply_mode_labels(mode)
        self.cover.show_placeholder(animate=True)
        self.track_title.configure(text="Подготовка...")
        self.track_artist.configure(text="")
        self.track_duration.configure(text="--:--")
        self.track_info.configure(text="Формат, герц, kbps")
        self._set_status(status, dots=True)
        self.main_btn.configure(text="Остановить")
        self.main_btn.set_base(ui.DANGER)
        self.cover_btn.configure(state="disabled")
        self.meta_btn.configure(state="disabled")
        self.eta_label.configure(text="Подготовка...")

    def _launch(self, job, mode: str, status: str) -> None:
        self._begin_job(mode, status)

        def worker() -> None:
            try:
                job()
            except Exception as exc:
                core.log_err(f"Критическая ошибка: {exc}")
            finally:
                try:
                    self.after(0, self._finish_job)
                except Exception:
                    pass

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()

    def _finish_job(self) -> None:
        elapsed = time.time() - self._started_at
        stopped = self.stop_event.is_set()
        self._running = False
        self.main_btn.configure(text="Синхронизировать плейлист", state="normal")
        self.main_btn.set_base(ui.PANEL)
        self.cover_btn.configure(state="normal")
        self.meta_btn.configure(state="normal")
        self.cover.stop_animation()
        if not stopped:
            self.progress.set_target(1.0)
            self.mini_bar.set_target(1.0)
            self.percent_label.configure(text="100%")
            self._set_stage("done")
        self.status_dot.configure(text_color=ui.OK if not stopped else ui.WARN)
        self._set_status("Остановлено" if stopped else "Готово")
        self.eta_label.configure(text=("Остановлено за " if stopped else "Завершено за ") + ui.format_seconds(elapsed))
        self.elapsed_label.configure(text="")

    def _stop_job(self) -> None:
        self.stop_event.set()
        self.main_btn.configure(state="disabled", text="Остановка...")
        self._set_status("Остановка после текущего шага", dots=True)

    def _start_sync(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return
        cfg = self._collect_cfg()
        if not cfg["YOUTUBE_PLAYLIST_URL"] or not cfg["MUSIC_DIR"]:
            messagebox.showwarning("Не заполнены поля",
                                   "Укажите ссылку на плейлист YouTube Music и папку для музыки.")
            return
        core.save_config(cfg)
        dry_run = bool(self.var_dry.get())
        job_cfg = dict(cfg)
        self._launch(
            lambda: core.run_sync(job_cfg, dry_run=dry_run, stop_event=self.stop_event,
                                  progress_cb=self._on_progress),
            "sync", "Идёт синхронизация",
        )

    def _start_cover_check(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return
        cfg = self._collect_cfg()
        if not cfg["MUSIC_DIR"]:
            messagebox.showwarning("Не заполнено поле", "Сначала укажите папку для музыки.")
            return
        core.save_config(cfg)
        dry_run = bool(self.var_dry.get())
        job_cfg = dict(cfg)
        self._launch(
            lambda: core.run_cover_check(job_cfg, stop_event=self.stop_event, progress_cb=self._on_progress,
                                         force=True, dry_run=dry_run),
            "covers", "Проверка обложек",
        )

    def _start_meta_enrich(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return
        cfg = self._collect_cfg()
        if not cfg["MUSIC_DIR"]:
            messagebox.showwarning("Не заполнено поле", "Сначала укажите папку для музыки.")
            return
        dry_run = bool(self.var_dry.get())
        overwrite = bool(self.var_overwrite.get())
        if not dry_run:
            if overwrite:
                text = (
                    "РЕЖИМ ИСПРАВЛЕНИЯ.\n\n"
                    "Для каждого трека программа найдёт данные в интернете и ПЕРЕЗАПИШЕТ в файле: "
                    "альбом, исполнителя альбома, номера трека и диска, жанр, год, издателя, "
                    "авторские права, ISRC, BPM и ОБЛОЖКУ. Название и исполнитель не меняются.\n\n"
                    f"Папка: {cfg['MUSIC_DIR']}\n\n"
                    "• Прежние значения этих полей будут потеряны, включая ваши ручные правки.\n"
                    "• Обязательно сделайте резервную копию библиотеки.\n"
                    "• Процесс долгий; его можно остановить.\n\n"
                    "Продолжить?"
                )
            else:
                text = (
                    "Программа найдёт в интернете данные о каждом треке (альбом, исполнитель альбома, "
                    "номер трека и диска, жанр, год, издатель, авторские права, ISRC, BPM, обложка) "
                    "и ДОПИШЕТ их в теги ваших MP3/FLAC файлов в папке:\n\n"
                    f"{cfg['MUSIC_DIR']}\n\n"
                    "• Заполняются только пустые поля, существующие данные не перезаписываются.\n"
                    "• Файлы будут изменены. Рекомендуется сделать резервную копию.\n"
                    "• Для большой библиотеки это может занять долго. Процесс можно остановить "
                    "и продолжить позже: обработанные файлы пропускаются.\n\n"
                    "Продолжить?"
                )
            if not messagebox.askyesno("Теги библиотеки", text, icon="warning"):
                return
        core.save_config(cfg)
        job_cfg = dict(cfg)
        self._launch(
            lambda: core.run_metadata_enrich(job_cfg, stop_event=self.stop_event, progress_cb=self._on_progress,
                                             dry_run=dry_run, overwrite=overwrite),
            "tags", "Исправление тегов" if overwrite else "Дополнение тегов",
        )

    def _busy(self) -> bool:
        return self._running or bool(self.worker_thread and self.worker_thread.is_alive()) or self._side_task

    def _run_side_task(self, label: str, job) -> None:
        if self._busy():
            core.log_warn("Дождитесь окончания текущей задачи.")
            return
        self._side_task = True
        self._set_status(label, dots=True)

        def worker() -> None:
            try:
                job()
            except Exception as exc:
                core.log_err(f"Ошибка: {exc}")
            finally:
                self._side_task = False
                try:
                    self.after(0, lambda: self._set_status("Готов к работе"))
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _check_components(self) -> None:
        cfg = dict(self._collect_cfg())

        def job() -> None:
            core.log("=== Проверка компонентов ===")
            for name, ok, text in core.check_components(cfg):
                (core.log_ok if ok else core.log_err)(f"{name}: {text}")
            core.log("Проверка доступа к аудио YouTube...")
            ok, message = core.test_youtube_formats(cfg)
            (core.log_ok if ok else core.log_err)(message)
            if not ok:
                self.after(0, lambda: self.alert_btn.grid(row=0, column=0, sticky="w"))

        self._run_side_task("Проверка компонентов", job)

    def _update_ytdlp(self) -> None:
        cfg = dict(self._collect_cfg())

        def job() -> None:
            current = core.ytdlp_version()
            latest = core.latest_ytdlp_version(cfg)
            core.log(f"yt-dlp: сейчас {current or 'не определена'}, последняя {latest or 'неизвестна'}")
            if current and latest and current == latest and core.resolve_binary("yt-dlp"):
                core.log_ok("Уже установлена последняя версия.")
                return
            core.log("Скачивание yt-dlp с проверкой контрольной суммы...")
            success, message = core.update_ytdlp(cfg)
            (core.log_ok if success else core.log_err)(message)
            if success:
                self.after(0, self.alert_btn.grid_remove)

        self._run_side_task("Обновление yt-dlp", job)

    def _install_deno(self) -> None:
        cfg = dict(self._collect_cfg())

        def job() -> None:
            core.log("Скачивание deno (около 40 МБ)...")
            success, message = core.install_deno(cfg)
            (core.log_ok if success else core.log_err)(message)
            if success:
                core.log("Нажмите «Проверить компоненты», чтобы убедиться, что YouTube отдаёт аудио.")

        self._run_side_task("Установка deno", job)

    def _auto_update_ytdlp(self) -> None:
        cfg = dict(self.cfg)
        current = core.ytdlp_version()
        latest = core.latest_ytdlp_version(cfg)
        if not (current and latest) or current == latest:
            return
        core.log(f"Найдена новая версия yt-dlp: {latest} (установлена {current}). Обновляю...")
        success, message = core.update_ytdlp(cfg)
        (core.log_ok if success else core.log_warn)(message)

    def _start_background_checks(self) -> None:
        threading.Thread(target=self._check_github_release, daemon=True).start()
        if self.cfg.get("AUTO_UPDATE_YTDLP"):
            threading.Thread(target=self._auto_update_ytdlp, daemon=True).start()
        cfg = self.cfg
        if cfg.get("AUTO_CHECK_ON_START") and cfg.get("YOUTUBE_PLAYLIST_URL") and cfg.get("MUSIC_DIR"):
            threading.Thread(target=self._soft_check_playlist, daemon=True).start()

    def _check_github_release(self) -> None:
        if "USERNAME" in GITHUB_REPO:
            return
        try:
            resp = requests.get(
                f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
                timeout=3,
                headers={"Accept": "application/vnd.github+json"},
            )
            if resp.status_code != 200:
                return
            data = resp.json()
            if data.get("draft") or data.get("prerelease"):
                return
            tag = (data.get("tag_name") or "").lstrip("vV").strip()
            html_url = data.get("html_url")
            core.log(f"Проверка обновлений: на GitHub {tag or '?'}, установлена {APP_VERSION}")
            if tag and html_url and self._is_newer_version(tag, APP_VERSION):
                self.latest_release_url = html_url
                self.after(0, lambda: self._show_update_button(tag))
        except Exception:
            pass

    def _show_update_button(self, tag: str) -> None:
        self.update_btn.configure(text=f"Доступна v{tag}! Скачать")
        self.update_btn.grid(row=0, column=2, sticky="e")

    @staticmethod
    def _parse_version(text: str) -> tuple[int, ...] | None:
        match = re.match(r"^\s*[vV]?(\d+(?:\.\d+){0,3})", text or "")
        if not match:
            return None
        return tuple(int(part) for part in match.group(1).split("."))

    @staticmethod
    def _is_newer_version(remote: str, local: str) -> bool:
        r = YTMusicSyncApp._parse_version(remote)
        l = YTMusicSyncApp._parse_version(local)
        if r is None or l is None:
            return False
        size = max(len(r), len(l))
        r += (0,) * (size - len(r))
        l += (0,) * (size - len(l))
        return r > l

    def _open_release_page(self) -> None:
        if self.latest_release_url:
            webbrowser.open(self.latest_release_url)

    def _soft_check_playlist(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return
        self.after(0, lambda: self._set_status("Проверка обновлений плейлиста", dots=False))
        try:
            total, new_count = core.check_playlist_updates(dict(self.cfg))
        except Exception as exc:
            core.log_warn(f"Не удалось проверить плейлист: {exc}")
            self.after(0, lambda: self._set_status("Готов к работе"))
            return
        if new_count > 0:
            self.after(0, lambda: self._set_status(f"Найдено новых треков: {new_count}"))
            if self.cfg.get("AUTO_DOWNLOAD_ON_START"):
                self.after(500, self._start_sync)
        else:
            self.after(0, lambda: self._set_status(f"Плейлист актуален ({total} треков)"))


if __name__ == "__main__":
    app = YTMusicSyncApp()
    app.mainloop()
