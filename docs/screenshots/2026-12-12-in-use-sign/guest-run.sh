#!/usr/bin/env bash
# The in-use sign's first step in the guest (ADR-0023), in one hold of the screen lock: install the branch's system,
# run the call smoke, run it with neutralised copies of the shell, then install current main's system.
set -u
W=$1; REV=$2; shift 2
MAIN=${MAIN:-/nix/store/sfjvajprfbd7p2km1nyy18blr4l0rgll-nixos-system-floe-test-26.11.20261107.f4a03c0}
SYS=$(cat "$W/branch-system")
export FLOW_SCREEN_LOCK_HELD=1 FLOW_NIX_ARGS="--option ssl-cert-file /etc/floe-test/host-trust.pem"
exec 9>/tmp/floe-screen.lock
flock -w 3600 9 || { echo "The screen lock is busy" >&2; exit 9; }
echo "held $(date -u +%FT%TZ); current $(readlink /run/current-system)"
[ "$(readlink /run/current-system)" = "$MAIN" ] || { echo "Not main's system: stopping"; exit 3; }
switch() {  # SYSTEM WHAT
    sudo -n "$1/bin/switch-to-configuration" test > "$W/switch-$(date +%s).log" 2>&1; local rc=$?
    echo "$(date -u +%FT%TZ) in-use sign: $2 $1 (switch-to-configuration test rc $rc, no generation)" \
        | sudo -n tee -a /etc/floe-test/installs.log
    [ "$(readlink /run/current-system)" = "$1" ] || echo "WARNING: current system is $(readlink /run/current-system)"
}
# Afterwards current main's build, if built ($W/main-system), else the one that was installed.
AFTER=$MAIN; AFTER_LABEL="main@09e5960 put back"
if [ -s "$W/main-system" ]; then AFTER=$(cat "$W/main-system"); AFTER_LABEL="main@$(cat "$W/main-rev") installed"; fi
trap 'switch "$AFTER" "$AFTER_LABEL"; systemctl --user restart flow-shell' EXIT
switch "$SYS" "claude/in-use-sign@$REV installed"
systemctl --user restart flow-shell
sleep 3
cd "$W/branch"
run() {  # NAME [ARGS...]
    local name=$1; shift
    rm -rf "$W/run-$name"
    tests/run_call_smoke.sh --out "$W/run-$name" "$@" 9>&- > "$W/run-$name.log" 2>&1
    echo "=== $name status $? $(grep -c '"ok": true' "$W/run-$name.log") ok; $(grep '"ok": false\|"result"' "$W/run-$name.log" | head -3)"
}
STEPS=${STEPS:-inuse mask island message pill desk deskall band}
case " $STEPS " in *" inuse "*) run inuse "$@" ;; esac
SHELLQML=$(readlink -f "$SYS/etc/flow/shell.qml"); THEME=$(readlink -f "$SYS/etc/flow/FloeTheme.qml")
neutralise() {  # NAME OLD NEW
    local dir="$W/neut-$1"; rm -rf "$dir"; mkdir -p "$dir"
    cp "$SHELLQML" "$dir/shell.qml"; cp "$THEME" "$dir/FloeTheme.qml"; chmod u+w "$dir"/*
    python3 - "$dir/shell.qml" "$2" "$3" <<'PY' || return 1
import sys
path, old, new = sys.argv[1:]
text = open(path).read()
assert text.count(old) == 1, f"{old!r} found {text.count(old)} times"
open(path, "w").write(text.replace(old, new))
PY
    run "neut-$1" --shell "$dir/shell.qml"
}
case " $STEPS " in *" mask "*) ;; *) false ;; esac && neutralise mask $'implicitHeight: 18\n            mask: Region {}' 'implicitHeight: 18'
case " $STEPS " in *" island "*) ;; *) false ;; esac && neutralise island $'\n            && !(islandOpen && islandScreenName === screen.name)\n    }' $'\n    }'
case " $STEPS " in *" message "*) ;; *) false ;; esac && neutralise message 'else if (message.in_use) {' 'else if (false) {'
case " $STEPS " in *" pill "*) ;; *) false ;; esac && neutralise pill '!pillShown(screen)' '!pillOn(screen)'
case " $STEPS " in *" desk "*) ;; *) false ;; esac && neutralise desk $'\n            && !(workCovered && (!workScreen || workScreen.name === screen.name))' ''
case " $STEPS " in *" deskall "*) ;; *) false ;; esac && neutralise deskall '!(workCovered && (!workScreen || workScreen.name === screen.name))' '!workCovered'
case " $STEPS " in *" band "*) ;; *) false ;; esac && neutralise band '&& !bandFor(screen) && !pillShown' '&& !pillShown'
echo "done $(date -u +%FT%TZ)"
