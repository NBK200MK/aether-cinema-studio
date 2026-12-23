#!/usr/bin/env python3
r"""
Aether Cinema Studio v1.4 — "OP SPELL" Standalone Release Edition
Universal Air-Gapped Movie Lighting, Handheld RGB & Cyberdeck Telemetry Studio

Built for Windows 11 / Lenovo Legion Go & Go 2 / OpenRGB / LIFX LAN / Rainmeter HUDs.
Zero external pip dependencies — pure Python 3.11–3.15 stdlib.

v1.4 First-Principles & Red/Blue-Team Upgrades:
  1. High-DPI Per-Monitor v2 Awareness: Crisp typography & hitboxes on both 150%-scaled
     4K Mini-LED displays (e.g., 55" Odyssey Ark) and 8.8" Legion Go 2 handheld panels.
  2. Built-in Direct Hardware Actuator (`aether_hardware_bridge.py`):
     Broadcasts native LIFX LAN UDP 56700 HSBK packets + OpenRGB TCP 6742 thumbstick RGB
     packets directly out of the box — so ANY r/LegionGo user gets instant room & stick
     lighting without needing private GibsonSuite daemons or `pip` libraries!
  3. Built-in 1-Click Demo Reel + Live Auto-Play Clock (`▶ Play Live Clock`):
     Test the entire rig in 2 clicks on first launch with zero `.srt` files or API keys,
     OR press Play alongside Netflix/Blu-ray/streaming to run synchronized wall-clock cues!
  4. Non-Blocking Worker Threads + Hardened RAM Quarantine (`aether_safe_subtitles.py` v1.4):
     UI never freezes during API searches or FFmpeg rips; blocks zip bombs, RTLO Unicode
     spoofing, open-redirect hijacks, disguised `.exe`/`.lnk`/`.vbs`, and Rainmeter bang injections.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

# Enable Per-Monitor DPI Awareness v2 BEFORE creating any Tk window (fixes Win11 144-DPI blur/clipping)
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

try:
    import aether_cue_compiler as acc
    import aether_safe_subtitles as safe_subs
    import aether_hardware_bridge as hw_bridge
    import aether_secret_vault as secret_vault
except ImportError as exc:
    raise SystemExit(
        f"Missing core module ({exc}). Keep aether_cinema_studio.py, aether_cue_compiler.py, "
        "aether_safe_subtitles.py, and aether_hardware_bridge.py in the same folder."
    ) from exc


APP_TITLE = "Aether Cinema Studio"
APP_VERSION = "1.4.0"

GIBSON_DEFAULT = Path(os.environ.get("AETHER_SUITE_DIR") or (Path.home() / "GibsonSuite"))
PORTABLE_ROOT = GIBSON_DEFAULT if GIBSON_DEFAULT.exists() else Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Local Settings & API Key Persistence (Git-Ignored)
# ---------------------------------------------------------------------------

def load_provider_keys(suite_dir: Path) -> dict[str, Any]:
    """Loads API keys, HA bridge token, & multi-strip fleet from out-of-repo Windows DPAPI Vault."""
    return secret_vault.load_vault_credentials(legacy_repo_dir=suite_dir)


def save_provider_keys(
    suite_dir: Path,
    opensub_key: str,
    subdl_key: str,
    lifx_ip: str = "255.255.255.255",
    bridge_auth_token: str = "",
    lighting_fleet: list[dict[str, Any]] | None = None,
) -> Path:
    """Encrypts credentials + local strip fleet outside the Git repo via Windows DPAPI."""
    return secret_vault.save_vault_credentials(
        opensubtitles_key=opensub_key,
        subdl_key=subdl_key,
        lifx_target_ip=lifx_ip,
        bridge_auth_token=bridge_auth_token,
        lighting_fleet=lighting_fleet,
        legacy_repo_dir=suite_dir,
    )


# ---------------------------------------------------------------------------
# Universal Copy-Paste AI Prompt Generator & Resilient Response Parser
# ---------------------------------------------------------------------------

def build_universal_ai_prompt(manifest: dict[str, Any]) -> str:
    title = manifest.get("title", "Unknown Film")
    states = manifest.get("states", {})
    timeline = manifest.get("timeline", [])

    step = max(1, len(timeline) // 12) if timeline else 1
    sampled_scenes = [
        {
            "tc": w["start_tc"][:8],
            "archetype": w["state"],
            "tags": w.get("sdh_tags", [])[:3],
            "line": w.get("anchor_dialogue", "")[:100],
        }
        for w in timeline[::step][:12]
    ]

    state_keys = list(states.keys())

    return f"""You are a Master Film Colorist and Director of Photography lighting designer.
I am configuring an air-gapped dark-room home cinema lighting & cyberdeck HUD rig (LIFX smart bulbs + Lenovo Legion Go 2 RGB thumbsticks + phosphor HUD) for the movie:

MOVIE: "{title}"

Below are the 8 narrative lighting states my rig uses, followed by sampled subtitle beats from my .srt file:
STATE KEYS: {json.dumps(state_keys)}
SAMPLED SCENES:
{json.dumps(sampled_scenes, indent=2)}

TASK:
Design a cohesive, authentic color palette tailored specifically to "{title}"'s actual cinematography and emotional tone.
- Keep `lifx_hsbk` brightness (the 3rd number) between 15 and 48 so dark-room Mini-LED/OLED black levels stay deep and punchy.
- `lifx_hsbk` format is `[hue_0_to_360, saturation_0_to_100, brightness_15_to_48, kelvin_2000_to_6500]`.
- `hud_header` must be a crisp retro-futuristic telemetry label (`SECTOR // MOOD`, max 30 chars) inspired by "{title}".
- `phosphor_primary` (HUD text/accent) and `stick_rgb` (controller thumbstick rings) must be saturated 6-digit `#RRGGBB` hex codes.

Reply ONLY with a single valid JSON block matching this exact structure (include all 8 state keys, no extra commentary needed):

