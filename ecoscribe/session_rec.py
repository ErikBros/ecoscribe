"""Record a meeting: the mic and the system audio, to three FLACs, in step.

A pump (every 100 ms) reads both sources, writes mic.flac and system.flac as
they come, and writes mix.flac for the span both tracks have reached; that
same mixed span feeds the live chunker. If one source falls more than a second
behind (stream died, device missing) it is padded with silence, so the mix and
the live transcript never stall. A mic that can't open, or dies mid-meeting (dictado-wqq9), is tried again
every few seconds and recorded from the moment it works (dictado-swgc). The mic gate stays open for the whole session
(the user's mics are muted at volume 0) and is restored once at stop.
"""
from __future__ import annotations

import logging
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

from .chunker import Chunker
from .flacw import FlacWriter, mix

log = logging.getLogger(__name__)
SR = 16000
PUMP_S = 0.1
MAX_LAG_S = 1.0
RETRY_S = 3.0  # a mic that isn't recording is tried again this often, as dictation does (audio.Recorder)
FLUSH_EVERY = 10  # pumps (~1 s): what a crash can lose


class MicSource:
    """The Ecoscribe mic (by name, MME, 16 kHz mono), opened for the whole session."""

    def __init__(self, audio_cfg, sd_module=None):
        if sd_module is None:
            import sounddevice as sd_module
        self.cfg, self.sd = audio_cfg, sd_module
        self.device_name = ""
        self._stream = None
        self._lock = threading.Lock()
        self._buf: list[np.ndarray] = []
        self._level = 0.0

    def start(self) -> None:
        if self.cfg.host == "PipeWire":  # Linux: a PipeWire source by its description (dictado-dbae.9)
            from .platform.linux.audio import pick_mic
            idx, self.device_name, _ = pick_mic(self.sd, self.cfg.device)
        else:
            from .choose import pick_device
            idx = pick_device(list(self.sd.query_devices()), list(self.sd.query_hostapis()), self.cfg.device,
                              self.cfg.host)
            if idx is not None:
                self.device_name = self.sd.query_devices(idx)["name"]
            else:  # no name asked for (the Mac default) or not found: the system's default input
                try:
                    self.device_name = self.sd.query_devices(kind="input")["name"]
                except Exception:
                    self.device_name = "Windows default mic" if sys.platform == "win32" else "System default"

        def cb(indata, frames, t, status):
            block = np.array(indata[:, 0], np.float32, copy=True)
            self._level = float(np.sqrt(np.mean(block * block))) if len(block) else 0.0
            with self._lock:
                self._buf.append(block)
        self._stream = self.sd.InputStream(device=idx, samplerate=SR, channels=1, dtype="float32",
                                           blocksize=1600, callback=cb)
        self._stream.start()
        log.info("meeting mic=%s", self.device_name)

    def stop(self) -> None:
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                log.debug("mic close failed", exc_info=True)

    def alive(self) -> bool:
        """Its stream still runs. Not after the mic was unplugged or its driver gave up (dictado-wqq9)."""
        try:
            return self._stream is not None and bool(getattr(self._stream, "active", True))
        except Exception:  # PortAudio no longer knows the stream
            return False

    def switch(self, name: str) -> None:
        """Record `name` from now on (dictado-s1a): the meeting goes on, the pump pads the short gap."""
        import dataclasses
        self.stop()
        self.cfg = dataclasses.replace(self.cfg, device=name)
        self.start()

    def refresh(self) -> None:
        """Before another try: PortAudio lists the devices once, so a mic plugged in since then is only seen after
        it starts over. Linux needs none of it (pick_mic asks PipeWire). Only while no stream of ours is open."""
        if self.cfg.host == "PipeWire" or not hasattr(self.sd, "_initialize"):
            return
        try:
            self.sd._terminate()
        except Exception:
            log.debug("PortAudio was not running", exc_info=True)
        self.sd._initialize()

    def read(self) -> np.ndarray:
        with self._lock:
            buf, self._buf = self._buf, []
        return np.concatenate(buf) if buf else np.zeros(0, np.float32)

    def level(self) -> float:
        return min(1.0, self._level)


class _Silent:
    device_name = "no device"  # the meeting page: "It records no device, silent for 1:35"

    def start(self): pass
    def stop(self): pass
    def read(self): return np.zeros(0, np.float32)
    def level(self): return 0.0


def _close(src) -> None:
    try:
        if src is not None:
            src.stop()
    except Exception:
        log.debug("source close failed", exc_info=True)


