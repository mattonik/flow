#!/bin/sh
# optin.sh: Niri's drvPath with the option off equals main's and nixpkgs'; the module check builds; the cheap flake mutants.
set -u
W=/home/floe/work-niri-edges-optin-20261207
N="--option ssl-cert-file /etc/floe-test/host-trust.pem"
ev() { sudo -n nix eval $N --raw "$@" 2>&1 | tail -1; }
echo "nixpkgs niri:                  $(ev path:$W/flow#nixosConfigurations.test.pkgs.niri.drvPath)"
echo "main, test system:             $(ev path:$W/main#nixosConfigurations.test.config.programs.niri.package.drvPath)"
echo "branch, test system (on):      $(ev path:$W/flow#nixosConfigurations.test.config.programs.niri.package.drvPath)"
echo "branch, test-displaylink (off): $(ev path:$W/flow#nixosConfigurations.test-displaylink.config.programs.niri.package.drvPath)"
echo "main, test-displaylink:        $(ev path:$W/main#nixosConfigurations.test-displaylink.config.programs.niri.package.drvPath)"
echo "guest system, main:            $(cd /etc/floe-test && ev --override-input flow path:$W/main path:/etc/floe-test#nixosConfigurations.floe-test.config.programs.niri.package.outPath)"
echo "guest system, branch (off):    $(cd /etc/floe-test && ev --override-input flow path:$W/flow path:/etc/floe-test#nixosConfigurations.floe-test.config.programs.niri.package.outPath)"
echo "running Niri:                  $(readlink /proc/$(systemctl --user show -p MainPID --value niri.service)/exe)"
cd /tmp && start=$(date +%s); sudo -n nix build $N --no-link -L path:$W/flow#checks.aarch64-linux.module > $W/module-check.log 2>&1; echo "module check exit $? after $(( $(date +%s) - start )) s"; tail -2 $W/module-check.log
df -h / | tail -1
