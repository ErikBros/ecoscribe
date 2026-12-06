# What failure looks like in Ecoscribe

Read by the /ship judge and anyone reviewing a change here, before grading it. Each line is a way a change in this
repo has failed before (bug reports since 2026-11-05); look for that shape in the diff.

- **A rename that leaves the old name behind.** Renaming a setting, a section, a tab or a label means searching
  code, user messages, `docs/` and every test for the old words, the real-desktop tests (`-m win`) included: CI never
  runs them, so a stale name there fails unseen (dictado-r9au).
- **What the user needs now waits on something slow.** The paste, the History line, the pill state come first;
  slow passes (scoring, model loads, file jobs) fill in afterwards. A History line that waited on the scoring pass
  made a long dictation look lost (dictado-h1vn.1).
- **A process that outlives its job.** A window process with no window, a gated child after its parent stopped, a
  worker after a crash: each one ends for sure, even when its log write or stdout pipe fails. A leftover holding the
  one-window lock made Open do nothing; an orphaned child kept the GPU busy while the user worked (dictado-jaty,
  dictado-c538).
- **An action that works but shows nothing.** A key, menu item or button whose effect is invisible reads as broken.
  Every action gives visible feedback on the pill or window, and a path that gives up says why in a log
  (dictado-eeta, dictado-jaty).
- **Works only in an interactive session.** Tools and hooks also run from a /ship worktree and from background jobs
  (no `cmd.exe` on PATH, a stale ticket store in the worktree). A check that can't do its job fails closed and says
  so; it never passes quietly (dictado-f60k, dictado-0mgl).
- **Private text on its way to the public repo.** Commits, PR bodies, test data and fixtures use invented text and
  own words, never copied ticket pieces. A privacy check that misfires gets a narrow allowance with a test, never a
  looser check (dictado-ub5a, dictado-1xpp, dictado-2vu2).
- **One platform fixed, the other forgotten.** A pop-up sized without its icon column, a pill state, a lock
  recovery: the fix checks both Windows and Mac, or leaves a ticket for the other (dictado-ejsh, dictado-jaty.1).
- **Speed judged on one run or a busy PC.** Latency is measured idle, more than once, against the recorded base;
  a slow result is first checked against the machine (power throttling moved the worker to slow cores). A timing
  test gets its own budget, not a shared deadline (dictado-n2gd, dictado-i8bw, dictado-v6fe).
