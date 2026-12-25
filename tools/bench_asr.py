"""Measure the hot path: model load, decode time and release-to-text latency.

Usage: python tools/bench_asr.py <model_dir> [wav_dir]

Feeds every clip the way the app does (30 ms chunks while "he speaks") and then
times only the final flush, which is what happens the moment the hotkey is
released.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:  # Windows consoles default to cp1252 and choke on Arabic
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from app import nlp  # noqa: E402

CHUNK_MS = 30
TAIL_MS = 240


def read_pcm(path: Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        assert wf.getframerate() == 16000 and wf.getnchannels() == 1
        return wf.readframes(wf.getnframes())


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: bench_asr.py <model_dir> [wav_dir]")
        return 2
    model_dir = Path(sys.argv[1])
    wav_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else \
        Path(__file__).resolve().parent.parent / "assets" / "bench"

    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)

    t0 = time.perf_counter()
    model = Model(str(model_dir))
    load_ms = (time.perf_counter() - t0) * 1000
    grammar = json.dumps(nlp.grammar_words() + ["[unk]"], ensure_ascii=False)

    rows = []
    for wav in sorted(wav_dir.glob("*.wav")):
        pcm = read_pcm(wav)
        chunk = int(16000 * CHUNK_MS / 1000) * 2
        tail = int(16000 * TAIL_MS / 1000) * 2
        split = max(chunk, len(pcm) - tail)

        rec_g = KaldiRecognizer(model, 16000, grammar)
        for i in range(0, split, chunk):
            rec_g.AcceptWaveform(pcm[i:i + chunk])
        t1 = time.perf_counter()
        rec_g.AcceptWaveform(pcm[split:])
        g_text = json.loads(rec_g.FinalResult()).get("text", "")
        g_release_ms = (time.perf_counter() - t1) * 1000

        rec_o = KaldiRecognizer(model, 16000)
        for i in range(0, split, chunk):
            rec_o.AcceptWaveform(pcm[i:i + chunk])
        t2 = time.perf_counter()
        rec_o.AcceptWaveform(pcm[split:])
        o_text = json.loads(rec_o.FinalResult()).get("text", "")
        o_release_ms = (time.perf_counter() - t2) * 1000

        cmd = nlp.parse(g_text) if g_text else nlp.Command(nlp.NONE)
        if not cmd.ok:
            cmd = nlp.parse(o_text)
        rows.append({
            "file": wav.name,
            "audio_s": round(len(pcm) / 32000, 2),
            "grammar_text": g_text,
            "open_text": o_text,
            "command": cmd.kind,
            "arg": cmd.arg,
            "release_ms_grammar": round(g_release_ms, 1),
            "release_ms_open": round(o_release_ms, 1),
        })

    summary = {
        "model": model_dir.name,
        "load_ms": round(load_ms, 1),
        "clips": len(rows),
        "release_ms_grammar_median": round(statistics.median(
            r["release_ms_grammar"] for r in rows), 1) if rows else None,
        "release_ms_grammar_max": round(max(
            r["release_ms_grammar"] for r in rows), 1) if rows else None,
        "release_ms_open_median": round(statistics.median(
            r["release_ms_open"] for r in rows), 1) if rows else None,
        "commands_parsed": sum(1 for r in rows if r["command"] != "none"),
        "rows": rows,
    }
    out = Path("bench.json")
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"},
                     ensure_ascii=False, indent=2))
    for row in rows:
        print(f"{row['file']:10s} {row['audio_s']:5.2f}s "
              f"release(grammar)={row['release_ms_grammar']:6.1f}ms "
              f"release(open)={row['release_ms_open']:6.1f}ms "
              f"cmd={row['command']:12s} {row['grammar_text']!r} | {row['open_text']!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
