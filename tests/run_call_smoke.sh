#!/usr/bin/env bash
# Run tests/niri_call_smoke.py (ADR-0020's check 6 in the guest) as the user, from a copy of the checkout, in the Niri
# session's whole environment (an ssh login has XDG_SESSION_TYPE=tty, and Chromium then shares an empty X11 screen):
# under the screen lock, with the installed shell stopped and started again afterwards. TERM, INT and HUP reach the
# smoke, which removes its fake devices itself; what a smoke killed outright leaves (its feeders, its PulseAudio
# modules, v4l2loopback) is removed here.
#
# Tools the guest lacks are built from the nixpkgs of the guest's flake (FLOW_GUEST_FLAKE, default /etc/floe-test):
# GStreamer with its base and good plugins (the camera's test pattern), pulseaudio (pactl, parec), and v4l2loopback
# for the running system's kernel (nixosConfigurations.floe-test, or FLOW_GUEST_SYSTEM); FLOW_NIX (default
# "sudo -n nix") and FLOW_NIX_ARGS (for the UTM guest: "--option ssl-cert-file /etc/floe-test/host-trust.pem") apply
# as in run_microphone_smoke.sh. The build results are garbage-collector roots under FLOW_CALL_ROOTS (default
# ~/flow-call/roots), which stay until removed. Loading v4l2loopback needs sudo.
#
# The real Flow state, settings, appearance, recovery markers and Niri include links are checksummed before and after
# and must be the same (but for ADR-0020's daily log once the installed shell has started again). WirePlumber's state keeps the volume and mute of every node it has seen, and the user's chosen
# default devices (default-nodes): once WirePlumber stops after the run, default-nodes must be as before (the run's
# devices are defaults by their priority only), and the rest is put back as it was before WirePlumber starts again.
# Arguments go to the smoke (--out DIR, --neutralise session-type).
set -u
cd "$(dirname "$0")/.."
if [ -z "${FLOW_SCREEN_LOCK_HELD:-}" ]; then
    exec 9>/tmp/floe-screen.lock
    flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
fi
echo "system: $(readlink /run/current-system)"
nix_build() {
    ${FLOW_NIX:-sudo -n nix} build --print-out-paths --option flake-registry '' \
        --extra-experimental-features "nix-command flakes" ${FLOW_NIX_ARGS:-} "$@"
}
flake=${FLOW_GUEST_FLAKE:-/etc/floe-test}
roots=${FLOW_CALL_ROOTS:-$HOME/flow-call/roots}
mkdir -p "$roots"
if [ -z "${FLOW_V4L2LOOPBACK:-}" ]; then
    FLOW_V4L2LOOPBACK=$(nix_build --out-link "$roots/v4l2loopback" \
        "path:$flake#nixosConfigurations.${FLOW_GUEST_SYSTEM:-floe-test}.config.boot.kernelPackages.v4l2loopback") || exit 1
fi
export FLOW_V4L2LOOPBACK
paths=$(cd /tmp && nix_build --out-link "$roots/tools" --inputs-from "path:$flake" nixpkgs#gst_all_1.gstreamer.out \
    nixpkgs#gst_all_1.gstreamer.bin nixpkgs#gst_all_1.gst-plugins-base nixpkgs#gst_all_1.gst-plugins-good \
    nixpkgs#pulseaudio) || exit 1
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
    # With "trial", ADR-0020's daily log (~/.local/state/flow/trial) too. Once the installed shell has started again it
    # is left out: on a trial build the log records that start and its controller's (session/trial_log.py).
    if [ "${1:-}" = trial ]; then
        find ~/.local/state/flow -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
    else
        find ~/.local/state/flow -path ~/.local/state/flow/trial -prune -o -type f -print0 2>/dev/null | sort -z \
            | xargs -0 -r sha256sum
    fi
    sha256sum ~/.config/flow-settings.ini ~/.config/floe-appearance.ini 2>/dev/null
    for link in ~/.config/flow/niri-*.kdl; do [ -L "$link" ] && echo "$link -> $(readlink "$link")"; done
    for marker in "$XDG_RUNTIME_DIR"/flow-recovery-*; do [ -f "$marker" ] && echo "$marker $(sha256sum < "$marker")"; done
    find ~/.local/state/wireplumber -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum
}
command -v flow-niri-appearance >/dev/null && flow-niri-appearance
before=$(sums trial)
before_shell=$(sums)
wireplumber=$(mktemp -d)
if [ -d ~/.local/state/wireplumber ]; then
    cp -a ~/.local/state/wireplumber/. "$wireplumber/" || { echo "Could not keep WirePlumber's state" >&2; exit 1; }
