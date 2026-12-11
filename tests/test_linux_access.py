"""Setup's keyboard-access step on Linux (dictado-dbae.15): what is missing, and the fix behind pkexec."""
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")


def test_status_reads_the_device_permissions(tmp_path):
    from ecoscribe.platform.linux import access
    readable = tmp_path / "event0"
    readable.write_text("")
    locked = tmp_path / "event1"
    locked.write_text("")
    locked.chmod(0)
    uinput = tmp_path / "uinput"
    uinput.write_text("")
    assert access.status([str(readable)], str(uinput)) == {"keyboard": True, "typing": True}
    uinput.chmod(0o444)
    assert access.status([str(locked)], str(uinput)) == {"keyboard": False, "typing": False}
    assert access.status([], str(tmp_path / "missing")) == {"keyboard": False, "typing": False}


def test_rows_only_when_something_is_missing():
    from ecoscribe.platform.linux import access
    assert access.rows({"keyboard": True, "typing": True}) == []
    rows = access.rows({"keyboard": False, "typing": True})
    assert [(r["key"], r["granted"]) for r in rows] == [("keyboard", False), ("typing", True)]


def test_fix_script_quotes_the_user_and_covers_both():
    from ecoscribe.platform.linux import access
    s = access.fix_script("ann o'brien")
    assert "usermod -aG input 'ann o'\"'\"'brien'" in s
    assert "/usr/lib/group" in s and access.UDEV_RULE in s and "uaccess" in s and "modprobe uinput" in s
    assert subprocess.run(["sh", "-n", "-c", s]).returncode == 0  # valid shell


def test_fix_outcomes(monkeypatch):
    from ecoscribe.platform.linux import access
    monkeypatch.setattr(access.shutil, "which", lambda name: "/usr/bin/" + name)
    seen = []

    def run(rc):
        def f(cmd, **kw):
            seen.append(cmd)
            return subprocess.CompletedProcess(cmd, rc, "", "")
        return f
    assert access.fix("ann", run=run(0)) == {"ok": True, "cancelled": False, "relogin": True, "command": access.COMMAND}
    assert seen[0][:3] == ["pkexec", "sh", "-c"]
    assert access.fix("ann", run=run(126))["cancelled"] is True
    assert access.fix("ann", run=run(1))["ok"] is False
    monkeypatch.setattr(access.shutil, "which", lambda name: None)
    assert access.fix("ann", run=run(0)) == {"ok": False, "cancelled": False, "relogin": False, "command": access.COMMAND}
