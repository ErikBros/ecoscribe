#!/usr/bin/env python3
"""The release step both computers use (dictado-trtz.3): no release goes out without its downloads being
tracked, and the Mac download never gets forgotten again.

    python3 tools/release.py [X.Y.Z] [--notes FILE] [--asset PATH] [--platform linux|mac] [--dry-run]
    python3 tools/release.py X.Y.Z --sign [--key FILE] [--dry-run]

X.Y.Z defaults to ecoscribe/__init__.py, the platform to this computer. Windows is frozen at 1.32.0 (decision 0009,
dictado-my5a): no Windows release is made, and --platform windows says so.

Linux (makes the release, dictado-78f0; nothing to build here):
  1. python3 tools/privacy_guard.py text --file NOTES     the notes are public: no names, quotes, paths
     (NOTES: --notes FILE, else written from ecoscribe/whatsnew.py, the lines Home shows after the update,
     plus a closing "Guides for this version" section pinned to that release, the pages the app's Help opens)
  2. gh release create vX.Y.Z --target main --latest --title "Ecoscribe X.Y.Z" --notes-file NOTES, with no file:
     the release starts .github/workflows/linux-release.yml (dictado-dbae.8: Ubuntu 22.04 builds and attaches
     Ecoscribe-X.Y.Z-linux-x86_64.tar.gz) and .github/workflows/mac-release.yml (dictado-trtz.5: a GitHub Mac
     builds, signs and attaches Ecoscribe-X.Y.Z.dmg). tools/in_step.py reports a release still without either.
  3. python3 tools/release.py X.Y.Z --sign, once linux-release is done (about 15 minutes): adds the signature file
     Ecoscribe-X.Y.Z-linux-x86_64.tar.gz.sig (ecoscribe/update_sig.py). Linux copies offer the new version only from
     then on; tools/in_step.py reports a release that still waits for it. Running it again changes nothing.
     The attached tarball must be byte for byte the file made by the linux-release run of the tag's own commit, that
     commit must be on main, and the VERSION inside must be X.Y.Z. If that run failed, re-run it in Actions, or start it on
     the tag (gh workflow run linux-release.yml --ref vX.Y.Z -f tag=vX.Y.Z); a run started on main doesn't count.
     The key is ~/.config/ecoscribe/release-signing.key (or --key FILE, or ECOSCRIBE_SIGNING_KEY), readable by its
     owner only. It never leaves this computer.
Mac (by hand, only when that run failed; after tools/build_mac.py):
  1. gh release view vX.Y.Z                                 the Linux session makes the release
  2. gh release upload vX.Y.Z Ecoscribe-X.Y.Z.dmg --clobber
  3. bd close an open "Mac download for vX.Y.Z" ticket, if there is one, and bd sync

--dry-run prints every command and runs none. The .dmg is looked for in build/mac; --asset names another file.
"""
from __future__ import annotations

import argparse
import base64
import filecmp
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GH_REPO = "ErikBros/ecoscribe"
GH_USER = "ErikBros"
VERSION = re.compile(r"\d+\.\d+\.\d+")


def tree_version() -> str:
    ns: dict = {}
    exec((REPO / "ecoscribe" / "__init__.py").read_text(encoding="utf-8"), ns)
    return ns["__version__"]


def this_computer() -> str:
    return "mac" if sys.platform == "darwin" else "linux"


def mac_ticket_title(version: str) -> str:
    return f"Mac download for v{version}"


def default_asset(version: str) -> Path:
    return REPO / "build" / "mac" / f"Ecoscribe-{version}.dmg"


class Shell:
    """Runs commands (or only prints them, with dry_run). Tests replace `execute`."""

    def __init__(self, dry_run: bool):
        self.dry_run = dry_run
        self.env = None if dry_run else self._gh_env()

    @staticmethod
    def _gh_env() -> dict:
        env = dict(os.environ)
        try:
            tok = subprocess.run(["gh", "auth", "token", "--user", GH_USER], capture_output=True, text=True,
                                 timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            tok = ""
        if tok:
            env["GH_TOKEN"] = tok
        return env

    def execute(self, cmd: list[str]) -> tuple[int, str]:
        r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=self.env, stdin=subprocess.DEVNULL)
        if r.stderr.strip():
            print(r.stderr.strip(), file=sys.stderr)
        return r.returncode, r.stdout

    def __call__(self, cmd: list[str], note: str = "") -> tuple[int, str]:
        print("+ " + shlex.join(cmd) + (f"    # {note}" if note else ""), flush=True)
        if self.dry_run:
            return 0, ""
        return self.execute(cmd)


