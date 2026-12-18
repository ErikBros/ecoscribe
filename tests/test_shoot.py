"""tools/shoot.py picks the headless browser for the OS it runs on (dictado-9nm8): Chrome's Flatpak on Linux."""
import importlib.util
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
spec = importlib.util.spec_from_file_location("shoot", REPO / "tools" / "shoot.py")
shoot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shoot)


def test_linux_runs_the_chrome_flatpak_with_every_folder_it_needs(tmp_path):
    web, out, profile = tmp_path / "web", tmp_path / "shots" / "a.png", tmp_path / "profile"
    cmd = shoot.shot_cmd(web, "page=inicio", out, (1470, 900), 1.0, profile, plat="linux")
    i = cmd.index("com.google.Chrome")
    assert cmd[:2] == ["flatpak", "run"]
    # the Flatpak only sees folders it is given: the web folder (read only), the output's and the profile's
    assert set(cmd[2:i]) == {f"--filesystem={web}:ro", f"--filesystem={out.parent}", f"--filesystem={profile}"}
    args = cmd[i + 1:]
    assert "--headless=new" in args and "--disable-gpu" in args and f"--user-data-dir={profile}" in args
    assert f"--screenshot={out}" in args and "--window-size=1470,900" in args
    assert args[-1] == f"{(web / 'index.html').as_uri()}?demo=1&page=inicio"


def test_windows_keeps_edge(tmp_path):
    cmd = shoot.shot_cmd(tmp_path, "page=inicio", tmp_path / "a.png", (980, 690), 1.0, tmp_path / "p", plat="win32")
    assert cmd[0] == shoot.EDGE and "flatpak" not in cmd and not any(a.startswith("--user-data-dir") for a in cmd)


def test_each_shot_gets_its_own_profile(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(shoot.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    monkeypatch.setattr(shoot.sys, "platform", "linux")
    for name in ("a", "b"):
        assert shoot.shot(tmp_path, "page=inicio", tmp_path / f"{name}.png") == tmp_path / f"{name}.png"
    profiles = [next(a for a in cmd if a.startswith("--user-data-dir=")) for cmd in seen]
    assert len(set(profiles)) == 2  # before_after.py shoots four at once; Chrome refuses a profile already open
