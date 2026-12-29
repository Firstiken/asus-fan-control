# ASUS Fan Control

**Русская версия: [README.ru.md](README.ru.md)**

![ASUS Fan Control](docs/screenshot.png)

A lightweight Windows 11 fan-control app for ASUS laptops with the `AsusWinIO64.dll` / `AsusSAIO.sys`
interface (ASUS System Control Interface). It gives you a modern FanControl / Armoury Crate–style UI:
two animated fans, live temperature and RPM, a **BOOST** button with a global hotkey, a drag-and-drop
8-point fan curve, manual PWM, BIOS auto mode and overheat protection.

> Not affiliated with ASUSTeK Computer Inc. Use at your own risk.

## Features

- **Two animated fans** (CPU and GPU) with anti-aliased metallic blades, smooth 60 fps rotation,
  progress rings, RPM/PWM readouts and a glowing pulsing **BOOST** state.
- **Three pages: Overview / CPU / GPU** (tabs under the header). Overview shows both fans, both compact
  temperature blocks, BOOST, global mode selector and a summary of both fan profiles. The CPU and GPU
  pages show a large temperature block, an animated fan and its own draggable fan curve.
- **CPU + GPU temperatures**: CPU comes from the ASUS EC; GPU is read through NVIDIA NVML (`nvml.dll`,
  with the ASUS EC GPU sensor functions as fallback). The safety override and fail-safe use the
  **hottest available sensor** (max of CPU and GPU).
- **BOOST**: one click or a global hotkey (default `Ctrl+Alt+B`) forces both fans to 100%. The hotkey is
  reassignable in the app (click the hotkey field, press a combination; single `F1`–`F12` is allowed).
  Works while the window is open or hidden in the tray.
- **Separate fan curves**: each fan has its own 8-point draggable curve (`curve_cpu` follows CPU
  temperature, `curve_gpu` follows GPU temperature), four presets (Quiet, Balanced, Turbo,
  Auto-protect), live operating point, safety line, and labels that avoid overlapping. On the Overview
  page a preset applies to both fans at once; editing a fan curve on the CPU/GPU page switches to Curve
  mode.
- **Manual mode**: CPU/GPU PWM sliders (30–100%).
- **Linked / independent fans switch**: on the Overview page (and in Manual mode) — when **on**, both
  fans always receive the same PWM (the higher of the two demands: `max(CPU, GPU)` for curves,
  `max(manual_cpu, manual_gpu)` for Manual); when **off**, each fan follows its own curve/slider.
- **Auto (BIOS)** mode. (The separate “Max 100%” mode was removed — BOOST already gives 100% on demand.)
- **Safety**: in Curve and Manual modes both fans are forced to 100% at ≥ 88 °C and released after
  cooling to ≤ 80 °C (3 s). If the CPU temperature sensor is unreadable, fail-safe forces 100%.
- **System tray**: closing the window hides it to tray; the hotkey and BOOST keep working. Single
  instance.
- **Languages**: Russian and English — switch with the **RU / EN** buttons in the header. `auto` follows
  the Windows display language.
- **ASUS Fan Service**: a small background service (Windows Task Scheduler, `SYSTEM`) that does the
  actual EC control, so fan curves and protection keep running even when the GUI is closed.

## Download the ready .exe

