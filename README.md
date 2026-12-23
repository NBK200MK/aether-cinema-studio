<div align="center">

<img src="assets/aether_hero.png" alt="Aether Cinema Studio Banner" width="100%"/>

<br/>

[![Python 3.11-3.15](https://img.shields.io/badge/Python-3.11%E2%80%933.15_Stdlib_Only-0A84FF?style=for-the-badge&logo=python&logoColor=white)](#-quick-start--what-you-need)
[![Zero pip Packages](https://img.shields.io/badge/pip_install-ZERO_Packages-30D158?style=for-the-badge)](#-9-native-strip--smart-light-protocols)
[![LIFX 12Hz Guard](https://img.shields.io/badge/Firmware_Safe-12Hz_Coalescer-FF9F0A?style=for-the-badge)](#-security-anti-lockup-pacing--secret-leak-shield)
[![Security Hardened](https://img.shields.io/badge/Security-Win32_DPAPI_%2B_RAM_Quarantine-E040FB?style=for-the-badge)](#-security-anti-lockup-pacing--secret-leak-shield)
[![License: MIT](https://img.shields.io/badge/License-MIT-F5F7FA?style=for-the-badge)](LICENSE)

**Semantic dark-room cinema lighting, cheap generic RGB strip swarms, handheld thumbstick RGB, and retro-phosphor Rainmeter telemetry driven directly from `.srt` subtitles.**  
*No HDMI passthrough boxes. No HDCP blackouts. No Lenovo Legion Space bloatware. No API billing keys.*

</div>

---


### New in `v1.7.3` — Complete Air-Gap Port
- **Air-Gap Microphone Dialogue Auto-Sync (`aether_acoustic_sync.py`):** Compiles loaded `.srt` lines into an offline Windows Speech phrase grammar so your handheld/PC mic hears movie dialogue across the room and auto-locks + plays cues hands-free (even after fast-forwarding Netflix/Prime).
- **Auto-Run P31 Floating Visualizer HUD (`aether_visualizer_widget.py`):** Built-in `RUN VISUALIZER ON PLAY` radio selector (`Off` | `P31 HUD Widget` | `Rainmeter + Widget`) automatically launches a low-glare translucent HUD (`SONAR_RADAR`, `CRT_OSCILLOSCOPE`, `SPECTRUM_BARS`, `HORIZON_PULSE`) during playback.
- **AI Visualizer Skin Designer:** Clicking `1. Copy Prompt for Any AI` now asks Grok, Claude, ChatGPT, or Gemini to design **both** the 8 room-lighting states **and** an in-universe `visualizer_skin` + custom telemetry gauges for that film.
- **Native Zero-OpenRGB Legion Go 2 Thumbstick Driver:** Speaks 64-byte HID Report `0x05` directly to `VID_17EF` via Win32 `hid.dll` & SteamOS/Linux `/dev/hidraw`.

---

## ⚡ Why Subtitles Beat HDMI Passthrough

HDMI sync boxes average the outer 5% of edge pixels—breaking on streaming HDCP DRM, washing out Mini-LED/OLED black floors with bright sky glare, and missing off-screen tension completely.

**Aether Cinema Studio (`v1.7.3`)** treats a plain `.srt` subtitle file (especially Hearing-Impaired **SDH** tracks with `[SONAR PINGING]`, `[HULL CREAKING]`, `[ALARM BLARING]`) as a **timecoded lighting screenplay**, keeping room illumination inside a calibrated **14%–48% chiaroscuro brightness envelope**.

---

## 🚀 Quick Start & What You Need (Zero `pip` Installs!)

1. Download **`Aether_Cinema_Studio_v1.4.1.zip`** from [**Releases**](../../releases) (or `git clone https://github.com/NBK200MK/aether-cinema-studio.git`).
2. Double-click **`Install_Aether_Cinema.bat`** (or run `python install_aether_cinema.py`).
   * *Note on Windows SmartScreen:* Because open-source `.bat`/`.py` scripts are plain text rather than Microsoft EV-signed `.exe` binaries, click **More info -> Run anyway** if prompted (or inspect the source and run `python install_aether_cinema.py` directly).

### Do I Need to Download OpenRGB or Anything Else?

**Only Python 3.11+ is required.** All 8 Wi-Fi smart-light and USB serial LED strip drivers speak raw binary/JSON packets directly from Python's built-in standard library. Companion tools are **100% optional** depending on your hardware:

| Software | Required? | Official Link / `winget` | When Do You Need It? |
| :--- | :---: | :--- | :--- |
| **Python 3.11+ (Windows)** | **REQUIRED** | [python.org](https://www.python.org/downloads/windows/) (`winget install Python.Python.3.13`) | Runs the entire Studio GUI, cue compiler, DPAPI vault, and direct Wi-Fi/USB strip drivers (includes `tkinter` — **zero `pip` packages**). |
| **OpenRGB** | *Optional* | [openrgb.org](https://openrgb.org/) (`winget install CalcProgrammer1.OpenRGB`) | **Only** if you want to control **Lenovo Legion Go / Go 2 thumbstick rings**, RGB keyboards/mice, or motherboard 5V ARGB headers (`SDK Server` tab -> `Start Server` on port `6742`). *Not needed for LIFX, WLED, MagicHome, USB Adalight, WiZ, Govee, Yeelight, or Home Assistant!* |
| **Rainmeter** | *Optional* | [rainmeter.net](https://www.rainmeter.net/) (`winget install Rainmeter.Rainmeter`) | **Only** if you want desktop cyberdeck HUD widgets reading live phosphor variables from `abyss_cue_bridge.inc`. |
| **FFmpeg** | *Optional* | [gyan.dev/ffmpeg](https://www.gyan.dev/ffmpeg/builds/) (`winget install Gyan.FFmpeg`) | **Only** if you want 1-click offline subtitle extraction from local `.mkv` / `.mp4` video files. |

---

## 📸 Visual Tour & Live Telemetry Previews

| Studio GUI & Timeline Scrubber | 9-Protocol Lights & Strips Swarm | P31 Phosphor Rainmeter HUD |
| :---: | :---: | :---: |
| <img src="assets/preview_studio_gui.png" alt="Studio GUI" width="100%"/> | <img src="assets/preview_strip_swarm.png" alt="Swarm Matrix" width="100%"/> | <img src="assets/preview_rainmeter_hud.png" alt="Rainmeter HUD" width="100%"/> |


<div align="center">
  <img src="assets/aether_live_demo.gif" alt="Live Dark-Room Demo on Odyssey Ark + Legion Go 2" width="92%"/>
</div>

> *Live dark-room hardware showcase video (*The Abyss* Special Edition on Mini-LED + LIFX + Legion Go 2) dropping shortly.*

---

## 🏗 Architecture (High Level)

```mermaid
flowchart LR
    SRT[".srt / SDH Subtitle Track"] --> Quarantine["RAM Malware Quarantine\n(aether_safe_subtitles.py)"]
    Quarantine --> Compiler["Semantic Cue Compiler\n(aether_cue_compiler.py)"]
    AI["Zero-Key Any-AI DOP Bridge\n(Claude / Grok / GPT / Gemini)"] -.->|"Optional JSON Grade"| Compiler
    Studio["Aether Cinema Studio GUI\n(aether_cinema_studio.py)"] --> Compiler
    Studio --> Vault["Win32 DPAPI Secret Vault\n(aether_secret_vault.py)"]
    Compiler --> Bridge["12Hz Single-Flight Coalescer\n(aether_hardware_bridge.py)"]
    Bridge --> Protocols{"9 Native Protocols\n(Pure Python Stdlib)"}
    Protocols --> WLED["WLED :21324 & USB Adalight"]
    Protocols --> OpenRGB["OpenRGB SDK :6742\n(Go 2 Sticks / PC ARGB)"]
    Protocols --> LAN["LIFX / MagicHome / WiZ /\nGovee / Yeelight / HA"]
    Bridge --> Rainmeter["Rainmeter P31 Bus\n(abyss_cue_bridge.inc)"]
```

---

## 💡 9 Native Strip & Smart-Light Protocols (Pure Python Stdlib)

Click **`💡 Lights & Strips Swarm…`** in the top bar (or **`🔍 1-Click Auto-Scan LAN & USB`**) to mix any number of cheap generic RGB strips and smart bulbs across 5 spatial zone roles (`ROOM_ENVELOPE`, `GRADIENT_SWEEP`, `PHOSPHOR_PRIMARY`, `PHOSPHOR_SECONDARY`, `STICK_ACCENT`):

| Protocol Key | Supported Strips & Smart Lights | Wire Transport (Zero `pip` Libraries) |
| :--- | :--- | :--- |
| `wled_udp` | **$5–$12 ESP8266/ESP32 + WS2812B/SK6812 Addressable Strips** | UDP `:21324` (`DRGB` up to 490px/strip + 2-color pixel gradients) |
| `magichome_tcp` | **$7–$14 MagicHome / Flux-LED / Zengge Wi-Fi 5050 RGB Strips** | TCP `:5577` (8-byte `0x31` RGB + modulo-256 checksum + auto wake) |
| `usb_adalight` | **$9–$15 Generic USB PC Ambient Strips (CH340 / Arduino / RP2040)** | Win32 `kernel32.dll` `COM1–32` @ 115200 (`Ada` XOR header — zero `pyserial`) |
| `legion_go_hid` | **Lenovo Legion Go / Go 2 Thumbstick Rings (Zero OpenRGB Needed!)** | Direct Win32 `hid.dll` `VID_17EF` (`0xFFA0` 64B Report `0x05` + 12Hz Guard) |
| `openrgb_tcp` | **RGB Keyboards, Mice & PC Motherboard 5V ARGB Headers** | TCP `127.0.0.1:6742` (Native `ORGB` binary SDK protocol) |
| `lifx_udp` | **LIFX Smart Bulbs, Beams & Z-Strips** | UDP `:56700` (49B `SetColor` + 42B `SetPower` + 12Hz Anti-Lockup Coalescer) |
| `wiz_udp` | **$8 WiZ / Philips Smart Wi-Fi Bulbs & Strips** | UDP `:38899` (Local JSON `setPilot` + 10–100% hardware dimming) |
| `govee_udp` | **Govee Wi-Fi RGBIC Strips & Bars** *(enable LAN Control in Govee app)* | UDP `:4003` (`colorwc` + `brightness`, multicast discovery `:4001`) |
| `yeelight_tcp` | **Yeelight / Xiaomi Strips & Bulbs** *(enable LAN Control)* | TCP `:55443` (JSON-RPC `set_rgb` with hardware `smooth` crossfade) |
| `ha_webhook` | **Tuya / SmartLife, Philips Hue, Kasa / Tapo, Nanoleaf, Matter, Zigbee** | Home Assistant Local Webhook / REST (Token DPAPI-encrypted out-of-repo) |

---

## 🎨 Zero-Key "Any-AI" Master Cinematographer Bridge

Works **100% offline** out of the box. Want a bespoke palette tailored to *any* film's actual Director of Photography without paying for API keys?
1. Type any movie/series/anime in the cyan **`TARGET FILM / SHOW`** box (or load its `.srt` so it auto-fills) and click **`1. Copy Prompt for Any AI`**.
2. Paste into **Grok, Claude, ChatGPT, or Gemini** in your web browser.
3. Copy the AI's JSON reply and click **`2. Paste & Apply AI Palette`** — hot-upgrades all 8 narrative states and live lights immediately.

---

## 🛡 Security, Anti-Lockup Pacing & Secret-Leak Shield

- **12Hz Firmware Anti-Lockup Coalescer (`aether_hardware_bridge.py`):** Single-flight Latest-Wins queue + 85ms LIFX token-bucket floor (`ack_required=0` + rolling `uint8` sequence numbers) prevents Wi-Fi bulb microcontroller buffer lockups even under violent timeline scrubbing.
- **RAM-Only Malware Quarantine (`aether_safe_subtitles.py`):** Inspects `.srt` and `.zip` archives purely in memory—blocking `MZ`/`.exe`/`.lnk`/`.vbs`/`.msi` binaries, 80:1 zip bombs, password-encrypted ZIPs, Unicode RTLO (`U+202E`) spoofing, ClickFix PowerShell lures, DNS-rebinding SSRF, and Rainmeter `[!Bang]` macro injections.
- **Out-of-Repo Win32 DPAPI Vault (`aether_secret_vault.py`):** Optional API keys and local LAN strip IPs are encrypted via Windows `CryptProtectData` (`crypt32.dll`) outside the Git repository in `%LOCALAPPDATA%\AetherCinemaStudio\vault.dpapi.json`.

---

## ❓ FAQ

**Does this work with Netflix, Disney+, Prime Video, or Plex?**  
Yes! Because Aether is 100% air-gapped from your HDMI signal, HDCP DRM never blocks it. Drop in an `.srt` file (or rip one offline from local media via FFmpeg) and align the clock once with the slider.

**Will it work without OpenRGB or Rainmeter?**  
Yes. OpenRGB and Rainmeter are completely optional. All 8 Wi-Fi and USB strip protocols run directly from Python's standard library.

**Is this Windows-only right now?**  
The turnkey installer, Win32 DPAPI vault (`crypt32.dll`), and zero-`pyserial` USB Adalight COM driver target Windows 11, while the core UDP/TCP lighting drivers and cue compiler are pure portable Python.

---

## 🗺 Roadmap

- [x] 9 native zero-`pip` smart-light & generic LED strip protocols (`v1.4.1`)
- [x] Universal Any-Movie ASC / Company-3 Master Colorist Bridge (`v1.4.2`)
- [x] Native Zero-OpenRGB Lenovo Legion Go 2 Direct Win32 HID Thumbstick Driver (`v1.4.3`)
- [x] Cross-platform Linux / SteamOS / macOS vault, POSIX `termios` Adalight & `/dev/hidraw` Go 2 driver (`v1.7.3`)
- [x] Zero-`pip` real-time Win32 `winmm.dll` / PulseAudio PCM audio-peak reactivity fallback (`v1.7.3`)
- [x] Bundled `AetherCinemaHUD_v1.5.0.rmskin` P31-phosphor Rainmeter cyberdeck HUD package (`v1.7.3`)
- [x] Multi-room spatial wave delay (`02500ms`) & `CINEMA_S_CURVE` / `CRT_PHOSPHOR_DECAY` easing (`v1.7.3`)

---

## 🙏 Credits, Protocols & Open-Source Acknowledgments

Aether Cinema Studio stands on the shoulders of open protocols and brilliant community maintainers:

- **[OpenRGB](https://openrgb.org/) ([GitLab](https://gitlab.com/CalcProgrammer1/OpenRGB))** — **Adam Honse (`CalcProgrammer1`)** and the OpenRGB contributors for reverse-engineering vendor-free RGB control and designing the `ORGB` SDK protocol.
- **[WLED](https://kno.wled.ge/) ([GitHub](https://github.com/Aircoookie/WLED))** — **Christian Schwinne (`Aircoookie`)** and contributors for the `DRGB` realtime UDP addressable LED firmware.
- **[LIFX LAN Protocol](https://lan.developer.lifx.com/)** — LIFX Engineering for publishing and maintaining a rock-solid local binary UDP specification.
- **[Adalight](https://learn.adafruit.com/adalight-diy-ambient-tv-lighting)** — **Phillip Burgess & Adafruit Industries** for the open `Ada` serial LED framing specification.
- **[Rainmeter](https://www.rainmeter.net/)** — The Rainmeter team for lightweight Windows desktop telemetry customization.
- **[FFmpeg](https://ffmpeg.org/)** — Fabrice Bellard and the FFmpeg team for universal media container demuxing.
- **[Home Assistant](https://www.home-assistant.io/)** — Nabu Casa and the open-source smart-home community.
- **[OpenSubtitles REST API](https://www.opensubtitles.com/en/consumers)** & **[SubDL API](https://subdl.com/panel/api)** — For clean JSON subtitle endpoints that keep users off malvertising web pages.

## 🤝 Contributing & License

Contributions keeping our zero-`pip` stdlib philosophy are welcome! See **[CONTRIBUTING.md](CONTRIBUTING.md)**, **[CHANGELOG.md](CHANGELOG.md)**, and **[SECURITY.md](SECURITY.md)**.  
Released under the **[MIT License](LICENSE)** — fork it, mod your handheld, own your stack.
