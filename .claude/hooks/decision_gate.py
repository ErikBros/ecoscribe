#!/usr/bin/env python3
"""Decision gate (dictado-4w7f.1): a file governed by a one-way decision can't be edited before its note is read.

Each note in docs/decisions/NNNN-*.md names the files it governs in its front matter (`governs: [path, glob/**]`).
When a note is a one-way door (`door: one-way`) and in force (`status: accepted`), an edit of one of those files is
BLOCKED until the note was read in this Claude session, and the block names the note to read. Two-way and proposed
notes block nothing, so auto mode gets no extra stops for small things. Ported from griego's decision gate
(greek-decisiones.py, itself built on its Anki map gate); one script, two hooks in .claude/settings.json:

  --mode read    PostToolUse on Read. Reading a note in docs/decisions/ marks it read for this session.
  --mode touch   PreToolUse on Edit|Write|MultiEdit|NotebookEdit. Editing a governed file whose note is unread is
                 denied, with every unread note listed. Once read, the edit passes silently.

Bash writes are not checked (this repo has no shell-command reader); the reviewer reads the notes for those.
The repo root is this file's checkout (each worktree gates its own files). ECOSCRIBE_DECISIONS_ROOT changes the
root and ECOSCRIBE_DECISION_GATE_MARKS the folder of read marks (tests/test_decision_gate.py uses both).
Bad input never blocks.
"""
import fnmatch
import glob
import json
import os
import re
import sys
import tempfile

ROOT = os.path.realpath(os.environ.get("ECOSCRIBE_DECISIONS_ROOT")
                        or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DEC = os.path.join(ROOT, "docs", "decisions")
MARKS = os.environ.get("ECOSCRIBE_DECISION_GATE_MARKS") or os.path.join(tempfile.gettempdir(), "ecoscribe-decision-gate")
NOTE = re.compile(r"^\d{4}-[\w-]+\.md$")


def mark_file(session):
    return os.path.join(MARKS, re.sub(r"[^\w-]", "_", session or "no-session"))


def read_notes(session):
    try:
        with open(mark_file(session), encoding="utf-8") as f:
            return set(f.read().split())
    except OSError:
        return set()


def header(text):
    """The --- ... --- block at the top (as tests/test_decisions.py reads it): str values, governs as a list."""
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    fields = {}
    for line in (m.group(1).splitlines() if m else []):
        line = line.split("#", 1)[0].rstrip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        if k == "governs":
            v = [x.strip().strip("'\"") for x in v.strip("[]").split(",") if x.strip()]
        fields[k] = v
    return fields


def one_way_notes():
    """[(file name, title, [patterns])] of the accepted one-way notes."""
    out = []
    for path in sorted(glob.glob(os.path.join(DEC, "*.md"))):
        name = os.path.basename(path)
        if not NOTE.match(name):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        h = header(text)
        if h.get("door") != "one-way" or h.get("status") != "accepted" or not h.get("governs"):
            continue
        title = re.search(r"^# (.+)$", text, re.M)
        out.append((name, title.group(1).strip() if title else name, h["governs"]))
    return out


def governed(rel, patterns):
    for p in patterns:
        p = p[2:] if p.startswith("./") else p
        if (p.endswith("/") and rel.startswith(p)) or fnmatch.fnmatchcase(rel, p):
            return True
    return False


def relative(path, cwd):
    """The path relative to the repo root, with forward slashes, or None when it is outside."""
    if not path:
        return None
    path = os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))
    if not path.startswith(ROOT + os.sep):
        return None
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def main():
    mode = sys.argv[sys.argv.index("--mode") + 1] if "--mode" in sys.argv[:-1] else ""
    try:
        d = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(d, dict):
        return 0
    tool, inp, session = d.get("tool_name", ""), d.get("tool_input") or {}, d.get("session_id", "")
    if mode == "read":
        path = os.path.realpath(inp.get("file_path", "")) if tool == "Read" and inp.get("file_path") else ""
        if path and os.path.dirname(path) == os.path.realpath(DEC) and NOTE.match(os.path.basename(path)):
            os.makedirs(MARKS, exist_ok=True)
            with open(mark_file(session), "a", encoding="utf-8") as f:
                f.write(os.path.basename(path) + "\n")
        return 0
    if mode != "touch" or tool not in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return 0
    rel = relative(inp.get("file_path") or inp.get("notebook_path") or "", d.get("cwd") or ROOT)
    if not rel:
        return 0
    done = read_notes(session)
    missing = [(name, title) for name, title, patterns in one_way_notes()
               if name not in done and governed(rel, patterns)]
    if not missing:
        return 0
    parts = [f"decision {name[:4]} ({re.sub(r'^[0-9]{4}[ ]+', '', title)}): docs/decisions/{name}"
             for name, title in missing]
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"This edit touches {rel}, governed by " + "; ".join(parts) + ". Read the note first (with the Read "
            "tool) and try again. It is a one-way decision: changing it is Erik's call, through a new note.")}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
