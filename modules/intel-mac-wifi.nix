# Broadcom's Wi-Fi driver for the 2013 to 2017 MacBook Airs, behind services.flow.intelMac.broadcomWifi. Two systems
# import it: the installed Air (modules/intel-mac.nix) and the installer ISO (the flake's intel-mac-installer, which
# turns it on), so the installer joins Wi-Fi with the same driver the installed system then uses. It needs nothing
# else of Flow's.
{ config, lib, ... }: {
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

  config = lib.mkIf config.services.flow.intelMac.broadcomWifi {
    boot.kernelModules = [ "wl" ];
    # Built for the system's own kernel, whichever that is: the installer's and the installed system's may differ.
    boot.extraModulePackages = [ config.boot.kernelPackages.broadcom_sta ];
    boot.blacklistedKernelModules = [ "b43" "bcma" "ssb" "brcmsmac" ];
    # The package's name ends in the kernel's version, so it can't be listed in permittedInsecurePackages without
    # changing at every kernel update. A machine with an allowInsecurePredicate of its own must allow broadcom-sta
    # in it too: NixOS keeps only one of the two predicates.
    nixpkgs.config.allowUnfreePackages = [ "broadcom-sta" ];
    nixpkgs.config.allowInsecurePredicate = p: lib.getName p == "broadcom-sta";
  };
}
