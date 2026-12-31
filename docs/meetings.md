# Meetings

([All guides](README.md).) Ecoscribe records your mic and the computer's sound during a call, shows a live
transcript, and after the call writes a better one with each line labelled **Me** (your mic) or **Others** (the
computer's sound). Everything stays on your computer.

## Before you record

- **Tell the people on the call that you're transcribing.** In many places that's expected, and in some it's
  required by law. Ecoscribe doesn't announce itself to anyone.
- **Check what it will hear.** Use the headset or speakers the call uses. The first time on a Mac, allow **Screen &
  System Audio Recording** when macOS asks, or only your side is recorded.
- **Pick the language** in the box that asks: one language, a pair like English + Spanish for a call that mixes
  them, or Detect. A wrong language gives a poor transcript; you can change it while the call runs.
- **Choose which languages are offered** in Settings > Meetings > **Meeting languages**. It's a list of its own: a
  language you only need for meetings goes here, and dictation stays as fast as it was. At least one stays; if you
  remove the one under **Usual meeting language**, that moves to one still in the list. Until you first save Settings, the
  list follows the languages you dictate in.
- **Wrong language?** In the first minutes of a call, if Ecoscribe clearly hears another of your meeting languages
  (set to English, but everyone speaks Swedish), a box over the pill asks **"Sounds like Swedish. Switch?"**. **Switch**
  changes the notes from then on and the final transcript, and that app starts in Swedish next time. **Keep**, or
  ignoring it for a minute, changes nothing. It asks once per call, and not when you picked Detect or a pair.

## Taking notes in a call

- When a call app takes the mic (Teams, Slack, Zoom, Meet, Discord, Signal, Telegram, Webex...), a box asks **"Are you
  in a meeting? Take notes?"** with the app's name and a language chip, and three buttons. **Take notes** starts;
  **Not now** counts down 10 seconds and is what happens if you ignore it; **Never for <App>** (Never for Signal, say)
  records nothing and puts the app on Never record (below), so its calls never ask again. A call in a browser has no
  third button: use a word from its window title instead.
- **Settings > Meetings > When a call starts:** *Ask* (default), *Start by itself*, or *Don't detect*.
- **Settings > Meetings > Never record:** calls you never want recorded, and no box asking about them.
  - **Apps:** pick one under **Add an app** (Signal or WhatsApp for personal calls, say), and its calls never
    start a recording or ask.
  - **Pages and web apps:** add a word from a browser window's title (a language-practice or voice page, or a page
    installed as its own app window). With that window open, the browser's mic and sound alone don't count as a
    call. A Meet, Zoom or Teams tab still does.
  - **×** on a chip takes it off the list, then **Save**.
  - An app you blocked with **Never for <App>** (on the box or on the meeting pill) shows here too.
- **By hand:** Home > **Record a meeting**, the Meetings tab > **Record meeting**, or the tray icon > *Transcribe meeting
  now* / *Stop meeting*.
- **While the last meeting is saving** ("Saving the meeting"), **Record meeting** still works: the new call records
  at once and the last meeting's transcript finishes after it.
- **Finish later** on the "Saving the meeting" card stops the save now. The meeting shows the live text, and the full
  transcript is made by itself once nobody has used the computer for 2 minutes.
- **When Ecoscribe isn't running** (it quit or was closed while the window stayed open), the Meetings tab says
  *Ecoscribe isn't running* with a **Start Ecoscribe** button, and **Record meeting** waits until it runs. A meeting
  or file it left halfway reads *Paused* and keeps the text it already has; it goes on by itself once Ecoscribe
  starts (a recording that stopped in the meantime is transcribed from what was recorded). The sidebar has the same
  **Start Ecoscribe** button on the other tabs.
- **While another heavy program or a full-screen app uses the graphics card** (Windows and Mac; a browser never
  counts), a finished call's transcript waits so that program keeps its speed: the meeting shows *Queued: starts
  when the graphics card is free.* and the transcript is made about 2 minutes after it's free. A call still records as usual.