fi
[ -e /sys/module/v4l2loopback ] && loopback_before=1 || loopback_before=
export FLOW_CALL_LEFTOVERS=$wireplumber.leftovers
: > "$FLOW_CALL_LEFTOVERS"
was_active=$(systemctl --user is-active flow-shell)
systemctl --user stop flow-shell
python3 tests/niri_call_smoke.py "$@" 9>&- &
pid=$!
trap 'kill -TERM $pid 2>/dev/null' TERM INT HUP
wait $pid; status=$?
while kill -0 $pid 2>/dev/null; do wait $pid; status=$?; done
trap - TERM INT HUP
# A smoke killed outright leaves its windows (whose Chromium holds the camera), its folders, its feeders, its modules
# and the camera: what it noted and didn't remove.
leftover() { sed -n "s/^$1 //p" "$FLOW_CALL_LEFTOVERS"; }
for id in $(leftover window); do
    niri msg action close-window --id "$id" 2>/dev/null && echo "closed the window the smoke left ($id)"
done
for id in $(leftover pgid); do
    kill -TERM -- "-$id" 2>/dev/null && echo "stopped the feeders the smoke left (process group $id)"
done
for id in $(leftover module); do
    pactl unload-module "$id" 2>/dev/null && echo "unloaded the PulseAudio module the smoke left ($id)"
done
if [ -n "$(leftover window)$(leftover pgid)" ]; then sleep 5; fi
for path in $(leftover folder); do  # the state folder and Chromium's profile
    case "$path" in /tmp/flow-call-*) rm -rf "$path" && echo "removed the folder the smoke left ($path)" ;; esac
done
rm -f "$FLOW_CALL_LEFTOVERS"
if [ -z "$loopback_before" ] && [ -e /sys/module/v4l2loopback ]; then
    sleep 2
    sudo -n rmmod v4l2loopback && echo "removed the v4l2loopback camera the smoke left" || status=1
fi
# WirePlumber writes the run's nodes into its state as it sees them, and again from memory as it stops: stopped, the
# user's default devices compared, its state put back, started.
systemctl --user stop wireplumber
if ! cmp -s "$wireplumber/default-nodes" ~/.local/state/wireplumber/default-nodes 2>/dev/null \
        && { [ -e "$wireplumber/default-nodes" ] || [ -e ~/.local/state/wireplumber/default-nodes ]; }; then
    echo "The run changed the user's default devices (WirePlumber's default-nodes):" >&2
    diff "$wireplumber/default-nodes" ~/.local/state/wireplumber/default-nodes >&2
    status=1
fi
rm -rf ~/.local/state/wireplumber && mkdir -p ~/.local/state/wireplumber && cp -a "$wireplumber/." ~/.local/state/wireplumber/
rm -rf "$wireplumber"
systemctl --user start wireplumber
during=$(sums trial)
[ "$was_active" = active ] && systemctl --user start flow-shell
sleep 5
after=$(sums)
changed() {
    echo "The real Flow state, settings, appearance, markers, Niri links or WirePlumber state changed, $1:" >&2
    diff <(echo "$3") <(echo "$2") >&2
    status=1
}
[ "$before" = "$during" ] || changed "before the installed shell started again" "$during" "$before"
[ "$before_shell" = "$after" ] || changed "after the installed shell started again (but for the daily log)" "$after" \
    "$before_shell"
if [ "$before" = "$during" ] && [ "$before_shell" = "$after" ]; then
    echo "The real Flow state, settings, appearance, recovery markers, Niri links and WirePlumber state are unchanged" \
        "(its default devices before it was put back); flow-shell $(systemctl --user is-active flow-shell)"
fi
exit $status
