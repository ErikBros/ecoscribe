# Getting started on Linux

(On Windows: [windows.md](windows.md); on a Mac: [mac.md](mac.md). All guides: [README](README.md).) Ecoscribe runs
on Linux as well: dictation into any app and notes for your calls, with Whisper on an NVIDIA card or the processor. No
account, no subscription, and no audio or text leaves the computer.

The how-to pages ([Dictation](dictation.md), [Meetings](meetings.md) and the rest) are shared with Windows: the
dictation key is **Right Ctrl** here too. What isn't on Linux yet is listed at the end of this page.

## 1. Requirements

- **A 64-bit PC (x86_64)** with a desktop on **Wayland**. Ecoscribe is made and tested on **KDE Plasma 6**; on other
  desktops dictation works, but Ecoscribe can't tell which app is in front (so a terminal gets Ctrl+V, not
  Ctrl+Shift+V) and meetings can't read browser window titles.
- **PipeWire** for sound (the default on current distributions), with `pactl` and `pw-record`, and `wl-clipboard`
  (`wl-copy`, `wl-paste`) for pasting.
- **Keyboard access:** Ecoscribe reads the dictation key from `/dev/input` and types the paste keys through
  `/dev/uinput`. On many distributions your user can already do both. When it can't, setup starts
  with a **Fix it** button: it asks for your password once, then you log out and back in. The same in a terminal:
  add your user to the `input` group (`sudo usermod -aG input $USER`) and log in again.
- **An NVIDIA card is optional.** With one (driver for CUDA 12 or newer), the speech models run on it; Ecoscribe
  downloads NVIDIA's cuBLAS libraries once (about 460 MB) on its first start. Without one, they run on the processor.
- **Screen scaling above 100%:** in System Settings > Display & Monitor, set **Legacy applications (X11)** to
  **Apply scaling themselves**. The pill is an X11 window; with "Scaled by the system" KDE stretches it and its
  text looks soft. Log out and in once after changing it.
- **Disk:** about 1 GB for the app, plus the speech models it downloads the first time each is needed.

## 2. Install

1. Download **`Ecoscribe-<version>-linux-x86_64.tar.gz`** from
   [Releases](https://github.com/ErikBros/ecoscribe/releases/latest).
2. Unpack it and run its installer, no `sudo`:

   ```sh
   tar -xzf Ecoscribe-*-linux-x86_64.tar.gz
   ./Ecoscribe-*-linux-x86_64/install.sh
   ```

   It installs for your user only, under `~/.local/share/ecoscribe/app`, adds Ecoscribe to the app menu, turns on
   start at login and starts it. The unpacked folder can go afterwards.
3. The first-run setup opens: languages, speech models, mic test, dictation key and a first dictation, the same as on
   Windows ([Getting started on Windows, step 4](windows.md#4-first-run-setup)).

**Updating:** when Home says a new version is out, press **Install now**: Ecoscribe downloads it, installs it next to
this one while an Installing screen shows, and opens again by itself. The version before stays on disk, and your
settings, history and transcripts stay. Running a newer `install.sh` by hand does the same: if the Ecoscribe window
is open, it closes and opens again on the new version, on the page it showed.

**Start at login** is a switch in Settings > General.

**Who said what in a meeting** needs the speaker add-on, a separate download because it is large (about 2.3 GB in
two parts; 4.4 GB unpacked). From [its release](https://github.com/ErikBros/ecoscribe/releases/tag/speakers-1.2.0)
download both **`Ecoscribe-Speakers-<version>-linux-x86_64.tar.xz.part1`** and **`.part2`** into one folder, then
join and unpack them and run the installer, no `sudo`:

```sh
cat Ecoscribe-Speakers-*-linux-x86_64.tar.xz.part* | tar -xJf -
./Ecoscribe-Speakers-*-linux-x86_64/install.sh
```

Then quit Ecoscribe and open it again. With an NVIDIA driver 580 or newer the add-on runs on the graphics card;
otherwise it runs on the processor, slower.

**Read inside windows** (Settings > Words, off by default): with it on, Ecoscribe keeps the text on the clipboard
instead of pasting when no text box has the cursor, and spells names the way the window you dictate into shows
them. It turns on the desktop's accessibility, which makes some apps (browsers, Electron apps) a little slower, so it
stays off unless you want it. Turned off again, accessibility goes back to how it was.

## 3. Where your files are

| What | Where |
|---|---|
| The app (this version and the one before) | `~/.local/share/ecoscribe/app` |
| History, transcripts, crash reports | `~/.local/share/ecoscribe` |
| Settings | `~/.config/ecoscribe` |
| Start at login | `~/.config/autostart/ecoscribe.desktop` |
| KDE only: a window rule that gives the title bar the Light or Dark picked in Settings, when it differs from the desktop's | `~/.config/kwinrulesrc`, the rule "Ecoscribe: the title bar follows its Light or Dark setting" |
| The speaker add-on | `~/.local/share/ecoscribe-speakers` |

Only your own account on this computer can open your recordings, transcripts, history and settings. A file you download
from Ecoscribe gets the same access as any other file you save. If you set another folder for recordings
(`[transcribe] root` in `config.toml`), only Ecoscribe's own files in it are closed off; the folder and everything else
in it stay as they are.

To remove Ecoscribe: quit it, then delete `~/.local/share/ecoscribe/app`,
`~/.local/share/applications/ecoscribe.desktop` and `~/.config/autostart/ecoscribe.desktop` (and the other two
folders above to remove your history and settings too).

## 4. Not on Linux yet

Nothing: every feature runs on Linux. [FEATURES.md](../FEATURES.md) has the full table.

