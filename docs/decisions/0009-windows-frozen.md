---
status: accepted
date: 2026-12-18
door: one-way
decided-by: owner
governs: [.github/workflows/tests.yml, .github/workflows/nogpu-release.yml, tools/release.py, tools/in_step.py, FEATURES.md]
---

# 0009 Windows is frozen at 1.32.0; only Linux and macOS are supported

## Context
Linux became the main platform (0007) and the owner's main computer runs Linux. Since 1.33.0 every release came
out without a Windows download, because building one needs a Windows boot. Keeping Windows in CI, in the release
step and in the parity rule cost time on every pull request and release for a platform nobody was updating.

## Options looked at
- **A** (chosen): freeze Windows. Stop building, testing and releasing it; leave its code in the repo.
- **B**: delete the Windows code, installer and Windows-only tests. Rejected for now: the owner chose to keep the
  code; git history would also keep it, so B stays open later.
- **C**: keep Windows as a third platform. Rejected: it needs a Windows boot for every release.

## Decision
- Supported platforms: Linux and macOS. The last Windows version is 1.32.0; its download stays on GitHub, and
  Windows installs stay on it (their self-update ignores releases without an `.exe`).
- CI runs the unit tests on macOS and Ubuntu only; the required checks on `main` drop `unit (windows-latest)`.
  `nogpu-release` (a Windows machine) runs only by hand.
- Releases are made from Linux (`tools/release.py`), with the Linux and Mac downloads; no Windows ticket follows.
  The start check (`tools/in_step.py`) compares Linux and Mac.
- `ecoscribe/platform/windows/`, `packaging/windows/`, `tools/build.py` and the Windows tests stay as they are,
  untested. A new capability marks its Windows cell in FEATURES.md "not needed (Windows frozen, 0009)".

## Cost and undo
- Costs now: Windows users get no new versions; Windows code can break unseen.
- Cost to undo later: put `windows-latest` back in the CI matrix and the required checks, fix what broke since
  1.32.0, and build a Windows installer again. Code nobody tested for months may need days of fixing.

## Confirmation
The CI matrix in `.github/workflows/tests.yml`, `main`'s required checks, `tests/test_release_tool.py` and
`tests/test_in_step.py`.
