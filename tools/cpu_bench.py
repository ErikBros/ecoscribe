"""Dictation on a PC without a graphics card (dictado-4w7f.5): time and score the processor model.

Runs the model a PC without an NVIDIA card dictates with (`small`, int8 on the processor, the engine's CPU fallback)
held to 4 cores (4 threads, the process pinned to one thread of each of 4 real cores), on the public FLEURS clips of
the speech model check (tools/model_check_bench.py prep), one language ticked, through the app's own
Engine.transcribe. `kb-small` is KB-Whisper small (KBLab, the National Library of Sweden, Apache 2.0), the offered
Swedish choice on such PCs. Only numbers are saved, never what was said, in <bench>\\cpu-results.jsonl
(%USERPROFILE%\\ecoscribe-bench or ECOSCRIBE_BENCH_DIR); never in git.

    python tools/cpu_bench.py run --model small --lang sv --clips 25   # idle PC only (heavy_run_gate)
    python tools/cpu_bench.py report                                   # the install guide's line, errors, Swedish rule

"A 5 s sentence": FLEURS clips are 4 to 27 s long, so a straight line is fitted through every clip's (length, time)
and read at 5 s; the guide's number is the mean of English, Swedish and Greek.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))

from tests.idle import heavy_run_gate  # noqa: E402

BENCH = Path(os.environ.get("ECOSCRIBE_BENCH_DIR") or Path.home() / "ecoscribe-bench")
MODELS = {"small": "small", "kb-small": "KBLab/kb-whisper-small"}  # bench key -> the app's model name
LANGS = {"en": "English", "sv": "Swedish", "el": "Greek"}
THREADS = 4
POOR_WER = 0.15  # Swedish is poor above 15 errors per 100 words ...
POOR_RATIO = 1.5  # ... or with more than 1.5 times KB-Whisper small's errors on the same clips
STORE = "cpu-results.jsonl"


def pick_cores(logical: int, physical: int, n: int = THREADS) -> list[int]:
    """n cores as one thread each of n real cores: with two threads per core (Windows numbers them side by side)
    every other logical processor, else the first n."""
    step = 2 if logical > physical else 1
    return list(range(0, logical, step))[:n]


def seconds_at(pairs: list, at: float = 5.0) -> float:
    """Seconds to transcribe `at` seconds of speech: the least-squares line through (audio s, seconds) read at `at`;
    with one length only (or a line that would go below zero there), the same seconds per second of audio."""
    xs = [float(a) for a, _ in pairs]
    ys = [float(t) for _, t in pairs]
    rate = sum(ys) / max(sum(xs), 1e-9) * at
    if len(set(xs)) < 2:
        return rate
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    y = my + slope * (at - mx)
    return y if y > 0 else rate


def save(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def load_results(path: Path) -> dict:
    """{(model, lang): record}, the last line of each pair wins; a line torn by a stop is skipped."""
    out = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            r = json.loads(line)
            out[(r["model"], r["lang"])] = r
        except (ValueError, KeyError, TypeError):
            continue
    return out


def measure(model: str, lang: str, clip_list: list[dict], transcribe, store_path: Path, cores=None) -> dict:
    """Dictate every clip (transcribe(path, lang) -> text) and save one record: errors over reference words and
    each clip's (audio s, seconds). Only numbers, never what was said."""
    from ecoscribe.wer import wer, words
    errors = ref_words = 0
    times = []
    for clip in clip_list:
        t0 = time.perf_counter()
        text = transcribe(clip["path"], lang)
        times.append([round(float(clip["audio_s"]), 2), round(time.perf_counter() - t0, 3)])
        n = len(words(clip["ref"]))
        errors += round(wer(clip["ref"], text) * n)
        ref_words += n
    record = {"model": model, "lang": lang, "clips": len(clip_list), "ref_words": ref_words, "errors": errors,
              "audio_s": round(sum(a for a, _ in times), 2), "proc_s": round(sum(t for _, t in times), 2),
              "times": times, "threads": THREADS, "cores": list(cores or [])}
    save(store_path, record)
    return record


def per100(r: dict) -> float:
    return round(100 * r["errors"] / max(r["ref_words"], 1), 1)