The prebuilt Windows 10/11 x64 package is in
**[Releases](https://github.com/Firstiken/asus-fan-control/releases/latest)** — no Python installation needed:

1. Download `ASUSFanControl.exe` and `install_exe.ps1` into one folder (e.g. `C:\ASUSFanControl`).
2. Run `install_exe.ps1` (right-click → *Run with PowerShell*; it requests elevation itself). It registers
   the `ASUSFanService` background task (`ASUSFanControl.exe --service` as `SYSTEM`) and creates the
   **ASUS Fan Control** desktop shortcut.
3. Start the app from the shortcut.

Settings and logs live in `data/` next to the `.exe`. To remove everything, run `uninstall_exe.ps1` from the
same folder (stops the service, returns fans to the EC curve, removes the task, shortcut and `data/`).

> The build is not code-signed, so SmartScreen may warn on first launch — click *More info* → *Run anyway*.

## Requirements

- Windows 10/11 x64.
- ASUS laptop exposing `AsusWinIO64.dll` and the `AsusSAIO` driver (ASUS System Control Interface v3 /
  `ASUSSystemAnalysis` service). The app works through the EC test mode: `HealthyTable_SetFanTestMode(1)`
  + `Set_FanPwmDuty(fan, 0..255)`.
- For the ready `.exe` build: nothing else — Python is not required.
- For running from source: Python 3.10+ (64-bit) with `tkinter` (included in the python.org installer).
- Recommended: `pip install -r requirements.txt` (`pystray`, `pillow`). Pillow renders the anti-aliased
  fan artwork and the tray icon; without it the app falls back to a simpler vector fan and runs without a
  tray icon.

## Install

Run from an elevated PowerShell (or right-click `install.ps1` → *Run with PowerShell*; it will request
elevation):

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer:

1. Finds `pythonw.exe` (or use `-PythonPath C:\Path\python.exe`), checks syntax and `tkinter`.
2. Stops an older running service cleanly (returns fans to the EC auto curve).
3. Removes the legacy `AsusFanControlDaemon` task if present and registers the **`AsusFanService`**
   scheduled task: runs `fan_service.py` as `SYSTEM` at Windows startup and every minute as a keep-alive
   (multiple instances are ignored; the service also holds a global mutex).
4. Starts `ASUSSystemAnalysis` / `ASUSSystemDiagnosis` if needed (they bring up `AsusSAIO`).
5. Waits for the service to connect and prints `INSTALL OK: ...`.
6. Creates the **ASUS Fan Control** desktop shortcut (`pythonw.exe fan_gui.py`, no console).

The service starts in **Curve → Balanced** mode. Open the desktop shortcut to control it.

## Using the app

- **Page tabs** under the header: **Overview**, **CPU**, **GPU**.
- **Overview page**: two compact temperature blocks (CPU and GPU: caption, large value, colour bar with
  the 88 °C tick — no extra text), two animated fans, the **BOOST** card with hotkey editor, the global
  mode tabs (Curve / Auto (BIOS) / Manual) and the matching settings:
  - Curve: presets that apply to both fans, summary cards `CPU 62° → 45%` / `GPU 45° → 21%` with the
    current profile name, and the **“Link CPU & GPU fan speed”** switch;
  - Auto: description and live info;
  - Manual: CPU/GPU PWM sliders (30–100%).
  When the link switch is on, both fans run at the same PWM (the higher demand); the Manual sliders move
  together and the status line shows equal CPU/GPU percentages.
  The current state is shown in the bottom-left footer (`Curve: CPU 43% · GPU 22% · 1,734 RPM`,
  `BOOST: 100% · …`, `Protection: 100% · …`), no separate status bar.
- **CPU / GPU pages**: large temperature block (caption + value + bar), one animated fan, the BOOST card
  and that fan's curve editor: presets, 8 draggable points (X: 30–100 °C, Y: 20–100%, neighbours stay
  ≥ 2 °C apart), live marker and summary (`CPU 62° → 45%`). Changes apply automatically (~0.3 s after
  release) and are saved to `data/config.json`; editing a curve switches to Curve mode.
- **RU / EN** buttons switch the interface language instantly.
- **Closing the window (X)** hides it to the tray; use the tray menu → *Exit* to quit the GUI (the
  service keeps running).

## How it works

```
fan_gui.py (user)                     fan_service.py (SYSTEM, Task Scheduler "AsusFanService")
  reads  data/status.json        <--    writes telemetry ~1×/s (cmd_seq, temp, RPM, PWM, mode, boost)
  writes data/command.json       -->    applies settings / boost / shutdown (seq-based)
  hotkey (RegisterHotKey) + tray        AsusWinIO64.dll -> AsusSAIO.sys -> EC test mode / PWM
```

