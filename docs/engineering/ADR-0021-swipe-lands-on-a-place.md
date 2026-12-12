# ADR-0021: One touchpad swipe lands on the next place

**Status:** Accepted, 10 December 2026: the user chose option B. It is for
[ADR-0020](ADR-0020-floe-or-omarchy-trial.md)'s bar check 3: "One touchpad swipe lands on the next place, and a
side-by-side Group isn't stopped in the middle of; a key goes straight to place N".

## Context

**Floe's places today.** A display has one Niri workspace. Each pinned app is a column. A stacked Group is one column.
A side-by-side Group is two to four adjacent columns whose widths add up to the display's.

The keyboard already moves by whole places:
- Super+Left and Super+Right, and Super with the wheel, go through `spaces.py navigate`. It steps over `display_spaces`,
  which treats a Group as one space, and focuses the Group's last-used member.
- Super+1 to Super+9 go through `focus-number`, which focuses pinned place N of the display.

Only the touchpad has no Floe path. `session/niri.kdl` binds no gesture.

### What Niri 26.04 does with a swipe

Read from Niri's source at tag `v26.04`, the version in the nixpkgs pin (`flake.lock`, nixpkgs `f4a03c0`).

- **Nothing binds a swipe.** Bind triggers are keys, mouse buttons, the wheel and two-finger
  `TouchpadScroll{Up,Down,Left,Right}` (`niri-config/src/binds.rs`). `gestures {}` holds only the drag-and-drop edge
  scrolls and hot corners. No setting turns a swipe off or changes what it does.
- **Three and four fingers are Niri's** (`on_gesture_swipe_begin`, `src/input/mod.rs`). Neither reaches an app.
  - Three fingers: once they have moved 16 units, Niri picks a direction. Sideways is the view gesture over columns;
    up or down switches workspaces.
  - Four fingers open Niri's overview.
- **Sideways stops at any column edge** (`view_offset_gesture_end`, `src/layout/scrolling.rs`). Niri projects where
  the view would stop from the swipe's speed, then snaps to the nearest left or right column edge. Nothing limits how
  many columns it passes. This is why check 3 fails today:
  - Every column of a side-by-side Group has its own edges to stop at, so a swipe can stop inside the Group.
  - A quick flick can pass several places.
- **Up and down stop on a neighbouring workspace** (`workspace_switch_gesture_end`, `src/layout/monitor.rs`). The end is
  rounded to a whole workspace and, while the overview is closed, clamped to one workspace either side of where it
  began (`min_max`, `is_clamped`). So one swipe moves one workspace, at any speed. Niri always keeps an empty workspace
  after the last one on each output, and a swipe past the last place lands there.
- **IPC** reports no gestures in the event stream. It has `focus-window`, `focus-workspace`, `set-workspace-name`,
  `move-workspace-to-index` and `move-window-to-workspace`, and the overview's state. A tile's position in the view
  (`tile_pos_in_workspace_view`) is given for floating windows only.
