"""The installed app runs from the home folder, never from the folder it was started in (dictado-531s).

On Linux the app was once started from a temporary folder that was deleted hours later: every engine worker
then inherited a working folder that no longer existed, and the speech library died at load ("Intel oneMKL FATAL
ERROR: Cannot load libctranslate2"), so no dictation came out.
"""
from __future__ import annotations

import os
import sys
from argparse import Namespace
from pathlib import Path

import pytest

from ecoscribe.__main__ import settle_cwd


def test_settle_cwd_moves_to_home_and_keeps_path_arguments(tmp_path, monkeypatch):
    start = tmp_path / "start"
    home = tmp_path / "home"
    start.mkdir()
    home.mkdir()
    monkeypatch.chdir(start)
    args = Namespace(config="cfg.toml", log=None, out="res.json", transcribe="sess", test_audio=None,
                     selftest=None, meeting=None, speakers=None, summarize=None, after_crash=None)
    settle_cwd(args, home=home)
    assert Path(os.getcwd()) == home
    assert args.config == str(start / "cfg.toml")
    assert args.out == str(start / "res.json")
    assert args.transcribe == str(start / "sess")
    assert args.log is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can't delete a folder a process stands in")
def test_settle_cwd_survives_a_deleted_start_folder(tmp_path, monkeypatch):
    gone = tmp_path / "gone"
    home = tmp_path / "home"
    gone.mkdir()
    home.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    args = Namespace(config=str(home / "abs.toml"), log=None)
    settle_cwd(args, home=home)
    assert Path(os.getcwd()) == home
    assert args.config == str(home / "abs.toml")


def test_engine_worker_starts_in_home_when_installed(monkeypatch):
    import subprocess
    import sys

    from ecoscribe import engine_proc
    seen = {}

    def fake_popen(argv, **kw):
        seen.update(kw)
        return object()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    engine_proc.spawn_worker()
    assert seen["cwd"] == str(Path.home())
