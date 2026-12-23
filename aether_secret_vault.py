#!/usr/bin/env python3
r"""
aether_secret_vault.py (v1.4 — Public-Release Security & Secret-Leak Shield)
Zero-Dependency Credential Vault, Path Anonymizer, & Shift-Left Git Pre-Commit Guard.

Three structural defenses against accidental credential or PII leaks on public GitHub:
  1. Out-of-Repo Windows DPAPI Vault (`%LOCALAPPDATA%\AetherCinemaStudio\vault.dpapi.json`):
     - Stores user API keys OUTSIDE the Git working tree so `git add .` can never stage them.
     - Encrypts every secret via Win32 `CryptProtectData` (`crypt32.dll` via stdlib `ctypes`
       with proper `LocalFree` cleanup), binding ciphertext to the current Windows user login.
  2. Export Path & PII Anonymizer (`anonymize_path_str`):
     - Scrubs `C:\Users\<real_username>\...` and `/home/<user>/...` out of compiled
       `<movie>_cues.json` manifests so sharing cue packs on Reddit never leaks host usernames.
  3. Shift-Left Git Pre-Commit & CI Scanner (`python aether_secret_vault.py --scan` / `--install-hook`):
     - Blocks `git commit` locally before a secret, personal Windows path, or `.local.json`
       file can ever enter Git history.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import POINTER, Structure, byref, c_char, c_int, c_ulong, c_void_p, c_wchar_p
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

CRYPTPROTECT_UI_FORBIDDEN = 0x1
DPAPI_ENTROPY = b"AetherCinemaStudio::PublicReleaseVault::v1.4"
INLINE_ALLOW_MARKER = "aether-scan:ignore"


# ---------------------------------------------------------------------------
# 1. Out-of-Repo Vault Location & Atomic File Helper
# ---------------------------------------------------------------------------

def get_user_vault_dir() -> Path:
    """
    Returns an OS-level per-user config directory OUTSIDE any Git repository
    (`%LOCALAPPDATA%\\AetherCinemaStudio` on Windows, `~/.config/aether-cinema` on POSIX).
    """
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        vdir = Path(base) / "AetherCinemaStudio"
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        vdir = Path(base) / "aether-cinema"
    vdir.mkdir(parents=True, exist_ok=True)
    return vdir


def get_vault_file_path() -> Path:
    return get_user_vault_dir() / "vault.dpapi.json"


def _atomic_write(dest: Path, text: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        if sys.platform != "win32":
            os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fp:
            fp.write(text)
        os.replace(tmp_path, dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return dest


# ---------------------------------------------------------------------------
# 2. Native Win32 DPAPI Encryption via ctypes (`crypt32.dll` + `LocalFree`)
# ---------------------------------------------------------------------------

class _DATA_BLOB(Structure):
    _fields_ = [
        ("cbData", c_ulong),
        ("pbData", POINTER(c_char)),
    ]


def _make_blob(raw: bytes) -> tuple[_DATA_BLOB, Any]:
    buf = ctypes.create_string_buffer(raw, len(raw))
    blob = _DATA_BLOB(len(raw), ctypes.cast(buf, POINTER(c_char)))
    return blob, buf  # keep `buf` alive while Win32 call executes


def dpapi_encrypt_secret(plaintext: str) -> str:
    """
    Encrypts `plaintext` with Windows DPAPI (`CryptProtectData`) bound to the logged-in user.
    On non-Windows test environments (e.g. Linux CI), tags as `plain64:` with 0600 file perms.
    """
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    if sys.platform != "win32":
        return "plain64:" + base64.b64encode(raw).decode("ascii")

    crypt32 = ctypes.WinDLL("crypt32.dll", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)

    protect = crypt32.CryptProtectData
    protect.argtypes = [
        POINTER(_DATA_BLOB), c_wchar_p, POINTER(_DATA_BLOB),
        c_void_p, c_void_p, c_ulong, POINTER(_DATA_BLOB),
    ]
    protect.restype = c_int

    local_free = kernel32.LocalFree
    local_free.argtypes = [c_void_p]
    local_free.restype = c_void_p

    in_blob, _in_buf = _make_blob(raw)
    ent_blob, _ent_buf = _make_blob(DPAPI_ENTROPY)
    out_blob = _DATA_BLOB()

    ok = protect(
        byref(in_blob),
        "AetherCinemaStudio_API_Vault",
        byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(f"Windows DPAPI CryptProtectData failed (WinError {err}).")

    try:
        cipher_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return "dpapi:" + base64.b64encode(cipher_bytes).decode("ascii")
    finally:
        if out_blob.pbData:
            local_free(ctypes.cast(out_blob.pbData, c_void_p))


def dpapi_decrypt_secret(token: str) -> str:
    if not token:
        return ""
    if token.startswith("plain64:"):
        return base64.b64decode(token[len("plain64:"):].encode("ascii")).decode("utf-8")
    if not token.startswith("dpapi:"):
        # Legacy plaintext migration support
        return token

    if sys.platform != "win32":
        return ""

    cipher_bytes = base64.b64decode(token[len("dpapi:"):].encode("ascii"))
    crypt32 = ctypes.WinDLL("crypt32.dll", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)

    unprotect = crypt32.CryptUnprotectData
    unprotect.argtypes = [
        POINTER(_DATA_BLOB), POINTER(c_wchar_p), POINTER(_DATA_BLOB),
        c_void_p, c_void_p, c_ulong, POINTER(_DATA_BLOB),
    ]
    unprotect.restype = c_int

    local_free = kernel32.LocalFree
    local_free.argtypes = [c_void_p]
    local_free.restype = c_void_p

    in_blob, _in_buf = _make_blob(cipher_bytes)
    ent_blob, _ent_buf = _make_blob(DPAPI_ENTROPY)
    out_blob = _DATA_BLOB()
    descr = c_wchar_p()

    ok = unprotect(
        byref(in_blob),
        byref(descr),
        byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        byref(out_blob),
    )
    if not ok:
        return ""

    try:
        plain_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return plain_bytes.decode("utf-8")
    finally:
        if descr:
            local_free(ctypes.cast(descr, c_void_p))
        if out_blob.pbData:
            local_free(ctypes.cast(out_blob.pbData, c_void_p))


def save_vault_credentials(
    opensubtitles_key: str = "",
    subdl_key: str = "",
    lifx_target_ip: str = "255.255.255.255",
    bridge_auth_token: str = "",
    lighting_fleet: list[dict[str, Any]] | None = None,
    legacy_repo_dir: Path | None = None,
) -> Path:
    """Encrypts API keys, smart-bridge tokens, & LAN strip fleet IPs outside the Git repo."""
    vault_path = get_vault_file_path()
    existing: dict[str, Any] = {}
    if vault_path.exists():
        try:
            existing = json.loads(vault_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    if lighting_fleet is None:
        lighting_fleet = existing.get("lighting_fleet")
    if not bridge_auth_token and existing.get("bridge_auth_token"):
        enc_bridge = str(existing["bridge_auth_token"])
    else:
        enc_bridge = dpapi_encrypt_secret(bridge_auth_token.strip())

    doc = {
        "schema": "aether.dpapi.vault.v1.4",
        "opensubtitles_api_key": dpapi_encrypt_secret(opensubtitles_key.strip()),
        "subdl_api_key": dpapi_encrypt_secret(subdl_key.strip()),
        "bridge_auth_token": enc_bridge,
        "lifx_target_ip": (lifx_target_ip.strip() or "255.255.255.255"),
        "lighting_fleet": lighting_fleet if isinstance(lighting_fleet, list) else [],
    }
    _atomic_write(vault_path, json.dumps(doc, indent=2))

    # Auto-shred legacy plaintext keyfile inside repo directory if one existed from v1.1/v1.2
    if legacy_repo_dir is not None:
        legacy_file = Path(legacy_repo_dir) / "aether_api_keys.local.json"
        if legacy_file.exists():
            try:
                _atomic_write(legacy_file, "{}\n")
                legacy_file.unlink(missing_ok=True)
            except OSError:
                pass
    return vault_path


def load_vault_credentials(legacy_repo_dir: Path | None = None) -> dict[str, str]:
    """
    Loads credentials with precedence: Environment Variables -> Out-of-Repo DPAPI Vault
    -> One-time auto-migration from legacy `aether_api_keys.local.json` (which is then deleted).
    """
    creds: dict[str, Any] = {
        "opensubtitles_api_key": os.environ.get("OPENSUBTITLES_API_KEY", "").strip(),
        "subdl_api_key": os.environ.get("SUBDL_API_KEY", "").strip(),
        "bridge_auth_token": os.environ.get("AETHER_BRIDGE_TOKEN", "").strip(),
        "lifx_target_ip": os.environ.get("AETHER_LIFX_IP", "255.255.255.255").strip(),
        "lighting_fleet": [],
    }

    vault_path = get_vault_file_path()
    if vault_path.exists():
        try:
            doc = json.loads(vault_path.read_text(encoding="utf-8"))
            if not creds["opensubtitles_api_key"] and doc.get("opensubtitles_api_key"):
                creds["opensubtitles_api_key"] = dpapi_decrypt_secret(str(doc["opensubtitles_api_key"]))
            if not creds["subdl_api_key"] and doc.get("subdl_api_key"):
                creds["subdl_api_key"] = dpapi_decrypt_secret(str(doc["subdl_api_key"]))
            if not creds["bridge_auth_token"] and doc.get("bridge_auth_token"):
                creds["bridge_auth_token"] = dpapi_decrypt_secret(str(doc["bridge_auth_token"]))
            if doc.get("lifx_target_ip"):
                creds["lifx_target_ip"] = str(doc["lifx_target_ip"]).strip()
            if isinstance(doc.get("lighting_fleet"), list):
                creds["lighting_fleet"] = doc["lighting_fleet"]
        except Exception:
            pass

    # Seamless one-time migration if user had a v1.1/v1.2 local keyfile
    if legacy_repo_dir is not None:
        legacy_file = Path(legacy_repo_dir) / "aether_api_keys.local.json"
        if legacy_file.exists():
            try:
                old = json.loads(legacy_file.read_text(encoding="utf-8"))
                migrated = False
                for k in ("opensubtitles_api_key", "subdl_api_key"):
                    if old.get(k) and not creds[k]:
                        creds[k] = str(old[k]).strip()
                        migrated = True
                if old.get("lifx_target_ip"):
                    creds["lifx_target_ip"] = str(old["lifx_target_ip"]).strip()
                if migrated or old:
                    save_vault_credentials(
                        creds["opensubtitles_api_key"],
                        creds["subdl_api_key"],
                        creds["lifx_target_ip"],
                        legacy_repo_dir=legacy_repo_dir,
                    )
            except Exception:
                pass

    return creds


# ---------------------------------------------------------------------------
# 3. Path & Host PII Scrubber (Prevents Leaking Windows Usernames in JSON Exports)
# ---------------------------------------------------------------------------

_WIN_USER_PATH_RE = re.compile(r"(?i)[A-Z]:\\Users\\[^\\/\r\n\"]+")
_POSIX_USER_PATH_RE = re.compile(r"/(?:home|Users)/[^/\r\n\"]+")


def anonymize_path_str(raw_path: str | Path) -> str:
    """
    Replaces `C:\\Users\\<real_name>\\...` with `%USERPROFILE%\\...` and `/home/<user>/...`
    with `~/...` so exported `<movie>_cues.json` files are 100% safe to commit or share publicly.
    """
    s = str(raw_path)
    s = _WIN_USER_PATH_RE.sub(r"%USERPROFILE%", s)
    s = _POSIX_USER_PATH_RE.sub("~", s)
    return s


# ---------------------------------------------------------------------------
# 4. Shift-Left Secret & PII Leak Scanner + Git Pre-Commit Hook Installer
# ---------------------------------------------------------------------------

SECRET_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google / Gemini API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("OpenAI / Secret Key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_\-]{24,}\b")),
    ("Anthropic Claude Key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{24,}\b")),
    ("xAI Grok API Key", re.compile(r"\bxai-[A-Za-z0-9_\-]{24,}\b")),
    ("GitHub Personal Access Token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("AWS Access Key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Private Key PEM Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("Slack / Discord Webhook or Token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{20,}\b")),
    (
        "Hardcoded Credential Assignment",
        re.compile(
            r"""(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|auth[_-]?token|opensubtitles[_-]?api[_-]?key|subdl[_-]?api[_-]?key)\s*[:=]\s*['"]([A-Za-z0-9_\-\.]{16,})['"]"""
        ),
    ),
    (
        "Hardcoded Personal Windows Profile Path (PII Leak)",
        re.compile(r"""(?i)[A-Z]:\\+Users\\+(?!Public\b|<|Default\b|All Users\b|YOUR_USER\b)[A-Za-z0-9._\-]{2,}\\+"""),
    ),
)

