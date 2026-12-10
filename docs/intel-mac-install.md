# Floe on an Intel MacBook Air

How to install Floe on the Intel MacBook Air for ADR-0020's trial: the Airs from 2011 to 2017, which have no T2 chip.
The 2010 Air, with NVIDIA graphics, isn't covered. Nothing here has been tried on an Air yet. The flake's `intel-mac`
check evaluates a 2015 or 2017 Air's system, and those of the 2011 to 2014 models, on every pull request;
`.github/workflows/intel-mac.yml` builds the 2015 or 2017 one, Wi-Fi and camera drivers included, on an x86_64
runner. Neither boots it.

These Macs run NixOS's own kernel, which the binary cache has, so the install is one stage: NixOS's own installer,
then `nixos-install` straight from a flake that uses Floe's profile, `nixosModules.intel-mac`
([modules/intel-mac.nix](../modules/intel-mac.nix)).

## 0. Before you start

- **Find the model.** In macOS: Apple menu, *About This Mac*, *System Report*, *Model Identifier*. It reads
  `MacBookAir<N>,<n>`, and `N` names the [nixos-hardware](https://github.com/NixOS/nixos-hardware) profile for it,
  `apple-macbook-air-<N>`: 4 (2011), 5 (2012), 6 (2013 and 2014) or 7 (2015 and 2017). The profile turns on the fan
  daemon and the settings that model needs. Floe's flake has nixos-hardware as an input, so the machine's flake below
  takes it from there.
- **Find the Wi-Fi chip.** In macOS's Terminal, `system_profiler SPAirPortDataType | grep -i 'card type'`; on the
  installer, `lspci -nn | grep -i network`. The 2013 to 2017 Airs (models 6 and 7) have Broadcom's BCM4360,
  `14e4:43a0`. No driver in the kernel supports it, so:
  - the installer has no Wi-Fi on these Airs: install over a USB Ethernet adapter, or a phone's USB tethering;
  - the installed system needs Broadcom's own driver, which nixpkgs marks insecure: it is unmaintained, with two known
    heap overflows that a nearby attacker can reach over Wi-Fi (CVE-2019-9501, CVE-2019-9502). Turning on
    `services.flow.intelMac.broadcomWifi` (step 7) accepts that, for this one driver. Floe's own Wi-Fi testing was in a
    guest, never with this driver.

  The 2011 and 2012 Airs have other Broadcom chips, which nothing here has tried: check `lspci` on the installer.
- **macOS: keep it or not.** The Air's disk holds 64 to 512 GB. A 2017 Air's system is 5.9 GB
  ([CI's build](https://github.com/mattonik/flow/actions/runs/48612026824)); the install downloads about 3.3 GB and unpacks about 9.4 GB with what it builds from (a dry
  run), which matters over a phone's tethering. With older generations and the trial's apps, give NixOS 60 GB or more
  (an estimate).
  - **The whole disk** is simpler: the Air then starts NixOS on its own. Before you erase macOS, check that macOS
    Recovery over the internet starts (hold Option-Command-R at power-on): it is the way to put macOS back.
  - **Beside macOS:** back up first, then shrink macOS in Terminal and leave the rest free. `diskutil list` shows
    macOS's partition: on APFS, the `Apple_APFS` one, such as `disk0s2`. Then
    `sudo diskutil apfs resizeContainer disk0s2 <macOS's new size, such as 120g>`. (An Air still on HFS+, macOS 10.12
    or older: `sudo diskutil resizeVolume disk0s2 <size>`.) macOS stays the Mac's default, so you hold Option at
    power-on to start NixOS.
- You need a USB drive of at least 2 GB, and a network the installer can use (see the Wi-Fi chip above).

## 1. Install

1. Download the **minimal ISO** for **x86_64** from [nixos.org](https://nixos.org/download/#nixos-iso) and write it to
   the USB drive (`sudo dd if=<iso> of=/dev/rdiskN bs=4m` on macOS, after `diskutil unmountDisk /dev/diskN`; check `N`
   with `diskutil list`: `dd` overwrites whatever disk you name).
2. Plug in the drive (and the USB Ethernet adapter), hold Option at power-on, and choose *EFI Boot*.
3. Join the network: a cable or tethering works at once. On an Air whose Wi-Fi chip the kernel drives, use
   `nmcli device wifi connect <SSID> --ask`.
4. Partition. Find the disk with `lsblk` (usually `/dev/sda`).
   - **The whole disk:** a new GPT table with a 1 GB EFI partition and the rest for NixOS:

     ```bash
     sudo parted /dev/sda -- mklabel gpt mkpart ESP fat32 1MiB 1GiB set 1 esp on mkpart nixos ext4 1GiB 100%
     sudo mkfs.fat -F 32 -n BOOT /dev/sda1
     sudo mkfs.ext4 -L nixos /dev/sda2
     ```

   - **Beside macOS:** make the same two partitions in the free space you left, with `sudo cfdisk /dev/sda`: 1 GB of
     type *EFI System*, then the rest as *Linux filesystem*. Format them as above, with their own numbers. Leave the
     200 MB EFI partition macOS made, and macOS's own partition, untouched. One generation's kernel and initrd take
     43 MB (14 and 29, in CI's build), so ten different ones need about 430 MB: that is why NixOS gets its own.
5. Mount them: `sudo mount /dev/disk/by-label/nixos /mnt`, then
   `sudo mkdir -p /mnt/boot && sudo mount -o umask=077 /dev/disk/by-label/BOOT /mnt/boot`.
6. `sudo nixos-generate-config --root /mnt`. It writes `hardware-configuration.nix`, which the flake below uses, and a
   `configuration.nix`, which it doesn't: delete that one, so nothing suggests it is in use.
7. Put this in `/mnt/etc/nixos/flake.nix`. Use your model's number in the nixos-hardware line. Keep the Wi-Fi and
   camera lines only on a 2013 to 2017 Air (models 6 and 7). The camera line allows Apple's firmware for the FaceTime
   HD camera, which ADR-0020's check 6 (a call) needs; nixpkgs downloads it from Apple when it builds the system. The
   host name and user are yours; `system.stateVersion` is the NixOS release you install first, and stays as it is
   afterwards.

   ```nix
   {
     inputs.floe.url = "github:mattonik/flow";
     outputs = { floe, ... }: {
       nixosConfigurations.air = floe.inputs.nixpkgs.lib.nixosSystem {
         system = "x86_64-linux";
         modules = [
           floe.nixosModules.intel-mac
           floe.inputs.nixos-hardware.nixosModules.apple-macbook-air-7 # your model's number
           ./hardware-configuration.nix
           {
             networking.hostName = "air";
             users.users.you = { isNormalUser = true; extraGroups = [ "wheel" "networkmanager" ]; };
             system.stateVersion = "26.11";
             services.flow.intelMac.broadcomWifi = true; # models 6 and 7: the BCM4360 (14e4:43a0)
             services.flow.intelMac.camera = true; # models 6 and 7: the FaceTime HD camera
           }
         ];
       };
     };
   }
   ```

8. Install, then set your user's password, which the login screen asks for:

   ```bash
   sudo nixos-install --flake /mnt/etc/nixos#air
   sudo nixos-enter --root /mnt -c 'passwd you'
   ```

   `nixos-install` asks for root's password at the end. It downloads the system from the binary cache and builds
   Floe's own pieces and the Wi-Fi and camera drivers on the Air.
9. Reboot and take the USB drive out. On the whole disk, the Air should find systemd-boot's fallback file on its own;
   if it shows a folder with a question mark instead, or beside macOS, hold Option and choose *EFI Boot*. The login
   screen offers Niri, Floe's session. Join Wi-Fi from Floe's Quick settings.
10. If Wi-Fi finds no networks on a 2015 or 2017 Air, reload the driver: `sudo modprobe -r wl && sudo modprobe wl`.
    nixos-hardware's notes for model 7 say the default kernel needed that, and that a different kernel (zen) didn't.
    The profile also blocks the kernel's own Broadcom drivers, which may be what the reload was working around; if
    it is needed at every boot, record it for check 5.

The profile's choices, each in [modules/intel-mac.nix](../modules/intel-mac.nix):

- A login screen with a password, and `sudo` asks for it. The test guest's automatic login isn't used here.
- Wi-Fi through NetworkManager with wpa_supplicant, its default.
- systemd-boot keeps the last ten generations, and doesn't write the Mac's boot variables: the Mac's own boot picker
  stays in charge.
- No unfree package unless one of the two options allows it: Broadcom's driver, or the camera's firmware.
  nixos-hardware's own Apple profile turns the camera on only on a system that allows every unfree package, which
  this one doesn't, so the camera option does it instead.

Later changes: edit `/etc/nixos/flake.nix`, then `sudo nixos-rebuild switch --flake /etc/nixos#air`.
`sudo nix flake update --flake /etc/nixos` moves to Floe's latest main.

## 2. A second monitor (check 8)

The Air's Mini DisplayPort or Thunderbolt 2 port should drive a monitor through a Mini DisplayPort cable or adapter;
nothing here has tried it. On a 2013 or 2014 Air, nixos-hardware's profile for model 6 adds the kernel parameter
`acpi_osi=`, which that profile says halves the power use. It also stops Linux answering the firmware's question of
whether the system is macOS ("Darwin"), and Apple's firmware may then leave the Thunderbolt port without power. If the
monitor isn't found on such an Air, switch once to the profile for model 7 in the flake, which is the shared Air
profile without model 6's additions, and record the result for check 8.

## 3. Record the machine

Bar check 1 (ADR-0020) needs this. Put the output in `docs/screenshots/<date>-direction-trial/machine.md`, with no
serial numbers or account names:

```bash
readlink /run/current-system; cat /sys/class/dmi/id/product_name; uname -r; free -h | head -2; lspci -nn | grep -i -e network -e vga; glxinfo -B | grep -e 'OpenGL renderer' -e 'OpenGL version'
```

## Going back

- **An earlier generation:** choose it in systemd-boot's menu at power-on. The menu keeps the last ten, each with its
  own kernel and initrd.
- **macOS, if you kept it:** hold Option at power-on and choose it. It stays the Mac's default.
- **Removing NixOS:** beside macOS, delete its two partitions in Disk Utility and grow macOS's container back. On the
  whole disk, reinstall macOS from Recovery over the internet (Option-Command-R).
