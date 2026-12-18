"""dictado-gb25: the window never shows a live meeting from an app that isn't running.

The main app quit while a meeting was saving; meetings.json kept the meeting and the window showed it as live for
45 minutes. The window's API now says when the app is stopped (the same check Home uses: status.json's pid alive and
its state not `stopped`), hides meetings.json's meeting and job then, and marks rows left mid-way as paused."""
import json
from datetime import datetime

import pytest

from ecoscribe import meetings, sessions
from ecoscribe.window import Api

MID_WAY = ("recording", "stopping", "finalizing", "running", "downloading")
NOT_MID_WAY = ("queued", "new", "done", "failed")


@pytest.fixture
def env(tmp_path, monkeypatch):
    root = tmp_path / "transcripts"
    cfg_path = tmp_path / "cfg" / "config.toml"
    cfg_path.parent.mkdir()
    cfg_path.write_text(f'[transcribe]\nroot = "{root.as_posix()}"\n', encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    api = Api(data_dir=data, config_path=cfg_path, copy=lambda t: None, signal_reload=lambda: True,
              send_command=lambda d, cmd, args=None: {"ok": True})
    alive = {"pid": True}
    monkeypatch.setattr("ecoscribe.window._pid_alive", lambda pid: alive["pid"] and pid == 4242)
    return api, root, data, alive


def app_status(data, state="ready"):
    (data / "status.json").write_text(json.dumps({"state": state, "pid": 4242}), encoding="utf-8")


def make(root, title, minute, status):
    d = sessions.create(title, "en", "meeting", root, now=datetime(2026, 10, 5, 14, minute))
    sessions.write_meta(d, status=status, duration_s=60.0)
    return d


def left_mid_way(root, data):
    """meetings.json as the dead app left it: a meeting being saved and a file being transcribed."""
    m = make(root, "Weekly sync", 1, "stopping")
    j = make(root, "Podcast", 2, "running")
    (data / meetings.STATE).write_text(json.dumps({
        "meeting": {"dir": str(m), "status": "stopping", "pid": 999, "lang": "en", "started": 1.0},
        "job": {"dir": str(j), "pid": 998}, "queue": []}), encoding="utf-8")
    return m, j


def test_dead_app_hides_the_meeting_and_job_it_left(env):
    api, root, data, alive = env
    app_status(data)
    left_mid_way(root, data)
    alive["pid"] = False
    st = api.meetings_state()
    assert st["meeting"] is None and st["job"] is None
    assert st["app"] == "stopped" and st["left"] is True
    assert api.list_sessions()["state"] == st


def test_dead_app_with_nothing_left_mid_way(env):
    api, root, data, alive = env
    app_status(data)
    alive["pid"] = False
    (data / meetings.STATE).write_text(json.dumps({"meeting": None, "job": None, "queue": []}), encoding="utf-8")
    st = api.meetings_state()
    assert st["app"] == "stopped" and st["left"] is False and st["meeting"] is None


def test_running_app_shows_the_meeting_and_job_as_before(env):
    api, root, data, _ = env
    app_status(data)
    m, j = left_mid_way(root, data)
    st = api.meetings_state()
    assert st["app"] == "running"
    assert st["meeting"]["name"] == m.name and st["meeting"]["status"] == "stopping"
    assert st["job"]["name"] == j.name
    assert "left" not in st or st["left"] is False


def test_an_app_that_is_quitting_counts_as_stopped(env):
    """status.json says stopped while the pid still lives: the app is on its way out."""
    api, root, data, _ = env
    app_status(data, "stopped")
    left_mid_way(root, data)
    st = api.meetings_state()
    assert st["app"] == "stopped" and st["meeting"] is None and st["job"] is None and st["left"] is True


def test_rows_left_mid_way_are_paused_while_the_app_is_stopped(env):
    api, root, data, alive = env
    app_status(data)
    for i, s in enumerate(MID_WAY + NOT_MID_WAY):
        make(root, s, 10 + i, s)
    alive["pid"] = False
    rows = {r["title"]: r for r in api.list_sessions()["items"]}
    for s in MID_WAY:
        assert rows[s]["paused"] is True and rows[s]["status"] == s  # the status is kept as it is
    for s in NOT_MID_WAY:
        assert "paused" not in rows[s]


def test_no_row_is_paused_while_the_app_runs(env):
    api, root, data, _ = env
    app_status(data)
    for i, s in enumerate(MID_WAY + NOT_MID_WAY):
        make(root, s, 10 + i, s)
    assert not any("paused" in r for r in api.list_sessions()["items"])


@pytest.mark.parametrize("status", MID_WAY)
def test_the_open_meeting_is_paused_too(env, status):
    api, root, data, alive = env
    app_status(data)
    d = make(root, "Open", 3, status)
    alive["pid"] = False
    assert api.get_session(d.name)["session"]["paused"] is True
    assert api.get_live(d.name, 0)["session"]["paused"] is True
    alive["pid"] = True
    assert "paused" not in api.get_session(d.name)["session"]
    assert "paused" not in api.get_live(d.name, 0)["session"]


def test_a_finished_meeting_is_never_paused(env):
    api, root, data, alive = env
    app_status(data)
    d = make(root, "Done", 4, "done")
    alive["pid"] = False
    assert "paused" not in api.get_session(d.name)["session"]
    assert "paused" not in api.get_live(d.name, 0)["session"]


def test_status_json_is_read_once_per_list(env, monkeypatch):
    api, root, data, alive = env
    app_status(data)
    for i in range(5):
        make(root, f"m{i}", 20 + i, "recording")
    alive["pid"] = False
    import ecoscribe.window as w
    reads = []
    real = w.status.read
    monkeypatch.setattr(w.status, "read", lambda p: reads.append(p) or real(p))
    api.list_sessions()
    assert len(reads) == 1


def test_home_still_says_stopped_the_same_way(env):
    api, root, data, alive = env
    app_status(data)
    assert api.get_status()["alive"] is True and api.get_status()["state"] == "ready"
    alive["pid"] = False
    assert api.get_status() == {"state": "stopped", "alive": False, "version": api.get_status()["version"]}


def test_no_status_file_yet_shows_meetings_json_as_it_is(env):
    """The app writes status.json on every start and never removes it, so a folder without one has never run the
    app: there is no dead app to hide a meeting from (and nothing here can say the meeting is stale)."""
    api, root, data, _ = env
    m, _j = left_mid_way(root, data)
    st = api.meetings_state()
    assert st["app"] == "running" and st["meeting"]["name"] == m.name
