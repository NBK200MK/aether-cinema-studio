# -*- coding: utf-8 -*-
'''Aether Cinema Studio v1.7.0 - Fullscreen 3D Seafloor Bathymetry & Cyberdeck HUD.

Supports both FULLSCREEN CYBERDECK mode (fills the entire Legion Go 2 / secondary
display with a live 3D perspective Cayman Trench seafloor terrain mesh, rotating
P31 sonar array, live mic hydrophone scope, chiaroscuro room gauges, and [SDH]
klaxon callouts) AND compact translucent corner-widget mode.
'''
from __future__ import annotations

import math
import re
import time
import tkinter as tk
from typing import Callable

VALID_GEOMETRIES = (
    "BENTHIC_SEAFLOOR",
    "SONAR_RADAR",
    "CRT_OSCILLOSCOPE",
    "SPECTRUM_BARS",
    "HORIZON_PULSE",
)

DEFAULT_VISUALIZER_SKIN = {
    "skin_title": "DEEP CORE // BENTHIC SEAFLOOR SONAR MK-IV",
    "geometry_style": "BENTHIC_SEAFLOOR",
    "accent_glyph": "\u2295",
    "bg_hex": "#03060B",
    "grid_hex": "#0E263B",
    "telemetry_labels": ["HULL PSI", "O2 TRIMIX", "TRENCH FT"],
    "scanline_density": 2,
    "pulse_speed": 1.0,
}


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    s = str(hx or "#00D8FF").lstrip("#")
    if len(s) >= 6:
        try:
            return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        except Exception:
            pass
    return (0, 216, 255)


def _blend_hex(c1: str, c2: str, t: float) -> str:
    x = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return "#{:02X}{:02X}{:02X}".format(
        int(r1 + (r2 - r1) * x),
        int(g1 + (g2 - g1) * x),
        int(b1 + (b2 - b1) * x),
    )


def sanitize_visualizer_skin(raw_skin: dict | None, movie_title: str = "") -> dict:
    '''Validate and sanitize AI-generated visualizer_skin JSON blocks safely.'''
    base = dict(DEFAULT_VISUALIZER_SKIN)
    if movie_title and "abyss" not in movie_title.lower():
        clean_m = re.sub(r"[\r\n\[\]!]+", " ", movie_title).strip().upper()[:22]
        base["skin_title"] = f"{clean_m} // TOPOGRAPHIC TELEMETRY"
    if not isinstance(raw_skin, dict):
        return base

    title = re.sub(r"[\r\n\[\]!]+", " ", str(raw_skin.get("skin_title") or base["skin_title"])).strip().upper()[:38]
    if title:
        base["skin_title"] = title

    geom = str(raw_skin.get("geometry_style") or "BENTHIC_SEAFLOOR").strip().upper()
    if geom not in VALID_GEOMETRIES:
        if any(k in geom for k in ("SEA", "FLOOR", "TRENCH", "TERRAIN", "TOPO", "MESH", "GRID")):
            geom = "BENTHIC_SEAFLOOR"
        elif any(k in geom for k in ("WAVE", "CRT", "OSC")):
            geom = "CRT_OSCILLOSCOPE"
        elif any(k in geom for k in ("BAR", "EQ", "SPEC", "NEON")):
            geom = "SPECTRUM_BARS"
        elif any(k in geom for k in ("HORIZON", "PULSE", "RING")):
            geom = "HORIZON_PULSE"
        elif "SONAR" in geom or "RADAR" in geom:
            geom = "SONAR_RADAR"
        else:
            geom = "BENTHIC_SEAFLOOR"
    base["geometry_style"] = geom

    glyph = str(raw_skin.get("accent_glyph") or "\u2295").strip()[:2]
    base["accent_glyph"] = glyph or "\u2295"

    for hk in ("bg_hex", "grid_hex"):
        m = re.search(r"#?([0-9A-Fa-f]{6})\b", str(raw_skin.get(hk) or ""))
        if m:
            base[hk] = "#" + m.group(1).upper()

    lbls = raw_skin.get("telemetry_labels")
    if isinstance(lbls, (list, tuple)) and len(lbls) >= 3:
        base["telemetry_labels"] = [
            re.sub(r"[^A-Z0-9 _/.-]+", "", str(x).upper().strip())[:11] or f"CH-{i+1}"
            for i, x in enumerate(lbls[:3])
        ]

    try:
        base["pulse_speed"] = max(0.35, min(2.6, float(raw_skin.get("pulse_speed", 1.0))))
    except Exception:
        base["pulse_speed"] = 1.0

    return base


