#!/bin/sh
# Figma's local fonts (tests/niri_figma_fonts_smoke.py) on the installed system, run from the host: a log out and back
# in, the checks, and put-back, in one hold of the guest's screen lock (/tmp/floe-screen.lock).
#
#   FLOW_GUEST="ssh -i KEY -p 41222 floe@127.0.0.1" tests/run_figma_fonts_smoke.sh [NEUTRALISE]
#
# FLOW_GUEST reaches the guest as the user of its Niri session. FLOW_GUEST_DIR is the guest folder the test files go to
# (default ~/flow-figma-fonts); its run folder is removed once put back. NEUTRALISE is fonts-folder or lna (see the
# test). FLOW_GUEST_TRUST is a certificate bundle in the guest that its network's TLS needs (default
# /etc/floe-test/host-trust.pem when it exists); it goes into the run's own Firefox profile only, with NSS's certutil
# from the installed flake's nixpkgs (FLOW_GUEST_FLAKE, default /etc/floe-test/flow).
#
# The guest must run a build with services.flow.figmaFonts.enable, which nixosConfigurations.test leaves off: the
# guest's own configuration extended with it (`.extendModules { modules = [ { services.flow.figmaFonts.enable = true; } ]; }`)
# and installed with switch-to-configuration test. The runner's first phase logs in again, which starts the helper.
set -u
here=$(cd "$(dirname "$0")" && pwd)
: "${FLOW_GUEST:?Set FLOW_GUEST to the command that reaches the guest}"
dir=${FLOW_GUEST_DIR:-'~/flow-figma-fonts'}
flake=${FLOW_GUEST_FLAKE:-/etc/floe-test/flow}
trust=${FLOW_GUEST_TRUST:-/etc/floe-test/host-trust.pem}
guest() { $FLOW_GUEST -o ConnectTimeout=10 "$@"; }
smoke="python3 $dir/niri_figma_fonts_smoke.py"
run="$dir/run"

guest "mkdir -p $dir" || exit 1
for file in niri_figma_fonts_smoke.py niri_reboot_pins_smoke.py; do
    guest "cat > $dir/$file" < "$here/$file" || exit 1
done
neutralise=${1:+--neutralise $1}
trust_args=
if guest "test -e $trust"; then
    certutil=$(guest "sudo -n nix build --no-link --print-out-paths --impure --option flake-registry '' \
        --option ssl-cert-file $trust --extra-experimental-features 'nix-command flakes' \
        --expr '(builtins.getFlake \"path:$flake\").inputs.nixpkgs.legacyPackages.\${builtins.currentSystem}.nss.tools'" \
        | grep -- -tools) || exit 1
    trust_args="--trust $trust --certutil $certutil/bin/certutil"
fi
guest "exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9; echo \"system: \$(readlink /run/current-system)\"
    $smoke relogin $run $neutralise && $smoke check $run $neutralise $trust_args; r=\$?
    $smoke put-back $run || r=1; exit \$r"
rc=$?
guest "grep -q '\"phase\": \"put back\"' $run/record.json && rm -rf $run"
exit $rc
