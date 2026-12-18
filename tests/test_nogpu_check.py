"""tools/nogpu_check.py: speed without a GPU, checked for each new release (dictado-4w7f.3)."""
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


def test_install_is_silent_per_user_and_starts_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    calls = []

    def setup(cmd, **kw):
        calls.append(cmd)
        exe = tmp_path / "Programs" / "Ecoscribe" / "Ecoscribe.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
        return SimpleNamespace(returncode=0)
    exe = ng.install(tmp_path / "Ecoscribe-Setup-1.32.0.exe", tmp_path / "install.log", run=setup)
    assert exe == tmp_path / "Programs" / "Ecoscribe" / "Ecoscribe.exe"
    cmd = calls[0]
    assert cmd[0].endswith("Ecoscribe-Setup-1.32.0.exe")
    for switch in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER", "/LAUNCH=0"):
        assert switch in cmd
    assert f"/LOG={tmp_path / 'install.log'}" in cmd


def test_a_failed_install_stops_the_run(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with pytest.raises(SystemExit) as e:
        ng.install(tmp_path / "Setup.exe", tmp_path / "install.log", run=lambda cmd, **kw: SimpleNamespace(returncode=5))
    assert "exit 5" in str(e.value.code)


def test_background_app_seen_in_the_task_list():
    out = "\r\nEcoscribe.exe                 4242 Console                    1     81,234 K\r\n"
    assert ng.tray_running(run=lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=out))
    none = "INFO: No tasks are running which match the specified criteria.\r\n"
    assert not ng.tray_running(run=lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=none))


def test_time_command_writes_the_result_and_fails_over_the_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    clock = Clock()
    monkeypatch.setattr(ng, "tray_running", lambda: False)
    monkeypatch.setattr(ng.time, "monotonic", clock)
    monkeypatch.setattr(ng.subprocess, "run", FakeWorker(clock, secs=(50.0, 31.0)))
    out = tmp_path / "result.json"
    args = ["time", "--exe", "Ecoscribe.exe", "--clip", str(CLIP), "--limit", "30", "--out", str(out),
            "--root", str(tmp_path / "sessions")]
    assert ng.main(args) == 1
    res = json.loads(out.read_text(encoding="utf-8"))
    assert res["transcribe_s"] == 31.0 and not res["ok"] and res["background_app"] is False
    assert ng.SPEED_HEAD in summary.read_text(encoding="utf-8")
    clock2 = Clock()
    monkeypatch.setattr(ng.time, "monotonic", clock2)
    monkeypatch.setattr(ng.subprocess, "run", FakeWorker(clock2, secs=(50.0, 12.0)))
    assert ng.main(args) == 0


def test_time_fails_when_the_background_app_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    clock = Clock()
    monkeypatch.setattr(ng, "tray_running", lambda: True)
    monkeypatch.setattr(ng.time, "monotonic", clock)
    monkeypatch.setattr(ng.subprocess, "run", FakeWorker(clock, secs=(50.0, 12.0)))
    out = tmp_path / "result.json"
    assert ng.main(["time", "--exe", "E.exe", "--clip", str(CLIP), "--out", str(out),
                    "--root", str(tmp_path / "s")]) == 1
    assert "background app" in json.loads(out.read_text(encoding="utf-8"))["reason"]


WORKFLOW = APP / ".github" / "workflows" / "nogpu-release.yml"


def test_workflow_is_frozen_with_windows_and_runs_only_by_hand():
    """Decision 0009: Windows is frozen at 1.32.0, so no release or pull request starts this Windows run."""
    wf = WORKFLOW.read_text(encoding="utf-8")
    on = wf[wf.index("\non:"):wf.index("\npermissions:")]
    assert "workflow_dispatch:" in on
    assert "release:" not in on and "pull_request:" not in on
    assert "runs-on: windows-latest" in wf


def test_workflow_limit_is_one_named_value():
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert wf.count("NOGPU_LIMIT_S: ") == 1  # set once; 4w7f.5's measured time can tighten it there
    assert "--limit \"$NOGPU_LIMIT_S\"" in wf


def test_workflow_installs_times_and_writes_the_notes():
    wf = WORKFLOW.read_text(encoding="utf-8")
    assert "Ecoscribe-Setup-" in wf
    assert "tools/nogpu_check.py install" in wf
    assert "tools/nogpu_check.py time" in wf and "tests/fixtures/en_fox.wav" in wf
    assert "tools/nogpu_check.py notes" in wf
    notes_step = wf[wf.index("tools/nogpu_check.py notes") - 400:wf.index("tools/nogpu_check.py notes")]
    assert "always()" in notes_step  # a failed or slow run still writes its time into the notes
    assert "contents: write" in wf


def test_a_hung_worker_still_leaves_a_failed_result(tmp_path, monkeypatch):
    """Round 2: a worker still running at its timeout is stopped and reported, so the notes still get a section."""
    import subprocess
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    clock = Clock()
    worker = FakeWorker(clock, secs=(50.0, 0.0))

    def run(cmd, timeout=None, **kw):
        if len(worker.calls) == 1:  # the timed run hangs
            worker.calls.append(cmd)
            clock.t += timeout
            raise subprocess.TimeoutExpired(cmd, timeout)
        return worker(cmd, timeout=timeout, **kw)
    monkeypatch.setattr(ng, "tray_running", lambda: False)
    monkeypatch.setattr(ng.time, "monotonic", clock)
    monkeypatch.setattr(ng.subprocess, "run", run)
    out = tmp_path / "result.json"
    assert ng.main(["time", "--exe", "E.exe", "--clip", str(CLIP), "--limit", "30", "--out", str(out),
                    "--root", str(tmp_path / "s")]) == 1
    res = json.loads(out.read_text(encoding="utf-8"))
    assert not res["ok"] and res["first_s"] == 50.0
    assert "still running after 300 s" in res["reason"] and "stopped" in res["reason"]
    assert "still running after 300 s" in ng.speed_section(res)


def test_no_result_still_writes_a_failed_section_with_the_run_link(tmp_path, monkeypatch):
    """Round 2: a failed download or install leaves no result; the notes still say the check stopped, and where."""
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_SERVER_URL", "https://github.com")
    monkeypatch.setenv("GITHUB_REPOSITORY", "ErikBros/ecoscribe")
    monkeypatch.setenv("GITHUB_RUN_ID", "12345")
    seen = {}

    def fake_update(tag, res, repo, **kw):
        seen.update(tag=tag, res=res, repo=repo)
        return 0
    monkeypatch.setattr(ng, "update_notes", fake_update)
    assert ng.main(["notes", "--tag", "v1.32.0", "--result", str(tmp_path / "missing.json")]) == 0
    res = seen["res"]
    assert seen["tag"] == "v1.32.0" and not res["ok"]
    assert "download or install" in res["reason"]
    assert "see the run" in res["reason"]
    s = ng.speed_section(res)
    assert ng.SPEED_HEAD in s and "**Check failed:**" in s
    assert "https://github.com/ErikBros/ecoscribe/actions/runs/12345" in s


def test_workflow_notes_step_runs_without_a_result_file():
    wf = WORKFLOW.read_text(encoding="utf-8")
    i = wf.index("tools/nogpu_check.py notes")
    step = wf[wf.rindex("- name:", 0, i):i]
    assert "hashFiles" not in step and "always()" in step and "steps.rel.outputs.tag != ''" in step
