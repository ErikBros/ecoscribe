# Agent Instructions

This project uses **bd** (beads) for issue tracking. Run `bd prime` for full workflow context.

> **Architecture in one line:** Issues live in a local Dolt database
> (`.beads/dolt/`); cross-machine sync uses `bd dolt push/pull` (a
> git-compatible protocol), stored under `refs/dolt/data` on your git
> remote — separate from `refs/heads/*` where your code lives.
> In Ecoscribe that remote is the **private** ErikBros/ecoscribe-tickets; there is
> no ticket JSONL in this public repo.
>
> See [SYNC_CONCEPTS.md](https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md)
> for the one-screen overview and anti-patterns (don't treat JSONL as the
> source of truth; don't `bd import` during normal operation; don't
> reach for third-party Dolt hosting before trying the default).

## Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work atomically
bd close <id>         # Complete work
bd dolt push          # Push beads data to remote
```

## Non-Interactive Shell Commands

**ALWAYS use non-interactive flags** with file operations to avoid hanging on confirmation prompts.

Shell commands like `cp`, `mv`, and `rm` may be aliased to include `-i` (interactive) mode on some systems, causing the agent to hang indefinitely waiting for y/n input.

**Use these forms instead:**
```bash
# Force overwrite without prompting
cp -f source dest           # NOT: cp source dest
mv -f source dest           # NOT: mv source dest
rm -f file                  # NOT: rm file

