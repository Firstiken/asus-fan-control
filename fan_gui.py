# -*- coding: utf-8 -*-
"""ASUS Fan Control GUI (tkinter): animated twin fans, BOOST + hotkey, curve editor.

Runs as a normal user; control is done by the SYSTEM service (fan_service.py)
through JSON files in ./data.
"""
import ctypes
import math
import os
import queue
import sys
import threading
import time
import traceback
from collections import deque
from ctypes import wintypes

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import fan_core as core

try:
    from PIL import ImageTk
    import fan_art
    _HAS_FAN_ART = True
except Exception:  # Pillow is optional (tray icon); fall back to vector fan drawing
    ImageTk = None
    fan_art = None
    _HAS_FAN_ART = False

# --------------------------------------------------------------------------
# Palette / fonts
# --------------------------------------------------------------------------
BG = "#080c13"
PANEL = "#111925"
PANEL2 = "#192536"
PANEL3 = "#23344b"
BORDER = "#27384e"
TEXT = "#e9f2fc"
MUTED = "#8ea4bd"
DIM = "#5e738c"
ACCENT = "#ff7a18"
ACCENT2 = "#ffa35c"
CYAN = "#45c9ff"
GREEN = "#2ed47a"
AMBER = "#f5b83f"
RED = "#ff5d5d"
HOT = "#ff5a2a"
STEEL = "#b3c0d0"
FONT = "Segoe UI"

# --------------------------------------------------------------------------
# Localization (ru / en)
# --------------------------------------------------------------------------
STRINGS = {
    "ru": {
        "subtitle": "Управление вентиляторами ASUS · EC / AsusSAIO",
        "page_general": "Общее",
        "page_cpu": "CPU",
        "page_gpu": "GPU",
        "pill_connecting": "●  Подключение…",
        "pill_active": "●  Сервис активен",
        "pill_driver_connecting": "●  Подключение к драйверу…",
        "pill_offline": "●  Нет связи с сервисом",
        "tab_curve": "Кривая (профиль)",
        "tab_auto": "Авто (BIOS)",
        "tab_manual": "Ручной",
        "tab_max": "Максимум 100%",
        "temp_caption": "ТЕМПЕРАТУРА CPU",
        "temp_gpu_caption": "ТЕМПЕРАТУРА GPU",
        "temp_waiting": "ожидание данных",
        "temp_nodata": "нет данных",
        "temp_desc": "{desc} · защита {n}°C",
        "temp_normal": "норма",
        "temp_warm": "тепло",
        "temp_hot": "ГОРЯЧО",
        "gpu_suffix": " · {desc}",
        "gpu_nodata": " · нет данных",
        "status_caption": "СОСТОЯНИЕ",
        "status_connecting": "Подключение…",
        "status_offline_long": "Сервис не запущен или не отвечает. Перезапустите install.ps1 или проверьте data/service.log.",
        "max_seen_none": "",
        "max_seen": "макс. {n} {unit}",
        "unit_rpm": "об/мин",
        "rpm_waiting": "об/мин · ожидание",
        "rpm_pwm": "об/мин · ШИМ {pct}%",
        "rpm_curve": "об/мин · кривая EC",
        "rpm_only": "об/мин",
        "rpm_suffix": " · {rpm} об/мин",
        "boost_caption": "БЫСТРЫЙ РЕЖИМ",
        "boost_text_off": "BOOST",
        "boost_text_on": "BOOST ON",
        "boost_sub_off": "100% на оба вентилятора",
        "boost_sub_on": "Активен: 100% на оба вентилятора",
        "hotkey_caption": "ГОРЯЧАЯ КЛАВИША",
        "hotkey_checking": "проверка…",
        "hotkey_active": "● активна",
        "hotkey_error_prefix": "● {msg}",
        "hotkey_err_busy": "Сочетание занято другой программой",
        "hotkey_err_invalid": "Неверное сочетание",
        "hotkey_err_failed": "Не удалось зарегистрировать (код {code})",
        "hotkey_err_not_started": "не запущено",
        "hotkey_hint_default": "Нажмите на поле, чтобы назначить своё сочетание",
        "hotkey_hint_capture": "Зажмите модификатор (Ctrl / Alt / Shift) и клавишу. Esc — отмена.",
        "hotkey_capture_button": "Нажмите сочетание…",
        "hotkey_capture_esc": "Esc — отмена",
        "hotkey_hint_unsupported": "Эта клавиша не поддерживается. Используйте буквы, цифры, F1–F12 или стрелки.",
        "hotkey_hint_modifier": "Нужен модификатор (Ctrl / Alt / Shift) или одиночная F1–F12.",
        "hotkey_hint_reserved": "Это сочетание зарезервировано Windows — выберите другое.",
        "hotkey_hint_failed": "Не удалось: {msg}",
        "profile_label": "ПРОФИЛЬ:",
        "preset_quiet": "Тихий",
        "preset_balanced": "Баланс",
        "preset_turbo": "Турбо",
        "preset_protect": "Авто-защита",
        "curve_waiting": "ожидание температуры…",
        "curve_summary": "CPU {t}° → {p}%",
        "curve_summary_gpu": "GPU {t}° → {p}%",
        "overview_value": "{t}° → {p}%",
        "overview_no_temp": "—",
        "overview_profile": "профиль: {name}",
        "profile_custom": "Пользовательская",
        "curve_hint_general": "Кривые CPU и GPU настраиваются отдельно на вкладках CPU и GPU.\nПресет применяется к обоим вентиляторам.",
        "link_label": "Связать обороты CPU и GPU",
        "link_on_hint": "включено: оба вентилятора вращаются с одинаковой скоростью",
        "link_off_hint": "выключено: у каждого вентилятора свои обороты",
        "auto_title": "Авто (BIOS) — программа не вмешивается в работу вентиляторов",
        "auto_body": "Вентиляторы управляются встроенным контроллером (EC) по заводской кривой ASUS.\n"
                     "Режим удобно использовать, когда нужно полностью «выключить» вмешательство.\n"
                     "Кнопка BOOST и горячая клавиша при этом продолжают работать.",
        "auto_info": "Сейчас: {rpm} об/мин · кривая встроенного контроллера",
        "max_title": "Максимум 100% — оба вентилятора всегда на полной мощности",
        "max_body": "Принудительный ШИМ 255 для CPU и GPU независимо от температуры (тест-режим EC).\n"
                    "Выход из режима или остановка сервиса сразу возвращает управление BIOS.",
        "max_info": "Макс. обороты: {rpm} об/мин",
        "max_info_wait": "Макс. обороты появятся после разгона",
        "manual_title": "Ручной режим — ШИМ для каждого вентилятора (30–100%)",
        "manual_sync": "Синхронно (CPU = GPU)",
        "manual_note": "Защита: ≥ {hi}°C → 100% до {lo}°C",
        "footer_hotkey_on": "BOOST: {combo} — работает из любого окна, пока приложение открыто или свёрнуто в трей",
        "footer_hotkey_off": "BOOST: {combo} — горячая клавиша сейчас не активна",
        "footer_tray": "Закрытие окна — сворачивает в трей · сервис работает независимо",
        "footer_notray": "Закрытие окна закрывает панель · сервис продолжает работать",
        "graph_limit": "защита {n}°",
        "graph_2m": "-2 мин",
        "graph_1m": "-1 мин",
        "graph_now": "сейчас",
        "graph_waiting": "ожидание данных от сервиса…",
        "eff_boost": "BOOST: 100%{rpm}",
        "eff_curve": "Кривая: CPU {c}% · GPU {g}%{rpm}",
        "eff_auto": "BIOS Авто{rpm}",
        "eff_manual": "Ручной: CPU {c}% · GPU {g}%{rpm}",
        "eff_max": "Максимум 100%{rpm}",
        "eff_safety": "Защита: 100%{rpm}",
        "eff_failsafe": "Датчик недоступен: 100%",
        "eff_connecting": "Подключение к драйверу ASUS…",
        "eff_offline": "Драйвер вентиляторов недоступен",
        "tray_open": "Открыть окно",
        "tray_boost_off": "BOOST: выкл — включить",
        "tray_boost_on": "BOOST: вкл — выключить",
        "tray_exit": "Выход (сервис продолжит работу)",
        "tray_notify": "Свёрнуто в трей. BOOST работает по горячей клавише.",
        "tray_tip": "CPU {t}°C · {rpm} об/мин",
        "tray_tip_gpu": "CPU {t}°C · GPU {g}°C · {rpm} об/мин",
    },
    "en": {
        "subtitle": "ASUS fan control · EC / AsusSAIO",
        "page_general": "Overview",
        "page_cpu": "CPU",
        "page_gpu": "GPU",
        "pill_connecting": "●  Connecting…",
        "pill_active": "●  Service running",
        "pill_driver_connecting": "●  Connecting to driver…",
        "pill_offline": "●  Service offline",
        "tab_curve": "Curve (profile)",
        "tab_auto": "Auto (BIOS)",
        "tab_manual": "Manual",
        "tab_max": "Max 100%",
        "temp_caption": "CPU TEMPERATURE",
        "temp_gpu_caption": "GPU TEMPERATURE",
        "temp_waiting": "waiting for data",
        "temp_nodata": "no data",
        "temp_desc": "{desc} · limit {n}°C",
        "temp_normal": "normal",
        "temp_warm": "warm",
        "temp_hot": "HOT",
        "gpu_suffix": " · {desc}",
        "gpu_nodata": " · n/a",
        "status_caption": "STATUS",
        "status_connecting": "Connecting…",
        "status_offline_long": "The service is not running or not responding. Re-run install.ps1 or check data/service.log.",
        "max_seen_none": "",
        "max_seen": "max {n} {unit}",
        "unit_rpm": "RPM",
        "rpm_waiting": "RPM · waiting",
        "rpm_pwm": "RPM · PWM {pct}%",
        "rpm_curve": "RPM · EC curve",
        "rpm_only": "RPM",
        "rpm_suffix": " · {rpm} RPM",
        "boost_caption": "QUICK BOOST",
        "boost_text_off": "BOOST",
        "boost_text_on": "BOOST ON",
        "boost_sub_off": "100% on both fans",
        "boost_sub_on": "Active: 100% on both fans",
        "hotkey_caption": "HOTKEY",
        "hotkey_checking": "checking…",
        "hotkey_active": "● active",
        "hotkey_error_prefix": "● {msg}",
        "hotkey_err_busy": "Shortcut is in use by another app",
        "hotkey_err_invalid": "Invalid shortcut",
        "hotkey_err_failed": "Could not register (code {code})",
        "hotkey_err_not_started": "not running",
        "hotkey_hint_default": "Click the field to assign your own shortcut",
        "hotkey_hint_capture": "Hold a modifier (Ctrl / Alt / Shift) and press a key. Esc — cancel.",
        "hotkey_capture_button": "Press shortcut…",
        "hotkey_capture_esc": "Esc — cancel",
        "hotkey_hint_unsupported": "This key is not supported. Use letters, digits, F1–F12 or arrows.",
        "hotkey_hint_modifier": "A modifier (Ctrl / Alt / Shift) or a single F1–F12 key is required.",
        "hotkey_hint_reserved": "This shortcut is reserved by Windows — choose another.",
        "hotkey_hint_failed": "Failed: {msg}",
        "profile_label": "PROFILE:",
        "preset_quiet": "Quiet",
        "preset_balanced": "Balanced",
        "preset_turbo": "Turbo",
        "preset_protect": "Auto-protect",
        "curve_waiting": "waiting for temperature…",
        "curve_summary": "CPU {t}° → {p}%",
        "curve_summary_gpu": "GPU {t}° → {p}%",
        "overview_value": "{t}° → {p}%",
        "overview_no_temp": "—",
        "overview_profile": "profile: {name}",
        "profile_custom": "Custom",
        "curve_hint_general": "CPU and GPU curves are tuned separately on the CPU and GPU tabs.\nA preset applies to both fans.",
        "link_label": "Link CPU & GPU fan speed",
        "link_on_hint": "on: both fans always run at the same speed",
        "link_off_hint": "off: each fan follows its own speed",
        "auto_title": "Auto (BIOS) — the app does not interfere with the fans",
        "auto_body": "The fans are controlled by the embedded controller (EC) using the factory ASUS curve.\n"
                     "Use this mode to disable any interference completely.\n"
                     "The BOOST button and hotkey keep working.",
        "auto_info": "Now: {rpm} RPM · embedded controller curve",
        "max_title": "Max 100% — both fans always at full power",
        "max_body": "Forced PWM 255 for CPU and GPU regardless of temperature (EC test mode).\n"
                    "Leaving this mode or stopping the service returns control to BIOS.",
        "max_info": "Max speed: {rpm} RPM",
        "max_info_wait": "Max speed will appear after the first spin-up",
        "manual_title": "Manual mode — PWM for each fan (30–100%)",
        "manual_sync": "Sync (CPU = GPU)",
        "manual_note": "Safety: ≥ {hi}°C → 100% until {lo}°C",
        "footer_hotkey_on": "BOOST: {combo} — works from any app while this window is open or in the tray",
        "footer_hotkey_off": "BOOST: {combo} — hotkey is not active right now",
        "footer_tray": "Closing the window hides it to tray · the service runs independently",
        "footer_notray": "Closing the window closes the panel · the service keeps running",
        "graph_limit": "limit {n}°",
        "graph_2m": "-2 min",
        "graph_1m": "-1 min",
        "graph_now": "now",
        "graph_waiting": "waiting for service data…",
        "eff_boost": "BOOST: 100%{rpm}",
        "eff_curve": "Curve: CPU {c}% · GPU {g}%{rpm}",
        "eff_auto": "BIOS Auto{rpm}",
        "eff_manual": "Manual: CPU {c}% · GPU {g}%{rpm}",
        "eff_max": "Max 100%{rpm}",
        "eff_safety": "Protection: 100%{rpm}",
        "eff_failsafe": "Sensor unavailable: 100%",
        "eff_connecting": "Connecting to the ASUS driver…",
        "eff_offline": "Fan driver is unavailable",
        "tray_open": "Open window",
        "tray_boost_off": "BOOST: off — turn on",
        "tray_boost_on": "BOOST: on — turn off",
        "tray_exit": "Exit (service keeps running)",
        "tray_notify": "Minimized to tray. BOOST still works via the hotkey.",
        "tray_tip": "CPU {t}°C · {rpm} RPM",
        "tray_tip_gpu": "CPU {t}°C · GPU {g}°C · {rpm} RPM",
    },
}


