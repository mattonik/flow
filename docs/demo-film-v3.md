# Floe demo film v3: Everything in its place

**Status:** Draft script for the user to shape, 13 December 2026. Nothing is recorded yet.
**What it is:** A film of about 2 minutes 30 seconds. It is recorded live from the ARM64 UTM guest running main's build,
at 2560×1440 (or at least 1920×1080), and cut on the host with ffmpeg.
**Who it's for:** Someone who has never seen Floe. They should come away knowing what it is, how it differs from the
desktop they use, and what it looks like.

v2 ([demo-film-v2.md](demo-film-v2.md)) was a concept animation. Every shot here is the running system. Each shot
shows only what main does today. Each claim names the record or ADR it rests on.

## The idea in one line

Apps have places, not windows. One app fills the screen. Related apps share a place as a Group. The shell stays out of
sight until you reach for it. After a restart your places come back.

## What's on screen, and what isn't

- **The apps are local stand-ins.** Nothing is signed in. In the guest, the real sites' signed-out pages don't load
  cleanly, so they can't be filmed. Each stand-in opens the way the trial's app does (ADR-0022), so Floe treats it the
  same:
  - **Design:** a canvas page with shapes and a layers list, in the `flow-figma` Firefox profile. This is the Figma
    place. The page carries no Figma name or logo.
  - **Browser:** Firefox's own window, with a local article page.
  - **Chat, Assistant, Messages:** three Chromium `--app` pages with made-up names and conversations. In the trial these
    are Teams, ChatGPT and Google Messages. They sit side by side as one pinned Group.
  - **Call:** for the in-use shot, the chat stand-in runs the smoke's call page (`tests/call/index.html`), with its
    test-pattern camera and null-sink microphone.
- **No personal data.** No user names, home paths, real notifications, sign-ins or certificate pages. The guest's host
  name and user don't show in any shot.
- **One disclaimer** on the first card and the last: *Recorded live in a virtual machine. Floe is in development.*

## Shot list

Times are cumulative. *Caption* is the on-screen text in the captions-only version. *Voice-over* is the spoken line if
the film gets one; the caption then shrinks to the key press alone. A key or gesture shows as a keycap in the bottom
left corner, added in the edit (see *Recording*). Floe draws none itself, since nothing of the shell rests over apps.

### Act 1: What Floe is (0:00–0:24)

| # | Time | Purpose | On screen | Caption | Voice-over |
|---|---|---|---|---|---|
| 1 | 0:00–0:06 (6 s) | Name it, and say what it isn't yet | Title card over the Desk's dark background, fading into shot 2: **floe.**, then *Everything in its place.* Small text below: *A desktop for Linux · NixOS, Niri, Quickshell · Recorded live in a virtual machine · In development* | (the card) | "This is Floe, a desktop for Linux, recorded live. It's still in development." |
| 2 | 0:06–0:15 (9 s) | Content owns the screen | The design place fills the screen. The pointer moves a shape on the canvas. Nothing else is visible: no bar, dock, title strip or clock. | *One app fills the screen. No bar, no dock.* | "In Floe, the app you're working in fills the screen. There's no bar and no dock." |
| 3 | 0:15–0:24 (9 s) | The shell is one push away (ADR-0014) | The pointer pushes against the top edge and rests. The Island drops as a floating card: clock, notifications, quick settings, and the place's position *01 / 03*. The pointer leaves, and half a second later the Island is gone. | *Push the pointer to the top edge for the Island. It goes when you leave.* | "The system is one push away. Touch the top edge and the Island opens. Leave, and it's gone." |

### Act 2: Places, not windows (0:24–1:20)

