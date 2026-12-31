"""What Copy debug info, Copy crash report and the give-up report for Claude leave out (dictado-4w7f.6, .12).

`scrub` is the one owner of the home-folder and user-name rule: every text that leaves this computer goes through it.

The copied text gets pasted into chats, often by someone else than the person who sees it, so it carries no
user name, no folder path with one in it and no word list: the data folder is "the Ecoscribe folder", a user
name becomes <user>, and only the settings that differ from the defaults are listed, with lists as counts.
No meeting title either (dictado-9zeo.6): a session's folder keeps its date and time and loses the name after them,
an audio file keeps its type, and the titles of the meetings on this computer become <title> wherever they stand.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import tomllib
import unicodedata
from dataclasses import fields
from pathlib import Path
from urllib.parse import quote

# The same home-folder rule and allowlist as .gitleaks.toml's personal-home-path, the guard that keeps the public
# repo free of user names (tests/test_crash.py checks they stay the same).
HOME_RE = re.compile(r'''(?i)(?:[a-z]:[\\/]+users|/mnt/[a-z]/users|/users|/home)[\\/]+([a-z0-9][a-z0-9._-]{1,})''')
# A home folder's whole name: the guard's pattern, plus up to three more words when the name has spaces in it
# (a Users folder called First Last), so no part of the name stays. The extra words count only when a separator
# follows the last one; otherwise the name ends at the space and the words after it stay.
_HOME_FOLDER = re.compile(HOME_RE.pattern + r'''(?:(?:[ ][^\s\\/"]+){1,3}(?=[\\/]))?''')
ALLOW_RE = re.compile(r'''(?i)^(me|you|user|username|name|runner|runneradmin|public|default|shared|someone|example|alice|bob|test|tester|dev|ubuntu|vscode|appdata|x|a|b)$''')
FOLDER = "the Ecoscribe folder"
RECORDINGS = "the recordings folder"
USER = "<user>"
TITLE = "<title>"
# A session's folder, <date>_<time>_<slug>[-N] (sessions.create), and a file Download made from it: the day and time
# help, the slug is the title. A crash report's folder (<date>_<time with seconds>) has no slug and stays.
_SESSION = re.compile(r"(?<![0-9a-z])(\d{4}-\d{2}-\d{2}_\d{4}_+)[a-z0-9]+(?:-+[a-z0-9]+)*", re.IGNORECASE)
# An audio or video file by its path: an imported one is called what the user called it. A quote ends the name only
# when it closes one ("Ana's call.m4a" is one name).
_MEDIA = re.compile(r"""(?<=[/\\])((?:(?!['"](?:[\s,;:)\]}]|$))[^/\\\r\n]){1,200}?)"""
                    r"\.(mp3|m4a|wav|ogg|opus|flac|mp4|webm|mkv|mov|aac|wma|avi)(?![a-z0-9])", re.IGNORECASE | re.MULTILINE)
_OWN_AUDIO = {"mic", "system", "mix"}  # what a recorded meeting's own files are called (session_rec.py)
_OWN_AUDIO_DIR = re.compile(r"[/\\](?:recent|sounds|spool|voice-tests)[/\\]$", re.IGNORECASE)
# Words a log is made of. A title of only these (Meeting, the default one; Signal call) tells nothing, and taking it
# out would leave the log unreadable.
COMMON = frozenset("""a an and the of in on at to for with from by is no not new my it this that
meeting meetings call calls recording recordings audio video voice speech dictation transcript transcription summary
session sessions imported file files folder test untitled sesion prueba
error errors warning info debug critical exception traceback fatal failed line module
status state ready loading stopped running started saving done version platform health crash crashes freeze freezes
report reports log logs last recent settings config default data system main thread process worker model models
engine window app page home history screen speakers mic microphone sound device keyboard key hook text title language
lang idle start stop open close quit true false none null update download watchdog calendar search signal
ecoscribe dictado python linux windows macos mac kde slack teams msteams zoom discord whatsapp telegram skype facetime
chrome chromium firefox brave edge safari vivaldi google meet claude whisper nvidia cuda cpu gpu vad flac pid""".split())
HIDDEN = {"calendar_url": '"<removed>"'}  # a secret link
# Free text the user typed or picked (a person's name, a mic name, a folder): only that it is set
FREE_TEXT = {"my_name", "device", "title_prefix", "export_dir", "root", "models_root", "command_style_file"}
PATH_RE = re.compile(r"^(?:[a-z]:[\\/]|[\\/~]|\\\\)", re.IGNORECASE)


def _is_free_text(section: str, key: str, value) -> bool:
    if not isinstance(value, str):
        return False
    if key == "device" and section == "whisper":  # cuda / mlx / cpu, not a name
        return False
    return key in FREE_TEXT or bool(PATH_RE.match(value))


def _user_names() -> set[str]:
    names = {os.environ.get("USERNAME", ""), os.environ.get("USER", ""), Path.home().name}
    try:
        names.add(getpass.getuser())
    except Exception:  # no login name (a service account): the others still count
        pass
    return {n for n in names if len(n) >= 2 and not ALLOW_RE.match(n)}


def meeting_titles(*roots) -> set[str]:
    """What the sessions in these folders are called: the title, the calendar event's, the folder's name after its date
    and time (the first title: a rename keeps the folder) and an imported file's name. Only the ones that name
    something: not a title under 4 characters, one without 3 letters, or one made of the log's own words (COMMON)."""
    found = set()
    for root in dict.fromkeys(Path(r) for r in roots):
        try:
            dirs = [d for d in root.iterdir() if (d / "meta.json").is_file()]
        except OSError:
            continue
        for d in dirs:
            found.add(re.sub(r"^\d{4}-\d{2}-\d{2}_\d{4}_+", "", d.name))
            try:
                meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
                found |= {str(meta.get("title") or ""), str((meta.get("calendar") or {}).get("title") or "")}
                found |= {s for f in meta.get("audio_files") or [] if (s := Path(str(f)).stem) not in _OWN_AUDIO}  # keep.py
            except (OSError, ValueError, AttributeError, TypeError):
                pass
            try:
                found |= {f.stem for f in (d / "audio").iterdir() if f.stem not in _OWN_AUDIO}
            except OSError:
                pass
    return {t for t in (x.strip() for x in found) if len(t) >= 4 and sum(c.isalpha() for c in t) >= 3
            and not all(w in COMMON or w.isdigit() for w in re.findall(r"\w+", t.casefold()))}


def _written(title: str) -> set[str]:
    """A title as a log can hold it: as typed, in JSON, in a Python error's quotes, in a file link, as a file name;
    with its accents as one character or two (macOS file names)."""
    from .sessions import slug
    out = set()
    for t in {title, unicodedata.normalize("NFC", title), unicodedata.normalize("NFD", title)}:
        out |= {t, json.dumps(t, ensure_ascii=False)[1:-1], json.dumps(t)[1:-1], repr(t)[1:-1], quote(t)}
    s = slug(title)
    return out | ({s} if "-" in s else set())  # one bare word of it is the title itself


def _without_titles(text: str, titles: set[str]) -> str:
    def _file(m: re.Match) -> str:
        if m.group(1).lower() in _OWN_AUDIO or _OWN_AUDIO_DIR.search(m.string, max(0, m.start() - 20), m.start()):
            return m.group(0)
        return f"<file>.{m.group(2)}"

    text = _MEDIA.sub(_file, _SESSION.sub(lambda m: m.group(1) + TITLE, text))
    low = text.lower()
    here = sorted({w for t in titles for w in _written(t) if w.lower() in low}, key=len, reverse=True)  # longest first
    if here:  # whole titles only; an escaped line break before one is no letter of it
        text = re.sub(r"(?:(?<![^\W_])|(?<=\\[nrt]))(?:" + "|".join(map(re.escape, here)) + r")(?![^\W_])", TITLE, text,
                      flags=re.IGNORECASE)
    return text


def scrub(text: str, data_dir: Path | str | None = None, *, home: str | None = None,
          names=None, mark: str = USER, root: Path | str | None = None) -> str:
    """The data folder as "the Ecoscribe folder", every home folder's owner and every user name (in a path or on
    its own) as `mark`. home: what a whole home folder becomes instead ("~" in the report for Claude); None keeps
    the folder and hides only its owner. names: the words never to write (default: this PC's user names).
    root: the recordings folder when the user picked one ([transcribe] root). Meeting titles go too: the ones of the
    sessions in the data folder and in root, and any session folder's or audio file's name by its shape."""
    titles = meeting_titles(*([Path(data_dir) / "transcripts"] if data_dir else []), *([root] if root else []))
    if data_dir:
        d = str(data_dir).rstrip("\\/")
        for form in {d, d.replace("\\", "/"), d.replace("/", "\\")}:
            text = re.sub(re.escape(form), FOLDER, text, flags=re.IGNORECASE)
    if root and (r := str(root).rstrip("\\/")):
        for form in {r, r.replace("\\", "/"), r.replace("/", "\\")}:
            text = re.sub(re.escape(form) + r"(?![^\s\\/'\",;:)])", RECORDINGS, text, flags=re.IGNORECASE)
    text = _without_titles(text, titles)  # before the names: a title with the user's own name in it goes whole

    def _home(m: re.Match) -> str:
        cut = m.start(1) - m.start(0)
        if ALLOW_RE.match(m.group(0)[cut:]):
            return m.group(0)
        return home if home is not None else m.group(0)[:cut] + mark

    text = _HOME_FOLDER.sub(_home, text)
    names = _user_names() if names is None else {n for n in names if len(n) >= 2 and not ALLOW_RE.match(n)}
    for name in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", mark, text, flags=re.IGNORECASE)
    return text


def _count(value) -> str:
    if isinstance(value, dict):
        return f"{len(value)} {'entry' if len(value) == 1 else 'entries'}"
    unit = "word" if all(isinstance(v, str) for v in value) else "item"
    return f"{len(value)} {unit}{'' if len(value) == 1 else 's'}"


def settings_text(config_path: Path) -> str:
    """The settings that differ from the defaults, one per line; lists and tables as counts, never their words."""
    from . import config
    try:
        raw = tomllib.loads(Path(config_path).read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        return "(no config.toml: every setting is the default)"
    except (OSError, ValueError) as e:
        return f"(config.toml can't be read: {type(e).__name__})"
    defaults = config.Config()
    out = []
    for section, values in raw.items():
        if not isinstance(values, dict):
            out.append(f"{section}: (not a section)")
            continue
        target = getattr(defaults, section, None)
        known = {f.name for f in fields(target)} if target is not None else set()
        for key, value in values.items():
            if key in known and getattr(target, key) == value:
                continue
            note = "" if key in known else "  (unknown key)"
            if key in HIDDEN:
                out.append(f"{section}.{key} = {HIDDEN[key]}{note}")
            elif _is_free_text(section, key, value):
                out.append(f'{section}.{key} = "<set>"{note}')
            elif isinstance(value, (list, dict)):
                out.append(f"{section}.{key}: {_count(value)}{note}")
            else:
                out.append(f"{section}.{key} = {json.dumps(value, ensure_ascii=False, default=str)}{note}")
    return "\n".join(out) or "(every setting is the default)"