def tr(lang, key, **kwargs):
    table = STRINGS.get(lang) or STRINGS["en"]
    text = table.get(key)
    if text is None:
        text = STRINGS["en"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def detect_system_language():
    """Russian UI on Russian Windows, English everywhere else."""
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return "ru" if lang_id == 0x19 else "en"
    except Exception:
        return "en"


def px_font(size, weight="normal"):
    """Font in pixels (DPI independent) so the fixed layout never overflows."""
    return (FONT, -max(1, int(round(size * 4.0 / 3.0))), weight)


def _hex_rgb(color):
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mix(c1, c2, t):
    t = max(0.0, min(1.0, t))
    a, b = _hex_rgb(c1), _hex_rgb(c2)
    return "#%02x%02x%02x" % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def round_rect_points(x0, y0, x1, y1, r, steps=5):
    pts = []
    corners = [
        (x1 - r, y0 + r, -90.0, 0.0),
        (x1 - r, y1 - r, 0.0, 90.0),
        (x0 + r, y1 - r, 90.0, 180.0),
        (x0 + r, y0 + r, 180.0, 270.0),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.extend((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


# --------------------------------------------------------------------------
# Modern rounded button (Canvas)
# --------------------------------------------------------------------------
class RoundButton(tk.Canvas):
    def __init__(self, parent, text, command=None, width=120, height=36, radius=10, bg=BG,
                 fill=PANEL2, hover=PANEL3, outline=BORDER, text_color=TEXT, font=None,
                 selected_fill=None, selected_text=None, selected_outline=None, icon=None):
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._bw, self._bh, self._radius = width, height, radius
        self._command = command
        self._fill, self._hover, self._outline, self._text_color = fill, hover, outline, text_color
        self._sel_fill = selected_fill or fill
        self._sel_text = selected_text or text_color
        self._sel_outline = selected_outline or outline
        self._font_spec = font or px_font(10, "bold")
        self._font_obj = tkfont.Font(root=self, font=self._font_spec)
        self._text, self._icon = text, icon
        self._selected = False
        self._hovering = False
        self._pressed = False
        self._enabled = True
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._redraw()

    def _redraw(self):
        self.delete("all")
        if not self._enabled:
            fill, outline, tcol = PANEL, BORDER, DIM
        elif self._selected:
            fill, outline, tcol = self._sel_fill, self._sel_outline, self._sel_text
        else:
            fill = self._hover if self._hovering else self._fill
            outline, tcol = self._outline, self._text_color
        if self._pressed and self._enabled and not self._selected:
            fill = mix(fill, "#000000", 0.18)
        pts = round_rect_points(1, 1, self._bw - 1, self._bh - 1, self._radius)
        self.create_polygon(*pts, fill=fill, outline=outline, width=1)
        tw = self._font_obj.measure(self._text)
        icon_w = 15 if self._icon == "bolt" else 0
        gap = 7 if icon_w else 0
        total = tw + icon_w + gap
        sx = (self._bw - total) / 2.0
        cy = self._bh / 2.0
        if icon_w:
            bx, by = sx + 7, cy
            bolt = [bx + 2, by - 11, bx - 6, by + 1, bx - 1, by + 1, bx - 3, by + 11,
                    bx + 6, by - 3, bx + 1, by - 3]
            self.create_polygon(*bolt, fill=tcol, outline="")
        self.create_text(sx + icon_w + gap, cy, text=self._text, anchor="w", fill=tcol, font=self._font_spec)

    def _on_enter(self, _e):
        self._hovering = True
        self._redraw()

    def _on_leave(self, _e):
        self._hovering = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _e):
        if not self._enabled:
            return
        self._pressed = True
        self._redraw()

    def _on_release(self, e):
        was = self._pressed
        self._pressed = False
        self._redraw()
        if not (was and self._enabled):
            return
        if 0 <= e.x <= self._bw and 0 <= e.y <= self._bh and self._command:
            self._command()

    def set_selected(self, selected):
        selected = bool(selected)
        if selected != self._selected:
            self._selected = selected
            self._redraw()

    def set_text(self, text):
        if text != self._text:
            self._text = text
            self._redraw()

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled != self._enabled:
            self._enabled = enabled
            self._redraw()


# --------------------------------------------------------------------------
# Toggle switch (Canvas)
# --------------------------------------------------------------------------
class ToggleSwitch(tk.Canvas):
    def __init__(self, parent, value=False, command=None, bg=PANEL, width=42, height=22):
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._tw, self._th = width, height
        self._value = bool(value)
        self._command = command
        self.bind("<Button-1>", self._on_click)
        self._redraw()

    def _redraw(self):
        self.delete("all")
        w, h = self._tw, self._th
        r = h / 2.0
        track = GREEN if self._value else PANEL3
        outline = GREEN if self._value else BORDER
        self.create_polygon(*round_rect_points(1, 1, w - 1, h - 1, r), fill=track, outline=outline, width=1)
        kr = r - 3.0
        kx = w - r if self._value else r
        self.create_oval(kx - kr, h / 2.0 - kr, kx + kr, h / 2.0 + kr,
                         fill="#ffffff" if self._value else "#b8c6d8", outline="")

    def _on_click(self, _e=None):
        self._value = not self._value
        self._redraw()
        if self._command:
            self._command(self._value)

    def set_value(self, value):
        value = bool(value)
        if value != self._value:
            self._value = value
            self._redraw()

    def get(self):
        return self._value


# --------------------------------------------------------------------------
# Animated fan
# --------------------------------------------------------------------------
def _prewarm_fan_art():
    """Build the pre-rendered fan layers in the background while Tk builds the window."""
    try:
        if _HAS_FAN_ART:
            fan_art.FanArt.get(240)
    except Exception:
        pass


class FanCanvas(tk.Canvas):
    """Animated fan.

    With Pillow available it shows anti-aliased artwork from fan_art.FanArt (composed frame by
    frame and pasted into one PhotoImage); otherwise it falls back to the vector Tk drawing.
    """
    BLADES = 12
    SHAPE = [(24, 0.00), (40, 0.08), (62, 0.30), (84, 0.60), (87, 0.82),
             (70, 0.74), (48, 0.50), (27, 0.20)]

    def __init__(self, parent, size=240, accent=CYAN, bg=BG):
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        self.size = size
        self.c = size / 2.0
        self.accent = accent
        self.target_rpm = 0.0
        self.vis_rpm = 0.0
        self.target_pct = 0.0
        self.vis_pct = 0.0
        self.boost = False
        self.boost_level = 0.0
        self.angle = 0.0
        self.deco_angle = 0.0
        self.phase = 0.0
        self._cache = {}
        self._art = None
        self._photo = None
        self._img_item = None
        if _HAS_FAN_ART:
            try:
                self._art = fan_art.FanArt.get(size)
                first = self._art.compose(0.0, 0.0, 0.0, 0.0, self.accent, phase=0.0)
                self._photo = ImageTk.PhotoImage(first)
                self._img_item = self.create_image(0, 0, anchor="nw", image=self._photo)
                return
            except Exception:
                self._art = None
                self._photo = None
                self._img_item = None
                for item in self.find_all():
                    self.delete(item)
                self._cache = {}
        self._build()

    def _render_art(self):
        art = self._art
        frame = art.compose(
            math.degrees(self.angle) % fan_art.ROTOR_FRAMES,
            math.degrees(self.deco_angle) % fan_art.DECO_PERIOD,
            self.vis_pct, self.boost_level, self.accent, phase=self.phase)
        self._photo.paste(frame)

    def _build(self):
        c = self.c
        r_out = c - 8
        self.deco_items = []
        for k in range(3):
            self.deco_items.append(self.create_arc(c - r_out, c - r_out, c + r_out, c + r_out,
                                                   start=k * 120, extent=38, style="arc",
                                                   outline="#2a3e59", width=3))
        self.create_oval(c - 101, c - 101, c + 101, c + 101, outline="#192738", width=9)
        self.glow_item = self.create_arc(c - 101, c - 101, c + 101, c + 101, start=90, extent=0,
                                         style="arc", outline=mix(self.accent, "#000000", 0.6), width=14)
        self.arc_item = self.create_arc(c - 101, c - 101, c + 101, c + 101, start=90, extent=0,
                                        style="arc", outline=self.accent, width=5)
        self.create_oval(c - 95, c - 95, c + 95, c + 95, fill="#0d1520", outline="#203048", width=1)
        self.blade_items = []
        for _ in range(self.BLADES):
            self.blade_items.append(self.create_polygon(0, 0, 0, 0, 0, 0, fill=STEEL, outline="#7f8ea2", width=1))
        self.create_oval(c - 31, c - 31, c + 31, c + 31, fill="#132030", outline="#2f445e", width=4)
        self.hub_ring = self.create_oval(c - 21, c - 21, c + 21, c + 21, fill="#0b131d", outline=self.accent, width=3)
        self.hub_core = self.create_oval(c - 11, c - 11, c + 11, c + 11, fill=self.accent, outline="")
        self.create_oval(c - 4, c - 4, c + 4, c + 4, fill="#0a1018", outline="")
        self._apply_rotation()

    def set_targets(self, rpm, pct):
        try:
            self.target_rpm = max(0.0, min(15000.0, float(rpm or 0)))
        except (TypeError, ValueError):
            self.target_rpm = 0.0
        try:
            self.target_pct = max(0.0, min(100.0, float(pct or 0)))
        except (TypeError, ValueError):
            self.target_pct = 0.0

    def set_boost(self, boost):
        self.boost = bool(boost)

    def _apply_rotation(self):
        c = self.c
        two_pi = 2.0 * math.pi
        step = two_pi / self.BLADES
        for i, item in enumerate(self.blade_items):
            base = self.angle + i * step
            coords = []
            for r, a in self.SHAPE:
                th = base + a
                coords.extend((c + r * math.cos(th), c + r * math.sin(th)))
            self.coords(item, *coords)

    def _cfg(self, key, item, **opts):
        """itemconfigure with change detection to cut redundant Tk redraws."""
        norm = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in opts.items()}
        if self._cache.get(key) == norm:
            return
        self._cache[key] = norm
        self.itemconfigure(item, **norm)

    def animate(self, dt):
        # Clamp long frames: on a hitch the fan briefly keeps speed instead of jumping.
        dt = max(0.001, min(0.035, dt))
        self.vis_rpm += (self.target_rpm - self.vis_rpm) * (1.0 - math.exp(-dt * 4.0))
        self.vis_pct += (self.target_pct - self.vis_pct) * (1.0 - math.exp(-dt * 6.0))
        self.boost_level += ((1.0 if self.boost else 0.0) - self.boost_level) * (1.0 - math.exp(-dt * 6.0))
        self.phase = (self.phase + dt * 4.2) % (2.0 * math.pi)

        # Slow symbolic speed: with 12 identical blades the symmetry period is 30 deg, so the
        # per-frame step is kept well below 15 deg (<= 0.85 rev/s => ~5 deg at 60 fps).
        # Otherwise tiny frame-time jitter makes the fan look like it jumps or spins backwards.
        eff_rpm = max(self.vis_rpm, 5600.0 * self.boost_level)
        rps = min(0.85, eff_rpm / 6000.0 * 0.85)
        self.angle = (self.angle + rps * 2.0 * math.pi * dt) % (2.0 * math.pi)
        self.deco_angle = (self.deco_angle - (0.22 + 0.55 * self.boost_level) * dt) % (2.0 * math.pi)
        if self._art is not None:
            self._render_art()
            return
        self._apply_rotation()

        # Decorative outer arcs (rotate opposite, warm up on BOOST)
        deco_col = mix("#2a3e59", "#ff7a45", self.boost_level * 0.75)
        deco_deg = math.degrees(self.deco_angle)
        for i, item in enumerate(self.deco_items):
            self._cfg("deco%d" % i, item, start=(deco_deg + i * 120.0) % 360.0, outline=deco_col)

        # Progress ring + pulsing glow
        pct = max(0.0, min(100.0, self.vis_pct))
        extent = -359.9 * pct / 100.0 if pct >= 0.4 else 0.0
        arc_col = mix(self.accent, HOT, self.boost_level)
        pulse = 0.5 + 0.5 * math.sin(self.phase)
        glow_w = 12.0 + 5.0 * pulse * self.boost_level
        glow_col = mix(mix(self.accent, "#000000", 0.6), mix(HOT, "#000000", 0.45), self.boost_level)
        self._cfg("glow", self.glow_item, extent=extent, outline=glow_col, width=glow_w)
        self._cfg("arc", self.arc_item, extent=extent, outline=arc_col)
        self._cfg("hub_ring", self.hub_ring, outline=arc_col)
        self._cfg("hub_core", self.hub_core, fill=arc_col)
        blade_col = mix(STEEL, "#ffd5bd", self.boost_level * 0.45)
        if self._cache.get("blade_col") != blade_col:
            self._cache["blade_col"] = blade_col
            for item in self.blade_items:
                self.itemconfigure(item, fill=blade_col)


# --------------------------------------------------------------------------
# Fan curve editor
# --------------------------------------------------------------------------
class CurveEditor(tk.Canvas):
    def __init__(self, parent, width=976, height=188, on_change=None, on_release=None, bg=PANEL, lang="en"):
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self.lang = lang
        self.W, self.H = width, height
        self.on_change = on_change
        self.on_release = on_release
        self.pad_l, self.pad_r, self.pad_t, self.pad_b = 46, 16, 14, 24
        self.curve = core.default_curve()
        self.safety_high = 88
        self.temp_marker = None
        self.drag_index = None
        self.hover_index = None
        self.boost = False
        self.visible = False
        self._live_key = None
        self._font_small = tkfont.Font(root=self, font=px_font(8))
        self._font_bold = tkfont.Font(root=self, font=px_font(9, "bold"))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release_btn)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.redraw()

    # ----- coordinate transforms -----
    def _plot_w(self):
        return self.W - self.pad_l - self.pad_r

    def _plot_h(self):
        return self.H - self.pad_t - self.pad_b

    def x_of(self, temp):
        return self.pad_l + (float(temp) - core.CURVE_TEMP_MIN) / float(core.CURVE_TEMP_MAX - core.CURVE_TEMP_MIN) * self._plot_w()

    def y_of(self, pct):
        return self.pad_t + self._plot_h() * (1.0 - (float(pct) - core.CURVE_PCT_MIN) / float(core.CURVE_PCT_MAX - core.CURVE_PCT_MIN))

    def _temp_at(self, x):
        return core.CURVE_TEMP_MIN + (x - self.pad_l) / self._plot_w() * (core.CURVE_TEMP_MAX - core.CURVE_TEMP_MIN)

    def _pct_at(self, y):
        return core.CURVE_PCT_MIN + (self.pad_t + self._plot_h() - y) / self._plot_h() * (core.CURVE_PCT_MAX - core.CURVE_PCT_MIN)

    # ----- public API -----
    def set_curve(self, curve):
        self.curve = [list(p) for p in curve]
        self.redraw()

    def set_live(self, temp, boost=False, safety_high=88):
        key = (None if temp is None else int(round(float(temp))), bool(boost), int(safety_high))
        if key == self._live_key:
            return
        self._live_key = key
        self.temp_marker = temp
        self.boost = bool(boost)
        self.safety_high = int(safety_high)
        if self.visible:
            self.redraw()

    def set_visible(self, visible):
        self.visible = bool(visible)
        if self.visible:
            self.redraw()

    # ----- drawing -----
    def redraw(self):
        self.delete("all")
        pl, pr, pt, pb = self.pad_l, self.pad_r, self.pad_t, self.pad_b
        x1, y1 = self.W - pr, self.H - pb
        self.create_rectangle(pl, pt, x1, y1, fill="#0c1420", outline="")

        # grid: temperature
        for t in range(30, 101, 10):
            x = self.x_of(t)
            self.create_line(x, pt, x, y1, fill="#1a283a")
            self.create_text(x, y1 + 12, text=f"{t}°", fill=MUTED, font=px_font(8), anchor="center")
        self.create_text(x1, y1 + 12, text="°C", fill=DIM, font=px_font(8), anchor="e")

        # grid: percent
        for p in (20, 40, 60, 80, 100):
            y = self.y_of(p)
            self.create_line(pl, y, x1, y, fill="#1a283a")
            self.create_text(pl - 7, y, text=f"{p}%", fill=MUTED, font=px_font(8), anchor="e")

        # safety threshold line
        sx = self.x_of(self.safety_high)
        self.create_line(sx, pt, sx, y1, fill="#8a3a3a", dash=(4, 4))

        # filled area + curve
        coords = []
        for t, p in self.curve:
            coords.extend((self.x_of(t), self.y_of(p)))
        if len(self.curve) >= 2:
            polygon = [(self.x_of(self.curve[0][0]), y1)] + [(self.x_of(t), self.y_of(p)) for t, p in self.curve] + \
                      [(self.x_of(self.curve[-1][0]), y1)]
            flat = []
            for px, py in polygon:
                flat.extend((px, py))
            self.create_polygon(*flat, fill="#2a1a10", outline="")
            self.create_line(*coords, fill=ACCENT, width=3, capstyle="round", joinstyle="round")
        safety_text = tr(self.lang, "graph_limit", n=self.safety_high)
        self.create_text(sx + 5, y1 - 4, text=safety_text, fill="#e08a8a", font=self._font_small, anchor="sw")

        # Live marker (current CPU temperature): only the crosshair + dot on the plot.
        # The numeric value (CPU 62°C → 28%) is shown in the summary above the graph, so
        # nothing overlaps point labels or other plot elements.
        if self.temp_marker is not None:
            t_now = max(core.CURVE_TEMP_MIN, min(core.CURVE_TEMP_MAX, float(self.temp_marker)))
            p_now = max(core.CURVE_PCT_MIN, min(core.CURVE_PCT_MAX, core.curve_eval(self.curve, t_now)))
            mx, my = self.x_of(t_now), self.y_of(p_now)
            col = HOT if self.boost else CYAN
            self.create_line(mx, pt, mx, y1, fill="#28556e", dash=(3, 3))
            self.create_line(pl, my, mx, my, fill="#1f4358", dash=(2, 4))
            self.create_oval(mx - 10, my - 10, mx + 10, my + 10, outline=col, width=1)
            self.create_oval(mx - 6, my - 6, mx + 6, my + 6, fill=col, outline="#081018", width=2)

        # Draggable points; percentage captions are placed with collision avoidance
        # (above/below + horizontal nudges) so they never stack on each other or on points.
        points = []
        for i, (t, p) in enumerate(self.curve):
            cx, cy = self.x_of(t), self.y_of(p)
            active = (i == self.drag_index or i == self.hover_index)
            radius = 9 if active else 7
            points.append((i, t, p, cx, cy, active, radius))
        for i, t, p, cx, cy, active, radius in points:
            self.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                             fill=self._point_color(i, active),
                             outline="#1a1108" if not self.boost else "#2b1208", width=2)

        f_small, f_bold = self._font_small, self._font_bold
        th_s = max(12, f_small.metrics("linespace"))
        th_b = max(14, f_bold.metrics("linespace"))
        sw = f_small.measure(safety_text)
        occupied = [(sx + 3, y1 - 4 - th_s, sx + 7 + sw, y1)]  # safety caption
        for i, t, p, cx, cy, active, radius in points:
            occupied.append((cx - radius - 1, cy - radius - 1, cx + radius + 1, cy + radius + 1))

        def overlap_area(a, b, pad=2):
            w = min(a[2] + pad, b[2] + pad) - max(a[0] - pad, b[0] - pad)
            h = min(a[3] + pad, b[3] + pad) - max(a[1] - pad, b[1] - pad)
            return max(0.0, w) * max(0.0, h)

        placements = []
        # place the active (hovered/dragged) label first so it gets the best spot, but draw it last
        order = sorted(points, key=lambda q: (not q[5], q[0]))
        for i, t, p, cx, cy, active, radius in order:
            label = f"{t}°C · {p}%" if active else f"{p}%"
            font = f_bold if active else f_small
            th = th_b if active else th_s
            tw = font.measure(label)
            best, best_score, best_shift = None, None, 0.0
            for side in ("above", "below"):
                for shift in (0, -14, 14, -28, 28):
                    x0 = max(pl + 2.0, min(x1 - tw - 2.0, cx - tw / 2.0 + shift))
                    if side == "above":
                        y0 = cy - radius - 5 - th
                    else:
                        y0 = cy + radius + 5
                    if y0 < pt + 1 or y0 + th > y1 - 1:
                        continue
                    rect = (x0, y0, x0 + tw, y0 + th)
                    ov = sum(overlap_area(rect, occ) for occ in occupied)
                    # tiny preference for the classic "above, centered" spot when free
                    score = ov + (4 if side == "below" else 0) + abs(shift) * 0.25
                    if best_score is None or score < best_score - 0.01:
                        best, best_score, best_shift = rect, score, shift
                    if ov == 0:
                        break
                if best_score is not None and best_score < 10:
                    break
            if best is None:
                y0 = cy - radius - 5 - th
                if y0 < pt + 1:
                    y0 = min(y1 - th - 1, cy + radius + 5)
                x0 = max(pl + 2.0, min(x1 - tw - 2.0, cx - tw / 2.0))
                best = (x0, y0, x0 + tw, y0 + th)
            occupied.append(best)
            placements.append((active, best, label, font))
        for active, rect, label, font in sorted(placements, key=lambda q: q[0]):
            self.create_text((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0, text=label,
                             fill=(TEXT if active else "#b9c9dc"), font=font, anchor="center")

    def _point_color(self, index, active):
        if self.boost:
            return "#ff8a5c" if active else "#ff6a3d"
        return ACCENT2 if active else ACCENT

    # ----- interaction -----
    def _nearest(self, x, y, limit=17):
        best, best_d = None, limit
        for i, (t, p) in enumerate(self.curve):
            d = math.hypot(x - self.x_of(t), y - self.y_of(p))
            if d <= best_d:
                best, best_d = i, d
        return best

    def _on_press(self, e):
        idx = self._nearest(e.x, e.y)
        self.drag_index = idx
        self.hover_index = idx
        if idx is not None:
            self.configure(cursor="hand2")
            self.redraw()

    def _on_drag(self, e):
        i = self.drag_index
        if i is None:
            return
        t = self._temp_at(e.x)
        p = self._pct_at(e.y)
        lo = core.CURVE_TEMP_MIN if i == 0 else self.curve[i - 1][0] + core.CURVE_TEMP_STEP
        hi = core.CURVE_TEMP_MAX if i == len(self.curve) - 1 else self.curve[i + 1][0] - core.CURVE_TEMP_STEP
        if lo > hi:
            return
        nt = int(round(max(lo, min(hi, t))))
        np_ = int(round(max(core.CURVE_PCT_MIN, min(core.CURVE_PCT_MAX, p))))
        if [nt, np_] != self.curve[i]:
            self.curve[i] = [nt, np_]
            if self.on_change:
                self.on_change([list(q) for q in self.curve], False)
            self.redraw()

    def _on_release_btn(self, _e):
        if self.drag_index is not None:
            self.drag_index = None
            self.redraw()
            if self.on_release:
                self.on_release([list(q) for q in self.curve])

    def _on_motion(self, e):
        if self.drag_index is not None:
            return
        idx = self._nearest(e.x, e.y)
        if idx != self.hover_index:
            self.hover_index = idx
            self.configure(cursor="hand2" if idx is not None else "arrow")
            self.redraw()

    def _on_leave(self, _e):
        if self.drag_index is None and self.hover_index is not None:
            self.hover_index = None
            self.configure(cursor="arrow")
            self.redraw()


# --------------------------------------------------------------------------
# Global hotkey listener (Win32 RegisterHotKey in its own message-loop thread)
# --------------------------------------------------------------------------
class HotkeyListener(threading.Thread):
    def __init__(self, combo, events):
        super().__init__(daemon=True, name="hotkey")
        self.combo = combo
        self.events = events
        self.thread_id = None
        self.registered = False
        self.error = None
        self.ready = threading.Event()
        self._stop_flag = False

    def run(self):
        parsed = core.parse_hotkey(self.combo)
        if not parsed:
            self.error = "invalid"
            self.ready.set()
            return
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            user32.RegisterHotKey.restype = wintypes.BOOL
            user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = ctypes.c_int
            user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            k32.GetCurrentThreadId.restype = wintypes.DWORD
            self.thread_id = k32.GetCurrentThreadId()
            ctypes.set_last_error(0)
            ok = user32.RegisterHotKey(None, 1, parsed["mods"] | core.MOD_NOREPEAT, parsed["vk"])
            if not ok:
                self.error = ctypes.get_last_error()
                self.ready.set()
                self.thread_id = None
                return
            self.registered = True
            self.ready.set()
            msg = wintypes.MSG()
            while not self._stop_flag:
                r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r == 0 or r == -1:
                    break
                if msg.message == 0x0312 and int(msg.wParam) == 1:
                    self.events.put(("hotkey", time.time()))
            try:
                user32.UnregisterHotKey(None, 1)
            except Exception:
                pass
            self.registered = False
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            self.ready.set()

    def stop(self):
        self._stop_flag = True
        tid = self.thread_id
        if tid:
            try:
                ctypes.WinDLL("user32", use_last_error=True).PostThreadMessageW(tid, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        self.join(timeout=1.0)


def hotkey_error_text(err, lang="en"):
    if err == "invalid":
        return tr(lang, "hotkey_err_invalid")
    if err == 1409:
        return tr(lang, "hotkey_err_busy")
    if err in (None, "not_started"):
        return tr(lang, "hotkey_err_not_started")
    return tr(lang, "hotkey_err_failed", code=err)


# --------------------------------------------------------------------------
# Main application
# --------------------------------------------------------------------------
class FanControlApp:
    def __init__(self, root):
        self.root = root
        self.settings = self._load_initial_settings()
        self.last_good_settings = core.copy_settings(self.settings)
        self.lang = self._resolve_language(self.settings)
        self.boost_local = False
        self.last_cmd_seq = 0
        self.cmd_sent_mono = 0.0
        self.cmd_ack_timeout = 6.0
        self._service_pid = None
        self.apply_job = None
        self._suppress = False
        self.history = deque(maxlen=400)
        self.events = queue.Queue()
        self.hotkey_listener = None
        self.hotkey_combo = self.settings["hotkey"]
        self.hotkey_error = None
        self.capture_mode = False
        self.status = None
        self.fresh = False
        self.tray_icon = None
        self.tray_available = False
        self._tray_hint_shown = False
        self._really_exit = False
        self._exiting = False
        self._last_tick = time.monotonic()
        self.last_temp = None
        self.last_gpu_temp = None
        self._tray_title_ts = 0.0
        self.page = "general"  # general | cpu | gpu
        self.fans = []
        self.curve_editor = None
        self.manual_cpu_var = tk.IntVar(value=self.settings["manual_cpu"])
        self.manual_gpu_var = tk.IntVar(value=self.settings["manual_gpu"])
        self._footer_state_text = self.t("eff_connecting")
        self._footer_state_color = AMBER

        self._build_window()
        self._build_ui()
        self._apply_settings_to_controls(self.settings, show_frame=True)
        self._start_hotkey(self.hotkey_combo)
        self._start_tray()
        self._update_footer()  # tray availability is known only after _start_tray()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        # Re-apply the window icon after the window is mapped: if the first map is delayed (the fan
        # artwork pre-computation on a cold start), the Windows 11 taskbar can otherwise keep
        # Tk's default feather icon instead of fan.ico.
        self.root.after(120, self._reapply_icon)
        self.root.after(900, self._reapply_icon)
        self.root.after(2500, self._reapply_icon)
        self.root.after(150, self.poll)
        self.root.after(16, self._tick)
        self.root.after(60, self._events_loop)

    # ------------------------------------------------------------------
    # Language helpers
    # ------------------------------------------------------------------
    def t(self, key, **kwargs):
        return tr(self.lang, key, **kwargs)

    def _resolve_language(self, settings):
        lang = (settings or {}).get("language", "auto")
        if lang in ("ru", "en"):
            return lang
        return detect_system_language()

    def fmt_num(self, value):
        try:
            n = int(round(float(value)))
        except Exception:
            return "—"
        return f"{n:,}".replace(",", " ") if self.lang == "ru" else f"{n:,}"

    def _set_language(self, lang):
        if lang not in ("ru", "en"):
            return
        if self.capture_mode:
            self._cancel_hotkey_capture()
        if lang == self._resolve_language(self.settings) and self.settings.get("language") == lang:
            return
        self.settings["language"] = lang
        self.last_good_settings["language"] = lang
        self.lang = lang
        self._rebuild_ui()
        self.apply_now()
        try:
            self._poll_once()
        except Exception:
            self._log_error()

    def _set_page(self, page):
        if page not in ("general", "cpu", "gpu") or page == self.page:
            return
        if self.capture_mode:
            self._cancel_hotkey_capture()
        self.page = page
        self._rebuild_ui()
        try:
            self._poll_once()
        except Exception:
            self._log_error()

    def _set_state_footer(self, text, color):
        self._footer_state_text = text
        self._footer_state_color = color
        if hasattr(self, "footer_left"):
            self.footer_left.configure(text=text, fg=color)

    def _rebuild_ui(self):
        """Recreate widgets (used on language or page change so every label updates in place)."""
        if self.apply_job is not None:
            try:
                self.root.after_cancel(self.apply_job)
            except Exception:
                pass
            self.apply_job = None
        try:
            self.main_frame.destroy()
        except Exception:
            pass
        self._build_ui()
        self._apply_settings_to_controls(self.settings, show_frame=True)
        self._set_boost(self.boost_local, send=False)
        self._update_tray_menu()
        self._last_tick = time.monotonic()

    # ------------------------------------------------------------------
    # Window / UI
    # ------------------------------------------------------------------
    def _build_window(self):
        r = self.root
        r.title("ASUS Fan Control")
        w, h = 1040, 780
        try:
            sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h - 42) // 2)
            r.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            r.geometry(f"{w}x{h}")
        r.minsize(w, h)
        r.maxsize(w, h)
        r.configure(bg=BG)
        try:
            r.iconbitmap(core.ICON_FILE)
            r.iconbitmap(default=core.ICON_FILE)
        except Exception:
            pass
        self.style = ttk.Style(r)
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self.style.configure("Fan.Horizontal.TScale", troughcolor=PANEL2, background=ACCENT,
                             darkcolor=ACCENT, lightcolor=ACCENT, bordercolor=PANEL3)
        self.style.map("Fan.Horizontal.TScale", background=[("active", ACCENT2)],
                       darkcolor=[("active", ACCENT2)], lightcolor=[("active", ACCENT2)])

    def _label(self, parent, text="", size=10, weight="normal", fg=TEXT, bg=BG, **kw):
        return tk.Label(parent, text=text, font=px_font(size, weight), fg=fg, bg=bg, **kw)

    def _card(self, parent, **kw):
        return tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, **kw)

    def _build_ui(self):
        self._suppress = True
        self.main_frame = tk.Frame(self.root, bg=BG, padx=18, pady=12)
        self.main_frame.pack(fill="both", expand=True)
        main = self.main_frame

        # ---------------- header ----------------
        header = tk.Frame(main, bg=BG, height=50)
        header.pack(fill="x")
        header.pack_propagate(False)
        left = tk.Frame(header, bg=BG)
        left.pack(side="left", anchor="w")
        self._label(left, "ASUS FAN CONTROL", 17, "bold", ACCENT, BG).pack(anchor="w")
        self._label(left, self.t("subtitle"), 8, "normal", MUTED, BG).pack(anchor="w")
        hright = tk.Frame(header, bg=BG)
        hright.pack(side="right", anchor="e")
        self.pill = tk.Label(hright, text=self.t("pill_connecting"), font=px_font(9, "bold"), fg=AMBER, bg=PANEL2,
                             padx=14, pady=6, highlightbackground=BORDER, highlightthickness=1)
        self.pill.pack(side="right", anchor="e", padx=(12, 0))
        self.lang_buttons = {}
        for code, label_key in (("en", "EN"), ("ru", "RU")):
            b = RoundButton(hright, label_key, command=lambda c=code: self._set_language(c),
                            width=40, height=28, radius=8, bg=BG, fill=PANEL2, hover=PANEL3, outline=BORDER,
                            text_color=MUTED, font=px_font(8, "bold"), selected_fill=ACCENT,
                            selected_text="#141414", selected_outline=ACCENT2)
            b.pack(side="right", padx=(8, 0), pady=4)
            b.set_selected(self.lang == code)
            self.lang_buttons[code] = b

        # ---------------- top-level page tabs: Overview | CPU | GPU ----------------
        ptabs = tk.Frame(main, bg=BG)
        ptabs.pack(fill="x", pady=(8, 0))
        page_defs = [("general", self.t("page_general")), ("cpu", self.t("page_cpu")), ("gpu", self.t("page_gpu"))]
        self.page_buttons = {}
        for i, (page, title) in enumerate(page_defs):
            ptabs.grid_columnconfigure(i, weight=1, uniform="ptabs")
            btn = RoundButton(ptabs, title, command=lambda p=page: self._set_page(p),
                              width=329, height=36, radius=10, bg=BG, fill=PANEL2, hover=PANEL3,
                              outline=BORDER, text_color=MUTED, font=px_font(10, "bold"),
                              selected_fill=ACCENT, selected_text="#141414", selected_outline=ACCENT2)
            btn.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            btn.set_selected(self.page == page)
            self.page_buttons[page] = btn

        # reset per-page widget references (old page widgets were destroyed in _rebuild_ui)
        self.fans = []
        self.fan_cpu = None
        self.fan_gpu = None
        self.curve_editor = None
        self.tab_buttons = {}
        self.frames = {}
        self.preset_buttons = {}
        self.curve_summary = None
        self.overview_cpu_lbl = self.overview_gpu_lbl = None
        self.overview_cpu_prof = self.overview_gpu_prof = None
        self.temp_value = self.temp_bar = None
        self.gpu_temp_value = self.gpu_temp_bar = None
        self.auto_info = None
        self.link_switch = self.manual_link_switch = self.link_state_lbl = None
        self.manual_cpu_lbl = self.manual_gpu_lbl = self.manual_note = None
        self.fan_main = None
        self.main_rpm_lbl = self.main_sub_lbl = None

        content = tk.Frame(main, bg=BG)
        content.pack(fill="x", pady=(10, 0))
        if self.page == "general":
            self._build_general_page(content)
        else:
            self._build_fan_page(content, self.page)

        # ---------------- footer: effective state (left) + tray hint (right) ----------------
        footer = tk.Frame(main, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        self.footer_left = self._label(footer, self._footer_state_text, 8, "bold", self._footer_state_color, BG)
        self.footer_left.pack(side="left")
        self.footer_right = self._label(footer, "", 8, "normal", DIM, BG)
        self.footer_right.pack(side="right")
        self._suppress = False
        self._update_footer()

    def _build_general_page(self, parent):
        # ---------------- hero: temp blocks | two fans | boost ----------------
        hero = tk.Frame(parent, bg=BG, height=310)
        hero.pack(fill="x")
        hero.grid_propagate(False)
        hero.grid_rowconfigure(0, weight=1)
        hero.grid_columnconfigure(1, weight=1)
        self._build_temp_card(hero)
        self._build_fans(hero)
        self._build_boost_card(hero)

        # ---------------- mode tabs ----------------
        tabs = tk.Frame(parent, bg=BG)
        tabs.pack(fill="x", pady=(12, 0))
        tab_defs = [
            (core.MODE_CURVE, self.t("tab_curve")),
            (core.MODE_AUTO, self.t("tab_auto")),
            (core.MODE_MANUAL, self.t("tab_manual")),
        ]
        self.tab_buttons = {}
        for i, (mode, title) in enumerate(tab_defs):
            tabs.grid_columnconfigure(i, weight=1, uniform="tabs")
            btn = RoundButton(tabs, title, command=lambda m=mode: self.on_mode_click(m),
                              width=329, height=38, radius=10, bg=BG, fill=PANEL2, hover=PANEL3,
                              outline=BORDER, text_color=MUTED, font=px_font(10, "bold"),
                              selected_fill=ACCENT, selected_text="#141414", selected_outline=ACCENT2)
            btn.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))
            self.tab_buttons[mode] = btn

        # ---------------- settings panel ----------------
        self.settings_wrap = self._card(parent, height=250)
        self.settings_wrap.pack(fill="x", pady=(8, 0))
        self.settings_wrap.pack_propagate(False)
        self.frames = {
            core.MODE_CURVE: self._build_general_curve_frame(),
            core.MODE_AUTO: self._build_auto_frame(),
            core.MODE_MANUAL: self._build_manual_frame(),
        }
        for frame in self.frames.values():
            frame.place(relx=0, rely=0, relwidth=1, relheight=1)

    def _build_fan_page(self, parent, component):
        """CPU or GPU page: big temperature block, single animated fan, BOOST card and its curve editor."""
        is_cpu = component == "cpu"
        accent = CYAN if is_cpu else ACCENT
        hero = tk.Frame(parent, bg=BG, height=310)
        hero.pack(fill="x")
        hero.grid_propagate(False)
        hero.grid_rowconfigure(0, weight=1)
        hero.grid_columnconfigure(1, weight=1)

        # big temperature block (caption + value + bar only)
        card = self._card(hero, width=206)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_propagate(False)
        cap_key = "temp_caption" if is_cpu else "temp_gpu_caption"
        self._label(card, self.t(cap_key), 9, "bold", accent, PANEL).pack(anchor="w", padx=14, pady=(14, 0))
        self.temp_value = self._label(card, "—°C", 52, "bold", TEXT, PANEL)
        self.temp_value.pack(anchor="w", padx=12, pady=(16, 0))
        self.temp_bar = tk.Canvas(card, width=176, height=10, bg=PANEL, highlightthickness=0, bd=0)
        self.temp_bar.pack(side="bottom", anchor="w", padx=14, pady=(0, 18))

        # single animated fan, centered
        center = tk.Frame(hero, bg=BG)
        center.grid(row=0, column=1, sticky="nsew", padx=12)
        center.grid_columnconfigure(0, weight=1)
        self.fan_cpu, self.main_rpm_lbl, self.main_sub_lbl, _name_lbl = self._fan_unit(center, 0, "CPU" if is_cpu else "GPU", accent)
        self.fan_gpu = None
        self.fan_main = self.fan_cpu
        self.main_component = component
        self.fans = [self.fan_cpu]

        # BOOST card
        self._build_boost_card(hero)

        # profile editor panel
        self.settings_wrap = self._card(parent, height=250)
        self.settings_wrap.pack(fill="x", pady=(8, 0))
        self.settings_wrap.pack_propagate(False)
        frame = self._build_fan_profile_frame(component)
        frame.place(relx=0, rely=0, relwidth=1, relheight=1)

    def _make_preset_buttons(self, parent, command):
        self.preset_buttons = {}
        widths = {"quiet": 74, "balanced": 88, "turbo": 74, "protect": 118}
        for key, _title, _curve in core.CURVE_PRESETS:
            btn = RoundButton(parent, self.t("preset_" + key), command=lambda k=key: command(k),
                              width=widths.get(key, 86), height=27, radius=8, bg=PANEL, fill=PANEL2, hover=PANEL3,
                              outline=BORDER, text_color=MUTED, font=px_font(9, "bold"), selected_fill="#2c1d11",
                              selected_text=ACCENT2, selected_outline=ACCENT)
            btn.pack(side="left", padx=(0, 6))
            self.preset_buttons[key] = btn

    def _build_general_curve_frame(self):
        f = tk.Frame(self.settings_wrap, bg=PANEL)
        top = tk.Frame(f, bg=PANEL)
        top.pack(fill="x", padx=14, pady=(10, 2))
        self._label(top, self.t("profile_label"), 8, "bold", MUTED, PANEL).pack(side="left", padx=(0, 8))
        self._make_preset_buttons(top, self._apply_preset)

        body = tk.Frame(f, bg=PANEL)
        body.pack(fill="x", padx=14, pady=(10, 0))
        body.grid_columnconfigure(0, weight=1, uniform="ov")
        body.grid_columnconfigure(1, weight=1, uniform="ov")
        for col, comp, color in ((0, "cpu", CYAN), (1, "gpu", ACCENT)):
            card = tk.Frame(body, bg=PANEL2, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 10, 0))
            inner = tk.Frame(card, bg=PANEL2)
            inner.pack(fill="x", padx=14, pady=11)
            self._label(inner, comp.upper(), 10, "bold", color, PANEL2).pack(anchor="w")
            val = self._label(inner, "—", 17, "bold", TEXT, PANEL2)
            val.pack(anchor="w", pady=(2, 0))
            prof = self._label(inner, "", 8, "normal", MUTED, PANEL2)
            prof.pack(anchor="w", pady=(2, 0))
            if comp == "cpu":
                self.overview_cpu_lbl, self.overview_cpu_prof = val, prof
            else:
                self.overview_gpu_lbl, self.overview_gpu_prof = val, prof

        link_row = tk.Frame(f, bg=PANEL)
        link_row.pack(fill="x", padx=14, pady=(10, 0))
        self._label(link_row, self.t("link_label"), 9, "bold", TEXT, PANEL).pack(side="left")
        self.link_switch = ToggleSwitch(link_row, value=bool(self.settings.get("link_fans")),
                                        command=self._on_link_toggle, bg=PANEL)
        self.link_switch.pack(side="left", padx=(10, 8))
        self.link_state_lbl = self._label(link_row, "", 8, "normal", MUTED, PANEL)
        self.link_state_lbl.pack(side="left")
        self._label(f, self.t("curve_hint_general"), 8, "normal", DIM, PANEL, justify="left").pack(anchor="w", padx=14, pady=(7, 0))
        return f

    def _build_fan_profile_frame(self, component):
        f = tk.Frame(self.settings_wrap, bg=PANEL)
        top = tk.Frame(f, bg=PANEL)
        top.pack(fill="x", padx=14, pady=(10, 2))
        accent = CYAN if component == "cpu" else ACCENT
        self._label(top, self.t("profile_label") + " " + component.upper(), 8, "bold", accent, PANEL).pack(side="left", padx=(0, 8))
        self._make_preset_buttons(top, self._apply_preset)
        self.curve_summary = self._label(top, "", 9, "bold", accent, PANEL)
        self.curve_summary.pack(side="right")
        self.curve_editor = CurveEditor(f, width=974, height=190, on_change=self._on_curve_drag,
                                        on_release=self._on_curve_release, lang=self.lang)
        self.curve_editor.pack(padx=14, pady=(2, 8))
        return f

    def _temp_block(self, parent, caption_key, caption_color, pady=(0, 0)):
        """Compact temperature block: caption + big value + severity bar (no extra text)."""
        card = self._card(parent, height=149)
        card.pack(fill="x", pady=pady)
        card.pack_propagate(False)
        self._label(card, self.t(caption_key), 8, "bold", caption_color, PANEL).pack(anchor="w", padx=14, pady=(12, 0))
        value = self._label(card, "—°C", 40, "bold", TEXT, PANEL)
        value.pack(anchor="w", padx=12, pady=(2, 0))
        bar = tk.Canvas(card, width=176, height=10, bg=PANEL, highlightthickness=0, bd=0)
        bar.pack(side="bottom", anchor="w", padx=14, pady=(0, 12))
        return value, bar

    def _build_temp_card(self, parent):
        wrap = tk.Frame(parent, bg=BG, width=206, height=310)
        wrap.grid(row=0, column=0, sticky="nsew")
        wrap.grid_propagate(False)
        wrap.pack_propagate(False)
        self.temp_value, self.temp_bar = self._temp_block(wrap, "temp_caption", CYAN)
        self.gpu_temp_value, self.gpu_temp_bar = self._temp_block(wrap, "temp_gpu_caption", ACCENT, pady=(12, 0))

    def _build_fans(self, parent):
        fans = tk.Frame(parent, bg=BG)
        fans.grid(row=0, column=1, sticky="nsew", padx=12)
        for col in range(2):
            fans.grid_columnconfigure(col, weight=1, uniform="fans")
        self.fan_cpu, self.cpu_rpm_lbl, self.cpu_sub_lbl, self.cpu_name_lbl = self._fan_unit(fans, 0, "CPU", CYAN)
        self.fan_gpu, self.gpu_rpm_lbl, self.gpu_sub_lbl, self.gpu_name_lbl = self._fan_unit(fans, 1, "GPU", ACCENT)
        self.fans = [self.fan_cpu, self.fan_gpu]

    def _fan_unit(self, parent, col, name, accent):
        unit = tk.Frame(parent, bg=BG)
        unit.grid(row=0, column=col, sticky="n")
        canvas = FanCanvas(unit, size=240, accent=accent, bg=BG)
        canvas.pack()
        name_lbl = self._label(unit, name, 9, "bold", accent, BG)
        name_lbl.pack(pady=(2, 0))
        rpm_lbl = self._label(unit, "—", 21, "bold", TEXT, BG)
        rpm_lbl.pack(pady=(0, 0))
        sub_lbl = self._label(unit, self.t("rpm_waiting"), 8, "normal", MUTED, BG)
        sub_lbl.pack()
        return canvas, rpm_lbl, sub_lbl, name_lbl

    def _build_boost_card(self, parent):
        card = self._card(parent, width=206)
        card.grid(row=0, column=2, sticky="nsew")
        card.grid_propagate(False)
        self._label(card, self.t("boost_caption"), 8, "bold", MUTED, PANEL).pack(anchor="w", padx=14, pady=(12, 0))
        boost_text = self.t("boost_text_on") if self.boost_local else self.t("boost_text_off")
        self.boost_btn = RoundButton(card, boost_text, command=self.toggle_boost, width=176, height=72, radius=16,
                                     bg=PANEL, fill="#1a2434", hover="#24344a", outline="#5a3a24",
                                     text_color=ACCENT2, font=px_font(17, "bold"), selected_fill="#ff5a22",
                                     selected_text="#ffffff", selected_outline="#ffb27a", icon="bolt")
        self.boost_btn.pack(padx=14, pady=(8, 4))
        self.boost_sub = self._label(card, self.t("boost_sub_off"), 8, "normal", MUTED, PANEL)
        self.boost_sub.pack(anchor="w", padx=15, pady=(0, 0))
        tk.Frame(card, bg=BORDER, height=1).pack(fill="x", padx=14, pady=(10, 8))
        self._label(card, self.t("hotkey_caption"), 8, "bold", MUTED, PANEL).pack(anchor="w", padx=14)
        self.hotkey_btn = RoundButton(card, self.settings["hotkey"], command=self._begin_hotkey_capture,
                                      width=176, height=34, radius=9, bg=PANEL, fill=PANEL2, hover=PANEL3,
                                      outline=BORDER, text_color=ACCENT2, font=px_font(10, "bold"))
        self.hotkey_btn.pack(padx=14, pady=(5, 1))
        self.hotkey_status = self._label(card, self.t("hotkey_checking"), 8, "normal", MUTED, PANEL, wraplength=178, justify="left")
        self.hotkey_status.pack(anchor="w", padx=15)
        self.hotkey_hint = self._label(card, self.t("hotkey_hint_default"), 8, "normal", DIM, PANEL,
                                       wraplength=178, justify="left")
        self.hotkey_hint.pack(side="bottom", anchor="w", padx=15, pady=10)

    # ---------------- settings frames (general page) ----------------
    def _build_auto_frame(self):
        f = tk.Frame(self.settings_wrap, bg=PANEL)
        self._label(f, self.t("auto_title"), 11, "bold", TEXT, PANEL).pack(anchor="w", padx=16, pady=(18, 6))
        self._label(f, self.t("auto_body"), 9, "normal", MUTED, PANEL, justify="left").pack(anchor="w", padx=16)
        self.auto_info = self._label(f, "", 9, "bold", GREEN, PANEL)
        self.auto_info.pack(anchor="w", padx=16, pady=(12, 0))
        return f

    def _build_manual_frame(self):
        f = tk.Frame(self.settings_wrap, bg=PANEL)
        self._label(f, self.t("manual_title"), 11, "bold", TEXT, PANEL).pack(anchor="w", padx=16, pady=(14, 2))

        row_cpu = tk.Frame(f, bg=PANEL)
        row_cpu.pack(fill="x", padx=16, pady=(4, 0))
        self._label(row_cpu, "CPU", 9, "bold", CYAN, PANEL, width=4, anchor="w").pack(side="left")
        ttk.Scale(row_cpu, from_=core.MIN_MANUAL_PCT, to=100, orient="horizontal", variable=self.manual_cpu_var,
                  length=720, style="Fan.Horizontal.TScale", command=lambda v: self._on_scale("cpu")).pack(side="left", padx=(4, 10), pady=4)
        self.manual_cpu_lbl = self._label(row_cpu, f"{self.settings['manual_cpu']}%", 13, "bold", TEXT, PANEL, width=5, anchor="e")
        self.manual_cpu_lbl.pack(side="left")

        row_gpu = tk.Frame(f, bg=PANEL)
        row_gpu.pack(fill="x", padx=16, pady=(2, 0))
        self._label(row_gpu, "GPU", 9, "bold", ACCENT, PANEL, width=4, anchor="w").pack(side="left")
        ttk.Scale(row_gpu, from_=core.MIN_MANUAL_PCT, to=100, orient="horizontal", variable=self.manual_gpu_var,
                  length=720, style="Fan.Horizontal.TScale", command=lambda v: self._on_scale("gpu")).pack(side="left", padx=(4, 10), pady=4)
        self.manual_gpu_lbl = self._label(row_gpu, f"{self.settings['manual_gpu']}%", 13, "bold", TEXT, PANEL, width=5, anchor="e")
        self.manual_gpu_lbl.pack(side="left")

        bottom = tk.Frame(f, bg=PANEL)
        bottom.pack(fill="x", padx=16, pady=(6, 0))
        self._label(bottom, self.t("link_label"), 9, "normal", TEXT, PANEL).pack(side="left")
        self.manual_link_switch = ToggleSwitch(bottom, value=bool(self.settings.get("link_fans")),
                                               command=self._on_link_toggle, bg=PANEL)
        self.manual_link_switch.pack(side="left", padx=(10, 0))
        self.manual_note = self._label(bottom, "", 9, "bold", MUTED, PANEL)
        self.manual_note.pack(side="right")
        return f

    # ------------------------------------------------------------------
    # Settings helpers
    # ------------------------------------------------------------------
    def _load_initial_settings(self):
        st = core.read_json(core.STATUS_FILE, None)
        if isinstance(st, dict) and time.time() - st.get("ts", 0) <= 5 and isinstance(st.get("settings"), dict):
            return core.sanitize_settings(st["settings"])
        return core.sanitize_settings(core.read_json(core.CONFIG_FILE, {}))

    def _send_state(self, settings=None, boost=None):
        seq = time.time_ns()
        payload = {"seq": seq, "boost": self.boost_local if boost is None else bool(boost)}
        if settings is not None:
            payload["settings"] = core.copy_settings(settings)
        ok = core.atomic_write_json(core.COMMAND_FILE, payload, sync=False)
        if ok:
            self.last_cmd_seq = seq
            self.cmd_sent_mono = time.monotonic()
        return ok

    def _apply_settings_to_controls(self, s, show_frame=False):
        new_lang = self._resolve_language(s)
        if new_lang != self.lang and hasattr(self, "main_frame"):
            # language changed externally (CLI / config): rebuild all widgets in the new language
            self.lang = new_lang
            self._rebuild_ui()
            return
        self._suppress = True
        try:
            mc, mg = int(s["manual_cpu"]), int(s["manual_gpu"])
            if s.get("link_fans"):
                # Linked fans always share the higher PWM demand.
                mc = mg = max(mc, mg)
            self.manual_cpu_var.set(mc)
            self.manual_gpu_var.set(mg)
            if getattr(self, "manual_cpu_lbl", None) is not None:
                self.manual_cpu_lbl.configure(text=f"{mc}%")
                self.manual_gpu_lbl.configure(text=f"{mg}%")
                self.manual_note.configure(text=self.t("manual_note", hi=s["safety_high"], lo=s["safety_low"]))
            if self.page in ("cpu", "gpu") and self.curve_editor is not None:
                self.curve_editor.set_curve(s["curve_" + self.page])
                self.curve_editor.safety_high = s["safety_high"]
            self._update_link_widgets()
            self._update_preset_selection()
            self._update_curve_summary()
        finally:
            self._suppress = False
        if self.page == "general" and getattr(self, "tab_buttons", None):
            self._update_tab_buttons(s["mode"])
            if show_frame:
                self._show_mode_frame(s["mode"])
        if s.get("hotkey") and s["hotkey"] != self.hotkey_combo and not self.capture_mode:
            self._start_hotkey(s["hotkey"])
        self._update_footer()
        self._update_hotkey_views()

    def _update_tab_buttons(self, mode):
        for m, btn in getattr(self, "tab_buttons", {}).items():
            btn.set_selected(m == mode)

    def _show_mode_frame(self, mode):
        for m, frame in self.frames.items():
            if m == mode:
                frame.tkraise()

    def _profile_name(self, curve):
        c = core.sanitize_curve(curve)
        for key, _title, preset_curve in core.CURVE_PRESETS:
            if c == core.sanitize_curve(preset_curve):
                return self.t("preset_" + key)
        return self.t("profile_custom")

    def _update_preset_selection(self):
        if not getattr(self, "preset_buttons", None):
            return
        if self.page == "general":
            c1 = core.sanitize_curve(self.settings["curve_cpu"])
            c2 = core.sanitize_curve(self.settings["curve_gpu"])
            for key, _title, preset_curve in core.CURVE_PRESETS:
                pc = core.sanitize_curve(preset_curve)
                self.preset_buttons[key].set_selected(c1 == pc and c2 == pc)
        else:
            curve = core.sanitize_curve(self.settings["curve_" + self.page])
            for key, _title, preset_curve in core.CURVE_PRESETS:
                self.preset_buttons[key].set_selected(curve == core.sanitize_curve(preset_curve))

    def _component_temp(self, comp):
        return self.last_temp if comp == "cpu" else self.last_gpu_temp

    def _update_curve_summary(self):
        if self.page == "general":
            for comp, lbl, prof in (("cpu", self.overview_cpu_lbl, self.overview_cpu_prof),
                                    ("gpu", self.overview_gpu_lbl, self.overview_gpu_prof)):
                if lbl is None:
                    continue
                curve = self.settings["curve_" + comp]
                temp = self._component_temp(comp)
                if isinstance(temp, (int, float)):
                    pct = int(round(core.curve_eval(curve, temp)))
                    pct = max(core.CURVE_PCT_MIN, min(core.CURVE_PCT_MAX, pct))
                    lbl.configure(text=self.t("overview_value", t=int(temp), p=pct))
                else:
                    lbl.configure(text=self.t("overview_no_temp"))
                prof.configure(text=self.t("overview_profile", name=self._profile_name(curve)))
            return
        comp = self.page
        curve = self.settings["curve_" + comp]
        temp = self._component_temp(comp)
        if self.curve_summary is not None:
            if isinstance(temp, (int, float)):
                pct = int(round(core.curve_eval(curve, temp)))
                pct = max(core.CURVE_PCT_MIN, min(core.CURVE_PCT_MAX, pct))
                key = "curve_summary" if comp == "cpu" else "curve_summary_gpu"
                self.curve_summary.configure(text=self.t(key, t=int(temp), p=pct))
            else:
                self.curve_summary.configure(text=self.t("curve_waiting"))
        if self.curve_editor is not None:
            self.curve_editor.set_live(temp, self.boost_local, self.settings["safety_high"])

    def _update_footer(self):
        if hasattr(self, "footer_right"):
            self.footer_right.configure(text=(self.t("footer_tray") if self.tray_available else self.t("footer_notray")))
        if hasattr(self, "footer_left"):
            self.footer_left.configure(text=self._footer_state_text, fg=self._footer_state_color)

    def _collect_settings(self):
        raw = core.copy_settings(self.last_good_settings)
        raw.update({"mode": self.settings["mode"],
                    "manual_cpu": self.manual_cpu_var.get(),
                    "manual_gpu": self.manual_gpu_var.get(),
                    "link_fans": bool(self.settings.get("link_fans", False)),
                    "hotkey": self.settings.get("hotkey", core.DEFAULT_HOTKEY),
                    "language": self.settings.get("language", "auto"),
                    "curve_cpu": [list(p) for p in self.settings["curve_cpu"]],
                    "curve_gpu": [list(p) for p in self.settings["curve_gpu"]]})
        return core.sanitize_settings(raw, self.last_good_settings)

    def _schedule_apply(self, delay_ms=300):
        if self.apply_job is not None:
            try:
                self.root.after_cancel(self.apply_job)
            except Exception:
                pass
        self.apply_job = self.root.after(delay_ms, self.apply_now)

    def apply_now(self):
        self.apply_job = None
        new = self._collect_settings()
        self.settings = new
        self.last_good_settings = core.copy_settings(new)
        self._apply_settings_to_controls(new, show_frame=True)
        self._send_state(settings=new)

    def on_mode_click(self, mode):
        if self.settings["mode"] == mode:
            return
        self.settings["mode"] = mode
        self.apply_now()

    def _apply_preset(self, key):
        preset = next((p for p in core.CURVE_PRESETS if p[0] == key), None)
        if not preset:
            return
        if self.page == "general":
            self.settings["curve_cpu"] = [row[:] for row in preset[2]]
            self.settings["curve_gpu"] = [row[:] for row in preset[2]]
        else:
            self.settings["curve_" + self.page] = [row[:] for row in preset[2]]
        self.settings["mode"] = core.MODE_CURVE
        self.apply_now()

    def _on_scale(self, which):
        if self._suppress:
            return
        if self.settings.get("link_fans"):
            # Linked fans: moving one slider moves the other one too.
            val = self.manual_cpu_var.get() if which == "cpu" else self.manual_gpu_var.get()
            other = self.manual_gpu_var if which == "cpu" else self.manual_cpu_var
            if other.get() != val:
                self._suppress = True
                try:
                    other.set(val)
                finally:
                    self._suppress = False
        self.manual_cpu_lbl.configure(text=f"{self.manual_cpu_var.get()}%")
        self.manual_gpu_lbl.configure(text=f"{self.manual_gpu_var.get()}%")
        self._schedule_apply()

    def _on_link_toggle(self, value):
        if self._suppress:
            return
        value = bool(value)
        self.settings["link_fans"] = value
        self.last_good_settings["link_fans"] = value
        if value:
            top = max(self.manual_cpu_var.get(), self.manual_gpu_var.get())
            self._suppress = True
            try:
                self.manual_cpu_var.set(top)
                self.manual_gpu_var.set(top)
            finally:
                self._suppress = False
            if getattr(self, "manual_cpu_lbl", None) is not None:
                self.manual_cpu_lbl.configure(text=f"{top}%")
                self.manual_gpu_lbl.configure(text=f"{top}%")
        self._update_link_widgets()
        self.apply_now()

    def _update_link_widgets(self):
        val = bool(self.settings.get("link_fans", False))
        for sw in (getattr(self, "link_switch", None), getattr(self, "manual_link_switch", None)):
            if sw is not None:
                sw.set_value(val)
        lbl = getattr(self, "link_state_lbl", None)
        if lbl is not None:
            lbl.configure(text=self.t("link_on_hint" if val else "link_off_hint"), fg=(GREEN if val else MUTED))

    def _on_curve_drag(self, curve, final):
        if self._suppress:
            return
        comp = self.page if self.page in ("cpu", "gpu") else "cpu"
        self.settings["curve_" + comp] = [list(p) for p in curve]
        self.last_good_settings["curve_" + comp] = [list(p) for p in curve]
        self.settings["mode"] = core.MODE_CURVE  # editing a fan profile switches to Curve mode
        self._update_preset_selection()
        self._update_curve_summary()
        if final:
            if self.apply_job is not None:
                try:
                    self.root.after_cancel(self.apply_job)
                except Exception:
                    pass
                self.apply_job = None
            self.apply_now()
        else:
            self._schedule_apply(260)

    def _on_curve_release(self, curve):
        self._on_curve_drag(curve, True)

    # ------------------------------------------------------------------
    # BOOST
    # ------------------------------------------------------------------
    def toggle_boost(self):
        self._set_boost(not self.boost_local, send=True)

    def _set_boost(self, value, send=True):
        value = bool(value)
        self.boost_local = value
        self.boost_btn.set_selected(value)
        self.boost_btn.set_text(self.t("boost_text_on") if value else self.t("boost_text_off"))
        self.boost_sub.configure(text=(self.t("boost_sub_on") if value else self.t("boost_sub_off")),
                                 fg=(ACCENT2 if value else MUTED))
        self._update_curve_summary()
        if send:
            self._send_state(settings=self.settings, boost=value)
        if self.tray_icon is not None:
            try:
                self.tray_icon.update_menu()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Hotkey
    # ------------------------------------------------------------------
    def _stop_hotkey(self):
        if self.hotkey_listener is not None:
            try:
                self.hotkey_listener.stop()
            except Exception:
                pass
            self.hotkey_listener = None

    def _start_hotkey(self, combo):
        self._stop_hotkey()
        listener = HotkeyListener(combo, self.events)
        listener.start()
        listener.ready.wait(1.2)
        self.hotkey_combo = combo
        self.hotkey_listener = listener
        if listener.registered:
            self.hotkey_error = None
        else:
            self.hotkey_error = listener.error if listener.error is not None else "not_started"
        self._update_hotkey_views()

    def _update_hotkey_views(self):
        btn = getattr(self, "hotkey_btn", None)
        if btn is None:
            return
        if self.capture_mode:
            btn.set_text(self.t("hotkey_capture_button"))
            self.hotkey_status.configure(text=self.t("hotkey_capture_esc"), fg=AMBER)
        else:
            btn.set_text(self.hotkey_combo or "—")
            if self.hotkey_listener is not None and self.hotkey_listener.registered:
                self.hotkey_status.configure(text=self.t("hotkey_active"), fg=GREEN)
            else:
                msg = hotkey_error_text(self.hotkey_error, self.lang)
                self.hotkey_status.configure(text=self.t("hotkey_error_prefix", msg=msg), fg=RED)
        self._update_footer()

    def _begin_hotkey_capture(self):
        if self.capture_mode:
            self._cancel_hotkey_capture()
            return
        self.capture_mode = True
        self._stop_hotkey()
        self._update_hotkey_views()
        self.hotkey_hint.configure(text=self.t("hotkey_hint_capture"), fg=AMBER)
        try:
            self.root.lift()
            self.root.focus_force()
            self.root.grab_set()
        except Exception:
            pass
        self.root.bind("<KeyPress>", self._on_hotkey_key)

    def _end_capture_common(self):
        self.capture_mode = False
        try:
            self.root.unbind("<KeyPress>")
            self.root.grab_release()
        except Exception:
            pass
        self.hotkey_hint.configure(text=self.t("hotkey_hint_default"), fg=DIM)

    def _cancel_hotkey_capture(self):
        if not self.capture_mode:
            return
        self._end_capture_common()
        self._start_hotkey(self.hotkey_combo)

    @staticmethod
    def _read_modifier_keys():
        """Return (ctrl, alt, shift, win) for the physical keyboard state."""
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        gks = u32.GetKeyState
        gks.argtypes = [ctypes.c_int]
        gks.restype = ctypes.c_short
        ctrl = bool(gks(0x11) & 0x8000)
        alt = bool(gks(0x12) & 0x8000)
        shift = bool(gks(0x10) & 0x8000)
        win = bool((gks(0x5B) & 0x8000) or (gks(0x5C) & 0x8000))
        return ctrl, alt, shift, win

    def _on_hotkey_key(self, event):
        if not self.capture_mode:
            return "break"
        ks = event.keysym
        if ks == "Escape":
            self._cancel_hotkey_capture()
            return "break"
        if ks in ("Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R",
                  "Win_L", "Win_R", "Super_L", "Super_R", "Meta_L", "Meta_R", "Caps_Lock"):
            return "break"
        key = None
        if len(ks) == 1 and ks.isalnum():
            key = ks.upper()
        elif ks in core.KEYSYM_TO_KEY:
            key = core.KEYSYM_TO_KEY[ks]
        elif ks.upper() in core.KEY_TO_VK:
            key = ks.upper()
        if key is None or key not in core.KEY_TO_VK:
            self.hotkey_hint.configure(text=self.t("hotkey_hint_unsupported"), fg=RED)
            return "break"
        ctrl, alt, shift, win = self._read_modifier_keys()
        parts = []
        mods = 0
        if ctrl:
            mods |= core.MOD_CONTROL
            parts.append("Ctrl")
        if alt:
            mods |= core.MOD_ALT
            parts.append("Alt")
        if shift:
            mods |= core.MOD_SHIFT
            parts.append("Shift")
        if win:
            mods |= core.MOD_WIN
            parts.append("Win")
        parts.append(key)
        combo = "+".join(parts)
        parsed = core.parse_hotkey(combo)
        if not parsed:
            self.hotkey_hint.configure(text=self.t("hotkey_hint_modifier"), fg=AMBER)
            return "break"
        if parsed["combo"] in ("Ctrl+Alt+Delete",):
            self.hotkey_hint.configure(text=self.t("hotkey_hint_reserved"), fg=RED)
            return "break"
        # try to register the new combo while the old listener is paused
        listener = HotkeyListener(parsed["combo"], self.events)
        listener.start()
        listener.ready.wait(1.2)
        if listener.registered:
            ok = True
            err = None
        else:
            ok = False
            err = listener.error
            listener.stop()
        self._end_capture_common()
        if ok:
            self.hotkey_listener = listener
            self.hotkey_combo = parsed["combo"]
            self.hotkey_error = None
            self.settings["hotkey"] = parsed["combo"]
            self.last_good_settings["hotkey"] = parsed["combo"]
            self._update_hotkey_views()
            self._send_state(settings=self.settings, boost=self.boost_local)
        else:
            msg = self.t("hotkey_hint_failed", msg=hotkey_error_text(err, self.lang))
            self._start_hotkey(self.hotkey_combo)
            self.hotkey_hint.configure(text=msg, fg=RED)
        return "break"

    # ------------------------------------------------------------------
    # Tray icon (pystray, optional)
    # ------------------------------------------------------------------
    def _start_tray(self):
        try:
            import pystray
            from PIL import Image
            img = Image.open(core.ICON_FILE).convert("RGBA")
            img = img.resize((64, 64), Image.Resampling.LANCZOS)
            self._pystray = pystray
            menu = self._make_tray_menu()
            icon = pystray.Icon("AsusFanControl", img, "ASUS Fan Control", menu)

            def _run():
                try:
                    icon.run()
                except Exception as exc:  # noqa: BLE001
                    self._tray_run_error = str(exc)

            self.tray_icon = icon
            self.tray_available = True
            threading.Thread(target=_run, daemon=True, name="tray").start()
        except Exception as exc:  # noqa: BLE001
            self.tray_icon = None
            self.tray_available = False
            self._tray_error = str(exc)

    def _make_tray_menu(self):
        pystray = self._pystray
        return pystray.Menu(
            pystray.MenuItem(self.t("tray_open"), lambda icon, item: self.events.put(("show",)), default=True),
            pystray.MenuItem(lambda item: (self.t("tray_boost_on") if self.boost_local else self.t("tray_boost_off")),
                             lambda icon, item: self.events.put(("toggle_boost",)),
                             checked=lambda item: self.boost_local),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(self.t("tray_exit"), lambda icon, item: self.events.put(("exit",))),
        )

    def _update_tray_menu(self):
        if self.tray_icon is None or not hasattr(self, "_pystray"):
            return
        try:
            self.tray_icon.menu = self._make_tray_menu()
            self.tray_icon.update_menu()
        except Exception:
            pass

    def _events_loop(self):
        try:
            while True:
                try:
                    ev = self.events.get_nowait()
                except queue.Empty:
                    break
                kind = ev[0]
                if kind == "hotkey":
                    if not self.capture_mode:
                        self.toggle_boost()
                elif kind == "toggle_boost":
                    self.toggle_boost()
                elif kind == "show":
                    self._show_window()
                elif kind == "exit":
                    self.exit_app()
                    return
        except Exception:
            self._log_error()
        if not self._exiting:
            self.root.after(60, self._events_loop)

    def _reapply_icon(self):
        try:
            self.root.iconbitmap(core.ICON_FILE)
            self.root.iconbitmap(default=core.ICON_FILE)
        except Exception:
            pass

    def _show_window(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            self.root.after(80, self._reapply_icon)
            self._last_tick = time.monotonic()
        except Exception:
            pass

    def _on_close(self):
        if self.tray_available and self.tray_icon is not None and not self._really_exit:
            self.root.withdraw()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                try:
                    self.tray_icon.notify(self.t("tray_notify"), "ASUS Fan Control")
                except Exception:
                    pass
        else:
            self.exit_app()

    def exit_app(self):
        if self._exiting:
            return
        self._exiting = True
        self._stop_hotkey()
        try:
            if self.tray_icon is not None:
                self.tray_icon.stop()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Animation tick
    # ------------------------------------------------------------------
    def _tick(self):
        if self._exiting:
            return
        now = time.monotonic()
        # Do not waste CPU (and compete with the desktop compositor) while hidden in tray/minimized.
        try:
            visible = (self.root.state() == "normal") and bool(self.root.winfo_viewable())
        except Exception:
            visible = False
        if not visible:
            self._last_tick = now
            self._tick_job = self.root.after(250, self._tick)
            return
        dt = now - self._last_tick
        self._last_tick = now
        try:
            for fan in getattr(self, "fans", []):
                if fan is not None:
                    fan.set_boost(self.boost_local)
                    fan.animate(dt)
        except Exception:
            self._log_error()
        self._tick_job = self.root.after(16, self._tick)

    # ------------------------------------------------------------------
    # Status polling / rendering
    # ------------------------------------------------------------------
    def _log_error(self):
        try:
            os.makedirs(core.DATA_DIR, exist_ok=True)
            with open(os.path.join(core.DATA_DIR, "gui_error.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")
        except Exception:
            pass

    def poll(self):
        try:
            self._poll_once()
        except Exception:
            self._log_error()
        if not self._exiting:
            self.root.after(500, self.poll)

    def _poll_once(self):
        st = core.read_json(core.STATUS_FILE, None)
        now = time.time()
        fresh = isinstance(st, dict) and (now - float(st.get("ts", 0) or 0) <= 6.0)
        self.status = st if isinstance(st, dict) else None
        self.fresh = fresh
        mono = time.monotonic()

        if fresh:
            # ---- settings / BOOST sync ----
            st_settings = core.sanitize_settings(st.get("settings", {}), self.last_good_settings)
            try:
                st_seq = int(st.get("cmd_seq") or 0)
            except (TypeError, ValueError):
                st_seq = 0
            if st.get("pid") != self._service_pid:
                # Service was (re)started: its command counter starts from 0 and BOOST resets to OFF.
                self._service_pid = st.get("pid")
                self.last_cmd_seq = 0
            # A command sent by this window stays "in flight" until the service reports applying it
            # (status.cmd_seq >= our seq). While in flight we ignore older status values: otherwise
            # a slow service cycle briefly reverts BOOST/settings to stale data and the button flickers.
            pending = (self.last_cmd_seq > 0 and st_seq < self.last_cmd_seq
                       and (mono - self.cmd_sent_mono) < self.cmd_ack_timeout)
            if not pending:
                if self.last_cmd_seq and st_seq < self.last_cmd_seq:
                    self.last_cmd_seq = 0
                if st_settings != self.settings:
                    self.settings = st_settings
                    self.last_good_settings = core.copy_settings(st_settings)
                    self._apply_settings_to_controls(st_settings, show_frame=True)
                if "boost" in st:
                    st_boost = bool(st.get("boost"))
                    if st_boost != self.boost_local:
                        self._set_boost(st_boost, send=False)

            connected = bool(st.get("connected"))
            if connected:
                self.pill.configure(text=self.t("pill_active"), fg=GREEN)
            else:
                self.pill.configure(text=self.t("pill_driver_connecting"), fg=AMBER)

            temp = st.get("cpu_temp")
            gpu_temp = st.get("gpu_temp")
            rpm0 = st.get("cpu_rpm")
            rpm1 = st.get("gpu_rpm")
            pct0 = st.get("cpu_pct")
            pct1 = st.get("gpu_pct")
            eff = st.get("effective", "connecting")
            mode = st.get("mode", self.settings["mode"])
            self.last_temp = temp if isinstance(temp, (int, float)) else None
            self.last_gpu_temp = gpu_temp if isinstance(gpu_temp, (int, float)) else None

            # ---- visible widgets (depend on the active page) ----
            if self.page == "general":
                self._update_temp_widget(self.temp_value, self.temp_bar, temp)
                self._update_temp_widget(self.gpu_temp_value, self.gpu_temp_bar, gpu_temp)
                self._update_fan_label(self.cpu_rpm_lbl, self.cpu_sub_lbl, self.fan_cpu, rpm0, pct0)
                self._update_fan_label(self.gpu_rpm_lbl, self.gpu_sub_lbl, self.fan_gpu, rpm1, pct1)
            elif self.page == "cpu":
                self._update_temp_widget(self.temp_value, self.temp_bar, temp)
                self._update_fan_label(self.main_rpm_lbl, self.main_sub_lbl, self.fan_main, rpm0, pct0)
            else:  # gpu
                self._update_temp_widget(self.temp_value, self.temp_bar, gpu_temp)
                self._update_fan_label(self.main_rpm_lbl, self.main_sub_lbl, self.fan_main, rpm1, pct1)

            # ---- effective state: footer (left), no extra block ----
            text, color = self._effective_text(eff, mode, st)
            self._set_state_footer(text, color)

            # ---- general page extras ----
            if self.page == "general":
                if self.auto_info is not None:
                    if connected and isinstance(rpm0, (int, float)):
                        self.auto_info.configure(text=self.t("auto_info", rpm=self.fmt_num(rpm0)))
                    else:
                        self.auto_info.configure(text="")
            self._update_curve_summary()

            # ---- tray tooltip ----
            if self.tray_icon is not None and time.time() - self._tray_title_ts > 2.0:
                self._tray_title_ts = time.time()
                try:
                    if isinstance(temp, (int, float)) and isinstance(gpu_temp, (int, float)):
                        tip = self.t("tray_tip_gpu", t=int(temp), g=int(gpu_temp), rpm=self.fmt_num(rpm0))
                    elif isinstance(temp, (int, float)):
                        tip = self.t("tray_tip", t=int(temp), rpm=self.fmt_num(rpm0))
                    else:
                        tip = "ASUS Fan Control"
                    if self.boost_local:
                        tip += " · BOOST"
                    self.tray_icon.title = tip
                except Exception:
                    pass
        else:
            self.pill.configure(text=self.t("pill_offline"), fg=RED)
            if self.page == "general":
                self._update_temp_widget(self.temp_value, self.temp_bar, None)
                self._update_temp_widget(self.gpu_temp_value, self.gpu_temp_bar, None)
                self._update_fan_label(self.cpu_rpm_lbl, self.cpu_sub_lbl, self.fan_cpu, None, None)
                self._update_fan_label(self.gpu_rpm_lbl, self.gpu_sub_lbl, self.fan_gpu, None, None)
                if self.auto_info is not None:
                    self.auto_info.configure(text="")
            else:
                self._update_temp_widget(self.temp_value, self.temp_bar, None)
                self._update_fan_label(self.main_rpm_lbl, self.main_sub_lbl, self.fan_main, None, None)
            self._set_state_footer(self.t("eff_offline"), RED)
            self.last_temp = None
            self.last_gpu_temp = None
            self._update_curve_summary()

    def _update_temp_widget(self, value_lbl, bar, temp):
        if value_lbl is None or bar is None:
            return
        if isinstance(temp, (int, float)):
            tcol = GREEN if temp < 70 else (AMBER if temp < self.settings["safety_high"] else RED)
            value_lbl.configure(text=f"{int(temp)}°C", fg=tcol)
            self._draw_temp_bar(bar, float(temp), tcol)
        else:
            value_lbl.configure(text="—°C", fg=MUTED)
            self._draw_temp_bar(bar, None, MUTED)

    def _update_fan_label(self, rpm_lbl, sub_lbl, fan, rpm, pct):
        if rpm_lbl is None or sub_lbl is None or fan is None:
            return
        if isinstance(rpm, (int, float)):
            rpm_lbl.configure(text=self.fmt_num(rpm), fg=TEXT)
            sub_lbl.configure(text=(self.t("rpm_pwm", pct=pct) if pct is not None else self.t("rpm_curve")))
            est = pct if pct is not None else min(100.0, float(rpm) / 62.0)
            fan.set_targets(rpm, est)
            self.max_rpm_seen = max(getattr(self, "max_rpm_seen", 0), int(rpm))
        else:
            rpm_lbl.configure(text="—", fg=MUTED)
            sub_lbl.configure(text=self.t("rpm_only"))
            fan.set_targets(0, 0)

    def _draw_temp_bar(self, canvas, temp, color):
        c = canvas
        c.delete("all")
        W, H = 176, 10
        bg = "#162233"
        c.create_line(5, H / 2, W - 5, H / 2, fill=bg, width=7, capstyle="round")
        if temp is None:
            return
        frac = max(0.0, min(1.0, (temp - 30.0) / 70.0))
        x = 5 + (W - 10) * frac
        if x > 6:
            c.create_line(5, H / 2, x, H / 2, fill=color, width=7, capstyle="round")
        fx = 5 + (W - 10) * max(0.0, min(1.0, (self.settings["safety_high"] - 30.0) / 70.0))
        c.create_line(fx, 1, fx, H - 1, fill="#ffffff", width=1)

    def _effective_text(self, eff, mode, st):
        rpm0 = st.get("cpu_rpm")
        rpm_txt = self.t("rpm_suffix", rpm=self.fmt_num(rpm0)) if isinstance(rpm0, (int, float)) else ""
        if eff == "boost":
            return self.t("eff_boost", rpm=rpm_txt), HOT
        if eff == "curve":
            c = st.get("cpu_pct")
            g = st.get("gpu_pct")
            return self.t("eff_curve", c=(c if c is not None else "—"), g=(g if g is not None else "—"), rpm=rpm_txt), CYAN
        if eff == "auto":
            return self.t("eff_auto", rpm=rpm_txt), GREEN
        if eff == "manual":
            return self.t("eff_manual", c=st.get("cpu_pct"), g=st.get("gpu_pct"), rpm=rpm_txt), CYAN
        if eff == "safety":
            return self.t("eff_safety", rpm=rpm_txt), RED
        if eff == "failsafe":
            return self.t("eff_failsafe"), RED
        if eff == "connecting":
            return self.t("eff_connecting"), AMBER
        if eff == "offline":
            return self.t("eff_offline"), RED
        return str(eff), TEXT


def _acquire_gui_mutex():
    """Single GUI instance per session (otherwise the second one steals nothing but shows 'hotkey busy')."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        ctypes.set_last_error(0)
        handle = k32.CreateMutexW(None, False, "Local\\AsusFanControlGuiMutex")
        err = ctypes.get_last_error()
        if handle and err == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return None
        return handle or True
    except Exception:
        return True


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    gui_mutex = _acquire_gui_mutex()
    if gui_mutex is None:
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                "ASUS Fan Control is already running.\nOpen the window from the tray icon.\n\n"
                "ASUS Fan Control уже запущен.\nОткрыть окно можно из значка в трее.",
                "ASUS Fan Control", 0x40)
        except Exception:
            pass
        return 0
    # No explicit AppUserModelID here on purpose: with an AUMID but no Start Menu shortcut registered
    # for it, the Windows 11 taskbar ignores the window icon and shows Tk's default feather instead.
    # Without it the taskbar button takes the window icon set from fan.ico in _build_window().
    # Pre-render the fan artwork in the background so the window opens without waiting for it.
    try:
        threading.Thread(target=_prewarm_fan_art, daemon=True).start()
    except Exception:
        pass
    # 1 ms timer resolution makes Tk's 16 ms animation timer steady (less judder).
    winmm = None
    try:
        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)
    except Exception:
        winmm = None
    root = tk.Tk()
    app = FanControlApp(root)
    try:
        root.mainloop()
    finally:
        try:
            app.exit_app()
        except Exception:
            pass
        if winmm is not None:
            try:
                winmm.timeEndPeriod(1)
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        try:
            os.makedirs(core.DATA_DIR, exist_ok=True)
            with open(os.path.join(core.DATA_DIR, "gui_error.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")
        except Exception:
            pass
        raise
