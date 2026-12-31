"""Orchestrator: idle <-> recording, plus a single transcription worker.

Recording and transcribing are decoupled: you can start the next dictation
while the previous one is still being transcribed; results land in order.
"""
from __future__ import annotations

import json
import logging
import queue
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from .deliver import set_clipboard_text
from .quality import dropout_seconds, too_short

log = logging.getLogger(__name__)
from .routing import LANG_NAMES  # any language or mix (dictado-ehs)

KEEP_AUDIO = 20  # dictations whose audio stays for Retry in History (dictado-a2r)
KEEP_UNHEARD_S = 10.0  # a recording this long with no words found in it is kept for Retry too (dictado-las5)
UNHEARD = object()  # what _process returns for one of those
SR = 16000
CLARITY_MAX_S = 30.0  # dictado-bl1a: longer ones get no clarity score (one Whisper window; past it the pass starts over)
PASTE_KEYS = "⌘V" if sys.platform == "darwin" else "Ctrl+V"  # dictado-cd2: the Mac's own words
UNDO_KEYS = "⌘Z" if sys.platform == "darwin" else "Ctrl+Z"
UNDO_S = 60.0  # dictado-ost: "scratch that" alone undoes the last paste this long after it, in the same window
NOT_PASTED = {"clipboard_busy": "Couldn't paste",
              "no_text_box": f"No text box here: copied, paste with {PASTE_KEYS}"}  # dictado-bhe


