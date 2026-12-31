"""dictado-9zeo.5: the Linux update and its signature file. The updater offers a release once its .sig is there, checks it
before and after the download and again right before the install, on both roads (Install now, at Quit). No network, no real
key: the key is made in memory, GitHub is a stand-in, every folder is tmp_path."""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import urllib.error
from pathlib import Path

import pytest

from ecoscribe import selfupdate, update_sig, updates

if not sys.platform.startswith("linux"):  # on Linux the library must be there: no skip
    pytest.importorskip("cryptography")
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402

from tests.test_linux_install import env_for, install, staged  # noqa: E402
from tests.test_selfupdate import IDLE, Resp, plenty  # noqa: E402

APP = Path(__file__).resolve().parent.parent
BLOB = bytes(range(256)) * (4 * 4096 + 7)
SHA = hashlib.sha256(BLOB).hexdigest()
TAG, VERSION = "v1.19.0", "1.19.0"
NAME = f"Ecoscribe-{VERSION}-linux-x86_64.tar.gz"
SIG = NAME + ".sig"
KEY, OTHER = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()


def public(key) -> str:
    return base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


def sig(key=KEY, **changed) -> bytes:
    return update_sig.make(key.sign, public(key), **{"name": NAME, "version": VERSION, "size": len(BLOB), "sha256": SHA,
                                                     **changed})


def listed(name, size, **kw):
    return {"name": name, "size": size, "state": "uploaded", "digest": "sha256:" + SHA,
            "browser_download_url": f"https://github.com/ErikBros/ecoscribe/releases/download/{TAG}/{name}", **kw}


def release(*assets):
    return {"tag_name": TAG, "draft": False, "prerelease": False,
            "assets": list(assets) or [listed(SIG, 400), listed(NAME, len(BLOB))]}


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(selfupdate, "MAC", False)
    monkeypatch.setattr(selfupdate, "LINUX", True)
    monkeypatch.setattr(updates, "NEED_INSTALLER", True)
    monkeypatch.setattr(update_sig, "PUBLIC_KEYS", (public(KEY),))


ASSET = {"tag": TAG, "version": VERSION, "name": NAME, "size": len(BLOB), "sha256": SHA, "signed": True}


class GitHub:
    """Answers the download addresses: the tarball and its .sig (None: 404)."""

    def __init__(self, signature=b"", body=BLOB):
        self.signature = sig() if signature == b"" else signature
        self.body, self.asked = body, []

    def __call__(self, req, timeout):
        name = req.full_url.rsplit("/", 1)[1]
        self.asked.append(name)
        if name == SIG:
            if self.signature is None:
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
            return Resp(self.signature)
        start = int((req.get_header("Range") or "bytes=0-").split("=")[1].rstrip("-"))
        return Resp(self.body[start:], status=206 if start else 200)


class Box:
    def __init__(self, tmp_path, current="1.18.0", **gh):
        self.data, self.now, self.installs, self.gh = tmp_path, 10_000.0, [], GitHub(**gh)
        self.current = current
        self.up = selfupdate.SelfUpdater(
            tmp_path, current, auto=lambda: True, meetings=lambda: dict(IDLE), app_busy=lambda: False,
            install=lambda p, a, r: self.installs.append((p, a, r)), opener=self.gh, clock=lambda: self.now,
            wall=lambda: 1.0, free=plenty, supported=True)
        updates._update(tmp_path, latest=TAG, asset=ASSET, checked_at=1.0)

    def files(self):
        d = self.data / "updates"
        return sorted(p.name for p in d.iterdir()) if d.exists() else []


# ---------------- which release is offered ----------------
def test_a_release_with_its_signature_is_picked():
    assert selfupdate.pick_asset(release()) == ASSET


