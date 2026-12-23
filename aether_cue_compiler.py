#!/usr/bin/env python3
r"""
aether_cue_compiler.py
Gibson Suite MK-IV // Abyss PRoG Air-Gapped Cinema Cue Compiler
Target Root: %USERPROFILE%\GibsonSuite

Ingests any .srt subtitle file (standard or SDH/hearing-impaired) without requiring
a local video file, chunks the screenplay timeline by cadence geometry + acoustic tags,
and compiles a complete <movie_slug>_cues.json manifest containing:
  - Abyss PRoG Rainmeter HUD phosphor tokens (for aether_manifest.json / bridge.inc)
  - LIFX room envelope HSBK values (both human [0-360, 0-100, 0-100, K] & LAN uint16)
  - OpenRGB (SDK 6742) Legion Go 2 thumbstick RGB hex + [R, G, B] states
  - Contiguous timeline windows + surgical SDH transient flash triggers
  - Optional offline-safe LLM DOP pass (--llm) using stdlib urllib (zero pip deps)
"""

from __future__ import annotations

import argparse
import bisect
import colorsys
import dataclasses
import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_SUITE_DIR = Path(os.environ.get("AETHER_SUITE_DIR") or (Path.home() / "GibsonSuite"))


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class SubtitleBlock:
    index: int
    start_sec: float
    end_sec: float
    raw_text: str
    clean_text: str
    sdh_tags: list[str]
    speaker: str | None
    word_count: int
    exclamations: int
    interruptions: int
    upper_ratio: float


@dataclasses.dataclass
class SceneChunk:
    scene_id: int
    start_sec: float
    end_sec: float
    blocks: list[SubtitleBlock]
    state_key: str = "NOCTURNE_DIALOGUE"
    confidence: float = 0.0
    dominant_tags: list[str] = dataclasses.field(default_factory=list)
    metrics: dict[str, float] = dataclasses.field(default_factory=dict)


# ---------------------------------------------------------------------------
# Base Abyss PRoG Chiaroscuro Archetypes
# Brightness floors stay deliberately low (16-42%) to preserve Mini-LED black levels.
# ---------------------------------------------------------------------------

BASE_ARCHETYPES: dict[str, dict[str, Any]] = {
    "ABYSSAL_ISOLATION": {
        "hud_header": "ABYSS // DEEP ISOLATION",
        "abyssprog_scheme": {
            "phosphor_primary": "#00D8FF",
            "phosphor_secondary": "#0077B6",
            "phosphor_dim": "#042433",
            "widget_border_alpha": 155,
            "scanline_speed": "SLOW_SWEEP",
            "telemetry_mode": "PASSIVE_SONAR",
        },
        "lifx_hsbk": [204, 88, 18, 3500],
        "stick_rgb": "#004C99",
        "pulse_profile": "slow_breathe_6s",
        "mic_spike_gain": 0.35,
        "transition_ms": 3200,
    },
    "COMMAND_TELEMETRY": {
        "hud_header": "DECK // TELEMETRY NOMINAL",
        "abyssprog_scheme": {
            "phosphor_primary": "#38FF7A",
            "phosphor_secondary": "#FFB000",
            "phosphor_dim": "#0B2E17",
            "widget_border_alpha": 190,
            "scanline_speed": "NOMINAL",
            "telemetry_mode": "P31_MATRIX_NOMINAL",
        },
        "lifx_hsbk": [140, 42, 22, 3600],
        "stick_rgb": "#1EEA68",
        "pulse_profile": "steady_comms_flicker",
        "mic_spike_gain": 0.45,
        "transition_ms": 2200,
    },
    "TACTICAL_SUBMERSIBLE": {
        "hud_header": "TACTICAL // RIG LOCK",
        "abyssprog_scheme": {
            "phosphor_primary": "#FF6A00",
            "phosphor_secondary": "#FFB000",
            "phosphor_dim": "#3D1800",
            "widget_border_alpha": 215,
            "scanline_speed": "TACTICAL_TICK",
            "telemetry_mode": "TACTICAL_LOCK",
        },
        "lifx_hsbk": [20, 92, 28, 2700],
        "stick_rgb": "#FF3B00",
        "pulse_profile": "sonar_decay",
        "mic_spike_gain": 0.82,
        "transition_ms": 1400,
    },
    "HULL_HAZARD": {
        "hud_header": "HAZARD // CRITICAL BREACH",
        "abyssprog_scheme": {
            "phosphor_primary": "#FF2A2A",
            "phosphor_secondary": "#FF7B00",
            "phosphor_dim": "#420606",
            "widget_border_alpha": 245,
            "scanline_speed": "FAST_STROBE_GATE",
            "telemetry_mode": "CRITICAL_ALERT",
        },
        "lifx_hsbk": [8, 96, 40, 2500],
        "stick_rgb": "#FF1500",
        "pulse_profile": "klaxon_decay",
        "mic_spike_gain": 0.96,
        "transition_ms": 450,
    },
    "BIOLUM_CONTACT": {
        "hud_header": "CONTACT // LUMINESCENT ANOMALY",
        "abyssprog_scheme": {
            "phosphor_primary": "#E040FB",
            "phosphor_secondary": "#38BDF8",
            "phosphor_dim": "#2D0B38",
            "widget_border_alpha": 205,
            "scanline_speed": "HARMONIC_WAVE",
            "telemetry_mode": "HARMONIC_BLOOM",
        },
        "lifx_hsbk": [292, 80, 48, 4500],
        "stick_rgb": "#E040FB",
        "pulse_profile": "harmonic_shimmer",
        "mic_spike_gain": 0.58,
        "transition_ms": 2600,
    },
    "NOCTURNE_DIALOGUE": {
        "hud_header": "INTERIOR // CHIAROSCURO",
        "abyssprog_scheme": {
            "phosphor_primary": "#FFB000",
            "phosphor_secondary": "#CC7A00",
            "phosphor_dim": "#291A00",
            "widget_border_alpha": 165,
            "scanline_speed": "QUIET_DRIFT",
            "telemetry_mode": "DIALOGUE_HOLD",
        },
        "lifx_hsbk": [34, 68, 20, 2700],
        "stick_rgb": "#CC7700",
        "pulse_profile": "warm_idle",
        "mic_spike_gain": 0.30,
        "transition_ms": 2800,
    },
    "CLINICAL_TENSION": {
        "hud_header": "SECTOR // COLD TENSION",
        "abyssprog_scheme": {
            "phosphor_primary": "#A5F3FC",
            "phosphor_secondary": "#38BDF8",
            "phosphor_dim": "#0E2933",
            "widget_border_alpha": 195,
            "scanline_speed": "TIGHT_SWEEP",
            "telemetry_mode": "HIGH_GAIN_WATCH",
        },
        "lifx_hsbk": [192, 52, 24, 5200],
        "stick_rgb": "#4CC9F0",
        "pulse_profile": "taut_heartbeat",
        "mic_spike_gain": 0.65,
        "transition_ms": 1600,
    },
    "KINETIC_SURGE": {
        "hud_header": "VECTOR // KINETIC SURGE",
        "abyssprog_scheme": {
            "phosphor_primary": "#FF9E00",
            "phosphor_secondary": "#00F5D4",
            "phosphor_dim": "#331F00",
            "widget_border_alpha": 230,
            "scanline_speed": "OVERDRIVE",
            "telemetry_mode": "KINETIC_TRACK",
        },
        "lifx_hsbk": [28, 88, 36, 3200],
        "stick_rgb": "#FF7700",
        "pulse_profile": "transient_punch",
        "mic_spike_gain": 0.90,
        "transition_ms": 700,
    },
}

