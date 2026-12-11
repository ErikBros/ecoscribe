---
status: accepted
date: 2026-12-11
door: one-way
decided-by: Erik
governs: [ecoscribe/sessions.py, ecoscribe/meetings.py]
---

# 0008 Meeting text syncs through the user's own online storage, encrypted on the computer first

Supersedes [0006](0006-meeting-text-syncs-between-own-computers.md).

## Context
The user runs Ecoscribe on more than one computer and wants one list of meetings on all of them. Note 0006 proposed
a device-to-device sync tool (Syncthing). The user turned that down: no extra app to install and pair. Sharing
meetings means meeting text leaves the computer that recorded it, so where it goes is a one-way choice.

## Options looked at
- **A** (chosen): Ecoscribe syncs by itself to a storage bucket the user owns (any S3-compatible service), and
  encrypts every file on the computer before it leaves. The storage service holds only scrambled data.
- **B**: Ecoscribe signs in to OneDrive and syncs there, encrypted. Same privacy, but tied to one company's account
  and sign-in flow.
- **C**: a plain OneDrive folder, not encrypted. Rejected: the meeting text would be readable on Microsoft's servers.
- **D**: Syncthing, device to device (note 0006). Rejected by the user: one more app on every computer.
- **E**: no online copy; Linux reads the Windows meetings off the same PC's disk. Kept as well, since it needs
  nothing, but it can't reach a second computer.

## Decision
- Ecoscribe itself uploads and downloads; no sync app. It talks the S3 API to a bucket the user owns and gives it
  an access key for. Off until the user turns it on in Settings.
- Everything is encrypted on the computer before upload (an authenticated cipher, a key made from a sync passphrase
  the user types once on each computer). File names in the bucket are opaque too, so titles never show. The
  passphrase and the storage key live in the system's own password store, never in the settings file.
- What travels: transcript, summary, notes, a manifest (title, tags, speaker names, times, origin computer) and to-do
  ticks. What never travels: audio, remembered voices (voice fingerprints), working state, search indexes, settings
  and dictation history.
- A meeting is changed only on the computer that recorded it; others show it read-only. Delete is the exception: a
  delete on any computer removes the meeting everywhere, the bucket copy included, and the recording computer also
  deletes its audio.

## Cost and undo
- Costs now: the encryption and the S3 client, a meeting list that reads two places, guards so other computers'
  meetings are never summarised, tagged or edited here, and a Settings section to connect the bucket.
- Cost to undo later: one-way. Text that reached another computer stays there; turning sharing off stops new
  copies. The bucket copies are unreadable without the passphrase, and deleting the bucket removes them.

## Confirmation
Tests: nothing leaves unencrypted (every uploaded body fails to decrypt with a wrong key and contains no plain
title or transcript text); the audio files are never uploaded; a meeting from another computer can't be edited here.
