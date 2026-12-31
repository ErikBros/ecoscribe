"""What's new, per version (dictado-owyk). One list feeds both places users read it: Home shows a card with
this version's lines once after an update, and tools/release.py writes the GitHub release notes from it. A
version bump adds its entry here (tests/test_whatsnew.py checks that the current version has one).

Every line is public text (it becomes the release notes): plain words, no names, no quotes of anyone's
dictation or meetings. `text` is optional (a short line is all title); `only` limits a line to "windows", "mac" or "linux".
`show` (dictado-3zfe) is where the feature lives, for Home's Show me: {"page": a window page, "y": how far down
that page it sits (0 top, 1 bottom, for the little map), "spots": [[selector, hint], ...], the first one on screen
gets the ring and its hint, plus "card" to open a Settings card's tab first}. The release notes leave it out.

State lives in <data dir>/whatsnew.json: {"seen": "X.Y.Z"}, the newest version whose card was shown and
closed. Pure apart from that file."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .updates import is_newer, parse

STATE = "whatsnew.json"
FIRST_CARD = "1.28.0"  # the first version with this card: a copy without whatsnew.json updated from before it
MAX_LINES = 6  # a card, not the release page: the rest is behind "All release notes"

NOTES: dict[str, list[dict]] = {
    "1.34.5": [
        {"title": "Meetings on Bluetooth headphones", "text": "the other side of the call is written down properly when "
         "the call also uses the headphones' microphone.", "only": "mac"},
        {"title": "Saving a meeting always ends", "text": "live text no longer freezes part way and holds up the save.",
         "only": "mac"},
        {"title": "Never, from the box that asks", "text": "a button there stops Ecoscribe asking about that app again."},
        {"title": "Updates reopen the window", "text": "an open window comes back on the new version, on the same page.",
         "only": "linux"},
    ],
    "1.34.4": [
        {"title": "Dictation always gives text", "text": "the speech engine starts even if the folder the app was "
         "opened from is gone.", "only": "linux"},
        {"title": "A clear sound warning", "text": "when the system's sound can't be reached, the app says so once.",
         "only": "linux"},
    ],
    "1.34.3": [
        {"title": "Microphones work again", "text": "the app opens the microphone you picked, Bluetooth headsets included.",
         "only": "linux"},
    ],
    "1.34.2": [
        {"title": "Links open again", "text": "links in the window, like All release notes, open in your browser.",
         "only": "linux"},
    ],
    "1.34.1": [
        {"title": "Dropdowns drawn in the window", "text": "every dropdown opens its list inside the window, in its "
         "colours and size.", "only": "linux"},
    ],
    "1.34.0": [
        {"title": "Never record", "text": "Settings > Meetings lists the call apps and pages that never start a "
         "recording or ask. Add an app, or a word from a browser window's title.",
         "show": {"page": "ajustes", "card": "never", "y": 0.3, "spots": [
             ["#never", "Apps and pages here never start a recording or ask."]]}},
    ],
    "1.33.2": [
        {"title": "Never record some apps", "text": "call apps listed under [meetings] not_call_apps in the settings "
         "file never start a recording or ask. A list in Settings follows."},
        {"title": "Web app windows", "text": "a page installed as its own app window counts as the browser's, so "
         "pages marked as not a call stay that way.", "only": "linux"},
    ],
    "1.33.1": [
        {"title": "Speaker names finish", "text": "a meeting's speaker names no longer wait again and again for the "
         "graphics card while Ecoscribe's own speaker add-on is the one using it."},
    ],
    "1.33.0": [
        {"title": "Ecoscribe on Linux", "text": "a per-user download for Linux on Wayland, made on KDE Plasma: "
         "dictation, meetings with call detection, and updates, on an NVIDIA card or the processor. The Linux guide "
         "has the steps."},
        {"title": "A busy graphics card", "text": "when another program fills the graphics card's memory, "
         "only that transcription runs on the processor; the next one uses the graphics card again."},
        {"title": "Keyboard access in setup", "text": "setup checks the dictation key can be read and fixes it "
         "behind the system password prompt.", "only": "linux"},
        {"title": "Read inside windows", "text": "a switch in Settings > Words, off by default.", "only": "linux"},
        {"title": "Speaker names", "text": "the speaker add-on installs on Linux too.", "only": "linux"},
    ],
    "1.32.0": [
        {"title": "Record while the last meeting saves", "text": "Record meeting stays on while a meeting "
         "says Saving: the new call records at once and the last transcript finishes after it."},
        {"title": "Finish later", "text": "on the Saving card, it stops the save now. The meeting shows its live text, "
         "and the full transcript is made once nobody has used the computer for 2 minutes."},
        {"title": "Heavy programs get the graphics card", "text": "while another heavy program uses the graphics card, "
         "a finished call's transcript waits for it and the meeting says so."},
        {"title": "Quit keeps your meeting", "text": "quitting Ecoscribe stops the recording cleanly; an unfinished "
         "meeting is transcribed at the next start."},
        {"title": "Ecoscribe says when it gives up", "text": "after 3 crashes in 10 minutes it stops restarting, tells "
         "you so and opens the folder with a report for Claude."},
        {"title": "Debug info without your names", "text": "Copy debug info leaves out your user name, folder paths "
         "and word lists."},
    ],
    "1.31.0": [
        {"title": "Your fixes test new speech models", "text": "editing a recent dictation in History keeps its "
         "recording and your fixed text on this computer, to test new speech models on your voice. Deleting the "
         "dictation deletes it."},
    ],
    "1.30.0": [
        {"title": "Install updates when you choose", "text": "Install now on Home gets the new version and installs it "
         "at once, then Ecoscribe opens again by itself. With Download by itself on, a pop-up asks Install now or Later."},
        {"title": "Tag a meeting from the list", "text": "+ Tag on a row adds a tag without opening the meeting.",
         "show": {"page": "reuniones", "y": 0.2, "spots": [  # dictado-ng5i.2: + Tag shows on a row under the pointer
             ["#r-list .r-row", "Point at a meeting and click + Tag to tag it right here."]]}},
        {"title": "History shows a dictation at once", "text": "with Insights on, a long dictation appears in History "
         "right after it's pasted, instead of a while later."},
        {"title": "Auto tags are off until you turn them on", "text": "rules you made are kept. Switch them on in Settings > Meetings.",
         "show": {"page": "ajustes", "card": "autotags", "y": 0.75, "spots": [  # dictado-ng5i.1: the opt-in switch
             ["#at-head", "Turn auto tags on here."]]}},
        {"title": "The pill shows the language you picked", "text": "press the dictation key + L while recording "
         "and the pill shows EL, ES, SV or EN next to the timer. On Auto it shows nothing."},
        {"title": "Open Ecoscribe always opens", "text": "a window that closed but stayed running in the background "
         "no longer blocks Open from the tray."},
    ],
    "1.29.0": [
        {"title": "Auto tags", "text": "tag one recurring meeting and Ecoscribe offers to tag every one; a meeting "
         "with people from another company suggests that company's tag. Off until you turn it on in Settings > Meetings.",
         "show": {"page": "ajustes", "card": "autotags", "y": 0.75, "spots": [  # dictado-ng5i.1: the opt-in switch
             ["#at-head", "Turn auto tags on here. Then tagging a meeting offers to tag the rest of the series."]]}},
        {"title": "Ask Claude about one tag", "text": "Claude can search, debrief and sum up only the meetings "
         "with one tag, like everything promised to one customer."},
    ],
    "1.28.1": [
        {"title": "Show me", "text": "a new feature on this list opens its screen and points at it, with a small "
         "map of where it is."},
    ],
    "1.28.0": [
        {"title": "Tags on meetings", "text": "label a meeting, for example by customer or recurring call, then pick "
         "a tag above the list to see only those. Search and Claude find tags too.",
         "show": {"page": "reuniones", "y": 0.2, "spots": [
             ["#r-tags", "Click a tag to see only those meetings."],
             ["#r-list > li", "Open a meeting and add a tag under its title."]]}},
        {"title": "What's new on Home", "text": "after an update, Home names what the new version brings, and the "
         "update notice says it before you install."},
    ],
    "1.27.0": [
        {"title": "Share in Slack", "text": "a meeting's Share menu copies the transcript as a Markdown file, named "
         "with the meeting, who spoke and how long, and opens Slack. Paste it in a chat to attach it."},
        {"title": "Meetings in another language", "text": "when a call sounds like a different language than the "
         "one picked, Ecoscribe offers to switch."},
        {"title": "Voice commands", "text": "pick the languages they work in."},
        {"title": "Drag the pill to move it", "only": "mac"},
        {"title": "Meetings follow the call's mic", "only": "mac"},
        {"title": "Speaker names during a call", "text": "when memory allows.", "only": "mac"},
        {"title": "The title bar follows Appearance", "only": "mac"},
    ],
}


def this_platform() -> str:
    if sys.platform == "darwin":
        return "mac"
    return "linux" if sys.platform.startswith("linux") else "windows"


def lines(version: str, platform: str | None = None) -> list[dict]:
    """The version's lines for this platform: [{"title", "text"}]."""
    platform = platform or this_platform()
    return [{"title": n["title"], "text": n.get("text", ""), **({"show": n["show"]} if n.get("show") else {})} for n in NOTES.get(str(version).lstrip("v"), [])
            if n.get("only") in (None, platform)]


