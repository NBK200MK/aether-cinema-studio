# -*- coding: utf-8 -*-
'''Aether Cinema Studio v1.5.0 - Official P31-Phosphor Rainmeter Skin & .rmskin Packager.

Generates both a live-installed Rainmeter cyberdeck HUD skin linked directly to
abyss_cue_bridge.inc AND a spec-compliant Rainmeter .rmskin installer archive
(ZIP payload + RMSKIN.ini + 16-byte little-endian size/flags/"RMSKIN\\x00" footer).
'''
from __future__ import annotations

import os
from pathlib import Path
import struct
import subprocess
import sys
import zipfile


def render_aether_hud_ini(bridge_inc_path: str | Path | None = None) -> str:
    '''Generate the P31-Phosphor Cyberdeck Rainmeter HUD skin INI content.'''
    inc_line = ""
    if bridge_inc_path:
        p_str = str(Path(bridge_inc_path).resolve())
        inc_line = f"@Include={p_str}\n"

    return (
        "[Rainmeter]\n"
        "Update=150\n"
        "AccurateText=1\n"
        "DynamicWindowSize=1\n"
        "Author=NBK200MK // Aether Cinema Studio v1.5.0\n\n"
        "[Metadata]\n"
        "Name=Aether Cinema P31 Cyberdeck HUD\n"
        "Author=NBK200MK\n"
        "Information=Live subtitle-driven P31 phosphor telemetry HUD for Aether Cinema Studio.\n"
        "Version=1.5.0\n"
        "License=MIT\n\n"
        "[Variables]\n"
        "AetherHeader=AETHER // STANDBY\n"
        "AetherState=ABYSSAL_ISOLATION\n"
        "AetherTimecode=00:00:00\n"
        "AetherPrimary=0,216,255\n"
        "AetherSecondary=0,119,182\n"
        "AetherBri=18\n"
        "AetherDialogue=Awaiting .SRT telemetry clock...\n"
        f"{inc_line}\n"
        "[MeterBg]\n"
        "Meter=Shape\n"
        "Shape=Rectangle 0,0,430,136,8 | Fill Color 7,10,15,232 | StrokeWidth 1.5 | Stroke Color #AetherPrimary#,140\n"
        "Shape2=Rectangle 0,0,430,4,2 | Fill Color #AetherPrimary#,255 | StrokeWidth 0\n"
        "DynamicVariables=1\n\n"
        "[MeterHeader]\n"
        "Meter=String\n"
        "X=16\n"
        "Y=14\n"
        "FontFace=Consolas\n"
        "FontSize=11\n"
        "FontWeight=700\n"
        "FontColor=#AetherPrimary#,255\n"
        "AntiAlias=1\n"
        "Text=P31 // #AetherHeader#\n"
        "DynamicVariables=1\n\n"
        "[MeterClock]\n"
        "Meter=String\n"
        "X=414\n"
        "Y=14\n"
        "StringAlign=Right\n"
        "FontFace=Consolas\n"
        "FontSize=10\n"
        "FontColor=216,225,232,220\n"
        "AntiAlias=1\n"
        "Text=#AetherTimecode#  [#AetherBri#%]\n"
        "DynamicVariables=1\n\n"
        "[MeterState]\n"
        "Meter=String\n"
        "X=16\n"
        "Y=38\n"
        "FontFace=Consolas\n"
        "FontSize=9\n"
        "FontColor=#AetherSecondary#,245\n"
        "AntiAlias=1\n"
        "Text=STATE: #AetherState#\n"
        "DynamicVariables=1\n\n"
        "[MeterDialogue]\n"
        "Meter=String\n"
        "X=16\n"
        "Y=60\n"
        "W=398\n"
        "H=42\n"
        "ClipString=2\n"
        "FontFace=Segoe UI\n"
        "FontSize=9\n"
        "FontColor=201,209,217,235\n"
        "AntiAlias=1\n"
        "Text=#AetherDialogue#\n"
        "DynamicVariables=1\n\n"
        "[MeterBriTrack]\n"
        "Meter=Shape\n"
        "Shape=Rectangle 16,114,398,8,4 | Fill Color 22,30,44,240 | StrokeWidth 0\n"
        "Shape2=Rectangle 16,114,(398 * #AetherBri# / 100),8,4 | Fill Color #AetherPrimary#,235 | StrokeWidth 0\n"
        "DynamicVariables=1\n"
    )


