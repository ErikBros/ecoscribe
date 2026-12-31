"""Recordings, transcripts, settings and logs are for the user's own account only (private.py, Linux and macOS): new
files from the first moment, in every process of the app; what leaves the app (a download, a program it starts) keeps
the modes the user's other programs give. Real child processes: this test run's own umask stays as it is."""
import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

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
    from ecoscribe import sessions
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
        os.chmod(data / "status.json", 0o644)  # one from before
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
    import time
    for _ in range(100):  # xdg-open is started and left alone: twice, by startfile and by reveal
        got = {n: (tmp_path / f"{n}.txt").read_text().split() if (tmp_path / f"{n}.txt").exists() else [] for n in names}
        if all(got.values()) and len(got.get("xdg-open", [1, 2])) == 2:
            break
        time.sleep(0.05)
    assert {n: set(v) for n, v in got.items()} == {n: {"0022"} for n in names}