@pytest.mark.parametrize("assets", [
    [listed(NAME, len(BLOB))],                                                          # not signed yet
    [listed(NAME, len(BLOB)), listed(SIG, 400, state="starter")],                        # still uploading
    [listed(NAME, len(BLOB)), listed(SIG, 0)],
    [listed(NAME, len(BLOB)), listed(SIG, update_sig.MAX_SIZE + 1)],
    [listed(NAME, len(BLOB)), listed(SIG, "400")],
    [listed(NAME, len(BLOB)), listed(SIG, 400, browser_download_url="https://github.com/x/y/releases/download/v1.19.0/" + SIG)],
    [listed(NAME, len(BLOB)), listed("Ecoscribe-1.18.0-linux-x86_64.tar.gz.sig", 400)],
    [listed(SIG, 400)],                                                                 # the tarball isn't there
])
def test_a_release_without_a_usable_signature_is_not_offered(tmp_path, assets):
    assert selfupdate.pick_asset(release(*assets)) is None
    st = updates.check(tmp_path, now=1.0, fetch=lambda: {"tag": TAG, "asset": None}, current="1.18.0")
    assert updates.notice(st, "1.18.0") is None
    b = Box(tmp_path)
    updates._update(tmp_path, asset=None)
    assert b.up.tick() == "nothing" and b.gh.asked == []
    st = updates.load(tmp_path)
    assert not st.get("update_error") and not st.get("install_failed")  # no error, no failed mark


@pytest.mark.parametrize("mac,linux,name", [(True, False, "Ecoscribe-1.19.0.dmg"), (False, False, "Ecoscribe-Setup-1.19.0.exe"),
                                            (False, True, NAME)])
def test_a_file_without_a_digest_is_never_picked(mac, linux, name):
    def rel(**kw):
        return release(listed(name, len(BLOB), **kw), listed(SIG, 400))
    assert selfupdate.pick_asset(rel(), mac, linux)["sha256"] == SHA
    for digest in (None, "", "sha256:short", "md5:" + "a" * 64):
        assert selfupdate.pick_asset(rel(digest=digest), mac, linux) is None


@pytest.mark.parametrize("on_linux", [True, False])
def test_verify_without_a_hash_is_false(tmp_path, monkeypatch, on_linux):
    monkeypatch.setattr(selfupdate, "LINUX", on_linux)
    p = tmp_path / NAME
    p.write_bytes(BLOB)
    (tmp_path / SIG).write_bytes(sig())
    assert selfupdate.verify(p, ASSET, "1.18.0")
    assert not selfupdate.verify(p, {k: v for k, v in ASSET.items() if k != "sha256"}, "1.18.0")


def test_the_daily_look_comes_back_soon_for_a_release_that_is_not_signed_yet(tmp_path):
    answers = [release(listed(NAME, len(BLOB))), None, release()]
    asked = []

    def fetch():
        asked.append(1)
        r = answers[len(asked) - 1]
        return r and {"tag": TAG, "asset": selfupdate.pick_asset(r)}

    def look(now):
        return updates.check(tmp_path, now=now, fetch=fetch, current="1.18.0")
    assert updates.notice(look(1000.0), "1.18.0") is None
    look(1000.0 + updates.SOON_S - 1)
    assert len(asked) == 1
    look(1000.0 + updates.SOON_S)          # offline this time: soon again, not tomorrow
    assert len(asked) == 2
    st = look(1000.0 + 2 * updates.SOON_S)
    assert len(asked) == 3 and updates.notice(st, "1.18.0")["version"] == VERSION
    look(1000.0 + 3 * updates.SOON_S)      # offered now: back to once a day
    assert len(asked) == 3
    assert updates.SOON_S <= 3600


def test_the_running_version_does_not_make_it_look_more_often(tmp_path):
    asked = []

    def fetch():
        asked.append(1)
        return {"tag": TAG, "asset": None}
    for n in range(5):  # this version's own release, not signed yet: once a day is enough
        updates.check(tmp_path, now=1000.0 + n * updates.SOON_S, fetch=fetch, current=VERSION)
    assert len(asked) == 1


def test_a_state_saved_by_an_older_version_is_asked_again_and_never_downloaded(tmp_path):
    b = Box(tmp_path)
    for old in ({k: v for k, v in ASSET.items() if k != "signed"}, {k: v for k, v in ASSET.items() if k != "sha256"}):
        updates._update(tmp_path, asset=old, checked_at=1000.0)
        st = updates.load(tmp_path)
        assert updates.notice(st, "1.18.0") is None and b.up.tick() == "nothing" and b.up.at_quit() is None
        got = []
        updates.check(tmp_path, now=1000.0 + updates.SOON_S, fetch=lambda: got.append(1), current="1.18.0")
        assert got == [1]
    assert b.gh.asked == []


