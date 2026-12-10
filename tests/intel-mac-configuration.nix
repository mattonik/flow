{ ... }: {
  # Evaluation fixture only, with nixosModules.intel-mac. A Mac's own configuration has its hardware-configuration.nix
  # and its model's nixos-hardware profile instead (docs/intel-mac-install.md).
  fileSystems."/" = { device = "/dev/disk/by-label/nixos"; fsType = "ext4"; };
  fileSystems."/boot" = { device = "/dev/disk/by-uuid/0000-0000"; fsType = "vfat"; };
  # The 2013 to 2017 Airs' Wi-Fi chip, so CI builds Broadcom's driver for the kernel.
  services.flow.intelMac.broadcomWifi = true;
  networking.hostName = "floe-air";
  system.stateVersion = "26.11";
}
