# -*- coding: utf-8 -*-
"""Entry point for the PyInstaller build (ASUSFanControl.exe).

Modes:
  ASUSFanControl.exe            - the GUI (default)
  ASUSFanControl.exe --service  - background ASUS Fan Service (run as SYSTEM by the scheduled task)
"""
import os
import sys


def _ensure_stdio():
    """A windowed PyInstaller build has no stdout/stderr; give them a harmless sink."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            except Exception:
                pass


def main():
    _ensure_stdio()
    args = [a.lower() for a in sys.argv[1:]]
    if "--service" in args:
        import fan_service
        return fan_service.run()
    import fan_gui
    return fan_gui.main()


if __name__ == "__main__":
    sys.exit(main())
