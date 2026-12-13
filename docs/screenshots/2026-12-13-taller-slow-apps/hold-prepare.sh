# hold-prepare.sh SCHEME(on|reset) FIX(0|1) TAG: one fresh-profile prepare, in its own hold of the screen lock
W=/home/floe/work-taller-slow-20261213
exec 9>/tmp/floe-screen.lock; flock -w 1800 9 || exit 9
echo "system: $(readlink /run/current-system) scheme=$1 fix=$2 tag=$3"
export TALLER_SCHEME=$1
if [ "$2" = 1 ]; then export PATH="$W/fixbin:$PATH"; fi
echo "flow-spaces: $(command -v flow-spaces)"
smoke="python3 $W/niri_trial_apps_smoke.py"
rm -rf $W/run
$smoke prepare $W/run --layout stack; rc=$?
echo "{\"outcome\": $rc, \"scheme\": \"$1\", \"fix\": $2, \"tag\": \"$3\"}"
$smoke put-back $W/run >/dev/null 2>&1 || echo "put-back failed"
grep -q '"phase": "put back"' $W/run/record.json && rm -rf $W/run
dconf write /org/gnome/desktop/interface/color-scheme "'prefer-dark'"; dconf write /org/gnome/desktop/interface/accent-color "'teal'"
exit 0
