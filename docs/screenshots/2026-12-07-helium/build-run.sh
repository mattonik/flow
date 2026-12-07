#!/usr/bin/env bash
# Helium smoke on the test guest: build the package from $W/flow, start it under the running Niri session in app.slice
# with its own HOME and profile, and record WebGL/WebGPU, the Wayland window, memory and screenshots. Installs nothing.
set -u
W=$HOME/work-helium-20261207
NIXARGS=(--option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry '')
exec 9>/tmp/floe-screen.lock
flock -w 3600 9 || { echo "screen lock not free"; exit 1; }
echo "hold start $(date -u +%FT%TZ) $(readlink /run/current-system)"
mkdir -p $W/shots $W/home
cd $W

echo "=== build"
t0=$(date +%s)
sudo -n nix build -L "${NIXARGS[@]}" -o $W/helium-result "path:$W/flow#packages.aarch64-linux.helium" > $W/build.log 2>&1 \
  || { tail -30 $W/build.log; echo "build failed"; exit 1; }
echo "built in $(( $(date +%s) - t0 )) s: $(readlink $W/helium-result)"
grep -E "Helium|install check|helium --version" $W/build.log | tail -5
H=$W/helium-result/bin/helium

echo "=== certificates for this HOME only"
nsst=$(sudo -n nix build --no-link --print-out-paths "${NIXARGS[@]}" "path:$W/flow#nixosConfigurations.test.pkgs.nss.tools" 2>>$W/build.log) || { echo "no nss.tools"; exit 1; }
mkdir -p $W/home/.pki/nssdb
$nsst/bin/certutil -N -d sql:$W/home/.pki/nssdb --empty-password
awk -v d=$W/certs 'BEGIN{system("mkdir -p " d)} /BEGIN CERT/{n++} n{print > (d "/c" n ".pem")}' /etc/floe-test/host-trust.pem
for c in $W/certs/*.pem; do $nsst/bin/certutil -A -d sql:$W/home/.pki/nssdb -n "$(basename $c)" -t "C,," -i $c; done
echo "imported $(ls $W/certs | wc -l) certificates"

cat > $W/gl.html <<'EOF'
<!doctype html><meta charset=utf-8><title>GL pending</title><body style="font:16px monospace;white-space:pre-wrap">
<script>
(async () => {
  const r = {};
  const gl = document.createElement('canvas').getContext('webgl');
  r.webgl = !!gl;
  if (gl) {
    const e = gl.getExtension('WEBGL_debug_renderer_info');
    r.vendor = e ? gl.getParameter(e.UNMASKED_VENDOR_WEBGL) : gl.getParameter(gl.VENDOR);
    r.renderer = e ? gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    r.extensions = gl.getSupportedExtensions().length;
  }
  r.webgl2 = !!document.createElement('canvas').getContext('webgl2');
  r.navigatorGpu = !!navigator.gpu;
  if (navigator.gpu) {
    try {
      const a = await navigator.gpu.requestAdapter();
      r.adapter = a ? { vendor: a.info.vendor, architecture: a.info.architecture, description: a.info.description,
                        fallback: a.info.isFallbackAdapter } : null;
    } catch (err) { r.adapter = 'error: ' + err; }
  }
  document.title = 'GL ' + JSON.stringify(r);
  document.body.textContent = JSON.stringify(r, null, 1);
})();
</script>
EOF

echo "=== start"
systemctl --user reset-failed helium-smoke 2>/dev/null
systemd-run --user --unit=helium-smoke --slice=app.slice --setenv=HOME=$W/home \
  $H --user-data-dir=$W/profile --no-first-run --no-default-browser-check --remote-debugging-port=9222 \
  "file://$W/gl.html" >/dev/null
for i in $(seq 1 30); do curl -sf localhost:9222/json/version >/dev/null && break; sleep 1; done
curl -sf localhost:9222/json/version | jq -r '.Browser, ."User-Agent"'
sleep 8
echo "--- gl page"
curl -sf localhost:9222/json/list | jq -r '.[] | select(.type=="page") | .title'
grim $W/shots/gl.png
echo "--- window"
niri msg --json windows | jq -c '.[] | select((.app_id // "") | test("elium")) | {app_id, title, is_focused}'
echo "--- memory, gl page only"
cg=/sys/fs/cgroup$(systemctl --user show helium-smoke -p ControlGroup --value)
echo "memory.current $(( $(cat $cg/memory.current) / 1048576 )) MiB, anon $(( $(awk '$1=="anon"{print $2}' $cg/memory.stat) / 1048576 )) MiB, processes $(wc -l < $cg/cgroup.procs)"

echo "--- chrome://gpu"
curl -sf -X PUT "localhost:9222/json/new?chrome://gpu" | jq -r .url
sleep 5; grim $W/shots/gpu.png

echo "--- figma community"
curl -sf -X PUT "localhost:9222/json/new?https://www.figma.com/community" | jq -r .url
sleep 25
curl -sf localhost:9222/json/list | jq -r '.[] | select(.type=="page") | "\(.title) | \(.url)"'
grim $W/shots/figma.png
echo "memory.current $(( $(cat $cg/memory.current) / 1048576 )) MiB, anon $(( $(awk '$1=="anon"{print $2}' $cg/memory.stat) / 1048576 )) MiB, processes $(wc -l < $cg/cgroup.procs)"

echo "--- log"
journalctl --user -u helium-smoke --no-pager -o cat | grep -v "^$" | grep -iv "dbus\|fontconfig" | tail -25
systemctl --user stop helium-smoke
sleep 2
systemctl --user is-active helium-smoke
echo "hold end $(date -u +%FT%TZ) $(readlink /run/current-system)"
