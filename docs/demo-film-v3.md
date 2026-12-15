# Floe demo film v3: Everything in its place

**Status:** Script approved by the user's choices of 13 December 2026 (*The user's choices*, below). Recorded 14–15
December 2026 in a second Floe VM with the trial's real apps (*Recording*, below), and cut with `edit.py`.
**What it is:** A film of about 2 minutes 30 seconds. It is recorded live from the ARM64 UTM guest running main's build,
at 2560×1440 (or at least 1920×1080), and cut on the host with ffmpeg.
**Who it's for:** Someone who has never seen Floe. They should come away knowing what it is, how it differs from the
desktop they use, and what it looks like.

v2 ([demo-film-v2.md](demo-film-v2.md)) was a concept animation. Every shot here is the running system. Each shot
shows only what main does today. Each claim names the record or ADR it rests on.

## The user's choices (13 December 2026)

- **Captions only**, no voice-over. Keys and swipes show as keycaps.
- **A quiet original music bed**, synthesised with ffmpeg on the host, so nothing needs a licence. It fades out under the
  end card.
- **About 2:30**, all 14 shots.
- **Generic stand-ins** named Chat, Assistant and Messages, with one caption in shot 5 saying that in the trial they are
  Teams, ChatGPT and Google Chat. No logos.

**Changed the same day: the real apps.** The user wants the trial's own apps on film, so the recording moves to a Floe
VM whose network shows the real pages, not this guest's. The user signs in there to their own accounts; Claude never
types a password. What that puts on screen is under *What's on screen*. The message in shot 9 and the call in shot 10 are the user's, live, on cue:
a message from their phone, and Teams' *Meet now* with the film's virtual microphone. **Google Chat replaces Google
Messages** (14 December): Messages pairs only with an Android phone, and the user's is an iPhone. The film adds Chat as
a Chromium app the way the trial adds its web apps (`film.py add-chat`), the user signs in a demo Google account there,
and sends shot 9's message from Google Chat on the iPhone, from a second account. The trial itself has Google Chat in that place (since 15 December 2026; it was Google Messages). `film.py` does this with
`FILM_APPS=real`; the stand-ins stay as the fallback, and the edit drops the "in the trial" small print when the apps
are real. The article in the browser becomes Wikipedia's *Tiling window manager*.

## The idea in one line

Apps have places, not windows. One app fills the screen. Related apps share a place as a Group. The shell stays out of
sight until you reach for it. After a restart your places come back.

## What's on screen, and what isn't

- **The apps are local stand-ins.** Nothing is signed in. In the guest, the real sites' signed-out pages don't load
  cleanly, so they can't be filmed. Each stand-in opens the way the trial's app does (ADR-0022), so Floe treats it the
  same:
  - **Design:** a canvas page with a poster, its layers and a shape that can be dragged, in a Firefox profile of its
    own with an app ID of its own (`floe-film-design`), as `flow-figma` is. This is the Figma place. It is named
    *Design* in Floe, and carries no Figma name or logo.
  - **Browser:** Firefox's own window, with a local article page.
  - **Chat, Assistant, Messages:** three Chromium `--app` pages with made-up names and conversations. In the trial these
    are Teams, ChatGPT and Google Chat. They sit side by side as one pinned Group.
  - **Call:** for the in-use shot, the Chat stand-in starts a voice call: it opens the microphone, a virtual
    PipeWire source made for the film. No camera: the guest has none, and a fake one shows only test bars.
  - All five come from desktop entries the film writes and removes afterwards, served from loopback addresses by a
    small page server (`docs/screenshots/2026-12-13-demo-film/`).
- **No personal data** with the stand-ins: no user names, home paths, real notifications, sign-ins or certificate
  pages. The guest's host name and user don't show in any shot.
- **With the real apps** (`FILM_APPS=real`, as the film was recorded), the user's own accounts show: their name, photo
  and messages in Google Chat (shots 5 to 12), and Teams' account picker in shot 12. The user agreed to their name on
  film. Their email address and their Teams organisations' names are blurred in the edit (*Edit and delivery*).
- **One disclaimer** on the first card and the last: *Recorded live in a virtual machine. Floe is in development.*

## Shot list

Times are cumulative. *Caption* is the on-screen text. A key or gesture shows as a keycap in the bottom
left corner, added in the edit (see *Recording*). Floe draws none itself, since nothing of the shell rests over apps.

### Act 1: What Floe is (0:00–0:24)