# Film-specific DOP overrides auto-applied when title/filename matches known classics
FILM_PRESETS: dict[str, dict[str, dict[str, Any]]] = {
    "abyss": {
        "ABYSSAL_ISOLATION": {"hud_header": "DEEP CORE // TRENCH AMBIENT"},
        "COMMAND_TELEMETRY": {"hud_header": "DEEP CORE // RIG TELEMETRY"},
        "TACTICAL_SUBMERSIBLE": {"hud_header": "COFFEY // SUBMERSIBLE"},
        "HULL_HAZARD": {"hud_header": "DEEP CORE // BULKHEAD BREACH"},
        "BIOLUM_CONTACT": {"hud_header": "NTI // BIOLUMINESCENCE"},
    },
    "blade_runner": {
        "ABYSSAL_ISOLATION": {
            "hud_header": "LA 2049 // RAIN NOCTURNE",
            "lifx_hsbk": [195, 86, 20, 3800],
            "stick_rgb": "#0088AA",
        },
        "TACTICAL_SUBMERSIBLE": {
            "hud_header": "WALLACE // SODIUM HAZE",
            "lifx_hsbk": [26, 95, 30, 2400],
            "stick_rgb": "#FF6D00",
        },
        "BIOLUM_CONTACT": {
            "hud_header": "JOI // HOLOGRAM MAGENTA",
            "lifx_hsbk": [312, 88, 44, 4200],
            "stick_rgb": "#FF2AE0",
        },
    },
    "alien": {
        "COMMAND_TELEMETRY": {
            "hud_header": "MU-TH-UR 6000 // CRT NOMINAL",
            "lifx_hsbk": [128, 75, 20, 3400],
            "stick_rgb": "#2BFF66",
        },
        "HULL_HAZARD": {
            "hud_header": "NOSTROMO // SELF-DESTRUCT",
            "lifx_hsbk": [10, 96, 42, 2400],
            "stick_rgb": "#FF1A00",
        },
    },
}


# ---------------------------------------------------------------------------
# Keyword Lexicons for Offline Semantic Classification
# ---------------------------------------------------------------------------

LEXICON: dict[str, set[str]] = {
    "hazard": {
        "alarm", "klaxon", "siren", "explosion", "explodes", "breach", "fire",
        "warning", "emergency", "critical", "evacuate", "flooding", "leak",
        "pressure", "scream", "screaming", "gunshot", "gunfire", "shots",
        "crash", "shatter", "shattering", "collapse", "impact", "mayday",
        "alert", "bleeding", "destruct", "detonate", "bomb", "nuke", "warhead",
        "panic", "drowning", "hull", "creaking", "groaning", "buckling",
    },
    "tactical": {
        "sonar", "ping", "pinging", "sub", "submersible", "umbilical", "hatch",
        "seal", "target", "lock", "locked", "radar", "bearing", "knots",
        "depth", "rig", "crane", "hydraulic", "thruster", "weapons", "armed",
        "command", "lieutenant", "coffey", "winch", "rov", "cab",
        "tactical", "perimeter", "recon", "radio", "over", "copy",
    },
    "abyssal": {
        "water", "ocean", "trench", "deep", "bottom", "dark", "darkness",
        "cold", "freezing", "dive", "diving", "submerged", "bubbles",
        "bubbling", "dripping", "current", "drift", "drifting", "silence",
        "wind", "howling", "fog", "mist", "void", "space", "vacuum", "alone",
    },
    "biolum": {
        "light", "glow", "glowing", "shimmer", "shimmering", "angel",
        "beautiful", "alien", "nti", "choral", "choir", "singing", "hum",
        "harmonic", "crystalline", "miracle", "impossible", "floating",
        "bioluminescent", "violet", "neon", "hologram", "ethereal", "pulse",
    },
    "telemetry": {
        "system", "computer", "terminal", "monitor", "frequency", "signal",
        "calibrate", "power", "generator", "online", "diagnostic", "status",
        "nominal", "console", "keyboard", "beeping", "beep", "chirp", "data",
        "coordinates", "oxygen", "psi", "telemetry", "comms", "channel",
    },
    "clinical": {
        "breath", "breathing", "heartbeat", "whisper", "whispering", "quiet",
        "wait", "listen", "watch", "careful", "blood", "pulse", "medical",
        "lab", "doctor", "scanner", "footsteps", "creak", "shadow", "staring",
    },
    "kinetic": {
        "run", "move", "go", "fast", "hurry", "jump", "pull", "push", "drive",
        "engine", "roar", "roaring", "chase", "fight", "hit", "punch", "grab",
        "now", "quick", "faster", "launch", "boost", "slam", "slams",
    },
}

TRANSIENT_TAG_MAP: dict[str, dict[str, Any]] = {
    "EXPLOSION": {"flash_hex": "#FF4500", "lifx_bri_boost": 45, "duration_ms": 650, "pattern": r"\b(explod|explosion|blast|detonat)"},
    "ALARM_KLAXON": {"flash_hex": "#FF1100", "lifx_bri_boost": 32, "duration_ms": 900, "pattern": r"\b(alarm|klaxon|siren|warning tone)"},
    "SONAR_PING": {"flash_hex": "#00E5FF", "lifx_bri_boost": 20, "duration_ms": 400, "pattern": r"\b(sonar|ping)"},
    "GUNFIRE_IMPACT": {"flash_hex": "#FFA200", "lifx_bri_boost": 38, "duration_ms": 300, "pattern": r"\b(gunshot|gunfire|shots fired|slam|crash|impact)"},
    "ELECTRICAL_ARC": {"flash_hex": "#72EFDD", "lifx_bri_boost": 35, "duration_ms": 380, "pattern": r"\b(spark|arcing|static|short circuit|zap)"},
    "HARMONIC_SWELL": {"flash_hex": "#E040FB", "lifx_bri_boost": 25, "duration_ms": 1200, "pattern": r"\b(choral|shimmer|ethereal|synth swell|glow)"},
}


# ---------------------------------------------------------------------------
# Color & Formatting Helpers
# ---------------------------------------------------------------------------

def hex_to_rgb(hex_color: str) -> list[int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return [255, 176, 0]
    return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)]


def rgb_to_hex(rgb: list[int] | tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(v))) for v in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def hsbk_to_lifx_lan_u16(hsbk: list[int]) -> list[int]:
    """Convert human HSBK [0-360, 0-100, 0-100, K] -> LIFX LAN UDP uint16 packet tuple."""
    hue_deg, sat_pct, bri_pct, kelvin = hsbk
    h_u16 = int(round((hue_deg % 360) / 360.0 * 65535)) & 0xFFFF
    s_u16 = int(round(max(0, min(100, sat_pct)) / 100.0 * 65535))
    b_u16 = int(round(max(0, min(100, bri_pct)) / 100.0 * 65535))
    k_u16 = max(1500, min(9000, int(kelvin)))
    return [h_u16, s_u16, b_u16, k_u16]


def sec_to_timecode(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hrs:02d}:{mins:02d}:{secs:06.3f}"


def parse_timecode(tc: str) -> float:
    tc = tc.strip().replace(",", ".")
    parts = tc.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(parts[0])


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return s or "untitled_feature"


def atomic_write_text(dest: Path, content: str, encoding: str = "utf-8") -> Path:
    import tempfile
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as f:
            f.write(content)
        os.replace(tmp_path, dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return dest


def sanitize_rainmeter_val(val: Any) -> str:
    s = str(val).replace("\r", " ").replace("\n", " ")
    s = re.sub(r"\[\s*![A-Za-z0-9_]+.*$", "", s)
    s = s.replace("#", "")
    return s.strip()[:80]


# ---------------------------------------------------------------------------
# Resilient SRT Parser (UTF-8-SIG / UTF-16 / CP1252)
# ---------------------------------------------------------------------------

TIMECODE_RE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3})\s*-->\s*(?P<end>\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3})"
)
SDH_TAG_RE = re.compile(r"[\[\(]([^\]\)]{2,80})[\]\)]")
SPEAKER_RE = re.compile(r"^\s*(?:-\s*)?([A-Z][A-Z0-9\s\.\-]{1,22}):\s*")
HTML_TAG_RE = re.compile(r"<[^>]+>")


