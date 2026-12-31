"""dictado-9zeo.5: `tools/release.py X.Y.Z --sign`. GitHub, git and the runs are a stand-in, the key is made in tmp_path;
nothing here calls gh or git, and the real key file is never opened."""
import base64
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

from ecoscribe import selfupdate, update_sig
from tests.test_release_tool import release as tool

if not sys.platform.startswith("linux"):  # signing runs on Linux; there the library must be there: no skip
    pytest.skip("the signing step runs on Linux", allow_module_level=True)
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519  # noqa: E402
from cryptography.hazmat.primitives.serialization import (  # noqa: E402
    Encoding, NoEncryption, PrivateFormat, PublicFormat)

V, TAG = "1.35.0", "v1.35.0"
TARBALL = f"Ecoscribe-{V}-linux-x86_64.tar.gz"
SIG = TARBALL + ".sig"
SHA = "a" * 40
R = "repos/ErikBros/ecoscribe"


def tarball(version=V, root=f"Ecoscribe-{V}-linux-x86_64", extra=()) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in [(f"{root}/install.sh", b"echo ran > /dev/null\n"), (f"{root}/VERSION", version.encode() + b"\n"),
                           *extra]:
            m = tarfile.TarInfo(name)
            m.size = len(body)
            tar.addfile(m, io.BytesIO(body))
    return out.getvalue()


GOOD = tarball()


class GitHub(tool.Shell):
    """Answers the commands of the signing step from its own small world; keeps what was uploaded."""

    def __init__(self, attached=GOOD, artifact=GOOD, **world):
        self.dry_run, self.env, self.cmds = False, {}, []
        self.files = {TARBALL: attached} if attached is not None else {}
        self.artifact, self.uploads = artifact, []
        self.w = {"tag_commit": SHA, "local": SHA, "on_main": True, "fetch": 0, "draft": False, "expired": False,
                  "run": {}, "spoil_upload": False, "digest": None, **world}

    def listing(self):
        def row(n, b):
            digest = self.w["digest"] or "sha256:" + hashlib.sha256(b).hexdigest()
            return {"name": n, "size": len(b), "state": "uploaded", "digest": digest,
                    "browser_download_url": selfupdate.download_url(TAG, n)}
        return {"tag_name": TAG, "draft": self.w["draft"], "prerelease": False,
                "assets": [row(n, b) for n, b in self.files.items()]}

    def execute(self, cmd):
        self.cmds.append(cmd)
        if cmd[:2] == ["git", "fetch"]:
            return self.w["fetch"], ""
        if cmd[:2] == ["git", "rev-parse"]:
            return 0, self.w["local"] + "\n"
        if cmd[:2] == ["git", "merge-base"]:
            return (0 if self.w["on_main"] else 1), ""
        if cmd[:2] == ["gh", "api"]:
            path = cmd[2]
            if path == f"{R}/releases/tags/{TAG}":
                return 0, json.dumps(self.listing())
            if path == f"{R}/commits/{TAG}":
                return 0, json.dumps({"sha": self.w["tag_commit"]})
            if path.startswith(f"{R}/actions/workflows/linux-release.yml/runs?") and f"head_sha={SHA}" in path:
                run = {"id": 7, "event": "release", "head_sha": SHA, "conclusion": "success",
                       "path": ".github/workflows/linux-release.yml",
                       "head_repository": {"full_name": "ErikBros/ecoscribe"}, **self.w["run"]}
                return 0, json.dumps({"workflow_runs": [run]})
            if path.startswith(f"{R}/actions/runs/7/artifacts"):
                rows = [] if self.artifact is None else [{"name": TARBALL, "expired": self.w["expired"]}]
                return 0, json.dumps({"artifacts": rows})
        if cmd[:3] == ["gh", "run", "download"]:
            (Path(cmd[cmd.index("-D") + 1]) / TARBALL).write_bytes(self.artifact)
            return 0, ""
        if cmd[:3] == ["gh", "release", "download"]:
            name = cmd[cmd.index("-p") + 1]
            (Path(cmd[cmd.index("-D") + 1]) / name).write_bytes(self.files[name])
            return 0, ""
        if cmd[:3] == ["gh", "release", "upload"]:
            p = Path(cmd[4])
            assert p.name not in self.files or "--clobber" in cmd
            self.uploads.append(p.name)
            self.files[p.name] = p.read_bytes() + (b" " if self.w["spoil_upload"] else b"")
            return 0, ""
        raise AssertionError(f"unexpected command: {cmd}")


