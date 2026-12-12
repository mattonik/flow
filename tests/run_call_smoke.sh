#!/usr/bin/env bash
# Run tests/niri_call_smoke.py (ADR-0020's check 6 in the guest) as the user, from a copy of the checkout, in the Niri
# session's whole environment (an ssh login has XDG_SESSION_TYPE=tty, and Chromium then shares an empty X11 screen):
# under the screen lock, with the installed shell stopped and started again afterwards, whatever happened.
#
# Tools the guest lacks are built from the nixpkgs of the guest's flake (FLOW_GUEST_FLAKE, default /etc/floe-test):
# GStreamer with its base and good plugins (the camera's test pattern), pulseaudio (pactl, parec), and v4l2loopback
# for the running system's kernel (nixosConfigurations.floe-test, or FLOW_GUEST_SYSTEM); FLOW_NIX (default
# "sudo -n nix") and FLOW_NIX_ARGS (for the UTM guest: "--option ssl-cert-file /etc/floe-test/host-trust.pem") apply
# as in run_microphone_smoke.sh. The build results are linked under FLOW_CALL_ROOTS (default ./call-roots), so they
# stay until that folder goes. Loading v4l2loopback needs sudo.
#
# The real Flow state, settings, appearance, recovery markers and Niri include links are checksummed before and after
# and must be the same; so must WirePlumber's state, which keeps the volume and mute of every node it has seen: it is
# put back as it was, and WirePlumber restarted to forget the run's nodes. Arguments go to the smoke (--out DIR,
# --neutralise session-type).
set -u
cd "$(dirname "$0")/.."
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
fi
echo "system: $(readlink /run/current-system)"
nix_build() {
    ${FLOW_NIX:-sudo -n nix} build --no-link --print-out-paths --option flake-registry '' \
        --extra-experimental-features "nix-command flakes" ${FLOW_NIX_ARGS:-} "$@"
}
flake=${FLOW_GUEST_FLAKE:-/etc/floe-test}
roots=${FLOW_CALL_ROOTS:-$PWD/call-roots}
mkdir -p "$roots"
if [ -z "${FLOW_V4L2LOOPBACK:-}" ]; then
    FLOW_V4L2LOOPBACK=$(nix_build \
        "path:$flake#nixosConfigurations.${FLOW_GUEST_SYSTEM:-floe-test}.config.boot.kernelPackages.v4l2loopback") || exit 1
fi
export FLOW_V4L2LOOPBACK
paths=$(cd /tmp && nix_build --inputs-from "path:$flake" nixpkgs#gst_all_1.gstreamer.out nixpkgs#gst_all_1.gstreamer.bin \
    nixpkgs#gst_all_1.gst-plugins-base nixpkgs#gst_all_1.gst-plugins-good nixpkgs#pulseaudio) || exit 1
for p in $FLOW_V4L2LOOPBACK $paths; do ln -sfn "$p" "$roots/$(basename "$p")"; done
plugins=
for p in $paths; do
    [ -d "$p/bin" ] && PATH="$p/bin:$PATH"
    [ -d "$p/lib/gstreamer-1.0" ] && plugins="$plugins${plugins:+:}$p/lib/gstreamer-1.0"
done
export PATH GST_PLUGIN_SYSTEM_PATH_1_0=$plugins
# The Niri session's environment, as systemd's user manager holds it and gives the apps Flow opens.
while IFS= read -r line; do
    case "$line" in PATH=*|HOME=*|USER=*|LOGNAME=*|SHELL=*|PWD=*) continue ;; esac
    name=${line%%=*}; value=${line#*=}
    case "$value" in \$\'*) value=$(printf '%b' "${value:2:${#value}-3}") ;; esac
    export "$name=$value"
done < <(systemctl --user show-environment)
sums() {
    find ~/.local/state/flow -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
    sha256sum ~/.config/flow-settings.ini ~/.config/floe-appearance.ini 2>/dev/null
    for link in ~/.config/flow/niri-*.kdl; do [ -L "$link" ] && echo "$link -> $(readlink "$link")"; done
    for marker in "$XDG_RUNTIME_DIR"/flow-recovery-*; do [ -f "$marker" ] && echo "$marker $(sha256sum < "$marker")"; done
    find ~/.local/state/wireplumber -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
}
command -v flow-niri-appearance >/dev/null && flow-niri-appearance
before=$(sums)
wireplumber=$(mktemp -d)
cp -a ~/.local/state/wireplumber/. "$wireplumber/" 2>/dev/null
was_active=$(systemctl --user is-active flow-shell)
systemctl --user stop flow-shell
python3 tests/niri_call_smoke.py "$@" 9>&-
status=$?
# WirePlumber writes the run's nodes into its state as it sees them, and again from memory as it stops: stopped, its
# state put back, started.
systemctl --user stop wireplumber
rm -rf ~/.local/state/wireplumber && mkdir -p ~/.local/state/wireplumber && cp -a "$wireplumber/." ~/.local/state/wireplumber/
rm -rf "$wireplumber"
systemctl --user start wireplumber
during=$(sums)
[ "$was_active" = active ] && systemctl --user start flow-shell
sleep 5
after=$(sums)
changed() {
    echo "The real Flow state, settings, appearance, markers, Niri links or WirePlumber state changed, $1:" >&2
    diff <(echo "$before") <(echo "$2") >&2
    status=1
}
[ "$before" = "$during" ] || changed "before the installed shell started again" "$during"
[ "$before" = "$after" ] || changed "after the installed shell started again" "$after"
if [ "$before" = "$during" ] && [ "$before" = "$after" ]; then
    echo "The real Flow state, settings, appearance, recovery markers, Niri links and WirePlumber state are unchanged; flow-shell $(systemctl --user is-active flow-shell)"
fi
exit $status
