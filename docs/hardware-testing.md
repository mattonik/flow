# Hardware tests in the UTM guest

What of Flow's hardware support the UTM test guest (QEMU ARM64 with HVF on an Apple Silicon Mac) can
test, and how. What it cannot test is listed in
[*What needs bare metal*](IMPLEMENTATION_STATUS.md#what-needs-bare-metal-2026-11-22).

The guest's machine configuration (`/etc/floe-test`, not Flow's module) has what these tests need since
generation 31: `iw` and `hostapd` for the simulated Wi-Fi test, `lsusb` (usbutils), the redistributable
firmware that USB Wi-Fi and Bluetooth dongles load, BlueZ, and DisplayLink's `evdi` kernel module.
DisplayLink's driver itself waits for you to download it (see [DisplayLink](#displaylink-dock)).

## Simulated Wi-Fi

`tests/run_wifi_hwsim_smoke.sh` tests Flow's Wi-Fi path against a simulated WPA2 access point, with no
Wi-Fi hardware: the kernel's `mac80211_hwsim` gives the guest two radios, one becomes an access point
(hostapd, in a network namespace of its own) and NetworkManager uses the other. What it checks and how it
stays away from the guest's real network is in the test's docstring
(`tests/niri_wifi_hwsim_smoke.py`). Run it in the guest from a copy of this checkout, holding the screen
lock that the guest's tests share, with the installed shell stopped:

```bash
export XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 NIRI_SOCKET=$(ls /run/user/1000/niri*.sock | head -1)
```

```bash
(flock -w 1800 9 || exit 9; was=$(systemctl --user is-active flow-shell); [ "$was" = active ] && systemctl --user stop flow-shell; tests/run_wifi_hwsim_smoke.sh; rc=$?; [ "$was" = active ] && systemctl --user start flow-shell; exit $rc) 9>/tmp/floe-screen.lock
```

It starts the shell again only if it was running. A run stopped with Ctrl-C or `kill` removes its
radios, access point and profiles; one killed with `kill -9` leaves them and its development shell, and
the next run refuses until they are removed:

```bash
python3 tests/niri_wifi_hwsim_smoke.py --cleanup
```

The runner builds this checkout's `flow-wifi-settings` from the module check
(`checks.aarch64-linux.module`), so a change to the wrapper is what gets tested. It builds offline, since
an installed Flow has every input in the store and the guest reaches the binary cache only with `sudo` and
the host's TLS certificate. If a change needs something new from the cache, build the check that way and
name the wrapper:

```bash
sudo -n nix build --no-link --print-out-paths --option ssl-cert-file /etc/floe-test/host-trust.pem "path:$PWD#checks.aarch64-linux.module"
```

```bash
FLOW_WIFI_SETTINGS=$(grep -e '-flow-wifi-settings$' /nix/store/…-flow-module-check/wrappers) tests/run_wifi_hwsim_smoke.sh
```

The test refuses to run while NetworkManager has another Wi-Fi device. A new wireless interface makes
NixOS restart `wpa_supplicant` (a udev rule in `/etc/udev/rules.d/99-local.rules`), which would drop a
passed-through dongle's connection. Unplug the dongle from the guest first.

## USB passthrough

UTM passes host USB devices to a QEMU guest by USB redirection (usbredir). The guest has USB 3 xHCI
controllers; `lsusb -t` shows two root hubs at 480M and two at 5000M.

1. With the VM shut down, open its settings, *Input* → *USB Sharing*: tick *Share USB devices from host*
   and set *USB Support* to *USB 3.0 (XHCI)*. Leave *Maximum Shared USB Devices* at 3 or more.
2. Start the VM, plug the device into the Mac, and choose it from the USB button in the VM window's
   toolbar. macOS loses the device while the guest has it. A device macOS is using (a headset playing
   sound) may refuse to move until macOS lets it go.
3. In the guest, check that it arrived, then run the Flow checks below. To give the device back, untick it
   in the same menu.

Flow's Wi-Fi picker, GNOME's Wi-Fi panel and Flow's volume slider act on whatever NetworkManager and PipeWire offer, so
each device below is a test of the hand-off to those, not of a Flow driver.

### USB Wi-Fi dongle

Pick one with a mainline Linux driver and no out-of-tree module: MediaTek **mt7921u** (Wi-Fi 6, for
example the Netgear A8000 or Alfa AWUS036AXML) or **mt7612u** (Wi-Fi 5, for example the Alfa AWUS036ACM
or Netgear A6210). Both load firmware from linux-firmware.

Arrived:

```bash
lsusb
```

```bash
sudo dmesg | grep -iE 'mt79|mt76|firmware' | tail
```

```bash
iw dev && nmcli device
```

A `wifi` device that NetworkManager lists as *disconnected* (not *unavailable*) is ready.

Flow checks:
- Quick settings → *Network* opens the Wi-Fi picker, which lists the networks around the Mac with their
  signal and lock.
