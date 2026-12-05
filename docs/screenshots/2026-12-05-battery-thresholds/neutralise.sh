#!/bin/sh
# Proves each new battery-threshold check can fail. Run in the test guest, in the Niri session's user, from a copy of the
# checkout (NOT the guest's installed tree):  sh neutralise.sh <checkout copy> <log file>
#
# For each mutant it copies the checkout, switches one behaviour off with its symbols kept (a Python replace that asserts the
# text was there), and runs
#   - the unit tests of the thresholds (tests/test_system_panels.py) on the copy, and
#   - the guest smoke (tests/run_battery_smoke.sh, the scenarios that exercise it) against the copy's shell,
# then requires each to FAIL, and the smoke to fail with the message of its own check (grep), so a flake does not count as a
# kill. The unmutated copy is run first and must pass. The installed shell is stopped meanwhile and started again after; the
# screen lock is held for the whole run. Two mutants of modules/flow.nix are built through the flake's module check instead.
set -u
src=$1 log=$2
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export NIRI_SOCKET=$(ls /run/user/1000/niri.wayland-1.*.sock)
exec 9>/tmp/floe-screen.lock
flock -w 3600 9
export FLOW_SCREEN_LOCK_HELD=1
work=$(dirname "$src")/mutants
trap 'systemctl --user start flow-shell' EXIT
exec >>"$log" 2>&1
echo "system: $(readlink /run/current-system)"
echo "checkout: $src"
systemctl --user stop flow-shell
failed=0

mutate() {  # mutate <name> <file> <old> <new>: a copy of the checkout with <old> replaced by <new> in <file>
    rm -rf "$work/$1"; mkdir -p "$work/$1"; cp -R "$src/." "$work/$1/"
    find "$work/$1" -name __pycache__ -prune -exec rm -rf {} +
    python3 - "$work/$1/$2" "$3" "$4" <<'EOF'
import sys
path, old, new = sys.argv[1:]
text = open(path).read()
assert text.count(old) == 1, f"{old!r} found {text.count(old)} times in {path}"
open(path, "w").write(text.replace(old, new))
EOF
}

smoke() {  # smoke <dir> <scenarios>: the smoke against <dir>'s shell
    (cd "$1" && FLOW_BATTERY_SCENARIOS=$2 sh tests/run_battery_smoke.sh 2>&1)
}

mutant() {  # mutant <name> <description> <file> <old> <new> <scenarios> <expected smoke message> [unit test must fail: yes|no]
    name=$1 description=$2 file=$3 old=$4 new=$5 scenarios=$6 expected=$7 unit=${8:-yes}
    echo; echo "=== mutant $name: $description"
    mutate "$name" "$file" "$old" "$new" || { echo "NOT APPLIED"; failed=1; return; }
    if [ "$unit" = yes ]; then
        if (cd "$work/$name" && python3 -B -m unittest tests.test_system_panels 2>&1 | tail -4); then :; fi
        (cd "$work/$name" && python3 -B -m unittest tests.test_system_panels >/dev/null 2>&1) \
            && { echo "UNIT TESTS STILL PASS (not killed by them)"; failed=1; } || echo "unit tests: FAIL (killed)"
    fi
    out=$(smoke "$work/$name" "$scenarios"); rc=$?
    echo "$out" | tail -4
    if [ $rc -ne 0 ] && echo "$out" | grep -qF "$expected"; then echo "smoke: FAIL with the check's own message (killed)"
    else echo "smoke: NOT KILLED (exit $rc; expected message: $expected)"; failed=1; fi
}

echo; echo "=== control: the unmutated checkout, every scenario"
rm -rf "$work"; mkdir -p "$work"
cp -R "$src/." "$work/control/" 2>/dev/null || { mkdir -p "$work/control"; cp -R "$src/." "$work/control/"; }
find "$work/control" -name __pycache__ -prune -exec rm -rf {} +
out=$(smoke "$work/control" "defaults,custom,invalid,text,range,half"); rc=$?
echo "$out" | tail -40
[ $rc -eq 0 ] && echo "control: PASS" || { echo "control: FAILED (exit $rc); the mutants below mean nothing"; failed=1; }

Q=session/shell.qml
mutant ignores-env "both thresholds stay 20 and 5, the environment ignored" $Q \
    'readonly property real batteryLowPercent: batteryThresholds.low
    readonly property real batteryCriticalPercent: batteryThresholds.critical' \
    'readonly property real batteryLowPercent: 20 + 0 * batteryThresholds.low
    readonly property real batteryCriticalPercent: 5 + 0 * batteryThresholds.critical' \
    custom "uses 20 and 5, not 30 and 10"
