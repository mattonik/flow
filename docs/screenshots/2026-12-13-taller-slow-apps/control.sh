# control.sh: fresh-profile prepares with main's Taller, alternating main@77f644b (generation 232, before PRs 158 and
# 159; GNOME's keys reset, as no build wrote them then) and main@b51fa7d (generation 238; its shell writes them).
W=/home/floe/work-taller-control-20261213
exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) taller slow apps: $1" | sudo -n tee -a /etc/floe-test/installs.log >/dev/null; }
switch() {  # generation, label
  sudo -n /nix/var/nix/profiles/system-$1-link/bin/switch-to-configuration test >$W/switch.log 2>&1; rc=$?
  log "$2 (generation $1) running $(readlink /run/current-system) (switch-to-configuration test rc $rc, boot default unchanged)"
  echo "system: $(readlink /run/current-system) gen=$1 $2 rc=$rc"
}
smoke="python3 $W/niri_trial_apps_smoke.py"
for i in 1 2 3 4 5; do
  for gen in 232 238; do
    if [ $gen = 232 ]; then label=main@77f644b; else label=main@b51fa7d; fi
    switch $gen $label
    if [ $gen = 232 ]; then
      dconf reset /org/gnome/desktop/interface/color-scheme; dconf reset /org/gnome/desktop/interface/accent-color
    fi
    rm -rf $W/run
    $smoke prepare $W/run --layout stack; rc=$?
    echo "{\"outcome\": $rc, \"build\": \"$label\", \"run\": $i}"
    $smoke put-back $W/run >/dev/null 2>&1 || echo "put-back failed"
  done
done
dconf write /org/gnome/desktop/interface/color-scheme "'prefer-dark'"; dconf write /org/gnome/desktop/interface/accent-color "'teal'"
echo "end: $(readlink /run/current-system); keys $(dconf read /org/gnome/desktop/interface/color-scheme) $(dconf read /org/gnome/desktop/interface/accent-color)"
