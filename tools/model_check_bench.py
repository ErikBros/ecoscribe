"""Speech model check (dictado-vxs4): newer free speech models against Whisper large-v3, per language.

WER, speed (real-time factor) and VRAM of each candidate on public FLEURS test clips (Swedish, Greek, English,
Spanish), plus the private voice test set (dictado-2zln) once a language has 20 corrected dictations on this PC.
Accuracy first: a candidate is recommended only when its WER beats large-v3 clearly; speed only breaks ties.
Nothing in the app changes.

Everything it writes stays on this PC, under %USERPROFILE%\\ecoscribe-bench (or ECOSCRIBE_BENCH_DIR): clips,
results.jsonl, models. The results page goes where --page says (the local decision page). Never in git.

    python tools/model_check_bench.py prep [--per-lang 80]     # download the clips (no GPU, any time)
    python tools/model_check_bench.py fetch --page PAGE.html   # download the models (no GPU, any time)
    python tools/model_check_bench.py run  --page PAGE.html    # GPU: waits for an idle PC, stops when input returns
    python tools/model_check_bench.py loop --page PAGE.html    # retries `run` until every model is measured
    python tools/model_check_bench.py page --page PAGE.html    # rebuild the page from the results so far
"""
from __future__ import annotations

import json
import os
import re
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
              note="today's model, the baseline"),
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
NOT_READY = "waiting for its Python environment to install"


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


def summary(results: dict, sets: list[str], not_ready=()) -> dict:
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
                row["status"] = NOT_READY if c.key in not_ready else WAITING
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
    """Length of a WAV file. The wave module reads only integer PCM; FLEURS clips are 32-bit float, so the RIFF
    chunks are read by hand: the data chunk's size over the format chunk's bytes per second."""
    import struct
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return 0.0
            byte_rate = 0
            while True:
                chunk = f.read(8)
                if len(chunk) < 8:
                    return 0.0
                cid, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
                if cid == b"fmt ":
                    fmt = f.read(size)
                    byte_rate = struct.unpack("<I", fmt[8:12])[0]
                    f.seek(size % 2, 1)
                elif cid == b"data":
                    return round(size / byte_rate, 2) if byte_rate else 0.0
                else:
                    f.seek(size + size % 2, 1)
    except (OSError, struct.error):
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


VOICE_MIN = 20  # the loop adds a language's voice set once it has this many corrected dictations


def prep_voice(src: Path, bench: Path, min_clips: int = 1, keep_existing: bool = False) -> dict:
    """The private voice test set (dictado-2zln), read where the app keeps it: audio is never copied.
    keep_existing: a language's set, once written, stays as it is, so every model is measured on the same clips."""
    by_lang: dict[str, list] = {}
    for meta in sorted(Path(src).glob("*.json")) if Path(src).is_dir() else []:
        wav = meta.with_suffix(".wav")
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("lang") in LANGS and wav.exists() and str(d.get("text", "")).strip():
            by_lang.setdefault(d["lang"], []).append({"path": str(wav), "ref": d["text"], "audio_s": _seconds(wav)})
    made = {}
    for lang, entries in by_lang.items():
        folder = Path(bench) / "clips" / f"voice-{lang}"
        if len(entries) < min_clips or (keep_existing and (folder / "manifest.json").exists()):
            continue
        _write_manifest(folder, entries)
        made[lang] = len(entries)
    return made


def voice_tests_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ecoscribe" / "voice-tests"


# ---------------- measuring (inside one child process per model) ----------------

RETRY_S = 300  # a busy PC: try again five minutes later
CHILD_TIMEOUT_S = 3 * 3600
VENVS = {"qwen": "venv", "cohere": "venv", "nemo": "venv-nemo"}  # bench-only Pythons, never the app's own
GATED = "its makers ask for a sign-in and accepting their terms first"


