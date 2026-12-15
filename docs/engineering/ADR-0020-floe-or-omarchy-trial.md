# ADR-0020: Keep building Floe, or move to another desktop: a timed trial decides

**Status:** Proposed, 7 December 2026. The user asked whether to drop Floe for one of the researched systems or keep
building a simple MVP. This records the recommendation and the trial that decides it. Numbers marked *proposed* are
the user's to change before the trial starts. It replaces the four-system "Next decision gate" of the
[desktop options review](DESKTOP_OPTIONS_WORKFLOW_REVIEW_2026-12.md) with two systems on real hardware. Revised
10 December 2026: Floe's trial machine is the user's Intel MacBook Air, as the M1 MacBook Pro is their work laptop,
and Omarchy isn't tested on the Air, by the user's decision; where it is tested is open (*Before it starts*, step 1).

## Context

**The workflow.** macOS Spaces: swipe between a full-screen Figma place, a full-screen browser place, and one place
holding several smaller apps, such as Teams, Chat and ChatGPT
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

Keep Floe for now, narrowed to one MVP, and settle the question with a timed trial against Omarchy on real hardware:
Floe on the Intel MacBook Air, Omarchy on a machine still to be chosen. Don't move to SimplyLuma or Sinty.

Until the trial ends, freeze work off the MVP path:
- the Niri patches;
- Helium and other browser packaging;
- DisplayLink, except a named dock for check 8 if the trial's monitor needs one (*Before it starts*);
- the iOS app idea;
- new research notes.

Fixes and features the MVP bar needs are on the path.

## The trial

### 0. Before it starts

