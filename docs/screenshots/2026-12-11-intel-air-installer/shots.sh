# flow-air-check in the guest: the branch's wrapper, built for aarch64 with the Air's two options on (nothing installed),
# run once into guest-report.txt and once in a foot window at the Air's 1440x900 for the screenshot. Holds the screen lock.
set -u
W=~/work-airinstaller-20261211
eval $(systemctl --user show-environment | grep -E "^(NIRI_SOCKET|WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS)=" | sed "s/^/export /")
N() { sudo -n nix --option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry "" --extra-experimental-features "nix-command flakes" "$@"; }
N build --impure --out-link $W/air-check --expr "let f = builtins.getFlake \"path:$W/tree\"; c = (f.nixosConfigurations.test.extendModules { modules = [ $W/tree/modules/intel-mac.nix { services.flow.intelMac = { broadcomWifi = true; camera = true; }; } ]; }).config; in f.inputs.nixpkgs.lib.findFirst (p: f.inputs.nixpkgs.lib.getName p == \"flow-air-check\") null c.environment.systemPackages" || exit 1
exec 9>/tmp/floe-screen.lock
flock -w 5400 9 || { echo "lock busy"; exit 1; }
echo "system: $(readlink /run/current-system)"
$W/air-check/bin/flow-air-check -o $W/guest-report.txt; echo "exit $?"
niri msg output Virtual-1 mode 1440x900@59.887; sleep 2
foot -T flow-air-check -o font=monospace:size=8 sh -c "$W/air-check/bin/flow-air-check; echo exit \$?; sleep 120" 9>&- & FPID=$!
sleep 4; grim $W/1440x900-flow-air-check.png
kill $FPID; sleep 1
niri msg output Virtual-1 mode 1280x800@119.997; sleep 2
niri msg outputs | grep -E "Current mode"
ls -la $W
