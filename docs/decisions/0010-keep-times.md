---
status: proposed
date: 2026-12-31
door: one-way
decided-by: Erik
governs: [ecoscribe/keep.py]
---

# 0010 A keep time deletes meetings only after a yes to its list, and only in the background app

## Context
Meetings and imported files stay on disk until the user deletes them one by one. The user can now set a keep time, so
that old ones go by themselves. What is deleted this way is gone for good, and code that deletes recordings by itself
can do the most harm of anything in the app, so the rules are written down.

## Options looked at
- **A** (chosen): two keep times, off by default, each needing a yes to a list of what it deletes now. One place
  deletes, and only with a yes on record for exactly the days that are set.
- **B**: one keep time for everything. Rejected: audio is large and rarely heard again, a transcript is small and read
  for years, so one number fits neither.
- **C**: move old meetings to the system's trash. Rejected for now: the trash differs per system and per disk, a
  recordings folder on another disk may have none, and the space isn't freed.
- **D**: ask again every time something gets old enough. Rejected: a question that comes back every day is answered
  without reading it.

## Decision
- **Audio:** a finished meeting or imported file older than its keep time loses only its audio. One without a readable
  transcript keeps it, under both keep times: that audio is the only copy.
- **Transcripts:** a keep time of their own. When it passes the whole meeting goes, as with Delete.
- **Dictations** keep the rule they had. No keep time touches them, nor the remembered voices.
- **The yes:** a first or shorter keep time shows its list and saves nothing until the yes. The yes (`keep.json` in the
  data folder) holds the kind, the exact days and the recordings folder. Days in the settings file without that yes
  delete nothing. A longer time carries on without a question. Forever ends the yes, so turning it on again asks again.
- **Who deletes:** only `keep.Sweeper`, run by the background app under the meetings controller's lock, which knows what
  is in use. The window shows the list and stores the yes; it never deletes for a keep time.
- **Unclear means keep:** no readable `meta.json`, no usable date, a date in the future, a linked folder, or anything still
  being worked on is left alone.
- **If meeting sync is ever built** (0008, no code today): a keep time acts only on meetings this computer recorded, never
  on another computer's copies. Audio never travels, so its keep time is local. A transcript that passes its keep time is
  a Delete made by the computer that recorded it: it is removed everywhere, the online copy included, and leaves a mark
  so that no other computer uploads it again. The other computers say that it was removed by a keep time, so it never
  vanishes without a word. Turning a keep time on has to say, in its list, that the other computers lose the text too.

## Cost and undo
- Costs now: `keep.py`, a small file with the yes, and a check of every meeting once an hour.
- Cost to undo later: one-way for what was deleted. The feature itself is undone by setting Forever, or by removing
  the module; the meetings that are left are not changed by it.

## Confirmation
`tests/test_keep.py` and `tests/test_meetings.py`: with no yes, a yes for other days, another kind or another folder, no
file goes; everything in use or unclear stays; an interrupted removal is finished on the next run. `tests/test_window_api.py`:
the save is refused until it carries the yes for those days.