| # | Time | Purpose | On screen | Caption | Voice-over |
|---|---|---|---|---|---|
| 4 | 0:24–0:36 (12 s) | A swipe lands on a place (ADR-0021) | Three-finger swipe from the design place to the browser. Pause. Swipe again to the chat Group. Keycap: a touchpad glyph with three dots. | *Every app has a place. One swipe moves one place.* | "Every app has a place, in a row. One swipe takes you one place along. It never stops halfway." |
| 5 | 0:36–0:48 (12 s) | Groups: related apps share one place | Chat, Assistant and Messages side by side, filling the screen. The pointer clicks into Messages. Then a swipe back lands on the browser, and a swipe forward lands on the whole Group again, not on one of its apps. | *Three apps, one place: a Group. It moves as one.* | "Apps that belong together share a place. This Group holds the three chat apps, and moves as one." |
| 6 | 0:48–0:58 (10 s) | Pinned places keep their number | Keycaps **Super 1**, **Super 3**, **Super 2**: the view jumps to design, chat, browser. | *Pinned places keep their number. Super+1 is always design.* | "Pinned places keep their number. Super-one is always the design place." |
| 7 | 0:58–1:08 (10 s) | Overview: every place in its row | **Super O**. The work shrinks into a row of three cards: *01 Design*, *02 Browser* and *03 Chat + Assistant + Messages*, all pinned, the third marked as a Group. The arrows move the selection; **Enter** returns to the chat Group. | *Overview: every place in its row.* | "Overview shows every place in its row, and the Group as one." |
| 8 | 1:08–1:20 (12 s) | The Desk: work moves aside, untouched | **Super O** twice: the cards move aside and the Desk shows *Everything in its place.*, search, the three pinned places and the tools. Typing *des* in search; **Enter** returns to the design place, the shape where it was. | *The Desk: search, pins and tools. Your work waits behind it.* | "Once more, and your work moves aside for the Desk: search, your pins, your tools. Nothing behind it has changed." |

### Act 3: A working day (1:20–2:00)

| # | Time | Purpose | On screen | Caption | Voice-over |
|---|---|---|---|---|---|
| 9 | 1:20–1:34 (14 s) | A message takes you to its place | In the design place, a banner from *Messages* passes near the top (it takes no clicks). The pointer opens the Island, then its bell, and clicks the message: the view goes to the chat Group, all three apps in view. | *A message arrives. Its banner passes. One click takes you to its place.* | "A message comes in. The banner passes without taking your clicks. Open it, and Floe takes you to the place it came from." |
| 10 | 1:34–1:48 (14 s) | The in-use sign (ADR-0023) | In the Chat stand-in, a call starts: the test-pattern camera and the microphone. A small capsule with a camera and a microphone shows at the top centre. The pointer opens the Island: a row each for the camera and the microphone, naming the app. Hang up, and the capsule goes. | *Camera or microphone in use? A small sign stays while they are.* | "When an app uses your camera, microphone or screen, a small sign stays at the top. It's the one thing that does." |
| 11 | 1:48–2:00 (12 s) | What it looks like | **Super H**, *Settings*, then *Arctic Daylight · Light* on: Desk and Island turn light. Back to dark. If accent theming has landed by then, one accent change too. | *Dark by default. Light when you want it.* | "Floe is dark by default, with a light mode when you want one." |

### Act 4: It comes back (2:00–2:32)

| # | Time | Purpose | On screen | Caption | Voice-over |
|---|---|---|---|---|---|
| 12 | 2:00–2:20 (20 s) | Recovery after a restart | **Super K**, type *restart*, **Enter**, **Enter** (it asks first). The apps close, and the screen goes dark. A jump cut, marked by a small *N s later*, the measured time, to the login and the places coming back in order: design, browser, then the Group as three side by side. Ends on **Super 1**. | *Restart. Your places come back where they were.* | "Restart, or recover from a crash, and your places come back where they were, the Group included." |
| 13 | 2:20–2:28 (8 s) | How it differs | A still of the Group, dimmed. Four short lines fade in: *GNOME: a bar at the top, always.* · *macOS: a menu bar and a Dock.* · *Omarchy: a bar, and tiled workspaces.* · ***Floe: nothing at rest. Places, Groups, and they come back.*** | (the card) | "Most desktops keep a bar or a dock on screen, and leave the windows to you. Floe keeps your places, and nothing else." |
| 14 | 2:28–2:32 (4 s) | Close | **floe.** *Everything in its place.* Then *In development · recorded live in a virtual machine.* | (the card) | "Floe. Everything in its place." |

