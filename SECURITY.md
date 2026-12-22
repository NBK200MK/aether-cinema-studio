# Security & Firmware Safety Policy (`v1.4.1`)

- **RAM Subtitle Quarantine (`aether_safe_subtitles.py`):** Blocks executables, scripts, 80:1 zip bombs, RTLO spoofing, SSRF, and Rainmeter `[!Bang]` injections.
- **Out-of-Repo DPAPI Vault (`aether_secret_vault.py`):** Encrypts API keys, Home Assistant tokens, and local LAN strip IPs outside the Git repository.
- **Anti-Lockup Microcontroller Pacing (`aether_hardware_bridge.py`):** Single-flight Latest-Wins coalescing + 85ms LIFX UDP token-bucket floor prevents Wi-Fi bulb MCU ring-buffer lockups.
