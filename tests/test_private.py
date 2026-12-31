"""Recordings, transcripts, settings and logs are for the user's own account only (private.py, Linux and macOS): new
files from the first moment, in every process of the app; what leaves the app (a download, a program it starts) keeps
the modes the user's other programs give. Real child processes: this test run's own umask stays as it is."""
import hashlib
import json
import os
import stat
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from ecoscribe import private, sessions

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Windows frozen (decision 0009)")
APP = Path(__file__).resolve().parent.parent


def mode(p) -> int:
    return stat.S_IMODE(os.lstat(p).st_mode)


def open_to_others(folder: Path) -> list[str]:
    """Everything under `folder`, itself too, that somebody else could look into."""
    return sorted(f"{mode(p):o} {p.relative_to(folder)}" for p in [folder, *folder.rglob("*")]
                  if not p.is_symlink() and mode(p) & 0o077)


@pytest.fixture
def box(tmp_path):
    """Runs Python or the app itself as the desktop would: umask 022, its own folders."""
    env = {k: v for k, v in os.environ.items() if k not in ("ECOSCRIBE_UMASK", "ECOSCRIBE_DATA_DIR")}
    data = tmp_path / "share" / "ecoscribe"
    env.update(ECOSCRIBE_DATA_DIR=str(data), XDG_CONFIG_HOME=str(tmp_path / "conf"), PYTHONPATH=str(APP),
               ECOSCRIBE_DOWNLOADS=str(tmp_path / "Downloads"), T=str(tmp_path))

    def run(*args, code=None, umask=0o022, **kw):
        cmd = [sys.executable, "-c", textwrap.dedent(code)] if code else [sys.executable, "-m", "ecoscribe", *args]
        r = subprocess.run(cmd, cwd=APP, env=env, umask=umask, capture_output=True, timeout=60, **kw)
        return r
    run.data, run.env = data, env
    return run


def test_every_process_starts_private_before_it_touches_a_file(box):
    r = box(code="""
        import os
        from ecoscribe import __main__ as m, paths
        paths.migrate_all = lambda: print(oct(os.umask(0o077)), flush=True) or []
        m.main(["--signature-check"])
    """)
    assert r.stdout.decode().split()[0] == "0o77", r.stderr.decode()[-800:]


def test_a_real_run_of_the_server_makes_only_private_files(box, tmp_path):
    root = tmp_path / "calls"
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "search_meetings", "arguments": {"text": "tulips"}}}]
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'[transcribe]\nroot = "{root.as_posix()}"\n', encoding="utf-8")
    r = box("--mcp", "--config", str(cfg), input="".join(json.dumps(m) + "\n" for m in msgs).encode())
    assert (box.data / "mcp.log").exists(), r.stderr.decode()[-800:]
    assert open_to_others(box.data) == [] and mode(box.data) == 0o700 and mode(box.data / "mcp.log") == 0o600
    assert open_to_others(root) == [] and (root / ".search.sqlite").exists()


def test_a_real_worker_makes_only_private_files(box, tmp_path):
    d = sessions.create("Garden plans", "en", "import", tmp_path / "calls")
    r = box("--transcribe", str(d))  # no audio in it: it says so in meta.json and its log
    assert (d / "worker.log").exists(), r.stderr.decode()[-800:]
    assert mode(d / "worker.log") == 0o600 and mode(d / "meta.json") == 0o600


def test_a_new_meeting_an_import_and_a_crash_report(box, tmp_path):
    song = tmp_path / "talk.m4a"
    song.write_bytes(b"sound")
    song.chmod(0o644)
    os.utime(song, (1000, 1000))
    r = box(code="""
        import os
        from pathlib import Path
        from ecoscribe import crash, private, sessions, status
        private.start()
        T, data = Path(os.environ["T"]), Path(os.environ["ECOSCRIBE_DATA_DIR"])
        root = data / "transcripts"
        sessions.write_meta(sessions.create("Garden plans", "en", "meeting", root), status="done")
        d = sessions.import_file(T / "talk.m4a", "en", root)
        assert (d / "audio" / "talk.m4a").read_bytes() == b"sound" and (d / "audio" / "talk.m4a").stat().st_mtime == 1000
        status.write(data / "status.json", state="ready")
        os.chmod(data / "status.json", 0o644)  # with the modes ordinary programs give
        (data / "ecoscribe.log").write_text("INFO x")
        crash.make_report(data, 9, 1, data / "ecoscribe.log")
        os.chmod(data / "status.json", 0o600)
    """)
    assert r.returncode == 0, r.stderr.decode()[-800:]
    assert open_to_others(box.data) == [] and len(list(box.data.rglob("*"))) > 12
    assert mode(song) == 0o644  # the user's own file stays as it was


