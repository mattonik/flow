#!/usr/bin/env bash
# WebGL under virgl: Helium (this package) against nixpkgs' Chromium and the installed Firefox, on the same test page,
# plus Helium with other ANGLE backends. Each browser runs alone in app.slice with $W/home as HOME; nothing is installed.
set -u
W=$HOME/work-helium-20261207
NIXARGS=(--option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry '')
eval "$(systemctl --user show-environment | grep -E '^(WAYLAND_DISPLAY|NIRI_SOCKET|XDG_RUNTIME_DIR|DISPLAY)=' | sed 's/^/export /')"
exec 9>/tmp/floe-screen.lock
flock -w 3600 9 || { echo "screen lock not free"; exit 1; }
echo "hold start $(date -u +%FT%TZ) $(readlink /run/current-system)"
cd $W
P="path:$W/flow#nixosConfigurations.test.pkgs"
chromium=$(sudo -n nix build --no-link --print-out-paths "${NIXARGS[@]}" "$P.chromium" 2>>$W/build.log) || { echo "no chromium"; tail $W/build.log; exit 1; }
demos=$(sudo -n nix build --no-link --print-out-paths "${NIXARGS[@]}" "$P.mesa-demos" 2>>$W/build.log) || { echo "no mesa-demos"; exit 1; }
echo "chromium: $chromium"

echo "=== what the driver offers"
$demos/bin/eglinfo -B 2>/dev/null | grep -iE "^(wayland|gbm|device|surfaceless)|OpenGL (core|compatibility|ES) profile (vendor|renderer|version)|^OpenGL ES" | head -24

H=$W/helium-result/bin/helium
gltitle() { niri msg --json windows | jq -r '.[] | select(.title | startswith("GL ")) | .title' | head -1; }
run() {  # name, command...
  local name=$1; shift
  systemctl --user reset-failed browser-smoke 2>/dev/null
  rm -rf $W/profile-$name
  systemd-run --user --unit=browser-smoke --slice=app.slice --setenv=HOME=$W/home "$@" >/dev/null
  local t=""; for i in $(seq 1 30); do sleep 1; t=$(gltitle); [ -n "$t" ] && [ "$t" != "GL pending" ] && break; done
  sleep 2; t=$(gltitle)
  echo "--- $name: ${t:-no GL window}"
  niri msg --json windows | jq -c '.[] | select(.title | startswith("GL ")) | {app_id}' | head -1
  grim $W/shots/gl-$name.png
  journalctl --user -u browser-smoke --no-pager -o cat --since "-45s" | grep -E "eglCreateContext|Exiting GPU|GL_RENDERER|virgl|ANGLE" | sort -u | head -4
}
stop() { systemctl --user stop browser-smoke; sleep 2; }
url="file://$W/gl.html"
flags=(--no-first-run --no-default-browser-check)

run helium $H --user-data-dir=$W/profile-helium "${flags[@]}" --remote-debugging-port=9222 $url
cg=/sys/fs/cgroup$(systemctl --user show browser-smoke -p ControlGroup --value)
curl -sf -X PUT "localhost:9222/json/new?chrome://gpu" >/dev/null; sleep 5; grim $W/shots/helium-gpu.png
curl -sf -X PUT "localhost:9222/json/new?https://www.figma.com/community" >/dev/null; sleep 25; grim $W/shots/helium-figma.png
curl -sf localhost:9222/json/list | jq -r '.[] | select(.type=="page") | .title' | head -3
echo "helium, three tabs: memory.current $(( $(cat $cg/memory.current) / 1048576 )) MiB, anon $(( $(awk '$1=="anon"{print $2}' $cg/memory.stat) / 1048576 )) MiB, processes $(wc -l < $cg/cgroup.procs)"
stop
run chromium $chromium/bin/chromium --user-data-dir=$W/profile-chromium "${flags[@]}" $url; stop
run helium-angle-gles $H --user-data-dir=$W/profile-h2 "${flags[@]}" --use-gl=angle --use-angle=gles $url; stop
run helium-angle-vulkan $H --user-data-dir=$W/profile-h3 "${flags[@]}" --use-angle=vulkan --enable-features=Vulkan $url; stop
run helium-swiftshader $H --user-data-dir=$W/profile-h4 "${flags[@]}" --enable-unsafe-swiftshader $url; stop
mkdir -p $W/home/ff
run firefox firefox --profile $W/home/ff --no-remote $url; stop

systemctl --user is-active browser-smoke
echo "hold end $(date -u +%FT%TZ) $(readlink /run/current-system)"