# For recursive operations
rm -rf directory            # NOT: rm -r directory
cp -rf source dest          # NOT: cp -r source dest
```

**Other commands that may prompt:**
- `scp` - use `-o BatchMode=yes` for non-interactive
- `ssh` - use `-o BatchMode=yes` to fail instead of prompting
- `apt-get` - use `-y` flag
- `brew` - use `HOMEBREW_NO_AUTO_UPDATE=1` env var

> **One memory:** `bd remember` is off here (dictado-xpku). Facts go in the harness memory (MEMORY.md and its files),
> how we work in CLAUDE.md, work in tickets. If `bd setup` rewrites the block below, put this line back in it.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:7510c1e2 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- `bd remember` is off (one memory, dictado-xpku): facts go in the harness memory (MEMORY.md and its files),
  how we work in CLAUDE.md, work in tickets. State shared by the two computers is a plain `bd kv` key
  (the installed versions: `tools/record_install.py`).
- One test per bug: a commit that names a `bug` ticket and changes code also adds or changes a test, or says
  `no test: <why>` in its message. The commit-msg hook (`tools/bug_test_gate.py`) blocks it otherwise.

**Architecture in one line:** issues live in a local Dolt DB, synced by `bd sync` through the private remote ErikBros/ecoscribe-tickets (`refs/dolt/data`); no ticket JSONL in this repo. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.

## Session Completion

**When ending a work session**, you MUST complete ALL steps below. Work is NOT complete until `git push` succeeds.

**MANDATORY WORKFLOW:**

1. **File issues for remaining work** - Create issues for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **PUSH TO REMOTE** - This is MANDATORY:
   ```bash
   git pull --rebase
   git push
   git status  # MUST show "up to date with origin"
   ```
5. **Clean up** - Clear stashes, prune remote branches
6. **Verify** - All changes committed AND pushed
7. **Hand off** - Provide context for next session

**CRITICAL RULES:**
- Work is NOT complete until `git push` succeeds
- NEVER stop before pushing - that leaves work stranded locally
- NEVER say "ready to push when you are" - YOU must push
- If push fails, resolve and retry until it succeeds
<!-- END BEADS INTEGRATION -->

> **Standard process:** see CLAUDE.md, "How we work". One ticket = one branch from main = one PR, never stacked; main only changes through green PRs.

## Linux and Mac in step

- `python3 tools/in_step.py` runs at every session start (SessionStart hook): tickets pulled, green or
  day-old PRs, releases missing the `.dmg`, the Linux tarball or its signature file, installed versions on both computers, safety
  (git hooks, gitleaks, local names file, mass-delete guard, private tickets repo). A `STOP:` line comes first: fix it.
- Windows is frozen at 1.32.0 ([decision 0009](docs/decisions/0009-windows-frozen.md)): no Windows build, test or
  release, and no "Windows download" tickets. The Windows code stays, untested.
- `python3 tools/release.py X.Y.Z` is the release step on both computers (`--dry-run` shows the commands).
  It closes the notes with a **Guides for this version** section pinned to that release (the pages the app's Help opens).
  Linux creates the release with no file; GitHub's `linux-release` run attaches the tarball (about 15 minutes) and
  its `mac-release` run (`.github/workflows/mac-release.yml`) builds, signs and attaches the `.dmg` (about 20 minutes). If that run fails, re-run it in Actions, or build on
  the Mac and upload with `tools/release.py --platform mac`.
  When `linux-release` is done, `python3 tools/release.py X.Y.Z --sign` (on Linux, where the key is) checks that the
  attached tarball is the one that run built from the tag's commit and adds its signature file. Installed Linux copies
  offer the version only once that file is there.
- Speed without a GPU (frozen with Windows, runs only by hand): GitHub's `nogpu-release` run (`.github/workflows/nogpu-release.yml`,
  `tools/nogpu_check.py`) puts each new release's installer on a windows-latest machine (4 CPUs, no GPU),
  times the installed `Ecoscribe.exe --transcribe` on the invented 5 s clip `tests/fixtures/en_fox.wav` (the
  first run, which fetches the model, apart), adds that time to the notes just above the guides, and fails over
  `NOGPU_LIMIT_S` (30 s, set once in the workflow). Re-run it in Actions with a tag.
- The guides promise only what is downloadable: `python3 tools/release_facts.py` (and
  `tests/test_release_facts.py`, so the release gate's unit tests) checks each download README.md and `docs/` name,
  and each size they state, against the latest GitHub release (skipped in CI and offline).
- After an install: `python3 tools/record_install.py linux` (or `mac`; `build_mac.py` builds but doesn't install).

## Words on screen

[docs/GLOSSARY.md](docs/GLOSSARY.md) is the one word the app uses for each idea (Command mode, snippet, voice command,
filler words, hedges...) and the `_Avoid_` words for it. `tools/glossary_check.py` runs in the pre-commit hook
(`.beads/hooks/pre-commit`, staged files) and in CI (`tests/test_glossary_check.py`, the whole tree) and fails on an
`_Avoid_` word in text shown on screen. A `_Pending_` entry is an open choice for the owner and is not checked yet.

## Public text

The repo is public, and so is everything around it: commits, branch names, PR titles, bodies,
comments and reviews, issues, release notes. Tickets are private. One check covers all of it,
`tools/privacy_guard.py` (gitleaks with `.gitleaks.toml`, 6-word pieces of the user's own dictations
and meetings, 6-word pieces of private ticket text: descriptions, design, acceptance criteria, notes,
comments; titles are fine):

- **Commits and pushes:** the git hooks in `.beads/hooks` (pre-commit; pre-push also checks the branch
  and tag names). Never `--no-verify`: fix what the hook found.
- **PRs, comments, reviews, issues, releases:** the Claude Code hook `.claude/hooks/public_gate.py` runs
  `privacy_guard.py text` on the whole `gh` command and on every `--body-file`/`--notes-file` it names,
  and blocks the command on a hit. A body from stdin (`-`) can't be checked: write a file first.
  By hand: `python3 tools/privacy_guard.py text --file body.md`.
- **CI:** `pr-shape` runs gitleaks over the PR title, body and branch name.
- **Audit:** `python3 tools/public_audit.py` checks everything already on GitHub (locations only); `/close`
  runs it weekly (`--weekly`). Hits looked at and found harmless go in `tools/audit_reviewed.txt` with the reason.

It fails closed: no gitleaks, no ticket store (`bd export`) or no app data folder blocks instead of
passing. Ticket text already in the files on `origin/main` is public and passes; the checked-out branch's
own files never excuse a copy, so a /ship worktree gets the same answer as the main checkout.
Hits name where (check, ticket id, line), never the text.

**Rewrite, don't copy.** Read the ticket, then say it in new words: what changed for the user and why.
No dictation or meeting text, no quotes of the user, no pasted ticket paragraphs. PR body outline:

```
Ticket: dictado-xxx
What changed: <one or two lines, in your own words>
Why: the user wants <...>
Tests: <what ran, counts>
docs: <guide updated> | docs: not needed, because <reason>
```
