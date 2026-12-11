# Each assertion of checks.x86_64-linux.intel-mac-installer, and flow-air-check's wrapper assertions in
# checks.x86_64-linux.intel-mac, must fail when the line it guards is neutralised. Run in the UTM guest from a copy of the
# branch (the work folder below), by evaluation: `killed` names the first assertion or error that stopped it.
set -u
cd ~/work-airinstaller-20261211/tree
N() { sudo -n nix --option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry "" --extra-experimental-features "nix-command flakes" "$@"; }
mutant() { check=$1; file=$2; name=$3; shift 3; cp "$file" /tmp/mutant.orig; sed -i "$@" "$file"
  if cmp -s /tmp/mutant.orig "$file"; then echo "NOOP  $name"; cp /tmp/mutant.orig "$file"; return; fi
  if out=$(N eval --raw "path:.#checks.x86_64-linux.$check.drvPath" 2>&1); then echo "SURVIVED $name"
  else echo "killed $name: $(echo "$out" | grep -m1 -o 'assertion.*\|error: [^:]*' | head -c 100)"; fi
  cp /tmp/mutant.orig "$file"; }
W=modules/intel-mac-wifi.nix
I() { mutant intel-mac-installer "$@"; }
I $W no-wl-load '/boot.kernelModules = \[ "wl" \];/d'
I $W no-wl-package '/boot.extraModulePackages = /d'
I $W wl-for-another-kernel -e 's/{ config, lib, ... }:/{ config, lib, pkgs, ... }:/' -e 's/config.boot.kernelPackages.broadcom_sta/pkgs.linuxPackages_6_12.broadcom_sta/'
I $W no-blacklist '/blacklistedKernelModules/d'
I $W short-blacklist 's/ "ssb" "brcmsmac"//'
I $W any-insecure 's/allowInsecurePredicate = p: lib.getName p == "broadcom-sta";/allowInsecurePredicate = p: true;/'
I $W all-unfree 's/nixpkgs.config.allowUnfreePackages = \[ "broadcom-sta" \];/nixpkgs.config.allowUnfree = true;/'
I flake.nix wifi-off '/services.flow.intelMac.broadcomWifi = true;/d'
I flake.nix second-predicate 's/services.flow.intelMac.broadcomWifi = true;/services.flow.intelMac.broadcomWifi = true; nixpkgs.config.allowInsecurePredicate = p: false;/'
I flake.nix nm-off 's/          networking.networkmanager.enable = true;/          networking.networkmanager.enable = nixpkgs.lib.mkForce false;/'
I flake.nix iwd 's/          networking.networkmanager.enable = true;/          networking.networkmanager.enable = true; networking.networkmanager.wifi.backend = "iwd";/'
I flake.nix own-wpa-supplicant 's/          networking.networkmanager.enable = true;/          networking.networkmanager.enable = true; networking.wireless.networks.x = { };/'
I flake.nix no-git 's/environment.systemPackages = \[ pkgs.git pkgs.pciutils \];/programs.git.enable = nixpkgs.lib.mkForce false;/'
I flake.nix no-pciutils 's/environment.systemPackages = \[ pkgs.git pkgs.pciutils \];/environment.systemPackages = nixpkgs.lib.mkForce [ pkgs.git ];/'
I flake.nix no-flakes 's/nix.settings.experimental-features = \[ "nix-command" "flakes" \];//'
I flake.nix no-etc-floe '/environment.etc.floe.source = self.outPath;/d'
I flake.nix not-efi 's/isoImage.edition = "floe-air";/isoImage.edition = "floe-air"; isoImage.makeEfiBootable = nixpkgs.lib.mkForce false;/'
# The extra packages are on NixOS's installer anyway: removing only this line leaves them (an equivalent mutant).
I flake.nix packages-line-only '/environment.systemPackages = \[ pkgs.git pkgs.pciutils \];/d'
M=modules/intel-mac.nix
A() { mutant intel-mac "$@"; }
A $M air-check-not-installed 's/\[ pkgs.pciutils airCheck \]/[ pkgs.pciutils ]/'
A $M air-check-wifi-fixed 's/FLOW_AIR_BROADCOM_WIFI=${if cfg.broadcomWifi then "1" else "0"}/FLOW_AIR_BROADCOM_WIFI=1/'
A $M air-check-camera-fixed 's/FLOW_AIR_CAMERA=${if cfg.camera then "1" else "0"}/FLOW_AIR_CAMERA=0/'
A $M air-check-no-esp '/FLOW_AIR_ESP=/d'
A $M air-check-low-fixed 's/FLOW_BATTERY_LOW=${toString config.services.upower.percentageLow}/FLOW_BATTERY_LOW=25/'
A $M air-check-critical-unset '/FLOW_BATTERY_CRITICAL=/d'
rm -f /tmp/mutant.orig
N eval --raw path:.#checks.x86_64-linux.intel-mac-installer.drvPath >/dev/null && N eval --raw path:.#checks.x86_64-linux.intel-mac.drvPath >/dev/null && echo "restored: both pass"
