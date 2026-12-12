# ADR-0023: A sign while the camera, the microphone or the screen is in use

**Status:** Proposed, 12 December 2026. A draft for the user to decide: where the sign shows (*Where the sign shows*,
options A to D) and how the camera is found (*The camera*, options 1 and 2). Nothing is built. It follows from
[ADR-0020](ADR-0020-floe-or-omarchy-trial.md)'s check 6 in the guest ([IMPLEMENTATION_STATUS](../IMPLEMENTATION_STATUS.md),
*ADR-0020's check 6 in the guest*), and the option recommended here amends
[ADR-0014](ADR-0014-resting-chrome-by-device.md).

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
opened tells the user nothing they didn't already think to ask. A sign that stays on screen while a device is in use
is an exception to the rule.

There is one exception already: a **critical notification's banner** stays on screen, taking no clicks, until the
Island or the notifications open (ADR-0014, *The user's choices*, and ADR-0019's memory-pressure notice).

**The trial's machine.** The 13-inch Intel MacBook Air (ADR-0020) has a plain screen: no notch. So the plain-screen
case is the one the trial meets. Its FaceTime HD camera has a green light beside it. On Apple's laptops of that time
the light is thought to be wired to the camera's power, so it should light under the facetimehd driver too. That
hasn't been checked on the Air. If it does, the camera already has a sign of its own on the trial's machine, and the
microphone and the screen are the ones with none.

**The trial's freeze.** ADR-0020 freezes work off the MVP path. Check 6's pass criterion is one real call, which
doesn't need this sign. So whether to build it during the trial is the user's call as well. The first step below is
small enough to fit either way.

## Detection

Checked in the ARM64 guest during check 6, with the fake devices of `tests/niri_call_smoke.py`: a v4l2loopback camera,
a PipeWire null sink's monitor remapped as the microphone, and a recorded null sink.

### The microphone: PipeWire

An app that records has a **`Stream/Input/Audio` node linked from a source** (an `Audio/Source` node). Chromium's
capture stream appears there as the call starts, and leaves at hang-up.

Not every such stream is an app:
- **Loopbacks** that PipeWire or WirePlumber make for themselves (the Bluetooth headset's `bluez_input`, a remapped
  source) are streams too. An app's stream names its process in `application.process.binary`. Count only streams that
  name one, and not PipeWire's own processes (`pipewire`, `pipewire-pulse`, `wireplumber`), nor the shell itself
  (`quickshell`), in case it ever meters a level.
- **A stream linked from a sink's monitor** records what is played, not the microphone (a screen recorder taking the
  system's sound). It doesn't count as the microphone.

Whether `module-remap-source`'s own capture stream (the smoke's fake microphone is one) names a binary was not checked.
The first step settles it: before the call, nothing may count.

A call that the user mutes in the app usually keeps its stream (WebRTC disables the track), so the sign stays. That
matches macOS: the microphone is still open.

### The screen: Niri's cast

