#!/usr/bin/env python3
"""Fail when Python code reads a name that has no value yet at that line (an UnboundLocalError once it runs).

    python3 tools/unbound_check.py [repo] [--recent]     (default: this repo)

Such a line only crashes when it runs, and ruff doesn't report it. This runs one basedpyright rule,
reportUnboundVariable, over the Python files git doesn't ignore. The "possibly unbound" rule stays off: mostly
false alarms. --recent reads only the files changed in the last 24 h, for tools/quick_tests.sh.

basedpyright comes through uvx (the first run downloads it). When it can't run, this prints NOT CHECKED and
passes, so being offline never blocks work.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

TOOL = "basedpyright==1.40.3"
RULE = "reportUnboundVariable"
LIMIT_S = 30  # the whole code takes about 11 s


def python_files(repo, recent):
    out = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                          "*.py"], capture_output=True, encoding="utf-8", check=True).stdout
    files = [os.path.join(repo, f) for f in out.split("\0") if f]
    files = [f for f in files if os.path.exists(f)]
    if recent:
        files = [f for f in files if time.time() - os.path.getmtime(f) < 86400]
    return files


def main(repo, recent=False):
    repo = os.path.realpath(repo)
    files = python_files(repo, recent)
    if not files:
        return 0
    with tempfile.TemporaryDirectory() as d:
        cfg = os.path.join(d, "pyrightconfig.json")
        with open(cfg, "w", encoding="utf-8") as f:
            # exclude is empty because its default skips hidden folders, and a worktree can sit in one
            json.dump({"typeCheckingMode": "off", RULE: "error", "useLibraryCodeForTypes": False,
                       "include": files, "exclude": []}, f)
        try:
            r = subprocess.run(["uvx", TOOL, "-p", cfg, "--outputjson"], capture_output=True, encoding="utf-8",
                               timeout=LIMIT_S)
            found = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            print(f"NOT CHECKED: {TOOL} did not run ({type(e).__name__})")
            return 0
    if not found["summary"]["filesAnalyzed"]:
        print("NOT CHECKED: no file was read")
        return 1
    bad = [x for x in found["generalDiagnostics"] if x.get("rule") == RULE]
    for x in bad:
        print(f"{os.path.relpath(x['file'], repo)}:{x['range']['start']['line'] + 1}: {x['message']}")
    return 1 if bad else 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--recent"]
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main(args[0] if args else here, "--recent" in sys.argv))
