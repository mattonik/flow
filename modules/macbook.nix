# Floe on an Apple Silicon MacBook (ADR-0020), through nixos-apple-silicon, which packages Asahi Linux's kernel, m1n1,
# U-Boot and Mesa for NixOS. The flake's nixosModules.macbook imports this with Flow's module and nixos-apple-silicon's;
# a machine adds its own hardware-configuration.nix, host name, user and state version (docs/macbook-install.md).
#
# Asahi installs on M1, M2 and M3 MacBooks, but has no GPU driver for the M3 yet (in progress for the M3, not started
# for the M3 Pro and Max), so an M3 draws in software. External displays work only through the HDMI port of a 14- or
# 16-inch MacBook Pro (USB-C display output is still in progress on every chip). Asahi's feature pages, linked from
# docs/macbook-install.md, say what else each model has.
{ config, lib, ... }:
let
  cfg = config.services.flow.macbook;
in {
  options.services.flow.macbook.notchBand = lib.mkOption {
    type = lib.types.bool;
    default = false;
    description = ''
      Whether the screen uses the whole panel, the rows beside the camera notch included (Asahi's
      appledrm.show_notch=1). Flow's shell then keeps those rows as the band its Island lives in (ADR-0014), and apps
      get the rectangle below it, the same one Asahi gives them by default. Off, Asahi crops the panel to that
      rectangle and the shell treats the screen as a plain one. Off by default until a MacBook has shown the band:
      the shell finds a notched panel by its size (session/shell.qml, notchPanels), and a panel it doesn't know would
      put apps' top rows under the camera.
    '';
  };

  config = {
    services.flow.enable = true;
    # On by default today, but nixos-apple-silicon warns that its default will change.
    hardware.asahi.enable = true;
    # The Mac's boot picker starts m1n1 and U-Boot, which start systemd-boot. Its menu lists the system's last ten
    # generations. m1n1, U-Boot and the device trees are one file on the EFI partition that every switch replaces, so
    # an older generation boots with the newest boot chain (docs/macbook-install.md, *Going back*). nixos-apple-silicon
    # keeps systemd-boot away from the EFI variables, which U-Boot can't store.
    boot.loader.systemd-boot.enable = true;
    boot.loader.systemd-boot.configurationLimit = lib.mkDefault 10;
    boot.kernelParams = lib.optional cfg.notchBand "appledrm.show_notch=1";

    # A login screen with a password, not the test guest's automatic login: this is a laptop that leaves the desk.
    services.displayManager.sddm = { enable = true; wayland.enable = true; };

    # Wi-Fi through NetworkManager, for Flow's Wi-Fi picker and GNOME's panel, with iwd, the backend
    # nixos-apple-silicon's install guide recommends for the Mac's Broadcom chip. Flow's simulated Wi-Fi test ran
    # with NetworkManager's default backend, wpa_supplicant (docs/hardware-testing.md).
    networking.networkmanager.enable = true;
    networking.networkmanager.wifi.backend = lib.mkDefault "iwd";

    nix.settings.experimental-features = [ "nix-command" "flakes" ];
  };
}
