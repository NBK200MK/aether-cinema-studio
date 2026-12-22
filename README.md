<div align="center">

<img src="assets/aether_hero.svg" alt="Aether Cinema Studio Banner" width="100%"/>

<br/>

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%E2%80%933.15_Stdlib_Only-0A84FF?style=for-the-badge&logo=python&logoColor=white)](#quick-start)
[![Zero Dependencies](https://img.shields.io/badge/pip_install-ZERO_Packages-30D158?style=for-the-badge)](#supported-rgb-strips--smart-lights)
[![LIFX Anti-Flood Guard](https://img.shields.io/badge/Firmware_Safe-12Hz_Coalesced_Pacing-FF9F0A?style=for-the-badge)](#anti-lockup-firmware-pacing)
[![Security Hardened](https://img.shields.io/badge/Security-DPAPI_Vault_%2B_RAM_Quarantine-BF5AF2?style=for-the-badge)](#security)

**Semantic dark-room cinema lighting, cheap RGB strip swarms, handheld thumbstick RGB, and Rainmeter HUD telemetry driven from `.srt` subtitles.**
</div>

---

## Supported RGB Strips & Smart Lights (9 Native Protocols, Zero `pip` Installs)

Click **`💡 Lights & Strips Swarm…`** in the top bar (or **`🔍 1-Click Auto-Scan LAN & USB`**) to run any number of cheap RGB strips and smart bulbs together:

| Protocol | Supported Strips & Smart Lights | Wire Transport (Pure Python Stdlib) |
| :--- | :--- | :--- |
| `wled_udp` | **$5–$12 ESP32/ESP8266 + WS2812B/SK6812 Addressable Strips** | UDP `:21324` (`DRGB` up to 490px/strip + 2-color `GRADIENT_SWEEP`) |
| `magichome_tcp` | **$7–$14 MagicHome / Flux-LED / Zengge Wi-Fi 5050 RGB Strips** | TCP `:5577` (8-byte `0x31` RGB + checksum + auto power-on) |
| `usb_adalight` | **$9–$15 Generic USB PC Ambient Strips (CH340 / Arduino)** | Win32 `kernel32.dll` `COM1–32` @ 115200 (`Ada` header — zero `pyserial`) |
| `wiz_udp` | **$8 WiZ / Philips Smart Wi-Fi Bulbs & Strips** | UDP `:38899` (`setPilot` local JSON + dimming) |
| `govee_udp` | **Govee LAN-Control Wi-Fi RGBIC Strips & Light Bars** | UDP `:4003` (`colorwc` + `brightness`, multicast scan `:4001`) |
| `yeelight_tcp` | **Yeelight / Xiaomi LAN-Control Strips & Bulbs** | TCP `:55443` (JSON-RPC smooth hardware crossfade) |
| `lifx_udp` | **LIFX Smart Bulbs, Beams & Z-Strips** | UDP `:56700` (49B `SetColor` + 42B `SetPower` + 12Hz Anti-Flood Guard) |
| `openrgb_tcp` | **Legion Go 2 Thumbsticks, Keyboards & PC Motherboard ARGB** | TCP `127.0.0.1:6742` (`ORGB` binary SDK packets) |
| `ha_webhook` | **Tuya / SmartLife, Philips Hue, Kasa/Tapo, Nanoleaf, Matter, Zigbee** | Home Assistant Local Webhook / REST (Token DPAPI-encrypted out-of-repo) |

## Anti-Lockup Firmware Pacing
Smart bulbs and cheap ESP8266/ESP32 controllers lock up their Wi-Fi microcontrollers if flooded above 20 packets/sec or hit with ACK-queue storms. `aether_hardware_bridge.py` (`v1.4.1`) uses a **Single-Flight Latest-Wins Coalescer**, fire-and-forget (`ack_required=0`) rolling uint8 sequence frames, ephemeral OS client ports (zero daemon port collisions), and a strict `<12 Hz` per-bulb floor.

## Quick Start
Double-click **`Install_Aether_Cinema.bat`** (or run `python install_aether_cinema.py`).
