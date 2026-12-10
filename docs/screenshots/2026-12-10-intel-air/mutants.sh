set -u
cd ~/work-intelmac
N() { sudo -n nix --option ssl-cert-file /etc/floe-test/host-trust.pem --option flake-registry "" --extra-experimental-features "nix-command flakes" "$@"; }
cp modules/intel-mac.nix /tmp/im.orig
run() { name=$1; shift; cp /tmp/im.orig modules/intel-mac.nix; sed -i "$@" modules/intel-mac.nix
  if cmp -s /tmp/im.orig modules/intel-mac.nix; then echo "NOOP  $name"; return; fi
  if out=$(N eval --raw path:.#checks.x86_64-linux.intel-mac.drvPath 2>&1); then echo "SURVIVED $name"; else echo "killed $name: $(echo "$out" | grep -m1 -o 'assertion.*\|error: [^:]*' | head -c 90)"; fi; }
run flow-off 's/services.flow.enable = true;//'
run no-limit '/configurationLimit/d'
run sdboot-off 's/boot.loader.systemd-boot.enable = true;/boot.loader.systemd-boot.enable = false; boot.loader.grub.enable = false;/'
run efi-vars 's/services.flow.enable = true;/services.flow.enable = true; boot.loader.efi.canTouchEfiVariables = true;/'
run sddm-off 's/sddm = { enable = true;/sddm = { enable = false;/'
run sddm-x11 's/wayland.enable = true;/wayland.enable = false;/'
run nm-off 's/networking.networkmanager.enable = true;//'
run iwd 's/networking.networkmanager.enable = true;/networking.networkmanager.enable = true; networking.networkmanager.wifi.backend = "iwd";/'
run no-flakes 's/\[ "nix-command" "flakes" \]/[ "nix-command" ]/'
run no-wl-load '/boot.kernelModules = \[ "wl" \]/d'
run no-wl-pkg '/boot.extraModulePackages/d'
run no-blacklist '/blacklistedKernelModules/d'
run short-blacklist 's/ "ssb" "brcmsmac"//'
run no-unfree '/allowUnfreePackages/d'
run all-unfree 's/nixpkgs.config.allowUnfreePackages = \[ "broadcom-sta" \];/nixpkgs.config.allowUnfree = true;/'
run any-insecure 's/allowInsecurePredicate = p: lib.getName p == "broadcom-sta";/allowInsecurePredicate = p: true;/'
run no-insecure '/allowInsecurePredicate/d'
run wifi-default-on '/intelMac.broadcomWifi/,/default/s/default = false;/default = true;/'
run camera-default-on '/intelMac.camera/,/default/s/default = false;/default = true;/'
run no-camera '/hardware.facetimehd.enable = true;/d'
run no-camera-unfree '/"facetimehd-firmware"/d'
run always-camera 's/(lib.mkIf cfg.camera {/({/'
run no-pciutils '/pkgs.pciutils/d'
run always-wl 's/(lib.mkIf cfg.broadcomWifi {/({/'
run autologin 's/services.flow.enable = true;/services.flow.enable = true; services.displayManager.autoLogin = { enable = true; user = "x"; };/'
run sudo-nopw 's/services.flow.enable = true;/services.flow.enable = true; security.sudo.wheelNeedsPassword = false;/'
run other-kernel 's/services.flow.enable = true;/services.flow.enable = true; boot.kernelPackages = lib.mkIf cfg.broadcomWifi (lib.mkForce config.boot.kernelPackages.linux_6_12 or null);/'
cp /tmp/im.orig modules/intel-mac.nix; rm -f /tmp/im.orig
# The kernel swap, which the sed-only form above kills by infinite recursion rather than by the kernel assertion.
cp modules/intel-mac.nix /tmp/im.orig
sed -i 's/boot.kernelModules = \[ "wl" \];/boot.kernelModules = [ "wl" ]; boot.kernelPackages = pkgs.linuxPackages_6_12;/' modules/intel-mac.nix
if out=$(N eval --raw path:.#checks.x86_64-linux.intel-mac.drvPath 2>&1); then echo "SURVIVED wl-kernel-swap"; else echo "killed wl-kernel-swap: $(echo "$out" | grep -m1 -o 'assertion.*' | head -c 90)"; fi
cp /tmp/im.orig modules/intel-mac.nix; rm -f /tmp/im.orig
# The flake without nixos-hardware's model profile in the fixture.
cp flake.nix /tmp/fl.orig
sed -i 's/modules = \[ self.nixosModules.intel-mac nixos-hardware.nixosModules.apple-macbook-air-7/modules = [ self.nixosModules.intel-mac/' flake.nix
cmp -s /tmp/fl.orig flake.nix && echo "NOOP  no-nixos-hardware" || { if out=$(N eval --raw path:.#checks.x86_64-linux.intel-mac.drvPath 2>&1); then echo "SURVIVED no-nixos-hardware"; else echo "killed no-nixos-hardware: $(echo "$out" | grep -m1 -o 'assertion.*' | head -c 90)"; fi; }
cp /tmp/fl.orig flake.nix; rm -f /tmp/fl.orig
N eval --raw path:.#checks.x86_64-linux.intel-mac.drvPath >/dev/null && echo "restored: passes"
