# -*- coding: utf-8 -*-
'''Aether Cinema Studio v1.5.0 - Zero-pip Real-Time Audio Reactivity Fallback.

Uses native Windows WinMM (winmm.dll waveInOpen 16kHz 16-bit PCM) or POSIX pipe
fallback with ZERO pip dependencies to drive subtle 14-48% dark-room luminance
and bass-transient accents during unsubtitled playback or quiet dialogue gaps.
'''
from __future__ import annotations

import ctypes
from ctypes import wintypes
import math
import struct
import subprocess
import sys
import threading
import time
from typing import Callable


def compute_pcm16_envelope(pcm_bytes: bytes, prev_low: float = 0.0) -> dict:
    '''Pure-stdlib time-domain RMS + single-pole low-pass bass transient analyzer.'''
    if not pcm_bytes or len(pcm_bytes) < 4:
        return {"rms": 0.0, "peak": 0.0, "bass": 0.0, "bri_pct": 16, "transient": False, "low_state": prev_low}
    n = len(pcm_bytes) // 2
    samples = struct.unpack(f"<{n}h", pcm_bytes[: n * 2])
    acc_sq = 0.0
    acc_low_sq = 0.0
    peak = 0
    low = float(prev_low)
    alpha = 0.085  # ~220 Hz low-pass cutoff at 16 kHz sample rate
    for s in samples:
        ab = abs(s)
        if ab > peak:
            peak = ab
        norm = s / 32768.0
        acc_sq += norm * norm
        low += alpha * (norm - low)
        acc_low_sq += low * low
    rms = math.sqrt(acc_sq / n)
    bass_rms = math.sqrt(acc_low_sq / n)
    peak_norm = peak / 32768.0
    # Perceptual dB curve mapped strictly inside 14%..48% Mini-LED/OLED chiaroscuro envelope
    db = 20.0 * math.log10(max(1e-4, rms))
    norm_lvl = max(0.0, min(1.0, (db + 48.0) / 38.0))
    bri = int(round(14 + norm_lvl * 34))
    bri = max(14, min(48, bri))
    transient = (bass_rms > 0.16 and peak_norm > 0.48) or peak_norm > 0.72
    return {
        "rms": round(rms, 4),
        "peak": round(peak_norm, 4),
        "bass": round(bass_rms, 4),
        "bri_pct": bri,
        "transient": transient,
        "low_state": low,
    }


