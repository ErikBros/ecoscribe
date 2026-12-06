---
status: accepted
date: 2026-12-06
door: one-way
decided-by: Erik
governs: [tools/privacy_guard.py, .claude/hooks/public_gate.py, tests/test_no_personal_data.py, tests/test_repo_hygiene.py, .gitignore]
---

# 0005 The code repo is public; tickets and personal data stay private

## Context
The code is on a public GitHub repo so the app can ship releases and other people can read it. The work around
it is personal: tickets say what the user wants and why, and the app handles dictations and meetings. One copied
line in a commit, a PR body or a test file would make private text public for good.

## Options looked at
- **A** (chosen): public code, private tickets in their own repo (ErikBros/ecoscribe-tickets, synced by `bd sync`),
  and every public text checked before it leaves.
- **B**: everything private. Rejected: releases and the public download page need a public repo.
- **C**: tickets in the public repo. Rejected: they carry the user's wishes and reasons.

## Decision
- Ticket files never enter this repo (`.beads/issues.jsonl` stays ignored).
- No dictation or meeting text, quotes, usage numbers, names, personal paths, keys or calendar links in git,
  branch names, PR text or release notes. Tests and demo data use invented text.
- Every public text passes `tools/privacy_guard.py` (git hooks, and the `.claude/hooks/public_gate.py` check on
  `gh`). Private text reaches public only rewritten.

## Cost and undo
- Costs now: every push and PR runs the privacy checks; public text is written twice when it starts private.
- Cost to undo later: one-way. Anything published can be copied before it is taken down.

## Confirmation
`tests/test_no_secrets.py`, `tests/test_repo_hygiene.py` and `tests/test_no_personal_data.py` before every push
(CLAUDE.md rule 7). Accepted on Erik's Yes on the decision page (2026-12-06, dictado-4w7f.15); the decision gate
(`.claude/hooks/decision_gate.py`) blocks edits to the files it governs until it is read.
