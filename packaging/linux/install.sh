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