EXPORT = """
    import json, os
    from pathlib import Path
    from ecoscribe import private, sessions
    private.start()
    from ecoscribe.window import Api
    T, data = Path(os.environ["T"]), Path(os.environ["ECOSCRIBE_DATA_DIR"])
    d = sessions.create("Garden plans", "en", "meeting", data / "transcripts")
    (d / "transcript.json").write_text(json.dumps({"segments": [{"t0": 0, "t1": 1, "text": "Hi", "speaker": "Me"}]}))
    print(Api(data_dir=data, config_path=T / "config.toml", signal_reload=lambda: True).save_export(d.name, "md")["path"])
"""


@pytest.mark.parametrize("umask,file,folder", [(0o022, 0o644, 0o755), (0o027, 0o640, 0o750), (0o077, 0o600, 0o700)])
def test_a_download_gets_the_users_usual_modes(box, tmp_path, umask, file, folder):
    r = box(code=EXPORT, umask=umask)
    out = Path(r.stdout.decode().strip().splitlines()[-1]) if r.returncode == 0 else pytest.fail(r.stderr.decode()[-800:])
    assert mode(out) == file and mode(out.parent) == folder and out.parent == tmp_path / "Downloads"
    assert open_to_others(box.data) == []


def test_a_window_the_app_opened_still_knows_the_users_modes(box, tmp_path):
    """The window is a child of the background app, which is private already: it must not take that for the user's."""
    r = box(code=f"""
        import subprocess, sys
        from ecoscribe import private
        private.start()
        sys.exit(subprocess.run([sys.executable, "-c", {textwrap.dedent(EXPORT)!r}]).returncode)
    """)
    assert r.returncode == 0, r.stderr.decode()[-800:]
    out = Path(r.stdout.decode().strip().splitlines()[-1])
    assert mode(out) == 0o644 and open_to_others(box.data) == []


def test_other_programs_start_with_the_users_modes(box, tmp_path):
    """A browser, Claude Code, the installer, the after-transcript command: their files are theirs."""
    bins = tmp_path / "bin"
    bins.mkdir()
    for name in ("xdg-open", "pkexec", "gdbus"):
        (bins / name).write_text(f'#!/bin/sh\numask >> "$T/{name}.txt"\n[ {name} != gdbus ]\n', encoding="utf-8")
        (bins / name).chmod(0o755)
    box.env["PATH"] = f"{bins}:{box.env['PATH']}"
    r = box(code="""
        import os, sys
        from pathlib import Path
        from ecoscribe import after_hook, claude_cli, private, selfupdate
        private.start()
        T = Path(os.environ["T"])
        sh = lambda n: ["/bin/sh", "-c", f'umask >> "$T/{n}.txt"']
        after_hook.launch(sh("after"), T).wait(10)
        selfupdate._popen(sh("installer")).wait(10)
        try:
            claude_cli.ask("x", "y", command=sh("claude"))
        except claude_cli.ClaudeError:
            pass
        if sys.platform.startswith("linux"):
            from ecoscribe.platform.linux import access, desktop
            desktop.startfile("x")
            desktop.reveal(str(T))
            access.fix("someone")
    """)
    assert r.returncode == 0, r.stderr.decode()[-800:]
    names = ["after", "installer", "claude"] + (["xdg-open", "pkexec"] if sys.platform.startswith("linux") else [])
    for _ in range(100):  # xdg-open is started and left alone: twice, by startfile and by reveal
        got = {n: (tmp_path / f"{n}.txt").read_text().split() if (tmp_path / f"{n}.txt").exists() else [] for n in names}
        if all(got.values()) and len(got.get("xdg-open", [1, 2])) == 2:
            break
        time.sleep(0.05)
    assert {n: set(v) for n, v in got.items()} == {n: {"0022"} for n in names}


# --- what is already there gets the same modes when the app starts (private.tighten) ---


@pytest.fixture
def loose():
    """This test run makes files as an ordinary program does, whatever ran before it."""
    old = os.umask(0o022)
    yield
    os.umask(old)