def read_text_resilient(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def parse_srt(srt_path: Path) -> list[SubtitleBlock]:
    content = read_text_resilient(srt_path).replace("\r\n", "\n").replace("\r", "\n")
    raw_chunks = re.split(r"\n\s*\n", content.strip())
    blocks: list[SubtitleBlock] = []

    for idx_fallback, chunk in enumerate(raw_chunks, start=1):
        lines = [ln.strip() for ln in chunk.split("\n") if ln.strip()]
        if not lines:
            continue

        tc_line_idx = None
        tc_match = None
        for i, ln in enumerate(lines[:3]):
            m = TIMECODE_RE.search(ln)
            if m:
                tc_line_idx = i
                tc_match = m
                break
        if tc_match is None or tc_line_idx is None:
            continue

        try:
            sub_idx = int(re.sub(r"\D", "", lines[0])) if tc_line_idx > 0 else idx_fallback
        except ValueError:
            sub_idx = idx_fallback

        start_sec = parse_timecode(tc_match.group("start"))
        end_sec = max(start_sec + 0.2, parse_timecode(tc_match.group("end")))
        body_raw = "\n".join(lines[tc_line_idx + 1 :])
        body_unescaped = html.unescape(HTML_TAG_RE.sub("", body_raw)).strip()

        sdh_tags = [t.strip() for t in SDH_TAG_RE.findall(body_unescaped) if t.strip()]

        speaker = None
        for ln in body_unescaped.split("\n"):
            sm = SPEAKER_RE.match(ln)
            if sm:
                speaker = sm.group(1).strip()
                break

        clean_dialogue = SDH_TAG_RE.sub(" ", body_unescaped)
        clean_dialogue = SPEAKER_RE.sub("", clean_dialogue)
        clean_dialogue = re.sub(r"[♪♫]+", " ", clean_dialogue)
        clean_dialogue = re.sub(r"\s+", " ", clean_dialogue).strip()

        alpha_chars = [c for c in clean_dialogue if c.isalpha()]
        upper_ratio = (
            sum(1 for c in alpha_chars if c.isupper()) / len(alpha_chars)
            if len(alpha_chars) >= 4
            else 0.0
        )

        words = re.findall(r"[A-Za-z0-9']+", clean_dialogue)
        exclamations = body_unescaped.count("!")
        interruptions = body_unescaped.count("--") + body_unescaped.count("—")

        blocks.append(
            SubtitleBlock(
                index=sub_idx,
                start_sec=start_sec,
                end_sec=end_sec,
                raw_text=body_unescaped,
                clean_text=clean_dialogue,
                sdh_tags=sdh_tags,
                speaker=speaker,
                word_count=len(words),
                exclamations=exclamations,
                interruptions=interruptions,
                upper_ratio=round(upper_ratio, 3),
            )
        )

    blocks.sort(key=lambda b: (b.start_sec, b.index))
    return blocks


# ---------------------------------------------------------------------------
# Scene Boundary Chunking & Acoustic/Cadence Scoring
# ---------------------------------------------------------------------------

def chunk_into_scenes(
    blocks: list[SubtitleBlock],
    gap_threshold_sec: float = 5.5,
    min_scene_sec: float = 18.0,
    max_scene_sec: float = 150.0,
) -> list[SceneChunk]:
    if not blocks:
        return []

    raw_scenes: list[list[SubtitleBlock]] = [[blocks[0]]]
    for prev, curr in zip(blocks, blocks[1:]):
        gap = max(0.0, curr.start_sec - prev.end_sec)
        curr_span = curr.end_sec - raw_scenes[-1][0].start_sec
        has_major_alarm = any(
            re.search(r"\b(alarm|klaxon|explosion|breach|siren)\b", t, re.I)
            for t in curr.sdh_tags
        )

        if (gap >= gap_threshold_sec and curr_span >= min_scene_sec) or curr_span >= max_scene_sec or (
            has_major_alarm and curr_span >= min_scene_sec * 0.75
        ):
            raw_scenes.append([curr])
        else:
            raw_scenes[-1].append(curr)

    # Merge trailing micro-scene if too short
    if len(raw_scenes) > 1 and (raw_scenes[-1][-1].end_sec - raw_scenes[-1][0].start_sec) < (min_scene_sec * 0.5):
        raw_scenes[-2].extend(raw_scenes[-1])
        raw_scenes.pop()

    scenes: list[SceneChunk] = []
    for idx, grp in enumerate(raw_scenes):
        s_start = 0.0 if idx == 0 else grp[0].start_sec
        s_end = grp[-1].end_sec
        scenes.append(SceneChunk(scene_id=idx, start_sec=s_start, end_sec=s_end, blocks=grp))

    # Make timeline strictly contiguous (each scene owns the room until the next scene starts)
    for i in range(len(scenes) - 1):
        scenes[i].end_sec = scenes[i + 1].start_sec
    if scenes:
        scenes[-1].end_sec = max(scenes[-1].end_sec, blocks[-1].end_sec + 5.0)

    return scenes


def classify_scene_deterministic(scene: SceneChunk) -> None:
    span = max(1.0, scene.end_sec - scene.start_sec)
    total_words = sum(b.word_count for b in scene.blocks)
    wpm = (total_words / span) * 60.0

    gaps = [
        max(0.0, c.start_sec - p.end_sec)
        for p, c in zip(scene.blocks, scene.blocks[1:])
    ]
    max_gap = max(gaps) if gaps else span
    mean_gap = (sum(gaps) / len(gaps)) if gaps else span

    exclam_rate = sum(b.exclamations for b in scene.blocks) / max(1, len(scene.blocks))
    inter_rate = sum(b.interruptions for b in scene.blocks) / max(1, len(scene.blocks))
    shout_blocks = sum(1 for b in scene.blocks if b.upper_ratio > 0.65)

    all_tags = [t for b in scene.blocks for t in b.sdh_tags]
    tag_blob = " ".join(all_tags).lower()
    text_blob = " ".join(b.clean_text for b in scene.blocks).lower()
    speakers = " ".join(b.speaker or "" for b in scene.blocks).lower()
    full_tokens = re.findall(r"[a-z']+", f"{tag_blob} {text_blob} {speakers}")
    tag_tokens = re.findall(r"[a-z']+", tag_blob)

    def lex_hits(cat: str) -> float:
        vocab = LEXICON[cat]
        # SDH acoustic tags carry 2.5x weight over spoken dialogue
        return sum(1.0 for tok in full_tokens if tok in vocab) + sum(
            1.5 for tok in tag_tokens if tok in vocab
        )

    scores: dict[str, float] = {
        "HULL_HAZARD": (
            lex_hits("hazard") * 2.4
            + exclam_rate * 3.2
            + shout_blocks * 1.8
            + (1.5 if wpm > 145 else 0.0)
        ),
        "TACTICAL_SUBMERSIBLE": (
            lex_hits("tactical") * 2.1
            + inter_rate * 1.4
            + (2.5 if "coffey" in full_tokens or "umbilical" in full_tokens else 0.0)
        ),
        "ABYSSAL_ISOLATION": (
            lex_hits("abyssal") * 2.0
            + (3.0 if mean_gap >= 4.0 else 0.0)
            + (2.2 if wpm < 45 else 0.0)
            + (1.5 if max_gap >= 8.0 else 0.0)
        ),
        "BIOLUM_CONTACT": (
            lex_hits("biolum") * 2.5
            + (1.5 if wpm < 75 and exclam_rate < 0.3 else 0.0)
        ),
        "COMMAND_TELEMETRY": (
            lex_hits("telemetry") * 2.1
            + (1.2 if 65 <= wpm <= 130 and exclam_rate < 0.25 else 0.0)
        ),
        "CLINICAL_TENSION": (
            lex_hits("clinical") * 2.0
            + inter_rate * 1.6
            + (1.8 if 3.0 <= mean_gap <= 7.5 else 0.0)
        ),
        "KINETIC_SURGE": (
            lex_hits("kinetic") * 1.9
            + exclam_rate * 2.2
            + (2.4 if wpm > 135 else 0.0)
        ),
        "NOCTURNE_DIALOGUE": (
            2.6 + (1.8 if 55 <= wpm <= 125 and exclam_rate < 0.2 else 0.0)
        ),
    }

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_state, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    total_score = sum(max(0.01, v) for v in scores.values())

    margin = (best_score - second_score) / max(1.0, best_score)
    confidence = min(0.99, max(0.35, round(0.45 + 0.5 * margin + (best_score / (total_score + 5.0)) * 0.3, 3)))

    scene.state_key = best_state
    scene.confidence = confidence
    scene.dominant_tags = list(dict.fromkeys(all_tags))[:5]
    scene.metrics = {
        "duration_sec": round(span, 2),
        "wpm": round(wpm, 1),
        "mean_gap_sec": round(mean_gap, 2),
        "max_gap_sec": round(max_gap, 2),
        "exclamation_rate": round(exclam_rate, 2),
    }


def extract_transient_triggers(blocks: list[SubtitleBlock]) -> list[dict[str, Any]]:
    triggers: list[dict[str, Any]] = []
    for blk in blocks:
        if not blk.sdh_tags:
            continue
        joined = " ; ".join(blk.sdh_tags)
        for trig_type, spec in TRANSIENT_TAG_MAP.items():
            if re.search(spec["pattern"], joined, re.I):
                triggers.append(
                    {
                        "timestamp_sec": round(blk.start_sec, 3),
                        "timecode": sec_to_timecode(blk.start_sec),
                        "trigger": trig_type,
                        "sdh_source": joined[:90],
                        "flash_hex": spec["flash_hex"],
                        "flash_rgb": hex_to_rgb(spec["flash_hex"]),
                        "lifx_bri_boost_pct": spec["lifx_bri_boost"],
                        "duration_ms": spec["duration_ms"],
                    }
                )
                break
    return triggers


# ---------------------------------------------------------------------------
# Optional LLM DOP Palette Pass (Stdlib urllib, Gemini API compatible)
# ---------------------------------------------------------------------------

def maybe_apply_llm_dop_pass(
    movie_title: str,
    states: dict[str, dict[str, Any]],
    scenes: list[SceneChunk],
    api_key: str | None,
) -> bool:
    """
    Optional offline-safe pass: queries Gemini REST API to tailor state headers & HSBK
    colors specifically to the film's Director of Photography color grade.
    Falls back cleanly if no API key or network is available.
    """
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        return False

    sample_digest = [
        {
            "scene_id": sc.scene_id,
            "tc": sec_to_timecode(sc.start_sec),
            "initial_state": sc.state_key,
            "tags": sc.dominant_tags[:3],
            "sample": " / ".join(b.clean_text for b in sc.blocks[:2] if b.clean_text)[:120],
        }
        for sc in scenes[:16]
    ]

    prompt = (
        f"Film: {movie_title}\n"
        f"Existing state keys: {list(states.keys())}\n"
        f"Sample SRT scenes: {json.dumps(sample_digest)}\n"
        "Return strict JSON mapping each existing state key to:\n"
        '{"hud_header": "SHORT // UPPERCASE LABEL", "lifx_hsbk": [hue_0_360, sat_0_100, bri_15_48, kelvin_2000_6500], '
        '"phosphor_primary": "#RRGGBB", "stick_rgb": "#RRGGBB"}\n'
        "Keep room brightness <= 48% for dark-room chiaroscuro Mini-LED contrast."
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
        }
    ).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=18) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text_out = body["candidates"][0]["content"]["parts"][0]["text"]
        overrides = json.loads(text_out)
        for st_key, patch in overrides.items():
            if st_key not in states or not isinstance(patch, dict):
                continue
            if "hud_header" in patch:
                states[st_key]["hud_header"] = str(patch["hud_header"])[:36]
            if "lifx_hsbk" in patch and isinstance(patch["lifx_hsbk"], list) and len(patch["lifx_hsbk"]) == 4:
                h, s, b, k = [int(v) for v in patch["lifx_hsbk"]]
                states[st_key]["lifx_hsbk"] = [h % 360, max(0, min(100, s)), max(10, min(55, b)), max(1500, min(9000, k))]
            if "phosphor_primary" in patch and re.match(r"^#[0-9A-Fa-f]{6}$", str(patch["phosphor_primary"])):
                states[st_key]["abyssprog_scheme"]["phosphor_primary"] = str(patch["phosphor_primary"]).upper()
            if "stick_rgb" in patch and re.match(r"^#[0-9A-Fa-f]{6}$", str(patch["stick_rgb"])):
                states[st_key]["stick_rgb"] = str(patch["stick_rgb"]).upper()
        return True
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"[WARN] LLM DOP pass skipped ({exc}); using deterministic Abyss PRoG profiles.", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Manifest Builder & Runtime Lookup Probe
# ---------------------------------------------------------------------------