FORBIDDEN_STAGED_FILENAMES = {
    "aether_api_keys.local.json",
    "vault.dpapi.json",
    ".env",
    ".env.local",
    "abyss_state.json",
    "aether_manifest.json",
    "active_srt.txt",
}

SAFE_PLACEHOLDER_VALUES = {
    "your_key", "your_api_key", "your_key_here", "replace_me", "example_key_123456",
    "0000000000000000", "ffffffffffffffff",
}


def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    length = len(s)
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _mask_secret(snippet: str) -> str:
    snippet = snippet.strip()
    if len(snippet) <= 8:
        return "***REDACTED***"
    return f"{snippet[:4]}…{snippet[-3:]} (len={len(snippet)})"


def scan_text_for_leaks(text: str, filename: str = "<buffer>") -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    base = Path(filename).name
    if base in FORBIDDEN_STAGED_FILENAMES:
        findings.append(
            {
                "file": filename,
                "line": 0,
                "rule": "Forbidden Local State / Secret File",
                "masked": base,
            }
        )

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        if INLINE_ALLOW_MARKER in raw_line:
            continue
        for rule_name, pattern in SECRET_RULES:
            for m in pattern.finditer(raw_line):
                val = m.group(1) if m.lastindex else m.group(0)
                if val.lower() in SAFE_PLACEHOLDER_VALUES:
                    continue
                if rule_name == "Hardcoded Credential Assignment" and _shannon_entropy(val) < 3.1:
                    continue
                findings.append(
                    {
                        "file": filename,
                        "line": line_no,
                        "rule": rule_name,
                        "masked": _mask_secret(val),
                    }
                )
    return findings