1. **Floe's machine: the user's 13-inch Intel MacBook Air, of 2017 or earlier** (the user's choice, 10 December 2026;
   the exact model isn't recorded yet).
   The 13-inch M1 MacBook Pro chosen earlier that day is the user's work laptop, so it stays on macOS. The Air has no
   T2 chip, so it runs NixOS's own x86_64 kernel from the binary cache.
   - **Omarchy isn't tested on the Air** (the user's decision, 10 December 2026). On an Intel Mac, its
     [Mac page](https://omarchy.org/manual/mac-support/) says, Omarchy installs from a USB stick and replaces macOS.
     Where Omarchy is tested, if anywhere, is **open**. Until it is decided, the schedule's alternating weeks have no
     second machine and the decision rules can't be applied.
   - **Floe's install:** `nixosModules.intel-mac`, with nixos-hardware's profile for the model, and
     [docs/intel-mac-install.md](../intel-mac-install.md) (10 December 2026). CI evaluates the systems of the 2011 to
     2017 models on every pull request; `intel-mac.yml` builds a 2017 Air's whole system on an x86_64 runner, the
     Wi-Fi and camera drivers for kernel 6.18.62 and the camera's firmware from Apple included
     ([run](https://github.com/mattonik/flow/actions/runs/48612026824), 10 December 2026). It hasn't booted on an Air.
   - **The installer and the first boot** (11 December 2026): Floe's installer ISO, NixOS's minimal one with Broadcom's
     wl, so the Air joins Wi-Fi during the install (`nmtui`), built and uploaded by `intel-mac-iso.yml` (1442 MB,
     [run](https://github.com/mattonik/flow/actions/runs/48839675081); the runner had 87 GB free before the build and 77 GB after); and
     `flow-air-check`, which the Air's profile installs, to run once after the first boot: it records the machine and
     reports checks 1, 4, 5, 6 and 8 as far as the machine can tell, one PASS, FAIL or MANUAL line each. Neither has run
     on an Air; the report's run in the guest is in `docs/screenshots/2026-12-11-intel-air-installer/`.
   - **Wi-Fi (check 5).** The 2013 to 2017 Airs have Broadcom's BCM4360, which no driver in the kernel supports.
     Broadcom's own driver, wl, is unmaintained and has two known remote heap overflows (CVE-2019-9501, CVE-2019-9502);
     nixpkgs marks it insecure, and the profile allows it only when `services.flow.intelMac.broadcomWifi` is on. NixOS's
     own installer has no Wi-Fi on these Airs; Floe's installer ISO has the driver, and the stock ISO with a cable or a
     phone's USB tethering is the fallback. nixos-hardware's
     notes for the 2015 and 2017 Airs say the driver needed reloading after boot on the default kernel.
   - **The camera (check 6)** is the FaceTime HD, which needs the facetimehd driver and Apple's unfree firmware:
     `services.flow.intelMac.camera`.
   - **The screen.** 1440×900 at scale 1. Floe is tested in the guest at 1280×800, the smaller of the two; its Quick
     settings and Search at 1440×900 are in `docs/screenshots/2026-12-10-intel-air/`.
   - **Memory and GPU.** 2 to 8 GB, and Intel HD graphics (HD 6000 on the 2015 and 2017 Airs). Figma's speed there
     (check 7) is untested.
   - **A second monitor (check 8)** through the Air's own Mini DisplayPort or Thunderbolt 2 port, so no dock should be
     needed; none of it has been tried on Linux here (the install guide's *A second monitor* has a known risk on the
     2013 and 2014 Airs). A DisplayLink dock stays allowed if the trial's monitor needs one.
   - **The M1 profile stays** for later: `nixosModules.macbook` and [docs/macbook-install.md](../macbook-install.md),
     its kernel, boot chain and EVDI module built in CI
     ([run](https://github.com/mattonik/flow/actions/runs/48538679028)). Asahi's limits for those MacBooks are in
     that guide.
   - Record the model, chip, memory, kernel and GPU driver: `flow-air-check` prints them
     ([docs/intel-mac-install.md](../intel-mac-install.md), *Record the machine*).
2. **The apps.** Name each app, and how it runs on Linux; use the same ones on both systems. Chosen by the user on
   10 December 2026; how Floe installs them is [ADR-0022](ADR-0022-trial-apps.md).
   - Teams and ChatGPT have no native Linux apps, so they run as web apps: Chromium `--app` windows, as Omarchy's web
     apps are.
   - **Chat:** Apple's Messages doesn't exist on Linux under either system. Google Chat (chat.google.com) stands in
     for it, as a third web app. Google Messages for web (messages.google.com) was chosen on 10 December 2026; on
     15 December the user replaced it, because it pairs only with an Android phone and the user has an iPhone.
   - **The browser:** Firefox. Figma runs in a Firefox profile of its own (`flow-figma` on Floe), so the Figma place
     and the browser place are two apps, not two windows of one.
   - **Figma's browser.** The [browser research](BROWSER_RESEARCH_2026-12.md) finds Figma needs WebGL and only its
     shaders need WebGPU. Its finding that only Firefox gets Figma's shaders was for Asahi's GPU driver; on the Air's
     Intel GPU it is untested. Try Firefox and nixpkgs' Chromium there, use the better one on both systems, and record
     whether the shaders work. Figma is in Firefox until then; in Chromium it would be a fourth web app.
3. **A fallback.** A second boot entry or a fallback session, and the work data kept off the trial install.

### 1. The bar, for both systems

The same checks for Floe and Omarchy, each with the system's own features (Floe's pinned places and Groups; Omarchy's
workspaces). Each line passes or fails; the log says which, and why.

| # | Check | How it's shown | Floe today |
|---|---|---|---|
| 1 | Installs and boots to the session, with a fallback | The install log; for Floe `readlink /run/current-system`, and `flow-air-check` reports the booted generation, an earlier one to fall back to, and the EFI fallback loader | Guest only. The Air's profile is evaluated and built in CI (`nixosModules.intel-mac`); the install and boot are **new work** |
| 2 | Three places: Figma, the browser, the three communication apps together | A screenshot of each | In the guest with the trial's apps since 11 December 2026 (ADR-0022): Teams, ChatGPT and Google Chat (Google Messages until 15 December 2026) as a pinned side-by-side Group, beside pinned Figma and Firefox. Signed out: the guest's network breaks their pages, so signing in is checked on the Air |
| 3 | One touchpad swipe lands on the next place, and a side-by-side Group isn't stopped in the middle of; a key goes straight to place N | Ten swipes each way, counting landings off target | Shown in the guest ([ADR-0021](ADR-0021-swipe-lands-on-a-place.md)): Floe reads the three-finger swipe and lands it on the next place. A uinput touchpad's 52 swipe landings (slow, quick, half, short, several in a row, from a Layer, and on a second display without focus) and 29 Super+N presses over Figma-like, browser and three-app side-by-side places all landed where expected; with the landing switched off, 35 didn't. The Air's touchpad and a real dock monitor are **untested**. With two displays, a half swipe that Niri snaps back stays where it was, and a swipe on the display without focus while a Layer is its active window keeps Niri's own snap, as Niri's IPC doesn't say which display the pointer is on |
| 4 | Lock and unlock, lid-close suspend and resume, and a reboot each bring all three places back, the Group in its layout and sizes | The places before and after, for a stacked and a side-by-side Group; for Floe `flow-air-check` reports logind's lid and suspend settings and swayidle's hold on sleep for the lock | In the guest: lock and reboot of a stacked Group, and since 11 December 2026 lock, a real reboot and a log out and back in with the trial's apps, a side-by-side Group with unequal widths (ADR-0022), logged out through Search and by Super+Shift+E. Since 13 December 2026 the trial's apps stacked too, with unequal heights: their order, heights (within 32 px) and focused member came back after the lock, the reboot and both log outs. The lid in the guest: a uinput lid switch closed, logind saw it and suspended, swayidle's before-sleep started Flow's lock before the kernel's suspend entry, systemd-suspend ran, and the kernel froze and thawed the tasks (its freezer test, `pm_test`, both in the journal); with the lid open, the unlock brought the places back and the daily log recorded *unlock*. The guest can't wake itself (its RTC takes no alarm), so a real sleep with the clocks stopped, and the daily log's *resume*, are **new work** for the Air |
| 5 | Real Wi-Fi joins; the battery level and the low-battery warning are right | Quick Settings or the bar, at a known battery level; for Floe `flow-air-check` reports wl, the Wi-Fi device and connection, UPower's battery level and the thresholds Floe's running shell warns at | Simulated Wi-Fi and a mock battery only: **new work** |
| 6 | A Teams call with audio, microphone, camera and screen sharing | One real call; for Floe `flow-air-check` reports the camera's video device and a microphone in PipeWire | In the guest since 12 December 2026 (`tests/niri_call_smoke.py`): a call in the trial's Chromium `--app` web app, in a pinned side-by-side Group, to itself through WebRTC, with a virtual camera, a virtual microphone and a recorded sink. Chromium's prompt, camera frames, the microphone's level, the sound played out, the whole screen and a single window shared through the portal's dialog, and the share stopped three ways, all passed. Chromium's sharing bar no longer takes the keyboard focus from the call (the controller hands it back). Floe shows nothing while the camera, microphone or screen is in use (a follow-up). A real Teams sign-in and call, the FaceTime HD camera, the real microphone and speakers, and a headset need the Air |
| 7 | Figma opens a real file, its fonts show, and it is usable | The file, at a normal zoom and pan; for Floe `flow-air-check` reports whether Figma's font helper answers with every font file fontconfig lists | The font helper is shown in the guest since 13 December 2026 ([ADR-0022](ADR-0022-trial-apps.md), *Figma's fonts*): `services.flow.figmaFonts.enable`, on for the Air, runs nixpkgs' figma-agent with each login. Signed out of Figma, it answers with every font the guest has, a font added under `~/.local/share/fonts` included, and a fetch from figma.com's page in Figma's place, to the helper's URL, gets that list. Figma connecting to it (signed in, *Preferences → Permissions and helpers…*, *Connect*), the fonts in a real file, and the file being usable are **open** (F-014), for the Air |
| 8 | A second monitor, through the Air's own port, plugged in and out keeps the places | Before and after; for Floe `flow-air-check` reports Niri's outputs | A virtual output in the guest (F-011, partial) |
| 9 | A workday with no session-ending crash; a shell or app crash recovers with the places intact | The daily log | Guest only |

### 2. Schedule

1. **Floe build-up:** up to four weeks of work (proposed) to make Floe pass checks 1 to 9 on the machine. The rows
   marked *new work* above count against it. If it doesn't pass within the timebox, the log records which checks
   failed, and the decision rules below apply.
2. **The two weeks of use** (Omarchy's machine is open, *Before it starts*): alternate the systems, Monday to Wednesday on one and Thursday to Friday on the other,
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

**On Floe, Floe fills in the counts; the user adds the two judgments.** Floe records what it sees, as it happens, in
`~/.local/state/flow/trial/<date>.jsonl` (one file per local day, readable by the user only). `flow-trial-log today`
prints the day's line with Missed and Comfort empty; `flow-trial-log add --missed "no" --comfort 4` fills them in
(Missed starts with yes or no, then what, in a few words), and `--rearrangements`, `--lost` and `--crashes` correct
a count, which the line then shows beside what was recorded. `flow-trial-log export DIR` writes `DIR/log.md` with a
row per recorded day, keeping the rows of other systems already in it. The recording is on by default
(`services.flow.trialLog.enable`); nothing is added to the lock screen or Search. What is recorded, and nothing else:
place names (a place's apps' names, from their desktop entries), app desktop IDs, process IDs, signals and exit
statuses, times, and the build.
No window title, message, document or account name.

- **Build:** the booted NixOS generation (or the system's store hash when the running system is not a generation, as
  after `switch-to-configuration test`) and the Floe commit it was built from (`/etc/flow-revision`; *unknown* when
  the flake was built from a `path:` input, as in the test guest).
- **Rearrangements** count every change the user made by hand to a window of a pinned place or a Group's member,
  whether or not it was to get the place back (the table's meaning), so the count is at most too high; the line names
  each place, and `--rearrangements` corrects it. They come from Niri's event stream as the controller reads it: a new size, a move to another workspace, or the focused window
  moved to another column, and a resize with Flow's keys. Changes 3 s or less apart are one rearrangement (one drag,
  a key pressed several times). Not counted: Niri's reflow when a window opens or closes (1 s after), a change to
  every column at once (a display's mode or scale), and anything Flow does: its actions, Group settles, swipe
  landings and recovery, and any change within 1.5 s of an action Flow sent Niri. Limits: a change the user makes
  within those 1.5 s is counted as Flow's; an app that resizes its own window as a hand would counts, and so does a
  display's change on a workspace with a single column.
- **Lost places** are checked at each unlock (*unlock*, or *resume* when the machine slept while locked: a pinned
  place with a window at lock and none at unlock) and at each Niri session's first shell start, once automatic recovery
  has run (*log out* on the same boot, *restart* after a reboot): the pinned places whose apps were all in the saved
  session and have no window now. The line names them, and the moment, with *recovery off* or *recovery paused*
  when that is why.
- **Crashes:** the Niri session ending with a failure, or a session that never ended (power lost, a freeze, a forced
  power-off, seen at the next login); the shell (`flow-shell`) failing, and how long until its unit had it back; the
  controller exiting with an error inside the shell; and an app whose window closed when its process dumped core (the
  user's journal, `coredumpctl`), or that systemd-oomd stopped, with each place its process (for systemd-oomd, its unit)
  had windows in and, for a pinned place, whether it was back by the end of the next day: the place had that app's
  windows back to as many as when the latest of them closed, that one counted (a window of the app left there, or
  another app of the place, is not its return). A window in no place names none. A process that closes several windows
  as it crashes is one crash. A shell that fails as its session ends is the session's crash, not two. An app crash that
  dumps no core leaves no trace and isn't counted: one killed by SIGKILL, and one an app's own crash handler catches and
  ends without a core. Whether Firefox's and Chromium's crashes dump core on Floe is untested, so a browser crash may be
  missing: add it with `--crashes`.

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

- Floe's trial runs on an Intel MacBook Air of 2017 or earlier, and needs the user's time for two work weeks. Floe has
  never been installed on a real machine. On a 2013 to 2017 Air its Wi-Fi depends on a driver nixpkgs marks insecure.
  The work laptop, the M1, stays out of it.
- Omarchy has no trial machine yet, so the decision rules stay suspended until it has one.
- Freezing off-path work leaves research and packaging threads open; they can resume after the decision.
- Several bar checks are new work, not proof of existing features: touchpad landing, suspend, battery, Wi-Fi, calls,
  Figma. The four-week timebox is a guess at that work. The first real-hardware run will find problems the guest
  can't show, which is what the trial is for.
- The tablet (iPad Air 2) is out of scope. Its GPU desktop runs on Omarchy A, which is evidence for Omarchy on that
  device, not a test of Floe.
