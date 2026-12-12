#!/usr/bin/env bash
# In the guest, under one hold of the screen lock: the flow-lock smoke with the locks' XDG_SESSION_ID left at the ssh
# session's, first on main's supervisor (before), then on the branch's (after, as a checkout), then on the branch's installed
# build; then main's build put back.
# Usage: guest-run.sh <work folder>   (holding <work>/{before,branch,main}/flow trees and <work>/result-{branch,main})
set -u
W=$1
export FLOW_SCREEN_LOCK_HELD=1 FLOW_NIX_ARGS="--option ssl-cert-file /etc/floe-test/host-trust.pem"
# The Niri session's display variables, but not its XDG_SESSION_ID: the locks keep the ssh session's.
while IFS= read -r line; do
    case $line in WAYLAND_DISPLAY=*|NIRI_SOCKET=*|DISPLAY=*|XDG_CURRENT_DESKTOP=*) export "$line" ;; esac
done < <(systemctl --user show-environment)
exec 9>/tmp/floe-screen.lock
flock -w 1800 9 || { echo "The screen lock is busy" >&2; exit 9; }
echo "held $(date -u +%FT%TZ); current $(readlink /run/current-system); ssh XDG_SESSION_ID=$XDG_SESSION_ID;" \
     "Display=$(loginctl show-user "$USER" -p Display --value)"
branch=$(readlink "$W/result-branch"); main=$(readlink "$W/result-main")
smoke() {  # name tree args...
    local name=$1 tree=$2; shift 2
    echo "=== $name: $* ($(date -u +%TZ))"
    rm -rf "$W/run-$name"
    (cd "$W/$tree/flow" && tests/run_flow_lock_smoke.sh "$W/run-$name" --shots "$W/shots-$name" "$@" 9>&-)
    echo "=== $name status $?"
}
# Before: main's supervisor (session/flow_lock.py of main), this branch's smoke.
smoke before-false-exit before --only false-exit
smoke before-daemon before --only daemon
# After: the branch's supervisor, every group.
smoke after branch
# The branch's build installed.
sudo -n "$branch/bin/switch-to-configuration" test || exit 1
sudo -n rm -rf /etc/floe-test/flow.next && sudo -n cp -r "$W/branch/flow" /etc/floe-test/flow.next
sudo -n rm -rf /etc/floe-test/flow && sudo -n mv /etc/floe-test/flow.next /etc/floe-test/flow
echo "$(date -u +%FT%TZ) flow-lock graphical session: claude/flow-lock-graphical-session@$(cat "$W/branch/commit") installed $branch (switch-to-configuration test, no generation)" \
    | sudo -n tee -a /etc/floe-test/installs.log
sleep 5
smoke installed branch --installed --only main,false-exit,daemon,search,lock-session
# main's build back.
sudo -n "$main/bin/switch-to-configuration" test || exit 1
sudo -n rm -rf /etc/floe-test/flow.next && sudo -n cp -r "$W/main/flow" /etc/floe-test/flow.next
sudo -n rm -rf /etc/floe-test/flow && sudo -n mv /etc/floe-test/flow.next /etc/floe-test/flow
echo "$(date -u +%FT%TZ) flow-lock graphical session: main@$(cat "$W/main/commit") put back $main (switch-to-configuration test, no generation)" \
    | sudo -n tee -a /etc/floe-test/installs.log
sleep 5
echo "done $(date -u +%FT%TZ); now $(readlink /run/current-system); flow-shell $(systemctl --user is-active flow-shell)"
