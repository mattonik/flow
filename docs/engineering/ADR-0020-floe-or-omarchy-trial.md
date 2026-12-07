# ADR-0020: Keep building Floe, or move to another desktop: a timed trial decides

**Status:** Proposed, 7 December 2026. The user asked whether to drop Floe for one of the researched systems or keep
building a simple MVP. This records the recommendation and the trial that decides it. The numbers marked *proposed*
are the user's to change before the trial starts.

## Context

**The workflow.** macOS Spaces: swipe between a full-screen Figma place, a full-screen browser place, and one place
holding several smaller apps, such as Teams, Messages and ChatGPT
([desktop options](DESKTOP_OPTIONS_WORKFLOW_REVIEW_2026-12.md)). No constant window management, and not every app
tiled onto one screen. Touch is a later goal.

**What the research found.** None of the December notes tested an alternative by hand; they compare documentation.
- SimplyLuma calls itself alpha.
- Sinty's latest OS image is an x86_64 nightly of 2026-07-26, and its ARM image release does not exist
  ([Sinty review](SINTY_SINGULARITY_REVIEW_2026-12.md)).
- Neither shows a Spaces workflow better than the others'. So neither is a daily-driver candidate now.
- **Omarchy** (Arch, Hyprland, Quickshell) is the one established alternative:
  - Its [Mac support](https://omarchy.org/manual/mac-support/) lists M1 to M3 MacBooks; M4 and newer are not yet
    supported.
  - Omarchy A, a derivative, already runs on the iPad Air 2.
  - Hyprland's workspaces with touchpad swipes should cover most of the workflow: one full-screen app per workspace,
    and a workspace of three tiled apps. That is from its documentation, not tested here.

**What Floe has.** The [implementation status](../IMPLEMENTATION_STATUS.md) records:
- Groups of two to four apps, resized by keys and drag.
- Pinned places that come back after a real reboot (for a stacked Group).
- A lock screen, Search, Quick Settings and the Overview.

F-003, F-007, F-012 and F-018 pass. All of it ran in the UTM guest only.

**What Floe has never shown** (*What needs bare metal* in the status):
- A boot on a real machine.
- Real Wi-Fi, battery, suspend and resume.
- Side-by-side Groups after a real reboot.
- Touch.

The [README](../../README.md) still says "foundation only, not a working MVP", and the reason is that missing evidence,
not missing features.

**What only Floe would give:**
- Groups as named places that are restored as one.
- Recovery when apps close.
- A touch-first shell for the tablet later.

If those don't matter day to day, Omarchy already does the job.

## Decision (proposed)

Keep Floe for now, narrowed to one MVP, and settle the question with a timed trial against Omarchy on one real
machine. Don't move to SimplyLuma or Sinty.

Until the trial ends, freeze work off the MVP path:
- the Niri patches;
- Helium and other browser packaging;
- DisplayLink;
- the iOS app idea;
- new research notes.

Fixes needed to pass the MVP bar are on the path.

## The trial

### 0. Before it starts

1. **The machine.** One laptop that runs both Floe and Omarchy natively.
   - The spec lists the M4 Pro MacBook as "not an immediate replacement target" (§17.1), and Omarchy doesn't support
     M4 Macs yet.
   - So the machine is an M1 to M3 MacBook on Asahi Linux, or an x86-64 laptop (the spec's first daily-driver class).
   - Record its model, memory, Asahi or kernel version, and GPU driver.
2. **The apps.** Name each app and how it runs on Linux.
   - Teams and ChatGPT have no native Linux apps, so they run as web apps.
   - If "Messages" means Apple's Messages, it doesn't exist on Linux under either system. Choose its stand-in, or
     record it as a loss that no Linux desktop fixes.
   - Figma runs in Chromium, per the [browser research](BROWSER_RESEARCH_2026-12.md).
3. **A fallback.** Keep a second boot entry or a fallback session, and the work data off the trial install.

### 1. Omarchy baseline: five workdays (proposed)

Set up the three places with Omarchy's own features:
- Workspace 1: Figma full screen.
- Workspace 2: the browser full screen.
- Workspace 3: the three communication apps tiled or floating.

Use them for real work. Meanwhile, Floe's MVP work happens on the same machine's second install, or in the guest.

### 2. Floe MVP: timebox of four weeks of work (proposed)

Floe reaches the bar below on the trial machine within the timebox, or the trial records that it didn't.

**The MVP bar.** Floe meets it when every line holds on the trial machine:

| # | Check | How it's shown |
|---|---|---|
| 1 | Installs from this repo's flake and boots to Flow's session, with a fallback session | The install log and `readlink /run/current-system` |
| 2 | The three places exist: Figma pinned 1, the browser pinned 2, a Group of the three communication apps pinned 3 | A screenshot of each |
| 3 | Moving between them by touchpad swipe and by Super+1 to 3, with no window management | A count of manual rearrangements per day (target 0) |
| 4 | Lock and unlock, lid-close suspend and resume, and a reboot each bring all three places back, the Group in its layout and sizes | The places before and after each, for both a stacked and a side-by-side Group |
| 5 | Real Wi-Fi joins and roams; the battery level and low-battery warning are right | Quick Settings screenshots, and the battery at a known level |
| 6 | A Teams call with audio, microphone and screen sharing through the portal | One real call |
| 7 | A workday with no session-ending crash; a shell or app crash recovers with the places intact | The daily log |

Then five workdays (proposed) on Floe with the same daily log as Omarchy.

### The daily log, for both

One line per day, kept in `docs/screenshots/<date>-direction-trial/log.md`, with nothing private in it: no message
content, documents or account names.

| Field | Meaning |
|---|---|
| Date, system, build | Omarchy version, or Floe's generation |
| Rearrangements | Times a window had to be moved or resized by hand to get a place back |
| Lost places | A place that didn't come back after lock, suspend or reboot |
| Crashes | The session, shell or app that crashed, and what came back |
| Missed | Things the other system did that this one didn't, in the user's words |
| Comfort | 1 to 5: did the day's work flow |

### Decision rules

- **Keep Floe** if it passes the MVP bar within the timebox, and its week's *Missed* column for Omarchy names at least
  one of Floe's distinct parts (Groups restored as one, recovery, the shell) that mattered on more than one day.
  Phase 2 of the spec (daily-driver baseline) then starts from that machine.
- **Move to Omarchy** if Floe misses the bar within the timebox, or if the Omarchy week's *Missed* column names none of
  Floe's distinct parts. Floe's code stays in the repository. Its parts that don't depend on Niri could be offered to
  Omarchy as Quickshell modules or Hyprland scripts: for example the lock screen and the Island's rows. This
  ADR would then record what is kept.
- **Hold the decision** if both pass and neither week misses anything from the other. Use Omarchy daily, keep Floe as
  a research project, and revisit when touch hardware arrives (spec Phase 3).

SimplyLuma and Sinty come back into the comparison only if one publishes an image for the trial machine and its
workspace behaviour matches the workflow in a hands-on test.

## Consequences

- The trial needs a real laptop that Asahi or x86-64 Linux supports, and the user's time for two work weeks. Until the
  machine is named, nothing here can start.
- Freezing off-path work leaves PR-sized research and packaging threads open. They can resume after the decision.
- Every MVP check is on real hardware, which the project has never had. The first run will find problems the guest
  can't show. That is what the trial is for.
- The tablet (iPad Air 2) is out of scope. Its GPU desktop runs on Omarchy A, which is evidence for Omarchy on that
  device, not a test of Floe.