# ---------------- Ecoscribe 1.34.x takes the first signed release ----------------
def old_pick_asset(release, linux=True):
    """selfupdate.pick_asset as 1.34.5 has it (its own name pattern and rules), for the Linux tarball."""
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name")
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$", str(tag or "").strip())
    ver = (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None
    if not ver:
        return None
    want = "Ecoscribe-{}.{}.{}-linux-x86_64.tar.gz".format(*ver)
    for a in release.get("assets") or []:
        if not isinstance(a, dict) or a.get("name") != want:
            continue
        size = a.get("size")
        if a.get("state", "uploaded") != "uploaded" or not isinstance(size, int) or size < 1024 ** 2:
            return None
        if a.get("browser_download_url") != f"https://github.com/ErikBros/ecoscribe/releases/download/{tag}/{want}":
            return None
        out = {"tag": tag, "version": "{}.{}.{}".format(*ver), "name": want, "size": size}
        m = re.fullmatch(r"sha256:([0-9a-f]{64})", str(a.get("digest") or ""))
        if m:
            out["sha256"] = m.group(1)
        return out
    return None


@pytest.mark.parametrize("order", [1, -1])
def test_an_installed_1_34_takes_a_signed_release_as_before(order):
    both = [listed(SIG, 400), listed(NAME, len(BLOB))][::order]
    got = old_pick_asset(release(*both))
    assert got == old_pick_asset(release(listed(NAME, len(BLOB)))) == {k: v for k, v in ASSET.items() if k != "signed"}
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_linux", APP / "tools" / "build_linux.py")
    build_linux = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_linux)
    assert build_linux.tarball_name(VERSION) == got["name"]  # what the release run makes has the name 1.34 looks for


# ---------------- the download ----------------
def test_a_signed_download_is_kept_with_its_signature(tmp_path):
    b = Box(tmp_path)
    assert b.up.tick() == "downloaded"
    assert b.gh.asked == [SIG, NAME] and b.files() == [NAME, SIG]  # the small file first: a refusal costs nothing
    assert (tmp_path / "updates" / SIG).read_bytes() == sig()


BAD = [
    (None, "no signature yet"), (b"", "read"), (sig(OTHER), "key"),
    (sig(name="Ecoscribe-1.19.1-linux-x86_64.tar.gz"), "another file"), (sig(version="1.20.0"), "another file"),
    (sig(size=len(BLOB) + 1), "another file"), (sig(sha256="0" * 64), "another file"),
    (sig()[:-40] + b"}", "read"), (b"x" * (update_sig.MAX_SIZE + 50), "read"),
]


@pytest.mark.parametrize("signature,says", BAD)
def test_a_download_without_a_good_signature_is_refused(tmp_path, signature, says):
    b = Box(tmp_path)
    b.gh.signature = signature
    assert b.up.tick() == "downloading"
    err = updates.load(tmp_path)["update_error"]
    assert err.startswith("The download stopped: ") and err.endswith(".") and says in err
    assert b.gh.asked == [SIG] and b.files() == [] and b.installs == []
    b.now += 60
    assert b.up.tick() == "waiting: try the download again later"  # every RETRY_S, not every minute


def test_a_release_that_is_not_newer_is_refused_by_its_signed_version(tmp_path):
    """update.json says 1.19.0 is newer than nothing it knows; the signed version decides."""
    assert selfupdate.download(tmp_path, ASSET, opener=GitHub(), free=plenty, current=VERSION) is None
    assert "isn't newer" in updates.load(tmp_path)["update_error"] and list((tmp_path / "updates").iterdir()) == []


def test_the_signature_must_come_from_github(tmp_path):
    class Elsewhere(GitHub):
        def __call__(self, req, timeout):
            r = super().__call__(req, timeout)
            r.url = "https://elsewhere.example/x"
            return r
    gh = Elsewhere()
    assert selfupdate.download(tmp_path, ASSET, opener=gh, free=plenty, current="1.18.0") is None
    assert "isn't GitHub" in updates.load(tmp_path)["update_error"] and gh.asked == [SIG]


