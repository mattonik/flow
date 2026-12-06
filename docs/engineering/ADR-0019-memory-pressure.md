# ADR-0019: The desktop stays responsive when memory runs out

**Status:** Proposed, 5 December 2026. The user asked for it after the review of Omarchy 4.6.0 ("protect the desktop
under memory pressure"); on 6 December they chose the notice's wording and its critical urgency.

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
`flow-screenshot-portal.service` get `Slice=session.slice`, beside Niri. Two parts of the desktop that are started by
something else go there too:

- **Flow's lock** (ADR-0015). swayidle and Niri's Super+L start it, so it began in their app scopes, where oomd could
  close it with the session locked: the scope it shared with swayidle held the supervisor and a whole Quickshell while
  the screen was locked. The supervisor now asks the user manager for a scope of its own in session.slice
  (`flow-lock-<pid>.scope`, `StartTransientUnit` with its own PID) before it starts a lock, with a 1 s timeout: whatever
  the answer, it locks.
- **The on-screen keyboard**, the input method on a touch-only device: the shell starts it in
  `flow-keyboard-<random>.scope` in session.slice.

An app opened by flow-api (FocusSpace on a closed pin) gets its own scope in app.slice like any of Flow's launches
(`FLOW_APP_SCOPES=1` in the unit): otherwise, as a child of a unit now in session.slice, it would have the desktop's
protections and be invisible to oomd.

GNOME's and GTK's portal backends stay where their
packages put them, in app.slice: the broker starts them again on the next request, and every MiB kept out of swap counts
on a small device.

`session.slice` gets:

- **`MemorySwapMax=0`**: the desktop's memory never goes to zram. Under pressure, a frame or a key never waits for
  decompression. Without it, an app filling memory put 175 MiB of session.slice in zram (below).
- **`CPUWeight=500`**: five times app.slice's share of CPU (all apps together) when both want it, Omarchy's value. A burst of desktop work
  beside twice as many busy processes as CPUs took 2.15 times as long as alone at the default weight (100), and about
  1.5 times at 500 (below).
- No `MemoryMax`, so the desktop never meets a cgroup limit of its own.
- No `MemoryLow`, unlike Omarchy: 400 MiB on the whole chain kept neither the desktop's file pages nor its answers any
  better in the guest (below), and a protection that does nothing measurable is one more value to keep right.

### systemd-oomd closes apps, only in app.slice

`app.slice` gets:

- **`ManagedOOMSwap=kill`**: when memory and swap are both past oomd's `SwapUsedLimit` (90%, its default), oomd closes
  the app in app.slice using the most swap. With zram this is what fires when memory runs out: the kernel's killer would
  have acted a second or two later, saying nothing.
- **`ManagedOOMMemoryPressure=kill`**, at **60%** for **10 s**: an app thrashing (app.slice stalled on memory over 60% of
  the time, as a ten-second average, for ten seconds) is closed, the one reclaiming the most first.

Nothing else is a candidate: session.slice has no `ManagedOOM` setting, and the module warns if
`systemd.oomd.enableUserSlices` or `enableRootSlice` is on (either would make the desktop, Niri included, a candidate).

### Apps' scopes are named for them

Flow's launches (`session/launching.py`: Search, pins, Groups, recovery) run an app opened from its desktop entry in
`app-flow-<desktop id>-<random>.scope`, as systemd's desktop convention names them (the id escaped as `systemd-escape`
does; a name past systemd's 255 characters falls back to an unnamed scope, so the app still opens). The shell's own
launches (Files, the connection editor, Wi-Fi settings) pass their desktop id already escaped, checked against
`launching.unit_escape` by a unit test.

### The shell says which app was closed

The controller (`session/flow_controller.py`), already resident, runs `gdbus monitor` on oomd's object and reads its
`Killed` signals. `session/oom_notice.py` keeps the kills in this user's app.slice and names the app from its unit:
`app[-<launcher>]-<id>-<random>.scope` (Flow's, Niri's, Flatpak's), `dbus-:1.N-<id>@K.service`, a plain service by its
name; the desktop entry's `Name=` if there is one, else the id, else nothing. The controller sends `{"oom_killed": …}` to
the shell, which posts its own notification through its own server, as the battery warnings do:

> **Firefox was closed**
> Memory ran out. Unsaved work in Firefox may be lost.

When nothing names the app: **An app was closed** / "Memory ran out. Unsaved work in it may be lost."

Critical urgency, the user's choice (2026-12-06): the banner stays up until the Island or the notifications are opened,
as the critical battery warning's does, because the user may have lost work and should not miss it (a normal banner goes after 5 s, and the
banner shows only two lines of the body, which is why it is short). The urgency is one value (`memoryNoticeUrgency` in
`session/shell.qml`), the title and body one function each. An app is named only by its desktop entry: a unit with
none (a background helper such as `org.a11y.atspi.Registry`) gets "An app was closed", not its id. One notice per app closed, and no button: reopening could
fill memory again.

**Why D-Bus and not the journal:** the signal is structured (the cgroup, and a reason that is a word, not a sentence),
comes as it happens, and reaches any user. The user manager's journal line names the unit too, but is free text, and
whether a user can read it depends on how journald stores their journal (a volatile journal is not split per user, and
needs the systemd-journal group). The cost: a kill while no controller runs (the shell restarting) goes unannounced.

## Measurements

All in the UTM guest (4 CPUs, 7.7 GiB of memory, 4 GiB of zstd zram), by `tests/niri_memory_pressure_smoke.py`: a
sampler in session.slice asks Niri (its socket), the controller (its socket) and the shell (a new `quickshell ipc`
client, so a process start each time) twice a second, and reads PSI, session.slice's swap, major faults and file pages.
The hog is `tests/memory_hog.py`, opened from its desktop entry by Flow's launch path; its pages compress about four to
one, as a browser's do.

**Holding memory full.** A hog of 8.8 GiB that keeps every page in use, for 150 s, oomd's policy off (so it is not
closed), on main's slices and on this change's:

