# -*- coding: utf-8 -*-
"""Tiny command line client for ASUS Fan Control (talks to the ASUS Fan Service).

Examples:
  python fan_cli.py status
  python fan_cli.py mode curve|auto|manual
  python fan_cli.py boost on|off|toggle
  python fan_cli.py preset quiet|balanced|turbo|protect
  python fan_cli.py curve "30:25,45:30,58:38,68:48,75:58,81:70,87:88,92:100"
  python fan_cli.py set manual_cpu=60 manual_gpu=60 safety_high=88 hotkey=Ctrl+Alt+B language=en link_fans=off
  python fan_cli.py off
  python fan_cli.py shutdown
"""
import sys
import time

import fan_core as core

EFFECTIVE_RU = {
    "auto": "EC auto (BIOS curve)",
    "curve": "CUSTOM CURVE",
    "boost": "BOOST ON: max 100%",
    "manual": "MANUAL",
    "safety": "SAFETY BOOST: max 100%",
    "failsafe": "FAIL-SAFE: max 100%",
    "connecting": "connecting...",
    "offline": "offline",
}


def read_status():
    st = core.read_json(core.STATUS_FILE, None)
    return st if isinstance(st, dict) else None


def current_settings():
    st = read_status()
    if st and isinstance(st.get("settings"), dict):
        return core.sanitize_settings(st["settings"])
    return core.sanitize_settings(core.read_json(core.CONFIG_FILE, {}))


def current_boost():
    st = read_status()
    return bool(st.get("boost")) if st else False


def send(payload):
    payload = dict(payload)
    payload["seq"] = time.time_ns()
    if "settings" in payload:
        payload["settings"] = core.sanitize_settings(payload["settings"])
    if not core.atomic_write_json(core.COMMAND_FILE, payload, sync=False):
        print("ERROR: cannot write", core.COMMAND_FILE)
        return 1
    return 0


def cmd_status():
    st = read_status()
    if not st:
        print("No status file yet. Is the service installed/running?")
        return 1
    age = time.time() - st.get("ts", 0)
    print("service: pid=%s connected=%s heartbeat=%.1fs ago cmd_seq=%s" % (
        st.get("pid"), st.get("connected"), age, st.get("cmd_seq")))
    if age > 5:
        print("WARNING: status is stale (service not running?)")
    eff = st.get("effective", "?")
    print("mode=%s effective=%s (%s) boost=%s" % (st.get("mode"), eff, EFFECTIVE_RU.get(eff, eff), st.get("boost")))
    print("cpu_temp=%s C  gpu_temp=%s C  curve_pct_cpu=%s%%  curve_pct_gpu=%s%%" % (
        st.get("cpu_temp"), st.get("gpu_temp"), st.get("curve_pct_cpu"), st.get("curve_pct_gpu")))
    print("cpu_fan=%s RPM  gpu_fan=%s RPM  (applied %s%% / %s%%)" % (
        st.get("cpu_rpm"), st.get("gpu_rpm"), st.get("cpu_pct"), st.get("gpu_pct")))
    s = st.get("settings", {})
    print("settings: manual_cpu=%s manual_gpu=%s link_fans=%s safety=%s/%s hotkey=%s language=%s" % (
        s.get("manual_cpu"), s.get("manual_gpu"), s.get("link_fans"), s.get("safety_high"), s.get("safety_low"),
        s.get("hotkey"), s.get("language")))
    print("curve_cpu: " + " ".join("%s:%s" % (p[0], p[1]) for p in s.get("curve_cpu", [])))
    print("curve_gpu: " + " ".join("%s:%s" % (p[0], p[1]) for p in s.get("curve_gpu", [])))
    if st.get("last_error"):
        print("last_error:", st.get("last_error"))
    return 0


