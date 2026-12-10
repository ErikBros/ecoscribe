"""history.jsonl edits that rewrite the file (dictado-vfo, dictado-1ph): one place for the atomic rewrite.

The background app appends a line per dictation under its lock and calls these under the same
lock; the window calls them only when the background app isn't running."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .sessions import replace_retry

VOICE_TESTS = "voice-tests"  # dictado-2zln: corrected dictations, audio + the right text, for speech model checks
VOICE_TESTS_MAX = 400  # newest only: about 0.3 GB of 16 kHz audio at most


def _rewrite(path: Path, rid: str | None, ts: str | None, change) -> bool:
    """Rewrite the first line with this id (or, for an old line without one, this timestamp):
    change(rec) returns the new record, or None to drop it. True when a line matched."""
    if not rid and not ts:
        return False
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    out, hit_one = [], False
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            out.append(line)
            continue
        hit = isinstance(rec, dict) and ((rid and rec.get("id") == rid) or (not rid and not rec.get("id") and rec.get("ts") == ts))
        if hit and not hit_one:
            hit_one = True
            rec = change(rec)
            if rec is None:
                continue
            line = json.dumps(rec, ensure_ascii=False)
        out.append(line)
    if not hit_one:
        return False
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + ("\n" if out else ""), encoding="utf-8")
    replace_retry(tmp, path)  # dictado-vsxt: History reading the file on Windows would make a plain replace fail
    return True


def delete(path: Path, rid: str | None = None, ts: str | None = None) -> bool:
    """Drop the dictation with this id (or, for an old line without one, this timestamp) and its
    kept audio (recent/<id>.wav). True when a line went."""
    if not _rewrite(path, rid, ts, lambda rec: None):
        return False
    if rid:
        name = Path(str(rid)).name
        for f in (Path(path).parent / "recent" / f"{name}.wav", Path(path).parent / VOICE_TESTS / f"{name}.wav",
                  Path(path).parent / VOICE_TESTS / f"{name}.json"):
            try:
                f.unlink()
            except OSError:
                pass
    return True


def edit(path: Path, rid: str | None, ts: str | None, text: str) -> bool:
    """History > Edit (dictado-1ph): the dictation's new text. The scores were about the old one."""
    before = {}

    def change(rec):
        before.update(rec)
        rec.update(text=text, edited=True)
        for k in ("clarity", "heard", "unsure"):
            rec.pop(k, None)
        return rec
    if not _rewrite(path, rid, ts, change):
        return False
    if rid:
        _keep_voice_test(Path(path).parent, Path(str(rid)).name, before, text)
    return True


def _keep_voice_test(folder: Path, name: str, rec: dict, text: str) -> None:
    """A corrected dictation whose audio is still kept: the audio, the right text and what the engine heard,
    on this computer only (dictado-2zln). A later edit moves the right text; what was heard stays the first."""
    wav, vt = folder / "recent" / f"{name}.wav", folder / VOICE_TESTS
    meta = vt / f"{name}.json"
    try:
        old = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if old is None and (not wav.exists() or text.strip() == str(rec.get("text", "")).strip()):
        return
    try:
        vt.mkdir(exist_ok=True)
        if old is None:
            shutil.copyfile(wav, vt / f"{name}.wav")
        out = {"text": text, "heard": (old or {}).get("heard", rec.get("text", "")),
               "lang": rec.get("lang"), "ts": rec.get("ts")}
        meta.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        clips = list(vt.glob("*.wav"))
        if len(clips) > VOICE_TESTS_MAX:
            for f in sorted(clips, key=_clip_age)[:-VOICE_TESTS_MAX]:
                f.unlink(missing_ok=True)
                f.with_suffix(".json").unlink(missing_ok=True)
    except OSError:
        pass  # the edit itself went through; a test clip is a nice-to-have


def _clip_age(wav: Path) -> tuple[float, str]:
    """Oldest first: the clip's file time, then its record's time. Linux file times move in steps of a few ms, so
    clips kept in one step tie on the first (dictado-hx6s)."""
    try:
        ts = str(json.loads(wav.with_suffix(".json").read_text(encoding="utf-8")).get("ts") or "")
    except (OSError, ValueError, AttributeError):
        ts = ""
    return wav.stat().st_mtime, ts


def merge(path: Path, rid: str, fields: dict) -> bool:
    """Add fields to the dictation with this id (dictado-h1vn.1: its clarity, after the line went in)."""
    def change(rec):
        if rec.get("edited") or rec.get("retried"):
            return rec  # the scores were about the text before the edit or retry
        rec.update(fields)
        return rec
    return _rewrite(path, rid, None, change)
