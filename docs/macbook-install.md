# Floe on an Apple Silicon MacBook

How to install Floe on the MacBook for ADR-0020's trial, through
[nixos-apple-silicon](https://github.com/nix-community/nixos-apple-silicon). Nothing here has been tried on a MacBook
yet. The flake's `macbook` check evaluates the system, and `.github/workflows/macbook.yml` builds what no binary cache
has (the kernel, U-Boot, m1n1 and the initrd); neither boots it.

The install has two stages. First, NixOS exactly as nixos-apple-silicon's guide installs it, from its USB installer.
Then a switch to Floe's profile, `nixosModules.macbook` ([modules/macbook.nix](../modules/macbook.nix)), on the
installed system. The split is there because the installer can copy its own kernel to the disk but can't build
another one: it runs from memory, and Floe's flake builds the kernel against its own nixpkgs, so it is never the
installer's. The installed system has the disk to build it.

## 0. Before you start

- **Pick the model.** Asahi's [feature pages](https://asahilinux.org/docs/platform/feature-support/overview/) list what
  works on each chip and model. Two rows decide most of the trial's bar:
  - **GPU.** Done on M1 and M2. In progress on the M3 and not started on the M3 Pro and Max, so an M3 draws
    everything in software, Figma (check 7) included.
  - **External displays.** USB-C display output is still in progress on every chip. Only the HDMI port of a 14- or
    16-inch MacBook Pro drives a monitor (check 8). On the M1 Pro and M1 Max, HDMI needs the 13.5 firmware: the
    version of the small macOS stub the Asahi installer sets up for NixOS, which it asks for during the install.
    nixos-apple-silicon's guide was tested with stub 13.5.

  An M1 Pro, M1 Max, M2 Pro or M2 Max 14- or 16-inch MacBook Pro is the one kind that can pass every check. A MacBook
  Air or a 13-inch MacBook Pro has no HDMI port, so it fails check 8 on both systems.
- **Back up macOS.** The Asahi installer shrinks the macOS partition. macOS stays, and so does your work: keep
  working data on macOS, not on the trial install (ADR-0020, *Before it starts*, step 3).
- **Room for NixOS.** nixos-apple-silicon's guide asks for at least 20 GB. Floe needs more: its system is about 7 GB,
  the switch in step 2 compiles the kernel on the disk, and older generations and the trial's apps stay. Give it
  60 GB or more (an estimate; nothing has measured it on a MacBook).
- **Keep the USB installer** after the install. It is the way back if the boot chain breaks (*Going back*, below).
- You need macOS 12.3 or later, an admin account, a USB drive of at least 512 MB, and a network for the installer.

## 1. NixOS from nixos-apple-silicon's installer

Follow [nixos-apple-silicon's guide](https://github.com/nix-community/nixos-apple-silicon/blob/main/docs/uefi-standalone.md)
as written, from *UEFI Preparation* to *NixOS Installation*. The outline below is for orientation; the guide has the
commands.

1. In macOS's Terminal, run the Asahi installer (`curl https://alx.sh | sh`). Shrink macOS by the room you chose,
   then choose *UEFI environment only*, and name it NixOS. It copies the Mac's Wi-Fi, camera and sensor firmware to
   the new EFI partition, where NixOS reads it at every boot.
2. Write the latest installer from the project's
   [releases](https://github.com/nix-community/nixos-apple-silicon/releases) to the USB drive with `dd`, and boot it.
3. Partition by hand as the guide says, without the distribution's automatic partitioner.
4. Mount the root partition at `/mnt`, and the EFI partition the Asahi installer made for NixOS at `/mnt/boot` (the
   guide finds it from `/proc/device-tree/chosen/asahi,efi-system-partition`). Without that mount, the boot files go
   to the root partition and the Mac can't find them.
5. Run `nixos-generate-config --root /mnt`, and copy the installer's `/etc/nixos/apple-silicon-support` to
   `/mnt/etc/nixos/`.
6. Add the guide's lines to `/mnt/etc/nixos/configuration.nix`: `./apple-silicon-support` in `imports`,
   `hardware.asahi.enable = true;`, `boot.loader.systemd-boot.enable = true;` and
   `boot.loader.efi.canTouchEfiVariables = false;`. Add NetworkManager on iwd, which Floe uses:
   `networking.networkmanager.enable = true;` and `networking.networkmanager.wifi.backend = "iwd";`. Add your user,
   with the groups `wheel` and `networkmanager`. On a 13-inch MacBook Pro with a Touch Bar (the M1 of 2020, or an
   M2), add `hardware.apple.touchBar.enable = true;` too, as the guide says: it runs tiny-dfr, which draws the Touch
   Bar's keys, and without it the session may draw on the Touch Bar instead.
7. Run `nixos-install`, set the root password, and once it has booted, your user's password (`passwd`).

This first system has no desktop, only a console. It stays in the boot menu as generation 1 until ten newer ones
replace it.

## 2. Switch to Floe

On the installed MacBook, joined to Wi-Fi (`nmcli device wifi connect <SSID> --ask`):

1. Put this in `/etc/nixos/flake.nix`. `hardware-configuration.nix` is the one step 1 generated; the host name and
   user are yours, and `system.stateVersion` is the value in step 1's `configuration.nix`. Keep the Touch Bar line
   if your Mac has one; on a Mac without one, delete it.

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
             system.stateVersion = "26.11"; # step 1's value
             hardware.apple.touchBar.enable = true; # a Touch Bar MacBook Pro only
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
- Asahi's cropped panel, below the notch. Once the first boot works, `services.flow.macbook.notchBand = true;` uses
  the full panel, and the shell keeps the rows beside the camera for its band (ADR-0014). If apps' top rows end up
  under the camera, turn it off again.

## 3. Record the machine

Bar check 1 (ADR-0020) needs this. Put the output in `docs/screenshots/<date>-direction-trial/machine.md`, with no
serial numbers or account names:

```bash
readlink /run/current-system; tr -d '\0' < /proc/device-tree/model; echo; uname -r; free -h | head -2; glxinfo -B | grep -e 'OpenGL renderer' -e 'OpenGL version'
```

## Going back

- **An earlier generation:** choose it in systemd-boot's menu at power-on. The menu keeps the last ten. The boot chain
  before it (m1n1, U-Boot and the device trees) is one file on the EFI partition, and every switch replaces it, so the
  older generation boots with the newest boot chain. If it doesn't work properly, nixos-apple-silicon's guide says to
  put back that generation's own boot chain and reboot:

  ```bash
  sudo /run/current-system/bin/switch-to-configuration switch
  ```

- **A broken boot chain:** if no generation boots, boot the USB installer and follow the guide's *Rescue*. A broken
  boot file stops every generation, generation 1 included.
- **macOS:** hold the power button at power-on and choose macOS in the Mac's own boot picker. Its boot doesn't go
  through NixOS's boot chain.
- **Removing NixOS:** nixos-apple-silicon's guide, *NixOS Uninstallation*.
