"""dictado-9zeo.5: tools/build_mac.py in two halves, for the release run: --unsigned builds the app, --sign-only signs a
finished one and makes the .dmg. The plain call does both, as before. No Mac tool really runs here."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
TOOL = APP / "tools" / "build_mac.py"


@pytest.fixture
def mac(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_mac_steps", TOOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.did = []
    app = tmp_path / "dist" / "Ecoscribe.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    helper = tmp_path / "ecoscribe-systap"
    helper.write_bytes(b"helper")
    monkeypatch.setattr(m, "build_helper", lambda: m.did.append("helper") or helper)
    monkeypatch.setattr(m, "build_icon", lambda: m.did.append("icon"))
    monkeypatch.setattr(m, "freeze", lambda: m.did.append("freeze") or app)
    monkeypatch.setattr(m, "ensure_identity", lambda: m.did.append("own identity") or "OWN")
    monkeypatch.setattr(m, "sign", lambda a, i, k: m.did.append(("sign", a, i, k)))
    monkeypatch.setattr(m, "dmg", lambda a: m.did.append(("dmg", a)) or tmp_path / "x.dmg")
    m.app = app
    return m


def test_the_plain_call_does_everything_as_before(mac):
    assert mac.main([]) == 0
    assert mac.did == ["helper", "icon", "freeze", "own identity", ("sign", mac.app, "OWN", mac.KEYCHAIN), ("dmg", mac.app)]
    assert (mac.app / "Contents" / "MacOS" / "ecoscribe-systap").read_bytes() == b"helper"
    mac.did.clear()
    assert mac.main(["--identity", "ABC", "--no-dmg"]) == 0
    assert mac.did == ["helper", "icon", "freeze", ("sign", mac.app, "ABC", None)]


def test_unsigned_builds_the_app_and_touches_no_key(mac):
    assert mac.main(["--unsigned"]) == 0
    assert mac.did == ["helper", "icon", "freeze"]
    assert (mac.app / "Contents" / "MacOS" / "ecoscribe-systap").exists()


def test_sign_only_builds_nothing(mac):
    assert mac.main(["--sign-only", str(mac.app), "--identity", "ABC"]) == 0
    assert mac.did == [("sign", mac.app, "ABC", None), ("dmg", mac.app)]


def test_the_halves_do_not_mix(mac, tmp_path):
    for bad in (["--unsigned", "--sign-only", str(mac.app)], ["--unsigned", "--identity", "ABC"],
                ["--sign-only", str(mac.app)],                         # which identity must be said
                ["--sign-only", str(tmp_path / "none.app"), "--identity", "ABC"]):
        with pytest.raises(SystemExit):
            mac.main(bad)
    link = tmp_path / "Link.app"
    link.symlink_to(mac.app)
    with pytest.raises(SystemExit):
        mac.main(["--sign-only", str(link), "--identity", "ABC"])
    assert mac.did == []


def test_the_signing_half_needs_only_pythons_own_modules(tmp_path):
    """The job with the certificate installs nothing: no Pillow, nothing from the lock files."""
    code = ("import importlib.util, sys; s = importlib.util.spec_from_file_location('b', sys.argv[1]); "
            "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); m.sign = m.dmg = lambda *a: print(m.version()); "
            "m.main(['--sign-only', sys.argv[2], '--identity', 'ABC'])")
    app = tmp_path / "Ecoscribe.app"
    app.mkdir()
    r = subprocess.run([sys.executable, "-S", "-c", code, str(TOOL), str(app)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_the_dmg_step_makes_its_own_folder(tmp_path, monkeypatch):
    """In the signing job nothing was built before it, so build/mac isn't there yet."""
    spec = importlib.util.spec_from_file_location("build_mac_dmg", TOOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "OUT", tmp_path / "build" / "mac")
    monkeypatch.setattr(m, "run", lambda cmd, **kw: None)
    monkeypatch.setattr(m, "hdiutil_create", lambda args, **kw: Path(args[-1]).write_bytes(b"dmg"))
    assert m.dmg(tmp_path / "Ecoscribe.app").read_bytes() == b"dmg"
