#!/bin/sh
# The demo film's recording, run from the host (docs/demo-film-v3.md): copies film.py, its pages and the test helpers it
# uses to the guest's work folder, then runs film.py's phases under the guest's screen lock, and fetches the takes.
#
#   FLOW_GUEST="ssh … floe@127.0.0.1" record.sh WORK TAKES_DIR prepare|take NAME…|look NAME|restart|put-back|fetch
#
# WORK is the guest folder (it must hold roots/wf-recorder and roots/flow-pointer, built from the guest's nixpkgs and
# this flake); TAKES_DIR the host folder the takes and stills go to. ``restart`` holds the lock up to the restart, waits
# for the guest's new boot, and takes it again for the login's half.
set -u
: "${FLOW_GUEST:?Set FLOW_GUEST to the command that reaches the guest}"
work=${1:?Name the guest work folder}; takes=${2:?Name the host folder for the takes}; shift 2
here=$(cd "$(dirname "$0")" && pwd)
tests=$here/../../../tests
guest() { $FLOW_GUEST -o ConnectTimeout=10 "$@"; }
# film.py's settings, passed on when set here: FILM_APPS=real (the trial's own, signed-in apps), FILM_DESIGN_URL (the
# Figma file the design place opens on), FILM_WAIT (seconds a take waits for the user's message or call), FILM_OUTPUT,
# FILM_MODE, FILM_SCALE and FILM_RATE.
settings=
for name in FILM_APPS FILM_DESIGN_URL FILM_WAIT FILM_OUTPUT FILM_MODE FILM_SCALE FILM_RATE; do
    eval "value=\${$name:-}"
    [ -n "$value" ] && settings="$settings export $name='$value';"
done
locked() {
    guest "exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9; echo \"system: \$(readlink /run/current-system)\"; \
export PATH=$work/roots/flow-pointer/bin:\$PATH;$settings cd $work && $1"
}
boot() { guest cat /proc/sys/kernel/random/boot_id 2>/dev/null; }

guest "mkdir -p $work/pages" || exit 1
for file in film.py serve.py; do guest "cat > $work/$file" < "$here/$file" || exit 1; done
for file in "$here"/pages/*; do guest "cat > $work/pages/$(basename "$file")" < "$file" || exit 1; done
for file in uinput.py pointer.py niri_reboot_pins_smoke.py niri_trial_apps_smoke.py; do
    guest "cat > $work/$file" < "$tests/$file" || exit 1
done
mkdir -p "$takes"
phase=$1; shift
case $phase in
    prepare|put-back) locked "python3 film.py $phase $work/run" ;;
    # Google Chat's entry, for the real apps (FILM_APPS=real), before the user signs in: no screen, no lock.
    add-chat) guest "export FILM_APPS=real; cd $work && python3 film.py add-chat $work/run" ;;
    # FILM_SETTINGS, FILM_LIGHT and FILM_DARK: where shot 11 clicks (Desk's Settings, Light and Dark), from rehearsal stills.
    # FILM_FROM: the place a re-take of 08 starts from (where 07 leaves the screen).
    # With FILM_APPS=real, shots 09 and 10 print a CUE line and wait for the user's message, then their call.
    take) locked "export FILM_SETTINGS=${FILM_SETTINGS:-} FILM_LIGHT=${FILM_LIGHT:-} FILM_DARK=${FILM_DARK:-} FILM_FROM=${FILM_FROM:-}; \
for shot in $*; do python3 film.py take $work/run \$shot || exit 1; done" ;;
    look) locked "python3 film.py look $work/run $1" && guest "cat $work/run/$1.png" > "$takes/$1.png" ;;
    restart)
        before=$(boot)
        locked "python3 film.py restart $work/run"
        for _ in $(seq 60); do
            sleep 5
            now=$(boot) && [ -n "$now" ] && [ "$now" != "$before" ] && break
        done
        [ "$(boot)" != "$before" ] || { echo "The guest did not restart" >&2; exit 2; }
        locked "python3 film.py after-restart $work/run"
        ;;
    fetch) guest "cd $work/run/takes && tar -c ." | tar -x -C "$takes" ;;
    *) echo "No phase $phase" >&2; exit 1 ;;
esac
