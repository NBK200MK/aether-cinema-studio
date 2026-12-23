# -*- coding: utf-8 -*-
'''Aether Cinema Studio v1.6.0 - Live P31 Cyberdeck Floating Visualizer Widget.

Borderless, draggable, always-on-top dark-room HUD overlay that automatically runs
during movie playback (controlled by Studio's Visualizer Mode radio selector) and
hot-skins its geometry, gauges, glyphs, and colors from any AI Colorist JSON!
'''
from __future__ import annotations

import math
import re
import time
import tkinter as tk
from typing import Callable

VALID_GEOMETRIES = ("SONAR_RADAR", "CRT_OSCILLOSCOPE", "SPECTRUM_BARS", "HORIZON_PULSE")

DEFAULT_VISUALIZER_SKIN = {
    "skin_title": "DEEP CORE // BENTHIC SONAR MK-IV",
    "geometry_style": "SONAR_RADAR",
    "accent_glyph": "\u2295",
    "bg_hex": "#05080E",
    "grid_hex": "#13293D",
    "telemetry_labels": ["HULL PSI", "O2 MIX", "TRENCH M"],
    "scanline_density": 2,
    "pulse_speed": 1.0,
}


def sanitize_visualizer_skin(raw_skin: dict | None, movie_title: str = "") -> dict:
    '''Validate and sanitize AI-generated visualizer_skin JSON blocks safely.'''
    base = dict(DEFAULT_VISUALIZER_SKIN)
    if movie_title and "abyss" not in movie_title.lower():
        base["skin_title"] = (re.sub(r"[\r\n\[\]!]+", " ", movie_title).strip().upper()[:24] + " // TELEMETRY").strip()
    if not isinstance(raw_skin, dict):
        return base

    title = re.sub(r"[\r\n\[\]!]+", " ", str(raw_skin.get("skin_title") or base["skin_title"])).strip().upper()[:34]
    if title:
        base["skin_title"] = title

    geom = str(raw_skin.get("geometry_style") or "SONAR_RADAR").strip().upper()
    if geom not in VALID_GEOMETRIES:
        if "WAVE" in geom or "CRT" in geom or "OSC" in geom:
            geom = "CRT_OSCILLOSCOPE"
        elif "BAR" in geom or "EQ" in geom or "SPEC" in geom or "NEON" in geom:
            geom = "SPECTRUM_BARS"
        elif "HORIZON" in geom or "PULSE" in geom or "RING" in geom:
            geom = "HORIZON_PULSE"
        else:
            geom = "SONAR_RADAR"
    base["geometry_style"] = geom

    glyph = str(raw_skin.get("accent_glyph") or "\u2295").strip()[:2]
    base["accent_glyph"] = glyph or "\u2295"

    for hk in ("bg_hex", "grid_hex"):
        m = re.search(r"#?([0-9A-Fa-f]{6})\b", str(raw_skin.get(hk) or ""))
        if m:
            base[hk] = "#" + m.group(1).upper()

    lbls = raw_skin.get("telemetry_labels")
    if isinstance(lbls, (list, tuple)) and len(lbls) >= 3:
        clean_lbls = [
            re.sub(r"[^A-Z0-9 _/.-]+", "", str(x).upper().strip())[:11] or f"CH-{i+1}"
            for i, x in enumerate(lbls[:3])
        ]
        base["telemetry_labels"] = clean_lbls

    try:
        ps = float(raw_skin.get("pulse_speed", 1.0))
        base["pulse_speed"] = max(0.35, min(2.6, ps))
    except Exception:
        base["pulse_speed"] = 1.0

    return base


