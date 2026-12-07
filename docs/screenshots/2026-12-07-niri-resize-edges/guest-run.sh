#!/bin/sh
# phase2.sh SYSTEM COMMIT: under one hold of the screen lock, install SYSTEM (switch-to-configuration test, no
# generation), start the session again so Flow's Niri runs, run the smokes, guest mutants and shots, then put main's
# build back and start the session again. Logs in $W/logs.
set -u
W=/home/floe/work-niri-edges-20261207
SYS=$1; COMMIT=$2
MAIN=/nix/store/lr8kz4q8y60m3hqbwky7g06z5x2ww0wq-nixos-system-floe-test-26.11.20261107.f4a03c0
L=$W/logs; mkdir -p $L
exec 9>/tmp/floe-screen.lock
flock 9
note() { echo "$(date -u +%FT%TZ) $*"; }
logged() { echo "$(date -u +%FT%TZ) niri resize edges: $*" | sudo -n tee -a /etc/floe-test/installs.log 9>&-; }
env_of_session() {
  eval "$(systemctl --user show-environment | grep -E '^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|DISPLAY)=' | sed 's/^/export /')"
}
session() {  # quit Niri, start the session again (SDDM has Relogin=false: only its restart logs in again), and wait for
  # a new Niri and shell; exports its environment. A display-manager restart alone leaves niri.service running
  # without a logind session: no new Niri, and no input from devices.
  old=$(systemctl --user show -p MainPID --value niri.service)
  env_of_session
  niri msg action quit --skip-confirmation 9>&- >/dev/null 2>&1
  for i in $(seq 30); do systemctl --user is-active --quiet niri.service || break; sleep 1; done
  sudo -n systemctl restart display-manager 9>&-
  sleep 8
  for i in $(seq 60); do
    env_of_session
    new=$(systemctl --user show -p MainPID --value niri.service)
    if [ "$new" != 0 ] && [ "$new" != "$old" ] && niri msg version >/dev/null 2>&1 \
        && systemctl --user is-active --quiet flow-shell; then sleep 5; return 0; fi
    sleep 2
  done
  note "the session did not come back"; return 1
}
compositor() {  # the running Niri's binary, and how often it names the patch's field
  exe=$(readlink /proc/$(systemctl --user show -p MainPID --value niri.service)/exe)
  echo "$exe $(grep -c interactive_resize_edges $exe)"
}
park() { foot --app-id flow-niri-edges-park >/dev/null 2>&1 9>&- & PARK=$!; sleep 1.5; }
unpark() { kill $PARK 2>/dev/null; sleep 0.5; }
note "system at start: $(readlink /run/current-system)"
[ "$(readlink /run/current-system)" = "$MAIN" ] || { note "not main's build at start: stopping"; exit 1; }
sudo -n $SYS/bin/switch-to-configuration test 9>&- > $L/switch.log 2>&1 || { note "switch failed"; tail $L/switch.log; }
logged "claude/niri-resize-edges@$COMMIT installed $SYS (switch-to-configuration test, no generation; session started again for its Niri)"
session || exit 1
note "running niri: $(compositor)"
if [ "$(compositor | cut -d' ' -f2)" -gt 0 ]; then
  cd $W/flow
  park; python3 -B tests/niri_group_direct_resize_smoke.py > $L/smoke-edges.log 2>&1 9>&-; note "smoke (checkout) exit $?"; unpark
  park; python3 -B tests/niri_group_direct_resize_smoke.py --installed > $L/smoke-edges-installed.log 2>&1 9>&-; note "smoke (installed) exit $?"; unpark
  park; python3 -B tests/direct_resize_guest_mutants.py $W/flow $W/mut > $L/guest-mutants-edges.log 2>&1 9>&-; note "mutants exit $?"; unpark
  mkdir -p $W/shots
  park; python3 -B tests/niri_group_direct_resize_smoke.py --shots $W/shots > $L/smoke-shots-dark.log 2>&1 9>&-; note "shots dark exit $?"; unpark
  park; python3 -B tests/niri_group_direct_resize_smoke.py --shots $W/shots --light > $L/smoke-shots-light.log 2>&1 9>&-; note "shots light exit $?"; unpark
else
  note "the running Niri is not Flow's: no tests on it"
fi
# Main's build back, and its Niri.
sudo -n $MAIN/bin/switch-to-configuration test 9>&- > $L/switch-main.log 2>&1 || note "switch back failed"
logged "main's build put back, $MAIN (switch-to-configuration test; session started again for its Niri)"
session || exit 1
note "running niri: $(compositor)"
# The installed smoke on a Niri without the patch must refuse to pass.
park; python3 -B tests/niri_group_direct_resize_smoke.py --installed > $L/smoke-main-installed.log 2>&1 9>&-; note "smoke (installed, main) exit $?"; unpark
note "system at end: $(readlink /run/current-system)"
