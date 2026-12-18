#!/usr/bin/env python3
"""The release step both computers use (dictado-trtz.3): no release goes out without its downloads being
tracked, and the Mac download never gets forgotten again.

    python3 tools/release.py [X.Y.Z] [--notes FILE] [--asset PATH] [--platform linux|mac] [--dry-run]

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
Mac (by hand, only when that run failed; after tools/build_mac.py):
  1. gh release view vX.Y.Z                                 the Linux session makes the release
  2. gh release upload vX.Y.Z Ecoscribe-X.Y.Z.dmg --clobber
  3. bd close an open "Mac download for vX.Y.Z" ticket, if there is one, and bd sync

--dry-run prints every command and runs none. The .dmg is looked for in build/mac; --asset names another file.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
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
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run none")
    a = ap.parse_args(argv)
    version = (a.version or tree_version()).lstrip("v")
    if not VERSION.fullmatch(version):
        ap.error(f"version {version!r} is not X.Y.Z")
    platform = a.platform or this_computer()
    if platform == "windows":
        print("release: Windows is frozen at 1.32.0 (docs/decisions/0009-windows-frozen.md); make the release from "
              "Linux (--platform linux).")
        return 1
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
