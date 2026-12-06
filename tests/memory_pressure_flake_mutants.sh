#!/bin/sh
# Each memory pressure assertion of the flake's module check (flake.nix, checks.aarch64-linux.module; ADR-0019) must fail on
# a copy of the tree with its value undone. Run in the test guest (Nix, aarch64):
#   sh tests/memory_pressure_flake_mutants.sh TREE WORK [NIX_ARGS...]
# TREE is the repository (copied again for each mutant, never changed), WORK a scratch folder (deleted at the end).
set -u
TREE=${1:?TREE}; WORK=${2:?WORK}; shift 2
NIX_ARGS="$*"
missed=0
echo "flake module check, memory pressure assertions, each undone in a copy of $TREE; $(date -u +%FT%TZ)"
try() {
  name=$1; file=$2; old=$3; new=$4
  rm -rf "$WORK"; cp -r "$TREE" "$WORK"
  python3 - "$WORK/$file" "$old" "$new" <<PY || { echo "BROKEN $name: no single match"; missed=$((missed + 1)); return; }
import sys; p, old, new = sys.argv[1:]; s = open(p).read()
assert s.count(old) == 1, s.count(old)
open(p, "w").write(s.replace(old, new))
PY
  out=$(cd /tmp && sudo -n nix build --no-link $NIX_ARGS "path:$WORK#checks.aarch64-linux.module" 2>&1); rc=$?
  why=$(echo "$out" | grep -m1 -E "assertion|error: (attribute|assert)|failed with exit" | sed "s/^ *//" | cut -c1-160)
  if [ $rc -ne 0 ]; then echo "ok   $name: the check fails: $why"; else echo "MISS $name: the check still builds"; missed=$((missed + 1)); fi
}
try api-scopes modules/flow.nix '        Environment = "FLOW_APP_SCOPES=1";' ''
try api-slice modules/flow.nix 'flow-activities.json";
        Restart = "on-failure";
        Slice = "session.slice";' 'flow-activities.json";
        Restart = "on-failure";
        Slice = "app.slice";'
try oomd-swap modules/flow.nix '      ManagedOOMSwap = "kill";' '      ManagedOOMSwap = "auto";'
try oomd-pressure modules/flow.nix '      ManagedOOMMemoryPressure = "kill";' '      ManagedOOMMemoryPressure = "auto";'
try session-swap modules/flow.nix '      MemorySwapMax = 0;' ''
try oomd-off modules/flow.nix '    systemd.oomd.enable = lib.mkDefault true;' '    systemd.oomd.enable = false;'
try root-slice modules/flow.nix '    systemd.oomd.enable = lib.mkDefault true;' '    systemd.oomd.enable = lib.mkDefault true; systemd.oomd.enableRootSlice = true;'
rm -rf "$WORK"
echo "$missed missed or broken"
[ "$missed" -eq 0 ]
