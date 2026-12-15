# Floe's first hour: a usability audit (December 2026)

**Date:** 15 December 2026. **Build:** main at 35ee537 (system `xz1zxq1a…`), installed on the MacBook Pro's UTM guest
and logged in `/etc/floe-test/installs.log`. **Scope:** findings only. Nothing in Floe was changed; the user picks the
batches to fix (*Fix batches*, at the end).

On their first real use the user hit six usability bugs within minutes (PRs 162 to 165 fixed them). None was caught by
the about 1,450 unit tests or the guest smokes. So this audit uses Floe by hand, as someone who uses macOS every day
would meet it in their first hour: by keyboard, by mouse and by touchpad swipes, on every surface. It then compares
each surface with macOS (Spotlight, Cmd+Tab, Mission Control and Spaces, the Dock, Control Center), and with Omarchy
where that helps, since [ADR-0020](ADR-0020-floe-or-omarchy-trial.md) weighs Floe against Omarchy.

## Summary

After the December fixes every surface opens with its own keys. What a Mac user meets in the first hour is this:
- **Work that doesn't come back.** After one log out, nothing was back: not the windows and not the pinned Group. The
  Desk still said "Your work is right where you left it" (F1). The pause in automatic saving behind it began on a guest
  that earlier test runs had used; I didn't trace its cause.
- **The keyboard trapped by a panel.** Clicking an app while Quick settings is open leaves the panel open, and it still
  has the keyboard: what you type goes nowhere (F2).
- **macOS key habits.** By Floe's configuration (not pressed in apps), Cmd+C and Cmd+V don't copy and paste, and Cmd+L
  locks the screen (F3).
- **The Messages app.** Google Messages doesn't work with the user's iPhone (F4).
- **Gestures.** A three-finger swipe up, Mission Control's gesture, lands on an empty screen (F5).
- **Cmd+Tab.** Super+Tab doesn't behave like Cmd+Tab (F6).

| Severity | Count | Meaning |
|---|---|---|
| 1 | 4 | Blocks the workflow: work lost, typing lost, or an app the trial needs doesn't work |
| 2 | 17 | Slows or confuses: a habit fails, a feature can't be found, a detour is needed |
| 3 | 9 | Cosmetic or minor |

The keyboard-focus inventory finds that Floe needs one written focus rule, built into one shared surface component
rather than repeated in each surface (*Keyboard focus*). The rule is drafted below as a proposed ADR.

### What worked first time

- **Search.** Super+Space opens it with the field focused
  ([07](../screenshots/2026-12-15-usability-audit/07-search-open.png)). Enter opens an app, and Escape gives the keys
  back to the app.
- **The Desk.** Super+H opens it, and Escape closes it.
- **The shortcuts sheet.** It scrolls and filters.
- **The switcher.** Its arrows and Enter work, and so do *Rename*, *Side by side*, *Pin Group* and *Dissolve*.
- **Moving between places.** Three-finger swipes left and right, and Super+Left and Super+Right.
- **Log out.** Super+Shift+E arms it, and Enter within 5 s logs out.

## How it was done

- **The guest.** The MacBook Pro's UTM VM: the user's own first use was there. 1280×800, scale 1, one display, Ethernet
  only, auto-login.
- **Keys and gestures.**
  - Real key presses through a uinput keyboard and a uinput touchpad (`tests/uinput.py`), so Niri's bindings and
    libinput's gestures ran. Keys that `wtype` sends never reach Niri's bindings.
  - `wtype` for typing text.
  - `flow-pointer` for clicks.
- **Readings.** `grim` screenshots, the shell's IPC (`surfaces`, `search_view`, `spaces_view`, `island_state`), and
  `niri msg` for focus.
- **Settings left from earlier runs.** The guest wasn't fresh. Its clock pill was set to *Main screen* (the default is
  *Off*, ADR-0014), automatic saving had been paused since the day before (F1), and pin 01 pointed at a test app no
  longer installed (F13). Findings that depend on these say so.
- **Lock.** Every screen drive held `/tmp/floe-screen.lock`.
- **The focus inventory.** It comes from reading `session/shell.qml`, `session/lock.qml` and
  `tests/niri_focus_walk_smoke.py`, and the riskiest leads were checked on screen (F2, F7, F8).
- **Signed-in apps.** Earlier runs had left Teams, ChatGPT and a Google account signed in on the guest. I used the
  apps only as windows and touched nothing inside them, and I cropped every screenshot that showed account details.
  Google Messages showed its welcome page; I didn't continue past it.

Severity: **1** blocks the workflow; **2** slows or confuses; **3** cosmetic. Severity 1 and 2 findings each give steps,
macOS, Floe, a screenshot and a fix; severity 3 is a table, one line each. Size: **XS** under an hour, **S** about half
a day, **M** one to two days, **L** three days or more, tests and guest checks included.

## What a VM couldn't check

- **The touchpad's feel.** The uinput fingers move in step: no palm, jitter, acceleration or firmware. Whether three
  fingers feel right on the Air's touchpad is open. ADR-0021's swipe thresholds were never tried by a hand.
- **Wi-Fi.** The guest has Ethernet only. Quick settings showed no Wi-Fi rows, and the Wi-Fi page wasn't seen.
- **Bluetooth.** The guest has none ("No Bluetooth").
- **Sleep, resume and the lid.**
- **Battery.**
- **Real displays.**
  - HiDPI and fractional scales: the guest is 1280×800 at scale 1, which is close to the Air's 1440×900 at scale 1.
  - A second monitor: not driven in this pass.
- **The Mac keyboard itself.** That Cmd arrives as Super and Option as Alt is an assumption from how Linux's `hid_apple`
  driver maps Apple keyboards. The Air's function keys (brightness, volume) were not tried.