class AudioReactiveMonitor:
    '''Background 12Hz audio peak monitor (Win32 winmm.dll / Linux parec / macOS fallback).'''

    def __init__(self, on_envelope: Callable[[dict], None] | None = None):
        self._cb = on_envelope
        self._running = False
        self._thread: threading.Thread | None = None
        self.backend_name = "standby"
        self.last_envelope = {"rms": 0.0, "peak": 0.0, "bass": 0.0, "bri_pct": 16, "transient": False}

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> bool:
        if self._running:
            return True
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="AetherAudioFallback", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.6)
        self._thread = None

    def _emit(self, env: dict) -> None:
        self.last_envelope = env
        if self._cb is not None:
            try:
                self._cb(env)
            except Exception:
                pass

    def _loop(self) -> None:
        if sys.platform == "win32" and hasattr(ctypes, "WinDLL"):
            if self._run_winmm_loop():
                return
        if sys.platform.startswith("linux"):
            if self._run_linux_parec_loop():
                return
        # Graceful synthetic breathing fallback if no recording endpoint is attached
        self.backend_name = "harmonic- breath-fallback"
        t0 = time.monotonic()
        while self._running:
            phase = 0.5 + 0.5 * math.sin((time.monotonic() - t0) * 1.15)
            bri = int(round(16 + phase * 12))
            self._emit({"rms": round(phase * 0.12, 3), "peak": round(phase * 0.25, 3), "bass": round(phase * 0.1, 3), "bri_pct": bri, "transient": False})
            time.sleep(0.09)

    def _run_winmm_loop(self) -> bool:
        try:
            winmm = ctypes.WinDLL("winmm.dll")

            class WAVEFORMATEX(ctypes.Structure):
                _fields_ = [
                    ("wFormatTag", wintypes.WORD),
                    ("nChannels", wintypes.WORD),
                    ("nSamplesPerSec", wintypes.DWORD),
                    ("nAvgBytesPerSec", wintypes.DWORD),
                    ("nBlockAlign", wintypes.WORD),
                    ("wBitsPerSample", wintypes.WORD),
                    ("cbSize", wintypes.WORD),
                ]

            class WAVEHDR(ctypes.Structure):
                _fields_ = [
                    ("lpData", ctypes.c_char_p),
                    ("dwBufferLength", wintypes.DWORD),
                    ("dwBytesRecorded", wintypes.DWORD),
                    ("dwUser", ctypes.c_size_t),
                    ("dwFlags", wintypes.DWORD),
                    ("dwLoops", wintypes.DWORD),
                    ("lpNext", ctypes.c_void_p),
                    ("reserved", ctypes.c_size_t),
                ]

            winmm.waveInOpen.argtypes = [
                ctypes.POINTER(ctypes.c_void_p), wintypes.UINT, ctypes.POINTER(WAVEFORMATEX),
                ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD,
            ]
            winmm.waveInOpen.restype = wintypes.UINT
            winmm.waveInPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
            winmm.waveInAddBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
            winmm.waveInUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
            winmm.waveInStart.argtypes = [ctypes.c_void_p]
            winmm.waveInReset.argtypes = [ctypes.c_void_p]
            winmm.waveInClose.argtypes = [ctypes.c_void_p]

            wfx = WAVEFORMATEX(1, 1, 16000, 32000, 2, 16, 0)  # WAVE_FORMAT_PCM, 16kHz, 16-bit mono
            hwave = ctypes.c_void_p(0)
            # WAVE_MAPPER = 0xFFFFFFFF
            if winmm.waveInOpen(ctypes.byref(hwave), 0xFFFFFFFF, ctypes.byref(wfx), 0, 0, 0) != 0:
                return False

            self.backend_name = "win32-winmm-pcm16"
            buf_bytes = 2048  # 1024 samples = 64ms (~15.6 Hz native blocks, coalesced cleanly)
            raw_bufs = [ctypes.create_string_buffer(buf_bytes) for _ in range(2)]
            hdrs = []
            for rb in raw_bufs:
                hdr = WAVEHDR()
                hdr.lpData = ctypes.cast(rb, ctypes.c_char_p)
                hdr.dwBufferLength = buf_bytes
                winmm.waveInPrepareHeader(hwave, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
                winmm.waveInAddBuffer(hwave, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
                hdrs.append(hdr)

            winmm.waveInStart(hwave)
            low_state = 0.0
            last_emit = 0.0
            try:
                while self._running:
                    got_frame = False
                    for idx, hdr in enumerate(hdrs):
                        if hdr.dwFlags & 0x00000001:  # WHDR_DONE
                            got_frame = True
                            rec_len = int(hdr.dwBytesRecorded)
                            if rec_len >= 4:
                                pcm = raw_bufs[idx].raw[:rec_len]
                                env = compute_pcm16_envelope(pcm, low_state)
                                low_state = env.pop("low_state", 0.0)
                                now = time.monotonic()
                                if (now - last_emit) >= 0.085:
                                    last_emit = now
                                    self._emit(env)
                            hdr.dwBytesRecorded = 0
                            hdr.dwFlags &= ~0x00000001
                            winmm.waveInAddBuffer(hwave, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
                    if not got_frame:
                        time.sleep(0.018)
            finally:
                winmm.waveInReset(hwave)
                for hdr in hdrs:
                    winmm.waveInUnprepareHeader(hwave, ctypes.byref(hdr), ctypes.sizeof(WAVEHDR))
                winmm.waveInClose(hwave)
            return True
        except Exception:
            return False

    def _run_linux_parec_loop(self) -> bool:
        exe = shutil.which("parec") if "shutil" in globals() else None
        if not exe:
            for cand in ("/usr/bin/parec", "/bin/parec"):
                if Path(cand).exists():
                    exe = cand
                    break
        if not exe:
            return False
        try:
            proc = subprocess.Popen(
                [exe, "--format=s16le", "--rate=16000", "--channels=1", "--latency-msec=85"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            self.backend_name = "linux-pulseaudio-pcm16"
            low_state = 0.0
            try:
                while self._running and proc.stdout is not None:
                    pcm = proc.stdout.read(2720)
                    if not pcm:
                        break
                    env = compute_pcm16_envelope(pcm, low_state)
                    low_state = env.pop("low_state", 0.0)
                    self._emit(env)
            finally:
                proc.terminate()
            return True
        except Exception:
            return False
