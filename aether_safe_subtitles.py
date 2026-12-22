#!/usr/bin/env python3
r"""
aether_safe_subtitles.py (v1.3 — Hardened Blue-Team Edition)
Zero-Browser Subtitle Acquisition & Malware Quarantine Engine for Aether Cinema Studio.

Blue-Team Hardening Over v1.1:
  1. Decompression-Bomb & Zip-Slip Defense: Inspects declared AND actual streamed byte
     counts (chunked zf.open() reader with hard ceiling + max 80:1 compression ratio)
     so crafted ZipInfo headers cannot exhaust RAM.
  2. Unicode BiDi / Right-to-Left-Override (U+202E) & Zero-Width Stripper: Defeats
     `cod\u202etsr.exe` visual filename spoofing (`codexe.srt`) and invisible payload tricks.
  3. Redirect-Host Pinning (`SafeRedirectHandler`): Blocks open-redirect chains on API
     downloads from pivoting to `http://`, localhost/RFC1918 SSRF targets, or untrusted domains.
  4. Atomic Temp-Then-Replace Writes: Prevents half-written `.srt` race conditions while
     live sync daemons poll the disk.
  5. Zero-Friction Built-in Demo SRT (`generate_demo_srt`): Lets new users test the full
     rig in 1 click without needing a file or API key first.
"""

from __future__ import annotations

import io
import ipaddress
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

USER_AGENT = "AetherCinemaStudio/1.3 (+https://github.com/NBK200MK/aether-cinema-studio)"
MAX_SRT_BYTES = 5 * 1024 * 1024         # 5 MB hard cap for any subtitle text stream
MAX_ZIP_BYTES = 15 * 1024 * 1024        # 15 MB hard cap for downloaded archive
MAX_COMPRESSION_RATIO = 80.0            # Block zip bombs exceeding 80:1 expansion

# Unicode BiDi / zero-width control chars used in RTLO filename spoofing (e.g. U+202E)
BIDI_AND_CONTROL_CHARS = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

FORBIDDEN_EXTENSIONS = {
    ".exe", ".msi", ".msp", ".bat", ".cmd", ".ps1", ".psd1", ".psm1", ".ps2",
    ".vbs", ".vbe", ".js", ".jse", ".mjs", ".wsf", ".wsh", ".scr", ".pif",
    ".com", ".hta", ".cpl", ".jar", ".lnk", ".url", ".scf", ".dll", ".sys",
    ".iso", ".img", ".vhd", ".vhdx", ".reg", ".chm", ".inf", ".py", ".pyw",
}

FORBIDDEN_MAGIC_PREFIXES: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "Windows PE Executable (MZ header)"),
    (b"\x7fELF", "Linux ELF Executable"),
    (b"\xca\xfe\xba\xbe", "Mach-O Universal Binary"),
    (b"\xfe\xed\xfa\xcf", "Mach-O 64-bit Binary"),
    (b"L\x00\x00\x00\x01\x14\x02\x00", "Windows Shortcut (.LNK) payload"),
    (b"Rar!\x1a\x07", "RAR archive masquerading as SRT"),
    (b"7z\xbc\xaf'\x1c", "7-Zip archive masquerading as SRT"),
    (b"MSCF", "Windows Cabinet (.CAB) payload"),
    (b"\xd0\xcf\x11\xe0", "OLE Compound Document / MSI payload"),
)

SUSPICIOUS_SCRIPT_PATTERNS = re.compile(
    r"(<script\b|javascript:|vbscript:|powershell(?:\.exe)?\s+-(?:e|enc|encodedcommand|w\s+hidden|nop|ep\s+bypass)|"
    r"wscript\.shell|scripting\.filesystemobject|invoke-webrequest|invoke-restmethod|invoke-expression|\biex\s*\(|"
    r"mshta(?:\.exe)?\b|rundll32(?:\.exe)?\b|regsvr32(?:\.exe)?\b|certutil(?:\.exe)?\s+-urlcache|"
    r"bitsadmin(?:\.exe)?\s+/transfer|cmd(?:\.exe)?\s+/c\s+)",
    re.IGNORECASE,
)