- **Upstream:**
  - Gesture binds are [issue 372](https://github.com/niri-wm/niri/issues/372), open since 2024.
  - [Pull request 3771](https://github.com/niri-wm/niri/pull/3771) would make every gesture a bind
    (`TouchpadSwipe3Left` and so on). It is a draft of 5,582 added lines and isn't merged.
  - [Pull request 4824](https://github.com/niri-wm/niri/pull/4824) adds an option to turn off the workspace switch
    gestures. It isn't merged either.

## Options

### A. A Niri workspace per place, with the up-and-down swipe

Each pin and each Group gets a named workspace, in pin order. Niri's own vertical swipe then moves one place, and
Super+N focuses workspace N.

**For:**
- Niri guarantees the landing. Floe adds no input code and no patch.
- It is the model of macOS and Hyprland: a place is a workspace.
- The sideways swipe stays harmless in a side-by-side Group that fills the display: all its snap points fall outside the
  view's range, so the view snaps back.

**Against:**
- The swipe goes up and down, not sideways as in macOS Spaces.
- A swipe past the last place lands on Niri's empty workspace.
- **Cost.** Floe's model is one workspace per display, and moving off it touches most of the session:
  - `spaces.py` reads the focused workspace's columns in 62 places, and `restore.py` in 29.
  - `session.json` saves each window's column.
  - Floe's Overview shows "this display's spaces in a row".
  - The Platform API's `ListSpaces` lists them the same way.
  - Moving a place to another display moves columns.
  - 33 of the 47 guest smokes read column positions or workspace IDs.

  Rewriting this and proving it again would take most of ADR-0020's four-week build-up, which also has to cover the
  MacBook install, suspend, Wi-Fi, calls and Figma.

### B. Floe reads the swipe and chooses where it lands; Niri draws the drag (chosen)

1. **A touchpad reader in Floe.** It uses libinput's C API through `ctypes` and opens touchpads only (udev's
   `ID_INPUT_TOUCHPAD`), not keyboards. It sees the same three-finger swipe Niri sees: neither grabs the device, and
   evdev allows several readers.
2. **At the start of any three-finger swipe,** with Niri's overview closed, it records each display's active window,
   from what Niri's events have said (libinput decides whether a swipe is sideways only after it has moved). Floe's Desk and Overview cover the view, and a swipe under them still
   lands on a place.
3. **When the fingers lift,** it decides from the fingers' travel alone, not their speed:
   - Past a set distance one way, the target is the next place that way. Past the last place it is the place the swipe
     started from.
   - Short of that distance, the target is the place the swipe started from.

   It then focuses the target through the same code as Super+Left and Super+Right (`navigate`). `navigate` is given the
   starting place, since Niri has already moved focus by then. Niri's own snap is replaced: its animation turns towards
   Floe's target from wherever the view is.
4. **Access.** A udev rule gives the seat's user access to touchpads only
   (`ENV{ID_INPUT_TOUCHPAD}=="1", TAG+="uaccess"`), as logind gives it: read and write, while the session is the
   seat's active one. The `input` group isn't used, since it would let every process of the user read the keyboard.
5. **Fallback.** If the reader stops, a swipe is Niri's own again, as today.

**For:**
- The swipe is sideways, as in Spaces, and the drag is continuous: Niri draws it under the fingers.
- One swipe moves one place, at any speed, and never stops inside a Group.
- Keys, wheel and swipe share one path, so a place means the same thing to each of them.
- No Niri change and no change to Floe's model.
- Small: the reader, the rule, and a starting place for `navigate`.

**Against:**
- **Two owners of one gesture.** Niri snaps when the fingers lift, and Floe turns the view a few milliseconds later. When
  the two differ, as at a Group or after a flick, the view turns from Niri's place to Floe's. After a slow drag
  across three places, Floe lands one place on and the view slides back two.
- **Order.** Floe's focus must reach Niri after Niri has ended its gesture; if it came first, Niri's snap would win.
  Both read the same kernel event, and Floe's chain (reader, then Niri's socket) is the longer one, but nothing
  guarantees it.
- **Direction.** Floe must agree with Niri on direction. libinput's swipe deltas ignore natural scrolling; Niri turns
  them round itself when the touchpad has `natural-scroll`, which Floe's `niri.kdl` sets. The reader assumes natural
  scrolling (`Swipe(natural=True)`), and a unit test fails if `niri.kdl` stops setting it.
- **Exposure.** Under the rule, any unsandboxed process of the seat's user can open the touchpad read and write, as
  logind's `uaccess` gives it. It can read pointer motion (not keys); it can write events that Niri takes as the
  touchpad's motion and clicks, in any app, a portal's dialog or the lock screen's keypad (which counts PIN tries); and
  it can grab the touchpad (`EVIOCGRAB`) so Niri gets nothing. Such a process already reaches Niri's IPC, which can
  focus, close and start windows, so this adds clicks and a lost touchpad, not control of the session. A read-only
  group on the device (`MODE="0640"`) would take away the writes but still not the grab. Floe opens the touchpad
  itself, so logind doesn't take it away when another session comes to the front; the controller ignores swipes
  while its session isn't the seat's active one.
- It fixes where a swipe stops, not what passes during it: a Group's members still slide by under the fingers.

### C. A Niri patch: three-finger swipes Floe can bind

About 150 lines: `TouchpadSwipe3Left` and `TouchpadSwipe3Right` bind triggers. When one is bound, the sideways
three-finger swipe runs the bind once the fingers lift, instead of the view gesture. Floe binds both to `navigate`.

**For:** one owner, so there is no race. No input reader and no udev rule.

**Against:**
- ADR-0020 freezes Niri patches, and this would be the first in the installed system. Floe's one patch
  (`niri-resize-edges`) is opt-in and on in the test system only. With this one, the MacBook would build Niri from source
  and every nixpkgs update would have to rebase it.
- Upstream's direction (pull request 3771) differs, so the patch would be rewritten or dropped when that lands.
- Nothing moves until the fingers lift. That is less like Spaces than B's continuous drag.

These costs make the case too weak to lift the freeze.

### Also considered

- **Grabbing the touchpad** (`EVIOCGRAB`) and sending everything except three-finger swipes on through a uinput copy.
  This gives one owner without a patch, but every pointer movement would pass through Floe. libinput would also see a
  virtual device, without the per-device settings that handle palms and thumbs on Apple touchpads.
- **Binding two-finger `TouchpadScrollLeft` and `TouchpadScrollRight`.** That takes the two-finger scroll every app uses,
  such as Figma's pan.
- **`center-focused-column`.** It still gives each column its own snap point.

## Decision

**B.** It meets check 3 with the swipe going sideways, as in Spaces, without the freeze-breaking patch of C or the
rebuild of A. Its weak point, two owners of one gesture, can be measured, and the test below fails if the race is lost.
If the measurement shows Niri's snap winning, or a turn on landing that a person would notice, this ADR comes back with
A or C, which is the user's call.

What the build does:

- **`session/spaces.py`:** `navigate` takes each display's active window when a swipe began, and with a Layer, the
  tiled window beneath it. Niri moves the display
  under the pointer, which need not have focus, and its IPC doesn't say which, so `navigate` lands on the display
  whose active window Niri changed. If none changed, it lands on the display when there is one. With two or more,
  none changing can mean a swipe on another display that Niri snapped back or that had no place to go, so nothing
  moves: the focused display's place is only made whole again. A swipe that ended while another landed is the
  exception: it starts on the focused display from where that landing went, which may have undone Niri's snap of it
  there, so with nothing changed it lands on the focused display. The other displays are given as they were when it
  began, or as a landing since then left them, so a move Niri made on one of them is still seen and the swipe lands
  there. The target is the neighbour of the place the swipe
  began on, not of whatever Niri has just focused. From a Layer it is the neighbour of the space beneath: the tiled
  window last active on that workspace, as the controller recorded it from Niri's events (Niri's own record of focus
  waits 750 ms for its window switcher). A short swipe there leaves the Layer focused. Niri's gesture leaves a Layer
  focused and its IPC then names the Layer as the active window, so with two displays `navigate` first asks for
  `focus-tiling` on the focused display to see whether Niri moved the columns beneath it. A Layer on the display
  without focus can't be asked about without moving focus there, so that display never looks moved.
