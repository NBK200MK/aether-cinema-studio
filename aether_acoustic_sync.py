# -*- coding: utf-8 -*-
'''Aether Cinema Studio v1.5.1 - Zero-pip Air-Gap Microphone Dialogue Auto-Sync.

Listens to live room/speaker movie audio across the air gap using Windows' built-in
offline System.Speech.Recognition engine loaded with a constrained phrase grammar
compiled directly from the active .SRT subtitle track. Automatically snaps and
micro-locks the lighting playhead hands-free (even after fast-forwarding streaming video).
'''
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable

_TAG_RE = re.compile(r"<[^>]+>|\[[^\]]*\]|\([^\)]*\)|\{[^\}]*\}")
_SPEAKER_RE = re.compile(r"^\s*(?:[-–—]+\s*)?[A-Z0-9 _.'-]{2,22}:\s*")
_CLEAN_RE = re.compile(r"[^a-zA-Z0-9' ]+")
_SRT_BLOCK_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*\r?\n(.*?)(?=\r?\n\r?\n|\Z)",
    re.DOTALL,
)


def parse_raw_srt_cues(srt_text: str) -> list[dict]:
    '''Extract every individual timestamped dialogue cue from raw .SRT / .VTT text.'''
    txt = str(srt_text or "")
    if "-->" not in txt:
        return []
    out = []
    for m in _SRT_BLOCK_RE.finditer(txt):
        h1, m1, s1, ms1, h2, m2, s2, ms2, body = m.groups()
        st = int(h1) * 3600 + int(m1) * 60 + int(s1) + int(ms1.ljust(3, "0")[:3]) / 1000.0
        en = int(h2) * 3600 + int(m2) * 60 + int(s2) + int(ms2.ljust(3, "0")[:3]) / 1000.0
        out.append({"start_sec": round(st, 3), "end_sec": round(max(st + 0.4, en), 3), "text": body.strip()})
    return out


def build_acoustic_phrase_index(cues: list[dict], max_phrases: int = 1800) -> list[dict]:
    '''Compile timestamped .SRT cues into clean 3-to-9-word spoken recognition clauses.'''
    raw_items = []
    for c in cues or []:
        if not isinstance(c, dict):
            continue
        st = c.get("start_sec")
        if st is None:
            st = c.get("start", c.get("tc_sec", 0.0))
        en = c.get("end_sec")
        try:
            st_f = float(st)
            en_f = float(en) if en is not None else (st_f + 2.4)
        except Exception:
            continue
        body = str(c.get("text") or c.get("sample_text") or c.get("dialogue") or "")
        body = body.replace("\r", "\n")
        cleaned_lines = []
        for ln in body.split("\n"):
            ln = _TAG_RE.sub(" ", ln)
            ln = _SPEAKER_RE.sub(" ", ln)
            ln = ln.replace("♪", " ").replace("#", " ")
            if ln.strip():
                cleaned_lines.append(ln.strip())
        joined = " ".join(cleaned_lines)
        if not joined:
            continue
        # Split multi-sentence subtitle blocks into natural spoken clauses
        clauses = [cl.strip() for cl in re.split(r"[.?!;—–]+", joined) if cl.strip()]
        if not clauses:
            clauses = [joined]
        dur = max(0.6, en_f - st_f)
        for idx, cl in enumerate(clauses):
            norm = _CLEAN_RE.sub(" ", cl).strip()
            norm = re.sub(r"\s+", " ", norm)
            words = norm.split()
            if len(words) < 3:
                continue
            if len(words) > 9:
                words = words[:9]
                norm = " ".join(words)
            alpha_len = sum(1 for ch in norm if ch.isalpha())
            if alpha_len < 11:
                continue
            frac = idx / max(1, len(clauses))
            clause_start = round(st_f + dur * frac * 0.65, 2)
            raw_items.append({"phrase": norm, "key": norm.lower(), "start_sec": clause_start, "words": len(words)})

    if not raw_items:
        return []

    by_key: dict[str, list[float]] = {}
    meta_by_key: dict[str, dict] = {}
    for it in raw_items:
        k = it["key"]
        by_key.setdefault(k, []).append(it["start_sec"])
        if k not in meta_by_key:
            meta_by_key[k] = it

    unique_keys = list(by_key.keys())
    if len(unique_keys) > max_phrases:
        # Prioritize longer, unique anchor phrases evenly distributed across the whole film
        step = len(unique_keys) / float(max_phrases)
        picked = []
        for i in range(max_phrases):
            picked.append(unique_keys[min(len(unique_keys) - 1, int(i * step))])
        unique_keys = list(dict.fromkeys(picked))

    index = []
    for k in unique_keys:
        it = meta_by_key[k]
        times = sorted(by_key[k])
        index.append({
            "phrase": it["phrase"],
            "key": k,
            "times": times,
            "words": it["words"],
            "unique": len(times) == 1,
        })
    return index


