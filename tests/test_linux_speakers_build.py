"""The Linux speaker add-on's build script (dictado-dbae.12): the name the docs give and the folder the app reads."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def load():
    spec = importlib.util.spec_from_file_location("bsl", ROOT / "packaging" / "speakers" / "build_speakers_linux.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_tarball_name_matches_the_guide():
    b = load()
    assert b.tarball_name("1.2.0") == "Ecoscribe-Speakers-1.2.0-linux-x86_64.tar.xz"
    assert "Ecoscribe-Speakers-*-linux-x86_64.tar.xz" in (ROOT / "docs" / "linux.md").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="a POSIX shell script")
def test_install_sh_puts_it_where_the_app_looks(tmp_path):
    from ecoscribe.platform.linux import speakers
    b = load()
    stage = tmp_path / "stage"
    (stage / "EcoscribeSpeakers").mkdir(parents=True)
    (stage / "EcoscribeSpeakers" / "EcoscribeSpeakers").write_text("#!/bin/sh\n")
    (stage / "install.sh").write_text(b.INSTALL_SH)
    env = {"HOME": str(tmp_path / "home"), "XDG_DATA_HOME": str(tmp_path / "data"), "PATH": "/usr/bin:/bin"}
    subprocess.run(["sh", str(stage / "install.sh")], check=True, env=env, capture_output=True)
    subprocess.run(["sh", str(stage / "install.sh")], check=True, env=env, capture_output=True)  # again: replaces it
    assert speakers.addon_dir(env) == tmp_path / "data" / "ecoscribe-speakers"
    assert (speakers.addon_dir(env) / "EcoscribeSpeakers").is_file()
    assert not (tmp_path / "data" / "ecoscribe-speakers.new").exists()