def open_tickets(sh: Shell, title: str) -> list[str]:
    code, out = sh(["bd", "list", "--status", "open,in_progress", "--title", title, "--json", "--brief"],
                   note="find the ticket")
    try:
        rows = json.loads(out) if code == 0 and out.strip() else []
    except ValueError:
        rows = []
    return [r["id"] for r in rows if isinstance(r, dict) and r.get("title") == title]


def release_linux(sh: Shell, version: str, notes: Path | None) -> int:
    """The release, made from Linux: no file of its own, GitHub builds the Linux and Mac downloads."""
    tag = f"v{version}"
    notes_arg = str(notes) if notes else "NOTES.md"
    code, _ = sh([sys.executable, "tools/privacy_guard.py", "text", "--file", notes_arg],
                 note="the notes are public")
    if code != 0:
        print("release: the privacy guard stopped the release notes (above). Fix them and run again.")
        return 1
    code, _ = sh(["gh", "release", "create", tag, "-R", GH_REPO, "--target", "main", "--latest",
                  "--title", f"Ecoscribe {version}", "--notes-file", notes_arg])
    if code != 0:
        print(f"release: gh release create {tag} failed (above).")
        return 1
    print(f"{'(dry run) ' if sh.dry_run else ''}Released {tag} without a file of its own. GitHub builds and attaches "
          "the Linux download (Actions: linux-release, about 15 minutes) and the Mac one (mac-release, about 20 "
          "minutes); the start check says so if one is missing.")
    print(f"Next, once linux-release is done: python3 tools/release.py {version} --sign (Linux copies offer {version} "
          "only after that).")
    return 0


def release_mac(sh: Shell, version: str, asset: Path) -> int:
    tag = f"v{version}"
    code, _ = sh(["gh", "release", "view", tag, "-R", GH_REPO, "--json", "tagName"], note="the Linux session makes it")
    if code != 0:
        print(f"release: there is no release {tag} yet. The Windows session makes it (tools/release.py there); "
              "upload the .dmg after that.")
        return 1
    code, _ = sh(["gh", "release", "upload", tag, str(asset), "-R", GH_REPO, "--clobber"])
    if code != 0:
        print(f"release: the upload to {tag} failed (above).")
        return 1
    title = mac_ticket_title(version)
    ids = open_tickets(sh, title) or (["<its id>"] if sh.dry_run else [])
    for i in ids:
        sh(["bd", "close", i, "--reason", f"{asset.name} uploaded to release {tag}"])
    if not ids:
        print(f"release: no open ticket '{title}' to close (fine if there never was one).")
    if sh(["bd", "sync"])[0] != 0:
        print("release: warning: bd sync failed; run it before ending the session.")
    print(f"{'(dry run) ' if sh.dry_run else ''}Release {tag} has the Mac download.")
    return 0


# ---- the signature of the Linux download (dictado-9zeo.5) ----
API = f"repos/{GH_REPO}"
RUNS = "linux-release.yml"
READ_ERRORS = (OSError, EOFError, ValueError, KeyError, tarfile.TarError, zlib.error)


class Stop(Exception):
    """Why nothing is signed, in words for the terminal."""


def app_modules():
    """The app's own updater code, so the signing step and the app never disagree about the file."""
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ecoscribe import selfupdate, update_sig
    return selfupdate, update_sig


def signing_key_path(given: Path | None) -> Path:
    env = os.environ.get("ECOSCRIBE_SIGNING_KEY")
    return given or (Path(env) if env else Path.home() / ".config" / "ecoscribe" / "release-signing.key")