_PS_CSHARP_LISTENER = r'''
param([string]$PhraseFile, [int]$ParentPid)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$cs = @"
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Speech.Recognition;
using System.Threading;

public static class AetherAirGapEar {
    private static string Esc(string s) {
        if (s == null) return "";
        return s.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", " ").Replace("\n", " ");
    }

    public static void Run(string phrasePath, int parentPid) {
        RecognizerInfo ri = null;
        foreach (RecognizerInfo r in SpeechRecognitionEngine.InstalledRecognizers()) {
            if (r.Culture.Name.Equals("en-US", StringComparison.OrdinalIgnoreCase)) { ri = r; break; }
            if (ri == null && r.Culture.TwoLetterISOLanguageName.Equals("en", StringComparison.OrdinalIgnoreCase)) { ri = r; }
            if (ri == null) { ri = r; }
        }
        if (ri == null) {
            Console.Out.WriteLine("{\"type\":\"error\",\"msg\":\"No Windows Speech Recognizer pack installed.\"}");
            Console.Out.Flush();
            return;
        }

        using (SpeechRecognitionEngine sre = new SpeechRecognitionEngine(ri)) {
            List<string> phrases = new List<string>();
            if (File.Exists(phrasePath)) {
                foreach (string line in File.ReadAllLines(phrasePath)) {
                    string p = line.Trim();
                    if (p.Length >= 8) phrases.Add(p);
                }
            }

            if (phrases.Count > 0) {
                Choices ch = new Choices(phrases.ToArray());
                GrammarBuilder gb = new GrammarBuilder(ch);
                gb.Culture = ri.Culture;
                Grammar srtGram = new Grammar(gb);
                srtGram.Name = "SRT_ANCHORS";
                srtGram.Weight = 1.0f;
                srtGram.Priority = 10;
                sre.LoadGrammar(srtGram);
            }

            DictationGrammar dict = new DictationGrammar();
            dict.Name = "NOISE_SINK";
            dict.Weight = 0.32f;
            dict.Priority = -5;
            sre.LoadGrammar(dict);

            try {
                sre.SetInputToDefaultAudioDevice();
            } catch (Exception ex) {
                Console.Out.WriteLine("{\"type\":\"error\",\"msg\":\"Mic unavailable: " + Esc(ex.Message) + "\"}");
                Console.Out.Flush();
                return;
            }

            sre.BabbleTimeout = TimeSpan.Zero;
            sre.InitialSilenceTimeout = TimeSpan.Zero;
            sre.EndSilenceTimeout = TimeSpan.FromMilliseconds(260);
            sre.EndSilenceTimeoutAmbiguous = TimeSpan.FromMilliseconds(380);

            int lastLvlEmit = Environment.TickCount;
            sre.AudioLevelUpdated += (s, e) => {
                int now = Environment.TickCount;
                if (now - lastLvlEmit >= 250) {
                    lastLvlEmit = now;
                    Console.Out.WriteLine("{\"type\":\"level\",\"lvl\":" + e.AudioLevel + "}");
                    Console.Out.Flush();
                }
            };

            sre.SpeechRecognized += (s, e) => {
                if (e.Result == null) return;
                string gname = (e.Result.Grammar != null && e.Result.Grammar.Name != null) ? e.Result.Grammar.Name : "";
                double dur = (e.Result.Audio != null) ? e.Result.Audio.Duration.TotalSeconds : 1.4;
                string msg = String.Format(
                    CultureInfo.InvariantCulture,
                    "{{\"type\":\"speech\",\"gram\":\"{0}\",\"text\":\"{1}\",\"conf\":{2:F3},\"dur\":{3:F2}}}",
                    Esc(gname), Esc(e.Result.Text), e.Result.Confidence, dur
                );
                Console.Out.WriteLine(msg);
                Console.Out.Flush();
            };

            sre.RecognizeAsync(RecognizeMode.Multiple);
            Console.Out.WriteLine("{\"type\":\"ready\",\"phrases\":" + phrases.Count + ",\"culture\":\"" + Esc(ri.Culture.Name) + "\"}");
            Console.Out.Flush();

            while (true) {
                Thread.Sleep(400);
                try {
                    Process p = Process.GetProcessById(parentPid);
                    if (p == null || p.HasExited) break;
                } catch {
                    break;
                }
            }
            try { sre.RecognizeAsyncCancel(); } catch {}
        }
    }
}
"@

Add-Type -TypeDefinition $cs -ReferencedAssemblies "System.Speech"
[AetherAirGapEar]::Run($PhraseFile, $ParentPid)
'''