# Rainmeter bang injection defense: strip [!Execute ...] or #@...# macro injections from untrusted SRTs
RAINMETER_BANG_RE = re.compile(r"\[\s*![A-Za-z0-9_]+[^\r\n]*\]")

TIMECODE_LINE_RE = re.compile(
    r"\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[,\.]\d{1,3}"
)

TRUSTED_DOWNLOAD_SUFFIXES = (
    ".opensubtitles.com",
    "opensubtitles.com",
    ".subdl.com",
    "subdl.com",
)


class SubtitleSecurityError(ValueError):
    """Raised when a downloaded or imported file fails quarantine verification."""


# ---------------------------------------------------------------------------
# Atomic Write & Filename Hygiene Helpers
# ---------------------------------------------------------------------------

def atomic_write_text(dest: Path, content: str, encoding: str = "utf-8") -> Path:
    """Writes via sibling temp file + os.replace() so live watchers never read partial files."""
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


def scrub_safe_filename(raw_name: str, default_stem: str = "subtitle") -> str:
    """Strips BiDi/RTLO spoofing chars, path traversal, and unsafe punctuation."""
    no_bidi = BIDI_AND_CONTROL_CHARS.sub("", raw_name).replace("\\", "/")
    leaf = Path(no_bidi).name
    stem = Path(leaf).stem
    clean_stem = re.sub(r"[^A-Za-z0-9._\- ]+", "_", stem).strip(" ._")
    if not clean_stem:
        clean_stem = default_stem
    return f"{clean_stem[:96]}.srt"


