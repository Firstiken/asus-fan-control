# -*- coding: utf-8 -*-
"""Shared constants, paths, curve/hotkey helpers for ASUS Fan Control."""
import json
import os
import re
import sys
import time

if getattr(sys, "frozen", False):
    # PyInstaller build (ASUSFanControl.exe): runtime data lives next to the .exe so that the GUI
    # and the SYSTEM service share it, while bundled resources come from the temporary _MEI folder.
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    BUNDLE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_DIR = BASE_DIR
DATA_DIR = os.path.join(BASE_DIR, "data")
STATUS_FILE = os.path.join(DATA_DIR, "status.json")
COMMAND_FILE = os.path.join(DATA_DIR, "command.json")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
LOG_FILE = os.path.join(DATA_DIR, "service.log")
ICON_FILE = os.path.join(BUNDLE_DIR, "fan.ico")
if not os.path.exists(ICON_FILE):
    ICON_FILE = os.path.join(BASE_DIR, "fan.ico")

# Background fan service (runs as SYSTEM via Task Scheduler).
TASK_NAME = "AsusFanService"
MUTEX_NAME = "Global\\AsusFanServiceMutex"
LEGACY_TASK_NAMES = ("AsusFanControlDaemon",)

LANGUAGES = ("auto", "ru", "en")

MODE_CURVE = "curve"
MODE_AUTO = "auto"
MODE_MANUAL = "manual"
MODES = (MODE_CURVE, MODE_AUTO, MODE_MANUAL)
# "max" was removed as a separate mode (BOOST replaces it); old configs fall back to Curve.
MODE_ALIASES = {"smart": MODE_CURVE, "profile": MODE_CURVE, "max": MODE_CURVE}

MAX_DUTY = 255
MIN_MANUAL_PCT = 30

CURVE_POINTS = 8
CURVE_TEMP_MIN = 30
CURVE_TEMP_MAX = 100
CURVE_TEMP_STEP = 2
CURVE_PCT_MIN = 20
CURVE_PCT_MAX = 100

DEFAULT_CURVE = [[30, 25], [45, 30], [58, 38], [68, 48], [75, 58], [81, 70], [87, 88], [92, 100]]

CURVE_PRESETS = [
    ("quiet", "Quiet", [[30, 20], [45, 20], [55, 22], [65, 30], [75, 45], [82, 65], [88, 85], [95, 100]]),
    ("balanced", "Balanced", DEFAULT_CURVE),
    ("turbo", "Turbo", [[30, 40], [45, 48], [55, 58], [65, 70], [72, 80], [78, 90], [84, 100], [92, 100]]),
    ("protect", "Auto-protect", [[30, 28], [45, 28], [60, 32], [72, 42], [80, 55], [85, 78], [87, 100], [96, 100]]),
]

DEFAULT_HOTKEY = "Ctrl+Alt+B"
DEFAULT_LANGUAGE = "auto"

DEFAULT_CONFIG = {
    "mode": MODE_CURVE,
    "curve_cpu": DEFAULT_CURVE,
    "curve_gpu": DEFAULT_CURVE,
    "manual_cpu": 60,
    "manual_gpu": 60,
    "link_fans": False,   # True: both fans always receive the same PWM (the higher demand)
    "safety_high": 88,
    "safety_low": 80,
    "hotkey": DEFAULT_HOTKEY,
    "language": DEFAULT_LANGUAGE,
}

LIMITS = {
    "manual_cpu": (MIN_MANUAL_PCT, 100),
    "manual_gpu": (MIN_MANUAL_PCT, 100),
    "safety_high": (80, 95),
    "safety_low": (65, 90),
}

# --------------------------------------------------------------------------
# Hotkey maps (Windows virtual-key codes)
# --------------------------------------------------------------------------
KEY_TO_VK = {}
for _c in range(ord("A"), ord("Z") + 1):
    KEY_TO_VK[chr(_c)] = _c
for _d in range(10):
    KEY_TO_VK[str(_d)] = 0x30 + _d
for _i in range(1, 25):
    KEY_TO_VK["F%d" % _i] = 0x6F + _i
