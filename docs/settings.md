# Settings

([All guides](README.md).) The Settings tab has four sections: **Dictation**, **Words**, **Meetings** and
**General**. Changes wait for **Save** at the bottom (**Discard** drops them); a few apply the next time Ecoscribe
starts, and the page says so.

Under each Settings section, a line links to the guide that covers it.

## Dictation

| Setting | What it does |
|---|---|
| **Shortcut** | Your dictation key (**Change**) and **Hold to talk**. See [Dictation](dictation.md#the-basics). |
| **Mic** | Pick it by name, so it isn't lost when you plug in other devices. **Test** shows a level meter. On Windows, **Unmute the mic only while dictating** helps with a mic Windows keeps muted. |
| **While you dictate** | **On-screen pill** (*Timer and live text*, *Timer only* or *Off*), **Sounds**, **Note filler words after a message** |
| **Format per app** | A format for terminals, chats, email and everything else. See [Dictation](dictation.md#format-per-app). |
| **With Claude** | **Fix it when you correct yourself** and **Command mode**. See [With Claude](claude.md). |

## Words

**Languages you dictate in**, **Your words**, **Names on your screen**, **Read inside windows** (Linux), **Replace**, **Snippets** and **Voice
commands**. See [Dictation](dictation.md#languages) and
[Getting names and words right](dictation.md#getting-names-and-words-right).

## Meetings

| Setting | What it does |
|---|---|
| **Recording** | **When a call starts** (*Ask*, *Start by itself* or *Don't detect*), **Stop recording after the call ends** (5 seconds to 2 minutes), **Meeting languages** (the ones you can pick for a meeting or a file: **Add a language**, or × to take one off; the languages you dictate in stay as they are), **Usual meeting language** (when the call app doesn't say) |
| **Never record** | **Apps** whose calls never record or ask, and **Pages and web apps**: words from a browser window's title. **Never for <App>** on the call box or the meeting pill adds an app here too; × on a chip takes it off, then **Save**. See [Meetings](meetings.md#taking-notes-in-a-call). |
| **People** | **Your name** (your lines show it instead of "Me"), **Tell the other speakers apart**, **Remember voices**, **Not in these apps** (apps whose calls save and recognise no voice), **Forget all voices**. See [Meetings](meetings.md#who-said-what-speaker-add-on). |
| **How long meetings are kept** | **Keep audio for** and **Keep transcripts for**: *Forever* (the default), 7, 14, 30, 90 or 180 days or 1 year. A new or shorter time shows a list of what it deletes and waits for your yes. See [Meetings](meetings.md#how-long-meetings-are-kept). |
| **Calendar** | **Google Calendar > Connect**, or paste a **Calendar address**. See [Meetings](meetings.md#meeting-names-from-your-calendar). |
| **Auto tags** | Off until you turn on its switch. Then the rules tag meetings by themselves, one per line, like *"Weekly ops" meetings → Weekly ops* or *People from customer-a.com → Customer A*, and a meeting's page offers and suggests tags. The × removes a rule; the tags it already added stay. Off keeps your rules (paused) and the tags they added. See [Meetings](meetings.md#auto-tags). |
| **Files and apps** | **Downloads go to** (**Change...**, **Use Downloads**) and **Claude app > Connect** (see [With Claude](claude.md)) |

## General

### App

- **Appearance:** *Match Windows* (Mac: *Match macOS*) follows your system's own setting; *Light* or *Dark* fixes it.
  On Windows 11 and on a Mac the title bar follows too.
- **Start with Windows** (Mac: **Open at login**).
- **Insights tab:** see [Insights](insights.md).

### New versions

**New versions** has three choices:

- *Tell me on Home* (the default): once a day Ecoscribe asks GitHub for the newest version number. When there is one,
  Home says so, names what the new version brings, and offers **Install now**, **Download** (the Releases page) and ×.
  **Install now** downloads it (Home shows how far, "It installs as soon as it's here") and then installs it at once.
  Nothing from your dictations or meetings is sent. On a Mac, only a version that has a Mac download is shown.
- *Download by itself*: every new version is downloaded in the background. When it's there, a pop-up asks
  **Install Ecoscribe x.y.z now?** with **Install now** and **Later** (while a call records it waits until the call
  ends). Later leaves **Install now** on Home, so you can
  install it any time.
- *Don't check*.

**Install now** shows an **Installing Ecoscribe x.y.z** screen over the whole window; the window can't be used until
the new version opens by itself, on Home. On Windows, Setup's own progress window shows while the files are replaced.
If a call is recording when you press it, the button says **Finish the call first** and offers it again when the call
ends. A download that stops says why and when it tries again; **Install now** tries again at once. Quitting Ecoscribe
with a downloaded version installs it as Ecoscribe closes; if it couldn't (still downloading, or something still
running), Home says so the next time.

After an update, Home shows **What's new** in that version once: a few lines on what changed and **All release notes**.
× hides it until the next update. A fresh install doesn't show it.

### Speech models

Ecoscribe picks the model for each language by itself. Each model shows what it's for and its size on disk; download
it with progress, or delete one to free space (it downloads again when it's next needed). Both run on your computer,
offline.
On a Windows PC without an NVIDIA graphics card, or with one under 3 GB, a third one, **For this computer** (about 0.5 GB), is the one dictation
uses; the other two are only for meetings and files there, and slow.
With Swedish ticked there, a fourth one is offered, unticked: **Swedish on this computer** (KB-Whisper small, free from
the National Library of Sweden, about 0.5 GB). In a public test it made 9 errors in 100 Swedish words where the standard
one made 22. Once downloaded, dictation switches to it at once when Swedish is your only dictation language, and it
shows **In use** (it can't write English); delete it to go back to the standard one.

### Help

- **User guides:** **All guides** and **Troubleshooting** open these guides on GitHub, as of the version you have.
- **Run setup again:** languages, speech models, mic and key, step by step, like the first time.
- **Copy debug info for Claude:** version, the settings you changed (word lists only as counts, calendar link
  removed), the end of every log, recent crashes and freezes. Your user name, folder paths and meeting titles are left
  out (a meeting shows as its date and time), so it is safe to paste anywhere. Paste it to Claude.
- **Logs and crash reports > Open folder.**
- **Detailed logging:** writes much more to the log. On while chasing a problem, off after.

More in [Troubleshooting](troubleshooting.md).

## In config.toml only

A few settings have no switch in the window. They live in `config.toml` (Windows: `%APPDATA%\ecoscribe\config.toml`;
Mac: in `~/Library/Application Support/Ecoscribe`). Quit Ecoscribe from the tray before editing it.

| Setting | What it does |
|---|---|
| `[summaries] enabled = true` | Summaries of personal calls ([Meetings](meetings.md#personal-calls-summaries-and-to-dos)) |
| `[personal] languages = ["el"]` | A call in one of these languages counts as personal |
| `[transcribe] after_transcribe` | Your own command, run with the session folder when a transcript is done |
| `[search] meaning = "off"` | Never search by meaning ([With Claude](claude.md)) |
| `[hotkey] numpad_enter = true` | The Enter key on the number pad works like your dictation key (it stops typing Enter) |
| `[whisper] on_demand = false` | Keep the speech model loaded all day instead of freeing the GPU 10 minutes after the last dictation |
