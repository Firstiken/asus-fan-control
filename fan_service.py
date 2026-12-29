# -*- coding: utf-8 -*-
"""ASUS Fan Service - background fan control service for ASUS Fan Control.

Runs as NT AUTHORITY\\SYSTEM (scheduled task) because the ASUS fan interface
(AsusWinIO64.dll -> AsusSAIO.sys) is only accessible to SYSTEM.

Control paths:
  * BIOS/EC auto  - test mode off, the embedded controller uses its own curve.
  * Manual/test   - HealthyTable_SetFanTestMode(1) + Set_FanPwmDuty(fan, 0..255).
"""
import atexit
import ctypes
import glob
import logging
import math
import os
import signal
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from logging.handlers import RotatingFileHandler

import fan_core as core

LOG = logging.getLogger("fan")

# --------------------------------------------------------------------------
# Control loop pacing
# --------------------------------------------------------------------------
# The ASUS EC/ACPI calls are slow (measured on AsusWinIO64: CPU temp ~0.11 s, one fan RPM ~0.2 s,
# one PWM write ~0.42 s) and every call blocks the firmware/ACPI path while it runs.  The loop
# therefore polls each source on its own staggered schedule instead of calling everything on every
# iteration, and limits how often PWM is written:
TICK = 0.5               # status/command tick (cheap JSON reads only)
TEMP_PERIOD = 1.2        # CPU (EC) + GPU (NVML) temperature refresh
RPM_PERIOD = 2.0         # one fan RPM read per period, fans alternate -> each fan refreshed every 4 s
TESTMODE_PERIOD = 3.0    # EC test-mode flag check (cheap)
ASSERT_PERIOD = 60.0     # periodic PWM re-assert while in test mode
APPLY_MIN_GAP = 2.0      # minimum spacing between small curve/manual PWM updates
BIG_STEP = 26            # |delta duty| >= ~10% PWM: safety / BOOST / mode jumps apply immediately
DEADBAND = 5             # ignore smaller curve PWM changes (~2%) to avoid EC write chatter
SLOW_LOOP = 2.0          # a loop slower than this is logged (rate-limited)
SLOW_LOG_PERIOD = 60.0
STATS_PERIOD = 60.0      # periodic summary (loops, EC time, PWM writes)

STOP = False
HEARTBEAT = [time.time()]
HW_REF = [None]
_MUTEX_HANDLE = None


# --------------------------------------------------------------------------
# Logging / single instance
# --------------------------------------------------------------------------
def setup_logging():
    os.makedirs(core.DATA_DIR, exist_ok=True)
    LOG.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    fh = RotatingFileHandler(core.LOG_FILE, maxBytes=512 * 1024, backupCount=1, encoding="utf-8")
    fh.setFormatter(fmt)
    LOG.addHandler(fh)
    try:
        if sys.stderr is not None and sys.stderr.isatty():
            sh = logging.StreamHandler()
            sh.setFormatter(fmt)
            LOG.addHandler(sh)
    except Exception:
        pass


def acquire_single_instance():
    """Hold a global mutex so only one service instance runs."""
    global _MUTEX_HANDLE
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.set_last_error(0)
    handle = k32.CreateMutexW(None, False, core.MUTEX_NAME)
    err = ctypes.get_last_error()
    if not handle:
        return False
    if err == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(handle)
        return False
    _MUTEX_HANDLE = handle
    return True