```json
{{
  "ABYSSAL_ISOLATION": {{
    "hud_header": "EXAMPLE // DEEP VOID",
    "lifx_hsbk": [205, 88, 18, 3500],
    "phosphor_primary": "#00D8FF",
    "stick_rgb": "#004C99"
  }}
}}
```"""


def apply_pasted_ai_palette(manifest: dict[str, Any], raw_clipboard_text: str) -> tuple[int, list[str]]:
    if not raw_clipboard_text or not raw_clipboard_text.strip():
        raise ValueError("Clipboard is empty. Copy the AI's JSON reply first.")
    if len(raw_clipboard_text) > 512 * 1024:
        raise ValueError("Clipboard text is unexpectedly huge (>512 KB). Copy only the AI's JSON block.")

    cleaned = (
        raw_clipboard_text.strip()
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        candidate = fence_match.group(1)
    else:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace == -1 or last_brace == -1 or last_brace <= first_brace:
            raise ValueError("Could not find a JSON object `{ ... }` in your clipboard.")
        candidate = cleaned[first_brace : last_brace + 1]

    candidate = re.sub(r",\s*([\}\]])", r"\1", candidate)

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Clipboard JSON could not be parsed: {exc.msg}") from exc

    if "states" in parsed and isinstance(parsed["states"], dict):
        parsed = parsed["states"]

    states = manifest.get("states", {})
    updated_keys: list[str] = []

    for st_key, patch in parsed.items():
        norm_key = str(st_key).strip().upper()
        if norm_key not in states or not isinstance(patch, dict):
            continue
        target = states[norm_key]

        if "hud_header" in patch and str(patch["hud_header"]).strip():
            safe_hdr = acc.sanitize_rainmeter_val(patch["hud_header"]).upper()[:36]
            if safe_hdr:
                target["hud_header"] = safe_hdr

        if "lifx_hsbk" in patch and isinstance(patch["lifx_hsbk"], (list, tuple)) and len(patch["lifx_hsbk"]) == 4:
            h, s, b, k = [int(round(float(v))) for v in patch["lifx_hsbk"]]
            target["lifx_hsbk"] = [
                h % 360,
                max(0, min(100, s)),
                max(10, min(60, b)),
                max(1500, min(9000, k)),
            ]
            target["lifx_lan_u16"] = acc.hsbk_to_lifx_lan_u16(target["lifx_hsbk"])

        if "phosphor_primary" in patch:
            ph = str(patch["phosphor_primary"]).strip().upper()
            if re.match(r"^#[0-9A-F]{6}$", ph):
                target["abyssprog_scheme"]["phosphor_primary"] = ph
                r, g, b = acc.hex_to_rgb(ph)
                target["abyssprog_scheme"]["rainmeter_rgb"] = f"{r},{g},{b}"

        if "phosphor_secondary" in patch:
            ps = str(patch["phosphor_secondary"]).strip().upper()
            if re.match(r"^#[0-9A-F]{6}$", ps):
                target["abyssprog_scheme"]["phosphor_secondary"] = ps

        if "stick_rgb" in patch:
            sr = str(patch["stick_rgb"]).strip().upper()
            if re.match(r"^#[0-9A-F]{6}$", sr):
                target["stick_rgb"] = sr
                target["stick_rgb_tuple"] = acc.hex_to_rgb(sr)

        updated_keys.append(norm_key)

    if not updated_keys:
        raise ValueError("Valid JSON found, but none of its keys matched the 8 narrative state names.")

    for win in manifest.get("timeline", []):
        sk = win.get("state")
        if sk in states:
            win["hud_header"] = states[sk]["hud_header"]

    manifest["compiler_mode"] = "universal_ai_paste_dop"
    manifest["ai_upgraded_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    return len(updated_keys), updated_keys


# ---------------------------------------------------------------------------
# Quarantine-Safe Hot-Loader & Bus Coordinator
# ---------------------------------------------------------------------------

class AetherCueHotLoader:
    def __init__(self, suite_dir: Path = PORTABLE_ROOT) -> None:
        self.suite_dir = Path(suite_dir)
        self.cues_dir = self.suite_dir / "cues"
        self.subs_dir = self.suite_dir / "subtitles_clean"
        self.cues_dir.mkdir(parents=True, exist_ok=True)
        self.subs_dir.mkdir(parents=True, exist_ok=True)
        self.pointer_file = self.suite_dir / "active_srt.txt"

        self.current_srt: Path | None = None
        self.current_srt_mtime: float = 0.0
        self.current_cues_path: Path | None = None
        self.current_cues_mtime: float = 0.0
        self.manifest: dict[str, Any] | None = None

    def ensure_loaded(self, srt_or_zip_path: Path | str, force_recompile: bool = False) -> dict[str, Any]:
        inp = Path(srt_or_zip_path).resolve()
        # Avoid re-quarantining every poll tick if file is already inside `subtitles_clean` and unchanged
        if inp.parent == self.subs_dir.resolve() and inp.suffix.lower() == ".srt" and inp.exists():
            clean_srt = inp
        else:
            clean_srt = safe_subs.quarantine_load_local_file(inp, output_dir=self.subs_dir)

        srt_mtime = clean_srt.stat().st_mtime
        inferred_title = re.sub(r"[._\-]+", " ", clean_srt.stem).strip().title()
        slug = acc.slugify(inferred_title)
        cues_path = self.cues_dir / f"{slug}_cues.json"

        if (
            not force_recompile
            and cues_path.exists()
            and cues_path.stat().st_mtime >= srt_mtime
        ):
            c_mtime = cues_path.stat().st_mtime
            if self.manifest is None or self.current_cues_path != cues_path or c_mtime != self.current_cues_mtime:
                self.manifest = json.loads(cues_path.read_text(encoding="utf-8"))
                self.current_srt = clean_srt
                self.current_srt_mtime = srt_mtime
                self.current_cues_path = cues_path
                self.current_cues_mtime = c_mtime
            return self.manifest

        self.manifest = acc.compile_srt_to_manifest(clean_srt, movie_title=inferred_title)
        safe_subs.atomic_write_text(cues_path, json.dumps(self.manifest, indent=2))
        self.current_srt = clean_srt
        self.current_srt_mtime = srt_mtime
        self.current_cues_path = cues_path
        self.current_cues_mtime = cues_path.stat().st_mtime
        return self.manifest

    def poll_pointer_and_sync(self, locked_sec: float | None = None) -> dict[str, Any] | None:
        if self.pointer_file.exists():
            raw_target = self.pointer_file.read_text(encoding="utf-8").strip().strip('"')
            if raw_target:
                candidate = Path(raw_target)
                if candidate.exists():
                    self.ensure_loaded(candidate)

        if self.manifest is not None and self.current_srt is not None:
            self.ensure_loaded(self.current_srt)
            if locked_sec is not None:
                acc.write_abyss_state_seed(self.manifest, locked_sec, self.suite_dir)
                return acc.lookup_state_at_timestamp(self.manifest, locked_sec)
        return None


# ---------------------------------------------------------------------------
# Steve-Jobs-Style Minimalist Dark UI (Win11 DWM Dark Mode + Direct HW Engine)
# ---------------------------------------------------------------------------

BG_WINDOW = "#0B0D10"
BG_CARD = "#14181F"
BG_CARD_ALT = "#1B202A"
FG_PRIMARY = "#F5F7FA"
FG_MUTED = "#8A94A6"
ACCENT_BLUE = "#0A84FF"
ACCENT_GREEN = "#30D158"
ACCENT_AMBER = "#FF9F0A"
ACCENT_CYAN = "#32ADE6"
BORDER_SUBTLE = "#262D3B"


def enable_win11_dark_titlebar(win: tk.Tk | tk.Toplevel) -> None:
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def hsbk_to_preview_hex(hsbk: list[int]) -> str:
    import colorsys
    h, s, b, _ = hsbk
    vis_v = min(1.0, 0.32 + (b / 100.0) * 0.68)
    r, g, bl = colorsys.hsv_to_rgb((h % 360) / 360.0, max(0.0, min(1.0, s / 100.0)), vis_v)
    return f"#{int(r * 255):02X}{int(g * 255):02X}{int(bl * 255):02X}"


class SafeSubtitleFinderDialog(tk.Toplevel):
    """Non-blocking Zero-Browser API Subtitle Finder."""

    def __init__(self, parent_app: "AetherCinemaApp") -> None:
        super().__init__(parent_app.root)
        self.parent_app = parent_app
        self.suite_dir = parent_app.suite_dir
        self.results_data: list[dict[str, Any]] = []

        self.title("Safe Subtitle Finder — Zero-Browser API & Quarantine Shield")
        self.geometry("780x530")
        self.configure(bg=BG_WINDOW)
        self.transient(parent_app.root)
        enable_win11_dark_titlebar(self)

        keys = load_provider_keys(self.suite_dir)
        self.os_key_var = tk.StringVar(value=keys["opensubtitles_api_key"])
        self.subdl_key_var = tk.StringVar(value=keys["subdl_api_key"])
        self.lifx_ip_var = tk.StringVar(value=keys["lifx_target_ip"])
        self.provider_var = tk.StringVar(
            value="subdl" if (keys["subdl_api_key"] and not keys["opensubtitles_api_key"]) else "opensubtitles"
        )
        self.query_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(
            value="Official HTTPS JSON APIs only — zero browser ads, host-pinned redirects, RAM-quarantined."
        )
        self._build_dialog()

    def _build_dialog(self) -> None:
        wrap = tk.Frame(self, bg=BG_WINDOW, padx=22, pady=16)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap, text="🛡  Zero-Browser Subtitle Search (Malware-Quarantined)",
            font=("Segoe UI Semibold", 14), fg=FG_PRIMARY, bg=BG_WINDOW, anchor="w",
        ).pack(fill="x")

        key_card = tk.Frame(wrap, bg=BG_CARD, padx=12, pady=10, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        key_card.pack(fill="x", pady=(10, 10))

        row_prov = tk.Frame(key_card, bg=BG_CARD)
        row_prov.pack(fill="x", pady=(0, 6))
        tk.Label(row_prov, text="Official API:", font=("Segoe UI Semibold", 9), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Radiobutton(
            row_prov, text="OpenSubtitles.com (Free REST Key)", variable=self.provider_var, value="opensubtitles",
            bg=BG_CARD, fg=FG_PRIMARY, selectcolor=BG_WINDOW, activebackground=BG_CARD, font=("Segoe UI", 9),
        ).pack(side="left", padx=(10, 14))
        tk.Radiobutton(
            row_prov, text="SubDL.com (Free API Key)", variable=self.provider_var, value="subdl",
            bg=BG_CARD, fg=FG_PRIMARY, selectcolor=BG_WINDOW, activebackground=BG_CARD, font=("Segoe UI", 9),
        ).pack(side="left")

        row_keys = tk.Frame(key_card, bg=BG_CARD)
        row_keys.pack(fill="x")
        tk.Label(row_keys, text="OpenSubtitles Key:", font=("Segoe UI", 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Entry(row_keys, textvariable=self.os_key_var, show="•", width=22, bg="#0D1015", fg=FG_PRIMARY, insertbackground=FG_PRIMARY, relief="flat").pack(side="left", padx=(6, 14))
        tk.Label(row_keys, text="SubDL Key:", font=("Segoe UI", 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Entry(row_keys, textvariable=self.subdl_key_var, show="•", width=22, bg="#0D1015", fg=FG_PRIMARY, insertbackground=FG_PRIMARY, relief="flat").pack(side="left", padx=(6, 10))
        tk.Button(
            row_keys, text="Save Keys Locally", command=self._save_keys,
            font=("Segoe UI Semibold", 8), fg=FG_PRIMARY, bg=BG_CARD_ALT, bd=0, padx=10, pady=4, cursor="hand2",
        ).pack(side="right")

        s_row = tk.Frame(wrap, bg=BG_WINDOW)
        s_row.pack(fill="x", pady=(2, 10))
        entry = tk.Entry(
            s_row, textvariable=self.query_var, font=("Segoe UI", 11),
            bg=BG_CARD, fg=FG_PRIMARY, insertbackground=FG_PRIMARY, relief="flat",
            highlightthickness=1, highlightbackground=BORDER_SUBTLE, highlightcolor=ACCENT_BLUE,
        )
        entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 10))
        entry.bind("<Return>", lambda _e: self.run_search())
        entry.focus_set()

        self.search_btn = tk.Button(
            s_row, text="Search Official API", command=self.run_search,
            font=("Segoe UI Semibold", 10), fg="#FFFFFF", bg=ACCENT_BLUE,
            activebackground="#0070E0", bd=0, padx=16, pady=7, cursor="hand2",
        )
        self.search_btn.pack(side="right")

        list_frame = tk.Frame(wrap, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        list_frame.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            list_frame, bg="#0E1117", fg=FG_PRIMARY, selectbackground=ACCENT_BLUE,
            selectforeground="#FFFFFF", font=("Consolas", 9), bd=0, highlightthickness=0, activestyle="none",
        )
        self.listbox.pack(side="left", fill="both", expand=True, padx=6, pady=6)
        self.listbox.bind("<Double-Button-1>", lambda _e: self.download_selected())

        bot = tk.Frame(wrap, bg=BG_WINDOW)
        bot.pack(fill="x", pady=(10, 0))
        tk.Label(bot, textvariable=self.status_var, font=("Segoe UI", 8), fg=FG_MUTED, bg=BG_WINDOW, anchor="w").pack(side="left", fill="x", expand=True)
        self.dl_btn = tk.Button(
            bot, text="Quarantine-Download & Load", command=self.download_selected,
            font=("Segoe UI Semibold", 10), fg="#08120A", bg=ACCENT_GREEN,
            activebackground="#28B84C", bd=0, padx=16, pady=7, cursor="hand2",
        )
        self.dl_btn.pack(side="right")

    def _save_keys(self) -> None:
        p = save_provider_keys(self.suite_dir, self.os_key_var.get(), self.subdl_key_var.get(), self.lifx_ip_var.get())
        self.status_var.set(f"Saved keys locally to {p.name} (git-ignored).")

    def run_search(self) -> None:
        q = self.query_var.get().strip()
        if not q:
            self.status_var.set("Enter a movie title first (e.g., The Abyss 1989).")
            return

        prov = self.provider_var.get()
        os_key = self.os_key_var.get()
        sd_key = self.subdl_key_var.get()
        save_provider_keys(self.suite_dir, os_key, sd_key, self.lifx_ip_var.get())
        self.status_var.set(f"Querying {prov} JSON API asynchronously...")
        self.search_btn.configure(state="disabled")

        def _worker() -> None:
            try:
                if prov == "opensubtitles":
                    rows = safe_subs.search_opensubtitles_api(q, os_key)
                else:
                    rows = safe_subs.search_subdl_api(q, sd_key)
                self.after(0, lambda: self._on_search_done(rows, None))
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_search_done([], e))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_search_done(self, rows: list[dict[str, Any]], err: Exception | None) -> None:
        self.search_btn.configure(state="normal")
        if err is not None:
            messagebox.showerror("API Search Error", str(err), parent=self)
            self.status_var.set("Search failed — verify free API key.")
            return
        self.results_data = rows
        self.listbox.delete(0, "end")
        for item in rows:
            sdh_tag = "[SDH ★]" if item["sdh"] else "[STD]  "
            hash_tag = "[HASH✓] " if item.get("hash_match") else ""
            line = f"{sdh_tag} {hash_tag}{str(item['release'])[:56]:56s}  ({item['downloads']:,} dl)"
            self.listbox.insert("end", line)
        self.status_var.set(f"Found {len(rows)} verified subtitle tracks ([SDH ★] tracks include sound cues!).")

    def download_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showinfo("Select a Track", "Click a subtitle track in the list first.", parent=self)
            return

        item = self.results_data[sel[0]]
        dest_dir = self.parent_app.hot_loader.subs_dir
        os_key = self.os_key_var.get()
        self.status_var.set("Downloading into RAM quarantine & scanning for disguised executables...")
        self.dl_btn.configure(state="disabled")

        def _worker() -> None:
            try:
                if item["provider"] == "opensubtitles":
                    clean_path = safe_subs.download_opensubtitles_srt(
                        item["id"], os_key, dest_dir, preferred_name=item["file_name"]
                    )
                else:
                    clean_path = safe_subs.download_subdl_srt(item["id"], dest_dir)
                self.after(0, lambda: self._on_dl_done(clean_path, None))
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_dl_done(None, e))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_dl_done(self, clean_path: Path | None, err: Exception | None) -> None:
        self.dl_btn.configure(state="normal")
        if isinstance(err, safe_subs.SubtitleSecurityError):
            messagebox.showerror("🛡 Malware Blocked by Quarantine", str(err), parent=self)
            self.status_var.set("Blocked malicious payload before it could touch disk!")
            return
        if err is not None or clean_path is None:
            messagebox.showerror("Download Error", str(err), parent=self)
            self.status_var.set("Download failed.")
            return
        self.parent_app.load_srt_file(clean_path)
        self.destroy()



class UniversalLightFleetDialog(tk.Toplevel):
    """Manage unlimited cheap RGB strips (WLED, MagicHome, USB Adalight) & smart lights (LIFX, Govee, WiZ, Yeelight, Home Assistant)."""

    def __init__(self, parent_app: "AetherCinemaApp") -> None:
        super().__init__(parent_app.root)
        self.parent_app = parent_app
        self.suite_dir = parent_app.suite_dir

        creds = load_provider_keys(self.suite_dir)
        self.os_key = creds.get("opensubtitles_api_key", "")
        self.subdl_key = creds.get("subdl_api_key", "")
        self.lifx_ip = creds.get("lifx_target_ip", "255.255.255.255")
        self.bridge_token_var = tk.StringVar(value=creds.get("bridge_auth_token", ""))

        saved_fleet = creds.get("lighting_fleet") or []
        self.fleet: list[dict[str, Any]] = (
            [dict(d) for d in saved_fleet] if saved_fleet else hw_bridge.default_lighting_fleet(self.lifx_ip)
        )

        self.title("Universal RGB Strips & Smart Lights Swarm — Zero Dependencies")
        self.geometry("880x590")
        self.configure(bg=BG_WINDOW)
        self.transient(parent_app.root)
        enable_win11_dark_titlebar(self)

        self.name_var = tk.StringVar(value="Desk Strip #1")
        self.proto_keys = list(hw_bridge.SUPPORTED_PROTOCOLS.keys())
        self.proto_var = tk.StringVar(value="wled_udp")
        self.target_var = tk.StringVar(value="192.168.1.120")
        self.zone_keys = list(hw_bridge.SUPPORTED_ZONES.keys())
        self.zone_var = tk.StringVar(value="GRADIENT_SWEEP")
        self.leds_var = tk.StringVar(value="60")
        self.status_var = tk.StringVar(
            value="Add unlimited cheap RGB strips (WLED, MagicHome, USB Adalight) or smart lights (LIFX, Govee, WiZ, Yeelight, Home Assistant)."
        )

        self._build_dialog()
        self._refresh_list()

    def _build_dialog(self) -> None:
        wrap = tk.Frame(self, bg=BG_WINDOW, padx=22, pady=16)
        wrap.pack(fill="both", expand=True)

        top_bar = tk.Frame(wrap, bg=BG_WINDOW)
        top_bar.pack(fill="x")
        tk.Label(top_bar, text="💡  Universal RGB Strips & Smart-Light Swarm", font=("Segoe UI Semibold", 14), fg=FG_PRIMARY, bg=BG_WINDOW).pack(side="left")
        self.scan_btn = tk.Button(
            top_bar, text="🔍 1-Click Auto-Scan LAN & USB", command=self.run_autoscan,
            font=("Segoe UI Semibold", 9), fg="#08120A", bg=ACCENT_CYAN, activebackground="#2796CC", bd=0, padx=14, pady=6, cursor="hand2",
        )
        self.scan_btn.pack(side="right")

        list_card = tk.Frame(wrap, bg=BG_CARD, padx=10, pady=10, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        list_card.pack(fill="both", expand=True, pady=(10, 10))
        self.listbox = tk.Listbox(
            list_card, bg="#0E1117", fg=FG_PRIMARY, selectbackground=ACCENT_BLUE,
            selectforeground="#FFFFFF", font=("Consolas", 9), bd=0, highlightthickness=0, activestyle="none", height=9,
        )
        self.listbox.pack(fill="both", expand=True, padx=4, pady=4)

        act_row = tk.Frame(list_card, bg=BG_CARD)
        act_row.pack(fill="x", pady=(6, 0))
        tk.Button(act_row, text="⚡ Test Selected Strip", command=self.test_selected, font=("Segoe UI Semibold", 9), fg="#08120A", bg=ACCENT_AMBER, bd=0, padx=12, pady=5, cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(act_row, text="Toggle ON / OFF", command=self.toggle_selected, font=("Segoe UI Semibold", 9), fg=FG_PRIMARY, bg=BG_CARD_ALT, bd=0, padx=12, pady=5, cursor="hand2").pack(side="left", padx=(0, 8))
        tk.Button(act_row, text="Remove Selected", command=self.remove_selected, font=("Segoe UI Semibold", 9), fg=FG_PRIMARY, bg=BG_CARD_ALT, bd=0, padx=12, pady=5, cursor="hand2").pack(side="left")

        add_card = tk.Frame(wrap, bg=BG_CARD, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        add_card.pack(fill="x", pady=(0, 10))
        tk.Label(
            add_card, text="Add Cheap Generic Strip or Smart Light  (Target = LAN IP, COM3 for USB Adalight strip, or Home Assistant Webhook URL)",
            font=("Segoe UI Semibold", 9), fg=FG_PRIMARY, bg=BG_CARD, anchor="w",
        ).pack(fill="x", pady=(0, 8))

        r1 = tk.Frame(add_card, bg=BG_CARD)
        r1.pack(fill="x", pady=(0, 8))
        tk.Label(r1, text="Label:", font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Entry(r1, textvariable=self.name_var, width=18, bg="#0D1015", fg=FG_PRIMARY, insertbackground=FG_PRIMARY, relief="flat").pack(side="left", padx=(6, 12), ipady=3)
        tk.Label(r1, text="Protocol:", font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        proto_menu = tk.OptionMenu(r1, self.proto_var, *self.proto_keys, command=self._on_proto_change)
        proto_menu.configure(bg=BG_CARD_ALT, fg=FG_PRIMARY, bd=0, highlightthickness=0, activebackground="#272F3D", font=("Consolas", 9))
        proto_menu.pack(side="left", padx=(6, 12))
        tk.Label(r1, text="IP / COM / URL:", font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Entry(r1, textvariable=self.target_var, width=26, bg="#0D1015", fg="#A5F3FC", insertbackground=FG_PRIMARY, relief="flat", font=("Consolas", 9)).pack(side="left", padx=(6, 0), ipady=3, fill="x", expand=True)

        r2 = tk.Frame(add_card, bg=BG_CARD)
        r2.pack(fill="x")
        tk.Label(r2, text="Zone Role:", font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        zone_menu = tk.OptionMenu(r2, self.zone_var, *self.zone_keys)
        zone_menu.configure(bg=BG_CARD_ALT, fg=FG_PRIMARY, bd=0, highlightthickness=0, activebackground="#272F3D", font=("Consolas", 9))
        zone_menu.pack(side="left", padx=(6, 12))
        tk.Label(r2, text="LED Pixels:", font=("Segoe UI", 9), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Entry(r2, textvariable=self.leds_var, width=6, bg="#0D1015", fg=FG_PRIMARY, insertbackground=FG_PRIMARY, relief="flat", font=("Consolas", 9)).pack(side="left", padx=(6, 14), ipady=3)
        tk.Label(r2, text="HA Token (optional, DPAPI):", font=("Segoe UI", 8), fg=FG_MUTED, bg=BG_CARD).pack(side="left")
        tk.Entry(r2, textvariable=self.bridge_token_var, show="•", width=16, bg="#0D1015", fg=FG_PRIMARY, insertbackground=FG_PRIMARY, relief="flat").pack(side="left", padx=(6, 10), ipady=3)
        tk.Button(r2, text="+ Add to Swarm", command=self.add_device, font=("Segoe UI Semibold", 9), fg="#FFFFFF", bg=ACCENT_BLUE, activebackground="#0070E0", bd=0, padx=14, pady=5, cursor="hand2").pack(side="right")

        bot = tk.Frame(wrap, bg=BG_WINDOW)
        bot.pack(fill="x")
        tk.Label(bot, textvariable=self.status_var, font=("Segoe UI", 8), fg=FG_MUTED, bg=BG_WINDOW, anchor="w").pack(side="left", fill="x", expand=True)
        tk.Button(bot, text="Save Swarm to DPAPI Vault & Arm", command=self.save_and_close, font=("Segoe UI Semibold", 10), fg="#08120A", bg=ACCENT_GREEN, activebackground="#28B84C", bd=0, padx=18, pady=7, cursor="hand2").pack(side="right")

    def _on_proto_change(self, proto: str) -> None:
        hints = {
            "wled_udp": ("192.168.1.120", "GRADIENT_SWEEP", "60"),
            "magichome_tcp": ("192.168.1.121", "ROOM_ENVELOPE", "1"),
            "usb_adalight": ("COM3", "GRADIENT_SWEEP", "60"),
            "wiz_udp": ("192.168.1.122", "PHOSPHOR_PRIMARY", "1"),
            "govee_udp": ("192.168.1.123", "PHOSPHOR_SECONDARY", "30"),
            "yeelight_tcp": ("192.168.1.124", "ROOM_ENVELOPE", "1"),
            "lifx_udp": ("255.255.255.255", "ROOM_ENVELOPE", "1"),
            "openrgb_tcp": ("127.0.0.1", "STICK_ACCENT", "48"),
            "ha_webhook": ("http://homeassistant.local:8123/api/webhook/aether_cinema", "ROOM_ENVELOPE", "1"),
        }
        if proto in hints:
            t, z, l = hints[proto]
            self.target_var.set(t); self.zone_var.set(z); self.leds_var.set(l)

    def _refresh_list(self) -> None:
        self.listbox.delete(0, "end")
        for idx, d in enumerate(self.fleet, start=1):
            st = "ON " if d.get("enabled", True) else "OFF"
            line = (
                f"[{st}] #{idx:02d}  {str(d.get('name', 'Strip'))[:24]:24s} | "
                f"{str(d.get('protocol'))[:14]:14s} | {str(d.get('target'))[:24]:24s} | "
                f"{str(d.get('zone'))[:18]:18s} ({d.get('led_count', 1)}px)"
            )
            self.listbox.insert("end", line)

    def add_device(self) -> None:
        target = self.target_var.get().strip()
        if not target:
            self.status_var.set("Enter a target IP, COM port, or local webhook URL first.")
            return
        try:
            leds = max(1, min(490, int(self.leds_var.get().strip() or "60")))
        except ValueError:
            leds = 60
        self.fleet.append({
            "name": self.name_var.get().strip() or f"Strip #{len(self.fleet) + 1}",
            "protocol": self.proto_var.get(), "target": target,
            "zone": self.zone_var.get(), "led_count": leds, "enabled": True,
        })
        self._refresh_list()
        self.status_var.set(f"Added '{self.fleet[-1]['name']}' ({self.proto_var.get()} -> {target}).")

    def toggle_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        i = sel[0]
        self.fleet[i]["enabled"] = not self.fleet[i].get("enabled", True)
        self._refresh_list()
        self.listbox.selection_set(i)

    def remove_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        removed = self.fleet.pop(sel[0])
        self._refresh_list()
        self.status_var.set(f"Removed '{removed.get('name')}'.")

    def test_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showinfo("Select a Strip", "Click a strip or light in the list to test-pulse it.", parent=self)
            return
        dev = dict(self.fleet[sel[0]])
        dev["enabled"] = True
        test_prof = {
            "lifx_hsbk": [195, 92, 38, 3800],
            "lifx_lan_u16": acc.hsbk_to_lifx_lan_u16([195, 92, 38, 3800]),
            "stick_rgb": "#00E5FF", "stick_rgb_tuple": [0, 229, 255],
            "transition_ms": 600,
            "abyssprog_scheme": {"phosphor_primary": "#00E5FF", "phosphor_secondary": "#E040FB"},
        }
        tok = self.bridge_token_var.get()
        self.status_var.set(f"Firing test pulse -> {dev['name']} ({dev['target']})...")

        def _worker() -> None:
            ok, msg = hw_bridge.dispatch_single_device(dev, "TEST_PULSE", test_prof, bridge_auth_token=tok)
            self.after(0, lambda: self.status_var.set(f"{'✓ DELIVERED' if ok else '⚠ NOTE'}: {msg}"))

        threading.Thread(target=_worker, daemon=True).start()

    def run_autoscan(self) -> None:
        self.scan_btn.configure(state="disabled", text="Scanning LAN & USB...")
        self.status_var.set("Probing LAN UDP (LIFX :56700, WiZ :38899, Govee :4001), OpenRGB :6742, & USB COM1..20...")

        def _worker() -> None:
            discovered = hw_bridge.discover_lighting_fleet(timeout_sec=0.6)
            self.after(0, lambda: self._on_scan_done(discovered))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_scan_done(self, discovered: list[dict[str, Any]]) -> None:
        self.scan_btn.configure(state="normal", text="🔍 1-Click Auto-Scan LAN & USB")
        existing_pairs = {(d["protocol"], d["target"]) for d in self.fleet}
        added = 0
        for d in discovered:
            if (d["protocol"], d["target"]) not in existing_pairs:
                self.fleet.append(d)
                existing_pairs.add((d["protocol"], d["target"]))
                added += 1
        self._refresh_list()
        self.status_var.set(f"Auto-scan complete: discovered {len(discovered)} device(s), added {added} new target(s) to swarm.")

    def save_and_close(self) -> None:
        tok = self.bridge_token_var.get().strip()
        vault_p = save_provider_keys(
            self.suite_dir, opensub_key=self.os_key, subdl_key=self.subdl_key,
            lifx_ip=self.lifx_ip, bridge_auth_token=tok, lighting_fleet=self.fleet,
        )
        self.parent_app.hw_actuator.update_fleet(self.fleet, bridge_auth_token=tok)
        if self.parent_app.manifest:
            self.parent_app.on_scrub(str(self.parent_app.scrub_var.get()), force_hw=True)
        self.parent_app.status_var.set(f"Armed {len(self.fleet)} strip/light target(s) in encrypted DPAPI Vault ({vault_p.name})!")
        self.destroy()


class AetherCinemaApp:
    def __init__(self, root: tk.Tk, suite_dir: Path = PORTABLE_ROOT, initial_srt: Path | None = None) -> None:
        self.root = root
        self.suite_dir = suite_dir
        self.hot_loader = AetherCueHotLoader(suite_dir)
        keys = load_provider_keys(suite_dir)
        self.hw_actuator = hw_bridge.AetherDirectHardwareActuator(
            lifx_target_ip=keys["lifx_target_ip"],
            enable_rainmeter_bang=True,
            fleet=keys.get("lighting_fleet") or None,
            bridge_auth_token=keys.get("bridge_auth_token", ""),
        )

        self.manifest: dict[str, Any] | None = None
        self.current_srt_path: Path | None = None
        self.watcher_active = True        # Live bus + direct HW ON by default so testing is instant!
        self.direct_hw_active = True
        self.playing_clock = False
        self._play_wall_anchor = 0.0
        self._play_movie_anchor = 0.0

        self.root.title(f"{APP_TITLE} v{APP_VERSION} — Air-Gapped Movie Lighting & Telemetry")
        self.root.geometry("1020x745")
        self.root.minsize(920, 680)
        self.root.configure(bg=BG_WINDOW)
        enable_win11_dark_titlebar(self.root)

        self._build_ui()

        if initial_srt and initial_srt.exists():
            self.load_srt_file(initial_srt)

    def _build_ui(self) -> None:
        hdr = tk.Frame(self.root, bg=BG_WINDOW, padx=28, pady=16)
        hdr.pack(fill="x")

        tk.Label(hdr, text="Aether Cinema", font=("Segoe UI Semibold", 21), fg=FG_PRIMARY, bg=BG_WINDOW).pack(side="left")
        tk.Label(
            hdr,
            text="   Air-Gapped SRT  →  LIFX LAN, Legion Go 2 RGB & Rainmeter HUD",
            font=("Segoe UI", 10),
            fg=FG_MUTED,
            bg=BG_WINDOW,
        ).pack(side="left", pady=(6, 0))

        self.watch_btn = tk.Button(
            hdr,
            text="● Direct HW + Sync Bus: ON",
            command=self.toggle_live_bus,
            font=("Segoe UI Semibold", 9),
            fg="#08120A",
            bg=ACCENT_AMBER,
            activebackground="#E08900",
            activeforeground="#08120A",
            bd=0,
            padx=13,
            pady=7,
            cursor="hand2",
        )
        self.watch_btn.pack(side="right")

        tk.Button(
            hdr, text="💡 Lights & Strips Swarm…", command=self.open_light_fleet_dialog,
            font=("Segoe UI Semibold", 9), fg=FG_PRIMARY, bg=BG_CARD_ALT,
            activebackground="#272F3D", activeforeground="#FFFFFF", bd=0, padx=13, pady=7, cursor="hand2",
        ).pack(side="right", padx=(0, 10))

        body = tk.Frame(self.root, bg=BG_WINDOW, padx=28)
        body.pack(fill="both", expand=True)

        # ---------------- STEP 1: SAFE SUBTITLE ACQUISITION + 1-CLICK DEMO ----------------
        step1 = self._make_card(body, "1   Load Movie Subtitles  (1-Click Demo • Safe API • Local MKV Rip • Quarantine Import)")
        step1_row = tk.Frame(step1, bg=BG_CARD)
        step1_row.pack(fill="x", pady=(6, 4))

        tk.Button(
            step1_row,
            text="⚡ 1-Click Demo (The Abyss)",
            command=self.load_builtin_demo,
            font=("Segoe UI Semibold", 10),
            fg="#08120A",
            bg=ACCENT_CYAN,
            activebackground="#2796CC",
            activeforeground="#08120A",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            step1_row,
            text="🛡 Find Online (Safe API)…",
            command=self.open_safe_finder,
            font=("Segoe UI Semibold", 10),
            fg="#FFFFFF",
            bg=ACCENT_BLUE,
            activebackground="#0070E0",
            activeforeground="#FFFFFF",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            step1_row,
            text="🎞 Rip from MKV / MP4",
            command=self.prompt_rip_video,
            font=("Segoe UI Semibold", 10),
            fg=FG_PRIMARY,
            bg=BG_CARD_ALT,
            activebackground="#272F3D",
            activeforeground="#FFFFFF",
            bd=0,
            padx=13,
            pady=8,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            step1_row,
            text="📂 Import .SRT / .ZIP",
            command=self.prompt_open_srt,
            font=("Segoe UI Semibold", 10),
            fg=FG_PRIMARY,
            bg=BG_CARD_ALT,
            activebackground="#272F3D",
            activeforeground="#FFFFFF",
            bd=0,
            padx=13,
            pady=8,
            cursor="hand2",
        ).pack(side="left")

        self.movie_info_var = tk.StringVar(
            value="Click '⚡ 1-Click Demo (The Abyss)' to test your lights & HUD right now, or load any movie .srt/.zip."
        )
        tk.Label(
            step1, textvariable=self.movie_info_var, font=("Segoe UI", 9),
            fg=FG_MUTED, bg=BG_CARD, anchor="w",
        ).pack(fill="x", pady=(6, 0))

        # ---------------- STEP 2: UNIVERSAL ZERO-KEY AI BRIDGE ----------------
        step2 = self._make_card(
            body,
            "2   Upgrade Cinematography Palette with Any AI  (Optional • Works with Grok, Claude, ChatGPT, Gemini)",
        )

        tk.Label(
            step2,
            text=(
                "No API keys needed: click Copy Prompt, paste into any AI browser chat, copy its JSON reply, "
                "and click Paste & Apply AI Palette."
            ),
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg=BG_CARD,
            anchor="w",
        ).pack(fill="x", pady=(2, 8))

        ai_cols = tk.Frame(step2, bg=BG_CARD)
        ai_cols.pack(fill="x")

        btn_col = tk.Frame(ai_cols, bg=BG_CARD)
        btn_col.pack(side="left", anchor="n", padx=(0, 14))

        tk.Button(
            btn_col, text="1. Copy Prompt for Any AI", command=self.copy_ai_prompt,
            font=("Segoe UI Semibold", 10), fg=FG_PRIMARY, bg=BG_CARD_ALT,
            activebackground="#272F3D", activeforeground="#FFFFFF", bd=0, width=24, pady=8, cursor="hand2",
        ).pack(pady=(0, 8))

        tk.Button(
            btn_col, text="2. Paste & Apply AI Palette", command=self.paste_and_apply_ai,
            font=("Segoe UI Semibold", 10), fg="#08120A", bg=ACCENT_GREEN,
            activebackground="#28B84C", activeforeground="#08120A", bd=0, width=24, pady=8, cursor="hand2",
        ).pack()

        self.ai_text = tk.Text(
            ai_cols, height=4, bg="#0D1015", fg="#A5F3FC", insertbackground=FG_PRIMARY,
            font=("Consolas", 9), bd=1, relief="flat", highlightthickness=1,
            highlightbackground=BORDER_SUBTLE, highlightcolor=ACCENT_BLUE, padx=10, pady=6,
        )
        self.ai_text.pack(side="left", fill="both", expand=True)
        self.ai_text.insert(
            "1.0",
            "// Optional drop-zone: paste Claude / Grok / ChatGPT JSON reply here (or click 'Paste & Apply' straight from clipboard)...",
        )
        self.ai_text.bind("<FocusIn>", self._clear_placeholder)

        # ---------------- STEP 3: LIVE HARDWARE TRANSPORT & TIMELINE SCRUBBER ----------------
        step3 = self._make_card(body, "3   Live Hardware Transport & Scene Scrubber")

        self.swatch_frame = tk.Frame(step3, bg=BG_CARD)
        self.swatch_frame.pack(fill="x", pady=(4, 10))
        self.swatch_widgets: list[tk.Label] = []
        for i in range(8):
            pill = tk.Label(
                self.swatch_frame, text="—", font=("Consolas", 8, "bold"),
                fg="#FFFFFF", bg=BG_CARD_ALT, padx=6, pady=6, width=12,
            )
            pill.grid(row=0, column=i, padx=3, sticky="ew")
            self.swatch_frame.grid_columnconfigure(i, weight=1)
            self.swatch_widgets.append(pill)

        hw_row = tk.Frame(step3, bg="#0E1117", padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        hw_row.pack(fill="x", pady=(0, 10))

        self.hud_preview_lbl = tk.Label(
            hw_row, text="HUD // AWAITING SUBTITLES", font=("Consolas", 13, "bold"),
            fg="#FFB000", bg="#0E1117", anchor="w",
        )
        self.hud_preview_lbl.pack(fill="x")

        self.dialogue_preview_lbl = tk.Label(
            hw_row,
            text="Click '⚡ 1-Click Demo (The Abyss)' above to test live LIFX UDP 56700, OpenRGB 6742 sticks, and Rainmeter HUD.",
            font=("Segoe UI", 9),
            fg=FG_MUTED,
            bg="#0E1117",
            anchor="w",
        )
        self.dialogue_preview_lbl.pack(fill="x", pady=(3, 8))

        badges = tk.Frame(hw_row, bg="#0E1117")
        badges.pack(fill="x")

        self.badge_phosphor = tk.Label(badges, text=" HUD Phosphor: — ", font=("Consolas", 9, "bold"), fg="#0B0D10", bg="#FFB000", padx=8, pady=3)
        self.badge_phosphor.pack(side="left", padx=(0, 8))

        self.badge_lifx = tk.Label(badges, text=" LIFX Bulb: — ", font=("Consolas", 9, "bold"), fg="#FFFFFF", bg="#1F2937", padx=8, pady=3)
        self.badge_lifx.pack(side="left", padx=(0, 8))

        self.badge_sticks = tk.Label(badges, text=" Go 2 Sticks: — ", font=("Consolas", 9, "bold"), fg="#FFFFFF", bg="#1F2937", padx=8, pady=3)
        self.badge_sticks.pack(side="left", padx=(0, 8))

        tk.Button(
            badges, text="Export JSON", command=self.save_cues_dialog,
            font=("Segoe UI Semibold", 9), fg=FG_PRIMARY, bg=BG_CARD_ALT,
            activebackground="#2A3342", activeforeground="#FFFFFF", bd=0, padx=11, pady=4, cursor="hand2",
        ).pack(side="right")

        tk.Button(
            badges, text="⚡ Test Pulse Now", command=self.fire_hardware_pulse,
            font=("Segoe UI Semibold", 9), fg="#08120A", bg=ACCENT_AMBER,
            activebackground="#E08900", activeforeground="#08120A", bd=0, padx=11, pady=4, cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        # Transport + Timeline Scrubber Row
        scrub_row = tk.Frame(step3, bg=BG_CARD)
        scrub_row.pack(fill="x")

        self.play_btn = tk.Button(
            scrub_row,
            text="▶ Play Sync Clock",
            command=self.toggle_play_clock,
            font=("Segoe UI Semibold", 9),
            fg="#FFFFFF",
            bg=ACCENT_BLUE,
            activebackground="#0070E0",
            activeforeground="#FFFFFF",
            bd=0,
            padx=12,
            pady=5,
            cursor="hand2",
        )
        self.play_btn.pack(side="left", padx=(0, 10))

        self.tc_lbl = tk.Label(scrub_row, text="00:00:00", font=("Consolas", 10, "bold"), fg=FG_PRIMARY, bg=BG_CARD, width=9, anchor="w")
        self.tc_lbl.pack(side="left")

        self.scrub_var = tk.DoubleVar(value=0.0)
        self.scrub_scale = tk.Scale(
            scrub_row, variable=self.scrub_var, from_=0.0, to=100.0, orient="horizontal",
            showvalue=False, command=self.on_scrub, bg=BG_CARD, fg=FG_PRIMARY,
            troughcolor="#0B0D10", highlightthickness=0, bd=0, sliderrelief="flat", activebackground=ACCENT_BLUE,
        )
        self.scrub_scale.pack(side="left", fill="x", expand=True, padx=8)

        self.status_var = tk.StringVar(value=f"Quarantine Shield + Direct HW Active  •  Bus: {self.suite_dir}")
        tk.Label(
            self.root, textvariable=self.status_var, font=("Segoe UI", 9),
            fg=FG_MUTED, bg=BG_WINDOW, anchor="w", padx=30, pady=8,
        ).pack(fill="x", side="bottom")

    def _make_card(self, parent: tk.Widget, heading: str) -> tk.Frame:
        outer = tk.Frame(parent, bg=BG_CARD, padx=18, pady=12, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        outer.pack(fill="x", pady=(0, 10))
        tk.Label(outer, text=heading, font=("Segoe UI Semibold", 11), fg=FG_PRIMARY, bg=BG_CARD, anchor="w").pack(fill="x", pady=(0, 4))
        return outer

    def _clear_placeholder(self, _event: Any = None) -> None:
        curr = self.ai_text.get("1.0", "end").strip()
        if curr.startswith("// Optional drop-zone:"):
            self.ai_text.delete("1.0", "end")

    # ---- Actions ----

    def load_builtin_demo(self) -> None:
        demo_srt = safe_subs.write_builtin_demo_srt(self.hot_loader.subs_dir)
        self.load_srt_file(demo_srt)
        self.status_var.set(
            f"Loaded built-in Abyss Demo Reel! Drag the slider or click '▶ Play Sync Clock' — {self.hw_actuator.last_telemetry}"
        )

    def open_safe_finder(self) -> None:
        SafeSubtitleFinderDialog(self)

    def open_light_fleet_dialog(self) -> None:
        UniversalLightFleetDialog(self)

    def prompt_rip_video(self) -> None:
        vid_str = filedialog.askopenfilename(
            title="Select Local Movie File (.mkv / .mp4) to Rip Embedded Subtitles Offline",
            filetypes=[("Video Files", "*.mkv *.mp4 *.m4v *.mov"), ("All Files", "*.*")],
        )
        if not vid_str:
            return
        self.status_var.set("Extracting embedded subtitle stream via local FFmpeg on background thread...")

        def _worker() -> None:
            try:
                clean_srt = safe_subs.extract_srt_from_local_video(
                    Path(vid_str), output_dir=self.hot_loader.subs_dir
                )
                self.root.after(0, lambda: self.load_srt_file(clean_srt))
            except Exception as exc:
                self.root.after(0, lambda e=exc: messagebox.showerror("Offline Video Rip Error", str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def prompt_open_srt(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Import Local .SRT or .ZIP (Scanned in RAM Quarantine Before Load)",
            filetypes=[("Subtitles or Archives", "*.srt *.zip"), ("SubRip Subtitles", "*.srt"), ("ZIP Archives", "*.zip")],
        )
        if path_str:
            self.load_srt_file(Path(path_str))

    def load_srt_file(self, srt_or_zip_path: Path) -> None:
        self.playing_clock = False
        self.play_btn.configure(text="▶ Play Sync Clock", bg=ACCENT_BLUE, fg="#FFFFFF")
        try:
            self.manifest = self.hot_loader.ensure_loaded(srt_or_zip_path)
            self.current_srt_path = self.hot_loader.current_srt
            if self.current_srt_path:
                safe_subs.atomic_write_text(self.suite_dir / "active_srt.txt", str(self.current_srt_path))
        except safe_subs.SubtitleSecurityError as sec_exc:
            messagebox.showerror("🛡 Malware / Fake File Blocked!", str(sec_exc))
            self.status_var.set("Quarantine Shield blocked a malicious or invalid file!")
            return
        except Exception as exc:
            messagebox.showerror("Subtitle Load Error", str(exc))
            return

        dur = max(1.0, float(self.manifest.get("duration_sec", 100.0)))
        self.scrub_scale.configure(to=dur)
        self.scrub_var.set(0.0)

        self.movie_info_var.set(
            f"✓ Verified: {self.manifest['title']}   •   {self.manifest['scene_count']} scenes   •   "
            f"{self.manifest['transient_trigger_count']} sound triggers   •   {self.manifest['duration_tc'][:8]}"
        )
        self._refresh_swatches()
        self.on_scrub("0", force_hw=True)
        self.status_var.set(f"Active -> {self.hot_loader.current_cues_path}  |  {self.hw_actuator.last_telemetry}")

    def toggle_play_clock(self) -> None:
        if not self.manifest:
            self.load_builtin_demo()
        self.playing_clock = not self.playing_clock
        if self.playing_clock:
            self._play_wall_anchor = time.monotonic()
            self._play_movie_anchor = float(self.scrub_var.get())
            self.play_btn.configure(text="⏸ Pause Clock", bg=ACCENT_GREEN, fg="#08120A")
            self._tick_play_clock()
        else:
            self.play_btn.configure(text="▶ Play Sync Clock", bg=ACCENT_BLUE, fg="#FFFFFF")

    def _tick_play_clock(self) -> None:
        if not self.playing_clock or not self.manifest:
            return
        elapsed = time.monotonic() - self._play_wall_anchor
        target_sec = self._play_movie_anchor + elapsed
        dur = float(self.manifest.get("duration_sec", 100.0))
        if target_sec >= dur:
            target_sec = dur
            self.playing_clock = False
            self.play_btn.configure(text="▶ Play Sync Clock", bg=ACCENT_BLUE, fg="#FFFFFF")
        self.scrub_var.set(target_sec)
        self.on_scrub(str(target_sec))
        if self.playing_clock:
            self.root.after(250, self._tick_play_clock)

    def fire_hardware_pulse(self) -> None:
        if not self.manifest:
            self.load_builtin_demo()
            return
        sec = float(self.scrub_var.get())
        hit = acc.lookup_state_at_timestamp(self.manifest, sec)
        acc.write_abyss_state_seed(self.manifest, sec, self.suite_dir)
        self.hw_actuator.dispatch_profile_async(hit["window"]["state"], hit["profile"], force=True)
        self.root.after(180, lambda: self.status_var.set(f"Hardware Pulse Fired  →  {self.hw_actuator.last_telemetry}"))

    def copy_ai_prompt(self) -> None:
        if not self.manifest:
            messagebox.showinfo("Load Subtitles First", "Click '⚡ 1-Click Demo' or load an .srt file in Step 1 first.")
            return
        prompt = build_universal_ai_prompt(self.manifest)
        self.root.clipboard_clear()
        self.root.clipboard_append(prompt)
        self.root.update()
        self.status_var.set("Copied AI Colorist Prompt! Paste into Grok, Claude, ChatGPT, or Gemini, then copy its JSON reply.")

    def paste_and_apply_ai(self) -> None:
        if not self.manifest:
            messagebox.showinfo("Load Subtitles First", "Click '⚡ 1-Click Demo' or load an .srt file in Step 1 first.")
            return

        box_text = self.ai_text.get("1.0", "end").strip()
        if box_text and not box_text.startswith("// Optional drop-zone:") and "{" in box_text:
            raw_source = box_text
        else:
            try:
                raw_source = self.root.clipboard_get()
            except tk.TclError:
                messagebox.showwarning("Clipboard Empty", "Copy the AI's JSON response first, or paste it into the text box.")
                return

        try:
            count, keys = apply_pasted_ai_palette(self.manifest, raw_source)
        except ValueError as exc:
            messagebox.showerror("Could Not Parse AI Reply", str(exc))
            return

        if self.hot_loader.current_cues_path:
            safe_subs.atomic_write_text(self.hot_loader.current_cues_path, json.dumps(self.manifest, indent=2))
            self.hot_loader.current_cues_mtime = self.hot_loader.current_cues_path.stat().st_mtime

        self.ai_text.delete("1.0", "end")
        self.ai_text.insert("1.0", f"// Applied custom DOP palette across {count} narrative states: {', '.join(keys)}")
        self._refresh_swatches()
        self.on_scrub(str(self.scrub_var.get()), force_hw=True)
        self.status_var.set(f"Upgraded {count} states from AI palette & fired live hardware update!")

    def _refresh_swatches(self) -> None:
        if not self.manifest:
            return
        states = list(self.manifest["states"].items())
        for idx, pill in enumerate(self.swatch_widgets):
            if idx < len(states):
                _, prof = states[idx]
                ph = prof["abyssprog_scheme"]["phosphor_primary"]
                short_lbl = prof["hud_header"].split("//")[-1].strip()[:11]
                r, g, b = acc.hex_to_rgb(ph)
                fg = "#080A0E" if (0.299 * r + 0.587 * g + 0.114 * b) > 145 else "#FFFFFF"
                pill.configure(text=short_lbl, bg=ph, fg=fg)

    def on_scrub(self, _val: str, force_hw: bool = False) -> None:
        if not self.manifest:
            return
        sec = float(self.scrub_var.get())
        self.tc_lbl.configure(text=acc.sec_to_timecode(sec)[:8])
        hit = acc.lookup_state_at_timestamp(self.manifest, sec)
        win, prof = hit["window"], hit["profile"]

        ph_hex = prof["abyssprog_scheme"]["phosphor_primary"]
        lifx_hsbk = prof["lifx_hsbk"]
        lifx_hex = hsbk_to_preview_hex(lifx_hsbk)
        stick_hex = prof["stick_rgb"]

        self.hud_preview_lbl.configure(text=f"{prof['hud_header']}   [{win['state']}]", fg=ph_hex)
        self.dialogue_preview_lbl.configure(
            text=f"Scene #{win['scene_id']}  ({win['start_tc'][:8]} → {win['end_tc'][:8]}):  {win['anchor_dialogue']}"
        )

        r, g, b = acc.hex_to_rgb(ph_hex)
        self.badge_phosphor.configure(
            text=f" HUD: {ph_hex} ", bg=ph_hex,
            fg="#080A0E" if (0.299 * r + 0.587 * g + 0.114 * b) > 145 else "#FFFFFF",
        )

        lr, lg, lb = acc.hex_to_rgb(lifx_hex)
        self.badge_lifx.configure(
            text=f" LIFX: H{lifx_hsbk[0]}° S{lifx_hsbk[1]}% B{lifx_hsbk[2]}% {lifx_hsbk[3]}K ",
            bg=lifx_hex,
            fg="#080A0E" if (0.299 * lr + 0.587 * lg + 0.114 * lb) > 145 else "#FFFFFF",
        )

        sr, sg, sb = acc.hex_to_rgb(stick_hex)
        self.badge_sticks.configure(
            text=f" Go 2 Sticks: {stick_hex} ", bg=stick_hex,
            fg="#080A0E" if (0.299 * sr + 0.587 * sg + 0.114 * sb) > 145 else "#FFFFFF",
        )

        if self.watcher_active:
            acc.write_abyss_state_seed(self.manifest, sec, self.suite_dir)
            self.hw_actuator.dispatch_profile_async(win["state"], prof, force=force_hw)

    def toggle_live_bus(self) -> None:
        self.watcher_active = not self.watcher_active
        if self.watcher_active:
            self.watch_btn.configure(text="● Direct HW + Sync Bus: ON", fg="#08120A", bg=ACCENT_AMBER)
            if self.manifest:
                self.on_scrub(str(self.scrub_var.get()), force_hw=True)
                self.status_var.set(f"Direct HW + Sync Bus ON  →  {self.hw_actuator.last_telemetry}")
        else:
            self.watch_btn.configure(text="● Direct HW + Sync Bus: OFF", fg=FG_MUTED, bg=BG_CARD)
            self.status_var.set("Direct HW & Sync Bus paused.")

    def save_cues_dialog(self) -> None:
        if not self.manifest:
            messagebox.showinfo("Load Subtitles First", "Load a movie .srt in Step 1 first.")
            return
        default_name = f"{self.manifest['movie_id']}_cues.json"
        out_str = filedialog.asksaveasfilename(
            title="Export Movie Cues Manifest", initialfile=default_name,
            defaultextension=".json", filetypes=[("JSON Manifest", "*.json")],
        )
        if out_str:
            safe_subs.atomic_write_text(Path(out_str), json.dumps(self.manifest, indent=2))
            self.status_var.set(f"Saved cues manifest -> {out_str}")


def run_headless_watcher(suite_dir: Path, poll_sec: float = 0.8) -> int:
    loader = AetherCueHotLoader(suite_dir)
    keys = load_provider_keys(suite_dir)
    hw = hw_bridge.AetherDirectHardwareActuator(lifx_target_ip=keys["lifx_target_ip"], enable_rainmeter_bang=True, fleet=keys.get("lighting_fleet") or None, bridge_auth_token=keys.get("bridge_auth_token", ""))
    state_bus = suite_dir / "abyss_state.json"
    print(f"[WATCHER] Aether v{APP_VERSION} Quarantine Hot-Loader + Direct HW watching {suite_dir}")
    try:
        while True:
            locked_sec = None
            if state_bus.exists():
                try:
                    cur = json.loads(state_bus.read_text(encoding="utf-8"))
                    locked_sec = float(cur.get("srt_lock_sec", 0.0))
                except Exception:
                    locked_sec = None
            hit = loader.poll_pointer_and_sync(locked_sec=locked_sec)
            if hit:
                hw.dispatch_profile_async(hit["window"]["state"], hit["profile"])
            time.sleep(poll_sec)
    except KeyboardInterrupt:
        print("\n[WATCHER] Stopped.")
        return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Aether Cinema Studio v1.4 — Quarantine-Shielded GUI & Direct HW Actuator")
    p.add_argument("srt", nargs="?", type=Path, default=None, help="Optional .srt or .zip file to load immediately")
    p.add_argument("--suite-dir", type=Path, default=PORTABLE_ROOT, help="Target output / sync bus directory")
    p.add_argument("--watch", action="store_true", help="Run headless hot-reload watcher + direct hardware daemon")
    p.add_argument("--demo", action="store_true", help="Launch GUI pre-loaded with the built-in Abyss Demo Reel")
    args = p.parse_args(argv)

    if args.watch:
        return run_headless_watcher(args.suite_dir)

    root = tk.Tk()
    app = AetherCinemaApp(root, suite_dir=args.suite_dir, initial_srt=args.srt)
    if args.demo and not args.srt:
        root.after(120, app.load_builtin_demo)
    root.mainloop()
    return 0

# === BEGIN AETHER STUDIO OP SPELL UI v1.4.2 ===
def _install_op_spell_ui():
    import ctypes as _ct
    import json as _json
    import os as _os
    from pathlib import Path as _Path
    import re as _re
    import sys as _sys
    import time as _time
    import tkinter as _tk
    import aether_cue_compiler as _acc
    import aether_hardware_bridge as _ahb
    import aether_audio_reactive as _aar
    import aether_rainmeter_skin as _ars
    import aether_acoustic_sync as _aas
    import aether_visualizer_widget as _avw

    if getattr(AetherCinemaApp, "_op_spell_v171", False):
        return
    AetherCinemaApp._op_spell_v171 = True
    _orig_init = AetherCinemaApp.__init__

    def _find_any_button(node, substr):
        '''Matches BOTH classic tk.Button ("Button") AND Windows 11 ttk.Button ("TButton")!'''
        sub_l = substr.lower()
        for ch in node.winfo_children():
            try:
                if ch.winfo_class() in ("Button", "TButton") and sub_l in str(ch.cget("text")).lower():
                    return ch
            except Exception:
                pass
            hit = _find_any_button(ch, substr)
            if hit is not None:
                return hit
        return None

    def _find_any_scale(node):
        '''Matches BOTH classic tk.Scale ("Scale") AND Windows 11 ttk.Scale ("TScale")!'''
        for ch in node.winfo_children():
            try:
                if ch.winfo_class() in ("Scale", "TScale"):
                    return ch
            except Exception:
                pass
            hit = _find_any_scale(ch)
            if hit is not None:
                return hit
        return None

    def _patched_init(self, *args, **kwargs):
        if _sys.platform == "win32" and not getattr(AetherCinemaApp, "_singleton_mutex", None):
            try:
                mtx = _ct.windll.kernel32.CreateMutexW(None, False, "Local\\AetherCinemaStudio_Singleton_v171")
                if _ct.windll.kernel32.GetLastError() == 183:
                    hw = _ct.windll.user32.FindWindowW(None, "Aether Cinema Studio")
                    if hw:
                        _ct.windll.user32.ShowWindow(hw, 9)
                        _ct.windll.user32.SetForegroundWindow(hw)
                    raise SystemExit(0)
                AetherCinemaApp._singleton_mutex = mtx
            except SystemExit:
                raise
            except Exception:
                pass

        _orig_init(self, *args, **kwargs)
        self._closing_studio = False
        self.op_movie_var = _tk.StringVar(value="")
        self.op_vibe_var = _tk.StringVar(value="")
        self.prime_sync_var = _tk.StringVar(value="00:44:10")
        self.mic_hud_var = _tk.StringVar(value="Mic Ear: Indexing .SRT dialogue...")
        self.viz_mode_var = _tk.StringVar(value="FULLSCREEN_DECK")
        self._viz_manual_preview = False
        self._was_playing_prev = False
        self._rainmeter_active = False
        self._last_seen_manifest_title = ""
        self._last_indexed_sig = ""
        self._escalated_manifest_id = None

        # Deterministic Master Playhead Clock (guarantees F9 / Play advances timecode even if ttk slider is passive!)
        self._master_playing = False
        self._master_base_sec = 0.0
        self._master_wall_t0 = _time.monotonic()
        self._acoustic_hazard_until = 0.0

        def _get_scale():
            return _find_any_scale(self.root)

        def _get_max_duration() -> float:
            man = getattr(self, "manifest", None) or {}
            cues = man.get("cues") or man.get("timeline") or man.get("scenes") or []
            mx = float(man.get("duration_sec") or 0.0)
            if cues and isinstance(cues[-1], dict):
                mx = max(mx, float(cues[-1].get("end_sec", cues[-1].get("start_sec", 0.0)) or 0.0))
            raw_list = getattr(_acc, "LAST_RAW_SRT_CUES", None) or []
            if raw_list:
                mx = max(mx, float(raw_list[-1]["end_sec"]))
            return max(135.0, mx)

        def _native_is_playing() -> bool:
            for attr in ("is_playing", "playing", "_playing"):
                val = getattr(self, attr, None)
                if isinstance(val, bool) and val:
                    return True
            if _find_any_button(self.root, "Pause") is not None:
                return True
            return False

        def _is_clock_playing() -> bool:
            return self._master_playing or _native_is_playing()

        def _get_current_seconds() -> float:
            if self._master_playing:
                return min(_get_max_duration(), self._master_base_sec + (_time.monotonic() - self._master_wall_t0))
            sc = _get_scale()
            if sc is not None:
                try:
                    val = float(sc.get())
                    if abs(val - self._master_base_sec) > 1.5 and self._master_base_sec > 0:
                        return self._master_base_sec
                    return val
                except Exception:
                    pass
            return self._master_base_sec

        def _push_time_to_native_ui(t_clamped: float) -> None:
            dur = max(_get_max_duration(), t_clamped + 30.0)
            for d_attr in ("duration_sec", "total_sec", "max_sec"):
                if hasattr(self, d_attr):
                    try:
                        setattr(self, d_attr, dur)
                    except Exception:
                        pass
            for attr in ("current_sec", "playhead_sec", "elapsed_sec", "pos_sec"):
                if hasattr(self, attr):
                    try:
                        setattr(self, attr, t_clamped)
                    except Exception:
                        pass
            for attr in ("scrub_var", "time_var", "clock_var", "pos_var", "timeline_var"):
                v = getattr(self, attr, None)
                if v is not None and hasattr(v, "set"):
                    try:
                        v.set(t_clamped)
                    except Exception:
                        pass
            sc = _get_scale()
            if sc is not None:
                try:
                    if float(sc.cget("to")) < dur:
                        sc.configure(to=dur)
                    sc.set(t_clamped)
                except Exception:
                    pass
            for mname in ("_on_scrub", "on_scrub", "_on_slider", "_apply_timecode", "_update_clock", "seek_to"):
                fn = getattr(self, mname, None)
                if callable(fn):
                    try:
                        fn(t_clamped)
                        break
                    except Exception:
                        pass

        def _sync_visualizer_lifecycle(now_playing: bool) -> None:
            mode = self.viz_mode_var.get()
            inc_p = _Path.cwd() / "abyss_cue_bridge.inc"
            if mode == "OFF" and not self._viz_manual_preview:
                if self._viz_widget.visible:
                    self._viz_widget.hide()
                if self._rainmeter_active:
                    _ars.deactivate_rainmeter_hud()
                    self._rainmeter_active = False
                return
            want_full = mode in ("FULLSCREEN_DECK", "RAINMETER_BOTH")
            if now_playing or self._viz_manual_preview:
                if mode != "OFF" or self._viz_manual_preview:
                    self._viz_widget.show(fullscreen=(want_full or self._viz_manual_preview))
                if mode == "RAINMETER_BOTH" and not self._rainmeter_active:
                    _ars.apply_custom_skin_to_rainmeter(self._viz_widget.skin, bridge_inc_path=inc_p, activate=True)
                    self._rainmeter_active = True
            else:
                if self._viz_widget.visible and not self._viz_manual_preview:
                    self._viz_widget.hide()
                if self._rainmeter_active:
                    _ars.deactivate_rainmeter_hud()
                    self._rainmeter_active = False

        def set_master_playback(play_state: bool) -> None:
            cur = _get_current_seconds()
            self._master_base_sec = cur
            self._master_wall_t0 = _time.monotonic()
            self._master_playing = bool(play_state)
            # Sync native Play/Pause button if present, then re-lock our playhead so native Play never resets to 00:00:00!
            if play_state and not _native_is_playing():
                pbtn = _find_any_button(self.root, "Play")
                if pbtn is not None:
                    try:
                        pbtn.invoke()
                    except Exception:
                        pass
                _push_time_to_native_ui(cur)
            elif (not play_state) and _native_is_playing():
                ubtn = _find_any_button(self.root, "Pause")
                if ubtn is not None:
                    try:
                        ubtn.invoke()
                    except Exception:
                        pass
            _sync_visualizer_lifecycle(self._master_playing)

        def toggle_master_playback() -> None:
            set_master_playback(not _is_clock_playing())

        self.toggle_master_playback = toggle_master_playback
        self.set_master_playback = set_master_playback

        self._viz_widget = _avw.AetherVisualizerWidget(
            self.root,
            on_manual_close=lambda: setattr(self, "_viz_manual_preview", False),
            on_toggle_play=toggle_master_playback,
        )

        def _seek_to_seconds(target_sec: float, reason: str = "", autoplay: bool = False):
            t_clamped = max(0.0, float(target_sec))
            self._master_base_sec = t_clamped
            self._master_wall_t0 = _time.monotonic()
            _push_time_to_native_ui(t_clamped)
            if autoplay:
                set_master_playback(True)
            # Immediately dispatch exact lighting frame at the snapped timestamp!
            snap = _active_cue_snapshot(t_clamped)
            _ahb.dispatch_live_cinema_frame(
                snap["lifx_hsbk"], snap["primary"], snap["secondary"], snap["stick"], fade_ms=350, force=True
            )
            self._viz_widget.update_telemetry(
                mic_lvl=self._acoustic_ear.mic_level, playing=_is_clock_playing(), cur_sec=t_clamped, **snap
            )
            hh = int(t_clamped // 3600)
            mm = int((t_clamped % 3600) // 60)
            ss = int(t_clamped % 60)
            if reason:
                msg = f"{reason} -> {hh:02d}:{mm:02d}:{ss:02d}"
                self.mic_hud_var.set(msg[:72])
                if hasattr(self, "status_var"):
                    self.status_var.set(msg)

        self.seek_to_seconds_master = _seek_to_seconds

        def _active_cue_snapshot(cur_sec: float) -> dict:
            man = getattr(self, "manifest", None) or {}
            if man and id(man) != self._escalated_manifest_id and hasattr(_acc, "escalate_manifest_dramatic_cues"):
                _acc.escalate_manifest_dramatic_cues(man)
                self._escalated_manifest_id = id(man)

            cues = man.get("cues") or man.get("timeline") or man.get("scenes") or []
            states_map = man.get("states") or man.get("profiles") or getattr(_acc, "ARCHETYPE_PROFILES", {}) or {}
            active_c = {}
            for c in cues:
                if not isinstance(c, dict):
                    continue
                st = float(c.get("start_sec", c.get("start", 0.0)) or 0.0)
                en = float(c.get("end_sec", c.get("end", st + 6.0)) or (st + 6.0))
                if st <= cur_sec <= en:
                    active_c = c
                    break
                if st <= cur_sec:
                    active_c = c

            state_id = str(active_c.get("state") or active_c.get("archetype") or "ABYSSAL_ISOLATION")
            # Live speaker crash/alarm spike override while playing!
            now_mono = _time.monotonic()
            if _is_clock_playing() and now_mono < self._acoustic_hazard_until:
                state_id = "HULL_HAZARD"

            prof = states_map.get(state_id) if isinstance(states_map, dict) else None
            if not isinstance(prof, dict):
                prof = {}

            pri = str(active_c.get("phosphor_primary") or prof.get("phosphor_primary") or "#00D8FF")
            sec = str(active_c.get("phosphor_secondary") or prof.get("phosphor_secondary") or "#0077B6")
            stk = str(active_c.get("stick_rgb") or prof.get("stick_rgb") or pri)
            hsbk = list(active_c.get("lifx_hsbk") or prof.get("lifx_hsbk") or [204, 85, 18, 3500])
            hdr = str(active_c.get("hud_header") or prof.get("hud_header") or state_id)
            fade_ms = int(active_c.get("fade_ms") or prof.get("fade_ms") or 550)

            # Live Klaxon Strobe Pulse during HULL_HAZARD so crane crash & bulkhead alarms VISIBLY FLASH on camera!
            if state_id == "HULL_HAZARD":
                klaxon_phase = int(now_mono / 0.52) % 2
                if klaxon_phase == 0:
                    hsbk = [4, 98, 46, 2400]
                    pri, sec, stk = "#FF1414", "#FF6A00", "#FF0800"
                else:
                    hsbk = [20, 96, 28, 2200]
                    pri, sec, stk = "#FF6A00", "#FF1414", "#FF7B00"
                fade_ms = 240

            bri = int(hsbk[2]) if len(hsbk) >= 3 else 18

            dlg = str(active_c.get("text") or active_c.get("sample_text") or active_c.get("dialogue") or "")
            raw_list = getattr(_acc, "LAST_RAW_SRT_CUES", None) or []
            recent_raw = []
            for rc in raw_list:
                if rc["start_sec"] <= cur_sec <= (rc["end_sec"] + 1.5):
                    dlg = rc["text"]
                if (cur_sec - 9.0) <= rc["start_sec"] <= (cur_sec + 0.4):
                    recent_raw.append(rc["text"])
            if recent_raw and hasattr(_acc, "_HAZARD_RE"):
                joined_recent = " ".join(recent_raw)
                if _acc._HAZARD_RE.search(joined_recent) or joined_recent.count("!") >= 2:
                    state_id = "HULL_HAZARD"
                elif state_id in ("ABYSSAL_ISOLATION", "COMMAND_TELEMETRY") and _acc._BIOLUM_RE.search(joined_recent):
                    state_id = "BIOLUM_CONTACT"
                elif state_id in ("ABYSSAL_ISOLATION", "COMMAND_TELEMETRY") and (_acc._TACTICAL_RE.search(joined_recent) or "!" in joined_recent):
                    state_id = "TACTICAL_SUBMERSIBLE" 
                    
            sdh = _aas.extract_sdh_tags(dlg)
            if state_id == "HULL_HAZARD" and not sdh:
                sdh = ["HULL HAZARD // KLAXON ALERT"]
            clean_dlg = _re.sub(r"<[^>]+>", "", dlg).replace("\n", " ").strip()

            hh = int(cur_sec // 3600)
            mm = int((cur_sec % 3600) // 60)
            ss = int(cur_sec % 60)
            return {
                "state_id": state_id,
                "hud_header": hdr,
                "timecode": f"{hh:02d}:{mm:02d}:{ss:02d}",
                "primary": pri,
                "secondary": sec,
                "stick": stk,
                "lifx_hsbk": hsbk,
                "fade_ms": fade_ms,
                "bri_pct": bri,
                "dialogue": clean_dlg or "Monitoring dark-room chiaroscuro envelope...",
                "sdh_tags": sdh,
            }

        def _on_audio_env(env: dict):
            if getattr(self, "_closing_studio", False):
                return
            if bool(env.get("transient")) and _is_clock_playing():
                self._acoustic_hazard_until = _time.monotonic() + 2.1

        self._audio_mon = _aar.AudioReactiveMonitor(on_envelope=_on_audio_env)

        def _on_mic_lock(target_sec: float, reason: str, autoplay: bool):
            if getattr(self, "_closing_studio", False):
                return
            self.root.after(0, lambda: _seek_to_seconds(target_sec, reason=reason, autoplay=autoplay))

        def _on_mic_status(txt: str):
            if getattr(self, "_closing_studio", False):
                return
            def _upd():
                self.mic_hud_var.set(txt[:74])
                if hasattr(self, "status_var"):
                    self.status_var.set(txt)
            self.root.after(0, _upd)

        self._acoustic_ear = _aas.AcousticDialogueSyncEngine(
            get_clock_fn=_get_current_seconds,
            is_playing_fn=_is_clock_playing,
            on_sync_lock=_on_mic_lock,
            on_telemetry=_on_mic_status,
        )

        def _refresh_ear_grammar():
            man = getattr(self, "manifest", None) or {}
            if man and id(man) != self._escalated_manifest_id and hasattr(_acc, "escalate_manifest_dramatic_cues"):
                _acc.escalate_manifest_dramatic_cues(man)
                self._escalated_manifest_id = id(man)
            raw_cues = getattr(_acc, "LAST_RAW_SRT_CUES", None) or []
            raw_sig = getattr(_acc, "LAST_RAW_SRT_SIG", "")
            man_cues = man.get("cues") or man.get("timeline") or man.get("scenes") or []
            chosen = raw_cues if len(raw_cues) >= len(man_cues) and raw_cues else man_cues
            sig = raw_sig if (chosen is raw_cues and raw_sig) else f"man:{man.get('movie_title','')}:{len(man_cues)}"
            if chosen and sig != self._last_indexed_sig:
                self._last_indexed_sig = sig
                cnt = self._acoustic_ear.load_cues(chosen)
                self.mic_hud_var.set(f"Mic Auto-Sync READY ({cnt} spoken phrases indexed)")

        def _on_clean_close():
            self._closing_studio = True
            for obj_attr in ("_acoustic_ear", "_audio_mon"):
                obj = getattr(self, obj_attr, None)
                if obj is not None:
                    try:
                        obj.stop()
                    except Exception:
                        pass
            try:
                self._viz_widget.destroy()
            except Exception:
                pass
            try:
                if self._rainmeter_active:
                    _ars.deactivate_rainmeter_hud()
            except Exception:
                pass
            try:
                go2 = getattr(_ahb, "_GO2_HID_SINGLETON", None)
                if go2 is not None:
                    go2.close()
            except Exception:
                pass
            try:
                self.root.quit()
                self.root.destroy()
            except Exception:
                pass
            _os._exit(0)

        try:
            self.root.protocol("WM_DELETE_WINDOW", _on_clean_close)
        except Exception:
            pass

        copy_btn = _find_any_button(self.root, "Copy Prompt")
        paste_btn = _find_any_button(self.root, "Paste & Apply")

        if copy_btn is not None:
            parent = copy_btn.master
            v16_bar = _tk.Frame(parent, bg="#071510", highlightbackground="#38FF7A", highlightthickness=1, padx=8, pady=6)
            hdr_row = _tk.Frame(v16_bar, bg="#071510")
            hdr_row.pack(fill="x")
            _tk.Label(
                hdr_row,
                text="AIR-GAP MIC AUTO-SYNC  +  FULLSCREEN SEAFLOOR HUD  +  F9 MASTER PLAY:",
                bg="#071510", fg="#38FF7A", font=("Segoe UI", 8, "bold"), anchor="w",
            ).pack(side="left")
            lbl_lvl = _tk.Label(
                hdr_row, text="MIC: --", bg="#071510", fg="#00D8FF", font=("Consolas", 8, "bold"), anchor="e",
            )
            lbl_lvl.pack(side="right")

            ear_row = _tk.Frame(v16_bar, bg="#071510")
            ear_row.pack(fill="x", pady=(3, 3))
            btn_ear = _tk.Button(
                ear_row, text="Mic Auto-Sync: LIVE",
                bg="#38FF7A", fg="#041509", relief="flat", font=("Segoe UI", 8, "bold"), padx=9, pady=2, cursor="hand2",
            )

            def _toggle_ear():
                if self._acoustic_ear.running:
                    self._acoustic_ear.stop()
                    btn_ear.configure(text="Mic Auto-Sync: OFF", bg="#1C2636", fg="#C9D1D9")
                    self.mic_hud_var.set("Air-Gap Mic Auto-Sync paused (manual clock mode).")
                else:
                    _refresh_ear_grammar()
                    self._acoustic_ear.start()
                    btn_ear.configure(text="Mic Auto-Sync: LIVE", bg="#38FF7A", fg="#041509")

            btn_ear.configure(command=_toggle_ear)
            btn_ear.pack(side="left", padx=(0, 6))
            _tk.Label(
                ear_row, textvariable=self.mic_hud_var, bg="#040B08", fg="#9AE6B4",
                font=("Consolas", 8), anchor="w", padx=6, pady=3,
            ).pack(side="left", fill="x", expand=True)

            viz_row = _tk.Frame(v16_bar, bg="#091D16", padx=6, pady=3)
            viz_row.pack(fill="x", pady=(1, 4))
            _tk.Label(
                viz_row, text="ON PLAY:",
                bg="#091D16", fg="#00D8FF", font=("Consolas", 8, "bold"),
            ).pack(side="left", padx=(0, 4))

            def _on_viz_radio_change():
                _sync_visualizer_lifecycle(_is_clock_playing())

            for r_lbl, r_val in (
                ("Off", "OFF"),
                ("Fullscreen Seafloor Deck", "FULLSCREEN_DECK"),
                ("Corner HUD", "WIDGET"),
                ("Full + Rainmeter", "RAINMETER_BOTH"),
            ):
                _tk.Radiobutton(
                    viz_row, text=r_lbl, variable=self.viz_mode_var, value=r_val,
                    command=_on_viz_radio_change,
                    bg="#091D16", fg="#F0F6FC", selectcolor="#051018",
                    activebackground="#091D16", activeforeground="#38FF7A",
                    font=("Segoe UI", 8, "bold"), cursor="hand2",
                ).pack(side="left", padx=(0, 5))

            def _toggle_preview_hud():
                if self._viz_widget.visible:
                    self._viz_manual_preview = False
                    self._viz_widget.hide()
                else:
                    self._viz_manual_preview = True
                    self._viz_widget.show(fullscreen=(self.viz_mode_var.get() != "WIDGET"))

            _tk.Button(
                viz_row, text="Fullscreen Deck (F11)", command=_toggle_preview_hud,
                bg="#133246", fg="#8CEBFF", relief="flat", font=("Consolas", 8, "bold"), padx=7, pady=1, cursor="hand2",
            ).pack(side="right")

            sync_row = _tk.Frame(v16_bar, bg="#071510")
            sync_row.pack(fill="x", pady=(1, 3))
            ent_sync = _tk.Entry(
                sync_row, textvariable=self.prime_sync_var, bg="#05080D", fg="#F0F6FC",
                insertbackground="#00D8FF", relief="flat", font=("Consolas", 9, "bold"),
            )
            ent_sync.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 4))

            def _do_snap_clock(*_a):
                sec, msg = _acc.find_sync_target_seconds(getattr(self, "manifest", None), self.prime_sync_var.get())
                if sec is not None:
                    _seek_to_seconds(sec, msg, autoplay=False)
                elif hasattr(self, "status_var"):
                    self.status_var.set(msg)

            ent_sync.bind("<Return>", _do_snap_clock)
            _tk.Button(
                sync_row, text="Snap Clock", command=_do_snap_clock,
                bg="#00D8FF", fg="#051018", relief="flat", font=("Segoe UI", 8, "bold"), padx=8, cursor="hand2",
            ).pack(side="left", padx=(0, 3))
            _tk.Button(
                sync_row, text="PLAY / PAUSE (F9)", command=toggle_master_playback,
                bg="#38FF7A", fg="#041509", relief="flat", font=("Segoe UI", 8, "bold"), padx=8, cursor="hand2",
            ).pack(side="left", padx=(0, 3))
            _tk.Button(
                sync_row, text="-0.5s",
                command=lambda: _seek_to_seconds(max(0.0, _get_current_seconds() - 0.5), "Nudged -0.5s"),
                bg="#162231", fg="#C9D1D9", relief="flat", font=("Consolas", 8, "bold"), padx=5, cursor="hand2",
            ).pack(side="left", padx=(0, 2))
            _tk.Button(
                sync_row, text="+0.5s",
                command=lambda: _seek_to_seconds(_get_current_seconds() + 0.5, "Nudged +0.5s"),
                bg="#162231", fg="#C9D1D9", relief="flat", font=("Consolas", 8, "bold"), padx=5, cursor="hand2",
            ).pack(side="left")

            box = _tk.Frame(parent, bg="#0D141F", highlightbackground="#00D8FF", highlightthickness=1, padx=8, pady=6)
            _tk.Label(
                box, text="TARGET FILM / SHOW (AI DESIGNS BOTH ROOM PALETTE + SEAFLOOR/CYBERDECK HUD SKIN):",
                bg="#0D141F", fg="#00D8FF", font=("Segoe UI", 8, "bold"), anchor="w",
            ).pack(fill="x")
            row_in = _tk.Frame(box, bg="#0D141F")
            row_in.pack(fill="x", pady=(3, 2))
            ent_movie = _tk.Entry(
                row_in, textvariable=self.op_movie_var, bg="#070A0F", fg="#F5F7FA",
                insertbackground="#38FF7A", relief="flat", font=("Segoe UI", 10, "bold"),
            )
            ent_movie.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 4))
            _tk.Button(
                row_in, text="X", command=lambda: (self.op_movie_var.set(""), self.op_vibe_var.set(""), ent_movie.focus_set()),
                bg="#1C2433", fg="#9AA5B8", relief="flat", padx=6, cursor="hand2",
            ).pack(side="right")
            ent_vibe = _tk.Entry(
                box, textvariable=self.op_vibe_var, bg="#070A0F", fg="#38FF7A",
                insertbackground="#38FF7A", relief="flat", font=("Consolas", 8),
            )
            ent_vibe.pack(fill="x", ipady=2, pady=(2, 3))

            if copy_btn.winfo_manager() == "pack":
                v16_bar.pack(fill="x", pady=(4, 4), before=copy_btn)
                box.pack(fill="x", pady=(0, 6), before=copy_btn)
            elif copy_btn.winfo_manager() == "grid":
                gi = copy_btn.grid_info()
                r0 = max(0, int(gi.get("row", 1)))
                c0 = int(gi.get("column", 0))
                v16_bar.grid(row=r0, column=c0, sticky="ew", pady=(4, 4))
                box.grid(row=r0, column=c0, sticky="ew", pady=(4, 6))

            def _on_copy_op_spell():
                typed = self.op_movie_var.get().strip()
                vibe = self.op_vibe_var.get().strip()
                man = getattr(self, "manifest", None) or {}
                spell = _acc.build_op_colorist_spell(man, movie_override=typed, vibe_note=vibe)
                self.root.clipboard_clear()
                self.root.clipboard_append(spell)
                self.root.update()
                if hasattr(self, "status_var"):
                    self.status_var.set(f"Copied OP Colorist + Visualizer Skin Prompt for '{typed or man.get('movie_title') or 'Film'}'!")

            copy_btn.configure(command=_on_copy_op_spell)

        if paste_btn is not None:
            _orig_paste_cmd = paste_btn.cget("command")
            def _on_paste_op_palette():
                try:
                    raw = self.root.clipboard_get()
                    typed = self.op_movie_var.get().strip()
                    clean_states, clean_skin = _acc.extract_ai_palette_and_skin(raw, movie_title=typed)
                    self._viz_widget.apply_skin(clean_skin, movie_title=typed)
                    inc_p = _Path.cwd() / "abyss_cue_bridge.inc"
                    _ars.apply_custom_skin_to_rainmeter(
                        clean_skin, bridge_inc_path=inc_p, activate=(self.viz_mode_var.get() == "RAINMETER_BOTH")
                    )
                    self.root.clipboard_clear()
                    self.root.clipboard_append(_json.dumps(clean_states))
                    self.root.update()
                except Exception as exc:
                    if hasattr(self, "status_var"):
                        self.status_var.set(f"Clipboard JSON check: {exc}")
                    return
                if _orig_paste_cmd:
                    self.root.tk.call(_orig_paste_cmd)
            paste_btn.configure(command=_on_paste_op_palette)

        _refresh_ear_grammar()
        self._acoustic_ear.start()
        self._audio_mon.start()

        def _poll_loop():
            if getattr(self, "_closing_studio", False):
                return
            try:
                _refresh_ear_grammar()
                now_playing = _is_clock_playing()
                if now_playing != self._was_playing_prev:
                    self._was_playing_prev = now_playing
                    _sync_visualizer_lifecycle(now_playing)

                lvl = self._acoustic_ear.mic_level if self._acoustic_ear.running else 0
                if now_playing and lvl >= 52:
                    # Loud crash/alarm spike on speakers triggers 2.0s HULL_HAZARD flash even in unsubtitled SFX shots!
                    self._acoustic_hazard_until = _time.monotonic() + 2.0

                if copy_btn is not None:
                    bars = "|" * min(8, max(0, lvl // 8))
                    lbl_lvl.configure(text=f"MIC: {lvl:02d}% {bars:<8}")

                cur_s = _get_current_seconds()
                if self._master_playing:
                    _push_time_to_native_ui(cur_s)

                snap = _active_cue_snapshot(cur_s)
                self._viz_widget.update_telemetry(mic_lvl=lvl, playing=now_playing, cur_sec=cur_s, **snap)

                # Drive physical LIFX Wi-Fi subnet + Go 2 HID thumbsticks in real time!
                _ahb.dispatch_live_cinema_frame(
                    snap["lifx_hsbk"], snap["primary"], snap["secondary"], snap["stick"], fade_ms=snap["fade_ms"]
                )

                man = getattr(self, "manifest", None) or {}
                mt = str(man.get("movie_title") or "").strip()
                if mt and mt != self._last_seen_manifest_title:
                    self._last_seen_manifest_title = mt
                    if "demo" not in mt.lower():
                        cleaned_t = _acc.clean_release_movie_title(mt) or mt
                        self.op_movie_var.set(cleaned_t)
            except Exception:
                pass
            try:
                self.root.after(180, _poll_loop)
            except Exception:
                pass

        self.root.after(250, _poll_loop)

    AetherCinemaApp.__init__ = _patched_init

_install_op_spell_ui()
# === END AETHER STUDIO OP SPELL UI v1.4.2 ===


if __name__ == "__main__":
    raise SystemExit(main())