def swedish_poor(results: dict) -> bool | None:
    """None before the standard small model has Swedish numbers."""
    small, kb = results.get(("small", "sv")), results.get(("kb-small", "sv"))
    if not small:
        return None
    w = small["errors"] / max(small["ref_words"], 1)
    if w > POOR_WER:
        return True
    return bool(kb) and w > POOR_RATIO * kb["errors"] / max(kb["ref_words"], 1)


def _n(s: float) -> str:
    return f"{s:.1f}" if s < 10 else f"{s:.0f}"


def guide_line(results: dict) -> str | None:
    """The install guide's line for the standard small model, once English, Swedish and Greek are measured."""
    rows = [results.get(("small", lang)) for lang in LANGS]
    if not all(rows):
        return None
    secs = sum(seconds_at(r["times"]) for r in rows) / len(rows)
    errs = ", ".join(f"{LANGS[r['lang']]} {per100(r)}" for r in rows)
    return f"Laptop without a graphics card: about {_n(secs)} s for a 5 s sentence ({errs} errors per 100 words)"


def report(results: dict) -> list[str]:
    out = []
    for (model, lang), r in sorted(results.items()):
        out.append(f"{model:8} {lang}: {per100(r):5.1f} errors per 100 words, {_n(seconds_at(r['times']))} s for 5 s, "
                   f"{r['clips']} clips, {r['ref_words']} words, real-time factor {r['proc_s'] / max(r['audio_s'], 1e-9):.2f}")
    out.append(guide_line(results) or "guide line: English, Swedish and Greek not all measured yet")
    poor = swedish_poor(results)
    out.append("Swedish: " + ("not measured yet" if poor is None else "poor, offer KB-Whisper small" if poor
                              else "fine with the standard small model"))
    return out


def set_affinity(cores: list[int]) -> None:
    import psutil
    psutil.Process().cpu_affinity(cores)


def load_transcriber(model: str, lang: str, bench: Path):
    """(path, lang) -> text through the app's Engine on the processor: int8, THREADS threads, like Engine._cpu."""
    from faster_whisper import WhisperModel, decode_audio

    from ecoscribe import models
    from ecoscribe.config import Config
    from ecoscribe.engine import Engine

    def factory(path, device, compute_type, local_files_only=False):
        return WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=THREADS,
                            local_files_only=local_files_only)

    cfg = Config()
    cfg.whisper.device, cfg.whisper.languages = "cpu", [lang]
    eng = Engine(cfg.whisper, cfg.text, model_factory=factory,
                 resolve=lambda n: models.ensure_local(n, root=bench / "models", cache_dir=bench / "hf"))
    eng.model, eng.device = eng._make(MODELS[model], "cpu", "int8"), "cpu"
    eng._warmup()
    return lambda path, lg: eng.transcribe(decode_audio(path, sampling_rate=16000)).text


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--model", choices=list(MODELS), default="small")
    r.add_argument("--lang", choices=list(LANGS), required=True)
    r.add_argument("--clips", type=int, default=25)
    sub.add_parser("report")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    store_path = BENCH / STORE
    if a.cmd == "report":
        print("\n".join(report(load_results(store_path))))
        return 0
    heavy_run_gate("cpu_bench")  # idle PC only, before any model loads; stops when someone is back
    import psutil

    from ecoscribe import winutil
    winutil.full_speed()  # like the engine worker: off the efficiency cores (dictado-n2gd)
    cores = pick_cores(psutil.cpu_count(), psutil.cpu_count(logical=False) or psutil.cpu_count())
    set_affinity(cores)
    sys.path.insert(0, str(APP / "tools"))
    from model_check_bench import clips
    clip_list = [c for c in clips(BENCH, f"fleurs-{a.lang}") if Path(c["path"]).exists()][: a.clips]
    if not clip_list:
        sys.exit(f"no fleurs-{a.lang} clips in {BENCH}: run tools/model_check_bench.py prep first")
    t = time.perf_counter()
    transcribe = load_transcriber(a.model, a.lang, BENCH)
    print(f"{a.model} {a.lang}: loaded on cores {cores} in {time.perf_counter() - t:.1f} s", flush=True)
    rec = measure(a.model, a.lang, clip_list, transcribe, store_path, cores=cores)
    print(report({(a.model, a.lang): rec})[0], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