def state(folder: Path) -> dict:
    """Every entry with its kind, content and time: all that must stay the same."""
    return {str(p.relative_to(folder)): ("link", os.readlink(p)) if p.is_symlink() else
            ("dir",) if p.is_dir() else (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in folder.rglob("*")}


def a_session(root: Path, title: str) -> Path:
    d = sessions.create(title, "en", "meeting", root)
    sessions.write_meta(d, status="done")
    (d / "audio" / "me.flac").write_bytes(b"sound " + title.encode())
    (d / "transcript.md").write_text(f"# {title}", encoding="utf-8")
    os.utime(d / "audio" / "me.flac", (1000, 1000))
    return d


@pytest.fixture
def old_data(tmp_path, loose):
    """An invented data folder with the modes ordinary programs give."""
    data = tmp_path / "share" / "ecoscribe"
    for t in ("Garden plans", "Bird count"):
        a_session(data / "transcripts", t)
    for f in ("history.jsonl", "ecoscribe.log", "crashes/2026-01-01_101010/report.md", "transcripts/.search.sqlite",
              "app/ecoscribe", "models/turbo/model.bin", "runtime/1/lib.so"):
        (data / f).parent.mkdir(parents=True, exist_ok=True)
        (data / f).write_text(f, encoding="utf-8")
    (data / "history.jsonl").chmod(0o755)
    return data


def test_files_already_there_get_the_same_modes_and_nothing_else_changes(old_data):
    before = state(old_data)
    assert len(open_to_others(old_data)) > 20
    done = private.tighten(old_data, old_data / "transcripts")
    assert done["failed"] == 0 and done["changed"] > 15
    assert state(old_data) == before  # the same list, contents and times
    left = [x.split(" ", 1)[1] for x in open_to_others(old_data)]
    assert left and all(x.split("/")[0] in ("app", "models", "runtime") for x in left)  # programs and models: as they were
    assert mode(old_data) == 0o700 and mode(old_data / "history.jsonl") == 0o700  # the user's own bits stay
    assert mode(old_data / "ecoscribe.log") == 0o600
    assert private.tighten(old_data, old_data / "transcripts") == {"changed": 0, "failed": 0}


def test_links_are_never_followed(old_data, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "notes.txt").write_text("mine")
    (old_data / "to-folder").symlink_to(outside)
    (old_data / "to-file").symlink_to(outside / "notes.txt")
    (old_data / "transcripts" / "2026-01-01_1010_linked").symlink_to(outside)
    (outside / "meta.json").write_text(json.dumps({"created": "2026-01-01", "status": "done"}))
    private.tighten(old_data, old_data / "transcripts")
    assert mode(outside) == 0o755 and mode(outside / "notes.txt") == 0o644 and mode(outside / "meta.json") == 0o644


@pytest.mark.parametrize("linked", [False, True])
def test_a_picked_recordings_folder_keeps_everything_that_is_not_ours(old_data, tmp_path, linked):
    picked = tmp_path / "Documents"
    ours = a_session(picked, "Tulip talk")
    (picked / ".search.sqlite").write_text("index")
    (picked / "letter.txt").write_text("mine")
    for name, meta in (("photos", None), ("project", {"name": "a website"}), ("list", []), ("broken", "{")):
        (picked / name).mkdir()
        (picked / name / "a.txt").write_text("mine")
        if meta is not None:
            (picked / name / "meta.json").write_text(meta if isinstance(meta, str) else json.dumps(meta))
    root = picked
    if linked:  # transcripts moved to a bigger drive, a link left in the data folder
        root = old_data / "elsewhere"
        root.symlink_to(picked)
    before = state(picked)
    assert private.tighten(old_data, root)["failed"] == 0
    assert open_to_others(ours) == [] and mode(picked / ".search.sqlite") == 0o600 and state(picked) == before
    assert mode(picked) == 0o755 and mode(picked / "letter.txt") == 0o644
    for name in ("photos", "project", "list", "broken"):
        assert mode(picked / name) == 0o755 and mode(picked / name / "a.txt") == 0o644, name


def test_the_home_folder_and_above_are_never_touched(tmp_path, loose, monkeypatch):
    home = tmp_path / "home" / "someone"
    home.mkdir(parents=True)
    (home / "letter.txt").write_text("mine")
    (tmp_path / "link").symlink_to(tmp_path / "home")  # /home is a link on some systems
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "link" / "someone")
    for data in (home, home.parent, tmp_path / "link" / "someone", tmp_path / "link"):
        assert private.tighten(data, data / "transcripts", data / "config.toml") == {"changed": 0, "failed": 0}, data
    monkeypatch.setattr(os, "chmod", lambda *a, **k: pytest.fail("chmod under /"))
    monkeypatch.setattr(os, "scandir", lambda *a: pytest.fail("looked under /"))
    assert private.tighten(Path("/"), tmp_path / "none") == {"changed": 0, "failed": 0}
    assert mode(home) == 0o755 and mode(home / "letter.txt") == 0o644