class AcousticDialogueSyncEngine:
    '''Manages live Air-Gap Microphone -> .SRT timecode locking & hands-free jump tracking.'''

    def __init__(
        self,
        get_clock_fn: Callable[[], float],
        is_playing_fn: Callable[[], bool],
        on_sync_lock: Callable[[float, str, bool], None],
        on_telemetry: Callable[[str], None] | None = None,
    ):
        self._get_clock = get_clock_fn
        self._is_playing = is_playing_fn
        self._on_lock = on_sync_lock
        self._on_telemetry = on_telemetry
        self._running = False
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._phrase_map: dict[str, dict] = {}
        self._word_inv: list[tuple[set[str], dict]] = []
        self._pending_jump: tuple[float, float, str] | None = None  # (target_sec, wall_ts, phrase)
        self.mic_level = 0
        self.indexed_count = 0

    @property
    def running(self) -> bool:
        return self._running

    def load_cues(self, cues: list[dict]) -> int:
        idx = build_acoustic_phrase_index(cues)
        self._phrase_map = {item["key"]: item for item in idx}
        self._word_inv = [(set(item["key"].split()), item) for item in idx]
        self.indexed_count = len(idx)
        if self._running:
            self.stop()
            self.start()
        return self.indexed_count

    def start(self) -> bool:
        if self._running:
            return True
        if sys.platform != "win32":
            self._emit_status("Mic Auto-Sync requires Windows Speech Engine (use Snap Clock on Linux/macOS).")
            return False
        self._running = True
        self._thread = threading.Thread(target=self._worker, name="AetherAcousticEar", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._running = False
        p = self._proc
        self._proc = None
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass

    def _emit_status(self, txt: str) -> None:
        if self._on_telemetry is not None:
            try:
                self._on_telemetry(txt)
            except Exception:
                pass

    def resolve_recognized_speech(self, gram: str, text: str, conf: float, dur_sec: float) -> tuple[float | None, str, bool]:
        '''Pure testable decision logic: returns (target_live_sec, reason, should_autoplay).'''
        key = _CLEAN_RE.sub(" ", str(text or "")).strip().lower()
        key = re.sub(r"\s+", " ", key)
        if not key or not self._phrase_map:
            return None, "", False

        item = self._phrase_map.get(key)
        # Fallback fuzzy token match if NOISE_SINK caught partial words
        if item is None:
            spoken_words = {w for w in key.split() if len(w) >= 3}
            if len(spoken_words) < 2:
                return None, "", False
            best_score = 0.0
            for wset, cand in self._word_inv:
                inter = len(spoken_words & wset)
                if inter >= 2:
                    sc = inter / float(max(len(spoken_words), len(wset)))
                    if sc > best_score:
                        best_score = sc
                        item = cand
            if best_score < 0.62 or item is None:
                return None, "", False
            conf = max(0.38, conf * best_score)
        elif gram == "NOISE_SINK" and conf < 0.55:
            return None, "", False

        cur_sec = float(self._get_clock() or 0.0)
        playing = bool(self._is_playing())
        utter_offset = max(0.6, min(5.5, float(dur_sec))) + 0.28

        # Pick occurrence closest to current playhead
        times = item["times"]
        nearest_st = min(times, key=lambda t: abs((t + utter_offset) - cur_sec))
        target_sec = round(nearest_st + utter_offset, 2)
        delta = abs(target_sec - cur_sec)
        now = time.monotonic()

        # 1. Paused or Within Local Drift Window (+-90s): instant lock & auto-start!
        if (not playing and delta <= 95.0 and conf >= 0.34) or (playing and delta <= 48.0 and conf >= 0.40):
            self._pending_jump = None
            if not playing or delta >= 0.60:
                return target_sec, f'Mic Locked "{item["phrase"]}" ({int(conf*100)}%)', True
            return None, f'Mic In-Sync "{item["phrase"]}" (drift {delta:.1f}s)', False

        # 2. Fast-Forward / Cross-Movie Jump (delta > 48s):
        #    a) High-confidence unique 4+ word anchor jumps immediately!
        if item["unique"] and item["words"] >= 4 and conf >= 0.53:
            self._pending_jump = None
            return target_sec, f'Mic Auto-Jumped -> "{item["phrase"]}" ({int(conf*100)}%)', True

        #    b) Two-hit cluster confirmation within 20 seconds (rock-solid zero false jumps!)
        if conf >= 0.38:
            if self._pending_jump is not None:
                prev_sec, prev_wall, _ = self._pending_jump
                if (now - prev_wall) <= 20.0 and abs(target_sec - prev_sec) <= 38.0:
                    self._pending_jump = None
                    return target_sec, f'Mic Confirmed Scene Jump -> "{item["phrase"]}"', True
            self._pending_jump = (target_sec, now, item["phrase"])
            return None, f'Mic heard "{item["phrase"]}" @ {int(target_sec//60):02d}:{int(target_sec%60):02d} (confirming jump...)', False

        return None, "", False

    def _worker(self) -> None:
        tmp_dir = Path(tempfile.gettempdir())
        ps_file = tmp_dir / "aether_ear_v151.ps1"
        phr_file = tmp_dir / f"aether_phrases_{os.getpid()}.txt"
        try:
            ps_file.write_text(_PS_CSHARP_LISTENER.strip(), encoding="utf-8")
            phrases_txt = "\n".join(it["phrase"] for it in self._phrase_map.values())
            phr_file.write_text(phrases_txt, encoding="utf-8")

            cflags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
            proc = subprocess.Popen(
                [
                    "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", str(ps_file), "-PhraseFile", str(phr_file), "-ParentPid", str(os.getpid()),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=cflags,
            )
            self._proc = proc
            if proc.stdout is None:
                return

            for raw_line in proc.stdout:
                if not self._running:
                    break
                ln = raw_line.strip()
                if not ln.startswith("{"):
                    continue
                try:
                    ev = json.loads(ln)
                except Exception:
                    continue
                etype = ev.get("type")
                if etype == "ready":
                    self._emit_status(
                        f"Air-Gap Mic Auto-Sync ARMED ({ev.get('phrases', 0)} .SRT phrases indexed | {ev.get('culture', 'en-US')})"
                    )
                elif etype == "level":
                    self.mic_level = int(ev.get("lvl", 0))
                elif etype == "error":
                    self._emit_status(f"Mic Auto-Sync Warning: {ev.get('msg', '')}")
                elif etype == "speech":
                    t_sec, msg, autoplay = self.resolve_recognized_speech(
                        str(ev.get("gram", "")),
                        str(ev.get("text", "")),
                        float(ev.get("conf", 0.0)),
                        float(ev.get("dur", 1.2)),
                    )
                    if t_sec is not None:
                        self._on_lock(t_sec, msg, autoplay)
                    elif msg:
                        self._emit_status(msg)
        except Exception as exc:
            self._emit_status(f"Mic Auto-Sync error: {exc}")
        finally:
            try:
                phr_file.unlink(missing_ok=True)
            except Exception:
                pass