- Joining a protected network asks for its password in the row; a wrong one says so and asks again; with
  the right one, the row shows *Connected*. Disconnect and Forget… act on it; turning Wi-Fi off and on
  empties and refills the list.
- *Other Wi-Fi settings* opens GNOME's Wi-Fi panel. Connecting to a protected network from there asks for
  its password through nm-applet, which runs only while the panel is open; with a wrong one it asks again.
- The *Network* row shows overall connectivity, which the guest's wired connection decides while it is
  up. To see the row follow Wi-Fi, disconnect *Wired connection 1* from the UTM window, not over SSH: the
  SSH port forward runs over that connection.
- Don't run the simulated Wi-Fi test while the dongle is in the guest (see above).

### USB Bluetooth dongle

Any dongle with a mainline driver (`btusb`), for example one with an Intel, Realtek or Broadcom chip.
macOS uses the Mac's own Bluetooth, so a separate dongle is what reaches the guest.

Arrived:

```bash
lsusb && sudo dmesg | grep -i bluetooth | tail
```

```bash
bluetoothctl show
```

Flow checks (see *Bluetooth devices* in `docs/IMPLEMENTATION_STATUS.md`):
- Quick settings' Bluetooth row opens the Bluetooth page. *Scan* lists the headset in pairing mode under *Nearby*;
  *Pair* pairs and connects it, and it moves to *My devices*, *Connected*, with its battery level if it reports one.
- A headset that shows or asks for a code: *Bluetooth settings* opens GNOME's Bluetooth panel, which pairs it.
- Once it is connected, `wpctl status` shows its sink as the default, and Quick settings' *Sound* and
  *Microphone* rows end with its name. Opening the microphone (a call, or `pw-record /dev/null`) switches it to the
  headset profile; the music profile comes back after.
- *Disconnect*, *Connect* and *Forget…* act on it; turned off and on, it reconnects by itself.

### USB headset

Any USB Audio Class headset; no driver beyond `snd-usb-audio`.

Arrived:

```bash
lsusb && cat /proc/asound/cards
```

```bash
wpctl status
```

Flow checks:
- With the headset as the default sink (`wpctl set-default <id>`), Quick settings' *Sound* slider changes
  the headset's volume and *Mute* mutes it (`wpctl get-volume @DEFAULT_AUDIO_SINK@`).
- Unplugging it from the guest moves sound back to the guest's own output, and the slider follows the new
  default sink.
- Media keys on the headset, if it has them, reach the player Quick settings shows.

### DisplayLink dock

A dock or adapter with a DisplayLink chip (DL-3xxx, DL-41xx, DL-5xxx, DL-6xxx or DL-7xxx; `lsusb` shows
vendor `17e9`). DisplayLink sends the picture over USB, which is why it can reach a VM at all. Expect it to
be slow: the picture goes through UTM's USB redirection on top of DisplayLink's own compression, so a
moving image may stutter or the dock may not start. A dock that works there shows that Flow handles a
display arriving and leaving, not how smooth it is.

USB-C alt-mode docks (DisplayPort over the USB-C cable) and Thunderbolt docks can never reach the VM: the
picture is not USB traffic, and UTM passes only USB devices. Their displays belong to macOS.

**Driver.** nixpkgs builds DisplayLink's driver (`displaylink` 6.3.0-48, which has an aarch64 build) only
from the file you download yourself, because its licence does not allow redistribution:
1. On the Mac, open <https://www.synaptics.com/products/displaylink-usb-graphics-software-ubuntu-63>, read
   and accept DisplayLink's licence, and download *DisplayLink USB Graphics Software for Ubuntu 6.3*. The
   file is `DisplayLink USB Graphics Software for Ubuntu6.3-EXE.zip`.
2. Copy it into the guest and add it to the Nix store under the name nixpkgs expects:

   ```bash
   scp -i /Users/mpuskac/Experiments/.floe-test/ssh-key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -P 41222 ~/Downloads/"DisplayLink USB Graphics Software for Ubuntu6.3-EXE.zip" floe@127.0.0.1:/tmp/displaylink-630.zip
   ```

   The two `-o` options are the ones the test sessions use. They keep the guest out of
   `~/.ssh/known_hosts`, where a key from an earlier install on the same port makes `scp` refuse with
   *REMOTE HOST IDENTIFICATION HAS CHANGED*. The port is UTM's forward to the VM on this Mac, not a remote
   host.

   Then, from the Mac, add it to the guest's store (`nix-prefetch-url` runs in the guest; the Mac has no Nix):

   ```bash
   ssh -i /Users/mpuskac/Experiments/.floe-test/ssh-key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -p 41222 floe@127.0.0.1 nix-prefetch-url --type sha256 file:///tmp/displaylink-630.zip
   ```

   The hash it prints must be `1670rhm39pqkmfy8kawwx3c79w7y6rd1pkhm698hq1i7fmn8asbj`, which is the
   `sha256-cmmFbHUnBgxRMhXOG1o2/vB02Oicq4m8qxPfNCrM4Jg=` that nixpkgs pins. If it differs, Synaptics has
   changed the file; stop there.
