<div align="center">

<img src="assets/aether_hero.svg" alt="Aether Cinema Studio Banner" width="100%"/>

<br/>

[![Python 3.11-3.15](https://img.shields.io/badge/Python-3.11%E2%80%933.15_Stdlib_Only-0A84FF?style=for-the-badge&logo=python&logoColor=white)](#-quick-start--what-you-need)
[![Zero pip Packages](https://img.shields.io/badge/pip_install-ZERO_Packages-30D158?style=for-the-badge)](#-9-native-strip--smart-light-protocols)
[![LIFX 12Hz Guard](https://img.shields.io/badge/Firmware_Safe-12Hz_Coalescer-FF9F0A?style=for-the-badge)](#-anti-lockup-firmware-pacing-v141)
[![Security Hardened](https://img.shields.io/badge/Security-Win32_DPAPI_%2B_RAM_Quarantine-E040FB?style=for-the-badge)](#-security--anti-malware-quarantine)
[![License: MIT](https://img.shields.io/badge/License-MIT-F5F7FA?style=for-the-badge)](LICENSE)

**Semantic dark-room cinema lighting, cheap generic RGB strip swarms, handheld thumbstick RGB, and retro-phosphor Rainmeter telemetry driven directly from `.srt` subtitles.**  
*No HDMI passthrough boxes. No HDCP blackouts. No Lenovo Legion Space bloatware. No API billing keys.*

</div>

---

## ⚡ Why Subtitles Beat HDMI Passthrough

HDMI sync boxes average the outer 5% of edge pixels—breaking on streaming HDCP DRM, washing out Mini-LED/OLED black floors with bright sky glare, and missing off-screen tension completely.

**Aether Cinema Studio (`v1.4.1`)** treats a plain `.srt` subtitle file (especially Hearing-Impaired **SDH** tracks with `[SONAR PINGING]`, `[HULL CREAKING]`, `[ALARM BLARING]`) as a **timecoded lighting screenplay**, keeping room illumination inside a calibrated **15%–48% chiaroscuro brightness envelope**.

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

## 💡 9 Native Strip & Smart-Light Protocols (Pure Python Stdlib)

Click **`💡 Lights & Strips Swarm…`** in the top bar (or **`🔍 1-Click Auto-Scan LAN & USB`**) to mix any number of cheap generic RGB strips and smart bulbs across 5 spatial zone roles (`ROOM_ENVELOPE`, `GRADIENT_SWEEP`, `PHOSPHOR_PRIMARY`, `PHOSPHOR_SECONDARY`, `STICK_ACCENT`):

| Protocol Key | Supported Strips & Smart Lights | Wire Transport (Zero `pip` Libraries) |
| :--- | :--- | :--- |
| `wled_udp` | **$5–$12 ESP8266/ESP32 + WS2812B/SK6812 Addressable Strips** | UDP `:21324` (`DRGB` up to 490px/strip + 2-color pixel gradients) |
| `magichome_tcp` | **$7–$14 MagicHome / Flux-LED / Zengge Wi-Fi 5050 RGB Strips** | TCP `:5577` (8-byte `0x31` RGB + modulo-256 checksum + auto wake) |
| `usb_adalight` | **$9–$15 Generic USB PC Ambient Strips (CH340 / Arduino / RP2040)** | Win32 `kernel32.dll` `COM1–32` @ 115200 (`Ada` XOR header — zero `pyserial`) |
| `openrgb_tcp` | **Lenovo Legion Go 2 Sticks, Keyboards & PC Motherboard ARGB** | TCP `127.0.0.1:6742` (Native `ORGB` binary SDK protocol) |
| `lifx_udp` | **LIFX Smart Bulbs, Beams & Z-Strips** | UDP `:56700` (49B `SetColor` + 42B `SetPower` + 12Hz Anti-Lockup Coalescer) |
| `wiz_udp` | **$8 WiZ / Philips Smart Wi-Fi Bulbs & Strips** | UDP `:38899` (Local JSON `setPilot` + 10–100% hardware dimming) |
| `govee_udp` | **Govee Wi-Fi RGBIC Strips & Bars** *(enable LAN Control in Govee app)* | UDP `:4003` (`colorwc` + `brightness`, multicast discovery `:4001`) |
| `yeelight_tcp` | **Yeelight / Xiaomi Strips & Bulbs** *(enable LAN Control)* | TCP `:55443` (JSON-RPC `set_rgb` with hardware `smooth` crossfade) |
| `ha_webhook` | **Tuya / SmartLife, Philips Hue, Kasa / Tapo, Nanoleaf, Matter, Zigbee** | Home Assistant Local Webhook / REST (Token DPAPI-encrypted out-of-repo) |

---

## 🎨 Zero-Key "Any-AI" Colorist Bridge

Works **100% offline** out of the box. Want a bespoke palette tailored to a film's actual Director of Photography without paying for API keys?
1. Click **`1. Copy Prompt for Any AI`** — copies a self-contained Master Film Colorist brief with 12 sampled `.srt` beats.
2. Paste into **Grok, Claude, ChatGPT, or Gemini** in your web browser.
3. Copy the AI's JSON reply and click **`2. Paste & Apply AI Palette`** — hot-upgrades all 8 narrative states and live lights immediately.

---

## 🛡 Security, Anti-Lockup Pacing & Secret-Leak Shield

- **12Hz Firmware Anti-Lockup Coalescer (`aether_hardware_bridge.py`):** Single-flight Latest-Wins queue + 85ms LIFX token-bucket floor (`ack_required=0` + rolling `uint8` sequence numbers) prevents Wi-Fi bulb microcontroller buffer lockups even under violent timeline scrubbing.
- **RAM-Only Malware Quarantine (`aether_safe_subtitles.py`):** Inspects `.srt` and `.zip` archives purely in memory—blocking `MZ`/`.exe`/`.lnk`/`.vbs`/`.msi` binaries, 80:1 zip bombs, password-encrypted ZIPs, Unicode RTLO (`U+202E`) spoofing, ClickFix PowerShell lures, DNS-rebinding SSRF, and Rainmeter `[!Bang]` macro injections.
- **Out-of-Repo Win32 DPAPI Vault (`aether_secret_vault.py`):** Optional API keys and local LAN strip IPs are encrypted via Windows `CryptProtectData` (`crypt32.dll`) outside the Git repository in `%LOCALAPPDATA%\AetherCinemaStudio\vault.dpapi.json`.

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

## 📜 License

Released under the **[MIT License](LICENSE)** — fork it, mod your handheld, own your stack.
