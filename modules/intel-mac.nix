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
  # flow-air-check (session/air_check.py): the first-boot report of ADR-0020's hardware checks, compiled once like Flow's
  # other Python. It reads only, runs the system's own nmcli, upower, pw-dump, niri, busctl, systemctl and fc-list, asks Figma's
  # font helper on 127.0.0.1 for its font list, and is told the two options, whether Figma's fonts are on, and the EFI
  # partition's mount point.
  airCheckPython = pkgs.runCommand "flow-air-check-python" { nativeBuildInputs = [ pkgs.python3 ]; } ''
    mkdir $out
    cp ${../session/air_check.py} $out/air_check.py
    python3 -m compileall -q --invalidation-mode unchecked-hash $out
  '';
  airCheck = pkgs.writeShellScriptBin "flow-air-check" ''
    export PYTHONPATH="${airCheckPython}"
    export PATH="${lib.makeBinPath [ config.networking.networkmanager.package config.services.upower.package
      config.services.pipewire.package config.programs.niri.package config.systemd.package pkgs.fontconfig ]}:$PATH"
    export FLOW_AIR_BROADCOM_WIFI=${if cfg.broadcomWifi then "1" else "0"}
    export FLOW_AIR_CAMERA=${if cfg.camera then "1" else "0"}
    export FLOW_AIR_FIGMA_FONTS=${if config.services.flow.figmaFonts.enable then "1" else "0"}
    export FLOW_AIR_ESP=${config.boot.loader.efi.efiSysMountPoint}
    exec ${pkgs.python3}/bin/python3 -S -P -m air_check "$@"
  '';
in {
  # services.flow.intelMac.broadcomWifi, which the installer ISO uses too.
  imports = [ ./intel-mac-wifi.nix ];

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
      # Figma's font helper (ADR-0022, "Figma's fonts"), so the Figma place's files show the fonts installed here: the
      # trial's check 7.
      services.flow.figmaFonts.enable = lib.mkDefault true;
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
      # lspci, to find the Wi-Fi chip and GPU when recording the machine, and flow-air-check, which records it and reads
      # the trial's hardware checks at the first boot (docs/intel-mac-install.md).
      environment.systemPackages = [ pkgs.pciutils airCheck ];
    }
    (lib.mkIf cfg.camera {
      hardware.facetimehd.enable = true;
      nixpkgs.config.allowUnfreePackages = [ "facetimehd-firmware" ];
    })
  ];
}