- **The call ends** when the app has been off the mic for 10 seconds (Settings > Meetings > Stop recording after the
  call ends: 5 seconds to 2 minutes; longer keeps one recording through a quick rejoin). If both sides go quiet for a
  long time without the call ending, a box asks **Did the meeting end?** (Stop / Keep going).

### While it records

- **The meeting pill:** a small chip with a recording dot and the timer. Put the mouse on it to open it: the timer, the
  latest line and, for a call from an app (not a browser), a **Never for <App>** button on the right (on Linux; the Mac
  gets it later). That button stops the recording at once and throws it away (no transcript), and the app's calls
  never record again: handy with *Start by itself*, when no box asks first. Settings > Meetings > Never record lists
  the app, and × there takes it off.
- **No mic on the pill:** your mic couldn't be opened (switched off, or another program holds it) or stopped working
  mid-meeting (unplugged), so only the others are being recorded. Ecoscribe keeps trying it, and the warning goes away once your mic is recorded. On a Mac you see
  it with the mouse on the chip.
- **Move it:** drag the chip where you want it; it stays there next time, for the dictating pill too. Double-click puts
  it back.
- **The Meetings tab** shows the live transcript (**Watch live**), the language, and **Stop**.
- **What it's recording:** two small meters next to Stop, one for your mic ("hearing you") and one for the call
  ("hearing them"). Hover one to see the device. If one stays silent while the call app uses another device, a warning
  says so with a button to record that device instead (**Record** + the device's name). Ecoscribe also follows the
  call by itself: a silent source switches to the device the call app uses. On a Mac only the mic does: the call's
  side is recorded from every app's sound, whatever speakers or headphones it plays to.
  The warning's × hides it for the rest of that meeting (useful in a room meeting, where nothing plays on the
  computer); the meter still shows the source as silent.
- **Your notes:** type in the notes box above the transcript, during or after the call. It saves itself, and Copy for
  Claude, the summary prompt and the .md download include it.

## After the call

Quit Ecoscribe while a transcript is still being written (to free the graphics card for another program, say) and it stops
at once: nothing keeps running in the background. The meeting stays in the queue and its transcript is written the
next time Ecoscribe starts. Quit during a call saves the recording first (a few seconds), then stops the same way.

A box says **Transcript ready** (Open). Open the meeting from the Meetings tab:

- **Copy ▾:** the transcript, **Copy for Claude** (with date, app and language, ready to paste into Claude), or **Copy a
  summary prompt** (decisions and action items).
- **Share ▾ > Email participants:** a draft in your own mail program, addressed to the calendar invite's guests, with the
  transcript in it (or copied, to paste). You read it and press Send. No guests and no calendar connected: the
  transcript is copied and Google Calendar opens on the call's day, for the event's own **Email guests** button; a
  toast says the steps.
- **Share ▾ > Share in Slack:** copies the transcript as a Markdown file and opens Slack. Open the chat and press Ctrl+V (Cmd+V
  on a Mac) to attach it. The file name says it all: the meeting, who spoke and how long, for example
  `Weekly planning · Ana, Bo · 42 min.md`. Your notes and the summary stay out of it, and Ecoscribe sends nothing
  itself. No Slack app: Slack opens in the browser.