def wait_ack(mode=None, settings=None, boost=None, timeout=4.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = read_status()
        if st and time.time() - st.get("ts", 0) < 3:
            ok_mode = mode is None or st.get("mode") == mode
            ok_set = settings is None or core.sanitize_settings(st.get("settings", {})) == settings
            ok_boost = boost is None or bool(st.get("boost")) == bool(boost)
            if ok_mode and ok_set and ok_boost:
                return cmd_status()
        time.sleep(0.2)
    print("Command sent, but service did not confirm in %.1fs" % timeout)
    return cmd_status()


def parse_curve(text):
    pts = []
    for part in text.replace(";", ",").replace(" ", ",").split(","):
        if not part.strip():
            continue
        if ":" not in part:
            raise ValueError(part)
        a, b = part.split(":", 1)
        pts.append([int(float(a)), int(float(b))])
    return core.sanitize_curve(pts)


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[1].lower()
    if cmd == "status":
        return cmd_status()

    if cmd == "off":
        cfg = current_settings()
        cfg["mode"] = core.MODE_AUTO
        send({"settings": cfg})
        return wait_ack(mode=core.MODE_AUTO, settings=cfg)

    if cmd == "mode":
        if len(argv) < 3 or argv[2] not in core.MODES:
            print("Usage: fan_cli.py mode curve|auto|manual")
            return 2
        cfg = current_settings()
        cfg["mode"] = argv[2]
        send({"settings": cfg})
        return wait_ack(mode=argv[2], settings=cfg)

    if cmd == "boost":
        action = argv[2].lower() if len(argv) > 2 else "toggle"
        if action == "toggle":
            target = not current_boost()
        elif action in ("on", "1", "true"):
            target = True
        elif action in ("off", "0", "false"):
            target = False
        else:
            print("Usage: fan_cli.py boost on|off|toggle")
            return 2
        send({"boost": target})
        return wait_ack(boost=target)

    if cmd == "preset":
        if len(argv) < 3:
            print("Presets:", ", ".join(k for k, _, _ in core.CURVE_PRESETS))
            return 2
        preset = next((p for p in core.CURVE_PRESETS if p[0] == argv[2].lower()), None)
        if not preset:
            print("Unknown preset. Available:", ", ".join(k for k, _, _ in core.CURVE_PRESETS))
            return 2
        cfg = current_settings()
        cfg["mode"] = core.MODE_CURVE
        cfg["curve_cpu"] = [row[:] for row in preset[2]]
        cfg["curve_gpu"] = [row[:] for row in preset[2]]
        cfg = core.sanitize_settings(cfg)
        send({"settings": cfg})
        return wait_ack(mode=core.MODE_CURVE, settings=cfg)

    if cmd == "curve":
        if len(argv) < 3:
            print('Usage: fan_cli.py curve "30:25,45:30,58:38,68:48,75:58,81:70,87:88,92:100"')
            return 2
        try:
            curve = parse_curve(argv[2])
        except ValueError:
            print("Could not parse curve")
            return 2
        cfg = current_settings()
        cfg["mode"] = core.MODE_CURVE
        cfg["curve_cpu"] = curve
        cfg["curve_gpu"] = [row[:] for row in curve]
        cfg = core.sanitize_settings(cfg)
        send({"settings": cfg})
        return wait_ack(mode=core.MODE_CURVE, settings=cfg)

    if cmd == "set":
        cfg = current_settings()
        for arg in argv[2:]:
            if "=" not in arg:
                print("Bad argument:", arg)
                return 2
            k, v = arg.split("=", 1)
            if k == "mode":
                cfg["mode"] = v
            elif k in core.LIMITS:
                try:
                    cfg[k] = int(float(v))
                except ValueError:
                    print("Bad value for", k, ":", v)
                    return 2
            elif k == "hotkey":
                cfg["hotkey"] = v
            elif k == "language":
                cfg["language"] = v.lower()
            elif k == "link_fans":
                cfg["link_fans"] = v.strip().lower() in ("1", "true", "yes", "on")
            elif k in ("curve", "curve_cpu", "curve_gpu"):
                try:
                    curve = parse_curve(v)
                except ValueError:
                    print("Could not parse curve")
                    return 2
                if k == "curve":
                    cfg["curve_cpu"] = curve
                    cfg["curve_gpu"] = [row[:] for row in curve]
                else:
                    cfg[k] = curve
            else:
                print("Unknown key:", k)
                return 2
        cfg = core.sanitize_settings(cfg)
        send({"settings": cfg})
        return wait_ack(mode=cfg["mode"], settings=cfg)

    if cmd == "shutdown":
        send({"shutdown": True})
        time.sleep(1.0)
        print("Shutdown command sent.")
        return 0

    print("Unknown command:", cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