| | session.slice in swap | Major faults in session.slice | Shell answer, p95 / max | Niri answer, max |
|---|---|---|---|---|
| Main's slices (the shell in app.slice) | 175 MiB | 5,784 | 105 / 284 ms | 15 ms |
| `MemorySwapMax=0`, `CPUWeight=500` | 0 | 2,210 | 114 / 253 ms | 4 ms |
| Both, and `MemoryLow=400M` from user.slice down | 0 | 1,817 | 133 / 277 ms | 14 ms |

The shell's answer at rest is 45–60 ms (most of it `quickshell`'s own start). The system stalled on memory 46% of the
time (full, ten-second average); app.slice about 6%, session.slice 3–4%. Keeping the desktop out of swap halved its
major faults and kept Niri's worst answer within a frame; the shell's answers, dominated by a new process each time, did
not change beyond noise. With `MemoryLow`, the desktop's file pages fell to 109 MiB all the same (from 417): reclaim
under this pressure does not stop at a soft protection, and the answers were no better. It was left out.

**Memory running out** (the smoke's `swap` group): the hog grows past memory and zram together, about 350 MiB of
swap a second at the end.
- Without `ManagedOOMSwap` (main, and an earlier build of this change that lacked it), the kernel's killer closed the
  hog every time, at 28–30 s, with swap full (4,095 of 4,095 MiB), and nothing said so. Six runs.
- With it, oomd closed the hog in each of three runs in a row, at 26.5–27.3 s, with swap at 90% (about 3,670 MiB), and
  the kernel's killer did nothing. oomd's debug log shows it acting at its first check past the limit. The shell's banner showed 0.1–0.3 s
  after the kill.
- Throughout, Niri answered within 15 ms and the shell within 310 ms; session.slice held no swap at any sample, and
  Niri, the shell and its controller were the same processes afterwards.
- The kernel's killer still acts first if memory fills faster than oomd checks (every 150 ms): at this rate, swap goes
  from 90% to full in about a second, so there is room for several checks, but not for many more.

**Holding memory full** without closing anything (the `hold` group): a hog a GiB past memory, swap about three
quarters full, below oomd's 90%, for 150 s. Nothing is closed, and session.slice holds no swap at any sample. With
`MemorySwapMax` back at `infinity`, it did (the session-swap mutant below): the 28 s of the `swap` group are too short to
push the desktop's pages out.

**One app thrashing** (the `pressure` group): the hog's own scope is held to 128 MiB and no swap, so it stalls in
reclaim while the rest of memory is free. app.slice's pressure rose to 96%; oomd closed the hog for `memory-pressure`
38.6 s after it started, and the notice showed 0.4 s later. No real app in the zram runs of docs/performance.md came
near 60%: the worst, for the whole system, was 40%.

**CPU** (the `cpu` group): twice as many busy processes as CPUs in an app scope for 40 s. The shell's and Niri's answers
were the same at either weight: they need little CPU and the scheduler gives it to them at once. What the weight
changes is how long the desktop's own bursts of work take: as many processes as CPUs, each about 1.6 s of work alone,
took 2.15 times as long beside the busy apps at weight 100 and about 1.5 times at 500. The smoke's limit is 1.75.

**What switching each piece off shows.** The guest smoke (`tests/run_memory_pressure_mutants.sh`) fails with the message of
the check each piece serves:

| Switched off | Fails |
|---|---|
| app.slice's `ManagedOOMSwap` and `ManagedOOMMemoryPressure` (back to auto), in the `swap` and `pressure` groups | "systemd-oomd killed the hog, for memory-used" / "…for memory-pressure" |
| session.slice's `MemorySwapMax` (back to infinity), `hold` group | "session.slice held no swap at any sample" |
| session.slice's `CPUWeight` (back to 100), `cpu` group | "a burst of work in session.slice took under 1.75 times as long" |
| `app_command`'s scope (`if True:`), and its name (`app_id = None`) | "the hog runs in app.slice, in a scope named for its desktop entry" |
| the controller's watcher (`None` for its command), and the shell's handling of its message (the line removed) | "the shell showed "Memory Hog was closed"" |
| the notice's urgency back to normal (the value 1), and the value not passed (`"1"` at the call) | "the banner was still up 7 s after it showed" |
| the shell under test moved to app.slice | "the shell under test runs in session.slice" |

The flake's module check (`tests/memory_pressure_flake_mutants.sh`) fails with flow-api's `FLOW_APP_SCOPES` removed or its
slice moved, either oomd setting at auto, `MemorySwapMax` removed, oomd off, or `enableRootSlice` on. The unit tests
(`tests/memory_pressure_unit_mutants.py`) fail with the lock's move into session.slice removed or aimed at app.slice,
the over-long name's fallback removed, the shell's scope or an id of its launches wrong, the keyboard's slice removed,
the notice's urgency back to normal or not passed, and the watcher's healthy reset, cap, partial-line buffer, kill or pdeathsig undone. The lock smoke
(`tests/niri_flow_lock_smoke.py`) checks that the supervisor and its lock run in their scope in session.slice, for every
way the lock starts.

Not switched off by any test: flow-shell's and the screenshot portal's `Slice=` beyond the flake check, and a kill
while the controller restarts (not announced, by design).

## Consequences

- The memory notice, being critical, holds the banner: until the user opens the Island or the notifications, later
  notifications that are not critical go to the inbox with no banner of their own, and the banner covers the top centre
  of the screen (it takes no clicks). The battery's critical warning ends when charging starts; this one has no such end.
  A long timeout, or letting a newer notification take the banner, would change that; neither was chosen.
- A background helper closed by oomd (no desktop entry) also gets the critical notice, as "An app was closed". The
  helpers that run in app.slice are started again on their next request, so its "unsaved work" may not apply.

- An app can now be closed sooner than before: when memory and swap are 90% full, rather than when they are full. What is
  unsaved in it is lost, as it would have been a moment later to the kernel. The notice says so.
- The desktop's own memory can never go to swap. A shell or Niri that leaks grows in RAM until the kernel's killer acts;
  oomd never closes it, and nothing else takes its memory first. The shell's unit restarts it (F-018 keeps the work).
- swayidle itself, which starts the lock when idle and before sleep, stays in app.slice, spawned by Niri. Once the lock
  moved out, its scope holds only swayidle (244 KiB resident in the guest): oomd picks the candidate using the most swap or reclaiming the
  most, so it comes last in either order, but it is not excluded, and if closed the screen no longer locks by itself
  for the rest of the session. Moving it means starting it as a unit rather than from Niri's `spawn-at-startup`, which
  the lock's smoke relies on: a follow-up.
- Other helpers stay candidates where their packages put them: the accessibility registry, GNOME's and GTK's portal
  backends, dconf. Each is started again on its next request. A program a Flatpak app opens through the portal broker's
  OpenURI most likely runs in the broker's cgroup, in session.slice, as before this change (not checked).
- **Small devices are not measured.** The swap trigger needs memory and swap both 90% full. With zram twice the memory
  (the module's setting below 2 GiB), 90% of it is 1.8 times the memory in uncompressed pages; they fit in what the
  desktop (which no longer swaps) and the kernel leave only if they compress better than about 3 to 1. Firefox's pages
  compressed 4.7 to 1 in the 1 GiB runs of docs/performance.md, so the trigger should be reached there; an app whose
  pages compress worse fills memory first, and the kernel's killer acts, with no notice. The guest has 7.7 GiB and zram
  of half that.
- The kernel's killer is unchanged: if it acts first (memory filled faster than oomd polls), it chooses by size as before,
  with no notice.
- A kill while the shell (or its controller) is restarting is not announced.
