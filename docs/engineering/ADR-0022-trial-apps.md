# ADR-0022: The trial's apps: three web apps in Chromium, Figma in a Firefox profile of its own

**Status:** Accepted, 11 December 2026 (the user approved the design on 10 December, and chose decision 3 on 11 December). For [ADR-0020](ADR-0020-floe-or-omarchy-trial.md)'s check 2 (three places) and
the guest part of check 4 (lock, reboot, log out), with the apps the user will use, not Foot stand-ins.

## Context

ADR-0020's places: Figma full screen, the browser full screen, and one place with Teams, Chat and ChatGPT side by
side. The user's choices (10 December 2026, the first changed on 15 December):
- **Chat:** Google Chat (chat.google.com) stands in for Apple's Messages. On 10 December this was Google Messages for web
  (messages.google.com); on 15 December 2026 the user replaced it, because Google Messages for web pairs only with an
  Android phone and the user has an iPhone (usability audit F4,
  [USABILITY_AUDIT_2026-12.md](USABILITY_AUDIT_2026-12.md)). Google Chat signs in with a Google account, on any phone.
- **The browser:** Firefox, with Figma in a Firefox profile of its own, so the two places are two apps.

Flow recognises, groups, pins and reopens an app by its Wayland app ID, and opens it from the desktop entry of the same
name (`spaces.desktop_file`). Teams, ChatGPT and Google Chat have no Linux apps, so each needs an app ID and an entry.

