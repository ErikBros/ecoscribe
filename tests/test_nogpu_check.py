"""tools/nogpu_check.py: every release installed and timed on a PC with no graphics card (dictado-4w7f.3)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP / "tools"))
import nogpu_check as ng  # noqa: E402

CLIP = APP / "tests" / "fixtures" / "en_fox.wav"


class FakeWorker:
    """Stands in for `Ecoscribe.exe --transcribe DIR`: writes what the real worker writes, takes `secs` per run."""

    def __init__(self, clock, secs=(40.0, 12.0), rc=0, text="The quick brown fox.", device="cpu"):
        self.clock, self.secs, self.rc, self.text, self.device = clock, list(secs), rc, text, device
        self.calls = []

    def __call__(self, cmd, timeout=None, **kw):
        self.calls.append(cmd)
        d = Path(cmd[-1])
        self.clock.t += self.secs.pop(0)
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        if self.rc == 0:
            meta.update(status="done", device=self.device, model="large-v3-turbo", compute_type="int8")
            segs = [{"t0": 0.0, "t1": 3.8, "text": self.text, "speaker": None}] if self.text else []
            (d / "transcript.json").write_text(json.dumps({"segments": segs}), encoding="utf-8")
        else:
            meta.update(status="failed", error="RuntimeError: no way to load large-v3-turbo")
        (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        return SimpleNamespace(returncode=self.rc)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_session_folder_has_the_clip_and_a_new_meta(tmp_path):
    d = ng.make_session(tmp_path, CLIP, "en")
    assert (d / "audio" / "en_fox.wav").read_bytes() == CLIP.read_bytes()
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    assert meta["lang"] == "en" and meta["status"] == "new" and meta["source"] == "import"


def test_second_run_is_the_timed_one(tmp_path):
    clock = Clock()
    worker = FakeWorker(clock, secs=(95.0, 18.5))
    r = ng.measure("C:/x/Ecoscribe.exe", CLIP, tmp_path, 30, run=worker, clock=clock)
    assert worker.calls[0][:2] == ["C:/x/Ecoscribe.exe", "--transcribe"]
    assert len(worker.calls) == 2 and worker.calls[0][-1] != worker.calls[1][-1]  # a fresh session each run
    assert r["first_s"] == 95.0 and r["transcribe_s"] == 18.5
    assert r["ok"] and r["reason"] is None
    assert (r["device"], r["model"], r["text"]) == ("cpu", "large-v3-turbo", "The quick brown fox.")
    assert r["limit_s"] == 30 and r["clip_s"] == pytest.approx(4.77, abs=0.01)


def test_over_the_limit_fails(tmp_path):
    clock = Clock()
    r = ng.measure("Ecoscribe.exe", CLIP, tmp_path, 30, run=FakeWorker(clock, secs=(60.0, 31.2)), clock=clock)
    assert not r["ok"] and "31.2 s" in r["reason"] and "30 s" in r["reason"]


def test_a_failed_worker_fails_and_says_why(tmp_path):
    clock = Clock()
    r = ng.measure("Ecoscribe.exe", CLIP, tmp_path, 30, run=FakeWorker(clock, rc=1), clock=clock)
    assert not r["ok"] and "no way to load" in r["reason"]
    assert r["transcribe_s"] is None  # the timed run never happens after a failed first run


def test_empty_transcript_fails(tmp_path):
    clock = Clock()
    r = ng.measure("Ecoscribe.exe", CLIP, tmp_path, 30, run=FakeWorker(clock, text=""), clock=clock)
    assert not r["ok"] and "no text" in r["reason"]


def test_runs_only_on_github_actions(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(SystemExit) as e:
        ng.refuse_outside_ci()
    assert "GitHub" in str(e.value.code)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    ng.refuse_outside_ci()