def load_signing_key(path: Path):
    """(sign function, public half as base64). Never says anything about what is in the file."""
    _, update_sig = app_modules()
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_pem_private_key
    except ImportError:
        raise Stop("this Python has no cryptography package (requirements-linux.txt)") from None
    try:
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            if st.st_mode & 0o077 or st.st_uid != os.getuid():
                raise Stop(f"others can read the signing key: chmod 600 {path}")
            pem = f.read()
    except OSError:
        raise Stop(f"no signing key at {path}") from None
    try:
        key = load_pem_private_key(pem, password=None)
    except Exception:  # noqa: BLE001  the library's own words could quote the file
        raise Stop(f"{path} is not a private key in PEM form") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise Stop(f"{path} is not an Ed25519 key")
    public = base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode("ascii")
    if public not in update_sig.PUBLIC_KEYS:
        raise Stop("the signing key isn't in the app's list (PUBLIC_KEYS in ecoscribe/update_sig.py)")
    return key.sign, public


def must(sh: Shell, cmd: list[str], why: str, note: str = "") -> str:
    code, out = sh(cmd, note)
    if code != 0:
        raise Stop(why)
    return out


def ask_github(sh: Shell, path: str, note: str = "") -> dict:
    out = must(sh, ["gh", "api", path], f"GitHub didn't answer {path} (above)", note)
    if sh.dry_run:
        return {}
    try:
        d = json.loads(out)
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise Stop(f"GitHub's answer to {path} can't be read")
    return d


def only_file(folder: Path, name: str) -> Path:
    """The one plain file `name` a download put into its own new folder."""
    found = list(folder.iterdir())
    if [p.name for p in found] != [name] or found[0].is_symlink() or not found[0].is_file():
        raise Stop(f"the download of {name} brought something else")
    return found[0]


def get_asset(sh: Shell, tag: str, name: str, folder: Path) -> Path:
    if not sh.dry_run:
        folder.mkdir()
    must(sh, ["gh", "release", "download", tag, "-R", GH_REPO, "-p", name, "-D", str(folder)],
         f"{name} didn't download (above)")
    return folder / name if sh.dry_run else only_file(folder, name)


def tag_commit(sh: Shell, tag: str) -> str:
    """The commit of the release's tag: the same here and on GitHub, and part of main."""
    must(sh, ["git", "fetch", "origin", "main", f"refs/tags/{tag}:refs/tags/{tag}"],
         f"git fetch failed, or the tag {tag} here isn't GitHub's (above)")
    here = must(sh, ["git", "rev-parse", "--verify", f"{tag}^{{commit}}"], f"no tag {tag} here").strip()
    there = ask_github(sh, f"{API}/commits/{tag}").get("sha")
    if not sh.dry_run and (here != there or not re.fullmatch(r"[0-9a-f]{40}", here)):
        raise Stop(f"{tag} here and on GitHub are not the same commit")
    here = here or "<commit>"
    must(sh, ["git", "merge-base", "--is-ancestor", here, "origin/main"], f"the commit of {tag} isn't on main")
    return here


def built_by_github(sh: Shell, commit: str, name: str, attached: Path, tmp: Path) -> int:
    """The id of the linux-release run on that commit whose artifact is, byte for byte, the attached file."""
    runs = ask_github(sh, f"{API}/actions/workflows/{RUNS}/runs?head_sha={commit}&status=success&per_page=50",
                      "the runs on that commit").get("workflow_runs") or []
    good = [r["id"] for r in runs if r.get("head_sha") == commit and r.get("conclusion") == "success"
            and r.get("event") in ("release", "workflow_dispatch")
            and str(r.get("path")).split("@")[0] == f".github/workflows/{RUNS}"
            and (r.get("head_repository") or {}).get("full_name") == GH_REPO]
    seen = False
    for run in ["<run>"] if sh.dry_run else good:
        rows = ask_github(sh, f"{API}/actions/runs/{run}/artifacts?per_page=100").get("artifacts") or []
        if not sh.dry_run and not any(a.get("name") == name and not a.get("expired") for a in rows):
            continue
        folder = tmp / f"run-{run}"
        if not sh.dry_run:
            folder.mkdir()
        must(sh, ["gh", "run", "download", str(run), "-R", GH_REPO, "-n", name, "-D", str(folder)],
             "the run's file didn't download (above)")
        if sh.dry_run or filecmp.cmp(only_file(folder, name), attached, shallow=False):
            return run
        seen = True
    if seen:
        raise Stop(f"the attached {name} isn't the file the linux-release run made")
    raise Stop(f"no finished linux-release run on the commit of this release still has {name} (see tools/release.py's "
               "first lines for how to run it again)")


