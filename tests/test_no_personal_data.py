"""No personal data in the repo: nothing the user dictated or said in a recorded meeting may appear
in a file here or in an unpushed commit message (the repo is public; tickets live in a private store, never here).

Runs where a real dictation history or meeting transcripts exist (the developer's computer) and checks
every 6-word piece of them against the working tree. Short meeting lines are checked joined, the way
they read in an export (dictado-ay2: lines of a real call once went into a test). The scripted sentences of the test recordings
(tools/make_fixtures.py, tests/fixtures) are allowed: test runs dictate them. In CI there is no
history, so it skips.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from ecoscribe import paths

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("privacy_guard", REPO / "tools" / "privacy_guard.py")
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".ruff_cache", ".pytest_cache", "shots", "embeddeddolt", "dolt"}  # the tracker DB is local, never in git
TEXT_EXT = {".py", ".md", ".js", ".mjs", ".html", ".css", ".json", ".jsonl", ".toml", ".yml", ".yaml", ".txt",
            ".iss", ".spec", ".sh", ".swift", ".srt", ""}
N = 6  # words per piece: long enough to be the user's own, short enough to catch a quote


def _norm(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _pieces(text: str) -> set[str]:
    w = re.findall(r"\w+", text.lower())
    return {" ".join(w[i:i + N]) for i in range(0, max(0, len(w) - N + 1))}


def _history() -> list[str]:
    d = Path(os.environ.get("ECOSCRIBE_PERSONAL_DIR") or paths.data_dir())
    texts = []
    for f in [d / "history.jsonl", *d.glob("history*.bak")]:
        try:
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    texts.append(str(json.loads(line).get("text", "")))
                except ValueError:
                    pass
        except OSError:
            pass
    return [t for t in texts if t.strip()]


def _transcripts() -> list[str]:
    """Meeting and file transcripts, one text per recording (lines joined: a test may quote a turn)."""
    d = Path(os.environ.get("ECOSCRIBE_PERSONAL_DIR") or paths.data_dir()) / "transcripts"
    out = []
    for f in d.glob("*/transcript.json"):
        try:
            segs = json.loads(f.read_text(encoding="utf-8")).get("segments", [])
            out.append(" ".join(str(x.get("text", "")) for x in segs))
        except (OSError, ValueError, AttributeError):
            pass
    return [t for t in out if t.strip()]


def _files():
    """What could be committed: tracked + untracked files git doesn't ignore (build output holds
    third-party libraries whose comments share common phrases). Every file when git can't say."""
    try:
        r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=REPO, capture_output=True,
                           timeout=20)
        if r.returncode == 0:
            for rel in r.stdout.decode("utf-8", "ignore").split("\0"):
                if rel and not SKIP_DIRS & set(Path(rel).parts):
                    yield REPO / rel
            return
    except (OSError, subprocess.SubprocessError):
        pass
    for root, dirs, files in os.walk(REPO):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
        for name in files:
            yield Path(root) / name


def _repo_text() -> str:
    out = []
    for p in _files():
        if p.is_file() and p.suffix.lower() in TEXT_EXT and p.stat().st_size < 5_000_000:
            try:
                out.append(p.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                pass
    try:  # commits not on GitHub yet (their messages); git may not read a WSL folder from Windows
        log = subprocess.run(["git", "log", "@{upstream}..HEAD", "--format=%B"], cwd=REPO, capture_output=True,
                             text=True, encoding="utf-8", errors="ignore", timeout=20)
        if log.returncode == 0:
            out.append(log.stdout)
    except (OSError, subprocess.SubprocessError):
        pass
    return _norm("\n".join(out))


def _leaks(texts: list[str], repo: str, allowed: set[str]) -> list[str]:
    """Pieces of the user's own text that are in the repo. Whisper's stock inventions on silence (the list in
    ecoscribe/text.py) are public phrases, nobody's speech: the same exception the privacy guard makes (dictado-2vu2)."""
    mine = set().union(*(_pieces(t) for t in texts)) - allowed
    # the repo's own pieces as a set: one substring search per piece took about an hour on a full history
    return sorted(p for p in mine & _pieces(repo) if not guard.is_invention_run(p))


def test_stock_inventions_on_silence_are_not_a_leak_but_real_speech_still_is():
    said = "Gracias. Gracias. Gracias por ver el video. Then the purple walrus ordered seven lemon cakes."
    repo = _norm('said = "Gracias. Gracias. Gracias por ver el video." and nothing else')
    assert _leaks([said], repo, set()) == []
    assert _leaks([said], repo + " the purple walrus ordered seven lemon cakes", set()) == [
        "purple walrus ordered seven lemon cakes", "the purple walrus ordered seven lemon"]


def test_no_dictation_or_meeting_text_in_the_repo():
    texts = _history() + _transcripts()
    if not texts:
        pytest.skip("no dictation history or transcripts on this computer (CI): nothing to compare")
    allowed = set()
    for f in [REPO / "tools" / "make_fixtures.py", *(REPO / "tests" / "fixtures").glob("*.txt")]:
        allowed |= _pieces(f.read_text(encoding="utf-8", errors="ignore"))
    leaked = _leaks(texts, _repo_text(), allowed)
    assert not leaked, f"{len(leaked)} piece(s) of real dictations or meetings are in the repo (first: {leaked[0]!r}): remove them"
