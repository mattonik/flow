# Floe on an Apple Silicon MacBook

How to install Floe on the MacBook for ADR-0020's trial, through
[nixos-apple-silicon](https://github.com/nix-community/nixos-apple-silicon). Nothing here has been tried on a MacBook
yet. CI builds the system (`.github/workflows/macbook.yml`), and the flake's `macbook` check evaluates it; neither
boots it.

The install has two stages. First, NixOS exactly as nixos-apple-silicon's guide installs it, from its USB installer.
Then a switch to Floe's profile, `nixosModules.macbook` ([modules/macbook.nix](../modules/macbook.nix)), on the
installed system. The split is there because the installer can copy its own kernel to the disk but can't build
another one: it runs from memory, and Floe's flake builds the kernel against its own nixpkgs, so it is never the
installer's. The installed system has
the disk to build it.

## 0. Before you start

- **Pick the model.** Asahi's [feature pages](https://asahilinux.org/docs/platform/feature-support/overview/) list what
  works on each chip and model. Two rows decide most of the trial's bar:
  - **GPU.** Done on M1 and M2. Still in progress on M3, so an M3 draws everything in software, Figma (check 7) included.
  - **External displays.** USB-C display output is still in progress on every chip. Only the HDMI port of a 14- or
    16-inch MacBook Pro drives a monitor (check 8). The M1 Pro and M1 Max page marks HDMI as needing 13.5 firmware.

  An M1 Pro, M1 Max, M2 Pro or M2 Max 14- or 16-inch MacBook Pro is the one kind that can pass every check. A MacBook
  Air or a 13-inch MacBook Pro has no HDMI port, so it fails check 8 on both systems.
- **Back up macOS.** The Asahi installer shrinks the macOS partition. macOS stays, and so does your work: keep
  working data on macOS, not on the trial install (ADR-0020, *Before it starts*, step 3).
- You need macOS 12.3 or later, an admin account, a USB drive of at least 512 MB, and a network for the installer.

## 1. NixOS from nixos-apple-silicon's installer

Follow [nixos-apple-silicon's guide](https://github.com/nix-community/nixos-apple-silicon/blob/main/docs/uefi-standalone.md)
as written, from *UEFI Preparation* to *NixOS Installation*. In short:

1. In macOS's Terminal, run the Asahi installer (`curl https://alx.sh | sh`). Choose to shrink macOS, then *UEFI
   environment only*, and name it NixOS. It copies the Mac's Wi-Fi, camera and sensor firmware to the new EFI
   partition, where NixOS reads it at every boot.
2. Write the latest installer from the project's
   [releases](https://github.com/nix-community/nixos-apple-silicon/releases) to the USB drive with `dd`, and boot it.
3. Partition by hand as the guide says, without the distribution's automatic partitioner.
4. Run `nixos-generate-config --root /mnt`, and add the guide's lines to `/mnt/etc/nixos/configuration.nix`:
   `./apple-silicon-support` in `imports`, `hardware.asahi.enable = true;`, `boot.loader.systemd-boot.enable = true;`,
   `boot.loader.efi.canTouchEfiVariables = false;`, and `networking.networkmanager.enable = true;` with
   `networking.networkmanager.wifi.backend = "iwd";`. Add your user, with the groups `wheel` and `networkmanager`.
5. Run `nixos-install`, set the root password, and once it has booted, your user's password (`passwd`).

This first system has no desktop, only a console. It stays in the boot menu as generation 1.

## 2. Switch to Floe

On the installed MacBook, joined to Wi-Fi (`nmcli device wifi connect <SSID> --ask`):

1. Put this in `/etc/nixos/flake.nix`. `hardware-configuration.nix` is the one step 1 generated; the host name and
   user are yours, and `system.stateVersion` is the value in step 1's `configuration.nix`.

   ```nix
   {
     inputs.floe.url = "github:mattonik/flow";
     outputs = { floe, ... }: {
       nixosConfigurations.macbook = floe.inputs.nixpkgs.lib.nixosSystem {
         system = "aarch64-linux";
         modules = [
           floe.nixosModules.macbook
           ./hardware-configuration.nix
           {
             networking.hostName = "macbook";
             users.users.you = { isNormalUser = true; extraGroups = [ "wheel" "networkmanager" ]; };
             system.stateVersion = "26.05"; # step 1's value
           }
         ];
       };
     };
   }
   ```

2. Build and switch. This compiles Asahi's kernel on the MacBook, since no binary cache has it.

   ```bash
   sudo nixos-rebuild switch --flake /etc/nixos#macbook
   ```

3. Reboot. systemd-boot shows the new generation first; the login screen offers Niri, Floe's session.

The profile's choices, each in [modules/macbook.nix](../modules/macbook.nix):

- A login screen with a password, and `sudo` asks for it. The test guest's automatic login isn't used here.
- Wi-Fi through NetworkManager on iwd.
- Firefox, for Figma.
- The full panel beside the notch, for the shell's band (ADR-0014). `services.flow.macbook.notchBand = false;` gives
  the cropped panel instead.

## 3. Record the machine

Bar check 1 (ADR-0020) needs this. Put the output in `docs/screenshots/<date>-direction-trial/machine.md`, with no
serial numbers or account names:

```bash
readlink /run/current-system; tr -d '\0' < /proc/device-tree/model; echo; uname -r; free -h | head -2; glxinfo -B | grep -e 'OpenGL renderer' -e 'OpenGL version'
```

## Going back

- **An earlier generation:** choose it in systemd-boot's menu at power-on. Generation 1 is step 1's console system.
- **macOS:** hold the power button at power-on and choose macOS in the Mac's own boot picker.
- **Removing NixOS:** nixos-apple-silicon's guide, *NixOS Uninstallation*.