def test_a_file_that_goes_or_refuses_does_not_stop_the_rest(old_data, monkeypatch):
    real, gone, stuck = os.chmod, old_data / "history.jsonl", old_data / "transcripts"

    def chmod(p, m, **k):
        if Path(p) == gone:
            raise FileNotFoundError(p)
        if Path(p) == stuck:
            raise PermissionError(p)
        real(p, m, **k)
    monkeypatch.setattr(os, "chmod", chmod)
    assert private.tighten(old_data, old_data / "transcripts")["failed"] == 1
    assert mode(old_data / "ecoscribe.log") == 0o600
    assert all(open_to_others(d) == [] for d in (old_data / "transcripts").iterdir() if d.is_dir())


def test_a_recording_goes_on_while_it_runs(old_data):
    d = a_session(old_data / "transcripts", "Live now")
    stop, errors, n = threading.Event(), [], [0]

    def write():
        try:
            with open(d / "audio" / "them.flac", "ab") as out:
                while not stop.is_set() or n[0] < 50:
                    out.write(b"0123456789")
                    sessions.write_meta(d, status="recording", n=n[0])  # a temporary file, then a replace
                    n[0] += 1
        except Exception as e:
            errors.append(e)
    t = threading.Thread(target=write)
    t.start()
    done = [private.tighten(old_data, old_data / "transcripts") for _ in range(20)]
    stop.set()
    t.join(20)
    assert not errors and not any(x["failed"] for x in done)
    assert (d / "audio" / "them.flac").stat().st_size == 10 * n[0] and sessions.read_meta(d)["n"] == n[0] - 1


def test_at_the_start_it_runs_in_the_background_and_logs_only_counts(old_data, tmp_path, caplog):
    cfg = tmp_path / "conf" / "ecoscribe" / "config.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("[ui]\n")
    with caplog.at_level("INFO"):
        t = private.tighten_later(old_data, old_data / "transcripts", cfg)
        t.join(20)
    assert mode(cfg.parent) == 0o700 and mode(cfg.parent.parent) == 0o755  # the settings folder, not the one above it
    assert t.daemon and mode(cfg) == 0o600 and mode(old_data / "ecoscribe.log") == 0o600
    assert len(caplog.records) == 1 and "garden" not in caplog.text and str(tmp_path) not in caplog.text


@pytest.mark.parametrize("args,private_after", [([], True), (["--test"], False)])
def test_the_background_app_does_it_at_its_start(box, old_data, args, private_after):
    """The app's own start up to its first screen object, in a process of its own: no window, no desktop, no signal."""
    r = box(code=f"""
        import sys, threading
        from unittest.mock import MagicMock
        here = "linux" if sys.platform.startswith("linux") else "macos"
        for name in ("audio", "deliver", f"platform.{{here}}.keyhook", f"platform.{{here}}.shell"):
            sys.modules["ecoscribe." + name] = MagicMock()  # the screen, keyboard and sound parts: not in every test run
        from ecoscribe import __main__ as m, crash, meetui, private, winutil
        class Stop(Exception): pass
        def stop(cfg):  # the step right after it
            [t.join(20) for t in threading.enumerate() if t.name == "ecoscribe-private"]
            raise Stop
        crash.enable = lambda *a: None
        winutil.single_instance = lambda name: True
        meetui.use_langs = stop
        try:
            m.main(["--no-tray", *{args!r}])
        except Stop:
            print("reached")
    """)
    assert r.stdout.decode().split()[-1:] == ["reached"], r.stderr.decode()[-800:]
    assert (open_to_others(old_data / "transcripts") == []) is private_after