def release_notes(version: str) -> str:
    """The GitHub release notes for a version: what's new on both, then each platform's own lines."""
    rows = NOTES.get(str(version).lstrip("v"), [])
    out = []
    for head, which in (("What's new", None), ("Windows", "windows"), ("Mac", "mac"), ("Linux", "linux")):
        part = [f"- **{n['title']}:** {n['text']}" if n.get("text") else f"- **{n['title']}**"
                for n in rows if n.get("only") == which]
        if part:
            out += ([""] if out else []) + [f"## {head}", ""] + part
    return "\n".join(out) + "\n" if out else ""


def load(data_dir: Path) -> dict:
    try:
        data = json.loads((Path(data_dir) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def mark_seen(data_dir: Path, version: str) -> None:
    p = Path(data_dir) / STATE
    tmp = p.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({"seen": str(version).lstrip("v")}), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def pending(data_dir: Path, current: str, updated: bool, platform: str | None = None) -> dict:
    """Home's card: {"version", "items"} when this copy was updated since the card was last closed; {} otherwise.
    updated: this isn't a fresh install (the welcome was finished). A fresh install marks the version seen and
    shows nothing: everything is new to them. An update from before this card existed (no whatsnew.json) shows
    every version since FIRST_CARD, so a jump from 1.27 to a later one still hears about 1.28's features.
    Several versions skipped: newest first, at most MAX_LINES lines."""
    current = str(current).lstrip("v")
    seen = load(data_dir).get("seen")
    if not parse(seen):
        if not updated:
            mark_seen(data_dir, current)
            return {}
        seen = None
    elif not is_newer(current, seen):
        return {}
    versions = sorted((v for v in NOTES if parse(v) and not is_newer(v, current) and (
        not is_newer(FIRST_CARD, v) if seen is None else is_newer(v, seen))), key=parse, reverse=True)
    items = [i for v in versions for i in lines(v, platform)][:MAX_LINES]
    if not items:
        return {}
    return {"version": current, "items": items}