KEY_TO_VK.update({
    "Space": 0x20, "Tab": 0x09, "Insert": 0x2D, "Delete": 0x2E,
    "Home": 0x24, "End": 0x23, "PgUp": 0x21, "PgDn": 0x22,
    "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28,
    "Pause": 0x13, "ScrollLock": 0x91, "PrintScreen": 0x2C,
})
_KEY_ALIASES = {
    "space": "Space", "tab": "Tab", "insert": "Insert", "delete": "Delete", "del": "Delete",
    "home": "Home", "end": "End", "pgup": "PgUp", "prior": "PgUp", "pageup": "PgUp",
    "pgdn": "PgDn", "next": "PgDn", "pagedown": "PgDn",
    "left": "Left", "up": "Up", "right": "Right", "down": "Down",
    "pause": "Pause", "scrolllock": "ScrollLock", "printscreen": "PrintScreen", "print": "PrintScreen",
}
# Tk keysym -> canonical key name (for the hotkey capture dialog)
KEYSYM_TO_KEY = {
    "space": "Space", "Tab": "Tab", "Insert": "Insert", "Delete": "Delete",
    "Home": "Home", "End": "End", "Prior": "PgUp", "Next": "PgDn",
    "Left": "Left", "Up": "Up", "Right": "Right", "Down": "Down",
    "Pause": "Pause", "Scroll_Lock": "ScrollLock", "Print": "PrintScreen",
}

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000


def canonical_key(token):
    """Return canonical key name (A..Z, 0..9, F1..F24, Space, ...) or None."""
    if not isinstance(token, str):
        return None
    tok = token.strip()
    if not tok:
        return None
    if len(tok) == 1:
        up = tok.upper()
        return up if up in KEY_TO_VK else None
    low = tok.lower()
    if re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", low):
        return low.upper()
    return _KEY_ALIASES.get(low)


def parse_hotkey(combo):
    """Parse a combo string like 'Ctrl+Alt+B' or 'F9'.

    Returns dict(mods=int, vk=int, combo=canonical string) or None if invalid.
    A plain (unmodified) key is only allowed for F1..F12.
    """
    if not isinstance(combo, str):
        return None
    text = combo.strip()
    if not text:
        return None
    tokens = [t.strip() for t in text.split("+")]
    if any(not t for t in tokens):
        return None
    ctrl = alt = shift = win = False
    key = None
    for tok in tokens:
        low = tok.lower()
        if low in ("ctrl", "control"):
            ctrl = True
        elif low == "alt":
            alt = True
        elif low == "shift":
            shift = True
        elif low in ("win", "windows", "super"):
            win = True
        else:
            k = canonical_key(tok)
            if k is None or key is not None:
                return None
            key = k
    if key is None:
        return None
    if not (ctrl or alt or shift or win) and not re.fullmatch(r"F([1-9]|1[0-2])", key):
        return None
    vk = KEY_TO_VK.get(key)
    if vk is None:
        return None
    mods = 0
    parts = []
    if ctrl:
        mods |= MOD_CONTROL
        parts.append("Ctrl")
    if alt:
        mods |= MOD_ALT
        parts.append("Alt")
    if shift:
        mods |= MOD_SHIFT
        parts.append("Shift")
    if win:
        mods |= MOD_WIN
        parts.append("Win")
    parts.append(key)
    return {"mods": mods, "vk": vk, "combo": "+".join(parts)}


def sanitize_hotkey(raw):
    parsed = parse_hotkey(raw)
    return parsed["combo"] if parsed else DEFAULT_HOTKEY


# --------------------------------------------------------------------------
# Curve helpers
# --------------------------------------------------------------------------
def default_curve():
    return [row[:] for row in DEFAULT_CURVE]


def sanitize_curve(raw):
    """Return a valid 8-point curve [[temp, pct], ...] sorted by temp."""
    pts = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                try:
                    temp = int(round(float(item[0])))
                    pct = int(round(float(item[1])))
                except (TypeError, ValueError):
                    continue
                pts.append([max(CURVE_TEMP_MIN, min(CURVE_TEMP_MAX, temp)),
                            max(CURVE_PCT_MIN, min(CURVE_PCT_MAX, pct))])
    if len(pts) != CURVE_POINTS:
        return default_curve()
    pts.sort(key=lambda r: r[0])
    for i in range(1, CURVE_POINTS):
        if pts[i][0] < pts[i - 1][0] + CURVE_TEMP_STEP:
            pts[i][0] = pts[i - 1][0] + CURVE_TEMP_STEP
    if pts[-1][0] > CURVE_TEMP_MAX:
        pts[-1][0] = CURVE_TEMP_MAX
        for i in range(CURVE_POINTS - 2, -1, -1):
            if pts[i][0] > pts[i + 1][0] - CURVE_TEMP_STEP:
                pts[i][0] = pts[i + 1][0] - CURVE_TEMP_STEP
        if pts[0][0] < CURVE_TEMP_MIN:
            return default_curve()
    return pts


