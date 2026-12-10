# Floe on an Intel MacBook Air without Apple's T2 chip (ADR-0020): the Airs from 2011 to 2017, the trial's machine.
# These Macs run NixOS's own kernel from the binary cache. The flake's nixosModules.intel-mac imports this with Flow's
# module; a machine adds its hardware-configuration.nix, the nixos-hardware profile for its model (the flake has it as
# an input), host name, user and state version (docs/intel-mac-install.md). The 2010 Air, with NVIDIA graphics, isn't
# covered.
#
# The Mac's firmware chooses the disk to start (macOS's Startup Disk, or Option at power-on), so this leaves NixOS's
# default of not writing the Mac's boot variables. systemd-boot then starts from the fallback file on the EFI partition,
# which the boot picker shows as "EFI Boot".
{ config, lib, pkgs, ... }:
let
  cfg = config.services.flow.intelMac;
in {
  options.services.flow.intelMac.broadcomWifi = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = ''
      Broadcom's own Wi-Fi driver, wl (nixpkgs' broadcom-sta), for the BCM4360 chip of the 2013 to 2017 MacBook Airs
      (PCI id 14e4:43a0), which no driver in the kernel supports. The driver is unfree and unmaintained, with two
      known heap overflows that a nearby attacker can reach with crafted Wi-Fi packets (CVE-2019-9501, CVE-2019-9502),
      so nixpkgs marks it insecure. Turning this on allows that one package and keeps the kernel's own Broadcom
      drivers from loading, as other distributions' wl packages do. For the BCM4360 only: the 2011 and 2012 Airs have
      other chips, and nothing here has tried them.
    '';
  };

  options.services.flow.intelMac.camera = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = ''
      The FaceTime HD camera of the 2013 to 2017 MacBook Airs, which needs the facetimehd driver and Apple's firmware
      for it (nixpkgs' facetimehd-firmware, unfree, which this allows). ADR-0020's check 6, a call with the camera,
      needs it. nixos-hardware's Apple profiles turn the driver on only on a system that allows every unfree package.
    '';
  };

  config = lib.mkMerge [
    {
      services.flow.enable = true;
      # Its menu lists the system's last ten generations, each with its kernel and initrd on the EFI partition, which is
      # why docs/intel-mac-install.md gives NixOS an EFI partition of its own rather than macOS's 200 MB one.
      boot.loader.systemd-boot.enable = true;
      boot.loader.systemd-boot.configurationLimit = lib.mkDefault 10;

      # A login screen with a password, not the test guest's automatic login: this is a laptop that leaves the desk.
      services.displayManager.sddm = { enable = true; wayland.enable = true; };

      # Wi-Fi through NetworkManager, for Flow's Wi-Fi picker and GNOME's panel, with its default backend,
      # wpa_supplicant: the one Flow's simulated Wi-Fi test ran with (docs/hardware-testing.md), and the one that
      # Broadcom's wl driver is used with.
      networking.networkmanager.enable = true;

      nix.settings.experimental-features = [ "nix-command" "flakes" ];
      # lspci, to find the Wi-Fi chip and GPU when recording the machine (docs/intel-mac-install.md).
      environment.systemPackages = [ pkgs.pciutils ];
    }
    (lib.mkIf cfg.broadcomWifi {
      boot.kernelModules = [ "wl" ];
      boot.extraModulePackages = [ config.boot.kernelPackages.broadcom_sta ];
      boot.blacklistedKernelModules = [ "b43" "bcma" "ssb" "brcmsmac" ];
      # The package's name ends in the kernel's version, so it can't be listed in permittedInsecurePackages without
      # changing at every kernel update. A machine with an allowInsecurePredicate of its own must allow broadcom-sta
      # in it too: NixOS keeps only one of the two predicates.
      nixpkgs.config.allowUnfreePackages = [ "broadcom-sta" ];
      nixpkgs.config.allowInsecurePredicate = p: lib.getName p == "broadcom-sta";
    })
    (lib.mkIf cfg.camera {
      hardware.facetimehd.enable = true;
      nixpkgs.config.allowUnfreePackages = [ "facetimehd-firmware" ];
    })
  ];
}