# --------------------------------------------------------------------------
# NVIDIA GPU temperature via NVML (nvml.dll). Works for normal users and SYSTEM.
# --------------------------------------------------------------------------
class NvmlReader:
    def __init__(self):
        self.dll = None
        self.handle = None
        self.last_try = 0.0
        self.last_error = ""

    @staticmethod
    def _candidate_dlls():
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        paths = [os.path.join(sysroot, "System32", "nvml.dll")]
        try:
            paths += glob.glob(os.path.join(sysroot, r"System32\DriverStore\FileRepository\nvami.inf_amd64_*\nvml.dll"))
        except Exception:
            pass
        return paths

    def ensure(self):
        if self.handle is not None:
            return True
        now = time.monotonic()
        if now - self.last_try < 15.0:
            return False
        self.last_try = now
        for path in self._candidate_dlls():
            if not os.path.exists(path):
                continue
            try:
                dll = ctypes.WinDLL(path)
                dll.nvmlInit_v2.restype = ctypes.c_int
                dll.nvmlDeviceGetCount_v2.argtypes = [ctypes.POINTER(ctypes.c_uint)]
                dll.nvmlDeviceGetCount_v2.restype = ctypes.c_int
                dll.nvmlDeviceGetHandleByIndex_v2.argtypes = [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)]
                dll.nvmlDeviceGetHandleByIndex_v2.restype = ctypes.c_int
                dll.nvmlDeviceGetTemperature.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_uint)]
                dll.nvmlDeviceGetTemperature.restype = ctypes.c_int
                dll.nvmlShutdown.restype = ctypes.c_int
                if dll.nvmlInit_v2() != 0:
                    self.last_error = "nvmlInit failed"
                    continue
                count = ctypes.c_uint(0)
                if dll.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0 or count.value < 1:
                    self.last_error = "no NVIDIA GPU"
                    try:
                        dll.nvmlShutdown()
                    except Exception:
                        pass
                    continue
                handle = ctypes.c_void_p()
                if dll.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0 or not handle.value:
                    self.last_error = "device handle failed"
                    try:
                        dll.nvmlShutdown()
                    except Exception:
                        pass
                    continue
                self.dll = dll
                self.handle = handle
                LOG.info("GPU temperature source: NVML (%s)", path)
                return True
            except Exception as exc:  # noqa: BLE001
                self.last_error = str(exc)
        return False

    def read(self):
        if self.handle is None and not self.ensure():
            return None
        if self.handle is None:
            return None
        try:
            val = ctypes.c_uint(0)
            rc = self.dll.nvmlDeviceGetTemperature(self.handle, 0, ctypes.byref(val))
            if rc == 0 and 10 <= int(val.value) <= 115:
                return int(val.value)
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            self.handle = None
        return None

    def close(self):
        try:
            if self.dll is not None and self.handle is not None:
                self.dll.nvmlShutdown()
        except Exception:
            pass
        self.handle = None