def scan_directory_or_staged(repo_dir: Path, staged_only: bool = False) -> list[dict[str, Any]]:
    repo = Path(repo_dir).resolve()
    findings: list[dict[str, Any]] = []

    if staged_only:
        res = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
            cwd=str(repo),
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"git diff --cached failed: {res.stderr.strip()}")
        rel_files = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        candidates = [repo / rf for rf in rel_files]
    else:
        skip_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules", "subtitles_clean", "cues"}
        candidates = []
        for root, dirs, files in os.walk(repo):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fn in files:
                candidates.append(Path(root) / fn)

    for fpath in candidates:
        rel_label = str(fpath.relative_to(repo)) if fpath.is_relative_to(repo) else str(fpath)
        if Path(rel_label).name in FORBIDDEN_STAGED_FILENAMES:
            findings.append(
                {
                    "file": rel_label,
                    "line": 0,
                    "rule": "Forbidden Runtime/Secret File Staged",
                    "masked": Path(rel_label).name,
                }
            )
            continue
        if not fpath.exists() or fpath.stat().st_size > 2 * 1024 * 1024:
            continue
        if fpath.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".zip", ".exe", ".dll", ".pyd"}:
            continue
        try:
            content = fpath.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        findings.extend(scan_text_for_leaks(content, filename=rel_label))

    return findings