While Niri casts to an app it has a **`Stream/Output/Video` node named `niri`**, which exists only while it casts.
`niri msg -j casts` lists the same casts, each with its `kind` (`PipeWire` for the portal's), its `session_id`, its
`pw_node_id` and its `target`: `{"Output": …}` for a whole screen, `{"Window": {"id": …}}` for one window. The smoke
reads all of these. So Floe can tell what is shared, and end it with
`niri msg action stop-cast --session-id N`, which the smoke showed ends the page's track, the cast and Chromium's bar.

Not seen this way: apps that copy the screen with `wlr-screencopy` instead of the portal (grim, wf-recorder). Floe's
own Screenshot backend uses grim for a single frame, which isn't sharing. Whether Niri's event stream reports casts
wasn't checked; the PipeWire node is seen either way, and `niri msg -j casts` is asked when it comes or goes.

### The camera: not in PipeWire today

Chromium opens `/dev/video*` itself through V4L2. WirePlumber lists the device as a `Video/Source` node, but the node
stays suspended through the call. So PipeWire can't tell that the camera is in use.

**Option 1: read which processes hold a video device open.** Each `/dev/video*` that is a capture device is watched
with inotify (`IN_OPEN`, `IN_CLOSE`), and on each event `/proc/*/fd` is read for links to it, as the smoke's
`holders()` already does.
- *For:* any app, whatever its camera library. Nothing about the trial's Chromium changes, and check 6 already passed
  with it as it is.
- *Against:*
  - Whether inotify reports opens of a device node on devtmpfs here is unchecked. A 2-second poll of `/proc` is the
    fallback: a few hundred processes, so a few milliseconds each time, and up to 2 seconds late.
  - Opening isn't capturing. Chromium opens each device for a moment to list its formats (at the prompt, at
    `enumerateDevices`). A sign that flashes for that is noise. So a holder counts after it has held the device for
    about 0.5 s, and the sign leaves 1 s after the last close. The first step measures what Chromium does.
  - The holder is a Chromium utility process, so naming the app means walking up to a process Niri knows (below).
  - A sandboxed app's `/proc` entries should be readable (same user), but no Flatpak was tried.
  - The smoke's fake camera has a feeder (GStreamer's `v4l2sink`) that holds the device all run long. It must not
    count as an app using the camera. A writer to a loopback device might be told apart by its open mode
    (`/proc/PID/fdinfo`'s flags), or the smoke must expect it. Leaving out processes without a window would also hide
    it, but a recorder without a window is just what the sign is for, so that isn't the way.

**Option 2: Chromium's PipeWire camera.** Chromium's `WebRtcPipeWireCamera` feature asks the camera portal
(`org.freedesktop.portal.Camera`) for access and then reads the camera through PipeWire. The app then has a
`Stream/Input/Video` node linked from the camera's `Video/Source` node, and the same PipeWire reader as the
microphone's finds it.
- *For:* one source of truth for the microphone, the camera and the screen. The camera node's state (running or
  suspended) says whether frames flow, not just whether a file is open. No polling.
- *Against:*
  - A change to the trial's Chromium flags (ADR-0022), after check 6 passed without it.
  - It depends on a chain nobody has tried in Floe: the camera portal (xdg-desktop-portal, with the Access backend Floe
    routes), WirePlumber's V4L2 monitor offering the camera, and PipeWire's V4L2 support reading it.
  - **The FaceTime HD camera** (facetimehd, an out-of-tree V4L2 driver) must be tried with it, on the Air: its formats,
    its frame rate, and whether PipeWire releases it at hang-up. The guest can show only the v4l2loopback camera.
  - Whether the portal adds a prompt of its own for an unsandboxed Chromium is unknown.
  - It only covers apps that use PipeWire for the camera. Firefox has its own setting for it. Others read V4L2
    directly.

**Recommended: option 1 for now, and try option 2 on the Air** once check 6 has passed there as it is. If option 2
works with the FaceTime HD camera, the trial's apps could move to it, and option 1 stays for apps that read V4L2
themselves. With option 2 the holder of the device is PipeWire, so option 1 leaves PipeWire's processes out, as
the microphone's filter does.

### Naming the app

Each in-use entry carries a process ID: the stream's `application.process.id`, or the device's holder. Walking up the
parent processes to one Niri knows as a window's (`niri msg -j windows` has each window's `pid`) gives the app and
its windows, and Floe's app names (`spaces.app_name`).

A limit: the trial's three web apps (Teams, ChatGPT and Messages) are one Chromium browser process with one profile
(ADR-0022). Their capture stream and camera holder belong to that process, so Floe can say *Chromium*, or name the
place that holds those windows, but not which of the three is in the call. For the screen, a window share's target
names the window that is shared, not the one sharing it.

### Where the reader runs

In the resident controller (ADR-0011), next to the unread notifications. A new module, `session/in_use.py`:
- **The PipeWire part** reads `pw-dump --monitor`. Its pure functions take `pw-dump` objects and return the
  microphones and screens in use, so unit tests can feed them dumps from the guest.
- **The camera part** is the inotify watch and `/proc` read of option 1.
- **The screen's details** come from `niri msg -j casts`, asked when the `niri` node comes or goes.

The controller pushes `{"in_use": {"camera": [...], "microphone": [...], "screen": [...]}}` to watching clients when it
changes, as it does `{"unread": ...}`. Each entry names the process, the binary, the windows found, and for the
screen its target and session.

