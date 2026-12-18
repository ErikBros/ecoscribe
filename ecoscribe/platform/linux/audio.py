"""Mics and system audio on Linux, through PipeWire (dictado-dbae.9).

Mics: Settings lists PipeWire's sources by their description ("USB Audio Microphone"), monitors left out. A picked
mic is recorded through ALSA's "pipewire" device with PIPEWIRE_NODE naming the source, so the rest of the recorder
(sounddevice, 16 kHz mono) is the one Windows and the Mac use. No mic picked: the desktop's default source.

System audio (the other side of a call): pw-record of the default output's monitor, 16 kHz mono float32 straight
from PipeWire, which resamples. When the default output changes (headphones on), the next check starts a new
pw-record on the new one; a named output can be followed instead (the meeting follows the call's output).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time

from ...loopback import SR, Loopback as _Loopback

log = logging.getLogger(__name__)
DEFAULT_LABEL = "System default"
PCM = "pipewire"  # ALSA's PipeWire device, as PortAudio lists it
SYSTEM_PCMS = ("pipewire", "pulse", "default")  # ALSA devices that reach the sound server, not one raw card


def system_inputs(sd) -> list[str]:
    """The input devices that reach the system's sound server (dictado-diun). Empty when PortAudio's ALSA can't load
    the PipeWire plugin and sees raw cards only: then no mic opens (dictado-dw8m, 1.33.0 to 1.34.2)."""
    try:
        devices = list(sd.query_devices())
    except Exception:
        return []
    return [d["name"] for d in devices if d["name"] in SYSTEM_PCMS and d.get("max_input_channels", 0) > 0]


def audio_check(sd, out=print) -> int:
    """`Ecoscribe --audio-check`: 0 when a mic can open through the system's sound, else 1. Run after an install.
    Each system device must also take a 16 kHz mono input (PortAudio's check_input_settings, nothing recorded)."""
    names = system_inputs(sd)
    if not names:
        out("system sound: none reachable, so no mic can open")
        return 1
    errors = []
    for name in names:
        try:  # by index: a name is matched as a substring and may name several devices
            index = next(i for i, d in enumerate(sd.query_devices()) if d["name"] == name)
            sd.check_input_settings(device=index, samplerate=SR, channels=1)
            out(f"system sound: {', '.join(names)}; {name} opens at {SR} Hz")
            return 0
        except Exception as e:
            errors.append(f"{name}: {e}")
    out(f"system sound: {', '.join(names)} listed, but a mic can't open on them at {SR} Hz ({'; '.join(errors)})")
    return 1


def _pactl(what: str, run=subprocess.run) -> list[dict]:
    try:
        r = run(["pactl", "--format=json", "list", what], capture_output=True, text=True, timeout=3)
        return json.loads(r.stdout or "[]") if r.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []


def sources(run=subprocess.run) -> list[dict]:
    """The mics: {name, description}, no monitors of outputs."""
    out = []
    for s in _pactl("sources", run):
        name = str(s.get("name", ""))
        if not name or name.endswith(".monitor") or (s.get("properties") or {}).get("device.class") == "monitor":
            continue
        out.append({"name": name, "description": str(s.get("description") or name)})
    return out


def sinks(run=subprocess.run) -> list[dict]:
    return [{"name": str(s.get("name", "")), "description": str(s.get("description") or s.get("name", ""))}
            for s in _pactl("sinks", run) if s.get("name")]


def input_names(run=subprocess.run) -> list[str]:
    """What Settings offers as mics."""
    names = []
    for s in sources(run):
        if s["description"] not in names:
            names.append(s["description"])
    return names


def _default(kind: str, run=subprocess.run) -> str:
    try:
        r = run(["pactl", f"get-default-{kind}"], capture_output=True, text=True, timeout=3)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def default_sink(run=subprocess.run) -> str:
    return _default("sink", run)


def pick_mic(sd, want: str, run=subprocess.run, env=os.environ) -> tuple[int | None, str, bool]:
    """(PortAudio device index or None for the default, the mic's name, found). A picked mic is matched by its
    description (or part of it, as Windows matches names); the PipeWire device then records from that source."""
    want = (want or "").strip()
    if want:
        match = next((s for s in sources(run) if want.lower() in s["description"].lower()), None)
        if match:
            idx = next((i for i, d in enumerate(sd.query_devices())
                        if d["name"] == PCM and d.get("max_input_channels", 0) > 0), None)
            if idx is not None:
                env["PIPEWIRE_NODE"] = match["name"]
                return idx, match["description"], True
    env.pop("PIPEWIRE_NODE", None)
    default = _default("source", run)
    label = next((s["description"] for s in sources(run) if s["name"] == default), DEFAULT_LABEL) if default else \
        DEFAULT_LABEL
    return None, label, not want


class Loopback(_Loopback):
    """loopback.Loopback's contract on pw-record (the system track of a meeting)."""

    def __init__(self, clock=time.monotonic, check_s: float | None = 2.0, command=None, run=subprocess.run):
        super().__init__(pa_module=object(), clock=clock, check_s=check_s)  # no PyAudio on Linux
        self.command = command  # tests: a fake recorder
        self.run = run
        self._proc: subprocess.Popen | None = None
        self._target = ""

    def _sink(self) -> tuple[str, str]:
        """(node name, description) of the output to record: the wanted one if it's there, else the default."""
        all_sinks = sinks(self.run)
        if self.want:
            s = next((s for s in all_sinks if s["description"] == self.want or s["name"] == self.want), None)
            if s:
                return s["name"], s["description"]
        name = default_sink(self.run)
        return name, next((s["description"] for s in all_sinks if s["name"] == name), name)

    def _argv(self, target: str) -> list[str]:
        if self.command:
            return list(self.command)
        return ["pw-record", "--raw", "--target", target, "-P",
                "{ stream.capture.sink=true node.name=ecoscribe-system-audio node.dont-reconnect=true }",
                "--rate", str(SR), "--channels", "1", "--format", "f32", "-"]

    def _open(self) -> None:
        target, label = self._sink()
        self._gen += 1
        gen = self._gen
        self._rate, self._ch, self._resampler = SR, 1, None
        self._proc = proc = subprocess.Popen(self._argv(target), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                             stderr=subprocess.PIPE, bufsize=0)
        self._target, self.device_name = target, label
        threading.Thread(target=self._reader, args=(proc, gen), name="ecoscribe-sysaudio", daemon=True).start()
        threading.Thread(target=self._errors, args=(proc,), name="ecoscribe-sysaudio-err", daemon=True).start()
        log.info("system audio from %s", label or "the default output")

    def _reader(self, proc: subprocess.Popen, gen: int) -> None:
        rest = b""
        while True:
            data = proc.stdout.read(16384)
            if not data:
                return
            data = rest + data
            cut = len(data) - len(data) % 4
            rest = data[cut:]
            if cut and gen == self._gen:
                self._q.append((data[:cut], self.clock()))

    def _to_mono16k(self, data: bytes):
        import numpy as np
        return np.frombuffer(data, dtype=np.float32).copy()  # PipeWire already gives 16 kHz mono

    def _errors(self, proc: subprocess.Popen) -> None:
        for line in proc.stderr:
            log.warning("pw-record: %s", line.decode("utf-8", "replace").rstrip())

    def _close(self) -> None:
        p, self._proc = self._proc, None
        self._gen += 1
        if p is None:
            return
        try:
            p.terminate()
            p.wait(2)
        except Exception:
            p.kill()
            try:
                p.wait(2)
            except Exception:
                pass

    def check_device(self) -> None:
        """A new default output (or the wanted one appearing), or pw-record gone: start a new one."""
        p = self._proc
        target, _ = self._sink()
        if p is not None and p.poll() is None and target == self._target:
            return
        log.info("system audio: %s, starting pw-record again", "output changed" if p and p.poll() is None
                 else "recorder ended")
        with self._lock:
            self._close()
            self._drain()
            try:
                self._open()
            except Exception:
                log.exception("system audio not restarted")
