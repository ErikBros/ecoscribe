# Plan: one meeting list on every computer

Each meeting's transcript and summary, from any of the user's computers (Windows, macOS, Linux), shows in Meetings
on all of them. Syncthing carries the text device to device; audio, voices and dictations stay where they are
(note 0006, proposed).

## Choices

- **A separate shared folder.** `<data>/shared-meetings/<meeting-id>/`, next to the meetings folder, never the meetings
  folder itself (it holds search indexes and working files). The meeting id is today's folder name plus `~<computer-id>`,
  because two computers can make the same name in the same minute.
- **What a shared meeting holds:** `transcript.json`, `summary.json`, `summary.md`, `notes.md`, and `meeting.json` (the
  manifest: title, tags, speaker names, calendar fields, language, created time with its time zone, duration, app,
  origin computer, and a hash per file), written last. A reader shows a meeting only when the hashes match, so a
  meeting that arrives in pieces waits.
- **Only the recording computer writes a meeting.** Others show it read-only: no rename, speaker or notes edits, no
  summary redo, no auto-tags, no Replace.
- **Delete works everywhere.** Any computer can delete: it writes a tombstone (`deleted/<meeting-id>`), every computer
  removes the meeting from its list, and the recording computer also deletes the meeting's folder and audio.
- **To-do ticks travel.** Each computer writes `ticks/<computer-id>.json`; readers merge, the newest tick per item wins.
- **Stays per computer:** audio, remembered voices, auto-tag rules, settings, search indexes (rebuilt locally over both
  folders), dictation history.
- **Setup is the user's.** Settings > Share meetings turns it on, shows the folder with Copy path, suggests the folder id
  `ecoscribe-meetings` and a short guide per system (Windows: Syncthing Windows Setup; macOS: the syncthing-macos app;
  Bazzite: SyncThingy from Bazaar). Ecoscribe never uses Syncthing's REST API.
- **Ecoscribe's own guards:** an allow-list `.stignore` written and restored by the app (the folder layout is the first
  guard: audio is never written there), Syncthing's conflict copies and `.stfolder`/`.stversions` skipped and cleaned up.
- **Dual boot:** Windows and Linux on one PC are two Syncthing devices with their own folders and catch up through
  another computer. As an add-on, Linux also reads Windows' meetings read-only off the Windows disk (BitLocker and Fast
  Startup off; mounted read-only, never read-write). Built last and the first thing to cut.

## Build tickets

1. Computer id and the publisher: this computer's finished meetings written to the shared folder, manifest last.
2. The meeting list reads both folders; other computers' meetings read-only; partial and conflict files skipped;
   indexes, search and the MCP server cover both.
3. Guards: summaries, auto-tags, Replace and calendar lookups act only on this computer's meetings.
4. Delete everywhere: tombstones, and the recording computer deletes the audio.
5. To-do ticks travel.
6. Settings > Share meetings: on/off, folder, Copy path, the guide, the `.stignore`; a guide in `docs/`.
7. Linux reads Windows' meetings off the Windows disk (after the Linux port's phase 1).

## Pre-mortem: the three likeliest ways this fails

1. **Audio leaks into the shared folder.** *Verify by:* a test that publishes a meeting with audio present and checks
   only the listed files exist in the shared folder, and a test that the `.stignore` blocks `*.flac`.
2. **A delete on one computer wipes a meeting the user wanted.** *Verify by:* delete asks for confirmation naming
   "every computer", and the tombstone test covers a meeting deleted on a computer that is not the recording one.
3. **Two computers write the same file and Syncthing makes conflict copies forever.** *Verify by:* the only shared files
   any computer writes besides its own meetings are its own `ticks/<computer-id>.json` and tombstones (create-only);
   a test runs two simulated computers over one folder.
