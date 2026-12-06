---
status: accepted
date: 2026-12-06
door: two-way
decided-by: Claude
governs: [ecoscribe/platform/**, FEATURES.md]
---

# 0001 Windows and Mac code live apart, behind one platform contract

## Context
Ecoscribe is one codebase built by two Claude sessions, one on Windows and one on the Mac. Before the Mac port,
the Windows code sat inside the shared modules. Each session could change OS code the other one never sees, and a
feature could quietly exist on one platform only.

## Options looked at
- **A** (chosen): OS code in `ecoscribe/platform/windows/` and `ecoscribe/platform/macos/`, every OS capability
  named in `ecoscribe/platform/base.py`, parity listed in `FEATURES.md`.
- **B**: one module per feature with `if sys.platform` branches inside. Rejected: each session edits the other's
  code paths blind, and nothing lists what one platform lacks.
- **C**: two separate apps. Rejected: twice the shared logic (text, meetings, sessions, the window) to keep in step.

## Decision
- Code that only works on one OS goes in that OS's folder under `ecoscribe/platform/`.
- A new OS capability gets a `CAPABILITIES` entry in `ecoscribe/platform/base.py` and a row in `FEATURES.md` in the
  same PR, with the other platform done, a ticket, or "not needed" with a reason (CLAUDE.md rule 8).
- Shared code picks the platform module in one place per feature (the dispatcher modules such as `deliver.py`,
  `startup.py`, `context.py`); feature code calls the dispatcher, not the OS folder.
- `platform/windows/` and `platform/macos/` never import each other.

## Cost and undo
- Costs now: a dispatcher module per OS feature, and a contract entry per capability.
- Cost to undo later: a few hours of moving code back into shared modules; no data moves, nothing users see.

## Confirmation
`tests/test_platform_contract.py` (every capability on both platforms, or ticketed) and `tests/test_structure.py`
(no new direct imports of an OS folder, the two OS folders independent). See also `ARCHITECTURE.md`.