class AetherVisualizerWidget:
    '''20 FPS low-glare translucent Cyberdeck Visualizer HUD overlay.'''

    WIDTH = 448
    HEIGHT = 176

    def __init__(self, root: tk.Tk, on_manual_close: Callable[[], None] | None = None):
        self.root = root
        self._on_manual_close = on_manual_close
        self.win: tk.Toplevel | None = None
        self.canvas: tk.Canvas | None = None
        self.skin = dict(DEFAULT_VISUALIZER_SKIN)
        self.visible = False
        self._drag_x = 0
        self._drag_y = 0
        self._alpha = 0.90
        self._t0 = time.monotonic()
        self._sdh_flash_until = 0.0
        self._last_sdh_sig = ""
        self._state = {
            "state_id": "ABYSSAL_ISOLATION",
            "hud_header": "DEEP CORE // TRENCH",
            "timecode": "00:00:00",
            "primary": "#00D8FF",
            "secondary": "#0077B6",
            "stick": "#0096C7",
            "bri_pct": 18,
            "mic_lvl": 0,
            "dialogue": "Air-Gap Screenplay Telemetry Ready...",
            "sdh_tags": [],
            "playing": False,
        }

    def apply_skin(self, skin_cfg: dict | None, movie_title: str = "") -> dict:
        self.skin = sanitize_visualizer_skin(skin_cfg, movie_title=movie_title)
        if self.canvas is not None:
            try:
                self.canvas.configure(bg=self.skin["bg_hex"])
            except Exception:
                pass
        return self.skin

    def cycle_geometry(self) -> str:
        cur = self.skin.get("geometry_style", "SONAR_RADAR")
        idx = (VALID_GEOMETRIES.index(cur) + 1) % len(VALID_GEOMETRIES) if cur in VALID_GEOMETRIES else 0
        self.skin["geometry_style"] = VALID_GEOMETRIES[idx]
        return self.skin["geometry_style"]

    def update_telemetry(self, **kwargs) -> None:
        self._state.update(kwargs)
        tags = self._state.get("sdh_tags") or []
        sig = "|".join(tags)
        if tags and sig != self._last_sdh_sig:
            self._last_sdh_sig = sig
            self._sdh_flash_until = time.monotonic() + 1.35

    def show(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            if not self.visible:
                self.win.deiconify()
                self.win.lift()
                self.visible = True
                self._tick()
            return

        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        try:
            w.attributes("-topmost", True)
            w.attributes("-alpha", self._alpha)
        except Exception:
            pass

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        pos_x = max(16, sw - self.WIDTH - 28)
        pos_y = max(24, sh - self.HEIGHT - 74)
        w.geometry(f"{self.WIDTH}x{self.HEIGHT}+{pos_x}+{pos_y}")
        w.configure(bg=self.skin["bg_hex"])

        c = tk.Canvas(
            w, width=self.WIDTH, height=self.HEIGHT,
            bg=self.skin["bg_hex"], highlightthickness=1, highlightbackground="#00D8FF",
        )
        c.pack(fill="both", expand=True)

        def _start_drag(ev):
            self._drag_x = ev.x
            self._drag_y = ev.y

        def _do_drag(ev):
            if self.win is not None:
                nx = self.win.winfo_x() + (ev.x - self._drag_x)
                ny = self.win.winfo_y() + (ev.y - self._drag_y)
                self.win.geometry(f"+{nx}+{ny}")

        def _on_click(ev):
            # Top-right buttons: [MODE] (x 342..396), [ALPHA] (x 398..420), [X] (x 422..444)
            if ev.y <= 24:
                if ev.x >= 422:
                    self.hide(manual=True)
                    return
                if 398 <= ev.x < 422:
                    self._alpha = 0.68 if self._alpha > 0.80 else 0.92
                    try:
                        self.win.attributes("-alpha", self._alpha)
                    except Exception:
                        pass
                    return
                if 335 <= ev.x < 398:
                    self.cycle_geometry()
                    return
            _start_drag(ev)

        c.bind("<ButtonPress-1>", _on_click)
        c.bind("<B1-Motion>", _do_drag)

        self.win = w
        self.canvas = c
        self.visible = True
        self._tick()

    def hide(self, manual: bool = False) -> None:
        self.visible = False
        if self.win is not None and self.win.winfo_exists():
            try:
                self.win.withdraw()
            except Exception:
                pass
        if manual and self._on_manual_close is not None:
            try:
                self._on_manual_close()
            except Exception:
                pass

    def destroy(self) -> None:
        self.visible = False
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None
            self.canvas = None

    def _tick(self) -> None:
        if not self.visible or self.win is None or not self.win.winfo_exists() or self.canvas is None:
            return
        try:
            self._render_frame()
        except Exception:
            pass
        self.root.after(50, self._tick)  # Smooth 20 FPS low-CPU render loop

    def _render_frame(self) -> None:
        c = self.canvas
        if c is None:
            return
        c.delete("all")
        W, H = self.WIDTH, self.HEIGHT
        now = time.monotonic()
        t = (now - self._t0) * float(self.skin.get("pulse_speed", 1.0))

        pri = self._state.get("primary") or "#00D8FF"
        sec = self._state.get("secondary") or "#0077B6"
        stk = self._state.get("stick") or pri
        bg = self.skin.get("bg_hex", "#05080E")
        grid_c = self.skin.get("grid_hex", "#13293D")
        bri = int(self._state.get("bri_pct") or 18)
        mic = int(self._state.get("mic_lvl") or 0)
        sdh_active = now < self._sdh_flash_until
        border_col = stk if sdh_active else pri

        c.configure(bg=bg, highlightbackground=border_col)
        # Top phosphor accent rail
        c.create_rectangle(0, 0, W, 3, fill=border_col, outline="")

        # Subtle CRT background grid
        for gx in range(16, W, 36):
            c.create_line(gx, 24, gx, H - 24, fill=grid_c, width=1)
        for gy in range(28, H - 20, 28):
            c.create_line(12, gy, W - 12, gy, fill=grid_c, width=1)

        # Header Bar + Controls
        glyph = self.skin.get("accent_glyph", "\u2295")
        skin_title = self.skin.get("skin_title", "AETHER // P31 TELEMETRY")
        geom = self.skin.get("geometry_style", "SONAR_RADAR")
        short_geom = geom.split("_")[0]

        c.create_text(
            12, 13, anchor="w",
            text=f"{glyph} {skin_title}",
            fill=pri, font=("Consolas", 9, "bold"),
        )
        c.create_rectangle(336, 5, 395, 21, fill="#0D1724", outline=grid_c)
        c.create_text(365, 13, text=short_geom, fill=sec, font=("Consolas", 7, "bold"))
        c.create_rectangle(399, 5, 419, 21, fill="#0D1724", outline=grid_c)
        c.create_text(409, 13, text="\u25d0", fill="#9AA5B8", font=("Consolas", 8))
        c.create_rectangle(423, 5, 442, 21, fill="#1E0E14", outline="#5C2330")
        c.create_text(432, 13, text="\u00d7", fill="#FF7B72", font=("Consolas", 9, "bold"))

        # Left Visualizer Viewport (x: 14..152, y: 28..148)
        vx0, vy0, vx1, vy1 = 14, 28, 150, 148
        vcx, vcy = (vx0 + vx1) // 2, (vy0 + vy1) // 2
        c.create_rectangle(vx0, vy0, vx1, vy1, fill="#03060A", outline=grid_c)

        energy = min(1.0, (mic / 55.0) + (bri / 110.0) + (0.35 if sdh_active else 0.0))

        if geom == "SONAR_RADAR":
            for rad in (16, 32, 48):
                c.create_oval(vcx - rad, vcy - rad, vcx + rad, vcy + rad, outline=grid_c, width=1)
            c.create_line(vcx - 52, vcy, vcx + 52, vcy, fill=grid_c)
            c.create_line(vcx, vcy - 52, vcx, vcy + 52, fill=grid_c)
            ang = t * 2.1
            sx = vcx + math.cos(ang) * 48
            sy = vcy + math.sin(ang) * 48
            # Trail spokes
            for back, col in ((0.32, grid_c), (0.16, sec), (0.0, pri)):
                bx = vcx + math.cos(ang - back) * 48
                by = vcy + math.sin(ang - back) * 48
                c.create_line(vcx, vcy, bx, by, fill=col, width=2 if back == 0 else 1)
            blip_r = 3 + int(energy * 4)
            bx = vcx + math.cos(ang - 0.25) * (20 + 22 * (0.5 + 0.5 * math.sin(t * 1.3)))
            by = vcy + math.sin(ang - 0.25) * (20 + 22 * (0.5 + 0.5 * math.cos(t * 1.3)))
            c.create_oval(bx - blip_r, by - blip_r, bx + blip_r, by + blip_r, fill=stk, outline="")
        elif geom == "CRT_OSCILLOSCOPE":
            pts = []
            span = vx1 - vx0 - 8
            amp = 10 + energy * 34
            for i in range(34):
                px = vx0 + 4 + (span * i / 33.0)
                wave = math.sin(t * 5.2 + i * 0.48) * 0.65 + math.sin(t * 9.1 - i * 0.85) * 0.35
                py = vcy + wave * amp
                pts.extend((px, max(vy0 + 5, min(vy1 - 5, py))))
            c.create_line(vx0 + 4, vcy, vx1 - 4, vcy, fill=grid_c, dash=(2, 2))
            if len(pts) >= 4:
                c.create_line(*pts, fill=pri, width=2, smooth=True)
        elif geom == "SPECTRUM_BARS":
            nbars = 11
            bw = 9
            gap = 3
            start_x = vx0 + 6
            for bi in range(nbars):
                phase = 0.5 + 0.5 * math.sin(t * (3.2 + bi * 0.37) + bi * 0.9)
                bh = int(10 + phase * (24 + energy * 72))
                bh = min(vy1 - vy0 - 10, bh)
                x0 = start_x + bi * (bw + gap)
                y0 = vy1 - 5 - bh
                col = stk if bh > 74 else (pri if bi % 2 == 0 else sec)
                c.create_rectangle(x0, y0, x0 + bw, vy1 - 5, fill=col, outline="")
        else:  # HORIZON_PULSE
            c.create_line(vx0 + 4, vcy + 10, vx1 - 4, vcy + 10, fill=sec, width=2)
            pr = int(14 + (0.5 + 0.5 * math.sin(t * 2.4)) * (18 + energy * 22))
            c.create_arc(vcx - pr, vcy + 10 - pr, vcx + pr, vcy + 10 + pr, start=0, extent=180, outline=pri, width=2, style="arc")
            for off in (12, 24, 38):
                c.create_line(vx0 + 6, vcy + 10 + off // 2, vx1 - 6, vcy + 10 + off // 2, fill=grid_c)

        # Right Telemetry Column (x: 162..436)
        hdr = str(self._state.get("hud_header") or "STANDBY")[:26]
        tc = str(self._state.get("timecode") or "00:00:00")
        c.create_text(162, 37, anchor="w", text=hdr, fill="#F0F6FC", font=("Consolas", 10, "bold"))
        c.create_text(436, 37, anchor="e", text=tc, fill=pri, font=("Consolas", 10, "bold"))

        st_id = str(self._state.get("state_id") or "ABYSSAL_ISOLATION")
        play_tag = "\u25cf LIVE" if self._state.get("playing") else "|| PAUSED"
        c.create_text(162, 55, anchor="w", text=f"{play_tag} // {st_id}", fill=sec, font=("Consolas", 8, "bold"))

        # 3 Custom In-Universe Gauges from visualizer_skin
        labels = self.skin.get("telemetry_labels") or ["BRI %", "MIC EAR", "CHROMA"]
        vals = [f"{bri}%", f"{mic:02d}%", pri]
        for gi in range(3):
            gx0 = 162 + gi * 92
            c.create_rectangle(gx0, 67, gx0 + 86, 97, fill="#09111B", outline=grid_c)
            c.create_text(gx0 + 6, 75, anchor="w", text=labels[gi][:10], fill="#7D8590", font=("Consolas", 7))
            c.create_text(gx0 + 6, 88, anchor="w", text=vals[gi], fill=pri if gi < 2 else stk, font=("Consolas", 8, "bold"))

        # SDH Sound Cue Callout OR Live Dialogue Line
        sdh_tags = self._state.get("sdh_tags") or []
        dlg = str(self._state.get("dialogue") or "").replace("\n", " ").strip()
        if sdh_tags:
            badge_txt = "  ".join(f"[{t_item}]" for t_item in sdh_tags[:2])
            c.create_text(162, 112, anchor="w", text=badge_txt[:42], fill=stk, font=("Consolas", 8, "bold"))
            c.create_text(162, 129, anchor="w", text=dlg[:44], fill="#C9D1D9", font=("Segoe UI", 8))
        else:
            c.create_text(162, 114, anchor="w", text=dlg[:44], fill="#C9D1D9", font=("Segoe UI", 8))
            c.create_text(162, 131, anchor="w", text=dlg[44:88], fill="#8B949E", font=("Segoe UI", 8))

        # Bottom Chiaroscuro Brightness Envelope Meter (14%..48% optimal zone highlighted)
        c.create_rectangle(14, H - 14, W - 14, H - 7, fill="#0D1520", outline="")
        fill_w = int((W - 28) * max(0.05, min(1.0, bri / 60.0)))
        c.create_rectangle(14, H - 14, 14 + fill_w, H - 7, fill=pri, outline="")