PRE_COMMIT_HOOK_BODY = """#!/bin/sh
# Aether Cinema Studio — Shift-Left Secret & PII Pre-Commit Guard
python3 aether_secret_vault.py --scan-staged 2>/dev/null || python aether_secret_vault.py --scan-staged
status=$?
if [ $status -ne 0 ]; then
    echo ""
    echo "[AETHER GUARD] Commit BLOCKED to prevent leaking secrets or personal paths to GitHub."
    echo "               Remove the flagged secret/path (or add '# aether-scan:ignore' if a safe test fixture)."
    exit 1
fi
exit 0
"""


def install_git_pre_commit_hook(repo_dir: Path) -> Path:
    git_dir = Path(repo_dir).resolve() / ".git"
    if not git_dir.exists():
        raise FileNotFoundError(f"No .git directory found in {repo_dir}. Run `git init` first.")
    hook_path = git_dir / "hooks" / "pre-commit"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text(PRE_COMMIT_HOOK_BODY, encoding="utf-8", newline="\n")
    try:
        os.chmod(hook_path, 0o755)
    except OSError:
        pass
    return hook_path


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Aether Secret Vault & Public-Release Git Leak Scanner")
    ap.add_argument("--scan", action="store_true", help="Scan working tree for hardcoded secrets or personal Windows paths")
    ap.add_argument("--scan-staged", action="store_true", help="Scan git staged files (used by pre-commit hook)")
    ap.add_argument("--install-hook", action="store_true", help="Install automatic git pre-commit secret blocker")
    ap.add_argument("--repo", type=Path, default=Path.cwd(), help="Target repository root")
    args = ap.parse_args(argv)

    if args.install_hook:
        hp = install_git_pre_commit_hook(args.repo)
        print(f"[OK] Installed Aether Shift-Left Pre-Commit Secret Guard -> {hp}")
        return 0

    if args.scan or args.scan_staged:
        hits = scan_directory_or_staged(args.repo, staged_only=args.scan_staged)
        if not hits:
            mode = "staged commit" if args.scan_staged else "repository tree"
            print(f"[CLEAN] Zero secrets, API tokens, or personal user-profile paths detected in {mode}.")
            return 0
        print(f"[ALERT] Detected {len(hits)} potential secret / PII leak(s):", file=sys.stderr)
        for h in hits:
            print(f"  - {h['file']}:{h['line']}  [{h['rule']}]  ->  {h['masked']}", file=sys.stderr)
        return 1

    ap.print_help()
    return 0

