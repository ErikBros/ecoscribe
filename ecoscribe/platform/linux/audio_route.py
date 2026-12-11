"""Which mic and which output a call app uses right now, on Linux (dictado-dbae.10; Windows: dictado-s1a, macOS:
dictado-7bw).

PipeWire lists every app's capture stream (pactl source-outputs) with the source it reads, and every playback
stream (sink-inputs) with the output it plays to. Devices are named by their description, the same names the
Linux mic list and the system track use (platform/linux/audio.py), so the meeting can switch to the call's mic or
record the call's output by name. Apps are named like the detector names them (detect.app_name).

Unlike the Mac's tap, the Linux system track records one output: a call playing to another one (a headset while
the default is the speakers) is worth knowing, so "out" is filled in too.
"""
from __future__ import annotations

import logging
import subprocess

from . import detect

log = logging.getLogger(__name__)
ACTIVE = 1  # playing or recording now (the Windows code's AudioSessionStateActive); a paused stream is 0
FLOWS = {1: ("source-outputs", "sources", "source"), 0: ("sink-inputs", "sinks", "sink")}


def sessions(flow: int, run=subprocess.run) -> list[tuple[str, str, int]]:
    """[(device description, app, state)] for every stream of `flow` (0 output, 1 input); state is ACTIVE unless
    the stream is paused. A capture on an output's monitor is not a mic and is left out."""
    streams_kind, devices_kind, key = FLOWS[flow]
    streams, devices = detect._pactl(streams_kind, run), detect._pactl(devices_kind, run)
    if not streams or not devices:
        return []
    names = {}
    for d in devices:
        if flow == 1 and (str(d.get("name", "")).endswith(".monitor")
                          or (d.get("properties") or {}).get("device.class") == "monitor"):
            continue
        names[d.get("index")] = str(d.get("description") or d.get("name") or "")
    out = []
    for s in streams:
        name, app = names.get(s.get(key)), detect._stream_app(s)
        if name and app and app not in detect.OWN:
            out.append((name, app, 0 if s.get("corked") else ACTIVE))
    return out


def pick(rows: list[tuple[str, str, int]], app: str) -> str | None:
    """The device `app` uses: one it is running on first, else any it has; None when it has none."""
    app = (app or "").lower()
    if not app:
        return None
    mine = [(name, state) for name, a, state in rows if (a or "").lower() == app]
    for name, state in mine:
        if state == ACTIVE:
            return name
    return mine[0][0] if mine else None


def call_devices(app: str, run=subprocess.run) -> dict:
    """{"mic": the source `app` records from, "out": the output it plays to}; None where unknown.
    Never raises: a meeting goes on without it."""
    out = {"mic": None, "out": None}
    try:
        out["mic"] = pick(sessions(1, run), app)
        out["out"] = pick(sessions(0, run), app)
    except Exception:
        log.debug("call devices not read", exc_info=True)
    return out