3. In the guest's `/etc/floe-test/displaylink.nix`, set `driverDownloaded = true;`, then rebuild:

   ```bash
   cd /tmp && sudo -n nixos-rebuild switch --flake /etc/floe-test#floe-test --option ssl-cert-file /etc/floe-test/host-trust.pem
   ```

That turns on nixpkgs' DisplayLink module, which installs its udev rules and the `dlm` service that runs
`DisplayLinkManager`. Nothing starts `dlm` but the udev rule, when a DisplayLink device arrives: if the
dock was already in the guest during the rebuild, give it back to the Mac and pass it through again (untick
and tick it in UTM's USB menu). The `evdi` module is installed already and loads at boot; until the guest's next
reboot, `modprobe` looks only in the booted generation's modules, so load it with
`sudo modprobe -d /run/current-system/kernel-modules evdi`.

Arrived:

```bash
lsusb | grep -i 17e9 && systemctl status dlm --no-pager
```

```bash
journalctl -u dlm -b --no-pager | tail -20 && ls /sys/class/drm
```

```bash
niri msg outputs
```

A new DRM card (from `evdi`) and a new output in `niri msg outputs` mean the dock's display reached Niri.
It may well not: `evdi` is a second DRM card with no GPU of its own, and in this guest Niri could not drive
outputs on a second, non-GL card (a second UTM display device; see *Two-display journey* in
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)). If the card appears but no output does, look for
Niri's errors with `journalctl --user -u niri -b`. That would be a finding about Niri in this guest, not
about the dock.

Flow checks, with the dock's display as a second output:
- The display gets the next number (*External 1*), and its pins are its own (see *Display numbers and
  shortcuts* and *Two-display journey* in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)).
- *Move to* moves a space onto it and back; Super+Alt+digit reaches its pins.
- Unplugging the dock keeps its pins as a disconnected display's, and plugging it in again brings them back.
- The two-display smoke tests (`niri_display_pins_smoke.py`, `niri_move_display_smoke.py`) pass with the
  dock's output as the second display instead of the guest's `Virtual-2`.

Displays & Docks (Settings, and Quick settings' *Displays* row; F-019 phase 1), with the dock, in this order. Record
the dock's name, `lsusb` line (vendor:product), USB speed (`cat /sys/bus/usb/devices/<path>/speed`), firmware if
the vendor shows it, and the monitor's make, model and mode, in *Displays & Docks* in
[IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md):
1. **Switch off** (on a machine whose configuration has no DisplayLink, not this guest, which has it in
   `/etc/floe-test/displaylink.nix`): plugging the dock in sends one *DisplayLink dock not working* notification,
   and no second one while it stays. The row says *DisplayLink dock not working*. The page lists the dock by its
   product name and speed and says the driver is off, with the configuration lines and the two download commands.
   Following them as written (switch, unfree package, download, `nix-prefetch-url`, rebuild, restart) makes the dock
   work. Note any step that differs.
2. **Switch on, dock plugged in:** within a few seconds, with Quick settings closed, `dlm` is running
   (`systemctl status dlm`), the page shows *EVDI loaded* with its version, an EVDI card (`cardN`), the service
   *Running*, and the dock. The dock's display is listed as *External N* with make, model, mode, scale and
   *DisplayLink*, and the row says *N displays · DisplayLink*. No notification is sent.
3. **Unplug and plug in again** (in UTM, untick and tick the dock in the USB menu): the display goes and comes
   back with the same number (*External N*). The card number may change. No notification. After the unplug,
   record `niri msg outputs` (is the dock's display still listed, as an output that is off?),
   `ls -l /proc/$(pgrep -x niri)/fd | grep -c 'dri/card.*(deleted)'` and `cat /sys/module/evdi/refcnt`. Niri 26.04
   keeps a removed card open (see *Displays & Docks* in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md)), so a
   count that rises by two per unplug means the unplug removed the EVDI card.
4. **Service stopped** (`sudo systemctl stop dlm` with the dock in; `Restart=always` restarts it only after a
   crash, so it stays stopped): stopping a service is no udev event, so open Quick settings or the page to have
   it read. Then one notification, the row says *DisplayLink dock not working*, the page says the service is not
   running, and `sudo systemctl restart dlm` (as the page gives it) brings the display back.
5. **Mixed outputs:** with the machine's own display and the dock's both on, each row names the right backend
   (*Built-in graphics* or *Virtual* for the machine's own, *DisplayLink* for the dock's). Moving a window
   between them, video, and the pointer crossing are smooth enough to use. Note frame drops; F-019 records
   them as known limitations.
6. **Suspend and resume** (bare metal only, see *What needs bare metal*): the dock's display comes back after
   resume, and the page still says the service is running.