# --------------------------------------------------------------------------
# ASUS fan hardware via AsusWinIO64.dll
# --------------------------------------------------------------------------
class FanHardware:
    def __init__(self):
        self.dll = None
        self.dll_path = None
        self._dir_handles = []
        self.connected = False
        self._inited = False
        self.fan_count = 2
        self.test_mode = False
        self.last_error = ""
        self._last_connect_try = 0.0
        self._last_service_try = 0.0
        self._sig = {}
        self.nvml = NvmlReader()
        self.ec_time = 0.0      # total time spent inside slow EC/ACPI DLL calls (stats)
        self.ec_calls = 0

    def _call(self, fn, *args):
        """Call a DLL function and account for the time it keeps the EC/ACPI path busy."""
        t0 = time.perf_counter()
        try:
            return fn(*args)
        finally:
            self.ec_time += time.perf_counter() - t0
            self.ec_calls += 1

    # ---------- discovery / connect ----------
    def _candidate_dlls(self):
        paths = []
        sysroot = os.environ.get("SystemRoot", r"C:\Windows")
        try:
            r = subprocess.run(["sc.exe", "qc", "AsusSAIO"], capture_output=True, text=True, timeout=5,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in (r.stdout or "").splitlines():
                if "AsusSAIO.sys" in line and ":" in line:
                    p = line.split(":", 1)[1].strip()
                    p = p.replace("\\SystemRoot\\", sysroot + "\\").replace("\\??\\", "")
                    d = os.path.join(os.path.dirname(p), "AsusWinIO64.dll")
                    if os.path.exists(d) and d not in paths:
                        paths.append(d)
        except Exception:
            pass
        try:
            pattern = os.path.join(sysroot, r"System32\DriverStore\FileRepository\asussci2.inf_amd64_*\ASUSSystemAnalysis\AsusWinIO64.dll")
            found = glob.glob(pattern)
            found.sort(key=lambda p: os.path.getmtime(p), reverse=True)
            for p in found:
                if p not in paths:
                    paths.append(p)
        except Exception:
            pass
        return paths

    def _load_dll(self):
        if self.dll is not None:
            return True
        errors = []
        for path in self._candidate_dlls():
            try:
                try:
                    self._dir_handles.append(os.add_dll_directory(os.path.dirname(path)))
                except Exception:
                    pass
                self.dll = ctypes.WinDLL(path)
                self.dll_path = path
                return True
            except Exception as exc:  # noqa: BLE001
                errors.append("%s: %s" % (path, exc))
                self.dll = None
        self.last_error = "AsusWinIO64.dll not available" + ((" (" + "; ".join(errors) + ")") if errors else "")
        return False

    def _start_asus_services(self):
        """ASUS System Analysis starts AsusSAIO.sys; start it if it is not running."""
        for svc in ("ASUSSystemAnalysis", "ASUSSystemDiagnosis"):
            try:
                subprocess.run(["sc.exe", "start", svc], capture_output=True, timeout=8,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                pass

    def try_connect(self, now):
        if self.connected:
            return True
        if now - self._last_connect_try < 2.0:
            return False
        self._last_connect_try = now
        if not self._load_dll():
            return False
        if self._inited:
            self.connected = True
            return True
        try:
            fn = self.dll.InitializeWinIo
            fn.argtypes = []
            fn.restype = ctypes.c_int
            res = int(fn())
        except Exception as exc:  # noqa: BLE001
            res = 0
            self.last_error = "InitializeWinIo exception: %s" % exc
        if res != 1:
            if not self.last_error:
                self.last_error = "InitializeWinIo() failed (ASUS service/driver not ready)"
            if now - self._last_service_try >= 10.0:
                self._last_service_try = now
                LOG.info("Fan driver not ready, starting ASUS System Analysis service...")
                self._start_asus_services()
            return False

        self._inited = True
        self.connected = True
        self.last_error = ""
        try:
            self._setup_functions()
        except Exception as exc:  # noqa: BLE001
            self._inited = False
            self.connected = False
            self.last_error = "Fan API setup failed: %s" % exc
            return False
        try:
            tm = self.read_test_mode()
            self.test_mode = bool(tm)
        except Exception:
            self.test_mode = False
        LOG.info("Connected: %s | fans=%d | test_mode=%s",
                 os.path.basename(os.path.dirname(os.path.dirname(self.dll_path))),
                 self.fan_count, self.test_mode)
        return True

    def _setup_functions(self):
        d = self.dll

        def sig(name, argtypes=()):
            fn = getattr(d, name)
            fn.argtypes = list(argtypes)
            fn.restype = ctypes.c_int
            return fn

        self._sig = {
            "fan_counts": sig("HealthyTable_FanCounts"),
            "fan_rpm": sig("HealthyTable_FanRPM", (ctypes.c_int,)),
            "set_duty": sig("Set_FanPwmDuty", (ctypes.c_int, ctypes.c_int)),
            "set_tm": sig("HealthyTable_SetFanTestMode", (ctypes.c_int,)),
            "get_tm": sig("HealthyTable_GetFanTestMode"),
            "shutdown": sig("ShutdownWinIo"),
        }
        if hasattr(d, "HealthyTable_SetFanIndex") and hasattr(d, "HealthyTable_SetFanPwmDuty"):
            self._sig["set_index"] = sig("HealthyTable_SetFanIndex", (ctypes.c_int,))
            self._sig["set_duty_cur"] = sig("HealthyTable_SetFanPwmDuty", (ctypes.c_int,))
        count = int(self._sig["fan_counts"]())
        self.fan_count = max(1, min(2, count if count > 0 else 2))
        self._cpu_temp_fns = []
        for name in ("HealthyTable_Read_Cpu_Temperature", "Thermal_Read_Cpu_Temperature"):
            if hasattr(d, name):
                try:
                    self._cpu_temp_fns.append(sig(name))
                except Exception:
                    pass
        self._gpu_temp_fns = []
        for name in ("Thermal_Read_GpuTS1L_Temperature", "Thermal_Read_GpuTS1R_Temperature",
                     "Thermal_Read_GpuVram_Temperature", "Thermal_Read_GpuVrm_Temperature"):
            if hasattr(d, name):
                try:
                    self._gpu_temp_fns.append(sig(name))
                except Exception:
                    pass

    def _fail(self, exc):
        self.last_error = "IO error: %s" % exc
        LOG.warning("Fan driver IO error: %s", exc)
        self.connected = False
        self.test_mode = False
        try:
            if self._inited and "shutdown" in self._sig:
                self._sig["shutdown"]()
        except Exception:
            pass
        self._inited = False

    # ---------- sensors ----------
    def read_cpu_temp(self):
        for fn in getattr(self, "_cpu_temp_fns", []):
            try:
                v = int(self._call(fn))
            except Exception:
                continue
            if 5 <= v <= 115:
                return v
        return None

    def read_gpu_temp(self):
        # Preferred: NVIDIA NVML (fast, accurate, works while the GPU is idle).
        try:
            v = self.nvml.read()
        except Exception:
            v = None
        if v is not None:
            return v
        # Fallback: ASUS EC GPU sensor functions (some models expose values here).
        for fn in getattr(self, "_gpu_temp_fns", []):
            try:
                v = int(self._call(fn))
            except Exception:
                continue
            if 10 <= v <= 110:
                return v
        return None

    def read_rpm(self, idx):
        try:
            v = int(self._call(self._sig["fan_rpm"], idx))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("HealthyTable_FanRPM(%d): %s" % (idx, exc))
        return v if 0 <= v <= 15000 else None

    def read_rpms(self):
        rpms = [self.read_rpm(idx) for idx in range(self.fan_count)]
        while len(rpms) < 2:
            rpms.append(None)
        return rpms

    def read_test_mode(self):
        try:
            return int(self._call(self._sig["get_tm"]))
        except Exception:
            return None

    # ---------- control ----------
    def enter_test_mode(self):
        try:
            r = int(self._call(self._sig["set_tm"], 1))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("SetFanTestMode(1): %s" % exc)
        self.test_mode = (r == 1)
        return self.test_mode

    def release_auto(self):
        try:
            r = int(self._call(self._sig["set_tm"], 0))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("SetFanTestMode(0): %s" % exc)
        self.test_mode = False
        return r == 1

    def set_duty(self, fan, duty):
        duty = max(0, min(core.MAX_DUTY, int(duty)))
        try:
            r = int(self._call(self._sig["set_duty"], fan, duty))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("Set_FanPwmDuty(%d,%d): %s" % (fan, duty, exc))
        if r != 1 and "set_index" in self._sig:
            try:
                i1 = int(self._call(self._sig["set_index"], fan))
                i2 = int(self._call(self._sig["set_duty_cur"], duty))
                if i1 == 1 and i2 == 1:
                    return True
            except Exception:
                pass
        return r == 1

    def shutdown(self):
        try:
            if self._inited and self.connected:
                try:
                    self.release_auto()
                except Exception:
                    pass
            if self._inited and "shutdown" in self._sig:
                self._sig["shutdown"]()
        except Exception:
            pass
        finally:
            try:
                self.nvml.close()
            except Exception:
                pass
            self._inited = False
            self.connected = False
            self.test_mode = False


# --------------------------------------------------------------------------
# Control logic
# --------------------------------------------------------------------------
def temp_desc(cpu_temp, gpu_temp):
    parts = []
    if isinstance(cpu_temp, (int, float)):
        parts.append("CPU %s C" % int(cpu_temp))
    if isinstance(gpu_temp, (int, float)):
        parts.append("GPU %s C" % int(gpu_temp))
    return ", ".join(parts) if parts else "n/a"


class ControlLogic:
    def __init__(self):
        self.reset()

    def reset(self):
        self.safety = False
        self.safety_below_since = None
        self.fail_safe = False
        self.bad_reads = 0
        self.curve_pct = {"cpu": None, "gpu": None}
        self.curve_smooth = {"cpu": None, "gpu": None}
        self.last_update = None

    @staticmethod
    def _pick(cpu_temp, gpu_temp):
        """Controlling temperature: the hottest of the available sensors (CPU / GPU)."""
        vals = [t for t in (cpu_temp, gpu_temp) if isinstance(t, (int, float))]
        return max(vals) if vals else None

    def _update_safety(self, cfg, temp, now, label, tdesc):
        if temp is None:
            return
        if not self.safety:
            if temp >= cfg["safety_high"]:
                self.safety = True
                self.safety_below_since = None
                LOG.info("%s safety boost ON (%s, limit %s C)", label, tdesc, cfg["safety_high"])
        else:
            if temp <= cfg["safety_low"]:
                if self.safety_below_since is None:
                    self.safety_below_since = now
                elif now - self.safety_below_since >= 3.0:
                    self.safety = False
                    self.safety_below_since = None
                    LOG.info("%s safety boost OFF (%s)", label, tdesc)
            else:
                self.safety_below_since = None

    def update(self, cfg, cpu_temp, gpu_temp, now, boost=False):
        """Return (effective, target). target is None for EC auto or (duty_cpu, duty_gpu).

        Both CPU and GPU temperatures are considered: the curve, safety override and
        fail-safe operate on the hottest available sensor.
        """
        mode = cfg["mode"]
        # Time-based smoothing (works with any loop cadence): fast on rising temperature (~2.5 s),
        # slow on falling temperature (~9 s) so the fan does not surge on short spikes.
        dt = 1.0 if self.last_update is None else max(0.05, min(5.0, now - self.last_update))
        self.last_update = now
        temp = self._pick(cpu_temp, gpu_temp)
        tdesc = temp_desc(cpu_temp, gpu_temp)
        if temp is None:
            self.bad_reads += 1
            if self.bad_reads >= 3 and not self.fail_safe:
                self.fail_safe = True
                LOG.error("Temperature unreadable (CPU and GPU) -> FAIL-SAFE: fans 100%")
        else:
            self.bad_reads = 0
            if self.fail_safe and temp <= cfg["safety_low"]:
                self.fail_safe = False
                LOG.info("FAIL-SAFE released (%s)", tdesc)
                self.safety_below_since = None

        if self.fail_safe:
            return "failsafe", (core.MAX_DUTY, core.MAX_DUTY)

        # User BOOST overrides any mode (toggle button / hotkey).
        if boost:
            return "boost", (core.MAX_DUTY, core.MAX_DUTY)

        if mode == core.MODE_AUTO:
            self.safety = False
            self.safety_below_since = None
            self.curve_pct = {"cpu": None, "gpu": None}
            self.curve_smooth = {"cpu": None, "gpu": None}
            return "auto", None

        if mode == core.MODE_MANUAL:
            self._update_safety(cfg, temp, now, "Manual mode", tdesc)
            if self.safety:
                return "safety", (core.MAX_DUTY, core.MAX_DUTY)
            duties = [core.pct_to_duty(cfg["manual_cpu"]), core.pct_to_duty(cfg["manual_gpu"])]
            if cfg.get("link_fans"):
                # Linked fans: both receive the higher of the two PWM demands (same speed).
                duties = [max(duties), max(duties)]
            return "manual", (duties[0], duties[1])

        # Custom per-fan curves: CPU fan follows curve_cpu vs CPU temperature, GPU fan follows
        # curve_gpu vs GPU temperature (falling back to CPU temperature if the GPU sensor is absent).
        # Safety override still works on max(CPU, GPU) and forces both fans to 100%.
        self._update_safety(cfg, temp, now, "Curve mode", tdesc)
        cpu_src = cpu_temp if isinstance(cpu_temp, (int, float)) else gpu_temp
        gpu_src = gpu_temp if isinstance(gpu_temp, (int, float)) else cpu_temp
        duties = []
        for key, src, curve in (("cpu", cpu_src, cfg["curve_cpu"]), ("gpu", gpu_src, cfg["curve_gpu"])):
            pct = self.curve_pct.get(key)
            if isinstance(src, (int, float)):
                smooth = self.curve_smooth.get(key)
                if smooth is None:
                    smooth = float(src)
                else:
                    tau = 2.5 if src > smooth else 9.0
                    smooth += (1.0 - math.exp(-dt / tau)) * (float(src) - smooth)
                self.curve_smooth[key] = smooth
                desired = int(round(core.curve_eval(curve, smooth)))
                if pct is None:
                    pct = desired
                elif desired > pct:
                    pct = desired
                elif desired < pct:
                    # 1.5 C hysteresis on fan-down steps to avoid PWM jitter.
                    down = int(round(core.curve_eval(curve, min(100.0, smooth + 1.5))))
                    if down < pct:
                        pct = max(down, desired)
                pct = max(core.CURVE_PCT_MIN, min(core.CURVE_PCT_MAX, pct))
                self.curve_pct[key] = pct
            if pct is None:
                pct = int(curve[0][1])
            duties.append(core.pct_to_duty(pct))
        if cfg.get("link_fans"):
            # Linked fans: both follow the higher of the two curve demands (same speed).
            top = max(duties)
            duties = [top, top]
        if self.safety:
            return "safety", (core.MAX_DUTY, core.MAX_DUTY)
        return "curve", (duties[0], duties[1])


# --------------------------------------------------------------------------
# Status / command helpers
# --------------------------------------------------------------------------
def write_status(cfg, effective, temp, gpu_temp, rpms, hw, logic, applied, started, boost=False, cmd_seq=0, extra=None):
    cp = logic.curve_pct if (logic is not None and isinstance(logic.curve_pct, dict)) else {}
    curve_cpu_pct = cp.get("cpu")
    curve_gpu_pct = cp.get("gpu")
    valid_cp = [v for v in (curve_cpu_pct, curve_gpu_pct) if v is not None]
    status = {
        "ts": time.time(),
        "pid": os.getpid(),
        "connected": bool(hw.connected),
        "mode": cfg["mode"],
        "effective": effective,
        "boost": bool(boost),
        "cmd_seq": int(cmd_seq),
        "cpu_temp": temp,
        "gpu_temp": gpu_temp,
        "cpu_rpm": rpms[0] if rpms else None,
        "gpu_rpm": rpms[1] if (rpms and len(rpms) > 1) else None,
        "cpu_pct": core.duty_to_pct(applied[0]) if (isinstance(applied, tuple) and hw.connected) else None,
        "gpu_pct": core.duty_to_pct(applied[1]) if (isinstance(applied, tuple) and len(applied) > 1 and hw.connected) else None,
        "curve_pct": int(round(max(valid_cp))) if valid_cp else None,
        "curve_pct_cpu": int(round(curve_cpu_pct)) if curve_cpu_pct is not None else None,
        "curve_pct_gpu": int(round(curve_gpu_pct)) if curve_gpu_pct is not None else None,
        "test_mode": bool(hw.test_mode),
        "fail_safe": bool(logic.fail_safe) if logic else False,
        "fan_count": hw.fan_count,
        "settings": core.copy_settings(cfg),
        "last_error": hw.last_error or None,
        "uptime": int(time.time() - started),
    }
    if extra:
        status.update(extra)
    core.atomic_write_json(core.STATUS_FILE, status, sync=False)


def apply_command(cmd, cfg, boost, logic, last_seq):
    """Returns (cfg, boost, last_seq, shutdown_requested)."""
    if not isinstance(cmd, dict):
        return cfg, boost, last_seq, False
    try:
        seq = int(cmd.get("seq", 0))
    except (TypeError, ValueError):
        seq = 0
    if seq <= last_seq:
        return cfg, boost, last_seq, False
    last_seq = seq
    if cmd.get("shutdown"):
        LOG.info("Shutdown command received")
        return cfg, boost, last_seq, True
    if "boost" in cmd:
        new_boost = bool(cmd["boost"])
        if new_boost != boost:
            LOG.info("BOOST %s (user)", "ON" if new_boost else "OFF")
            boost = new_boost
    raw = cmd.get("settings") if isinstance(cmd.get("settings"), dict) else cmd
    new_cfg = core.sanitize_settings(raw, cfg)
    if new_cfg != cfg:
        LOG.info("Settings updated: mode=%s manual=%s/%s link=%s hotkey=%s lang=%s curve_cpu=[%s] curve_gpu=[%s]",
                 new_cfg["mode"], new_cfg["manual_cpu"], new_cfg["manual_gpu"], new_cfg.get("link_fans", False),
                 new_cfg["hotkey"], new_cfg.get("language", "auto"),
                 " ".join("%d:%d" % (t, p) for t, p in new_cfg["curve_cpu"]),
                 " ".join("%d:%d" % (t, p) for t, p in new_cfg["curve_gpu"]))
        logic.reset()
        cfg = new_cfg
        core.atomic_write_json(core.CONFIG_FILE, cfg)
    return cfg, boost, last_seq, False


# --------------------------------------------------------------------------
# Watchdog / signals / cleanup
# --------------------------------------------------------------------------
def on_signal(signum, frame):
    global STOP
    STOP = True


_CLEANED = [False]


def cleanup():
    if _CLEANED[0]:
        return
    _CLEANED[0] = True
    hw = HW_REF[0]
    if hw is not None:
        try:
            hw.shutdown()
        except Exception:
            pass
    LOG.info("ASUS Fan Service stopped; EC returned to BIOS auto control")


def watchdog_loop():
    last_check = time.time()
    while True:
        time.sleep(5)
        now = time.time()
        if now - last_check > 15.0:
            # The system was suspended/hibernated (or this thread was frozen): the control loop
            # could not run meanwhile. That is not a stall - give it a fresh grace period.
            last_check = now
            HEARTBEAT[0] = now
            continue
        last_check = now
        if now - HEARTBEAT[0] > 20.0:
            LOG.error("Watchdog: control loop stalled > 20s; forcing fans to 100% and restarting")
            hw = HW_REF[0]
            try:
                if hw is not None and hw.connected:
                    hw.set_duty(0, core.MAX_DUTY)
                    if hw.fan_count > 1:
                        hw.set_duty(1, core.MAX_DUTY)
            except Exception:
                pass
            os._exit(2)


# --------------------------------------------------------------------------
# Main loop
# --------------------------------------------------------------------------
def run():
    global STOP
    setup_logging()
    if not acquire_single_instance():
        LOG.info("Another ASUS Fan Service instance is already running; exiting")
        return 0

    # Background service: stay below normal priority so EC polling never competes with foreground apps.
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS
    except Exception:
        pass

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    atexit.register(cleanup)

    started = time.time()
    cfg = core.sanitize_settings(core.read_json(core.CONFIG_FILE, {}))
    logic = ControlLogic()
    hw = FanHardware()
    HW_REF[0] = hw
    last_seq = 0
    boost = False  # user BOOST is runtime-only, starts OFF when the service starts
    applied = None  # duties currently written to the fans (tuple); None = not controlling
    last_assert = 0.0
    last_apply = 0.0
    last_effective = None
    cpu_temp = None
    gpu_temp = None
    rpms = [None, None]
    effective = "connecting"

    # A stale "shutdown" command left by a previous run (e.g. CLI stop) must not
    # make every keep-alive restart exit immediately.
    startup_cmd = core.read_json(core.COMMAND_FILE, None)
    if isinstance(startup_cmd, dict) and startup_cmd.get("shutdown"):
        try:
            os.remove(core.COMMAND_FILE)
            LOG.info("Removed stale shutdown command")
        except OSError:
            pass

    LOG.info("ASUS Fan Service starting (pid=%d, mode=%s, lang=%s)", os.getpid(), cfg["mode"], cfg.get("language", "auto"))
    threading.Thread(target=watchdog_loop, daemon=True, name="watchdog").start()

    # Pacing state (see TICK / *_PERIOD / ASSERT_PERIOD at the top of the file).
    next_tick = time.monotonic()
    next_temp = 0.0
    next_tm = 0.0
    next_rpm = 0.0
    next_assert = 0.0
    rpm_fan = 0
    last_slow_log = -SLOW_LOG_PERIOD
    stat_t0 = next_tick
    stat_loops = 0
    stat_max = 0.0
    stat_ec0 = hw.ec_time
    stat_calls0 = hw.ec_calls
    stat_writes = 0

    try:
        while not STOP:
            HEARTBEAT[0] = time.time()
            t_loop = time.monotonic()
            now = time.time()
            ec_loop0 = hw.ec_time

            # 1) commands / settings / BOOST (small JSON read, no EC calls)
            cmd = core.read_json(core.COMMAND_FILE, None)
            cfg, boost, last_seq, want_shutdown = apply_command(cmd, cfg, boost, logic, last_seq)
            if want_shutdown:
                try:
                    os.remove(core.COMMAND_FILE)
                except OSError:
                    pass
                STOP = True
                break

            # 2) connection
            if not hw.connected:
                if not hw.try_connect(now):
                    effective = "connecting"
                    write_status(cfg, effective, None, None, [None, None], hw, logic, None, started, boost, last_seq)
                    time.sleep(TICK)
                    next_tick = time.monotonic()
                    continue
                applied = None
                last_assert = 0.0
                last_apply = 0.0
                last_effective = None
                next_temp = next_tm = next_rpm = 0.0

            # 3) control step
            try:
                # Temperatures on their own cadence: the CPU read is a slow EC call, the GPU read
                # goes through NVML (fast) or falls back to the EC sensor functions.
                if t_loop >= next_temp:
                    cpu_temp = hw.read_cpu_temp()
                    gpu_temp = hw.read_gpu_temp()
                    next_temp = t_loop + TEMP_PERIOD

                # EC test-mode flag: cheap read, not needed on every tick.
                if t_loop >= next_tm:
                    tm = hw.read_test_mode()
                    next_tm = t_loop + TESTMODE_PERIOD
                    if tm is not None:
                        if hw.test_mode and not tm:
                            LOG.warning("EC test mode was turned off externally")
                        hw.test_mode = bool(tm)

                effective, desired = logic.update(cfg, cpu_temp, gpu_temp, t_loop, boost)

                if desired is None:
                    if hw.test_mode:
                        if hw.release_auto():
                            LOG.info("Released fans to EC auto control")
                    applied = None
                else:
                    n = min(hw.fan_count, len(desired))
                    desired_d = tuple(int(x) for x in desired[:n])
                    if not hw.test_mode:
                        if not hw.enter_test_mode():
                            raise RuntimeError("HealthyTable_SetFanTestMode(1) failed")
                        LOG.info("Entered EC test mode (manual control)")
                        applied = None
                    if applied is None:
                        sel = list(range(n))
                    else:
                        sel = []
                        deadband = 1 if cfg["mode"] == core.MODE_MANUAL else DEADBAND
                        gap_ok = (t_loop - last_apply) >= APPLY_MIN_GAP
                        for i in range(n):
                            delta = desired_d[i] - applied[i]
                            if abs(delta) >= BIG_STEP:
                                sel.append(i)       # safety / BOOST / mode jumps apply at once
                            elif abs(delta) >= deadband and gap_ok:
                                sel.append(i)       # small curve/manual steps: rate-limited
                        if t_loop >= next_assert:
                            sel = list(range(n))    # periodic PWM re-assert while in test mode
                    if sel:
                        before = applied
                        ok = True
                        for idx in sel:
                            if not hw.set_duty(idx, desired_d[idx]):
                                ok = False
                                LOG.warning("Set_FanPwmDuty(%d, %d) failed", idx, desired_d[idx])
                        if not ok:
                            raise RuntimeError("Set_FanPwmDuty failed")
                        stat_writes += len(sel)
                        applied = list(desired_d if before is None else before)
                        for idx in sel:
                            applied[idx] = desired_d[idx]
                        applied = tuple(applied)
                        last_apply = t_loop
                        if len(sel) == n:
                            last_assert = t_loop
                            next_assert = t_loop + ASSERT_PERIOD
                        if before is None or applied != before:
                            LOG.info("Applied target=%s duties=%s (%s)", effective, applied, temp_desc(cpu_temp, gpu_temp))

                # RPM telemetry: one fan per slot, alternating, so a single 0.2 s EC read happens
                # every RPM_PERIOD instead of both fans on every loop.
                if t_loop >= next_rpm:
                    idx = rpm_fan % max(1, hw.fan_count)
                    val = hw.read_rpm(idx)
                    if idx < 2:
                        rpms[idx] = val
                    rpm_fan += 1
                    next_rpm = t_loop + RPM_PERIOD
            except Exception as exc:  # noqa: BLE001
                hw._fail(exc)
                applied = None
                rpms = [None, None]
                effective = "offline"
                write_status(cfg, effective, cpu_temp, None, [None, None], hw, logic, None, started, boost, last_seq)
                time.sleep(TICK)
                next_tick = time.monotonic()
                continue

            if effective != last_effective:
                LOG.info("State: %s -> %s (%s, fans %s/%s RPM)",
                         last_effective, effective, temp_desc(cpu_temp, gpu_temp), rpms[0], rpms[1])
                last_effective = effective

            write_status(cfg, effective, cpu_temp, gpu_temp, rpms, hw, logic, applied, started, boost, last_seq)
            t_done = time.monotonic()
            loop_dur = t_done - t_loop

            # 4) diagnostics: slow loops (rate-limited) and a periodic performance summary
            if loop_dur > SLOW_LOOP and (t_loop - last_slow_log) >= SLOW_LOG_PERIOD:
                last_slow_log = t_loop
                LOG.info("Slow loop %.2fs (EC calls took %.2fs)", loop_dur, hw.ec_time - ec_loop0)

            stat_loops += 1
            if loop_dur > stat_max:
                stat_max = loop_dur
            if t_done - stat_t0 >= STATS_PERIOD:
                span = t_done - stat_t0
                LOG.info("Stats %.0fs: loops=%d avg=%.2fs max=%.2fs, EC busy=%.0f%% (%d calls), PWM writes=%d",
                         span, stat_loops, span / max(1, stat_loops), stat_max,
                         (hw.ec_time - stat_ec0) / span * 100.0, hw.ec_calls - stat_calls0, stat_writes)
                stat_t0 = t_done
                stat_loops = 0
                stat_max = 0.0
                stat_ec0 = hw.ec_time
                stat_calls0 = hw.ec_calls
                stat_writes = 0

            # 5) sleep until the next tick (the monotonic schedule keeps the cadence steady even
            # when a slow EC call overruns a tick)
            next_tick += TICK
            t_sleep = time.monotonic()
            if next_tick <= t_sleep:
                next_tick = t_sleep
                delay = 0.0
            else:
                delay = min(next_tick - t_sleep, TICK)
            HEARTBEAT[0] = time.time()
            time.sleep(delay)
    finally:
        cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(run())