- **`focus_space` in `session/spaces.py`:** focusing a side-by-side Group's app focuses the Group's ends first, so the
  whole Group comes into view. It is used by swipes, Super+Left and Super+Right, the wheel and Super+N. Niri
  scrolls only as far as the focused column needs, so focusing the Group's middle app from a full-screen
  neighbour left the Group cut, by a key as by a swipe.
- **`session/swipe.py`:** the swipe rule, a copy of Niri's, and the libinput reader.
- **The resident controller** (`session/flow_controller.py`): it reads the touchpad's file descriptor in its existing
  selector loop. It ignores vertical and four-finger swipes, swipes while Niri's overview is open or opens during
  them, and swipes while the user's graphical session isn't the seat's active one (logind's `sd_uid_get_display` and
  `sd_session_is_active`; not `XDG_SESSION_ID`, which a user service takes from whatever was last imported into the
  user manager). It starts the focus without waiting on it, as it starts
  other actions, and holds its own refreshes from a swipe's first finger to its landing: a refresh in between
  would record the app Niri's snap focused as a Group's chosen app. One landing runs at a time: swipes that end
  while one runs wait in order, and each lands from where the one before it did on the focused display, and from
  where the other displays were when it began, or where a landing since then moved them. A swipe that has waited 5 s (a landing held up on Flow's lock) is
  dropped rather than landed late, counted and logged. It counts swipes, landings and dropped swipes in its stats,
  and logs each swipe with whether it began during a landing and whether it ended during one.
- **`modules/flow.nix`:** the udev rule, and libinput's library path for the controller.
- **Nothing changes in `pin_store.py`:** the places, their order and which place Super+N reaches stay as they are.

## Test (in the guest)

`tests/niri_swipe_places_smoke.py`, run by `tests/run_swipe_places_smoke.sh` under the screen lock. Like F-007's
swipes, it makes a uinput touchpad with `tests/uinput.py`, which goes through libinput's own gesture recogniser, as the
real touchpad's events do. It runs the installed shell's file and the installed controller, with isolated state, so
the swipe is read by the code a machine runs.

**The places,** on one 1280×800 display, each app a Foot window painted one colour:
1. A Figma-like app, full screen.
2. A side-by-side Group of three apps, the communication apps.
3. A browser-like app, full screen.
4. A stacked Group of two apps.

**The swipes:** 39 landings on those places, 21 right and 18 left: normal (1600 pad units over 24 steps), quick flicks,
slow drags, half swipes, swipes short of the set distance (which must stay), two quick swipes in a row (which must
move two places), and three flicks back to back (three places), the later ones beginning while a landing runs. **Keys:** Super+1 to Super+4, thirteen presses, in the same run.

**From a Layer** (`--layer`): a Foot window made a Layer over Figma and focused, then a flick and a half swipe right
(which must land on the Group, from the space beneath) and a short one (which must leave the Layer focused and Figma
whole). Last, Figma is focused for a second, so Niri records its focus; Super+3 goes to the browser, the Layer is
focused as soon as Niri reports the browser focused, and a flick right must land on the fourth place. Niri records a
window's focus only once it has held it for 750 ms (its window switcher's wait), so its record still says Figma.