class App:
    LIVE_EVERY_S = 2.0  # dictado-live: one quick pass this often while recording
    def __init__(self, cfg, recorder, engine, deliver_fn, ui, gate=None, history_path: Path | None = None,
                 press_enter=None, screen=None, spool=None, window_title=None, app_id=None, undo=None,
                 window_now=None, copy_selection=None, target_app=None, press_tab=None):
        self.cfg = cfg
        self.recorder = recorder
        self.engine = engine
        self.deliver = deliver_fn
        self.ui = ui
        self.gate = gate
        self.history_path = history_path
        self.press_enter = press_enter or _press_enter
        self.press_tab = press_tab or _press_tab  # dictado-dy55: "next field"
        self.undo, self.window_now = undo, window_now  # dictado-ost: Ctrl+Z, the focused window (None: no undo)
        self._last_paste: tuple | None = None  # (window, when, text) of the last paste
        self.copy_selection = copy_selection  # dictado-ua2: Ctrl+C of the selection (None: no command mode)
        self._edit: str | None = None  # command mode: the selected text this recording will change
        self.spool = spool  # t0u.37: the recording on disk while it happens, for crash recovery
        self._window_title = window_title  # dictado-9jc.2: None -> ecoscribe.context.foreground_title
        self._app_id = app_id  # dictado-uee: read with the title (context.foreground_app) unless the title is given
        self._target_app = target_app  # dictado-h0m: the app in front before the paste (None: deliver.foreground_exe)
        self._screen_factory = screen  # None: ecoscribe.context.ScreenNames (read lazily, Windows only)
        self._screen = None
        self._live = None  # dictado-live: the pill's live transcript for the recording in progress
        self._quiet = False  # hold mode: the mic is on since the key went down, not announced yet
        self._by_hold = False  # this recording stops when the key is let go
        self.state = "idle"
        self._unheard = 0  # dictations in a row that heard nothing (dictado-99x)
        self.next_lang: str | None = None  # dictation-languages: forced for the next dictation (key + L)
        self.last_lang: str | None = None  # what the last dictation was in: close calls stay with it
        self.ready = True
        self.last_text = ""
        self._lock = threading.RLock()
        self._jobs: queue.Queue = queue.Queue()
        self._pending = 0
        self._timer: threading.Timer | None = None
        self._t_start = 0.0
        self._warned_cpu = False
        self.model_wait = None  # dictado-7t38: a PC without a GPU waits here for its model, the pill saying how far
        self._worker = threading.Thread(target=self._work, name="ecoscribe-worker", daemon=True)

    def start(self) -> None:
        self._worker.start()

    def shutdown(self) -> None:
        with self._lock:
            if self.state == "recording":
                self._cancel()
        self._jobs.put(None)

    # ---------- actions (any thread) ----------
    def on_action(self, action: str) -> None:
        with self._lock:
            if action in ("press", "tap", "hold", "release", "abort"):
                self._hold_action(action)
            elif action == "cancel" and self._quiet:
                self._drop_quiet()
            elif action == "toggle":
                if not self.ready:
                    self.ui.flash("Loading the model, one moment")
                elif self.state == "idle":
                    self._start()
                else:
                    self._stop()
            elif action == "cancel" and self.state == "recording":
                self._cancel()
            elif action == "lang":
                self.cycle_language()
            elif action == "repaste":  # off the key thread: the paste waits for the dictation key to be let go
                threading.Thread(target=self.paste_again, name="ecoscribe-repaste", daemon=True).start()
            elif action == "edit" and self.state == "recording" and self._edit is not None:
                self._stop()  # the Command mode keys again: done saying what to change (dictado-a1d)
            elif action == "edit":  # same: copying the selection waits for the key to be let go
                threading.Thread(target=self.begin_edit, name="ecoscribe-edit", daemon=True).start()

    def set_next_language(self, code: str | None) -> None:
        """The tray's 'Next dictation in': same as the key, picked directly (None = auto)."""
        with self._lock:
            self.next_lang = code or None
            which = "This dictation" if self.state == "recording" else "Next dictation"
            self.ui.flash(f"{which}: {LANG_NAMES.get(self.next_lang, 'auto')}", 2.5)

    def cycle_language(self) -> str | None:
        """Dictation key + L (or the tray): the next dictation's language, Auto -> each of your
        languages -> Auto. While recording it applies to this one (it's read at the stop)."""
        langs = list(getattr(self.cfg.whisper, "languages", []) or [])
        if len(langs) < 2:
            self.ui.flash("One language set: add more in Settings", 2.5)
            return self.next_lang
        order = [None, *langs]
        self.next_lang = order[(order.index(self.next_lang) + 1) % len(order)] if self.next_lang in order else None
        which = "This dictation" if self.state == "recording" else "Next dictation"
        self.ui.flash(f"{which}: {LANG_NAMES.get(self.next_lang, 'auto')}" if self.next_lang else f"{which}: auto", 2.5)
        log.info("next dictation language -> %s", self.next_lang or "auto")
        return self.next_lang

    def _hold_action(self, action: str) -> None:
        """Hold-to-talk (t0u.28): see keystate.py for what each action means."""
        if action == "press":
            if self.state == "idle":
                if not self.ready:
                    self.ui.flash("Loading the model, one moment")
                    return
                self._start(quiet=True)
        elif action == "tap":
            if self._quiet:
                self._announce()  # a tap: hands-free from here, as today
            elif self.state == "recording":
                self._stop()
        elif action == "hold":
            if self._quiet:
                self._by_hold = True
                self._announce()
        elif action == "release":
            if self._quiet:
                self._by_hold = True
                self._announce()
            if self._by_hold and self.state == "recording":
                self._stop()
        elif action == "abort":
            if self._quiet:
                self._drop_quiet()
            elif self._by_hold and self.state == "recording":
                self._cancel()

    def _drop_quiet(self) -> None:
        """The press was a shortcut (Right Ctrl+C): close the mic without a sound."""
        self.recorder.abort()
        self._discard_spool()
        if self.gate:
            self.gate.restore()
        self._end_recording()
        self._refresh_ui()
        log.info("quiet start dropped (shortcut)")

    def _announce(self) -> None:
        self._quiet = False
        self.ui.sound("start")
        self.ui.recording(self._t_start)

    def _start(self, quiet: bool = False) -> None:
        try:
            self._start_inner(quiet)
        except Exception:
            log.exception("could not start recording")
            try:
                self.recorder.abort()
            except Exception:
                pass
            self._discard_spool()
            if self.gate:
                self.gate.restore()
            self._end_recording()
            self.ui.sound("error")
            self.ui.flash("Couldn't start recording, see the log")
            self._refresh_ui()

    def _start_inner(self, quiet: bool = False) -> None:
        warm = getattr(self.engine, "warm", None)
        if warm:  # on-demand engine: load the model while the user talks
            warm()
        self._screen = None
        if getattr(self.cfg.text, "screen_names", False):
            try:  # read the window now, while the user talks: the names are ready by the stop
                if self._screen_factory is None:
                    from .context import ScreenNames
                    self._screen_factory = ScreenNames
                self._screen = self._screen_factory().start()
            except Exception:
                log.exception("screen names unavailable")
        if self.gate:
            self.gate.open()
        self.recorder.begin()
        if self.spool is not None and hasattr(self.recorder, "chunks_since"):
            try:
                self.spool.begin(self.recorder.chunks_since)
            except Exception:
                log.exception("spool unavailable for this recording")
        self.state = "recording"
        self._t_start = time.monotonic()
        self._quiet, self._by_hold = quiet, False
        self._start_live()
        if not quiet:
            self.ui.sound("start")
            self.ui.recording(self._t_start)
        self._timer = threading.Timer(self.cfg.limits.max_record_s, self._autostop)
        self._timer.daemon = True
        self._timer.start()
        log.info("recording started%s", " (key down)" if quiet else "")

    def _start_live(self) -> None:
        """The pill shows what it has heard so far (dictado-live): a quick pass every 2 s that
        steps aside whenever the model is loading or busy, so the paste never waits for it."""
        ui_cfg = getattr(self.cfg, "ui", None)
        if not (getattr(ui_cfg, "live_text", False) and getattr(ui_cfg, "overlay", True)
                and hasattr(self.engine, "preview") and hasattr(self.recorder, "chunks_since")
                and getattr(self.ui, "has_live", False)):  # no pill to show it on: no GPU spent
            return
        from .live import LivePreview
        multi = len(getattr(self.cfg.whisper, "languages", []) or []) > 1

        def preview(audio):
            r = self.engine.preview(audio, lang=self.next_lang, prefer=self.last_lang if multi else None)
            return r.text if r is not None else None

        def show(text):
            if not self._quiet:  # a held key that may still turn out to be a shortcut: stay quiet
                self.ui.live(text)
        try:
            self._live = LivePreview(self.recorder.chunks_since, preview, show, every_s=self.LIVE_EVERY_S).start()
        except Exception:
            log.exception("live text unavailable for this recording")
            self._live = None

    def _autostop(self) -> None:
        with self._lock:
            if self.state == "recording" and time.monotonic() - self._t_start >= self.cfg.limits.max_record_s - 0.05:
                log.info("max length reached, stopping")
                self._stop()

    def _end_recording(self):
        if self._live is not None:
            self._live.stop()
            self._live = None
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.state = "idle"
        self._quiet = self._by_hold = False

    def _stop(self) -> None:
        t_stop = time.monotonic()
        audio = self.recorder.end()
        if self.gate:
            self.gate.restore()
        self._end_recording()
        self.ui.sound("stop")
        audio_s = len(audio) / SR
        spooled = None
        if self.spool is not None:
            try:
                if audio_s < self.cfg.limits.min_audio_s:
                    self.spool.discard()
                else:
                    spooled = self.spool.finish(audio)
            except Exception:
                log.exception("spool finish failed")
        if audio_s < self.cfg.limits.min_audio_s:
            log.info("recording too short (%.2fs), discarded", audio_s)
            stream_ok = getattr(self.recorder, "last_stream_ok", True)  # sampled before end() closed it
            self.ui.flash("Too short" if audio_s > 0 or stream_ok else "No mic: see the log")
            self._refresh_ui()
            return
        self._pending += 1
        forced, self.next_lang = self.next_lang, None  # one dictation only
        edit, self._edit = self._edit, None
        self._jobs.put((audio, t_stop, self._screen, spooled, forced, edit))
        self._screen = None
        self._refresh_ui()

    def _discard_spool(self) -> None:
        if self.spool is not None:
            try:
                self.spool.discard()
            except Exception:
                log.exception("spool discard failed")

    def _cancel(self) -> None:
        self._edit = None
        self.recorder.abort()
        self._discard_spool()
        if self.gate:
            self.gate.restore()
        self._end_recording()
        self.ui.sound("cancel")
        self._refresh_ui()
        self.ui.flash("Cancelled")
        log.info("recording cancelled")

    def _refresh_ui(self) -> None:
        if self.state == "recording":
            return
        if self._pending:
            self.ui.busy()
        else:
            self.ui.idle()

    def copy_last(self) -> None:
        if self.last_text:
            set_clipboard_text(self.last_text, private=False)

    # ---------- worker ----------
    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            audio, t_stop, screen, spooled, forced, edit = job
            done, keep = None, False
            try:
                done = self._process_edit(audio, edit) if edit is not None else self._process(audio, t_stop, screen, forced)
            except Exception:
                log.exception("transcription/delivery failed")
                keep = True
                self.ui.flash("Error, see the log")
            finally:
                if done is UNHEARD:
                    done, keep = None, True
                # dictado-las5: the spool file goes once the recording is in History, as text or for its Retry;
                # when it can't be written there, the file stays and the next start tries again
                safe = self._keep_failed(audio) if keep else not done
                with self._lock:
                    self._pending -= 1
                    self._refresh_ui()
            if done:  # pasted, the pill idle: the history line now, its clarity when Insights is on
                res, audio, dr, words, to = done
                rid = self._history(res, audio, dr, to=to)  # dictado-h1vn.1: History never waits for clarity
                if rid or not self.history_path:
                    self._spool_done(spooled)
                scored = self._clarity(res, audio, words)
                if scored and rid:
                    self._add_scores(rid, scored)
            elif safe:
                self._spool_done(spooled)

    def _spool_done(self, spooled) -> None:
        if self.spool is not None:
            try:
                self.spool.done(spooled)
            except OSError:
                log.exception("spool file not removed")

    def _clarity(self, res, audio, words) -> dict | None:
        """dictado-9jc.1: how clearly this dictation was heard, from a second look after the paste. Only
        with Insights on, and never while another dictation waits: that one would wait ~0.3 s. A long or
        mixed-language one gets none: it would be transcribed all over again, and the next dictation waits."""
        if not getattr(self.cfg.ui, "insights", False) or not hasattr(self.engine, "word_confidence"):
            return None
        if len(audio) > CLARITY_MAX_S * SR or "+" in (res.lang or ""):
            return None
        with self._lock:
            if self._pending:
                return None
        try:
            from .coach import clarity
            return clarity(self.engine.word_confidence(audio, res.lang, words))
        except Exception:
            log.exception("clarity pass failed")
            return None

    def _process(self, audio, t_stop: float, screen=None, forced: str | None = None) -> None:
        words = screen.get(wait_s=0.15) if screen is not None else None
        multi = len(getattr(self.cfg.whisper, "languages", []) or []) > 1
        kw = {"words": words} if words else {}
        if forced:
            kw["lang"] = forced
        elif multi and self.last_lang:
            kw["prefer"] = self.last_lang
        if self.model_wait:
            self.model_wait()
        res = self.engine.transcribe(audio, **kw)
        if getattr(self.engine, "device", "cuda") == "cpu" and not self._warned_cpu:
            self._warned_cpu = True
            self.ui.flash("No GPU: slow mode")
        undo_on = getattr(self.cfg.text, "self_corrections", False) or getattr(self.cfg.text, "voice_commands", False)
        if res.text and undo_on:
            from .corrections import scratch_only
            from .text import undo_only
            if scratch_only(res.text) or (  # dictado-ost: "scratch that" alone takes back the last paste
                    getattr(self.cfg.text, "voice_commands", False)  # dictado-dy55: so does "undo that"
                    and undo_only(res.text, getattr(self.cfg.text, "voice_phrases", None),
                                  getattr(self.cfg.text, "voice_langs", None))):
                self.undo_last()
                return
        if res.text and getattr(self.cfg.text, "self_corrections", False):  # dictado-ehc: first, on what was said
            from .corrections import apply
            res = replace(res, text=apply(res.text, self.cfg))
            if not res.text:  # all of it scratched: nothing to paste, but it was heard
                self.ui.flash("Scratched", 1.2)
                log.info("dictation scratched")
                return
        key = None  # "enter" or "tab": pressed after the paste (voice commands)
        style = self._style()  # dictado-h0m: None unless per-app styles are on
        if res.text and getattr(self.cfg.text, "voice_commands", False) and (style is None or style["commands"]):
            from .text import voice_commands
            text, key = voice_commands(res.text, getattr(self.cfg.text, "voice_phrases", None),  # dictado-67v
                                       getattr(self.cfg.text, "voice_langs", None))  # dictado-gee5
            res = replace(res, text=text)
            if key and not text:  # only "send it" (submit what is in the box) or "next field"
                self._press(key)
                log.info("voice command: %s only", key)
                return
        if res.text and style is not None:  # before Replace and Snippets: what those write stays as written
            from .app_styles import apply
            res = replace(res, text=apply(res.text, style))
        if res.text:  # dictado-y52: "quote ... end quote" -> "..."
            from .text import spoken_quotes
            res = replace(res, text=spoken_quotes(res.text))
        if res.text and getattr(self.cfg.text, "replacements", None):  # dictado-b7u
            from .text import replacements
            res = replace(res, text=replacements(res.text, self.cfg.text.replacements))
        if res.text and getattr(self.cfg.text, "snippets", None):
            from .text import snippets
            res = replace(res, text=snippets(res.text, self.cfg.text.snippets))
        if not res.text:
            log.info("no speech (audio_s=%.2f speech_s=%.2f)", len(audio) / SR, res.speech_s)
            self._unheard += 1
            mic = _mic_label(getattr(self.recorder, "device_name", ""))
            self.ui.flash(f"Didn't hear you ({mic})" if mic else "Didn't hear you")
            if self._unheard >= 2:  # twice in a row: likely the wrong or a muted mic (dictado-99x)
                self.ui.prompt("nomic", mic or "the mic", None)
            return UNHEARD if len(audio) / SR >= KEEP_UNHEARD_S else None
        self._unheard = 0
        dr = self.deliver(res.text)
        to = self._audience(dr.target_exe)
        if key and dr.pasted:
            time.sleep(0.12)  # let the paste land before Enter submits it (or Tab leaves the field)
            self._press(key)
        stop_to_paste = int((time.monotonic() - t_stop) * 1000)
        self.last_text = res.text
        self._last_paste = (getattr(dr, "window", 0), time.monotonic(), res.text) if dr.pasted else None
        if res.lang and "+" not in res.lang:  # a mixed one ("es+el") says nothing about the next
            self.last_lang = res.lang
        note = self._speech_note(res, to) if dr.pasted else None
        if note:  # dictado-9jc.3: fillers and hedges in a message to a person (opt-in)
            self.ui.flash(f"✓ {str(res.lang).upper()} · {note}" if multi else note, 2.5)
        elif multi and dr.pasted:  # which language it heard, for a second
            self.ui.flash(f"✓ {str(res.lang).upper()}", 1.2)
        dropout_s = dropout_seconds(audio)
        log.info("delivered chars=%d lang=%s audio_s=%.2f speech_s=%.2f dropout_s=%.2f transcribe_ms=%d "
                 "stop_to_paste_ms=%d target=%s pasted=%s reason=%s", len(res.text), res.lang, len(audio) / SR,
                 res.speech_s, dropout_s, res.ms, stop_to_paste, dr.target_exe, dr.pasted, dr.reason)
        if too_short(res.text, len(audio) / SR):
            self._keep_suspect(audio, res, dropout_s)
        if not dr.pasted:
            self.ui.flash(NOT_PASTED.get(dr.reason, f"Copied: paste with {PASTE_KEYS}"), 4.0 if dr.reason == "no_text_box" else 2.0)
        return res, audio, dr, words, to

    def _press(self, key: str) -> None:
        (self.press_tab if key == "tab" else self.press_enter)()

    def undo_last(self) -> bool:
        """Takes back the last paste with the window's own undo, only in the window it went into and
        within UNDO_S: anywhere else Ctrl+Z would undo something the user typed."""
        last, self._last_paste = self._last_paste, None
        if (self.undo is None or not last or time.monotonic() - last[1] > UNDO_S
                or (self.window_now is not None and self.window_now() != last[0])):
            log.info("scratch that: nothing to take back here")
            self.ui.flash("Nothing to take back here", 2.0)
            return False
        ok = bool(self.undo())
        log.info("scratch that: last paste undone=%s", ok)
        self.ui.flash("Took back the last dictation" if ok else f"Couldn't take it back: press {UNDO_KEYS}", 2.0)
        return ok

    def begin_edit(self) -> None:
        """Command mode's keys (dictation key + E by default, dictado-ua2; the user's own since dictado-a1d): copy
        the selection, then record what to change. The tap that stops the recording (or the same keys again)
        sends both to Claude; the answer replaces the selection."""
        if self.copy_selection is None:
            self.ui.flash("Command mode isn't on this computer yet", 2.5)
            return
        if not getattr(self.cfg.text, "command_mode", False):
            self.ui.prompt("cmdoff", None, None)  # where to turn it on, with a button to the switch
            return
        with self._lock:
            if self.state != "idle" or not self.ready:
                return
        selection = self.copy_selection()
        if not selection or not selection.strip():
            self.ui.flash("Select some text first", 2.0)
            return
        with self._lock:
            if self.state != "idle":
                return
            self._edit = selection
            self._start()
            if self.state != "recording":
                self._edit = None
                return
        log.info("command mode: recording the instruction for %d selected chars", len(selection))
        self.ui.flash(f"Say what to change, then {self._edit_stop_hint()}", 2.5)

    def _edit_stop_hint(self) -> str:
        """'tap Right Ctrl', or 'press Ctrl+Shift+E again' when Command mode has a combo of its own (dictado-a1d)."""
        from . import hotkeys
        cmd = str(getattr(self.cfg.text, "command_key", "e") or "e")
        if "+" in cmd:
            return f"press {hotkeys.label(cmd)} again"
        try:
            return hotkeys.how(self.cfg.hotkey.key)
        except Exception:
            return "tap the key"

    def _process_edit(self, audio, selection: str) -> None:
        from .command_mode import EditError, edit, remember
        res = self.engine.transcribe(audio)  # the instruction
        kept = self.history_path.parent if self.history_path else None  # dictado-kgjf: the data folder
        try:
            new = edit(selection, res.text, self.cfg)
        except EditError as e:
            remember(kept, selection, res.text, error=str(e))
            log.info("command mode: nothing changed (%s)", e)
            self.ui.flash(f"{e}: nothing changed", 3.0)
            return None
        remember(kept, selection, res.text, result=new)
        dr = self.deliver(new)  # pasted over the selection, which is still selected
        log.info("command mode: %d -> %d chars target=%s pasted=%s reason=%s", len(selection), len(new),
                 dr.target_exe, dr.pasted, dr.reason)
        if dr.pasted:
            self._last_paste = (getattr(dr, "window", 0), time.monotonic(), new)
            self.ui.flash(f"Changed: {UNDO_KEYS} undoes it", 2.0)
        else:
            self.ui.flash(NOT_PASTED.get(dr.reason, f"Copied: paste with {PASTE_KEYS}"), 3.0)
        return None

    def paste_again(self) -> None:
        """Dictation key + R: the last dictation once more, at the cursor."""
        text = self.last_text
        if not text:
            self.ui.flash("Nothing to paste yet", 1.5)
            return
        dr = self.deliver(text)
        log.info("pasted again chars=%d target=%s pasted=%s reason=%s", len(text), dr.target_exe, dr.pasted, dr.reason)
        if dr.pasted:
            self._last_paste = (getattr(dr, "window", 0), time.monotonic(), text)
        else:
            self.ui.flash(NOT_PASTED.get(dr.reason, f"Copied: paste with {PASTE_KEYS}"), 2.0)

    def _speech_note(self, res, to: str) -> str | None:
        if to != "people" or not getattr(self.cfg.ui, "speech_feedback", False):
            return None
        from .coach import markers, pill_note
        return pill_note(markers(res.text, res.lang))

    def _readers(self) -> None:
        if self._window_title is None:
            from .context import foreground_app, foreground_title
            self._window_title, self._app_id = foreground_title, self._app_id or foreground_app

    def _style(self) -> dict | None:
        """dictado-h0m: the style of the kind of app in front right now (it gets the paste), or None
        when per-app styles are off. The title is only read to tell the kind; it isn't kept."""
        if not getattr(self.cfg.text, "per_app_styles", False):
            return None
        from . import app_styles
        try:
            self._readers()
            if self._target_app is None:
                from .deliver import foreground_exe
                self._target_app = foreground_exe
            app = (self._app_id() if self._app_id else "") or self._target_app()
            k = app_styles.kind(app, self._window_title())
        except Exception:
            log.debug("app kind unknown", exc_info=True)
            k = "other"
        log.info("app style: %s", k)
        return app_styles.table(getattr(self.cfg.text, "app_styles", None))[k]

    def _audience(self, target) -> str:
        """dictado-9jc.2: people / ai / other, from the app and (in a browser) the tab's title, read once
        right after the paste. Only the label is kept, never the title."""
        from .coach import audience
        try:
            self._readers()
            app = self._app_id() if self._app_id else ""
            return audience(app or target, self._window_title())
        except Exception:
            log.debug("audience unknown", exc_info=True)
            return audience(target)

    def _keep_suspect(self, audio, res, dropout_s: float) -> None:
        """Much less text than talking (50 s -> one sentence, 2026-10-07): keep the audio on this
        PC so the cause can be found (dropouts? the voice detector? the model?). Last 5 only."""
        base = self.spool.dir.parent if self.spool is not None else (self.history_path.parent if self.history_path else None)
        log.warning("short result: chars=%d audio_s=%.1f speech_s=%.1f dropout_s=%.1f lang=%s",
                    len(res.text), len(audio) / SR, res.speech_s, dropout_s, res.lang)
        if base is None:
            return
        try:
            d = base / "suspect"
            d.mkdir(parents=True, exist_ok=True)
            np.asarray(audio, np.float32).tofile(d / f"{time.strftime('%Y%m%d-%H%M%S')}-{res.lang}.f32")
            for old in sorted(d.glob("*.f32"))[:-5]:
                old.unlink()
        except Exception:
            log.exception("could not keep the short dictation's audio")

    def recover(self) -> int:
        """At start: dictations a crash cut off (left in the spool) go to History as
        'recovered', never pasted. One the engine fails on goes there too, to Retry (dictado-las5).
        Returns how many came back as text."""
        if self.spool is None:
            return 0
        n = 0
        for p in self.spool.leftovers():
            audio, handled = None, False
            try:
                audio = self.spool.read(p)
                handled = True
                if len(audio) / SR >= 0.5:
                    res = self.engine.transcribe(audio)
                    if res.text:
                        handled = bool(self._history(res, audio, None, recovered=True))
                        n += handled
                        log.warning("recovered a dictation cut off by a crash: chars=%d audio_s=%.1f",
                                    len(res.text), len(audio) / SR)
                    elif len(audio) / SR >= KEEP_UNHEARD_S:
                        handled = self._keep_failed(audio, recovered=True)
            except Exception:
                log.exception("recovering %s failed", p.name)
                handled = audio is not None and self._keep_failed(audio, recovered=True)
            if handled:  # else it stays for the next start
                self._spool_done(p)
        if n:
            self.ui.flash("Recovered what you were saying: it's in History", 6.0)
        return n

    def _recent_dir(self) -> Path:
        return self.history_path.parent / "recent"

    def _new_id(self) -> str:
        with self._lock:
            self._seq = getattr(self, "_seq", 0) + 1
            return f"{time.strftime('%Y%m%d-%H%M%S')}-{self._seq:03d}"

    def _keep_audio(self, rid: str, audio) -> bool:
        """The last KEEP_AUDIO dictations keep their audio on this computer, for Retry in History
        (dictado-a2r). 16 kHz 16-bit wav; older ones are deleted."""
        import wave
        try:
            d = self._recent_dir()
            d.mkdir(parents=True, exist_ok=True)
            pcm = (np.clip(np.asarray(audio, np.float32), -1, 1) * 32767).astype("<i2")
            with wave.open(str(d / f"{rid}.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes(pcm.tobytes())
            for old in sorted(d.glob("*.wav"))[:-KEEP_AUDIO]:
                old.unlink()
            return True
        except Exception:
            log.exception("could not keep the dictation's audio")
            return False

    def _keep_failed(self, audio, recovered: bool = False) -> bool:
        """A recording that gave no text (dictado-las5): its audio, then a History line without text, there for
        its Retry. True once both are on disk; until then the caller keeps the spool file."""
        if not self.history_path:
            return False
        rid = self._new_id()
        if not self._keep_audio(rid, audio):
            return False
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "text": "", "lang": None,
               "audio_s": round(len(audio) / SR, 2), "speech_s": 0.0, "ms": 0, "target": None, "pasted": False,
               "id": rid, "audio": True, "failed": True}
        if recovered:
            rec["recovered"] = True
        try:
            with self._lock, open(self.history_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("history write failed")
            return False
        log.warning("no text from a recording: kept for Retry id=%s audio_s=%.1f", rid, len(audio) / SR)
        return True

    def retry(self, rid: str, lang: str | None = None) -> dict:
        """History > Retry: transcribe a kept dictation again (in `lang`, or detected), replace its
        text in History and copy it. Never pastes: the cursor may be anywhere by now."""
        import wave
        f = self._recent_dir() / f"{Path(str(rid)).name}.wav" if self.history_path else None
        if f is None or not f.is_file():
            return {"ok": False, "error": "That dictation's audio isn't kept any more (only the last few are)."}
        with wave.open(str(f), "rb") as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32767
        res = self.engine.transcribe(audio, lang=lang) if lang else self.engine.transcribe(audio)
        if res.text:  # dictado-y52: "quote ... end quote" -> "..."
            from .text import spoken_quotes
            res = replace(res, text=spoken_quotes(res.text))
        if res.text and getattr(self.cfg.text, "replacements", None):  # dictado-b7u
            from .text import replacements
            res = replace(res, text=replacements(res.text, self.cfg.text.replacements))
        if res.text and getattr(self.cfg.text, "snippets", None):
            from .text import snippets
            res = replace(res, text=snippets(res.text, self.cfg.text.snippets))
        if not res.text:
            return {"ok": False, "error": "Still didn't hear anything in it."}
        self._replace_history(rid, res)
        try:
            set_clipboard_text(res.text)
        except Exception:
            log.exception("retry: clipboard write failed")
        log.info("retry id=%s lang=%s chars=%d", rid, res.lang, len(res.text))
        return {"ok": True, "text": res.text, "lang": res.lang}

    def delete_dictation(self, rid: str | None, ts: str | None = None) -> dict:
        """History > Delete (dictado-vfo): the line and its kept audio, under the history lock."""
        from . import histfile
        if not self.history_path:
            return {"ok": False, "error": "No history"}
        with self._lock:
            gone = histfile.delete(self.history_path, rid or None, ts or None)
        log.info("history: deleted id=%s gone=%s", rid, gone)
        return {"ok": True, "gone": gone}

    def edit_dictation(self, rid: str | None, ts: str | None, text: str) -> dict:
        """History > Edit (dictado-1ph): the new text, under the history lock."""
        from . import histfile
        if not self.history_path:
            return {"ok": False, "error": "No history"}
        with self._lock:
            done = histfile.edit(self.history_path, rid or None, ts or None, text)
        log.info("history: edited id=%s found=%s", rid, done)
        return {"ok": done} if done else {"ok": False, "error": "That dictation isn't in the history any more."}

    def _replace_history(self, rid: str, res) -> None:
        with self._lock:
            try:
                lines = self.history_path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return
            out = []
            for line in lines:
                try:
                    rec = json.loads(line)
                except ValueError:
                    out.append(line)
                    continue
                if isinstance(rec, dict) and rec.get("id") == rid:
                    rec.update(text=res.text, lang=res.lang, retried=True)
                    for k in ("clarity", "heard", "unsure", "failed"):  # those were about the old text
                        rec.pop(k, None)
                    line = json.dumps(rec, ensure_ascii=False)
                out.append(line)
            tmp = self.history_path.with_suffix(".tmp")
            tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
            from .sessions import replace_retry
            replace_retry(tmp, self.history_path)  # dictado-vsxt: a reader can hold it on Windows

    def _add_scores(self, rid: str, scored: dict) -> None:
        """clarity, heard, unsure onto a line already written (dictado-h1vn.1)."""
        from . import histfile
        try:
            with self._lock:
                histfile.merge(self.history_path, rid, scored)
        except OSError:
            log.exception("history clarity write failed")

    def _history(self, res, audio, dr, recovered: bool = False, to: str | None = None) -> str | None:
        if not self.history_path:
            return None
        rid = self._new_id()
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "text": res.text,
               "lang": res.lang, "audio_s": round(len(audio) / SR, 2), "speech_s": round(res.speech_s, 2),
               "ms": res.ms, "target": dr.target_exe if dr else None, "pasted": dr.pasted if dr else False}
        rec["id"], rec["audio"] = rid, True  # the wav follows right after the line (Retry)
        if recovered:
            rec["recovered"] = True
        if to:
            rec["to"] = to  # people / ai / other (dictado-9jc.2)
        try:
            with self._lock, open(self.history_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("history write failed")
            return None
        self._keep_audio(rid, audio)
        return rid


def _mic_label(name: str) -> str:
    """'Microphone (Anker PowerConf C20' -> 'Anker PowerConf C20', as Settings shows it."""
    import re
    m = re.match(r"^[^(]*\((.+?)\)?$", name or "")
    return m.group(1).strip() if m else (name or "")


def _press_enter() -> None:
    from .deliver import press_enter  # the platform's Enter key (deliver.py picks it)
    press_enter()


def _press_tab() -> None:
    from .deliver import press_tab  # the platform's Tab key, for "next field" (dictado-dy55)
    press_tab()