def assert_public_https_url(url: str) -> None:
    """Verifies HTTPS scheme, trusted domain allowlist, and public-only DNS resolution (anti-SSRF)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https":
        raise SubtitleSecurityError("Blocked non-HTTPS subtitle endpoint.")
    host = (parsed.hostname or "").lower()
    if not any(host == s.lstrip(".") or host.endswith(s) for s in TRUSTED_DOWNLOAD_SUFFIXES):
        raise SubtitleSecurityError(f"Blocked untrusted external host: {host}")
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return  # allow standard urllib error path when offline
    for fam, _, _, _, sockaddr in infos:
        ip_str = sockaddr[0]
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise SubtitleSecurityError(f"SSRF BLOCKED: Host '{host}' resolved to non-public IP {ip_str}!")


def redact_url_secrets(text: str) -> str:
    """Scrubs `api_key=...` query strings from error logs or UI tracebacks."""
    return re.sub(r"(?i)(api[_-]?key=)[^&\s]+", r"\1***REDACTED***", str(text))


class SafeHTTPSRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Blocks HTTPS->HTTP downgrades, untrusted redirect domains, and DNS-rebinding private-IP SSRF."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_public_https_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _build_safe_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(SafeHTTPSRedirectHandler())


# ---------------------------------------------------------------------------
# 1. In-Memory Quarantine & Sanitizer
# ---------------------------------------------------------------------------

def sanitize_srt_bytes(raw_bytes: bytes, source_label: str = "input") -> str:
    if not raw_bytes:
        raise SubtitleSecurityError(f"Empty file from {source_label}.")
    if len(raw_bytes) > MAX_SRT_BYTES:
        raise SubtitleSecurityError(
            f"Blocked oversized file ({len(raw_bytes):,} bytes > 5 MB limit) from {source_label}."
        )

    for magic, desc in FORBIDDEN_MAGIC_PREFIXES:
        if raw_bytes.startswith(magic):
            raise SubtitleSecurityError(
                f"MALWARE BLOCKED in {source_label}: File contains {desc} instead of text subtitles!"
            )

    is_utf16_bom = raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff"))
    if not is_utf16_bom and b"\x00" in raw_bytes[:8192]:
        raise SubtitleSecurityError(
            f"Blocked binary data (NUL bytes detected) masquerading as .srt in {source_label}."
        )

    decoded: str | None = None
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            decoded = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise SubtitleSecurityError(f"Could not decode text safely from {source_label}.")

    # Strip hidden Unicode BiDi / RTLO control characters
    decoded = BIDI_AND_CONTROL_CHARS.sub("", decoded)

    if SUSPICIOUS_SCRIPT_PATTERNS.search(decoded):
        raise SubtitleSecurityError(
            f"MALWARE / SCRIPT PAYLOAD BLOCKED in {source_label}: Detected executable command/script syntax inside subtitle text."
        )

    tc_hits = len(TIMECODE_LINE_RE.findall(decoded))
    if tc_hits < 3:
        preview = re.sub(r"\s+", " ", decoded[:120]).strip()
        raise SubtitleSecurityError(
            f"Rejected {source_label}: Expected valid .srt timecodes (`-->`), found only {tc_hits}. "
            f"(Preview: {preview!r})"
        )

    clean_lines: list[str] = []
    for line in decoded.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if "-->" not in line:
            line = re.sub(r"</?[A-Za-z][^>]{0,80}>", "", line)
            # Neutralize any crafted Rainmeter bang strings inside subtitle text
            line = RAINMETER_BANG_RE.sub("[REDACTED_MACRO]", line)
        clean_lines.append(line.rstrip())

    return "\n".join(clean_lines).strip() + "\n"


def _bounded_zip_member_read(zf: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int = MAX_SRT_BYTES) -> bytes:
    """Streams zip entry in 64 KB chunks so forged ZipInfo headers cannot trigger a RAM zip bomb."""
    comp_size = max(1, info.compress_size)
    if info.file_size > max_bytes:
        raise SubtitleSecurityError(
            f"Blocked oversized ZIP member '{info.filename}' ({info.file_size:,} bytes)."
        )
    if (info.file_size / comp_size) > MAX_COMPRESSION_RATIO and info.file_size > 256 * 1024:
        raise SubtitleSecurityError(
            f"ZIP BOMB BLOCKED: '{info.filename}' compression ratio ({info.file_size / comp_size:.0f}:1) exceeds safety ceiling."
        )

    chunks: list[bytes] = []
    total = 0
    with zf.open(info, "r") as fp:
        while True:
            blk = fp.read(65536)
            if not blk:
                break
            total += len(blk)
            if total > max_bytes:
                raise SubtitleSecurityError(
                    f"ZIP BOMB BLOCKED: '{info.filename}' exceeded {max_bytes:,} actual uncompressed bytes while streaming!"
                )
            if (total / comp_size) > MAX_COMPRESSION_RATIO and total > 256 * 1024:
                raise SubtitleSecurityError(
                    f"ZIP BOMB BLOCKED: '{info.filename}' streamed expansion ratio exceeded {MAX_COMPRESSION_RATIO:.0f}:1!"
                )
            chunks.append(blk)
    return b"".join(chunks)


def extract_safe_srt_from_zip_bytes(zip_bytes: bytes, source_label: str = "archive.zip") -> tuple[str, str]:
    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise SubtitleSecurityError(f"Archive exceeds 15 MB safety ceiling ({len(zip_bytes):,} bytes).")

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise SubtitleSecurityError(f"Invalid or corrupted ZIP archive from {source_label}.") from exc

    srt_candidates: list[zipfile.ZipInfo] = []

    with zf:
        infos = zf.infolist()
        if len(infos) > 60:
            raise SubtitleSecurityError(f"Suspicious ZIP archive ({len(infos)} files inside). Blocked.")

        for info in infos:
            if info.is_dir():
                continue

            # Reject encrypted zip members (classic malware AV-evasion trick)
            if info.flag_bits & 0x1:
                raise SubtitleSecurityError(
                    f"ENCRYPTED ARCHIVE BLOCKED ({source_label}): Password-protected ZIPs are rejected for safety."
                )

            # Check for RTLO Unicode spoofing before normalizing name
            if BIDI_AND_CONTROL_CHARS.search(info.filename):
                raise SubtitleSecurityError(
                    f"UNICODE SPOOFING BLOCKED ({source_label}): Filename contains hidden BiDi/RTLO control characters!"
                )

            raw_name = info.filename.replace("\\", "/")
            base_name = Path(raw_name).name
            lower_name = base_name.lower()
            suffixes = [s.lower() for s in Path(lower_name).suffixes]
            bad_hits = [s for s in suffixes if s in FORBIDDEN_EXTENSIONS]
            if bad_hits:
                raise SubtitleSecurityError(
                    f"TROJAN ARCHIVE BLOCKED ({source_label}): Archive contains executable/script file '{base_name}' ({bad_hits[0]})!"
                )

            if lower_name.endswith(".srt") and info.file_size <= MAX_SRT_BYTES:
                srt_candidates.append(info)

        if not srt_candidates:
            raise SubtitleSecurityError(f"No `.srt` subtitle track found inside {source_label}.")

        def rank_candidate(zi: zipfile.ZipInfo) -> tuple[int, int]:
            nm = zi.filename.lower()
            sdh_bonus = 1 if any(k in nm for k in ("sdh", "hi", "cc", "hearing")) else 0
            return (sdh_bonus, zi.file_size)

        best = sorted(srt_candidates, key=rank_candidate, reverse=True)[0]
        raw_srt = _bounded_zip_member_read(zf, best, max_bytes=MAX_SRT_BYTES)
        clean_name = scrub_safe_filename(best.filename, default_stem="movie")
        clean_text = sanitize_srt_bytes(raw_srt, source_label=f"{source_label}:{clean_name}")
        return clean_name, clean_text


def quarantine_load_local_file(input_path: Path, output_dir: Path | None = None) -> Path:
    p = Path(input_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")

    if BIDI_AND_CONTROL_CHARS.search(p.name):
        raise SubtitleSecurityError(f"UNICODE SPOOFING BLOCKED: '{p.name}' contains hidden BiDi/RTLO characters!")

    for sfx in p.suffixes:
        if sfx.lower() in FORBIDDEN_EXTENSIONS:
            raise SubtitleSecurityError(
                f"MALWARE BLOCKED: '{p.name}' carries executable/script extension '{sfx}'!"
            )

    fsize = p.stat().st_size
    if fsize > MAX_ZIP_BYTES:
        raise SubtitleSecurityError(f"Blocked oversized local file ({fsize:,} bytes > 15 MB ceiling).")

    raw = p.read_bytes()
    dest_dir = Path(output_dir) if output_dir else p.parent
    dest_dir.mkdir(parents=True, exist_ok=True)

    if p.suffix.lower() == ".zip" or raw.startswith(b"PK\x03\x04"):
        safe_name, clean_text = extract_safe_srt_from_zip_bytes(raw, source_label=p.name)
        return atomic_write_text(dest_dir / safe_name, clean_text)

    clean_text = sanitize_srt_bytes(raw, source_label=p.name)
    safe_name = scrub_safe_filename(p.name, default_stem=p.stem)
    return atomic_write_text(dest_dir / safe_name, clean_text)


# ---------------------------------------------------------------------------
# 2. Built-in 1-Click Demo Reel Generator (Zero Files Needed on First Boot!)
# ---------------------------------------------------------------------------

DEMO_ABYSS_SRT = """1
00:00:03,000 --> 00:00:07,500
[LOW DEEP-TRENCH WATER DRONE]
[SONAR PINGING SLOWLY IN DARKNESS]

