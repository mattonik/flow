# ADR-0023: A sign while the camera, the microphone or the screen is in use

**Status:** Accepted, 12 December 2026: the user chose option B, step 0 to decide the camera, and building the first
step during the trial (*The user's decisions*, below). Proposed earlier that day. Step 0 chose camera option 2, and
the first step is built and passes in the guest (*Step 0 and the first step: what the guest showed*, below). It follows from
[ADR-0020](ADR-0020-floe-or-omarchy-trial.md)'s check 6 in the guest ([IMPLEMENTATION_STATUS](../IMPLEMENTATION_STATUS.md),
*ADR-0020's check 6 in the guest*). Option B amends [ADR-0014](ADR-0014-resting-chrome-by-device.md).
Mockups of the options, drawn over a screenshot of that call, are in `docs/screenshots/2026-12-12-in-use-sign-mockups`.

## Context

**What check 6 found.** During a call in the trial's Chromium web app, with the camera, the microphone and the screen
all in use, Floe showed nothing: neither the opened Island nor Quick settings
(`docs/screenshots/2026-12-12-check-6-call/05-island-while-sharing.png`, `06-quick-settings-while-sharing.png`).
Chromium's own signs are mostly gone too. A web app opened with `--app` has no tab strip, so the tab's red dot never
shows. The only sign left is Chromium's *"… is sharing your screen."* bar, and only while the screen is shared.

**What other systems do.** macOS puts a dot in the menu bar (green for the camera, orange for the microphone, purple
for screen recording), and Control Centre names the app. GNOME Shell puts icons in its top bar. Both have a bar that
is always there. Floe on a plain screen has none.

**ADR-0014's rule.** On a plain screen nothing of the shell rests over an app. What is over an app is there because the
user summoned it, or only for a moment, and then takes no clicks. A privacy sign that shows only once the Island is
opened tells the user nothing they didn't already think to ask. So a sign that stays on screen while a device is in use
would be an exception to the rule.

Two things already rest over apps on a plain screen:
- **A critical notification's banner** stays at the top centre, taking no clicks, until the Island or the
  notifications open (ADR-0014, *The user's choices*; ADR-0019's memory-pressure notice is one).
- **The home line** rests at the bottom centre, and takes clicks, whenever a touchscreen is plugged in (ADR-0014,
  *On every device*).

**The trial's machine.** The 13-inch Intel MacBook Air (ADR-0020) has a plain screen: no notch. So the plain-screen
case is the one the trial meets. If it is a 2013–2017 model, its camera is the FaceTime HD (facetimehd driver,
`services.flow.intelMac.camera`), with a green light beside it. On Apple's laptops of that time the light is thought
to be wired to the camera's power, so it should light under facetimehd too. That hasn't been checked on the Air. If it
does, the camera already has a sign of its own on the trial's machine, and the microphone and the screen have none.

**The trial's freeze.** ADR-0020 freezes work off the MVP path. Check 6's pass criterion is one real call, which
doesn't need this sign. Whether to build any of it during the trial is the user's call (*Open questions*).

## Detection

What check 6 showed in the ARM64 guest, with the fake devices of `tests/niri_call_smoke.py` (a v4l2loopback camera,
a null sink's monitor remapped as the microphone, a recorded null sink), is marked *seen*. The rest is from upstream
sources or unchecked, and says so.

### The screen: Niri's cast events

Niri 26.04 (the version Floe pins) reports casts on its **event stream**: `CastsChanged` (the whole list),
`CastStartedOrChanged` and `CastStopped` (`niri-ipc/src/lib.rs` at `v26.04`). The resident controller (ADR-0011)
already reads that stream; it only has to keep these events. Each cast has:
- `kind`: `PipeWire` (the portal's, *seen*) or `WlrScreencopy` (recorders such as wf-recorder, and
  xdg-desktop-portal-wlr). Niri reports a screencopy only when it tracks damage, so a single frame (grim, and Floe's own
  Screenshot backend) isn't a cast.
- `target`: `{"Output": {"name": …}}` for a whole screen, `{"Window": {"id": …}}` for one window, `{"Nothing": {}}`
  before it is set (*seen*: the output and window targets).
- `is_active`: whether it is streaming frames now. A cast that is just starting is not yet active (*seen*: smoke.log
  shows the first cast with `is_active: false` and no PipeWire node).
- `session_id`, `stream_id`, `pw_node_id`, and `pid` (the consumer's process, known only for screencopy).

So Floe can tell what is shared, and end a portal share with `niri msg action stop-cast --session-id N`, which ends the
page's track, the cast and Chromium's bar (*seen*). Upstream says screencopy casts can't be stopped through IPC.

**Chromium's picker** starts a portal session for its thumbnail before the one it shares with (*seen*: the smoke waits
for a single active cast). Whether the thumbnail's cast ever becomes active is unchecked: the one cast seen during the
picker was not yet active. If it does, it is capture too, and the sign shows during the picker. Either way the sign
follows `is_active`. The Island lists one row per target, not per session, and its Stop ends every session of that
target. Step 0 records what the thumbnail's cast does.

No PipeWire is needed for the screen.

### The microphone: PipeWire

An app that records has a **`Stream/Input/Audio` node** (*seen*: Chromium's, with `application.process.binary`
`chromium`, present from the call's start and gone at hang-up). It counts as the microphone when:
- **it is linked from an `Audio/Source` node.** A stream linked from an `Audio/Sink` (its monitor ports) records what
  is played, such as a screen recorder taking the system's sound. That isn't the microphone. (The smoke's fake
  microphone is a source remapped from a sink's monitor, so its own capture stream is linked from a sink and doesn't
  count by this rule.)
- **it names an app's process** in `application.process.binary`, and not PipeWire's own (`pipewire`,
  `pipewire-pulse`, `wireplumber`). This leaves out loopbacks PipeWire and WirePlumber make for themselves, such as a
  Bluetooth headset's `bluez_input`. Which binary a loopback names wasn't recorded during check 6. The first step saves
  dumps that show it.

A call that the user mutes in the app usually keeps its stream, since WebRTC disables the track, so the sign stays.
That matches macOS: the microphone is still open. Whether Teams mutes this way is unchecked.

### The camera: not in PipeWire today

Chromium opens `/dev/video*` itself through V4L2 (*seen*: Chromium held `/dev/video9`). WirePlumber lists the device
as a `Video/Source` node, but the node stays suspended through the call (*seen*). So PipeWire can't tell that the
camera is in use.

**Option 1: read which processes hold a video device open.** Every `/dev/video*` node is watched with inotify
(`IN_OPEN`, `IN_CLOSE`), and `/dev` too, for nodes that appear later (a USB camera plugged in). On each event `/proc/*/fd`
is read for links to the device, as the smoke's `holders()` does.
- *For:* any app, whatever its camera library. Nothing about the trial's Chromium changes.
- *Against:*
  - Opening isn't capturing. Chromium is thought to open each device for a moment to list its formats. A sign that
    flashes for that is noise. So a holder would count after holding the device for about 0.5 s, and the sign would
    leave 1 s after the last close. Neither number is measured.
  - Whether inotify reports opens of a device node on devtmpfs is unchecked. If it doesn't, a poll of `/proc` every
    2 s is the fallback, which is up to 2 s late. Its cost is one `readlink` per open file of every process, and
    Chromium alone has many. It isn't measured.
  - The holder may be a Chromium child process. Naming the app means walking up to a process Niri knows (below).
  - **A writer to the device counts too.** It can't be told from a reader: GStreamer's `v4l2sink` and Chromium's capture
    both open the device read-write. On a real machine a writer is rare (a virtual camera). But in the guest, the fake
    camera's feeder holds the device all run long, so under option 1 the guest shows the camera in use from the start
    of every run. The smoke can expect that, by the feeder's process ID. The reader can't leave it out without a
    test-only exception, and it won't leave out processes without a window either: a recorder without one is exactly
    what the sign is for.

**Option 2: Chromium's PipeWire camera.** Chromium's `WebRtcPipeWireCamera` feature asks the camera portal
(`org.freedesktop.portal.Camera`) for access and then reads the camera through PipeWire. The app then has a
`Stream/Input/Video` node linked from the camera's `Video/Source` node, which the microphone's PipeWire reader finds in
the same way. The link matters: Chromium's screen share is a `Stream/Input/Video` node from `chromium` too (*seen*),
linked from Niri's `Stream/Output/Video` node instead, and it isn't the camera. PipeWire holds the device, and the reader leaves PipeWire's own processes out, as for the microphone.
- *For:*
  - The microphone and the camera come from one source.
  - The camera node's state says whether frames flow, not just whether a file is open. No polling.
  - In the guest the feeder is no longer a problem. It writes to the loopback, but it isn't a PipeWire stream.
- *Against:*
  - It changes the trial's Chromium flags (ADR-0022), after check 6 passed without the change.
  - The camera portal asks once, with its own dialog: xdg-desktop-portal's upstream `camera.c` makes no exception for an
    unsandboxed app. The answer is stored under the empty app ID, which covers every unsandboxed app. The guest's portal
    version wasn't checked.
  - The feature's name in Chromium 157 is from reports, not from Chromium's source.
  - It only covers apps that use PipeWire for the camera. Firefox has its own setting for it, and other apps read V4L2
    directly.
  - **The FaceTime HD camera** has to be tried with it on the Air: its formats, its frame rate, and whether PipeWire
    releases it at hang-up.

**The guest can try option 2 now.** WirePlumber already lists the loopback camera as a `Video/Source` (*seen*). Upstream
registers the camera portal only when an Access backend is configured, and Floe routes one (`modules/flow.nix`
asserts it). So the whole chain, from the portal through PipeWire to Chromium, can run in the guest. Only the FaceTime
HD's own behaviour needs the Air.

**Recommended:** try option 2 in the guest first (the first step's step 0). If it works there, use option 2 alone,
and try it on the Air. If it fails, use option 1 alone, and the smoke expects the feeder. Not both: with option 1 on
beside option 2, the guest's feeder counts again. Whether to add option 1 later for apps that read V4L2 themselves is a
question for after the trial.

### Naming the app

Each entry carries a process ID: the stream's `application.process.id`, the device's holder, or a screencopy cast's
`pid`. Walking up the parent processes to one that Niri knows as a window's (`niri msg -j windows` has each window's
`pid`) gives the app and its windows, and Floe's app names (`spaces.app_name`).

A limit: the trial's three web apps (Teams, ChatGPT and Messages) are one Chromium browser process with one profile
(ADR-0022). Their capture stream and camera belong to that process. So Floe can say *Chromium*, or name the place that
holds those windows, but not which of the three is in the call. A portal cast has no `pid`, so the screen's row says what
is shared, not who shares it. A window share's target names the window that is shared, not the one sharing it.

### Where the reader runs

In the resident controller, which already reads Niri's event stream and knows its windows:
- **The screen** from the cast events it receives.
- **The microphone** (and the camera, under option 2) from PipeWire.
- **The camera** under option 1 from the inotify watch and `/proc`.

It pushes `{"in_use": {"camera": [...], "microphone": [...], "screen": [...]}}` to watching clients when that changes,
as it pushes `{"unread": ...}`. A new module, `session/in_use.py`, holds the pure functions (streams from `pw-dump`
objects, the casts' rows, holders from a `/proc`-like folder, process to window), so unit tests can feed them saved
data.

How the controller reads PipeWire is a trade-off:
- **`pw-dump --monitor`** is a second client watching the whole PipeWire graph. The shell already has a connection
  (Quickshell's PipeWire service, for the Sound and Microphone rows). During a call PipeWire's nodes change often
  (latency, volume), and every change is printed as JSON and parsed. The first step measures what that costs on CPU.
  The Air is an older dual-core.
- **The shell** could find the streams through its own connection (`Pipewire.nodes`, `PwNodeLinkTracker`) and send them
  to the controller. That means no new process. But the logic is split between QML and Python, and the QML half can
  only be tested in the guest.

Recommended: `pw-dump --monitor` in the controller, unless the first step measures it as too costly.

## Where the sign shows

Four options. They aren't exclusive. Each needs the reader above, and each shows the details in the opened Island
(below). The mockups (`b-capsule.png`, `b-dot.png`, `c-pill.png`, and `zoomed-top-centre.png` with the top centre of
each at three times the size) are drawn over the guest's call while it shares the screen. They are pictures, not the
shell.

| | What rests on screen while a device is in use | Exception to ADR-0014 | How much of the app it covers | Takes clicks | Seen without opening anything |
|---|---|---|---|---|---|
| **A** | Nothing | None | Nothing | – | No |
| **B** | A small capsule of glyphs at the top centre | Yes, a narrow one | About 18 × 28–64 px | No | Yes |
| **B, dot** | One 8 px dot at the top centre | Yes, a narrow one | About 10 × 10 px | No | Yes, but not what is in use |
| **C** | The clock pill, turned on by the shell, with the glyphs | Yes, and it takes clicks | About 22 × 104 px | Yes | Yes |
| **D** | A border on a window that is shared | None | The border's width, by shrinking the window | – | Only for a shared window |

**A. Only in the opened Island and Quick settings.** No exception. The Island's top row shows the glyphs, and
Quick settings' Microphone row says *In use by Chromium*.
- *Cost:* it isn't a privacy sign. The user learns that the microphone is open only by opening the Island. That is
  check 6's finding, with one more place to look.

**B. A resting capsule that takes no clicks** (recommended). While anything is in use, a small capsule rests at the
top centre of each plain screen, 3 px below the top edge, on Niri's overlay layer. It has one glyph per kind in use
(camera, microphone, screen), each in its own colour from Floe's theme (ADR-0008; the mockups use macOS's green, orange
and purple). Its input region is empty, so a click on it goes to the app below. It hides while the Island is open,
which shows the same in its top row (Quick settings, search and the Island's panels open with the Island). A
notification's banner hangs below it, not over it. Desk, Overview and the switcher are drawn over everything mapped
before them, as they already carry their own home line, so they draw the glyphs in their own top row while a device is
in use.
- *Why the top centre:* it is where the Island opens. A user who wonders what the capsule means pushes the pointer
  up, or presses Super+B, and the Island opens right there and says it.
- *Why glyphs, not a dot:* a dot that differs only by colour can't be told apart by everyone, and a single dot doesn't
  say which device is in use. The dot variant (one 8 px dot in the colour of the most sensitive kind in use: screen,
  then camera, then microphone) covers less and says less.
- *Cost:*
  - It is the first thing of the shell that rests over an app on a plain screen without a touchscreen, for as long as a
    call lasts. It covers about 18 × 64 px of the app's top centre with all three in use: in the mockup, most of the
    middle web app's title. It shows over a fullscreen app too.
  - The pixels under it can't be seen, though they can still be clicked. ADR-0014 dropped the fading bands for their
    input region. This one is empty and never changes, so Niri's focus is never moved off it.
  - It shows in a shared screen. Niri's layer rule `block-out-from "screencast"` would hide it from casts, but it draws
    a black rectangle in its place, which is worse for the people watching.
  - ADR-0014's rule gets one more exception.

**C. The clock pill comes on while a device is in use.** The pill already exists (ADR-0014, off by default). While a
device is in use it would show on the main screen even when set to *Off*, with the glyphs beside the time. It works as
the pill does: a click opens the Island.
- *Cost:* it takes clicks over the app. A 22 px tall pill 4 px below the top edge, over a tab strip, for the length
  of a call, is the overlap F-012 found and ADR-0014 removed. It also mixes the clock, which the user chose to turn
  off, with a privacy sign.

**D. A border on a shared window.** Niri's window rules can match `is-window-cast-target=true` (since Niri 25.02, from
its documentation; not tried in the guest).
- *Cost:*
  - Floe has no gaps between windows (`gaps 0`). Niri's border is inside the window's space and shrinks the window:
    a 2 px border on a shared window in a Group resizes it as the share starts and again as it ends.
  - Floe's focus ring is drawn only around the focused window, so a ring rule shows nothing on a shared window that
    isn't focused.
  - It covers only window shares: not a whole screen, the camera or the microphone.
- Not recommended.

**On a notched MacBook** (ADR-0014's band) the glyphs go in the band, right of the camera, before the clock, as macOS
does it. They take no space from apps there, so no exception is needed. **A tablet's** planned thin status margin is
the same. Neither is the trial's machine.

**In the opened Island (every option).** The top row shows the glyphs left of the clock. A press on them opens a small
panel below the Island, like the others. It has one row per device: *Microphone: Chromium (Teams · ChatGPT ·
Messages)*, *Screen: whole screen* or *Screen: window "…"*, with **Stop sharing** for a portal share (Niri's
`stop-cast`). There is no Stop for the camera or the microphone: Floe can't safely take a device back from an app, and
muting the microphone is already Quick settings' job.

## Decision

- **Where:** option B, the resting capsule that takes no clicks. The details and Stop sharing go in the opened Island.
- **ADR-0014, amended:** "Nothing of the shell rests over an app, except: a critical notification's banner, until the
  Island or the notifications open; the home line, with a touchscreen; and the in-use capsule, while an app uses the
  camera, the microphone or the screen. The banner and the capsule take no clicks."
- **Detection:** the screen from Niri's cast events, the microphone from PipeWire, and the camera by option 2 alone
  if the guest shows it works, else by option 1 alone.
- **Reader:** the resident controller, pushing `{"in_use": ...}`.

## A first step, in the guest

It can be built and tested without the Air, with `tests/niri_call_smoke.py`'s fake devices and
`tests/niri_bluetooth_smoke.py`'s emulated headset. It assumes option B. If the user picks another, only the shell's
part changes.

**Step 0, before building anything.** Run the call smoke once with `--enable-features=WebRtcPipeWireCamera` added to
its Chromium. Record:
- whether the camera portal asks, and where;
- whether frames arrive;
- whether a `Stream/Input/Video` node links from the loopback's `Video/Source`;
- whether the camera is released at hang-up;
- whether the picker's thumbnail cast becomes active.

Save `pw-dump` output at five moments: before the call, in the call, while the smoke's `parec` records the speakers'
monitor (its `sound` check), during a screen share, and after hang-up. Separately, with `tests/niri_bluetooth_smoke.py`'s
emulated headset connected (its own run, with its own preconditions), save one more, and note whether the headset's
`bluez_input` loopback has a capture stream linked from an `Audio/Source`. These are the unit tests' data. Step 0
decides between camera options 1 and 2 for the rest.

**What it builds.**
1. `session/in_use.py`: the pure functions, and the watchers: `pw-dump --monitor`, and under option 1 inotify on the
   video devices, with a 2 s `/proc` poll if inotify proves silent.
2. The controller keeps Niri's cast events and pushes `{"in_use": ...}`.
3. The shell: the capsule (`flow-in-use`, overlay layer, empty input region, top centre of each plain screen, hidden
   while the Island is open, the banner below it), the glyphs in the Island's top row, and a test hook `in_use()` that
   returns what the shell has and where the capsule is. The Island's panel and Stop sharing can wait for the next step.

**Unit tests** (`tests/test_in_use.py`) on step 0's saved dumps and on Niri cast events:
- Chromium's capture stream counts.
- `parec`'s stream from the speakers' monitor doesn't: the only stream in the guest that only the source-link rule
  leaves out, since it names an app.
- The remap source's own stream doesn't.
- Under option 2, Chromium's camera stream counts as the camera, and its screen-share stream, linked from Niri's node,
  doesn't.
- The headset's loopback doesn't, if step 0 found it linked from a source; otherwise this row waits for a real
  headset's dump from the Air.
- An inactive cast doesn't count, and two sessions of one target are one row.
- A process with a window above it is named by that window's app.

**Smoke checks.** The positive checks (*Allow*, *Sharing*, *Camera off*) fail with a reader or a shell that shows
nothing. The negative ones (*Before the call*, *Stopping*, *Hang-up*) would pass with one, so they count only because a
positive check in the same run passes. Under option 1 the camera's holders are compared with the run's feeder, by its
process ID, since the feeder holds the device all run long.
- **Before the call:** no microphone and no screen in use. Under option 2, no camera either and no capsule. Under
  option 1, the camera's only holder is the feeder, and the capsule shows only the camera's glyph.
- **Allow:** the microphone is in use and the camera is in use by Chromium (under option 1, by the feeder and
  Chromium), both named Chromium, and the capsule shows their glyphs.
- **A click at the capsule's centre** goes to the window below it (ADR-0014's `edges` method).
- **Desk open:** Desk's top row has the glyphs.
- **Sharing:** the screen's glyph is there once a cast is active, with the output as the target. For a window share
  the target is the window's ID.
- **Camera off:** the page stops its camera track (a button the step adds to `tests/call/index.html`) and shares the
  screen again. The screen's glyph is there, and the camera's is gone (under option 1, only the feeder holds it).
  This fails a reader that takes Chromium's screen stream for the camera.
- **Stopping, each of the three ways:** the screen's glyph goes, and the microphone stays.
- **The Island open:** the capsule is hidden, and the Island's top row has the glyphs.
- **Hang-up:** within 2 s nothing is in use (under option 1, only the feeder), and the capsule goes (under option 1,
  back to the camera's glyph alone).

**Measurements**, logged but not pass or fail:
- whether the camera shows before *Allow* (the prompt's preview holds it);
- the delay from the stream or the device's open to the capsule's first frame;
- the CPU time of `pw-dump --monitor` and the controller over the call;
- under option 1, whether Chromium's device listing flashes the sign with the hold time at 0.

**Neutralised**, each expected to fail the named check first (the smoke stops at its first failure):
- **The source-only link rule removed:** the unit test on `parec`'s stream fails.
- **The `is_active` test removed:** the unit test on an inactive cast fails.
- **Under option 2, the camera rule not checking its link:** the unit test on Chromium's screen-share stream fails, and
  in the smoke *Camera off*.
- **The capsule given an input region:** *a click* fails.
- **The capsule not hidden while the Island is open:** *the Island open* fails.
- **The controller not pushing `in_use`:** under option 2 *Allow* fails; under option 1 *Before the call*, which expects
  the feeder.
- **Under option 1, the inotify watch removed with no poll:** *Before the call* fails, since the feeder opens the
  device after the controller has started.
- **The binary filter removed:** proven in the guest only if step 0 found the headset's loopback linked from a source
  (the unit test on it then fails). The guest's other loopback, the remap source's, is left out by the link rule as
  well, so it can't show this. Otherwise the proof waits for a real headset on the Air.

**Not covered by the guest:**
- the FaceTime HD camera, its light, and option 2 with it;
- a real headset, and perhaps the binary filter (above);
- a real Teams call;
- the Air's CPU.

## Consequences

- With B, a plain screen is no longer empty at rest during a call. It shows a capsule of about 18 × 64 px at the top
  centre, over the app, for as long as a device is in use. It takes no clicks.
- The user sees that the microphone, the camera or the screen is in use without opening anything. The opened Island
  says which app has it, and stops a portal share.
- The controller keeps Niri's cast events, and runs one more long-lived process (`pw-dump --monitor`). Under option 1 it
  also watches the video devices.
- For the trial's web apps, the sign can name Chromium and its windows, not which web app is in the call.
- Not seen:
  - an app that reads the screen without the portal or screencopy damage tracking;
  - a camera opened without V4L2 or PipeWire.
- Under option 1, a virtual camera's feeder shows as using the camera.

## The user's decisions (12 December 2026)

Each of the three open questions was answered with its recommended option:
1. **Where:** "B: capsule at top". The capsule rests at the top centre and takes no clicks, and it amends ADR-0014.
2. **The camera:** "Let step 0 decide". Step 0 in the guest chooses between option 2 alone and option 1 alone.
3. **When:** "During the Air trial". The first step is on the trial's path, by the user's choice, despite ADR-0020's
   freeze.

## Step 0 and the first step: what the guest showed (12 December 2026)

**Step 0 chose option 2.** The call smoke ran with Chromium's `WebRtcPipeWireCamera` and passed every check:
- **The camera portal asks once**, before Chromium's own prompt: xdg-desktop-portal-gtk's *Allow Apps to Use the
  Camera?*, with *Deny Access* and *Grant Access*, a floating window of its own that takes the focus
  (`docs/screenshots/2026-12-12-in-use-sign/01-camera-portal.png`). The answer is stored in the permission store
  (`devices`, `camera`) for the empty app ID, so it covers every unsandboxed app. The smoke refuses to start with an
  answer stored and removes the one it gave.
- **Frames arrive** at 640×480 with the bars in order. Chromium names the camera *Floe-test-camera (V4L2)*.
- **PipeWire holds the device**, and feeds a `Stream/Input/Video` node of Chromium's linked from the loopback's
  `Video/Source`. At hang-up the stream goes and the device is closed.
- **A guest-only step:** v4l2loopback with `exclusive_caps=1` offers capture only once its feeder writes, and
  WirePlumber had probed it before that, so it made no `Video/Source`. The smoke restarts WirePlumber after the
  feeder starts. A real camera offers capture from the start.

**The process is on the client, not always on the node.** pw-record's stream and Chromium's camera stream name no
process on their node; their client (`client.id`) does. The reader reads the client first. Chromium's camera and
microphone streams come from two of its processes, both under the browser process that owns the windows.

**The headset's loopback proves the binary filter.** With `tests/niri_bluetooth_smoke.py`'s emulated headset,
WirePlumber makes `bluez_output.…`, a `Stream/Input/Audio` linked from the headset's `bluez_input` source, whose client
is `wireplumber`. Only the binary filter leaves it out, and the unit test on it fails without the filter. pw-record
recording from the headset counts.

**The picker's thumbnail.** Niri casts the output, active, as soon as Chromium's picker shows it, so the screen's glyph
shows while the picker is open, before *Share*. Niri also announces a cast as not yet active, for a moment, before its
stream runs: it doesn't count.

**The microphone before *Allow*.** In the V4L2 run Chromium had its capture stream open while it asked (its prompt's
level meter), so the sign shows the microphone during the prompt. In the PipeWire-camera run the stream wasn't open at
the same moment, behind the portal's dialog. The smoke checks *before the call* before the apps start.

**Naming, as seen.** Chromium's streams carry nothing that names the web app or the tab. All three web apps share one
browser process, so the sign names all three: in the guest, by their app IDs (the run's entries aren't installed). With
the trial's entries installed, it reads *Teams · ChatGPT · Messages*.

**What was built** (branch `claude/in-use-sign`):
- `session/in_use.py`: the PipeWire graph from `pw-dump --monitor`, the rules for the microphone and the camera, Niri's
  casts, and naming by process ancestry.
- The resident controller runs `pw-dump --monitor` (started again if it ends), keeps Niri's cast events, and pushes
  `{"in_use": …}` when the result changes, and to a client that starts watching.
- The shell: the capsule on each plain screen (`flow-in-use`, overlay, no input region, 3 px down, 18 px tall, 32 px
  wide with one glyph and 16 more for each further one). It hides where something else shows the glyphs: the Island
  open on that screen, Desk or Overview on the screen they open on (Niri's focused output), the clock pill while it
  shows, and a notched screen's band. A banner or panel hangs below the capsule while it shows. The Island's panel
  with Stop sharing waits for the next step.
- The reader reads each of `pw-dump`'s arrays from its `[` line to its `]` line. Every array after the first is a
  change, so one that doesn't parse, is cut off or passes 64 MiB leaves the graph wrong: the controller logs and
  counts it (`pipewire_dropped` in its stats) and ends `pw-dump`. When `pw-dump` ends, for that or any reason, the
  controller logs it and shows nothing in use until it has read the whole graph again, from a new `pw-dump` 5 s
  later (doubling to 60 s while it keeps ending).
- The microphone's source may be an `Audio/Source` subclass (a noise filter's `Audio/Source/Virtual`) or an
  `Audio/Duplex` interface. A filter that records from the microphone all along (EasyEffects) then counts, all along.
  A duplex interface has its capture and its monitor on one node, so recording what it plays counts too.
- The trial's Chromium has `--enable-features=WaylandWindowDecorations,WebRtcPipeWireCamera` in its wrapper
  (`commandLineArgs`), so every launch has it. Chromium runs one process per profile, and the first launch's flags
  hold for all its windows: a flag on the web apps' entries alone would be lost whenever the browser's own entry
  started Chromium first. It names the wrapper's own feature too, since it comes after the wrapper's
  `--enable-features` (with `NIXOS_OZONE_WL`). In the guest the browser's command line carries both, and the camera
  arrives through PipeWire, so the later one holds; whether Chromium merges them or keeps the last isn't known, and
  naming both makes it not matter. The first call after this change asks the camera portal once.

**The smoke's checks**, all 61 passing (`smoke.log` there): the installed Chromium's wrapper has the flag and the
browser's own entry runs that wrapper; nothing in use before the apps start; the camera and the
microphone after *Allow*, both Chromium's with the call's window among theirs, in one capsule 3 px from the top; a
click at the capsule's centre focuses the window below it and opens nothing; the Island open on the screen shows the
glyphs and hides the capsule, which comes back when it closes; Desk's and Overview's top rows show the glyphs, with no
capsule; the clock pill set on carries them and the capsule goes, and with the switcher open (the pill hidden) the
capsule shows; a simulated notched screen's band carries them, with no capsule; a notification's banner hangs 27 px from the top, below the capsule; with a second display plugged in, each has
the capsule, and Desk open on the call's display hides it there only; the screen's glyph while the screen or a window is shared, gone when each of the three ways stops it; with the camera
turned off by the page, the microphone alone, and with the screen shared again, the screen and not the camera; nothing
after hang-up. Each state was there at the smoke's first look, within the 2 s it allows. So the delay from a stream
to the capsule wasn't measured more finely than that: the steps before each look took longer.

**Measured:** from *Allow* to hang-up (60.2 s), the smoke's controller used 0.18 s of CPU and `pw-dump --monitor` 0.03 s.
That is the guest's, not the Air's, but it leaves no case for moving the reader into the shell.

**Neutralised**, in the guest on a copy of the installed shell, each failing at its own check: the capsule given an
input region (*a click on the capsule*), not hidden while the Island is open (*the Island open*), the shell
ignoring `{"in_use": …}` (*in the call*), hidden whenever the clock pill is on rather than while it shows (*the
switcher open*), not hidden under Desk and Overview (*Desk*), hidden under Desk on every display rather than Desk's
own (*Desk open on Virtual-1 hides the capsule there only*), and not hidden on a notched screen (*the band*).

In the unit tests, 40 changes to `in_use.py` and the controller each fail a test (`unit-mutants.py` makes them,
`unit-mutants.log` shows the tests that failed): among them the source-link rule, source subclasses and duplex
interfaces, the stream's class, the binary filter, the client's process and the node's, `is_active`, one row per target, a removed object, a character
split across reads, a cut or endless array and an endless line, reading again after one is lost, its log and count,
naming by ancestry and by the first session with windows, every push and
its dedupe, the reset when `pw-dump` or Niri's stream ends, the log when `pw-dump` ends, its restart and the backoff's
reset.

**Known gaps:**
- **A notched screen in fullscreen shows no sign.** The band is on Niri's top layer, which a fullscreen window covers
  (ADR-0014), and the capsule stays off where there is a band. The trial's Air has no notch.
- **Desk or Overview on another display** than Niri's focused output would leave the capsule hidden on the focused
  one. They open on the focused output. The smoke checks that Desk on one display leaves the capsule on the other.
- **The microphone's glyph at 12 px** reads as a drop more than a microphone (`zoomed-capsule`).
- **Firefox's camera shows no sign.** Firefox reads the camera through V4L2 unless its
  `media.webrtc.camera.allow-pipewire` setting is on, and Flow doesn't set it. Its microphone and its screen shares
  show. The trial's calls are in Chromium.

**Still not covered:** the FaceTime HD camera through PipeWire and the portal on the Air; a real headset; a real Teams
call; the Air's CPU.
