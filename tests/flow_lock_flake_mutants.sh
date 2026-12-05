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
  why=$(echo "$out" | grep -m1 -E "flow-lock sets a test|flow-lock (with UPower at 30 and 10 )?lacks|flow-lock-pin's" || echo "$out" | grep -m1 -E "assertion|error: (attribute|assert)|is not of type|failed with exit" | sed "s/^ *//" | cut -c1-160)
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
# The lock screen's PIN (ADR-0017): its service gone, the PIN not given to the checker, no delay, no deny, the checker on a state
# folder of its own, flow-lock-pin missing from the lock's PATH and from the system.
try pin-pam-missing modules/flow.nix "    security.pam.services.flow-lock-pin.text = ''" "    security.pam.services.flow-lock-pin-x.text = ''"
try pin-no-authtok modules/flow.nix "pam_exec.so expose_authtok quiet" "pam_exec.so quiet"
try pin-no-delay modules/flow.nix "      auth optional \${pkgs.pam}/lib/security/pam_faildelay.so delay=1000000\\n" ""
try pin-permit modules/flow.nix "      auth required \${pkgs.pam}/lib/security/pam_deny.so\\n      account required \${pkgs.pam}/lib/security/pam_unix.so" "      auth required \${pkgs.pam}/lib/security/pam_permit.so\\n      account required \${pkgs.pam}/lib/security/pam_unix.so"
try pin-check-state modules/flow.nix "-m lock_pin check" "-m lock_pin --state /tmp/flow-pin check"
try pin-not-on-lock-path modules/flow.nix "pkgs.coreutils pkgs.bash lockPin ]" "pkgs.coreutils pkgs.bash ]"
try pin-not-installed modules/flow.nix "      flowLock lockPin" "      flowLock"
# The PIN's root-owned store (ADR-0018): a test option shipped, the socket or the store opened up, capabilities kept, the store run
# as another user, the password service letting anything through, no libpam.
try store-test-service modules/flow.nix "-m lock_pin_store --libpam \${pkgs.pam}/lib/libpam.so.0\";" "-m lock_pin_store --libpam \${pkgs.pam}/lib/libpam.so.0 --password-service flow-lock-test\";"
try store-test-folder modules/flow.nix "-m lock_pin_store --libpam \${pkgs.pam}/lib/libpam.so.0\";" "-m lock_pin_store --libpam \${pkgs.pam}/lib/libpam.so.0 --store /tmp/pins\";"
try store-socket-private modules/flow.nix "        SocketMode = \"0666\";" "        SocketMode = \"0660\";"
try store-no-accept modules/flow.nix "        Accept = true;" "        Accept = false;"
try store-many-connections modules/flow.nix "        MaxConnections = 8;" "        MaxConnections = 64;"
try store-folder-open modules/flow.nix "        StateDirectoryMode = \"0700\";" "        StateDirectoryMode = \"0755\";"
try store-capabilities modules/flow.nix "        CapabilityBoundingSet = \"\";" "        CapabilityBoundingSet = \"CAP_SYS_ADMIN\";"
try store-network modules/flow.nix "        PrivateNetwork = true;" "        PrivateNetwork = false;"
try store-other-user modules/flow.nix "        RuntimeMaxSec = 30;" "        RuntimeMaxSec = 30;\n        User = \"nobody\";"
try store-password-permit modules/flow.nix "    security.pam.services.flow-lock-pin-password.text = ''\n      auth required \${pkgs.pam}/lib/security/pam_unix.so" "    security.pam.services.flow-lock-pin-password.text = ''\n      auth required \${pkgs.pam}/lib/security/pam_permit.so"
try store-no-libpam modules/flow.nix "--libpam \${pkgs.pam}/lib/libpam.so.0\";" "--libpam \${pkgs.pam}/lib/libpam-missing.so.0\";"
try store-per-source-off modules/flow.nix "        MaxConnectionsPerSource = 4;" ""
try store-per-source-zero modules/flow.nix "        MaxConnectionsPerSource = 4;" "        MaxConnectionsPerSource = 0;"
try store-home-open modules/flow.nix "        ProtectHome = true;" "        ProtectHome = false;"
try store-any-family modules/flow.nix "        RestrictAddressFamilies = \"AF_UNIX\";" "        RestrictAddressFamilies = \"AF_UNIX AF_INET\";"
try store-no-syscall-filter modules/flow.nix "        SystemCallFilter = [ \"@system-service\" ];" ""
try store-umask-open modules/flow.nix "        UMask = \"0077\";" "        UMask = \"0022\";"
try store-whole-session modules/flow.nix "      environment.PYTHONPATH = \"\${lockPinStorePython}\";" "      environment.PYTHONPATH = \"\${sessionPython}\";"
rm -rf "$WORK"
