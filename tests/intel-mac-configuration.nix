{ ... }: {
  # Evaluation fixture only, with nixosModules.intel-mac. An Air's own configuration has its hardware-configuration.nix
  # instead (docs/intel-mac-install.md).
  fileSystems."/" = { device = "/dev/disk/by-label/nixos"; fsType = "ext4"; };
  fileSystems."/boot" = { device = "/dev/disk/by-label/BOOT"; fsType = "vfat"; };
  networking.hostName = "floe-air";
  system.stateVersion = "26.11";
}
