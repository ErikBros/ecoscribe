"""Keyboard access on Linux, for setup's permissions step (dictado-dbae.15).

Ecoscribe reads the dictation key from /dev/input/event* and types the paste through /dev/uinput. Most gaming and
desktop distributions give the logged-in user both; elsewhere the user must join the "input" group (and /dev/uinput
needs a rule). status() says which works; fix() does it in one go behind the system's own password prompt (pkexec),
after which the user logs out and in once. The same one line for a terminal is in COMMAND.
"""
from __future__ import annotations

import glob
import logging
import os
import shlex
import shutil
import subprocess

from ... import private

log = logging.getLogger(__name__)

KEYS = ("keyboard", "typing")
LABELS = {"keyboard": "Dictation key", "typing": "Typing into apps"}
COMMAND = "sudo usermod -aG input $USER"
UDEV_RULE = "/etc/udev/rules.d/70-ecoscribe-uinput.rules"


def status(devices=None, uinput: str = "/dev/uinput") -> dict:
    """{"keyboard": can read an input device, "typing": can write /dev/uinput}."""
    devs = glob.glob("/dev/input/event*") if devices is None else devices
    return {"keyboard": any(os.access(d, os.R_OK) for d in devs),
            "typing": os.access(uinput, os.W_OK)}


def rows(st: dict | None = None) -> list[dict]:
    """Setup's rows, only when something is missing (then both, so the one that works shows its tick)."""
    st = status() if st is None else st
    if all(st.get(k) for k in KEYS):
        return []
    return [{"key": k, "label": LABELS[k], "granted": bool(st.get(k)), "ask": bool(shutil.which("pkexec"))}
            for k in KEYS]


def fix_script(user: str) -> str:
    """Root's part: the input group (on image-based systems like Fedora Atomic the group lives in /usr/lib/group and
    must be copied to /etc/group first), and /dev/uinput for the logged-in user (uaccess) with its module loaded."""
    u = shlex.quote(user)
    return "\n".join([
        "set -e",
        "if ! grep -q '^input:' /etc/group && grep -q '^input:' /usr/lib/group 2>/dev/null; then",
        "  grep '^input:' /usr/lib/group >> /etc/group",
        "fi",
        f"usermod -aG input {u}",
        f"printf '%s\\n' 'KERNEL==\"uinput\", SUBSYSTEM==\"misc\", TAG+=\"uaccess\", OPTIONS+=\"static_node=uinput\"' > {UDEV_RULE}",
        "printf 'uinput\\n' > /etc/modules-load.d/ecoscribe-uinput.conf",
        "modprobe uinput || true",
        "udevadm control --reload || true",
        "udevadm trigger --sysname-match=uinput || true",
    ])


def fix(user: str | None = None, run=subprocess.run) -> dict:
    """Run the fix as root through pkexec (the desktop asks for the password). {"ok", "cancelled", "relogin"}."""
    if not shutil.which("pkexec"):
        return {"ok": False, "cancelled": False, "relogin": False, "command": COMMAND}
    user = user or os.environ.get("USER") or os.getlogin()
    try:
        from .desktop import system_env  # {T}: pkexec's agent and the shell get the system's libraries
        r = run(["pkexec", "sh", "-c", fix_script(user)], capture_output=True, text=True, timeout=300, env=system_env(),
                umask=private.child_umask())
    except Exception:
        log.exception("keyboard access fix failed")
        return {"ok": False, "cancelled": False, "relogin": False, "command": COMMAND}
    if r.returncode in (126, 127):  # pkexec: dismissed or not authorised
        return {"ok": False, "cancelled": True, "relogin": False, "command": COMMAND}
    if r.returncode != 0:
        log.warning("keyboard access fix: rc=%s %s", r.returncode, (r.stderr or "")[-300:])
        return {"ok": False, "cancelled": False, "relogin": False, "command": COMMAND}
    return {"ok": True, "cancelled": False, "relogin": True, "command": COMMAND}
