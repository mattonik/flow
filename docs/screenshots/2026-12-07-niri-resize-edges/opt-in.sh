#!/bin/sh
# opt-in.sh W: services.flow.niriResizeEdges.enable in the guest. W holds flow (this branch), main (origin/main) and
# before (3dc447f, the patch on by default). Niri's derivation with the option unset is nixpkgs' and main's, and with it
# on (the test system) it is the one before; the option's warnings; the module and DisplayLink checks; and the flake
# mutants but tiled-edges-none, which compiles Niri (unchanged by the option). Its output is opt-in.log.
set -u
W=$1
N="--option ssl-cert-file /etc/floe-test/host-trust.pem"
ev() { sudo -n nix eval $N "$@" 2>&1 | tail -1; }
drv() { ev --raw "path:$1#nixosConfigurations.$2.config.programs.niri.package.drvPath"; }
echo "opt-in.sh, $(date -u +%FT%TZ)"
echo "nixpkgs niri:                       $(ev --raw path:$W/flow#nixosConfigurations.test.pkgs.niri.drvPath)"
echo "main, test system:                  $(drv $W/main test)"
echo "branch, test-displaylink (unset):   $(drv $W/flow test-displaylink)"
echo "main, test-displaylink:             $(drv $W/main test-displaylink)"
echo "3dc447f, test system (on by default): $(drv $W/before test)"
echo "branch, test system (on):           $(drv $W/flow test)"
echo "guest system, main:                 $(cd /etc/floe-test && ev --raw --override-input flow path:$W/main path:/etc/floe-test#nixosConfigurations.floe-test.config.programs.niri.package.outPath)"
echo "guest system, branch (unset):       $(cd /etc/floe-test && ev --raw --override-input flow path:$W/flow path:/etc/floe-test#nixosConfigurations.floe-test.config.programs.niri.package.outPath)"
mine='builtins.filter (w: builtins.substring 0 29 w == "services.flow.niriResizeEdges")'
echo "warnings, test system:              $(ev --json path:$W/flow#nixosConfigurations.test --apply "c: $mine c.config.warnings")"
echo "warnings, own programs.niri.package: $(ev --json path:$W/flow#nixosConfigurations.test --apply "c: $mine (c.extendModules { modules = [ ({ pkgs, ... }: { programs.niri.package = pkgs.niri; }) ]; }).config.warnings")"
echo "warnings, a Niri 26.05:             $(ev --json path:$W/flow#nixosConfigurations.test --apply "c: $mine (c.extendModules { modules = [ { nixpkgs.overlays = [ (final: prev: { niri = prev.niri.overrideAttrs { version = \"26.05\"; }; }) ]; } ]; }).config.warnings")"
for check in module displaylink; do
  start=$(date +%s); out=$(cd /tmp && sudo -n nix build $N --no-link -L "path:$W/flow#checks.aarch64-linux.$check" 2>&1)
  echo "$check check: exit $? after $(( $(date +%s) - start )) s"; [ -n "$out" ] && echo "$out" | tail -2
done
SKIP=tiled-edges-none sh $W/flow/tests/niri_patch_flake_mutants.sh $W/flow $W/flake-mut $N
echo "guest disk: $(df -h / | tail -1)"
