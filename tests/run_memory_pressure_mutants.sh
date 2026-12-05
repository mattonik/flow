#!/bin/sh
# Shows that tests/niri_memory_pressure_smoke.py fails when any piece of ADR-0019 is switched off (in the guest, under
# tests/run_memory_pressure_smoke.sh, which holds the screen lock and stops the installed shell). Each mutant switches one
# piece off, by its value (a runtime drop-in the smoke removes) or by its call site (a copy of session/ with one line
# changed; the symbols stay), and must fail with the message of the check that piece serves: a failure anywhere else does
# not count. The unchanged run passes first.
#
#   tests/run_memory_pressure_mutants.sh WORK [MUTANT...]
set -u
checkout=$(cd "$(dirname "$0")/.." && pwd)
work=$1
shift
only=" $* "
mkdir -p "$work"
runner="$checkout/tests/run_memory_pressure_smoke.sh"
pass=0 fail=0

# A copy of session/ with one exact line replaced (the replacement must change something).
mutate() {  # NAME FILE OLD NEW
    dir="$work/mut-$1"
    rm -rf "$dir"; cp -r "$checkout/session" "$dir"; rm -rf "$dir/__pycache__"
    python3 - "$dir/$2" "$3" "$4" <<'PY' || exit 2
import sys
path, old, new = sys.argv[1:]
text = open(path).read()
assert text.count(old) == 1, f"{path}: {old!r} found {text.count(old)} times"
open(path, "w").write(text.replace(old, new))
PY
    echo "$dir"
}

expect() {  # NAME MESSAGE ARGS...
    name=$1 message=$2; shift 2
    case "$only" in "  ") ;; *" $name "*) ;; *) return ;; esac
    log="$work/$name.log"
    FLOW_SCREEN_LOCK_HELD=1 "$runner" "$work/run-$name" "$@" > "$log" 2>&1; rc=$?
    if [ "$name" = unchanged ]; then
        if [ $rc -eq 0 ]; then echo "ok   unchanged: passes"; pass=$((pass + 1)); else echo "FAIL unchanged: failed (see $log)"; fail=$((fail + 1)); fi
    elif [ $rc -ne 0 ] && grep -qF "FAIL $message" "$log"; then
        echo "ok   $name: caught by \"$message\""; pass=$((pass + 1))
    else
        echo "FAIL $name: not caught by \"$message\" (exit $rc; see $log)"; grep -E "^(FAIL|FAILED)" "$log" | head -3; fail=$((fail + 1))
    fi
}

eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
exec 9>/tmp/floe-screen.lock
flock -w "${FLOW_LOCK_WAIT:-1800}" 9 || { echo "screen lock busy" >&2; exit 1; }
echo "installed system: $(readlink /run/current-system)"

expect unchanged "" --group swap
expect unchanged-pressure "" --group pressure
# oomd's policy on app.slice, by its value: ManagedOOMSwap and ManagedOOMMemoryPressure back to auto.
expect oomd-swap "systemd-oomd killed the hog, for memory-used" --group swap --neutralise oomd
expect oomd-pressure "systemd-oomd killed the hog, for memory-pressure" --group pressure --neutralise oomd
# The desktop's swap setting, by its value: session.slice's MemorySwapMax back to infinity.
expect session-swap "session.slice held no swap at any sample" --group swap --neutralise swap
# The scope, by its call site: app_command runs the app in no scope of its own.
dir=$(mutate scope launching.py '    if os.environ.get("FLOW_APP_SCOPES") != "1":' '    if True:')
expect scope "the hog runs in app.slice, in a scope named for its desktop entry" --group swap --search-session "$dir"
# The scope's name, by its call site: no desktop id, so an unnamed run-*.scope.
dir=$(mutate scope-name launching.py '    app_id = desktop_id(args)' '    app_id = None')
expect scope-name "the hog runs in app.slice, in a scope named for its desktop entry" --group pressure --search-session "$dir"
# The notice's wiring, by its call sites: the controller watches nothing, or the shell ignores what it sends.
dir=$(mutate controller flow_controller.py 'listened, oom_notice.MONITOR).serve()' 'listened, None).serve()')
expect controller 'the shell showed "Memory Hog was closed"' --group pressure --controller-session "$dir"
dir=$(mutate shell shell.qml '                else if (message.oom_killed) root.appClosedForMemory(message.oom_killed)' '')
expect shell 'the shell showed "Memory Hog was closed"' --group pressure --shell "$dir/shell.qml"
# The desktop's slice, by its value: the shell under test in app.slice.
expect shell-slice "the shell under test runs in session.slice" --group pressure --shell-slice app.slice

echo "$pass passed, $fail failed"
[ $fail -eq 0 ]