**A second display** (`--displays`): Virtual-2 switched on through sysfs with three full-screen apps, and focus on the
first display. With the pointer on Virtual-2: a normal swipe and a flick right, which must land one place on on
Virtual-2; a half swipe, which Niri snaps back; and a swipe right from Virtual-2's last app. The last two must move
nothing, and in every case the first display must stay as it was. Then, with the pointer on the first display, the
known limit: a half swipe right from the browser, which Niri snaps back, must stay on the browser. Last, with a Layer
on the first display: a flick from it over Figma must land on the Group, and a half swipe from it over the browser,
which Niri snaps back, must stay with the Layer focused; and with a Layer as Virtual-2's active window and focus on
the first display, a swipe on Virtual-2 must leave the first display as it was (the second known limit).

**How a landing is judged.** Niri 26.04's IPC gives no position for a tiled window (`tile_pos_in_workspace_view` is
set for floating windows only), so the test reads the screen: once the focus and the screen have been still for 0.4 s,
it takes a row of pixels across the display with `grim` and counts each colour. A landing is on target when the
focused window is in the expected place, that place fills at least 95% of the row, each app of the Group at least a
quarter of it, and any other place no more than 4 px (Niri's rounding of thirds leaves a 2 px sliver). With a Layer
up, the row is read below it, at 85% of the height.

**Results, 12 December 2026,** on the branch's build installed in the guest (73b0f00, with main's b03827c merged in;
`guest-final.log`): every landing was where expected, 52 swipe landings (55 swipes: 34 landings right, 18 left) and 29
Super+N presses, the three known-limit cases among them. From the fingers lifting to the screen being still took 333 ms
at the median and 431 ms at most, Niri's animation included; with the landing switched off, Niri's own snap took 316 ms
at the median (at 0be4dfe). No landing showed Niri's snap winning the race in *Against*. The installed controller and
the smoke's both watched the graphical session (1, Wayland, seat0), which logind called active, while the smoke ran in
its ssh session (1227); no swipe was dropped. Two of the back-to-back flicks began while a landing ran and started from
where it landed (the controller's log); none ended during one. In the *`focus-tiling`* switch-off's run at 0be4dfe,
where a landing took 5 s, two swipes ended during one and landed where expected, on one display; the two-display
handling of a swipe that waited (below) is shown by unit tests only. With a Layer focused over Figma on the first
display, a swipe on Virtual-2 landed there and the Layer stayed the first display's active window. The controller used
0.02% of a core with the touchpad still and 2.9% while one finger moved the pointer for a minute (65 strokes of about
100 motion events, each waking it; at 0be4dfe).

Earlier runs: at 0be4dfe (`guest-run-0be4dfe.log`) and 3817307 (`guest-run-3817307.log`) the same cases landed, with
the same counts. At eed53e7 the
installed controller watched session 607, a session that had already ended, as it took `XDG_SESSION_ID` from the user
manager's environment; the smoke refused to run, and the controller now asks logind instead. At 5d2513a, on 10
December, the controller had the ssh session's id, which logind calls active whatever the seat shows.

**The known limits, shown.** With two displays, Floe goes by which display's active window Niri changed, as Niri's IPC
doesn't say where the pointer is.
- A swipe that Niri snaps back changes no display's active window, so Floe can't tell a half swipe on the focused
  display from one on the other display, and moves nothing. The half swipes from the browser on the first display,
  with and without a Layer, stayed on the browser; with one display they land on the next place. Landing them on the
  focused display instead would move that display for every swipe on the other one that Niri snaps back or that has
  no place to go (the *ambiguous* neutralisation below).
- A Layer that is the active window of the display without focus stays its active window when Niri's gesture moves
  the columns beneath it, and asking what moved (`focus-tiling`) would move focus to that display. So nothing moves
  but Niri's own snap there: on Virtual-2 it ended on the next app, whole, as Virtual-2's apps each fill the display;
  over a side-by-side Group it can stop inside it.

**The fix neutralised,** symbols kept, each a run of the same smoke on the same installed build. The counts are
0be4dfe's (`guest-run-0be4dfe.log`, `landings-neutral-*.json`). Its *`focus-tiling`* and *no space beneath* runs had landings of 5 and 7.6 s, likely from
the host's load, and the guest was paused for 11 hours (the Mac slept) between the *no space beneath* and *record*
runs (their output is dated 19:19 and 06:18), so only each run's own failure is counted from those three. The
screenshots are 3817307's, which ran undisturbed (`guest-run-3817307.log`, `guest-run-3817307.sh`): the same
switched-off parts failed, with the counts the bullets give where they differ.
- **The controller starts `true` instead of `flow-spaces navigate`:** 35 landings off target. Niri stopped inside the
  Group (a third of Figma, two of its apps), flicks passed two or three places, slow and half swipes stopped in the
  Group, two quick swipes stopped in it, swipes from a Layer ended on the fourth place or inside the Group, and on
  Virtual-2 Niri's snap stood, with focus left on the first display. Keys stayed on target, and so did the three
  back-to-back flicks, where Niri's own snap happened to end on the fourth place.
- **`focus_space` focuses only the app, not the Group's ends first:** 9 off (8 at 3817307; the extra one, a short
  swipe from the Group, came before any slow landing). Super+2 twice and seven swipes onto the Group showed Figma's last two thirds and one app of the Group, since Niri scrolls only as far as the focused column
  needs.