def test_other_bytes_than_the_signed_ones_are_deleted(tmp_path):
    b = Box(tmp_path, body=BLOB[:-1] + b"\x00")
    assert b.up.tick() == "downloading" and b.files() == []
    assert "didn't match" in updates.load(tmp_path)["update_error"]


def test_without_the_library_nothing_is_downloaded(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "cryptography.exceptions", None)  # its import fails
    b = Box(tmp_path)
    assert b.up.tick() == "downloading" and b.files() == []
    assert "can't check" in updates.load(tmp_path)["update_error"]


# ---------------- right before the install ----------------
def damage_file(d):
    (d / NAME).write_bytes(BLOB[:-1] + b"\x02")


def damage_sig(d):
    (d / SIG).write_bytes(sig(OTHER))


def damage_statement(d):
    (d / SIG).write_bytes(sig(version="1.20.0"))


def no_sig(d):
    (d / SIG).unlink()


@pytest.mark.parametrize("damage", [damage_file, damage_sig, damage_statement, no_sig])
def test_install_now_checks_again(tmp_path, damage):
    b = Box(tmp_path)
    b.up.tick()
    damage(tmp_path / "updates")
    selfupdate.request_install(tmp_path, VERSION)
    assert b.up.tick() == "bad file" and b.installs == [] and b.files() == []
    assert "didn't check out" in updates.load(tmp_path)["update_error"]


@pytest.mark.parametrize("relaunch", [True, False])  # Install now, at Quit
@pytest.mark.parametrize("damage", [damage_file, damage_sig, damage_statement, no_sig])
def test_the_installer_start_checks_again_on_both_roads(tmp_path, damage, relaunch):
    b = Box(tmp_path)
    b.up.tick()
    if relaunch:
        p, a = tmp_path / "updates" / NAME, ASSET
    else:
        p, a = b.up.at_quit()
    damage(tmp_path / "updates")
    started = []
    assert not selfupdate.run_installer(tmp_path, p, a, relaunch, popen=started.append, current="1.18.0")
    assert started == [] and b.files() == []
    st = updates.load(tmp_path)
    assert "didn't check out" in st["update_error"] and st["downloaded"] is None and not st.get("install_started")


@pytest.mark.parametrize("relaunch", [True, False])
def test_an_older_version_is_never_started(tmp_path, relaunch):
    b = Box(tmp_path)
    b.up.tick()
    started = []
    assert not selfupdate.run_installer(tmp_path, tmp_path / "updates" / NAME, ASSET, relaunch, popen=started.append,
                                        current="1.19.0")
    assert started == []


def test_the_running_version_is_the_default(tmp_path, monkeypatch):
    """__main__.py calls run_installer without a version: it compares with this app's own."""
    b = Box(tmp_path)
    b.up.tick()
    monkeypatch.setattr(selfupdate, "__version__", "1.19.0")
    assert not selfupdate.verify(tmp_path / "updates" / NAME, ASSET)
    monkeypatch.setattr(selfupdate, "__version__", "1.18.0")
    assert selfupdate.verify(tmp_path / "updates" / NAME, ASSET)


def test_after_start_tidies_the_signature_too(tmp_path):
    d = tmp_path / "updates"
    d.mkdir()
    for n in (NAME, SIG, "Ecoscribe-1.20.0-linux-x86_64.tar.gz.sig"):
        (d / n).write_bytes(b"x")
    selfupdate.after_start(tmp_path, VERSION)
    assert [p.name for p in d.iterdir()] == ["Ecoscribe-1.20.0-linux-x86_64.tar.gz.sig"]


# ---------------- the install script's own last look (the real sh script, a temporary home) ----------------
on_linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux package")


def packed(where: Path, version: str, says: str | None = None) -> Path:
    """A stand-in release tarball of `version`, whose VERSION file says `says`."""
    root = staged(where / "src", version)
    if says is not None:
        (root / "VERSION").write_text(says + "\n")
    out = where / f"Ecoscribe-{version}-linux-x86_64.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        tar.add(root, arcname=root.name)
    return out


