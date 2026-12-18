#!/bin/sh
# Install Ecoscribe for this user (dictado-dbae.8). No root, nothing outside the home folder:
#   ~/.local/share/ecoscribe/app/<version>/   the app (this tarball's app/ folder)
#   ~/.local/share/ecoscribe/app/current      a link to the version in use, swapped in one step
#   ~/.local/share/applications/ecoscribe.desktop and the icon, so the app menu has Ecoscribe
#   ~/.config/autostart/ecoscribe.desktop     on a first install only (Settings > Start at login turns it off)
# The version before stays next to the new one; older ones go. Run it from the unpacked tarball:
#   ./install.sh [--wait PID] [--no-start] [--after-update] [--skip-audio-check]
# --wait PID: the running app that started this update; waits for it to end (at most 120 s).
# Before the `current` link moves, the new build must reach the system's sound (`Ecoscribe --audio-check`,
# dictado-diun): a build that can't open a mic is not installed and the version before stays in use (exit 4).
# --skip-audio-check (or ECOSCRIBE_SKIP_AUDIO_CHECK=1, which also reaches self-updates): for a computer with no
# sound server at all.
# An open window keeps running the code it started with (dictado-uwga): each window (`--ui`) of another copy is ended
# and opens again on this version, on the page it showed, on the desktop that window ran on (its own display variables:
# the shell running this may have none). A closed window stays closed; a window whose desktop can't be told is left
# open. ECOSCRIBE_LEAVE_WINDOW=1 leaves
# the window alone: Install now's script (selfinstall.py) ends it itself and opens the new version on Home.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
VERSION=$(cat "$HERE/VERSION")
DATA=${XDG_DATA_HOME:-$HOME/.local/share}
CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}
ROOT=$DATA/ecoscribe/app
WAIT_PID=""
START=1
AFTER=""
AUDIO_CHECK=1
[ "${ECOSCRIBE_SKIP_AUDIO_CHECK:-}" = 1 ] && AUDIO_CHECK=0

while [ $# -gt 0 ]; do
    case "$1" in
        --wait) WAIT_PID=$2; shift 2 ;;
        --no-start) START=0; shift ;;
        --after-update) AFTER="--after-update"; shift ;;
        --skip-audio-check) AUDIO_CHECK=0; shift ;;
        *) echo "install.sh: unknown option $1" >&2; exit 2 ;;
    esac
done

say() { echo "Ecoscribe $VERSION: $*"; }

if [ -n "$WAIT_PID" ]; then
    n=0
    while kill -0 "$WAIT_PID" 2>/dev/null && [ $n -lt 240 ]; do sleep 0.5; n=$((n + 1)); done
fi

# Never while a meeting records: its process runs from the installed app (ecoscribe.iss does the same on Windows).
if pgrep -f -- "$ROOT/.*/Ecoscribe --meeting" >/dev/null 2>&1; then
    say "a meeting is recording, so nothing was changed. Run this again when the meeting is over." >&2
    exit 3
fi

FIRST=1
[ -e "$ROOT/current" ] && FIRST=0
PREVIOUS=""
[ -L "$ROOT/current" ] && PREVIOUS=$(readlink "$ROOT/current")

mkdir -p "$ROOT"
rm -rf "$ROOT/$VERSION.new"
cp -a "$HERE/app" "$ROOT/$VERSION.new"
if [ $AUDIO_CHECK = 1 ]; then
    T=""
    command -v timeout >/dev/null 2>&1 && T="timeout 60"
    if ! (cd "$HOME" && $T "$ROOT/$VERSION.new/Ecoscribe" --audio-check); then
        rm -rf "$ROOT/$VERSION.new"
        say "this build can't open a mic through the system's sound, so it was not installed." >&2
        [ -n "$PREVIOUS" ] && say "version $PREVIOUS stays in use." >&2
        exit 4
    fi
fi
if [ "$PREVIOUS" = "$VERSION" ]; then  # the same version again: the running copy moves aside first
    rm -rf "$ROOT/$VERSION.old"
    mv "$ROOT/$VERSION" "$ROOT/$VERSION.old"
fi
rm -rf "$ROOT/$VERSION"
mv "$ROOT/$VERSION.new" "$ROOT/$VERSION"
ln -sfn "$VERSION" "$ROOT/current.new"
mv -T "$ROOT/current.new" "$ROOT/current"  # one rename: the link always points at a whole version