- **No display's active window is seen to change:** 4 off. The swipes on Virtual-2, with and without a Layer focused on
  the first display, and the flick from a Layer on the first display moved nothing.
- **Ambiguous: with nothing changed, the swipe lands on the focused display anyway:** 5 off. The half swipe on
  Virtual-2 and the swipe from its last app each moved the first display from Figma to the Group, and the three
  known-limit cases came out the other way: the two half swipes on the first display landed on the fourth place, and
  the swipe under Virtual-2's Layer moved the first display.
- **No `focus-tiling` beneath a Layer on the focused display:** 1 off. With Virtual-2 on, the flick from the Layer
  over Figma moved nothing.
- **A swipe on the other display doesn't give the Layer back the focus `focus-tiling` took:** the swipe on Virtual-2
  with a Layer focused over Figma landed there, but the first display's active window was then Figma, not the Layer
  (at 3817307 and 0be4dfe). At 0be4dfe the Super+1 after it also missed. Only focus differs, so the screenshots are
  the same as the branch's.
- **No space beneath a Layer:** the swipes from the Layer that should have moved (flick, half, and the flick raised at
  once) kept Niri's snap, 3 off at 3817307; at 0be4dfe the short one from the Layer also stopped with part of the
  Group in view (4).
- **The space beneath a Layer from Niri's record of focus, not the controller's:** 1 off. The flick from the Layer
  over the browser landed on the Group, the place after Figma (at 0be4dfe after the pause, with a Super+1 also off).
