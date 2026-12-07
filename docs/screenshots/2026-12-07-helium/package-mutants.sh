#!/usr/bin/env bash
# Each mutant breaks one thing packages/helium.nix does; its install check must fail the build. Then the unmutated
# package is started under the running Niri session to see whether its window is a native Wayland client. Installs nothing.
set -u
W=$HOME/work-helium-mutants2-20261207
NIXARGS=(--option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry '')
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|XDG_RUNTIME_DIR|DISPLAY)=' | sed 's/^/export /')"
exec 9>/tmp/floe-screen.lock
flock -w 3600 9 || { echo "screen lock not free"; exit 1; }
echo "hold start $(date -u +%FT%TZ) $(readlink /run/current-system)"
f=$W/flow/packages/helium.nix
cp $f $W/helium.nix.orig
build() { sudo -n nix build --no-link "${NIXARGS[@]}" "path:$W/flow#packages.aarch64-linux.helium" > $W/m.log 2>&1; }
# The install check's own message, or the loader's, or else the last line the build printed.
why() { grep -E 'did not say|dangling|Exec lines|error while loading|No such file|cannot' $W/m.log | head -1 | cut -c1-160 | grep . \
  || grep -v '^\s*$' $W/m.log | tail -1 | cut -c1-160; }
mutate() {  # name, then pairs of (text, replacement), each text found exactly once
  local name=$1; shift
  cp $W/helium.nix.orig $f
  python3 - "$f" "$@" <<'PY'
import sys
p, *pairs = sys.argv[1:]; s = open(p).read()
for a, b in zip(pairs[::2], pairs[1::2]):
    assert s.count(a) == 1, a; s = s.replace(a, b)
open(p, "w").write(s)
PY
  if build; then echo "SURVIVED $name"; else echo "caught $name: $(why)"; fi
}
mutate no-interpreter '--set-interpreter ${bintools.dynamicLinker} ' ''
mutate rpath-only-dropped '--set-rpath "$rpath" $elf' '$elf'
mutate no-library-path-anywhere '--set-rpath "$rpath" $elf' '$elf' '--prefix LD_LIBRARY_PATH : "$dir:$rpath" \' '\'
mutate vulkan-link-dangling 'ln -s ${lib.getLib vulkan-loader}/lib/libvulkan.so.1' 'ln -s /nonexistent/libvulkan.so.1'
mutate desktop-exec-unpatched '--replace-fail "Exec=helium" "Exec=$out/bin/helium"' '--replace-fail "Exec=helium" "Exec=helium"'
mutate desktop-actions-unpatched '--replace-fail "Exec=helium" "Exec=$out/bin/helium"' '--replace-fail "Exec=helium %U" "Exec=$out/bin/helium %U"'
cp $W/helium.nix.orig $f
if sudo -n nix build -L "${NIXARGS[@]}" -o $W/helium-result "path:$W/flow#packages.aarch64-linux.helium" > $W/m.log 2>&1; then
  echo "unmutated: builds; $(grep -E '^helium> Helium' $W/m.log | head -1)"; else echo "unmutated FAILED: $(why)"; exit 1; fi

echo "=== Wayland or X11"
echo "NIXOS_OZONE_WL in the user manager: $(systemctl --user show-environment | grep -E '^NIXOS_OZONE_WL=' || echo unset)"
mkdir -p $W/home
systemctl --user reset-failed helium-wl 2>/dev/null
systemd-run --user --unit=helium-wl --slice=app.slice --setenv=HOME=$W/home $W/helium-result/bin/helium \
  --user-data-dir=$W/profile --no-first-run --no-default-browser-check --password-store=basic "data:text/html,<title>wl-probe</title>" >/dev/null
for i in $(seq 1 20); do sleep 1; niri msg --json windows | jq -e '.[] | select(.title | startswith("wl-probe"))' >/dev/null && break; done
pid=$(systemctl --user show helium-wl -p MainPID --value)
echo "browser pid $pid: $(tr '\0' ' ' < /proc/$pid/cmdline | grep -oE -- '--ozone-platform[^ ]*|--enable-features=[^ ]*|--enable-wayland-ime[^ ]*' | tr '\n' ' ')"
niri msg --json windows | jq -c '.[] | select(.title | startswith("wl-probe")) | {app_id, pid}'
sat=$(pgrep -x xwayland-satell || true); echo "xwayland-satellite pid: ${sat:-none}"
systemctl --user stop helium-wl; sleep 2
echo "hold end $(date -u +%FT%TZ) $(readlink /run/current-system)"
