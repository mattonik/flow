#!/bin/sh
# Each Flow lock assertion of the flake's module check (flake.nix, checks.aarch64-linux.module) must fail on a copy of the
# tree with its behaviour undone. Run in the test guest (Nix, aarch64), from a copy of the repository:
#   sh tests/flow_lock_flake_mutants.sh TREE WORK [NIX_ARGS...]
# TREE is the repository (a plain copy; it is copied again for each mutant, never changed), WORK a scratch folder (deleted).
# It builds with sudo -n nix, as the guest's other checks do; the guest needs --option ssl-cert-file for its proxy.
set -u
TREE=${1:?TREE}; WORK=${2:?WORK}; shift 2
NIX_ARGS="$*"  # no spaces in them: read word by word below
echo "flake module check, Flow lock assertions, each undone in a copy of $TREE; $(date -u +%FT%TZ)"
try() {
  name=$1; file=$2; old=$3; new=$4
  rm -rf "$WORK"; cp -r "$TREE" "$WORK"
  python3 - "$WORK/$file" "$old" "$new" <<PY || { echo "$name: no single match"; return; }
import sys; p, old, new = sys.argv[1:]; s = open(p).read()
old = old.replace("\\\\n", "\n")
assert s.count(old) == 1, s.count(old)
open(p, "w").write(s.replace(old, new.replace("\\\\n", "\n")))
PY
  out=$(cd /tmp && sudo -n nix build --no-link $NIX_ARGS "path:$WORK#checks.aarch64-linux.module" 2>&1); rc=$?
  why=$(echo "$out" | grep -m1 -E "flow-lock sets a test|flow-lock (with UPower at 30 and 10 )?lacks" || echo "$out" | grep -m1 -E "assertion|error: (attribute|assert)|is not of type|failed with exit" | sed "s/^ *//" | cut -c1-160)
  echo "$name: exit $rc: $why"
}
try no-flow-lock-pam modules/flow.nix "    security.pam.services.flow-lock = {};" ""
# swaylock's service is checked as the system has it (Niri's NixOS module defines it as well as Flow's): removing Flow's line
# leaves it, so the mutant forces its text to one that never checks the password.
try swaylock-pam-no-unix modules/flow.nix "    security.pam.services.swaylock = {};" "    security.pam.services.swaylock.text = lib.mkForce \"auth required pam_deny.so\";"
try test-pam-shipped modules/flow.nix "    security.pam.services.swaylock = {};" "    security.pam.services.swaylock = {};\\n    security.pam.services.flow-lock-test = {};"
try wrapper-sets-test-var modules/flow.nix "    exec \${pkgs.python3}/bin/python3 -S -P -m flow_lock" "    export FLOW_LOCK_TEST_PAM_SERVICE=flow-lock-test-x\\n    exec \${pkgs.python3}/bin/python3 -S -P -m flow_lock"
try logind-delay-default modules/flow.nix "    services.logind.settings.Login.InhibitDelayMaxSec = lib.mkDefault 20;" ""
try test-pam-in-etc modules/flow.nix "    security.pam.services.swaylock = {};" "    security.pam.services.swaylock = {};\\n    environment.etc.\"pam.d/flow-lock-test-x\".text = \"\";"
# The lock's thresholds: dropped, and fixed at the default (the module check also reads a custom 30 and 10).
try lock-thresholds-missing modules/flow.nix "(shellLauncher).\\n    export FLOW_BATTERY_LOW=\${toString config.services.upower.percentageLow}\\n" "(shellLauncher).\\n"
try lock-thresholds-fixed modules/flow.nix "(shellLauncher).\\n    export FLOW_BATTERY_LOW=\${toString config.services.upower.percentageLow}" "(shellLauncher).\\n    export FLOW_BATTERY_LOW=20"
rm -rf "$WORK"
