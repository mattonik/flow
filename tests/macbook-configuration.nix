{ ... }: {
  # Evaluation fixture only, with nixosModules.macbook. A MacBook's own configuration has its hardware-configuration.nix
  # instead (docs/macbook-install.md).
  fileSystems."/" = { device = "/dev/disk/by-label/nixos"; fsType = "ext4"; };
  fileSystems."/boot" = { device = "/dev/disk/by-uuid/0000-0000"; fsType = "vfat"; };
  networking.hostName = "floe-macbook";
  system.stateVersion = "26.11";
}