def build_rmskin_package(out_rmskin_path: str | Path, bridge_inc_path: str | Path | None = None) -> Path:
    '''Build a genuine Rainmeter Skin Installer (.rmskin) with valid 16-byte footer.'''
    out_p = Path(out_rmskin_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    rmskin_ini = (
        "[rmskin]\n"
        "Name=Aether Cinema P31 HUD\n"
        "Author=NBK200MK\n"
        "Version=1.5.0\n"
        "LoadType=Skin\n"
        "Load=AetherCinemaHUD\\AetherHUD.ini\n"
        "MinimumRainmeter=4.5.0\n"
        "MinimumWindows=10.0\n"
    )
    hud_ini = render_aether_hud_ini(bridge_inc_path=bridge_inc_path)
    with zipfile.ZipFile(out_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("RMSKIN.ini", rmskin_ini)
        zf.writestr("Skins/AetherCinemaHUD/AetherHUD.ini", hud_ini)
    zip_size = out_p.stat().st_size
    # Official Rainmeter .rmskin binary footer: int64 size + uint8 flags(0) + "RMSKIN\0" (16 bytes total)
    footer = struct.pack("<QB7s", zip_size, 0, b"RMSKIN\x00")
    with out_p.open("ab") as fh:
        fh.write(footer)
    return out_p


def verify_rmskin_footer(rmskin_path: str | Path) -> bool:
    raw = Path(rmskin_path).read_bytes()
    if len(raw) < 32:
        return False
    zip_size, flags, magic = struct.unpack("<QB7s", raw[-16:])
    return magic == b"RMSKIN\x00" and flags == 0 and zip_size == (len(raw) - 16)


def install_or_export_rainmeter_hud(bridge_inc_path: str | Path | None = None, export_dir: str | Path | None = None) -> dict:
    '''Install live skin into Documents\\Rainmeter\\Skins if present AND export .rmskin package.'''
    home = Path.home()
    candidates = [
        home / "Documents" / "Rainmeter" / "Skins",
        home / "OneDrive" / "Documents" / "Rainmeter" / "Skins",
    ]
    installed_ini = None
    for skins_root in candidates:
        if skins_root.exists():
            skin_dir = skins_root / "AetherCinemaHUD"
            skin_dir.mkdir(parents=True, exist_ok=True)
            ini_file = skin_dir / "AetherHUD.ini"
            ini_file.write_text(render_aether_hud_ini(bridge_inc_path), encoding="utf-8")
            installed_ini = ini_file
            break

    exp_root = Path(export_dir) if export_dir else (home / "Desktop")
    if not exp_root.exists():
        exp_root = Path.cwd()
    rmskin_file = build_rmskin_package(exp_root / "AetherCinemaHUD_v1.5.0.rmskin", bridge_inc_path=bridge_inc_path)

    activated = False
    if sys.platform == "win32" and installed_ini is not None:
        for rm_exe in (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Rainmeter" / "Rainmeter.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Rainmeter" / "Rainmeter.exe",
        ):
            if rm_exe.exists():
                try:
                    subprocess.Popen([str(rm_exe), "!RefreshApp"])
                    subprocess.Popen([str(rm_exe), "!ActivateConfig", "AetherCinemaHUD", "AetherHUD.ini"])
                    activated = True
                except Exception:
                    pass
                break

    return {
        "installed_ini": str(installed_ini) if installed_ini else "",
        "rmskin_path": str(rmskin_file),
        "activated": activated,
    }
def apply_custom_skin_to_rainmeter(skin_cfg: dict | None, bridge_inc_path: str | Path | None = None, activate: bool = False) -> bool:
    '''Hot-updates the installed Rainmeter HUD INI title & glyph from an AI visualizer_skin block.'''
    cfg = skin_cfg or {}
    title = str(cfg.get("skin_title") or "AETHER // P31 TELEMETRY").replace("\n", " ").strip()[:34]
    glyph = str(cfg.get("accent_glyph") or "P31").strip()[:3]
    ini_txt = render_aether_hud_ini(bridge_inc_path=bridge_inc_path)
    ini_txt = ini_txt.replace("Text=P31 // #AetherHeader#", f"Text={glyph} {title} // #AetherHeader#")

    home = Path.home()
    wrote = False
    for skins_root in (home / "Documents" / "Rainmeter" / "Skins", home / "OneDrive" / "Documents" / "Rainmeter" / "Skins"):
        if skins_root.exists():
            skin_dir = skins_root / "AetherCinemaHUD"
            skin_dir.mkdir(parents=True, exist_ok=True)
            (skin_dir / "AetherHUD.ini").write_text(ini_txt, encoding="utf-8")
            wrote = True
            break

    if sys.platform == "win32" and activate:
        for rm_exe in (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Rainmeter" / "Rainmeter.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Rainmeter" / "Rainmeter.exe",
        ):
            if rm_exe.exists():
                try:
                    if not wrote:
                        install_or_export_rainmeter_hud(bridge_inc_path=bridge_inc_path)
                    subprocess.Popen([str(rm_exe), "!RefreshApp"])
                    subprocess.Popen([str(rm_exe), "!ActivateConfig", "AetherCinemaHUD", "AetherHUD.ini"])
                    return True
                except Exception:
                    pass
    return wrote


def deactivate_rainmeter_hud() -> None:
    if sys.platform != "win32":
        return
    for rm_exe in (
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Rainmeter" / "Rainmeter.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Rainmeter" / "Rainmeter.exe",
    ):
        if rm_exe.exists():
            try:
                subprocess.Popen([str(rm_exe), "!DeactivateConfig", "AetherCinemaHUD"])
            except Exception:
                pass
            break
