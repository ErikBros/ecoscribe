#!/usr/bin/env python3
"""The release step both computers use (dictado-trtz.3): no release goes out without its two downloads
being tracked, and the Mac download never gets forgotten again.

    python3 tools/release.py [X.Y.Z] [--notes FILE] [--asset PATH] [--platform windows|mac|linux] [--dry-run]

X.Y.Z defaults to ecoscribe/__init__.py, the platform to this computer (WSL counts as Windows).

Windows (makes the release, after tools/build.py --installer --install):
  1. python3 tools/privacy_guard.py text --file NOTES     the notes are public: no names, quotes, paths
     (NOTES: --notes FILE, else written from ecoscribe/whatsnew.py, the lines Home shows after the update,
     plus a closing "Guides for this version" section pinned to that release, the pages the app's Help opens)
  2. gh release create vX.Y.Z Ecoscribe-Setup-X.Y.Z.exe --target main --latest
        --title "Ecoscribe X.Y.Z" --notes-file NOTES
  The release starts .github/workflows/mac-release.yml (dictado-trtz.5): a GitHub Mac builds, signs and
  attaches Ecoscribe-X.Y.Z.dmg. tools/in_step.py reports a release still without it. It also starts
  .github/workflows/nogpu-release.yml (dictado-4w7f.3): a GitHub Windows machine without a GPU sets up
  this release, times a 5 s transcription and adds a "Speed without a graphics card" section to the notes.
  It also starts .github/workflows/linux-release.yml (dictado-dbae.8): Ubuntu 22.04 builds and attaches
  Ecoscribe-X.Y.Z-linux-x86_64.tar.gz.
Linux (makes the release when Windows isn't booted, dictado-78f0; --platform linux, nothing to build here):
  1. the privacy guard on the notes, as on Windows
  2. gh release create vX.Y.Z --target main --latest ... with no file: GitHub's runs attach the Linux and Mac
     downloads. Windows' self-update ignores a release without its .exe, so Windows waits safely.
  3. bd create "Windows download for vX.Y.Z": on the next Windows boot, tools/build.py --installer --install, then
     gh release upload vX.Y.Z Ecoscribe-Setup-X.Y.Z.exe and run nogpu-release for the tag (Actions, Run workflow).
Mac (by hand, only when that run failed; after tools/build_mac.py):
  1. gh release view vX.Y.Z                                 the Windows session makes the release
  2. gh release upload vX.Y.Z Ecoscribe-X.Y.Z.dmg --clobber
  3. bd close an open "Mac download for vX.Y.Z" ticket, if there is one, and bd sync

--dry-run prints every command and runs none. The installer is looked for in the Windows build folder
(%USERPROFILE%\\ecoscribe-build), the .dmg in build/mac; --asset names another file.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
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
    if sys.platform == "darwin":
        return "mac"
    return "windows"  # Windows Python, or WSL (the Windows session); a plain Linux box says --platform


def mac_ticket_title(version: str) -> str:
    return f"Mac download for v{version}"


def windows_ticket_title(version: str) -> str:
    return f"Windows download for v{version}"


WIN_CMD = "/mnt/c/Windows/System32/cmd.exe"  # from WSL, when the Windows folders are not on PATH


def windows_build_dir() -> Path | None:
    """%USERPROFILE%\\ecoscribe-build, seen from this Python (Windows, or WSL through wslpath)."""
    if sys.platform == "win32":
        return Path(os.environ.get("USERPROFILE", Path.home())) / "ecoscribe-build"
    try:
        # A session started without the Windows folders on PATH still finds cmd.exe at its usual place.
        cmd = shutil.which("cmd.exe") or WIN_CMD
        win = subprocess.run([cmd, "/c", "echo %USERPROFILE%"], capture_output=True, text=True,
                             timeout=10, cwd="/mnt/c").stdout.strip()
        unix = subprocess.run(["wslpath", "-u", win], capture_output=True, text=True, timeout=10).stdout.strip()
        return Path(unix) / "ecoscribe-build" if win and unix else None
    except (OSError, subprocess.SubprocessError):
        return None


def default_asset(platform: str, version: str) -> Path:
    if platform == "mac":
        return REPO / "build" / "mac" / f"Ecoscribe-{version}.dmg"
    folder = windows_build_dir() or Path("%USERPROFILE%") / "ecoscribe-build"
    return folder / f"Ecoscribe-Setup-{version}.exe"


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


def release_windows(sh: Shell, version: str, asset: Path, notes: Path | None) -> int:
    tag = f"v{version}"
    notes_arg = str(notes) if notes else "NOTES.md"
    code, _ = sh([sys.executable, "tools/privacy_guard.py", "text", "--file", notes_arg],
                 note="the notes are public")
    if code != 0:
        print("release: the privacy guard stopped the release notes (above). Fix them and run again.")
        return 1
    code, _ = sh(["gh", "release", "create", tag, str(asset), "-R", GH_REPO, "--target", "main", "--latest",
                  "--title", f"Ecoscribe {version}", "--notes-file", notes_arg])
    if code != 0:
        print(f"release: gh release create {tag} failed (above).")
        return 1
    print(f"{'(dry run) ' if sh.dry_run else ''}Released {tag} with the Windows installer. GitHub builds and attaches "
          "the Mac download (Actions: mac-release, about 20 minutes); the start check says so if it's missing.")
    return 0


def release_linux(sh: Shell, version: str, notes: Path | None) -> int:
    """The release made from Linux: no file of its own, GitHub builds the Linux and Mac downloads; the Windows .exe
    follows from the next Windows boot, which a ticket asks for."""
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
    exe = f"Ecoscribe-Setup-{version}.exe"
    sh(["bd", "create", f"--title={windows_ticket_title(version)}", "--type=task", "--priority=1", "--labels=release",
        f"--description=Release {tag} was made from Linux, without the Windows installer. Windows' self-update "
        f"ignores a release without its .exe, so Windows stays on the version before until it is attached.",
        f"--acceptance=On Windows: tools/build.py --installer --install passes the release gate; gh release upload "
        f"{tag} {exe} -R {GH_REPO}; Actions nogpu-release run for {tag}; tools/record_install.py."],
       note="the Windows half, for the next Windows boot")
    if sh(["bd", "sync"])[0] != 0:
        print("release: warning: bd sync failed; run it before ending the session.")
    print(f"{'(dry run) ' if sh.dry_run else ''}Released {tag} without a file of its own. GitHub builds and attaches "
          "the Linux download (Actions: linux-release, about 15 minutes) and the Mac one (mac-release, about 20 "
          f"minutes). The Windows installer follows on the next Windows boot ({windows_ticket_title(version)}).")
    return 0


def release_mac(sh: Shell, version: str, asset: Path) -> int:
    tag = f"v{version}"
    code, _ = sh(["gh", "release", "view", tag, "-R", GH_REPO, "--json", "tagName"], note="the Windows session makes it")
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
            f"- Getting started: [Windows]({base}/windows.md), [Mac]({base}/mac.md), [Linux]({base}/linux.md)\n")


def with_guides(notes: Path, version: str) -> Path:
    """A copy of the notes that ends with guides_section(); notes that already have it are used as they are."""
    text = notes.read_text(encoding="utf-8")
    if GUIDES_HEAD in text:
        return notes
    out = Path(tempfile.gettempdir()) / f"ecoscribe-release-notes-{version}.md"
    out.write_text(text.rstrip() + "\n\n" + guides_section(version), encoding="utf-8")
    return out


def main(argv: list[str] | None = None, shell: Shell | None = None) -> int:
    ap = argparse.ArgumentParser(description="Release step for Windows or Linux (creates) and Mac (adds the .dmg).")
    ap.add_argument("version", nargs="?", help="X.Y.Z (default: ecoscribe/__init__.py)")
    ap.add_argument("--platform", choices=("windows", "mac", "linux"), help="default: this computer")
    ap.add_argument("--notes", type=Path, help="release notes file (Windows; required unless --dry-run)")
    ap.add_argument("--asset", type=Path, help="the installer or .dmg (default: the build folder)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands, run none")
    a = ap.parse_args(argv)
    version = (a.version or tree_version()).lstrip("v")
    if not VERSION.fullmatch(version):
        ap.error(f"version {version!r} is not X.Y.Z")
    platform = a.platform or this_computer()
    if platform == "linux":
        if not a.dry_run:
            a.notes = a.notes or notes_from_whatsnew(version)
            if not (a.notes and a.notes.is_file()):
                print(f"release: no notes for {version}: add its entry to ecoscribe/whatsnew.py or pass --notes FILE.")
                return 1
            a.notes = with_guides(a.notes, version)
        sh = shell or Shell(a.dry_run)
        return release_linux(sh, version, a.notes)
    asset = a.asset or default_asset(platform, version)
    want = f"Ecoscribe-Setup-{version}.exe" if platform == "windows" else f"Ecoscribe-{version}.dmg"
    if asset.name != want:  # the apps' self-update and tools/in_step.py look for exactly this name
        print(f"release: the {platform} download must be named {want}, not {asset.name}.")
        return 1
    if not a.dry_run:
        if not asset.is_file():
            print(f"release: {asset} doesn't exist; build it first or pass --asset.")
            return 1
        if platform == "windows" and not a.notes:
            a.notes = notes_from_whatsnew(version)
        if platform == "windows" and not (a.notes and a.notes.is_file()):
            print(f"release: no notes for {version}: add its entry to ecoscribe/whatsnew.py (what Home shows after "
                  "the update) or pass --notes FILE.")
            return 1
        if platform == "windows":
            a.notes = with_guides(a.notes, version)
    elif platform == "windows":
        print(f"(dry run) the notes get a 'Guides for this version' section linking docs/ at v{version}.")
    sh = shell or Shell(a.dry_run)
    if platform == "windows":
        return release_windows(sh, version, asset, a.notes)
    return release_mac(sh, version, asset)


if __name__ == "__main__":
    sys.exit(main())
