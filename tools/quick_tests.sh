#!/usr/bin/env bash
# Fast checks (about 15 s) that Claude's finish check runs after a turn that edited app code
# (.claude/quick-tests.json). The full suites stay in CLAUDE.md "Build & test" and CI.
#   tools/quick_tests.sh py    core unit tests on Windows Python (from WSL), or the dev venv on native Linux
#                              (first: a name read before it is set, tools/unbound_check.py, today's files)
#   tools/quick_tests.sh names only that name check, for an edit to a test
#   tools/quick_tests.sh js    the window's JavaScript and the look checklist (jsdom)
set -e
cd "$(dirname "$0")/.."
case "${1:-py}" in
  js) npm run --silent smoke && exec npm run --silent look ;;
  names) exec python3 tools/unbound_check.py --recent ;;
  py)
    python3 tools/unbound_check.py --recent
    names="text replacements voice_commands platform_contract config meetings mcp window_api app
           transcribe commands snippets segclean routing meeting_notes export insights sessions glossary_check
           structure decisions"
    if ! grep -qi microsoft /proc/version 2>/dev/null; then
      # native Linux (the Bazzite session): the dev venv's Python 3.12 (`uv venv -p 3.12 .venv`), else python3
      py=.venv/bin/python; [ -x "$py" ] || py=python3
      files=(); for t in $names; do files+=("tests/test_$t.py"); done
      exec timeout 85 "$py" -m pytest -p no:cacheprovider "${files[@]}" -q -x -m "not gpu and not win"
    fi
    . tools/winpy.sh
    files=()
    for t in $names; do
      files+=("$APP_W\\tests\\test_$t.py")
    done
    WTIMEOUT=110 wtest "${files[@]}" -q -x -m "not gpu and not win" ;;
esac
