#!/bin/sh
# Point ~/.config/flow/niri-appearance.kdl, which niri.kdl includes, at Niri's colours for the Desk's
# current appearance and accent, and ~/.config/flow/niri-motion.kdl at Niri's animations for Reduce motion.
# Run by the installed shell at startup and when the appearance, the accent or Reduce motion changes.
# It also tells apps (ADR-0024): GNOME's color-scheme and accent-color, which the portal passes to GTK 4,
# Chromium and Qt 6 apps, are written with dconf when they differ.
#
# The file is a symlink into the installed shell's directory (FLOW_SHELL_DIR, /etc/flow), so it
# follows upgrades and rollbacks: a generation without the target leaves a dangling link, which
# Niri's optional include treats as missing. The settings are read when the links are set, under a lock,
# so two quick toggles can never finish in the wrong order.
dir=${FLOW_SHELL_DIR:-/etc/flow}
link="$HOME/.config/flow/niri-appearance.kdl"
mkdir -p "${link%/*}" || exit 1
if command -v flock >/dev/null 2>&1; then
    exec 9>"${XDG_RUNTIME_DIR:-${link%/*}}/flow-niri-appearance.lock" && flock 9
fi
settings="${XDG_CONFIG_HOME:-$HOME/.config}/floe-appearance.ini"
mode=dark
if grep -qx 'lightMode=true' "$settings" 2>/dev/null; then
    mode=light
fi
# The accent: a swatch's id from accents.tsv (generated from the tokens: id, then GNOME's accent name), its
# first line the default. The default's colours are niri-<mode>.kdl, the others' niri-<mode>-<id>.kdl.
default=$(head -n 1 "$dir/accents.tsv" 2>/dev/null | cut -f 1)
accent=$(grep -m 1 '^accent=' "$settings" 2>/dev/null | cut -d = -f 2-)
case $accent in
    *[!a-z-]* | '') accent=$default ;;
esac
gnome=$(grep -m 1 "^$accent	" "$dir/accents.tsv" 2>/dev/null | cut -f 2)
if [ -z "$gnome" ]; then
    accent=$default
    gnome=$(grep -m 1 "^$accent	" "$dir/accents.tsv" 2>/dev/null | cut -f 2)
fi
colours=niri-$mode.kdl
if [ -n "$accent" ] && [ "$accent" != "$default" ]; then
    colours=niri-$mode-$accent.kdl
fi
# Reduce motion: Niri's own animations (its overview's zoom, a column scrolling into view, a window opening) are
# off too, through a second include, ~/.config/flow/niri-motion.kdl.
motion=moving
if grep -qx 'reduceMotion=true' "$settings" 2>/dev/null; then
    motion=still
fi
point() {
    [ "$(readlink "$1")" = "$2" ] && return 0
    ln -sfn "$2" "$1.new" && mv -f "$1.new" "$1"
}
point "$link" "$dir/$colours" && point "${link%/*}/niri-motion.kdl" "$dir/niri-$motion.kdl" || exit 1
# Apps: only a changed key is written, so a start with nothing new announces nothing to running apps.
tell() {
    [ "$(dconf read "$1" 2>/dev/null)" = "'$2'" ] || dconf write "$1" "'$2'"
}
if command -v dconf >/dev/null 2>&1; then
    tell /org/gnome/desktop/interface/color-scheme "prefer-$mode"
    [ -z "$gnome" ] || tell /org/gnome/desktop/interface/accent-color "$gnome"
fi