def version_inside(path: Path, root: str) -> str:
    """The VERSION in the tarball, read without unpacking or running anything; every entry must be inside `root`."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            for m in tar:
                parts = m.name.split("/")
                if parts[0] != root or ".." in parts:
                    raise Stop(f"the tarball has more in it than the folder {root}")
            m = tar.getmember(f"{root}/VERSION")
            if not m.isfile() or m.size > 64:
                raise Stop("the VERSION in the tarball isn't a plain short file")
            return tar.extractfile(m).read().decode("utf-8").strip()
    except READ_ERRORS:
        raise Stop("the tarball can't be read") from None


def sign_linux(sh: Shell, version: str, key_path: Path) -> int:
    try:
        big = Path("/var/tmp")  # two copies of the tarball: on the disk, /tmp may be memory
        with tempfile.TemporaryDirectory(prefix="ecoscribe-sign-", dir=big if os.access(big, os.W_OK) else None) as tmp:
            _sign(sh, version, key_path, Path(tmp))
    except Stop as e:
        print(f"release: nothing is offered to Linux copies yet: {e}.")
        return 1
    return 0


def _sign(sh: Shell, version: str, key_path: Path, tmp: Path) -> None:
    selfupdate, update_sig = app_modules()
    sign, public = (None, "") if sh.dry_run else load_signing_key(key_path)
    tag, name = f"v{version}", selfupdate.installer_name(version, linux=True)
    sig_name = name + update_sig.SUFFIX

    listing = ask_github(sh, f"{API}/releases/tags/{tag}", "the release and its files")
    files = {a.get("name"): a for a in listing.get("assets") or []}
    if not sh.dry_run:
        if listing.get("draft") or listing.get("prerelease"):
            raise Stop(f"{tag} is a draft or a pre-release")
        if name not in files:
            raise Stop(f"{tag} has no {name} yet (linux-release takes about 15 minutes)")
    commit = tag_commit(sh, tag)

    attached = get_asset(sh, tag, name, tmp / "attached")
    facts = {}
    if not sh.dry_run:
        with open(attached, "rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        facts = {"name": name, "version": version, "size": attached.stat().st_size, "sha256": digest}
        if files[name].get("digest") != f"sha256:{digest}" or files[name].get("size") != facts["size"]:
            raise Stop(f"the downloaded {name} isn't the one GitHub lists")
    run = built_by_github(sh, commit, name, attached, tmp)
    out = tmp / sig_name
    if not sh.dry_run:
        inside = version_inside(attached, name.removesuffix(".tar.gz"))
        if inside != version:
            raise Stop(f"the VERSION in the tarball is {inside!r}, not {version}")
        out.write_bytes(update_sig.make(sign, public, **facts))
        update_sig.check(out.read_bytes(), facts, None)

    there = sig_name in files and get_asset(sh, tag, sig_name, tmp / "there").read_bytes()
    if sh.dry_run or there != out.read_bytes():
        must(sh, ["gh", "release", "upload", tag, str(out), "-R", GH_REPO, *(["--clobber"] if there is not False else [])],
             "the signature didn't upload (above)")
    back = get_asset(sh, tag, sig_name, tmp / "back")
    listing = ask_github(sh, f"{API}/releases/tags/{tag}", "what the installed copies see now")
    if sh.dry_run:
        print(f"(dry run) The signature of {name} would be made with {key_path} and added to {tag}.")
        return
    offered = selfupdate.pick_asset(listing, mac=False, linux=True) or {}
    if back.read_bytes() != out.read_bytes() or any(offered.get(k) != v for k, v in facts.items()):
        raise Stop(f"the signature file read back from {tag} isn't right; run this again")
    print(f"Signed: {tag} has {sig_name}, checked after the upload (built by linux-release run {run}). Linux copies are "
          "offered it from now on.")


def notes_from_whatsnew(version: str) -> Path | None:
    """The release notes from ecoscribe/whatsnew.py (dictado-owyk), the same lines Home shows after the update."""
    sys.path.insert(0, str(REPO))
    try:
        from ecoscribe import whatsnew
        text = whatsnew.release_notes(version)
    finally:
        sys.path.pop(0)
    if not text:
        return None
    out = Path(tempfile.gettempdir()) / f"ecoscribe-notes-{version}.md"
    out.write_text(text, encoding="utf-8")
    return out


GUIDES_HEAD = "## Guides for this version"


def guides_section(version: str) -> str:
    """The end of every release's notes (dictado-4w7f.7): the guides as they were at this release's tag, so the
    notes never describe what a later main has and this download doesn't. The same links the app's Help opens."""
    base = f"https://github.com/{GH_REPO}/blob/v{version}/docs"
    return (f"{GUIDES_HEAD}\n\nHow Ecoscribe {version} works, in the guides written for it:\n\n"
            f"- [All guides]({base}/README.md)\n"
            f"- Getting started: [Linux]({base}/linux.md), [Mac]({base}/mac.md)\n")


def with_guides(notes: Path, version: str) -> Path:
    """A copy of the notes that ends with guides_section(); notes that already have it are used as they are."""
    text = notes.read_text(encoding="utf-8")
    if GUIDES_HEAD in text:
        return notes
    out = Path(tempfile.gettempdir()) / f"ecoscribe-release-notes-{version}.md"
    out.write_text(text.rstrip() + "\n\n" + guides_section(version), encoding="utf-8")
    return out


def main(argv: list[str] | None = None, shell: Shell | None = None) -> int:
    ap = argparse.ArgumentParser(description="Release step for Linux (creates) and Mac (adds the .dmg).")
    ap.add_argument("version", nargs="?", help="X.Y.Z (default: ecoscribe/__init__.py)")
    ap.add_argument("--platform", choices=("linux", "mac", "windows"), help="default: this computer")
    ap.add_argument("--notes", type=Path, help="release notes file (Linux; default: from ecoscribe/whatsnew.py)")
    ap.add_argument("--asset", type=Path, help="the Mac .dmg (default: build/mac)")
    ap.add_argument("--sign", action="store_true", help="add the Linux download's signature file to the release")
    ap.add_argument("--key", type=Path, help="with --sign: the signing key (default: ~/.config/ecoscribe)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run none (--sign: the key isn't opened)")
    a = ap.parse_args(argv)
    version = (a.version or tree_version()).lstrip("v")
    if not VERSION.fullmatch(version):
        ap.error(f"version {version!r} is not X.Y.Z")
    platform = a.platform or this_computer()
    if platform == "windows":
        print("release: Windows is frozen at 1.32.0 (docs/decisions/0009-windows-frozen.md); make the release from "
              "Linux (--platform linux).")
        return 1
    if a.sign:
        if platform != "linux":
            print("release: the signature is made on Linux, where the key is.")
            return 1
        return sign_linux(shell or Shell(a.dry_run), version, signing_key_path(a.key))
    if platform == "linux":
        if not a.dry_run:
            a.notes = a.notes or notes_from_whatsnew(version)
            if not (a.notes and a.notes.is_file()):
                print(f"release: no notes for {version}: add its entry to ecoscribe/whatsnew.py or pass --notes FILE.")
                return 1
            a.notes = with_guides(a.notes, version)
        sh = shell or Shell(a.dry_run)
        return release_linux(sh, version, a.notes)
    asset = a.asset or default_asset(version)
    want = f"Ecoscribe-{version}.dmg"
    if asset.name != want:  # the app's self-update and tools/in_step.py look for exactly this name
        print(f"release: the Mac download must be named {want}, not {asset.name}.")
        return 1
    if not a.dry_run and not asset.is_file():
        print(f"release: {asset} doesn't exist; build it first or pass --asset.")
        return 1
    sh = shell or Shell(a.dry_run)
    return release_mac(sh, version, asset)


if __name__ == "__main__":
    sys.exit(main())