# The open window of another copy, found by the program it runs: /proc names the real folder, and $HOME may be a link
# (/home on Bazzite), so the install folder is compared resolved.
REAL_ROOT=$(cd "$ROOT" && pwd -P)
old_windows() {
    for d in /proc/[0-9]*; do
        exe=$(readlink "$d/exe" 2>/dev/null) || continue
        case "$exe" in
            "$REAL_ROOT/$VERSION/Ecoscribe") continue ;;
            "$REAL_ROOT"/*/Ecoscribe|"$REAL_ROOT"/*/"Ecoscribe (deleted)") ;;
            *) continue ;;
        esac
        if tr '\0' '\n' <"$d/cmdline" 2>/dev/null | grep -qx -- --ui; then echo "${d#/proc/}"; fi
    done
    return 0
}
# The desktop the window runs on, from its own process: Claude and other background shells that run this install have
# no display, and a window started without one can't open (Qt exits).
window_display() {
    tr '\0' '\n' <"/proc/$1/environ" 2>/dev/null | grep -E \
        '^(WAYLAND_DISPLAY|DISPLAY|XAUTHORITY|XDG_RUNTIME_DIR|XDG_SESSION_TYPE|XDG_CURRENT_DESKTOP|DBUS_SESSION_BUS_ADDRESS|QT_QPA_PLATFORM)=' \
        || true
}
WINDOWS=""
[ "${ECOSCRIBE_LEAVE_WINDOW:-}" = 1 ] || WINDOWS=$(old_windows)
PAGE=""
SHOWN=""
if [ -n "$WINDOWS" ]; then
    SHOWN=$(window_display "$(echo "$WINDOWS" | head -n 1)")
    if ! echo "$SHOWN" | grep -qE '^(WAYLAND_DISPLAY|DISPLAY)=.'; then
        say "the open window was left as it is: its desktop can't be told. To see this version, close it and open Ecoscribe again."
        WINDOWS=""
    fi
fi
if [ -n "$WINDOWS" ]; then
    PAGE=$(head -n 1 "${ECOSCRIBE_DATA_DIR:-$DATA/ecoscribe}/window_page.txt" 2>/dev/null || true)  # the window keeps it
    case "$PAGE" in [a-z]*) ;; *) PAGE="" ;; esac
    for p in $WINDOWS; do kill "$p" 2>/dev/null || true; done
    n=0
    while [ -n "$(old_windows)" ] && [ $n -lt 10 ]; do sleep 0.5; n=$((n + 1)); done
    for p in $(old_windows); do kill -9 "$p" 2>/dev/null || true; done
fi

# Keep this version and the one before; the rest go.
for d in "$ROOT"/*; do
    b=$(basename "$d")
    case "$b" in current|"$VERSION"|"$PREVIOUS") continue ;; esac
    rm -rf "$d"
done

EXE="$ROOT/current/Ecoscribe"
mkdir -p "$DATA/applications" "$DATA/icons/hicolor/256x256/apps"
cp "$HERE/ecoscribe.png" "$DATA/icons/hicolor/256x256/apps/ecoscribe.png"
cat > "$DATA/applications/ecoscribe.desktop.tmp" <<EOF
[Desktop Entry]
Type=Application
Name=Ecoscribe
GenericName=Dictation
Comment=Dictation and meeting notes, on this computer
Exec="$EXE" --ui
Icon=ecoscribe
Terminal=false
Categories=Utility;Accessibility;AudioVideo;
StartupWMClass=ecoscribe
EOF
mv "$DATA/applications/ecoscribe.desktop.tmp" "$DATA/applications/ecoscribe.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$DATA/applications" || true

if [ $FIRST = 1 ] && [ ! -e "$CONFIG/autostart/ecoscribe.desktop" ]; then
    mkdir -p "$CONFIG/autostart"
    cat > "$CONFIG/autostart/ecoscribe.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Ecoscribe
Comment=Dictation and meeting notes, on this computer
Exec="$EXE"
Icon=ecoscribe
Terminal=false
X-GNOME-Autostart-enabled=true
X-KDE-autostart-phase=2
EOF
fi

say "installed in $ROOT/$VERSION"
if [ $START = 1 ]; then
    # From home, never from this unpacked folder: it is deleted after the install (dictado-531s)
    (cd "$HOME" && nohup "$EXE" $AFTER >/dev/null 2>&1 &)
fi
if [ -n "$WINDOWS" ]; then  # from home too, in its own session so it outlives the shell that ran this
    set -- env -u WAYLAND_DISPLAY -u DISPLAY  # the old window's desktop, never this shell's
    while IFS= read -r v; do if [ -n "$v" ]; then set -- "$@" "$v"; fi; done <<EOF
$SHOWN
EOF
    if command -v setsid >/dev/null 2>&1; then set -- "$@" setsid; fi
    set -- "$@" nohup "$EXE" --ui
    if [ -n "$PAGE" ]; then set -- "$@" --page "$PAGE"; fi
    (cd "$HOME" && "$@" >/dev/null 2>&1 &)
    say "the open window was started again on this version${PAGE:+, on the page it showed}"
fi