The shell could see the microphone and the screen itself, through Quickshell's PipeWire service (`Pipewire.nodes`,
`PwNodeLinkTracker`), with no extra process. But the camera needs `/proc`, naming needs Niri's windows, and the
controller's Python can be unit-tested. So all three go in one place. The cost is a `pw-dump --monitor` process. During
a call PipeWire's nodes change often (latency, volume), and the first step measures what that costs in CPU, since the
Air is a 2017-era dual-core.

## Where the sign shows

Four options. They aren't exclusive. Each needs the reader above, and each shows the details in the opened Island
(below).

| | What rests on screen while a device is in use | Exception to ADR-0014 | Covers of the app | Takes clicks | Seen without opening anything |
|---|---|---|---|---|---|
| **A** | Nothing | None | Nothing | – | No |
| **B** | A small capsule of glyphs at the top centre | Yes: one, narrow | About 16 × 20–56 px | No | Yes |
| **C** | The clock pill, turned on by the shell, with the glyphs | Yes, and it takes clicks | About 22 × 70–110 px | Yes | Yes |
| **D** | A coloured border on a window that is shared | None (Niri draws it) | Nothing (it's in the gap) | – | Only for a shared window |

**A. Only in the opened Island and Quick settings.** No exception. The Island's top row shows the glyphs, and
Quick settings' Microphone row says *In use by Chromium*.
- *Cost:* it isn't a privacy sign. The user learns that the microphone is open only by opening the Island. That is
  exactly check 6's finding, with one more place to look.

**B. A resting capsule that takes no clicks** (recommended). While anything is in use, a small capsule rests at the
top centre of each plain screen, a few pixels below the edge strip, on Niri's overlay layer: one glyph per kind in use
(camera, microphone, screen), each in its own colour from Floe's theme (ADR-0008). Its input region is empty, so a click
on it goes to the app below. It hides while the Island is open, which shows the same in its top row.
- *Why the top centre:* it is where the Island opens. A user who wonders what the capsule means pushes the pointer
  up, or presses Super+B, and the Island opens right there and says it.
- *Why glyphs, not a dot:* a dot that differs only by colour (macOS's green and orange) can't be told apart by
  everyone, and three dots don't say which is which. A variant is a single dot, about 8 px, in the colour of the most
  sensitive kind in use (screen, then camera, then microphone), with the glyphs in the Island. It covers less and says
  less.
- *Cost:*
  - It is the first thing of the shell that rests over an app on a plain screen by default, for as long as a call
    lasts. It covers about 16 × 20–56 px of the app's top centre, typically the middle of a title bar or a tab
    strip, and over a fullscreen app too.
  - The pixels under it can't be seen, though they can still be clicked. ADR-0014 dropped the fading bands for their
    input region. This one never changes, so Niri's focus is never moved off it.
  - It appears in a shared screen, as anything on screen does.
  - ADR-0014's rule gets a second exception beside the critical banner.

**C. The clock pill comes on while a device is in use.** The pill already exists (ADR-0014, off by default). While a
device is in use it shows on the main screen even if it is set to *Off*, with the glyphs beside the time. It works as
the pill does: a click opens the Island.
- *Cost:* it takes clicks over the app. A 22 px tall pill 4 px below the top edge, over a tab strip, for the length
  of a call, is the overlap F-012 found and ADR-0014 removed. It also mixes the clock, a setting the user chose to
  turn off, with a privacy sign.

**D. A border on a shared window.** Niri's window rules can match `is-window-cast-target=true` (from Niri's
documentation; not tried in the guest) and give the window a border or focus ring of its own colour while it is shared.
- *Cost:* it covers only window shares: not a whole screen, the camera or the microphone. It's a line in Niri's
  configuration and draws nothing over the app, so it's worth adding beside A, B or C rather than instead of one.

**On a notched MacBook** (ADR-0014's band) the glyphs go in the band, right of the camera, before the clock, as macOS
does it. They take no space from apps there, so that case needs no exception. **A tablet's** planned thin status
margin is the same. Neither is the trial's machine.

**In the opened Island (every option).** The top row shows the glyphs left of the clock. A press on them opens a small
panel below the Island, like the others. It has one row per device: *Microphone: Chromium (Teams · ChatGPT ·
Messages)*, *Screen: whole screen* or *Screen: window "…"*, with **Stop sharing** for a screen (Niri's `stop-cast`).
There is no Stop for the camera or the microphone: Floe can't take a device back from an app safely, and muting
the microphone is already Quick settings' job.

## Decision (proposed)

- **Where:** option B, the resting capsule that takes no clicks, with option D's border on a shared window. The details
  and Stop sharing go in the opened Island.
- **ADR-0014, amended:** "Nothing of the shell rests over an app, except two signs that take no clicks: a critical
  notification's banner, until the Island or the notifications open; and the in-use capsule, while an app uses the
  camera, the microphone or the screen."
- **Detection:** the microphone and the screen from PipeWire, with Niri's casts for the details. The camera by
  option 1, the device's holders. Option 2, Chromium's PipeWire camera, to be tried on the Air.
- **Reader:** the resident controller, pushing `{"in_use": ...}`.

## A first step, in the guest

Small enough to build and test without the Air, with `tests/niri_call_smoke.py`'s fake devices. It assumes option B.
If the user picks another, only the shell's part changes.

**What it builds.**
1. `session/in_use.py`: the pure functions (streams from `pw-dump` objects, holders from a `/proc`-like folder, process
   to window), and the watcher: `pw-dump --monitor`, and inotify on the video devices with a 2 s `/proc` poll if
   inotify proves silent.
2. The controller pushes `{"in_use": ...}` to watching clients.
3. The shell: the capsule (`flow-in-use`, overlay layer, empty input region, top centre of each plain screen, hidden
   while the Island is open), the glyphs in the Island's top row, and a test hook `in_use()` that returns what the
   shell has and where the capsule is. The Island's panel and Stop sharing can wait for the next step.

**Unit tests** (`tests/test_in_use.py`) on `pw-dump` objects saved from the guest during check 6:
- Chromium's capture stream counts.
- A `bluez_input` loopback, a remap source's own stream and a stream from a sink's monitor don't.
- The `niri` node is a screen.
- A process with a window above it is named by that window's app.

**Checks added to the call smoke:**
- **Before the call:** nothing is in use, and no capsule shows. This fails if the fake microphone's remap or the
  camera's feeder counts.
- **The prompt and Allow:** the camera and the microphone are in use, named Chromium, and the capsule shows their
  two glyphs. The prompt's own preview holds the camera, so the camera may show before Allow. The smoke records which.
- **A click at the capsule's centre** goes to the window below it. This is ADR-0014's *edges* method.
- **Sharing:** the screen's glyph joins within a second, with the output as the target, and for a window share the
  window's id.
- **Stopping each of the three ways:** the screen's glyph goes, and the camera and microphone stay.
- **Hang-up:** nothing is in use within 2 s, and the capsule goes.
- **Timing:** the delay from Chromium's stream and the device's open to the capsule's first frame, in the smoke's log.
- **Cost:** the CPU time of `pw-dump --monitor` and the controller over the call.

**Neutralised**, each expected to fail its check:
- The binary filter removed: *before the call* fails.
- The capsule given an input region: *click* fails.
- The controller not pushing `in_use`: *Allow* fails.
- The camera's hold time set to 0: whether *before the call* or the prompt flashes the sign shows what Chromium's
  device listing does.

**Not covered by the guest:** the FaceTime HD camera and its light, option 2, a Bluetooth headset's microphone (its
`bluez_input` loopback is covered only by a saved dump), a real Teams call, and the Air's CPU.

## Consequences

- With B, a plain screen is no longer empty at rest during a call. It shows a capsule of about 16 × 20–56 px at the top
  centre, over the app, for as long as a device is in use. It takes no clicks.
- The user sees that the microphone, the camera or the screen is in use without opening anything, and opening the
  Island says which app has it, and stops a screen share.
- The controller runs one more long-lived process (`pw-dump --monitor`) and watches the video devices.
- For the trial's web apps, the sign can name Chromium and its windows, not which web app is in the call.
- Apps that capture the screen without the portal, and a camera opened without V4L2 or PipeWire, aren't seen.

## Open questions for the user

1. **Where:** A, B (recommended), C, or B's single-dot variant; and D beside it or not.
2. **The camera:** option 1 now and option 2 tried on the Air (recommended), or option 2 only.
3. **The freeze:** build the first step during the trial (ADR-0020), or after it.