def reason(e: BaseException) -> str:
    """Why a model could not run, in plain words (shown on the page)."""
    msg = str(e)
    low = msg.lower()
    if isinstance(e, ModuleNotFoundError) and getattr(e, "name", None):
        return f"{e.name.split('.')[0]} is not installed"
    missing = re.search(r"no module named '([\w.]+)'", low)
    if missing:
        return f"{missing.group(1).split('.')[0]} is not installed"
    if any(w in low for w in ("gated", "401", "403", "awaiting a review", "is restricted", "be authenticated")):
        return GATED
    if "out of memory" in low:
        return "out of graphics memory (8 GB card, the running app holds part of it)"
    return f"{type(e).__name__}: {msg.strip().splitlines()[0][:160] if msg.strip() else ''}".rstrip(": ")


def python_for(c: Candidate, bench: Path) -> str:
    venv = VENVS.get(c.backend)
    return sys.executable if venv is None else str(Path(bench) / venv / "Scripts" / "python.exe")


def vram_mb() -> int:
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=20).stdout
        return int(out.strip().splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def measure_set(key: str, set_id: str, clip_list: list[dict], transcribe, store_path: Path, vram=None,
                base_mb: int = 0) -> dict:
    """Transcribe every clip of a set and save one record: errors over reference words, time, VRAM.
    vram_mb is what the model added: the card's peak minus base_mb, the card before the model loaded (the running
    app and the desktop hold part of it). vram_card_mb keeps the whole card's peak. Only numbers, never what was said."""
    vram = vram or vram_mb
    import time
    from ecoscribe.wer import words, wer
    lang = lang_of(set_id)
    errors = ref_words = 0
    audio_s = proc_s = 0.0
    peak = vram()
    for clip in clip_list:
        t0 = time.monotonic()
        text = transcribe(clip["path"], lang)
        proc_s += time.monotonic() - t0
        n = len(words(clip["ref"]))
        errors += round(wer(clip["ref"], text) * n)
        ref_words += n
        audio_s += clip.get("audio_s") or _seconds(clip["path"])  # manifests written before the float-WAV fix say 0
        peak = max(peak, vram())
    record = {"model": key, "set": set_id, "clips": len(clip_list), "ref_words": ref_words, "errors": errors,
              "audio_s": round(audio_s, 2), "proc_s": round(proc_s, 2), "vram_mb": max(peak - base_mb, 0),
              "vram_card_mb": peak}
    save_result(store_path, record)
    return record


def _models():
    from ecoscribe import models
    return models


def whisper_dir(c: Candidate, bench: Path) -> str:
    """The app's own copy of a Whisper model when it has one, else a copy in the bench folder (downloaded once)."""
    m = _models()
    if m.is_local(c.repo):
        return c.repo
    return str(m.ensure_local(c.repo, root=Path(bench) / "models", cache_dir=Path(bench) / "hf"))


def _download(c: Candidate, bench: Path) -> str:
    """Fetch one candidate's files (no GPU). Whisper models in this Python, the rest in their bench Python."""
    import subprocess
    if c.backend == "faster_whisper":
        whisper_dir(c, bench)
        return "ok"
    py = python_for(c, bench)
    if not Path(py).exists():
        raise RuntimeError(f"its Python environment is not set up ({Path(py).parent.parent.name})")
    probe = {"qwen": "import qwen_asr", "cohere": "import transformers", "nemo": "import nemo.collections.asr"}[c.backend]
    code = f"{probe}\nfrom huggingface_hub import snapshot_download\nsnapshot_download({c.repo!r})"
    p = subprocess.run([py, "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "HF_HOME": str(Path(bench) / "hf")}, timeout=3 * 3600)
    if p.returncode:
        raise RuntimeError(((p.stderr or p.stdout).strip().splitlines() or ["download failed"])[-1])
    return "ok"


def fetch_all(bench: Path, download=_download) -> dict:
    """Download every candidate ahead of the idle window. One that cannot be fetched (gated, will not install)
    gets its could-not-run row now, so the page says why at once."""
    sets = available_sets(bench)
    store_path = Path(bench) / "results.jsonl"
    out = {}
    for c in CANDIDATES:
        mine = [s for s in sets if c.covers(lang_of(s))]
        if not mine:
            continue
        try:
            out[c.key] = download(c, bench)
        except Exception as e:  # noqa: BLE001
            out[c.key] = reason(e)
            done = load_results(store_path)
            for s in mine:
                if (c.key, s) not in done:
                    save_result(store_path, {"model": c.key, "set": s, "error": out[c.key]})
        print(f"{c.key}: {out[c.key]}", flush=True)
    return out


def load_transcriber(c: Candidate, bench: Path):
    """(path, lang) -> text for one candidate, loaded on the GPU."""
    if c.backend == "faster_whisper":
        from ecoscribe import config, models, paths, winutil
        winutil.add_cuda_dll_dirs()
        from faster_whisper import WhisperModel, decode_audio
        cfg = config.load(paths.config_path()).transcribe
        m = WhisperModel(str(models.for_transcribe(whisper_dir(c, bench), cfg)), device="cuda",
                         compute_type=cfg.compute_type, local_files_only=True)
        _KEEP.append(m)  # never destroy a CTranslate2 model in-process (runbook §10)

        def run(path, lang):
            segs, _ = m.transcribe(decode_audio(path, sampling_rate=16000), language=lang, beam_size=cfg.beam_size,
                                   vad_filter=True, condition_on_previous_text=False)
            return " ".join(s.text.strip() for s in segs)
        return run
    if c.backend == "qwen":
        import torch
        from qwen_asr import Qwen3ASRModel
        m = Qwen3ASRModel.from_pretrained(c.repo, dtype=torch.bfloat16, device_map="cuda:0",
                                          max_inference_batch_size=1, max_new_tokens=448)
        return lambda path, lang: m.transcribe(audio=path, language=LANGS[lang])[0].text
    if c.backend == "cohere":
        import torch  # noqa: F401  (transformers needs it)
        from transformers import AutoProcessor, CohereAsrForConditionalGeneration
        from transformers.audio_utils import load_audio
        proc = AutoProcessor.from_pretrained(c.repo)
        m = CohereAsrForConditionalGeneration.from_pretrained(c.repo, device_map="cuda:0")

        def run(path, lang):
            inputs = proc(load_audio(path, sampling_rate=16000), sampling_rate=16000, return_tensors="pt", language=lang)
            inputs.to(m.device, dtype=m.dtype)
            return proc.decode(m.generate(**inputs, max_new_tokens=448)[0], skip_special_tokens=True)
        return run
    if c.backend == "nemo":
        from nemo.collections.asr.models import ASRModel
        m = ASRModel.from_pretrained(model_name=c.repo).to("cuda").eval()

        def run(path, lang):
            out = m.transcribe([path], source_lang=lang, target_lang=lang, verbose=False)
            return out[0].text if hasattr(out[0], "text") else str(out[0])
        return run
    raise ValueError(f"unknown backend {c.backend}")


_KEEP: list = []


def one(key: str, sets: list[str], bench: Path) -> int:
    """The child: load one model, measure each set and save it at once (a stop keeps what is done)."""
    c = BY_KEY[key]
    base_mb = vram_mb()  # the card before this model loads: what the app and the desktop already hold
    try:
        transcribe = load_transcriber(c, bench)
        first = next((cl for s in sets for cl in clips(bench, s)), None)
        if first:
            transcribe(first["path"], lang_of(sets[0]))  # warm-up, not timed
    except BaseException as e:  # noqa: BLE001  (any failure is a 'could not run' row)
        print(f"ERROR {reason(e)}", flush=True)
        return 1
    for s in sets:
        try:
            r = measure_set(key, s, [cl for cl in clips(bench, s) if Path(cl["path"]).exists()], transcribe,
                            Path(bench) / "results.jsonl", vram=vram_mb, base_mb=base_mb)
        except Exception as e:  # noqa: BLE001
            save_result(Path(bench) / "results.jsonl", {"model": key, "set": s, "error": reason(e)})
            continue
        try:  # a saved result stays: a parent that already stopped leaves no stdout (Errno 22 on Windows)
            print(f"{key} {s}: WER {r['errors'] / max(r['ref_words'], 1):.3f}", flush=True)
        except OSError:
            pass
    return 0


# ---------------- the run: every pending model, one child each; the loop retries on the next idle window ----------------

def _spawn(key: str, sets: list[str], bench: Path) -> tuple[int, str]:
    import subprocess
    c = BY_KEY[key]
    py = python_for(c, bench)
    if not Path(py).exists():
        return 1, f"ERROR its Python environment is not set up ({Path(py).parent.parent.name})"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "ECOSCRIBE_BENCH_DIR": str(bench)}
    if c.backend != "faster_whisper":
        env["HF_HOME"] = str(Path(bench) / "hf")  # bench models stay in the bench folder
    try:
        p = subprocess.run([py, __file__, "one", key, *sets, "--bench", str(bench)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=CHILD_TIMEOUT_S, cwd=str(APP), env=env)
    except subprocess.TimeoutExpired:
        return 1, "ERROR took longer than three hours"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


PACKAGES = {"qwen": "qwen_asr", "cohere": "transformers", "nemo": "nemo"}


def is_ready(c: Candidate, bench: Path) -> bool:
    """Its Python and model library are installed (a bench venv may still be installing: the model waits,
    nothing is marked)."""
    venv = VENVS.get(c.backend)
    if venv is None:
        return True
    return Path(python_for(c, bench)).exists() and (Path(bench) / venv / "Lib" / "site-packages" / PACKAGES[c.backend]).is_dir()


def todo(results: dict, sets: list[str], ready) -> list[tuple[str, str]]:
    return [(k, s) for k, s in pending(results, sets) if ready(BY_KEY[k])]


def counts(results: dict, sets: list[str]) -> tuple[int, int]:
    total = [(c.key, s) for c in CANDIDATES for s in sets if c.covers(lang_of(s))]
    return sum(1 for k in total if k in results), len(total)


def write_page(bench: Path, page: Path, state: str = "") -> None:
    import datetime
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import model_check_page
    results, sets = load_results(Path(bench) / "results.jsonl"), available_sets(bench)
    done, total = counts(results, sets)
    failed = sum(1 for c in CANDIDATES for st in sets
                 if c.covers(lang_of(st)) and results.get((c.key, st), {}).get("error"))
    not_ready = {c.key for c in CANDIDATES if not is_ready(c, bench)}
    html = model_check_page.build(summary(results, sets, not_ready), updated=datetime.datetime.now().strftime("%d %b %H:%M"),
                                  done=done - failed, total=total - failed, failed=failed, state=state)
    for target in dict.fromkeys([Path(bench) / "model-check.html", Path(page)]):
        try:  # the bench folder always gets a copy; a page on an unreachable share never stops the run
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_text(html, encoding="utf-8")
            os.replace(tmp, target)
        except OSError as e:
            print(f"page not written to {target}: {e}", flush=True)


def meeting_busy() -> str | None:
    """Why the GPU belongs to the app right now (a call recording, a transcript running or queued), else None."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import release_gate
        ok, why = release_gate.check_no_meeting()
    except Exception as e:  # noqa: BLE001  (can't tell: play safe)
        return f"meeting state unreadable ({type(e).__name__})"
    return None if ok else why


def run_all(bench: Path, page: Path, spawn=_spawn, on_page=None, meeting=meeting_busy, ready=None) -> int:
    """Each candidate with sets still to measure, in its own child; the page is rebuilt after each model.
    Exit 4: someone is using the PC again (the child stopped) or a meeting needs the GPU; nothing is marked."""
    sets = available_sets(bench)
    store_path = Path(bench) / "results.jsonl"
    ready = ready or (lambda c: is_ready(c, bench))
    for c in CANDIDATES:
        mine = [s for k, s in todo(load_results(store_path), sets, ready) if k == c.key]
        if not mine:
            continue
        busy = meeting()
        if busy:
            print(f"not now: {busy}", flush=True)
            return 4
        print(f"{c.key}: {', '.join(mine)}", flush=True)
        rc, out = spawn(c.key, mine, bench)
        if rc == 4:
            return 4
        left = [s for k, s in pending(load_results(store_path), sets) if k == c.key]
        if left:
            why = next((l[6:].strip() for l in reversed(out.splitlines()) if l.startswith("ERROR ")), None)
            why = why or (out.strip().splitlines() or [f"stopped with exit code {rc}"])[-1][:160]
            for s in left:
                save_result(store_path, {"model": c.key, "set": s, "error": why})
        (on_page or (lambda: write_page(bench, page)))()
    return 0


def loop(bench: Path, page: Path, run_once=None, sleep=None, retry_s: float = RETRY_S, max_rounds: int = 2000,
         ready=None, voice_src: Path | None = None) -> int:
    """Not heavy itself: reruns the gated `run` until every model is measured. Each `run` waits for an idle PC
    and stops when input comes back; the next round resumes from results.jsonl."""
    import subprocess
    import time
    sleep = sleep or time.sleep

    def default_run():
        env = {**os.environ, "ECOSCRIBE_IDLE_WAIT": os.environ.get("ECOSCRIBE_IDLE_WAIT", "14400")}
        return subprocess.run([sys.executable, __file__, "run", "--bench", str(bench), "--page", str(page)],
                              cwd=str(APP), env=env).returncode
    run_once = run_once or default_run
    ready = ready or (lambda c: is_ready(c, bench))

    def left():
        return todo(load_results(Path(bench) / "results.jsonl"), available_sets(bench), ready)
    for _ in range(max_rounds):
        try:  # the private voice set joins once there are enough corrected dictations
            prep_voice(voice_src or voice_tests_dir(), bench, min_clips=VOICE_MIN, keep_existing=True)
        except OSError as e:
            print(f"voice set not read: {e}", flush=True)
        write_page(bench, page)
        if not left():
            write_page(bench, page, state="Every model that can run here is measured.")
            return 0
        rc = run_once()
        if not left():
            continue
        print(f"run ended with {rc}; next try in {retry_s:.0f} s", flush=True)
        sleep(retry_s)
    return 1


# ---------------- command line ----------------

def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["prep", "fetch", "run", "loop", "page", "one"])
    ap.add_argument("args", nargs="*", help="one: MODEL SET [SET ...] (used by run)")
    ap.add_argument("--bench", type=Path, default=BENCH)
    ap.add_argument("--page", type=Path, default=BENCH / "model-check.html")
    ap.add_argument("--per-lang", type=int, default=80)
    a = ap.parse_args(argv)
    if a.command == "prep":
        for lang in LANGS:
            print(f"fleurs-{lang}: {prep_fleurs(lang, a.bench, a.per_lang)} clips", flush=True)
        for lang, n in prep_voice(voice_tests_dir(), a.bench).items():
            print(f"voice-{lang}: {n} clips", flush=True)
        return 0
    if a.command == "fetch":
        fetch_all(a.bench)
        write_page(a.bench, a.page)
        return 0
    if a.command == "page":
        write_page(a.bench, a.page)
        return 0
    if a.command == "loop":
        return loop(a.bench, a.page)
    from tests.idle import heavy_run_gate
    # GPU run: idle PC only, stops the moment someone is back; a child only watches, so it stops with its parent
    heavy_run_gate(Path(__file__).name, wait=a.command != "one")
    if a.command == "one":
        rc = one(a.args[0], a.args[1:], a.bench)
        sys.stdout.flush()
        os._exit(rc)  # never destroy a model at exit (runbook §10)
    return run_all(a.bench, a.page)


if __name__ == "__main__":
    sys.exit(main())