def build_state_dictionary(movie_title: str) -> dict[str, dict[str, Any]]:
    states = json.loads(json.dumps(BASE_ARCHETYPES))
    slug = slugify(movie_title)

    for preset_key, patches in FILM_PRESETS.items():
        if preset_key in slug:
            for st_key, patch in patches.items():
                if st_key in states:
                    for k, v in patch.items():
                        if k == "abyssprog_scheme" and isinstance(v, dict):
                            states[st_key]["abyssprog_scheme"].update(v)
                        else:
                            states[st_key][k] = v
            break

    # Enrich every state with precomputed LAN uint16 HSBK and OpenRGB integer tuples
    for st in states.values():
        st["lifx_lan_u16"] = hsbk_to_lifx_lan_u16(st["lifx_hsbk"])
        st["stick_rgb_tuple"] = hex_to_rgb(st["stick_rgb"])
        r, g, b = hex_to_rgb(st["abyssprog_scheme"]["phosphor_primary"])
        st["abyssprog_scheme"]["rainmeter_rgb"] = f"{r},{g},{b}"

    return states


def compile_srt_to_manifest(
    srt_path: Path,
    movie_title: str | None = None,
    gap_threshold_sec: float = 5.5,
    min_scene_sec: float = 18.0,
    use_llm: bool = False,
    api_key: str | None = None,
) -> dict[str, Any]:
    blocks = parse_srt(srt_path)
    if not blocks:
        raise ValueError(f"No valid SRT subtitle blocks parsed from: {srt_path}")

    inferred_title = movie_title or re.sub(r"[._\-]+", " ", srt_path.stem).strip().title()
    movie_slug = slugify(inferred_title)

    scenes = chunk_into_scenes(blocks, gap_threshold_sec=gap_threshold_sec, min_scene_sec=min_scene_sec)
    for sc in scenes:
        classify_scene_deterministic(sc)

    # Coalesce consecutive chunks that resolved to the exact same narrative state
    coalesced: list[SceneChunk] = []
    for sc in scenes:
        if coalesced and coalesced[-1].state_key == sc.state_key:
            prev = coalesced[-1]
            prev.end_sec = sc.end_sec
            prev.blocks.extend(sc.blocks)
            classify_scene_deterministic(prev)
        else:
            sc.scene_id = len(coalesced)
            coalesced.append(sc)
    scenes = coalesced

    states = build_state_dictionary(inferred_title)
    llm_applied = False
    if use_llm:
        llm_applied = maybe_apply_llm_dop_pass(inferred_title, states, scenes, api_key)
        if llm_applied:
            for st in states.values():
                st["lifx_lan_u16"] = hsbk_to_lifx_lan_u16(st["lifx_hsbk"])
                st["stick_rgb_tuple"] = hex_to_rgb(st["stick_rgb"])
                r, g, b = hex_to_rgb(st["abyssprog_scheme"]["phosphor_primary"])
                st["abyssprog_scheme"]["rainmeter_rgb"] = f"{r},{g},{b}"

    transients = extract_transient_triggers(blocks)

    timeline_entries: list[dict[str, Any]] = []
    state_usage_counts: dict[str, int] = {}
    for sc in scenes:
        state_usage_counts[sc.state_key] = state_usage_counts.get(sc.state_key, 0) + 1
        sample_lines = [b.clean_text for b in sc.blocks if b.clean_text][:2]
        anchor_line = " | ".join(sample_lines)[:140] if sample_lines else (
            f"[{sc.dominant_tags[0]}]" if sc.dominant_tags else "(ambient hold)"
        )
        timeline_entries.append(
            {
                "scene_id": sc.scene_id,
                "start_sec": round(sc.start_sec, 3),
                "end_sec": round(sc.end_sec, 3),
                "start_tc": sec_to_timecode(sc.start_sec),
                "end_tc": sec_to_timecode(sc.end_sec),
                "state": sc.state_key,
                "hud_header": states[sc.state_key]["hud_header"],
                "confidence": sc.confidence,
                "sdh_tags": sc.dominant_tags,
                "anchor_dialogue": anchor_line,
                "metrics": sc.metrics,
            }
        )

    total_duration = round(scenes[-1].end_sec, 3) if scenes else 0.0

    return {
        "schema": "aether.abyssprog.cues.v1",
        "movie_id": movie_slug,
        "title": inferred_title,
        "compiled_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "compiler_mode": "hybrid_llm_dop" if llm_applied else "deterministic_airgapped",
        "source_srt": srt_path.name,
        "subtitle_blocks_parsed": len(blocks),
        "scene_count": len(timeline_entries),
        "transient_trigger_count": len(transients),
        "duration_sec": total_duration,
        "duration_tc": sec_to_timecode(total_duration),
        "state_distribution": state_usage_counts,
        "hardware_targets": {
            "hud_skin": "GibsonSuite_MKIV_AbyssPRoG",
            "manifest_bus": "%USERPROFILE%\\GibsonSuite\\aether_manifest.json",
            "state_bus": "%USERPROFILE%\\GibsonSuite\\abyss_state.json",
            "openrgb_sdk_port": 6742,
            "lifx_protocol": "LAN_UDP_56700",
        },
        "states": states,
        "timeline": timeline_entries,
        "transient_triggers": transients,
    }