class AetherVisualizerWidget:
    '''24 FPS Fullscreen Seafloor Bathymetry Cyberdeck & Mini Corner HUD.'''

    MINI_W = 468
    MINI_H = 192

    def __init__(
        self,
        root: tk.Tk,
        on_manual_close: Callable[[], None] | None = None,
        on_toggle_play: Callable[[], None] | None = None,
    ):
        self.root = root
        self._on_manual_close = on_manual_close
        self._on_toggle_play = on_toggle_play
        self.win: tk.Toplevel | None = None
        self.canvas: tk.Canvas | None = None
        self.skin = dict(DEFAULT_VISUALIZER_SKIN)
        self.visible = False
        self.fullscreen = True
        self._drag_x = 0
        self._drag_y = 0
        self._alpha = 0.94
        self._t0 = time.monotonic()
        self._sdh_flash_until = 0.0
        self._last_sdh_sig = ""
        self._hitboxes: list[tuple[int, int, int, int, str]] = []
        self._particles = [
            ((i * 37) % 100 / 100.0, (i * 61) % 100 / 100.0, 0.4 + (i % 5) * 0.22)
            for i in range(28)
        ]
        self._state = {
            "state_id": "ABYSSAL_ISOLATION",
            "hud_header": "DEEP CORE // CAYMAN TRENCH",
            "timecode": "00:43:55",
            "cur_sec": 2635.0,
            "primary": "#00D8FF",
            "secondary": "#0077B6",
            "stick": "#0096C7",
            "bri_pct": 18,
            "mic_lvl": 0,
            "dialogue": "Air-Gap Screenplay Telemetry & Benthic Sonar Ready...",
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
        cur = self.skin.get("geometry_style", "BENTHIC_SEAFLOOR")
        idx = (VALID_GEOMETRIES.index(cur) + 1) % len(VALID_GEOMETRIES) if cur in VALID_GEOMETRIES else 0
        self.skin["geometry_style"] = VALID_GEOMETRIES[idx]
        return self.skin["geometry_style"]

    def set_fullscreen(self, enable_full: bool) -> None:
        self.fullscreen = bool(enable_full)
        if self.win is None or not self.win.winfo_exists():
            return
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        try:
            if self.fullscreen:
                self.win.attributes("-alpha", 1.0)
                self.win.geometry(f"{sw}x{sh}+0+0")
            else:
                self.win.attributes("-alpha", self._alpha)
                px = max(16, sw - self.MINI_W - 28)
                py = max(24, sh - self.MINI_H - 74)
                self.win.geometry(f"{self.MINI_W}x{self.MINI_H}+{px}+{py}")
            self.win.lift()
        except Exception:
            pass

    def toggle_fullscreen(self) -> bool:
        self.set_fullscreen(not self.fullscreen)
        return self.fullscreen

    def update_telemetry(self, **kwargs) -> None:
        self._state.update(kwargs)
        tags = self._state.get("sdh_tags") or []
        sig = "|".join(tags)
        if tags and sig != self._last_sdh_sig:
            self._last_sdh_sig = sig
            self._sdh_flash_until = time.monotonic() + 1.65

    def show(self, fullscreen: bool | None = None) -> None:
        if fullscreen is not None:
            self.fullscreen = bool(fullscreen)
        if self.win is not None and self.win.winfo_exists():
            self.set_fullscreen(self.fullscreen)
            if not self.visible:
                self.win.deiconify()
                self.win.lift()
                self.visible = True
                self._tick()
            return

        w = tk.Toplevel(self.root)
        w.title("Aether Seafloor Cyberdeck HUD")
        w.overrideredirect(True)
        try:
            w.attributes("-topmost", True)
        except Exception:
            pass
        w.configure(bg=self.skin["bg_hex"])

        c = tk.Canvas(
            w, bg=self.skin["bg_hex"],
            highlightthickness=2, highlightbackground="#00D8FF",
        )
        c.pack(fill="both", expand=True)

        def _on_click(ev):
            for x0, y0, x1, y1, action in self._hitboxes:
                if x0 <= ev.x <= x1 and y0 <= ev.y <= y1:
                    if action == "CLOSE":
                        self.hide(manual=True)
                    elif action == "TOGGLE_FULL":
                        self.toggle_fullscreen()
                    elif action == "GEOM":
                        self.cycle_geometry()
                    elif action == "PLAY" and self._on_toggle_play is not None:
                        self._on_toggle_play()
                    return
            if not self.fullscreen:
                self._drag_x = ev.x
                self._drag_y = ev.y

        def _do_drag(ev):
            if self.win is not None and not self.fullscreen:
                nx = self.win.winfo_x() + (ev.x - self._drag_x)
                ny = self.win.winfo_y() + (ev.y - self._drag_y)
                self.win.geometry(f"+{nx}+{ny}")

        c.bind("<ButtonPress-1>", _on_click)
        c.bind("<B1-Motion>", _do_drag)
        c.bind("<Double-Button-1>", lambda _e: self.toggle_fullscreen())
        w.bind("<Escape>", lambda _e: self.hide(manual=True))
        w.bind("<F11>", lambda _e: self.toggle_fullscreen())
        w.bind("<space>", lambda _e: self._on_toggle_play() if self._on_toggle_play else None)

        self.win = w
        self.canvas = c
        self.visible = True
        self.set_fullscreen(self.fullscreen)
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
            if self.fullscreen:
                self._render_fullscreen_deck()
            else:
                self._render_mini_widget()
        except Exception:
            pass
        self.root.after(68, self._tick)  # Smooth 24 FPS cinema cadence

    def _draw_seafloor_bathymetry(
        self, c: tk.Canvas, x0: int, y0: int, x1: int, y1: int,
        t: float, energy: float, pri: str, sec: str, stk: str, grid_c: str, sdh_active: bool,
    ) -> None:
        '''3D perspective scrolling Cayman Trench seafloor bathymetry mesh + sonar scan beam.'''
        vw = max(80, x1 - x0)
        vh = max(60, y1 - y0)
        cx = x0 + vw * 0.5
        horizon_y = y0 + vh * 0.24
        bottom_y = y1 - 4

        # Deep ocean horizon glow & subtle vertical range Bearing lines
        c.create_line(x0 + 6, horizon_y, x1 - 6, horizon_y, fill=sec, width=1)
        for bi in range(-4, 5):
            bx_top = cx + bi * (vw * 0.08)
            bx_bot = cx + bi * (vw * 0.22)
            c.create_line(bx_top, horizon_y, max(x0 + 2, min(x1 - 2, bx_bot)), bottom_y, fill=grid_c, width=1)

        # Rising deep-sea particulate / bioluminescent motes
        for px_n, py_n, spd in self._particles:
            mx = x0 + 12 + ((px_n + math.sin(t * 0.25 + py_n * 6.0) * 0.04) % 1.0) * (vw - 24)
            my = y1 - 10 - (((py_n + t * 0.045 * spd) % 1.0) * (vh - 22))
            mr = 2 if spd > 0.9 else 1
            mcol = stk if (sdh_active or spd > 1.05) else sec
            c.create_oval(mx - mr, my - mr, mx + mr, my + mr, fill=mcol, outline="")

        # 3D Perspective Bathymetric Canyon Mesh (scrolls continuously toward camera)
        ROWS = 9 if self.fullscreen else 6
        COLS = 13 if self.fullscreen else 9
        scroll = (t * 1.35) % 1.0
        scan_row = int(((t * 3.2) % 1.0) * ROWS)
        row_Screen_pts: list[list[tuple[float, float]]] = []

        for ri in range(ROWS):
            # z goes from 0.08 (far horizon) to 1.05 (close foreground)
            z_norm = (ri + (1.0 - scroll)) / float(ROWS)
            persp = pow(max(0.03, z_norm), 1.75)
            base_y = horizon_y + persp * (bottom_y - horizon_y)
            span_w = vw * (0.34 + 0.92 * persp)
            world_z = (t * 1.35) + (ROWS - ri)
            amp_scale = (8.0 + energy * 26.0) * (0.25 + 0.95 * persp) * (1.0 if self.fullscreen else 0.48)

            pts_row: list[tuple[float, float]] = []
            flat_coords: list[float] = []
            for ci in range(COLS):
                u = (ci / float(COLS - 1)) * 2.0 - 1.0  # -1.0 (port canyon wall) .. +1.0 (starboard wall)
                # Canyon trench profile: deep central Cayman trough + steep flanked seamount walls + rolling ridges
                canyon_wall = pow(abs(u), 2.3) * 2.25 - math.exp(-(u * u) * 7.5) * 0.95
                ridge = (
                    math.sin(u * 4.4 + world_z * 0.62) * 0.52
                    + math.cos(u * 7.8 - world_z * 0.41) * 0.28
                    + math.sin(world_z * 1.15 + u * 2.0) * (0.22 + energy * 0.45)
                )
                elev = (canyon_wall + ridge) * amp_scale
                sx = cx + u * (span_w * 0.5)
                sy = max(y0 + 6, min(y1 - 3, base_y - elev))
                pts_row.append((sx, sy))
                flat_coords.extend((sx, sy))

            row_Screen_pts.append(pts_row)
            if ri == scan_row:
                r_col = stk
                lw = 2
            else:
                r_col = _blend_hex(grid_c, pri if ri % 2 == 0 else sec, min(1.0, 0.22 + persp * 0.85))
                lw = 2 if (self.fullscreen and ri >= ROWS - 3) else 1

            if len(flat_coords) >= 4:
                c.create_line(*flat_coords, fill=r_col, width=lw, smooth=False)

        # Longitudinal trench ribs connecting depth contours in 3D
        stride = 2 if self.fullscreen else 3
        for ci in range(0, COLS, stride):
            rib_coords: list[float] = []
            for ri in range(ROWS):
                px, py = row_Screen_pts[ri][ci]
                rib_coords.extend((px, py))
            if len(rib_coords) >= 4:
                is_trough_center = abs(ci - (COLS // 2)) <= 2
                c.create_line(*rib_coords, fill=sec if is_trough_center else grid_c, width=1)

    def _draw_sonar_disc(
        self, c: tk.Canvas, cx: int, cy: int, radius: int,
        t: float, energy: float, pri: str, sec: str, stk: str, grid_c: str,
    ) -> None:
        for frac in (0.33, 0.66, 1.0):
            rr = int(radius * frac)
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline=grid_c, width=1)
        c.create_line(cx - radius, cy, cx + radius, cy, fill=grid_c)
        c.create_line(cx, cy - radius, cx, cy + radius, fill=grid_c)
        ang = t * 2.05
        for lag, col, wd in ((0.42, grid_c, 1), (0.20, sec, 2), (0.0, pri, 2)):
            bx = cx + math.cos(ang - lag) * radius
            by = cy + math.sin(ang - lag) * radius
            c.create_line(cx, cy, bx, by, fill=col, width=wd)
        for bi, dist_f in ((0.35, 0.52), (2.1, 0.76)):
            ba = ang * 0.35 + bi * 2.4
            bx = cx + math.cos(ba) * (radius * dist_f)
            by = cy + math.sin(ba) * (radius * dist_f)
            br = 3 + int(energy * 4)
            c.create_oval(bx - br, by - br, bx + br, by + br, fill=stk, outline="")

    def _render_fullscreen_deck(self) -> None:
        c = self.canvas
        if c is None or self.win is None:
            return
        c.delete("all")
        self._hitboxes.clear()

        W = max(800, self.win.winfo_width())
        H = max(500, self.win.winfo_height())
        now = time.monotonic()
        t = (now - self._t0) * float(self.skin.get("pulse_speed", 1.0))

        pri = self._state.get("primary") or "#00D8FF"
        sec = self._state.get("secondary") or "#0077B6"
        stk = self._state.get("stick") or pri
        bg = self.skin.get("bg_hex", "#03060B")
        grid_c = self.skin.get("grid_hex", "#0E263B")
        bri = int(self._state.get("bri_pct") or 18)
        mic = int(self._state.get("mic_lvl") or 0)
        cur_sec = float(self._state.get("cur_sec") or 2635.0)
        playing = bool(self._state.get("playing"))
        sdh_tags = self._state.get("sdh_tags") or []
        sdh_active = (now < self._sdh_flash_until) or ("HAZARD" in str(self._state.get("state_id", "")))
        rail_col = stk if sdh_active else pri
        energy = min(1.0, (mic / 48.0) + (bri / 95.0) + (0.38 if sdh_active else 0.0))

        c.configure(bg=bg, highlightbackground=rail_col)
        c.create_rectangle(0, 0, W, 5, fill=rail_col, outline="")
        c.create_rectangle(0, H - 5, W, H, fill=sec, outline="")

        # Top Command Header Bar
        top_h = max(62, int(H * 0.075))
        c.create_rectangle(14, 12, W - 14, top_h, fill="#060D17", outline=grid_c, width=1)
        glyph = self.skin.get("accent_glyph", "\u2295")
        skin_title = self.skin.get("skin_title", "DEEP CORE // BENTHIC SEAFLOOR SONAR MK-IV")
        geom = self.skin.get("geometry_style", "BENTHIC_SEAFLOOR")

        c.create_text(
            30, (12 + top_h) // 2, anchor="w",
            text=f"{glyph}  {skin_title}",
            fill=pri, font=("Consolas", 15, "bold"),
        )

        # Touch-friendly Header Controls (Right side)
        btn_y0, btn_y1 = 19, top_h - 7
        btns = [
            (W - 500, W - 352, f"MODE: {geom.split('_')[0]}", "#0A1929", pri, "GEOM"),
            (W - 344, W - 216, "\u25cf PAUSE (F9)" if playing else "\u25b6 PLAY (F9)", "#0C2919" if playing else "#102438", "#38FF7A" if playing else "#00D8FF", "PLAY"),
            (W - 208, W - 102, "MINI HUD", "#121C2B", "#C9D1D9", "TOGGLE_FULL"),
            (W - 94, W - 24, "EXIT \u00d7", "#261017", "#FF7B72", "CLOSE"),
        ]
        for bx0, bx1, btxt, bbg, bfg, bact in btns:
            c.create_rectangle(bx0, btn_y0, bx1, btn_y1, fill=bbg, outline=grid_c, width=1)
            c.create_text((bx0 + bx1) // 2, (btn_y0 + btn_y1) // 2, text=btxt, fill=bfg, font=("Consolas", 10, "bold"))
            self._hitboxes.append((bx0, btn_y0, bx1, btn_y1, bact))

        # Layout Columns: Left Sonar & Gauges (27% W) | Center/Right Main Seafloor & Scope (73% W)
        pad = 16
        bot_h = max(124, int(H * 0.165))
        body_y0 = top_h + 12
        body_y1 = H - bot_h - 14
        left_w = max(290, int(W * 0.26))
        lx0, lx1 = pad, pad + left_w
        rx0, rx1 = lx1 + 14, W - pad

        # --- LEFT PANEL: BENTHIC SONAR + IN-UNIVERSE GAUGES ---
        c.create_rectangle(lx0, body_y0, lx1, body_y1, fill="#050A12", outline=grid_c, width=1)
        c.create_text(lx0 + 16, body_y0 + 20, anchor="w", text="PASSIVE / ACTIVE SONAR ARRAY", fill=sec, font=("Consolas", 10, "bold"))

        sonar_r = min((left_w - 56) // 2, int((body_y1 - body_y0) * 0.26))
        sonar_cx = (lx0 + lx1) // 2
        sonar_cy = body_y0 + 42 + sonar_r
        self._draw_sonar_disc(c, sonar_cx, sonar_cy, max(54, sonar_r), t, energy, pri, sec, stk, grid_c)

        # Master Timecode & State Readout under Sonar
        ty0 = sonar_cy + sonar_r + 22
        tc = str(self._state.get("timecode") or "00:43:55")
        hdr = str(self._state.get("hud_header") or "DEEP CORE // TRENCH")
        st_id = str(self._state.get("state_id") or "ABYSSAL_ISOLATION")

        c.create_text(sonar_cx, ty0, text=tc, fill="#F0F6FC", font=("Consolas", 26, "bold"))
        c.create_text(sonar_cx, ty0 + 28, text=hdr[:28], fill=pri, font=("Consolas", 11, "bold"))
        status_pill = "\u25cf AIR-GAP SYNC LIVE" if playing else "|| PARKED / READY FOR F9"
        c.create_text(sonar_cx, ty0 + 48, text=f"{status_pill} // {st_id}", fill="#38FF7A" if playing else "#FF9F0A", font=("Consolas", 9, "bold"))

        # 3 In-Universe Telemetry Cards (Depth, Hull PSI, O2 / Custom AI Labels)
        labels = self.skin.get("telemetry_labels") or ["HULL PSI", "O2 TRIMIX", "TRENCH FT"]
        depth_ft = int(17420 + math.sin(cur_sec * 0.05) * 380 + (energy * 95))
        psi_val = int(7740 + energy * 620)
        gauge_rows = [
            (labels[0], f"{psi_val:,} PSI", pri),
            (labels[1], f"98.4% // EAR {mic:02d}%", "#38FF7A" if mic > 4 else sec),
            (labels[2], f"-{depth_ft:,} FT  ({bri}% BRI)", stk),
        ]
        gy = ty0 + 72
        gh = max(40, min(56, (body_y1 - gy - 16) // 3 - 6))
        for glbl, gval, gcol in gauge_rows:
            if gy + gh > body_y1 - 8:
                break
            c.create_rectangle(lx0 + 14, gy, lx1 - 14, gy + gh, fill="#08111D", outline=grid_c)
            c.create_text(lx0 + 26, gy + gh // 2, anchor="w", text=glbl, fill="#7D8590", font=("Consolas", 9, "bold"))
            c.create_text(lx1 - 24, gy + gh // 2, anchor="e", text=gval, fill=gcol, font=("Consolas", 11, "bold"))
            gy += gh + 8

        # --- MAIN VIEWPORT: 3D SEAFLOOR BATHYMETRY TERRAIN (OR SELECTED AI GEOMETRY) ---
        c.create_rectangle(rx0, body_y0, rx1, body_y1, fill="#03070D", outline=rail_col if sdh_active else grid_c, width=1)

        # Hydrophone Acoustic Waveform Strip across top of Main Viewport
        scope_h = max(68, int((body_y1 - body_y0) * 0.17))
        c.create_rectangle(rx0 + 10, body_y0 + 10, rx1 - 10, body_y0 + 10 + scope_h, fill="#050C16", outline=grid_c)
        c.create_text(
            rx0 + 22, body_y0 + 24, anchor="w",
            text=f"ACOUSTIC HYDROPHONE & CHIAROSCURO ENVELOPE (14-48% FLOOR: {bri}%)  |  GO 2 STICKS: {stk}",
            fill=sec, font=("Consolas", 9, "bold"),
        )
        # Live dual-channel hydrophone sine + mic transient trace
        w_pts: list[float] = []
        w_span = (rx1 - rx0) - 44
        w_cy = body_y0 + 18 + (scope_h // 2)
        w_amp = 6 + energy * (scope_h * 0.34)
        for i in range(28):
            wx = rx0 + 22 + (w_span * i / 27.0)
            wv = math.sin(t * 5.6 + i * 0.36) * 0.6 + math.sin(t * 10.4 - i * 0.72) * 0.4
            wy = max(body_y0 + 28, min(body_y0 + scope_h + 4, w_cy + wv * w_amp))
            w_pts.extend((wx, wy))
        if len(w_pts) >= 4:
            c.create_line(*w_pts, fill=pri, width=2, smooth=False)

        # Main 3D Seafloor / Geometry Stage
        stage_y0 = body_y0 + scope_h + 20
        c.create_text(
            rx0 + 22, stage_y0 + 12, anchor="w",
            text=f"BATHYMETRIC TOPOGRAPHY // CAYMAN TROUGH SECTOR 04   [GEOMETRY: {geom}]",
            fill=pri, font=("Consolas", 10, "bold"),
        )

        if geom in ("BENTHIC_SEAFLOOR", "HORIZON_PULSE"):
            self._draw_seafloor_bathymetry(c, rx0 + 10, stage_y0 + 26, rx1 - 10, body_y1 - 10, t, energy, pri, sec, stk, grid_c, sdh_active)
        elif geom == "SONAR_RADAR":
            sr = min((rx1 - rx0) // 2 - 40, (body_y1 - stage_y0) // 2 - 30)
            self._draw_sonar_disc(c, (rx0 + rx1) // 2, (stage_y0 + body_y1) // 2 + 10, max(80, sr), t, energy, pri, sec, stk, grid_c)
        elif geom == "SPECTRUM_BARS":
            nb = 24
            avail_w = (rx1 - rx0) - 60
            bw = max(10, (avail_w // nb) - 6)
            for bi in range(nb):
                ph = 0.5 + 0.5 * math.sin(t * (2.6 + (bi % 7) * 0.35) + bi * 0.55)
                bh = int(22 + ph * ((body_y1 - stage_y0 - 70) * (0.35 + energy * 0.65)))
                bx = rx0 + 30 + bi * (bw + 6)
                by = body_y1 - 20 - bh
                bcol = stk if ph > 0.82 else (pri if bi % 2 == 0 else sec)
                c.create_rectangle(bx, by, bx + bw, body_y1 - 20, fill=bcol, outline="")
        else:  # CRT_OSCILLOSCOPE
            opts: list[float] = []
            ospan = (rx1 - rx0) - 56
            ocy = (stage_y0 + body_y1) // 2 + 12
            oamp = 26 + energy * ((body_y1 - stage_y0) * 0.34)
            for i in range(90):
                ox = rx0 + 28 + (ospan * i / 89.0)
                ov = math.sin(t * 4.8 + i * 0.24) * 0.65 + math.cos(t * 8.7 - i * 0.51) * 0.35
                opts.extend((ox, ocy + ov * oamp))
            c.create_line(rx0 + 24, ocy, rx1 - 24, ocy, fill=grid_c, dash=(4, 4))
            c.create_line(*opts, fill=pri, width=3, smooth=False)

        # --- BOTTOM SCREENPLAY DIALOGUE & [SDH] KLAXON TELEMETRY DECK ---
        by0 = H - bot_h - 4
        by1 = H - 14
        c.create_rectangle(pad, by0, W - pad, by1, fill="#060C15", outline=rail_col if sdh_active else grid_c, width=2 if sdh_active else 1)

        dlg = str(self._state.get("dialogue") or "").replace("\n", " ").strip()
        if sdh_tags:
            sdh_str = "   ".join(f"\u26a0 [{tg}]" for tg in sdh_tags[:3])
            c.create_text(pad + 22, by0 + 24, anchor="w", text=sdh_str, fill=stk, font=("Consolas", 13, "bold"))
        else:
            c.create_text(pad + 22, by0 + 24, anchor="w", text="SCREENPLAY TELEMETRY STREAM // LIVE .SRT CUE", fill=sec, font=("Consolas", 10, "bold"))

        c.create_text(
            pad + 22, by0 + 58, anchor="w",
            text=dlg[:112],
            fill="#F0F6FC", font=("Segoe UI", 14, "bold"),
        )

        # Bottom Chiaroscuro Brightness Bar + Live Zone Swatches
        bar_y = by1 - 18
        bar_w = W - (pad * 2) - 260
        c.create_rectangle(pad + 22, bar_y, pad + 22 + bar_w, bar_y + 8, fill="#0E1826", outline="")
        fill_w = int(bar_w * max(0.05, min(1.0, bri / 52.0)))
        c.create_rectangle(pad + 22, bar_y, pad + 22 + fill_w, bar_y + 8, fill=pri, outline="")

        # Live Swatch Pills (Primary / Secondary / Go 2 Sticks)
        sx = W - pad - 220
        for slbl, scol in (("PRI", pri), ("SEC", sec), ("GO2", stk)):
            c.create_rectangle(sx, bar_y - 6, sx + 64, bar_y + 11, fill=scol, outline="#F0F6FC")
            c.create_text(sx + 32, bar_y + 2, text=slbl, fill="#03070D", font=("Consolas", 8, "bold"))
            sx += 72

    def _render_mini_widget(self) -> None:
        c = self.canvas
        if c is None:
            return
        c.delete("all")
        self._hitboxes.clear()

        W, H = self.MINI_W, self.MINI_H
        now = time.monotonic()
        t = (now - self._t0) * float(self.skin.get("pulse_speed", 1.0))
        pri = self._state.get("primary") or "#00D8FF"
        sec = self._state.get("secondary") or "#0077B6"
        stk = self._state.get("stick") or pri
        bg = self.skin.get("bg_hex", "#03060B")
        grid_c = self.skin.get("grid_hex", "#0E263B")
        bri = int(self._state.get("bri_pct") or 18)
        mic = int(self._state.get("mic_lvl") or 0)
        sdh_active = now < self._sdh_flash_until
        energy = min(1.0, (mic / 50.0) + (bri / 100.0) + (0.35 if sdh_active else 0.0))

        c.configure(bg=bg, highlightbackground=stk if sdh_active else pri)
        c.create_rectangle(0, 0, W, 3, fill=stk if sdh_active else pri, outline="")

        glyph = self.skin.get("accent_glyph", "\u2295")
        skin_title = self.skin.get("skin_title", "DEEP CORE // BENTHIC SONAR")[:28]
        c.create_text(12, 14, anchor="w", text=f"{glyph} {skin_title}", fill=pri, font=("Consolas", 9, "bold"))

        # Mini top-right buttons: [MODE], [FULL], [X]
        for bx0, bx1, btxt, bact, bfg in (
            (314, 372, self.skin.get("geometry_style", "SEAFLOOR")[:5], "GEOM", sec),
            (376, 432, "FULL \u26f6", "TOGGLE_FULL", "#38FF7A"),
            (436, 460, "\u00d7", "CLOSE", "#FF7B72"),
        ):
            c.create_rectangle(bx0, 5, bx1, 22, fill="#0D1724", outline=grid_c)
            c.create_text((bx0 + bx1) // 2, 13, text=btxt, fill=bfg, font=("Consolas", 8, "bold"))
            self._hitboxes.append((bx0, 5, bx1, 22, bact))

        c.create_rectangle(12, 28, 176, H - 22, fill="#02050A", outline=grid_c)
        self._draw_seafloor_bathymetry(c, 12, 28, 176, H - 22, t, energy, pri, sec, stk, grid_c, sdh_active)

        c.create_text(188, 38, anchor="w", text=str(self._state.get("hud_header") or "STANDBY")[:22], fill="#F0F6FC", font=("Consolas", 10, "bold"))
        c.create_text(W - 14, 38, anchor="e", text=str(self._state.get("timecode") or "00:00:00"), fill=pri, font=("Consolas", 10, "bold"))
        play_lbl = "\u25cf LIVE" if self._state.get("playing") else "|| PAUSED"
        c.create_text(188, 57, anchor="w", text=f"{play_lbl} // {self._state.get('state_id','')}", fill=sec, font=("Consolas", 8, "bold"))

        dlg = str(self._state.get("dialogue") or "").replace("\n", " ").strip()
        c.create_text(188, 92, anchor="w", text=dlg[:38], fill="#C9D1D9", font=("Segoe UI", 8, "bold"))
        c.create_text(188, 110, anchor="w", text=dlg[38:76], fill="#8B949E", font=("Segoe UI", 8))

        c.create_rectangle(12, H - 13, W - 12, H - 6, fill="#0D1520", outline="")
        c.create_rectangle(12, H - 13, 12 + int((W - 24) * min(1.0, bri / 52.0)), H - 6, fill=pri, outline="")
