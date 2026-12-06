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


GUIDES = "## Guides for this version\n\nHow Ecoscribe 1.32.0 works, in the guides written for it:\n"
OK = {"limit_s": 30, "clip_s": 4.77, "first_s": 95.0, "transcribe_s": 18.5, "device": "cpu",
      "model": "large-v3-turbo", "text": "The quick brown fox.", "ok": True, "reason": None}


def test_section_names_the_time_the_limit_and_the_first_run():
    s = ng.speed_section(OK)
    assert s.startswith(ng.SPEED_HEAD + "\n")
    assert "18.5 s" in s and "4.8 s" in s and "30 s" in s and "95 s" in s
    assert "large-v3-turbo" in s and "4 CPUs" in s
    assert "\u2014" not in s  # no em dashes in text people read


def test_section_of_a_failed_run_says_why():
    bad = dict(OK, ok=False, transcribe_s=31.2, reason="transcribing the 4.77 s clip took 31.2 s, over the 30 s limit")
    s = ng.speed_section(bad)
    assert "31.2 s" in s and "over the 30 s limit" in s
    first = dict(OK, ok=False, transcribe_s=None, reason="first run: the worker failed (exit 1): boom")
    assert "boom" in ng.speed_section(first)


def test_section_goes_just_before_the_guides():
    body = "## What's new\n\n- Something.\n\n" + GUIDES
    out = ng.with_speed(body, ng.speed_section(OK))
    assert out.index("## What's new") < out.index(ng.SPEED_HEAD) < out.index("## Guides for this version")
    assert out.rstrip().endswith(GUIDES.rstrip())


def test_a_second_run_replaces_the_section():
    body = "## What's new\n\n- Something.\n\n" + GUIDES
    once = ng.with_speed(body, ng.speed_section(OK))
    twice = ng.with_speed(once, ng.speed_section(dict(OK, transcribe_s=20.1)))
    assert twice.count(ng.SPEED_HEAD) == 1 and "20.1 s" in twice and "18.5 s" not in twice
    assert twice.index(ng.SPEED_HEAD) < twice.index("## Guides for this version")


def test_notes_without_guides_get_the_section_at_the_end():
    out = ng.with_speed("## What's new\n\n- Something.\n", ng.speed_section(OK))
    assert out.startswith("## What's new") and out.rstrip().endswith(ng.speed_section(OK).rstrip())
    assert ng.with_speed("", ng.speed_section(OK)).startswith(ng.SPEED_HEAD)


def test_notes_edits_the_release_through_gh(tmp_path):
    calls = []

    def gh(cmd, **kw):
        calls.append(cmd)
        if cmd[:3] == ["gh", "release", "view"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps({"body": "## What's new\n\n" + GUIDES}))
        notes = Path(cmd[cmd.index("--notes-file") + 1]).read_text(encoding="utf-8")
        calls.append(notes)
        return SimpleNamespace(returncode=0, stdout="")
    assert ng.update_notes("v1.32.0", OK, "ErikBros/ecoscribe", run=gh, tmp=tmp_path) == 0
    assert calls[0][:4] == ["gh", "release", "view", "v1.32.0"] and "ErikBros/ecoscribe" in calls[0]
    assert calls[1][:4] == ["gh", "release", "edit", "v1.32.0"]
    assert ng.SPEED_HEAD in calls[2] and calls[2].rstrip().endswith(GUIDES.rstrip())