class SessionRecorder:
    def __init__(self, session_dir: Path, mic_factory: Callable, loop_factory: Callable, gate=None,
                 on_chunk: Callable[[float, np.ndarray], None] | None = None, threaded: bool = True,
                 chunker: Chunker | None = None, retry_s: float = RETRY_S):
        self.dir = Path(session_dir)
        self.mic_factory, self.loop_factory = mic_factory, loop_factory
        self.gate, self.on_chunk, self.threaded = gate, on_chunk, threaded
        self.chunker = chunker or Chunker()
        self.warnings: list[str] = []
        self.mic = self.loop = None
        self._pend = {"mic": np.zeros(0, np.float32), "system": np.zeros(0, np.float32)}
        self._w: dict[str, FlacWriter] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._stopped = False
        self._gate_open = False
        self._pumps = 0
        self.retry_s = retry_s
        self._opening = threading.Lock()  # one mic opened at a time: a retry or a switch
        self._asked_mic = ""  # the mic a switch asked for that didn't open: tried before the usual one
        self._mic_joined = False  # a mic came in mid-meeting: its first sound is put at its own time

    def _source(self, factory, kind: str, warning: str):
        src = None
        try:
            src = factory()
            src.start()
            return src
        except Exception as e:
            log.warning("%s source failed: %s", kind, e)
            self.warnings.append(warning)
            _close(src)
            return _Silent()

    def _open_mic(self, name: str = "", fresh: bool = False):
        """A new mic source, recording `name` ("" = the usual one), or None. Caller holds _opening."""
        src = None
        try:
            src = self.mic_factory()
            if fresh and hasattr(src, "refresh"):
                src.refresh()
            if name:
                src.switch(name)
            else:
                src.start()
            return src
        except Exception as e:
            log.debug("mic %s still doesn't open: %s", name or "(the usual one)", e)
            _close(src)
            return None

    def _join_mic(self, src) -> bool:
        """Record `src` from now on, unless the meeting stopped while it opened."""
        with self._lock:
            if not self._stop.is_set():
                self.mic, self._mic_joined = src, True
                return True
        _close(src)
        return False

    def _mic_works(self) -> bool:
        return not isinstance(self.mic, _Silent) and getattr(self.mic, "alive", lambda: True)()

    def _drop_mic(self) -> None:
        """The mic stopped working: record silence, as if it had never opened, until one opens. Caller holds _opening."""
        with self._lock:
            old, self.mic = self.mic, _Silent()
        _close(old)

    def retry_mic(self) -> bool:
        """One more try at a mic that isn't recording. True when it records from now on."""
        if self._mic_works() or self._stop.is_set():
            return False
        with self._opening:
            if self._mic_works() or self._stop.is_set():
                return False  # a switch got there first, or the meeting stopped
            if not isinstance(self.mic, _Silent):
                log.warning("the meeting's mic died: %s", getattr(self.mic, "device_name", ""))
                self._drop_mic()
            src = (self._asked_mic and self._open_mic(self._asked_mic, fresh=True)) or self._open_mic(fresh=True)
            if not src or not self._join_mic(src):
                return False
        log.info("the meeting's mic works now: recording %s", getattr(src, "device_name", ""))
        return True

    def _retry_loop(self) -> None:
        while not self._stop.wait(self.retry_s):
            try:
                self.retry_mic()
            except Exception:
                log.exception("mic retry failed")

    def start(self) -> None:
        audio = self.dir / "audio"
        audio.mkdir(parents=True, exist_ok=True)
        self._w = {k: FlacWriter(audio / f"{k}.flac") for k in ("mic", "system", "mix")}
        if self.gate:
            self._gate_open = True
            self.gate.open()
        self.mic = self._source(self.mic_factory, "mic", "No mic: recording only the computer's audio")
        self.loop = self._source(self.loop_factory, "system", "No computer audio: recording only the mic")
        if self.threaded:
            self._thread = threading.Thread(target=self._run, name="ecoscribe-session-rec", daemon=True)
            self._thread.start()
            threading.Thread(target=self._retry_loop, name="ecoscribe-mic-retry", daemon=True).start()

    def _run(self) -> None:
        nxt = time.monotonic()
        while not self._stop.is_set():
            nxt += PUMP_S
            try:
                self.pump()
            except Exception:
                log.exception("session pump failed")
            self._stop.wait(max(0.0, nxt - time.monotonic()))

    def pump(self, final: bool = False) -> None:
        with self._lock:
            blocks = {"mic": self.mic.read(), "system": self.loop.read()}
            if self._mic_joined and len(blocks["mic"]):
                # The mic's track may be up to MAX_LAG_S behind: both blocks end now, so the gap goes before its sound
                self._mic_joined = False
                gap = (len(self._pend["system"]) + len(blocks["system"])) - (len(self._pend["mic"]) + len(blocks["mic"]))
                if gap > 0:
                    blocks["mic"] = np.concatenate([np.zeros(gap, np.float32), blocks["mic"]])
            for k, block in blocks.items():
                if len(block):
                    self._w[k].write(block)
                    self._pend[k] = np.concatenate([self._pend[k], block])
            m, y = self._pend["mic"], self._pend["system"]
            lag = abs(len(m) - len(y))
            if final or lag > MAX_LAG_S * SR:  # pad the lagging track so the mix keeps moving
                short = "mic" if len(m) < len(y) else "system"
                pad = np.zeros(lag, np.float32)
                self._w[short].write(pad)
                self._pend[short] = np.concatenate([self._pend[short], pad])
                m, y = self._pend["mic"], self._pend["system"]
            n = min(len(m), len(y))
            if not n:
                return
            mixed = mix(m[:n], y[:n])
            self._pend["mic"], self._pend["system"] = m[n:], y[n:]
            self._w["mix"].write(mixed)
            self._pumps += 1
            if self._pumps % FLUSH_EVERY == 0:
                for w in self._w.values():
                    w.flush()
            ready = self.chunker.push(mixed)  # under the lock: the final pump in stop() may race the thread
        for t0, audio in ready:
            self._emit(t0, audio)

    def _emit(self, t0, audio) -> None:
        if self.on_chunk:
            try:
                self.on_chunk(t0, audio)
            except Exception:
                log.exception("on_chunk failed")

    def levels(self) -> tuple[float, float]:
        return (self.mic.level() if self.mic else 0.0, self.loop.level() if self.loop else 0.0)

    def mic_off(self) -> bool:
        """No mic is being recorded: it didn't open (dictado-swgc), or it died (dictado-wqq9)."""
        return isinstance(self.mic, _Silent)

    def names(self) -> tuple[str, str]:
        """The devices recorded now: (mic, output), as Windows names them."""
        loop = getattr(self.loop, "device_name", "") or ""
        return getattr(self.mic, "device_name", "") or "", loop.removesuffix(" [Loopback]")

    def switch(self, kind: str, name: str) -> bool:
        """Record `name` for `kind` ("mic" or "system") from now on, in the same meeting (dictado-s1a)."""
        if kind == "mic" and name:
            return self._switch_mic(name)
        src = self.loop
        fn = getattr(src, "switch", None)
        if fn is None or not name:
            return False
        try:
            fn(name)
            log.info("meeting %s switched to %s", kind, name)
            return True
        except Exception:
            log.exception("meeting %s couldn't switch to %s", kind, name)
            return False

    def _switch_mic(self, name: str) -> bool:
        if not self._opening.acquire(timeout=5):
            log.warning("meeting mic: %s asked for while another is still opening", name)
            return False
        try:
            self._asked_mic = name
            if isinstance(self.mic, _Silent):  # it never opened: start on this one (dictado-swgc)
                src = self._open_mic(name)
                ok = src is not None and self._join_mic(src)
            elif not hasattr(self.mic, "switch"):
                return False
            else:
                try:
                    self.mic.switch(name)
                    with self._lock:
                        ok = self._mic_joined = True
                except Exception:
                    log.exception("the mic didn't switch")
                    self._drop_mic()  # its old device is closed by now: the retry brings one back
                    ok = False
        finally:
            self._opening.release()
        log.info("meeting mic %s %s", "switched to" if ok else "couldn't switch to", name)
        return ok

    def stop(self) -> dict:
        if self._stopped:
            return self._durations()
        self._stopped = True
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        try:
            self.pump(final=True)
        except Exception:
            log.exception("final pump failed")
        with self._lock:
            rest = self.chunker.flush()
        if rest:
            self._emit(*rest)
        for src in (self.mic, self.loop):
            try:
                src and src.stop()
            except Exception:
                log.exception("source stop failed")
        for w in self._w.values():
            w.close()
        if self.gate and self._gate_open:
            self._gate_open = False
            self.gate.restore()
        return self._durations()

    def _durations(self) -> dict:
        return {k: round(w.samples / SR, 2) for k, w in self._w.items()}