- **···:** download as Text (.txt), Markdown (.md) or Subtitles (.srt), **Open folder**, **Delete**. Downloads go to
  your Downloads folder (Settings > Meetings > Downloads go to; **Use Downloads** resets it). The file is shown
  selected in its folder. **Remember voices from this meeting** is in this menu too (see
  [Who said what](#who-said-what-speaker-add-on)).
- **Rename:** click the title and type.
- **Replace list on a saved meeting:** when your [Replace](dictation.md#getting-names-and-words-right) list would
  change something, the meeting page says how many places match and which words. **Apply** rewrites the transcript
  and its downloads (never the audio); **Undo** right after puts it back; **Not now** hides it. Not offered while the
  transcript is still being written.
- **Your name:** Settings > Meetings > Your name shows your lines with your name instead of "Me", in the window and in
  what you copy or download.

## Who said what (speaker add-on)

With the speaker add-on installed (Windows: download it from **[its release](https://github.com/ErikBros/ecoscribe/releases/tag/speakers-1.2.0)**, see [Windows](windows.md#1-what-to-download)) and **Tell the other speakers apart** on (Settings > Meetings), the other side
becomes **Speaker 1, 2, 3...** Click a speaker's label to type their name; every line and every download updates. On a
one-to-one call it stays "Others". The speakers pass runs during the call when there's room (on Windows the NVIDIA
card's memory, on a Mac 6 GB of free memory), otherwise after it.

**Remember voices** (on by default): once you've named a speaker, Ecoscribe recognises that voice in later calls and
names them by itself. Voices are kept on your computer only; **Forget all voices** deletes them. You can also turn it
off for a part of your calls:

- **For an app:** Settings > Meetings > Remember voices > **Not in these apps**. Pick one under **Add an app**; × on a
  chip takes it off again, then **Save**. This list and Never record don't affect each other.
- **For one meeting:** **···** on its page > **Remember voices from this meeting**. It can't be pressed while the main
  switch or the app's list has it off, and says so.

In those calls the speakers are still told apart and you can still name them, but no voice is saved and none is
recognised. Voices Ecoscribe already knows stay; only **Forget all voices** deletes them.

## How long meetings are kept

Ecoscribe keeps everything until you delete it. To have old meetings go by themselves, set a keep time in **Settings >
Meetings > How long meetings are kept**. There are two, each *Forever* until you change it, or 7, 14, 30, 90 or 180 days
or 1 year:

- **Keep audio for:** when a meeting or a file is older than this, its audio is deleted. The transcript, your notes, the
  summary, tags and names stay, and the meeting's page says when the audio went.
- **Keep transcripts for:** when a meeting or a file is older than this, all of it is deleted: transcript, notes and audio,
  the same as **Delete** on its page.

**You see a list first.** When you save a new or shorter keep time, a pop-up lists what it would delete now, with
title, date and size, and how many there are. Nothing is deleted, and the setting isn't saved, until you press the red
button. **Keep them**, Escape or a click outside puts the setting back. With nothing that old yet it asks once all the
same: **Turn it on** or **Not now**. After your yes, those go within a few minutes and later ones go by themselves as
they get old enough, while Ecoscribe runs. It can't be undone. A longer keep time doesn't ask, and *Forever* stops it;
turning it on again asks again.

**Never deleted by a keep time:**

- a meeting that is recording, being saved, waiting in the queue, or having its speakers or its summary worked out;
- the audio of a meeting that has no transcript, such as one that failed: the audio is its only copy;
- a meeting whose date Ecoscribe can't read;
- dictations (they have [their own rule](dictation.md)), the voices Ecoscribe knows, and files you downloaded to another folder.

If the days are set but nobody has said yes to the list (typed into `config.toml` by hand, or after choosing another
recordings folder), nothing is deleted: the card says so and **See the list** opens it.

## Meeting names from your calendar

A recorded call takes the name of the calendar event happening at that time, and the event's guests help spell names
and fill Email participants. Two ways, both in Settings > Meetings:

- **Google Calendar > Connect:** sign in once, read-only. Works on work accounts that hide the secret address. A call
  recorded before you connected looks its event up when you press Email participants.
- **Calendar address:** paste your calendar's secret address in iCal format (Google Calendar:
  Settings, your calendar, Integrate calendar) and press **Test**.

No event? A call in a Google Meet tab takes the tab's meeting name.

## Personal calls, summaries and to-dos

- **Personal calls:** a call on Signal, WhatsApp, Telegram or Discord, a call whose title starts with `p-`, or one in a
  language you list under `[personal] languages` in config.toml. The automatic steps below touch only these.
- **Call summaries** (`[summaries] enabled = true` in config.toml, off by default; needs Claude Code on the computer):
  after a personal call, a `summary.md` appears next to it with decisions, to-dos and open questions, each with its
  time and the words it came from, checked against the transcript. A box says **Summary ready**. The Claude app reads
  it first.
- **Your to-dos for the week:** with summaries on, Home shows your own to-dos from this week's personal calls (or last
  week's), one column per person, each ticked off and linked to its call. Sunday from 18:00 the week is written to
  `todos/<monday>.md` in Ecoscribe's data folder, with one notice.
- **Your own command after a transcript** (advanced): `[transcribe] after_transcribe` in config.toml runs a command of
  yours with the session folder when a transcript is done.

## Files

Drag an mp3, m4a, wav, ogg, opus, flac, mp4 or webm onto the window, or use Home > **Transcribe a file** or Meetings >
**Import file**. One job runs at a time; the rest wait in the queue. A file gets the same page, copies and downloads
as a meeting.

## Tags

Label meetings to find them again, for example by customer or by a meeting that repeats every week.

- **Add a tag:** on a meeting's page, type in **Add tag** under the title and press Enter. Tags you already use are
  suggested as you type. A tag that another meeting has in another case keeps that spelling, so one label never splits
  in two. Up to 10 tags per meeting, 40 characters each.
- **Add a tag from the list:** without opening the meeting, point at it in the Meetings list (or Tab to it), click
  **+ Tag**, type and press Enter. The same suggestions and spelling apply, and the tag shows on the row and in the
  chips at once. Escape, or clicking elsewhere, closes the box without saving. A meeting with 10 tags shows no **+ Tag**.
- **Remove a tag:** the × on it, on the meeting's page.
- **Show one tag's meetings:** the chips above the Meetings list show **All** and every tag in use with how many
  meetings have it. Click a tag to see only those meetings; click it again, or **All**, to see every meeting. It works
  together with the search box. The chips appear once a meeting has a tag.
- **In the list:** each meeting shows its tags as small labels under its title.
- **Claude** sees the tags too: ask the Claude app for "my meetings tagged Weekly ops" (see [With Claude](claude.md)).

### Auto tags

Meetings from your calendar can tag themselves, so a tag stays complete without adding it to every meeting by hand.
Both kinds need the meeting's calendar event (see [Meeting names from your calendar](#meeting-names-from-your-calendar)).

Auto tags are off until you turn them on: the switch on **Settings > Meetings > Auto tags**. While they're off, a
meeting's page makes no offer and suggests no tag, and no rule tags a meeting. Tags you add by hand work either way.
Turning them on tags past meetings with the rules you already have, at once.

- **A meeting that repeats:** when you add a tag on the page of a meeting from a calendar event, a line under the tags
  asks *Tag every "Weekly ops" meeting with Weekly ops?* and says how many earlier ones it would tag too. **Yes** tags
  them now and every new meeting with that event title from then on (case and spacing don't matter). **No** doesn't
  ask again for that tag and title.
- **A customer:** a meeting with guests from another company suggests a tag named after their email domain, as a
  dashed chip next to the tags on its page: guests from customer-a.com suggest **+ Customer A**. Click it to tag this
  meeting and every meeting, past and new, with someone from that domain. The × on it stops suggesting that domain.
  Your own company is never suggested (Ecoscribe takes it from your calendar address, or else from the domain in most
  of your meetings), and neither are personal addresses like Gmail or Outlook.com. If you already use the tag in
  another spelling, the suggestion uses yours.
- **Taking one off:** removing an auto tag from one meeting with its × keeps it off that meeting; the rule doesn't
  put it back.
- **Your rules:** **Settings > Meetings > Auto tags** lists them. The × removes a rule; the tags it already added stay
  on the meetings. Turning auto tags off keeps your rules, greyed and paused, and keeps every tag they added.

## Search

The search box on the Meetings tab finds titles, tags and what was said, ranked and grouped by call. Case and accents
don't matter, in any script. To ask questions about your calls in plain words, see [With Claude](claude.md).
