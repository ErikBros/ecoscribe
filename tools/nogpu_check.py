"""Speed without a GPU, checked for each new release (dictado-4w7f.3).

Run by .github/workflows/nogpu-release.yml on a GitHub windows-latest machine (4 CPUs, 16 GB, no GPU), never on
a real PC: it installs over the app there. The installed `Ecoscribe.exe --transcribe <session>` (the file
transcription worker, which needs no background app) transcribes an invented 4.8 s clip twice: the first run
also fetches the speech model and is reported on its own; the second is the time a user without a graphics
card waits for a short file, held to a limit.

    python tools/nogpu_check.py install --setup Ecoscribe-Setup-X.Y.Z.exe --log install.log
    python tools/nogpu_check.py time --clip tests/fixtures/en_fox.wav --limit 30 --out result.json
    python tools/nogpu_check.py notes --tag vX.Y.Z --result result.json
"""
from __future__ import annotations

import argparse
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
SPEED_HEAD = "## Speed without a graphics card"
RUNNER = "a GitHub Windows machine with 4 CPUs, 16 GB of memory and no graphics card"


def refuse_outside_ci() -> None:
    """The script installs Ecoscribe over whatever is there: only on a throwaway GitHub machine."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("nogpu_check runs only on GitHub Actions (it installs Ecoscribe over the one on this PC)")


def installed_exe() -> Path:
    """Where Setup /CURRENTUSER puts the app (packaging/windows/ecoscribe.iss DefaultDirName)."""
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "Ecoscribe" / "Ecoscribe.exe"


def install(setup: Path, log: Path, run=subprocess.run) -> Path:
    """Silent per-user install that starts nothing afterwards (/LAUNCH=0): no background app, only the worker."""
    Path(log).parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER", "/LAUNCH=0", f"/LOG={log}"]
    rc = run(cmd, timeout=900).returncode
    exe = installed_exe()
    if rc != 0:
        sys.exit(f"Setup failed (exit {rc}); see {log}")
    if not exe.exists():
        sys.exit(f"Setup finished but {exe} is not there; see {log}")
    return exe


def tray_running(run=subprocess.run) -> bool:
    """True when an Ecoscribe.exe process (the background app) runs: the timed worker must be on its own."""
    out = run(["tasklist", "/FI", "IMAGENAME eq Ecoscribe.exe", "/NH"], capture_output=True, text=True).stdout or ""
    return "ecoscribe.exe" in out.lower()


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
    try:  # subprocess.run kills the worker when the timeout passes
        rc = run([str(exe), "--transcribe", str(d)], timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        return {"secs": round(clock() - t0, 1), "device": None, "model": None, "text": "",
                "reason": f"the worker was still running after {timeout:g} s (stopped)"}
    secs = round(clock() - t0, 1)
    meta = _read(d, "meta.json")
    text = " ".join(s.get("text", "") for s in _read(d, "transcript.json").get("segments", [])).strip()
    out = {"secs": secs, "device": meta.get("device"), "model": meta.get("model"), "text": text, "reason": None}
    if rc != 0 or meta.get("status") != "done":
        out["reason"] = f"the worker failed (exit {rc}): {meta.get('error') or meta.get('status')}"
    elif not text:
        out["reason"] = "the worker finished with no text"
    return out


def measure(exe: str, clip: Path, root: Path, limit_s: float, lang: str = "en", run=None, clock=None) -> dict:
    """Two runs of the installed worker on `clip`: the first fetches the model, the second is timed."""
    run, clock = run or subprocess.run, clock or time.monotonic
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


def run_url() -> str | None:
    """This GitHub Actions run's page, where its log and the nogpu-logs files are."""
    e = os.environ
    if e.get("GITHUB_RUN_ID") and e.get("GITHUB_REPOSITORY"):
        return f"{e.get('GITHUB_SERVER_URL', 'https://github.com')}/{e['GITHUB_REPOSITORY']}/actions/runs/{e['GITHUB_RUN_ID']}"
    return None


def no_result() -> dict:
    """The result when the check stopped before timing (a failed download or install, or the time step itself failed)."""
    return {"limit_s": None, "clip_s": None, "first_s": None, "transcribe_s": None, "device": None, "model": None,
            "text": "", "ok": False, "reason": "the check stopped before timing (the Setup's download or install, or the timing step, failed; see the run)"}


def speed_section(res: dict) -> str:
    """The release notes' speed section for a measure() result, passed or failed."""
    clip = _s(round(res["clip_s"], 1)) if res.get("clip_s") is not None else "short"
    lines = [SPEED_HEAD, "", f"Checked on {RUNNER}, with this release's installer and nothing else running."]
    if res.get("transcribe_s") is not None:
        device = {"cpu": "the CPU", "cuda": "a graphics card"}.get(res.get("device"), "an unknown device")
        lines.append(f"Transcribing a {clip} clip took **{_s(res['transcribe_s'])}** (limit {_s(res['limit_s'])}), "
                     f"on {device} with {res.get('model') or 'an unknown model'}.")
    if res.get("first_s") is not None:
        lines.append(f"The first run, which also downloads the speech model, took {_s(res['first_s'])}.")
    if not res.get("ok"):
        url = run_url()
        lines += ["", f"**Check failed:** {res.get('reason') or 'no result'}." + (f" Details: {url}" if url else "")]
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a_in = sub.add_parser("install", help="install a Setup silently for this user, start nothing")
    a_in.add_argument("--setup", type=Path, required=True)
    a_in.add_argument("--log", type=Path, required=True)
    a_t = sub.add_parser("time", help="time the installed worker on a clip; exit 1 on a failure or over the limit")
    a_t.add_argument("--exe", default=None, help="default: the per-user install")
    a_t.add_argument("--clip", type=Path, required=True)
    a_t.add_argument("--limit", type=float, default=30)
    a_t.add_argument("--lang", default="en")
    a_t.add_argument("--out", type=Path, required=True)
    a_t.add_argument("--root", type=Path, default=None, help="where the session folders go (default: a temp folder)")
    a_n = sub.add_parser("notes", help="add the result to the notes of a release")
    a_n.add_argument("--tag", required=True)
    a_n.add_argument("--result", type=Path, required=True)
    a_n.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "ErikBros/ecoscribe"))
    a = ap.parse_args(argv)
    refuse_outside_ci()
    if a.cmd == "install":
        print(install(a.setup, a.log))
        return 0
    if a.cmd == "notes":
        if not a.result.exists():  # download, install or the time step failed: the notes still say the check stopped
            print(f"no result at {a.result}: writing that the check stopped before timing", file=sys.stderr)
            return update_notes(a.tag, no_result(), a.repo)
        return update_notes(a.tag, json.loads(a.result.read_text(encoding="utf-8")), a.repo)
    root = a.root or Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "nogpu-sessions"
    tray = tray_running()
    res = measure(a.exe or str(installed_exe()), a.clip, root, a.limit, lang=a.lang)
    res["background_app"] = tray
    if tray and res["ok"]:
        res.update(ok=False, reason="the background app was running: the worker must be timed on its own")
    a.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    section = speed_section(res)
    print(section)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(section + "\n")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