| # | Time | Purpose | On screen | Caption |
|---|---|---|---|---|
| 1 | 0:00–0:06 (6 s) | Name it, and say what it isn't yet | Title card over the Desk's dark background, fading into shot 2: **floe.**, then *Everything in its place.* Small text below: *A desktop for Linux · NixOS, Niri, Quickshell · Recorded live in a virtual machine · In development* | (the card) |
| 2 | 0:06–0:15 (9 s) | Content owns the screen | The design place fills the screen. The pointer moves a shape on the canvas. Nothing else is visible: no bar, dock, title strip or clock. | *One app fills the screen. No bar, no dock.* |
| 3 | 0:15–0:24 (9 s) | The shell is one push away (ADR-0014) | The pointer pushes against the top edge and rests. The Island drops as a floating card: clock, notifications, quick settings, and the place's position *01 / 03*. The pointer leaves, and half a second later the Island is gone. | *Push the pointer to the top edge for the Island. It goes when you leave.* |

### Act 2: Places, not windows (0:24–1:20)

| # | Time | Purpose | On screen | Caption |
|---|---|---|---|---|
| 4 | 0:24–0:36 (12 s) | A swipe lands on a place (ADR-0021) | Three-finger swipe from the design place to the browser. Pause. Swipe again to the chat Group. Keycap: a touchpad glyph with three dots. | *Every app has a place. One swipe moves one place.* |
| 5 | 0:36–0:48 (12 s) | Groups: related apps share one place | Chat, Assistant and Messages side by side, filling the screen. The pointer clicks into Messages. Then a swipe back lands on the browser, and a swipe forward lands on the whole Group again, not on one of its apps. | *Three apps, one place: a Group. It moves as one.* Then, smaller: *In the trial: Teams, ChatGPT and Google Chat.* |
| 6 | 0:48–0:58 (10 s) | Pinned places keep their number | Keycaps **Super 1**, **Super 3**, **Super 2**: the view jumps to design, chat, browser. | *Pinned places keep their number. Super+1 is always design.* |
| 7 | 0:58–1:08 (10 s) | Overview: every place in its row | **Super O**. The work shrinks into a row of three cards: *01 Design*, *02 Browser* and *03 Talk*, all pinned, the third marked as a Group of Chat, Assistant and Messages. The arrows move the selection; **Enter** returns to the chat Group. | *Overview: every place in its row.* |
| 8 | 1:08–1:20 (12 s) | The Desk: work moves aside, untouched | **Super O** twice: the cards move aside and the Desk shows *Everything in its place.*, search, the three pinned places and the tools. Typing *des* in search; **Enter** returns to the design place, the shape where it was. | *The Desk: search, pins and tools. Your work waits behind it.* |

### Act 3: A working day (1:20–2:00)

| # | Time | Purpose | On screen | Caption |
|---|---|---|---|---|
| 9 | 1:20–1:34 (14 s) | A message takes you to its place | In the design place, a banner from *Messages* passes near the top (it takes no clicks). The pointer opens the Island, then its bell, and clicks the message: the view goes to the chat Group, all three apps in view. | *A message arrives. Its banner passes. One click takes you to its place.* |
| 10 | 1:34–1:48 (14 s) | The in-use sign (ADR-0023) | In the Chat stand-in, a voice call starts. A small capsule with a microphone shows at the top centre. The pointer opens the Island, which names the app using the microphone. Hang up, and the capsule goes. | *Microphone, camera or screen in use? A small sign stays while they are.* |
| 11 | 1:48–2:00 (12 s) | What it looks like | **Super H**, *Settings*, then *Arctic Daylight · Light* on: Desk and Island turn light. Back to dark. If accent theming has landed by then, one accent change too. | *Dark by default. Light when you want it.* |

### Act 4: It comes back (2:00–2:32)

| # | Time | Purpose | On screen | Caption |
|---|---|---|---|---|
| 12 | 2:00–2:20 (20 s) | Recovery after a restart | **Super K**, type *restart*, **Enter**, **Enter** (it asks first). The apps close, and the screen goes dark. A jump cut, marked by a small *N s later*, the measured time, to the login and the places coming back in order: design, browser, then the Group as three side by side. Ends on **Super 1**. | *Restart. Your places come back where they were.* |
| 13 | 2:20–2:28 (8 s) | How it differs | A still of the Group, dimmed. Four short lines fade in: *GNOME: a bar at the top, always.* · *macOS: a menu bar and a Dock.* · *Omarchy: a bar, and tiled workspaces.* · ***Floe: nothing at rest. Places, Groups, and they come back.*** | (the card) |
| 14 | 2:28–2:32 (4 s) | Close | **floe.** *Everything in its place.* Then *In development · recorded live in a virtual machine.* | (the card) |

### Where each claim comes from

| Shot | Claim | Record |
|---|---|---|
| 2, 3 | Nothing rests over apps; the Island opens from the top edge, 150 ms rest, closes 500 ms after leaving | [ADR-0014](engineering/ADR-0014-resting-chrome-by-device.md) |
| 4, 5 | One swipe moves one place and never stops inside a Group | [ADR-0021](engineering/ADR-0021-swipe-lands-on-a-place.md), *A touchpad swipe lands on a place* in the status |
| 5, 6 | Groups and pinned places, Super+number | F-003, *Display-scoped pins and larger Groups* |
| 7, 8 | Overview and Desk keep work untouched | F-007 |
| 9 | Banner takes no clicks; a click on the notification goes to its place |
| 10 | The in-use capsule |
| 11 | Light mode |
| 12 | A side-by-side Group of the trial's web apps comes back after a real reboot |
| 13 | GNOME's top bar, macOS's menu bar and Dock, Omarchy's Waybar |

