# ADR-0016: Displays & Docks' status reader

**Status:** Accepted, 5 December 2026, for phase 1 of Displays & Docks (spec §10.2, F-019): status and DisplayLink's
driver, no display controls. Checked in the UTM guest with a real EVDI device and a fake dock; no real dock has been
tested.

## Context

Spec §10.2 puts DisplayLink's driver status and troubleshooting in a *Displays & Docks* area of Settings, not in a
manager that is always open. To say whether a dock works, the shell needs facts from four places:

- sysfs: each DRM card's kernel driver (`/sys/class/drm/cardN/device/driver`, a symlink), its connectors and whether a
  display is connected; EVDI's module and version (`/sys/devices/evdi/version` in EVDI 1.15, not `/sys/module/evdi`);
  USB devices of DisplayLink's vendor, 17e9.
- Niri: its outputs (`niri msg -j outputs`), named by connector without the card.
- systemd: whether NixOS's `dlm.service` (DisplayLinkManager) is installed and running.
- Flow's NixOS module: whether `services.flow.displaylink.enable` is on.

Quickshell's QML can read a file (FileView), but it cannot list a directory or read a symlink, so it cannot find the
cards or the docks.

## Decision

**A one-shot reader in Python**, `flow-displays` (`session/displays.py`), prints all of it as one JSON object and exits.
It takes the sysfs root and the command runner as parameters, so unit tests feed it fake trees (`tests/test_displays.py`).
It also decides what is wrong (`problem`: driver off, EVDI not loaded, service stopped) so the decision is tested there,
and the shell only words it.

**When it runs:** when Quick settings opens, each time Desk opens with Settings shown (the page has no state of its
own to say it was opened), on the page's Refresh, once at shell start, and 1.2 s after udev reports a USB device or DRM card coming or going. Never on a timer. The udev events come
from `udevadm monitor --udev --subsystem-match=usb/usb_device --subsystem-match=drm`, run by the shell for its whole
life: it waits on udev's netlink socket, so it costs nothing between events, and it needs no privileges. One run takes
about 60 ms in the guest. If the monitor exits, the shell logs it and does not start it again; the row and the page still
read when they open.

**The switch reaches the reader, not the shell.** The module bakes `FLOW_DISPLAYLINK=1` or `0` into the reader's
wrapper. The shell's own launcher is untouched, and a running shell sees a changed switch at the reader's next run,
with no restart. A checkout run by hand has no variable, and the reader reports the switch as unknown. The page does not
rely on the switch alone: `dlm.service` being installed counts as the driver being installed, so a machine that turned
DisplayLink on in its own configuration is not told to turn on Flow's switch.

**The warning** reuses the low-battery warning's path: `busctl --user call … Notify` to the shell's own notification
server. It is sent once per plug-in. A plug-in is identified by the dock's USB bus and device number, and the kernel
gives a device a new number each time it is plugged in. The plug-ins already warned about are kept in
`$XDG_RUNTIME_DIR/flow-displays-warned.json`, so a shell restart does not warn again for a dock that is still in; the
file goes with the login session, and plug-ins no longer present are dropped from it at each read. When the dock works
again or is unplugged, the warning is taken back. The notification's text is the one sent at the plug-in: if the
problem changes while the dock stays in (the service stops after the driver was fixed), the notification is not
reworded; the row and the page are.

**The module** turns on nixpkgs' own DisplayLink support, which is keyed on `services.xserver.videoDrivers`, by appending
`"modesetting"` and `"displaylink"` to that list (`mkAfter`, so a machine's own drivers come first). That list does not
start an X server. Compared with the switch off, the
evaluated build graph gains only `displaylink`, `evdi`, `unit-dlm.service`, the udev rule and an X11 configuration text
file. Allowing the unfree package (`nixpkgs.config.allowUnfreePackages = [ "displaylink" ]`, which merges across
modules in the pinned nixpkgs) and downloading the driver stay in the user's configuration.

**The Quick settings row** opens Desk at Settings and scrolls the page into view. The scroll waits for Desk's first
drawn frame (`deskDrawn`): before it, the Settings column has no height and the scroll lands at the top.

## Alternatives

- **In the resident controller** (ADR-0011). It already runs Niri queries. But the reader is needed only when a page
  opens or a device changes, and the controller's answers feed the work view after Niri events. Putting sysfs walks on
  that path, or a second request type in its protocol, would cost every refresh for a page that is rarely open.
- **A timer** (as the touchscreen probe has, every 30 s). It would read for nothing almost always, and still be late for
  a dock.
- **A file in `/etc`** for the switch, read by the shell. That is one more file that has to stay in step with the reader,
  and the reader needs the switch anyway, to decide the problem.
- **Writing the module's DisplayLink pieces by hand** (EVDI, udev rule, `dlm.service`) instead of `videoDrivers`. It would
  avoid the X11 configuration file, but would copy nixpkgs' module and drift from it.

## Consequences

- One resident `udevadm` process per shell. Its output is read only for event headers (`UDEV  [`); a burst of events
  is one read, 1.2 s after the last. It runs under `setpriv --pdeathsig TERM`, so it ends with its shell: Quickshell ends
  its programs only when it quits by itself, not on a stop or a kill. A crash, which Quickshell's handler turns into a
  new shell in the same process, still leaves it beside the new shell's (IMPLEMENTATION_STATUS, *Displays & Docks*).
- A dock's arrival that udev does not report as a USB device or DRM event is not seen until Quick settings or the page
  opens.
- The reader's test-only options (`--test-usb-root`, `--test-no-service`) are how the guest gets a dock it does not
  have. No caller in the session passes them.