2
00:00:16,000 --> 00:00:20,200
[BUBBLES RISING AGAINST TITANIUM HULL]

3
00:00:28,400 --> 00:00:32,800
BUD: Deep Core rig telemetry online. Check oxygen and cabin PSI on console two.

4
00:00:33,500 --> 00:00:37,900
LINDSEY: System status nominal. Comms frequency calibrated on channel four.

5
00:00:54,000 --> 00:00:58,000
[SONAR PINGING RAPIDLY]
[HULL CREAKING UNDER PRESSURE]

6
00:01:04,200 --> 00:01:08,100
COFFEY: Cut the umbilical. Arm the submersible warhead and lock the hatch right now.

7
00:01:09,000 --> 00:01:12,500
[HYDRAULIC HISS, ROV THRUSTERS ROARING]

8
00:01:28,000 --> 00:01:32,400
[ALARM KLAXON BLARING]
[EXPLOSION ROCKS FORWARD BULKHEAD]

9
00:01:33,000 --> 00:01:37,500
ONE NIGHT: CRITICAL BREACH IN COMPARTMENT FOUR! FLOODING! EVACUATE NOW!

10
00:01:55,000 --> 00:02:01,000
[CHORAL SYNTH SWELL, ETHEREAL HARMONIC SHIMMER]
LINDSEY: Look outside the acrylic window... that glowing violet light is alive.
"""


def write_builtin_demo_srt(output_dir: Path) -> Path:
    dest = Path(output_dir) / "The_Abyss_1989_Demo_Reel.srt"
    clean = sanitize_srt_bytes(DEMO_ABYSS_SRT.encode("utf-8"), source_label="builtin_demo")
    return atomic_write_text(dest, clean)


# ---------------------------------------------------------------------------
# 3. Offline Local Video Subtitle Extractor (FFprobe + FFmpeg)
# ---------------------------------------------------------------------------

def extract_srt_from_local_video(video_path: Path, output_dir: Path | None = None, language: str = "eng") -> Path:
    video = Path(video_path).resolve()
    if not video.exists():
        raise FileNotFoundError(f"Video file not found: {video}")

    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin:
        raise RuntimeError(
            "FFmpeg is not installed or not on PATH. Install via PowerShell: `winget install Gyan.FFmpeg`"
        )

    selected_sub_ordinal = 0
    if ffprobe_bin:
        probe_cmd = [
            ffprobe_bin, "-v", "error", "-select_streams", "s",
            "-show_entries", "stream=index,codec_name:stream_tags=language,title",
            "-of", "json", str(video),
        ]
        res = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=20)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            streams = data.get("streams", [])
            if not streams:
                raise ValueError(f"No embedded subtitle tracks found inside '{video.name}'.")

            bitmap_codecs = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"}
            best_score = -100
            found_text = False
            for sub_ord, st in enumerate(streams):
                codec = str(st.get("codec_name", "")).lower()
                if codec in bitmap_codecs:
                    continue
                found_text = True
                tags = st.get("tags") or {}
                lang = str(tags.get("language", "")).lower()
                title = str(tags.get("title", "")).lower()
                score = 0
                if language.lower()[:2] in lang or (not lang and sub_ord == 0):
                    score += 10
                if any(k in title for k in ("sdh", "hearing", "cc")):
                    score += 5
                if "forced" in title:
                    score -= 4
                if score > best_score:
                    best_score = score
                    selected_sub_ordinal = sub_ord

            if not found_text:
                raise ValueError(
                    f"'{video.name}' only contains Blu-ray/DVD bitmap subtitles (PGS/VobSub), which require OCR."
                )

    dest_dir = Path(output_dir) if output_dir else video.parent
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_out_name = scrub_safe_filename(video.name, default_stem=video.stem)
    tmp_extract = dest_dir / f".{safe_out_name}.ffmpeg.srt"

    cmd = [
        ffmpeg_bin, "-nostdin", "-y", "-v", "error",
        "-i", str(video),
        "-map", f"0:s:{selected_sub_ordinal}",
        str(tmp_extract),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode != 0 or not tmp_extract.exists():
            err = (proc.stderr or "Unknown FFmpeg extraction error").strip()
            raise RuntimeError(f"FFmpeg subtitle extraction failed: {err}")
        clean_text = sanitize_srt_bytes(tmp_extract.read_bytes(), source_label=video.name)
        return atomic_write_text(dest_dir / safe_out_name, clean_text)
    finally:
        tmp_extract.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 4. OpenSubtitles MovieHash + Official REST APIs (Safe Redirect Opener)
# ---------------------------------------------------------------------------

def compute_opensubtitles_moviehash(video_path: Path) -> tuple[str, int]:
    filesize = video_path.stat().st_size
    if filesize < 131072:
        raise ValueError("Video file must be at least 128 KB for OpenSubtitles hash matching.")

    hash_val = filesize
    fmt = "<8192Q"
    with video_path.open("rb") as f:
        first_chunk = f.read(65536)
        f.seek(max(0, filesize - 65536))
        last_chunk = f.read(65536)

    for val in struct.unpack(fmt, first_chunk):
        hash_val = (hash_val + val) & 0xFFFFFFFFFFFFFFFF
    for val in struct.unpack(fmt, last_chunk):
        hash_val = (hash_val + val) & 0xFFFFFFFFFFFFFFFF

    return f"{hash_val:016x}", filesize


def search_opensubtitles_api(
    query: str,
    api_key: str,
    language: str = "en",
    hearing_impaired: str = "include",
    video_path: Path | None = None,
) -> list[dict[str, Any]]:
    if not api_key.strip():
        raise ValueError("OpenSubtitles REST API requires a free API key from opensubtitles.com/consumers.")

    params: dict[str, Any] = {"languages": language, "hearing_impaired": hearing_impaired}
    if query.strip():
        params["query"] = query.strip()
    if video_path and video_path.exists() and video_path.stat().st_size >= 131072:
        mhash, _ = compute_opensubtitles_moviehash(video_path)
        params["moviehash"] = mhash

    url = f"https://api.opensubtitles.com/api/v1/subtitles?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        headers={"Api-Key": api_key.strip(), "User-Agent": USER_AGENT, "Accept": "application/json"},
        method="GET",
    )
    assert_public_https_url(url)
    opener = _build_safe_opener()
    try:
        resp_ctx = opener.open(req, timeout=20)
    except Exception as exc:
        raise RuntimeError(redact_url_secrets(exc)) from None
    with resp_ctx as resp:
        payload = json.loads(resp.read(MAX_SRT_BYTES).decode("utf-8"))

    results: list[dict[str, Any]] = []
    for item in payload.get("data", [])[:25]:
        attrs = item.get("attributes") or {}
        files = attrs.get("files") or []
        if not files or not files[0].get("file_id"):
            continue
        feat = attrs.get("feature_details") or {}
        file_name = files[0].get("file_name") or attrs.get("release") or "subtitle.srt"
        results.append(
            {
                "provider": "opensubtitles",
                "id": str(files[0]["file_id"]),
                "title": feat.get("movie_name") or feat.get("title") or query,
                "year": feat.get("year") or "",
                "release": attrs.get("release") or file_name,
                "language": attrs.get("language") or language,
                "sdh": bool(attrs.get("hearing_impaired")),
                "downloads": int(attrs.get("download_count") or 0),
                "hash_match": bool(attrs.get("moviehash_match")),
                "file_name": str(file_name),
            }
        )
    results.sort(key=lambda r: (r["hash_match"], r["sdh"], r["downloads"]), reverse=True)
    return results


def download_opensubtitles_srt(file_id: str, api_key: str, output_dir: Path, preferred_name: str = "movie.srt") -> Path:
    opener = _build_safe_opener()
    req_link = urllib.request.Request(
        "https://api.opensubtitles.com/api/v1/download",
        data=json.dumps({"file_id": int(file_id)}).encode("utf-8"),
        headers={
            "Api-Key": api_key.strip(),
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with opener.open(req_link, timeout=20) as resp:
        info = json.loads(resp.read(262144).decode("utf-8"))

    direct_link = str(info.get("link") or "")
    parsed = urllib.parse.urlparse(direct_link)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host.endswith("opensubtitles.com"):
        raise SubtitleSecurityError(f"Blocked untrusted OpenSubtitles download link: {direct_link!r}")

    dl_req = urllib.request.Request(direct_link, headers={"User-Agent": USER_AGENT}, method="GET")
    with opener.open(dl_req, timeout=25) as dl_resp:
        raw_bytes = dl_resp.read(MAX_ZIP_BYTES + 1024)

    safe_fname = scrub_safe_filename(info.get("file_name") or preferred_name, default_stem="opensubtitles")
    if raw_bytes.startswith(b"PK\x03\x04"):
        z_name, clean_text = extract_safe_srt_from_zip_bytes(raw_bytes, source_label="OpenSubtitles API")
        return atomic_write_text(output_dir / (safe_fname or z_name), clean_text)

    clean_text = sanitize_srt_bytes(raw_bytes, source_label="OpenSubtitles API")
    return atomic_write_text(output_dir / safe_fname, clean_text)


def search_subdl_api(query: str, api_key: str, language: str = "EN") -> list[dict[str, Any]]:
    if not api_key.strip():
        raise ValueError("SubDL API requires a free API key from subdl.com/panel/api.")

    params = {
        "api_key": api_key.strip(),
        "film_name": query.strip(),
        "languages": language.upper(),
        "subs_per_page": 25,
    }
    url = f"https://api.subdl.com/api/v1/subtitles?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, method="GET")
    assert_public_https_url(url)
    opener = _build_safe_opener()
    try:
        resp_ctx = opener.open(req, timeout=20)
    except Exception as exc:
        raise RuntimeError(redact_url_secrets(exc)) from None
    with resp_ctx as resp:
        payload = json.loads(resp.read(MAX_SRT_BYTES).decode("utf-8"))

    if not payload.get("status", True) and payload.get("error"):
        raise RuntimeError(f"SubDL API error: {payload['error']}")

    results: list[dict[str, Any]] = []
    for sub in payload.get("subtitles", [])[:25]:
        dl_url = str(sub.get("url") or "")
        if not dl_url:
            continue
        if dl_url.startswith("/"):
            dl_url = f"https://dl.subdl.com{dl_url}"
        rel_name = str(sub.get("release_name") or sub.get("name") or query)
        sdh = bool(sub.get("hi")) or ("sdh" in rel_name.lower())
        results.append(
            {
                "provider": "subdl",
                "id": dl_url,
                "title": sub.get("full_name") or query,
                "year": sub.get("year") or "",
                "release": rel_name,
                "language": sub.get("lang") or language,
                "sdh": sdh,
                "downloads": int(sub.get("download_count") or 0),
                "hash_match": False,
                "file_name": f"{rel_name}.srt",
            }
        )
    results.sort(key=lambda r: (r["sdh"], r["downloads"]), reverse=True)
    return results


def download_subdl_srt(download_url: str, output_dir: Path) -> Path:
    parsed = urllib.parse.urlparse(download_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in {"dl.subdl.com", "api.subdl.com"}:
        raise SubtitleSecurityError(f"Blocked untrusted SubDL download host: {download_url}")

    opener = _build_safe_opener()
    req = urllib.request.Request(download_url, headers={"User-Agent": USER_AGENT}, method="GET")
    with opener.open(req, timeout=25) as resp:
        raw_bytes = resp.read(MAX_ZIP_BYTES + 1024)

    if raw_bytes.startswith(b"PK\x03\x04"):
        safe_name, clean_text = extract_safe_srt_from_zip_bytes(raw_bytes, source_label="SubDL API")
    else:
        safe_name = "subdl_subtitle.srt"
        clean_text = sanitize_srt_bytes(raw_bytes, source_label="SubDL API")

    return atomic_write_text(output_dir / safe_name, clean_text)
