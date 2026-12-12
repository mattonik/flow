# runsmoke.sh CHECKOUT OUTDIR : one smoke run, installed shell stopped and started again.
set -u
co=$1; out=$2
flock -n /tmp/floe-screen.lock -c true && { echo "lock not held"; exit 1; }
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR|DISPLAY)=' | sed 's/^/export /')"
for p in $(pgrep -x btvirt); do sudo -n kill "$p"; done
sleep 1
sudo -n rm -rf /var/lib/bluetooth/00:AA:01:00:00:00 /var/lib/bluetooth/00:AA:01:01:00:01
mkdir -p "$out"; rm -f "$out"/*.png
systemctl --user stop flow-shell
cd "$co"
FLOW_SCREEN_LOCK_HELD=1 FLOW_BT_SHOTS="$out" FLOW_BTVIRT=/nix/store/a3zgcg1538cd3zlrjbsp6ivnmc5mf43z-bluez-btvirt-5.87/bin/btvirt \
    sh tests/run_bluetooth_smoke.sh > "$out/smoke.log" 2>&1
rc=$?
systemctl --user start flow-shell
echo "rc=$rc"; tail -40 "$out/smoke.log"
