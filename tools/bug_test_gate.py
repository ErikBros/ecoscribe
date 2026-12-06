"""One test per bug: a commit that names a bug ticket and changes code also carries a test.

Runs from the commit-msg hook in .beads/hooks (ported from the same gate in the owner's other project). A commit
whose message names a `bug` ticket (dictado-...) and that stages app code (ecoscribe/, tools/, packaging/) must also
stage a test (tests/.../test_*.py or a tests/...mjs check), or say `no test: <why>` in the message.

    python3 tools/bug_test_gate.py <commit message file>    exit 1 = blocked

Ticket types come from `bd show <ids> --json` (only when a commit could be gated). If bd can't answer (not
installed, database busy) the gate warns and lets the commit through: a busy ticket store must not stop work.
Tests point BUG_TEST_GATE_TYPES at a JSON file {id: type} instead.
"""
import json
import os
import re
import subprocess
import sys

TICKET = re.compile(r"dictado-[a-z0-9]+(?:\.[0-9]+)*")
CODE = re.compile(r"^(ecoscribe|tools|packaging)/.+\.(py|js|mjs|html|css|sh|swift|ps1)$")
TEST = re.compile(r"(^|/)test_[^/]*\.py$|^tests/.+\.mjs$")
NO_TEST = re.compile(r"no test:\s*\S", re.I)


def missing_test(message, files, types_of):
    """The bug tickets this commit fixes without a test ([] when fine). `types_of(ids)` -> {id: issue_type}."""
    if NO_TEST.search(message):
        return []
    if not any(CODE.match(f) for f in files) or any(TEST.search(f) for f in files):
        return []
    ids = sorted(set(TICKET.findall(message)))
    if not ids:
        return []
    types = types_of(ids)
    return [t for t in ids if types.get(t) == "bug"]


def _bd_types(ids):
    def show(batch):
        r = subprocess.run(["bd", "show", *batch, "--json"], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "bd show failed")
        return {d["id"]: d.get("issue_type", "") for d in json.loads(r.stdout)}

    try:
        return show(ids)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.TimeoutExpired):
        pass
    out = {}
    for t in ids:  # one unknown id fails the whole batch: ask one by one
        try:
            out.update(show([t]))
        except (ValueError, KeyError, RuntimeError):
            continue
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"bug_test_gate: can't read ticket types ({e}); commit let through unchecked.", file=sys.stderr)
            return {}
    return out


def types_of(ids):
    path = os.environ.get("BUG_TEST_GATE_TYPES")
    if path:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return _bd_types(ids)


def main(argv):
    with open(argv[0], encoding="utf-8") as f:
        msg = "\n".join(l for l in f.read().splitlines() if not l.startswith("#"))
    files = subprocess.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True).stdout.split()
    bad = missing_test(msg, files, types_of)
    if bad:
        print(f"\nBLOCKED: this commit fixes bug {', '.join(bad)} and changes code, but adds or changes no test "
              "(tests/test_*.py, tests/ui/*.mjs).", file=sys.stderr)
        print("Add a test that failed before the fix, or write `no test: <why>` in the message.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
