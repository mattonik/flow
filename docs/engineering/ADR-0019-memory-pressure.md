# ADR-0019: The desktop stays responsive when memory runs out

**Status:** Proposed, 5 December 2026. The user asked for it after the review of Omarchy 4.6.0 ("protect the desktop
under memory pressure"); the notification's wording and behaviour are theirs to approve.

## Context

Floe runs on devices with as little as 1 GiB of memory (docs/performance.md, "One gigabyte of memory"). The module turns
on zram twice the memory's size. When an app needs more than memory and zram hold, two things go wrong today:

1. **The desktop slows with the app.** The kernel reclaims from everything alike: Niri's and the shell's pages go to zram
   or are dropped, and every frame, key and click then waits for them to come back.
2. **Whatever ends the pressure is the kernel's out-of-memory killer.** It acts only once memory and swap are both full,
   often after minutes of thrashing (154 s of stall in one 1 GiB run), picks a process by size, and says nothing: a
   window just disappears.

Omarchy 4.6.0 handles this on Arch and Hyprland ([#20048](https://github.com/omacom/omarchy/pull/20048),
[#20426](https://github.com/omacom/omarchy/pull/20426)): the compositor, shell and audio in `session.slice` with
`MemorySwapMax=0` and `CPUWeight=500`, apps in `app.slice`, systemd-oomd allowed to kill in `app.slice` only, and a soft
`MemoryLow` on the chain from `user.slice` down. It is a reference here, not a template: Floe is NixOS, Niri and
Quickshell, and the guest says where things actually are.

### What the guest showed (5 December 2026, systemd 262, main's build `lr8kz4q8`)

`systemd-cgls --user` and `systemctl --user show -p Slice`:

| Process | Unit | Slice |
|---|---|---|
| Niri | `niri.service` (Niri's own unit sets `Slice=session.slice`) | session.slice |
| D-Bus, PipeWire, WirePlumber, the portal broker | their packages' units | session.slice |
| **Flow's shell, and its controller (a child)** | `flow-shell.service` | **app.slice** |
| Flow's screenshot portal, flow-api | their units | app.slice |
| GNOME's and GTK's portal backends, dconf, the SSH agent | their packages' units | app.slice |
| An app opened by the shell (`systemd-run --user --scope`, ADR on F-018) | `run-p<pid>-i<id>.scope` | app.slice |
| An app spawned by Niri (Super+Return, `spawn-at-startup`) | `app-niri-<command>-<pid>.scope` | app.slice |
| An app D-Bus starts (Nautilus) | `dbus-:1.N-<name>@0.service` under `app-dbus….slice` | app.slice |
| swayidle (the idle lock) | `app-niri-swayidle-<pid>.scope` | app.slice |

- Apps do get units of their own, but **the shell shares app.slice with them**. An oomd policy on app.slice alone, as
  things were, could have closed the shell.
- `gio launch` makes no scope of its own (GLib 2.90): an app the shell opens sits in the anonymous scope `systemd-run`
  made, whose name says nothing about the app.
- systemd-oomd is enabled and running (NixOS's default), with nothing to watch: no unit had a `ManagedOOM` setting.
- It sends `org.freedesktop.oom1.Manager.Killed(cgroup, reason)` on the system bus for every kill. An unprivileged
  `gdbus monitor --system --dest org.freedesktop.oom1` receives it; `busctl monitor` and `dbus-monitor`'s new-style
  monitoring need privilege. The user manager logs `systemd-oomd killed N process(es) in this unit` and the unit fails with
  `oom-kill`.
- In a test slice with a 5% limit, oomd killed a second time 16 s after the first, as the pressure average decayed:
  it kills again whenever the average stays over the limit for another full duration. With a 60% limit the average falls
  below it within a second or two of the kill.

## Decision

### The desktop in session.slice

`flow-shell.service` (the shell, its controller and the helpers it runs), `flow-api.service` and
`flow-screenshot-portal.service` get `Slice=session.slice`, beside Niri. GNOME's and GTK's portal backends stay where their
packages put them, in app.slice: the broker starts them again on the next request, and every MiB kept out of swap counts
on a small device.

`session.slice` gets:

- **`MemorySwapMax=0`**: the desktop's memory never goes to zram. Under pressure, a frame or a key never waits for
  decompression. (Measured below: without it session.slice held … of swap.)
- **`CPUWeight=500`**: … (measured below).
- No `MemoryMax`, so the desktop never meets a cgroup limit of its own.
- No `MemoryLow`: … (measured below).

### systemd-oomd closes apps, only in app.slice

`app.slice` gets:

- **`ManagedOOMSwap=kill`**: when memory and swap are both past oomd's `SwapUsedLimit` (90%, its default), oomd closes
  the app in app.slice using the most swap. With zram this is what fires when memory runs out: the kernel's killer would
  have acted a second or two later, saying nothing.
- **`ManagedOOMMemoryPressure=kill`**, at **60%** for **10 s**: an app thrashing (app.slice stalled on memory over 60% of
  the time, as a ten-second average, for ten seconds) is closed, the one reclaiming the most first.

Nothing else is a candidate: session.slice has no `ManagedOOM` setting, and the module warns if
`systemd.oomd.enableUserSlices` is on (it would make the whole user slice, Niri included, a candidate).

### Apps' scopes are named for them

Flow's launches (`session/launching.py`: Search, pins, Groups, recovery) run an app opened from its desktop entry in
`app-flow-<desktop id>-<random>.scope`, as systemd's desktop convention names them (the id escaped as `systemd-escape`
does). The shell's own launches (Files, the connection editor, Wi-Fi settings) pass their desktop id the same way.

### The shell says which app was closed

The controller (`session/flow_controller.py`), already resident, runs `gdbus monitor` on oomd's object and reads its
`Killed` signals. `session/oom_notice.py` keeps the kills in this user's app.slice and names the app from its unit:
`app[-<launcher>]-<id>-<random>.scope` (Flow's, Niri's, Flatpak's), `dbus-:1.N-<id>@K.service`, a plain service by its
name; the desktop entry's `Name=` if there is one, else the id, else nothing. The controller sends `{"oom_killed": …}` to
the shell, which posts its own notification through its own server, as the battery warnings do:

> **Firefox was closed**
> Floe was running out of memory and closed Firefox to keep the desktop responsive. Unsaved work in it may be lost.

Normal urgency (a banner for 5 s, then the inbox), one per app closed, "An app was closed" when nothing names it, and no
button: reopening could fill memory again.

**Why D-Bus and not the journal:** the signal is structured (the cgroup, and a reason that is a word, not a sentence),
comes as it happens, and reaches any user. The user manager's journal line names the unit too, but is free text, and
whether a user can read it depends on how journald stores their journal (a volatile journal is not split per user, and
needs the systemd-journal group). The cost: a kill while no controller runs (the shell restarting) goes unannounced.

## Measurements

…

## Consequences

- An app can now be closed sooner than before: when memory and swap are 90% full, rather than when they are full. What is
  unsaved in it is lost, as it would have been a moment later to the kernel. The notice says so.
- The desktop's own memory can never go to swap. A shell or Niri that leaks grows in RAM until the kernel's killer acts;
  oomd never closes it, and nothing else takes its memory first. The shell's unit restarts it (F-018 keeps the work).
- swayidle, which locks the screen when idle and before sleep, is spawned by Niri into app.slice and could be chosen.
  oomd picks the candidate using the most swap or reclaiming the most, and swayidle's few hundred KiB make it last in
  either order, but it is not excluded. Moving it into session.slice means starting it as a unit rather than from Niri's
  `spawn-at-startup`, which the lock's smoke relies on: a follow-up.
- The kernel's killer is unchanged: if it acts first (memory filled faster than oomd polls), it chooses by size as before,
  with no notice.
- A kill while the shell (or its controller) is restarting is not announced.