- The GUI never touches the hardware; the service does. Closing the GUI does not stop fan control
  (only the global hotkey and tray belong to the GUI).
- Commands carry a `seq` number; the service echoes the last applied `seq` as `cmd_seq` in the status.
  The GUI ignores status older than its latest command, so a slow service cycle cannot make BOOST (or
  settings) flicker back to stale values.
- The service loads `AsusWinIO64.dll` from `DriverStore\FileRepository\asussci2.inf_amd64_*`, calls
  `InitializeWinIo()` (requires `SYSTEM`), and if that fails tries to start `ASUSSystemAnalysis`.
- Control loop: 0.5 s tick for commands/status, and every slow source on its own staggered schedule —
  the ASUS EC/ACPI calls are expensive (measured: CPU temperature ~0.11 s, one fan RPM ~0.2 s, one PWM
  write ~0.42 s) and block the firmware path while they run. Temperatures (CPU from the EC, GPU from
  NVML with EC fallback) are read every 1.2 s, one fan RPM every 2 s (fans alternate → 4 s per fan),
  the test-mode flag every 3 s. Target selection (the hottest sensor `max(CPU, GPU)` is used for safety):
  - `BOOST` → 100% on both fans, overriding any mode;
  - `auto` → test mode off, stock EC curve;
  - `manual` → configured PWM per fan, safety boost at ≥ 88 °C (CPU or GPU);
  - `curve` → CPU fan PWM from `curve_cpu` on a smoothed CPU temperature, GPU fan PWM from `curve_gpu`
    on a smoothed GPU temperature (GPU falls back to CPU temperature if its sensor is unavailable);
    time-based smoothing (≈2.5 s rising / ≈9 s falling), 1.5 °C fan-down hysteresis; safety boost at ≥ 88 °C
    forces both fans to 100%;
  - unreadable temperatures (both CPU and GPU) for 3 cycles → fail-safe 100% until readings recover;
  - `link_fans = true` → in Curve and Manual modes both fans receive `max(duty_cpu, duty_gpu)`;
  then per-fan `SetFanPwmDuty` only for fans whose duty actually changed: changes under ~2% PWM are ignored
  as jitter, large jumps (BOOST, safety, mode switches, ≥ 10%) apply at once, small curve/manual steps are
  rate-limited to one write per 2 s, and the PWM is re-asserted every 60 s. `SetFanTestMode(0)` returns
  control to the EC curve. Old configs with `mode = "max"` are migrated to Curve (use BOOST for 100%).
  A `Stats` line once a minute logs the loop rate, EC-busy time and PWM writes.
- On shutdown / uninstall the service leaves test mode and calls `ShutdownWinIo()`, returning fans to
  BIOS control. A watchdog restarts it if the control loop stalls for more than 20 s (a suspend/resume
  gap is not treated as a stall).
- `atomic_write_json` uses `os.replace`; high-frequency telemetry/commands skip `fsync` so writes do not
  stall on HDD/AV.

### Files

```
asus-fan-control/
├── fan_core.py       constants, curve/preset helpers, hotkey parsing, atomic JSON
├── fan_service.py    ASUS Fan Service (SYSTEM): driver, curve, BOOST, safety, telemetry
├── fan_gui.py        tkinter GUI: animated fans, curve editor, BOOST, hotkey, tray, RU/EN
├── fan_art.py        pre-rendered anti-aliased fan artwork (Pillow)
├── fan_exe.py        entry point of ASUSFanControl.exe (GUI, or --service)
├── fan_cli.py        console client
├── fan.ico / fan.png application icon (multi-size 16–256 px) and PNG
├── make_icon.py      regenerates fan.ico / fan.png (Pillow)
├── install.ps1       source install: scheduled task (pythonw fan_service.py) and desktop shortcut
├── uninstall.ps1     source uninstall: stops the service, removes the task, shortcut and data
├── install_exe.ps1   same for the standalone ASUSFanControl.exe build (exe --service as SYSTEM)
├── uninstall_exe.ps1 same for the standalone ASUSFanControl.exe build
├── build_exe.ps1     builds dist\ASUSFanControl.exe with PyInstaller
├── version_info.txt  Windows version resource for the .exe
├── requirements.txt  recommended GUI packages (pystray, pillow)
├── LICENSE           MIT
└── data/             runtime: status.json, command.json, config.json, service.log, gui_error.log
```

