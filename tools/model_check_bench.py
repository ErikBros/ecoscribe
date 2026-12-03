"""Speech model check (dictado-vxs4): newer free speech models against Whisper large-v3, per language.

WER, speed (real-time factor) and VRAM of each candidate on public FLEURS test clips (Swedish, Greek, English,
Spanish), plus the private voice test set (dictado-2zln) when it exists on this PC. Accuracy first: a candidate is
recommended only when its WER beats large-v3 clearly; speed only breaks ties. Nothing in the app changes.

Everything it writes stays on this PC, under %USERPROFILE%\\ecoscribe-bench (or ECOSCRIBE_BENCH_DIR): clips,
results.jsonl, models. The results page goes where --page says (the local decision page). Never in git.

    python tools/model_check_bench.py prep [--per-lang 80]     # download the clips (no GPU, any time)
    python tools/model_check_bench.py run  --page PAGE.html    # GPU: waits for an idle PC, stops when input returns
    python tools/model_check_bench.py loop --page PAGE.html    # retries `run` until every model is measured
    python tools/model_check_bench.py page --page PAGE.html    # rebuild the page from the results so far
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
BENCH = Path(os.environ.get("ECOSCRIBE_BENCH_DIR") or Path.home() / "ecoscribe-bench")
LANGS = {"sv": "Swedish", "el": "Greek", "en": "English", "es": "Spanish"}
ALL = tuple(LANGS)


@dataclass(frozen=True)
class Candidate:
    key: str
    label: str
    backend: str  # faster_whisper (the app's own path), qwen, cohere, nemo
    repo: str
    langs: tuple = ALL
    note: str = ""

    def covers(self, lang: str) -> bool:
        return lang in self.langs


CANDIDATES = [
    Candidate("large-v3", "Whisper large-v3", "faster_whisper", "Systran/faster-whisper-large-v3",
              note="today's model"),
    Candidate("turbo", "Whisper large-v3 turbo", "faster_whisper", "large-v3-turbo", note="today's dictation model"),
    Candidate("kb-whisper-large", "KB-Whisper large", "faster_whisper", "KBLab/kb-whisper-large", ("sv",),
              note="large-v3 fine-tuned on Swedish by the National Library of Sweden"),
    Candidate("qwen3-asr-1.7b", "Qwen3-ASR 1.7B", "qwen", "Qwen/Qwen3-ASR-1.7B", note="Alibaba, Apache 2.0"),
    Candidate("cohere-transcribe", "Cohere Transcribe", "cohere", "CohereLabs/cohere-transcribe-03-2026",
              ("el", "en", "es"), note="Apache 2.0, no Swedish"),
    Candidate("canary-1b-v2", "NVIDIA Canary 1B v2", "nemo", "nvidia/canary-1b-v2", note="CC-BY-4.0"),
]
BY_KEY = {c.key: c for c in CANDIDATES}
BASELINE = "large-v3"
CLEAR_REL = 0.10  # a clear gain: at least 10 % fewer errors than large-v3 ...
CLEAR_ABS = 0.01  # ... and at least one point of WER
TIE = 0.005  # clear winners within half a point of the best: the faster one
WAITING = "waiting for an idle PC"


def lang_of(set_id: str) -> str:
    return set_id.split("-", 1)[1]


# ---------------- the results store: one JSON line per model and test set, the last one wins ----------------

def save_result(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_results(path: Path) -> dict:
    out = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            r = json.loads(line)
            out[(r["model"], r["set"])] = r
        except (ValueError, KeyError, TypeError):
            continue  # a line torn by a stop mid-write
    return out


def score(record: dict) -> dict:
    if record.get("error"):
        return {"error": record["error"]}
    words = max(record["ref_words"], 1)
    return {"wer": round(record["errors"] / words, 4), "rtf": round(record["proc_s"] / max(record["audio_s"], 1e-9), 4),
            "vram_mb": record.get("vram_mb"), "clips": record.get("clips")}


def pending(results: dict, sets: list[str]) -> list[tuple[str, str]]:
    """(model, set) pairs still to measure, the baseline first. A could-not-run record is not retried."""
    return [(c.key, s) for c in CANDIDATES for s in sets if c.covers(lang_of(s)) and (c.key, s) not in results]


# ---------------- the recommendation: accuracy first ----------------

def _pct(x: float) -> str:
    return f"{x * 100:.1f} %"


def recommend(results: dict, set_id: str) -> dict:
    lang = lang_of(set_id)
    name = LANGS.get(lang, lang)
    covering = [c for c in CANDIDATES if c.covers(lang)]
    measured = [c for c in covering if (c.key, set_id) in results]
    provisional = len(measured) < len(covering)
    so_far = f" (so far: {len(measured)} of {len(covering)} models measured)" if provisional else ""
    base = results.get((BASELINE, set_id))
    if not base or base.get("error"):
        why = f"large-v3 could not run: {base['error']}" if base else f"{WAITING}: large-v3 not measured yet"
        return {"verdict": "waiting", "model": None, "provisional": True, "text": f"{name}: {why}."}
    b = score(base)["wer"]
    scored = [(c, score(results[(c.key, set_id)])) for c in measured if c.key != BASELINE]
    scored = [(c, s) for c, s in scored if "wer" in s]
    winners = [(c, s) for c, s in scored if s["wer"] <= b * (1 - CLEAR_REL) and b - s["wer"] >= CLEAR_ABS - 1e-9]
    if not winners:
        best = min(scored, key=lambda cs: cs[1]["wer"], default=None)
        tail = f" Best other: {best[0].label} at {_pct(best[1]['wer'])}." if best else ""
        return {"verdict": "keep", "model": BASELINE, "provisional": provisional,
                "text": f"Keep large-v3 for {name} ({_pct(b)} WER): no candidate beats it clearly{so_far}.{tail}"}
    top = min(s["wer"] for _, s in winners)
    c, s = min(((c, s) for c, s in winners if s["wer"] - top <= TIE + 1e-9), key=lambda cs: cs[1]["rtf"])
    return {"verdict": "switch", "model": c.key, "provisional": provisional,
            "text": f"{c.label} for {name}: {_pct(s['wer'])} WER against {_pct(b)} for large-v3, a clear gain{so_far}. "
                    "The app changes only after your yes (a separate ticket)."}


def summary(results: dict, sets: list[str]) -> dict:
    out = []
    for set_id in sets:
        lang = lang_of(set_id)
        rows = []
        for c in CANDIDATES:
            if not c.covers(lang):
                continue
            row = {"key": c.key, "label": c.label, "note": c.note, "baseline": c.key == BASELINE}
            r = results.get((c.key, set_id))
            if r is None:
                row["status"] = WAITING
            else:
                s = score(r)
                row.update(s)
                row["status"] = f"could not run: {s['error']}" if "error" in s else "measured"
            rows.append(row)
        out.append({"set": set_id, "source": set_id.split("-", 1)[0], "lang": lang, "name": LANGS.get(lang, lang),
                    "rows": rows,
                    "recommendation": recommend(results, set_id)})
    return {"sets": out}


# ---------------- clip prep (no GPU: runs any time) ----------------

FLEURS = {"sv": "sv_se", "el": "el_gr", "en": "en_us", "es": "es_419"}
FLEURS_URL = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/{cfg}/{part}"
SET_ORDER = [f"{src}-{lang}" for src in ("fleurs", "voice") for lang in LANGS]


def _urlopen(url: str):
    from urllib.request import urlopen
    return urlopen(url, timeout=60)


def _seconds(path) -> float:
    import wave
    try:
        with wave.open(str(path), "rb") as w:
            return round(w.getnframes() / w.getframerate(), 2)
    except (OSError, EOFError, wave.Error):
        return 0.0


def _write_manifest(folder: Path, entries: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")


def clips(bench: Path, set_id: str) -> list[dict]:
    folder = Path(bench) / "clips" / set_id
    try:
        entries = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{**e, "path": e.get("path") or str(folder / e["file"])} for e in entries]


def available_sets(bench: Path) -> list[str]:
    return [s for s in SET_ORDER if (Path(bench) / "clips" / s / "manifest.json").exists()]


def prep_fleurs(lang: str, bench: Path, per_lang: int = 80, opener=_urlopen) -> int:
    """The first per_lang FLEURS test clips with a sentence not seen yet (each sentence has up to 3 readers).
    The audio archive is streamed and dropped once enough clips are in, so only part of it is downloaded."""
    import csv
    import io
    import tarfile
    folder = Path(bench) / "clips" / f"fleurs-{lang}"
    have = clips(bench, f"fleurs-{lang}")
    if len(have) >= per_lang:
        return len(have)
    cfg = FLEURS[lang]
    with opener(FLEURS_URL.format(cfg=cfg, part="test.tsv")) as f:
        text = io.TextIOWrapper(f, encoding="utf-8").read()
    rows = {r[1]: (r[0], r[2]) for r in csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE)
            if len(r) >= 3}
    folder.mkdir(parents=True, exist_ok=True)
    seen, entries = set(), []
    with opener(FLEURS_URL.format(cfg=cfg, part="audio/test.tar.gz")) as f, tarfile.open(fileobj=f, mode="r|gz") as t:
        for m in t:
            name = m.name.rsplit("/", 1)[-1]
            if not m.isfile() or name not in rows or rows[name][0] in seen:
                continue
            sid, ref = rows[name]
            (folder / name).write_bytes(t.extractfile(m).read())
            seen.add(sid)
            entries.append({"file": name, "sid": sid, "ref": ref, "audio_s": _seconds(folder / name)})
            if len(entries) >= per_lang:
                break
    _write_manifest(folder, entries)
    return len(entries)


def prep_voice(src: Path, bench: Path) -> dict:
    """The private voice test set (dictado-2zln), read where the app keeps it: audio is never copied."""
    by_lang: dict[str, list] = {}
    for meta in sorted(Path(src).glob("*.json")) if Path(src).is_dir() else []:
        wav = meta.with_suffix(".wav")
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("lang") in LANGS and wav.exists() and str(d.get("text", "")).strip():
            by_lang.setdefault(d["lang"], []).append({"path": str(wav), "ref": d["text"], "audio_s": _seconds(wav)})
    for lang, entries in by_lang.items():
        _write_manifest(Path(bench) / "clips" / f"voice-{lang}", entries)
    return {lang: len(e) for lang, e in by_lang.items()}


def voice_tests_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ecoscribe" / "voice-tests"


# ---------------- command line ----------------

def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["prep", "run"])
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--per-lang", type=int, default=80)
    a = ap.parse_args(argv)
    if a.command == "prep":
        for lang in LANGS:
            print(f"fleurs-{lang}: {prep_fleurs(lang, a.bench, a.per_lang)} clips", flush=True)
        for lang, n in prep_voice(voice_tests_dir(), a.bench).items():
            print(f"voice-{lang}: {n} clips", flush=True)
        return 0
    from tests.idle import heavy_run_gate
    heavy_run_gate(Path(__file__).name)  # GPU run: idle PC only, stops when someone is back
    raise SystemExit("run: not built yet")

if __name__ == "__main__":
    sys.exit(main())