# === BEGIN AETHER CROSS-PLATFORM VAULT FALLBACK v1.5.0 ===
import base64 as _xp_b64
import getpass as _xp_gp
import hashlib as _xp_hl
import hmac as _xp_hm
import json as _xp_js
import os as _xp_os
from pathlib import Path as _xp_Path
import platform as _xp_pf
import secrets as _xp_sec
import sys as _xp_sys


class PosixKeyringVault:
    '''Cross-platform stdlib encrypted secret vault for Linux / SteamOS / macOS
    when Win32 crypt32.dll DPAPI is unavailable. Enforces 0600 owner-only permissions
    with PBKDF2-HMAC-SHA256 (200,000 rounds) + authenticated HMAC-SHA256 integrity tag.
    '''

    def __init__(self, vault_path: str | _xp_Path | None = None):
        if vault_path:
            self.path = _xp_Path(vault_path)
        elif _xp_sys.platform == "darwin":
            self.path = _xp_Path.home() / "Library" / "Application Support" / "AetherCinemaStudio" / "vault.posix.json"
        else:
            xdg = _xp_os.environ.get("XDG_CONFIG_HOME") or str(_xp_Path.home() / ".config")
            self.path = _xp_Path(xdg) / "aether-cinema-studio" / "vault.posix.json"

    @staticmethod
    def _machine_secret() -> bytes:
        mid = ""
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                if _xp_Path(p).exists():
                    mid = _xp_Path(p).read_text(encoding="utf-8").strip()
                    break
            except Exception:
                pass
        seed = f"{_xp_gp.getuser()}@{_xp_pf.node()}::{mid}::AetherVault_v150"
        return seed.encode("utf-8")

    @staticmethod
    def _xor_stream(data: bytes, key: bytes, nonce: bytes) -> bytes:
        out = bytearray(len(data))
        blk_idx = 0
        pos = 0
        while pos < len(data):
            ks = _xp_hl.sha256(key + nonce + blk_idx.to_bytes(4, "little")).digest()
            chunk = min(32, len(data) - pos)
            for i in range(chunk):
                out[pos + i] = data[pos + i] ^ ks[i]
            pos += chunk
            blk_idx += 1
        return bytes(out)

    def encrypt_text(self, plaintext: str) -> str:
        raw = plaintext.encode("utf-8")
        salt = _xp_sec.token_bytes(16)
        nonce = _xp_sec.token_bytes(16)
        dk = _xp_hl.pbkdf2_hmac("sha256", self._machine_secret(), salt, 200_000, dklen=64)
        enc_key, mac_key = dk[:32], dk[32:]
        ct = self._xor_stream(raw, enc_key, nonce)
        tag = _xp_hm.new(mac_key, salt + nonce + ct, _xp_hl.sha256).digest()
        return _xp_b64.urlsafe_b64encode(salt + nonce + tag + ct).decode("ascii")

    def decrypt_text(self, token: str) -> str:
        blob = _xp_b64.urlsafe_b64decode(token.encode("ascii"))
        if len(blob) < 64:
            raise ValueError("Corrupt POSIX vault payload.")
        salt, nonce, tag, ct = blob[:16], blob[16:32], blob[32:64], blob[64:]
        dk = _xp_hl.pbkdf2_hmac("sha256", self._machine_secret(), salt, 200_000, dklen=64)
        enc_key, mac_key = dk[:32], dk[32:]
        exp_tag = _xp_hm.new(mac_key, salt + nonce + ct, _xp_hl.sha256).digest()
        if not _xp_hm.compare_digest(tag, exp_tag):
            raise ValueError("POSIX vault HMAC authentication failed.")
        return self._xor_stream(ct, enc_key, nonce).decode("utf-8")

    def save_secret(self, key: str, value: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        store = {}
        if self.path.exists():
            try:
                store = _xp_js.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                store = {}
        store[str(key)] = self.encrypt_text(str(value))
        self.path.write_text(_xp_js.dumps(store, indent=2), encoding="utf-8")
        try:
            _xp_os.chmod(self.path, 0o600)
        except Exception:
            pass

    def load_secret(self, key: str, default: str = "") -> str:
        if not self.path.exists():
            return default
        try:
            store = _xp_js.loads(self.path.read_text(encoding="utf-8"))
            enc = store.get(str(key))
            return self.decrypt_text(enc) if enc else default
        except Exception:
            return default
# === END AETHER CROSS-PLATFORM VAULT FALLBACK v1.5.0 ===


if __name__ == "__main__":
    raise SystemExit(main())
