#!/usr/bin/env bash
# Each mutant breaks one thing packages/helium.nix does; its install check must fail the build.
set -u
W=$HOME/work-helium-mutants-20261207
NIXARGS=(--option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry '')
f=$W/flow/packages/helium.nix
cp $f $W/helium.nix.orig
mutate() { cp $W/helium.nix.orig $f; python3 - "$f" "$2" "$3" <<'PY'
import sys; p, a, b = sys.argv[1:]; s = open(p).read(); assert s.count(a) == 1, a; open(p, "w").write(s.replace(a, b))
PY
  if sudo -n nix build --no-link "${NIXARGS[@]}" "path:$W/flow#packages.aarch64-linux.helium" > $W/m.log 2>&1; then
    echo "SURVIVED $1"; else echo "caught $1: $(grep -E 'did not name|exited with|No such file|error while loading|grep|cannot' $W/m.log | head -1 | cut -c1-140)"; fi; }
mutate no-interpreter '--set-interpreter ${bintools.dynamicLinker} ' ''
mutate no-library-path '--set-rpath "$rpath" $elf' '$elf' 
cp $W/helium.nix.orig $f
python3 - "$f" <<'PY'
import sys; p = sys.argv[1]; s = open(p).read()
for a, b in [('--set-interpreter ${bintools.dynamicLinker} --set-rpath "$rpath" $elf', '--set-interpreter ${bintools.dynamicLinker} $elf'),
             ('--prefix LD_LIBRARY_PATH : "$dir:$rpath" \\', '\\')]:
    assert s.count(a) == 1, a; s = s.replace(a, b)
open(p, "w").write(s)
PY
cp $f $W/helium.nix.nolib
if sudo -n nix build --no-link "${NIXARGS[@]}" "path:$W/flow#packages.aarch64-linux.helium" > $W/m.log 2>&1; then echo "SURVIVED no-library-path-anywhere"; else echo "caught no-library-path-anywhere: $(grep -E 'error while loading|cannot open' $W/m.log | head -1 | cut -c1-140)"; fi
mutate desktop-exec-unpatched '--replace-fail "Exec=helium" "Exec=$out/bin/helium"' '--replace-fail "Exec=helium" "Exec=helium"'
cp $W/helium.nix.orig $f
if sudo -n nix build --no-link "${NIXARGS[@]}" "path:$W/flow#packages.aarch64-linux.helium" > $W/m.log 2>&1; then echo "unmutated: builds"; else echo "unmutated FAILED"; tail -5 $W/m.log; fi
