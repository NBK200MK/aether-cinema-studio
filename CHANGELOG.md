# Changelog

All notable changes to **Aether Cinema Studio** will be documented in this file.

## [1.7.2] - 2026-12-23

### Added
- **Fullscreen 3D Seafloor Bathymetry & Sonar Cyberdeck HUD (`v1.7.0`):** 24 FPS fullscreen topographic canyon mesh, rotating P31 sonar array, hydrophone waveform scope, `[SDH]` klaxon banners, and AI-designable `BENTHIC_SEAFLOOR` skin mode.
- **TTK Master Playback Clock & Crane-Crash Klaxon Escalator (`v1.7.1v1.7.2`):** Full Windows 11 `ttk` (`TButton`/`TScale`) clock synchronization, direct Wi-Fi subnet LIFX + Go 2 HID frame dispatch, and automatic `HULL_HAZARD` Red/Amber klaxon strobing on action/panic dialogue clusters.

## [1.6.1] - 2026-12-23

### Fixed
- Hardened `aether_acoustic_sync.py` and `aether_visualizer_widget.py` with pure-ASCII `\uXXXX` escapes so Windows console pastes never strip music-note or HUD button glyphs, restoring full ~1,400-phrase `.SRT` speech indexing.

## [1.6.0] - 2026-12-23

### Added
- **Air-Gap Microphone Dialogue Auto-Sync (`aether_acoustic_sync.py`):** Zero-`pip` offline Windows Speech-to-`.SRT` phrase engine that locks and auto-starts playback hands-free when movie dialogue plays
- **Auto-Run P31 Cyberdeck Visualizer Widget (`aether_visualizer_widget.py`):** Borderless always-on-top HUD overlay + `RUN VISUALIZER ON PLAY` radio selector (`Off` | `P31 HUD Widget` | `Rainmeter + Widget`)
- **AI Visualizer Skin Designer in OP Prompt:** Master Colorist prompt now generates custom `visualizer_skin` designs (`SONAR_RADAR`, `CRT_OSCILLOSCOPE`, `SPECTRUM_BARS`, `HORIZON_PULSE` + in-universe telemetry gauges) that hot-skin both the live widget and Rainmeter
- **LampArray `:9881` Peripheral Tap:** Restored localhost UDP `:9881` RGB broadcast compatibility

## [1.5.0] - 2026-12-23

### Added
- **Prime Video / Streaming Instant Sync Bar:** Search any spoken dialogue words or `HH:MM:SS` timestamp to snap the lighting clock + `-0.5s / +0.5s` micro-nudge buttons
- **Cross-Platform Linux / SteamOS / macOS Support:** POSIX `termios` USB Adalight serial, Linux `/dev/hidraw*` Legion Go 2 thumbstick driver, and PBKDF2-HMAC-SHA256 `0600` POSIX vault fallback
- **Zero-`pip` Live Audio Reactivity Fallback (`aether_audio_reactive.py`):** Native Win32 `winmm.dll` 16kHz PCM bass/transient envelope follower clamped inside `14%48%` brightness
- **Spatial Wave Delay & Crossfade Curves:** `CINEMA_S_CURVE`, `CRT_PHOSPHOR_DECAY`, and `TACTICAL_SNAP` curves + front-to-rear room propagation delay
- **Official Rainmeter HUD Package (`aether_rainmeter_skin.py`):** 1-click live Rainmeter skin installer & spec-compliant `AetherCinemaHUD_v1.5.0.rmskin` release package

## [1.4.3] - 2026-12-23

### Added
- **Native Zero-OpenRGB Lenovo Legion Go 2 Direct HID Driver (`legion_go_hid`):** Speaks 64-byte Report `0x05` (`SET_RGB_CFG 0x10`) directly to `VID_17EF&PID_61EB..61EE` (`UsagePage 0xFFA0`) via Win32 `hid.dll` with 12Hz MCU rate-limiting and automatic sleep/detach re-arming—no OpenRGB or Legion Space required

### Fixed
- Added explicit 64-bit `ctypes` Win32 `HANDLE` signatures for Python 3.11–3.15 stability
- Added Win32 single-instance mutex + clean `WM_DELETE_WINDOW` teardown so `pythonw.exe` never lingers in the background
- Hardened Any-AI JSON palette parser against wrapper objects, `"28%"` strings, `#RRGGBBAA` alpha hexes, and >48% brightness values

## [1.4.2] - 2026-12-22

### Added
- **Universal Any-Movie OP Master Cinematographer Bridge:** Inline `TARGET FILM / SHOW` + optional DOP/film-stock vibe bar directly inside Studio, auto-cleaning release filenames and generating ASC / Company-3 dark-room colorist prompts for any film, anime, series, or game
- **Community & Repo Polish Suite:** Added Mermaid architecture diagram, live GUI/Swarm/HUD visual previews, FAQ, Roadmap, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, and structured GitHub Issue Templates

### Fixed
- Resolved divider string literal typo in `aether_cue_compiler.py` and hoisted Studio UI hook initialization above `__main__` so GitHub Actions CI passes 8/8 checks cleanly

## [1.4.1] - 2026-12-22

### Added
- Initial public open-source release
- **9 Native Protocols (Pure Python Stdlib):** WLED (`:21324` DRGB gradients), MagicHome (`:5577`), USB Adalight (`Win32 COM`), OpenRGB (`:6742`), LIFX (`:56700`), WiZ (`:38899`), Govee LAN (`:4003`), Yeelight (`:55443`), and Home Assistant Webhooks/REST
- **12 Hz Anti-Lockup Coalescer:** Single-flight latest-wins queue + 85ms token-bucket pacing with rolling `uint8` sequences to protect Wi-Fi bulb microcontrollers during rapid timeline scrubbing
- **RAM-Only Subtitle Malware Quarantine:** In-memory screening against zip bombs, `MZ`/`.exe`/`.lnk` binaries, RTLO spoofing, ClickFix lures, DNS-rebinding SSRF, and Rainmeter `[!Bang]` injection
- **Out-of-Repo Win32 DPAPI Secret Vault:** Hardware-encrypted token & LAN IP storage via `crypt32.dll` + pre-commit secret blocker
- **Rainmeter Telemetry Bridge:** Atomic `abyss_state.json` + `abyss_cue_bridge.inc` output
- **Lenovo Legion Go / Go 2 Support:** Direct thumbstick ring control via OpenRGB SDK with zero Legion Space bloatware
- **Turnkey Two-Click Installer:** `Install_Aether_Cinema.bat` with 8/8 preflight verification and 1-Click *The Abyss* Demo Reel

