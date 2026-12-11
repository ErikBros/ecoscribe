---
status: superseded by 0008
date: 2026-12-10
door: one-way
decided-by: Erik
governs: [ecoscribe/sessions.py, ecoscribe/meetings.py]
---

# 0006 Meeting text may travel between the user's own computers; audio and voices never do

## Context
The user runs Ecoscribe on more than one computer (Windows, macOS, and Linux next) and wants one list of meetings
on all of them. Until now nothing left the computer except what note 0002 allows (text under the user's own login,
for features that say so). Sharing meetings means meeting text leaves the computer that recorded it.

## Options looked at
- **A** (proposed): Syncthing, device to device, no cloud. Only transcripts, summaries, notes, a small manifest and
  to-do ticks travel, through a separate shared-meetings folder.
- **B**: a cloud folder (OneDrive, iCloud, Google Drive). Rejected: every meeting's text would sit on a company's servers.
- **C**: also sync the audio. Rejected: gigabytes, and note 0002 keeps audio on the computer that recorded it.

## Decision
- Meeting text travels only between the user's own computers, through a sync tool the user installs and pairs
  (Syncthing). Ecoscribe writes the shared folder; it never talks to a server, and it never drives the sync tool.
- What travels: transcript, summary, notes, a manifest (title, tags, speaker names, times, origin computer) and to-do
  ticks. What never travels: audio, remembered voices (voice fingerprints), working state, search indexes, settings and
  dictation history.
- A meeting is changed only on the computer that recorded it; others show it read-only. Delete is the exception: a
  delete on any computer removes the meeting everywhere, and the recording computer also deletes its audio.
- Sharing is off until the user turns it on in Settings.

## Cost and undo
- Costs now: a shared folder and its manifest, a meeting list that reads two places, guards so other computers'
  meetings are never summarised, tagged or edited here.
- Cost to undo later: one-way. Text that reached another computer stays there; turning sharing off stops new copies only.

## Confirmation
The audio files never enter the shared folder (the folder layout writes only the listed files; an allow-list
`.stignore` is the second guard), checked by the shared-meetings tests. Proposed from the user's answers of 2026-12-10;
accepted only on the user's Yes on its decision page.
