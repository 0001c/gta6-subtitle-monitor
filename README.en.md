# GTA6 PS5 Real-Time Audio Subtitle & Monitor Terminal

[简体中文](README.md) | **English**

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

A local Windows tool for a dual-screen setup: your PS5 stays connected directly to the main monitor, and only its audio is routed into the PC. Using a 3.5mm audio cable with male connectors on both ends, connect one end to the monitor and the other end to mic-in or line-in; in actual testing, the sound via line-in is very low. The app captures that audio through WASAPI with low latency, passes it through unchanged to the Windows default playback device, and simultaneously feeds it to the `GameSub` audio-fingerprint engine. Matching results appear on a portrait secondary screen: radio / podcast captions, synced bilingual song lyrics, pedestrian NPC dialogue, and police radio captions with a live tactical intelligence card.

> This repository contains only the terminal application itself (~5,000 lines of Python and vanilla frontend code). The `GameSub/` library and its embedded runtime (~7.4 GB, a third-party distribution) are **not included** and must be obtained separately. See [Requirements](#requirements).

## Screenshots

| Portrait Secondary-Screen Live HUD | Freeform Drag & Resize Layout Editor (`focus` preset) |
| :---: | :---: |
| ![Portrait Live Subtitle HUD](docs/images/desktop-portrait-hud.png) | ![Freeform Layout Editor](docs/images/desktop-layout-edit.png) |

| LAN Mobile QR Code Modal | Mobile Landscape Cinema View (`/mobile`) |
| :---: | :---: |
| ![Phone LAN QR Modal](docs/images/desktop-phone-qr.png) | ![Mobile Landscape View](docs/images/mobile-landscape.png) |

<details>
<summary>Click to expand: PS5 Audio Passthrough & GameSub Engine Settings</summary>

![Audio Routing & Engine Settings](docs/images/desktop-settings.png)

</details>

## How It Works

```mermaid
flowchart LR
    PS5["PS5<br/>video to main monitor"] -->|"audio output"| CAP["PC capture<br/>USB sound card / capture card / loopback"]
    CAP -->|"low-latency WASAPI capture"| ROUTER["AudioRouter<br/>level meter · passthrough · drift-compensated ring buffer"]
    ROUTER -->|"system default output"| SPK["Speakers / headphones"]
    ROUTER -->|"float32 PCM"| BRIDGE["GameSubBridge<br/>VASR Protocol v2 · credit flow control"]
    BRIDGE -->|"child process stdin/stdout"| ENGINE["GameSub veyra-worker<br/>radio · lyrics · NPC · police"]
    BRIDGE -->|"thread-safe snapshot"| SERVER["Local HTTP + SSE server<br/>0.0.0.0:18765"]
    SERVER -->|"SSE push"| UI["Portrait secondary display<br/>Chrome / Edge app window"]
    SERVER -->|"LAN SSE push"| PHONE["Mobile subtitle page /mobile<br/>QR code · portrait & landscape"]
```

- **No video streaming**: video never touches the PC, so there is no encoding latency, no quality loss, and no GPU encoder load.
- **Audio goes only where intended**: passthrough is always routed to the system default output device. If a speaker loopback is selected as input, passthrough is disabled automatically to prevent acoustic feedback.
- **Recognition is decoupled from rendering**: speech recognition runs in a separate child process, and the frontend receives a state snapshot over SSE roughly every 90 ms.

## Features

### Audio Capture & Low-Latency Passthrough
- Low-latency WASAPI capture (`latency="low"`) built on `sounddevice` / `pyaudiowpatch`, supporting regular input devices and speaker loopback.
- Input can be the system default device (`auto`) or any `input:<device>` / `loopback:<device>`.
- Passthrough output defaults to the Windows default playback device, or can be pinned to `output:<device>`.
- A cross-device clock-drift compensating ring buffer: smooth proportional correction within ±0.25%, with quick fade-out and re-priming on underrun, avoiding clicks or drifting latency during long sessions.
- Selectable passthrough buffering of 20 / 30 / 50 / 80 ms; volume (0–150%) and mute are adjusted live without restarting the audio stream.
- All PortAudio / WASAPI calls are serialized on a single COM thread, avoiding cross-thread `-9999` host errors.
- Live input level meter in the top bar (dB readout + peak hold) to confirm that PS5 audio is arriving.

### Four Real-Time Recognition Channels (requires GameSub)
- **Radio / podcast**: full-sentence speech captions with Chinese–English bilingual text.
- **Radio songs**: line-by-line synced lyrics (previous / current / next line), plus song title and artist.
- **Pedestrian NPC dialogue**: `precision` (low false-positive) or `completion` (conversation completion) mode.
- **Police radio & intelligence**: up to 3 stacked radio captions; the intelligence card shows visual contact status, wanted phase, threat level, suspect vehicle and color, last known location / deployment points with refresh timers, known clothing, and support / roadblock status.

### Portrait Secondary-Screen UI
- Dark night-flight palette, tuned for 1440×2560 portrait displays so it does not glare next to the main screen.
- Four panels that can be dragged, resized, and re-ordered: live subtitle stage, police radio & intelligence, song lyrics, and recent caption history.
- Layout edit mode ships three one-click presets: `portrait` (single column), `focus` (subtitle-first), and `grid` (two columns); also available via `?preset=portrait|focus|grid`.
- Recent caption history keeps the latest 200 entries with customizable ordering (**newest at bottom** chat-stream style or **newest at top**) and smart auto-scroll, filterable by All / Radio / NPC / Police / Lyrics, and clearable.
- Display modes: `bilingual`, `zh` (Chinese only), `source` (original text only); font sizes `sm / md / lg / xl`.
- Subtitle timing offset: ±1500 ms on the UI slider (±3000 ms allowed in config) to align audio and display latency.
- Simplified / Traditional Chinese library switch (`zh-Hans` / `zh-Hant`).
- Per-channel toggles to disable radio, lyrics, NPC, or police independently.
- Demo preview mode: preview the full UI and interactions without a PS5 or GameSub.
- Borderless app window (Chrome / Edge `--app=` mode). Closing the window terminates the background service and audio streams when launched through the bundled scripts (`--exit-with-window`).

### Mobile Subtitle Viewing over LAN
- Binds to `0.0.0.0:18765` by default (`lan_access: true`), automatically detecting the primary LAN IPv4 address while filtering out common virtual adapters.
- Click **Phone Subtitles** in the desktop top bar to open an offline-generated QR code and LAN URL, with NIC selector, mobile/desktop target toggle, and one-click copy.
- Dedicated OLED dark mobile page at `/mobile`: adapts to both portrait and landscape cinema layouts, with independent font scaling (`A- / A+`), bilingual/zh/source toggle, newest-at-bottom/top ordering, Screen Wake Lock, and fullscreen — read-only so phone taps never disturb PC audio routing.
- Includes `放行局域网防火墙(管理员).bat` to allow inbound TCP 18765 through Windows Defender Firewall in one click.

## Requirements

| Item | Requirement |
| --- | --- |
| OS | Windows 10 / 11 x64 (relies on WASAPI and `ctypes.windll`) |
| Browser | Google Chrome or Microsoft Edge; falls back to the system default browser |
| Python | 3.10+; developed and verified against GameSub's bundled Python 3.12 |
| Python packages | `numpy`, `sounddevice`, `pyaudiowpatch` (already bundled in GameSub's `libs/`) |
| Speech library | `GameSub/` in the project root, containing `runtime/python.exe` and `resources.json`; **not distributed with this repository** |
| Audio hardware | A capture device that brings PS5 audio into the PC (USB sound card, HDMI audio extractor, capture card audio input, etc.) |

### About the GameSub Library

`GameSub/` is a third-party audio-fingerprint and subtitle library distribution (~7.4 GB, bundling a Python 3.12 runtime, fingerprint indexes, and four subtitle libraries). This repository neither contains nor redistributes any of its files.

#### Official Distribution Channels

`GameSub/` is published by the upstream **Veyra-LocalizationPlus** project. This repository is not an official distribution channel and hosts no mirrors. Obtain the package from the official pages below and verify the SHA-256 checksums published with each release:

- **Audio fingerprint libraries (GameSub resource pack)**: https://github.com/liusihang/Veyra-LocalizationPlus/releases
- **Matching subtitle packs (Simplified / Traditional Chinese and other languages)**: https://github.com/liusihang/GTAVI-LocalizationPlus-Translations/releases
- **Upstream host player Veyra (NRVideo)**: https://github.com/Likely7/Veyra-NRVideo (not required by this project; provided for context)
- **Upstream project documentation**: https://github.com/liusihang/Veyra-LocalizationPlus

Notes:

- Releases provide combined fingerprint-library packages as well as separate `LocalizationPlus-Database-*` packs (radio, music, NPC, police). Download the variant that matches the release notes; multi-part archives (`.zip.001`, `.zip.002`, ...) require all parts before extraction.
- The update source in `GameSub/app/gamesub/update_manager.py` points to the `gamesub-updates` branch of `liusihang/Veyra-LocalizationPlus`. It only covers plugin manifests and display-pack updates; full libraries still come from the Releases pages above.
- The upstream code is released under GPL-3.0 (source files carry the `GPL-3.0-only` SPDX identifier). Rights to the library data and subtitle content belong to the upstream authors and contributors; read the upstream license and release notes before use.

#### Placement

After obtaining the package from the official release pages, place the complete distribution in the project root. Expected layout:

```
gta6-subtitle-monitor/
├── main.py
├── app/
├── web/
├── GameSub/                 ← place your own copy here
│   ├── runtime/python.exe
│   ├── resources.json
│   ├── libs/
│   ├── app/gamesub/
│   ├── radio/  music/  npc/  police/
│   └── ui/fonts/
├── settings.json            ← generated at runtime (git-ignored)
├── settings.example.json
├── 启动GTA6电台字幕.bat
└── 静默启动GTA6电台字幕.vbs
```

`gamesub_dir` in `settings.json` defaults to `<project>/GameSub`, so no extra configuration is needed when the folder sits in the project root. Otherwise, set it under Settings → GameSub library path in the UI.

## Quick Start

1. Clone the repository and enter the directory:

   ```powershell
   git clone https://github.com/0001c/gta6-subtitle-monitor.git
   cd gta6-subtitle-monitor
   ```

2. Put your `GameSub/` folder in the project root.
3. Double-click `启动GTA6电台字幕.bat` (keeps a console log) or `静默启动GTA6电台字幕.vbs` (no console window). The launchers prefer `GameSub\runtime\python.exe` and fall back to `python` on `PATH`.
4. The app starts a local server at `http://127.0.0.1:18765`, opens the UI in a standalone app window, and begins monitoring automatically.
5. Watch the input level meter: it should move with PS5 audio. If it stays flat, open Settings and pick another input device.
6. Without a PS5, run `python main.py --demo --no-autostart`, or use Settings → Demo preview in the UI.

> When not using GameSub's bundled runtime, install the dependencies for your system Python first: `pip install numpy sounddevice pyaudiowpatch`.

## Command-Line Arguments

| Argument | Default | Description |
| --- | --- | --- |
| `--host` | `0.0.0.0` (when `lan_access` is `true`) or `127.0.0.1` | HTTP bind address; pass `--host 127.0.0.1` for loopback-only access |
| `--port` | `port` from `settings.json` (default `18765`) | HTTP port; falls back to a random free port if busy |
| `--no-browser` | off | Start the background service only, without opening a window |
| `--no-autostart` | off | Do not start monitoring automatically (ignores `auto_start`) |
| `--demo` | off | Enter demo preview mode on startup |
| `--exit-with-window` | off | Exit the background service when the app window closes (passed by both launchers) |

## Usage Notes

### Audio Input & Avoiding Double Audio
- Connect PS5 audio to a PC capture device (e.g. `Microphone (Realtek USB2.0 Audio)` or a capture card input) and select it under Settings → PS5 audio input. `auto` uses the system default recording device.
- Output defaults to the Windows default playback device. After changing the system default output, restart monitoring or re-select the output device.
- **Double-audio warning**: if "Listen to this device" is enabled for that recording device in the Windows sound control panel, turn it off and use the built-in low-latency passthrough instead. Enabling both causes duplicate or echoed audio.
- If the input is a speaker loopback, passthrough is disabled automatically with a notice, since loopback already carries the currently playing sound.

### Subtitles & Recognition
- A negative timing offset shows subtitles earlier; a positive value delays them. `settings.example.json` uses `-450 ms` as a starting point; tune by ear.
- While a song is recognized and displayed, NPC captions are hidden automatically so multiple captions do not overlap.
- Police captions and the intelligence card are controlled by both `channels.police` and `police_detail`.
- Recent caption history defaults to newest-at-bottom ordering; toggle `Bottom ↓ / Top ↑` directly in the history header or in Settings → History order. Scrolling up to review older lines pauses auto-scroll.

### Mobile Access over LAN
- Connect your phone to the same router / Wi-Fi network as the PC.
- Click **Phone Subtitles** in the desktop top bar and scan the QR code to open `/mobile`. Rotating the phone to landscape switches to a side-by-side cinema layout (live subtitles on the left, scrolling history on the right).
- If the phone cannot connect, run `放行局域网防火墙(管理员).bat` as Administrator to open TCP `18765`, or pick another LAN IP in the QR modal.
- To disable LAN access, set `lan_access` to `false` in `settings.json` or start with `--host 127.0.0.1`.

### Layout Editing
- Click Layout edit in the top bar to enter free layout mode: drag a panel's title bar to move it, drag its right / bottom edge or corner to resize. Hold `Alt` to temporarily disable snapping.
- Layout changes are saved to `settings.json` and restored on the next launch. Reset to default returns to the flow layout.
- The app window defaults to `1180×2100`, sized for a 1440×2560 portrait display. Change `--window-size` in `_open_app_window` in `main.py` if needed.

## Configuration

`settings.json` lives in the project root, is created on first run, and is written back immediately on any UI change. `settings.example.json` is provided as a reference.

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `gamesub_dir` | string | `<project>/GameSub` | GameSub root; must contain `runtime/python.exe` and `resources.json` |
| `input_device` | string | `auto` | `auto`, `input:<device>`, or `loopback:<device>` |
| `output_device` | string | `system_default` | `system_default` or `output:<device>` |
| `passthrough_enabled` | bool | `true` | Enable low-latency monitoring passthrough |
| `passthrough_volume` | number | `1.0` | Passthrough volume, `0.0–1.5` |
| `passthrough_muted` | bool | `false` | Mute passthrough |
| `passthrough_latency_ms` | int | `30` | Passthrough buffer, `15–150` ms |
| `language` | string | `zh-Hans` | Subtitle library: `zh-Hans` / `zh-Hant` |
| `display_mode` | string | `bilingual` | `bilingual` / `zh` / `source` |
| `font_scale` | string | `lg` | `sm` / `md` / `lg` / `xl` |
| `offset_ms` | int | `0` | Subtitle timing offset, `-3000–3000` ms |
| `npc_mode` | string | `precision` | `precision` / `completion` |
| `channels.radio` / `.music` / `.npc` / `.police` | bool | `true` | Per-channel toggles |
| `police_detail` | bool | `true` | Show the police intelligence card |
| `show_history` | bool | `true` | Reserved field; the history panel is always shown in the current frontend |
| `history_order` | string | `bottom` | History ordering: `bottom` (newest at bottom) or `top` (newest at top) |
| `lan_access` | bool | `true` | Bind `0.0.0.0` by default to allow LAN phone viewing |
| `auto_start` | bool | `true` | Start monitoring automatically on launch |
| `port` | int | `18765` | Local HTTP port, `1024–65535` |
| `layout.mode` | string | `flow` | `flow` (auto) or `free` (custom) |
| `layout.panels` | object | `{}` | `{x, y, w, h, z}` rectangles for the four panels |

### HTTP API

The server binds to `0.0.0.0` by default for LAN phone viewing and has no authentication. Use only on a trusted LAN and never expose it to the public internet. Set `lan_access` to `false` or pass `--host 127.0.0.1` for loopback-only operation.

| Method | Path | Description |
| --- | --- | --- |
| GET | `/mobile` | Dedicated OLED mobile subtitle page (aliases: `/m`, `/phone`) |
| GET | `/api/state` | Full state: config, audio status, recognition snapshot, device list, network info |
| GET | `/api/devices` | Re-enumerate WASAPI input / loopback / output devices |
| GET | `/api/network` | Refresh and return LAN IPv4 addresses and mobile / desktop URLs |
| GET | `/api/qr.svg` | Generate an offline SVG QR code (optional query param `?url=`) |
| GET | `/api/events` | SSE state stream; sends a keepalive comment every ~5 s when idle |
| POST | `/api/start` | Start audio capture and recognition |
| POST | `/api/stop` | Stop audio capture and recognition |
| POST | `/api/config` | Patch config incrementally (`layout` is replaced atomically); returns the new state |
| POST | `/api/reset` | Clear current lock and police state, then re-recognize |
| POST | `/api/history/clear` | Clear the recent caption history |
| POST | `/api/demo` | `{"enabled": true \| false}` to toggle demo preview |

## Project Structure

```
.
├── main.py                      # Entry: path bootstrap, CLI args, HTTP server, app window
├── app/
│   ├── audio_router.py          # WASAPI capture, passthrough output, drift-compensated ring buffer
│   ├── gamesub_bridge.py        # GameSub veyra-worker child-process bridge (VASR v2)
│   ├── config_store.py          # Config loading, validation, atomic writes
│   ├── lan_qr.py                # LAN IP discovery & zero-dependency offline QR SVG generator
│   └── server.py                # Local HTTP + SSE server and AppController
├── web/
│   ├── index.html               # Desktop single-page UI (with layout editor & QR modal)
│   ├── mobile.html              # Dedicated OLED mobile subtitle page (portrait & landscape)
│   ├── styles.css               # Dark portrait theme, freeform layout, and modal styles
│   └── app.js                   # SSE subscription, rendering, layout editing, QR, settings UI
├── docs/
│   └── images/                  # README showcase screenshots
├── settings.example.json        # Example configuration
├── 启动GTA6电台字幕.bat          # One-click launcher with console log
├── 静默启动GTA6电台字幕.vbs      # Silent launcher (no console window)
├── 放行局域网防火墙(管理员).bat  # Helper script to allow inbound TCP 18765 in Windows Firewall
├── .gitignore / .gitattributes
├── LICENSE                      # Apache License 2.0
├── NOTICE                       # Copyright and attribution notice
├── README.md                    # Chinese documentation (default)
└── README.en.md                 # English documentation
```

## FAQ

**The level meter does not move and there are no captions.**
Check the selected input device first. Common causes: audio is going to the monitor instead of the capture device, the USB sound card is muted in Windows, or the PS5 output format exceeds what the capture device supports (some devices only accept 48 kHz stereo).

**"GameSub runtime not found" or "GameSub directory does not exist".**
`GameSub/` is incomplete, or `gamesub_dir` in `settings.json` points to an old path. Put the full distribution in the project root, or re-select it under Settings → GameSub library path.

**Audio echoes or plays twice.**
Usually Windows "Listen to this device" and the built-in passthrough are both active. Turn off the Windows listening feature and keep only the built-in passthrough.

**Port 18765 is already in use.**
The app automatically falls back to a random free port and prints the actual address in the console log. You can also change `port` in `settings.json`.

**The process keeps running after closing the window.**
It only exits with the window when started with `--exit-with-window` (both launchers pass it by default). When running `python main.py` directly, stop it with `Ctrl+C`; otherwise the background server stays resident.

**The phone cannot open the LAN page after scanning the QR code.**
Ensure the phone and PC are on the same local Wi-Fi network (not cellular data or guest-isolated Wi-Fi), run `放行局域网防火墙(管理员).bat` as Administrator to allow TCP `18765`, and try switching the LAN interface IP in the Phone Subtitles modal if your PC has multiple adapters.

**Why are `GameSub/` and `settings.json` missing from the repository?**
The former is a 7 GB+ third-party distribution that does not belong in Git; the latter holds machine-specific absolute paths and panel layouts and is a runtime artifact. `settings.example.json` is provided as a reference.

## Privacy & Disclaimers

- Everything runs locally: audio is never uploaded, the subtitle library is local, QR codes are generated offline, and the code contains no telemetry or outbound internet requests. The HTTP server binds to `0.0.0.0` by default to enable LAN phone viewing (set `lan_access: false` or pass `--host 127.0.0.1` to restrict it to loopback only).
- This project is not affiliated with Rockstar Games, Take-Two Interactive, or Sony Interactive Entertainment. GTA6, PlayStation, and related marks belong to their respective owners.
- Rights to `GameSub/` and its embedded runtime belong to the upstream authors and contributors. This repository does not include or redistribute them and is not responsible for how you obtain them; official channels are listed under [Official Distribution Channels](#official-distribution-channels). Users are responsible for ensuring that their copy is obtained and used in compliance with local law and the upstream license.
- This project is provided "as is", without warranties of any kind; use it at your own risk.

## License

This project is licensed under the [Apache License 2.0](LICENSE). You are free to use, modify, and redistribute it, including for commercial purposes, provided you meet the attribution requirements:

- Retain `LICENSE`, `NOTICE`, and the copyright notices in the source code.
- State that you changed the files you modified.
- Keep a reference to the original project in derivative works: https://github.com/0001c/gta6-subtitle-monitor — copyright `0001c`.

The full terms are in [LICENSE](LICENSE). Third-party components such as `GameSub/` are not covered by this license and remain the property of their respective owners.

## Third-Party Components

- Runtime dependencies: `numpy`, `sounddevice`, `pyaudiowpatch` (bundled in GameSub `libs/`, or install via `pip`).
- Library data and subtitles: published by the upstream [Veyra-LocalizationPlus](https://github.com/liusihang/Veyra-LocalizationPlus) project (GPL-3.0); matching subtitle packs are at [GTAVI-LocalizationPlus-Translations](https://github.com/liusihang/GTAVI-LocalizationPlus-Translations).
- Audio fingerprinting is based on `audfprint` by Dan Ellis / Columbia University / Google (MIT License; see `licenses/LICENSE-audfprint.txt` in GameSub).