What the film doesn't claim: a real MacBook, real touch, Wi-Fi, suspend, multiple displays, or app contents restored
after a restart (only the windows come back, and the apps load their pages again). The apps are signed in because the
user signed them in on the recording VM, not because Floe did anything. Nothing in the film says it's faster than
anything.

## Recording (phase 2)

Recorded on 14 and 15 December 2026, on the second Floe VM (a copy of the test VM in UTM on the user's MacBook Pro,
whose network shows the real pages), running main@f9cb103, with the trial's own apps signed in by the user
(`FILM_APPS=real`). Runner: `docs/screenshots/2026-12-13-demo-film/record.sh`; shots: `film.py` there.

- **Resolution.** `niri msg output Virtual-1 custom-mode 2560x1440@60` and scale 1.5 work on the virtio GPU. The
  output goes back to its preferred mode at put-back.
- **Capture: in the guest, with `wf-recorder -D`.** Measured, not assumed:
  - The in-use sign stays off. Without damage tracking (`-D`) wf-recorder copies whole frames, which Niri doesn't
    report as a cast; `in_use` showed no kind during a 13 s test take.
  - Smoothness while something moves (distinct frames, `mpdecimate`): about 35 fps at 2560×1440 and about 45 fps at
    1920×1080. 2560×1440 was chosen, because Figma's and the article's text stay sharp; the film is 60 fps, with
    frames repeated where the VM drew none.
  - Host capture was not possible: the VM runs on another Mac, reached only over ssh.
  - At the login every app starts at once and the encoder falls behind at 60 fps. Frames it still held when it was
    stopped were lost (a 30 s login take came out as 23.5 s, without its end). The login's take is recorded at 30 fps
    and holds a still screen for 12 s before it stops.
- **Live beats.** Shot 9's message and shot 10's call are the user's, on cue: a Google Chat message from their iPhone,
  and Teams' Meet now. The take waits for them (Floe's inbox grows; the microphone is in use) and the edit shifts the
  cut by how late they came. Teams needs a real-looking sink: with only WirePlumber's Dummy Output it lists no devices,
  so the film adds *Film microphone* and *Film speakers* (null-audio-sink nodes) and removes them at put-back.
- **Shot 12's restart.** The guest shuts down cleanly, but QEMU on that Mac hangs at 100% of every core on the reboot
  (three times out of three), until the VM is stopped and started in UTM. So the film doesn't state the time from the
  restart; it marks the time from the login to the places back (28 s), which is measured. The keyring had a password,
  and its *Unlock Keyring* prompt covered the first login take; the user emptied it, as on a machine that logs in by
  itself.
- **Changed from the script while recording.** Shot 8 opens Search with Super K (the Desk's search is a button and
  takes no typing) and finds the design place by its title, *weekend*. Shot 11 goes back with a click on *Dark* (the
  setting is two buttons). The browser place shows Wikipedia in Reader View: the VM's Firefox draws Wikipedia's icons
  (CSS masks) as black squares.

## Edit and delivery (phase 2)

- Cut, titles, captions and keycaps with ffmpeg on the host. Captions stay up at least 3 s, and for at least 0.4 s a
  word. The music bed sits low, about -24 LUFS. Cross-fades of 300 ms between shots, none inside one.
- **Export:** MP4 (H.264, `yuv420p`, CRF 18) at 60 fps and the recorded size; the 30 fps login take's frames are
  shown twice. A WebM preview of about
  15 s (shots 4 to 7) at 1280×720 for the README.
- **Email addresses blurred.** The signed-in apps show the user's address: Chat's conversation header (shots 9 to 11)
  and Teams' account picker after the restart (shot 12). `edit.py --find-blurs` reads every take by OCR, two frames a
  second, and prints `BLURS`: one band per app column, as tall as every place the address was read there, which the
  edit blurs. Two frames a second miss an address that moves for a moment (Chat's header re-lays out as a message
  arrives), so after the render `edit.py --check` reads every frame of those shots around each band and exits 1 if
  an address is still readable. The Teams organisations' names in shot 12 are blurred by hand (`NAMES`, as OCR
  doesn't look for them), and `--check` reads no word inside those boxes. After a retake, run both again and measure
  `NAMES` again.
- **In git:** this script, the shot and edit scripts, and five stills in `docs/screenshots/<date>-demo-film/`. The film
  stays out of git unless the user agrees, once its size is known.
