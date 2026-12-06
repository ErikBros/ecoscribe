"""What Copy debug info, Copy crash report and the give-up report for Claude leave out (dictado-4w7f.6, .12).

`scrub` is the one owner of the home-folder and user-name rule: every text that leaves this computer goes through it.

The copied text gets pasted into chats, often by someone else than the person who sees it, so it carries no
user name, no folder path with one in it and no word list: the data folder is "the Ecoscribe folder", a user
name becomes <user>, and only the settings that differ from the defaults are listed, with lists as counts.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import tomllib
from dataclasses import fields
from pathlib import Path

# The same home-folder rule and allowlist as .gitleaks.toml's personal-home-path, the guard that keeps the public
# repo free of user names (tests/test_crash.py checks they stay the same).
HOME_RE = re.compile(r'''(?i)(?:[a-z]:[\\/]+users|/mnt/[a-z]/users|/users|/home)[\\/]+([a-z0-9][a-z0-9._-]{1,})''')
# A home folder's whole name: the guard's pattern, plus up to three more words when the name has spaces in it
# (a Users folder called First Last), so no part of the name stays. The extra words count only when a separator
# follows the last one; otherwise the name ends at the space and the words after it stay.
_HOME_FOLDER = re.compile(HOME_RE.pattern + r'''(?:(?:[ ][^\s\\/"]+){1,3}(?=[\\/]))?''')
ALLOW_RE = re.compile(r'''(?i)^(me|you|user|username|name|runner|runneradmin|public|default|shared|someone|example|alice|bob|test|tester|dev|ubuntu|vscode|appdata|x|a|b)$''')
FOLDER = "the Ecoscribe folder"
USER = "<user>"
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


def scrub(text: str, data_dir: Path | str | None = None, *, home: str | None = None,
          names=None, mark: str = USER) -> str:
    """The data folder as "the Ecoscribe folder", every home folder's owner and every user name (in a path or on
    its own) as `mark`. home: what a whole home folder becomes instead ("~" in the report for Claude); None keeps
    the folder and hides only its owner. names: the words never to write (default: this PC's user names)."""
    if data_dir:
        d = str(data_dir).rstrip("\\/")
        for form in {d, d.replace("\\", "/"), d.replace("/", "\\")}:
            text = re.sub(re.escape(form), FOLDER, text, flags=re.IGNORECASE)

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