## CLI

```powershell
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
& $py .\fan_cli.py status
& $py .\fan_cli.py mode curve|auto|manual
& $py .\fan_cli.py preset quiet|balanced|turbo|protect
& $py .\fan_cli.py boost on|off|toggle
& $py .\fan_cli.py set manual_cpu=50 manual_gpu=50 link_fans=on safety_high=88 hotkey=Ctrl+Alt+B language=en
& $py .\fan_cli.py curve "30:25,45:30,58:38,68:48,75:58,81:70,87:88,92:100"   # sets both fan curves
& $py .\fan_cli.py set curve_cpu="30:20,45:20,55:22,65:30,75:45,82:65,88:85,95:100"
& $py .\fan_cli.py set curve_gpu="30:40,45:48,55:58,65:70,72:80,78:90,84:100,92:100"
& $py .\fan_cli.py off            # same as mode auto
& $py .\fan_cli.py shutdown       # stops the service; the scheduled task starts it again within ~1 min
```

## Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall.ps1
```

Stops ASUS Fan Service (fans return to the EC auto curve), removes the `AsusFanService` task (and legacy
`AsusFanControlDaemon`), the desktop shortcut and `data/`. Delete the folder afterwards if you wish.

## Tested behaviour

Tested on an ASUS laptop with `AsusWinIO64.dll` (API 1.1) from the `asussci2` driver package:

- Stock EC curve under load: ~4,400–4,800 RPM (~68% PWM) at 87–91 °C.
- EC test mode at PWM 255: both fans ~6,040–6,210 RPM (full speed in ~2 s); PWM 128 → ~3,750 RPM.
- Presets, point dragging, all modes (`curve/auto/manual/max`), safety boost 88→100% and back, BOOST
  via button and global hotkey (including when hidden to tray), hotkey reassignment, language switch
  RU↔EN, hide-to-tray, service keep-alive restart, install/uninstall/upgrade.
- Animation: two fans, 119 consecutive frames — average **16.49 ms** (~60.6 FPS), max **17.71 ms**, no
  frame above 20 ms; blade step 5.1° at 6,000 RPM (max 10.7° even on a late frame), so rotation never
  strobes or jumps.
- GPU temperature: NVIDIA NVML (`C:\Windows\System32\nvml.dll`) works without administrator rights and
  reported real values on the tested laptop (~56–57 °C idle); the ASUS DLL GPU sensor functions returned
  0 there and are only used as a fallback. Safety/curve logic was verified to trigger from GPU
  temperature too (e.g. CPU 60 °C + GPU 90 °C → safety 100%).

If the CPU still sits near 90–95 °C under heavy load at 100% fan speed, the cooling system needs
cleaning / new thermal paste — software cannot fix that, but the fans will no longer stay stuck at 68%.

## Safety notes

- Direct EC PWM through the official ASUS driver in test mode. This is not an official ASUS tool.
- The hotkey and tray live in the GUI process; the curve, manual mode and safety work regardless.
- While hidden in tray or minimized the animation stops to save CPU.
- If you set a low manual PWM, remember the 88 °C safety override. Do not stop the service in manual
  mode at low RPM.
- A hard crash of the service while in test mode may leave fans at the last PWM until the task restarts
  the service (within a minute) or the machine reboots.
- After the service writes a config once, the language is stored in `data/config.json`
  (`"language": "auto" | "ru" | "en"`).

## Credits

Ideas and API names were informed by open-source community projects: G-Helper (`AsusACPI.cs`),
`tuf-fan-control` (SelenStudio), `asus-fan-max` (Adam1290-0), `asus-fan-control-ec` (Keyitdev).
`pystray` and `Pillow` are used for the tray icon, the anti-aliased fan artwork and icon generation.
