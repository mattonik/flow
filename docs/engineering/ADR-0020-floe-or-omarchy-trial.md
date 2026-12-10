# ADR-0020: Keep building Floe, or move to another desktop: a timed trial decides

**Status:** Proposed, 7 December 2026. The user asked whether to drop Floe for one of the researched systems or keep
building a simple MVP. This records the recommendation and the trial that decides it. Numbers marked *proposed* are
the user's to change before the trial starts. It replaces the four-system "Next decision gate" of the
[desktop options review](DESKTOP_OPTIONS_WORKFLOW_REVIEW_2026-12.md) with two systems on one real laptop.

## Context

**The workflow.** macOS Spaces: swipe between a full-screen Figma place, a full-screen browser place, and one place
holding several smaller apps, such as Teams, Messages and ChatGPT
([desktop options](DESKTOP_OPTIONS_WORKFLOW_REVIEW_2026-12.md)). No constant window management, and not every app
tiled onto one screen. Touch is a later goal. The spec also names external monitors, docks, suspend and battery
(§1, *Mobility*).

**What the research found.** None of the December notes tested an alternative by hand; they compare documentation.
- SimplyLuma calls itself [alpha](https://simplyluma.com/blog/alpha).
- Sinty's latest OS image is an x86_64 nightly of 2026-07-26, and its ARM image release does not exist
  ([Sinty review](SINTY_SINGULARITY_REVIEW_2026-12.md)).
- Neither documents a Spaces workflow better than the others'. So neither is a daily-driver candidate now.
- **Omarchy** (Arch, Hyprland, Quickshell) is the one established alternative:
  - Its [Mac support](https://omarchy.org/manual/mac-support/) lists M1 to M3 MacBooks (and the MacBook Neo); M4 and
    newer are in testing on its edge channel.
  - Omarchy A, a derivative, already runs on the iPad Air 2.
  - Hyprland's workspaces with touchpad swipes should cover most of the workflow: one full-screen app per workspace,
    and a workspace of three tiled apps. That is from its documentation, not tested here.

**What Floe has.** The [implementation status](../IMPLEMENTATION_STATUS.md) records:
- Groups of two to four apps, resized by keys and drag.
- Pinned places that come back after a real reboot (for a stacked Group).
- A lock screen, Search, Quick Settings and the Overview.

F-003, F-007, F-012 and F-018 pass; most other rows are Partial or Open. All of it ran in the UTM guest only.

**What Floe has never shown** (*What needs bare metal* in the status):
- A boot on a real machine.
- Real Wi-Fi, battery, suspend and resume.
- A real touchpad: F-007's swipes used a uinput touchpad.
- Side-by-side Groups after a real reboot.
- Touch.

The [README](../../README.md) still says "foundation only, not a working MVP".

**What only Floe would give:**
- Groups as named places that are restored as one.
- Recovery when apps close.
- A touch-first shell for the tablet later.

If those don't matter day to day, Omarchy already does the job.

## Decision (proposed)

Keep Floe for now, narrowed to one MVP, and settle the question with a timed trial against Omarchy on one real
laptop. Don't move to SimplyLuma or Sinty.

Until the trial ends, freeze work off the MVP path:
- the Niri patches;
- Helium and other browser packaging;
- DisplayLink, except a named dock for check 8 (*Before it starts*);
- the iOS app idea;
- new research notes.

Fixes and features the MVP bar needs are on the path.

## The trial

### 0. Before it starts

1. **The machine: a 13-inch MacBook Pro with M1 (2020), 16 GB of memory and a Touch Bar** (the user's choice,
   10 December 2026; an M1 to M3 MacBook on 7 December). Both systems run on it, so the comparison is on the same
   hardware. The user's second laptop, a 13-inch Intel MacBook Air of 2017 or earlier, stays out of the comparison:
   Omarchy on an Intel Mac must be the only system on the drive, and Floe there would be a second port (x86_64) inside
   the same timebox.
   - Not the M4 Pro: the spec lists it as "not an immediate replacement target" (§17.1), and Omarchy's M4 support is
     still in testing.
   - **Floe on it is new ground.** Floe would install through
     [nixos-apple-silicon](https://github.com/nix-community/nixos-apple-silicon), which packages Asahi's kernel, m1n1,
     U-Boot and Mesa for NixOS. Nothing in this repository has tried it, and Floe's flake has no Apple Silicon
     configuration. That install is the first piece of the build-up and counts against its timebox.
   - **Check the chip first.** Asahi keeps a feature page per series
     ([overview](https://asahilinux.org/docs/platform/feature-support/overview/)). Read the chosen machine's page for
     suspend, the touchpad, Wi-Fi, the camera, the microphone and external displays before the trial, since bar checks
     4 to 8 depend on them. The [browser research](BROWSER_RESEARCH_2026-12.md)'s Asahi evidence is for M1 and M2.
   - **What the pages say** (read 9 December 2026):
     - Suspend, the touchpad, Wi-Fi, the webcam, the microphones and the battery level work on M1 and M2 MacBooks.
     - Asahi has no GPU driver for the M3 yet (in progress for the M3, not started for the M3 Pro and Max), so an M3
       draws in software, and Figma (check 7) needs a GPU.
     - USB-C display output is still in progress on every chip. Only the HDMI port of a 14- or 16-inch MacBook Pro
       drives a monitor (check 8), and on the M1 Pro and M1 Max only with 13.5 firmware.
     - So no 13-inch MacBook drives a monitor by itself, on either system; an M3 is likely to fail check 7 on either.
     - The M1 13-inch Pro's Touch Bar works since Linux 6.15, with the tiny-dfr daemon drawing its keys
       (`hardware.apple.touchBar.enable`, in [docs/macbook-install.md](../macbook-install.md)).
   - **Check 8 through a DisplayLink dock** (the user's choice, 10 December 2026). A dock's USB graphics need no
     display output from the Mac's GPU. This lifts the DisplayLink freeze for check 8 only: a named dock, on both
     systems. Floe's DisplayLink support (F-019) was checked in the guest only. Its EVDI module for Asahi's kernel is
     added to CI's MacBook build, which hasn't built it yet. Whether Omarchy installs DisplayLink's driver on Asahi
     isn't known.
   - **Floe's install:** `nixosModules.macbook` and [docs/macbook-install.md](../macbook-install.md) (9 December 2026).
     CI evaluates that system and builds its kernel and boot chain, in 110 minutes on a 4-core runner
     ([run](https://github.com/mattonik/flow/actions/runs/48420428601)); it hasn't booted on a MacBook.
   - **Omarchy on it** installs with its own installer, which needs macOS 15 or later and shrinks macOS to make room.
     Its Mac page lists, for the M1, no hibernation or Secure Boot, and waking only by the lid or the power button. It
     doesn't say whether it can share
     the Mac with another Linux install, such as Floe's. Check that before installing either; if they can't, the
     two systems take turns on one install, a reinstall each week.
   - Record the model, chip, memory, kernel and GPU driver.
2. **The apps.** Name each app, and how it runs on Linux; use the same ones on both systems.
   - Teams and ChatGPT have no native Linux apps, so they run as web apps.
   - If "Messages" means Apple's Messages, it doesn't exist on Linux under either system. Choose its stand-in, or
     record it as a loss that no Linux desktop fixes.
   - **Figma in Firefox.** The [browser research](BROWSER_RESEARCH_2026-12.md) finds Figma needs WebGL and only its
     shaders need WebGPU. On an Asahi MacBook no Blink browser gets Figma's shaders, and Firefox, with a WebGPU pref
     Mozilla doesn't support on Linux yet, may be the only route. Use Firefox on both systems, and record whether the
     shaders work.
3. **A fallback.** A second boot entry or a fallback session, and the work data kept off the trial install.

### 1. The bar, for both systems

The same checks for Floe and Omarchy, each with the system's own features (Floe's pinned places and Groups; Omarchy's
workspaces). Each line passes or fails; the log says which, and why.

| # | Check | How it's shown | Floe today |
|---|---|---|---|
| 1 | Installs and boots to the session, with a fallback | The install log; for Floe `readlink /run/current-system` | Guest only. The MacBook profile is evaluated and its kernel built in CI (`nixosModules.macbook`); the install and boot are **new work** |
| 2 | Three places: Figma, the browser, the three communication apps together | A screenshot of each | Exists in the guest |
| 3 | One touchpad swipe lands on the next place, and a side-by-side Group isn't stopped in the middle of; a key goes straight to place N | Ten swipes each way, counting landings off target | Shown in the guest ([ADR-0021](ADR-0021-swipe-lands-on-a-place.md)): Floe reads the three-finger swipe and lands it on the next place. A uinput touchpad's 44 swipes (slow, quick, short, two in a row, from a Layer, and on a second display without focus) and 20 Super+N presses over Figma-like, browser and three-app side-by-side places landed on target; with the landing switched off, 33 didn't. A real MacBook touchpad and a real dock monitor are **untested**, and with two displays a swipe on the one without focus that Niri snaps back lands on the focused one |
| 4 | Lock and unlock, lid-close suspend and resume, and a reboot each bring all three places back, the Group in its layout and sizes | The places before and after, for a stacked and a side-by-side Group | Lock and reboot of a stacked Group in the guest; suspend and the side-by-side reboot are **new work** |
| 5 | Real Wi-Fi joins; the battery level and the low-battery warning are right | Quick Settings or the bar, at a known battery level | Simulated Wi-Fi and a mock battery only: **new work** |
| 6 | A Teams call with audio, microphone, camera and screen sharing | One real call | Portal screen casting passed in the guest; the rest is **new work** |
| 7 | Figma opens a real file, its fonts show, and it is usable | The file, at a normal zoom and pan | **Open** (F-014) |
| 8 | A second monitor, through the DisplayLink dock, plugged in and out keeps the places | Before and after | A virtual output and an EVDI device in the guest (F-011 and F-019, partial) |
| 9 | A workday with no session-ending crash; a shell or app crash recovers with the places intact | The daily log | Guest only |

### 2. Schedule

1. **Floe build-up:** up to four weeks of work (proposed) to make Floe pass checks 1 to 9 on the machine. The rows
   marked *new work* above count against it. If it doesn't pass within the timebox, the log records which checks
   failed, and the decision rules below apply.
2. **The two weeks of use:** alternate the systems, Monday to Wednesday on one and Thursday to Friday on the other,
   swapping the order the second week, so each gets five workdays (proposed) of the same kind of work. Run checks 1 to
   9 on Omarchy at the start, as on Floe.

### 3. The daily log

One line per day per system, committed in `docs/screenshots/<date>-direction-trial/log.md`, with nothing private in
it: no message content, documents or account names.

| Field | Meaning |
|---|---|
| Date, system, build | Omarchy version, or Floe's generation |
| Rearrangements | Times a window had to be moved or resized by hand to get a place back |
| Lost places | Places that didn't come back after lock, suspend or reboot |
| Crashes | The session, shell or app that crashed, and what came back |
| Missed | Yes or no: did the day need something only the other system has; if yes, which, in a few words |
| Comfort | 1 to 5: did the day's work flow |

### 4. Decision rules

Over each system's five days, compute: the bar (passed or failed), mean Comfort, total Rearrangements, total Lost
places, and *Missed days*, the number of days its Missed field says yes.

| Floe's bar | Omarchy's Missed days (days on Omarchy that needed Floe) | Decision |
|---|---|---|
| Failed | any | **Move to Omarchy** |
| Passed | 0 or 1 | **Move to Omarchy**: Floe works, but nothing it alone does mattered |
| Passed | 2 or more, and Floe's mean Comfort no more than 0.5 below Omarchy's (proposed) | **Keep Floe**: start the spec's Phase 2 (daily-driver baseline) on this machine |
| Passed | 2 or more, but Floe's mean Comfort more than 0.5 below Omarchy's | **Hold**: use Omarchy daily; fix what the Floe log's Rearrangements, Lost places and Missed list, then repeat the two weeks once |

If Omarchy fails its own bar, record the failing checks; the decision rows above still apply, since Omarchy failing
doesn't make Floe pass.

On **Move to Omarchy**, Floe's code stays in the repository, and this ADR records what is kept. Parts that don't depend
on Niri could be offered to Omarchy as Quickshell modules, for example the lock screen and the Island's rows.

SimplyLuma and Sinty come back into the comparison only if one publishes an image for the trial machine and its
workspace behaviour matches the workflow in a hands-on test.

## Consequences

- The trial runs on a 13-inch M1 MacBook Pro and needs the user's time for two work weeks. Floe has never been
  installed on Apple Silicon. Its only monitor is through a DisplayLink dock, which the user needs and which is
  untested on Asahi for both systems.
- Freezing off-path work leaves research and packaging threads open; they can resume after the decision.
- Several bar checks are new work, not proof of existing features: touchpad landing, suspend, battery, Wi-Fi, calls,
  Figma. The four-week timebox is a guess at that work. The first real-hardware run will find problems the guest
  can't show, which is what the trial is for.
- The tablet (iPad Air 2) is out of scope. Its GPU desktop runs on Omarchy A, which is evidence for Omarchy on that
  device, not a test of Floe.