mutant ignores-low-env "the Low threshold stays 20" $Q \
    'readonly property real batteryLowPercent: batteryThresholds.low' \
    'readonly property real batteryLowPercent: 20 + 0 * batteryThresholds.low' \
    custom "uses 20 and 10, not 30 and 10"
mutant ignores-critical-env "the Critical threshold stays 5" $Q \
    'readonly property real batteryCriticalPercent: batteryThresholds.critical' \
    'readonly property real batteryCriticalPercent: 5 + 0 * batteryThresholds.critical' \
    custom "uses 30 and 5, not 30 and 10"
mutant wrong-default "a shell without the variables uses 25 for Low" $Q \
    'const defaults = { low: 20, critical: 5 }' 'const defaults = { low: 25, critical: 5 }' \
    defaults "uses 25 and 5, not 20 and 5"
mutant accepts-invalid-pair "a critical not below low is accepted" $Q \
    'if (critical >= low) {' 'if (false) {' \
    invalid "uses 30 and 40, not 20 and 5"
mutant no-complaint-for-pair "a critical not below low is refused but not logged" $Q \
    'console.warn("battery: FLOW_BATTERY_CRITICAL=" + critical' 'void ("battery: FLOW_BATTERY_CRITICAL=" + critical' \
    invalid "should log one warning, not 0"
mutant accepts-half-pair "only one variable set is taken as it is" $Q \
    'if (low === null || critical === null) {' 'if (false) {' \
    half "uses 30 and 0, not 20 and 5"
mutant accepts-above-100 "a value above 100 is accepted" $Q \
    'Number(text) <= 100' 'Number(text) <= 1000' \
    range "uses 101 and 10, not 20 and 5"
mutant accepts-hex "any text JavaScript reads as a number is accepted" $Q \
    '/^[0-9]+(\.[0-9]+)?$/.test(text) && ' '' \
    text "uses 30 and 5, not 20 and 5"
mutant accepts-garbage "every value is taken as it is (no check at all)" $Q \
    'if (/^[0-9]+(\.[0-9]+)?$/.test(text) && Number(text) <= 100) return Number(text)' 'return Number(text)' \
    text,range "uses 30 and 5, not 20 and 5"

# The launcher, through the flake's module check (the same build CI runs): it greps the launcher of the default
# configuration (20 and 5) and of one with services.upower.percentageLow = 30 and percentageCritical = 10.
module() {  # module <name> <description> <old> <new> <expected build message>
    echo; echo "=== mutant $1: $2"
    mutate "$1" modules/flow.nix "$3" "$4" || { echo "NOT APPLIED"; failed=1; return; }
    (cd "$work/$1" && python3 -B -m unittest tests.test_system_panels >/dev/null 2>&1) \
        && { echo "UNIT TESTS STILL PASS (not killed by them)"; failed=1; } || echo "unit tests: FAIL (killed)"
    out=$(cd "$work/$1" && sudo -n nix --extra-experimental-features "nix-command flakes" build -L --no-link \
        --option ssl-cert-file /etc/floe-test/host-trust.pem path:.#checks.aarch64-linux.module 2>&1); rc=$?
    echo "$out" | grep -v "^warning" | tail -6
    # Killed only by the check's own greps (they run after Niri's validation, which logs config is valid): a build that failed to download something proves nothing.
    if [ $rc -ne 0 ] && echo "$out" | grep -q "Reason: builder failed with exit code 1" && echo "$out" | grep -q "niri: config is valid" && ! echo "$out" | grep -q "unable to download"; then
        echo "module check: FAIL in flow-module-check itself (killed)"
    else echo "module check: NOT KILLED by the check (exit $rc)"; failed=1; fi
}
module launcher-hardcoded "the launcher exports 20, whatever the option" \
    'export FLOW_BATTERY_LOW=${toString config.services.upower.percentageLow}' 'export FLOW_BATTERY_LOW=20'
module launcher-no-critical "the launcher exports no Critical" \
    'export FLOW_BATTERY_CRITICAL=${toString config.services.upower.percentageCritical}' ': # no critical'

echo
[ $failed -eq 0 ] && echo "RESULT: the control passes and every mutant is killed" || echo "RESULT: SOMETHING DID NOT GO AS EXPECTED"
exit $failed
