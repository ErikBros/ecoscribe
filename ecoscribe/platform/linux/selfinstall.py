"""Linux's installer for selfupdate.py: the release's Ecoscribe-<version>-linux-x86_64.tar.gz, unpacked and installed
next to this version by its own install.sh (dictado-dbae.8).

command() writes a small sh script next to the download and returns how to start it. Started detached as the app
quits, the script:

1. waits for this version's processes to end, at most WAIT_S: after an Install now (relaunch) every one but the
   window (`--ui`), which shows the Installing screen meanwhile; at Quit every one;
2. checks the tarball's SHA-256 against the signed one, unpacks it into the updates folder, checks that it is one
   folder of the signed version (its name and its VERSION file) and only then runs its install.sh, which copies the new version beside this
   one and swaps the `current` link in one rename (this version stays as the one before); with
   ECOSCRIBE_LEAVE_WINDOW=1, so it leaves the window to step 3 (a hand-run install.sh reopens an open window on its
   page instead, dictado-uwga);
3. unless it ran at Quit, ends the old window and starts the new version with --after-update, so it opens on Home
   (installed or not: the user is never left without the app).

The new copy's start tells selfupdate.after_start whether it worked (the old version again = it didn't).
"""
from __future__ import annotations

import logging
import re
import shlex
import sys
from pathlib import Path

log = logging.getLogger(__name__)
WAIT_S = 120
AFTER_UPDATE = "--after-update"  # selfupdate.AFTER_UPDATE
_VERSION = re.compile(r"^Ecoscribe-(\d+\.\d+\.\d+)-linux-x86_64\.tar\.gz$")


def installed_dir(exe: str | None = None) -> Path | None:
    """This version's folder (…/ecoscribe/app/<version>/Ecoscribe), or None when not run from an install."""
    p = Path(exe or sys.executable).resolve()  # the version folder, also when started through the `current` link
    root = p.parent.parent
    if not getattr(sys, "frozen", False) and exe is None:
        return None
    if root.name != "app" or not (root / "current").exists():
        return None
    return p.parent


def script(tarball: Path, version_dir: Path, updates_dir: Path, relaunch: bool, version: str | None = None,
           sha256: str = "") -> str:
    """The sh script. This version's processes are found by their executable (/proc/<pid>/exe, which resolves the
    `current` link the app was started through), never by their command line, which names the link.
    version and sha256: the signed ones, which selfupdate.run_installer always gives (without them the version is the
    one in the tarball's name, and the hash isn't looked at again)."""
    q = shlex.quote
    if version is None:
        m = _VERSION.match(tarball.name)
        version = m.group(1) if m else ""  # no version: nothing is installed
    current = version_dir.parent / "current" / "Ecoscribe"
    if relaunch:
        busy = "[ -n \"$(old_pids nowindow)\" ]"
        end = f'''end_window
nohup {q(str(current))} {AFTER_UPDATE} >/dev/null 2>&1 &'''
    else:
        busy = "[ -n \"$(old_pids all)\" ]"
        end = ": # installed at Quit: stays closed"
    unpacked = updates_dir / "unpacked"
    return f"""#!/bin/sh
# Ecoscribe self-update (selfinstall.py). Runs after the app quits.
tarball={q(str(tarball))}
old={q(str(version_dir))}
dest={q(str(unpacked))}
version={q(version)}
sha256={q(sha256)}
exec >>{q(str(updates_dir / "install.log"))} 2>&1
echo "$(date '+%F %T') installing $tarball"
old_pids() {{  # all | nowindow | window: this version's processes, by the program they run
  for d in /proc/[0-9]*; do
    [ "$(readlink "$d/exe" 2>/dev/null)" = "$old/Ecoscribe" ] || continue
    ui=0; tr '\\0' '\\n' <"$d/cmdline" 2>/dev/null | grep -qx -- --ui && ui=1
    case "$1" in all) ;; nowindow) [ $ui = 0 ] || continue ;; window) [ $ui = 1 ] || continue ;; esac
    echo "${{d#/proc/}}"
  done
}}
busy() {{ {busy}; }}
end_window() {{  # the old window (--ui), which showed the Installing screen
  for p in $(old_pids window); do kill "$p"; done
  j=0
  while [ -n "$(old_pids window)" ] && [ $j -lt 10 ]; do sleep 0.5; j=$((j+1)); done
  for p in $(old_pids window); do kill -9 "$p"; done
}}
same_file() {{ [ -z "$sha256" ] || [ "$(sha256sum <"$tarball" | cut -d ' ' -f 1)" = "$sha256" ]; }}
right_version() {{  # one folder, named after the version, and its VERSION file says the same
  set -- "$dest"/Ecoscribe-*-linux-x86_64
  [ -n "$version" ] && [ $# = 1 ] && [ "$1" = "$dest/Ecoscribe-$version-linux-x86_64" ] &&
    [ "$(cat "$1/VERSION")" = "$version" ] || {{ echo "not version $version inside"; return 1; }}
}}
i=0
while busy && [ $i -lt {WAIT_S} ]; do sleep 1; i=$((i+1)); done
if busy; then echo "Ecoscribe still running after {WAIT_S} s: not installed"; else
  rm -rf "$dest" && same_file && mkdir -p "$dest" && tar -xzf "$tarball" -C "$dest" && right_version && \\
    ECOSCRIBE_LEAVE_WINDOW=1 sh "$dest"/Ecoscribe-*-linux-x86_64/install.sh --no-start && echo "installed" || \\
    echo "not installed"
  rm -rf "$dest"
fi
{end}
"""


def command(tarball: Path, updates_dir: Path, relaunch: bool, exe: str | None = None, version: str | None = None,
            sha256: str = "") -> list[str] | None:
    """["/bin/sh", <script>] to start detached, or None when this copy can't be replaced (not an install)."""
    d = installed_dir(exe)
    if d is None:
        log.warning("self-update: not an installed Ecoscribe (%s)", exe or sys.executable)
        return None
    s = Path(updates_dir) / "install.sh"
    s.write_text(script(Path(tarball), d, Path(updates_dir), relaunch, version, sha256), encoding="utf-8")
    return ["/bin/sh", str(s)]