@pytest.fixture
def key(tmp_path, monkeypatch):
    k = ed25519.Ed25519PrivateKey.generate()
    p = tmp_path / "signing.key"
    p.write_bytes(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    p.chmod(0o600)
    pub = base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    monkeypatch.setattr(update_sig, "PUBLIC_KEYS", (pub,))
    monkeypatch.setattr(selfupdate, "MIN_SIZE", 1)
    return p


def sign(gh, key, *more):
    return tool.main([V, "--platform", "linux", "--sign", "--key", str(key), *more], shell=gh)


def test_it_signs_the_file_github_built(key, capsys):
    gh = GitHub()
    assert sign(gh, key) == 0
    assert gh.uploads == [SIG]
    facts = {"name": TARBALL, "version": V, "size": len(GOOD), "sha256": hashlib.sha256(GOOD).hexdigest()}
    assert update_sig.check(gh.files[SIG], facts, "1.34.5") == {"format": 1, **facts}
    assert selfupdate.pick_asset(gh.listing(), False, True)["signed"] is True  # installed copies are offered it now
    assert gh.files[TARBALL] == GOOD
    out = capsys.readouterr()
    assert "PRIVATE" not in out.out + out.err and key.read_text().splitlines()[1] not in out.out + out.err
    assert "Signed" in out.out


def test_running_it_again_changes_nothing(key):
    gh = GitHub()
    assert sign(gh, key) == 0
    before = dict(gh.files)
    assert sign(gh, key) == 0 and gh.uploads == [SIG] and gh.files == before


def test_a_wrong_signature_file_is_replaced(key):
    gh = GitHub()
    gh.files[SIG] = b"{}"
    assert sign(gh, key) == 0 and gh.uploads == [SIG] and gh.files[SIG] != b"{}"


@pytest.mark.parametrize("world,says", [
    ({"attached": None}, "no Ecoscribe-1.35.0-linux-x86_64.tar.gz"),
    ({"attached": tarball(extra=[(f"Ecoscribe-{V}-linux-x86_64/x", b"1")])}, "isn't the file"),
    ({"artifact": None}, "no finished linux-release run"),
    ({"expired": True}, "no finished linux-release run"),
    ({"run": {"event": "pull_request"}}, "no finished linux-release run"),
    ({"run": {"head_sha": "b" * 40}}, "no finished linux-release run"),
    ({"run": {"conclusion": "failure"}}, "no finished linux-release run"),
    ({"run": {"path": ".github/workflows/tests.yml"}}, "no finished linux-release run"),
    ({"run": {"head_repository": {"full_name": "someone/ecoscribe"}}}, "no finished linux-release run"),
    ({"tag_commit": "b" * 40}, "not the same commit"),
    ({"local": "b" * 40}, "not the same commit"),
    ({"fetch": 1}, "git fetch"),
    ({"on_main": False}, "isn't on main"),
    ({"draft": True}, "draft"),
    ({"digest": "sha256:" + "0" * 64}, "GitHub lists"),
    ({"attached": tarball("1.34.0"), "artifact": tarball("1.34.0")}, "VERSION"),
    ({"attached": tarball(root="other"), "artifact": tarball(root="other")}, "folder"),
    ({"attached": tarball(extra=[("../x", b"1")]), "artifact": tarball(extra=[("../x", b"1")])}, "folder"),
    ({"attached": b"not a tarball", "artifact": b"not a tarball"}, "can't be read"),
])
def test_it_stops_and_uploads_nothing(key, capsys, world, says):
    gh = GitHub(**world)
    assert sign(gh, key) == 1
    assert says in capsys.readouterr().out and gh.uploads == []


def test_an_upload_that_came_out_different_is_reported(key, capsys):
    gh = GitHub(spoil_upload=True)
    assert sign(gh, key) == 1 and "read back" in capsys.readouterr().out


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o644])
def test_a_key_file_others_can_read_is_refused(key, capsys, mode):
    key.chmod(mode)
    gh = GitHub()
    assert sign(gh, key) == 1 and gh.cmds == [] and "chmod 600" in capsys.readouterr().out


def test_a_key_the_app_does_not_know_is_refused(key, capsys, monkeypatch):
    monkeypatch.setattr(update_sig, "PUBLIC_KEYS", (base64.b64encode(b"\1" * 32).decode(),))
    gh = GitHub()
    assert sign(gh, key) == 1 and gh.cmds == [] and "app's list" in capsys.readouterr().out


def test_a_missing_or_broken_key_is_refused_without_showing_it(key, tmp_path, capsys):
    gh = GitHub()
    assert sign(gh, tmp_path / "none") == 1 and "no signing key" in capsys.readouterr().out
    key.write_text("something private")
    assert sign(gh, key) == 1
    key.write_bytes(x25519.X25519PrivateKey.generate().private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    assert sign(gh, key) == 1
    out = capsys.readouterr()
    assert gh.cmds == [] and "something private" not in out.out + out.err


def test_the_key_file_can_be_named_in_the_environment(key, monkeypatch):
    monkeypatch.setenv("ECOSCRIBE_SIGNING_KEY", str(key))
    assert tool.main([V, "--platform", "linux", "--sign"], shell=GitHub()) == 0
    monkeypatch.delenv("ECOSCRIBE_SIGNING_KEY")
    assert tool.signing_key_path(None) == Path.home() / ".config" / "ecoscribe" / "release-signing.key"


def test_dry_run_prints_the_steps_and_never_opens_the_key(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(tool, "load_signing_key", lambda p: pytest.fail("the key was opened"))
    assert tool.main([V, "--platform", "linux", "--sign", "--dry-run"]) == 0
    lines = [l for l in capsys.readouterr().out.splitlines() if l.startswith("+ ")]
    want = ["gh api repos/ErikBros/ecoscribe/releases/tags/v1.35.0", "git fetch origin", "git rev-parse", "gh api",
            "git merge-base", "gh release download", "gh api", "gh api", "gh run download", "gh release upload",
            "gh release download", "gh api"]
    assert len(lines) == len(want) and all(l.startswith("+ " + w) for l, w in zip(lines, want)), lines


def test_signing_is_a_linux_step(capsys):
    assert tool.main([V, "--platform", "mac", "--sign", "--dry-run"]) == 1
    assert "Linux" in capsys.readouterr().out


def test_making_a_release_says_what_comes_next(capsys):
    assert tool.main([V, "--platform", "linux", "--dry-run"]) == 0
    assert f"python3 tools/release.py {V} --sign" in capsys.readouterr().out