def lookup_state_at_timestamp(manifest: dict[str, Any], timestamp_sec: float) -> dict[str, Any]:
    """O(log N) timestamp lookup helper usable directly by aether_abyss_sync.py."""
    tl = manifest.get("timeline", [])
    if not tl:
        raise ValueError("Manifest contains an empty timeline.")
    starts = [entry["start_sec"] for entry in tl]
    idx = max(0, bisect.bisect_right(starts, timestamp_sec) - 1)
    win = tl[idx]
    st_profile = manifest["states"][win["state"]]
    return {"window": win, "profile": st_profile}


def write_abyss_state_seed(manifest: dict[str, Any], timestamp_sec: float, suite_dir: Path) -> Path:
    hit = lookup_state_at_timestamp(manifest, timestamp_sec)
    win = hit["window"]
    prof = hit["profile"]

    state_payload = {
        "updated_at": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "movie_id": manifest["movie_id"],
        "movie_title": manifest["title"],
        "srt_lock_sec": round(timestamp_sec, 3),
        "srt_lock_tc": sec_to_timecode(timestamp_sec),
        "active_state": win["state"],
        "hud_header": prof["hud_header"],
        "abyssprog_scheme": prof["abyssprog_scheme"],
        "lifx_hsbk": prof["lifx_hsbk"],
        "lifx_lan_u16": prof["lifx_lan_u16"],
        "stick_rgb": prof["stick_rgb"],
        "stick_rgb_tuple": prof["stick_rgb_tuple"],
        "pulse_profile": prof["pulse_profile"],
        "mic_spike_gain": prof["mic_spike_gain"],
        "anchor_dialogue": win["anchor_dialogue"],
    }
    target = suite_dir / "abyss_state.json"
    atomic_write_text(target, json.dumps(state_payload, indent=2))

    # Format injection-safe Rainmeter variables snippet (abyss_cue_bridge.inc)
    scheme = prof["abyssprog_scheme"]
    p_rgb = ",".join(str(c) for c in hex_to_rgb(scheme["phosphor_primary"]))
    s_rgb = ",".join(str(c) for c in hex_to_rgb(scheme["phosphor_secondary"]))
    d_rgb = ",".join(str(c) for c in hex_to_rgb(scheme["phosphor_dim"]))
    inc_lines = [
        "[Variables]",
        f'AbyssMovieTitle={sanitize_rainmeter_val(manifest["title"])}',
        f'AbyssHudHeader={sanitize_rainmeter_val(prof["hud_header"])}',
        f'AbyssStateKey={sanitize_rainmeter_val(win["state"])}',
        f'AbyssPhosphorPrimary={p_rgb}',
        f'AbyssPhosphorSecondary={s_rgb}',
        f'AbyssPhosphorDim={d_rgb}',
        f'AbyssBorderAlpha={int(scheme["widget_border_alpha"])}',
        f'AbyssTelemetryMode={sanitize_rainmeter_val(scheme["telemetry_mode"])}',
        "",
    ]
    atomic_write_text(suite_dir / "abyss_cue_bridge.inc", "\n".join(inc_lines))

    # Non-destructively update `abyss_cinema` telemetry namespace inside aether_manifest.json if present
    manifest_bus = suite_dir / "aether_manifest.json"
    if manifest_bus.exists():
        try:
            root_doc = json.loads(manifest_bus.read_text(encoding="utf-8-sig"))
            if isinstance(root_doc, dict):
                root_doc["abyss_cinema"] = state_payload
                atomic_write_text(manifest_bus, json.dumps(root_doc, indent=2))
        except Exception:
            pass

    return target


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Compile any .srt subtitle file into an Abyss PRoG cinema cues JSON manifest."
    )
    p.add_argument("srt", type=Path, help="Path to input .srt subtitle file")
    p.add_argument("--title", type=str, default=None, help="Explicit movie title (auto-inferred from filename if omitted)")
    p.add_argument(
        "-o", "--out", type=Path, default=None,
        help=r"Output JSON path (defaults to %USERPROFILE%\GibsonSuite\cues\<slug>_cues.json if GibsonSuite exists, else alongside .srt)",
    )
    p.add_argument("--gap", type=float, default=5.5, help="Silence gap threshold in seconds for scene splits (default: 5.5)")
    p.add_argument("--min-scene", type=float, default=18.0, help="Minimum scene duration in seconds to prevent thrashing (default: 18.0)")
    p.add_argument("--llm", action="store_true", help="Run optional Gemini DOP palette refinement pass (uses GEMINI_API_KEY)")
    p.add_argument("--probe", type=str, default=None, help="Test lookup at a specific timecode (e.g., 00:58:23)")
    p.add_argument(
        "--seed-bus", action="store_true",
        help=r"Write initial state snapshot to %USERPROFILE%\GibsonSuite\abyss_state.json (at --probe timecode or 00:00:00)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if not args.srt.exists():
        print(f"[ERROR] SRT file not found: {args.srt}", file=sys.stderr)
        return 1

    manifest = compile_srt_to_manifest(
        srt_path=args.srt,
        movie_title=args.title,
        gap_threshold_sec=args.gap,
        min_scene_sec=args.min_scene,
        use_llm=args.llm,
    )

    if args.out is not None:
        out_path = args.out
    elif DEFAULT_SUITE_DIR.exists():
        out_path = DEFAULT_SUITE_DIR / "cues" / f"{manifest['movie_id']}_cues.json"
    else:
        out_path = args.srt.parent / f"{manifest['movie_id']}_cues.json"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out_path, json.dumps(manifest, indent=2))

    print(f"[OK] Compiled '{manifest['title']}' ({manifest['compiler_mode']})")
    print(f"     Blocks: {manifest['subtitle_blocks_parsed']} | Scenes: {manifest['scene_count']} | Transients: {manifest['transient_trigger_count']}")
    print(f"     Output: {out_path}")

    probe_sec = parse_timecode(args.probe) if args.probe else 0.0
    if args.probe:
        hit = lookup_state_at_timestamp(manifest, probe_sec)
        win, prof = hit["window"], hit["profile"]
        print(
            f"[PROBE @ {sec_to_timecode(probe_sec)}] {prof['hud_header']} ({win['state']})\n"
            f"     Phosphor: {prof['abyssprog_scheme']['phosphor_primary']} | "
            f"LIFX HSBK: {prof['lifx_hsbk']} | Stick RGB: {prof['stick_rgb']} | "
            f"Mic Gain: {prof['mic_spike_gain']}"
        )

    if args.seed_bus:
        suite_target = DEFAULT_SUITE_DIR if DEFAULT_SUITE_DIR.exists() else out_path.parent
        bus_file = write_abyss_state_seed(manifest, probe_sec, suite_target)
        print(f"[BUS] Seeded live state -> {bus_file}")

    return 0

# === BEGIN AETHER OP SPELL v1.4.2 ===
import json as _op_json
import re as _op_re
import aether_acoustic_sync as _aas_tap
import aether_visualizer_widget as _avw_tap