- **A swipe that begins while a landing runs starts from where Niri is now and lands at once, beside that landing:**
  not shown. At 3817307 the three flicks still landed on the fourth place (`guest-queue-3817307.log`); at 0be4dfe,
  after the pause, one stopped on the browser. The first form of this neutralisation, at 3817307, passed the waiting
  marker on to `navigate` and stopped the controller with a TypeError (`landing-queue-crash-shell-3817307.log`), which
  isn't counted either; it did show that one flick ended during a landing. The waiting is shown by the unit tests.
- **The controller watches the session in its environment:** the smoke refused to run: the controller watched the ssh
  session (754), not the graphical one (1).

The unit tests catch 90 neutralised behaviours of the controller, the reader and `navigate`, one at a time
(`unit-mutants.log`): 88 by a failing test, and two (no swipe deadline; a touchpad error escaping the loop) only by
the crash they cause, which is the behaviour they remove.

**The set distance.** The guest's uinput touchpad gives about 9.7 of libinput's units per millimetre (a 1600-unit swipe
travelled 386, a 500-unit one 99, a 260-unit one 34). The set distance is 60 units, about 6 mm, and the short swipes of
34 stayed.

**Not shown:**
- The trial's Intel MacBook Air touchpad (the kernel's bcm5974 driver, through libinput): untested on the Air. Its
  units per millimetre, palm rejection, jitter and acceleration are not the uinput touchpad's.
- A real second monitor through the dock (Virtual-2 is virtio-gpu's).
- The controller's CPU on the Air: 0.02% and 2.9% of a core are the guest's, on its host's processor.
- Typing and the window switcher. Floe's libinput sees no keyboard, so libinput's disable-while-typing, which keeps a
  palm's touch from moving the pointer just after a key, doesn't apply to Floe's reading: a three-finger swipe that
  Niri ignores just after typing is landed by Floe. Floe also lands swipes while Niri's window switcher is open,
  which Niri ignores them in. Neither is tried in the guest.
- Switching to another session or a text console: the controller asks logind (`sd_session_is_active`), but the guest
  has one session at the seat (the smoke checks that the controller watches that graphical session, not the ssh
  session it runs in, and that logind calls it active; never inactive). A touchpad plugged in while the session isn't the active one isn't opened until the controller
  starts again.
- A controller busy for longer than a swipe when it begins (a flick lasts about 60 ms): it then reads Niri's events,
  including the snap's, before the swipe's, and lands one place past Niri's.
- Overview and switcher clicks on a Group's app still focus the app alone (`focus-window` from `shell.qml`), so a
  side-by-side Group they bring into view can be cut.

Screenshots and logs: [2026-12-10-swipe-places](../screenshots/2026-12-10-swipe-places).

## Consequences

- A Floe process reads the touchpad. The udev rule is part of the installed system, on the trial's MacBook Air as in
  the guest.
- Swipes follow Floe's idea of a place. Unpinned windows are places too, as they are for Super+Left and Super+Right.
- If Niri gains gesture binds upstream, C's one-owner design becomes possible without a patch. B's reader is then
  replaced by binds, and `navigate` stays.
- The trial's daily log will show whether the short turn on landing matters to the user. That is Comfort, not the bar.