The voice-over is about 270 words, about 105 a minute: unhurried, with room for the pauses.

### Where each claim comes from

| Shot | Claim | Record |
|---|---|---|
| 2, 3 | Nothing rests over apps; the Island opens from the top edge, 150 ms rest, closes 500 ms after leaving | [ADR-0014](engineering/ADR-0014-resting-chrome-by-device.md) |
| 4, 5 | One swipe moves one place and never stops inside a Group | [ADR-0021](engineering/ADR-0021-swipe-lands-on-a-place.md), *A touchpad swipe lands on a place* in the status |
| 5, 6 | Groups and pinned places, Super+number | F-003, *Display-scoped pins and larger Groups* |
| 7, 8 | Overview and Desk keep work untouched | F-007 |
| 9 | Banner takes no clicks; a click on the notification goes to its place | *Notifications to their place* |
| 10 | The in-use capsule | [ADR-0023](engineering/ADR-0023-camera-microphone-screen-in-use.md) |
| 11 | Light mode | Settings' *Arctic Daylight · Light* in `session/shell.qml` |
| 12 | A side-by-side Group of the trial's web apps comes back after a real reboot | *The trial's apps after a reboot and a log out* |
| 13 | GNOME's top bar, macOS's menu bar and Dock, Omarchy's Waybar | Their defaults. Each can be changed; the card says what they show out of the box. |

What the film doesn't claim: a real MacBook, real touch, Wi-Fi, suspend, multiple displays, signed-in apps or app
contents restored after a restart (only the windows come back). Nothing in the film says it's faster than anything.

## Recording (phase 2)

These are to be measured in the guest before choosing.

- **Resolution.** First try `niri msg output <name> mode 2560x1440` on the virtio GPU. If the guest offers no such
  mode, set UTM's display to a fixed 2560×1440 (or 1920×1080) and turn off resizing with the window. Restore the
  guest's mode afterwards.
- **Capture.** Two candidates, chosen by measured dropped frames over a 30 s pan of Overview:
  - **On the host:** capture UTM's window with macOS's screen capture (ffmpeg's `avfoundation`, or ScreenCaptureKit),
    with the window shown 1:1 at the film's size.
  - **In the guest:** `wf-recorder` at the output's size. **Expected problem:** Niri reports wf-recorder as a
    `WlrScreencopy` cast, and Floe's in-use sign counts an active screencopy cast as the screen in use (ADR-0023,
    `session/in_use.py`). So the capsule would rest at the top of every shot. That is correct behaviour, so it isn't
    changed for the film. The host is the likely route for that reason, unless the measurement rules it out.
- **Input.** Scripted with the uinput tools the smokes use (`tests/uinput.py`, `tests/pointer.py`, and the uinput
  touchpad of the swipe smoke). Each move is eased over 400 to 700 ms, so the pointer reads well. Each shot is its own
  script, so it can be taken again.
- **Keycaps.** The shot scripts write a timeline of keys and gestures. The edit draws them as keycaps in the bottom
  left corner with ffmpeg's `drawtext`. Nothing is drawn in the guest.
- **Before the first take:** hold `/tmp/floe-screen.lock` for the whole recording; a fresh login; only the stand-ins
  open; no notifications other than the scripted one; the clock pill off.

## Edit and delivery (phase 2)

- Cut, titles, captions and keycaps with ffmpeg on the host. Cross-fades of 300 ms between shots, none inside one.
- **Export:** MP4 (H.264, `yuv420p`, CRF 18, 60 or 30 fps as recorded) at the recorded size. A WebM preview of about
  15 s (shots 4 to 7) at 1280×720 for the README.
- **In git:** this script, the shot and edit scripts, and five stills in `docs/screenshots/<date>-demo-film/`. The film
  stays out of git unless the user agrees, once its size is known.