LAST_RAW_SRT_CUES: list[dict] = []
LAST_RAW_SRT_SIG: str = ""
LAST_VISUALIZER_SKIN: dict = dict(_avw_tap.DEFAULT_VISUALIZER_SKIN)


def _tap_capture_srt_args(args, kwargs) -> None:
    global LAST_RAW_SRT_CUES, LAST_RAW_SRT_SIG
    for val in list(args) + list(kwargs.values()):
        if isinstance(val, str) and "-->" in val and len(val) > 40:
            cues = _aas_tap.parse_raw_srt_cues(val)
            if cues:
                LAST_RAW_SRT_CUES = cues
                LAST_RAW_SRT_SIG = f"{len(cues)}:{cues[0]['start_sec']}:{cues[-1]['end_sec']}"
                break


for _fn_name, _fn_obj in list(globals().items()):
    if callable(_fn_obj) and not _fn_name.startswith("_") and getattr(_fn_obj, "__module__", "") == __name__:
        if any(k in _fn_name.lower() for k in ("compile", "parse", "srt", "manifest")):
            def _make_wrapper(_orig):
                def _wrapped(*a, **kw):
                    _tap_capture_srt_args(a, kw)
                    return _orig(*a, **kw)
                return _wrapped
            globals()[_fn_name] = _make_wrapper(_fn_obj)

_JUNK_TOKENS = _op_re.compile(
    r"\b(2160p|1080p|720p|480p|4k|uhd|bluray|blu-ray|brrip|bdrip|web-dl|webrip|hdrip|dvdrip|remux|"
    r"x264|x265|h264|h265|hevc|av1|10bit|hdr|hdr10|dv|dolby|vision|atmos|truehd|dts|aac|ac3|eac3|"
    r"proper|repack|extended|unrated|directors\.cut|theatrical|imax|sdh|hi|eng|english|en|sub|subs)\b",
    _op_re.IGNORECASE,
)

_EXPECTED_ARCHETYPES = (
    "ABYSSAL_ISOLATION",
    "COMMAND_TELEMETRY",
    "SONAR_PING_CADENCE",
    "TACTICAL_SUBMERSIBLE",
    "HULL_HAZARD",
    "BIOLUM_CONTACT",
    "SURFACE_BREATH",
    "FINAL_ASCENT",
)


def find_sync_target_seconds(manifest: dict | None, query: str) -> tuple[float | None, str]:
    q = str(query or "").strip()
    if not q:
        return None, "Enter a Prime Video timecode (e.g. 00:43:55) or 2 words of dialogue."
    tc_m = _op_re.match(r"^(?:(\d{1,2}):)?(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?$", q)
    if tc_m:
        hh = int(tc_m.group(1) or 0)
        mm = int(tc_m.group(2) or 0)
        ss = int(tc_m.group(3) or 0)
        ms = int((tc_m.group(4) or "0").ljust(3, "0")[:3])
        return hh * 3600.0 + mm * 60.0 + ss + (ms / 1000.0), f"Timecode {hh:02d}:{mm:02d}:{ss:02d}"
    if _op_re.match(r"^\d+(?:\.\d+)?$", q):
        sec = float(q)
        return sec, f"{sec:.1f}s"

    man = manifest or {}
    cues = LAST_RAW_SRT_CUES or man.get("cues") or man.get("timeline") or man.get("scenes") or []
    q_low = q.lower()
    words = [w for w in _op_re.split(r"\W+", q_low) if w]
    best_sec, best_txt, best_score = None, "", 0
    for c in cues:
        if not isinstance(c, dict):
            continue
        hay = " ".join(str(c.get(k) or "") for k in ("text", "sample_text", "dialogue", "hud_header", "state"))
        hay_low = hay.lower()
        score = 10 if q_low in hay_low else sum(2 for w in words if w in hay_low)
        if score > best_score:
            st_sec = c.get("start_sec", c.get("start", c.get("tc_sec", 0.0)))
            try:
                best_sec = float(st_sec)
                best_score = score
                best_txt = hay.strip().replace("\n", " ")[:60]
            except Exception:
                pass
    if best_sec is not None:
        return best_sec, f'Matched "{best_txt}" @ {best_sec:.1f}s'
    return None, f'No subtitle cue matching "{q}" in loaded track.'


def clean_release_movie_title(raw_name: str) -> str:
    s = str(raw_name or "").strip()
    s = _op_re.sub(r"\.(srt|ass|ssa|vtt|sub|zip|mkv|mp4)$", "", s, flags=_op_re.IGNORECASE)
    s = s.replace(".", " ").replace("_", " ").strip()
    yr_m = _op_re.search(r"\b(19\d{2}|20\d{2})\b", s)
    year = yr_m.group(1) if yr_m else ""
    if yr_m:
        s = s[: yr_m.start()].strip(" -()[\t")
    s = _JUNK_TOKENS.sub(" ", s)
    s = _op_re.sub(r"\s+", " ", s).strip(" -_[]()")
    if not s or s.lower() in {"active srt", "demo", "english", "en", "subtitles", "subtitle", "track1"}:
        return ""
    return f"{s} ({year})" if year and year not in s else s


def _clean_hex6(val, fallback: str = "#00D8FF") -> str:
    s = str(val or "").strip().upper()
    m = _op_re.search(r"#?([0-9A-F]{6})(?:[0-9A-F]{2})?\b", s)
    if m:
        return "#" + m.group(1)
    m3 = _op_re.search(r"#([0-9A-F]{3})\b", s)
    if m3:
        c = m3.group(1)
        return f"#{c[0]*2}{c[1]*2}{c[2]*2}"
    return fallback


def _clean_num(val, lo: int, hi: int, default: int) -> int:
    if isinstance(val, (int, float)):
        n = int(round(val))
    else:
        m = _op_re.search(r"-?\d+(?:\.\d+)?", str(val or ""))
        n = int(round(float(m.group(0)))) if m else default
    return max(lo, min(hi, n))


def extract_ai_palette_and_skin(raw_clip: str, movie_title: str = "") -> tuple[dict, dict]:
    '''Extracts BOTH the 8 lighting archetype states AND the custom visualizer_skin block!'''
    global LAST_VISUALIZER_SKIN
    txt = str(raw_clip or "").strip()
    txt = _op_re.sub(r"^```(?:json)?\s*", "", txt, flags=_op_re.IGNORECASE)
    txt = _op_re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object { ... } found in clipboard.")
    blob = _op_re.sub(r",\s*([}\]])", r"\1", txt[start : end + 1])
    parsed = _op_json.loads(blob)
    if not isinstance(parsed, dict):
        raise ValueError("Clipboard JSON root must be an object.")

    raw_skin = parsed.get("visualizer_skin") if isinstance(parsed.get("visualizer_skin"), dict) else None
    state_src = parsed
    for wrap_key in ("states", "palette", "archetypes", "cues", "profiles"):
        if wrap_key in parsed and isinstance(parsed[wrap_key], dict):
            state_src = parsed[wrap_key]
            if raw_skin is None and isinstance(state_src.get("visualizer_skin"), dict):
                raw_skin = state_src.get("visualizer_skin")
            break

    cleaned = {}
    for key, val in state_src.items():
        k_up = str(key).strip().upper()
        if k_up not in _EXPECTED_ARCHETYPES or not isinstance(val, dict):
            continue
        entry = dict(val)
        hdr = _op_re.sub(r"[\r\n\[\]!]+", " ", str(entry.get("hud_header") or k_up)).strip().upper()[:28]
        entry["hud_header"] = hdr or k_up
        hsbk = entry.get("lifx_hsbk")
        if isinstance(hsbk, (list, tuple)) and len(hsbk) >= 4:
            entry["lifx_hsbk"] = [
                _clean_num(hsbk[0], 0, 360, 205),
                _clean_num(hsbk[1], 0, 100, 80),
                _clean_num(hsbk[2], 14, 48, 24),
                _clean_num(hsbk[3], 1800, 7500, 3500),
            ]
        else:
            entry["lifx_hsbk"] = [205, 80, 24, 3500]
        pri = _clean_hex6(entry.get("phosphor_primary"), "#00D8FF")
        sec = _clean_hex6(entry.get("phosphor_secondary"), pri)
        stk = _clean_hex6(entry.get("stick_rgb"), pri)
        entry["phosphor_primary"] = pri
        entry["phosphor_secondary"] = sec
        entry["stick_rgb"] = stk
        cleaned[k_up] = entry

    if not cleaned:
        raise ValueError("JSON did not contain any valid Aether lighting archetype keys.")

    clean_skin = _avw_tap.sanitize_visualizer_skin(raw_skin, movie_title=movie_title)
    LAST_VISUALIZER_SKIN = clean_skin
    return cleaned, clean_skin