- **The lock screen, live.** Unlocking the installed lock needs the account's password, which this audit doesn't type.
  The lock and PIN are judged from `lock.qml` and the screenshots of 5 December
  (`docs/screenshots/2026-12-05-lock-pin-root-store/`).
- **Figma itself.** It was not opened. Its speed on Intel HD graphics is ADR-0020's check 7.
- **Notifications from real apps.** The notifications were sent with `busctl`.
- **The app menu.** It is opt-in and was left off (F21).
- **Touch and the on-screen keyboard.**

---

## Severity 1: blocks the workflow

### F1. After a log out nothing came back, and the pause behind it was easy to miss

**Steps.**
1. Open Teams, ChatGPT and Messages, make them a Group named Talk, and pin it.
2. Log out (Super+Shift+E, then Enter).
3. Log in.

**macOS.** With *Reopen windows when logging back in* (the default), the apps and their windows come back. The Dock
keeps every app one click away, open or not.

**Floe.**
- After the log in the screen was empty, with only the clock pill ([33](../screenshots/2026-12-15-usability-audit/33-after-log-out-nothing-back.png)).
- The Desk listed *Talk · Unavailable*, and Super+2 said "This pinned Group is unavailable or no longer one stack"
  ([34](../screenshots/2026-12-15-usability-audit/34-pinned-group-unavailable.png)). The Desk's tagline still said
  "Your work is right where you left it."
- The ways back: Settings offers *Reopen it* for the session set aside
  ([13](../screenshots/2026-12-15-usability-audit/13-settings-saving-paused.png)), which I didn't try; and the Spaces
  switcher, under *Groups needing attention*, offers *Open missing app*, one app per click. After the third click the
  Group was back, side by side ([36](../screenshots/2026-12-15-usability-audit/36-open-missing-app-one-at-a-time.png)).