class Home:
    """1.18.0 installed in a temporary home, and 1.19.0 downloaded and signed."""

    def __init__(self, tmp_path, monkeypatch, says=None):
        monkeypatch.setattr(selfupdate, "MIN_SIZE", 1)
        self.home = tmp_path / "home"
        self.apps = self.home / "data" / "ecoscribe" / "app"
        assert install(staged(tmp_path / "old", "1.18.0"), self.home).returncode == 0
        body = packed(tmp_path / "new", VERSION, says).read_bytes()
        self.facts = {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()}
        self.data = tmp_path / "data"
        self.asset = {**ASSET, **self.facts}
        self.path = selfupdate.download(self.data, self.asset, opener=GitHub(sig(**self.facts), body), free=plenty,
                                        current="1.18.0")
        assert self.path
        from ecoscribe.platform.linux import selfinstall
        exe = str(self.apps / "1.18.0" / "Ecoscribe")
        real = selfinstall.installed_dir
        monkeypatch.setattr(selfinstall, "installed_dir", lambda e=None: real(exe))

    def start(self, relaunch=False) -> list[str]:
        started = []
        assert selfupdate.run_installer(self.data, self.path, self.asset, relaunch, popen=started.append, current="1.18.0")
        return started[0]

    def run(self, cmd) -> str:
        r = subprocess.run(cmd, env=env_for(self.home), capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return (self.data / "updates" / "install.log").read_text()

    def in_use(self) -> str:
        return os.readlink(self.apps / "current")


@on_linux
@pytest.mark.parametrize("relaunch", [True, False])
def test_the_script_installs_the_signed_file(tmp_path, monkeypatch, relaunch):
    h = Home(tmp_path, monkeypatch)
    log = h.run(h.start(relaunch))
    assert "installed" in log and "not installed" not in log and h.in_use() == VERSION


@on_linux
def test_the_script_does_not_unpack_a_file_that_changed_after_the_check(tmp_path, monkeypatch):
    h = Home(tmp_path, monkeypatch)
    cmd = h.start()
    other = packed(tmp_path / "other", VERSION)  # a whole, working tarball of the same name, other bytes
    h.path.write_bytes(other.read_bytes() + b"\0")
    log = h.run(cmd)
    assert "not installed" in log and h.in_use() == "1.18.0" and not (h.data / "updates" / "unpacked").exists()


@on_linux
@pytest.mark.parametrize("says", ["1.17.0", "1.19.1", "", "1.19.0\n1.17.0"])
def test_the_unpacked_version_must_be_the_signed_one(tmp_path, monkeypatch, says):
    h = Home(tmp_path, monkeypatch, says=says)
    log = h.run(h.start())
    assert "not installed" in log and h.in_use() == "1.18.0"
    assert sorted(p.name for p in h.apps.iterdir()) == ["1.18.0", "current"]  # its install.sh never ran


@on_linux
def test_a_refused_install_now_starts_the_old_version_again(tmp_path, monkeypatch):
    h = Home(tmp_path, monkeypatch, says="1.17.0")
    ran = tmp_path / "ran.txt"
    exe = h.apps / "1.18.0" / "Ecoscribe"
    exe.write_text(f'#!/bin/sh\necho "$@" >> "{ran}"\n')
    h.run(h.start(relaunch=True))
    for _ in range(100):
        if ran.exists() and ran.read_text():
            break
        import time
        time.sleep(0.05)
    assert ran.read_text().split() == ["--after-update"] and h.in_use() == "1.18.0"


@on_linux
@pytest.mark.parametrize("relaunch", [True, False])
def test_the_app_always_hands_the_script_the_signed_facts(tmp_path, monkeypatch, relaunch):
    """script() can be called without them (older tests do); the updater never does."""
    h = Home(tmp_path, monkeypatch)
    text = Path(h.start(relaunch)[1]).read_text()
    assert f"version={VERSION}\n" in text and f"sha256={h.facts['sha256']}\n" in text


@on_linux
def test_a_name_without_a_version_installs_nothing(tmp_path):
    from ecoscribe.platform.linux import selfinstall
    s = selfinstall.script(tmp_path / "x.tar.gz", tmp_path / "app" / "1.0.0", tmp_path, False)
    assert "version=''\n" in s