**Measured in the UTM guest** (Chromium 157, Firefox 159, Niri, on main's build `5bw77m9x…`):
- **Chromium's web apps.** `chromium --app=URL` names its window `chrome-<host>_<path>-Default`, for example
  `chrome-teams.microsoft.com__-Default`. `--class` is ignored on Wayland. The ID is the same after the windows were
  closed, and after Chromium was killed, three times each. With one profile, the three apps are one Chromium process,
  1.0 to 1.5 GB resident in all, and each still has its own ID.
- **XWayland breaks that.** Without `--ozone-platform=wayland` (the system sets no `NIXOS_OZONE_WL`), Chromium runs
  through XWayland and every window is `Chromium-browser`: one app ID for three apps.
- **Firefox.** `firefox --name flow-figma --profile DIR` gets the app ID `flow-figma` and runs beside the user's own
  Firefox (`firefox`), as a separate process. After it was killed, it came back on Firefox's welcome page; with
  `browser.startup.page=3` and the welcome page off, its Figma tab came back. Measured again on 11 December
  (`docs/screenshots/2026-12-11-trial-apps/figma-restore-probe.sh`): after a clean quit (its window closed), Figma's tab
  came back only with `browser.startup.page=3`, not with Firefox's default of 1. A reboot stops the whole app, and
  Firefox brought the tab back either way; a log out did too until it became a clean quit (3 below), and since then
  it needs the 3.
- **Start times.** The first window came 0.3 to 2.0 s after the launch, also with the page cache dropped. Recovery
  waits 15 s for each app. A real reboot is measured by the smoke below.
- **The keyring.** Chromium keeps its cookie key in the login keyring. With SDDM's automatic login, as in the guest,
  nothing unlocks it: a keyring prompt (`gcr-prompter`, floating) opens at Chromium's start, and pages don't load until it
  is answered. With a password login, PAM unlocks it (`/etc/pam.d/sddm` → `login` → `pam_gnome_keyring`). The trial's
  Intel MacBook Air profile (`nixosModules.intel-mac`) logs in with a password; its check refuses automatic login. In the guest, a plain-text login keyring stands in for that: no prompt.
- **Signing in.** The guest's network inspects TLS, so Firefox shows *Warning: Security Risk* and Chromium *Privacy
  error*, except for Microsoft's sign-in page. The guest checks windows, not pages; the trial machine checks sign-in.
  A sign-in popup (Google's, for example) is a second window of the same app ID, which Flow handles since
  [#103](https://github.com/mattonik/flow/pull/103): it is a space of its own, and the Group keeps its window.

## Decision

1. **Flow's module installs the trial's apps**, under `services.flow.trialApps.enable`, on by default while ADR-0020's
   trial runs:
   - Chromium, and an entry for each web app, named by Chromium's app ID: `chrome-teams.microsoft.com__-Default.desktop`
     (Teams), `chrome-chatgpt.com__-Default.desktop` (ChatGPT) and `chrome-chat.google.com__-Default.desktop`
     (Chat; `chrome-messages.google.com__web_-Default.desktop` before 15 December 2026). Each runs `chromium --ozone-platform=wayland --app=URL` in Chromium's default profile, so the three
     share one process and one sign-in store. Since [ADR-0023](ADR-0023-camera-microphone-screen-in-use.md),
     Chromium's wrapper adds `--enable-features=WaylandWindowDecorations,WebRtcPipeWireCamera` to every launch, so
     it reads the camera through the camera portal and PipeWire, whichever entry started it. Omarchy's web apps are Chromium `--app` windows too, so both systems run
     the same apps.
   - `flow-figma` and its entry `flow-figma.desktop`: Firefox with `--name flow-figma` and the profile
     `$XDG_DATA_HOME/flow/figma-firefox`. Its first start makes the profile, with `browser.startup.page=3` and Firefox's
     welcome and first-run privacy pages off, and opens figma.com; later starts open nothing, and Firefox brings the
     tabs back.
   - The browser place is Firefox's own entry (`firefox`), unchanged. Firefox reopens its last windows and tabs by
     default (`browser.startup.page=3`, the user's choice, 11 December 2026): a Firefox policy,
     `/etc/firefox/policies/policies.json` (or `programs.firefox.policies` where a configuration uses it), sets it with
     the status `default`, which changes the default only, so a choice the user makes in Firefox's settings wins.
     Without it a log out, now a clean quit (3 below), lost the browser's tabs.
2. **Recovery waits up to 10 s, not about 1.2 s, for a side-by-side Group's apps to take their widths**
   (`restore.WIDTH_POLLS`). The smoke below found it after a real reboot, twice: recovery reopened all five windows,
   then paused with *Application size constraints prevented recovery of Group proportions*. Teams, the first
   Chromium window of a cold boot, was still 1280 px wide when recovery gave up, and had its 553 px by the next sample,
   2 s later; ChatGPT and Messages (now Chat) had theirs. An app that refuses a width can't be told from a late one, so only time
   decides: 10 s covers the guest's 2 s five times over, for a slower laptop. The cost is that a Group with an app that
   really refuses its width pauses recovery 10 s after it would have. `spaces.settled_ratios` (a resize the user asks
   for) keeps its 1.2 s, and a stack's heights (`spaces.restore_heights`, about 1.1 s) weren't measured here.
3. **Log out closes the apps first** (the user's choice, 11 December 2026). Search's *Log out* quit Niri with the apps
   still running. Firefox crashed when its display went, at every log out, and its crash reporter (one per Firefox,
   so two) opened in the next session, after the restored places; Chromium exited quietly. A reboot didn't do it,
   since systemd stops the apps with SIGTERM. Now Search runs `flow-logout`, which, from a unit of its own in
   `session.slice`, stops the shell (so no automatic save records the apps closing), stops the apps' scopes
   (`app-*.scope`: each app Flow opens has one, as do Niri's spawns and Chromium's own), waits up to 10 s for them, and
   then quits Niri. Not all of `app.slice`: systemd puts the user's
   `dbus.socket` there too, and stopping it took D-Bus with it, so the next login's Niri couldn't start (the smoke's
   first run of this).
   Niri's Super+Shift+E logs out the same way, and still asks first (11 December 2026). It quit Niri directly, after
   Niri's own question, so it left the apps to crash. A bare `spawn "flow-logout"` would let a stray chord end the
   session, so the chord now opens Search with *Log out* chosen and armed, as if chosen once: Enter logs out through
   `flow-logout`, as a second choice does in Search (from 0.5 s after the chord, while the arm lasts 5 s); typing,
   another row, Escape or the chord again end nothing. The row is chosen by its key, so it stays chosen whatever ranks
   above it and whenever the listing arrives. Niri runs `flow-logout-ask`, which calls the shell's `logout` (`desk`
   IPC); the shell answers "asked". When it doesn't within 2 s (stopped, hung, or started before it knew the call),
   Niri's own question comes instead, and its quit leaves the apps running as before, so the session can still end
   without the shell.
   The browsers' windows close before the scopes stop (11 December 2026). A scope's stop sends SIGTERM, and Firefox 159
   takes that as a crash, windowed or headless: it writes no session and no shutdown checkpoints, and after a second
   one soon after the first it opens on its *Restore Session* page ("Sorry. We're having trouble getting your pages
   back"), which the browser place did after log outs. Chromium 157 records `exit_type` SessionEnded, and a fresh
   profile dumped core and recorded Crashed.
   Neither has a command that asks it to quit, but closing a window through Niri (`niri msg action close-window`) is
   its close button, and each quits as the user quits it when its last window closes: Firefox in 0.3 s with one window and 5 s with
   two, Chromium with `exit_type` Normal (`docs/screenshots/2026-12-11-firefox-clean-quit`, the two probes). So
   `flow-logout`, after stopping the shell, closes each window whose process is Firefox or Chromium (by its
   executable), waits up to 10 s for those processes to exit, and then stops the scopes as before, which still ends a
   browser that didn't quit. Other apps' windows aren't closed: one that runs on without windows (a tray app, or
   xwayland-satellite for an X11 window) would hold every log out for the 10 s.
   Restart and Power off close them the same way (11 December 2026). Search ran `systemctl reboot` and `systemctl
   poweroff`, and systemd's stop of the user's units at a shutdown is the same SIGTERM, so each restart was a crash
   for both browsers. The close-and-wait step is now a script of its own, `flow-close-browsers`, which `flow-logout`
   runs as before, and Search's Restart and Power off now run `flow-power reboot` and `flow-power poweroff`: from a
   unit of its own in `session.slice` (the shell starts it, and it stops the shell), it stops the shell, so no
   automatic save records the browsers closing and recovery brings them back, runs `flow-close-browsers`, then
   `systemctl`. Only when logind answers that it would go ahead without asking (`CanReboot`, `CanPowerOff`: yes for a
   unit of the active session's user, but not while another user is logged in or past an inhibitor); otherwise it
   runs `systemctl` at once, as before, so a restart that asks or is refused leaves the shell and the browsers as
   they were (the smoke tries it from an ssh session, where logind asks). Logind is asked up to 10 s before
   `systemctl` runs: refused in between, the shell is started again, but the browsers stay closed, and Search shows no
   *Couldn't restart*, since `flow-power` returned once its unit started.
   Not chosen, for now: a delay inhibitor, through which logind tells a resident process (`PrepareForShutdown`) once
   it has allowed a shutdown and waits for it up to `InhibitDelayMaxSec`. It would cover every restart, a terminal's
   and the power button's too, without asking logind beforehand; but the wait would need raising from its 5 s, and the
   shell's stop would have to come from that process. The task was Search's two commands.
4. **The guest smoke** `tests/niri_trial_apps_smoke.py`, beside the reboot smoke and using its helpers, with
   `tests/run_trial_apps_smoke.sh` to run it from the host:
   - It opens the five apps from the installed entries, makes Teams, ChatGPT and Chat a side-by-side Group with
     unequal widths (Teams one step wider), and pins Figma, the browser and the Group, in that order.
   - Then a lock and unlock (the installed `flow-lock` with the lock smoke's test PAM service), a real reboot through
     Search's Restart (since 11 December 2026; before, `sudo systemctl reboot`), a log out and back in through Search's
     Log out, and another by Niri's Super+Shift+E, pressed on a uinput keyboard, then
     Enter (since 11 December 2026). At each log out, no Firefox or Chromium process may still run once Niri has
     ended (under Niri's own quit, 23 did). At the restart and each log out, both Firefox profiles must have Firefox's
     shutdown checkpoints (a SIGTERM leaves none), and Chromium's profile `exit_type` Normal. At the restart they are
     read by a system unit the smoke starts, ordered before the user's manager, so the shutdown stops it, and it
     reads them, only after every app has stopped; the smoke checks that no Firefox or Chromium process ran then.
     Before the restart, `flow-power reboot` from the smoke's ssh session, where logind asks, must fail and leave the
     shell, the windows and the pins as they were. After each: the browser on the tab the smoke
     opened (`about:robots`), not on *Restore Session*; one window per app; the columns; the Group's ID, name,
     members, layout and widths; the three pins bound to the new windows; Super+1 to 3; the state files; and Figma's
     tab title as before. After the lock, the same windows (same Niri IDs), not reopened ones.
   - It moves aside for the run, and puts back: Flow's state and settings byte for byte, as the reboot smoke does
     (which leaves the old boot's recovery markers to the new boot); and Firefox's and Chromium's profile and cache
     folders and the login keyring's files, renamed back and checked by inode. It writes a plain-text login keyring for
     the run (the guest's automatic login).
5. **Neutralised**, each on an installed build
   (`docs/screenshots/2026-12-11-trial-apps`; `docs/IMPLEMENTATION_STATUS.md` has the details):
   - In a copy of the installed entry (`~/.local/share/applications` comes first): the web apps without
     `--ozone-platform=wayland`, and `flow-figma` without `--name`. Each fails at the start: the app's window never
     comes with its ID.
   - In a copy of `flow-logout`'s steps: without stopping the apps, the next login has Firefox's two crash reporters.
     Without closing the browsers' windows, both Firefox profiles lack the shutdown checkpoints after the first log
     out, or the browser opens on *Restore Session*; closing Firefox's only, Chromium's profile says SessionEnded.
   - In a copy of `flow-power`'s steps: without closing the browsers' windows (`restart-browsers`), both Firefox
     profiles lack the shutdown checkpoints after the restart; closing Firefox's only (`restart-chromium`), Chromium's
     profile doesn't say Normal.
     Without stopping the shell first, the smoke still passes: the apps closed within a second, before the automatic
     save's 2 s. The step is for an app slower to close.
   - In the module check: the web apps' flag, `--name`, `browser.startup.page=3`, the option's gate, the log out's
     order, and `flow-power`'s order and logind guard each fail the evaluation or the build.
   - The width wait: with recovery's old wait, the smoke failed at the reboot, twice; with `WIDTH_POLLS = 10` the unit
     test fails.
   - `browser.startup.page=3` didn't fail the smoke while a log out stopped Firefox's scope, as it brings its tabs back
     after that crash either way. Since the log out closes its window, a clean quit, it does: Figma's profile made
     with 1 (`figma-page1`), and the browser's profile set to 1 (`browser-page1`), each lost their tab at the first
     log out. Search's Restart quits it cleanly too, and comes first: `browser-page1`, run again, lost the tab at the
     restart.

## Figma's fonts

Added 13 December 2026, for ADR-0020's check 7 (F-014). figma.com lists the fonts installed on a machine through a
font helper on `127.0.0.1:44950`, Figma's own on Windows and macOS. On Linux, figma-agent-linux (MIT) answers the same
requests, and nixpkgs packages it as `figma-agent`.

1. **`services.flow.figmaFonts.enable`**, off by default; `nixosModules.intel-mac` turns it on (`mkDefault`), so the
   Air has it and the test guest doesn't.
2. **The helper is `flow-figma-agent`, a user service** that is wanted by `niri.service`, bound to it and ordered
   after it, so it starts with each login and stops at the log out. Two other ways were tried in the guest and failed
   (their logs weren't kept):
   - wanted by `graphical-session.target`: that target stays active across a log out while the user manager lives
     on (an ssh login is enough), so the next login didn't start the helper;
   - `PartOf=niri.service`: that passes on only the stops systemd makes, and Niri exits by itself at a log out, so the
     old helper kept running into the next session, and the smoke's check that the login started it failed.

   It runs in `app.slice`, like the apps. Its `ExecStartPre` makes `~/.local/share/fonts`: the helper reads
   fontconfig's folders once, at its start, and skips a folder that doesn't exist, so without this step a font folder
   made later is ignored until the next login. It reads the font files again at each request, so a font added to a
   folder it knows shows at the next request.
3. **nixpkgs' package, fixed in Floe until the pin moves.**
   - At Floe's nixpkgs (f4a03c0, 7 November 2026), `figma-agent` 0.4.3 fails to build: its zstd-sys crate needs
     pkg-config. nixpkgs fixed this on 9 November (dfb1a9f, adding `pkg-config` and `zstd`). Flow's module adds the
     same two inputs only while the package lacks them, so the override drops away when the pin passes the fix.
   - cache.nixos.org has no build for our pin, so the Air compiles it, a small Rust crate. CI's `intel-mac.yml`
     builds the Air's whole system on x86_64, this included; the guest built it on aarch64.
   - Upstream's 0.4.4 (2 October 2026), not in nixpkgs yet, finds a font folder made after the helper starts, and
     reads again a font replaced by one with an older modification time. 0.4.3 does neither. The first is why the
     folder step above exists; the second means a font replaced in place that way shows only after a log out.
4. **Figma connects only when told to.** Since figma-agent-linux's README of 2 October 2026, Figma works on Linux
   without the Windows user agent that its 0.4.3 README asked for. Signed in, the user opens a file and, under the
   Figma menu's *Preferences → Permissions and helpers…*, *Apps on device*, chooses *Connect*. This can't be done
   signed out, so the guest doesn't show it. `flow-air-check`'s check 7 and `docs/intel-mac-install.md` give the step.
5. **Figma's profile lets www.figma.com reach this machine without asking** (`network.lna.skip-domains`).
   - Firefox 159 has Local Network Access on. When a public site makes its first request to 127.0.0.1, Firefox asks:
     "www.figma.com wants to access other apps and services on this device". If the user answers Block, it is
     refused, and Figma shows no local fonts. Upstream's steps answer Allow at Connect.
   - The trade-off: in this profile, figma.com's pages can reach any service on this machine's loopback without
     asking. The setting covers www.figma.com only, and Figma's profile only.
   - The alternative is to leave the setting out and answer Allow, with *Remember my choice*, at Connect.
   - With the option off, the launcher sets the preference to `""`, skipping no site. Firefox keeps in `prefs.js`
     what an earlier `user.js` set, so leaving the line out would not undo it.
6. **The helper limits who can read it:**
   - it listens on 127.0.0.1 only;
   - its CORS answer always names `https://www.figma.com`, whichever page asks, so another site's page can't read
     its answers;
   - it allows the private-network preflight;
   - it serves only the font files it lists. The smoke asks it for `/etc/passwd`, a file of the user's, and a path
     that climbs out of the fonts folder, and gets 404 with no body for each. CORS doesn't stop a request from a page
     that reaches the helper as its own origin, so this is the check that matters.

   Any local process can read the list and the font files, as it can read the fonts themselves.
7. **The launcher writes the profile's `user.js` at every start.** Before, it wrote the file only at the first start.
   Writing it every time lets the option reach a profile that already exists, either way. The cost: in Figma's
   profile, the launcher's own settings (`browser.startup.page` among them) win over a change the user makes in
   Firefox's settings, at the next start.

**Shown in the guest, signed out of Figma**, on this branch's build at 77c1df0 (`tests/niri_figma_fonts_smoke.py`,
`tests/run_figma_fonts_smoke.sh`; `docs/screenshots/2026-12-13-figma-fonts`, `smoke.log`, 29 checks). The smoke checks
that:
- the log out stops the helper, and the next login starts it, in `app.slice`, running nixpkgs' `figma-agent`;
- it answers `/figma/version`, with CORS for www.figma.com only and the private-network preflight allowed;
- it lists every font file fontconfig lists, 317 in the guest, and serves no file it doesn't list;
- a font copied into `~/.local/share/fonts` is listed and served at the next request, and is gone once removed;
- in Figma's profile, `https://www.figma.com/login` loads. The guest's network inspects TLS, so the run imports the
  guest's trust into its own profile only;
- a fetch from that page, to the helper's URL, gets the same font list, the added font included. figma.com's own
  code made no request: signed out, it doesn't connect.

The shots show Firefox's prompt without the skip setting, and the page getting 318 font files with it.

**Neutralised, the smoke fails** (`neutralised/`):
- `lna`, without the skip setting: at the fetch from the page, with no answer;
- `fonts-folder`, without the folder step: at the added font;
- `off`, a build without the option: at the unit.

**The flake checks** cover the option off (no unit, and Figma's profile skipping no site), the option on (the unit's
ordering, its command, the folder step and the skip setting), and the Air: the option on and `flow-air-check` told
so, and with it switched off, no unit and `flow-air-check` told that. These neutralisations were each evaluated and
failed: `bindsTo` removed, the skip setting renamed, the skip setting kept with the option off, the Air's `mkDefault`
removed, and `FLOW_AIR_FIGMA_FONTS` fixed at 0 and at 1. The others (`wantedBy`, `after`, `ExecStart`,
`ExecStartPre`) are the same kind of assertion and weren't run one by one.

**On the Air:** `flow-air-check`'s check 7 asks the helper for its font list and compares it with `fc-list`'s. It
reports PASS when the helper lists every font file fontconfig lists. It reports FAIL in three cases: nothing answers
(with the unit's state), the answer has no fonts, or a file is missing (with the first one, and a log out and in to
fix it). A real Figma file, after *Connect*, stays MANUAL, for the user, signed in. Whether figma.com, signed in,
asks the helper is what that check shows; the guest shows only the helper, and that figma.com's page can reach it.

## Consequences

- Every Floe build gets Chromium (about 400 MB) until the trial ends or the option is switched off.
- The web apps' entry names are Chromium's IDs, which change if a URL changes. An app Chromium installs itself (its
  *Install page as app*) gets another ID, from its own hash, and isn't one of these places.
- A machine with automatic login asks for the keyring at every login, and its web apps stay signed out until it is
  answered. The trial machine logs in with a password.
- Memory: the three web apps were 1.0 to 1.5 GB resident in the guest, besides two Firefox processes. The Air has 2 to
  8 GB; on the smaller ones that is most of it. The daily log's crashes would show it.
- Teams calls, screen sharing, and Figma's fonts in a real file and its shaders stay checks 6 and 7, on the trial machine (the font helper is *Figma's fonts* above). In the guest, a call through these apps' Chromium and flags passed on 12 December 2026, with fake devices and a page that calls itself (ADR-0020's check 6 row). Chromium shares the screen through the portal only when the session's `XDG_SESSION_TYPE` is `wayland`, as Niri, the installed shell and the user manager have it in the guest, so the apps Floe launches have it too. Started without it (from an ssh login, for example), Chromium shares an empty X11 screen through XWayland.
- Search's Log out and Niri's Super+Shift+E close the apps first. Only when the shell doesn't answer does the chord fall
  back to Niri's own quit, which leaves the apps running, and Firefox's crash reporters can then open at the next
  login beside the places. An app D-Bus starts (Files) isn't in a scope `flow-logout` stops, and still ends with Niri.
- The chord's question is Search's: a row, not a dialog. An Enter more than 5 s after the chord only arms the row again,
  and a second Enter logs out.
- A log out quits Firefox and Chromium as the user does, so the browser place comes back as Firefox's settings say:
  with Flow's default, with its tabs. With Firefox's own default (`browser.startup.page=1`), which a user can choose
  in its settings, on its home page, the tabs under History's *Restore previous session* (measured:
  `firefox-tabs-probe.sh`). Before, a log out was a crash, and Firefox brought the tabs back by itself once, then
  offered them on its *Restore Session* page.
- Every Firefox profile on the machine gets the default, not just the browser place's: another profile of the user's
  reopens its tabs too, unless set otherwise in it.
- Closing windows one after another isn't one quit: a Firefox that reopens its last session gets back one window of
  several, the others under History's recently closed windows. In the probe it was the window opened first, whether it
  closed first or last, so the order of closing doesn't choose it. The browser place and Figma have one window each.
  Before, a log out's crash brought every window back, once. A window that asks before it closes (a page's leave prompt) keeps its
  browser running past the 10 s, and the scope's stop then ends it as a crash, as before.
- Search's Restart and Power off quit the browsers as a log out does, and so can take up to 10 s longer to begin (a
  page's leave prompt holds them that long, then systemd's SIGTERM ends the browser, as before). They have a log
  out's costs too: a Firefox with several windows gets back one, and with `browser.startup.page=1` its home page, the
  tabs under History. Before, the restart's crash brought every window and tab back, once. A restart from
  elsewhere (`systemctl reboot` in a terminal, or logind's for the power button) still stops them with SIGTERM, as
  a crash. A restart logind would ask about (another user logged in, an inhibitor) goes the old way too. Other apps
  still get systemd's SIGTERM at a log out or a restart, which is a clean exit only for those that handle it.
- A shell that answers the chord later than 2 s gets there after Niri's question has come too: both ask, and Enter goes
  to whichever has the keyboard.
- A stacked Group of these apps wasn't run: recovery still waits about 1.1 s for a stack's heights
  (`spaces.restore_heights`), and a cold boot's first Chromium window may be later than that.
- Notifications (measured 2026-12-11, *Notifications to their place* in IMPLEMENTATION_STATUS): the web apps need no
  flag of their own. Chromium's notifications name no app and carry an empty `desktop-entry` hint and no `sender-pid`;
  only the page's origin, as the body's first line, tells the web apps apart, so Flow maps a notification to its window
  by that origin and the window's app ID. That works while each web app is on a host of its own, as Teams, ChatGPT and
  Messages are; two web apps on one host get no dot and their notifications move nothing. A notification's own default
  action doesn't move Niri's focus, for Chromium or Figma's Firefox, so a click in the panel goes through `flow-spaces
  focus-sender`, which shows the whole Group.