def curve_eval(curve, temp):
    """Piecewise-linear fan percentage for a temperature (float)."""
    try:
        if temp <= curve[0][0]:
            return float(curve[0][1])
        for (t0, p0), (t1, p1) in zip(curve, curve[1:]):
            if temp <= t1:
                if t1 == t0:
                    return float(p1)
                return p0 + (p1 - p0) * (float(temp) - t0) / float(t1 - t0)
        return float(curve[-1][1])
    except Exception:
        return 50.0


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
def copy_settings(cfg):
    """Deep-ish copy of settings (both curves are copied as new lists)."""
    out = dict(cfg)
    legacy = cfg.get("curve")
    for key in ("curve_cpu", "curve_gpu"):
        src = cfg.get(key)
        if src is None:
            src = legacy if legacy is not None else DEFAULT_CURVE
        out[key] = [list(p) for p in src]
    return out


def sanitize_settings(raw, base=None):
    """Return a validated copy of settings merged over *base* (or defaults)."""
    cfg = copy_settings(DEFAULT_CONFIG if base is None else base)
    if not isinstance(raw, dict):
        return cfg

    mode = raw.get("mode")
    if mode in MODES:
        cfg["mode"] = mode
    elif isinstance(mode, str) and mode.lower() in MODE_ALIASES:
        cfg["mode"] = MODE_ALIASES[mode.lower()]

    if "curve_cpu" in raw:
        cfg["curve_cpu"] = sanitize_curve(raw["curve_cpu"])
    if "curve_gpu" in raw:
        cfg["curve_gpu"] = sanitize_curve(raw["curve_gpu"])
    # Backward compatibility: older configs/commands had a single shared "curve".
    if "curve" in raw:
        legacy = sanitize_curve(raw["curve"])
        if "curve_cpu" not in raw:
            cfg["curve_cpu"] = [row[:] for row in legacy]
        if "curve_gpu" not in raw:
            cfg["curve_gpu"] = [row[:] for row in legacy]

    for key, (lo, hi) in LIMITS.items():
        if key not in raw:
            continue
        try:
            value = float(raw[key])
        except (TypeError, ValueError):
            continue
        cfg[key] = max(lo, min(hi, int(round(value))))

    if cfg["safety_low"] > cfg["safety_high"] - 3:
        cfg["safety_low"] = max(LIMITS["safety_low"][0], cfg["safety_high"] - 3)

    if "hotkey" in raw:
        cfg["hotkey"] = sanitize_hotkey(raw["hotkey"])

    if "language" in raw and isinstance(raw["language"], str):
        lang = raw["language"].strip().lower()
        if lang in LANGUAGES:
            cfg["language"] = lang

    if "link_fans" in raw:
        v = raw["link_fans"]
        if isinstance(v, str):
            cfg["link_fans"] = v.strip().lower() in ("1", "true", "yes", "on")
        else:
            cfg["link_fans"] = bool(v)

    return cfg


def pct_to_duty(pct):
    pct = max(0.0, min(100.0, float(pct)))
    return int(round(pct * MAX_DUTY / 100.0))


def duty_to_pct(duty):
    return int(round(duty * 100.0 / MAX_DUTY))


def atomic_write_json(path, obj, retries=5, sync=True):
    """Write JSON atomically so readers never see a half-written file.

    sync=False skips fsync (used for high-frequency telemetry/commands where
    os.replace atomicity is enough and fsync can stall for seconds on HDD/AV).
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
    for _ in range(retries):
        tmp = "%s.%d.%d.tmp" % (path, os.getpid(), time.time_ns())
        try:
            with open(tmp, "wb") as f:
                f.write(data)
                f.flush()
                if sync:
                    os.fsync(f.fileno())
            os.replace(tmp, path)
            return True
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            time.sleep(0.01)
    return False


def read_json(path, default=None, retries=3):
    for _ in range(retries):
        try:
            with open(path, "rb") as f:
                return json.loads(f.read().decode("utf-8"))
        except FileNotFoundError:
            return default
        except Exception:
            time.sleep(0.015)
    return default