**Why.**
- Automatic saving had been paused since 14 December, 13:21 (`recovery_state`: `paused: true`).
- Floe says a pause in a toast: when it starts, and at each shell start while it lasts ("Automatic saving is paused.
  Open Settings to review the session", `shell.qml` near line 1767). After that the only place it shows is Settings, far
  down a long page ([13](../screenshots/2026-12-15-usability-audit/13-settings-saving-paused.png)), next to a raw file
  path. Nothing on the screen a user looks at while working says it, and nothing at Log out.
- At the log in, `restore.automatic` found the saved session stale after the pause and set it aside unopened
  (`stale_after_pause`, `session/restore.py`), as designed. Today's Group had never been saved. The shell then says
  "Nothing was reopened; the saved session was kept aside. See Settings" in a toast. I didn't watch for toasts in the
  first seconds after the log in, so I can't say whether it showed; screenshot 33 was taken later.
- A pinned app comes back when its Super+number is pressed (it is launched); a pinned Group whose apps are all closed
  doesn't. It shows *Unavailable*.
- I did not trace what paused saving on 14 December. Earlier test runs on this guest that day replace Flow's state
  files and recovery markers (`docs/screenshots/2026-12-13-demo-film/film.py`), so the pause may be their leftover.
  Whatever the cause, any pause that lasts to a log out leads here.

**Fix (M).**
1. While saving is paused, keep it in view: a mark in the opened Island (and on the clock pill when it is on), and a
   row at the top of Quick settings with *Save session* and *Why*. Say it again at Log out, in the Log out row ("Saving
   is paused: what is open now won't come back. Save first?").
2. A pinned Group whose apps are closed opens them all at once, from its Desk card and from Super+number, as a pinned
   app already does. *Unavailable* should be said only when an app isn't installed.
3. At a log in with a stale session, still reopen the pinned Groups.

### F2. A panel stays open after a click in an app, and keeps the keyboard

**Steps.**
1. Press Super+I.
2. Click in the terminal behind the panel.
3. Type.

**macOS.** Control Center, and every menu, closes on any click outside it.

**Floe.**
- Quick settings stays open.
- Niri reports no focused window, and the typed text went nowhere: not to the terminal, not to the panel
  ([17](../screenshots/2026-12-15-usability-audit/17-quick-stays-after-click-in-app.png)).
- From the code, Notifications and the Spaces switcher behave the same. Only Search, the shortcuts sheet and the app menu
  close on a click outside. The modal Island has its own catcher.
- The user meets this often: open Quick settings to change the volume, then click back into Figma.

**Fix (S).** Give every surface that takes the keyboard a click-away, as the Super+B Island has: a full-screen catcher
under it (`flow-island-catcher`) whose click closes the surface and goes no further, like a menu (ADR-0014). A
layer-shell catcher can't pass the click on to the app below. Passing it on would need the surface to take the keyboard
`OnDemand` and close when it loses it, with no catcher. That is a larger change, and Niri's handling of it would need
checking first. This is rule 2 of the focus ADR below.

### F3. macOS key habits: Cmd+C and Cmd+V do nothing, and Cmd+L locks the screen

**Why severity 1.** Ctrl+C still works, so by the rubric this is a habit that fails. It is ranked 1 because it is hit
in every app every few minutes, and because the choice moves Floe's own binds and the sheet, so it has to be made
before the Air install.

**Steps.** In any app, press Cmd+C, Cmd+V, Cmd+Z, Cmd+S, Cmd+W, Cmd+T or Cmd+F. In the browser, press Cmd+L for the
address bar.

**macOS.** These are the most-used keys on a Mac.

**Floe.**
- On Linux, apps use Ctrl for these keys. Cmd arrives as Super, and Floe has no remapping (`modules/flow.nix`).
  Super+C and the other Super+letter keys reach the app, which ignores them.
- Floe also binds keys that a Mac user's hands press for other things (`session/niri.kdl`):

| Keys | Floe | macOS |
|---|---|---|
| Super+L | Locks the screen | The address bar in a browser |
| Super+H | Desk | Hide the app |
| Super+M | The app menu (off by default, so nothing) | Minimise |
| Super+N | Notifications | New window or document |
| Super+P | Pin | Print |
| Super+K | Search | Link in docs; quick switcher in chat apps |
| Super+Q | Close the focused app | Quit the app (close enough) |
| Super+O | Overview | Open a file |
| Super+1–9 | Pinned places | Browser tab 1–9 |
| Super+Left, Super+Right | Previous or next place | Start or end of the line in a text field |
| Super+Minus, Super+Equal | Narrower or wider column | Zoom out, zoom in |

- I did not press these keys in apps during the audit: the conflicts follow from `session/niri.kdl` and the absent
  remap. The sheet lists the binds; screenshot 27 shows its first section, with Super+1–9, Super+P and Super+Q
  ([27](../screenshots/2026-12-15-usability-audit/27-shortcuts-sheet.png)).

**Omarchy.** It binds Super+C, Super+V and Super+X to copy, paste and cut in every app, the terminal included
([manual](https://learn.omacom.io/2/the-omarchy-manual/105/universal-clipboard)).

**Fix (M to L, a decision first).** Write a short ADR for Floe's keyboard model. Two options:
- **(a) Mac-style.** Cmd+letter in apps becomes Ctrl+letter, through a remapper such as keyd or xremap with
  per-app exceptions for terminals. Floe's own keys move to Cmd+Ctrl or Option combinations, and lock becomes
  Ctrl+Cmd+Q as on macOS.
- **(b) Omarchy-style.** Universal Super+C, Super+V and Super+X only. Lock moves off Super+L.

Either way, free at least Super+L, Super+H, Super+N and Super+M. The user should choose before the Air install, because every
bind and the shortcuts sheet follow from it.

### F4. The trial's Messages app doesn't work with an iPhone

**Steps.** Open Messages in the talk place and try to see the iPhone's messages.

**macOS.** Messages carries iMessage and, through the iPhone, SMS.

**Floe.**
- The talk place's third app is Google Messages for web: `webApp "Messages" "https://messages.google.com/web/"`,
  `modules/flow.nix:499`, chosen in [ADR-0022](ADR-0022-trial-apps.md).
- Google Messages for web pairs only with an Android phone running Google Messages (Google's own requirement). The
  guest shows its welcome page ([38](../screenshots/2026-12-15-usability-audit/38-google-messages-welcome.png)); I
  didn't go on to the pairing page. The user has an iPhone, so one of the three apps in the talk place does nothing.
  The user asked for Google Chat or similar.

**Fix (S).** Swap the web app for the user's pick: Google Chat (`https://chat.google.com/`), which the demo film already
used as a stand-in. Change:
- `modules/flow.nix:499`, with the desktop entry's name;
- ADR-0022 where it names Messages (its lines 10, 46, 117 and 290), plus a note that no Linux web app carries
  iMessage or the iPhone's SMS;
- the comment naming the app ID in `session/notify_sender.py:13`;
- the tests that name the app ID or host: `tests/niri_trial_apps_smoke.py:88`, `tests/test_notify_sender.py` and the
  comment in `tests/niri_notify_to_place_smoke.py:51`.

---

## Severity 2: slows or confuses

### F5. A three-finger swipe up lands on an empty screen, and a four-finger one opens Niri's overview

**Steps.** With apps open, swipe up with three fingers, then with four.

**macOS.** Three fingers up is Mission Control; down is App Exposé or nothing.

**Floe.**
- Three fingers up is Niri's vertical workspace gesture. It moves to the empty workspace below, and the screen goes
  blank ([31](../screenshots/2026-12-15-usability-audit/31-three-finger-up-empty-workspace.png)). Three fingers down
  brings the apps back.
- Four fingers up opens Niri's own live overview, unstyled, which is not Floe's Overview
  ([30](../screenshots/2026-12-15-usability-audit/30-four-finger-up-niri-overview.png)). Floe's Overview is Super+O.
- So Floe has two overviews and no gesture for its own. Both gestures are Niri's (ADR-0021).
- Three fingers left and right moved between places as they should.

**Fix (L; blocked upstream).** ADR-0021 records that three and four fingers are Niri's and can't be turned off or
bound today: the option to turn off the workspace-switch gesture (niri pull request 4824) and gesture binds (pull
request 3771) aren't merged. `session/swipe.py` reads the swipe alongside Niri; it can't stop Niri acting on it.
Options:
- carry pull request 4824 as a patch to Niri, turn the vertical gesture off, and let `swipe.py` open Floe's Overview on
  three fingers up;
- or, until then, open Floe's Overview when Niri's overview opens (its state is in Niri's IPC) and close Niri's; this
  needs a guest check that it doesn't flicker;
- or wait for upstream, and say in the shortcuts sheet that the Overview is Super+O.

### F6. Super+Tab isn't Cmd+Tab

**Steps.** Hold Super, press Tab, press Tab again, release Super.

**macOS.** Cmd+Tab opens on the previous app (most recently used). A quick Cmd+Tab flips between two apps, and
releasing Cmd switches.

**Floe.**
- The switcher opens on the current space
  ([20](../screenshots/2026-12-15-usability-audit/20-switcher.png)).
- With Super still held, a second Tab left the switcher open. I didn't record which card it selected. By the code,
  Niri's Super+Tab bind runs `toggleSwitcher`, which closes an open switcher (`shell.qml` near line 1951), so the
  second press likely reached the switcher as a plain Tab instead; this needs a recheck.
- Releasing Super does nothing. The switcher stays open
  ([21](../screenshots/2026-12-15-usability-audit/21-super-released-switcher-stays.png)) until Enter or Escape.
- So going back to the last app takes Super+Tab, an arrow key and Enter.

**Fix (M).**
- When the switcher is opened by Super+Tab, select the most recently used other space.
- Super+Tab again moves on, and Shift moves back. `toggleSwitcher` then mustn't close an open switcher.
- Releasing Super chooses. The switcher has the keyboard, so it can see the release, but Super may be released before
  the switcher's surface is mapped (a quick flip), so the release has to be checked when it maps.
- Opened by a click, it stays as it is now.

### F7. Two surfaces at once, with the keys going to the hidden one

**Steps.**
- Open Search, then press Super+I.
- Or open Search, then press Super+Tab.

**macOS.** One system surface at a time. Opening Control Center closes Spotlight.

**Floe.**
- Both stay open. Quick settings, or the switcher, is drawn over Search, while typing still goes to Search underneath
  ([16](../screenshots/2026-12-15-usability-audit/16-search-and-quick-at-once.png),
  [35](../screenshots/2026-12-15-usability-audit/35-search-and-switcher-at-once.png)).
- From the code, `toggleQuickSettings`, `toggleNotifications`, `toggleSwitcher` and `toggleDesk` close some surfaces but
  not Search.

**Fix (S).** One `openSurface(name)` that closes every other surface first, except the pairs declared to stack (Search or
the shortcuts sheet over the Desk). This is rule 1 of the focus ADR.

### F8. An Island opened by a click takes no keys, and its row has no arrow keys

**Steps.**
1. Click the clock pill, or push the pointer against the top edge.
2. Press Escape, then Tab.
3. Then open the Island with Super+B instead, and press Tab and Right.

**macOS.** A menu-bar menu or Control Center opened by a click takes the keyboard: Escape closes it, and the arrows move.

**Floe.**
- Opened by a click: Escape, Tab and Enter do nothing, and the Island stays open
  ([02](../screenshots/2026-12-15-usability-audit/02-island-by-click.png)). This is by design: the Island takes the
  keyboard only when Super+B opened it (`shell.qml`, the Island's `keyboardFocus`).
- Opened with Super+B: Tab reaches *floe.*, but Right does nothing
  ([03](../screenshots/2026-12-15-usability-audit/03-island-arrows-do-nothing.png)).

**Fix (S).**
- A click-opened Island takes the keyboard on demand: Escape closes it, and Tab or an arrow key enters it.
- Left and Right move along its row.

### F9. Search doesn't know the words a Mac user types

**Steps.** In Search, type *terminal*, *browser*, *web*, *wifi*, *bluetooth*, *display*, *sound*, *volume*, *dark*,
*appearance*, *term*, *sleep*, *shut down*, *logout*, *preferences*, or a sum like *12*8*.

**macOS.** Spotlight finds Terminal, Safari, each System Settings pane by its name (Wi-Fi, Bluetooth, Displays, Sound,
Appearance), Sleep, Shut Down and Log Out, and does arithmetic.

**Floe.**
- Each of those words says "Nothing matches"
  ([08](../screenshots/2026-12-15-usability-audit/08-search-term-nothing.png)).
- Foot is found only as *foot*, and Firefox only as *firefox*.
- Settings are reached only through *settings*, which offers Flow Settings and Quick Settings.
- *Restart* and *lock* work. Suspend is called Suspend; macOS calls it Sleep.

**Fix (S to M).**
- Match the desktop entries' GenericName and Keywords (Foot's GenericName is Terminal).
- Add one row per Quick settings and Settings section, with synonyms (Wi-Fi/wifi/network, Displays/screen/monitor,
  Sound/volume, Appearance/dark/light, Lock screen/PIN).
- Add the aliases Sleep, Shut Down and Log Out (as one word too).
- Arithmetic can wait.

### F10. In the Overview a click only selects, and the card slides away under the pointer

**Steps.** In the Overview (Super+O), click a card that isn't selected, then click again.

**macOS.** One click in Mission Control goes to the window.

**Floe.**
- The first click selects the card and slides it to the centre
  ([18](../screenshots/2026-12-15-usability-audit/18-overview.png),
  [19](../screenshots/2026-12-15-usability-audit/19-overview-click-only-selects.png)).
- The second click, at the same place, lands on empty space or another card. A double-click does go to the card
  (`onDoubleClicked`), but nothing says so.

**Fix (XS).** A click on a card goes to it. The wheel and the arrow keys still only select.

### F11. Notifications: Clear all is the first Tab stop, and banners take no clicks

**Steps.**
1. Get two notifications. A banner shows.
2. Click the banner.
3. Open Notifications (Super+N) and press Tab, then Enter.

**macOS.** Clicking a banner opens the app at that message, and hovering shows its actions. Clearing is per app or
per notification.

**Floe.**
- The banner takes no input at all: `mask: Region {}`
  ([14](../screenshots/2026-12-15-usability-audit/14-banner.png)).
- In the panel, the first Tab lands on *Clear all*
  ([15](../screenshots/2026-12-15-usability-audit/15-notifications-tab-clear-all.png)), and Enter cleared both
  notifications at once, with no undo.
- From the code: after a dismiss, the list is rebuilt and focus goes back to the top.

**Fix (S).**
- A banner click opens the notification. `openNotification` already focuses the sender. This amends ADR-0014, which
  decided that a banner takes no clicks so that a click there is the app's: a decision for the user.
- The first Tab stop is the newest notification, and *Clear all* comes last.
- After a dismiss, focus moves to the next notification.

### F12. A failed Super+number opens Settings, with no error shown

**Steps.** Open Settings once (for example through Quick settings → Displays), close it, then press Super+1 on a pin
that can't open.

**macOS.** A Dock item whose app is gone shows a question mark, and a click says the app can't be found.

**Floe.**
- A space action's error opens the Desk to show it.
- The Desk keeps `settingsOpen` from last time, so it opens on Settings, where the error isn't drawn
  ([26](../screenshots/2026-12-15-usability-audit/26-super1-opens-settings.png)).
- The error, "No matching installed application for this pin", was only in the IPC.
- Super+H also reopens Settings rather than the Desk's home.

**Fix (XS).** Opening the Desk for an error, or from Super+H, shows its home. Or Settings shows `spacesError` too.

### F13. A stale pin says "Open"

**Steps.** Open the Desk and look at pin 01, then choose it.

**macOS.** The Dock's question mark (see F12).

**Floe.**
- Pin 01, *floe@floe-test: ~*, belongs to an app ID (`floe-test-b`) that is no longer installed.
- Its card reads *Open* ([04](../screenshots/2026-12-15-usability-audit/04-desk.png)), Search lists it as *Pinned space ·
  Open*, and choosing it fails (F12).

**Fix (XS).** Say *Not installed*, with *Unpin* beside it.

### F14. Making the talk place a Group takes many clicks, and the buttons move between them

**Steps.** Make Teams, ChatGPT and Messages a side-by-side Group, name it, and pin it.

**macOS.** Split View takes two windows in two clicks. Stage Manager groups apps by dragging one onto another.

**Floe.**
1. *Stack with next* twice.
2. *Create Group*.
3. *Side by side*.
4. *Rename*.
5. *Stack* again, because a side-by-side Group can't be pinned: its button reads *Stack to pin* and is disabled
   ([25](../screenshots/2026-12-15-usability-audit/25-side-by-side-stack-to-pin.png)).
6. *Pin Group*.
7. *Side by side* again.

Along the way:
- **Two windows of one app.** *Create Group* is offered for them, then refused in red: "Group members must be distinct
  apps" ([22](../screenshots/2026-12-15-usability-audit/22-create-group-refused.png)). That error was still shown
  minutes later, when the switcher was opened again
  ([23](../screenshots/2026-12-15-usability-audit/23-old-error-still-shown.png)).
- **Buttons move.** Every layout change rearranges the Group card's buttons, and showing or hiding an error moves the
  whole row ([24](../screenshots/2026-12-15-usability-audit/24-group-card.png)). My second click at the same place
  pressed *Tabs / stack* instead of *Pin Group*.
- **Terms.** *Stack*, *Tabs / stack*, *Group*, *Layer* and *space* are five words for one person to learn in the first
  hour.

**Fix (M).**
- One *Make Group…* action that takes the focused app and the next ones, and asks *Side by side* or *Stacked*.
- *Pin Group* in either layout: status line F-005 says a pinned side-by-side Group already comes back after a reboot.
- Buttons that keep their places.
- *Create Group* shown only when it can work.
- Errors cleared when the switcher closes.

### F15. A Group whose apps are all closed can't be dissolved

**Steps.** Close every app of a Group, then open the switcher and try to dissolve it.

**macOS.** A Dock item or a Stage Manager set is removed without opening anything.

**Floe.** In the switcher a Group whose apps are all closed offers only *Open missing app*
([37](../screenshots/2026-12-15-usability-audit/37-closed-group-no-dissolve.png)). To get rid of it, open all of its
apps, then dissolve it, then close them.

**Fix (XS).** *Open all* and *Forget Group* on that card.

### F16. Settings is one long page that opens in the middle

**Steps.** Open Settings from the Desk, or Displays from Quick settings.

**macOS.** System Settings has a sidebar of sections, and each opens at its top.

**Floe.**
- One scrolling page of prose. It opens wherever it last revealed something, here Session recovery
  ([13](../screenshots/2026-12-15-usability-audit/13-settings-saving-paused.png)).
- Quick settings' *Displays* row closes the panel and jumps into the full-screen Desk, to Displays & Docks
  ([12](../screenshots/2026-12-15-usability-audit/12-displays-opens-settings.png)).
- That section has no resolution, scale or arrangement control: "set in Niri's configuration for now".
- It shows a raw state-file path, and an *Off · Unknown display* that isn't explained.

**Fix (M to L).**
- Sections with a list beside them, each opening at its top.
- Displays gets scale and arrangement for an external monitor, which ADR-0020's check 8 needs.
- Plain words in place of paths.

### F17. A Layer stays over every space

**Steps.** Open Firefox as a Layer over the talk place, then Super+Right to the next place.

**macOS.** A window belongs to one Space and stays behind when you move, unless it is set to all desktops.

**Floe.**
- The Layer comes along, floating over the next place too
  ([29](../screenshots/2026-12-15-usability-audit/29-layer-over-every-space.png)). Floe's places are columns of one Niri
  workspace, and a floating window belongs to the workspace.
- The status (F-006) calls a Layer "a compact floating window over the current space".

**Fix (M, a decision).** Either a Layer belongs to its place, hidden when you leave and shown when you return, or it is
said to float over every place. Then make the Island and the docs match.

### F18. The first screen says nothing

**Steps.** Log in for the first time.

**macOS.** The Dock and the menu bar show at once where the apps, settings and windows are.

**Floe.**
- An empty dark screen. The guest showed a small clock pill
  ([01](../screenshots/2026-12-15-usability-audit/01-first-screen.png)), but the pill is off by default (ADR-0014), so
  a real first log in shows nothing at all. Hovering the bottom edge shows nothing: the home indicator appears only
  with a touchscreen.
- Nothing says that Super+Space searches or that Super+H is the Desk. The Island opens from the top edge (a push and a
  150 ms rest) or Super+B, and nothing hints at either. Its row has *Apps*, *Overview* and *Desk*, but no Search
  ([02](../screenshots/2026-12-15-usability-audit/02-island-by-click.png)).
- The user's original report included "couldn't find how to open the Overview".

**Fix (S).**
- At the first log in, and until dismissed, show the Desk with a three-line *Start here*: Super+Space, Super+H,
  Super+O.
- Put a Search entry in the Island's row.

### F19. The Desk's search box doesn't take typing, and Tab starts in the Island

**Steps.** Open the Desk (Super+H) and type, then press Tab.

**macOS.** Launchpad filters as you type.

**Floe.**
- Typing does nothing ([06](../screenshots/2026-12-15-usability-audit/06-desk-typing-does-nothing.png)). The box is a
  button that opens Search.
- Its hint says *Super K*, not Super+Space.
- The first four Tabs walk the Island's row at the top
  ([05](../screenshots/2026-12-15-usability-audit/05-desk-tab-starts-in-island.png)) before the search box.

**Fix (S).**
- A printable key on the Desk opens Search with that key typed.
- The first Tab goes to the search box.
- The hint shows Super Space.

### F20. Quick settings and other panels have no arrow keys

**Steps.** Open Quick settings (Super+I), press Tab, then Down.

**macOS, GNOME.** GNOME's Quick Settings moves between tiles with the arrows. In macOS menus the arrows move between
items.

**Floe.**
- Down does nothing ([11](../screenshots/2026-12-15-usability-audit/11-quick-down-does-nothing.png)).
- Only Tab moves, through about 15 stops.
- From the code, rows take no Up or Down in Quick settings, Notifications, the Desk's pins and tools, the Island's row
  and the app menu. Left and Right work inside a few choices: Quick settings' Power mode, and the Desk's Appearance and
  Accent. The Overview, the switcher, Search and the sheet take arrows throughout.

**Fix (S).** Up and Down move between rows; Left and Right move within a row. This is rule 4 of the focus ADR.

### F21. Super+M does nothing by default

**Steps.** Press Super+M (no screenshot: nothing happens).

**macOS.** Cmd+M minimises the window.

**Floe.**
- The shortcuts sheet lists *The focused app's menu · Super+M*.
- The app menu is off unless Settings → *Experimental application menu* is on, so the key does nothing, silently.

**Fix (XS).** While the app menu is off, a toast says where to turn it on. Or the sheet marks the row *off*. Also see
F3.

---

## Severity 3: cosmetic or minor

| | Finding | Screenshot | Fix (size) |
|---|---|---|---|
| F22 | *Selected* and *focused* look the same: a light ring on *Balanced*, *Dark · Polar Night*, the current Group member and the selected Overview card, as on the control Tab is on. | [10](../screenshots/2026-12-15-usability-audit/10-quick-settings.png), [18](../screenshots/2026-12-15-usability-audit/18-overview.png) | Selected: a filled tint; focused: the ring (XS) |
| F23 | When the clock pill is on (it is off by default), it sits over the top centre of every app, over a window's title or a toolbar. A click there opens the Island, not the app. | [09](../screenshots/2026-12-15-usability-audit/09-clock-pill-over-title.png) | Hide it over a focused window's title bar, or move it into a reserved strip (S) |
| F24 | Quick settings: Bluetooth's *On* button sits under Microphone's *Mute*, beside the row rather than in it, Bluetooth's divider stops short, and *Power mode* has no gap above it. | [10](../screenshots/2026-12-15-usability-audit/10-quick-settings.png) | Layout (XS) |
| F25 | Search lists each app twice when you type its name, once as *Open as Layer*, plus Foot Client and Foot Server. Apps doesn't. | — | Layer as a modifier on the row (for example Alt+Enter); hide server and client entries (S) |
| F26 | The web apps (ChatGPT, Figma, Teams, Messages) have a placeholder square for an icon in Search and Apps. Apps is a list, not Launchpad's grid. | [28](../screenshots/2026-12-15-usability-audit/28-apps-list.png) | Fetch each site's icon at install (S) |
| F27 | Overview and switcher cards show only titles, so several terminals read the same; no app icon. | [18](../screenshots/2026-12-15-usability-audit/18-overview.png), [20](../screenshots/2026-12-15-usability-audit/20-switcher.png) | App icon and name on every card (S) |
| F28 | The Overview's button bar changes width as *Pin space* comes and goes. Its *↓ Your desk* button and the *↑ Again to reveal your desk* hint point opposite ways. | [18](../screenshots/2026-12-15-usability-audit/18-overview.png), [19](../screenshots/2026-12-15-usability-audit/19-overview-click-only-selects.png) | A fixed bar; one direction (XS) |
| F29 | Log out's confirmation disarms itself after 5 s (`searchArmTimer`) with only a change of wording. An Enter after that arms it again rather than logging out. | [32](../screenshots/2026-12-15-usability-audit/32-log-out-asks.png) | Keep it armed while Search is open, or show the countdown (XS) |
| F30 | The lock screen: from `lock.qml`, after one Tab onto *Use PIN / Use password*, Tab may not return to the field (a `TextInput` takes no Tab focus by default). Inferred, not seen live. | [pin-keypad-dark](../screenshots/2026-12-05-lock-pin-root-store/pin-keypad-dark.png) (5 December) | Check it in the next lock run; `activeFocusOnTab: true` (XS) |

---

## Keyboard focus

### How each surface takes the keyboard and gives it back

From `session/shell.qml` at 35ee537. **[seen]** marks what this audit saw on screen.

| Surface | Takes the keyboard | Focus on open | Keys | Closing | Click outside |
|---|---|---|---|---|---|
| Desk (with Settings) | Exclusive, except None while Notifications, Quick settings, Search or the sheet is open | `takeKeys(deskKeys)` | Esc, Tab, Enter; arrows only in Appearance and Accent | Niri gives the keys back | Full screen |
| Island, Super+B | Exclusive only when opened by the shortcut | `takeKeys(islandKeys)` | Esc, Tab; no arrows **[seen]** | Niri | A catcher closes it |
| Island, by click or the edge | **None** **[seen]** | — | none | Closes when the pointer leaves | — |
| Quick settings, Notifications (SystemPanel) | Exclusive while shown | `takeKeys(panelKeys)` | Esc, Tab, Enter; Left/Right in Power mode; no Up/Down **[seen]** | Niri | **Stays open and keeps the keys [seen]** |
| Wi-Fi, Bluetooth pages | the panel's | Back, by keyboard | Enter in the password field | back to the row | as the panel |
| Notification banner | None, and no input at all | — | — | — | Takes no click |
| Overview | Exclusive | `takeKeys(overviewKeys)` | Esc, Left/Right, Up = Desk, Enter, Home/End | Niri, or the chosen space | Full screen; a click selects **[seen]** |
| Spaces switcher | Exclusive | `takeKeys`, then `restoreFocus` (`switcherFocusKey`) | Esc, arrows, Home/End, Tab, Enter | Niri | **No catcher** |
| Search, Apps | Exclusive | the field | typing, Up/Down, Enter, Shift+Enter, Esc | Desk below, or Niri | The shade closes it |
| Shortcuts sheet | Exclusive | the field | typing, Up/Down, PgUp/PgDn, Esc | Desk below, or Niri | The shade closes it |
| App menu | Exclusive | `takeKeys(appMenuKeys)` | Esc, Tab, Enter; no arrows | Niri | Closes |
| Lock (`lock.qml`) | the session lock | the field (`focus: true`) | Enter, Esc clears, letters switch to the password | unlock | — |

The pieces Floe already has:
- **`takeKeys` and `KeySink`.** A surface opens with its focus on an invisible sink, not on a control remembered from
  last time. This fixed the Overview's Enter bug (PR 163).
- **`switcherFocusKey`.** The switcher puts focus back after a refresh rebuilds its cards.
- **`reveal()` and `focusRoom`.** Keyboard focus scrolls a control into view, ring included.
- **FocusScope.** Each of the eight shell surfaces with keys is a `FocusScope`, which remembers the control that last
  had focus. That memory handed Enter to Quick settings in the Overview bug, and is why `takeKeys` moves focus to the
  sink on every open (the comment above `takeKeys`, `shell.qml` near line 2590).
- **Rules in comments.** Many comments state rules: one surface at a time, a panel opens with its own keys, a
  control never disables itself while focused, held keys act once, and more.

What is missing:
- **One surface at a time is not enforced** (F7).
- **Click-away exists for some surfaces only** (F2).
- **A surface opened by mouse may take no keys** (F8).
- **Arrows work on some surfaces only** (F20).
- **Focus is restored after a rebuild only in the switcher.** Notifications and the Desk's pins lose it (F11).

### Does Floe need one written focus rule? Yes

The six bugs of the first use, and F2, F7, F8, F11 and F20 here, are one class: each surface decides on its own how
it takes the keyboard, gives it back and closes. The rules exist, but as comments spread across 7,000 lines, and every
new surface has to remember all of them.

A written rule alone would make a hand-kept list. The rule should live in one shared QML component, `FloeSurface`, that
every surface uses. Then the test checks that each layer window that takes the keys is a `FloeSurface`; a reviewer
doesn't have to check each surface against a list.

### Proposed: ADR-0025, one keyboard-focus rule for Floe's surfaces

> **Status:** Proposed (draft in the usability audit of 15 December 2026). Amends ADR-0014 for the Island opened by a
> click and, if the user agrees, for banners that take a click (F11).
>
> **Context.** Floe's surfaces are separate layer windows that each take the keyboard their own way. That produced the
> six bugs of the first use and the audit's F2, F7, F8, F11 and F20.
>
> **Decision.** Every shell surface that takes the keyboard is a `FloeSurface`. The component implements these rules,
> and none of them is repeated in the surfaces themselves:
>
> 1. **One at a time.** Opening a surface closes every other one through one function, `openSurface(name)`. The only
>    exceptions are the pairs declared to stack: Search over the Desk, and the sheet over the Desk. The surface below
>    takes the keys back when the one above closes.
> 2. **It has the keys when asked, and it always gives them back.** A surface opened by a key, a click or IPC takes the
>    keyboard. One opened by the pointer resting at an edge (the Island) takes it only on demand, when a key or a click
>    goes to it, so brushing the edge never takes typing away from the app. A surface closes on Escape, on its close
>    button, on a click outside (a catcher whose click closes it and goes no further, as ADR-0014 decided for the
>    Island), on choosing something, and when another surface opens. Then the keyboard goes back to the window that had
>    it (Niri), or to the surface below.
> 3. **Fresh focus on open.** A surface opens with focus on its `KeySink` (`takeKeys`) or on its text field, never on a
>    control remembered from last time. When it closes, the control that opened it gets focus back only if it is on a
>    surface that stays open.
> 4. **The same keys everywhere.**
>    - Escape closes, or steps back one page.
>    - Enter activates the focused item, or the selected one.
>    - Tab and Shift+Tab reach every control.
>    - Up and Down move between rows; Left and Right move within a row or a choice.
>    - Home, End, Page Up and Page Down work in lists.
>    - Typing on a surface with a filter filters.
>    - A held key acts once.
> 5. **Focus survives a rebuild.** Every list that is rebuilt keeps a focus key, as `switcherFocusKey` does, and
>    restores it. A dismissed row hands focus to the next one. A control never disables itself while it has focus.
> 6. **Selected is not focused.** A selected item has a filled tint; the ring means focus only.
> 7. **Checked.**
>    - The shell's IPC lists every open layer surface with keyboard focus and whether it is a `FloeSurface`; the
>      focus-walk smoke fails on any that isn't, so the check sees what runs rather than scanning the QML source.
>    - The focus-walk smoke walks every `FloeSurface` by name.
>
> **Consequences.** Two to three days to introduce the component and move the nine surfaces that take the keyboard (Desk, Overview, Search and Apps, the
> sheet, the switcher, the app menu, the Island, Quick settings and Notifications) onto it, one batch at a time,
> with the smoke growing alongside (below). It removes the per-surface code that the comments now describe.

### How the focus-walk smoke has to grow

`tests/niri_focus_walk_smoke.py` today:
- opens each surface through IPC, not through its key;
- types with `wtype`, which never reaches Niri's bindings;
- walks the Desk, Overview, Search, the switcher, Quick settings' main page, the Island and Notifications, checking
  that every focus ring is drawn whole (`check_rings`), the AT-SPI names, and that keys don't leak to its Foot sink.

To keep each bug class fixed, it needs:

| Bug class | Example | Check to add |
|---|---|---|
| A bind that does nothing | Super+Space (PR 163) | Press every bind in `session/shortcuts.json` on the uinput keyboard (`tests/uinput.py`), and expect the surface or action it names |
| Opened by one route, broken by another | Enter in the Overview also opened Quick settings (PR 163); F8 | Open each surface by key, by click and by IPC (and the Island from the edge, where typing must stay with the app); press Escape and expect it closed; press Enter and expect exactly one surface to change |
| Two surfaces at once | F7 | For every pair of surfaces, open A then B, and expect at most one `FloeSurface` visible (or a declared stack), with the keys on the top one |
| No click-away | F2 | Open each surface, click into the Foot sink, type, and expect the surface closed and the text in the sink |
| Focus lost on a rebuild | F11 | Dismiss a notification by keyboard and expect focus on the next; reorder a pin from the keyboard and expect focus on it |
| Arrows | F20 | Down from the first row of every list surface reaches the second row |
| Surfaces never walked | the sheet (PR 162), the app menu, the lock | Add them to `controls()`; walk the lock screen and its PIN pad, with a test lock as the lock smoke uses |
| Gestures | F5 | Once F5's fix lands: swipe three fingers up and down and four fingers up on the uinput touchpad; expect Floe's Overview or nothing, never an empty workspace |

Discoverability (the Overview that couldn't be found, F18) can't be smoke-tested. The first-run hint and the sheet carry
it.

---

## Fix batches, in a proposed order

The Air install comes next. Batches 1 to 3 should land before it, and the decision in batch 4 should be made before it.

| # | Batch | Findings | Size | Why this order |
|---|---|---|---|---|
| 1 | **The talk place's apps:** swap Messages for the user's choice | F4 | S | Smallest. Without it, one of the three apps in the trial's talk place doesn't work |
| 2 | **Don't lose the work:** paused saving kept in view and said at Log out; pinned Groups reopen their apps, also at a log in with a stale session; *Not installed* and *Unpin* on a stale pin; *Open all* and *Forget Group* | F1, F13, F15 | M | Work lost at the first log out ends a trial day |
| 3 | **Keyboard ownership:** the `FloeSurface` component and ADR-0025; click-away; one surface at a time; the click-opened Island; arrows; notification focus; the smoke's new checks | F2, F7, F8, F11, F20, F22, F30 | M to L | The class that produced most of the first-use bugs |
| 4 | **The Mac keyboard model:** an ADR choosing between Mac-style and Omarchy-style keys, then the binds, the sheet and a remap | F3, F21 | M to L | Decide before the Air; build it in the first trial week |
| 5 | **Gestures and switching:** three fingers up for the Overview (blocked upstream, see F5); Cmd+Tab behaviour; a click in the Overview goes | F5, F6, F10, F28 | M to L (F5 blocked) | The trial's daily movements |
| 6 | **Search words:** GenericName and Keywords, a row per Settings section, Sleep and Shut Down; app and Layer rows merged | F9, F25 | S to M | Spotlight is the habit the user reaches for most |
| 7 | **Groups flow:** one *Make Group…*; pin in either layout; fixed buttons; errors cleared | F14 | M | Setting up the talk place once a day after any loss |
| 8 | **Desk, Settings and first run:** *Start here*; Search in the Island; type-to-search; the Desk opens on its home; Settings sections; display scale | F12, F16, F18, F19 | M to L | First-hour impressions; display scale before check 8 |
| 9 | **Layers:** decide whether a Layer belongs to its place | F17 | M | Needs a decision; it doesn't block |
| 10 | **Polish** | F23, F24, F26, F27, F29 | S | Any time |

## Sources

- Omarchy manual: [Hotkeys](https://learn.omacom.io/2/the-omarchy-manual/53/hotkeys) and
  [Universal clipboard](https://learn.omacom.io/2/the-omarchy-manual/105/universal-clipboard).
- Screenshots: [docs/screenshots/2026-12-15-usability-audit](../screenshots/2026-12-15-usability-audit).