def extract_ai_palette_json(raw_clip: str) -> dict:
    states, _ = extract_ai_palette_and_skin(raw_clip)
    return states


def build_op_colorist_spell(
    manifest: dict | None = None,
    movie_override: str = "",
    vibe_note: str = "",
) -> str:
    man = manifest or {}
    loaded_title = str(man.get("movie_title") or "").strip()
    is_demo = "abyss" in loaded_title.lower() and "demo" in loaded_title.lower()
    chosen_title = (
        movie_override.strip()
        or ("" if is_demo else clean_release_movie_title(loaded_title))
        or loaded_title
        or "Any Film (Specify Title)"
    )
    override_differs_from_demo = is_demo and bool(movie_override.strip()) and ("abyss" not in movie_override.lower())

    beats_section = ""
    raw_cues = man.get("cues") or man.get("timeline") or man.get("scenes") or []
    if raw_cues and not override_differs_from_demo:
        step = max(1, len(raw_cues) // 12)
        picked = raw_cues[::step][:12]
        lines = []
        for c in picked:
            if isinstance(c, dict):
                tc = c.get("start_tc") or c.get("tc") or c.get("start_sec", "")
                st = c.get("state") or c.get("archetype", "")
                tx = str(c.get("text") or c.get("sample_text") or c.get("hud_header") or "").replace("\n", " ")[:105]
                lines.append(f"  - [{tc}] ({st}) {tx}")
        if lines:
            beats_section = "\nSAMPLED TIMECODED BEATS FROM LOADED .SRT:\n" + "\n".join(lines) + "\n"

    vibe_line = (
        f'  CREATIVE LUT : "{vibe_note.strip()}"'
        if vibe_note.strip()
        else "  CREATIVE LUT : Authentic theatrical Director of Photography (DOP) film stock, split-toning & diegetic practicals"
    )

    sep = "=" * 74
    return "\n".join([
        "You are an Academy Award-winning Master Film Colorist (Company 3 Senior DI), ASC Director of Photography,",
        "and Sci-Fi UI/HUD Graphic Designer (Territory Studio / Cantina Creative), engineering BOTH a dark-room",
        "multi-zone RGB lighting score AND a bespoke Cyberdeck Visualizer HUD Skin for:",
        "",
        f'  TARGET WORK  : "{chosen_title}"',
        vibe_line,
        beats_section.rstrip(),
        sep,
        "PHASE 1 - PHOTOCHEMICAL & DIEGETIC RECALL",
        sep,
        f'1. Recall the exact visual grammar of "{chosen_title}": its Director of Photography, film stock/sensor, and theatrical LUT.',
        "2. Identify real DIEGETIC light sources (sodium lamps, CRT monitors, sonar/starship consoles, neon rain, firelight, bioluminescence).",
        "3. Establish KEY vs. SHADOW SPLIT-TONING (35-180 deg hue separation) for 3D addressable strip gradients.",
        "",
        sep,
        "PHASE 2 - DARK-ROOM MINI-LED / OLED OPTICAL PHYSICS RULES (MANDATORY)",
        sep,
        "- CHIAROSCURO BRIGHTNESS CEILING (`lifx_hsbk` = [Hue 0-360, Sat 0-100, Bri 14-48, Kelvin 1800-7500]):",
        "  * NEVER exceed 48% room brightness (preserves OLED/Mini-LED ink blacks & human dark adaptation).",
        "  * Quiet/dread: 14-20% Bri | Dialogue/suspense: 18-28% Bri | Action/awe: 26-36% Bri | Peak Crisis ONLY: 38-48% Bri.",
        "- SPATIAL ROLES: `phosphor_primary` (key hex), `phosphor_secondary` (shadow counterweight hex), `stick_rgb` (>=85% sat jewel accent).",
        f'- `hud_header`: <= 28 uppercase chars naming a real in-universe location/system from "{chosen_title}".',
        "",
        sep,
        "PHASE 3 - DESIGN THE IN-UNIVERSE VISUALIZER HUD SKIN (`visualizer_skin`)",
        sep,
        f'Design a live floating HUD & Rainmeter visualizer skin tailored to "{chosen_title}":',
        '- `skin_title`: <= 32 uppercase chars naming an authentic in-universe console/HUD (e.g. "NOSTROMO // MU-TH-UR 6000", "LAPD 2049 // SPINNER K-HUD").',
        '- `geometry_style`: Pick the SINGLE best-fitting live procedural display mode from these exact 5 Fullscreen Cyberdeck options:',
        '    * "BENTHIC_SEAFLOOR" (3D scrolling bathymetry/topographic canyon mesh + hydrophone + sonar - deep-sea, worlds, vehicles)',
        '    * "SONAR_RADAR"      (rotating sweep + range rings - naval, deep-sea, tactical tracking, stealth)',
        '    * "CRT_OSCILLOSCOPE" (phosphor dual-sine waveform - retro-futurist, horror, hacker, analog sci-fi)',
        '    * "SPECTRUM_BARS"    (11-band kinetic pillars - cyberpunk, action, musical, neon cityscapes)',
        '    * "HORIZON_PULSE"    (anamorphic horizon arc - space opera, desert epics, fantasy, prestige drama)',
        '- `accent_glyph`: 1 iconic Unicode symbol matching the world (e.g. "\u2295", "\u25c8", "\u25b2", "\u2318", "\u2726").',
        '- `bg_hex` & `grid_hex`: Ultra-dark HUD background (#04070C..#100812) and subtle reticle grid hex (#12263A..#2E1A36).',
        '- `telemetry_labels`: Array of 3 short uppercase in-universe gauge labels (<= 10 chars each, e.g. ["HULL PSI", "O2 MIX", "DEPTH M"]).',
        '- `pulse_speed`: Float 0.5 (slow atmospheric) to 1.8 (high-adrenaline).',
        "",
        sep,
        "PHASE 4 - MAP ALL 8 LIGHTING ARCHETYPE SLOTS + `visualizer_skin`",
        sep,
        "Reply with ONLY a single raw valid JSON object (no prose before or after) matching this exact schema:",
        "{",
        '  "visualizer_skin": {',
        '    "skin_title": "IN-UNIVERSE CONSOLE // HUD",',
        '    "geometry_style": "BENTHIC_SEAFLOOR",',
        '    "accent_glyph": "\u2295",',
        '    "bg_hex": "#05080E",',
        '    "grid_hex": "#13293D",',
        '    "telemetry_labels": ["GAUGE 1", "GAUGE 2", "GAUGE 3"],',
        '    "pulse_speed": 1.0',
        "  },",
        '  "ABYSSAL_ISOLATION": {"hud_header": "LOCATION // VOID", "lifx_hsbk": [210, 82, 16, 3600], "phosphor_primary": "#00B4D8", "phosphor_secondary": "#1D3557", "stick_rgb": "#0096C7"},',
        '  "COMMAND_TELEMETRY": {"hud_header": "...", "lifx_hsbk": [195, 45, 22, 3800], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."},',
        '  "SONAR_PING_CADENCE": {"hud_header": "...", "lifx_hsbk": [170, 70, 22, 3600], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."},',
        '  "TACTICAL_SUBMERSIBLE": {"hud_header": "...", "lifx_hsbk": [26, 90, 30, 2800], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."},',
        '  "HULL_HAZARD": {"hud_header": "...", "lifx_hsbk": [8, 96, 44, 2400], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."},',
        '  "BIOLUM_CONTACT": {"hud_header": "...", "lifx_hsbk": [285, 82, 34, 4400], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."},',
        '  "SURFACE_BREATH": {"hud_header": "...", "lifx_hsbk": [32, 65, 26, 2700], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."},',
        '  "FINAL_ASCENT": {"hud_header": "...", "lifx_hsbk": [215, 72, 28, 3500], "phosphor_primary": "#...", "phosphor_secondary": "#...", "stick_rgb": "#..."}',
        "}",
    ])


build_ai_colorist_prompt = build_op_colorist_spell
# === END AETHER OP SPELL v1.4.2 ===

# === BEGIN AETHER CRASH & ACTION ESCALATOR v1.7.1 ===
import re as _ae_re

_HAZARD_RE = _ae_re.compile(
    r"(\b(crane|breach|flood|flooding|alarm|klaxon|siren|explosion|explode|evacuate|emergency|mayday|"
    r"bulkhead|seal it|hatch|losing power|hull|impact|crash|crashing|dragging|umbilical|coming down|"
    r"going down|get out|watch out|look out|hold on|hang on|grab on|brace|fire|put that out|battery room|"
    r"leak|leaking|drown|drowning|pressure|compartment|topside|hurricane|warning|critical|alert|danger|"
    r"overload|jammed|trapped|collaps|rumbl|groan|screech|shatter|smash)\b|"
    r"oh,?\s*shit|holy\s*shit|oh,?\s*my\s*god|(?:oh,?\s*)?no,\s*no,\s*no|jesus!|help!|run!)",
    _ae_re.IGNORECASE,
)
_TACTICAL_RE = _ae_re.compile(
    r"(\b(rig|sub|submersible|cab|cable|winch|sonar|radar|ping|depth|trench|edge|drop|dropping|"
    r"wind|knots|waves|move|hurry|let's go|lets go|fast|quick|cut|disconnect|power|generator|console|helm)\b)",
    _ae_re.IGNORECASE,
)
_BIOLUM_RE = _ae_re.compile(
    r"\b(glow|glowing|violet|purple|biolum|tentacle|pseudopod|water column|window|beautiful|"
    r"angel|alien|nti|mothership|ark|shimmer|miracle|liquid|touching)\b",
    _ae_re.IGNORECASE,
)

_STATE_DEFAULTS_V172 = {
    "HULL_HAZARD": {
        "hud_header": "DEEP CORE // CRANE IMPACT ALERT",
        "lifx_hsbk": [6, 98, 46, 2400],
        "phosphor_primary": "#FF1E1E",
        "phosphor_secondary": "#FF7B00",
        "stick_rgb": "#FF1100",
        "fade_ms": 220,
    },
    "TACTICAL_SUBMERSIBLE": {
        "hud_header": "BENTHIC // UMBILICAL STRAIN",
        "lifx_hsbk": [24, 94, 34, 2700],
        "phosphor_primary": "#FF6A00",
        "phosphor_secondary": "#FFB000",
        "stick_rgb": "#FF4500",
        "fade_ms": 420,
    },
    "BIOLUM_CONTACT": {
        "hud_header": "NTI // BIOLUMINESCENT CONTACT",
        "lifx_hsbk": [288, 86, 38, 4400],
        "phosphor_primary": "#E040FB",
        "phosphor_secondary": "#00E5FF",
        "stick_rgb": "#E040FB",
        "fade_ms": 850,
    },
}


def escalate_manifest_dramatic_cues(manifest: dict | None) -> dict:
    if not isinstance(manifest, dict):
        return {}
    cues = manifest.get("cues") or manifest.get("timeline") or manifest.get("scenes") or []
    if not isinstance(cues, list) or not cues:
        return manifest

    # Pull raw SRT dialogue lines onto coarse scene blocks if manifest cues don't carry full text
    raw_srt = globals().get("LAST_RAW_SRT_CUES") or []

    states_map = manifest.setdefault("states", {})
    for k, v in _STATE_DEFAULTS_V172.items():
        states_map.setdefault(k, dict(v))

    def _apply_st(cue_dict: dict, st_key: str) -> None:
        prof = states_map.get(st_key) or _STATE_DEFAULTS_V172[st_key]
        cue_dict["state"] = st_key
        cue_dict["archetype"] = st_key
        cue_dict["hud_header"] = prof.get("hud_header", st_key)
        cue_dict["lifx_hsbk"] = list(prof.get("lifx_hsbk", [6, 98, 46, 2400]))
        cue_dict["phosphor_primary"] = prof.get("phosphor_primary", "#FF1E1E")
        cue_dict["phosphor_secondary"] = prof.get("phosphor_secondary", "#FF7B00")
        cue_dict["stick_rgb"] = prof.get("stick_rgb", "#FF1100")
        cue_dict["fade_ms"] = prof.get("fade_ms", 240)

    texts = []
    for c in cues:
        if not isinstance(c, dict):
            texts.append("")
            continue
        st_s = float(c.get("start_sec", c.get("start", 0.0)) or 0.0)
        en_s = float(c.get("end_sec", c.get("end", st_s + 4.0)) or (st_s + 4.0))
        txt = " ".join(str(c.get(k) or "") for k in ("text", "sample_text", "dialogue")).strip()
        if raw_srt:
            extra = [rc["text"] for rc in raw_srt if (rc["end_sec"] >= st_s - 0.5 and rc["start_sec"] <= en_s + 0.5)]
            if extra:
                txt = (txt + " " + " ".join(extra)).strip()
        texts.append(txt)

    for idx, c in enumerate(cues):
        if not isinstance(c, dict):
            continue
        txt = texts[idx]
        if not txt:
            continue
        cur_st = str(c.get("state") or c.get("archetype") or "ABYSSAL_ISOLATION").upper()
        exclam = "!" in txt
        # Rapid-fire shouting cluster: this line + neighbor within 8s both have '!'
        cluster_shout = False
        if exclam:
            st_s = float(c.get("start_sec", c.get("start", 0.0)) or 0.0)
            for n_idx in (idx - 1, idx + 1):
                if 0 <= n_idx < len(cues) and "!" in texts[n_idx]:
                    n_st = float(cues[n_idx].get("start_sec", cues[n_idx].get("start", 0.0)) or 0.0)
                    if abs(n_st - st_s) <= 10.0:
                        cluster_shout = True
                        break

        if _HAZARD_RE.search(txt) or (cluster_shout and len(txt) <= 45):
            _apply_st(c, "HULL_HAZARD")
        elif _BIOLUM_RE.search(txt) and cur_st in ("ABYSSAL_ISOLATION", "COMMAND_TELEMETRY"):
            _apply_st(c, "BIOLUM_CONTACT")
        elif (_TACTICAL_RE.search(txt) or exclam) and cur_st in ("ABYSSAL_ISOLATION", "COMMAND_TELEMETRY"):
            _apply_st(c, "TACTICAL_SUBMERSIBLE")

    # Bridge crash/action gaps (<24s) so SFX impact shots between dialogue lines stay in Red Alert!
    for idx in range(len(cues) - 1):
        c_cur = cues[idx]
        c_nxt = cues[idx + 1]
        if not isinstance(c_cur, dict) or not isinstance(c_nxt, dict):
            continue
        st_cur = str(c_cur.get("state") or c_cur.get("archetype") or "")
        st_nxt = str(c_nxt.get("state") or c_nxt.get("archetype") or "")
        en_cur = float(c_cur.get("end_sec", c_cur.get("end", 0.0)) or 0.0)
        st_next_t = float(c_nxt.get("start_sec", c_nxt.get("start", en_cur)) or en_cur)
        if st_cur in ("HULL_HAZARD", "TACTICAL_SUBMERSIBLE") and 0.0 < (st_next_t - en_cur) <= 24.0:
            c_cur["end_sec"] = st_next_t
            if "end" in c_cur:
                c_cur["end"] = st_next_t
            if idx + 2 < len(cues) and st_nxt in ("ABYSSAL_ISOLATION", "COMMAND_TELEMETRY"):
                st_after = str(cues[idx + 2].get("state") or cues[idx + 2].get("archetype") or "")
                if st_after in ("HULL_HAZARD", "TACTICAL_SUBMERSIBLE"):
                    _apply_st(c_nxt, "HULL_HAZARD" if st_cur == "HULL_HAZARD" else "TACTICAL_SUBMERSIBLE")

    return manifest
# === END AETHER CRASH & ACTION ESCALATOR v1.7.1 ===


if __name__ == "__main__":
    raise SystemExit(main())

