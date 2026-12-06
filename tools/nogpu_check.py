"""Every release installed and timed on a PC with no graphics card (dictado-4w7f.3).

Run by .github/workflows/nogpu-release.yml on a GitHub windows-latest machine (4 CPUs, 16 GB, no GPU), never on
a real PC: it installs over the app there. The installed `Ecoscribe.exe --transcribe <session>` (the file
transcription worker, which needs no background app) transcribes an invented 4.8 s clip twice: the first run
also fetches the speech model and is reported on its own; the second is the time a user without a graphics
card waits for a short file, held to a limit.

    python tools/nogpu_check.py time --exe EXE --clip WAV --limit 30 --out result.json
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release import GUIDES_HEAD  # noqa: E402  the notes' closing section; the speed section goes just before it

RUN_TIMEOUT_S = 1800  # the first run downloads the model (about 1.6 GB)
SPEED_HEAD = "## Speed on a PC with no graphics card"
RUNNER = "a GitHub Windows machine with 4 CPUs, 16 GB of memory and no graphics card"


def refuse_outside_ci() -> None:
    """The script installs Ecoscribe over whatever is there: only on a throwaway GitHub machine."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("nogpu_check runs only on GitHub Actions (it installs Ecoscribe over the one on this PC)")


def make_session(root: Path, clip: Path, lang: str) -> Path:
    """A session folder the way the app's import makes one (sessions.create): meta.json plus audio/<clip>."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="nogpu-", dir=root))
    (d / "audio").mkdir()
    shutil.copy2(clip, d / "audio" / Path(clip).name)
    meta = {"title": "No graphics card check", "lang": lang, "source": "import",
            "created": datetime.now().isoformat(timespec="seconds"), "status": "new",
            "duration_s": None, "model": None, "compute_type": None, "slow": False}
    (d / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return d


def _clip_s(clip: Path) -> float:
    with wave.open(str(clip)) as w:
        return round(w.getnframes() / w.getframerate(), 2)


def _read(d: Path, name: str) -> dict:
    try:
        return json.loads((d / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _one_run(exe: str, clip: Path, root: Path, lang: str, run, clock, timeout: float) -> dict:
    d = make_session(root, clip, lang)
    t0 = clock()
    rc = run([str(exe), "--transcribe", str(d)], timeout=timeout).returncode
    secs = round(clock() - t0, 1)
    meta = _read(d, "meta.json")
    text = " ".join(s.get("text", "") for s in _read(d, "transcript.json").get("segments", [])).strip()
    out = {"secs": secs, "device": meta.get("device"), "model": meta.get("model"), "text": text, "reason": None}
    if rc != 0 or meta.get("status") != "done":
        out["reason"] = f"the worker failed (exit {rc}): {meta.get('error') or meta.get('status')}"
    elif not text:
        out["reason"] = "the worker finished with no text"
    return out


def measure(exe: str, clip: Path, root: Path, limit_s: float, lang: str = "en", run=subprocess.run,
            clock=time.monotonic) -> dict:
    """Two runs of the installed worker on `clip`: the first fetches the model, the second is timed."""
    res = {"limit_s": limit_s, "clip_s": _clip_s(clip), "first_s": None, "transcribe_s": None,
           "device": None, "model": None, "text": "", "ok": False, "reason": None}
    first = _one_run(exe, clip, root, lang, run, clock, RUN_TIMEOUT_S)
    res["first_s"] = first["secs"]
    if first["reason"]:
        res.update(device=first["device"], model=first["model"], reason=f"first run: {first['reason']}")
        return res
    timed = _one_run(exe, clip, root, lang, run, clock, max(10 * limit_s, 300))
    res.update(transcribe_s=timed["secs"], device=timed["device"], model=timed["model"], text=timed["text"])
    if timed["reason"]:
        res["reason"] = f"timed run: {timed['reason']}"
    elif timed["secs"] > limit_s:
        res["reason"] = f"transcribing the {res['clip_s']} s clip took {timed['secs']} s, over the {limit_s:g} s limit"
    res["ok"] = res["reason"] is None
    return res


def _s(x) -> str:
    return f"{x:g} s"


def speed_section(res: dict) -> str:
    """The release notes' speed section for a measure() result, passed or failed."""
    clip = _s(round(res["clip_s"], 1))
    lines = [SPEED_HEAD, "", f"Checked on {RUNNER}, with this release's installer and nothing else running."]
    if res.get("transcribe_s") is not None:
        device = {"cpu": "the CPU", "cuda": "a graphics card"}.get(res.get("device"), "an unknown device")
        lines.append(f"Transcribing a {clip} clip took **{_s(res['transcribe_s'])}** (limit {_s(res['limit_s'])}), "
                     f"on {device} with {res.get('model') or 'an unknown model'}.")
    if res.get("first_s") is not None:
        lines.append(f"The first run, which also downloads the speech model, took {_s(res['first_s'])}.")
    if not res.get("ok"):
        lines += ["", f"**Check failed:** {res.get('reason') or 'no result'}."]
    return "\n".join(lines) + "\n"


def with_speed(body: str, section: str) -> str:
    """`body` with `section` in place of an earlier speed section, else just before the guides, else at the end."""
    body = body or ""
    if SPEED_HEAD in body:
        start = body.index(SPEED_HEAD)
        nxt = body.find("\n## ", start + len(SPEED_HEAD))
        rest = body[nxt + 1:] if nxt != -1 else ""
        body = body[:start].rstrip() + ("\n\n" + rest if rest else "")
    body = body.strip()
    if GUIDES_HEAD in body:
        i = body.index(GUIDES_HEAD)
        head = body[:i].rstrip()
        return (head + "\n\n" if head else "") + section.rstrip() + "\n\n" + body[i:].rstrip() + "\n"
    return (body + "\n\n" if body else "") + section.rstrip() + "\n"


def update_notes(tag: str, res: dict, repo: str, run=subprocess.run, tmp: Path | None = None) -> int:
    """Writes the speed section into release `tag`'s notes with gh."""
    view = run(["gh", "release", "view", tag, "--repo", repo, "--json", "body"],
               capture_output=True, text=True, encoding="utf-8")
    if view.returncode != 0:
        print(f"could not read the notes of {tag}", file=sys.stderr)
        return 1
    body = json.loads(view.stdout or "{}").get("body") or ""
    out = Path(tmp or tempfile.gettempdir()) / f"nogpu-notes-{tag}.md"
    out.write_text(with_speed(body, speed_section(res)), encoding="utf-8")
    return run(["gh", "release", "edit", tag, "--repo", repo, "--notes-file", str(out)]).returncode
