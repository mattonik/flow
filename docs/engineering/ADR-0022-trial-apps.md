# ADR-0022: The trial's apps: three web apps in Chromium, Figma in a Firefox profile of its own

**Status:** Accepted, 11 December 2026 (the user approved the design on 10 December, and chose decision 3 on 11 December). For [ADR-0020](ADR-0020-floe-or-omarchy-trial.md)'s check 2 (three places) and
the guest part of check 4 (lock, reboot, log out), with the apps the user will use, not Foot stand-ins.

## Context

ADR-0020's places: Figma full screen, the browser full screen, and one place with Teams, Messages and ChatGPT side by
side. The user's choices (10 December 2026):
- **Messages:** Google Messages for web (messages.google.com) stands in for Apple's Messages.
- **The browser:** Firefox, with Figma in a Firefox profile of its own, so the two places are two apps.

Flow recognises, groups, pins and reopens an app by its Wayland app ID, and opens it from the desktop entry of the same
name (`spaces.desktop_file`). Teams, ChatGPT and Google Messages have no Linux apps, so each needs an app ID and an entry.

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
  came back only with `browser.startup.page=3`, not with Firefox's default of 1. A reboot and a log out stop the whole
  app, and Firefox brought the tab back either way.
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
     (Teams), `chrome-chatgpt.com__-Default.desktop` (ChatGPT) and `chrome-messages.google.com__web_-Default.desktop`
     (Messages). Each runs `chromium --ozone-platform=wayland --app=URL` in Chromium's default profile, so the three
     share one process and one sign-in store. Omarchy's web apps are Chromium `--app` windows too, so both systems run
     the same apps.
   - `flow-figma` and its entry `flow-figma.desktop`: Firefox with `--name flow-figma` and the profile
     `$XDG_DATA_HOME/flow/figma-firefox`. Its first start makes the profile, with `browser.startup.page=3` and Firefox's
     welcome and first-run privacy pages off, and opens figma.com; later starts open nothing, and Firefox brings the
     tabs back.
   - The browser place is Firefox's own entry (`firefox`), unchanged.
2. **Recovery waits up to 10 s, not about 1.2 s, for a side-by-side Group's apps to take their widths**
   (`restore.WIDTH_POLLS`). The smoke below found it after a real reboot, twice: recovery reopened all five windows,
   then paused with *Application size constraints prevented recovery of Group proportions*. Teams, the first
   Chromium window of a cold boot, was still 1280 px wide when recovery gave up, and had its 553 px by the next sample,
   2 s later; ChatGPT and Messages had theirs. An app that refuses a width can't be told from a late one, so only time
   decides: 10 s covers the guest's 2 s five times over, for a slower laptop. The cost is that a Group with an app that
   really refuses its width pauses recovery 10 s after it would have. `spaces.settled_ratios` (a resize the user asks
   for) keeps its 1.2 s, and a stack's heights (`spaces.restore_heights`, about 1.1 s) weren't measured here.
3. **Log out closes the apps first** (the user's choice, 11 December 2026). Search's *Log out* quit Niri with the apps
   still running. Firefox crashed when its display went, at every log out, and its crash reporter (one per Firefox,
   so two) opened in the next session, after the restored places; Chromium exited quietly. A reboot didn't do it,
   since systemd stops the apps with SIGTERM. Now Search runs `flow-logout`, which, from a unit of its own in
   `session.slice`, stops the shell (so no automatic save records the apps closing), stops the apps' scopes
   (`app-*.scope`: each app Flow opens has one, as do Niri's spawns and Chromium's own), waits up to 10 s for them, and
   then quits Niri. Firefox and Chromium exit as at a reboot: with a SIGTERM, which Firefox takes as an unclean exit
   (see Consequences). Not all of `app.slice`: systemd puts the user's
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
4. **The guest smoke** `tests/niri_trial_apps_smoke.py`, beside the reboot smoke and using its helpers, with
   `tests/run_trial_apps_smoke.sh` to run it from the host:
   - It opens the five apps from the installed entries, makes Teams, ChatGPT and Messages a side-by-side Group with
     unequal widths (Teams one step wider), and pins Figma, the browser and the Group, in that order.
   - Then a lock and unlock (the installed `flow-lock` with the lock smoke's test PAM service), a real reboot, a log
     out and back in through Search's Log out, and another by Niri's Super+Shift+E, pressed on a uinput keyboard, then
     Enter (since 11 December 2026). At each log out, no Firefox or Chromium process may still run once Niri has
     ended (under Niri's own quit, 23 did). After each: one window per app; the columns; the Group's ID, name,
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
     Without stopping the shell first, the smoke still passes: the apps closed within a second, before the automatic
     save's 2 s. The step is for an app slower to close.
   - In the module check: the web apps' flag, `--name`, `browser.startup.page=3`, the option's gate and the log out's
     order each fail the evaluation or the build.
   - The width wait: with recovery's old wait, the smoke failed at the reboot, twice; with `WIDTH_POLLS = 10` the unit
     test fails.
   - `browser.startup.page=3` doesn't fail the smoke: Firefox brings its tabs back after a reboot and a log out either
     way. The probe above shows what it buys, after a clean quit.

## Consequences

- Every Floe build gets Chromium (about 400 MB) until the trial ends or the option is switched off.
- The web apps' entry names are Chromium's IDs, which change if a URL changes. An app Chromium installs itself (its
  *Install page as app*) gets another ID, from its own hash, and isn't one of these places.
- A machine with automatic login asks for the keyring at every login, and its web apps stay signed out until it is
  answered. The trial machine logs in with a password.
- Memory: the three web apps were 1.0 to 1.5 GB resident in the guest, besides two Firefox processes. The Air has 2 to
  8 GB; on the smaller ones that is most of it. The daily log's crashes would show it.
- Teams calls, screen sharing and Figma's fonts and shaders stay checks 6 and 7, on the trial machine.
- Search's Log out and Niri's Super+Shift+E close the apps first. Only when the shell doesn't answer does the chord fall
  back to Niri's own quit, which leaves the apps running, and Firefox's crash reporters can then open at the next
  login beside the places. An app D-Bus starts (Files) isn't in a scope `flow-logout` stops, and still ends with Niri.
- The chord's question is Search's: a row, not a dialog. An Enter more than 5 s after the chord only arms the row again,
  and a second Enter logs out.
- Firefox takes the SIGTERM a scope stop sends as an unclean exit, so a log out is only as clean as a reboot: in the
  smoke the browser came back on Firefox's *Restore Session* page after log outs through `flow-logout`, by Search
  and by the chord alike (`docs/IMPLEMENTATION_STATUS.md`, *Super+Shift+E logs out as Search does*). Figma's
  profile, which reopens its tabs, came back with them. Asking Firefox to quit would avoid it; not done.
- A shell that answers the chord later than 2 s gets there after Niri's question has come too: both ask, and Enter goes
  to whichever has the keyboard.
- The browser place is the user's own Firefox, with Firefox's default `browser.startup.page=1`: after a clean quit its
  window comes back without its tabs. The smoke checks the window, not its tabs.
- A stacked Group of these apps wasn't run: recovery still waits about 1.1 s for a stack's heights
  (`spaces.restore_heights`), and a cold boot's first Chromium window may be later than that.
