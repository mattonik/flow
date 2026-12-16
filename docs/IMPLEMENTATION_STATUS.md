# Implementation status against Flow Master Spec v1.1

Updated 2026-11-25. This is a repository and recorded-evidence audit, not a new full acceptance run. **Partial** means some relevant behavior exists but the whole journey is not established. **Open** means the acceptance journey has not been demonstrated. See [milestones](milestones.md) and [graphics validation](graphics-validation.md) for prior evidence and its limits. Recent targeted checks ran in the UTM guest; they do not validate every journey below.

The recorded test environment is an Apple Silicon Mac running UTM 5.0.8, QEMU ARM64 with HVF, 8 GiB RAM and virtio-ramfb-gl; NixOS 26.11 with Niri 26.04 and virgl acceleration. Exact host model and physical input details were not recorded. No journey below is promoted to a full pass solely from the HTML prototypes or from unit tests.

| ID | Status | Evidence and remaining acceptance gap |
|---|---|---|
| F-001 Native session | Partial | Niri, Quickshell, real apps and login were exercised; Plasma remains installed as a fallback. A warm reboot once hung in UTM; three on 2026-11-25 (F-003's trial and test runs) each came back to automatic login. Fallback login was not newly verified. Since 2026-12-05 the desktop is kept out of swap and ahead of apps for CPU, and systemd-oomd closes apps (never the desktop) when memory runs out, with a notice naming the app (ADR-0019, see *Memory pressure*); checked in the guest only. |
| F-002 Three real apps | Partial | Files, terminal, editors and browser ran in the guest. A single-workspace Niri IPC check focused running Firefox, Kate and Files in turn, then moved right and left between Files and Firefox and returned to Files. The complete navigation journey, including touch, remains to be checked. |
| F-003 Pinned positions | Pass | Every check in *F-003 acceptance* passed in the guest on 2026-11-26 with automatic recovery as shipped, on by default: after a real reboot and then a log out and back in with the two pins swapped first, on the installed code of this change (`69mlhhgr…`, built from commit f132fae, the last to change code). Each restart started from a settings file without the setting, holding only the old `autoRecovery=false`. Mail (Thunderbird 159) pinned at Main/1 and the Group *Studio + Notes* (two stand-in apps) pinned at Main/2 were reopened at login by automatic recovery with no input: in columns 1 and 2 in pin order, also when that differed from the saved order, the Group still one Group, one column in member order, its ID and name kept. Both pins and the Group were bound to the new windows. Files and a stand-in followed in saved order, and a new window opened beside Mail ended up after the pins. The commands Super+1 and Super+2 run reached Mail and the Group's last focused member. The state files were whole. With the default switched back to off, check 2 fails: nothing reopens, and a closed pinned Group cannot be opened from its pin. Spec §9.1's launch-on-login policy for each pin is not stored: automatic recovery reopens the whole session. Out of scope: other displays' pins after a restart (F-011), the shortcut typed on a real keyboard (F-004), slow apps, and real hardware. Several windows of one app, one of them in a Group and one pinned, came back across a new login on 2026-12-03 ([*Several windows of one app*](#several-windows-of-one-app-2026-12-03)), with nothing open before recovery; with a window of such an app already open, its other saved windows are not reopened (out of scope). |
| F-004 Shortcut accuracy | Partial | Displays have user-stable numbers: Main and External 1, 2, …, kept while a display is disconnected; the user can make another display Main. Super+number focuses Main's pins from any display, and holding Super+Alt, then pressing a display digit and a space digit, focuses that external display's pin directly, with an indicator, a timeout and feedback for unknown displays and spaces. Search lists other displays' pins and routes focus to their display first. The sequence was exercised through the shell's IPC on two real Niri outputs in the guest, and the bindings pass `niri validate`; physical key presses, keyboard layouts and remapping are not verified. |
| F-005 Group identity | Partial | Groups of two to four apps can be explicitly created; since 2026-11-20 they are bound to their windows within a Niri session (see *Groups beside other windows of their apps*), and automatic layout reflows them by orientation. Originally, two unambiguous apps could be explicitly grouped, named, pinned and dissolved using a registry independent of session snapshots. An isolated ARM64 guest test exercised migration and the Group lifecycle without changing the real snapshot; the existing guest Group also migrated. Manual stack/tabs remains available. The switcher can open an absent app and explicitly rejoin two adjacent, unambiguous single-window columns, including a pinned Group at the end of the strip. A manual side-by-side layout now appears as one switcher and keyboard-navigation destination; an ARM64 guest test preserved its pin, focus and neighboring pin across a stack → side-by-side → stack journey. If another app separates the two columns, the switcher can explicitly repair the Group when intervening columns are safe. Since 2026-11-22 a pinned stacked Group and a side-by-side Group were recovered by automatic recovery in a simulated restart (every app closed, state from an earlier Niri session), then changed and dissolved (see *A Group recovered after its apps closed*). Since then *Rejoin Group* also stacks a pinned Group's apps with other columns after them (see *Rejoin Group for a pinned Group*). That includes a pinned app after them, another display's or this display's. Since 2026-11-25 a pinned stacked Group came back after a real reboot and a new login (F-003). Since 2026-12-06 the apps of a stacked Group can be made taller or shorter, and their heights are kept apart from side-by-side widths (see *Stack heights (2026-12-06)*). Since then they are resized directly, with Super+Minus and Super+Equal (Shift for heights) and with the mouse, the other apps following, and the switcher's −/+ are gone (see *Direct resizing (2026-12-06)*). Since 2026-12-11 a pinned side-by-side Group of three real apps (Teams, ChatGPT and Google Messages as Chromium web apps) with unequal widths came back after a lock, a real reboot and a log out and back in, beside pinned Figma and Firefox (see *The trial's apps after a reboot and a log out*). Since 2026-12-13 the same apps stacked with unequal heights did too, and after a lid close through the kernel's freezer test (see *ADR-0020's check 4 in the guest: the trial's apps stacked, and the lid*). Touch navigation and Groups on other workspaces or displays remain open. |
| F-006 Layer dismissal | Partial | A Layer is a compact floating window over the current space; floating windows are no longer counted as spaces (2026-11-20). Search can open any app as a Layer, and the switcher can make the focused standalone app one. In the guest, a Layer was opened over a pinned, resized side-by-side Group and closed again. The Group, its pin, every column and width, and the Flow state were unchanged, and focus returned to the same Group app. Portrait outputs get a bottom sheet, open Layers reshape when the output rotates, and a Layer can join the Group beneath it. Touch is not implemented. |
| F-007 Desk/Overview | Pass | Every check in *F-007 acceptance* passed in the guest on 2026-11-26, on the installed code of this change, `main` merged in (`z3rgf5cz…`, built from 5c5f754, the last to change code): 54 checks in one run. Desk, Flow's Overview and Niri's overview were each revealed and returned from by every route Flow offers. The routes covered real keys (a uinput keyboard Niri reads through libinput, so its bindings ran), the pointer, a uinput touchpad's four-finger swipe and the Platform API. The states covered a pinned app and a pinned stacked Group, a side-by-side Group, a Layer, the workspace below, two displays, a window opening and closing under Desk, toggles mid-transition and Reduce motion. After each return: the same window IDs, workspaces, columns, widths and focus (or focus on the space chosen), a pixel-identical screen between the shell's bands (so the same scroll position), unchanged state files, layer surfaces and `spaces_view`, no error, and pins still reached by Super+1, Super+2 and Super+Alt. The new checks and two NEMESIS reviews found five bugs, now fixed: Overview's Home, End and card click did nothing; a quick second Super+O was lost; Reduce motion did not reach Niri's animations; the work showed without its bands before Desk was drawn, and between Overview and Desk; and Desk on the second display moved the Island there. Each check fails with its fix switched off, but for one: a race across displays could not be reached through keys. A Desk toggle mid-rise was never ignored. Out of scope: physical touch (F-016), a real touchpad, spatial transitions of app textures, real hardware, and Super+1 from another workspace of the same display (F-004). |
| F-008 Search | Partial | Search covers recent local files within the user’s home folder, files and folders found by name in the XDG user folders while typing (since 2026-11-22, no index; see *Files found by name*), Flow settings, quick settings, installed applications, open windows and saved pins, including closed apps. Since 2026-11-22 it also lists Flow's actions and the system's (lock, suspend, log out, restart, power off; the last three ask first; see *Commands in search*). File contents and the focused app's menu commands are missing (those commands would come from the opt-in app menu, F-020; not built). The settings shell actions were checked through IPC. Until 2026-11-21 the installed search listed nothing and opened nothing (see *Search on the installed system*); since then an app was found and opened from it on the installed configuration. On 2026-11-25 `tests/niri_search_installed_smoke.py` ran every part of the spec's sentence (“Finds installed Linux apps, spaces and settings; can launch/focus correctly”) through the *installed* shell and the *installed* `flow-search`, with no stand-ins, in the guest (see *Search end to end on the installed system*): Foot typed and opened with Return, and Foot clicked with the pointer (the same app both times), each in an app scope of its own; a pinned and an unpinned app focused by name, with focus and layout otherwise unchanged; a closed pinned app launched; Flow Settings and Quick Settings each opening what they name; and a recent file that Mousepad itself recorded, found by name and opened with Return. All passed. Since 2026-12-14, choosing an app that has a window open goes to that window, the one focused last, and `Shift+Enter` or `Shift+click` opens a new one (see *Choosing a running app*). Touch, apps whose desktop entry lacks a matching window class, and other keyboard layouts are not covered, and file contents and the focused app's menu commands are missing, so the row stays Partial. KDE apps were checked in the guest on 2026-12-04: Kate and Okular write neither `recently-used.xbel` nor `RecentDocuments`, but each keeps a `[Recent Files]` list, Okular in `okularrc` and Kate in its session files (written only when Kate quits, so not by Flow's own ways of closing a window, SIGTERM and Niri's close-window). `recent_files()` reads both (see *Recent files of KDE apps*), and a file's place among the xbel's is approximate. Neither app is installed on Flow's system, so Search was not run with them; KDE's activity manager, which Flow doesn't run, is not used. |
| F-009 Island/system | Partial | Island, quick settings, lock, a temporary notification inbox and notification banners exist. A click on a notification in the panel runs its default action and takes the user to the app that sent it, its whole Group in view, and the switcher, Overview and Desk show a dot on a place with notifications not yet seen (2026-12-11, see *Notifications to their place*). Apps can show Activities with progress in the island through the Platform API (ADR-0010, 2026-11-21); they are labelled with their owner and end with the app's connection. Quick Settings opens GNOME's Wi-Fi panel and the connection-profile editor, and controls one unambiguous MPRIS player. The guest showed the no-adapter Wi-Fi state; since 2026-11-22 a simulated WPA2 network (`niri_wifi_hwsim_smoke.py`, see *Simulated Wi-Fi*) was found, joined with the right passphrase and refused with a wrong one, and the Network row opened GNOME's panel listing it. Quick settings has a Bluetooth row (on or off, and what is connected, 2026-12-04, see *Bluetooth row*) that opens a Bluetooth page: paired devices with Connect, Disconnect and Forget, a Scan that lists devices nearby, Pair, and a *Bluetooth settings* row to GNOME's Bluetooth panel for a device that shows or asks for a code (2026-12-11, see *Bluetooth devices*), checked against BlueZ's emulated controllers only. It has a Battery row (UPower's display device, hidden without a laptop battery, 2026-12-04, see *Battery row*), checked on a mock only; it warns when the battery runs low (Low and Critical, once per discharge, as a banner and an inbox row, 2026-12-04, at the machine's own `services.upower.percentage*` thresholds since 2026-12-05, see *Battery row*), on the mock only; the battery level is in the Island next to its clock (2026-12-04, see *Battery row*); Quick settings has a Power mode row (Power saver, Balanced, Performance, and why performance is reduced, 2026-12-05, see *Power profiles*), checked on a mock daemon only; Quick settings has an Ethernet row for each wired device NetworkManager manages (connected, not connected or cable unplugged, 2026-12-05, see *Ethernet*), checked on simulated ports only; The lock screen is Flow's own (ADR-0015, 2026-12-05, see *Flow lock*): a separate Quickshell program under a supervisor that keeps the session locked when it dies and falls back to swaylock, showing the time, the user, the battery (mock only, at the same thresholds as the shell) and the network, and nothing of the session; it takes a PIN of 4 to 12 digits on a number pad it draws, set in Settings after the password, which opens nothing but the lock screen (ADR-0017, 2026-12-05, see *Lock screen PIN*). Real Wi-Fi hardware, a real cable and USB Ethernet adapter, a real battery, a real Bluetooth adapter and devices, durable notification history and independent availability across all contexts remain unverified. |
| F-010 Real accounts | Open | Two-user and guest isolation and switching have not been verified. |
| F-011 Display hotplug | Partial | In the guest, a second virtual output was disconnected and reconnected through its DRM connector (2026-11-20). Its pins stayed with it and nothing on the other display was reordered, then the pins came back in order. A pinned three-app Group and a single app were moved between the two outputs as one destination each. Physical monitors, docks, connector changes and serial-number identity are unit-tested only. A display that comes back without its EDID keeps its record (2026-11-28; see *A display back without its EDID*). |
| F-012 Portal correctness | Pass | Every portal in the spec's line works in real apps in the guest, by keyboard and by pointer, on the installed code of this change (see *F-012 acceptance*). The shell's own overlap over apps' edges, found here, is fixed by resting chrome by device (ADR-0014): on a plain screen nothing of the shell rests over an app, so Nautilus's Open and Save and every edge button of a full-window page take their clicks with no rest, at 1280×800, 1920×1080 and 800 px wide (`chooser-pointer`, `edges`, and `tests/niri_device_island_smoke.py`). Passed: a sandboxed Flatpak's file chooser (open and save, access to the chosen file only) and Firefox's upload dialog; screenshots with consent, denial remembered, interactive requests (GIMP 3's included, through Flow's own Screenshot backend, as Niri lacks GNOME's `InteractiveScreenshot`) and PickColor; Firefox's screen sharing through PipeWire, refused on cancel and ended by the page or by Niri's `stop-cast`; files and text dragged from Files and Kate into Firefox; text and images copied between Firefox (GTK), Kate and KolourPaint (Qt) and xterm and Firefox on X11; each interface answered by the backend Flow intends. Since 2026-12-12 also Chromium's, in the trial's web app (ADR-0020's check 6, see *ADR-0020's check 6 in the guest*): the whole screen and a single window through the portal's dialog, one received frame of each matching what is on screen, and the share ended by the page, by Chromium's own bar and by Niri's `stop-cast`. The search smoke (not part of F-012) lost typed keys in about half its runs on this change and 1 in 7 on main until the guest's UTM window was resized. Since then it has passed 28 times out of 28 on this change and 16 out of 16 on main, also with three of the guest's four cores kept busy. The failures stopped after that resize; their cause was not traced (see *The focus walk and the search smoke, run again*). Not covered: GTK's own text widgets (they drop the test's wtype chords), area or window screenshots, window-only sharing in Firefox (Chromium's passed), a sandboxed drop target, touch, multiple displays for capture, real hardware, and the notched-MacBook band on a MacBook (simulated only). |
| F-013 Audio/peripherals | Open | Volume control was exercised, and Quick settings' Microphone row (mute and level) against a virtual PipeWire source in the guest (see *Microphone row*); Quick settings' Bluetooth row (on/off) against a virtual controller (see *Bluetooth row*); the Bluetooth page's pair, connect, disconnect and forget against BlueZ's emulated controllers, whose peer PipeWire offers as a headset: WirePlumber made it the default output and input by its own priorities, and the Sound and Microphone rows name it (2026-12-11, see *Bluetooth devices*). A call in the trial's Chromium web app (ADR-0020's check 6) against a virtual camera (v4l2loopback), a virtual microphone playing a tone and a recorded sink: the prompt, camera frames, the microphone's level, the sound played out and the camera released at hang-up (2026-12-12, see *ADR-0020's check 6 in the guest*); the in-use capsule shows the camera, the microphone and the screen in use, from Chromium's PipeWire camera, PipeWire's capture streams and Niri's casts (2026-12-12, see *Camera, microphone and screen in use: the capsule*). A Bluetooth headset, a real adapter, a real microphone and camera, and a real Teams call were not tested on physical hardware. |
| F-014 Figma day | Open | No recorded Figma workload, screenshare or browser-load test. Figma's font helper (2026-12-13, ADR-0022 *Figma's fonts*): `services.flow.figmaFonts.enable`, on for the Air, runs nixpkgs' figma-agent (with nixpkgs' later build fix) as a user service started and stopped with Niri, and Figma's Firefox profile lets www.figma.com reach it without Firefox's local network prompt. Shown in the guest, signed out (`tests/niri_figma_fonts_smoke.py`): the helper starts with the login and stops at the log out, answers for www.figma.com only, with every font fontconfig lists and a font added under `~/.local/share/fonts`, serves no file it doesn't list, and a fetch from figma.com's page in Figma's profile gets the list. Neutralised, the smoke fails at the fetch, the added font and the unit. `flow-air-check` reports it in check 7, against fontconfig's list. Not shown: Figma connecting to the helper once the user chooses *Connect*, signed in, and a real file showing the fonts, which is for the Air. |
| F-015 Development day | Open | Terminal and editors run, but the native-host development, container and VM workflow is not verified. |
| F-016 Touch day | Open | A manually invoked on-screen keyboard entered a letter, Shift and Enter into a guest terminal with a simulated pointer. Real touch, automatic text-field activation, rotation and tablet Group testing remain open. |
| F-017 API app test | Partial | Version 1.1 of the Flow Platform API (ADR-0009) is a session D-Bus service with a spaces interface scoped to the caller's own app and a control interface for unsandboxed callers (2026-11-21). Two non-Qt clients were used in the guest on a private bus: the Python/Gio `flow` CLI and `busctl`. A command run inside one app listed only its own part of that app's space and focused it while the app had focus. Its attempt to focus another app's space was refused as `NotAuthorized`. The packaged service also started by D-Bus activation. Since 2026-11-21 a real Flatpak app, FlowProbe, built on the freedesktop runtime with only Wayland and `--talk-name`, kept the sandbox promises of version 1.2 in the guest (`niri_flatpak_api_smoke.py`, see *Flow Platform API*). A NEMESIS review of that work found that a sandboxed app owned any window carrying its app ID, including a native app's; ownership now follows the window's sandbox, and the test now covers it. Remaining gaps: the shell does not use the API yet; callers and windows are identified by PID, not pidfd; confinement other than Flatpak is not recognised; and a sideloaded Flatpak can take the app ID of a natively installed app. |
| F-018 Shell restart | Pass | Every restart in *F-018 acceptance* passed every check in the guest on 2026-11-25, on the installed code of this change (generation built from its tree, the same as the merge's). Graceful and crash restarts of a development shell, on one display and with a second output and its own pin. A restart during a Flow action. SIGKILL of the shell while its controller was mid-refresh (`groups.json`, then `spaces.json`, part-written) and mid-automatic-save. SIGKILL of the controller alone. Five restarts within seconds, and a new shell beside a stopped controller. `systemctl --user restart flow-shell`, a crash of the unit's shell, and a NixOS switch that changed Flow's files, and back. Each time: the same window IDs, columns, widths and focus; whole, unchanged state files (or only the in-flight change); the pin shortcuts reached their pins; the shell showed the same state; one controller. Two bugs the new checks found are fixed: a restart could turn automatic recovery off, and an exiting controller left its listening socket open past its lock. Out of scope: a real reboot (F-003) and real hardware. |
| F-019 DisplayLink hardware | Open | No named dock or monitor test. Phase 1 of *Displays & Docks* (2026-12-05) is built: Settings lists each display with its Flow number, model, mode, scale and backend, and DisplayLink's switch, driver, EVDI, service and docks, with a fix in plain words when a dock does not work; Quick settings has a Displays row; a dock that does not work sends one notification per plug-in; `services.flow.displaylink.enable` (off by default) turns on nixpkgs' DisplayLink support. Checked in the guest with a real EVDI device and a fake dock (see *Displays & Docks*); no real dock, no EVDI display, and nothing of phase 2 (resolution, scale, arrangement). |
| F-020 App menu fallback | Partial | Opt-in (Settings, off by default; Super+M). While it is on, the shell runs one resident reader, `flow-appmenu serve` (`session/appmenu.py`), supervised like the controller and talking JSON lines; nothing starts per focus change. When focus settles, a probe answers for the focused window: its first probe finds the accessible app (by PID, or by `app_id` and title for X11 windows under xwayland-satellite), chooses the window's frame by title and `active` state while the window still has the keyboard, and remembers it and whether it has a showing menu bar with an item; later probes answer from memory after one check that the frame is still `active`. In the guest a window's first probe took 20–40 ms (LibreOffice's 170 ms) and later ones 4–13 ms; the performance smoke's probes of a terminal and of Nautilus had a median of 4 ms (Nautilus's first, as it opened, 348 ms). A probe that finds nothing final is asked again 1.5, 4 and 10 s later while focus stays, and Super+M on a window with no menu known asks afresh before it says so. The App button shows only when that answer is yes; Super+M on a window without one shows "No app menu". An X11 window is matched only among apps that own no Niri window, so never to a Wayland app's frame, and an app on the bus that does not answer is left out rather than failing every probe. Reads and commands go through the remembered frame, so same-process windows work: in the guest smoke, File > New reached only the focused one of two same-titled Kate windows, each way round. A command whose reply does not come within 1 s (a modal dialog) counts as sent: the menu closes with no error. LibreOffice's second, 0-pixel menu bar is left out. Turning the menu on switches accessibility on for the user (persisted by at-spi); turning it off switches it off again only if Flow switched it on and no assistive technology, such as a screen reader, listens on the accessibility bus. at-spi2-core 2.62 has no `ScreenReaderEnabled`, so the release asks at-spi's registry for its event listeners (`GetRegisteredEvents`): in the guest, Orca 51 registered 39 events from its connection, and Flow's reader, Kate and DB Browser none. Declined, Flow keeps its mark. On at-spi2-core 2.62 the launcher itself switches the session's `IsEnabled` off when its last event listener leaves, and each login starts with it off; neither clears the GSettings key (`org.gnome.desktop.interface toolkit-accessibility`) the launcher wrote when Flow switched it on, and Flow does not clear it either. The shell also runs the release at every start with the setting off, so a shell stopped between the setting and its release still switches accessibility off at its next start; with no mark that costs 10–20 ms and no bus. `tests/niri_appmenu_smoke.py` checks both in the guest: under a running Orca the setting goes off and accessibility stays on, with the mark; once Orca quits, the launcher switches it off; a shell killed with the setting on, which then starts with it off, switches accessibility off. The setting's text says so, and that running Qt 5 apps need a restart and a session from before at-spi2-core needs a new login. Readable today: Kate, Mousepad, DB Browser (Qt 5, started after accessibility came on), LibreOffice, VLC (X11). Not readable: GTK 4 / libadwaita, Firefox, Chromium, Electron, terminals ([coverage report](engineering/APPMENU_COVERAGE_2026-11.md), measured 2026-11-22). Checked by `tests/niri_appmenu_smoke.py` (pointer-driven) and `tests/niri_performance_smoke.py`. Coverage does not justify permanent menu chrome (open question 8). Decided on 2026-12-01, for now: the menu stays opt-in and off by default, so Flow switches accessibility (`org.a11y.Status.IsEnabled`) on only when the user turns the menu on. A screen reader or the user's own setting can switch it on too, and the accessibility bus itself always runs (`modules/flow.nix`). No app beyond the five readable today is required. |
| F-021 Sync conflict | Open | No sync provider or conflict-resolution journey. Step 1 of Flow Sync, a local semantic workspace snapshot with a preview before import (ADR-0012, 2026-11-25), has no transport, devices, encryption or conflicts; see *Flow Sync step 1: a semantic workspace snapshot*. |

## Contextual-menu gap and next investigation

The shell listens to Niri focus and workspace active-window events and keeps an open application menu's context unchanged if focus moves or its window closes. It disables commands and asks the user to close the menu; the current app is re-identified afterward. Invocation also rechecks the active Niri window and command before calling AT-SPI. In the ARM64 VM, KWrite and Kate formed a real two-window stack; changing the active member while KWrite's menu was open retained its label, disabled commands and showed the warning. Dismissing it updated the label to Kate; Kate's New command created a document, and a stale KWrite command was rejected. Window closure, pointer focus, other toolkits and multi-display cases remain unverified. App commands are kept separate from the switcher's stack and rename actions. Windows sharing a process are told apart by the frame the reader chose when focus settled on each (F-020). There is no independently running Flow Controller or versioned command-provider API yet; `flow-spaces` is a local experimental CLI, not the specified API.

The master spec marks the contextual menu as an approved hypothesis, whereas the design note calls its UX direction approved. Treat the focus and separation principles as the supplied direction while retaining prototype validation and implementation status as open; no finalized D-Bus contract or cross-toolkit support is implied.

The smallest next contract to investigate is a read-only, versioned snapshot of the current session's spaces and active application, plus a focus request restricted to the trusted shell. Define stable identity, caller authorization, event ordering, reconnection and structured errors before publishing a D-Bus interface; do not expose window-control capabilities to ordinary applications by default. These are design questions, not implemented method names or security guarantees.

## Native navigation and Group checks (2026-11-18)

On a fresh ARM64 NixOS UTM 5.0.9 QEMU guest, Niri 26.04 and Quickshell 0.3.2 loaded the shell at commit `15d6014`. At 1280×800, two disposable Foot windows remained open through pointer navigation from Work to Niri Overview, then Desk and Return to work. The focused window ID remained 3, and window IDs 2 and 3 remained present. The shell log exposed an application-menu placement binding loop in the preceding build, fixed in `15d6014`.

The disposable Group layout, side-by-side, and lifecycle smoke scripts passed. They exercised stack and split, Group identity, focus, pinning, neighboring pin preservation, side-by-side repair and recovery, migration, missing-member reopening, and dissolution. These are scripted single-display checks. Physical touch, portrait layouts, interrupted transitions, full reboot recovery, and accelerated renderer validation remain open.

## Automatic Group layout check (2026-11-19)

On the ARM64 UTM 5.0.9 QEMU guest with Niri 26.04 and Quickshell 0.3.2, the isolated Group smoke test enabled automatic layout, rotated the 1280×800 output into portrait and back, and observed the shell switch the Group to a stack and then to side-by-side. A separate neighboring app retained focus, both Group windows and the neighboring pin stayed present, the Group and pin identities remained stable, and a previously set 65/35 split returned in landscape. A manual layout selection disabled automatic mode. The test restored the original display transform and user state. Group size-constraint errors retain a pending layout change for explicit recovery; recovery reports an unsatisfied saved proportion.

Automatic layout is opt-in per Group and applies on the focused workspace when shell overlays are closed. Physical rotation, touch, multi-display, Groups on other workspaces, and application size-constraint behavior on real hardware remain open. The smoke test invokes the switch through the backend and verifies shell-driven transitions; pointer interaction with the new switch has not been separately checked.

## Display-scoped pins and larger Groups (2026-11-20)

`spaces.json` is now version 2: pins carry a display key, and each display orders, reconciles and numbers only its own pins. The key uses make, model and serial when the serial is present and unique among connected outputs, so a monitor keeps its pins on another connector; otherwise it includes the connector, and a monitor on a new port is a new display. Duplicate serials are not trusted, and a serial once seen on two connected monitors keeps both keyed by port, so unplugging one twin does not turn the other into a new display. A pin without a display is assigned by its live window or, with one display connected, to that display. Pins of a disconnected or ambiguous display are listed in Desk under *Pinned on other displays*. They are focused where their window is, but never launched, reordered or reconciled until the user chooses *Pin here*. Session snapshots record their display; recovery refuses a session saved on another connected display.

Groups hold two to four distinct apps. Recognition, layout changes (resumable from a partial arrangement), rejoin, repair, dissolve, pinning and recovery handle every supported size; the switcher can add the adjacent window, remove a member (it stays open), reorder members and keep an order changed with Niri's own keys. Side-by-side member removal is refused while the Group is pinned, because pin reconciliation is paused for side-by-side layouts.

On the ARM64 UTM guest (Niri 26.04, Quickshell 0.3.2, one 1280×800 output), the new `niri_larger_group_smoke.py` passed with disposable Foot windows and isolated state: create a three-app stack Group, pin it, add a fourth app, switch to four columns, reorder, stack, remove a member, interrupt a stack → side-by-side change after one Niri action and resume it, save, separate the members and recover the pinned Group, reconcile it to position 1, and dissolve it in order. A copy of the guest's real legacy pin file migrated to its display with order and a rollback copy kept. The existing layout, lifecycle and side-by-side smoke tests also passed, the latter with the development shell driving automatic portrait/landscape changes. The development shell loaded without QML errors and showed the numbered pin cards, a disconnected display's pin and per-member controls.

### Two-display journey

The VM's GL virtio GPU was given a second scanout: UTM's QEMU arguments now include `-global virtio-gpu-gl-device.max_outputs=2`, and the original `config.plist` is kept as `.floe-test/utm-config.plist.before-second-display`. (QEMU allows only one GL virtio GPU, and Niri cannot drive outputs on a separate non-GL card, so a second UTM display device does not work.) UTM's viewer shows only the first output, so the guest boots with `card1-Virtual-2` disconnected. Writing `on`, `off` or `detect` to `/sys/class/drm/card1-Virtual-2/status` as root and running `udevadm trigger --action=change /sys/class/drm/card1` connects or disconnects it. Niri treats it as a normal 1024×768 output to the right of the 1280×800 one, with no host window to view it.

`niri_display_pins_smoke.py` passed on Niri 26.04 with three disposable Foot windows, one on the first output and two on the second:
- Each display listed and numbered only its own pins.
- Focusing the second display's pin from the first moved display focus there.
- Reordering on the second display left the first unchanged.
- On disconnect, Niri moved the second display's workspace to the first. Its pins were listed as disconnected, stayed searchable and focused their windows in place, and no window was reordered.
- On reconnect, the workspace returned, and the pins were available again in the same order with every window where it was.
- Pins moved between displays only on request.
- Recovery refused a session saved on the other connected display.

With per-display filtering disabled, the test fails. Niri reports both QEMU outputs with the same make and model and no serial; it renames the second to "Unknown". Identity by serial number and connector changes are therefore covered only by unit tests.

### Moving spaces between displays

The switcher's active space offers *Move to* each other connected display. An app, a stack or a whole Group moves as one destination, keeping its member order, focus, window IDs and Group identity. Niri inserts a moved column after the destination's active column, so each Group column is moved with the previous one active there, and a space never lands inside an active side-by-side Group. A pinned space joins the end of the destination's pinned spaces and is placed there explicitly, because pin reconciliation is paused beside side-by-side Groups. The pin follows as soon as every window has arrived, even if a later step fails. The moved space is the active window's own: another window of a Group app moves alone. Layers are not moved; make one a space first. Saved side-by-side proportions are reapplied on the new output. Niri requests are separate, so an interrupted Group move leaves its first apps on the destination: the error says so, and moving one of the remaining apps again finishes it. A Group that is split in any other way must be repaired first.

`niri_move_display_smoke.py` passed on the two-output guest (Niri 26.04, five disposable Foot windows, isolated state):
- A pinned three-app side-by-side Group moved to the second display and took its pinned place after that display's own pin, with the same Group, pin, window IDs and focused member.
- An unpinned app moved there landed after the Group, not inside it.
- The Group was stacked there and moved back as one column, with its pin and focus.
- Moving to the display a space is already on was refused.

With the side-by-side anchor disabled, the guest test fails: the moved app lands between the Group's first and second apps.

A side-by-side Group that no longer fits its new display is stacked instead of being cut off. This happens when its apps refuse their saved proportions there, or when it follows orientation and the display is portrait. A toast says so (*Trio was stacked for the portrait Dell U2723QE*). The saved proportions are kept for when it returns side by side. A Group with a manual layout that fits stays side by side, even in portrait. `niri_move_reflow_smoke.py` rotated the second guest output to portrait and moved a resized three-app Group with automatic layout onto it:
- It arrived stacked, the toast was shown, and its identity and proportions were kept.
- Moved back to the landscape display, automatic layout returned it side by side at 43/23/33.

With the reflow disabled, the test fails. The size-refusal case is unit-tested only, because Foot accepts any width. The development shell showed the *Move to* button on the active Group's card. The button itself was not clicked in the guest, since no pointer automation is available there; the backend action it calls is what the smoke test exercises. An interrupted move is covered by unit tests only.

### Display numbers and shortcuts

Each display record in `spaces.json` keeps a `number`: 0 is Main, external displays count from 1. The first Main is a built-in panel when one is connected, otherwise the leftmost display; a new display takes the lowest free number, and numbers stay with disconnected displays. *Make this the main display* in Desk swaps numbers with the previous Main. Desk names the display (*Pinned spaces · External 1 · Dell U2723QE*) and lists other displays' pins under their names. Super+1…9 opens Main's pinned spaces from any display. While Main is not connected, for example a closed laptop on a dock, Super+1…9 uses the lowest-numbered connected display and a toast says so. Niri binds Super+Alt+1…9 to the shell's `display_digit`. The first digit chooses a display and shows *External N · label — choose a pinned space* at the bottom of the screen without moving focus. The second digit focuses that display's pin. Holding Super+Alt between the digits is the intended grammar but is not enforced: any Super+Alt+digit within 1.5 seconds completes the sequence, and after that it is cancelled. An unknown display, a disconnected display or a missing space is reported, and focus does not move.

`niri_display_shortcut_smoke.py` passed with the development shell on the two-output guest. It drives the same IPC calls the bindings spawn:
- Displays were numbered Main and External 1.
- External 1 then 2 showed the indicator, then focused External 1's second pin, without stopping on Main.
- Super+1 on External 1 focused Main's first pin.
- An unfinished sequence timed out, an unknown display was reported, and focus stayed.
- A missing pinned space was reported without moving focus.

With Super+number reverted to the focused display's pins, the test fails. Physical key presses were not sent: the guest has no input-injection tool, and the installed Niri configuration points at the installed shell.

### A display back without its EDID (2026-11-28)

An output can report no EDID at all: no serial, and its make and model missing or "Unknown". When it has no record of its own, it is the display last seen on its connector. The match takes the record's key, name and number, and no new record is written; when the display reports its EDID again, it has the same key. Three conditions must hold:
- Exactly one record with an identity was last seen on that connector.
- No connected output may be that record's monitor: one with the same make and model, unless both report serials and they differ. A monitor without a serial that moved to another port leaves its old port record behind, and an identical twin without a serial, or with the same serial, can't be told apart.
- The output has no record of its own. A display that never reports EDID, such as some KVM switches, keeps the record it has.

A record already written for a display without EDID counts as its own, including one main wrote for a display that only lost its EDID. Delete such a record from `spaces.json` to let the match run; the guest's real state no longer holds the `port:Virtual-1|Unknown|Unknown` record from 2026-11-27.

Otherwise it is keyed by port as before. Before this, on 2026-11-27 in the guest, Virtual-1 was plugged back through sysfs with a 0-byte EDID, and Niri reported it as *Unknown Unknown*. The controller recorded `port:Virtual-1|Unknown|Unknown` as External 2, and its pins showed as on a disconnected display. A flaky dock or KVM switch could do the same.

The trade-off: any monitor without EDID, plugged into a connector whose last monitor with EDID is away, is taken for that monitor, however long ago it was last seen. Its pins can be moved with *Pin here*. A dock that renumbers its connectors (DisplayPort MST) widens this, because the match goes by connector name.

`NoEdidTest` and `test_a_monitor_back_without_edid_keeps_its_number_and_pins` in `test_display_pins.py` cover this. Each of 14 neutralised behaviours fails at least one of them:
- the match switched off;
- any number of candidates accepted;
- a connected make and model, differing serials, the output's own record, or the connector ignored;
- an output's serial not counted as EDID;
- records without an identity counted;
- outputs with EDID matched;
- the stored make, model or label replaced by the output's;
- each of the three callers (controller, recovery, snapshot) not passing the stored records.

In the guest, Virtual-2 always comes up without EDID, so its record with an identity was seeded by hand. Virtual-1 was not replugged. The serial check came after this run; the guest's outputs report no serial, so it does not change these results.

The development copy at `d56fc90` ran `spaces.py refresh` against isolated state seeded with a `port:Virtual-2|Dell|U2723QE` record (number 1) and one pin on it. Virtual-2 was then plugged in through sysfs: 0-byte EDID, *Unknown Unknown* in Niri. Results:
- **Branch:** the record kept number 1, and the pin was connected.
- **Installed main (`dc99add`):** added `port:Virtual-2|Unknown|Unknown` as number 2, and the pin showed as disconnected.
- **Branch, seeded with Virtual-1's own make and model:** no match, as for twins.

The real `spaces.json` was unchanged.

The check was then re-run after main `280ef0e` was installed in the guest, with each case on its own isolated state. That install put a `git archive` of `280ef0e` in `/etc/floe-test/flow` and ran `nixos-rebuild switch`, which produced system `4x8z0ryy…`. Its `flow-spaces` (`/nix/store/b182l6hr…`) runs a `pin_store.py` whose sha256 matches main's. The build includes the serial check, but the guest's outputs report no serial, so the check is not exercised here.
- **Installed `flow-spaces`, Dell record:** the record kept number 1, the pin was connected, and no record was added.
- **Installed `flow-spaces`, seeded with Virtual-1's make and model:** no match. `port:Virtual-2|Unknown|Unknown` was added as number 2, and the pin showed as disconnected.
- **Control, `dc99add`'s source tree:** the tree that install replaced, moved to the guest's `/tmp` and run with `python3`, not an installed build. With the Dell record, `port:Virtual-2|Unknown|Unknown` was added as number 2, and the pin showed as disconnected.

Virtual-1 stayed connected and was not replugged. The real `spaces.json` had the same sha256 before and after.

### Resizing Group members

Each app in a side-by-side Group can be made wider or narrower by a step: with *−* and *+* in the switcher until *Direct resizing (2026-12-06)*, with Super+Equal and Super+Minus since. A step moves 10% of the display's width to or from the next app (the previous one, for the last app) and never leaves an app below 15%; a step that would is refused. Requested widths are checked against what the apps commit: if an app's size limits refuse, both apps go back to their widths before the step, the Group keeps its proportions, and Flow says so. Proportions are saved with the Group and reapplied when it returns to side-by-side. Since 2026-12-06 the apps of a stacked Group have heights the same way; see *Stack heights (2026-12-06)*.

`niri_group_resize_smoke.py` passed in the guest with three Foot windows: 33/33/33 became 43/33/24 after a wider and a narrower step, matching the saved proportions. A step below the minimum share was not offered and was refused. Stacking and returning to side-by-side restored 43/33/24. With saving disabled, the test fails. The switcher showed the shares and disabled the steps that would go below the minimum.

### Stack heights (2026-12-06)

Each app of a stacked Group can be made taller or shorter by a step: with *−* and *+* in the switcher, in the row the widths used, until *Direct resizing (2026-12-06)*, with Super+Shift+Equal and Super+Shift+Minus since. The rules are those of widths: a step moves 10% of the column's usable height to or from the next app (the previous one, for the last), no app goes below 15%, a step that would is refused, and what the apps commit is checked. Each app must end within 32 px (two lines of text) of its share. If an app's size limits refuse, the apps are asked back to the heights they had (unless the column never changed), and Flow says *An app's size limits prevent that height; the Group keeps its heights*. Tabs have no heights: in tabbed display a step is refused (*Tabs have no heights; show the Group as a stack first*).

Heights are saved with the Group as `stack_ratios`, apart from the side-by-side widths, so switching layout keeps both. They are keyed by app, not listed in member order, so a build that does not know them can reorder or change the members without moving one app's height to another: shares that do not name exactly the members are not used, and the next change of members drops them. A Group with no saved heights keeps Niri's until it first leaves a stack, which saves the heights on screen; from then on an added app takes an equal share, and can be refused it by an app's size limits. Leaving a stack saves the heights on screen, as leaving side by side saves widths, including those changed with Niri's own keys (not those of tabs). Saved heights are put back, as a best effort that never stops the action, when the Group returns to a stack (also by automatic portrait layout), when it moves to another display (also when it is stacked to fit there), when recovery stacks it again, when *Rejoin Group* rejoins it and when an app is removed (the others keep their proportions to each other). A column that already shows them is not asked again. An added app takes an equal share (1/n of n apps, also when the Group shows tabs) and the others keep their proportions; if an app refuses, the new app is put back beside the Group at full width and is not added, as for side by side.

**How Niri sizes a column (26.04, checked in the guest and in its source).** At most one window of a column has a fixed height; the others share the rest by weights. Giving a height to a window that has none first turns every window's committed height into a weight (each divided by the median height). So Flow sets the windows from the second-to-last up to the first, each at the height that puts it in proportion to the windows below it, and waits for each to be committed before the next: the window asked must have moved toward its height, since a slow app's old height can be close to the new one. A column Flow has just made, joined or moved is read only once its tiles fit it; until a slow app commits, its tile keeps its old height, and a column of windows that were each full height looks like tabs. All the waits of one action (a step and its put-back, or an add and its put-back) take about 3 s at most, so an app that does not answer is refused in a few seconds. An app that snaps to whole lines is not waited for when asked to move less than half of that slack, which it may not move at all. It then sets the median window to its own height and resets it, so the column is all weights: tabs stay full height, and the proportions carry to a display of another height. If an app committed more than it was asked for (a minimum height), Flow goes round once more. Heights are requested as percentages of the column's usable height, which Niri takes them of: the output's logical height less the band the shell keeps on a notched MacBook (ADR-0014), an exclusive zone. The shell writes each screen's band to `flow-bands.json` in the runtime directory and `flow-spaces` reads it; Flow's Niri has no gaps or struts. Widths need none of this: the band is horizontal. Foot snaps heights to whole text lines (16 px plus 10 px of padding at the guest's scale), so shares land within a line or two of the request.

The tests are in `test_stack_heights.py` (51 tests, against a fake Niri that models fixed heights, weights, the median, minimum heights, line snapping, tabs as the column's flag, slow apps that commit some reads after they are asked, and the shell's band). `stack_heights_unit_mutants.py` switches off 46 behaviours one at a time, symbols kept: each fails a test (`unit-mutants.log`, at the commit it names). In the guest (Niri 26.04, 1280×800), `niri_group_stack_heights_smoke.py` stacked three Foot windows at 33/33/33 and made the first taller, the last shorter and the first taller again (51/27/19, each step checked against the shares on screen before it, and the saved heights against the screen), saw a step below the minimum refused, showed the Group as tabs (full height, no shares, a step refused) and as a stack again, went side by side and back, added a fourth app (39/21/13/23) and removed it, and turned the display to portrait with automatic layout on (55/27/17 of 1280 px). Each time a stack was made again, every app had to be within two lines of its saved share. With `--band`, a development shell keeping a 13-inch MacBook Air's band (32 px, 20 px in portrait) ran throughout, and the same journey passed as shares of the 768 px column below it (49/28/20, 50/31/17 of 1260 px in portrait). `stack_heights_guest_mutants.py` runs it with each guest-visible behaviour switched off, and all ten failed: no unfix (tabs stayed short), no wait for commits (no pause, the first read), shares asked for directly, tabs not seen, heights not saved, not put back on a layout change, an added app left to Niri's weights (the third step leaves the median app far from a third, so Niri's share for a new app is too), no projection, the band not counted (with `--band`), and the switcher's row shown only side by side. The side-by-side resize, larger Group and move-reflow smokes passed on the branch in the same hold. Main's build lr8kz4q8 was installed throughout; the logs are in `docs/screenshots/2026-12-06-group-stack-heights` (`guest-run.log`, `unit-mutants.log`). With `--shots`, the development shell opened the switcher, its six −/+ were checked against the projection, and grim took `switcher-stack-heights-dark.png` and `-light.png`, and with `--band` `switcher-stack-heights-band-dark.png` and `-light.png`.

Still open: a workspace snapshot (ADR-0012) does not carry stack heights; a tabbed column whose fixed window is short is not seen as tabbed (Niri's IPC does not say a column is tabbed, so Flow infers it from heights that add up to more than the display); no guest app refuses a height or commits slowly, so refusals and slow apps are covered by the unit tests only; and a column taller than the display because its apps' minimum heights do not fit is taken for tabs.

### Resize edges from Flow's Niri patch (2026-12-07)

With `services.flow.niriResizeEdges.enable` (off by default), a drag of a Group app's left or top edge moves the app on that side, and the edge dragged stays where it was let go. Niri 26.04 sends the same sizes for a drag of a window's left edge as for its right edge, and the same for top and bottom (*Direct resizing*, below). Flow now carries a patch to Niri, `patches/niri-resize-edges.patch`, that adds `interactive_resize_edges` to each window's layout in Niri's IPC: the edges a drag holds, from its start to its end. The option installs it for Niri 26.04 (`programs.niri.package`, `lib.mkDefault`); off, Niri is nixpkgs' own, the same derivation as main's (`opt-in.log`), and the flake's DisplayLink check asserts that for a system that leaves it unset. The flake's test system turns it on, so its module check, and CI, build Flow's Niri. Turned on where it cannot work (a Niri other than 26.04, or a machine's own `programs.niri.package`), the module warns. [docs/engineering/niri-resize-edges.md](engineering/niri-resize-edges.md) says why this change and not tiled windows' positions (upstream's main has those, but they are the same for a top-edge and a bottom-edge drag in a column), and has the draft upstream issue and pull request, not sent.

- **With Flow's Niri.** The controller follows each drag from its start to its end, in whichever event carries the window's layout. Nothing is settled while a drag goes on, however still the pointer is, and the input is not waited for: the settle comes 0.3 s after the drag ended and sizes were still. A size the app commits while its drag goes on, or within 0.3 s of its end, carries the drag's edges to the settle. The app with the edges is the one dragged, and the app on the held edge's side gives or takes: the previous one for a left or top edge, the next one for a right or bottom edge. An outer edge (the first app's left or top, the last app's right or bottom) has no app on its side, and the next app gives.
- **Without it** (the option off, as by default, a machine with its own `programs.niri.package`, or a nixpkgs with another Niri, which is installed unpatched rather than failing the build) everything works as in *Direct resizing* below: the next app gives, and the input says when a drag has ended.
- **The cost, and why it is opt-in.** A machine with the option on compiles Niri from source: 454 s on the 4-core test guest, with Niri's own tests, and about 6 GB of disk while it builds; it has not been tried on a 1 GB device. The user chose (2026-12-07) to keep it off by default rather than make every machine pay that, or publish the patched Niri to a binary cache. CI's module job compiles it on every run, uncached (the test system has it on), and now has 45 minutes.

The tests: `test_direct_resize.py` (now 30 tests: a left-edge and a top-edge drag of the middle app, the app above on screen in a stack the Group lists in another order, outer edges, edges across the layout or of another window, put-backs under the minimum with edges, and the settle's argument) and `ResizeSettleTest` (now 18: on Flow's Niri a drag is settled after it ends whatever the input, and no sooner than 0.3 s after its end however long it was held still, a Flow action drops the edges of a drag waiting to be settled, a drag that changed no size lends its edges to nothing, a drag ends whichever event carries its layout, a window closed mid-drag, a Niri started again asked afresh, and Niri as released still waits for the input). `tests/direct_resize_unit_mutants.py` neutralises 68 behaviours, each caught. Niri's own `interactive_resize_edges_in_ipc_layout` test (in the patch) covers a tiled and a floating window, and `tests/niri_patch_flake_mutants.sh` shows the flake's module check fails when the patch is dropped, when the test system does not turn the option on, when the version gate misses Flow's Niri, and when tiled windows report no edges, and the DisplayLink check fails when the option is on by default or its line is not gated on it. In the guest (1280×800), with the branch's build installed at b3a33d2 (when the patch was on by default) and the session started again so its Niri runs: `tests/niri_group_direct_resize_smoke.py` passed on a development shell and on the installed shell, the middle app's left-edge drag taking from the first app (52.5/17.3/29.5 became 46.9/23.4/29.5) and its top-edge drag from the first app above it (43.2/27.2/25.2 became 39.2/31.2/25.2), with the right and bottom drags as before; `tests/direct_resize_guest_mutants.py` ran the 10 mutants that matter on Flow's Niri, each failing it. With main's build and Niri back, the smoke's check for Flow's Niri (then part of `--installed`, now `--edges`) refused to pass (Niri reports no edges), the smoke passed on a development shell with the next app giving, and the 10 mutants for Niri as released each failed it. The smoke and the guest mutants ask the running Niri on its socket whether it reports edges: `niri msg` is the installed CLI, and a patched CLI fills the field in for a Niri that never sent it. Starting the session again needs Niri to quit first: a display-manager restart alone leaves the old Niri running without a session, and its input stops. All of it is in [2026-12-07-niri-resize-edges](screenshots/2026-12-07-niri-resize-edges) (`guest-run.log`). The wait of 0.3 s after a drag's end came after the guest runs (a review found the settle 0.16 s after a drag held still and let go); only the unit tests have run it. Making the patch opt-in came after them too: with the option unset a configuration gets nixpkgs' Niri, the same derivation as main's (`opt-in.log`, the output of `opt-in.sh` in the guest); the test system's Niri is the same derivation as at 3dc447f, when the patch was on by default; the module and DisplayLink checks built, both warnings came where they should and not in the test system, and the flake mutants that build no Niri each failed their check. `tiled-edges-none`, which compiles Niri, was not run again (`SKIP`): the patch and Niri's test are unchanged, and the guest had 5.5 GB free. A guest that installs Flow's Niri now needs the option in its own configuration.

### Direct resizing (2026-12-06)

A Group's apps are resized where they are, with the keyboard or the mouse, and the other apps follow so the row or stack still fills the screen. The switcher's −/+ under each app are gone, and so is the share shown between them (the user chose to show nothing there).

- **Keys.** Super+Minus and Super+Equal make the focused app narrower and wider; with Shift, shorter and taller. They go through the running shell (`desk resize`), which drops a press while a step still runs, as it drops the wheel's notches. In a Group a key takes the step above: 10% to or from the next app, never below 15%, both apps put back if one refuses, the sizes saved. Outside a Group, and on a Layer, it takes Niri's own −10% or +10% (`set-column-width`, `set-window-height`). A refusal, such as a height asked of a side-by-side Group, is a toast and nothing more: no line is left in Desk or the switcher for a key pressed by habit.
- **The mouse.** Niri resizes a window dragged with Super and the right button, or by its edge, without Flow. The resident controller reads each size an app commits from `WindowLayoutsChanged`. A Group app whose size changed while no Flow action held Flow's locks is settled by a `flow-spaces settle-resize` of its own, once no size has changed for 0.3 s and the user's input has been still as long. The dragged app keeps its new size and the next app (the previous one, for the last) takes or gives the difference (with Flow's Niri, since 2026-12-07, the app on the held edge's side: see above), under the 15% minimum, and the sizes are saved, so a later change of layout, move or recovery brings them back. A drag that leaves an app below 15%, or that an app's size limits refuse, is put back, and a toast says so (*An app can't be narrower than 15% of the display; the Group keeps its widths*). Tabs are left alone. A row within a cell of the display per app (Foot commits up to 8 px less than each width) counts as filling it, and a stack where no app moved more than a line is left alone. So is a change no drag makes: a row or column whose total before was not the display's (a display turned, rescaled or rid of its band, whose change Niri's weights and Flow's proportions already follow, or tabs left for a stack), and an app full width (fullscreen or maximized). Since 2026-12-13 a size whose changes stop within a second after a Flow action changed sizes is the app's own (Chromium commits a height late, after the action let go), unless Flow's Niri reports a drag, and the Group's saved sizes are put back instead, nothing saved: see *ADR-0020's check 4 in the guest: the trial's apps stacked, and the lid*.

**Which sizes are Flow's.** Every Flow action holds `session.lock`, and the controller looks at it when it reads a size: a size read while it is held is the action's, and drops a drag waiting to be settled (the action saves what it makes). An app that commits a size after the action has let go of the lock is not told apart that way. The actions that resize wait for the apps to commit before they let go (leaving tabs now too), and a late size that still slips through is caught by the checks above (a row that fills the display, a stack within a line of where it was, a column whose total changed), not by the lock.

**What Niri 26.04 says during a drag, checked in the guest.** It sends `WindowLayoutsChanged` for each size an app commits, and nothing when the drag starts or ends: its IPC has no grab or button state. So the end of a drag is inferred. Sizes quiet for 0.3 s were not enough: Foot commits heights a line (16 px) at a time, so a slow vertical drag (40 px/s) goes about 0.4 s between sizes, and the guest smoke saw it settled midway. Now the shell's input-idle monitor (Quickshell's `IdleMonitor` with `respectInhibitors: false`, ext-idle-notify v2's input idle) tells the controller whether input has been still for 0.3 s, and nothing is settled until it has. Input counts even while an app holds idle off, as a video player or a call does: in the guest, an idle inhibitor held by another client kept a monitor that respects inhibitors from ever going idle, while the input monitor went idle 0.3 s after the last input. Only a drag held perfectly still for 0.3 s is settled before it ends, and a Group waits after a drag for the user's first pause. Niri focuses the window a drag resizes, and in a stack it shares what that window gives or takes among all the others by their weights, so the first app can move further than the one dragged: the dragged app is the focused one when its size changed, else the one that moved furthest. A drag while tabs show resizes the tabs as one and leaves a height fixed; leaving tabs now brings back the saved heights and waits for the apps, so their late sizes count as Flow's, and a settle measured from tabs does nothing. Super and the right button resize the edge of the third of the window the pointer starts in, and nothing from the middle third.

The tests are in `test_direct_resize.py` (22 tests: the settle side by side and stacked, the dragged app, refusals and put-backs, the not-a-drag cases, the keys in and out of a Group, leaving tabs) and in `test_flow_controller.py`'s `ResizeSettleTest` (9: only Group apps watched, a new window's first size not counted, a size under a Flow action dropped, no settle while input is not still or once the shell is gone, the loop sleeping until the settle is due). `tests/direct_resize_unit_mutants.py` neutralises 42 behaviours one at a time, each caught (`unit-mutants.log`); `tests/stack_heights_unit_mutants.py` was brought up to date and misses none. In the guest (Niri 26.04, 1280×800), `tests/niri_group_direct_resize_smoke.py` passed on a development shell of branch ecf0e0b and again on its installed build (`/nix/store/84bl5a9q…`, put on with `switch-to-configuration test` and main's build put back): the keys side by side and stacked, a fast and a slow drag of each, the slow stacked drag again under another client's idle inhibitor, a drag put back with a toast, tabs, and Niri's own step outside a Group. `tests/direct_resize_guest_mutants.py` runs it against 10 neutralised behaviours (no shell resize, a silent or a kept refusal, no settle, no input idle from the controller or the shell, idle that respects inhibitors, no focus pick, no heights back after tabs), and each fails it. The stack heights and Group resize smokes pass without the switcher's −/+. All of it is in [2026-12-06-group-direct-resize](screenshots/2026-12-06-group-direct-resize) (`guest-run.log`). The smoke waits for a resize step to end before it presses the next key: the shell drops a press that comes while one runs, and the installed run first failed on exactly that.

Still open: an app that leaves a Group while its drag waits to be settled is let go; a size that comes in `WindowOpenedOrChanged` (Niri sends the whole window there when its title changed in the same refresh) is not seen as a resize, as before, though a drag's end there is; on a Niri without Flow's patch, a drag that ends with the user typing or moving the pointer at once is settled at the first 0.3 s pause (on Flow's Niri, 0.3 s after it ends), and on a compositor without ext-idle-notify v2 input idle (Niri 26.04 has it) no drag would be settled at all; a size another program changes outside Flow (not a drag) is settled like a drag, unless it is one of the changes above; no guest app refuses a size, so refusals by an app's limits are covered by the unit tests only; and a workspace snapshot (ADR-0012) still does not carry stack heights.

### Side-by-side widths: steps, adding and removing apps, and the switcher's shares (2026-11-24)

The review of the width check found older ways a row could be left wider than the display, or shown wrongly. All widths here are now shares of the display.

- **The switcher showed each app's share of the Group's total.** Now it shows each app's share of the display's width, so a row with a gap or one wider than the display shows as such. When the display's width is unknown, it falls back to shares of the total; the buttons then stay enabled, and a step stops before changing any width, saying Niri did not report the display's size.
- **A step counted in shares of the row's total.** A step now moves the app by exactly 10% of the display. The app it trades with takes the rest, so the row fills the display even if it had a gap or was too wide, as long as that app stays at 15% or more. On a gap that app can grow a lot: 20/20/20 widened at the first app becomes 30/50/20. On a row far wider than the display, such as 60/60/60, no step is possible; stacking the Group and returning it side by side restores its saved proportions. The switcher's −/+ ask the same question on the same exact shares, not the rounded ones it shows, so a button that is shown enabled is a step that is taken.
- **A refused step left the row as the refusing app made it.** If the app losing width keeps a minimum, the two widths add up to more than before, and the row no longer fit. Flow then saved shares of that row's total, which never reached `groups.json`, because the action failed. Now both apps are asked back to the widths they had, measured as shares of the display. The message says the Group keeps its widths; before, it said "keeps the closest size".
- **Adding an app beside a side-by-side Group kept every width as it was.** A neighbor at full width made the row twice the display, and its shares of that total were saved. Now the new app takes an equal share, and the others keep their saved proportions to each other, as a Layer added to the Group already did. That code now lives in Add, which Add to Group on a Layer uses. Before any width changes, Flow checks the Group, the neighbor and focus again, as it already did for a stack. It then waits for the apps to take the widths. If one refuses, the Group's apps go back to the widths they had, the new app is set to full width, as a space is, and it is not added.
- **Removing an app from a side-by-side Group left a gap** and saved shares of the total. Now the remaining apps keep their proportions to each other and are asked to fill the row. Flow does not wait for them, and a failed request does not stop the Group being saved without the app: the app has already left, so there is nothing to undo. If a remaining app refuses its width, nothing says so; the switcher shows the row as it is, and the saved proportions fill the display.

The tests are in `test_member_resize.py`. One test steps every app both ways on rows that fill the display, have a gap, or are too wide. It checks that each enabled button moves the app by exactly one step and fills the row, and that each disabled one is refused without a change. Rows include shares that are not whole percentages, among them 50/25/24.96 of a 1366-wide display. It fails with steps of the total, without the neighbor taking the gap, with the buttons' old rule, and with the buttons judged on the rounded shares they show. A second NEMESIS review found that last disagreement in the first rework, where an app at 24.6% showed as 25 and its enabled − was refused. Further tests fail without each of these: the put-back after a refused step, the width requests, the settle check, the re-check and the put-back when adding, filling the row when removing and saving the removal when that fails, and the switcher's shares of the display. In the guest (Niri 26.04, 1280×800), `niri_group_resize_smoke.py`, `niri_larger_group_smoke.py` (adding and removing apps side by side) and `niri_layer_smoke.py` (a Layer joining a side-by-side Group) passed. The resize smoke ended at 43/33/23, against 43/33/24 before: Foot snaps widths to whole cells, and a step is now exactly 10% of the display. The Layer joined at shares of 39/27/33 of the display; main shows 40/26/33 of the total for the same widths. The layer smoke needs `gio` on PATH, as the installed wrapper provides; without it, it fails to open the app on main too. No guest app refuses a width, so refusals are covered by the unit tests only.

After #57 was merged (5effb5c) and installed in the guest as generation 58, `niri_move_display_smoke.py` and `niri_move_reflow_smoke.py` passed twice each with the installed code in /etc/floe-test/flow. The second output, Virtual-2 at 1024×768, was connected for the runs and disconnected afterwards. As on generation 49, the reflow smoke's Group was stacked for the portrait display and returned side by side when moved back. That smoke widens its first app by one step before the move, so it runs the new step code. But its row fills the display, where shares of the display and of the total are the same, so it does not test what #57 changed. Foot's thirds measured 426/428/426 pixels, and the step saved 43.28/23.44/33.28.

### Side-by-side widths are checked against the display (2026-11-24)

After Flow asks for side-by-side widths, it waits for the apps to commit them before it saves the layout. This happens when changing a Group's layout, resizing a member, moving a Group to another display and recovering a session. Until now each app's width was measured as a share of all the Group's widths added together, and a share within 0.05 of the saved one passed. So a row wider than the screen could pass. For example, at 20/80 an app that ignored its 80% and stayed full width measured 0.83 of the total, and the first app 0.17. The change was saved as side by side, wider than the screen. At 25/75 the same thing passed when the app stayed at 99%.

Each width is now compared with its share of the display's logical width, within 0.05. The row must also fit the display, with one logical pixel per app allowed for Niri's rounding. The display's width is read from Niri only once the apps' widths can be measured, and once per wait. Flow's Niri has no gaps or struts, and the shell's layer surfaces reserve no space, so the columns share the whole width. A Group that does not fit is refused as before: the layout change says "Application size constraints prevent the saved proportions" and stays pending, a resize puts both apps back, a moved Group is stacked, and recovery reports the size constraints. If Niri does not report the display's size, Flow does not guess: a layout change or resize stops with that message (the layout change stays pending), a moved Group is stacked, and recovery says the Group's proportions were not checked and goes on with the rest.

`test_group_layout.py` covers both checks. The 20/80 case fails if Flow goes back to comparing with the total. Three apps at 37% each where thirds were asked fail without the row check. Two apps at 40% where 50/50 was asked fail without the per-app check. Three thirds a pixel over each settle and 13 pixels over each do not, which pins the allowance. `settled_ratios`, used by resizing and moving, and session recovery (`test_restore.py`) each have a case that fails with the old comparison; recovery also has one on a 1280-wide display, and one without a reported size. A Group moved to a display whose width is unknown is stacked (`test_move_display.py`). A NEMESIS review found that the first version let a missing size escape from moving and recovery, after the windows had moved, and that the allowance and recovery's display were not pinned by any test; all are fixed. The test fakes of Niri now size tiles from their display's logical width.

In the guest (Niri 26.04, 1280×800), `niri_group_resize_smoke.py`, `niri_group_side_by_side_smoke.py` and `niri_move_reflow_smoke.py` (with the second output connected, then disconnected) passed with this change, and with main. The side-by-side tiles measured 636 logical pixels each at 50%, 0.497 of the display, a row of 1272. The side-by-side smoke needs a window on the focused workspace: on a guest with no windows, Niri removes the empty workspace it starts from, and both main and this change fail its last check, that the workspace was restored. None of these smokes has an app that refuses its width, so the refusal itself is covered by the unit tests only.

After #54 was merged (64ab56c) and installed in the guest as generation 49, `niri_move_display_smoke.py` passed and `niri_move_reflow_smoke.py` passed again, twice each, with the installed code in /etc/floe-test/flow. The second output, Virtual-2 at 1024×768, was connected for the runs and disconnected afterwards. The move-display smoke's three-app Group arrived side by side on the 1024-wide display, so its widths passed the new check against a display other than 1280. The reflow smoke rotates Virtual-2 to portrait (768 wide) and restores it. Its 43/23/33 Group was stacked "for the portrait Virtual-2", not "to fit", so its row passed the check at 768 before the portrait rule stacked it. Neither smoke reaches the "stacked to fit" branch, which, like the refusal, is covered by the unit tests only.

### Work indicator and Group focus

Following the v1.0 demo, Work shows a small capsule at the bottom right with the active space's place in this display's Flow (*02 / 05*) and previous/next buttons. For an active Group it also shows *Group* and a switch with one button per app, the focused one highlighted. Selecting an app focuses it. When focus moves to another app in the same Group, by the switch, Super+Up/Down or a click, a toast names it (*Foot Client is now focused*, adding *menus updated* when the app menu is enabled). Apps are named from their desktop entry, falling back to the window title. On screens narrower than 800 pixels only the position is shown, so it never overlaps the bottom controls. The capsule hides while Desk, Overview, the switcher, the launcher or an app menu is open.

Since ADR-0014 (resting chrome by device) the capsule shows only for 1.2 s after a move between spaces, and takes no clicks; it no longer shows in Niri's overview. The space's position and its arrows are in the opened Island (and in the band of a notched MacBook).

In the guest, the development shell showed *Group · Foot · Foot Client* and *02 / 02* beside a neighboring app. Super+Down's backend action moved focus to Foot Client, the switch followed, and the toast read *Foot Client is now focused*; the toast was also read back through the shell's IPC. The capsule's buttons were not clicked, since there is no pointer automation in the guest. They call the existing focus and navigation actions.

### Layers

Floating windows are Layers: they are listed under *Layers* in the switcher and are not spaces, so they do not count in the Work indicator. Super+Left/Right from a focused Layer moves from the space beneath it; at the end of the strip focus stays on the Layer. Layers are left out of saved sessions and their checks, so an open Layer, including one of a Group app, neither pauses automatic saving nor needs recovery. Search offers *Open as Layer* for each app, after the ordinary entries. The app's new window, recognized by its desktop ID or `StartupWMClass`, is floated at 45% × 60% and centered. Niri first opens it as a column after the active one, possibly inside a side-by-side Group; floating it closes the strip up with every column's size kept. *Make Layer* in the switcher floats the focused app when it is standalone, unpinned and not in a Group. While a Layer has focus, the Work indicator shows *Layer · Name* with *Make space* and *Close*. *Make space* tiles it after the current space as a full-width column. *Close* asks the app to close, and Niri returns focus to the column the Layer was opened from. *Add to Group* in the switcher's Layers row tiles the Layer after the Group beneath it and adds it there. In a stack it joins the bottom; side by side it takes an equal share while the others keep their proportions to each other. Over a space that is not a Group, or a full Group, the Layer stays as it is. In the guest, a Layer joined a pinned, resized side-by-side Group at 40/26/33; without the share the test fails.

Before relying on Niri, its behavior was checked in the guest. A floating window returns to tiling after the active column. Closing a floating window focuses the remembered tiled window. A new window opened from under a floating window goes after the remembered column. `niri_layer_smoke.py` then passed with a pinned app, a pinned, resized side-by-side Group, a neighbor and a Layer from a disposable desktop entry:
- Opening the Layer left every tiled column, width, pin and space unchanged.
- Closing it returned focus to the same Group app, with the same Flow state.
- The neighbor became a Layer and came back as its own full-width space after the Group.

On a portrait output a Layer is a bottom sheet: full width and half height, anchored to the bottom edge so the top of the space stays in view. `niri_layer_sheet_smoke.py` rotated the guest output to 800×1280. The Layer sat at (0, 640) with size 798×634, and back in landscape it was centered at 576×474. The transform was restored afterward. With the portrait case disabled, the test fails. The same test found that Niri centers a window by its size before the app commits a new one, so Flow now waits for the new height before centering. An open Layer reshapes when its output rotates. The automatic-layout pass runs every 2 seconds while a Layer Flow shaped is open; when a Layer's output has rotated, it gets the new shape without moving focus. `layer-shapes.json` in Flow's state directory records which windows Flow shaped as Layers, and for which orientation, within the Niri session. Only those are reshaped; floating dialogs Flow did not make Layers are never touched, and a Layer the user resized is left alone while the orientation stays the same. Every locked action compares each recorded Layer with its output's orientation, so a rotation is noticed whenever Flow next acts. Unit tests cannot reach the file, which is only written inside a locked action. In the guest, a centered Layer became a sheet at (0, 640) after a rotation and focus stayed on the app beneath; with the reshape disabled the test fails. The smoke test found that a promoted Layer kept its compact width, which is now reset. An extra refocus step before closing turned out to be unnecessary on real Niri and was removed. Through the development shell's IPC, `open_layer foot.desktop` opened Foot as a centered Layer over a side-by-side Group, and the indicator showed its controls.

### Groups beside other windows of their apps

Before, a second window of any member app, on any workspace, made a Group unrecognizable. Now `groups.json` binds each Group to its window IDs together with the Niri session. In that session a member is its bound window, so other windows of the same app are separate spaces. Every lookup checks the window: moving, Make Layer, stacking, pin rules and the side-by-side pause all treat another window of a member app as its own space. A window that cannot be told apart from a member, without a binding from this session, is still treated as possibly in the Group. Once a bound member closes, other windows of its app are free. Bindings are made when a Group is created, an app is added or a missing app is opened. They change only when the Group's windows change, so other windows opening do not rewrite the registry. If a bound window closes, another window of that app stands in only when it shares a column with the Group's other windows, i.e. the user stacked it back in. Otherwise the member is reported closed, and opening it from the switcher binds the new window. A binding from another Niri session, as after a restart, is ignored. There each member app must have a single window, or the user chooses: the Group's repair card asks *Which Foot window belongs to this Group?* and lists the candidate windows on this workspace by title. Only tiled windows on this workspace are offered. Choosing one binds it, along with every member that is already unambiguous. *Choose again* forgets a choice that left the Group not working. A member app not chosen yet takes the window stacked with the chosen one, so choosing one window of a stacked Group restores it. A side-by-side Group needs a choice for each ambiguous app. Flow never picks a window itself. Older generations ignore the new `bound` field. Since 2026-12-03 saving keeps a bound Group beside other windows of its apps, and recovery reopens every window and binds the Group to the windows it found again ([*Several windows of one app*](#several-windows-of-one-app-2026-12-03)). A Group whose apps have a second window but no binding in this Niri session is saved as no Group: Flow would have to guess its member, and Spaces shows it as none, so the windows are saved without it and saving goes on. `groups.json` keeps the Group for the repair card. Recovery never puts a window it did not open into a Group of an app with several saved windows, never binds a Group to only some of its members, and never rebinds a Group or pin bound now to such a window: it names the Group or pin for the user to finish (out of scope since 2026-12-03, see *Several windows of one app*). The resident controller still pins an app's one open window, as without recovery; recovery names a pin it did not restore.

`niri_same_app_smoke.py` passed in the guest with two windows each of two Foot app IDs:
- A Group formed from one window of each.
- Side-by-side, resize and stack changes moved only the Group's windows.
- Closing the Group's editor left a reported gap rather than adopting the other editor.
- Opening the missing app bound its new window.

With stand-ins allowed from older windows, the test fails. The same test then marks the Group's binding as coming from an earlier Niri session, simulating a restart without ending the guest session. Both apps' windows were offered as a choice, and choosing the terminal brought the stacked Group back. Ignoring stack evidence makes this step fail. The development shell showed the choice on the Group's repair card. A real Niri restart was not performed, because it would end the guest's session.

### Flow Platform API, version 1

[ADR-0009](engineering/ADR-0009-platform-api-v1.md) defines the first slice. The `flow-api` service owns `io.github.mattonik.Flow1` on the session bus and exports two interfaces:
- `…Spaces`, for any caller: `GetCapabilities`, `ListSpaces`, `FocusSpace` and a `Changed` signal with no payload.
- `…Control`, for unsandboxed callers only: `ListSpaces` and `FocusSpace`.

Through `Spaces`, a space shared with other apps shows only the caller's own windows' titles and app IDs. Focusing requires that one of the caller's windows already has focus, so an app can't take focus from another one. Spaces have stable IDs. A pin is `pin:` plus its ID and a Group is `group:` plus its ID. A space that is neither gets a session-scoped `window:` ID hashed from the window, so raw Niri IDs are never exposed. Errors are structured D-Bus errors such as `NotFound`, `NotAuthorized`, `DisplayUnavailable` and `RateLimited`.

Callers are identified the way XDG portals identify them:
- **Flatpak apps:** `/proc/<pid>/root/.flatpak-info` gives the app ID. A Flatpak app sees and focuses only spaces with its own windows, and `Control` refuses it.
- **Unsandboxed callers:** they may use `Control`. On `Spaces` they act as the app whose process they descend from, for example a command run in a terminal acts as that terminal.

Rate limits follow a Flatpak app across all its connections. The service reads state through a new read-only `flow-spaces observe`, which neither reconciles pins nor writes state, apart from creating an empty Group registry on a fresh installation. It focuses through the same `flow-spaces` actions as the shell, and turns Niri's event stream into debounced `Changed` signals. The NixOS module installs the `flow` CLI, a D-Bus activation file and a `flow-api` systemd user service.

`niri_flow_api_smoke.py` passed in the guest on a private bus from `dbus-run-session`, using the development copy:
- Version 1.1 and its feature list were negotiated.
- `flow spaces list` showed a pin ID and an opaque window ID.
- `busctl` focused a space through `Control`.
- A command inside a third app saw only its own space and title, focused it while it had focus, and focusing another app's space was `NotAuthorized`.
- An unknown space was `NotFound`.
- `flow events watch` reported a change after focus moved.
- Of 25 rapid calls on one connection, the last 5 were `RateLimited`.
- With another app focused, a command in the third app raising its own space was `NotAuthorized` and focus stayed. The step first exposed a real race: a 300 ms snapshot cache let a call made right after another app took focus pass the check on stale state. Focus is now always authorized on fresh state. Five repeated runs pass, and with the cache restored the steal succeeds in three of three runs and the test fails.
- SIGTERM stopped the service together with its event-stream child.

With apps allowed to see every space, or without the child cleanup, the test fails. Unit tests cover the policy against a fake `/proc` and a real `observe` snapshot from the Niri model.

The module was evaluated in the guest from the flake. The built activation file, user unit and CLI were checked, and a private bus started the packaged service by activation on the first `flow version` call. That run found the event-stream child surviving the service, which is now fixed.

Version 1.1 adds `Control.PinSpace`, `UnpinSpace` and `MoveSpace`, and a `System` interface with `ShowDesk`, `ShowOverview` and `ShowLauncher`. The CLI gained the matching commands.

`PinSpace` names the window to pin, through a new `flow-spaces pin <window>`, so it is one locked step that never moves focus. A focus change during the call cannot pin the wrong space. A move past either end of the pins is refused, not silently ignored.

System requests never close anything. While any other shell surface is open they do nothing and return `InvalidState`.

Apps are gated on Niri's per-window `is_focused`, not on the workspace's active window. In the guest, opening the installed shell's Desk or Niri's overview turned the app's `is_focused` false while it stayed the active window, which is the gap the first version had. Sandboxed apps may not open the launcher.

Through `Control`, the guest smoke test pinned an app's space with focus kept on the other app, moved the pin left, and unpinned it; a second unpin was `NotFound`. Against a development shell, `System` then opened Desk, and a second request left it open. `ShowOverview` with Desk open was `InvalidState`, and Desk stayed open. The overview and the launcher each opened, and a second request left them open. With *show* sent through the toggling shell call, the test fails.

A real Flatpak app, FlowProbe (`tests/flatpak/flow_probe.py`), was tested in the guest with Flatpak 1.18 (2026-11-21). `niri_flatpak_api_smoke.py` builds it on the bare `org.freedesktop.Platform` 25.08 runtime with only `--socket=wayland` and `--talk-name=io.github.mattonik.Flow1`, and drives it through Flatpak's D-Bus proxy on a private bus:
- The bus names Flatpak's `xdg-dbus-proxy`, inside the sandbox, as the caller, and its `/proc/<pid>/root/.flatpak-info` names the app; the service offered it no `control.*` features.
- It listed exactly its two spaces. In the column it shares with another app, it saw only its own title and app ID, and no answer contained the titles or app IDs of the test's other windows.
- A native window that sets FlowProbe's app ID is not FlowProbe's: it was not listed, and while it had focus, `ShowDesk` and `FocusSpace` were `NotAuthorized`.
- Without focus, `FocusSpace` (its own space and another app's), all five `Control` methods and all three `System` requests were `NotAuthorized`, and nothing moved or opened.
- With focus, it opened the overview and Desk, and focusing the shared column moved focus to its own window there, not the other app's window above it. `ShowLauncher` and `Control` stayed `NotAuthorized`.
- Of 21 calls spread over three connections, only the last was `RateLimited`.

Each refusal, listing, ownership and limit check failed when the guard it covers was neutralised in a throwaway copy of the service.

The smoke was broken from 2026-11-21 until 2026-12-01; it failed when run on 2026-11-26 and 2026-12-01 with *Timed out waiting for the overview FlowProbe asked for*. It and 7c028b9, which made `ShowOverview` open Flow's own Overview as ADR-0009 says, were written on parallel branches. 7c028b9 moved `niri_flow_api_smoke.py` to Flow's Overview; merge dd57d92 joined the two and left this smoke waiting for Niri's overview. It now waits for the shell's `overview_state`, says in its failure whether Niri's overview opened instead, counts an Overview still opening as open in the no-focus check, and closes Niri's overview afterwards if the run left it open. In the guest on main's builds (946d7d7 and 16cf91e), main's smoke failed three times that way and the fixed one passed four times, the real state unchanged. Against a copy of the shell whose `ShowOverview` opens Niri's overview, as before 7c028b9, the fixed smoke failed, said Niri's overview was open, and left it closed.

NEMESIS reviews of the test found these defects, now fixed:
- **Window ownership by app ID:** a sandboxed app owned every window whose Wayland app ID equalled its Flatpak ID. A Flatpak sideloaded under a native app's ID could read that app's window titles, act whenever that app had focus, and show its name on activities. A window is now the app's only if Niri's PID for it is inside the app's sandbox.
- **Focus in a shared space:** focusing an unpinned space shared with another app focused the space's first window, which could be the other app's. An app now gets its own window. A pinned space is still focused as Super+number does.
- **Unbounded text:** `clean()` read an activity title or detail of any length before cutting it, so a Flatpak could stall the service, which answers one call at a time, with one huge string. Only the first four times the limit is now read, and a cut string ends in "…". This is unit-tested; the smoke does not send such a string.

Not done: the shell does not use the API yet, and the service was not run as the installed systemd unit. Callers and windows are identified by PID, not pidfd. A sideloaded Flatpak can take the app ID of an app installed natively; its windows stay apart, but its activities show that ID. A Flatpak's X11 windows are not its own. Confinement other than Flatpak is not recognised. Calls are answered one at a time. Groups, displays, Layers, search providers and activities are not in this version.

### Activities

[ADR-0010](engineering/ADR-0010-activities.md) adds `io.github.mattonik.Flow1.Activities` to the Platform API (version 1.2) with `Start`, `Update` and `Finish`. An activity belongs to the bus connection that started it:
- It ends when finished or when that connection closes; there is no idle timeout.
- A caller may have three at once, and a Flatpak app counts once across its connections.
- Text is cut to one printable line; blank-looking characters and stacked combining marks are removed.

The service labels each activity with its owner, never with a name the app chose:
- **Flatpak app:** the app ID of its sandbox.
- **Unsandboxed caller:** its process name, or the program that ran the `flow` CLI.

The service publishes live activities to `$XDG_RUNTIME_DIR/flow-activities.json`, and the shell watches that file:
- The island shows the newest as a chip with the owner, the title, a progress fill and a count of the others. The chip fits the space the island has left on its screen and becomes a dot on narrow screens.
- Desk lists every activity under *Activities*.

The CLI adds two commands:
- `flow activity run TITLE -- COMMAND` holds an activity while a command runs. It forwards termination signals and always returns the command's own exit status.
- `flow activity progress TITLE` shows percentages read from standard input, one update a second at most. The last value always goes out, even without a final newline, and carriage-return progress such as rsync's works.

Neither command lets a refused or failed activity call stop the work it reports: standard input is still drained, so a pipeline never breaks.

`niri_activities_smoke.py` passed in the guest on a private bus and its own runtime directory, against a development shell:
- Progress went from 25% to 60% with a detail line and ended at end of input.
- A build showed while its command ran and ended with it.
- A caller was refused a fourth activity, and its three ended when it was killed.
- A service killed with SIGKILL, and a shell and service stopped normally, left no Niri event stream behind. The test is a child subreaper, so a leaked stream would be re-parented to it and caught.

Unit tests cover:
- the activity book: ownership, the per-app limit, text cleaning and owner labels
- the CLI through a stand-in for PyGObject: refused calls that are not fatal, a pipe that never breaks, the last line, carriage returns, non-numeric lines, exit statuses and forwarded signals

A NEMESIS review of the first version found the bugs these tests now pin down:
- The CLI's throttle ran at exactly the service's rate limit, so `flow activity progress` failed after about ten seconds and broke the pipe it was reading.
- `flow activity run` reported failure for any command over the ten-minute expiry, which has been removed.
- A Flatpak app could get around the limit with more connections, and could pick its own owner label.

Stopping the shell had leaked its `niri msg event-stream`, a bug older than Activities. The event streams of the shell and the service now run under `setpriv --pdeathsig`, so they end with their parent, and fall back to a plain stream without `setpriv`.

The same FlowProbe run covered activities from a Flatpak app. They showed its app ID as owner, though it asked for another owner. A fourth activity on a fourth connection was refused, one connection could not finish another's activity, and all three ended when the app exited.

Not tested: the narrow-screen dot outside the layout code.

### The prototype's Overview, home indicator and search (2026-11-21)

Flow used Niri's own Overview (a vertical zoom of workspaces), fuzzel for search and two buttons at the bottom; none of it looked like the prototype (`docs/Flow_v1.0_Contextual_Menus.html`). These are now Flow's own surfaces, styled from the tokens:
- **Overview** (Super+O, the home indicator, Desk's *Overview*, the Platform API's `ShowOverview`):
  - **Header:** "YOUR WORK / MAIN DISPLAY", **Overview.** and "Every space in its place."
  - **The row:** this display's spaces in one row, the selected one centred with a 2 px ring. Each card has a caption with its pin number or a dot, its name, and PINNED, GROUP or SPACE.
  - **Navigation:** half-pill rails at the screen's edges. A tool bar: *Open selected*, *Pin space* or *Unpin*, ← →, and *Your desk*. *Shortcuts* opens Floe's shortcuts sheet.
  - **Keys:** Left/Right, Home/End and the wheel choose; Enter or a click returns; Up, or the home indicator again, goes on to Desk; Escape returns unchanged.
  - **The selection** is a space, not a position, so it stays put when a refresh replaces the list, for example when a title changes or a window opens.
  - **Card images:** Niri offers no capture of one window, but a space fills its display while focused. So each card shows the snapshot taken the last time its space was on screen, as a phone's app switcher does: `grim`, at the display's own resolution (scaling in `grim` cost more than the capture), decoded at 640 px wide, cropped exactly to below the Island and above the home indicator.
  - **When snapshots are taken:** only in the plain work view, and only when the focused space changes and has settled for 0.7 s; a title change is not a move. A settled space whose picture is under a minute old and was taken of the same state (its windows, titles, focus and shares, on the same display size) is not taken again (2026-11-23). Opening Overview takes a fresh one unless a move is still settling.
  - **Where snapshots are kept:** in `$XDG_RUNTIME_DIR/flow-snapshots` only, and never without a runtime directory. They are deleted when their space closes and when the shell starts or stops.
  - **Why not Qt's own capture:** Qt's `grabToImage` crashed Quickshell 0.3.2 on Niri, in every run that used it. Niri's screenshot action would fill the clipboard.
- **One surface at a time:**
  - Desk, search, the switcher, quick settings and notifications each close Overview.
  - Any of them opening while Overview is still taking its snapshot cancels it.
  - An error or a pin from Overview is a toast, not a Desk opened underneath.
  - The Desk gives search the keyboard, and the app menu and automatic layout never act under these surfaces.
  - Niri's top-left hot corner is off, because Overview is Flow's. Niri's live overview stays in the Spaces switcher, and the touchpad's four-finger swipe still opens it.
- **The home indicator:** a 48 × 4 line on a dark halo, so it reads over light and dark apps (65 px and accent on hover). It replaces the *Overview* and *Spaces* buttons.
  - It takes input in only the bottom 126 × 24, the prototype's size, because Flow's columns reach the screen's edge.
  - Tap it or drag it up: from work to Overview, from Overview to Desk, from Desk back to work.
  - The Spaces switcher moved to Desk (now its foot, *Spaces*) and stays on Super+Tab.
- **Search** (Super+K or Super+Space, Desk's search, the Island's *Apps*, which shows apps only):
  - **The palette:** a shade and a 620 px palette with an 18 px radius. The field has a search icon and a close button.
  - **Results:** each has an icon tile (the app's icon, or a line icon for its kind), a title, a detail line and ↗. The chosen row has a 2 px focus edge.
  - **Footer:** "Enter to open · ↑ ↓ to choose · Esc to close". Escape works from anywhere in the panel.
  - **Behaviour:** `flow-search --json` lists the results, the shell filters them as you type and runs the choice. Apps and files open through `flow-search --open`, in their own scope. See *Search on the installed system*.
  - **What is listed:** Flow settings, quick settings, pins (also other displays'), open windows, recent files and installed apps, each app also as a Layer. Apps without a desktop file are left out, since they cannot be opened by name.
  - **No fuzzel:** `flow-search`'s fuzzel mode was removed on 2026-11-21. On 2026-11-22 the unused `flow-apps` launcher, its themed wrapper and the generated fuzzel themes went too, and Flow no longer installs fuzzel.
- **Platform API:** `ShowOverview` opens Flow's Overview, and `ShowLauncher` opens the panel's app view. Both count an Overview that is still opening as open.

Tests:
- **`niri_prototype_surfaces_smoke.py`:** drives a development shell in the guest through its IPC calls. It checks that Overview opens on the focused space and keeps the chosen space when a window opens, that pinning from it keeps Overview without a Desk, that Overview again goes on to Desk, and that search opens over Desk. Desk during Overview's opening wins, ShowDesk then is busy, and Desk over an open Overview replaces it. With grim, a settled space gets a snapshot and Desk never does. Four mutations of the review's failure cases each fail it: the selection reset, the pending Overview, a pin opening Desk, and Desk over Overview.
- **`test_prototype_surfaces.py`:** checks the JSON results and the configuration.
- **Screenshots:** both appearances were captured in the guest with three apps.

Not verified: a touch drag on the home indicator, a physical wheel, and the Overview with several displays. A pointer's tap, swipe up and wheel notches have been checked since 2026-11-22 (see *Pointer in the guest tests*). On a second display it shows that display's spaces, but snapshots come from the island's screen.

### The prototype's Island and Desk (2026-11-21)

The Island and Desk now follow the prototype (`docs/Flow_v1.0_Contextual_Menus.html`, desktop mode) instead of the generic capsule and button rows:
- **The Island** is a 44 px tab hanging from the screen's top edge: square above, a 14 px radius below, no line along the top. It is the same in work, Overview and Desk, and has the same controls as before: *floe.*, *Apps*, an activity, the clock, notifications and quick settings.
  - Its buttons are 44 px tall, the brand's touch minimum (the prototype's tab is 36). They draw 36 px with a 10 px radius, concentric with the tab's lower corners.
  - The opt-in app-menu trigger shares the tab's row, flush with the top edge too. Overview's snapshots are cropped below that 44 px row.
  - Quick settings, notifications and, on a narrow screen, the app-menu trigger hang 12 px below it, as the prototype's panels do.
- **Desk:**
  - **Headline:** "Everything in its place." as display type, in DemiBold (600). It is 7.9% of the screen's width, between 40 and 116 px and at most 11% of the screen's height, and 44 px when Desk is narrower than 600 px. On a screen under 600 px tall the space around the search field shrinks too.
    - Lines are at 0.97 of the size. That is a fixed line height: a proportional one multiplies Noto Sans's own line gap.
    - Tracking is −5%, and "place." is in the accent.
  - **Headline font:** the tokens name Manrope as the brand face, but nixpkgs removed it ("its source has been pulled"). The brand guidelines rule out forcing a remote font download, so the headline uses the Noto Sans fallback. On 2026-11-21 it was decided to keep Noto Sans rather than fetch Manrope from Google Fonts.
  - **Eyebrow:** "FLOE / YOUR DESK", after a small accent light.
  - **Search field:** "Search anything, start anywhere…" with *Super K*, 59 px tall with a 15 px radius.
  - **Pinned spaces:** cards, two to a row (one per row in *Edit pins*, with its arrows and ×), with the pin number in the accent. A long display name in the section label is cut short with an ellipsis.
  - **Tools:** four tiles, 80 px tall: *Search*, *Apps*, *Files* and *Settings*. On a screen narrower than about 750 px (content under 700 px), the pins and tools stack.
  - **The foot:** what is on this display ("3 spaces · 2 pinned · 1 Group"), then the ways on: *Overview*, *Spaces* (the switcher), *? Shortcuts* (Floe's shortcuts sheet) and *Return to work*. They are quiet, link-like 44 px buttons that hover and focus reveal. On a narrow screen (content under 560 px) the summary takes a line of its own above them.
  - **Notifications** left Desk's tools: the Island's bell, which Desk also shows, opens them.
  - **No overlaps:** Desk's content stays between the Island's 44 px band and the home indicator's 44 px band, and never scrolls under either one. Their input would otherwise take the foot's clicks.
  - **Glass:** the field, cards and tiles share a new `glass` button variant: a 4% wash of the text colour (8% under the pointer), and an edge at half the border's strength that turns to the accent under the pointer. See the accessibility audit for why the edge may be faint.
  - **Backdrop:** the prototype's ambient light, a soft accent glow above the headline and a fainter one low on the right, over a faint 46 px grid. It is decoration and takes no input.

Verified:
- **Screenshots** in the guest, with two pinned spaces:
  - at 1280 × 800 in both appearances, also with no pins;
  - at output scales 1.25, 1.6 and 2 (logical 1024 × 640, 800 × 500 and 640 × 400), each scrolled to the top and to the end;
  - at 2.4 (533 × 333), for the foot's narrow layout.

  Nothing overlaps at any of them. On the short screens Desk scrolls, and its content stops at the Island's and the home indicator's bands.
- **Source checks** in `test_desk_layout.py`, scoped to Desk's window: its Island, the four tools and the four foot entries, the handler each one runs, and that the content keeps clear of the Island's and home indicator's bands. Each assertion was shown to fail when the code it covers was changed.
- **The existing smokes** pass. They drive the shell over IPC and never render Desk, so they cover none of this layout.

Not verified: hover and pressed states of Desk's buttons. Of Desk, the guest's virtual pointer (2026-11-22, see *Pointer in the guest tests*) has so far tapped only its home indicator.

### The prototype's system panels (2026-11-21)

Quick settings and notifications now follow the prototype's Island panel (`hub-panel` in `docs/Flow_v1.0_Contextual_Menus.html`). Both are one component, `SystemPanel`:
- **The panel:** it hangs 12 px below the Island, 370 px wide (less on a narrow screen), with a 19 px radius and 23 px inside. It has a title, any tools, and a close button whose glyph lines up with the notifications' dismiss glyphs. It drops in over 220 ms, or at once when motion is reduced.
- **Height:** it is capped 80 px short of the screen and scrolls beyond that. Tab scrolls the focused control into view, as on Desk.
- **Keyboard:** a shown panel holds the keyboard; Desk underneath gives it up for either panel (before this, only for notifications and search). Escape and the close button ask the panel to close; each panel clears only its own flag.
- **Rows:** a label, a value at the right and a chevron when the row opens something, over a hairline. A row that only shows a value (*Sound*) is plain text, not a button.

**Quick settings:**
- **Rows:** *Network* shows the connectivity (in the success colour when connected) and opens the Wi-Fi chooser. *Edit connections* opens the connection editor. *On-screen keyboard* shows or hides it.
- **Sound:** the level, then a volume slider and *Mute*.
  - The slider replaces the − 5% and + 5% buttons. It can be dragged, tapped, or moved with the arrow keys, 5% a step.
  - It follows changes made elsewhere, except while it is pressed, so a drag never jumps back to a PipeWire update that is a step behind. Its `Binding` restores nothing when it pauses: Qt 6's default would put back the value from when the `Binding` last took over, and a key press counts as a press, so the first arrow key would have set the volume to 5%.
- **Media and errors:** the media player row and any audio error follow, as before. The separate *Close* button is gone, since the header has one.

**Notifications:**
- **Order:** newest first, each with its app in small capitals, its summary (up to three lines), its body (plain text, up to six lines), its actions and a dismiss button. Actions without a label are not shown, since they would be blank buttons without a name; each action is at least 44 px wide.
- **Clearing:** *Clear all* in the header dismisses every one (*Clear* on a narrow panel, so the title keeps its room).
- **Empty:** a bell, "No notifications" and "They gather here, above every space."
- **The list is rebuilt on each change.** Newest first is a reversed copy of the server's list, so reading and Tab order match the screen. A notification arriving or going therefore loses keyboard focus inside the list. It holds at most 20.
- **Opening:** the shell's IPC gained `notifications`, which toggles the panel as `quick` does quick settings, for scripted checks.

Tests:
- **What they check:** `test_system_panels.py` and the rewritten `test_notifications.py` check the source text, because the harness cannot render QML or send input. They cover:
  - the panel's place, screen cap and scrolling, its keyboard focus, and Escape and close;
  - each panel clearing its own flag, and Desk giving up the keyboard;
  - the rows' commands and focus, the Sound row not being a button;
  - the slider's step, its setter, the bodies of `setVolume` and `toggleMute`, and its `Binding` with `RestoreNone`;
  - touch sizes, from each control's own properties: a width must be a plain number of at least 44, or `Math.max(44, …)`;
  - newest first, dismiss, *Clear all*, labelled and sized actions, and the empty state.
- **Mutations:** 31 mutations of the shell each fail one of the two files. Among them are the review's wiring cases: a scope that never takes focus, no layer-shell keyboard, rows or the slider without focus, no-op volume and mute bodies, a 50% step, a removed screen cap, a 30 px button width on its own line, unbounded and blank actions, and the restore mode removed.

Screenshots: both panels in the guest at 1280×800 in both appearances and at scale 2 (640×400), with three notifications (two with actions) and with none. The guest has no audio device, so the slider was shown with a temporary null sink created for the run, at a volume set with `wpctl`; it showed 65%, a change made outside the shell. The scale-2 shot also shows a row's hover tint, from where the pointer happened to rest.

A NEMESIS review of the first version found the slider's restore-mode bug, a false comment and test that ruled out its fix, tests that missed the wiring, a touch-size check that read only a button's first lines, a focus ring clipped by 1 px, no scrolling to the focused control, blank action buttons, Desk keeping the keyboard under quick settings, and stale docs. All are fixed as described above.

Not verified:
- **Slider input:** dragging, tapping or the arrow keys, because the guest has no pointer or key injection. The restore-mode fix rests on Qt 6's documented `Binding` behaviour.
- **Mute:** a click on *Mute*.
- **Long panels:** scrolling to the focused control was not tried with enough notifications to need it.

### Notification banners (2026-11-21)

Before this, a notification that arrived with its panel closed showed only as a dot on the Island's bell. Now a banner shows it, as a phone does:
- **What shows:** the newest notification, 12 px below the Island where the panels hang, in the panels' style. It shows the app in small capitals, the summary and the body (two lines each, plain text) and a dismiss button.
- **Replacements:** a notification that replaces an earlier one (`replaces_id`: a chat's next message, a download's progress) shows again. Quickshell updates the object in place without a new signal, so the shell listens for its summary and body changing.
- **How long:** 5 s of being seen.
  - The count runs only while the banner can be seen and the pointer is not resting on it, and each time it starts it starts from 5 s.
  - A critical notification stays until it is dismissed or opened, and only another critical one replaces it; anything else waits in the panel.
  - A low-urgency one never shows a banner and waits in the panel, with the bell's dot.
  - The notification's own expiry time is ignored; it governs the notification, not the banner.
- **Where it shows:** only in the plain work view, as the work indicator. Desk, Overview and the switcher would cover it (the surface mapped later is on top), and the panels, search and the app menu sit where it does. While any of them is open the banner waits, without counting, and shows when it closes.
- **Opening the panel:** this takes the banner, so it doesn't come back. A notification that arrives with the panel open shows no banner.
- **Clicking:** superseded on 27 November 2026 by ADR-0014: the banner takes no clicks (a click there is the app's beneath), and has no × of its own. Since 11 December 2026 a click on a notification in the panel (Super+N) runs its default action and takes the user to the app that sent it (see *Notifications to their place*). The tests below describe the first version.
- **Keyboard:** the banner never takes the keyboard, so a notification cannot pull typing away from an app. The new Super+N opens the panel, which also takes the banner. The banner is announced as an alert, with the body as its description.
- **Display:** the banner shows on the display niri chooses, normally the focused one; neither it nor the Island names a screen.
- **IPC:** `banner` returns the summary (or app name) the banner is set to show, or "" when it is hidden. It reports the shell's state, not what the compositor draws.

Tests:
- **`niri_notification_banner_smoke.py`:** drives a development shell on a private bus (`dbus-run-session`), sending notifications with `busctl` and reading the banner's state through the IPC. It checks:
  - a normal notification goes after 5.4 s, and a low-urgency one shows nothing;
  - a newer one replaces the shown one, and one sent with `replaces_id` shows again;
  - one the app closes leaves at once;
  - quick settings hides a banner, which shows when quick settings closes;
  - Desk hides one for 6 s, and it then shows with its time unspent;
  - one that arrives with the panel open shows nothing after;
  - a critical one stays past 9 s, a normal one doesn't push it off, and the panel takes it for good.
- **Mutations:** thirteen mutations each fail the smoke, at the step that covers them:
  - no banner, low urgency shown, a banner shown while the panel is open;
  - no timeout, a 7 s timeout, a critical one timing out, a normal one evicting a critical one;
  - the timer counting while hidden, replacements ignored, the panel not taking the banner;
  - a banner over Desk or over quick settings, and a newer notification not replacing the shown one.
  
  An earlier version also checked that the notification was still tracked. Removing that check broke nothing: a notification the app closes is destroyed, which empties the banner's property. So the check was dropped.
- **`test_notification_banner.py`:** checks the source for what the smoke can't see or reach:
  - the banner never takes the keyboard, and Super+N is bound;
  - the exact set of conditions that hide it, in any order;
  - it sits where the panels sit;
  - the dismiss button is 44 px and calls `dismiss()`;
  - the card has the alert role;
  - new and replaced notifications both reach `showBanner`, and a click runs the default action.
  
  Eleven mutations of the shell and the Niri config were checked against it. Ten fail it, among them an extra `|| root.deskOpen`, quick settings dropped from `workViewOnly`, a scaled or dead dismiss, a hidden card, a missing `showBanner` call, an ignored default action, and Super+N removed. The eleventh, a harmless reordering of the conditions, passes, as it should.

A NEMESIS review of the first version found that replaced notifications never showed, that a normal notification pushed a critical banner off, that the timer ran while the banner was hidden or held, that the banner ignored Desk, Overview, the switcher and the app menu, no keyboard path outside Desk, no default action on click, false claims about the IPC and the display, and weak tests. All are fixed as described above.

Not verified:
- **Pointer:** a physical one. A virtual pointer has clicked the banner, run its default action, held it and dismissed it since 2026-11-22 (see *Pointer in the guest tests*).
- **Screen reader:** the announcement was not heard with a running screen reader.
- **Super+N:** not pressed, because the guest has no key injection; the binding passes `niri validate`.
- **Several displays:** not tried.

### Search on the installed system (2026-11-21)

On an installed Flow, search never worked. Opening it showed the old fuzzel picker over the shell's panel; the panel said "Nothing matches “”" over its own footer, and choosing anything opened nothing. Screenshots: `docs/screenshots/2026-11-21-search`.

Causes, and fixes:
- **The installed `flow-search` dropped its arguments.** Its wrapper ran `search.py` without `"$@"`, so the shell's `flow-search --json` started the fuzzel picker instead of printing results. The wrapper now forwards them.
- **`gio` was not on the installed shell's PATH.** The shell opened apps and files with `gio launch` and `gio open`, which failed silently. They now open through `flow-search --open app|file VALUE`, whose wrapper puts glib on PATH as `flow-spaces` and `flow-recovery` do.
- **The fuzzel mode is gone.** Nothing but the shell called `flow-search`, and the fallback is what put a second picker on screen. Called otherwise, it prints its usage.
- **The guest tests could not see either.** They ran the shell with their own `flow-search` wrapper and glib on PATH. `checks.module` now runs the installed wrapper itself: `--json` must print results, and `--open` must find gio. Without `"$@"`, or without glib, the check fails.
- **Ranking:** an exact title now ranks first, and ties keep `search.py`'s order. Qt's JavaScript sort is not stable, so typing "Foot" put "Foot Client · Open as Layer" first, and Return opened nothing.
- **Messages:** with no results the message has its own space above the footer. A `flow-search` that does not print a list, or never starts, says that search failed, not "Nothing matches". An app or file that fails to open shows a toast naming it, also when `flow-search` cannot start: each open is a process of its own, so two quick opens cannot hide one's failure.
- **Icons:** the missing icons were the fuzzel picker's, which shows text only. With results reaching the panel, apps show their theme icons (14 of 17 results in the guest).

Tests:
- **`niri_search_smoke.py` (guest):** drives a development shell with a stand-in `flow-search` and types with wtype. It checks the listed results, the ranking and Return opening the Notes app through `--open`, the no-match message staying clear of the footer, the failure toast and the failed-search message, and both again with a `flow-search` that cannot start. Mutations each fail it: the unstable sort, no exact rank, `gio launch` from the shell again, no toast, no failed flag, the old empty-state layout, and the two start-failure paths.
- **`checks.module` (CI):** fails with the wrapper's `"$@"` or its glib PATH removed, both shown in the guest.
- **Installed configuration:** this branch, activated in the guest without a new generation, listed 17 results with 14 app icons and no fuzzel. Typing "Foot" and pressing Return opened a Foot window in its own scope. The system was then switched back to generation 26.
- **Unit tests:** `test_search.py` covers `--json`, `--open` and its failures.

The wtype-driven tests had a latent flaw, fixed in both `niri_search_smoke.py` and `niri_focus_walk_smoke.py`. Niri does not resend a virtual keymap equal to the last one, so a run that stopped right after its first typed call left the next run's shell reading keys with the physical keymap. Each run now starts with a keymap no other call sends.

A NEMESIS review found that a `flow-search` that could not start was still silent, both listing and opening; that a second open during a slow first lost its failure; and that the icon handling was guesswork no app in the guest needed. All are fixed as above; the speculative icon code was removed.

Opening a recent file from the installed shell is verified since 2026-11-25 (*Search end to end on the installed system*). Not verified: icons given as absolute paths (no app in the guest uses one).

Reopening search while a slow listing was still running showed that listing's results; fixed on 2026-11-22 (*Search opened again during a slow listing*).

### Commands in search (2026-11-22)

Search lists commands after the apps, before the same apps as Layers, so they come up by typing:
- **Flow's actions**, run by the shell: *Open Desk*, *Overview*, *Notifications*, *Pin current space* and *Save session*. Save session shares one function with Desk's button and waits for automatic recovery or the current action the same way; from search, Desk is closed, so its result is a toast.
- **The system's**, run by `flow-search --open command ID`: *Lock screen* (`flow-lock -f`, Flow's lock screen as Super+L starts it, now also on PATH), *Suspend*, *Log out* (Niri's quit; since 2026-12-11 `flow-logout`, which closes the apps first, see *The trial's apps after a reboot and a log out*), *Restart* and *Power off* (`systemctl`; since 2026-12-11 `flow-power`, which closes the browsers first, see *Restart and Power off quit the browsers*). Each runs on its own, as apps and files open, and a failure shows a toast such as "Couldn’t restart". The IDs map to fixed commands; any other is refused.
- **Asking first:** *Log out*, *Restart* and *Power off* lose unsaved work, so they run only when chosen twice within 5 s. The first Enter or click arms the row, which then says "Press Enter or click again to restart". A second choice within 500 ms of arming (a double-click, or Enter pressed twice at once) counts as the same choice, and a held key's repeats are ignored. Typing, choosing another row or closing search disarms it; the armed row moving down as results arrive does not.

The focused app's menu commands are not listed. That menu is opt-in and off by default, reads an app's menus afresh each time it opens (0.2–0.8 s in the [coverage report](engineering/APPMENU_COVERAGE_2026-11.md)) and turns accessibility on for the user, persistently, so search does not depend on it. Feeding its commands to search, as the coverage report recommends, has not been built (F-020).

Tests:
- **`test_search.py`:** every command is listed, only the three that end the session or stop the computer ask first, each system command runs its fixed command outside any app scope with no stream of the shell's, and an unknown ID runs nothing.
- **`niri_search_smoke.py` (guest):** the first Return on *Restart* arms its row and runs nothing; after 5 s it is disarmed, so the next Return only arms it again; a second Return within them runs `flow-search --open command restart` (the stand-in only records it). Two Returns 50 ms apart, and a double-click with the pointer, only arm it. Choosing another row and back, or closing search, disarms it. *Lock screen* runs on one Return, *Open Desk* opens Desk, and *Save session* shows its result as a toast. Four mutations each fail it at their step: no asking first, an arming that never lapses, no 500 ms guard (Restart ran on the second of two quick Returns) and no disarming on another row. The Save session step found a real bug on its first run: the new function shared its name with Desk's button, whose id won, so search's Save session did nothing.

A NEMESIS review found the double-click and double-Enter hole, the disarm left untested, *Lock screen* depending on the idle daemon (`loginctl lock-session` exits 0 even when nothing catches it), the "Couldn’t open Restart" wording, Save session's silent result, and a disarm when the armed row merely moved. All are fixed as above.

Screenshots: `docs/screenshots/2026-11-22-search-commands`.

Not covered: the system commands themselves in the guest (they would lock, suspend or restart the test machine, and the lock needs a password to leave), a held Enter's repeats (wtype cannot hold a key), why a command failed (its error output is not kept), and touch.

### Recent files of KDE apps (2026-12-04)

Search lists the recent files of the GTK apps from `recently-used.xbel`. KDE apps do not write it. On the guest (KDE 26.08.3 run from the store, XDG folders sandboxed) neither Kate (opened from the command line, over D-Bus and through its File > Open dialog) nor Okular wrote the xbel or `RecentDocuments/*.desktop`:
- **Okular** keeps its own list in `okularrc`, `[Recent Files]` `File1[$e]=$HOME/...` (newest first; `[$e]` makes KDE expand `$HOME`). `recent_files()` now merges it with the xbel.
- **Kate** keeps the same `[Recent Files]` list in its session file, `~/.local/share/kate/anonymous.katesession` (named sessions: `kate/sessions/*.katesession`), but writes it only when Kate quits (Ctrl+Q). In the first guest runs the file held no recent list after Kate was killed (SIGTERM) and after its window was closed with Niri's close-window. `recent_files()` reads the anonymous session and the 20 most recently written named ones (1 MiB each), so at most 21 files of 1 MiB (real sessions are a few KiB; 21 files of 1 MiB took at most 0.9 s on the Mac, for 116 000 repeats of one `File1=` line, against 0.5 s for headers or blank lines and 0.1 s for distinct keys or other `Key=value` lines; only the first 1000 distinct `File<N>` keys of a file are read) each time Search opens, and it runs once per open, not per key. Files only open in a running Kate are not listed. KWrite is not covered.
- The merge keeps every rule of the xbel's: files under home only, readable regular files, one entry per resolved path, 100 entries, a 64 KiB limit on `okularrc` (the xbel's is 4 MiB), and malformed or missing input is skipped. `okularrc` has no per-file time, so its modification time stands for all its entries and their order is kept; **the order against the xbel is therefore approximate: after Kate quits, all of its recent files rank above xbel files opened earlier, even ones opened in Kate days ago (any write to `okularrc` does the same for Okular's).** Only a key ending in `[$e]` has a leading `$HOME/` expanded (what Kate and Okular write; KDE's own expansion may accept more, such as `${HOME}`, which is not handled); a value without the marker stays literal and KConfig's escapes (`\s`, `\n`) are not decoded. Each file's whole list counts at the file's time, so recent KDE lists can fill the 100-entry cap and push older xbel entries out.

Tests: `test_search.py` (a mix of the sources with a duplicate across them; a file outside home, a directory, an unreadable file (mode 0, skipped when running as root) and a remote-host URL; an xbel entry with an unparsable time ranking last; junk, a BOM and `File` keys in other groups of the same file; the scanner on what KConfig writes: a BOM on the group header, CRLF, spaces and tabs around `=`, `[$i]` after the header, a path holding `\x85` or `\x0c`, a repeated key keeping the last value, `File1` before `File1[$e]`, and only the first 1000 keys read; malformed lines, a missing file, section and folder; a FIFO that holds valid content and one nobody writes to (read in a thread with a 5 s limit); `$HOME` expansion; ordering across the sources; the size limits; a `File<N>` key with thousands of digits; escaping of `#` and `%`; numeric `File<N>` order; zone-less xbel times (`TZ=JST-9`, which needs no zone data); the XDG config and Kate default folders, also through `main(["--json"])`; a dangling named-session link; a non-UTF-8 name; a repeated group and key; the 100-entry cap, also with recent KDE lists pushing an older xbel entry out). Neutralised one by one, each fails: the second source, the de-duplication, the home check, the regular-file, readable-file and remote-host checks, the xbel time fallback, the regular-file check on the open file and `O_NONBLOCK`, reading only the `[Recent Files]` group, the BOM strip, splitting on `\n` only, the spaces around `=`, the `[$i]` header marker, the cap of 1000 keys, keeping the last repeated key, the sort by number and marker, the 64 KiB limit, the `$HOME` expansion (and its restriction to `[$e]` keys), the escaping, numeric order, the digit limit, the zone-less times, the XDG config lookup, the 100 cap and a repeated group or key; and the lossy decoding (a strict decode makes the non-UTF-8 test error); for Kate, the session files, the 1 MiB limit (a 100 KiB session must be read, one of 1 MiB + 1 byte must not), the cap of 20 named sessions (the 21st and 22nd are not read; the names sort opposite to the times), the order of named sessions by time, the skip of an unstattable one and the default folder next to the xbel. The `okularrc` and session formats are hand-written fixtures of what the guest's Okular and Kate wrote; whether KConfig accepts spaces around `=` was not checked in its source.

Guest: Okular opened a PDF in `~/Downloads`, and Kate opened a file through File > Open and quit with Ctrl+Q; the new `recent_files()` (run from a copy of the branch's `session/` on the guest) listed each. Not checked: the installed Search listing or opening them (the installed system has neither app nor this change), and versions other than 26.08.3.

### Search end to end on the installed system (2026-11-25)

`tests/niri_search_smoke.py` drives a development shell with a stand-in `flow-search`, so until now nothing had run search through the installed shell and the real installed `flow-search`. `tests/niri_search_installed_smoke.py` does, in the guest, from `tests/run_search_installed_smoke.sh` (it takes the screen lock). It reads the installed shell (`/etc/flow/shell.qml`) over IPC, types with wtype and clicks with `flow-pointer`; it refuses to run unless `flow-search` on its own PATH is the installed one (it does not read the shell's PATH: the shell runs under the unit's environment, or the mutation runner's). It works on an empty workspace of its own, behind a window of its own, and checks effects, not that the panel closed:

- **Installed apps:** "Foot", then Return, opens a real Foot window (app ID `foot`), tiled, in a systemd scope of its own (`run-….scope`), not in `flow-shell.service`. With the Layer row chosen (Down), a pointer click on the first row opens a tiled Foot window, not the Layer.
- **Spaces:** a pinned app and an unpinned one, each searched by name and chosen with Return, are focused, and every test window keeps its workspace, column, size and floating state. With the pinned app closed, Return on its pin launches it again, in an app scope, focused, and the other windows keep their order and sizes.
- **Settings:** the two kinds of settings result search lists. *Flow Settings* opens Desk with its Settings section expanded and its switches shown (read from the shell's `controls`, where the Settings button reports `open`); *Quick Settings* opens that panel with its controls shown. Both are closed again; the test collapses Settings first (by a pointer click) so the check can tell, and leaves it collapsed.
- **A naturally populated recent file:** Mousepad opens a disposable note in a folder under `$HOME` that is no XDG user folder, so the file is found by the recent-file list only; Mousepad itself writes `recently-used.xbel`, and the test checks that the entry names it. Search then lists the note once, as a recent file, and Return opens it in Mousepad, in an app scope, with the file's name in its title.

It restores what it touched: its windows, the one pin it makes (unpinned), `recently-used.xbel`, `~/.config/mimeapps.list` (a default for `text/plain` is needed because the guest has no text editor installed), Mousepad's dconf keys, a temporary desktop entry and the folder, the user's applications folder if it made it, and the focused workspace. The pins are compared at the end.

`tests/run_search_installed_mutants.sh` runs the same checks against copies of the installed shell with one behaviour switched off, with the installed shell stopped meanwhile and started again after. Every one failed with the message of its own check (the runner greps for it, so a flake does not count as a kill), and the unmutated copy passes all seven: `flow-search --open app` doing nothing (`apps`), a row click doing nothing (`click`), choosing a pin or a window not focusing it (`spaces`), a pin whose app is closed not launching (`closed-pin`), Flow Settings not expanding Settings (`settings`), Quick Settings not opening (`quick`), `flow-search` opening no file or listing no recent files (`recent`), and the shell starting apps without `FLOW_APP_SCOPES` (the scope check of `apps`). Screenshots: `docs/screenshots/2026-11-25-search-installed`.

`tests/pointer.py` needed two changes. `Pointer(allow_installed_shell=True)` skips its refusal to run beside the installed shell, for this test only. And `hover` now moves a few pixels off again while a row still shows no pointer: in the guest the installed shell's search panel showed no hover for a pointer moved to a row's middle again and again, while a second move to a slightly different place did show it (measured: first move false, move 10 px away true). So an identical position does not count as a motion there.

Not covered: touch; Groups as search results; opening an app as a Layer from its row (the Layer row is only chosen, never run); that a search result's *Recent file* label is shown on the row (it is read from a separate `flow-search --json` call); the tiled/floating, layout-unchanged and other-row-not-tinted assertions have no mutant of their own; other apps' recent-file records (Kate's); apps without a desktop entry whose ID matches their window class; icons; the shell restarting during a result.

### Files found by name (2026-11-22)

The user chose how search finds files: a walk of folders on demand, nothing indexed or stored; the XDG user folders only; hidden files and folders included; names only, with contents perhaps later as an option.
- **The folders:** `flow-search --files` walks Desktop, Documents, Downloads, Pictures, Music and Videos, as `user-dirs.dirs` names them or by their default names, wherever they are (a Documents kept on another disk included). Never the root, the home folder or a folder holding it: xdg-user-dirs turns a folder off by setting it to the home folder. A user folder inside another is walked once, with the outer one.
- **The walk:** level by level across the folders, Desktop, Documents and Downloads first within each level, alphabetically within a folder. It returns files and folders whose names hold every word of the query, ignoring case as the shell's ranking does.
- **It stays inside them:** symbolic links are neither listed nor followed, and the walk does not enter another file system mounted below a user folder (`/proc/self/mountinfo`). A network mount that hangs cannot hang it, and a bind mount cannot lead out. A user folder that is itself a hung mount still would.
- **Bounds:** 50 results, 0.3 s and 8 levels below the folder it walks. The clock is checked while a folder is read too, so a huge one cannot hold the walk past its time; what the time leaves unvisited is not found. On a synthetic home in the guest (12,000 photos, 12,000 tracks, a Downloads with 100,000 files), a file four levels down in Documents was found, and a query with no match ended, both in 0.14 to 0.17 s including Python's start.
- **The query goes on stdin,** not the command line, which every user of the machine can read.
- **In the shell:** typing three letters or more starts a walk 150 ms after the last key. A walk for an older query is stopped as soon as the query changes, and an answer it still gives is dropped. Found files come after the other results, less the recent files already listed, and open as recent files do. A query's words match a title in any order. Not in the apps-only view.
- **The chosen row stays chosen:** results now arrive while the user looks at them, so the chosen row is kept by identity for the same query, and the list scrolls to keep it in sight. Before, every change chose the first row again, and Return could open a row other than the one shown as chosen. A new query still chooses the first row.
- **Contents later:** names are matched in one function, `name_matches`, where an opt-in content search could join without changing the walk.

Tests:
- **`test_search.py`:** which user folders are walked (another disk, the root and the home folder, one inside another in either order, one that is not a folder), hidden files found, links and mounts not entered, unreadable files left out, the order level by level and regardless of case, every word, the shortest query, each bound, the clock while reading, and `--files` reading its query from stdin. Each of these, neutralised, fails a test.
- **`checks.module` (CI):** the installed `flow-search --files` finds a file in a hidden folder under Documents.
- **`niri_search_smoke.py` (guest):** typing walks for the query, given on stdin (never fewer than three letters), and the found file is listed once, though it is also a recent file, and opens with Return. A slow walk's answer for an older query, a file since deleted, never shows, even from a walk that ignores being stopped. A row chosen with the arrow keys stays chosen when a file found later ranks above it. Four mutations of the shell each fail it: taking every walk's answer, choosing the first row on every change (Return opened Notes, not the chosen Notes Client), never walking, and listing a recent file twice.

A NEMESIS review led to the rework: a shared cap on entries looked at, which used the budget up level by level and hid shallow files, was replaced by the time bound alone. The clock was checked only between folders, mounts were entered, older walks were never stopped (so an answer could slip in within the 150 ms before the next walk), the query was on the command line, and a user folder outside the home folder was skipped.

Screenshots: `docs/screenshots/2026-11-22-search-files`.

Not covered: stopping an older walk at once, rather than when the next one starts 150 ms later (nothing measures that window), the list scrolling to the kept row, a real user's folders, and file contents.

### Dissolve Group with columns after it (2026-11-22)

The user asked for *Dissolve Group* to shift other columns too, as *Rejoin Group* and recovery now may. Dissolving a stacked Group refused while a pinned app's window followed it ("Move pinned spaces left before dissolving this Group"). Now the Group's apps get columns of their own as before, and the columns after them, pinned ones included, move right in the same order; this display's pinned spaces go back in pin order at the next refresh. A Group with pinned apps still has to be unpinned first, and a side-by-side Group on the workspace still stops it.

Since this display's pinned spaces lead the strip, a pinned window after an unpinned Group is mostly another display's pin, such as one whose monitor was unplugged; that is the case the old rule refused.

Each step is checked first, as *Rejoin Group* checks its steps. Niri's action splits a window out of a shared column, but joins a window that is alone to the next column, which may now be a pinned space. So right before each step the app must still share the Group's column, or dissolving stops and the Group stays saved. At the end the apps must sit side by side in stack order. Niri has no expel-only action by ID, so a change in the milliseconds between that check and the step can still join a window to the next column, as it always could for unpinned columns.

Tests:
- **`test_groups.py`:** a Group with a pinned window after it dissolves with one expel and is no longer saved; the old rule, put back, fails it. An app that is alone before its step is not acted on, and apps that end up apart are not confirmed; each check, removed, fails its test.
- **`niri_group_recovery_smoke.py` (guest):** the pinned app's pin is moved to another display, so it stays after the unpinned Group; *Dissolve Group* gives each app a column of its own with the pinned window after them, and once the pin is this display's again, the next refresh puts it first. With the old rule put back, the dissolve is refused with its message.

A NEMESIS review found the step's race could now reach a pinned column, a test assertion that checked only its own mock, and the order the final check left unconfirmed. All are fixed or stated as above.

### Recovery beside windows opened at login (2026-11-22)

The user asked for automatic recovery to confirm the saved order with windows opened at login. To confirm it, every tiled window on the workspace had to be one of the saved session's, in its saved column. An app opened at login, before recovery runs, is not, so recovery reported *Pinned spaces keep their positions; session order needs manual recovery* (or, with a side-by-side Group, *Side-by-side Group order needs manual recovery*), and automatic recovery failed and paused saving.

Now a window that is not in the saved session is a space of its own:
- **Its own column is left out.** The saved windows must be in their saved columns and rows counted without it, so before, between or after the saved columns, it does not stop the order from being confirmed. A column that mixes it with saved windows is not the saved column, and a tiled window with no place in the strip confirms nothing.
- **Wherever the order is confirmed:** with a pinned app on the workspace, with a side-by-side Group, and with pin order modelled. A pinned app that maps while recovery works, as one opened at login can, is judged the same way rather than always failing.
- **Between a side-by-side Group's apps** it parts the Group: the report now says *Side-by-side Group order needs manual recovery: another window is between its apps; choose Repair Group layout*, not that the Group is unavailable.
- **Between saved columns, by the user's choice (2026-11-22):** a window between saved columns is accepted where order is confirmed (with a pin or a side-by-side Group), while without a pin recovery packs the saved windows to the front. Nothing is lost either way; automatic saving resumes with what is on screen. Accepting such windows only before or after the saved columns was offered; the user kept this.

Tests:
- **`test_restore.py`:** the order is confirmed with a column of an unsaved window before, between or after the saved columns, and not with one stacked into a saved column or one with no place. A side-by-side Group with a window opened at login before it gets its saved split; with one between its apps, the report points to the repair and nothing is resized. A pinned app mapping during recovery in a column of its own leaves the order confirmed; stacked into the saved window's column, it does not. Six older tests that expected the order note for a window not in the session were updated to the rule.
- **Neutralised, each fails tests:** the strict check (nine tests), the note between the halves, judging a late pin by the order check, and the check for a window with no place (two each).
- **`niri_group_recovery_smoke.py` (guest):** in the simulated restart, an app is opened before recovery runs, as at login. Automatic recovery opens the saved apps after it, rebuilds the pinned Group and succeeds; the next refresh puts the pins first. With the strict check put back, automatic recovery fails there with the order note.

A NEMESIS review found the wrong note between a side-by-side Group's apps, the side-by-side path untested, a late pin still failing outright, and doc claims that did not hold. All are fixed as above.

### Recovery rebuilds a pinned Group as Rejoin Group does (2026-11-22)

The user asked for automatic recovery to rebuild a pinned Group the same way as *Rejoin Group*. Recovery rebuilt one only when no window followed its apps but those it had just opened. Three changes make it the same:
- **Columns after it:** any columns after the Group's apps may now close up as they join one column, in the same order. The apps must still be next to each other, in saved or reversed order; otherwise the report says *Pinned Group apps are apart or out of order*. The set of windows recovery opened, which only the old rule needed, is gone. Dissolving a Group kept its rule until it, too, was changed (see *Dissolve Group with columns after it*).
- **The same checked steps:** recovery used to fire every join from one snapshot and check only at the end. Now it joins the apps through the loop *Rejoin Group* uses (`spaces.stack_columns`), which checks after each step that the column holds exactly the apps joined so far, on the same workspace, and that the rest are still single windows. A step that did not land stops it with *Group members moved unexpectedly*, before the next; any other error, such as a changed workspace or changed Flow state, stops recovery as before.
- **Pin order counts as saved order:** with a pinned app on the workspace, recovery reports *Pinned spaces keep their positions; session order needs manual recovery* unless the columns are in their saved order, and automatic recovery treats any such note as a failure and pauses saving. An order that the next refresh's pin ordering will bring back now counts as the saved one. `spaces.pin_ordered` models `reconcile` for that: it takes only this display's pins, tells Groups by their bindings in this Niri session as a refresh does, and changes nothing while a side-by-side Group pauses pin ordering. So when a refresh had moved a pinned app ahead of the Group's apps, automatic recovery now rebuilds the Group and succeeds. A window that is not in the saved session, such as one opened at login, no longer stops it either (see *Recovery beside windows opened at login*).

Tests:
- **`test_restore.py`:** the exact report for each case. A window already open after the Group, and a user's window mapping during recovery, both close up behind the rebuilt Group; neither is in the saved session (since the next change, a column of its own no longer leaves the order note). After a pinned app was moved ahead, the order pin ordering brings back is accepted with no note, but not when that pin belongs to another display. A join step that did not land, or a later app that is no longer a single window, stops the join before the next step; a workspace switch during the join stops recovery.
- **`test_larger_groups.py`:** `pin_ordered` gives the order `reconcile` leaves, run on a fake Niri: a pinned app moved ahead, a Group bound in this session to windows that have closed (a refresh does not see it), and a side-by-side Group pausing it. *Rejoin Group* stops at a step that did not land, and at a workspace switch, before the next step.
- **Neutralised, each fails a test:** the old rule (the first two restore cases), the session binding in the model, the display's pins, the narrow catch, the workspace check in the join, the single-window check, and the pin-order check.
- **`niri_group_recovery_smoke.py` (guest):** after the rejoin step, the session is saved and the pinned Group's apps are moved apart (a refresh moves the pinned app ahead) with a saved app open after them. Automatic recovery (`auto-start`) rebuilds the Group and succeeds; the next refresh puts the pins back in order and the Group pin reaches the Group. Without the pin-order check, automatic recovery fails there with the order note.

Two NEMESIS reviews shaped this. The first found the first version left automatic recovery failing in every case it tested, joined without rejoin's step checks while calling it the same, and claimed failure proofs that were false. The second found the pin-order model blind to session bindings and to which display a pin belongs (two probes reported success for orders a refresh would not produce), and a catch that swallowed a changed Flow state. All are fixed as above.

### Rejoin Group for a pinned Group (2026-11-22)

The user asked for *Rejoin Group* to work for a pinned Group too. It used to refuse while any column followed the Group's apps ("Move the pinned Group apps to the end before rejoining"), or a pinned app did ("Move other pinned spaces left before rejoining"). So after reopening a pinned Group's apps with recovery off, or with any app opened after them, the card in the switcher offered nothing.

Both rules are gone for rejoining. The user asks for it, so the columns after the Group may close up as its apps join one column (by one column for each app joined). They keep their order. Pins store an order, not columns, so the next refresh puts pinned spaces back in pin order, once no side-by-side Group or unfinished layout change pauses that, and for this display's pins. A pin that claims some of the Group's apps but not as this Group still stops it, and so do apps out of order, apart or on another workspace. Dissolving a Group since may move the columns after it too (see *Dissolve Group with columns after it*); session recovery since rebuilds a pinned Group the same way as Rejoin Group (see *Recovery rebuilds a pinned Group as Rejoin Group does*).

Tests:
- **`test_spaces.py`:** a pinned Group's apps apart, with an app and a pinned app after them, are offered *Rejoin Group* and stacked, and the Group pin reaches both windows. Either old rule, put back, fails it.
- **`test_larger_groups.py`:** a pinned three-app Group with two columns after it is rejoined step by step (each step checked with the columns closing up), and its pin reaches all three windows. The first old rule, put back, fails it.
- **`niri_group_recovery_smoke.py` (guest):** after recovery, the pinned Group's apps are moved apart with an unpinned app after them. The switcher offers *Rejoin Group*, which stacks them; the pins go back in order and the Group pin reaches the Group. With the old rule put back, the step fails with its message. A second step does the same with another display's pinned app still after them, and a third with this display's while a side-by-side Group pauses pin ordering. A fourth moves the pinned Group behind that Group during the pause and checks the pins go back in order once it is stacked, and again once it is dissolved while side by side. Before the dissolving, a change to side by side, killed with its apps split, holds them out of order and stays paused once finished; a change back to a stack, killed with its apps joined, holds them until finishing it puts them back. Before the dissolving, a change to side by side killed while its widths settle finishes at its saved split.

Screenshots: `docs/screenshots/2026-11-22-rejoin-pinned-group`, the switcher's card before (the refusal) and after (*Rejoin Group*).

A NEMESIS review found the first wording claimed the old rules protected nothing, while dissolving and recovery keep the same rules, and that the doc claimed more than the tests show. The reason is now the one above.

A pinned app after the Group at the time of the rejoin was covered by unit tests only, since this display's pin ordering moves it ahead first. Since 2026-11-22 the guest test covers another display's pinned app there: its pin stays where it is, so it follows the pinned Group's apps when *Rejoin Group* runs, which stacks them; the columns after close up in order and the Group pin reaches the Group. With the old "Move other pinned spaces left" rule put back only where the rejoin runs, that step fails while the earlier ones pass. This display's own pinned app is kept after the Group only while pin ordering is paused (otherwise only until the next refresh); a later step covers that too, after checking the pin is this display's: a second Group, side by side after the pinned app, pauses it, and *Rejoin Group* stacks the pinned Group's apps with the pinned app still after them, leaving the side-by-side Group whole. Against the old rule brought back for this display's pins only, the earlier rejoins pass and that step fails. The guest already saw a pause end when the pinned Group, changed to side by side and back, let the next refresh put the app pin first. The next step covers the pause ending by an unpinned side-by-side Group's own change: with the pinned Group moved behind it, a refresh leaves both pins out of order. Stacking that Group puts the pinned Group and the pinned app back first, in pin order, since a layout change ends with a refresh. Dissolving it while side by side moves nothing, since dissolving does not order pins; the next refresh puts them back. With a pause that outlives an unpinned side-by-side Group that started it (narrowed so, because the earlier check fails a pause that outlives the pinned Group), every earlier step passes and the stacking fails; with the side-by-side Group's record kept on dissolving, the dissolving fails. A pause from an unfinished layout change had no test that ran in CI: with it removed, every unit test passed. `test_spaces.py` now refreshes with a stacked Group's change to side by side unfinished, its apps already split and a pinned app behind them, and nothing moves; finished side by side it still pauses, and with neither the pinned app goes first. The guest covers the same with Niri and a real interruption: it kills `flow-spaces` during the change to side by side, once the apps are split and before their widths are set, which leaves the pending layout saved and the stored layout still a stack. With the pinned Group moved behind them, a refresh leaves the pins out of order and offers *Finish layout change*. Finishing puts the Group side by side, so the pins stay paused until the Group goes back to a stack. With the unfinished change no longer pausing pin ordering, the unit test fails, and in the guest every earlier step passes and that refresh puts the pinned Group first. The guest then kills a change back to a stack once the apps are joined, before the stack's full width is set (the measured split and the pending stack saved, the stored layout still side by side). A refresh leaves the pins out of order (held by the stored side-by-side layout; the pending layout alone holds it only in the change to side by side) and offers *Finish layout change*. Finishing it gives the stack its full width and puts the pinned Group and the pinned app back first at once, since a finished change ends with a refresh. If finishing a change to a stack arranges the windows but never saves the result, the guest step fails there and so does `test_resume_finishes_transitions_already_applied_and_both_directions`. If it saves the result without the stack's full width, the guest step's width check fails.

The kill (since 2026-11-23; these steps simulated the interruption before) is a `niri` ahead on the helper's PATH that kills its caller when asked for `set-window-width`, so every earlier Niri action is done and that one is never sent; the test requires the helper to have died by that kill. Since the interruption is the helper's own, the guest also shows that the pending layout is saved before that action: with it kept in memory until the finished layout is saved, the step to side by side fails at its first check, where the simulation, which wrote the pending layout itself, passed. That the pending layout is saved before the first Niri action is pinned by unit tests (`test_change_layout_persists_pending_before_action_and_completes_both_directions`, `test_action_failure_keeps_pending_registry_for_resume`, `test_interrupted_layout_change_resumes_from_a_partial_arrangement`); saved after the joins, it passes the guest. Against the real kill, the three mutants above fail as before: the unfinished change no longer pausing pin ordering, finishing a change to a stack never saving it, and finishing it without the full width. Not covered: an interruption at another action.

Since 2026-11-24 the guest also kills a change to side by side while the widths settle. That is the pause after the last width is sent, in which the apps take their widths before the helper measures them and saves the layout. This time the held `niri` sends the second width, then kills its caller once the helper sleeps (its kernel wait shows `nanosleep`; a socket read shows another). A saved 25/75 split marks the widths sent. Each tile is checked against the output's width, since new columns here are full width and u's 25% beside v's 100% is a 0.20 share of the two. After the kill both apps reach their widths, the pending layout is still saved and the stored layout is still a stack. *Finish layout change* is offered and puts the Group side by side at 25/75, recognised as a side-by-side space. Finishing sends the widths again, so those last checks show that finishing works from this state, not what the kill left.

Mutants against this step:
- **The layout saved before the widths settle (after the last width is sent):** the step fails at the check that the change was left unfinished. So does the unit test `test_size_constraints_leave_transition_pending`, which already pinned this; what the step adds is real Niri and a real kill at that point. Killed inside the last width request instead (an earlier version of this step), this mutant passed, since the save comes after it.
- **The kill at the first width, before any is sent:** fails the widths check.
- **The kill at the second width, before it is sent:** fails the widths check. The share-of-the-two check that came first would have passed it (0.20, within 0.05 of 0.25); a NEMESIS review found that.

Not caught by the guest: the layout saved after the first pause but before the measuring, since the kill lands in that first pause. The unit test catches it.

### Flow Sync step 1: a semantic workspace snapshot (2026-11-25)

Spec §16's third layer, semantic workspace restoration, as a local file only ([ADR-0012](engineering/ADR-0012-semantic-snapshot.md)). Nothing is synced, sent or received.

- **Format** (`session/snapshot.py`): a versioned JSON file of the workspace's spaces in order. Apps by desktop-file ID, Groups by member order, layout and side-by-side proportions, pins by rank. No window titles, window or Group IDs, Niri session or display key; the only free text is a Group name the user gave. Groups never renamed were named after their windows' titles, so they are exported under their apps' names; `groups.rename` now marks a Group `named`. Layers are left out. A key the version does not define is refused, and a newer version is refused with *update Flow*.
- **`flow-recovery export FILE`** writes the focused workspace to a new file (0600, never replacing one) and says what it left out.
- **`flow-recovery preview FILE`** answers what would open, what is left out and why (not installed; already open, pinned or in a Group here, since an import changes none of those; a Group missing a member, whose other apps open alone; a side-by-side Group beside a stack, opened as a stack), where the pins go on the focused display (after its own), and `acted: false`. It changes no file, runs no Niri action and creates no Group registry in a fresh state folder.
- **`flow-recovery import FILE CONFIRM`** acts only when `CONFIRM` is the digest of the plan as it is at that moment, so a preview made stale by a change on the machine does nothing. It opens the spaces on the display's empty workspace with recovery's `restore()`, registers the new Groups, appends the pins (none beside a side-by-side Group, where Flow changes no pin, as the preview says), and stops if existing pins or Groups change meanwhile, ordinary refreshes aside. A Group Niri would not arrange is unregistered and reported, its apps left as single spaces. The answer names everything left out, including an app that did not open and a pin not added. Only desktop entries a user opens count as installed (`Type=Application`, not hidden).
- `session.json` and local recovery are unchanged and separate (the ADR says why).

**Tests.** `tests/test_snapshot.py` (37 tests) covers the format, versions, privacy of a real export (titles, window IDs, session, display and Group IDs absent), the plan, the preview changing nothing, stale confirmations, the import through a two-workspace fake Niri, side-by-side proportions and pins, an app that never opens, a Group Niri would not build, a failing Niri action, refreshes during the import, and a change to pins during it; an audit hook fails a test on any non-Unix connect or name lookup. Each of 29 neutralised behaviours (among them unknown keys or newer versions accepted, title-made names exported, open or pinned apps taken, a constant, unchecked or display-blind confirmation, an import onto the user's workspace, pins promised beside a side-by-side Group, a broken Group counted or kept, any desktop entry taken for an app, and a name lookup) fails at least one of them. A NEMESIS review found the side-by-side pins, the broken Group, the uncaught Niri failure and the desktop-entry check; all four are fixed and tested.

**The Luma note's experiment** (`tests/niri_snapshot_import_smoke.py`, run by `tests/run_snapshot_import_smoke.sh`) passed in the guest on 2026-11-25. Isolated state and data folders, Foot windows with their own app IDs and titles that stand for private text. Existing work: a pinned window on the focused workspace. Its export holds neither its title nor its window ID. The snapshot holds an app that is not installed, a two-app stacked Group *Writing* (pinned), and the already open app. The preview reported the missing app and the open one, the Group, and its pin as the display's second; neither it nor the three seconds after it changed any window, workspace, focus or state file, and a wrong confirmation did nothing. The import then opened the Group as one column in member order on the display's previously empty workspace, appended its pin after the existing one, and left the existing window, its pin and the real Flow state unchanged. Preview and import ran in a user and network namespace of their own whose only interface is a loopback that is down; strace of each showed only `AF_UNIX` connects (14, to Niri). Five neutralised copies each failed it: a TCP connect in the plan (strace saw it, and the namespace refused it), a preview that moves focus, open apps not left out, an import onto the user's own workspace, and pins not applied. Screenshots: [2026-11-25-snapshot-import](screenshots/2026-11-25-snapshot-import).

Not covered: a second device, any transport, device identity, encryption and conflicts (later steps under spec §16), displays other than the focused one, apps that open slowly, open several windows or only activate an instance open elsewhere, document context, and a shell import dialog.

### A Group recovered after its apps closed (2026-11-22)

Recovery was tested only with the Group's apps still open and moved apart. With every app closed, as a reboot leaves them, it failed: recovery opened all three apps again, then refused the pinned Group with *Pinned Group cannot be restored without shifting other spaces*. (Since then any columns after a pinned Group may close up; see *Recovery rebuilds a pinned Group as Rejoin Group does*.) It opens the apps in saved order, so the pinned app beside the Group opened after the Group's members. Joining the members into one column shifts every column after it, and the rule against that protects columns the user placed. A window that recovery itself opened (one that was not there before it opened that app) was never placed, so it no longer counts.

`niri_group_recovery_smoke.py` (new) simulates a restart without ending the guest's session. It closes every app, marks the saved session, the Groups' window bindings and the pins as from an earlier Niri session, and recovers through `flow-recovery auto-start`, as the shell does when a session starts. That call reports success only when every window was restored. In the guest it passes:
- **A pinned, renamed stacked Group beside a pinned app:** recovery opened all three again and rebuilt the Group as one column in saved member order. It kept its ID and name, its pin and the app's pin reached the new windows, and the next refresh bound the Group to them. The recovered Group then changed to side by side and back, and dissolved with its apps open.
- **A side-by-side Group with a 70/30 split:** recovered with every app closed, with its columns, its split and its binding, then stacked and dissolved.

Without the change, the guest test fails at the first recovery with that message, and so does the new unit test `test_pinned_group_recovery_shifts_only_windows_it_opened`. `test_pinned_group_recovery_still_keeps_a_window_that_was_open_after_it` covers a user's window mapping while recovery opens the apps. That case is still refused; a rule that refused only a tail with no recovery-opened window at all fails it.

A NEMESIS review led to the mixed-tail test, to counting only windows that were not there before their app was opened, to recovering through `auto-start` with the pins marked too, and to calling the restart simulated.

**At a login's age (2026-12-02).** Since 6a41136, `auto-start` with no marker sets the saved session aside when Niri has run past `restore.UNDER_WAY_AFTER` (600 s) and any window is open. The smoke removes the markers to simulate a restart in a Niri instance that has usually run far longer, and opens an app as at login before recovery, so it failed every run in the guest: *Work was already open (f012o-filler, flow-recovery-…-l, foot, …), so nothing was reopened into it*. A login's first start comes seconds after Niri's, so the smoke now runs `auto-start` through a copy of the `flow-recovery` on PATH whose `restore.niri_age` answers 5 s (`LOGIN_AGE`); the bound and `work_under_way` are as installed. The copy runs `-c` in place of `-m restore` and calls `restore.main()`, so it skips restore.py's `__main__` block: an error there comes back as a traceback, not JSON. The smoke stops with a message if the wrapper on PATH does not run `-m restore`. In one hold on 2026-12-02, main 67c58c2 (with #96) was installed (system `21hmcjz1…`, logged in `installs.log`; its `restore.py` hashes as 67c58c2's). There, main's smoke failed as above, and the fix passed three runs in a row. With the mark rule switched off in a copy of the installed Python (`flow-recovery save` never marking `session.json.current`), it failed twice, at the first recovery: *Automatic saving stopped, or recovery did not finish, in an earlier session, so the saved session may be out of date; it was not reopened*. That check comes before the work-under-way bound, so those runs show the age does not hide the mark rule. The real state files hashed the same before and after the hold. Log: `docs/screenshots/2026-12-02-group-recovery-login/guest-hold.log`.

Still open for F-005:
- **A real reboot or Niri restart:** simulated here. Done since for a side-by-side Group of three web apps; see *The trial's apps after a reboot and a log out*.
- **The manual path:** done since; see *Rejoin Group for a pinned Group*.
- **Other apps:** apps that start slowly (recovery waits 15 s for each), open several windows, or only activate an existing instance. Since 2026-12-11 recovery waits 10 s, not 1.3 s, for a side-by-side Group's apps to take their widths (Teams took 2 s after a cold boot); apps that open several windows or only activate an existing instance remain.
- **Elsewhere:** a Group on another workspace or display, and touch.
### The trial's apps after a reboot and a log out (2026-12-11)

ADR-0020's check 2 and the guest part of check 4, with the trial's own apps instead of Foot stand-ins (ADR-0022). The module installs them under `services.flow.trialApps.enable`, on by default: Teams, ChatGPT and Google Messages as Chromium `--app` windows on Wayland, each with an entry named by its app ID, and Figma in a Firefox profile of its own (`flow-figma`). The browser is the user's Firefox.

`tests/niri_trial_apps_smoke.py` (new, beside the reboot smoke and using its helpers; `tests/run_trial_apps_smoke.sh` runs it from the host) opens the five apps from the installed entries. It makes Teams, ChatGPT and Messages a side-by-side Group named *Talk*, with Teams one step wider (553, 300 and 426 px), and pins Figma, the browser and the Group. Then it locks with Flow's lock and unlocks, reboots the guest for real, and logs out through Flow's own Log out (`flow-search --open command logout`) and back in. After each it checks: one window per app, the columns, no floating window, the focus, the Group's ID, name, members, layout, binding and widths (to 1 px), the three pins bound to the new windows, Super+1 to 3, Figma's tab title, the state files and the saved session's shape. After the lock it also checks the same Niri window IDs, so nothing was reopened. It moves Flow's state, the browsers' profile folders and the keyring files aside for the run, and puts the state back byte for byte and the rest by inode, and writes a plain-text login keyring (the guest logs in automatically, so nothing unlocks the real one; the Intel Air profile logs in with a password).

On the installed build of this change (`v302f92j…`, built from the code this change commits), all 70 checks passed: recovery finished 15 s after Niri started at the reboot and 16 s after it at the log out (`run-final.log`). An earlier build (`h1cwnvr7…`), without the final changes to the log out's wait and Figma's first-run page, passed them too, with 17 and 19 s. Screenshots: [2026-12-11-trial-apps](screenshots/2026-12-11-trial-apps). The pages are sign-in and certificate-error pages: the guest's network inspects TLS, so signing in is checked on the trial machine.

The runs found two faults, fixed here:
- **A cold boot's first Chromium window takes its width late.** After the real reboot, recovery reopened all five windows, then paused with *Application size constraints prevented recovery of Group proportions*, twice. Teams was still 1280 px wide when recovery gave up, about 1.2 s after asking, and had its 553 px by the next sample, 2 s later (`run-1-width-wait-1.2s.log`). Recovery now waits up to 10 s for a side-by-side Group's widths (`restore.WIDTH_POLLS`). `test_side_group_recovery_waits_for_an_app_that_takes_its_width_late` covers it: with `WIDTH_POLLS = 10` it fails for an app that takes its width after 2 s and after 9.5 s.
- **Log out left the apps running when Niri quit.** Firefox crashed when its display went, and its crash reporter (two, one per Firefox) opened in the next session beside the restored places (`run-2-logout-quits-niri.log`). Log out now runs `flow-logout`: the shell stops, then the apps' scopes (`app-*.scope`, up to 10 s), then Niri. The first version stopped all of `app.slice`. systemd puts the user's `dbus.socket` there too, so D-Bus went with it and the next login's Niri didn't start (`run-3-logout-stops-app-slice.log`; the guest needed `dbus.socket` started by hand). A failed scope stays listed, so the wait counts only running ones. An app D-Bus starts (Files) isn't in a scope and still ends with Niri. Niri's Super+Shift+E logs out the same way since the same day; see *Super+Shift+E logs out as Search does*.

Neutralised, each on an installed build of this change (the logs are in the screenshots folder). These failed:
- **The web apps without `--ozone-platform=wayland`** (a copy of the entries in `~/.local/share/applications`): *Timed out waiting for a window of chrome-teams.microsoft.com__-Default*, at the start: through XWayland every window is `Chromium-browser`.
- **`flow-figma` without `--name flow-figma`:** *Timed out waiting for a window of flow-figma*, at the start.
- **Log out without stopping the apps** (a copy of `flow-logout`'s steps): the reboot passed, then after the log out *columns … have … ['other:crashreporter'], ['other:crashreporter']*.
- **The module check** (`checks.aarch64-linux.module`, in the guest): the option's gate removed fails its assertion, and the log out's steps in another order fail its build (`module-check-neutralised.log`). Without the Wayland flag, without `--name` or without `browser.startup.page=3`, its evaluation failed too.
- **The width wait:** recovery's old wait failed the reboot twice (above); with `WIDTH_POLLS = 10` the unit test fails.

`browser.startup.page=3` in Figma's profile can't fail this smoke: with it set to 1, Figma's tab came back after the reboot and the log out all the same (`neutralised-figma-restore-logout.log`), as both stop Firefox's whole scope and it restores its session. `figma-restore-probe.sh` shows what it buys: after a clean quit (its window closed) the tab came back only with 3. (That held while a log out stopped Firefox's scope; since it closes Firefox's windows it can fail: see *Log out quits the browsers*.)

Stopping the shell before the apps can't fail it either: without it the smoke passed (`neutralised-logout-shell.log`). The shell's controller saves 2 s after a change (`flow_controller.AUTO_SAVE_WAIT`), and the apps closed within a second, so no save fell inside the log out. It guards an app that takes longer to close, whose places a save would then record without it; that wasn't run.

Before: on main's build (`5bw77m9x…`, 013ebf3) the smoke stops at the start with *The installed system lacks entries: ['figma', 'teams', 'chatgpt', 'messages']*, before it moves anything aside (`before-main.log`).

Not covered: a stacked Group of these apps (recovery waits about 1.1 s for a stack's heights, not measured against a cold boot's Chromium; covered since 13 December, see *ADR-0020's check 4 in the guest: the trial's apps stacked, and the lid*), the browser place's tabs (checked since 11 December: see *Log out quits the browsers*), and signing in.

### Super+Shift+E logs out as Search does (2026-12-11)

Niri's Super+Shift+E was `quit`, which asked Niri's own question and then ended the session with the apps running, so Firefox's crash reporters could open at the next login (ADR-0020 check 4). Now it runs `flow-logout-ask` (`modules/flow.nix`), which calls the shell's `logout` (`desk` IPC): Search opens with *Log out* chosen and armed, as if chosen once ("Press Enter or click again to log out"). Enter logs out through `flow-logout`, as Search's second choice does (from 0.5 s after the chord, while the arm lasts 5 s); typing, another row, Escape or the chord again end nothing. The binding has `repeat=false` and the overlay title *Log out*. The shell answers "asked"; when nothing answers within 2 s (the shell stopped, or a shell started before it knew the call), the script runs Niri's `quit` instead, so the session can still end, with the apps running as before.

The row is chosen by its key, not its place: Search's listing comes in after the query, and a file walk can answer first. Until *Log out* is listed, Search waits for it (`searchChoiceWaits`): rows that come first keep the choice and the arm, none is drawn chosen, and Enter does nothing. Choosing a row or typing ends the wait.

The module check fails if Super+Shift+E doesn't spawn `flow-logout-ask`, the script doesn't call the shell's `logout`, or its fallback isn't Niri's `quit` with the question. Its lines, run by hand in the guest on built systems' Niri configurations (`module-check-lines.sh`, `module-check-lines.log`), pass on two builds of this branch (the binding and the script are the same in the final one) and fail on PR 139's; with the fallback deleted, the comparison changed or `--skip-confirmation` added, each fails (`module-check-mutants.log`). The check itself (`checks.aarch64-linux.module`) is left to CI.

`tests/niri_trial_apps_smoke.py`'s `logout` phase has `--by chord`: Super+Shift+E on a uinput keyboard (`tests/uinput.py`), a check that the chord alone ended nothing, a note of what asked (Search's armed row, or something else), a screenshot, then Enter. Both ways, the phase now samples the user's Firefox and Chromium processes once Niri's unit has stopped, and after the next log in checks that none was still running. `tests/run_trial_apps_smoke.sh` logs out twice after the reboot, first through Search and then by the chord, each followed by the checks after a log in. `tests/niri_search_smoke.py` has a step for the wait: with a file walk that answers first and a listing 2 s late, Enter before *Log out* is listed runs nothing, and once it is listed Enter logs out.

Results, in the guest, the runner from this branch each time (logs and screenshots: [2026-12-11-super-shift-e-logout](screenshots/2026-12-11-super-shift-e-logout); each install is in `installs.log` there and in the guest's):
- **Before:** PR 139's build (`v302f92j…`, its head 6f9a526; Niri's `quit` on the chord), with this change's first smoke. Search's log out passed; the chord asked with Niri's question (`before/5-chord-asks.png`), and Enter ended the session with 23 Firefox and Chromium processes still running as Niri ended (`run-before.log`, exit 1, at the 74th check; everything put back).
- **After:** this branch's build (`bjf61rms…`; only tests and docs changed after it). All 95 checks passed, exit 0 (`run-after.log`). The chord opened Search with *Log out* armed (`after/5-chord-asks.png`); no app process was still running as Niri ended, at either log out; the places, the Group's widths and the pins came back after both (`after/6-after-chord-relogin*.png`).
- **Without the shell** (`bjf61rms…`, `fallback.py`, `fallback.log`): with `flow-shell` stopped, the chord alone ended nothing and brought Niri's own question (`after/7-chord-without-shell.png`); Escape left the same Niri session running; the chord again and Enter ended it, and the next log in started the shell.
- **Search's wait** (`niri_search_smoke.py` on development shells, `search-smoke/`): it passes (`fixed.log`). Four other versions each fail it with Enter opening the walk's file before *Log out* was listed: the first version (armed with no rows and no wait), no chosen key and no wait, new rows taking the choice despite the wait, and Enter not held during the wait (each with its `.diff`).

The journal shows the difference (`journal-logouts.log`, two earlier runs): under `flow-logout`, every app scope stopped before Niri did; under Niri's `quit`, Chromium's scopes stopped just after Niri, and both Firefox scopes were still running about 5 s later by the guest's clock, and the shell, which nothing had stopped, crashed twice as systemd started it again without a display.

How the check came to be: the smoke first looked for the crash reporters only, and with Niri's quit it passed, as no reporter opened in that run (`earlier-before-crash-reporters-only.log`). Its next check, that the browser didn't come back on Firefox's *Restore Session* page ("Sorry. We're having trouble getting your pages back"), failed on the before build and on this branch's build too (`earlier-before-restore-session-check.log`, `earlier-after-restore-session-check.log`), so it couldn't tell the two apart and was replaced by the process check. One run of the process check failed before it logged in again and left the guest without a session for put-back, which was then run by hand; the check now comes after the log in.

That page is a finding about `flow-logout` itself, not fixed here: Firefox 159 takes SIGTERM as an unclean exit. A headless Firefox with a fresh profile, sent SIGTERM, left no `sessionstore.jsonlz4` (only the running `recovery.jsonlz4`) and no shutdown checkpoint, as with SIGKILL (`firefox-sigterm-probe.sh`, `firefox-sigterm-probe.log`). Stopping its scope at a log out, and at a reboot, is the same signal; in the committed runs the browser came back on *Restore Session* after the chord's log out on this branch's build (`after/6-after-chord-relogin.png`) and in both earlier Restore Session runs. Figma's profile, which reopens its tabs, came back with its tab. Asking Firefox to quit, not signalling it, is the fix: see *Log out quits the browsers* below.

Not covered: the arm's 5 s and the 0.5 s guard with the chord (the smoke waits 1 s, then presses Enter at once; a later Enter only arms the row again), a shell that answers after the script's 2 s (Search asks and then Niri asks too), and the chord while the lock screen is up (Niri's bindings don't act then).

### Log out quits the browsers (2026-12-11)

`flow-logout` stopped the apps' scopes, and a scope's stop is a SIGTERM to each process in it. Firefox 159 takes that as a crash, windowed as well as headless, and Chromium 157 doesn't take it as a quit (probes in [2026-12-11-firefox-clean-quit](screenshots/2026-12-11-firefox-clean-quit), on the guest's Niri):
- **Firefox** (`firefox-quit-probe.sh`, `.log`): stopped through its scope, or sent SIGTERM to its main process only, it wrote no `sessionstore.jsonlz4` and none of its shutdown checkpoints, and the start after the second such stop opened on *Restore Session*. With its window closed through Niri (`niri msg action close-window`, its close button), it quit cleanly: all the checkpoints and the session written, exited in 0.3 s, and the next start opened normally. Two windows closed one after the other also gave a clean quit, but took 5 s to exit (the windows were gone in 0.14 s); with `browser.startup.page=3`, only one came back, the one opened first, whether it closed last or first (the probe's last run closes them in the order they last had focus).
- **Chromium** (`chromium-sigterm-probe.sh`, `.log`): stopped through its scope, a fresh profile with one window dumped core (*Trace/breakpoint trap*) and recorded `exit_type` Crashed; with its window closed, Normal. In the smoke, the trial's Chromium with its three web apps recorded SessionEnded when its scope stopped (the `logout-chromium` run below): an exit at a session's end, which Chromium doesn't count as a crash. So for Chromium the change is from SessionEnded, or sometimes a crash, to Normal.

Neither browser has a command that asks it to quit. So `flow-logout` now closes, after stopping the shell, each window whose process is Firefox or Chromium (by its executable: `firefox`, `.firefox-wrapped`, `firefox-bin`, `chromium`, `chrome`), waits up to 10 s for those processes to exit, and then stops the scopes and quits Niri as before. A browser still running then (a page's leave prompt, say) is ended by its scope's stop, as before. Other apps' windows aren't closed: an app that runs on without windows (a tray app, or xwayland-satellite for an X11 window) would hold every log out for the full 10 s, and the ones measured here are the browsers.

The module check now also fails if `flow-logout` doesn't close the browsers' windows between the shell's stop and the scopes' (`module-check-mutants.sh`, `.log`: it passes on this branch, and fails with its message with the close step deleted, or moved after the scopes' stop). Its step lookups no longer end the builder on a step not found (`set -e`), which before hid the message.

`tests/niri_trial_apps_smoke.py`: at each log out the phase reads, as Niri ends, each Firefox profile's `sessionCheckpoints.json` (the browser's and Figma's) and Chromium's `exit_type`, and after the next log in checks that both Firefoxes have the shutdown checkpoints and Chromium says Normal. After each restart, the browser must not be on *Restore Session*. Two new neutralisations: `logout-browsers` (a copy of `flow-logout`'s steps that closes no window) and `logout-chromium` (one that closes Firefox's only).

Results, in the guest, the runner from this branch each time (each install is in `installs.log` there and in the guest's):
- **Before:** main's build (`bjf61rms…`, 1dced5b, PR 139 and 140 merged), with this change's smoke before its Chromium check was added (the Firefox check comes first). After the reboot and the first log out, through Search, both Firefox profiles had only the start's three checkpoints: *both Firefoxes quit at the log out, not crashed* failed, the 74th check, exit 1, everything put back (`run-before.log`). The browser wasn't on *Restore Session* at that log in: after the reboot's crash Firefox resumes once on its own; the page came in PR 140's runs after a second crash.
- **After, final:** this branch's build (`3wbp1xw3…`; a4a4842 and later builds are the same system), the smoke at 5031404. All 108 checks passed, exit 0 (`run-after.log`). After the reboot and both log outs, by Search and by the chord, the browser came back on `about:robots`, the tab prepare opened, and Figma on its tab; at both log outs both Firefox profiles had every shutdown checkpoint and Chromium's `exit_type` was Normal; no app process outlived Niri; the places, the Group's widths and the pins came back (`after/`; in `after/4-after-relogin.png` the browser has its three tabs, the first-run page, Firefox's privacy notice, which it opened by itself, and `about:robots`).
- **After, earlier builds and smokes:** the first build (`w7m5rmya…`, 3da96ff, before the tabs default) passed all 103 checks then (`run-after-without-tabs-default.log`); the browser came back on its home page. On the final build, the smoke with the first-run tab as the browser's tab passed 107 (`run-after-welcome-tab.log`); a review pointed out that Firefox can open that page by itself, so the smoke now opens `about:robots`. Its first version of that timed out in prepare, the tab not chosen within 15 s, and put everything back (`run-after-flaky-tab-open.log`); it now opens it again until it stays chosen 5 s.
- **Neutralised** (each failed, then put everything back):
  - `logout-browsers`, no window closed at the Search log out: the next log in had the browser on *Restore Session*, the second crash after the reboot's (`neutralised-logout-browsers.log`, after 70 checks; first build).
  - `logout-chromium`, Firefox's windows closed and Chromium's not: Chromium's `exit_type` SessionEnded (`neutralised-logout-chromium.log`, after 75; first build; the check's name was reworded after it).
  - `logout-nowait`, the scopes stopped without waiting for the browsers: both Firefox profiles lacked the shutdown checkpoints, as the scopes' SIGTERM came while they quit (`neutralised-logout-nowait.log`, after 78; final build).
  - `browser-page1`, the browser's profile set to `browser.startup.page=1`: after the reboot its tab came back (Firefox's crash recovery), after the first log out it opened on its home page (`neutralised-browser-page1.log`, after 75; final build; the runner's own last lines broke as it was edited during the run, after put-back).
  - `figma-page1`, Figma's profile made with 1: Figma lost its tab at the first log out (`neutralised-figma-page1.log`, after 72; final build).

A clean quit has a cost Firefox's crash recovery hid: with Firefox's own default, `browser.startup.page=1`, its tabs don't come back. Measured with `firefox-tabs-probe.sh` (a fresh profile, two tabs, ended, then started twice): ended by its scope, the next start brought the tabs back on its own and the one after opened on *Restore Session*; ended by its window's close, both starts opened the home page. So, by the user's choice, Flow now sets Firefox's default to reopen its last windows and tabs (`browser.startup.page=3`) while `trialApps` is on: a policy with the status `default` (`/etc/firefox/policies/policies.json`, or `programs.firefox.policies` where a configuration uses it), which a user's own setting overrides. The module check fails if the policy's value isn't 3 with that status (`module-check-policy-mutant.log`: with 1, the assertion fails) or if the policy stays with `trialApps` off. The smoke now checks after each restart that the browser's tab is the one it had, by its title, as it checks Figma's; `--neutralise browser-page1` writes `browser.startup.page=1` into the browser's profile once Firefox has made it, as a user's own setting would.

Not covered: other apps at a log out (each gets the SIGTERM, a clean exit only if it handles it); a page's leave prompt during a log out (it would hold the log out 10 s, then the scope's stop ends the browser). A reboot or power off, which Search ran as `systemctl reboot` and `systemctl poweroff`, stopped the browsers with SIGTERM, as crashes, until *Restart and Power off quit the browsers* below.

### Restart and Power off quit the browsers (2026-12-11)

Search's *Restart* and *Power off* ran `systemctl reboot` and `systemctl poweroff`. At a shutdown systemd stops the user's units, which sends each app SIGTERM: the same signal as a scope's stop at a log out, and with the same result (*Log out quits the browsers* above). So they now close the browsers first, as a log out does:
- The close-and-wait step is a script of its own, `flow-close-browsers` (`modules/flow.nix`): it closes each window whose process is Firefox or Chromium through Niri and waits up to 10 s for those processes to exit. `flow-logout-now` runs it where the step was.
- `flow-power reboot|poweroff`, which Search's Restart and Power off now run (`session/search.py`), asks logind first (`CanReboot`, `CanPowerOff`). On *yes* it starts `flow-power-now` as a unit of its own in `session.slice` (the shell starts it, and it stops the shell), which stops the shell, so no automatic save records the browsers closing, runs `flow-close-browsers`, then `systemctl reboot` or `poweroff`; if that fails all the same, it starts the shell again. On any other answer (another user logged in, an inhibitor), it runs `systemctl` at once, as before, so a restart that asks or is refused closes nothing. Logind answered *yes* in the guest from a user unit in `session.slice`, as the shell's own, and *challenge* from an ssh session.

The module check now also fails if `flow-logout` doesn't run `flow-close-browsers` between the shell's stop and the scopes', `flow-close-browsers` doesn't close the windows before its wait, `flow-power` doesn't run in `session.slice`, `flow-power-now` doesn't stop the shell, then close, then run `systemctl`, or `flow-power`'s guard isn't there, before its unit, on busctl's answer, with Restart on `CanReboot` and Power off on `CanPowerOff`. `module-check-mutants.sh` and `.log`: it passes on this branch, and each of ten mutants fails with its message: in `flow-power-now`, the close step deleted, or moved after `systemctl`, and the shell's stop deleted; in `flow-power`, the guard deleted, moved after the `exec` of its unit, asked about the wrong one, given a constant answer, and the unit outside `session.slice`; the close step deleted from `flow-logout-now`; and the loop's exit deleted from `flow-close-browsers` (it then always waits the full 10 s: that catches a broken loop, not a missing wait, which only the smoke's `logout-nowait` neutralisation has shown). `tests/test_search.py` fails with Restart's old command.

`tests/niri_trial_apps_smoke.py`'s `reboot` phase is now its own, not the reboot smoke's:
- First, with the places up, `flow-power reboot` from the smoke's ssh session, where logind asks: it must fail and leave the boot, the shell, the windows (Niri IDs), places and pins as they were. Skipped, with a note, where there is no `flow-power`.
- Then that phase's shell stop and settings change, and the restart through Search, `flow-search --open command restart`, run from a user unit in `session.slice` as the shell runs it. The shell is then already stopped when `flow-power-now` stops it; that step is the module check's.
- How the browsers exited is read by `watch-exits`, which the phase starts first as a system unit (`sudo -n systemd-run`, as the user) ordered `Before=user@1000.service`: the shutdown stops it only after the user's manager has stopped, and with it every app, and it then records each Firefox profile's `sessionCheckpoints.json`, Chromium's `exit_type`, and any Firefox or Chromium process still running. `check --after reboot` checks that none was, then the profiles as the log out's are checked. Read while a browser still runs, its files look like a crash's, and that is what the first version recorded: it watched from the phase itself, in the ssh session, ignoring SIGTERM, but systemd stops the session's scope before the user's manager, so Firefox still ran when its 60 s ran out, and it recorded nothing (`earlier-before-watch-in-ssh-session.log`; in the journal the session's scope stopped 60 s after the reboot began, the browsers' units only after it).
- New neutralisations: `restart-browsers`, a copy of `flow-power-now` whose copy of `flow-close-browsers` closes no window, and `restart-chromium`, one that closes Firefox's only. The log out neutralisations that change the close step (`logout-browsers`, `logout-chromium`, `logout-nowait`) now change a copy of `flow-close-browsers`, which their copy of `flow-logout-now` runs.

Results, in the guest, this branch's final smoke each time unless said (logs and screenshots: [2026-12-11-reboot-quits-browsers](screenshots/2026-12-11-reboot-quits-browsers); each install is in `installs.log` there and in the guest's):
- **Before:** main's build (`bjf61rms…`, 1dced5b; Search's Restart runs `systemctl reboot`; no `flow-power`, so the refusal wasn't tried). After the restart the watch had read with no browser process left, and both Firefox profiles had only the start's three checkpoints, none of the shutdown's: *both Firefoxes quit at the restart, not crashed* failed, the 54th check, exit 1, everything put back (`run-before.log`). The Chromium check comes after it; `restart-chromium` shows it failing.
- **After:** this branch's build (`lqmhv3ap…`, the code at 783cff3; only docs changed after it). All 112 checks passed, exit 0 (`run-after.log`). `flow-power reboot` from ssh was refused (*interactive authentication required*) and changed nothing. At the restart, and at both log outs, both Firefox profiles had every shutdown checkpoint and Chromium's `exit_type` was Normal, read after every browser process had gone; after the restart the browser came back on `about:robots` and Figma on its tab, as clean quits with Flow's `browser.startup.page=3` (`after/3-after-reboot*.png`). An earlier build (`9ydxfq2d…`, f9bd6f5, the same scripts without the guard's order check) passed the smoke of then, 110 checks.
- **Neutralised** (each failed at the restart, then put everything back):
  - `restart-browsers`, no window closed: both Firefox profiles without the shutdown checkpoints, read with no browser process left (`neutralised-restart-browsers.log`, the 56th check).
  - `restart-chromium`, Firefox's windows closed and Chromium's not: Chromium's `exit_type` SessionEnded (`neutralised-restart-chromium.log`, the 57th).
  - `browser-page1`, the browser's profile set to Firefox's own `browser.startup.page=1`: after the restart, a clean quit now, the browser wasn't on its tab (`neutralised-browser-page1.log`, the 51st). Under *Log out quits the browsers* it failed at the first log out; the restart, now clean too, comes first.
  - `logout-browsers`, on the earlier build, through the new copy of `flow-close-browsers`: both profiles without the checkpoints after the first log out (`neutralised-logout-browsers.log`, the 81st).

Not covered: Power off was not run (the guest would stay off; it is Restart's script with `poweroff`, and the module check covers both); `figma-page1` wasn't run again (it should now fail at the restart, as `browser-page1` did); the shell's stop inside `flow-power-now` in the smoke (the phase has stopped it already); a restart logind refuses after `flow-power` asked (the shell comes back, the browsers stay closed, no toast); a restart from elsewhere (`systemctl reboot` in a terminal, logind's for the power button), which still stops the browsers with SIGTERM; other apps at a restart (each gets the SIGTERM, a clean exit only if it handles it).

### Notifications to their place (2026-12-11)

The trial's promise (ADR-0020) is that the user doesn't manage windows: a Teams message while they work in Figma must take
them to Teams, and the place holding a message they haven't seen must show it. Neither worked.

**Measured in the guest first** (main's build `lqmhv3ap…`, b03827c; Chromium 157, Firefox 159, Niri): local pages that
call the Notification API, opened as ADR-0022 opens the trial's apps (three Chromium `--app` windows with
`--ozone-platform=wayland`, one process, made a side-by-side Group and pinned; a Firefox page in a profile of its own
with its own `--name`, as Figma's), with the Figma place (a Foot stand-in) focused. The run is
`tests/niri_notify_to_place_smoke.py --neutralise route --measure` (record:
[record-neutral-measure.json](screenshots/2026-12-11-notify-to-place/record-neutral-measure.json)):
- **Nothing ran a notification's default action.** The banner takes no clicks (ADR-0014), and the panel showed only
  labelled actions: Chromium's default action has no label, so it had no button at all; Firefox's had one, *Activate*.
- **With the default action run** (a click on the notification's row, Flow's routing taken out), each page's click
  handler ran and called `window.focus()`, and Niri left the focus on the Figma place, for Chromium and Firefox alike
  (`5-before-click.png`, the same screen before both clicks). The app's own activation doesn't move the user.
- **With the app already focused**, its notification's click left the focus there, but Niri showed only part of the
  Group (Teams, ChatGPT and a third of the browser).
- **What the apps send.** Chromium: no app name, an empty `desktop-entry` hint, no `sender-pid`, the actions `default`
  (unlabelled) and `settings`, and the page's origin with its port as the body's first line (`127.0.0.3:45755`, a blank
  line, then the text), whichever web app sent it. Firefox, in a profile with `--name` of its own: app *Firefox*, entry
  `firefox` (not its `--name`), `sender-pid`, and `default` labelled *Activate*. Chromium's web app IDs drop the port:
  `chrome-127.0.0.3__chat_-Default`.

**The fix:**
- **A click on a notification in the panel** (Super+N, or the Island's bell) runs its default action, closes the panel
  and runs `flow-spaces focus-sender`, which takes the user to the window that sent it. One without a default action is
  dismissed. The row is one button (the app, summary and body; "Open Firefox: …" to a screen reader, or "Open" and the
  summary when the app sends no name, as Chromium), and the default
  action has no button of its own. The banner still takes no clicks (ADR-0014, the user's choice).
- **Which window** (`session/notify_sender.py`, any app): the first of these that names windows of one app decides: the
  page's origin, for a web app (`chrome-`, and Brave's, Edge's and Vivaldi's prefixes, `-<host>_`); the sender's
  process (Figma's Firefox is a process of its own and names the same entry as the browser); the desktop entry, as an
  app ID; the app name, as an app ID or as its installed entry's name. Evidence that names windows of several apps (a
  pid shared by Chromium's windows) is passed over. Of one app's several windows, the one focused now, else the one
  focused last. No window, or several apps that nothing tells apart: nothing moves (the app's own action has run).
- **How it goes there:** Niri's `focus-window` takes the view to the window's workspace and display; then the Group's
  first and last apps are focused before the window (Niri scrolls only as far as the focused column needs, so from a
  view showing part of the Group one focus would leave it cut), so the whole Group is in view at its widths; the Group
  remembers the app; Niri's overview closes. Super+number, Desk's pin and Overview's card still focus a pinned Group's
  app with one `focus-window`, so they may leave it cut the same way: not measured here.
- **The dot.** The shell sends the controller every notification it tracks whenever the list changes (and again when it
  reconnects), each with its sender. The controller keeps those not yet seen and pushes `{"unread": {window: count}}`:
  a notification is seen once the keyboard focus has rested on a window of its app for half a second with no Flow action
  running (at once if it arrives while that app has it), and goes when it is dismissed or closed; one replaced with new
  text is unseen again. The rest matters: going to ChatGPT focuses Teams and Messages on the way, and holding
  Super+Right passes over apps, and neither is the user looking at them. The switcher's space card and
  each Group member's button, Overview's card and Desk's pins show a 12 px dot in the accent, ringed in the surface under
  it; it grows in over the quick motion, or appears at once with Reduce motion. Names say it: "Return to Teams + ChatGPT +
  Messages, ChatGPT 1 unread", "Focus ChatGPT in group, 1 unread", "Focus Chat, pinned space 3, 2 unread".

**Tests:**
- `tests/test_notify_sender.py` (30): the mapping (a web app by its origin, two Firefox profiles by their process, any
  app by its entry or name, duplicate windows to the one focused last, ambiguous evidence and no window moving nothing),
  the unread state (new, seen on focus or on arrival, dismissed, replaced, bounded), the controller's pushes, `flow-spaces
  focus-sender` (to another workspace with the Group's ends focused before the app, on the same workspace, a single
  app, nothing to find, an unreadable sender, the focus taken elsewhere on the way; the smoke checks the view), the
  focus resting (a sweep across the Group's apps clears only the last one's dot; none while an action holds the lock),
  and the shell's part from its source, its body filter run in Node against the Python reader.
- `tests/notify_unit_mutants.py`: 36 neutralisations, each with every name kept (a tier dropped or reordered, the choice
  among one app's windows, ambiguity guessed, a new notification never unread, a replacement not renewed, focus never
  clearing, seen on a passing focus or while an action runs, the controller not pushing on focus, on a window opening
  or closing or on watch, focus taken elsewhere ignored, the whole body sent, the Group's ends not focused first, no workspace switch, the
  click not routed, no default action, the dot ignoring Reduce motion, Overview's dot or the pin's words gone): all fail
  a test. Two first passed, and showed a tier (the entry's windows of the sender's process) and a pid range check that
  changed nothing: both are gone. A third passed because the start of every action already remembers the Group's
  focused app when Niri's active window is already the target; a case from another member of the Group now covers it.
- `tests/niri_notify_to_place_smoke.py`, run by `tests/run_notify_to_place_smoke.sh` in the guest (a development shell on
  a private bus with the branch's `flow-spaces` and controller, the installed shell stopped and started again, the real
  state and the session's `at-spi` folder checked, everything under the private bus in a runtime folder of its own): 20
  checks passed (`record-fixed.json`, main's build, 12 Dec). Neutralised in its own copy, each failed: `rest` at "going
  to ChatGPT through the Group's ends left Teams' and Messages' dots" (none left), and, on 11 Dec before the review's
  changes, `route` at "the click focused ChatGPT", `in-view` at "the whole Group is on screen" (Teams, ChatGPT and the
  browser), `unread` waiting for the dot, `seen` at "Messages' dot went when it took the focus". `seen` first passed
  that step's earlier form: a click dismisses the notification, which took the dot with it, so the smoke now also
  focuses an app another way.
- The smoke's first runner put the private bus on the session's own runtime folder: an app asking that bus for the
  accessibility bus started a second `at-spi-bus-launcher`, which took the session's `at-spi/bus_0` and deleted it as it
  ended, so no AT-SPI client could connect to the guest's session afterwards. The runner now gives the private bus a
  folder of its own and fails if the session's `at-spi` folder changed.

Screenshots: [2026-12-11-notify-to-place](screenshots/2026-12-11-notify-to-place).

Limits, as built:
- Only a click on the notification's row (its default action) goes to the app. A labelled action's button (a chat's
  *Reply*) runs only the app's own action, and is not routed; the default action alone moved nothing, as measured.
- The dot only changes names; nothing is announced when it appears or clears. The banner itself is what tells the user.
- A controller restart forgets what was seen: the notifications still in the panel are unread again.
- Only Chromium's `chrome-` web app IDs are known (as measured); other Chromium browsers' prefixes aren't.
- Of a notification's body, the shell passes on only a first line shaped like a web page's origin, so a message's text
  isn't on `flow-spaces`' command line.

Not covered: the real Teams, ChatGPT and Messages pages (the guest's network breaks them; their hosts differ, as the
test pages' do); two web apps on one host, which a notification can't tell apart (no dot, nothing moves); a notification
from a Chromium browser tab (Chromium names no app, so no window is found); Figma's own notifications; a second display
(the unit tests cover the workspace switch); a screen reader heard live; Overview's and the switcher's dot pointed at by
the pointer (they are read from `unread_view` and seen in the screenshots).

### Shell restart during a Flow action (2026-11-22)

Every Flow action the shell starts (pin, Group change, Layer, recovery) is one `flow-spaces` or `flow-recovery` process. What happens to it when the shell restarts:
- **It outlives the shell, on the installed system.** Quickshell 0.3.2 leaves its child running when it gets SIGTERM or SIGKILL, and the `flow-shell` unit has `KillMode=process`, so `systemctl restart` (as a NixOS switch does) stops only the shell. This rests on Quickshell not cleaning up on SIGTERM. A live reload does destroy the Process, and Quickshell then kills the action (seen in the guest); only development shells reload, since the installed shell turns file watching off.
- **Its closed pipes no longer stop it.** The action's stdout and stderr are pipes to the dead shell, and Python raises on a write to a closed pipe. One write part-way through, such as a progress line on stderr, left a Group layout change pending. Both helpers now keep stdout and write it once at the end, and drop a write to stderr that fails (`session/orphan_io.py`).
- **The new shell reads the finished state.** A `flow-spaces` action holds `session.lock` from start to end, so the new shell's first refresh waits for it. `flow-recovery restore` takes the locks again for each app it opens. Between apps the new shell can act, and the restore then stops with *Session, Groups or pinned spaces changed* rather than undoing that.
- **What is lost:** the old shell's queue of actions not yet started, and the result of the one in flight. A refused action (for example "Select the Group first") changes nothing and says so to the dead shell; the new shell shows the state as it is. Keeping the last error for the next shell was not built.

The shell gained two IPC calls for the test: `group_layout` (what the Group's layout button does) and the read-only `spaces_view` (the pins, spaces and Layers the shell last read).

`niri_shell_restart_smoke.py` now ends with four restarts during an action the shell started: a Group layout change with SIGTERM, a pin with SIGKILL, a Layer opening with SIGTERM, and the layout change back with SIGKILL. The test holds `session.lock` until the shell has stopped, so the action is in flight, then releases it, so the action runs with its pipes closed while a new shell starts (its startup refresh, automatic layout and recovery). Each must finish whole (the Group's layout saved without `pending_layout` and its columns matching, the pin saved, the Layer floating), and the new shell must show it. In the guest all four pass. Three mutations show what the test sees:
- **A progress line on stderr during the layout change, without the pipe handling:** the change was left pending. With it, the same line passes.
- **Actions started under `setpriv --pdeathsig KILL`:** stopping the shell ended them.
- **`spaces.py` without the pipe handling:** `test_orphan_io.py` fails. That test runs each helper with nobody reading its output.

On the installed system (generation 32), `systemctl --user restart flow-shell` ran while the installed shell's own `flow-spaces refresh` waited on the real `session.lock`. The old process stayed alive in the unit's cgroup and finished once the lock was released.

A NEMESIS review found that the first version of the test killed the shell while the action waited at the lock, and released it only after the new shell had started, so the action never overlapped the start. It also found the pipe hazard left to the test to police, a refresh racing the action, and "by design" claimed where Quickshell's teardown is what decides. All are fixed as above.

Not covered: a restart while `flow-recovery restore` opens apps, a development shell reloading during an action, and the lost error.

### F-018 acceptance: what a shell restart must not change (2026-11-24, passed 2026-11-25)

The spec's line is "Quickshell restart does not terminate app windows or corrupt pinned state". F-018 passes when every check below holds across every restart below, in the guest, on the merged and installed code.

**Checks, for each restart:**
1. **Windows.** Every test window is still open, with the same Niri window ID, workspace, column, row and width. The focused output, the focused window and each workspace's active window are the same, unless the restart's own case moves focus.
2. **State files.** Read the moment the old shell and its controller are gone, before a new shell starts: `spaces.json`, `groups.json` and `session.json` (written when automatic recovery is on) each parse as JSON. Each has the same bytes as before the restart. Where a refresh or save was in flight, the file being written holds its old bytes, and a file it had already renamed into place holds the new bytes it intended. Nothing else is allowed. After a SIGTERM no temporary file is left in the state folder. Once the new shell has settled, each file holds exactly what was intended: the old bytes, or the in-flight change and nothing else.
3. **Pin shortcuts.** Every pin is reached by the call its shortcut makes: Super+number (`desk focus N`) for Main's pins, Super+Alt with a display digit and a space digit (`desk display_digit`) for another display's.
4. **The shell shows the same state.** Its `spaces_view` (pins with their windows, spaces with their Group layout and which is active, Layers) is the same as before, and `spaces_error` is empty.
5. **One controller.** The old controller is gone, through pdeathsig, before or as the new shell's starts, and no two controllers listen on the shell's socket at any moment. Afterwards exactly one listens, under the socket's name, and answers a request there; the shell gets its updates, so a focus change shows in `spaces_view`.
6. **Real state.** Development runs use isolated state, runtime and configuration folders, and the real `spaces.json`, `groups.json` and `session.json` keep their checksums. Installed runs back up the real state folder and the recovery marker, and put them back byte for byte afterwards.

**Restarts:**

| Restart | Covered by |
|---|---|
| Development shell, SIGTERM (graceful) and SIGKILL (crash) | `niri_shell_restart_smoke.py`, `niri_shell_restart_controller_smoke.py` |
| The same with a second output connected, each display with its own pin | `niri_shell_restart_controller_smoke.py` with Virtual-2 on |
| During a Flow action the shell started (Group layout, pin, Layer) | `niri_shell_restart_smoke.py` |
| SIGKILL of the shell while the controller is mid-refresh: a write to `groups.json` in flight, and one to `spaces.json` | `niri_shell_restart_controller_smoke.py` |
| SIGKILL of the shell while the controller is mid-automatic-save, automatic recovery on | `niri_shell_restart_controller_smoke.py` |
| SIGKILL of the controller alone; the shell starts another | `niri_shell_restart_controller_smoke.py` |
| Five shell restarts within a few seconds, SIGTERM and SIGKILL alternating | `niri_shell_restart_controller_smoke.py` |
| `systemctl --user restart flow-shell` on the installed shell | `niri_shell_restart_controller_smoke.py --installed` |
| A crash of the installed shell (SIGKILL of the unit's main process; systemd starts it again) | `niri_shell_restart_controller_smoke.py --installed` |
| A NixOS switch that changes Flow's files, and the switch back | `niri_shell_restart_controller_smoke.py --installed` |

The installed restarts cannot read the files between the old shell and the new one: systemd starts the new one at once, or the switch does. For them, check 2 is what holds once the new shell has settled: each file parses, has its old bytes, and no temporary file is left. Both generations of the switch carry this shell, whose IPC calls the smoke reads.

The kill lands inside a write through a test-only pause, `session/pause_point.py`. Each writer calls it after its temporary file is written and synced, and before the rename. It pauses only when `FLOW_TEST_PAUSE` names that point, and `XDG_STATE_HOME` is set to a folder other than `~/.local/state` that holds the flag file it creates. The smoke sets both for the development shell it starts with isolated state, so an installed session never pauses. `tests/test_pause_point.py` stops each of the three writers there with SIGTERM and with SIGKILL in CI.

Out of scope: a real reboot (F-003), real hardware, and Quickshell's live reload. Only development shells reload; the installed shell turns file watching off.

**Found and fixed: a restart turned automatic recovery off.** The first run of the new smoke started a development shell from a `flow-settings.ini` holding only `autoRecovery=true`. About a second after it started, that shell rewrote the file to `autoRecovery=false`, though it still ran with the setting on. The next shell, after a crash or a graceful restart alike, started with automatic recovery off. It then never saved again, so the focus change the killed controller had recorded was never saved either. The cause is Qt 6.12's `Settings`. When the file it loads lacks one of its keys (here `appMenuEnabled`, declared first), it stores every property's value from that moment. The properties declared after the missing key have not been loaded yet, so they are stored with their defaults. With both keys in the file, nothing was rewritten. Files the shell wrote itself have every key, and the keys were added in declaration order, so no upgrade has hit this yet. A hand-written file, one written by a tool, or a future setting declared before an existing one would. The focus-walk smoke's appearance file, with only `reduceMotion=true`, is such a file. Each persisted setting now has a `Core.Settings` of its own, in both `flow-settings.ini` and `floe-appearance.ini`. A missing key can then only be written with its own default. `tests/test_shell_settings.py` checks that each `Settings` object holds one property. The shell gained a read-only `recovery_state` IPC call, and every restart in the smoke checks that the setting is still on.

**What each check catches** (each fix neutralised in a guest copy, the rest as on the branch):
- **One `Settings` for both settings again:** the smoke fails at the first graceful restart: `recovery_state` says `"setting": false`.
- **`groups.json`, `spaces.json` or `session.json` written in place,** half its new content written when the pause comes: the kill leaves it torn, and the smoke fails with, for example, `groups.json is not valid JSON … b'{"version": 1, "groups": [{"id": "58f4…", "label": "f'`. The same mutation of `groups.write` fails both kill tests of `tests/test_pause_point.py`.
- **The controller started without `setpriv --pdeathsig TERM`:** the old controller outlives its shell, and the smoke fails at the first graceful restart.
- **A second controller that does not wait for the first one's lock:** the rapid restarts alone did not catch it, because pdeathsig stops the old controller before the new shell's starts. The smoke now also stops the old controller with SIGSTOP, kills its shell and starts a new one. The old controller's TERM then waits for SIGCONT 4 s later, and only the lock keeps the new controller from listening beside it. With the lock neutralised, two listen at once (674 samples, at most 2).

**Two listening sockets for a moment, neither reachable twice.** That new case also failed on the branch (866 samples, at most 2). An exiting controller removed its socket's name and released its lock, but left its listening socket for the interpreter's exit to close. The waiting controller took the lock and listened before that exit finished. The old socket had no name by then, so no client could reach it: this was not two controllers serving, but the sampler counting a socket on its way out. The controller now closes its listening socket before it removes the name and releases the lock. With that, at most 1 in 670 samples, and a count of 2 means two live controllers. `MainTest` in `tests/test_flow_controller.py` checks that order in CI. Since the count alone cannot tell a reachable socket from one whose name is gone, the smoke also requires that the socket's name exists and that the controller answers there.

**Results on the installed code (2026-11-25).** The guest ran a generation built from this change's tree, which the merge leaves unchanged (`main` had not moved), with `/etc/floe-test/flow` holding the same tree:
- `niri_shell_restart_smoke.py`, a development shell from `/etc/floe-test/flow/session/shell.qml` and the installed helpers: pass.
- `niri_shell_restart_controller_smoke.py`, the same way: 60 checks pass on one display, and 60 with Virtual-2 connected (a pin on each display, the external one reached with Super+Alt).
- `niri_shell_restart_controller_smoke.py --installed` with `systemctl --user restart flow-shell`, `kill -KILL` of the unit's main process, `switch-to-configuration test` to a variant generation (one comment added to `shell.qml` and one to `flow_controller.py`, so the switch stopped and started `flow-shell`), and back to the system profile: 27 checks pass. The installed shell's Layer ran in an app scope of its own and survived all four. The real state and recovery markers came back byte for byte.
- **2026-12-02, with the mark:** `niri_shell_restart_controller_smoke.py` the same way, on main 67c58c2's build, failed at the first graceful restart: its list of the state folder's names lacked `session.json.current`, which its automatic recovery's saves write. With the name added, 60 checks pass. Log: `docs/screenshots/2026-12-02-f003-reboot-current-mark/controller-smoke.log`.

**Since 2026-11-25** `restore.write_snapshot` also syncs the state folder after its rename, as the other two writers do, so a power cut just after an automatic save can no longer bring back the snapshot before it. `tests/test_state_writers.py` checks, for all three writers, the file synced before the rename and the folder after it; without each writer's folder sync it fails for that writer.

**Found and fixed after the pass: a second SIGTERM cut the controller's exit short (2026-11-25).** On a later install, one full run of the controller smoke failed after the SIGKILL mid-automatic-save: the save's complete temporary snapshot was left in the state folder. A loop of that case alone failed at its 11th kill; a second loop, with a trace in the controller, at its 18th. In the failing kill the trace showed the controller's SIGTERM handler run twice. The first SIGTERM's exit was unwinding through `write_snapshot`'s `finally` when the second one raised again, before the file was removed. prctl(2) has the parent-death signal sent when the thread that started a process exits, and again when each thread it is then reparented to exits. A multithreaded shell that dies thread by thread can therefore send it more than once.

The handler now ignores SIGTERM once it has run. It also sets an alarm: an exit that does not finish within 5 s is ended by SIGALRM. Otherwise a first exit swallowed in a finalizer, or a cleanup that hangs, could only be ended by SIGKILL, and would keep the lock the next controller waits on.

The proof is in `tests/test_pause_point.py`, deterministic and in CI:
- A second SIGTERM sent inside the first one's `finally` must not stop that `finally`. With the old handler it always does.
- An exit swallowed in a finalizer must be ended by the deadline. Without the alarm it is not.

The guest loop with the change is a smoke check, not the proof. That debug copy counted second SIGTERMs with a handler that logged and returned where the shipped one ignores, and saw them in 9 of 30 kills. All 30 kills left no temporary file. At the roughly 2 failures in 29 kills seen before, 30 clean kills would still happen by chance about one time in eight.

**Temporary files a writer killed outright leaves (2026-11-25).** A writer killed by SIGKILL, or by a power cut, between its temporary file and the rename leaves that file in the state folder; nothing removed it later. The three writers (`groups.write`, `pin_store.write`, `restore.write_snapshot`) now share one helper, `state_files.replace_durably`. Its temporary files carry the prefix `.flow-write-`. Before each write it removes such files that are over an hour old, and says so on stderr.
- **Why the age:** a write takes milliseconds (the test-only pause, 30 s at most), so no temporary file that old is in use. That holds on any filesystem, without asking who holds a lock. A first version asked `/proc/locks`, and a review found its device numbers do not match `stat()`'s on btrfs subvolumes, where it would never have removed anything.
- **The rare wrong call:** a clock jumping forward by over an hour during a write could make a live file look old. That write then fails, and the file it would have replaced stays whole.
- **Who sees the log line:** it is said on stderr, with the file's path. Before, the shell kept only its controller's and its app-menu reader's stderr, and the Platform API dropped its helper's. So a removal, a failure message or a traceback from a `flow-spaces` action, `flow-recovery`, `flow-appmenu release` or `flow-search` (which says on stderr why an open failed) reached nobody. Every process the shell starts now passes its stderr to the shell's log, prefixed with its name; `nmcli` and the snapshot's `grim` too. The API keeps its `flow-spaces` stderr, unprefixed.
  - **Observed in the guest:** a development shell's pin removed a two-hour-old leftover, and the shell's log said `flow-spaces: flow: removed /tmp/…/flow/.flow-write-left, a temporary file left by a writer that was stopped`.
  - **Observed on the installed shell (2026-11-25):** with a two-hour-old leftover planted in the real state folder, a pin through the installed shell's IPC put `flow-spaces: flow: removed /home/floe/.local/state/flow/.flow-write-journal-check, …` in `journalctl --user -u flow-shell`. The real state was backed up first and put back byte for byte.
  - **Not observed:** the API's `flow-spaces` stderr in the `flow-api` unit's journal. That unit leaves stderr at systemd's default, the journal.
  - **Tested:** `tests/test_helper_logs.py` checks that every `Process` in the shell passes each stderr line on, and that the API does not drop its helper's.
- **UTF-8:** the helper writes bytes, so the three files are now written as UTF-8 whatever the locale. Before, two of them followed the locale, as their readers did. Their readers now read UTF-8 too. Under a UTF-8 locale nothing changes.

`tests/test_state_writers.py` checks, on any platform:
- each writer's temporary file carries the prefix, and each writer's bytes are JSON with non-ASCII kept, as UTF-8;
- a sweep removes stale prefixed files and nothing else;
- a writer SIGKILLed at its pause leaves its file, a later write keeps it while it is fresh, and removes it, logged, once it is old;
- a writer paused before its rename still finishes beside another write made meanwhile.

Each of these fails at least one test: no sweep, no age check, ASCII-only JSON in any of the three writers, and temporary files without the prefix.

The restart smoke still sees a leftover: the development checks read the folder before a new shell starts, and a file that young is never removed.

### F-003 acceptance: pinned spaces after a reboot and a new login (2026-11-25, passed 2026-11-25, as shipped 2026-11-26, and with the mark 2026-12-02, after #101 2026-12-03)

The spec's line is "Main/1 Mail and Main/2 Studio+Notes stay leftmost after restart; dynamic windows follow". F-003 passes when every check below holds after both restarts below, in the guest, on the installed code built from the change's tree.

**What "after restart" means.** A restart closes every app, and most apps never reopen themselves. Flow reopens them at login through automatic recovery (Settings → *Automatically save and restore session*, on by default since 2026-11-26). The installed shell's first `flow-recovery auto-start` in a new Niri session reopens the focused workspace's saved session, pinned apps included. It rebuilds each Group as one column in member order. The next refresh puts the pins first, in pin order. So the journey runs with automatic recovery on, and "after restart" means after that recovery finishes, with no step by the user.

The alternative, a closed pinned app launched from its pin into its place, is not the acceptance. Super+number does open a closed pinned app, but a closed pinned Group cannot be opened that way: its shortcut answers *This pinned Group is unavailable or no longer one stack*. Spec §9.1 (committed) asks that each pinned space store an optional launch-on-login policy. Flow stores none, and this change adds none: automatic recovery is the one launcher at login, for the whole session, and a second one would open the same apps and race it. A policy per pin stays open. On 2026-11-25 the Pass held only with automatic recovery switched on, which was then off by default; it has been on by default since 2026-11-26 (*Automatic recovery on by default*, below), and the Pass holds as shipped. Automatic recovery covers the focused display only; F-003 is about Main, and other displays' pins after a restart stay open (F-011).

**Setup**, on Main (the guest's only connected display), with the real state, settings and desktop entries backed up and the state folder emptied:
- **Mail:** Thunderbird 159 from the guest's nixpkgs, a real mail client, with a profile of its own (no account, its first-run dialogs off). It is pinned first, at Main/1.
- **Studio + Notes:** two Foot windows with app IDs and desktop entries of their own, stacked and made a Group named *Studio + Notes*, members in that order, pinned second (Main/2). Notes was focused last. These two are stand-ins: the guest has no Studio or Notes app. What F-003 tests is Flow's placement, which depends on an app's ID, its desktop entry and its having one window, not on what it draws. The real app's start-up (Thunderbird takes seconds and keeps a profile) is Mail's part.
- **Dynamic:** Files (Nautilus, installed) and a third Foot stand-in, *Scratch*, unpinned, after the pins. Files has focus.
- Automatic recovery is on while the test sets up (`sessionRecovery=true`, beside `autoRecovery=false` as old shells left it), and the controller's automatic save has written that session. Before each restart, with the shell stopped, the test takes `sessionRecovery` out of the file, so the shell after it starts on the default.

**Restarts:**
1. **A reboot** of the guest (`systemctl reboot`). SDDM logs `floe` in automatically.
2. **A log out and back in**, after the reboot's checks. First the two pins change places, with the shell stopped, so the Group is pinned first while the saved session still has Mail first: as when pins are reordered and the guest restarts before the next automatic save. After the log in, the pin order has to win over the saved order. The log out is Niri's `quit`, then the display manager restarted, which logs in automatically as at boot. SDDM's greeter does not log in again by itself (`Relogin=false`), and `floe` has no password to type. The test's ssh session stays open, so `floe`'s user manager outlives the log out; with no other session, a real log out stops it.

**Checks** after each restart, from login, with no input but the test's:
1. **A new session.** After the reboot, a new boot ID. After the log out, a new Niri socket. The `flow-shell` unit is active.
2. **Recovery finished on its own.** Within 120 s the shell's `recovery_state` says recovery is on and not paused, and the shell, started without the key, has written `sessionRecovery=true` back. The shell starts paused and un-pauses only when `auto-start` succeeds, and `auto-start` succeeds only when it restored every saved window and confirmed their order.
3. **Pins leftmost, dynamic windows after them.** One window per test app, all tiled on Main's focused workspace, and no other tiled window there. Columns from the first: the pins in pin order (Mail, then Studio over Notes; after the swap, the Group first), then Files, then Scratch. Focus is back on Files.
4. **Still one Group.** `groups.json` holds the Group once, with the same ID, name and member order, bound to the new windows in this Niri session. No other Group holds its apps.
5. **The same pins.** `spaces.json` holds the same two pins (IDs, names, display, Group ID, members) in the order they had before the restart (the swapped order after the log out), bound to the new windows in this Niri session. The shell's `spaces_view` lists them in that order with those windows, and `spaces_error` is empty.
6. **Pin shortcuts.** What the installed `/etc/niri/config.kdl` runs for Super+1 and Super+2 (the shell's `desk focus 1` and `2`) focuses each pin: Mail, and the Group's last focused member, Notes. The test runs that command itself: Niri's bindings act on real input only, and keys typed through its virtual keyboard (`wtype`) reach the focused app instead. F-018 checked shortcuts the same way.
7. **A new window follows the pins.** A new window opened beside the first pin is moved to column 2 by the test, where Niri's default placement puts it. The next refresh puts the second pin back in column 2, and the new window third.
8. **Whole state files.** `spaces.json`, `groups.json` and `session.json` parse, no temporary file is left in the state folder, and `session.json.current` is beside `session.json` (since 2026-12-02). `session.json` holds the five apps in the row's columns, Files focused, and the Group. At the end the real state folder, settings file and desktop entries are put back byte for byte, and `flow-shell` runs.

Checks 3 to 6 and 8 also hold before the first restart, so the baseline is right.

**How it runs.** `tests/niri_reboot_pins_smoke.py` runs in phases, since a reboot ends every process: `prepare`, `reboot`, `logout [--swap-pins]`, `check --after reboot|relogin` and `put-back`, sharing a run folder in the guest that outlives the reboot. `tests/run_reboot_pins_smoke.sh` drives them from the host over ssh and waits for a new boot ID after the reboot. It holds the guest's screen lock from `prepare` through the reboot, and from the first ssh after it to the end; only the boot itself leaves the lock free. The test refuses to start with any window open, since the reboot would close it. The real state folder, `flow-settings.ini` and the recovery markers are copied into the run folder before anything changes. `put-back` restores them with the shell stopped, whatever failed, checks them byte for byte, and then does nothing if run again. It closes only windows the test opened (Thunderbird by its profile path). Unless the user's own setting has automatic recovery switched off, `put-back` leaves this Niri session's recovery paused. Otherwise the restarted shell would reopen the real saved session, mid-session. `prepare` removes the recovery markers once they are backed up, so a run after such a put-back starts the test's recovery afresh.

**Results on the installed code (2026-11-25).** The guest ran generation 58 (`drci4drb…`), built from this change's tree: the same system path as `main`'s, since the change touches only tests and docs. The runner passed 67 checks, exit 0 (15 of them record a wait that fails the test if it times out): the baseline, the reboot, the swap and the log out and back in, and the put-back. Mail was Thunderbird 159.0. After the reboot the row came back as Mail, Studio over Notes, Files, Scratch. After the swapped log out it came back as the Group, Mail, Files, Scratch, and Super+1 reached Notes. Both times automatic recovery had finished within 8 s of the check's start, Thunderbird included. The guest's real state and settings were the same, byte for byte, as before the first run. Screenshots (Niri's overview, from the first column): [2026-11-25-f003-reboot-pins](screenshots/2026-11-25-f003-reboot-pins).

**Results with the shipped default (2026-11-26).** The guest ran `69mlhhgr…`, built from commit f132fae (later commits change only tests and docs), with automatic recovery on by default under `sessionRecovery`. The committed runner passed 71 checks, exit 0. Earlier builds passed the same 71: `5n5jg3am…` before the reviews, then `r2pd3yqf…`, `86zincqm…`, `p0zsc996…` and `wvym9y9c…` after each round of fixes. One run on `69mlhhgr…` failed check 4 once: the Group's binding still named the previous boot's windows, as the check read `groups.json` right after recovery reported and the refresh that binds it came a moment later. The check now waits up to 15 s for it, as the test waits for `session.json`; the run above used that test. Before the reboot and before the log out, with the shell stopped, the settings file held `autoRecovery=false` and no `sessionRecovery`. After each restart recovery finished on its own within 10 s, and the shell had written `sessionRecovery=true` back. The rows came back as on 2026-11-25: Mail, Studio over Notes, Files, Scratch after the reboot, and the Group, Mail, Files, Scratch after the swapped log out. The guest's real state and settings were put back byte for byte. Screenshots: [2026-11-26-f003-default-recovery](screenshots/2026-11-26-f003-default-recovery). **With the default switched back to off** (a variant generation, `16q9dvjx…`, activated with `switch-to-configuration test` and the log out run on it): check 2 fails. The shell after the log out started from the same file, without the key, came up with recovery off and wrote `sessionRecovery=false` back; `recovery_state` said `setting: false` until the 120 s ran out, and nothing reopened. The guest went back to generation 59 the same way, and the put-back passed. A first try of the variant stopped in `prepare`: the earlier run's put-back had left this Niri session's real recovery paused, as it must now that the real setting is on, and the test's own recovery waited on that marker. `prepare` now removes the recovery markers once it has backed them up, and the final run above, with this session's real recovery paused before it began, used that test.

**Results with the mark beside session.json (2026-12-02).** The guest ran main 67c58c2's build (system `21hmcjz1…`, installed and logged in `installs.log` that day, its `restore.py` hashed as 67c58c2's; main 3b998ca since changes only tests and docs). Main 3b998ca's runner failed in `prepare`, at its 19th check, before the reboot: check 8 took `session.json.current`, the mark that automatic saving keeps `session.json` what is open (#96), for a writer's leftover temporary file. Now:
- The mark is among the state folder's known names, and check 8 also requires it beside `session.json` before the restarts, after the reboot's recovery and after the log out's: a later login reopens `session.json` only with it there.
- Check 8 gives an unknown file 5 s to go before it fails: a run failed once on a live writer's `.flow-write-…` file, as the controller saves every few seconds; one left behind stays.
- `put-back` pauses this Niri session's recovery after a restart (above); a pause removes the mark, as `restore.pause_marker` does, so it now removes the real one and syncs the folder, and its byte-for-byte check requires it gone. Before, a guest with a real mark was left paused but marked, and its next login would have reopened the session from before the test however long it was used meanwhile. Since 2026-12-15 it keeps the real mark instead, and the pause says why (see *Don't lose the work*): removing it set the user's session aside at the next login.

With these, the runner passed 74 checks, exit 0, twice, the second time as committed. After the reboot the row came back as Mail, Studio over Notes, Files, Scratch, recovery finished 10 s into the check; after the swapped log out as the Group, Mail, Files, Scratch, within 8 s. The guest's real state folder has no `session.json`; a mark was put there before each of those runs, and `put-back` removed it and left recovery `blocked`, the rest byte for byte. With that removal switched off, `put-back` fails. The run before the 5 s wait is the one that failed on `.flow-write-…`. The guest's open windows, left by other runs, were closed first. Screenshots and every run's output: [2026-12-02-f003-reboot-current-mark](screenshots/2026-12-02-f003-reboot-current-mark).

**Results after the removal of code for earlier state (2026-12-03).** After #101, the runner passed the same 74 checks, exit 0. The phases after the reboot and after the log in each check that main 1e3f5e7's build (system `nw2aw01f…`, logged in `installs.log`) is the installed system; the 22 checks before the reboot record no system. Another session had installed its branch and put main back at 08:27:14Z, and a check on the guest 17 s into `prepare`, with the screen lock held, found `nw2aw01f…` installed. As after every run, `put-back` left the guest's real recovery `blocked` and the rest byte for byte. The run's output and install lines: [2026-12-03-f003-reboot-after-state-cleanup](screenshots/2026-12-03-f003-reboot-after-state-cleanup).

On 2026-11-25 no Flow change was needed: automatic recovery (F-005's *A Group recovered after its apps closed*) already did all of it in a real restart. So there is no fix to neutralise. To show the checks are not blind, two variants were run through the log out, with the test as it was before the review (no pin swap, the new window placed by Niri):
- **Automatic recovery off** (the setting switched off before the log out): check 2 fails, and nothing reopens. The two pins stay in `spaces.json`, bound to the old session's windows. Super+1's command opens Thunderbird and focuses it. Super+2's answers *This pinned Group is unavailable or no longer one stack*. This is the path the acceptance does not take.
- **Pin ordering neutralised** (`spaces.reconcile` returns at once, in a variant generation the guest switched to and back from with `switch-to-configuration test`): check 7 fails, with the new window left between Mail and the Group (`[mail], [new], [studio, notes], …`). Checks 1 to 6 and 8 passed there, because without the swap the saved order is the pin order. The swapped log out added since makes check 3 depend on the reordering too; that variant was not run again.

A NEMESIS review of the first version led to the swap, absolute columns in check 3, check 7 placing the new window itself, a put-back that cannot restore an old backup twice or close the user's windows, and the lock held across phases.

**Found and fixed (2026-11-26): pins reordered since the save paused recovery when a refresh came first.** With the pins in another order than the saved session, recovery confirmed the order only if it looked before the next refresh put the pins in their new order. A refresh between the Group's join and that check made it report that the order needs manual recovery, and pause, though the windows were already where the refresh puts them. The swapped log out passed three times on 2026-11-25 and never hit it. Recovery without a Group to rebuild was worse: it did not allow for pin ordering at all, so a refresh during its launch waits paused it. Recovery now compares the live row and the saved row as the next refresh leaves both: this display's pinned spaces first, in pin order, then the other windows, which must still be in their saved order (`restore.order_after_pins`, used by all three order checks). `tests/test_restore.py` drives both cases with a refresh before and after the join, and windows out of their saved order still report. A pinned app that appears between the first focus and the move, with the pins reordered, is covered too. Each test fails with the old checks put back, at each place, and the two display tests fail with every display's pins counted.

**Found while writing the test:**
- Keys typed through Niri's virtual keyboard (`wtype -M logo -k 1`) never reach Niri's bindings, so check 6 runs the command the installed configuration binds to the key (above).
- `niri msg action quit` fails with an empty reply: Niri exits before it answers.
- Once, Nautilus's D-Bus activation did nothing: `gio launch` succeeded, a minute after the previous Nautilus had exited, and no window came. A second launch worked. The test's own launches try again. After a restart, recovery's own launch must work, or check 2 fails.
- Screenshots taken right after a focus change showed the previous space: Niri scrolls its view in an animation. The test now focuses the first column, waits for the shell to show it, takes Niri's overview, and puts focus back.

Not covered: the variants above as committed scripts, pins on other displays after a restart, the shortcut typed on a real keyboard, apps that take longer than recovery's 15 s or open several windows, a side-by-side Group after a real restart, a log out with no other session open (which stops the user manager too), and real hardware.

### F-007 acceptance: work survives Desk and Overview (2026-11-26, passed 2026-11-26)

The spec's line is "App windows survive reveal/return; focus, IDs and positions preserved, even if animation initially simple". Spec §5 commits that revealing Desk is not minimising, closing, suspending or reorganising; §5.2's transition grammar is a hypothesis. F-007 passes when every check below holds for every route and state below, in the guest, on the installed shell built from the change's tree.

**Three surfaces show the same work:** Flow's Desk, Flow's Overview (this display's spaces in a row) and Niri's own overview (the live windows, zoomed out), which Flow keeps in the Spaces switcher and on the touchpad.

**Routes.** Each case is one way in and one way out:

| Surface | In | Out, unchanged | Out, to a chosen space |
|---|---|---|---|
| Desk | Super+H; the Island's *floe.*; Super+O or Up or the home indicator from Overview; the Platform API's ShowDesk | Super+H; Escape; *floe.*; Desk's home indicator; *Return to work* | a pin's card; Super+number; *Spaces*, then a space |
| Flow's Overview | Super+O; a tap or a swipe up on the home indicator; Desk's *Overview*; ShowOverview | Escape; Enter or *Open selected* on the space it opened on; a wheel notch, then Escape | Left/Right, Home or End, then Enter; a click on another card, then on it again |
| Niri's overview | a four-finger swipe up on the touchpad; the switcher's *Live overview* | the swipe down; Escape | — |

Keys are pressed on a real keyboard (a uinput device that Niri reads through libinput, as it reads a laptop's own), so they reach Niri's own bindings, which run the installed configuration's commands. Earlier smokes ran those commands themselves, because keys sent through Niri's virtual keyboard never reach its bindings. The touchpad is a uinput touchpad of the same kind, so the four-finger swipe goes through libinput's gesture recogniser to Niri's own gesture. The pointer is `tests/pointer.py`'s, aimed at the shell's own items.

**States**, each with the routes it needs:
1. **One display, the full row:** pin 1 (one app, half the screen wide), pin 2 (a stacked Group of two apps, half), a side-by-side Group of two apps, an unpinned app three quarters wide, and an app on the workspace below. Focus on the side-by-side Group's second app, so the view starts away from the row's start. Every route above.
2. **A Layer open and focused** over the unpinned app.
3. **Focus on the workspace below**, where Desk and Overview show that workspace's one space.
4. **Two displays**, the second connected through sysfs, each with its own windows, pin and focus. Desk and Flow's Overview from each display, and Niri's overview over both.
5. **A window opens while Desk is shown, and one closes.**
6. **A toggle while a transition runs:** Super+H again during Desk's 220 ms rise; Super+O again while Overview is still taking its snapshot; a four-finger swipe down during Niri's opening. Several in a row.
7. **Reduce motion on.**

**Checks**, after each return:
1. **Windows.** Every test window is open with the same Niri ID, workspace, output, column, row, size, floating state and floating place. The focused output, the focused window, each output's active workspace and each workspace's active window are the same, except where the route chose a space: then focus is on that space's window, and only that changed.
2. **Scroll position.** A settled screenshot of each output is the same, pixel for pixel, as before the reveal, between the shell's two 44 px bands: the Island's tab above (its clock moves) and the home and work indicators' band below. (Written first as "below the Island's tab"; the band below was left out after the first run, see *Found while writing the test*.) Where the route chose a space, it is the same as focusing that window directly from the same start. Niri reports no view offset; the screen is where it shows.
3. **Flow's state.** `spaces.json` and `groups.json` keep their bytes, and the shell's `spaces_view` is the same (but for which space is active, where the route chose one); `spaces_error` is empty.
4. **Pins.** Super+1 and Super+2, pressed on the keyboard, reach pin 1 and pin 2's last focused member; on the second display, Super+Alt with its display digit and 1 reaches its pin.
5. **Nothing left open.** No shell surface is open, Niri's overview is closed, and Niri's layer surfaces are the ones there were before (no Desk or Overview surface left mapped, nowhere a keyboard grab).
6. **While shown,** windows have not moved either (check 1 without focus, read during the reveal).
7. **The real state** (`~/.local/state/flow`, settings, appearance, recovery markers, Niri's include links) is the same, byte for byte, after the run, and `flow-shell` runs.

For state 5 the reference is Niri without Flow: the window that opens or closes while Desk is shown must leave the row, focus and screen as the same open or close does with Desk closed. Desk stays open meanwhile and keeps the keyboard.

**Visual transition, in checkable terms:**
- **It finishes.** Within 1 s of the request the screen stops changing (two screenshots 0.15 s apart are the same) and shows the surface whole: Desk's content at full opacity and in place (`desk_motion`), Overview open, Niri's overview open.
- **Nothing is left half drawn.** Check 2 and check 5: the work view after a return is the work view before it.
- **A toggle mid-transition counts.** In state 6 each toggle is taken: the surface ends as the number of toggles says, its layer surface is mapped or gone accordingly, and the screen is the work view again. None is ignored or retried.
- **Reduce motion is respected.** Screenshots taken as fast as `grim` allows from the request on: with Reduce motion, every frame showing the surface is its final frame, for Desk and for Niri's overview; with it off, at least one is not (so the sampler can see motion at all).

**What the guest cannot show, and why F-007 does not need it.** *Physical touch* is F-016's (spec phase 3 and §17's tablet row). Flow binds no touch gesture of its own: the home indicator's tap and swipe up are a pointer's, checked here with the pointer, and a finger on it is F-016's. Spec §5.2's touch grammar (swipe up and hold, swipe down to return) is a hypothesis, and F-007's test does not name it. *A real touchpad's* noise, palm rejection and acceleration: the uinput touchpad moves four fingers in step. *Spatial transitions of real app textures* (§2: "may require upstream Niri changes"): the spec's test allows "animation initially simple", and §5.2 asks early builds for simple transitions or Niri's own overview. *Real hardware* and an accelerated renderer.

**How it runs.** `tests/niri_desk_overview_smoke.py`, by `tests/run_desk_overview_smoke.sh` in the guest under the screen lock. The runner stops the installed shell. The smoke then runs `quickshell -p /etc/flow/shell.qml` itself, the installed shell's file, so Niri's bindings reach it. It uses isolated state and a configuration of its own (recovery off), and the real runtime folder, where Niri's bindings look for it. It sets up the row on an empty workspace with disposable Foot windows (`flow-f007-<token>-*`), and the setup itself goes through the installed `flow-spaces`. The smoke makes a uinput keyboard and touchpad through `tests/uinput.py` (as root, `sudo -n`) and removes them at the end. It switches Virtual-2 on and off itself. Afterwards the runner starts the installed shell again and compares the real state, settings, appearance, recovery markers and Niri's include links with what they were before. `--part` runs one part.

**Found while writing the test:**
- **Real keys reach Niri's bindings.** Keys pressed on a uinput keyboard reach Niri's bindings, unlike `wtype`'s (F-003), so Super+H, Super+O, Super+Tab and Super+number were pressed for real. In the guest, Super+H opened Desk 0.44 s after the key.
- **The touchpad works the same way.** A uinput touchpad's four-finger swipe up opens Niri's overview, and down closes it; Escape closes it too.
- **The earlier "ignored toggle" is not real for Desk.** One earlier smoke asks Desk again when "a toggle while Desk is still moving is not always taken" (`niri_search_installed_smoke.py`'s `set_desk`). On the installed shell before this change, 21 pairs of Super+H presses 0 to 240 ms apart each left Desk closed. The new smoke has the shell count each toggle that comes during Desk's rise (`desk_motion`'s `toggled_mid_rise`); all three it sent were counted, and each closed Desk. Whatever that smoke saw came from elsewhere, probably search's own Desk changes just before. Its retry is left as it is.
- **The baseline must wait for the shell.** A screenshot taken 0.3 s after a focus change can show the shell's previous work indicator: the shell refreshes after Niri's event. Each baseline waits until the shell shows the focused window's space, or its Layer, as active and its view has held still for 0.6 s.
- **Qt's glyphs vary from one showing to the next.** The work indicator's "03 / 04" came back once with subpixel antialiasing where it had been grayscale, the same text in the same place. Screenshots are therefore compared between the shell's 44 px bands; the shell's own surfaces are held to Niri's layer list and the shell's state instead.
- **Super+1 from another workspace of the same display fails, Desk or not.** It answers *This pinned app is unavailable or ambiguous* and opens Desk. Flow keeps a display's spaces on one workspace, and pins are reached from there; that is F-004's (a follow-up). The smoke checks the pins from the row's workspace in that part, and records the control.
- **Overview's opening is too short to hit by hand.** Overview opens after one snapshot, about 25 ms of `grim` at 1280 × 800. No second Super+O, even sent together with the first, came while it was still opening. The test gives the shell a `grim` that is 0.5 s late while a flag file exists, as a slow capture on a large display would be.

**Found and fixed:**
1. **Home, End and a click on another card did nothing in Overview.** Each assigned to `overviewIndex`, a read-only property, which QML refuses at run time; the selection is a space, set through `selectOverview`. They now call it. `tests/test_overview_navigation.py` checks that no handler assigns to any read-only property of the shell, and fails on the old code. In the guest: *Super+O, then Home and Enter* and *a click on the next card and a click to open it*.
2. **Super+O again while Overview was still opening was lost.** `toggleSpacesOverview` returned while Overview was pending, so the second press of a quick Super+O Super+O did nothing and Overview stayed open. Again is again, whenever it comes: it now goes on to Desk, as it does once Overview is open.
3. **Reduce motion did not reach Niri.** Desk's rise followed the setting, but Niri's overview zoom, column scrolling and window animations did not. The installed shell now points a second include, `~/.config/flow/niri-motion.kdl`, at `niri-still.kdl` (`animations { off }`) or `niri-moving.kdl` (nothing), at its start and when the switch changes. It does this through `flow-niri-appearance`, as it already did for the appearance. `tests/test_compositor_appearance.py` runs the script with each setting and checks the include's order.
4. **The work view lost its bands before Desk was drawn, and showed between Overview and Desk.** With Reduce motion, between the work view and Desk's first frame the guest showed five frames, about 110 ms, of the work without its Island and work indicator. They hid as soon as Desk was asked for, while Desk was still building its first frame. They now stay until Desk's or Overview's window has swapped its first frame (`deskDrawn`, `overviewDrawn`, one condition `workCovered`). Desk and Overview are mapped above them, so nothing shows through. The app-menu trigger on the Island's row does the same. A NEMESIS review found the same gap between Overview and Desk: the one going was unmapped before the one coming had drawn, so the work showed between them. Now the outgoing one stays mapped (`overviewHeld`, `deskHeld`) until the incoming one has drawn, or for 0.6 s from the latest hold at most. The hold is taken where the change is made, in `toggleDesk` from Overview and in `openSpacesOverview` from Desk, so every route between them holds: Super+O again, Super+H, Up, the home indicator, *Your desk*, Desk's *Overview*, search's *Overview* and the IPC. (A first version held in two callers only; a second review found Super+H from Overview, search and the IPC still showed the work. A commit that counted Overview as drawn only once every card was pictured was reverted: Overview maps above a held Desk, so it could not hide anything, and it widened the bands' window. The frames that had prompted it were Desk with its *Overview* button under the pointer.)
5. **The Island and indicators moved to the other display.** A layer surface without a screen maps wherever the compositor's focus is. After Desk opened on Virtual-2 and closed, the Island and indicators that had been on Virtual-1 came back on Virtual-2. The refresh now names the focused display's connector (`display.output`). The work view's bands and the app-menu trigger are put on that screen, so they follow the display the work indicator already describes: after focus moves to the other display, the Island moves there with the next refresh. That comes 0.15 s after the last event, or up to 0.5 s after the previous refresh began if one was just made. Before, it stayed wherever it had last mapped. An unfocused display has no Island, as before. Snapshots for Overview come from the Island's screen, so now from the focused display. A first version bound Desk and Overview to that screen too. The NEMESIS review showed that Super+H pressed before that refresh would open Desk on the display just left. Desk and Overview now keep no screen of their own and map where Niri's focus is as they open. `tests/test_display_pins.py` checks the refresh's half by running it. `tests/test_overview_navigation.py` checks the shell's half in the source only: CI has no QML runner, and the guest smoke is where it runs.

**What each check catches.** Each fix was switched off in a variant generation, its symbols kept, and the parts that check it were run on it.

*Variant A* (`j8bgkr4k…`), the first five fixes:
- **Home assigning `overviewIndex` again:** *Super+O, then Home and Enter* fails, with focus still on the space Overview opened on. End and the card click stop the part earlier; the CI check fails on each of the three.
- **Super+O while pending counted and ignored:** *Desk after Super+O twice 0.1 s apart* times out with Overview open.
- **`niri-motion.kdl` always pointing at `niri-moving.kdl`:** with Reduce motion, 19 of Niri's overview frames were caught midway.
- **The bands hiding on `deskOpen` again:** with Reduce motion, 5 of Desk's frames were caught midway. In them, the work had lost its work indicator and Desk was not yet drawn.
- **No `screen:` on the bands:** *Virtual-2: Super+H, then Escape* fails. Niri's layer surfaces moved from Virtual-1 to Virtual-2, and Virtual-1's screen differs in 2124 pixels.

*Variant B* (`bl5k168h…`, from 23aca2e), the review's fixes:
- **No holds between Overview and Desk:** the work showed between them in 6 frames (motion on) and 5 (Reduce motion), and the part fails.

*Variant C* (`kh23mwjk…`, from 5c5f754), the holds where the change is made: without the hold in `toggleDesk` and in `openSpacesOverview`, the work showed between Overview and Desk in 6 frames (motion on) and 10 (Reduce motion), Super+H from Overview among them, and the part fails.
- **Desk and Overview bound to the refresh's screen again:** the race case still passed. A real Super+H takes about 0.4 s to open Desk, and the refresh after a focus change usually lands within 0.15 to 0.2 s, so this case does not reach a late refresh through keys. It only checks that Desk opens on the display focus moved to. The fix stands on its reason, not on this check: Niri's focus at the moment Desk maps is never late, the refresh's screen can be.

**Results on the installed code (2026-11-26).** The guest ran `z3rgf5cz…`, built from 5c5f754, the last commit to change code; later commits change only the test and the docs. The tree includes `main` as of F-012's merge. It was installed and run in one hold of the screen lock, with every switch logged in `/etc/floe-test/installs.log`. `tests/run_desk_overview_smoke.sh` (the smoke as of b14cd73) passed every part in one run, exit 0, 54 checks, with a uinput keyboard, pointer and touchpad, and the second display switched on through sysfs. The real state, settings, appearance, recovery markers and Niri's include links were the same before and after the installed shell started again, and `flow-shell` ran. Earlier builds passed too: `f864ijgk…` (8d8fc8c) before the first review, twice, 51 checks; `q2vpq78j…` (23aca2e) and the tree merged with `main` (`6mkkx88b…`, f7990e1) after it, 54 checks each.

Over the routes and states in the table above:
- **Desk:** 9 routes.
- **Flow's Overview:** 9 routes, and 5 chains through Desk.
- **Niri's overview:** 3 routes.
- **With a Layer focused:** 3 cases.
- **On the workspace below:** 3 cases.
- **Two displays:** 7 cases, Desk and Overview from each display, each shown on the focused display. After each, Super+Alt+1 then 1 reached the second display's pin. Super+H pressed the moment focus crossed to the other display, without waiting for the shell, opened Desk there, both ways, three times. This does not reach a late refresh (see *What each check catches*).
- **A window opening, and the focused one closing, under Desk:** the same as without Desk.
- **Toggles mid-transition:** three Super+H during the rise, counted there by the shell; three and five quick presses; three second Super+O while Overview was opening; Niri's overview interrupted twice, the quick swipe shown to have opened it.
- **Every case:** settled within 1 s of the key, click or call, with Desk whole (opacity 1, in place), no `spaces_error`, and the shell's `spaces_view` the same, which space is active aside where the route chose one.
- **Reduce motion:** no frame midway for Desk (62 screenshots) or Niri's overview (34). With it off, 19 of 56 and 8 of 36 were caught midway.
- **Between Overview and Desk:** the work never showed, either way: from Overview by Super+O and by Super+H, and from Desk by its *Overview*. From Overview to Desk with Reduce motion, every frame was Overview's or Desk's settled one. From Desk to Overview, the frames between that were saved and looked at were Desk with its *Overview* button under the pointer that clicked it; that is seen, not checked.
- **The return by Escape:** 3 of 60 screenshots (motion on) and 4 of 57 (Reduce motion), about 70 to 90 ms, showed the work without its whole work indicator before the bands were back.

**Intermittent, seen while testing:**
- Niri's overview with Reduce motion had one frame midway in 2 of 7 runs. It was not caught to look at, and the passing run had none.
- The switcher once lost a click on a row it was rebuilding as it opened, in 1 of 5 runs. The test now clicks once the row has held still; a person clicking within the first 0.3 s could lose a click the same way.

Screenshots: [2026-11-26-f007-desk-overview](screenshots/2026-11-26-f007-desk-overview).

**Not covered:**
- **Touch and touchpad hardware:** physical touch (F-016), a real touchpad's noise and palm handling, and the spec's touch grammar (a hypothesis).
- **Displays:** only the display the user is on is shown. Overview's snapshots of the second display, and a second display unplugged while Desk is shown (F-011), are not covered.
- **Apps and transitions:** apps that draw their own content differently while unfocused; spatial transitions of real app textures; real hardware.
- **Super+1 from another workspace of the same display** (F-004).
- **Overview's row right after focus crosses displays.** Overview maps on the focused display, but its row comes from the shell's last refresh. Super+O pressed before the refresh after a cross-display focus change could show the other display's spaces until it lands. Not reached in the guest, and not changed here.
- **The Settings switch.** The smoke sets Reduce motion in the shell's settings file and starts the shell again. It does not flip the switch in Settings. That the switch calls `flow-niri-appearance` is checked in the source only.
- **The shell's bands coming back on a return.** On a return to work, the Island and indicators map again as Desk or Overview unmaps, and can come up a frame or two after the work view. Nothing holds Desk for them: a surface mapped later is above it, so the bands would show over Desk for a moment instead.

### F-012 acceptance: portals in representative apps (2026-11-26)

The spec's line is "File chooser, screenshots, screenshare, clipboard and drag/drop work in representative apps". F-012 passes when every check below holds in the guest on the installed code built from the change's tree, with the installed shell running as a user has it. Each dialog is answered where its backend draws the button, with the pointer (`tests/pointer.py`), or by keyboard (wtype) where noted.

**Apps, and why each.**
- **PortalProbe** (`tests/flatpak/portal_probe.py`). Portals exist for sandboxed apps, so a Flatpak asks for files and screenshots. It is built on the freedesktop runtime with no `--filesystem`, `--socket` or `--talk-name`, so what it reaches beyond the portals is what they grant. It is a probe, not a real Flatpak, so that it can also try to read what it must not.
- **Firefox** (GTK 3, Wayland). The browser of the Figma and video-call days (F-014): it shares the screen through `getDisplayMedia`, uploads through the portal (as Firefox from Flathub asks; here forced with `widget.use-xdg-desktop-portal.file-picker`), takes drops, and copies and pastes. With `MOZ_ENABLE_WAYLAND=0` it is also a real **XWayland** app.
- **GIMP 3** (3.2.6). Its screenshot plug-in, what *File > Create > Screenshot* runs, always asks the portal with `interactive: true`. Here it runs as a batch call with its last values; GIMP refuses the non-interactive run mode when the portal is its backend, before asking.
- **Files** (Nautilus, GTK 4), which is also the GNOME backend's chooser.
- **Kate** and **KolourPaint** (Qt 6, KDE).
- **xterm**, a native X11 app.

Flow runs xwayland-satellite, so X11 apps are in scope. Each app saves, writes or reports what it received, and the test reads that, not the app's window.

**Backends Flow intends** (ADR-0005, amended 2026-11-26):

| Interface | Backend |
|---|---|
| FileChooser, ScreenCast | GNOME (`xdg-desktop-portal-gnome` 51; Nautilus's chooser; Niri's Mutter ScreenCast API) |
| Screenshot | Flow's own (`session/screenshot_portal.py`) |
| Access, Notification | GTK |
| Secret | GNOME Keyring |

`xdg-desktop-portal` 1.22.1 reads this from `/etc/xdg/xdg-desktop-portal/niri-portals.conf` (`XDG_CURRENT_DESKTOP=niri`). PipeWire comes from NixOS's `graphical-desktop` module; the module check asserts it, with WirePlumber and this routing.

**Flow's Screenshot backend.** GNOME's backend answers every interactive screenshot by calling `org.gnome.Shell.Screenshot.InteractiveScreenshot`, which Niri 26.04 does not implement, so GIMP's screenshot and every other interactive request failed. ADR-0005 lists the apps that send it and why no existing backend fits.

Flow's asks through GTK's Access dialog (*Take a Screenshot?*, naming the app as the broker passes it). It asks for every interactive request, and for any other the broker did not check: the broker skips its own check while it has not read the backend's version, for instance after the backend left the bus. So only `permission_store_checked` lets a request through without a dialog.

It captures with grim, the whole layout and every display, once the dialog has had 600 ms to leave the screen. The file is new, created by the backend under `~/Pictures/Screenshots`, mode 0600, never an existing file. Niri's own D-Bus `Screenshot` was dropped: it refuses more than one display, never replies without its folder, and writes wherever `screenshot-path` says.

Cancelling or closing the dialog answers 1 and captures nothing. A Close from the broker closes the dialog and captures nothing, even during the 600 ms. An exception in any step answers 2. The dialog waits as long as the user takes. PickColor goes to Niri's picker; a cancelled pick answers 1.

Area and window choices are not offered (follow-up below). The backend retires once Niri implements `InteractiveScreenshot` ([niri#1983](https://github.com/niri-wm/niri/issues/1983); groundwork in [niri#4820](https://github.com/niri-wm/niri/pull/4820)). `tests/test_screenshot_portal.py` covers each of these paths on a fake bus, and each test fails when the behaviour it names is neutralised.

**Checks** (`tests/niri_portals_smoke.py`, run by `tests/run_portals_smoke.sh`):
1. **File chooser, from the sandbox, by keyboard** (`chooser`).
   - Escape answers 1, with no file.
   - Home and Return open the folder's first file. PortalProbe gets one document-portal path (`/run/user/1000/doc/<id>/chosen.txt`); it can read and write it, and the write reaches the real file. It cannot read the file beside it (through the document folder or that file's own path), the original path, or anything of the home folder beyond its own data.
   - Return saves under the suggested name: the probe's writes land in the folder the user chose, and nothing else appears there.
   - Firefox's upload button opens the chooser floating over Firefox (a Layer), and the chosen file reaches the page with its content.
2. **File chooser by pointer** (`chooser-pointer`). The same, clicking Nautilus's close button, the file, Open and Save where Nautilus draws them.
3. **Screenshots, with consent** (`screenshot`).
   - PortalProbe's request opens the Access dialog, naming the app. Deny answers 2, makes no file, and is remembered: the next request is refused without asking.
   - With that cleared, Allow gives the sandbox a file it can read: the output's size, showing the live screen. A window of a colour chosen for this run covers the screen, and 95% of a grid of points away from the island, the indicators and the closing dialog show that colour.
   - An interactive request asks through Flow's backend, and the dialog was told the app's ID. Cancel, or closing the dialog, answers 1 and captures nothing. Take Screenshot gives the live screen with the dialog gone from it: 95% of the grid, now including where the dialog was.
   - The file is mode 0600, under a home folder closed to other users. PickColor answers the colour under a click.
   - With the backend stopped (off the bus) and PortalProbe's stored answer set to "no", a request that is not interactive is refused by the broker or asked about by the backend's dialog, and Cancel captures nothing. No file appears either way.
4. **GIMP's screenshot** (`screenshot-gimp`). Cancel gives GIMP no image and leaves no file. Take Screenshot, clicked after 30 s, longer than D-Bus's default call timeout, gives GIMP the live screen.
5. **Screen sharing** (`screencast`).
   - Firefox's page asks. Cancelling the portal's dialog refuses it (`NotAllowedError`) and leaves no cast.
   - Sharing gives the page a stream at the screen's size, Niri lists one PipeWire cast of the output, and PipeWire has its node. A frame from it matches a grim screenshot at 90% of a grid of points, and shows the page's colour for this run.
   - The share ends, and Niri lists no cast, when the page stops its track. It also ends when it is stopped outside the app with Niri's `stop-cast` (what a key binding or a Flow control would run), and then the page's track ends.
6. **Drag and drop** (`dnd-file`, `dnd-text`). A file dragged from Files onto Firefox's page arrives with its name and content. Text selected in Kate and dragged onto the page arrives as `text/plain`.
7. **Clipboard, text** (`clipboard-text`). Copied by Firefox's page, then pasted and saved in Kate. Copied in Kate, then pasted (middle click) in xterm. Copied in xterm (double click), then read by the page. Each holds what was copied.
8. **Clipboard, image** (`clipboard-image`). Copied in KolourPaint, pasted into Firefox's page (a 120×90 PNG of its colour). Copied by the page, then pasted and saved in KolourPaint, and read by Firefox on X11. Copied by Firefox on X11, then read by the Wayland page. Each image has the colour its copy had.
9. **The intended backends answered** (`backends`). A D-Bus monitor of the broker's own calls to `org.freedesktop.impl.portal.*` saw each interface above reach the backend in the table and no other. PipeWire, WirePlumber and the broker run.
10. **An app's edges take clicks** (`edges`). A full-window Firefox page (kiosk) has buttons along its top and bottom edges, left, middle and right, and each must take a click, with no rest before it. This is the acceptance test for the shell's overlap fix, below.

**Test-tool limits, not Flow's.** In the guest, wtype cannot type into X11 windows: xwayland-satellite does not take its virtual keymap. So X11 apps are driven by the pointer only: a middle click pastes, a double click copies, page buttons copy and read (Firefox's `dom.events.testing.asyncClipboard` lets a page read the clipboard without its Paste popup). GTK's own text widgets dropped wtype's chords: GNOME Text Editor (GTK 4) and Mousepad (GTK 3) ignored Ctrl+A and Ctrl+C in every form tried, though named keys reach them. So the GTK side of the text clipboard is Firefox's page. After an X11 window has had focus, wtype's chords also reach Wayland apps wrong, so keys come first in each check. Each check ends the apps and closes the windows it opened before the next one starts. The clipboard checks run before the drag checks: run after `dnd-text`, `clipboard-text` found Kate on its welcome page instead of the file it had just opened, every time, though the apps and windows were ended in between, each Kate had folders of its own and the dragged file was read-only. The cause is not known; each check passes alone and in this order. Kate under `QT_QPA_PLATFORM=xcb` draws black in the VM. GStreamer's `pipewiresrc` could not take Niri's DMA-BUF buffers here (BGRx, implicit modifier only; Firefox can), so the frames come from Firefox. Firefox's own permission doorhanger is off (`media.navigator.permission.disabled`): the portal's dialog is the consent F-012 tests.

**The user's state.** The test's windows open on an empty workspace of their own, and a failed check's windows are closed before the next. Everything else it changes is put back however it ends:
- PortalProbe and its documents;
- the permission store's screenshot entries;
- new screenshots;
- GTK's file-chooser and Nautilus's dconf keys;
- `recently-used.xbel`;
- Flow's saved session and recovery markers. The installed shell's automatic save would replace them with the test's windows, so the shell is stopped while they are put back.

Firefox, Kate, KolourPaint and GIMP run with configuration folders of their own. The clipboard is left holding the test's last copy.

**Overlap: the shell over apps' edges (found here, fixed by ADR-0014).** The island (top middle), the home indicator (bottom middle) and the work indicator (bottom right) sat over every window and took its clicks: Nautilus's Open and Save, at the chooser's bottom right, could not be clicked, and over Firefox's floating upload dialog a click on Open would hit the work indicator's *Close*. A band reserved for the indicators, and then indicators that fade and let clicks through (a click within 2 to 208 ms of the pointer's arrival was still lost), were tried and left. The fix is resting chrome by device (ADR-0014): on a plain screen nothing of the shell rests over an app. A 1 px strip along the top edge, Super+B and an optional clock pill open the Island; the work indicator shows only while moving between spaces and takes no clicks; the home line shows only with a touch device; a notification's banner takes no clicks. On a notched MacBook in Asahi's full-panel mode the band beside the camera is the shell's, as an exclusive zone. `edges` and `chooser-pointer` pass, so nothing is expected to fail any more. GTK's chooser, with its buttons in the header bar, was tried as a way around it and not kept (ADR-0005).

**Resting chrome by device (2026-11-27).** `tests/niri_device_island_smoke.py` (run by `tests/run_device_island_smoke.sh`) checks it on a development shell started from the installed `/etc/flow/shell.qml`, with its own state and a configuration that has never set the Island's keys, the installed service stopped, and keys pressed on a uinput keyboard so they go through Niri's bindings. Its 12 checks:
- `rest`: over a full-window page, nothing of the shell shows: no Island, clock pill, work indicator, home line or banner. The only shell layer surface over the work view is the 1 px edge strip.
- `row`: clicks on rows 1, 2 and 3 at the left, middle and right reach the page's top buttons. A press on row 0, pressed and left in one gesture, opens the Island and reaches nothing.
- `edge`: rests of 60 and 120 ms against the top edge open nothing. A longer one opens the Island no sooner than its 150 ms rest, it stays open while the pointer rests on row 0, on row 3 (above its card) and on its Apps, Overview and Desk buttons, and it closes once the pointer has left. Pushed at the far left, it stays open for a 1 s glide across to its card, and closes if the pointer goes down to the page instead. Push to the Island's first frame, median 214 ms (191 to 279). Until 2026-12-05 it closed 500 ms after the pointer reached any of its buttons (Apps, Overview, Desk and the rest), so a user who opened it from the edge could not click one. The leave timer read only the hover handler on the surface behind the card, and the buttons take the hover from it. The card's own handler, their ancestor, now counts too. Also since then, the pointer has 1.5 s rather than 500 ms to first reach the Island: pushed at the edge far to one side, the way across to the centred card is off the strip and off the Island's surface. Once it has been on the Island, leaving closes it after 500 ms as before.
- `work` also checks that after its Overview and Desk clicks, which hide the Island under the pointer, an Island pushed open far from its card still closes once the pointer leaves (no hover left over from the hidden window).
- `shortcut`: Super+B opens it and Escape closes it; opened again, a click beside it closes it. Key press to first frame, median 137 ms (84 to 212).
- `work`: the opened Island's *Overview* and *Desk* open Overview and Desk. There is no hot corner.
- `pill`: off by default. *Main screen* shows it on the controller's main display only (`flow-spaces refresh`, display 0) with Virtual-2 on and off, on Virtual-2 once it is made Main (the controller's `make-main`, on the shell's own state), and on Virtual-1 while that Main is away. *All screens* shows it on both, and unplugging Virtual-2 takes its pill away. Virtual-1 is never unplugged: in the guest, plugged back with `on` through sysfs it loses its EDID, and so its identity, until the host sends a display change (a first version of this check did, and changed the real `spaces.json`; it was put back after a reboot).
- `displays`: with Virtual-2 on, Super+B's Island closes on a click on Virtual-2; the Island from Virtual-2's edge opens the notifications panel there; Super+B's Island on Virtual-2 is closed (not only hidden) when Virtual-2 is unplugged.
- `moving`: the work indicator shows while moving between spaces (Super+Right, Super+Left), a click on it reaches the page's button beneath, and it goes.
- `home`: no home line without a touch device; a uinput touchscreen plugged in shows it, unplugged hides it.
- `banner`: a click on a notification's banner reaches the page's button beneath it.
- `critical`: a critical banner stays past 7 s, and goes for good once the Island opens.
- `band`: a simulated 13-inch Air (the `notchPanel` override, a 1280×832 custom mode): a 32 px band, a tiled window at 1280×800 below it, no edge strip on that screen. A fullscreen window is 1280×832 and covers the band, which is left that way (ADR-0014). Then the Air's own 2560×1664 as a custom mode, matched without the override: a 32 px band at scale 2 and a 40 px one at 1.6.

Each behaviour neutralised in turn in a copy of `shell.qml`, keeping its symbols, failed its check (27 copies, run against the smoke on the branch's install): the strip 3 px tall (`row`); the rest's open removed, the rest at 1 ms, the close on leaving removed, only the card counting as under the pointer (`edge`); the press's open removed (`row`); the Island resting on screen (`rest`); Escape (both its key handler and its window shortcut), and the catcher beside the card (`shortcut`); the Island's *Overview* and *Desk* doing nothing (`work`); the pill on by default, *Main screen* showing it everywhere, the main display taken as the last one, and no fallback while Main is away (`pill`); no catcher on the other displays, panels on the focused display instead of the Island's, and the Island left open when its display goes (`displays`); no moving signal, the indicator resting on screen, and the indicator taking clicks (`moving`, `rest`); the home line without the touch condition (`rest`, `home`); the banner without its empty input region (`banner`); a critical banner counting down, and the banner kept when the Island opens (`critical`); the band without its exclusive zone, and the panel table never matching (`band`). Super+B itself needs an install, since Niri's binding calls the installed file: with the Island's IPC call made a no-op, `shortcut` failed. The pill leaving an unplugged display comes from Quickshell's `Variants`, whose delegate goes with its screen; there is no part of Flow's to switch off for it. On the host, `tests/test_device_island.py` only pins the source (a substring check proves no behaviour); what runs there for real is the band arithmetic and the controller's physical mode, whose wiring `tests/test_move_display.py` checks with real modes (set to None, it fails).

**Results with resting chrome by device (2026-11-27).** The branch was installed in the guest and run in holds of the screen lock, every switch logged in `/etc/floe-test/installs.log`; the last was `94hl1972…`, built from 2d05b1f (later commits change only docs). On it the device-island smoke passed all 12 checks. On the earlier builds of this change, since its last change to what they cover: `tests/run_portals_smoke.sh --shots` passed all 11 checks, nothing expected to fail; `chooser-pointer` and `edges`, and the device-island smoke's `rest`, `row` and `edge`, passed at 1280×800, 1920×1080 and 1280×800 at scale 1.6 (800 px wide), on three builds in a row; Overview's surfaces, notification banners, installed search and Wi-Fi passed; the app menu passed its checks (its runner's exit after them is the known D-Bus teardown flake). Two smokes failed by timing on this change's build and on main's alike, in the same guest the same day (main installed, its own tests): the Desk and Overview smoke (a screen settling in 1.1 to 4.6 s on this change and 2.5 s on main, not 1 s; on this change also, with Reduce motion, frames between Overview and Desk), and the performance smoke's timings (Desk's fresh answer, Overview's first frame, search rows; later, Overview's shell CPU, 5.9 % against 5 %, on main as on this change).

**The focus walk and the search smoke, run again (2026-11-27, evening).** The focus walk was not flaky. On this change it failed at the same step in all six runs that reached it. Two other runs failed before that step on a focus ring (on *floe.* and on *Files*), both before the guest's UTM window was resized; not in the three runs since. Three failed earlier still, on faults since fixed (the opened Island not yet laid out, the clock pill's buttons missing from AT-SPI). The step: in Desk with Settings open, Tab from *Return to work* went to *floe.*, where the walk expected Search. Main's focus walk passed. The focus-ring failure recorded for main above has no log behind it in the guest: main's one failing focus walk there was its runner missing `NIRI_SOCKET`. Opening Settings scrolls the application-menu switch into view, and the clock pill's row above it scrolls Desk 146 px further than on main. Search then sat at y = 9, with only rows 56 to 68 showing below the Island. The walk read each control's whole rectangle with the window's, which put Search in the Island's row, left of *floe.*. Qt's Tab order does not depend on the scroll, so the walk's expected order must not either. The shell's `controls()` now gives each control's scrolling views, outermost first, and the walk reads each view's controls as one block in the view's place, as it reads a card's. `tests/test_focus_walk_helpers.py` checks that order (`cycle_of`, which the walk uses) for Desk scrolled, a row straddling a view's edge at nine scroll positions, a card scrolled up behind a panel's header, a view nested in a scrolled view, and a row of cards scrolled sideways between arrows. Each fails without its rule: views ignored, views not read in their place, or the chain not read outermost first. That the shell gives `views` and the walk uses `cycle_of` is checked only in the guest, and there nothing tells outermost-first from innermost-first, since the switcher's row of cards comes last in its view. With `views` neutralised the walk fails at Desk; with it, the walk passed twice on a development shell of this change, and once on its installed build (`73ifyj16…`, from 79bb094), with installed search and the search smoke 3 times out of 3. A card holding a scrolling view would be read as two blocks; none does today. An earlier version of the fix, reading the part of each control inside its view, passed once on this change's installed build (`dpyiahzw…`, from 0d0ad2b), with installed search 4 times out of 4 (also 4 out of 4 on main) and the search smoke 3 times out of 3. A NEMESIS review showed that version still depended on the scroll where controls of different heights share a row at a view's edge. Installed search had failed once before, on its own retry for a Desk still closing from the search before it. The search smoke's lost keys stopped after the guest's UTM window was resized. Since then the search smoke passed 28 times out of 28 on this change and 16 out of 16 on main. Of those, 4 of each ran with three of the guest's four cores kept busy. A copy of each shell logging when the panel took the keyboard took it 100 to 300 ms after opening, on main and this change alike, in 80 tries; the smoke types at 400 ms. The logs of these runs are in the guest's scratch folder (`~/flow-di`: `smokes*`, `fw*`, `final2*`, `sprobe`, `ssmoke`, `splain`, `sload`).

**Before the resize: the search smoke lost typed keys more often with this change.** `tests/niri_search_smoke.py` failed about half its runs against this change's shell (13 of 27, the copies below included), and 1 of 7 against main's, in the same guest the same afternoon. The failures look the same on both: after search opens, the keys typed into it are lost (the rows stay those of an empty query), or Escape does not close it; keys were seen landing in the window behind. Switching off, one at a time in a copy of this change's shell, the edge strip, its unmapping while search is open, the touch probe, the new `screen:` of search and the panels, Super+B's Escape shortcut and the moving indicator each left it failing at about the same rate. The cause was not traced; the failures stopped after the guest's UTM window was resized (above). The performance smoke's focus storm (focus every 0.25 s across five spaces) read 1.07% of a core for the shell, against 0.76% for main's `shell.qml` and for this change with the moving signal switched off: the work indicator showing while moving costs about 0.3 points (limit 2.5%).

**Results on the installed code (2026-11-26).**
- **The build.** The guest ran `8sbc2v8a…`, built from commit 802381b; later commits change only tests and docs (`/etc/floe-test/installs.log` records every switch). It had xdg-desktop-portal 1.22.1, xdg-desktop-portal-gnome 51.0 and -gtk 1.15.3, Niri 26.04, Firefox 159.0.1, GIMP 3.2.6, Kate and KolourPaint 26.08.3, and grim 1.5.0.
- **The run.** The last full run of `tests/run_portals_smoke.sh --shots` passed 9 checks and exited 0. `chooser-pointer` and `edges` failed, as expected. The system path was the same before and after it.
  - **Screenshots:** the denied and allowed requests, the stored "no" with the backend off the bus (its own dialog asked; Cancel captured nothing), and the interactive Cancel, close and Take. Each file showed this run's colour at 165/165 and 220/220 points, mode 0600.
  - **GIMP:** consent, then Cancel and a Take after 30 s.
  - **Screen sharing:** 399 of 400 points of a frame matched the screen.
  - **Drags and clipboard:** both drags, the text round of Firefox, Kate and xterm, and the image round of KolourPaint, Firefox and Firefox on X11.
  - **Backends:** FileChooser and ScreenCast → gnome, Screenshot → flow, Access → gtk (Settings → gnome, gtk; Inhibit → gtk).
  - **The pointer checks:** Open, clicked at (1218, 766), came to nothing, and the page's top-middle, bottom-middle and bottom-right buttons took no click.
- **Earlier runs.**
  - **Before the fixes.** On main's build (`k3as6dw5…`) GIMP's screenshot got no dialog and answered `execution-error`, and the journal showed xdg-desktop-portal-gnome's "Unknown method 'InteractiveScreenshot'".
  - **Bugs found in the guest, and fixed:**
    - an app without a desktop entry failed the backend (PyGObject's TypeError for a NULL `GDesktopAppInfo`);
    - a user who took longer than 25 s to decide got answer 2 (D-Bus's default timeout).
  - **Bugs found by a NEMESIS review, and fixed:**
    - the backend took every request that was not interactive at once, though the broker forwards requests unchecked while it has not read the backend's version;
    - the backend registered its object only once the name was owned;
    - Niri's D-Bus `Screenshot` refuses more than one display and never replies without its folder.
- **Neutralised, each in the guest, each failing the check that names it:**
  - **Consent only for interactive requests:** with the backend stopped and PortalProbe's stored answer "no", the request came back with a screenshot (answer 0, a file in Pictures).
  - **Screenshot routed to GNOME again:** the interactive dialog never came, and GIMP answered `execution-error`.
  - **No delay after the dialog:** the screenshot showed the dialog (176/220 points).
  - **D-Bus's 25 s timeout on the dialog:** GIMP's Take, clicked after 30 s, failed.

  The last three ran on 74c930f's backend, before grim replaced Niri's `Screenshot` as the capture; the routing and both timing paths are unchanged since. The unit tests fail when consent is skipped, the Close guard or the exception guard is removed, a timeout goes back to 25 s, a cancelled pick answers 2, or the file is created world-readable or over an existing one.
- **Screenshots:** [2026-11-26-f012-portals](screenshots/2026-11-26-f012-portals).

**Follow-ups.**
- Area and window selection for interactive screenshots. Niri's own UI reports nothing on D-Bus when cancelled; it will come with Niri's `InteractiveScreenshot` (niri#4820).
- Niri's D-Bus `Screenshot` refuses more than one display and shares one result between concurrent callers: worth an issue upstream (Flow's backend uses grim instead).
- The 600 ms wait after the dialog is fixed; on a slow system the dialog could still be on the screenshot. Waiting for its window to go would be exact.
- Host apps are not identified to the portals: Flow launches apps in `run-*.scope` units, not `app-<id>-*.scope`, so the broker passes an empty app ID. Every unsandboxed app shares one screenshot permission, and Flow's dialog says "An app".
- Flow has no screen-sharing indicator or stop control. Niri's `stop-cast` works; spec §9 asks for privacy status indicators.
- A sandboxed app as a drop target (the document portal's file transfer) and window-only sharing are untested.
- Touch, keyboard-only and screen-reader use of the dialogs belong to F-016.

### Automatic recovery on by default (2026-11-26)

Automatic session recovery was off by default from its start (2026-11-14) with no reason recorded: the commit has no description and no review, and the README and milestones only call it opt-in and experimental. It is now on by default, so F-003 passes as shipped.

**The setting moved to a new key, and so turns on once for everyone.** Qt 6.12's `Settings` writes a missing key's default back on the shell's first start. A probe in the guest (a windowless Quickshell with the shell's two settings) showed it: with no file, an empty one, or one holding only `appMenuEnabled`, the file gained `autoRecovery=false`. So every install that had run the shell held a false the shell wrote, which cannot be told from one a user chose. The setting is now `sessionRecovery`, on by default, and `autoRecovery` is no longer read. Every install starts with recovery on the first time it runs this shell, **including one where the user had switched it off**; switching it off again is kept. Flow is not released, so this reaches the project's own installs. The guest's real file held `autoRecovery=false` and gained `sessionRecovery=true` when this change was installed.

`tests/niri_settings_probe.py` runs the shell's own recovery `Settings` block in a windowless Quickshell, with a config folder of its own. A file without the key starts with recovery on and gains `sessionRecovery=true`. Switched off as the Settings switch does it, recovery is still off after two restarts. No file starts with it on. It passed in the guest against the installed shell. With the default back at false, the missing-key and first-start checks fail. With a forced switch-on at start, the kept switch-off fails. `tests/test_shell_settings.py` checks the declaration statically.

**A first login with no saved session** reopens nothing: `auto-start` finds no `session.json`, marks recovery ready, and the controller's automatic save starts.

**No restore into a session already under way.** The switch that installs this change restarts the shell in the middle of a session, and the old shell, with recovery off, left no marker for it. Recovery would then have reopened any `session.json` there, from a **Save session** weeks ago, say, into the windows already open, moving them about. A NEMESIS review found it; the guest's real state had no `session.json`, so the first install showed nothing. A second review found a way there too: an upgrade while saving would pause (two terminals), which left it to be reopened at the next login. Now:
- Recovery reopens the saved session only at a Niri instance's first shell start, told by its marker. The marker is keyed on that instance (boot, socket path, inode, creation), and every shell start writes it whatever the setting: `auto-start` when recovery is on, `auto-seen` (`off`) when it is off. A shell started again finds it (`ready`, `blocked`, or `off`: switched on since, by hand), and reopens nothing into the windows already open. A first start has no marker, so the bound below applies to it too: a late one still reopens with no window open, but one past 10 minutes with a window open is taken for work under way and the session is set aside. A login's first shell asks within seconds, so this falls on a shell that failed at login and was started later, a rollback and a switch forward, or an instance whose age cannot be read (counted as under way). Since 2026-12-02, a Niri whose windows cannot be read past 10 minutes counts as work under way too: the session is set aside (*Niri's windows could not be read, so nothing was reopened into what may be open.*). Before, it counted as no window open, and recovery went on to reopen; that restore reads Niri again and pauses if it cannot, so only a read that failed once and then worked reopened into work. `test_automatic_start_reopens_nothing_into_a_niri_it_cannot_read_past_ten_minutes` fails with the old answer. (This paragraph said a first start reopened however late; a NEMESIS review of f132fae found the bound below made that false, and the test passed only because it could not reach Niri.) A coordinator's review replaced a 120 s window from Niri's start, which guessed from the time: a restart within it with no marker restored, and a first start after it did not.
- With no marker (a rollback to an older generation and a switch forward, or a shell that failed at login and was started later), recovery reopens nothing into work under way: any window open in a Niri instance past 10 minutes on the boot clock (Niri's process start in `/proc` against the uptime), whether or not the saved session lists its app, as a user's work is mostly the apps it lists. A login's first shell starts with Niri (`flow-shell` is wanted by `niri.service`) and asks within seconds, however slow the boot, so the bound is far from a real login; an app started with the session may be open by then. With no marker and the instance under 10 minutes (a shell restarted soon after failing at login), recovery still runs: the user has had little time to start work, and may be fixing the shell to get the session back. Two NEMESIS reviews shaped this; a first version counted only apps the session does not list, which a user rolling back and working in their usual apps slips past.
- Whenever recovery does not reopen a saved session, it moves it to `session-before-automatic-recovery-<when>.json` beside it, a file of its own each time (named by the UTC time), so neither a later automatic save nor a second set-aside replaces it. A toast says so, and Settings keeps a line naming the file, since the first automatic save soon replaces the status message, with **Reopen it**, which restores from that file, and **Dismiss**. They are not pruned: each is a session the user may want back. They come from a rollback and a switch forward, recovery switched on by hand, a Niri whose windows cannot be read, and each login after a pause still on at logout (see *A session saved before a pause is not reopened at a later login*), which can be one a day. So **Dismiss** stops showing the one shown and every older one (a NEMESIS review: one click each before); the files are kept, and `flow-recovery restore <file>` still reopens any of them. **Restore session** reads only `session.json`. An earlier version told the user to rename the file back to `session.json` and press **Restore session**; the next automatic save, within 2 to 30 s of any change, replaced the renamed file with the windows already open, and the only copy was lost (a NEMESIS review of f132fae). **Reopen it** passes the file to `flow-recovery restore <file>` (only a set-aside file beside `session.json`, not a link), which reads it in place: an automatic save of `session.json` meanwhile neither replaces it nor stops the reopen, and the file is kept. The session was set aside because work is open, mostly in the apps it lists, so it is reopened on the display's empty workspace, and recovery reads only that workspace's windows (`restore`'s `here`), so a saved app or Group counts as reopened only by windows there: a first version ran plain Restore into the focused workspace, which takes any open window of a saved app for it, so it moved the user's own windows into the saved order, or reopened nothing (a third NEMESIS review). It opens a second window of an app the work has open, where an import leaves such an app out: the session is the user's to have back as it was, Groups included. When every saved window is back (`"complete": true`), Settings shows the next set-aside file that still needs the user, if any. Once anything opened (`"launched"`), even if it then stopped, Reopen it is not offered again, since a second run starts on the next empty workspace and would open those twice; the line says what was left out. Refused before anything opened (no empty workspace, a Group mid-change), the user is put back on their workspace and it is offered again. The command line refuses it again too, after a shell restart: once anything opened, `<file>.reopened` beside it records how it went (*reopened 1 of 2 windows*, *stopped: …*), since the shell's memory of it ends with the shell. Its first line is its state: `started` (written before the first launch, so a reopen killed mid-way, or one whose last word could not be written, is still recorded), `complete`, `partial` or `stopped`; the refusal says which, and names the record, whose removal allows another try. A one-line record from dd8a386 is read from its sentence. Each record is written to a file of its own and put in place whole (except without hard links, below), so a write that fails (a full disk) leaves the record as it was, never empty; the `started` one is put in place only if there is none, so a reopen from Settings and one from the command line at once cannot both launch; the one that finds it taken opens nothing and leaves the user on the other's workspace. Any refusal of a recorded file says so (`"recorded": true`), and Settings then stops offering Reopen it and shows the refusal, which names the record. Only a reopen in which every launch failed (gio is taken to exit non-zero only when it did not spawn the app: reasoned from GLib, not checked live) removes it and puts the user back, so it may be tried again. Any launch gio reported done keeps it, wherever or however late its window comes: a NEMESIS review of dd8a386 found it took "nothing restored, the empty workspace still empty" for "every launch failed", which a window rule or a slow app also gives, and then offered Reopen it again, opening everything twice. A second review of the fix found a failed write left an empty record, read as `started`, which refused every later try. If the record cannot be written before the first launch, nothing is reopened. Since 2026-12-01 the record is written through `state_files`, as the other state files are: its temporary file synced before it is put in place and the folder synced after, so a power cut cannot bring it back empty (which reads as `started` and refused every reopen until removed), and a temporary file a killed writer left is swept by a later write once an hour old. The `started` one is hard-linked into place, so it is put there only if no record is. In a state folder without hard links (vfat, exfat, some FUSE mounts: `link(2)` answers `EPERM`, `ENOTSUP`/`EOPNOTSUPP` or `EMLINK`), where every reopen was refused, it is created in place with `O_EXCL` instead, synced, and removed if its write fails; only there can a writer killed, or a power cut, before its sync leave it empty, which refuses a reopen rather than opening anything twice. Any other refusal of the link writes no record. `tests/test_state_writers.py` covers the syncs (the fallback's too), the sweep after a writer killed mid-write, and the fallback for each of those answers; each test fails with its behaviour switched off. On macOS, FAT and exFAT disk images answered `ENOTSUP`; there the first record was written whole, a second refused (by `link(2)` itself, which answers `EEXIST` for a name that exists before any fallback), and a later one replaced it, with no temporary file left. In the guest, `tests/niri_reopen_record_vfat_smoke.py` puts the state folder on a real vfat and an exfat loop mount (Linux 6.18), where `link(2)` answers `EPERM` on both. On main 44198ad as installed (system `yzipxzwb…`), it passed three runs in a row on 2026-12-01, with the installed shell running. On each mount, the first record was written whole, a second was refused by `link(2)`'s `EEXIST` with the record kept, and the fallback's own `O_EXCL` create was refused too, as for two first writes at once; a later record replaced it, and no temporary file was left. On vfat, `flow-recovery restore <file>` reopened a set-aside terminal on the empty workspace (*Reopened 1 of 1 windows*) with a `complete` record, and a second reopen was refused as recorded. The real state folder was as it was afterwards. The smoke fails with the fallback switched off (`NO_LINKS` empty, in a copy of the installed Python), as every reopen did before the fallback (*Could not record the reopen…; nothing was reopened*), and with `O_EXCL` dropped from the fallback's create. A third NEMESIS pass found a rerun from the command line opened everything twice, and that the display check's move before the switch was untested. A fourth NEMESIS review found the first version offered it again after a partial reopen and re-formed no saved Group whose apps were open as work. Automatic saving waits while it runs, as for **Restore session**. The line survives a shell restart (an upgrade's switch, a crash): `auto-start` and `auto-seen`, which every shell start runs whatever the setting, answer with `"aside"`, the newest set-aside file beside `session.json` that still needs the user (`restore.kept_aside`), and the shell sets the line from it. A file with no record is shown with **Reopen it**; one with a record is shown with the record's refusal, the same words the command line refuses it with; one reopened in full (`complete`), or dismissed, is skipped, and the next older one is shown, as each is a session the user may want back. A file set aside by that very start is the one shown, whatever the names sort as. **Dismiss** (`flow-recovery dismiss <file>`) writes `<file>.dismissed` beside it and keeps the file, which `flow-recovery restore <file>` still reopens; Flow never removes one. A dismiss and a complete reopen answer with the next one too; Dismiss of a file removed by hand meanwhile writes nothing and moves on. A link is skipped, as Restore refuses one; an unreadable record is shown as its read error. If the folder cannot be read for the line, the answer goes without `"aside"` and the shell keeps the line it has: the start's own answer (its marker, its set-aside) is not replaced by an error, which would pause automatic saving. At the first start after the upgrade, set-aside files from before it are shown, newest first, one per Dismiss. Every one reopened from Settings has its record: Reopen it and the record reached main together (#73); only branch builds on the guest between ee0f8a1 and 7e994d1 reopened without one. The line names the file, whose name carries the UTC time it was set aside. Before this, the line lasted for the shell's life, and after a restart the file was reachable only from the command line. In the guest, `tests/niri_set_aside_reopen_smoke.py` now stops and starts the shell between the set-aside and **Reopen it** and checks the restarted shell names the same file with Reopen it offered and no toast; Reopen it then runs from the restarted shell. After the command-line double reopen it starts a shell again, which shows that partly reopened file with its record's refusal, and **Dismiss** clears the line (the file reopened in full is not shown either) and keeps both files and their records. On `20cxx1sj…` (built from 7132317) it passed three runs in a row, 7 checks each, real state unchanged, and again three in a row on `h2ifqjps…` (from 00ee7e7, after a NEMESIS review's fixes). With a start reporting only a file it set aside just then (the line for the shell's life again), in a copy of the installed recovery, the restart, Reopen it, refusal and Dismiss checks fail; with Dismiss writing no `.dismissed`, only the Dismiss check fails. Screenshot: `docs/screenshots/2026-12-01-set-aside-restart/`. In the guest, `tests/niri_set_aside_reopen_smoke.py` runs it with a saved app open as the work, the session set aside by the ten-minute bound. On `b3l6l6s1…` (built from dd8a386) it passed three runs in a row: the session set aside with a toast, automatic saving then writing `session.json` with the work, and **Reopen it** reopening both saved terminals on the empty workspace (*Reopened 2 of 2 windows on an empty workspace.*), the work window unmoved, the file kept and no longer offered. With restore matching saved apps anywhere again (its `here` off, in a copy of the installed recovery), it fails: *Reopened 1 of 2 … flow-sa-work: window unavailable, on another workspace, or ambiguous*, and the line stays. Real state unchanged around every run. Screenshot: `docs/screenshots/2026-11-26-set-aside-reopen/`.

In the guest, 763 s into its Niri instance, `auto-start` with an isolated session and no marker ran recovery; after `auto-seen`, it reopened nothing and set the session aside. On `wvym9y9c…`, with a `foot` window open that the saved session does not list: 538 s and 562 s in, recovery ran (the instance under 10 minutes); 657 s in, it reopened nothing and set the session aside under its own name. On the final build, 626 s in, with the `foot` window's app the one the saved session lists: *Work was already open (flow-72-work), so nothing was reopened into it*, set aside as `session-before-automatic-recovery-20261126T102642Z-00.json`. Unit tests cover a restart after a first start with recovery off (nothing reopened; fails with `auto-seen` writing nothing, or without the `off` branch), a first start ten minutes on (reopened with no window open, fails with the wall-clock window put back; set aside with one open) and the set-aside; each fails with its part switched off, and the shell's start timer running only with recovery on fails its own.

**A paused automatic save no longer opens the Desk.** An automatic save refuses a workspace it could not restore, and the second refusal in a row, 30 s later, pauses saving. Until 2026-12-03 two windows of one app were enough: two terminals, or two browser windows. [*Several windows of one app*](#several-windows-of-one-app-2026-12-03) ended that. That used to throw the Desk and Settings open over the user's work, which only people who had switched recovery on would see. With recovery on by default every new user would. Now the shell says *Automatic saving paused. Open Settings to review the session* in a toast for 1.8 s, and Settings → Session recovery shows the reason under the switch (until 2026-12-03 *flow-bg-a: multiple windows need manual recovery after restart*; now, for example, an app with no desktop entry). **Save session** there, or from search, resumes saving; with the cause still there, the next two automatic saves pause it again. Since 2026-12-02 automatic saving's own pause also lifts by itself (see *A pause that lifts itself*). A recovery at login that cannot finish still opens Settings with its reason, as no work is under it yet. A shell restarted while saving is paused (a crash, an upgrade) finds the pause from before: `auto-start` says `"paused": true`, and the shell tells it in a toast again instead of opening the Desk. The recovery marker keeps the pause's reason (`paused` or `blocked`, then the reason), and `auto-start` returns it, so a shell started again shows why saving is paused, not only that it is. The reason has its own line in Settings while the pause lasts, so the next recovery command's message (a Group rename) no longer hides it; `recovery_state` reports it as `pause_reason`, and switching the setting clears it. No smoke renames a Group during a pause: the shell offers no IPC call for that. When the first fixes were installed, the guest's real shell restarted with its session's recovery paused: the Desk stayed closed. The toast lasts 1.8 s, and a toast that follows within that time replaces it; Settings is where the pause stays visible. `tests/niri_background_smoke.py` checked that a second window that stays pauses saving with the toast and that reason, and the Desk never opens (since 2026-12-03 the pause comes from an app with no desktop entry); it passed in the guest on the installed code, and again on `86zincqm…` with the restart check below (15 checks), the restarted shell showing the reason, *flow-bg-a: multiple windows need manual recovery after restart*. With the old Desk-opening lines put back, that check fails: the Desk was seen open.

**A pause that lifts itself (2026-12-02).** A pause from automatic saving itself, a save refused twice (a second window of one app until 2026-12-03, a Niri that did not answer within the save, an app with no desktop entry), a save that failed with an error it names (a full disk, a corrupt state file) or Flow's locks not taken, is now written as `paused` in the marker, not `blocked`; so is an error the controller reports from before restore could pause (a Niri instance it could not identify). The shell keeps asking the controller to save through it (`autoSaveLifts`). Each save tries again; while it still fails, the pause stays, its reason updated in Settings. The first save that runs saves `session.json` (or keeps it, unchanged), marks it what is open and sets the marker `ready` (`"resumed": true`), and the shell lifts its pause on any save that ran; a skipped empty workspace is no save. A shell started again into such a pause is told it lifts (`"lifts": true`). A save checks only the focused workspace, so moving between one with two windows of an app and one without lifts the pause and sets it again each time; the shell says *Automatic saving paused* and *Automatic saving resumed* once each while saving flaps, and Settings holds the rest. A pause after a resume that held 10 minutes (`autoSaveToldAgain`; by automatic saving or **Save session**) is said again, and so is its resume: told once per shell instead, a pause later in the day went unsaid, and if it held to logout the next login reopened nothing (a NEMESIS review). A pause that waits for **Save session** does not flap and is always said, as is one that lifted and now waits. Every other pause still waits for **Save session**: recovery switched on in Settings, an unexpected kind of error in saving (a bug, which would only repeat), and a login's recovery that failed or reopened only part, whose `session.json` is kept for another try and must not be replaced by what is open. An older build reads `paused` as a pause that waits, as it read `blocked`; a `blocked` an older build wrote for such a pause still waits after the switch to this one. `test_automatic_savings_own_pause_lifts_at_its_next_clean_save` covers a refusal, a full disk and the locks, each tried again failing as before and on an empty workspace, then lifted; `test_any_other_pause_waits_for_save_session` the three that wait; `tests/test_flow_controller.py` the controller's error. The shell's part has no QML harness: `tests/test_shell_autosave.py` runs `autoSaved`'s own body in node against a stub of the shell's properties (a flap, a resume held 10 minutes, a pause that waits; it fails with the time check, the resume's time, or either told rule changed) and reads the rest from the source, and `tests/niri_background_smoke.py` runs it in the guest, a resume held 10 minutes excepted. On the installed build (`21hmcjz1…`, the branch at its final code) it passed three times (16 checks; among them the pause tried and not saved, told again after a shell restart that keeps trying, lifted with a toast and session.json marked, then a second pause and its lift told and a third pair not). With the shell not told the pause lifts, it fails at the tries, the lift and both pairs; with every pause told, at the third pair. Its first three runs failed that pair's count only: the smoke counted the last lift's toast, still showing, and the same toast twice; it now waits for the last toast to go and counts each as it appears.

**Changed 2026-12-03 ([*Several windows of one app*](#several-windows-of-one-app-2026-12-03)): two windows of one app no longer block the save.** What was written here before: After a restart, recovery cannot tell windows of one app apart (their Niri IDs are new), and it skips every saved entry of an app that appears more than once, which pauses recovery at login. The automatic save's refusal keeps a snapshot it could restore. Either fix touches saving and recovery both: the save could leave such windows out of the snapshot and say so, or recovery could open the app once per saved window, since after a restart Flow knows them only by app ID. That is open, and would spare every new user with two terminals the pause.

Smokes that start a shell with a configuration of their own and are not about recovery now switch it off in that configuration, so they behave as before and the performance numbers stand. Six smokes started a development shell on the user's own configuration (`niri_flow_api`, `niri_group_side_by_side`, `niri_display_shortcut`, `niri_shell_restart`, `niri_activities`, `niri_flatpak_api`); four of them share the user's runtime folder, so the shell would have run recovery against the user's marker. Each now gives the shell a copy of the user's settings and appearance with recovery off (`isolated_state.shell_config`), set on the shell only, so the apps they open keep the user's configuration. **Every smoke this change touched ran in the guest** on installed code (`p0zsc996…`, from 674dd36). On the final build (`69mlhhgr…`, from f132fae) the settings probe, `niri_background`, `niri_shell_restart_controller`, `niri_shell_restart` and `niri_wifi_hwsim` passed again, the real state unchanged but for that lock file, each with the installed shell stopped, under the screen lock, and the real `~/.local/state/flow`, settings, appearance and recovery markers checksummed before and after. Passed with the real state unchanged: `niri_shell_restart_controller`, `niri_flow_api`, `niri_notification_banner`, `niri_prototype_surfaces`, `niri_search`, `niri_performance`, `niri_scale_probe`, `niri_focus_walk` (its runner), `niri_appmenu` (its runner), `niri_group_side_by_side` (a window parked on the focused workspace) and `niri_display_shortcut` (Virtual-2 on for the run). `niri_shell_restart` passed; the one change was a new empty `.lock` file beside the real marker, whose content was the same. It appeared in the first smoke after each put-back (again before the settings probe on the final build), when a shell first ran a recovery step in that Niri instance: the real shell restarted between smokes, or a development shell on the user's runtime folder, whose `auto-seen` writes `off` only in an instance no shell has marked. `niri_activities` failed once (two of its three jobs shown) and passed twice each on this change and on main, so that was a flake. `niri_flatpak_api` fails on main the same way, twice (*Timed out waiting for the overview FlowProbe asked for*): not this change. The smoke was stale, fixed 2026-12-01 (see *Flow Platform API*). `niri_wifi_hwsim` failed at first because the guest copy lacked `flake.nix`, which its runner builds; from a full copy it passed. The recovery smokes use the new key.

**A session saved before a pause is not reopened at a later login (2026-12-02).** The pause lasts only as long as its Niri instance: the marker is in `XDG_RUNTIME_DIR`, gone at logout. So the next login reopened the `session.json` from before the pause, however long the user had worked on since, and said only how many windows it restored. Now `session.json.current` (an empty file, written through `state_files`) is beside it while automatic saving keeps it what is open: an automatic save puts it there, as do the **Save session** that resumes saving (`auto-ready`) and a login's recovery that reopened every saved window. Every pause removes it, the folder synced after, so a power cut does not bring it back. A **Save session** while this login's saving runs, or with no marker, puts it there too: what was saved on purpose reopens at the next login as before (`tests/niri_group_recovery_smoke.py` reboots after one). A **Save session** alone, with saving stopped (the marker anything but `ready` or `off`, or unreadable), does not put it back, as the user may work on past it. In the shell this matters little: with recovery on, `auto-ready` follows every Save session 200 ms later and marks it; it is for `flow-recovery save` from a terminal and a shell stopped within those 200 ms. With recovery off nothing is reopened at login whatever the mark, and switching it on pauses first, which removes it. A pause only removes a file, so a full disk, the commonest save that fails, does not keep it: a first version wrote a mark at the pause instead, which on a full disk failed too (a NEMESIS review, shown on a full HFS+ image). On a full ext4 image in the guest, with every write and every new file refused (`ENOSPC`), the removal and its folder sync worked. Not tried on btrfs, whose removal writes metadata and may need space: there a full disk may keep the mark, and the next login reopens as before. A folder where nothing can be removed (read-only after a disk error, no permission) does keep it, and the next login reopens as before; the removal's error goes to the log. The pauses that remove it: a save refused twice, a save that failed or met a bug, Flow's locks not taken, recovery switched on in Settings (until **Save session**), and the pause written as a login's recovery starts, so a recovery killed, hung or failed leaves no mark. The controller removes it too on an error raised before restore could pause, as does `flow-recovery` on an `auto-start` or `auto-ready` error, since the shell pauses on those. An automatic save pauses under Flow's locks, so a **Save session** cannot come between it and its pause (the pause's folder sync then runs under them, rarely). A later login's first start sets aside a `session.json` without the mark, as for work under way: a toast, the Settings line and **Reopen it** (*Automatic saving stopped, or recovery did not finish, in an earlier session, so the saved session may be out of date; it was not reopened.*). Each set-aside at a first start now comes before the marker says `ready`, so a start killed between the two sets the session aside again at the next start; before, the next automatic save could replace it unseen. **A cost:** since automatic saving's own pauses now lift by themselves (see *A pause that lifts itself*), a day with one ends with nothing reopened at the next login only if the pause still held at logout; **Reopen it** brings that session back. `test_a_later_login_sets_aside_a_session_saved_before_a_pause` covers each of those pauses (the full disk as every state write failing with `ENOSPC`), a **Save session** with and without saving resumed, and a full login recovery; `test_a_save_session_marks_the_saved_session_unless_saving_is_stopped` the **Save session** command through `flow-recovery`, with no marker, `ready` and `off` marking and `paused`, `blocked`, a state no build writes and an unreadable marker not, and a refused save leaving no mark; it fails with it marking always, never, before the save, with the marker unread, or with an unknown or unreadable marker taken for running. It fails with the check at login skipped, with a pause keeping the mark, with an automatic save, the resume or a full recovery leaving none, with any save marking, and with the removal dropped at any pause site but the two after a login's restore, which the pause before it covers. `test_each_set_aside_at_a_first_start_comes_before_ready` fails with `ready` first at any of the five; `test_an_automatic_save_pauses_under_flows_locks` with the pauses after the locks; `test_a_recovery_command_the_shell_pauses_on_unmarks_the_saved_session`, `tests/test_flow_controller.py` and `tests/test_state_writers.py` with their removal, or its folder sync, dropped. In the guest, on the installed build, `tests/niri_pause_relogin_smoke.py` passed three times: one terminal saved and marked, a second window pausing saving with the mark gone and session.json as it was, the next login (a new runtime folder) setting it aside with *may be out of date* and the toast, and **Reopen it** reopening it (*Reopened 1 of 1*). With the check at login switched off it fails: the session is set aside only as work under way, without that message. `tests/niri_group_recovery_smoke.py`, which saves with `flow-recovery save` and simulates a reboot, could not pass in a Niri past 10 minutes with windows open from the work-under-way bound (`6a41136`) until it ran its recovery at a login's age (see *At a login's age* under *A Group recovered after its apps closed*): its recovery set the session aside as *Work was already open*. That still told the mark: with **Save session** never marking, it stopped earlier, at *Automatic saving stopped … may be out of date*. The reboot smoke (`tests/run_reboot_pins_smoke.sh`) passed on 2026-12-02 on the installed build: it requires the mark before each restart and after each real login's recovery, and its put-back's pause removed the real one (see *Results with the mark beside session.json* under *F-003 acceptance*). Since 2026-12-15 the put-back keeps it and says why saving is paused, so the next login reopens the session it put back (see *Don't lose the work*).

**State from earlier versions is not read (2026-12-03).** On 2026-12-03 the user said Flow has no users and that everyone gets a release that already has this recovery and the sync design, so the code that coped with older files is gone. Snapshots no longer carry `reopen_at_login` or `current_beside`: a `session.json` without `session.json.current` is set aside at the next login, whatever wrote it. `groups.json` is not made from `session.json`'s Groups; a state folder with neither file starts with an empty registry, and a registry missing after it was made is still refused. `spaces.json` is version 2 only: a bare list of pins is *Invalid saved spaces*, and there is no `spaces.v1.json`, no `legacy:` display key and no `replace_durably(like=)`. The sweep of temporary files removes only `.flow-write-` names, so tempfile's own names and the reopen record's `<record>.<pid>.tmp` stay where a writer left them. `tests/niri_state_sweep_smoke.py` is gone with them: everything it checked beyond `.flow-write-` was about those names. Kept: `side_ratio` for two apps (`set_ratios` writes it), pins with `display: null`, the `groups.initialized` mark, the `.flow-write-` sweep and the `.current` mark, which cover a crash mid-save and a pause.

### Several windows of one app (2026-12-03)

Saving, manually or automatically, no longer refuses a workspace because it has two windows of one app, and crash recovery at login, with nothing open yet, reopens every window of it. This answers spec §23 question 12 for several app instances, within the scope below.

- **What is saved.** `session.json` keeps one record per tiled window: app ID, title, column (a stack's rows in order), focus, the Group it belongs to (by the Group's ID) and the app pin it fills (by the pin's ID). The file is for one display, keyed by its EDID as before. A Niri window ID is kept only to tell windows apart in the Niri session that saved them; after a restart it is never trusted. A Group whose apps have other windows is saved when it is bound in this Niri session (see *Groups beside other windows of their apps*), and its records name it. At a new login no Group is bound until recovery binds it. A Group not bound in this Niri session, with an app that has a second window, stacked or side by side, is saved as no Group: which windows are its own would be a guess, and Spaces shows none of them as the Group. Saving goes on, and `groups.json` keeps the Group, whose repair card asks which window is its member. A pinned Group is saved the same way, its pin kept in `spaces.json`. Recovery of that file reopens its windows: a side-by-side Group the file does not name is no part of it. The `bound` field itself is not saved. A file saved by an earlier Flow is read as it is, with no conversion: its windows and stacks come back, a stacked Group's column with it, but a side-by-side Group, whose records name no Group, stops recovery with *Saved side-by-side Group is incomplete or changed*. That is the one case where the first login after an upgrade reopens nothing; a version bump would have made it every case.
- **How recovery reopens them.** In saved order, each app is started once and given time to reopen windows of its own: up to 15 s for its first window, then until no new window has come for 2 s, 30 s in all. It is started again only for each saved window still missing. After an app with several saved windows was started, recovery waits one more 2 s before pairing, so a window that comes or gets its title late still takes its record. Measured in the guest with isolated configuration: Kate opens one window per launch (0.25–0.85 s) and never restores its own windows after a TERM or KILL. With its own session restore on and two main windows saved, one launch brought back both at 0.28 s, so starting it once per saved window would have made three or more. foot opens one window per launch. An app's records take only the windows recovery opened for it: by title first, where exactly one of them has the record's title, then in order of opening. Fresh windows share a default title (every Kate opens as *Welcome — Kate*, every foot as *floe@floe-test: ~* in the guest), which tells none of them apart. Layers do not count, as saves never keep them. A Group or a pin takes the window its record names, and recovery binds it to that window in the new Niri session before anything moves, so the app's other windows stay spaces of their own. A pinned Group's pin is bound with its Group, in member order, as the resident controller binds it once the Group is rebuilt, so that refresh is no change under recovery.
- **Windows recovery did not open.** An app with one saved window is taken as restored by an open window of it, anywhere, as before this change. For an app with several, a window recovery did not open (the user's, opened at login or while recovery waited for another app, or one an earlier, unfinished recovery opened) takes no record, Group or pin, by title or otherwise: with one open, the app is not started, and each of its records is named (*foot (htop): not reopened, as a window of foot that recovery did not open is open; Flow does not guess which saved window it is*). So is a pin among them (*foot (build): its pin is not restored to its saved window; Flow may pin another window of foot, as it does without recovery*), as the resident controller pins an app's one window; the same line names the pin of a record whose window never came back. A Group left without a member is not bound to the rest and is named (*Group Notes: not rebuilt, as not every member came back*), so a later save, once the missing windows are open (or the Group is rejoined or dissolved), saves it as no Group and goes on; with only the user's window open, Save session still refuses the separated Group, as on main. A Group or pin bound in this Niri session to an open window recovery did not open stays with it, and the result names it (*Group Notes: not rebuilt, as it holds open windows recovery did not open; the reopened ones are spaces of their own*). This is the known limit: with one of an app's windows already open, its other saved windows are not reopened, on a manual **Restore session** or a recovery at login alike (a set-aside reopen sees only the empty workspace it reopens on, so windows elsewhere do not count); the user opens them, or closes theirs and restores again. A window the user opens while recovery waits for that same app cannot be told from the app's own and counts as recovery's.
- **What it never guesses.** A saved window with no match is named in the result (*org.kde.kate (Notes.txt — Kate): window unavailable, on another workspace, or ambiguous*), and an app that opened no window is not started again. A window recovery opened that was not saved is named and left where it is; it is still recovery's, so a pin the controller gave it while it was the app's only window goes to the window its record names. A floating window the app opened (a splash or a dialog) is not counted as recovery's: a pin the controller gave it is kept and named, and recovery at login is not complete (a known limit).
- **While it runs.** Recovery stops when Groups or pins change under it, as before, but a pin from an earlier Niri session bound now to an open window of its own app counts as Flow's own work: the resident controller binds an app pin to its app's one window while recovery opens more of them, and recovery binds it to the window its record names at the end. Before, the second terminal's window made that binding look like an edit, and recovery at login stopped with *Session, Groups or pinned spaces changed*. A stack of one app's windows comes back at any height, and a stack whose records name no Group and no pin comes back beside a pinned Group that holds one of its apps; before, the pinned Group's apps made any such stack *Group requires manual recovery*.
- **Notices.** A line naming a window an app opened that was not saved is a notice: every saved window came back, so automatic recovery at login is ready, the session stays current and saving goes on. Nobody reads the result at a login, so `auto-start` passes the notices on (`notices`): the shell says *Every saved window is back. Settings says what recovery left alone* in a toast, and Settings shows them (*At login: …*) until **Save session** or the next start; a shell restarted since does not show them again. Every other line pauses saving, among them an order pinned spaces keep (*Pinned spaces keep their positions; session order needs manual recovery*), as automatic recovery confirms the saved order (see *Recovery beside windows opened at login*).
- **Documents.** Only windows come back. What is in them comes back only where the app reopens it itself; Kate, for example, opens an empty *Welcome* window unless its own session restore is on. The save's message says so: *Saved 4 open windows. Save documents in each app before restarting: Flow reopens the windows, and what is in them comes back only where the app reopens it itself.* Settings no longer warns about several windows of one app, and its recovery text says the same: *Save your documents, then save the current window list before restarting. Recovery reopens the windows; what is in them comes back only where the app reopens it itself.*

**Out of scope (2026-12-03).** Ten NEMESIS rounds each found a new case in matching saved records against windows already open: a set-aside session reopened beside the user's work, a manual **Restore session** with windows open, windows the user opened at login, titles they share, the controller's bindings at a new login. The rules for when such a window may take a record, Group or pin were removed, with their tests: none may, for an app with several saved windows. What stays is crash recovery at login with nothing open yet.

**Tests.** `tests/test_restore.py`'s `SeveralWindowsTest` covers saving: every window with its Group and pin marks, a Group beside other windows of its apps (bound now, or as no Group when bound at an earlier login or not bound), a Group not open at a new login (with a second terminal here or on another workspace, or open on another workspace, or pinned) not stopping the save, two stacks of its apps, a stack with two terminals or a side-by-side Group beside a second window saved as no Group, a stack of a side-by-side Group's apps saved as no Group, a look-alike stack of the Group's apps left out of it, a closed member saved from its own record, a side-by-side Group saved without its binding, an automatic save of two windows of one app with the documents sentence. It covers recovery: an app started once and again only for missing windows, waited for no longer than its saved windows take, a later start waited for only until its window comes, an app that opens no second window, an unexpected window, a window on another workspace named and left there, a late window that still takes its record, title matching with the Group rebuilt and bound, windows sharing a default title taken in order (side by side and stacked), windows taken in the order they opened whatever order Niri lists them in, an app with a window recovery did not open (here, on another workspace, or opened while recovery waited for another app) not started and its records named (a pin among them too, and its Group named and not bound to the members that came back, so a later save goes on), a pin the controller gave a window recovery opened that was not saved going to its record's window, the pin of a record whose window never came back named, a floating window of it neither stopping it nor taking a record once tiled, an earlier unfinished recovery's window not opening its app twice, an app whose first window takes 5 s, a Niri session without an ID, the controller binding a pin while recovery opens its app's second window, the controller binding a pinned Group's pin after recovery binds the Group, a stack holding an app of a pinned Group, a pinned Group beside an app pin on another window of its app, a session saved without an unknown side-by-side Group reopened at the next login, a pin bound again not taken for an edit by later checks, a first window at 14 s with a second at 15.5 s from one launch, a stack of five windows of one app, an app that opens no window given up on after 15 s, a pinned order a failure (beside a Group too), a notice of recovery at a login passed on by `auto-start`, saved order across apps, a stack of one app's windows, a Group beside a pinned window of one of its apps, a side-by-side Group known by its binding, and an app pin bound to its window. Several go through `flow-recovery restore` with real `groups.json` and `spaces.json`, among them a session reopened in a new Niri session, binding the Group and pin in the files, a Group bound to the user's windows in this Niri session left with them and named (manual **Restore session** and a set-aside reopen), one bound at an earlier login bound to the reopened windows, and a set-aside reopen whose only line is a notice recorded complete. `tests/test_shell_text.py` runs the shell's `sayLoginNotes` in node, and checks that no element ID in the shell shares a root property's name: the Settings line once did, its write threw, and a shell restarted while paused lost its toast and pause reason (the background smoke caught it). Each of 85 neutralised behaviours of what is left fails at least one test. The full suite passes (776 tests).

**In the guest** (branch e4fbed6, the final code, `xx4dz8sr…`, one hold of the screen lock, main 14c700c installed again after; the hold records the archived tar's commit and finds a string only the final `restore.py` has in the installed build, and the installed `shell.qml` was checked afterwards for the renamed Settings ID, which the hold's own check missed by its path filter; 1dd3ac7, 385cf10, abf655d and b721a8e passed the same smoke, and earlier code passed it without the pin on a88c6e6, 47dc9fc, 47da0ca, 0da26db, 89f45aa and ece4880): `tests/niri_multi_window_recovery_smoke.py` opened two Kate and two foot windows through their desktop entries, Kate with its own empty configuration, stacked the first of each as the Group *Notes*, pinned foot's second window (which Flow puts first), and waited for the controller's automatic save of all four, with no pause. After logging out and in again, automatic recovery finished on its own in 12 s. The Group kept its ID and was bound to the two new stacked windows in the new Niri session, foot's pin was bound to foot's second window, not the Group's, the second Kate was a space of its own, the shell showed the Group once and the pin on its window with no error, and the next automatic save held all four records again. The Kate windows came back empty, as Kate restores nothing of its own here. With the pin rule neutralised (ece4880's build, from before the fix, with this smoke) recovery at the relogin stopped with *Session, Groups or pinned spaces changed; session recovery stopped* and paused saving, as the review predicted (`guest-proof.log`). On main's build the same smoke stops at its first step: the automatic save is refused. `tests/niri_background_smoke.py`, whose pause now comes from an app with no desktop entry and which now checks that a second window of one app is saved with no pause, passed with 17 checks. On 385cf10 it failed one: a shell restarted while paused showed no toast and lost the pause reason, because the Settings line's element ID was the login-notes property's name (fixed in 1dd3ac7; it passed there and on e4fbed6). Screenshots and the hold's log: [2026-12-03-multi-window-recovery](screenshots/2026-12-03-multi-window-recovery).

Not covered: a window of an app with several saved windows open at login (unit-tested only), other workspaces and displays (a save holds the focused workspace only, as before), Layers, apps that only raise a window they have open elsewhere (named, not started again), a real crash rather than a log out, the snapshot export and import with several windows of one app, the login notices' toast and Settings line on screen, and real hardware.

### Choosing a running app (2026-12-14)

Choosing an app in Search, the Island's Apps or the Desk's Apps always started it again, so Figma (its Firefox profile) or a Chromium web app opened a second window instead of going to the one open. Now choosing an app that has a window open goes to that window; `Shift+Enter` or `Shift+click` opens a new one.

- **Which windows are the app's** (`session/launching.py`): a window whose app ID is the entry's desktop ID or its `StartupWMClass`, ignoring case, on any workspace or display. A Chromium web app's Wayland window is named after its own entry (`chrome-chatgpt.com__-Default`, or `chrome-<id>-Default` for one Chromium installed), which differs from the browser's, so Chromium's entry doesn't go to its web apps' windows. Figma is `flow-figma`, apart from Firefox. Helium is expected to name its installed web apps after their entries as Chromium does; Floe doesn't install it and that was not checked. An XWayland window whose class matches no entry is not found, and the app starts again.
- **Which window:** the one focused last (Niri's focus time, which it records once a window has held the focus for a moment; the same rule as a notification's click). A window on no workspace yet is never chosen.
- **Going there:** `flow-search --open app` runs `flow-spaces focus-app`, which goes to the window as a notification's click does (`focus-sender`): to its workspace and display, then the whole space in view, a Group's ends first. With no window open it moves nothing and writes nothing (it observes, as search's listing does), and flow-search starts the app. If the window was found but focus went elsewhere on the way (`"found": true`), nothing opens and the shell's notice says the app couldn't open. If Flow's state can't be read (broken saved spaces, no workspace, no `flow-spaces`, no answer), the app is started: a fault in Flow's state never stops apps opening. If `flow-spaces` waits more than 10 s for Flow's lock, that's a failure too ("Flow is busy"), not a second window.
- **New window:** `Shift+Enter` or `Shift+click` on an app row runs `flow-search --open app-new`, which always starts the app. Other rows ignore Shift.
- **What it looks like:** a running app's row says *Application · Running*, matched from the entry file as `focus-app` matches it, and with it chosen the footer says *Enter to go to its window · Shift+Enter for a new window · Esc to close*. The shortcuts sheet's Search row says *Apps, spaces, windows, files, settings · Shift+Enter for a new window*: the sheet lists Niri's binds, and Shift+Enter is Search's own key, so it goes in that row's detail line, which the sheet's filter also searches (typing "files" or "shift+enter" leaves the Search row).

**Tests.** `tests/test_app_focus.py`: the matching (desktop ID, `StartupWMClass` from the `[Desktop Entry]` section only and with spaces around `=`, case, web apps and their browsers, Figma and Firefox), the choice (focused last, the focused window first, the older window on a tie, none, a window not yet placed), `flow-spaces focus-app` on focus-sender's fake Niri (another workspace, a web app in a Group, no window with no move and no write, focus taken on the way, what it prints), `flow-search --open app` and `app-new` (focused, started, found but not shown, busy, each way `flow-spaces` can't look), the Running row, and the shell's Shift and footer from its source; `tests/test_shortcuts.py`'s filter table holds the sheet's Search row for "files" and "shift+enter". `tests/app_focus_unit_mutants.py` neutralises 33 behaviours one at a time, names kept; each fails a test. The full suite passes (1449 tests on the merge with main bbf3e44, ResourceWarning as an error).

**In the guest** (branch e32fa9e, system `2nh065vc…`, installed with `switch-to-configuration test` inside one hold of the screen lock each time, main f9cb103 back after every hold, all in `/etc/floe-test/installs.log`): `tests/niri_search_installed_smoke.py`'s new `focus-open` check makes an app whose window is named by its `StartupWMClass` alone. Return starts it; chosen again, its row says Running, the footer names Shift+Enter, and Return goes to its window with no second window opening in 4 s; Shift+Enter opens a second; with the first moved to the next workspace and focused last, Return goes there; with the second focused last, Return goes to the second. `real-apps` does the same with the real Figma and the ChatGPT web app. `apps` and `click` now open a Foot window of their own first, so Shift+Enter and Shift+click must open a second. In the last hold these four checks passed twice in a row, and each of 11 guest mutants failed its check: `flow-search --open app` made `app-new` (in `focus-open` and in `real-apps`), Shift ignored on Enter and on a click, Shift+Enter doing nothing, the Running flag dropped, apps started in no scope, and a mutated copy of the installed Python choosing the window focused least recently, the oldest or the newest. An earlier hold ran the whole smoke three times and the real apps on the code before the review's fixes, with 14 guest mutants failing. The rest of the smoke passed as on main, except its `settings` check, which timed out waiting for Desk in some runs on the branch and in 2 of 3 runs of main's own smoke on main's build (a flake of that check, not traced here). After main (bbf3e44, with the shortcuts sheet and the Group card's tab order) was merged in, one more hold on bd1af9e (system `xz1zxq1a…`, main's `6hnsjnjc…` back after it) passed the whole smoke twice, `real-apps` once and `tests/shortcuts_sheet_shots.py` once, which now types shift+enter and finds the Search row alone (`8-sheet-search-row`, nothing cut off at 1280 px); the guest mutants were not rerun, as the code they neutralise is unchanged since e32fa9e. Screenshots: [2026-12-14-focus-running-app](screenshots/2026-12-14-focus-running-app).

Not covered: Helium (not installed), XWayland apps, a real Shift+click by hand (the smoke holds Shift with wtype while `flow-pointer` clicks), touch, and real hardware.

### Don't lose the work: saving that pauses, pinned Groups at login, stale pins (2026-12-15)

The usability audit's batch 2 (`docs/engineering/USABILITY_AUDIT_2026-12.md`, findings F1, F13 and F15). After a log out nothing came back, because automatic saving had paused and nothing said so loudly.

**What paused saving in the audit.** Not a pause from the day before, as the audit read it. On the MacBook's guest the recovery marker for the 06:02 login of 15 December said `blocked`, with no reason, from 06:11. The journal has the shell stopped and started again then, with the film's apps closing: the demo film's put-back (`tests/niri_reboot_pins_smoke.py`'s `put_back`, which the film calls), after its shot 12 had rebooted the guest. In a new Niri session that put-back paused saving and removed `session.json.current`. The `session.json` it put back was the film's backup from 14 December (written 13:21; the audit took that time for the pause's). At the audit's log out and login (09:53–09:54) that session, unmarked, was set aside as `session-before-automatic-recovery-20261215T095447Z-00.json` (five windows: Firefox, ChatGPT, Figma, Teams, Google Chat), and nothing was reopened. That file is still on the guest.

The put-back now writes `blocked` with its reason (*Paused after a test put back what it had changed …*), so the Island, Quick settings and Settings say so, and keeps the real `session.json.current`: the next login reopens the session put back, as it would have without the test. `tests/niri_trial_log_smoke.py` does the same.

**A real path that paused saving without the user asking.** Closing one app of a pinned Group, or of any side-by-side Group, made every automatic save refuse (*Reopen the pinned Group before saving*, *Check side-by-side Groups and pins before saving*). Two refusals pause saving and remove the mark, so the next login set the session aside. Now a save keeps such a Group whole:

- **A pinned stacked Group** with apps closed is saved with them, from their last saved record or a new one in the Group's column.
- **A side-by-side Group** with apps closed: pinned, or with a saved record for every closed app, it is saved whole, the closed apps in member order beside the open ones (or at the end when none is open). Otherwise its open apps are saved as plain windows, as before it was a Group.
- An app of the Group with another window open elsewhere (a second terminal) is still a closed member: its record is saved with the Group, and the other window as one of its own, as `main` did for a saved record. For an app with one window, closed and then opened again apart, the next login opens it twice.
- What still refuses, and so still pauses (automatic saving's own pause, which lifts at the next clean save), is what recovery could not reopen as it was: a Group whose open apps aren't side by side in member order, a separated pinned Group (also right after the switcher's **Open missing app**, which opens the app beside the stack until it is stacked), stacked and side-by-side Groups at once (also when the side-by-side one has every app closed), a Group mid-change. Those pauses now show (below), and the pinned spaces come back at the next login whatever was saved.

**Paused saving is seen.** The shell's `savingPaused` (recovery on, paused, not working, and the shell has heard from recovery once) shows:

- **Island:** *Saving paused*, in the warning colour, first in the opened Island's row; it opens Quick settings.
- **Quick settings:** a row at the top: *Automatic saving is paused: what is open now won’t come back after a log out or restart.*, with **Save session** (saves and resumes saving) and **Why** (Settings at the recovery switch, with the reason).
- **The Desk:** its tagline no longer says *Your work is right where you left it*, but *Saving is paused, so what is open now won’t come back after a log out.*
- **Log out, Restart, Power off:** chosen in Search (or Super+Shift+E), the footer says *Saving is paused: what is open now won’t come back. Choose Save session first.* in the warning colour.

**Pinned Groups at login.** A login whose saved session is stale (saving paused at the last log out) still sets it aside, but now reopens the pinned spaces from `spaces.json` and `groups.json` (`restore.pinned_session`, `pins_for_login`): each pin's app, each pinned Group in its layout, stacked or side by side, pinned. Only this display's pins; one kind of Group layout at a time, as recovery reopens them; not a Group mid-change; not when work is already open past a login's age or Niri's windows can't be read; and not a pin whose apps aren't all installed. A pin left out is said in Settings, with why (*Mail: Not installed*), also when none could open. Saving is on from the moment the pins start opening, and when not every pinned space opens, or the restore is killed, it stays on (the saved session is kept aside, so a pause would protect nothing); the toast says *Not every pinned space opened*. The toast says *Your pinned spaces are back; the rest of the saved session was kept aside*, and Settings' **Reopen it** still reopens the rest.

**One action reopens a Group.** `flow-recovery open-group GROUP` opens every app of a Group on the focused workspace, after what is open there, and rebuilds it, pinned when it is. It runs only when no window of any of the Group's apps is open anywhere: restoring takes any window of an app it has one record of, so an open one, opened for something else, would become the Group's. Super+number, or a click on its pin, on a pinned Group with every app closed runs it (`flow-spaces focus` answers `open_group`); the switcher's card for such a Group offers **Open all**. A Group with only some apps closed stays *Unavailable* and its card offers **Open missing app**, as before; its pin's Super+number says *An app of this pinned Group is closed; open it from Spaces (Open missing app)*. When an action is chosen while the Group opens (another Super+number), that action runs and the Group's pin is not focused over it. The pin is focused afterwards only when every app came; a Group still closed then is said (*Not every app of this Group opened*), never opened again. Open all says why it opens nothing (an app not installed, a layout change unfinished, a pin that no longer matches its Group, a pin of another display). The Desk says *Closed · Open all* only for such a Group; one with an app open, here, elsewhere or apart, says *Unavailable*, as before.

**Stale pins.** A pin whose app (or one of whose Group's apps) has no desktop entry says *Not installed* on the Desk, with **Unpin** beside it, and Search says *Pinned space · Not installed* (*Pinned Group · Not installed* for a Group); focusing it says *This pinned app is not installed; unpin it from the Desk*. A Group with every app closed has **Forget Group** (`flow-spaces forget-group`: the Group and its pin gone; refused while any of its apps is open).

**Tests.** `tests/test_keep_work.py`: saving with a pinned Group's app closed, or all of them, stacked and side by side, and reopening that at the next login; unpinned side-by-side Groups with and without saved records; an automatic save that no longer pauses; the pinned session (pin order, apps not installed left out), `open-group` through `flow-recovery`; a stale login reopening the pins, and not when nothing is pinned, work is open or Niri can't be read, and saving going on when not all of them open; only this display's pins, one kind of layout, no Group mid-change, and why Open all opens nothing, also with an app of the Group open elsewhere; the save's refusals that stay (open apps apart or on another workspace, a pin claiming an app, mixed layouts) and which saved record a closed app keeps (its own Group's, under a renamed app ID too); the pins written under Flow's locks, saving on while they open, and the pins left out said; `GroupClosed` and its answer, the installed and closed flags, Open all and Forget Group; the put-back keeping the mark; the shell's signs, and Open all focusing only after every app came, never opening again and draining actions held back, read from its source (there is no QML harness: the guest smoke is the evidence they work). `tests/keep_work_unit_mutants.py` neutralises each fix in a copy of the tree, names kept and call sites included: all 66 fail a test. The whole suite passes (1492 tests, with `main` e911840 merged in).

**In the guest** (branch at 135b551, `origin/main` e911840 merged in, system `2k663sdx…`, installed with `switch-to-configuration test` inside one hold of the screen lock, main's `zw8dd0xw…` back after, all in `/etc/floe-test/installs.log`; Thunderbird 159 and foot stand-ins as the apps. Main 8acedb2, merged in after, changes only docs: the merged head builds to the same `2k663sdx…`, and main to the same `zw8dd0xw…`):

- `tests/niri_keep_work_smoke.py` passed: the pinned Group made side by side and Notes closed, saving went on with the Group saved whole; Notes back for the Group (**Open missing app**) and the Group stacked again; Notes taken out of the stack, saving paused, and the shell said so in the Island, Quick settings, Log out's footer and the Desk's tagline; a log out and log in set the stale session aside and opened Mail and Studio over Notes, nothing else; Studio and Notes closed, Super+2 opened both in their stack; Mail's entry taken away, its pin said *Not installed*, with **Unpin**.
- `tests/niri_reboot_pins_smoke.py` `prepare`, `logout`, `check --after relogin` and `put-back` passed with saving on: after the log out and log in the pins came back in pin order, then Files and Scratch, focus on Files, the Group bound to its new windows, and `session.json.current` kept (no reboot this time).
- Each fix neutralised in the installed system (the session Python's or the shell's copy bind-mounted over its store path, `__pycache__` removed) failed at its own step: `save-whole` at 1 (*Check side-by-side Groups and pins before saving*: saving paused), `sign` at 2 (`saving_paused` false), `pins-at-login` at 3 (nothing opened), `open-group` at 4 (Super+2 opened nothing), `installed` at 5 (the pin said installed). A first version of the smoke closed Notes with the Group stacked: as Notes had been saved in it before, `main`'s own save kept its record, and `save-whole` passed; the Group is now side by side when Notes closes, the case every save refused.

Not covered: real hardware; a pause from a full disk shown in the Island (the same state, not driven); Teams, ChatGPT and Google Chat as pinned Group apps (the guest's are stand-ins and Thunderbird).

### One owner for the keyboard: ADR-0025 (2026-12-15)

The usability audit's batch 3 (`docs/engineering/USABILITY_AUDIT_2026-12.md`, findings F2, F7, F8, F11, F20, F22 and F30).
[ADR-0025](engineering/ADR-0025-keyboard-ownership.md) amends ADR-0014: every shell surface that takes the keyboard is a
`FloeSurface` (`session/shell.qml`), which carries the keyboard, Escape, click-away, one-at-a-time and the arrows, so no
surface repeats them.

- **Surfaces moved onto it:** the Desk (with Settings), the Overview, Search and Apps, the shortcuts sheet, the Spaces
  switcher, the app menu, the Island, Quick settings (with its pages) and Notifications. Each had its own
  `keyboardFocus`, `takeKeys`, sink and Escape; those are gone, as are the Island's modal surface and the toggles' lists
  of what to close.
- **Findings.**
  - F2 (a panel stays open after a click in an app): fixed. One catcher per screen, 1 px at rest, the whole screen while
    a surface is open; a press on it closes every surface and goes no further.
  - F7 (two surfaces at once): fixed. Opening a surface closes the others, except the declared stacks over the Desk and
    the Island.
  - F8 (the clicked Island takes no keys, and its row no arrows): fixed. A press or a click opens it with the keyboard;
    the pointer at the edge still opens it without, and a press on it then gives it the keys. Left and Right move along
    its row.
  - F11 (Notifications' Tab order and focus after a dismiss): fixed. Tab starts on the newest, *Clear all* and *Close*
    come last, and a dismiss by key puts focus on the next row. Banners still take no clicks: the user decided on
    15 December 2026 to keep them click-through (ADR-0025).
  - F20 (no arrow keys in panels): fixed. Up and Down move between rows and Left and Right within one, by where the
    controls are drawn; sliders, text fields and the choices keep their own arrows.
  - F22 (selected looks like focused): fixed. Selected and open are a filled accent tint with a 1 px edge; the 2 px ring
    is focus only: on the switcher's current card, the Overview's selected card, and the buttons in panels and the Island.
  - F30 (the lock field out of the Tab chain): the field now takes Tab focus (`activeFocusOnTab`). Not tried on screen.
- **Kept:** the switcher's `switcherFocusKey`, the Overview's Enter not reaching Quick settings, the Group card's Tab
  order, and Search's Enter and Shift+Enter (PRs 163 to 165).
- **Tested.** The unit suite passes; `tests/test_keyboard_ownership.py` pins the source (its docstring says so) and
  `tests/test_focus_walk_helpers.py` tests the smoke's rule-7 check on hand-made registries. The behaviour is proved in
  the guest by `tests/niri_focus_walk_smoke.py`, grown with ADR-0025's steps:
  - 15 pairs of surfaces, each checked against Niri's own list of layers (`niri msg -j layers`), and the Desk closing
    what is stacked over it;
  - click-away on six surfaces, with the test terminal reporting clicks, so a click past the catcher fails; a click on
    the Desk under Quick settings;
  - focus back on the Desk's button after Escape in Quick settings over it;
  - the pointer at the top edge with a surface open, Super+B's Island included (a rest opens nothing, a press only
    closes, and Super+B's Island stays open after the pointer leaves the edge); a press far along the edge opening an
    Island that stays open while the pointer rests; the sheet opened over that Island hiding the strip under the
    pointer (no Island once it closes), and the pointer leaving the edge while the strip is hidden (the next rest opens
    one);
  - the arrows in Quick settings and the Island; Escape held on Quick settings' Network page; Escape in the Group's
    name field;
  - Notifications' Tab order, and a dismiss by key and by mouse.

  In the UTM guest on main e911840's installed build (system `zw8dd0xw…`), a development shell of the branch at
  b61144d passed it three times (50 steps each).
  Copies with one behaviour neutralised (its symbols and call sites kept) each failed at their own step: the edge strip
  and disarm copies at 28cdaba (the strip's own leave at b61144d too), the others at 1d118c8 (the code between differs
  only at the top edge):
  - click-away off: *Timed out waiting for quick to close*;
  - the registry closing nothing: *notifications opened over quick … 2 surfaces are open and uncovered at once*;
  - the shortcuts sheet as a plain layer with its own keyboard: *… is not a FloeSurface*;
  - the Desk and the Island moving focus to their sink when the keys come back: *Timed out waiting for focus to go back
    to Desk's Quick settings*;
  - the edge strip left up while the catcher catches: *the pointer resting at the top edge with quick open: open
    ['island']*;
  - a press at the edge disarming nothing: *the pointer still at the top edge after a press closed quick: open
    ['island']*;
  - the strip up over Super+B's Island too: *Super+B's Island 2.5 s after the pointer touched the top edge and left:
    open []*;
  - a strip hidden under the pointer disarming nothing: *the pointer still at the top edge 1.5 s after the sheet that
    hid the strip closed: open ['island']*;
  - the disarm never lapsing: *Timed out waiting for a rest at the top edge, after the pointer left it while the strip
    was hidden, to open the Island*;
  - the Island keeping every surface that can stack on it: *island opened over quick: open ['quick', 'island']*;
  - closing a base leaving its stack: *Desk closed with Notifications over it: open ['notifications']*;
  - Escape repeating while held: *Timed out waiting for Escape to step back from the Network page* (it closed the panel);
  - a dismiss by mouse handing focus on: *A dismiss by mouse left the focus ring on 'Open Focus test: Backup 6 finished'*;
  - the name field not claiming Escape: *Escape in the Group's name field moved focus from 'Rename Group ' to None*;
  - the edge strip hidden over the press's Island too: *the pointer resting at the top edge after its press opened the
    Island: open [], not ['island']*.

  On the branch's installed build at 9636489 (system `0324zvck…`) the search installed smoke passed three times, and at
  b61144d (system `j2sr5srd…`) once more. The device-Island smoke on b61144d's shell (`FLOW_SHELL`) passed all 12 of
  its checks in two runs; in the installed run it passed the first four and then timed out waiting for the Overview to
  close after Escape, and the rest failed after it. The same timeout came once in two runs of main's installed shell,
  so it predates this change. The Desk/Overview smoke passed all 54 checks on both installed builds. Both smokes then
  fail on teardown, where a `trial_log app-closed` process outlives the isolated state, as on main's build. Screenshots (development shells of main 4d7fdf5 and the branch at 0f9374e):
  `docs/screenshots/2026-12-15-keyboard-ownership/`.
- **Removed after the guest showed it did nothing:**
  - A registry that recorded each surface's opener and focused it again. With it neutralised the focus walk still passed:
    each surface is a window of its own and keeps its focused control while another has the keyboard. What focus return
    needs is that a base not move focus to its sink when the keys come back.
  - Letting a click on the Desk under a panel reach the Desk's own Island: the panel covers that Island, all but 8 px.
  - A second disarm of the strip, as it hid: Qt's leave reaches the strip first and disarms it, so with the second
    neutralised the walk still passed.
- **Not covered:** the app menu's click-away and Escape (the IPC can't open it); the lock's Tab chain on screen; a text
  field keeping the arrows in a surface that has them (the Wi-Fi password and the PIN field: the guest has no Wi-Fi, and
  the PIN form was not driven); rows told apart by overlap rather than by centre (no row in the guest differs between
  the two); focus return on the Island (the walk checks the Desk's); a second screen's edge while an Island is open
  (the walk drives one screen); touch; real hardware. Left as they were: the
  hand-kept lists of open surfaces beside the registry (`otherSurfaceOpen`, `restingView`, `islandHeld`), which decide
  other things than which surface has the keys.

### Under a stream of compositor events (2026-11-22)

The shell coalesces the refreshes Niri's events ask for: 150 ms after the last event, at most 1 s after the first unanswered one, and at least 0.5 s after the previous refresh. A window whose only change is its title is relabelled from the event, with no `flow-spaces` run. The new title shows at once, then at most once a second. `flow-spaces` reads Niri over one socket connection, and the helpers run compiled bytecode from the store, so `refresh` and `observe` dropped from about 66 ms to 22 ms. `flow-search` observes instead of refreshing. The opt-in app menu asks for the focused app's identity when focus moves, not every 1.5 s. Automatic layout runs when a Group does not suit its display's orientation, not every 2 s.

`tests/niri_performance_smoke.py` measures it in the guest. Main failed 10 of its 17 checks:

- At idle it ran 30 `flow-spaces` and 40 `flow-appmenu` in 60 s.
- A title changing every 0.3 s caused 37 refreshes, 32% of a core in children.
- Under faster titles, and under fast focus changes, the shell's state was fresh only every 2 s. That was the automatic-layout poll, and only because a shaped Layer was open.

The 2026-11-22 change passes all 17. With each fix neutralised in turn, the smoke fails. The numbers, the method and the review that shaped it are in [Performance](performance.md#under-a-stream-of-compositor-events-2026-11-22).

### Startup, many spaces, frames and HiDPI (2026-11-22)

`tests/niri_scale_probe.py` measures what phase 3 of the performance plan asked of real hardware, on whatever runs it: startup, idle frames and wakeups, the shell with 5 and 24 spaces, the frames each surface draws as it opens and closes (from Qt's own render-loop log), and Overview's snapshot. Only the UTM guest has run it. There, idle draws nothing and the shell wakes less than once a second; 24 spaces stay within every budget, and with Overview open at 4K the shell held 180 MB, as on main. On a 3840 × 2160 display at scale 2, Overview took 347–414 ms against its 200 ms budget, because `grim` scaling the snapshot down cost twice the capture. Snapshots are now taken at the display's resolution and decoded small: 179–218 ms. The shell also connects to its controller when the controller says it listens, not on a 250 ms timer (now a one-second fallback), so startup shows every space 110–150 ms sooner. Quickshell builds a layer-shell window afresh each time it shows; that costs the render threads 10–23 ms per opening in the guest and was left alone. Details: [Performance](performance.md#startup-many-spaces-frames-and-hidpi-2026-11-22).

### Background work: snapshots and automatic saving (2026-11-23)

Two jobs repeated while nothing changed. A settled space was taken again on every arrival, at 16 ms of `grim` at 1280 × 800 and 87 ms at 4K. With automatic recovery on, `flow-recovery auto-save` ran every 30 s, at about 59 ms of CPU each: 0.2% of a core, about what the idle shell itself spends. Now a settled space is taken again only when its picture is over a minute old or of another look of the space. Automatic saving is now the resident controller's, in its own process: 2 s after a refresh Niri's events or an action asked for, never sooner than 30 s after the previous save, and without writing a snapshot that has not changed. A save costs about 1 ms of CPU instead of 57 ms, and no process. `tests/niri_background_smoke.py` measures both in the guest. Main fails two of its nine checks: 5 snapshots on a second walk through unchanged spaces, and 2 saves in 65 s with nothing changed. This change passes all nine, and each fix, neutralised, fails its own check. Details are in [Performance](performance.md#background-work-snapshots-and-automatic-saving-2026-11-23) and [its next section](performance.md#automatic-saving-in-the-controller-2026-11-23).

### Hidden surfaces and the busy indicator (2026-11-22)

An activity without a known amount kept the shell at a fifth of a core for as long as it lasted, even under Overview: its breathing dot advanced on every frame at the guest's 120 Hz. The shared busy clock now runs only while a busy indicator is on screen: an island whose dot breathes in a window that is shown (the work island, Overview's or Desk's), or Desk's sweeping bar. It steps every 80 ms for dots and every 16 ms for the bar, by elapsed time. That is 2.7–3.1% of a core with the island showing the activity, and 4.7–4.9% in Overview, which shows its own island.

Desk, Overview, the switcher and the Notifications panel no longer build their lists while hidden, so a state push rebuilds only what is on screen. Under focus changes every 0.25 s the shell's CPU went from 6.2–7.1% to 1.1–1.2%. Overview builds its cards during the snapshot it takes before showing. Its first frame shows every card's snapshot whether it opens from the work view or from search (screenshots in `docs/screenshots/2026-11-22-overview-first-frame`). The windows were not moved into `LazyLoader`s: that would save at most 11 MB of 175 while they are closed, and rebuild whole windows on every open. Details: [Performance](performance.md#hidden-surfaces-and-the-busy-indicator-2026-11-22).

### A resident controller (2026-11-22)

`flow-controller` holds Flow's state for the session ([ADR-0011](engineering/ADR-0011-resident-controller.md)). The shell starts it. It reads Niri's event stream from Niri's socket into the ADR-0004 projection, refreshes Flow's state in-process when the events ask for it (about 6 ms, where a `flow-spaces` process took about 20), and sends it to the shell and the Platform API. The shell has no event stream of its own and starts `flow-spaces` only for actions. The API reads state and `Changed` from the controller, and falls back to `flow-spaces observe` and its own stream when no shell runs. Under focus changing every 0.25 s the helpers' CPU fell from 8.5% of a core to 1.1%. Every guest smoke that can run in the guest passed with it, the Flow API smoke through both of the API's paths. The two-display smoke needs a second active output, which the guest lacks. A real reboot was not tried. Numbers: [Performance](performance.md#a-resident-controller-2026-11-22).

### Search opened again during a slow listing (2026-11-22)

Each opening of search lists the results again, since windows may have closed. There was one listing process, and an opening while it still ran started none, so the panel showed that listing's answer: what was there before. The shell now starts a listing per opening. A listing still running gets SIGTERM, and its answer is dropped: only the newest is shown. A stopped listing's output ends at once, empty, which without the check would have said that search failed while the new one was still looking. SIGTERM stops `search.py`, not the `flow-spaces` it started, which finishes under `spaces.lock`; the new listing's waits for it. Since 2026-11-22 that is `flow-spaces observe`, which only reads (see *Under a stream of compositor events*); it was a `refresh`, which could reconcile pins and write state.

`niri_search_smoke.py` has a step for it. Its stand-in `flow-search` answers with the rows as they were when it started, after a delay. Search opens during a 4 s listing of a window since closed, closes, and opens again while the new rows take 2 s. Every view in the next 6 s must say *Looking…* or show the new rows, and only the new listing may finish. The step runs again with an old listing that ignores SIGTERM and answers after the new one: its answer must be dropped too. In the guest both pass, and three mutations of the shell each fail: the old single listing (the closed window came back), taking every listing's answer (the late answer replaced the new one), and not stopping the old listing (two finished).

A NEMESIS review found the first version's lifecycle bookkeeping built for an event order Quickshell 0.3.2 does not have (its `onFinished` always ends the stream before `running` turns false), and its docs claiming the whole listing stops. The lifecycle is now one handler and the docs say what SIGTERM stops. Not covered: that a finished listing's Process is destroyed; nothing counts them, so a leak would not fail the test.

### Moving along a row in Overview (2026-11-21)

Niri has no binds that apply only in Overview, so plain arrow keys cannot move through a display's row of spaces there. What does:
- **Super+Left/Right:** Flow's space navigation keeps Overview open. In the guest, with three apps in a row, it moved from the third to the second, then the first.
- **Super+wheel, in every direction:** a step along the row. Down and right go to the next space, up and left to the previous; a display's spaces are one row, so vertical scrolling has nothing else to do.
  - Each notch goes through the running shell's `navigate` IPC call, which drops a notch while a step is running or queued, so a fast spin never queues moves that keep going after the wheel stops.
  - Niri's documentation says Overview takes Mod+wheel binds without the modifier held, and Flow's Mod is Super, as on a TTY. So a plain wheel should step there too. That is unverified, because the guest has no input injection. Niri 26.04 validated the binds.
- **A touchpad:** it scrolls Overview with Niri's own gestures.
- **The work indicator:** it stays visible in Overview, with its arrows and position (02 / 05), for a pointer or a finger. With a Layer focused, Overview shows the arrows instead of the Layer's actions.

`test_overview_navigation.py` checks that every wheel direction is bound and enabled, goes through the shell with a short cooldown, and that a notch is dropped while a step is in progress. It also checks that the indicator and both arrows stay in Overview; seven mutations each fail it.

### Shell visual polish (2026-11-21)

The shell's controls follow one system instead of one bordered rectangle:
- **Buttons** come in four variants: secondary, primary, quiet and danger, plus plain inside cards. A selected button has a leading dot, a 2 px border, a heavier label and "Current" as its accessible description, so selection never depends on tint alone.
- **Borders and targets:** functional borders stay at full token strength (3:1), except Desk's glass controls (see *The prototype's Island and Desk* below). Quiet buttons rest on a soft tint, so they read as controls on touch screens without hover. Every target is still at least 44 px.
- **Focus** is a 2 px ring 3 px outside the control, concentric with it. Clipped panels keep 4 px inside the clip, so rings stay whole.
- **Capsules:** the work indicator is a capsule bar; its 44 px buttons draw 36 px capsules, concentric with the bar. (The island was one too, until it became a tab: see *The prototype's Island and Desk* below.)
- **Radii** are on the token scale: cards 20, panels 14, controls 10, with in-card controls concentric with their card.
- **Type** follows the scale (11/12/14/16/18/32/52), with 13 px kept for compact labels in the island and cards, and weights 500–600. Desk's display headline is the one exception, sized to the screen (see below). Clock, percentages and counts use tabular figures.
- **Icons:** line icons for notifications, quick settings, search, chevrons, close, plus and minus are drawn by the shell. They use multisampled geometry because curve-rendered strokes break up under virgl. Only buttons with a glyph load one.
- **Motion** uses the brand's quick (120 ms) and standard (220 ms) tokens and its standard curve. A *Reduce motion* setting in Desk makes every change instant, because Linux gives Quickshell no system signal for it. All "busy" indicators share one clock, so a card rebuilt by an activity update continues its sweep.

Surface by surface:
- **Appearance and accent colour** ([ADR-0024](engineering/ADR-0024-theme-and-accent.md), 13 December 2026; outside ADR-0020's trial bar, done at the user's request):
  - Desk → Settings chooses *Dark · Polar Night* or *Light · Arctic Daylight* and one of seven accent swatches (Sea glass, the default, then Fjord, Lichen, Aurora, Heather, Cloudberry, Slate). Quick settings has a *Dark mode* switch.
  - Each swatch is solved to Sea glass's contrast on the hardest surface, so it is as legible as text, focus ring, border and filled button in both appearances; `tests/test_floe_theme.py` checks every pair. It replaces `accent`, `accent-strong`, `focus`, `border-strong` and the band's focus; danger, warning, success and the in-use glyphs keep their colours.
  - `floe-appearance.ini` keeps `accent=`; the shell writes it before it runs `flow-niri-appearance` (Qt's Settings delays a property's write, which had left Niri one change behind since the appearance switch existed). Niri's focus ring takes `niri-<mode>-<accent>.kdl`, the lock `FLOW_LOCK_ACCENT`, and apps GNOME's `color-scheme` and `accent-color` through the portal.
  - The token check fails on any colour literal, colour function, colour name or swatch read in `session/*.qml`.
  - Guest (`tests/accent_shots.py`, 2026-12-13): clicks on a swatch, the Light choice and Quick settings' switch reached the shell, the file, Niri's link, GNOME's keys and the portal; every accent in both appearances on the Island, Quick settings, Desk, its settings, the Overview, Search and the in-use capsule; the choice kept through a shell restart and a reboot; with FloeTheme's accent and focus neutralised the same clicks fail. Screenshots in `docs/screenshots/2026-12-13-accent`.
- **Niri and the lock screen follow the appearance switch** (audit UI-04). The theme generator writes `design/generated/niri-{dark,light}.kdl` and `swaylock-{dark,light}.conf`, so `session/niri.kdl` holds no colour of its own:
  - **Niri colours:**
    - the focus colour for the active ring
    - the functional border for the inactive one, which marks the focused window of an unfocused display, where focus returns
    - the canvas behind workspaces
    - the selected-surface tone for the Overview backdrop: calm and distinct (1.6:1 against the workspaces in Polar Night, 1.1:1 in Arctic Daylight). A 3:1 backdrop needed the functional border, a mid sea-grey that broke Polar Night's near-black, and it was rejected on 2026-11-21. Workspaces are told apart by their windows and a workspace shadow that the generated files pin, coloured from the appearance's ink. This is a deliberate exception to the audit's 3:1 rule for targets, also listed in `design/ACCESSIBILITY_AUDIT.md`.
  - **How Niri follows the switch:**
    - `niri.kdl` includes Polar Night, then optionally `~/.config/flow/niri-appearance.kdl`.
    - `flow-niri-appearance` (`session/flow-niri-appearance.sh`) keeps that a symlink to `/etc/flow/niri-<mode>.kdl`. It reads the mode under a lock when it runs.
    - The installed shell runs it at startup and on the Desk switch. A development shell never does.
    - Because it is a link, it follows upgrades and rollbacks: a generation without the target leaves a dangling link, which the optional include treats as missing. Niri reloads when the link changes.
  - **The lock screen:** `flow-lock` picks the matching swaylock file (since 2026-12-05 for its swaylock fallback; Flow's own lock reads the same setting, see *Flow lock*):
    - the canvas, with a quiet ring
    - the accent while typing and checking, danger for a wrong password, warning for Caps Lock
    - a themed keyboard-layout label

    A user's own swaylock configuration takes precedence. The colours are no longer on the command line. swayidle runs its commands through `sh`, where a word starting with `#` begins a comment, so a token colour there would silently have stopped locking.
  - **A user's own Niri configuration:** `~/.config/niri/config.kdl` replaces Flow's, so the switch only reaches it if it adds `include optional=true "~/.config/flow/niri-appearance.kdl"`.
  - **Tests:** `test_compositor_appearance.py` covers:
    - the generated files, role by role and for contrast
    - that every swaylock option exists in swaylock 1.8.6, which stops reading a configuration at an unknown line
    - the include order and path, and that the installed shell syncs at startup and on the switch
    - the sync script run for real in a temporary home, including leftovers and an old copy
    - the lock wrapper with a stand-in swaylock (since 2026-12-05 `test_flow_lock.py`, see *Flow lock*)

    Thirteen mutations of the wiring each fail it.
  - **In the guest (generation 17):**
    - Niri validated the configuration, and the shell set the link at startup.
    - With the appearance file set to light and the shell restarted, the link moved and Niri switched to the light colours. Setting it back to dark did the reverse.
    - The setting was restored byte for byte.
  - **Not exercised:** the lock screen itself, because unlocking needs a password typed (since 2026-12-05 the guest smoke unlocks through a test-only PAM service, see *Flow lock*).
  - **Not yet effective:** swayidle is a Niri startup command, so its new lock command applies from the next sign-in.
  - **Focus ring:** one colour cannot stand out against both light and dark app content.
  - **CI:** it evaluates no Nix, so the module is only checked when the guest builds it.
- **fuzzel** (the old app launcher and search) was themed from the same tokens too; that went with `flow-apps` on 2026-11-22.
- **Desk:** a larger search field, pins as cards, activities as cards with a progress track, and tools sized to their labels.
- **Switcher:** a rounded bottom sheet. Each space is a card, and a Group's actions sit in a two-column grid with *Dissolve* as the danger action.
- **Quick settings, notifications and the toast** are rounded panels.
- **Narrow screens:** the work indicator rises above the bottom controls instead of overlapping them, below 560 px, or below 900 px when a Layer is active. That overlap predates this pass. The Layer label is dropped, and Layer controls wrap.

Screenshots were taken before and after in the guest with a development shell, on an isolated runtime directory and state, with the installed shell paused and respawned. They cover the work view, switcher, Desk, Desk settings, quick settings and a focused Layer at 1280×800 in both themes, and the work view, switcher, Desk and a Layer at 320×512 portrait. The output's transform and scale were restored. All eleven guest smokes passed against the polished shell, and real state files were unchanged.

A NEMESIS review of the first version found these problems, which the second version fixes:
- Desk's busy bar restarted on every activity update.
- Borders dropped below 3:1 through reduced opacity.
- Selection was shown by tint alone, and buttons that open panels were marked "Current".
- Focus rings were clipped in panels.
- Labels were cut off, and an accessible name did not contain its visible label.
- The Layer's Close lost its word.
- Radii and type were off the token scale.
- The sheet had a drag handle without a gesture.
- The Mute button kept its label once audio was muted.
- The shared busy clock ticked while nothing visible used it.

**Keyboard and screen reader (2026-11-21).** `tests/niri_focus_walk_smoke.py` checks the shell's keyboard focus and what it tells screen readers. `tests/run_focus_walk_smoke.sh` runs it from a checkout, in a Niri session where Flow is installed and its shell stopped. It drives the keyboard with `wtype`, through Niri's virtual-keyboard protocol, and takes screenshots with `grim`, which leaves the clipboard alone. Flow's module installs `grim` but not `wtype`. In the UTM guest, the machine configuration (`/etc/floe-test`, outside this repository) gained `wtype` in generation 20 and `grim` in generation 21, because the guest's installed Flow predates the module's `grim`. Those generations are kept as guest tooling.

**What it opens.** On the output's empty workspace it opens its own Foot window and six more, two of them stacked in one column, so the switcher has six cards in a scrolling row, one with two members. It sends eight notifications, which overflow their panel. Then it opens, in turn:
- Desk, without and then with its settings;
- Overview, where Tab goes through the Island and the tools (the cards are chosen with the arrow keys);
- search, where focus starts in the field;
- the Spaces switcher, first with the test's window as the current space, then with it as a Layer, then with a Group of three apps current;
- Quick settings;
- Notifications.

**What it checks on each surface:**
- **Tab and Shift+Tab** go round every enabled control. The test decides which controls Tab must reach, not the shell: every enabled control, except a list the test names (Overview's edge rails), which must stay out of the Tab order. Each step must land on the next control in reading order that is enabled at that moment: rows top to bottom, with a switcher card's controls as one block, and in a Group card each app's column (the app, then its own ↑ ↓ × below it) as a block of its own. That is the accessibility tree's order (Qt's item order), and it keeps each move button next to the app it moves (WCAG 2.4.3); the columns stand 12 px apart, three times the gap inside one, so they show as columns. The smoke checks each such block against the layout: one app with only its move and remove buttons under it, inside its card, the columns side by side and at least three times as far apart as the buttons inside one. It also checks that a stacked card's apps are not such blocks: they are read along the card's row. Once the card row scrolls, its "‹" button becomes enabled. If the controls change during a walk, the walk fails.
- **The focus ring** surrounds the focused control in the `focus` token, and no other control has one. Screenshot pixels are sampled where the design puts the ring, which the test holds: 3 px outside a button, 1 px inside an Island pill, 1 px outside a switch's indicator, at a text field's edge. Surfaces are placed from the anchors and margins the shell reports.
- **Return and keypad Enter** activate the focused control: they open Desk settings, toggle a switch both ways, move Overview's selection, close the switcher, search and Quick settings, and dismiss a notification.
- **Escape, or Return or Enter on Close,** shuts the surface. Keys then reach the app and focus is back on it, and no key reached it while the surface was open.

**Over AT-SPI.** Accessibility is switched on the way a screen reader does it, through `org.a11y.Status`, not forced in Qt. On every visible surface, including the Island and the work indicator, the smoke checks that:
- each button and switch has a name containing the text it shows (WCAG 2.5.3). Names are compared as normalised strings from a word start, so "Pin" is not found in "Unpin", but a label the shell cuts short still matches;
- selected controls, and cards that show "Current", are described as "Current";
- buttons whose panel is showing are described as "Open";
- activity chips in the Island and in Desk are progress bars;
- every other button it exposes (Overview's cards, search results, the home indicator) has a name.

The shell's read-only `controls` IPC call reports what each control shows. Qt exposes only controls in view, so a control scrolled out of view is checked when it takes focus. `test_focus_walk_helpers.py` checks the smoke's own judgements in CI: label matching, reading order and screenshot decoding.

**Defects it found, now fixed:**
- **No accessibility bus.** The Flow module did not enable at-spi2-core, so on an installed Flow no screen reader could reach the shell or apps, nor could the opt-in app menu. The module now enables it, and CI's `checks.module` asserts the evaluated setting, so another module that forces it off fails the build.
- **Return did nothing on a switch.** Qt's Switch toggles only on Space. Now Return and Enter flip it once, even when the key is held.
- **Clipped or hidden focus.** A control scrolled into view sat flush with the clipped edge, so its ring was cut off (Save session at the bottom of Desk). Quick settings and Notifications never scrolled to the focused control at all. One `reveal` now scrolls every view around a control that takes focus from the keyboard, keeping 8 px clear: Desk, the switcher and its row of cards, and both panels. It replaces some 60 per-control handlers, main's new Desk included.
- **A focused unnamed panel.** Quick settings and Notifications scroll in a ScrollView, a focus scope that reported focus along with the control inside it. Screen readers now skip it.
- **Focus dropped by background work.** Session recovery and most switcher actions were disabled while `flow-spaces` ran, including the periodic refresh (every 30 s, and after Niri events) and automatic layout (then every 2 s while a Group asked for it; since 2026-11-22 only when a Group does not suit its display), and while automatic recovery ran. A focused control that turns disabled loses keyboard focus. Neither now disables them:
  - space actions queue behind a refresh;
  - `flow-recovery` waits for `flow-spaces` on `spaces.lock`;
  - space actions also queue behind automatic layout and automatic recovery, and run when they end;
  - Save session, Restore session and the recovery switch refuse while automatic recovery runs and say so (the switch flips back);
  - renaming a Group no longer refuses during a refresh.
- **Names without their visible label:**
  - the Desk wordmark ("Return to work" for "floe.");
  - Desk's search button;
  - the volume steps;
  - Make Layer;
  - Make space and Add to Group on Layers, in the switcher and the work indicator;
  - Overview's Open selected and Pin space;
  - the appearance switch, whose label changed with its state. It now always reads "Arctic Daylight · Light".

  Names in states the smoke does not reach were fixed the same way but are not checked:
  - Pin here and Make this the main display;
  - a Group's window buttons, now named by the app they show;
  - a side-by-side Group's ‹ › and Stack buttons, and Keep new app order;
  - repair actions.

  Add to Group on a card now shows the whole app name, elided, instead of a 24-character cut that the name could not contain.
- **"Current" missing.** The current space's card showed "Current" but did not report it to assistive technology.
- **Search field:** it showed no focus at all. It now draws the 2 px ring at its edge, as the Group name field does.
- **Overview's edge rails:** they sat half off the screen, so their rings could not be whole. They are now for a pointer or a finger only, hidden from screen readers. The keyboard and screen readers have the arrow keys and the tools' ← →.

**Shown to fail.** The final smoke was run against copies of the shell, each with a line or two neutralised. Every copy failed, at the check that covers its change.

Thirty copies were cut from the shell at commit a2f6499. The shell's later changes touch none of the lines they neutralise: the recovery switch, queuing behind automatic work, automatic layout, and the Group name field's pointer guard. The thirty were:
- **Names (one copy):** eleven name fixes and the card's "Current" reverted together. All twelve were reported.
- **States:** "Open" dropped from open buttons, which predates this work (five reports), and separately "Current" dropped from selected ones.
- **Progress roles:** removed from the Island's chip, and separately from Desk's cards.
- **Switches:** Return doing nothing, and a switch that does not scroll itself into view.
- **Scrolling:**
  - no room kept for the ring: Desk's foot;
  - no sideways scrolling: the switcher's last card;
  - no scrolling in the Notifications panel: Tab then moves focus out of view, where AT-SPI does not expose it.
- **Unnamed panels:** the ScrollView of Quick settings, and separately of Notifications, exposed again.
- **Rings:** hidden, always on, in another colour, drawn inside the button, missing from the search field.
- **Tab:**
  - one Quick settings button taken out of the Tab order;
  - every button taken out;
  - an Overview rail put back in;
  - Return doing nothing on a button;
  - a Tab detour (`KeyNavigation.backtab`, which Qt mirrors onto the other control's Tab);
  - Desk's tools laid out right to left while Tab goes left to right.
- **Closing:** Escape doing nothing on each of the six surfaces, and Quick settings handing focus to another window as it closes.

Two more copies were cut from the final shell:
- **Shift+Tab only:** a detour on the backward step alone. It failed in the Shift+Tab walk.
- **Rails exposed:** Overview's rails visible to screen readers again. They were reported.

**CI tests and the module assert.** `test_focus_walk_helpers.py` was shown to fail when:
- labels matched inside words, `%` was dropped, or case was kept;
- a row was not sorted left to right, or items joined rows by their top;
- cards were ignored;
- the ring was sampled with a looser band, or a PNG filter was decoded wrongly.

The `checks.module` assert was built in the guest (aarch64). It passed on this branch, and failed at the assert both when the module's line was deleted and when the test configuration forced at-spi2-core off.

**Not shown to fail:**
- **Things the guest does not have or stage:**
  - Quick settings never overflows in the guest, so its scrolling is unproven;
  - keeping controls enabled through background work, and queuing behind it, would need races the smoke does not stage;
  - the held-key and pointer-focus guards need a held key and a pointer.
- **The leak check:** no key reaching the app while a surface is open. A mutation that lets keys through stops focus moving first.

**Guest check of the module (19:27 UTC).** A build of this branch, main's #19 included, was activated in the guest without a new generation. `org.a11y.Bus` was then activatable on the session bus, and the final smoke passed through `run_focus_walk_smoke.sh` with no extra bus configuration. The previous system was activated again afterward.

**After main's #21 (system panels).** #21 rebuilt Quick settings and Notifications as system panels with rows, a volume slider and their own scrolling to the focused control. After merging it:
- **Shell:** the panels' ScrollView is hidden from screen readers again, and the `controls` call reports the rows and the slider with their rings.
- **Smoke:** it holds their ring positions too, and accepts a hint as a description (the Network row's "Choose a Wi-Fi network") where no state applies.
- **Result:** the unmutated smoke passed on the merged shell. The mutations above ran before #21, so the copies aimed at the old panels (their ScrollViews, and scrolling in Notifications) prove the shell they ran on, not #21's panels. They were not rerun.

**Three quirks of the guest shape the smoke:**
- **Stale keymaps.** Niri does not resend a virtual keymap equal to the previous one, so a client that took focus in between reads the keys with the physical keymap (Tab arrives as Escape). The smoke sends a lone Shift or Control first, alternating, so every call's keymap differs.
- **Shift+Tab is Tab with Shift.** wtype's keymap has no ISO_Left_Tab, so Qt receives Tab with Shift held where a real keyboard sends Backtab. Qt's focus chain treats both as a step back, but a handler for Backtab alone would not see the smoke's key.
- **No audio.** PipeWire does not reach a shell with its own runtime directory, so the volume steps were disabled: their names were checked, but they were not walked.

Not verified:
- **A running screen reader:** the accessibility tree was checked, but Orca was not run, so speech and focus announcements were not heard.
- **The opt-in app menu:** the smoke does not open it.
- **A Group card's other states:** the smoke's Group is stacked, so a side-by-side Group's ‹ › and Stack buttons are never shown. It presses no ↑, ↓ or ×, so the order never changes and Keep new app order never appears.
- **Focus lost when content is rebuilt or a control disables itself:**
  - A window title that changes rebuilds the switcher's cards.
  - A space action started from the keyboard disables the cards until it ends. On Desk, Pin current space, Make this the main display, Pin here and the pin edit buttons disable themselves while their own action runs, and the pins are rebuilt, so reordering pins from the keyboard loses focus at every step.
  - A successful Group rename hides the rename row.
  - Overview's ← → and the switcher's ‹ › disable themselves at the row's ends.

  Each drops the focus of the control involved.
- **Touch and 200% text.**
- **Manrope:** the brand font is not installed in the guest, so the wordmark uses Noto Sans.

### Installed generation (2026-11-21)

The UTM guest now runs Flow from an installed NixOS generation built from `main`, not only from a development copy:
- **Build:** the guest's machine flake (`/etc/floe-test`, with Flow as a path input) built generation 5 from main at a416d04, and later generations 6 to 11 from this branch. Both flakes pin the same nixpkgs, so each build compiled only Flow's own derivations and downloaded nothing. Builds in the guest pass `--option ssl-cert-file /etc/floe-test/host-trust.pem` to reach the binary cache. The guest copy of Flow from 18 November is kept as `/etc/floe-test/flow.prev-2026-11-18`.
- **Activation:** before each switch, `switch-to-configuration dry-activate` listed what would change. A switch reloads the D-Bus broker and restarts polkit, which leaves the session running. Generations 1 to 4 remain for rollback.
- **Installed API:** the installed `flow` CLI reported API version 1.2. Its first call started `flow-api.service` by D-Bus activation. An activity started by the installed CLI showed in the installed shell's island and ended at end of input. A switch that changes the service restarts it, as `switch-to-configuration` does for any changed user unit; apps' activities end with the old process.
- **First run:** the first run of the new `spaces.py` on the real state added display numbers (`"number": 0`) to `spaces.json`. That one-time upgrade is why the real `spaces.json` checksum changed. The one real pin was kept.

**The installed shell after a switch.** The first switch left the old shell running, for two reasons:
- **Reloads fail:** Quickshell 0.3.2 cannot reload a configuration that adds an inline component. The reload fails with "X is not a type", soft or hard, and the old configuration keeps running. Generation 5 added several inline components.
- **Reloads are unreliable:** its file watching noticed the generation 4 → 5 switch but not 5 → 6, so even a reload that would work may never happen.

So the shell is now the `flow-shell` user unit instead of a Niri `spawn-at-startup` command:
- **Lifecycle:** it is wanted by and part of `niri.service`, so it starts with a Niri session and stops with it, and never starts in the Plasma fallback. A Niri started some other way (from a TTY, or nested) gets no shell; Flow needs the `niri.service` session that `niri-session` starts.
- **Failures:** it restarts on failure two seconds apart, and gives up after five starts in a minute.
- **Environment:** its launcher takes `PATH` from the user manager, which holds the login session's environment because Niri imports it. Before this, a NixOS unit's own `PATH` would have dropped `~/.nix-profile/bin` and the like for every app opened from Desk or search.
- **Restarts on a switch:** its restart triggers are the shell's files (one store directory, also installed as `/etc/flow`) and the Quickshell package. A switch therefore restarts it when either changes, or when its launcher does (a change to coreutils, procps, gnused or systemd also counts), as `switch-to-configuration` does for any changed user unit. The installed shell turns Quickshell's file watching off, so it never half-reloads; a development shell keeps live reload.
- **Apps get their own scopes:** the unit sets `FLOW_APP_SCOPES=1`. Every launch path then starts the app with `systemd-run --user --scope`: the shell's own launches, search, and the `gio launch` of opening a Layer, a missing Group member or a restored session (`session/launching.py`). So apps are never part of the shell's unit, and stopping or restarting the shell, or a limit on it, never touches them. `KillMode=process` stays as a safeguard for any path that misses a scope. Development shells and tests launch directly.
- **First switch:** a switch does not start a new unit wanted by `niri.service`. Per-user activation therefore starts `flow-shell` while Niri runs, but only if the unit has never run under this user manager, so a user who stopped it to run a development shell keeps it stopped. The launcher first ends any older installed shell, matched by its command line with or without the store path, and waits up to five seconds for it to exit. That also ends a test shell someone started on `/etc/flow/shell.qml`.
- **Rolling back** to a generation from before this one stops the `flow-shell` unit, and that generation only starts its shell when Niri starts. Sign in again after such a rollback.

Checks in the guest, generations 8 to 11 and a cold start:
- The first switch to the unit replaced the shell Niri had spawned with one shell under `flow-shell.service`.
- A switch whose only change was one line in the guest's copy of `shell.qml` restarted the unit. The new shell answered IPC, and a Foot window opened through the shell (in the unit's cgroup) kept running.
- Switching back restarted it again, and re-activating the same generation left the same process running.
- After a clean power-off and cold start, automatic login started Niri, and `flow-shell.service` started the shell by its store path. IPC worked, and no system or user units failed.

The API smokes now ask the bus driver for the name owner's PID and require it to be the service they started. An installed Flow puts an activation file for `io.github.mattonik.Flow1` on every session bus, including `dbus-run-session`'s private one, so a call there starts the installed service. Also, `busctl list` lists activatable names, so the old "name is owned" check was always true.

Not covered:
- Two Niri sessions of one user: the launcher keeps one installed shell per user.
- A switch while Desk or a menu is open: that switch closes them, because the shell restarts.
- A real Quickshell upgrade.
- Startup's `watchFiles` switch has no automated test. A development copy that sets it unconditionally did not reload after an edit, while an unchanged copy did. The `/etc/flow` condition itself relies on Quickshell's `shellDir` not resolving symlinks; Quickshell 0.3.2 does not.

Limitations: An older generation rejects a `groups.json` that contains a Group of three or four apps, which stops every `flow-spaces` call; dissolve or shrink such Groups to two apps before rolling back. Touch, physical rotation and real hotplug remain open.

### Pointer in the guest tests (2026-11-22)

The guest tests could type with wtype but not point, so every hover, click, swipe and wheel check above was marked *not verified*. They now have a pointer:
- **`flow-pointer`** (`tests/flow-pointer/flow-pointer.c`, the flake's `packages.aarch64-linux.flow-pointer`): a small client of Niri's `zwlr_virtual_pointer_v1`, as wtype is of its virtual keyboard. One call runs a gesture: absolute moves, press, release, click, wheel notches and waits, so a drag keeps its button held. Every step is checked before it connects, so a typo moves nothing, and a lost connection fails the call rather than passing as a move. It is test tooling: the module does not install it. CI builds it, and the build's own check runs nine bad calls and one good one without a display.
- **Why not wlrctl:** it can move, click and scroll, but cannot hold a button, and the home indicator's swipe needs one held. It also moves only relatively; Niri's mapping of absolute motion onto the layout of every output (the area `tests/pointer.py` computes from `niri msg outputs`) reaches any display directly.
- **First probe:** before `flow-pointer`, wlrctl's relative moves showed that Niri accepts a virtual pointer and does not accelerate it (`docs/screenshots/2026-11-22-pointer`). `flow-pointer` sends absolute positions only, so acceleration does not apply to it.
- **Targets:** the shell's new `pointer_target` IPC call reports where a named item is: its rectangle in its layer window, the window's size, anchors, margins and screen, and what the item shows of the pointer: a home indicator lit (full width, accent colour), a search row tinted, a banner held. That is the drawn state, not Qt's: a binding that stopped drawing the hover would fail the checks. `tests/pointer.py` turns the rectangle into a point on the layout, as the focus walk places its controls, and moves onto a target and waits for it to show the pointer before every click, so no click lands on a surface that is not on screen yet. A search row scrolled out of view reports no target. `test_pointer.py` covers that arithmetic, including a second screen and outputs left of and above the origin.
- **The pointer is parked** 8 px in from the layout's bottom left corner, where the shell has nothing to hover, when a test starts and when it exits, failed or not: the pointer stays where a gesture left it, across runs, and one left resting on a banner held the next run's first banner. A run that is killed cannot park, but the next one starts by parking.
- **The installed shell must be stopped** for these tests. Its home indicator, island and banners sit where a development shell's do, so a click could reach either; `Pointer()` refuses to start otherwise. The banner and prototype-surfaces tests did not need that before, and all three now need `flow-pointer` on PATH.

What the pointer now checks, each with a development shell in the guest:
- **Search (`niri_search_smoke.py`):** only the row under the pointer is tinted; a click on the third row opens that row, not the chosen first one, so a click is told apart from Return; a click on the shade outside the palette closes search and opens nothing.
- **Banners (`niri_notification_banner_smoke.py`):** the pointer resting on a banner, from 2.5 s into its 5 s, holds it for 7 s, and it goes 5 s after the pointer leaves, so its count starts again rather than resuming; a click runs the default action (`ActionInvoked`, read from a monitor on the test's private bus) and opens no panel, or opens the panel when there is none; × dismisses it (`NotificationClosed`, reason 2) without running the action.
- **Home indicator and Overview (`niri_prototype_surfaces_smoke.py`):** the home indicator lights under the pointer; a tap opens Overview, a tap on Overview's goes on to Desk, and a tap on Desk's returns to work; one wheel notch over Overview's row moves the selection one space down, and one back up, from the row's start, whose next space the keyboard step names (the row needs three spaces, so a notch that moved two would show); a swipe up opens Overview, and only Overview is open after the release.

Fifteen mutations of the shell were checked against these steps in the guest, after the review's fixes. Fourteen fail them, each at the step for what it breaks:
- **Search:** a click that runs the chosen row instead, rows that ignore hover, a row under the pointer drawn without its tint, and a shade that does not close.
- **Banners:** a banner the pointer does not hold, a count that resumes after the pointer leaves instead of starting again (it went 2.6 s later), a click that ignores the default action, and × that expires the notification (reason 1) instead of dismissing it.
- **Home indicator and Overview:** a tap that does nothing, no swipe, no hover, a line that does not widen under the pointer, a notch that moves two spaces, and the wheel backwards.

The fifteenth passes: `onClicked` also acting on the release after a swipe. The indicator's window hides once Overview opens, so the release never reaches it. In the first run, the click and × mutants failed for the wrong reason: the run before left the pointer on the banner, which held their first banner. Parking fixed that; rerun after it, they fail at their own steps. A first version of the resuming-count mutation shortened the count whenever the banner hid, and so failed an earlier step; the one counted above resumes only after the pointer held the banner.

Not covered: a physical mouse or touchpad (a touchpad's smooth scrolling, and libinput's acceleration, never reach a virtual pointer), touch, the pointer on a second display, hover and pressed states of other controls, and the cursor's shape. Running these tests needs `flow-pointer` on PATH; the guest's machine configuration installs it once Flow's `main` has it.

### Simulated Wi-Fi (2026-11-22)

Flow's part of Wi-Fi is Quick settings' *Network* row, which shows NetworkManager's connectivity and opens
`flow-wifi-settings`, and that wrapper, which starts GNOME's Wi-Fi panel. Networks, passwords and
connections are GNOME's panel, nm-applet (started by its XDG autostart entry, it is the session's secret
agent) and NetworkManager. `niri_wifi_hwsim_smoke.py` (run by `run_wifi_hwsim_smoke.sh`, see
[hardware testing](hardware-testing.md)) tests that path in the guest with no Wi-Fi hardware: the kernel's
`mac80211_hwsim` makes two radios, one runs a WPA2 access point (hostapd) in a network namespace of its own,
and NetworkManager uses the other. With a development shell on a private bus:
- NetworkManager found the test network as WPA2 on the simulated radio.
- The Network row showed *Connected* for NetworkManager's `full` connectivity. The guest's wired
  connection decides that, and the test leaves it alone, so the shell's `nmcli` is then a stub that answers
  each other state, an answer the shell does not know, and a failure; the row showed the right words for
  each (*Limited*, *Sign-in required*, *Offline*, *Unknown*, *Network unavailable*).
- A click on the row (the pointer) closed Quick settings and opened GNOME's Settings at its Wi-Fi panel,
  which listed the network under the simulated radio as a WPA2 network (read over AT-SPI).
- A profile with the right passphrase connected: the access point reported the station, a ping reached the
  access point over the radio, the default route stayed the wired one, and GNOME's panel showed the network
  as connected. Disconnecting ended it on both sides.
- A profile with a wrong passphrase was refused: the access point reported a passphrase mismatch, and the
  radio stopped waiting for a new passphrase (NetworkManager's *need authentication*). No window opened in
  the session.

The test runs this checkout's shell and this checkout's `flow-wifi-settings`, built from the module check.
Four mutations of Flow's part fail it, each at its own step: the row opening the connection editor
instead (GNOME's Settings never opens), the wrapper opening GNOME's Network panel instead of Wi-Fi (the
Wi-Fi panel never lists the network), the row showing *Online* for full connectivity, and the row's status
fixed at *Connected*. That last one passed the first version of the test, which looked only at the real
`full` state; a NEMESIS review found it, and the stub `nmcli` was added for it. The radios, namespace,
hostapd and profiles are removed after every run that ends by itself or by SIGTERM, SIGHUP or SIGINT;
after a SIGKILL, `niri_wifi_hwsim_smoke.py --cleanup` removes them and the development shell. The real profiles, devices, default
route and the session's windows are compared before and after. cfg80211, which hwsim loads, stays loaded.
A new wireless interface makes NixOS restart `wpa_supplicant`, so the test refuses to run beside another
Wi-Fi device.

Seen in its screenshots (`docs/screenshots/2026-11-22-wifi-hwsim`), not fixed here: GNOME's panel shows a
broken-image placeholder where its signal-strength icons belong, and the island covers the top of the
panel's title.

Not covered: real Wi-Fi hardware and drivers, roaming, enterprise (802.1X) networks, captive portals, and
connecting from GNOME's panel itself (the password prompt, which outside GNOME Shell comes from the secret
agent, nm-applet, and its re-prompt after a wrong password). The test connects through `nmcli`. The
development shell launches GNOME's panel directly, while the installed shell launches it in a systemd scope
(`FLOW_APP_SCOPES`); the scoped launch is not covered here. A USB dongle passed through from the Mac covers the first;
see [hardware testing](hardware-testing.md).

### Wi-Fi picker (2026-12-04)

Quick settings' *Network* row now opens a Wi-Fi page of its own, on Quickshell's NetworkManager client
(`Quickshell.Networking`, 0.3.2):
- a switch turns Wi-Fi on and off;
- the list shows each network the radios see, once (two radios see one network twice), with its signal in four
  bars, a lock when it asks for a password, and *Connected*, *Connecting…* or *Saved*. The connected network
  comes first, then saved ones, then the rest by name; the order never follows signal strength. The list holds
  still while a row is open or the keyboard is on a row, and focus goes back to the row after an action;
- a row opens to the actions that fit it, left to right in Tab order with the main one last. An open network
  shows *Join*; one with a password (WPA, WPA2, WPA3 Personal) asks for it in the row, with *Show*. A
  connected one shows *Disconnect* and *Forget…*, which asks first. A network the picker cannot join points
  to Wi-Fi settings: 802.1X, WEP, and a saved profile whose password a secret agent keeps for one user or asks
  for each time (`psk-flags` 1 or 2), since `connectWithPsk` keeps the profile's flags and no agent would answer.
  Such a network, connected, shows *Disconnect* instead;
- one join at a time: *Join* is off while another is pending;
- a failed join says why (a wrong password, a saved password that no longer works, no answer in time, out of
  range) and, for a password, asks again in the same field. A join that fails and is given up deletes the
  profiles it made (those that appeared while it was pending, for a network with none before), and those never
  show as *Saved*; a profile another program adds meanwhile stays. A failure nobody would see is given up quietly: Quick settings closed, Wi-Fi off, or another
  network's row open, which the failure leaves alone. A network that connects keeps its profile;
- a join NetworkManager never starts ends after 15 s, one that stalls after 90 s;
- the radios scan only while the page shows.

The password goes into the network's profile, which NetworkManager keeps for the whole system (`psk-flags` 0,
in `/etc/NetworkManager/system-connections`, readable by root only), as GNOME's panel and nm-applet do by
default. A shell that ends mid-join leaves the profile that join made.

The picker gives NetworkManager the password itself (`connectWithPsk`); Quickshell is no secret agent. So
nm-applet no longer runs all session: its package is no longer installed, which also drops its autostart entry.
`flow-wifi-settings` (*Other Wi-Fi settings*: hidden networks, work networks), `flow-connection-editor`
(*Edit connections*) and GNOME Settings however it starts (by name, or over D-Bus as `gio launch` starts it
for a pin or recovery: Flow's `org.gnome.Settings` D-Bus service runs the wrapper) share one nm-applet. The first
window starts it and the last one to close stops it, counted under a lock in `$XDG_RUNTIME_DIR/flow-secret-agent`
(each wrapper by pid and start time). A systemd user service with `StopWhenUnneeded=` would count it for Flow,
but the development shell the smoke runs cannot reach the user manager, so the smoke could not test it. Left
running, NetworkManager would also ask nm-applet after a wrong password in the picker, and it would answer with
a dialog of its own. A password NetworkManager needs at another time (a saved network's changed password, at an
automatic connection; a VPN that asks each time) now goes unasked until the user opens the picker or GNOME's
panel. Options for an agent of Flow's own, and for the rest of GNOME's panel, are in
[NETWORK_SETTINGS_OPTIONS_2026-12.md](engineering/NETWORK_SETTINGS_OPTIONS_2026-12.md).

`niri_wifi_hwsim_smoke.py` now drives the picker, with pointer clicks and typed keys, against two simulated
WPA2 networks on one access point; dnsmasq in the access point's namespace hands out an address, with no
router. A development shell of the branch (78f3631) passed in the guest, with main's build installed and its
nm-applet stopped (`smoke-development-shell.log`). The 16 neutralised copies below ran in the same way
(`neutralised.log`; `neutralise.py` makes them). With the branch installed (958462b) the smoke passed again
(`smoke-installed.log`, `installed-run.log`): the install had no nm-applet autostart entry and no `nm-applet` on
PATH, the wrappers were installed, and the system's `org.gnome.Settings` D-Bus service ran Flow's wrapper. The run's
own check of starting Settings over D-Bus made no call (`gdbus` is not installed). So it ran afterwards on a
private bus whose only service was the installed build's (`dbus-activation.log`): the start ran the wrapper, nm-applet
started with Settings' window, and both ended when it closed. The logs and screenshots are in
`docs/screenshots/2026-12-04-wifi-picker`. The run:
- the Network row's words followed every connectivity state, as before; a click opened the Wi-Fi page, which
  listed both networks once each, as WPA2, on the simulated radio;
- a wrong password: the access point saw the mismatch, the row said *Wrong password. Try again.* and asked
  again, no window opened, the profile the join made did not show as *Saved*, and *Cancel* removed it but not a
  profile `nmcli` had added for the network meanwhile;
- a wrong password, then the right one in the same field: the access point reported the station on the first
  join's profile (no second one), a ping reached it over the radio, the default route stayed, and the row
  showed *Connected*. The profile kept the password with `psk-flags` 0, in
  `/etc/NetworkManager/system-connections`, mode 600, owned by root (installed run). *Disconnect* ended it on both sides (the row: *Saved*); *Forget…* asked first, and
  *Forget* removed the profile;
- a profile made with `psk-flags 1`, connected by `nmcli` answering as its agent: its row offered *Disconnect*,
  inside the panel, and no *Wi-Fi settings* or *Join*; disconnected, *Wi-Fi settings* and no *Join*; and
  *Forget* removed it;
- a wrong password pending on one network: the other's row opened, with a password typed, but offered no
  *Join*. The failure left that row open, with no message, removed its own profile, and *Join* came back;
- a wrong password with Quick settings closed (Escape) before the answer: the row said *Connecting…* until
  then, and the join was given up and its profile removed;
- *Other Wi-Fi settings* opened GNOME's Wi-Fi panel, which listed the network as WPA2. One nm-applet ran from
  the connection editor's start, through the panel; it stayed when the editor closed and when a second panel
  handed over and exited, and ended with the panel;
- none of the six passwords typed was in the shell's output or files (its log, state and runtime directory).

Each behaviour neutralised in turn, keeping its symbols, fails the smoke at its own step (`neutralise.py` makes the
copies; each log line is cut at 260 characters):

| Neutralised | Fails at |
|---|---|
| A wrong password does not ask again | the row to say the password was wrong |
| A given-up join keeps the profiles it made | only the failed join's profile to go (after *Cancel*) |
| *Join* connects without the password | the access point never saw the wrong password |
| The wrappers start no nm-applet | one nm-applet with the editor |
| The last wrapper to close leaves nm-applet running | nm-applet to end with GNOME's panel |
| *Forget…* forgets at once | Forget… removed the profile before it was confirmed |
| A failed join's profile shows as *Saved* | the failed join's profile shows as saved |
| A failure nobody would see keeps its profile | the quietly failed join's profile to go (another row open: the first such failure the smoke reaches) |
| An agent-owned profile counts as one the picker can join | the row to offer Wi-Fi settings |
| A second join can start while one is pending | a second join could start while one was pending |
| A failure takes over another network's open row | the first join's failure changed the open row |
| Each wrapper runs and stops its own nm-applet (the wrapper before this change) | closing the editor, then a second panel exiting, left no nm-applet with the panel still open |
| A retry in the same field gives up the first join's profile | the row to show Connected |
| A failure with Quick settings closed is not given up | the unseen failed join's profile to go |
| A connected agent-owned row offers Wi-Fi settings too | the connected agent-owned row offers Wi-Fi settings beside Disconnect |
| A given-up join deletes every profile of the network | only the failed join's profile to go (the one nmcli added went too) |

Not covered: real Wi-Fi hardware, touch (and the on-screen keyboard, which Flow does not show by itself in a
text field), WPA3 and open networks (the access point is WPA2), more networks than fit the panel, a radio
appearing or going while the page shows, two radios seeing one network (the guest has one client radio, so
the deduplication is untested), a join NetworkManager refuses outright (the 15 s end), a failure given up because
Wi-Fi was turned off, and a shell ending mid-join. Keyboard behaviour is not driven: the list held while the
keyboard is on a row, focus going back to the row after an action, and the buttons' Tab order. Nor are the settle
timer stopping on a new join, and the *Connecting…* of a pending join before NetworkManager reports its own state.

### Microphone row (2026-12-04)

Quick settings has a *Microphone* row under *Sound*, built the way the volume row is: `audioSource` is
`Pipewire.defaultAudioSource` (read once PipeWire is ready), bound by the same `PwObjectTracker` as the sink. It shows
the level as a percentage and `· muted`, a level slider (the volume row's `VolumeSlider`, now taking the node it
drives) and a Mute/Unmute button. With no source it says *No microphone*, before PipeWire is ready *Checking
audio…*, and both controls are disabled; the row stays. Mute/Unmute buttons are 96 px wide now: at 84 px the
volume row's *Unmute* was cut to *Unm…*. Not in scope, so not done:
per-app input, a device picker, a level meter.

`tests/niri_microphone_smoke.py` (run with `tests/run_microphone_smoke.sh`, in the guest, installed shell stopped)
loads a virtual source, makes it the default and drives the development shell with the pointer: Mute and Unmute
(checked with `pactl get-source-mute`), a click at 35% and at 65% of the slider (`pactl get-source-volume`, and the
row's own percentage), the output's volume and mute unchanged, and, with the module unloaded, *No microphone* with
both controls disabled. The module is unloaded in clean-up, passed or failed. Run 2026-12-04 on main's build
(c8942e8) with this branch's shell: pass (`docs/screenshots/2026-12-04-microphone/smoke-development-shell.log`).
`neutralise.py` and `neutralised.log` there undo nine behaviours, each with its symbols kept; none passes. Four stop at the source's own mute or
level step (the mute call, the level write, and each of them aimed at the output instead, so the output's own check is
not what catches those two), the rest at their own: the slider showing the output's level (the smoke sets the output
to 50% and the source to 80%), the source left out of the tracker, the mute button or the slider left enabled, and the
no-source state. The smoke is run by hand in the guest: no CI step runs it (the unit tests are what CI runs), and the
logs name the branch commit they ran (9bb8aca).

Two findings from the guest:
- The guest has no `pactl`; the runner builds `pulseaudio` from the guest flake's nixpkgs (needs `sudo nix` and the
  host's certificate option) unless `FLOW_PACTL` names one.
- The virtual source the task named, `media.class=Audio/Source/Virtual`, is not shown by Quickshell 0.3.2 as an audio
  node: it is the default source, but its `audio` is null (node type 0), so the row says *No microphone* for it. A null
  sink of class `Audio/Source` is bound (type 9), and is what the smoke uses. A real USB or Bluetooth microphone is
  `Audio/Source`; a virtual device of that class is likely to show *No microphone* the same way, but only the null sink was measured.

Not covered: a real microphone, Bluetooth headsets and their profile switching (a headset's microphone appears only
in the headset profile), *Checking audio…* before PipeWire is ready (it is ready within a moment in the guest), a
second source arriving or the default changing while the panel shows, keyboard steps on the slider and the Tab order
of the new controls, the narrow-screen layout, and the installed (not development) shell.

### Bluetooth row (2026-12-04)

Quick settings has a *Bluetooth* row under *Microphone*: `Bluetooth.defaultAdapter` (Quickshell 0.3.2's
`Quickshell.Bluetooth`) says *Off*, *On*, *On · NAME* (one connected device), *On · N connected* (more) or *No
Bluetooth* (no adapter, or BlueZ not answering), and an On/Off button sets the adapter's `enabled`. With no adapter
the row stays and the button is disabled. `modules/flow.nix` now enables BlueZ (`hardware.bluetooth.enable`, as `lib.mkDefault`). `powerOnBoot` is left at NixOS's default (on), so paired headphones can
reconnect after boot; the row's button still decides afterwards. A read-only `bluetooth_view()` IPC function
serves the smoke. Pairing, scanning, the device list, connecting and the settings button came on 2026-12-11 (see
*Bluetooth devices*).

`tests/niri_bluetooth_smoke.py` (`tests/run_bluetooth_smoke.sh`, in the guest, installed shell stopped) creates a
virtual controller through `/dev/vhci` (module `hci_vhci`; opening it and writing `0xff 0x00` creates one, closing it
removes it). A controller needs its HCI commands answered, or BlueZ never lists it, so the test answers them (a
dozen return values, anything else a bare success). With the pointer: *No Bluetooth* and a disabled button before the
controller; *Off* after (`bluetoothctl show`: `Powered: no`); a click on On (`Powered: yes`, row *On*); a click on Off
(`Powered: no`); the controller removed, *No Bluetooth* and the button disabled. Run on main's build with this
branch's shell, branch commit f395335: pass (`docs/screenshots/2026-12-04-bluetooth/smoke-development-shell.log`).
`neutralised.log` undoes six behaviours (the enabled write, the write only ever turning on, the *Off* word, the *On*
word, the no-adapter words, the button left enabled with no adapter), each failing at a step of its own (the two forms of the no-time guard share the 20 s step).

Findings from the guest:
- The guest's own `configuration.nix` already sets `hardware.bluetooth.enable = true`, so BlueZ was installed and
  `bluetooth.service` is merely skipped without an adapter (its unit has a condition on `/sys/class/bluetooth`).
  So the smoke does not prove that Flow's module enables BlueZ, and that line could not be neutralised (a module
  saying false conflicts with the guest's definition and the build fails; see `neutralised.log`). It is checked by
  `tests/test_system_panels.py` as text only. A machine without that line is where it matters.
- `bluetoothd` resident memory, idle: 8268 kB (RSS), the same with a virtual controller present and powered on.
- A vhci controller is powered on at registration, whatever `AutoEnable` says, so the smoke powers it off with
  `bluetoothctl` first, and the row must follow that outside change. How a real adapter starts was not checked.

Not covered: a real adapter, any device (so *On · NAME* and *On · N connected* are source-checked only), headsets and
their audio profiles, the row following a device connecting, rfkill blocking, the keyboard order of the new button,
the narrow-screen layout and the installed (not development) shell. The smoke is run by hand; CI runs only the unit
tests.

### Bluetooth devices (2026-12-11)

The Bluetooth row opens a *Bluetooth* page in Quick settings, built like the Wi-Fi picker on Quickshell 0.3.2's
`Quickshell.Bluetooth`. The row's On/Off button stays beside it.
- *My devices*: paired devices. A row opens to *Connect* or *Disconnect*, and *Forget…*, which asks before *Forget*
  (not while that device's connect is under way).
  A row says *Connected* (with the battery level when the device reports one), *Connecting…*, *Disconnecting…*,
  *Pairing…* or *Not connected*.
- *Nearby*: devices a scan found that have a name (a scan finds many nameless ones). *Scan* runs discovery for a
  minute at most. It stops when the page closes or a pair or connect starts, and it only stops a scan it started.
- *Pair*. There is no pairing agent in Flow, so BlueZ pairs as NoInputNoOutput: a device that pairs with no code
  works. BlueZ's adapter is not pairable without an agent (`AlwaysPairable` is false), and a pair then keeps no key
  (`Paired` but not `Bonded`), so the page makes the adapter pairable for the pair's time and puts it back. After the
  pair it marks the device trusted, so it reconnects by itself, and connects it. A pair leaves a link up, which BlueZ
  reports as connected and Quickshell's `connect()` then skips, so the page calls BlueZ's own `Device1.Connect`
  (`busctl`): it adds the profiles the device has not opened itself and keeps any it has.
- What that window exposes: while the adapter is pairable, with no agent, BlueZ also accepts a pair a nearby device
  starts, with nobody asked (Just Works), and keeps its key. Such a device still cannot use a profile: it is not
  trusted, and with no agent BlueZ refuses it. The window is the pair's own time (seconds; at most the minute of the
  watchdog), and the page sets the adapter's `PairableTimeout` to 90 s before it makes it pairable, so BlueZ closes it
  even if the shell dies in the pair; the timeout and the adapter's pairable state go back after, on the adapter the
  pair began on. A pairing agent in Flow, asking about each pair, would close it; there is none yet.
- A pair or connect that fails says so on the page, above *Bluetooth settings*: "Couldn't pair NAME. If it shows or
  asks for a code, pair it in Bluetooth settings." It is the page's message, not the row's, because BlueZ removes a
  device it never paired when its pair fails or is cancelled, and the row goes with it. A watchdog ends one BlueZ never
  answers, after a minute.
- *Bluetooth settings*, the page's last row, closes Quick settings and opens GNOME Settings' Bluetooth panel
  (`flow-bluetooth-settings`), as the Network row opens its Wi-Fi panel. A device that shows or asks for a code pairs
  there: the panel's agent runs while it is open.
- Keyboard and screen reader as the Wi-Fi picker: each row is a button that says what it is and that it expands;
  the actions name their device (*Disconnect NAME*); after an action from the keyboard, focus goes back to the row;
  the list's order holds while a row is open or has the keyboard. A device that becomes paired meanwhile (in GNOME's
  panel, say) still moves from *Nearby* to *My devices* at once, and the rows are made again, so the keyboard's place
  is lost then.
- The Sound and Microphone rows add the name of a Bluetooth default (*100% · NAME*).

Which panel, and why: GNOME Settings' Bluetooth panel, not `blueman-manager`. Outside GNOME it said *No Bluetooth
Found* whatever BlueZ listed. It learns whether there is Bluetooth from gnome-settings-daemon's rfkill service
(`org.gnome.SettingsDaemon.Rfkill`, its `BluetoothHasAirplaneMode`). `gsd-rfkill` runs under Niri as it is (it warns
once that there is no session manager), but its systemd unit refuses a start outside GNOME's session, so
`modules/flow.nix` makes it D-Bus-activatable; it then stays for the session. It owns its bus name about 75 ms before
it exports its object (measured in the guest), and a panel that reads in between gets no properties and stays on *No
Bluetooth Found*. One smoke run with the service showed *No Bluetooth Found* while the panel itself had just started
gsd-rfkill, which fits that race; 24 more cold starts in the guest (16 by `race.sh`, 8 with the page cache dropped
by `race-cold.sh`),
did not, with or without the wait, so it is rare. `flow-bluetooth-settings` reads the property first, waiting at most
3 s (one read, when the service answers), and then opens the panel. With that one service the panel lists and pairs
devices, and it matches the Wi-Fi panel Flow already uses. Blueman needs its applet running for its agent, and would
be a second settings app beside GNOME's.

Defaults: nothing in Flow sets them. WirePlumber 0.5.19 already prefers a headset: a BlueZ sink has
`priority.session` 1010 and a BlueZ source, and the `bluez_input` loopback it makes for a headset's microphone, 2010,
against 1009 and 2009 for an ALSA analog device (USB adds 100, so a USB headset or dock wins over Bluetooth, and a
default chosen by hand, `default.configured.*`, wins over both). Measured in the guest: when the emulated peer
connected, `bluez_output.00_AA_01_00_00_00.1` and `bluez_input.00:AA:01:00:00:00` became the defaults, and the Sound
and Microphone rows said *100% · Flow Test Headset*.

`tests/niri_bluetooth_smoke.py` (`tests/run_bluetooth_smoke.sh`, in the guest, installed shell stopped) now also
runs BlueZ's emulator, `btvirt -l2` (built with `--enable-testing` by `tests/btvirt.nix`): two linked controllers
through `/dev/vhci`, one for the shell and one set up as the peer, *Flow Test Headset*. PipeWire offers the peer's
roles, so a pair and connect reach real BlueZ, PipeWire and WirePlumber. With the pointer and the keyboard:
- the Bluetooth row opens the page; *Scan* lists the peer under *Nearby*;
- *Pair*: BlueZ says Paired, Bonded and Trusted and the device is connected, its profiles through `Device1.Connect`;
  the adapter is not pairable again; the scan stopped; the row is under *My devices* and says *Connected*; the
  Bluetooth row says *On · Flow Test Headset*;
- the peer's sink and microphone loopback are the defaults, and Sound and Microphone name it;
- Tab to *Disconnect* and Return: BlueZ disconnects, the row says *Not connected*, focus is back on the row;
  *Connect* connects it again with the adapter not pairable (the pair's key was kept);
- *Forget…* asks; *Forget* removes the device from BlueZ;
- a pair with the peer turned off fails, and the page says so above *Bluetooth settings*; while it runs the adapter is
  pairable with `PairableTimeout` 90, and after it not pairable, with its old timeout; BlueZ takes about 6 s to fail
  it (6.2 s in one run);
- the same pair cancelled: BlueZ ends it within 1.5 s of *Cancel*, well before it would fail by itself, with no
  message and no pairable adapter;
- *Bluetooth settings*, with gsd-rfkill stopped first, as at a session's first use: GNOME's panel opens and lists the
  other controller (read over AT-SPI; its adapter is whichever controller BlueZ lists first, so both are made
  discoverable for this step), and gsd-rfkill answers;
- btvirt stopped: the row says *No Bluetooth*.

Run on this branch's build (`i6q1aqni…`, commit a29b6a4) with that commit's shell: pass, the panel listing the peer
(`docs/screenshots/2026-12-11-bluetooth-devices/smoke.log`, and screenshot `10-`). Run again after the review's changes
(build `ngdikanv…`, commit e222fda): every step passed up to *Bluetooth settings*, and GNOME Settings opened (its window
at 18:41:30 in the guest's journal), but the test then aborted in pyatspi, which could not reach the accessibility bus:
another test's run had removed the bus's socket at 18:32, and a restart of that service, not ours, waits for the user.
So that run left no step list, only screenshots `1-` to `9-`, which are the ones committed. The panel step is unchanged
since a29b6a4. btvirt 5.87 is not steady: in about twenty runs it died
mid-inquiry three times (SIGSEGV twice, SIGBUS once, systemd-coredump in the journal), and once the host controller came
up unpowered. Neither is what is tested, so the set-up (btvirt, both controllers, the peer's fixture) gets three tries,
each logged as a step. A crash after the set-up still fails the run, and the log then says "btvirt ended by itself".

What a test could not show, and what proves it instead:
- A code. btvirt's peer pairs with none, so the PIN and passkey path is GNOME's panel's, unexercised here.
- The watchdog, the scan's minute, a failed pair with the page closed, a second action while one is under way, and
  the gsd-rfkill race: no run here reaches them. `tests/test_system_panels.py` reads the lines that do them, as text
  (below); the rfkill wait it runs.

Neutralised runs (`neutralised.log`, `neutralise.py` and `neutnix.sh` in the screenshots folder), each undoing one
behaviour with its symbols kept, `__pycache__` removed first, each failing at its own step:
- the adapter made pairable for the pair: BlueZ says Paired, not Bonded;
- it made not pairable again: the adapter stays pairable;
- `PairableTimeout` set before it: no timeout during the pair;
- the device marked trusted: Trusted false;
- the profiles connected after the pair (`Device1.Connect`): the row never says *Connected*;
- *Cancel* cancelling in BlueZ: the pair is not ended within 1.5 s (left alone it fails after 6.2 s);
- the scan stopped when the pair starts: still scanning;
- the Bluetooth name on Sound and Microphone: the rows do not name it;
- *Forget…* asking: the device goes at once;
- focus back on the row after a keyboard action: it is not;
- the failure message: the page never says so;
- *Bluetooth settings* launching the panel: GNOME Settings does not open;
- the rfkill D-Bus service (installed build): the panel says *No Bluetooth Found*.

The wait for gsd-rfkill, undone in an installed build, passed the smoke: the smoke does not make that race happen.
`tests/test_system_panels.py` runs the wait's script instead, with stand-ins for `busctl` (failing twice) and GNOME
Settings, and fails with the wait skipped or with no retry (`neutralised-unit.log`, `neutralise_unit.py`). The rest of
that file reads the shell's lines as text: a changed line fails it, but it does not run the behaviour. That covers the
watchdog cancelling a stalled pair, the list held while a row is used, a removed device's row dropped, the scan
ending after a minute, *Forget* disabled while that device's connect is under way, and the rfkill service. Behaviours
it cannot tell apart from text that stays, as the review showed (the watchdog stopped early, a pair failing with the
page closed, a second action at once), are unverified.

What only the Intel MacBook Air with a real headset can prove (ADR-0020's check 6):
- a real adapter (the Air's own controller) and its rfkill switch;
- a headset that asks for or shows a code, paired in GNOME's panel;
- the headset's own profiles: A2DP for music, and WirePlumber switching to the headset profile (HFP) when an app
  such as Teams opens the microphone, and back after; the microphone exists only in that profile;
- the battery level a real headset reports, on its row;
- the headset reconnecting by itself when it is turned on, and after a reboot (`powerOnBoot` and the trust the pair
  set);
- a Teams call through it: audio, microphone, and the defaults not moving during the call.

Not covered: a second adapter (the page uses BlueZ's first one), devices with no name (left out of *Nearby* by
design), the narrow-screen layout, and the installed shell (the smoke runs the branch's shell; the branch's build was
installed for `flow-bluetooth-settings` and the rfkill service).

### Battery row (2026-12-04)

Quick settings has a *Battery* row under *Bluetooth*, a plain value with no button: UPower's display device
(`UPower.displayDevice`, Quickshell 0.3.2's `Quickshell.Services.UPower`) as *76%*, then ` · charging`, ` · full`, or
` · 2 h 10 min left` while discharging when UPower gives a time (`45 min left` under an hour, `2 h left` on the hour). The
row is hidden unless the display device `isLaptopBattery`: it is the one row that hides, because "No battery" on a desktop
is noise. Quickshell gives `percentage` as 0 to 1 (0.76 for 76%, checked on the mock) and times in seconds; the row rounds
`percentage * 100`. `modules/flow.nix` enables UPower (`services.upower.enable`, as `lib.mkDefault`). A read-only
`battery_view()` IPC function serves the smoke.

**Low-battery warnings (2026-12-04).** While discharging, the shell warns once when the level reaches *Low* ("Battery low",
"20% left. Plug in soon.") and once at *Critical* ("Battery critically low", "…The computer will soon sleep or turn off. Plug it
in."). Quickshell 0.3.2's `UPowerDevice` does **not** expose UPower's `WarningLevel` (its properties were listed from the
guest's `quickshell-service-upower.qmltypes`: no warning level), so the level is the display device's percentage against
UPower's own thresholds. Since 2026-12-05 these are the machine's, not constants: the installed launcher (`modules/flow.nix`,
`shellLauncher`) exports `FLOW_BATTERY_LOW` and `FLOW_BATTERY_CRITICAL` from `services.upower.percentageLow` and
`percentageCritical` (`ints.unsigned`, defaults 20 and 5, read from the pinned nixpkgs' `nixos/modules/services/hardware/upower.nix`;
`percentageAction = 2` is where NixOS sleeps or powers off), and `shell.qml` reads them with `Quickshell.env` into
`batteryLowPercent` and `batteryCriticalPercent`, which feed `batteryLevel` as before (so the Island's colour follows). A
variable that is unset, not a number, outside 0 to 100, or a critical not below low sends the shell back to 20 and 5, with one
logged warning per rejected value (the binding has no inputs, so it is read once). A development shell run without the launcher
has neither variable and uses 20 and 5. `battery_view()` reports `low_percent` and `critical_percent`. With
`usePercentageForPolicy = false` UPower decides by time left, which Quickshell does not expose, so the shell still warns by
percentage, at the percentage options: on such a machine its warnings do not follow UPower's own (a `percentageLow` of 40 warns
at 40% here whatever `timeLow` says). The nixpkgs option text says UPower falls back to its defaults for all of low, critical and
action when they are not in descending order (not checked in UPower's source); the shell checks only critical against low, so a
`percentageAction` not below `percentageCritical` leaves the shell on the machine's pair while UPower may use 20, 5 and 2. A level needs `battery.ready` and the *Discharging* state.

**Thresholds checked (2026-12-05).** On the guest (main 5d75fbc's build installed; a development shell on the branch, no system
switch), `tests/run_battery_smoke.sh` passes all six scenarios (`defaults`, `custom` 30/10, `invalid` 30/40, `text` `0x1e`,
`range` 101, `half`). `custom`: no warning at 35% and 31%, one *Battery low* at 30% with the Island in the warning colour, still
only Low at 11%, *Battery critically low* at 10% in the danger colour. Each rejected value logs exactly one warning. The flake's
module check greps the launcher of the default configuration (20, 5) and of one with `percentageLow = 30` and
`percentageCritical = 10`, one grep per line (an `a && b` first version could not fail on `a`). Neutralised one at a time
(`docs/screenshots/2026-12-05-battery-thresholds/neutralise.sh`, complete log `neutralised.log`, run on the final tree), each
fails with its own check's message: both thresholds ignored, Low ignored, Critical ignored, a wrong default, an invalid pair
accepted, an invalid pair not logged, a half pair accepted, a value above 100 accepted, `0x1e` accepted, no validation at all, the
launcher exporting a hard-coded Low and the launcher exporting no Critical (the last two through the real `nix build` of the module
check, failing in its own greps). Not checked: that the warning is logged once and never per frame beyond the binding having no
inputs (the smoke waits one second and counts lines); a real battery and a real `upowerd`. CI runs the unit tests and the module
build, not the smoke, so the shell's side of the mapping (which variable is Low) is guarded by the smoke alone.
There is no shell-side way to make a `Notification` (Quickshell creates them only from the D-Bus server), so the warning
is the smallest addition to the existing path: `busctl --user call … Notify` to the shell's own `NotificationServer`, which
makes it a banner and an inbox row like any app's (Low is a normal notification, with a 5 s banner; Critical has critical
urgency, so its banner stays until the notifications are opened). The app name is *Flow battery*.
- One warning per level per discharge: `batteryWarned` holds the highest level warned, and a level at or under it does
  nothing (a moment of *Unknown* and back, or a small change, warns no more). A drop straight to Critical warns once, as Critical.
- Charging (or *full*) resets the guard to 0 and **takes the warnings back**: it dismisses the *Flow battery* rows, so they
  leave the banner and the inbox. An unplug warns again at the level it is then at.
- A shell restart at a low level warns once more (the guard lives in the shell); a banner is not kept across it.
- If charging starts before the `busctl` call's notification has reached the server (milliseconds), that one is not taken back.
- A failed `busctl` call (no server yet at start-up, or another daemon owns the name) gives the level back, so the next
  change tries again; the smoke does not exercise that (it starts with no battery). A moment of *Discharging at 0%* from
  firmware would warn Critical (the mock showed it when it set the state before the percentage); it is accepted, not debounced.
  Take-back matches the app name *Flow battery*, which any app could also use. The level uses the raw percentage, the text the rounded one.
- The warning does not change with `percentageAction`, and nothing here changes NixOS's policy at 2%, which is still the owner's decision (below).
`battery_view()` also reports `ready`, `level` and `warned`, and an `inbox()` IPC function lists the inbox's summaries, for the smoke.

The smoke (`docs/screenshots/2026-12-04-low-battery/`, `smoke-development-shell.log`) closes the panel, then: discharging at 25%,
none; 20%, exactly one *Battery low* (banner and inbox); 19% and 18%, and a moment of *Unknown*, none; 4%, one *Battery
critically low*, none again at 3%; charging, both taken back; unplugged at 18%, exactly one *Battery low*. (The task asked
for 15% as the quiet level; with the pinned Low of 20%, 15% would warn, so the quiet level is 25%.) The mock changes
properties one at a time: unplugging with a new percentage in the same call showed the shell "discharging at 3%" for a moment
and warned Critical, which `upowerd`'s single `PropertiesChanged` would not do, so the smoke sets the percentage while still
charging and then the state. `neutralised.log` undoes six behaviours, each failing at its own step (see the README row).
Not covered: a real battery, `upowerd`'s own `WarningLevel` and time-based policy (UPower can warn on time left, not only percentage),
the installed shell, and what the user sees when the machine then sleeps.

**The Island (2026-12-04).** `SystemIsland` (the resting Island on Desk and Overview, and the opened Island's card) shows the
battery next to its clock: the rounded percentage ("64%") in the clock's font, size and tabular numbers, `+` before it
while charging (or full: "+100%"; `batteryCharging`), only when `batteryAvailable`. The icon set (`iconPaths`) has no bolt and a new
hand-drawn path was ruled out, so the mark is a `+`. The text takes `FloeTheme.warning` at Low and `FloeTheme.danger` at
Critical (`batteryLevel`, so only while discharging; Critical is also bold, because the two tokens are one shade apart in the dark appearance), the normal text colour otherwise. The item has a fixed width (that of "+100%"), so plugging in moves nothing. Its accessible name reuses
`batteryStatus`: "Battery 64 percent, 2 h 10 min left" / "Battery 76 percent, charging". The activity chip's `budget` takes the
item's width off while it shows (`room - 300 - width`), so a narrow screen compacts the chip to a dot instead of overflowing.
`battery_view()` gained `island`: the item's visibility, text, colour (and the three tokens to compare it with), accessible
name, and scene x and width of the item, the chip (with `budget` and `compact`), the clock, the controls and the Island, read from the items.
The lock screen was swaylock, which cannot draw this; since 2026-12-05 Flow's own lock shows the battery with the same thresholds (see *Flow lock*).
The smoke (`docs/screenshots/2026-12-04-island-battery/`, dark run `smoke-development-shell.log`, light run `smoke-light.log` with `FLOW_BATTERY_LIGHT=1`) reads the **opened Island's** item
(`workIslandContent`); Desk's and Overview's instances share the component but are not read. It checks: no battery, no item; discharging at 64%,
"64%" with no mark and the accessible name; charging, "+76%"; full, "+100%"; the item's width the same for all of those; 20% in the warning colour and
3% in the danger colour (each token different from the text colour); an activity published to the private runtime's
`flow-activities.json` with the output at 800 px (the chip, clock and item in order, inside the Island and the screen), 560 px (still a
chip) and 480 px (a dot); the battery removed, the item hides. The smoke changes the output's mode and puts it back in its `finally`
(a SIGTERM or SIGINT runs it; SIGKILL would not). `neutralised.log`/`neutralise.sh` undo eight behaviours (always visible, no charging mark, no
colour, no warning colour, no danger colour, no budget subtraction, a width that follows the text, a plain accessible name); each fails at a check
of its own except that "no colour" and "no warning colour" stop at the same one. Not proven: the overlap and spill assertions (no
mutation reached them; the budget one stops at the 480 px compaction first), and the chip-or-dot flip at the exact edge. Not covered: a real battery,
and the overlap of the opened Island's card with its work row.

Not built, and next: power profiles (built 2026-12-05, see *Power profiles*) and per-device batteries (mice, headsets). The battery on the lock screen: see *Flow lock*.

`tests/niri_battery_smoke.py` (`tests/run_battery_smoke.sh`, in the guest, installed shell stopped; no system switch) starts
a private `dbus-daemon`, `python3 -m dbusmock -t upower` on it (python-dbusmock from the guest's nixpkgs) and the
development shell with `DBUS_SYSTEM_BUS_ADDRESS` on that bus; Quickshell's UPower reads the system bus and honours the
variable (checked: the mock's battery reached the shell), so the real system bus is untouched. The mock does not sum
batteries into its display device as `upowerd` does, so the test makes the battery with `AddDischargingBattery` and sets
the display device through `SetDeviceProperties`. It checks: no battery, panel open, row hidden; 76% and 7800 s, *76% · 2 h
10 min left*; 75.6% reads 76% and 75.4% reads 75%; 2700 s, *45 min left*; 7200 s, *2 h left*; 20 s or no time, bare *76%* (never *0 min left*);
charging, *76% · charging*; full, *100% · full*; battery removed, hidden again. The bus and the mock are stopped however the
run ends. Run on main's build with this branch's shell: pass (`docs/screenshots/2026-12-04-battery/`). `neutralised.log`
undoes eleven behaviours (the laptop-battery hide, the rounding, the 0-1 scale, the *charging*, *full* and *left* words, the
hours' unit, the bare whole hour, minutes alone under an hour and the no-time guard, itself in two forms), each failing at a step of its own (the two forms of the no-time guard share the 20 s step). The
`services.upower.enable` line cannot be neutralised by this smoke (it runs a development shell against a mock); the unit
test checks it as text.

Findings from the guest:
- `upowerd` (nixpkgs `upower` 1.91.5), idle with no battery, run as the guest user on a private bus: 18.8 MB resident (RSS),
  11.5 MB proportional (PSS). That is an approximation: it was not started by systemd on the system bus, and a machine with a
  battery may differ. It is a new idle resident for the 1 GiB work, on every Flow machine (the module enables it
  everywhere; the row hides itself on a desktop, but the daemon runs).
- The mock's display device has no `PowerSupply` property, which Quickshell's `isLaptopBattery` needs, so the test adds it
  with `AddProperty`.

- **Policy, not yet visible:** enabling `services.upower` also enables NixOS's critical-battery policy, defaults checked in
  the pinned nixpkgs: `criticalPowerAction = HybridSleep` at `percentageAction` 2% (`percentageCritical` 5%). A Flow laptop
  would hybrid-sleep near 2% (it now warns first, at the machine's Low and Critical: 20% and 5% by default), and hybrid sleep needs swap and a resume device
  that Flow does not configure. Flow sets none of these options: that is a power-policy decision for the owner, to be made
  before this reaches a laptop.
- The hide rule is checked against hand-set properties on the mock (no `PowerSupply` or `Type` 0), not against what a real
  `upowerd` reports on a desktop or a UPS-only machine, and the 0-1 scale was measured on the mock only. The *Empty*,
  *Unknown* and *Pending* states fall to the bare percentage and are not in the smoke. The unit test checks the wiring as
  source text; behaviour is covered only by the hand-run smoke.

Not covered: a real battery, suspend and resume, the lid, a battery that reports time only some of the time, UPower's own
display-device summing of several batteries, the keyboard order (the row is not focusable), the narrow-screen layout and
the installed (not development) shell. The smoke is run by hand; CI runs only the unit tests.

### Power profiles (2026-12-05)

Quick settings has a *Power mode* row under *Battery*: three choices in the clock pill's style (`FlowButton`, `selected` for the
current one), Power saver, Balanced and Performance, with Performance only when the daemon lists a performance profile
(`PowerProfiles.hasPerformanceProfile`). A click, or Return on the focused choice, writes `PowerProfiles.profile`; the daemon
is the source of truth, so a change made elsewhere (`powerprofilesctl`, another app) moves the mark. Left and Right move focus
among the choices, Tab as everywhere; each has the accessible name "Power mode: <label>". When the daemon reports a reason
performance is degraded, a short line under the choices says "Performance is reduced: the computer is on a lap" (`lap-detected`) or
"…is hot" (`high-operating-temperature`). The row shows whenever the daemon answers, laptop or desktop. `modules/flow.nix` enables
`services.power-profiles-daemon` as `lib.mkDefault`; the pinned nixpkgs asserts it against `services.tlp` and
`services.auto-cpufreq` (read in the module source on the guest; the module was not evaluated with TLP on), so a machine with either sets it to false. A read-only `power_profile_view()`
IPC function serves the smoke.

Quickshell 0.3.2 (API read from the guest's `quickshell-service-upower.qmltypes`: `PowerProfiles.profile` (writable),
`hasPerformanceProfile`, `degradationReason` (None, LapDetected, HighTemperature), `holds`; enums `PowerProfile`
and `PerformanceDegradationReason`) has **no "daemon is there"**. With no daemon on the bus it logs "Could not start
PowerProfilesDaemon" and reports `Balanced`, no performance profile and reason 0, the same as a daemon with two profiles at
Balanced (probed on the guest with a throwaway QML printing the properties, with and without the mock). So the shell asks with
`busctl get-property … ActiveProfile` (busctl also activates the daemon, as Quickshell does) at start and each time Quick settings
opens, and shows the row only when that succeeds. Quickshell reconnects by itself: in the smoke the daemon left the bus, the row
hid on the next open, a new daemon appeared and the row marked its profile and a click reached it. A daemon that dies while
Quick settings stays open leaves the row up until the next open, and a click then does nothing. The row always lists Power saver and
Balanced (power-profiles-daemon always has both), and Performance when the daemon lists it; a rejected write leaves the mark where it
was, because the daemon is the source of truth.
Quickshell talks to `org.freedesktop.UPower.PowerProfiles`
(power-profiles-daemon 0.20 and later), not the older `net.hadess.PowerProfiles`: the smoke uses python-dbusmock's
`upower_power_profiles_daemon` template (the `power_profiles_daemon` template is the old name and Quickshell never calls it).
Quickshell logs a signature warning on the mock's `ActiveProfileHolds` (the template declares `a(aa{sv})`); holds are not used here.

The smoke (`tests/niri_power_profiles_smoke.py`, `tests/run_power_profiles_smoke.sh`, screenshots and logs in
`docs/screenshots/2026-12-05-power-profiles/`) checks: no daemon, the row is hidden; the mock at Balanced, three choices, Balanced
marked, accessible names; a real pointer click on Power saver and on Performance sets the mock's `ActiveProfile`; `busctl
set-property` in the mock moves the mark; Right and Left move focus without changing the profile and Return sets it; a
degraded reason shows (both reasons) and clears; Performance is hidden when the mock's `Profiles` has no performance profile
and returns when it does. Eight behaviours were undone in copies and each failed a check (`neutralised.log`).

Not checked: a real power-profiles-daemon on real hardware (which profiles a machine offers, drivers, whether the
daemon accepts the write), holds, a daemon that dies while Quick settings stays open, `modules/flow.nix` evaluated or built (the
guest runs main's build; the line is not built here), and a machine with TLP.

### Flow lock (2026-12-05)

Flow's lock screen is its own (ADR-0015, which replaces the reuse audit's "keep swaylock"): `session/lock.qml`, a separate
Quickshell program using `WlSessionLock` and `PamContext` with a PAM service of its own (`flow-lock`), run by the `flow-lock`
supervisor (`session/flow_lock.py`). Super+L, swayidle's `lock` and `before-sleep` (so `loginctl lock-session`) and Search's
*Lock screen* run `flow-lock` as before, and a user's own swaylock configuration still gets swaylock. On every output, including
one plugged in while locked, it shows the time, the date, the user's name, the battery (UPower's display device, Low and Critical
in the warning and danger colours at the machine's `services.upower.percentageLow` and `percentageCritical`, which the wrapper
exports, as the shell's launcher does), the network (Ethernet, Wi-Fi and its name, Offline), the password field, a Caps
Lock hint, the keyboard layout, and failure and PAM messages; nothing of the session (no notification, window title, app or
document). It follows the light or dark appearance and Reduce motion, sizes from the font, and works from the keyboard alone.

It fails closed: when the lock dies, Niri keeps the session locked (a dark red screen) and the supervisor starts a new lock that
takes the dead one over; after three exits within a minute, or when the lock can't start (a QML error, a missing module, no lock
within 5 s, its PAM service missing), swaylock in Flow's colours takes over. Only exit 0 after the lock was secure, with logind
then reporting the session unlocked, counts as unlocked; once the session was locked, the supervisor never gives up. Core dumps
and Quickshell's crash handler are off for the locks. swaylock's PAM service stays, for the fallback. logind's
`InhibitDelayMaxSec` is 20 s, so before-sleep waits for a lock that needs the fallback.

Tests never type a real password: the lock takes a test-only PAM service name from `FLOW_LOCK_TEST_PAM_SERVICE` only when it
starts with `flow-lock-test`; the guest smoke installs `/etc/pam.d/flow-lock-test` (a `pam_exec` script that accepts one token
it generates) and deletes it afterwards. Nothing shipped sets the variable (`test_flow_lock.py` and the flake's module check
test that). The smoke always ends unlocked: it stops every process of its run by exact PID, then a client takes the dead lock over
and unlocks it (`tests/flow_lock_escape.qml`).

- **`test_flow_lock.py`** (29 tests): the supervisor with stand-in Quickshell, swaylock and loginctl: unlock, restarts after a
  kill and a lost lock, three exits to swaylock, the window, a load failure and a hang to swaylock, exit 0 without ready, or with
  logind still locked, is no unlock, a missing PAM service, swaylock retries, timeouts and giving up (and never after locking),
  the appearance, a user's swaylock configuration, one supervisor and its takeover, `-f`, signals, core dumps off.
  `tests/flow_lock_unit_mutants.py`: 15 neutralised copies of the supervisor, each failing a test (`unit-mutants.log`).
- **`tests/niri_flow_lock_smoke.py`** (guest, `tests/run_flow_lock_smoke.sh`; screenshots and logs in
  `docs/screenshots/2026-12-05-flow-lock/`): groups main, crash, false-exit, pam-missing, daemon, lock-session (`loginctl
  lock-session` through a swayidle running the system's own command), pam-name, battery, fallback, storm, and with
  `--installed` search. The lock must be secure within 3 s. It checks Niri's `LockedHint` and its log ("replacing existing dead lock", no unlock)
  at every kill (SIGTERM, SIGKILL, SIGSEGV; after the crash no core and no trace of Quickshell's crash handler), surfaces by output name, every text on every surface, the screen's pixels for a
  notification and for a second output's colour, the battery against a mocked UPower and the network against the real wired link.
- **`tests/flow_lock_mutants.py`**: 24 neutralised copies of the supervisor and the lock, each failing the smoke at its own check
  (`mutants-*.log`). No mutant targets lock-session, the surface list, the unplug or the charging text.
- **The flake's module check**: the lock's PAM service, swaylock's (which Niri's NixOS module defines too, so it is checked as the
  system has it: it must check the password), no test service or test variable, the inhibit delay, and the battery thresholds
  the wrapper exports, at the defaults and at 30 and 10. `tests/flow_lock_flake_mutants.sh`: 8 copies with one undone each, all
  failing it (`flake-mutants.log`).

**In the guest.** One switch to the branch's build (64beb5b, `hxc21czl…`, `switch-to-configuration test`, logged in
`installs.log`) and back to main 61ea992's (`lr8kz4q8…`), in one hold of the screen lock (`installed-run.log`,
`switch-branch.log`, `switch-main.log`): the installed smoke passed every group but lock-session, whose log ends after the swayidle swap
with the cleanup's own error ("expected one swayidle, found []"), which hid the group's failure; the checkout runs after showed
the cause, a Lock sent before swayidle had subscribed, and both the smoke's wait and its cleanup were fixed, and its 20 mutants then were all caught
(`smoke-installed.log`, `mutants-installed.log`); the screenshots are from that run. The final tree, as a checkout on main's
build (no switch), passed every group, lock-session included, and all 24 mutants were caught (`smoke-checkout.log`,
`mutants-checkout.log`). What changed after 64beb5b was checked from the checkout, the unit tests and the module check only, not
installed: the lock's battery thresholds from the wrapper, and the smoke's later checks.

Not checked: a real battery, real Wi-Fi, `before-sleep` with a real suspend, Super+L itself (wtype's keys don't reach Niri's
bindings), the Caps Lock key itself (the smoke sets the keyboard's capslock LED, which the lock reads), a large font and the screen reader on the
lock, a broken surface on a screen plugged in later (Quickshell would unlock; the lock catches it and the supervisor locks again,
not seen), and touch: a device without a keyboard can't type the password (Flow's on-screen keyboard doesn't show over a lock;
since 2026-12-05 a PIN on the lock's own number pad, see *Lock screen PIN*; a keyboard of the lock's own is still to come).

### Flow lock reads the graphical session (2026-12-12)

flow-lock reads logind's `LockedHint` to confirm an unlock (a lock that exits 0 while the session is still locked is no
unlock), to let a second `flow-lock -f` return at once while the session is locked, and to keep trying while a dead lock holds
the session. Niri sets that hint on the session named by its own `XDG_SESSION_ID`, SDDM's Wayland login that ran
`niri-session` (session 1 in the guest), which logind makes the user's `Display`. flow-lock took the session from its own
`XDG_SESSION_ID` instead. Started from swayidle or Super+L it inherits Niri's. Search's *Lock screen* runs it from the shell,
`flow-shell.service`, whose id is whatever the user manager held when the shell last started. On a fresh login that is Niri's
(on 12 December, after a reboot, the user manager and the shell both had 1), but the installed swipe controller, the shell's
own child, was once found with an ended session's id, 607 (see *A touchpad swipe lands on a place*); how 607 got into the
user manager was not traced. With an id other than the graphical session's, flow-lock read the wrong hint (an ended
session's can't be read; a live ssh session's is always `no`): an exit 0 without an unlock counted as unlocked, leaving Niri's
red screen of a dead lock with no lock to type into, and when nothing could lock, it gave up on a locked session. With a live
session's id, a second `flow-lock -f` (swayidle's before-sleep while Search's lock is up) also waited 15 s and failed. flow-lock
now asks logind for the user's `Display` (`loginctl show-user <uid> -p Display`) and reads that session's hint; with no
`Display`, or a hint it can't read, exit 0 is trusted as before.

- **`test_flow_lock.py`** (38 tests, 5 new): every stage runs with `XDG_SESSION_ID=607`, live and unlocked unless the test ends
  it; the user's graphical session is 7. New: the hint is read from the `Display` whatever `XDG_SESSION_ID` says; a second
  `flow-lock -f` returns 0 while the graphical session is locked; a dead lock holding the graphical session is never given up,
  with a live and with an ended session's id; an exit 0 with an ended session's id is no unlock; no `Display` (an empty answer,
  as logind gives) reads no session. Each fails with `graphical_session` returning `XDG_SESSION_ID` again (the
  `session-from-environment` mutant), as does the existing exit-0 test; `empty-display-is-a-session` (an empty `Display` taken
  as a session id) fails two. `tests/flow_lock_unit_mutants.py` now has 17 mutants and lists every failing test
  (`unit-mutants.log`).
- **`tests/niri_flow_lock_smoke.py`** no longer sets the locks' `XDG_SESSION_ID` to the graphical session: they keep the ssh
  session's, and the preflight refuses to run when that is the graphical session itself (from a terminal in Niri: run it over
  ssh).

**In the guest** (`docs/screenshots/2026-12-12-flow-lock-session/`, `guest-run.sh` and `guest-run.log`, one hold of the screen
lock): with main's supervisor and the locks' `XDG_SESSION_ID` the ssh session's (28), false-exit failed (the supervisor took the
false exit 0 as an unlock and ended, `lock-before-false-exit.log`; the smoke's escape unlocked the dead lock) and daemon failed (a
second `flow-lock` did not return within 10 s). With this branch's, as a checkout on main's build, every group passed (main, crash,
false-exit, pam-missing, daemon, lock-session, pam-name, battery, fallback, storm, pin). Installed (`nkmgcaps…`, built from
43fddb3, `switch-to-configuration test`, logged in `installs.log`), main, false-exit, daemon, search and lock-session passed, then
main 52ee96b's build (`msifr9zq…`) was put back. The guest runs used a live ssh session's id; an ended session's id is shown by
the unit tests only, as is the shell itself holding a wrong id (not seen on 12 December).

### Lock screen PIN (2026-12-05)

A PIN of 4 to 12 digits unlocks Flow's lock screen, with a number pad the lock draws (ADR-0017). Set it in Settings, *Lock
screen*: **Set up PIN** asks for the password first (through `flow-lock`'s PAM service), then the PIN twice. **Change PIN** and
**Remove PIN** are there too. Since ADR-0018 the PIN lives in a store that root owns, and every change needs the account password
(*Lock screen PIN: root-owned store*, below). As first merged, `flow-lock-pin` (`session/lock_pin.py`) kept it in
`~/.local/state/flow/lock-pin`, which let anyone at an unlocked session set one with no password:
- mode 600;
- scrypt, N = 2^15, r = 8, p = 1, 32 MiB;
- a random 16-byte salt and a 32-byte key.

It is checked by its own PAM service, `flow-lock-pin`: pam_exec with `expose_authtok` runs `lock_pin check`, a refusal is delayed
about a second by pam_faildelay, and then comes pam_deny. Nothing else uses that service, so the PIN opens the lock screen only,
never a login, sudo or swaylock. With a PIN set, the lock asks for it first: a "PIN" field that takes digits, the pad on every
output, and "Use password instead", which is always there. A letter typed in PIN mode switches to the password and keeps what was
typed. After a wrong PIN the lock says "Wrong PIN · N tries left". After 5 wrong PINs in a row the PIN is refused, right or not,
until a password unlock (the lock resets the count first) or a new PIN; the lock then asks for the password. The PIN is not
offered when its service is missing (a rollback). The swaylock fallback is password-only.

Tests never type a real password or a real PIN. FLOW_LOCK_TEST_PIN_SERVICE and FLOW_LOCK_TEST_PIN_STATE are honoured only with a
`flow-lock-test` service name. The smokes install their own services in the guest's `/etc/pam.d`, use 6 random digits as the PIN,
and delete both at the end.

- **`tests/test_lock_pin.py`** (21 tests): what is set and checked, 4 to 12 digits, the file's mode, salt, owner, links, FIFOs
  and folders, each bound of a stored hash (with the derivation replaced, so that only the bound refuses), the limit and its
  reset, a try counted before it is checked, a try waiting for another's lock, an unreadable count, a count never left empty,
  `status`, and the command's pam_exec side: the NUL-ended stdin, PAM_TYPE, and a PAM_USER other than the running user.
  `tests/lock_pin_unit_mutants.py`: 29 neutralised copies, each failing a test (`unit-mutants.log`).
- **`tests/niri_flow_lock_smoke.py`**, group `pin` (and `pin-installed` with `--installed`): in both appearances, the pad and
  "Use password instead" on every surface; a wrong PIN pressed on the pad with the pointer gives 4 tries left; the right PIN,
  with a digit too many taken back by ⌫, unlocks. Five wrong PINs typed turn the PIN off, and the checker refuses the right one;
  the password token unlocks and resets the count. Three digits count no try. Digits then letters go to the password check. "Use
  password instead" and back. The PIN typed as the password is wrong. A PIN whose service is missing gets the password. A test
  service named `login` is ignored with its state folder. Installed: the shipped service, a wrong PIN refused after its delay,
  the right one unlocks. `tests/flow_lock_mutants.py` has 14 rows for the PIN, each failing the group at its own
  check.
- **`tests/niri_lock_pin_settings_smoke.py`** (a development shell, `tests/run_lock_pin_settings_smoke.sh`), in both appearances:
  - the section with no PIN;
  - Set up PIN: a wrong token, then the token;
  - a too-short PIN, letters refused, a confirmation that differs, then the PIN saved (mode 600, scrypt, and the checker takes it
    and refuses another);
  - Cancel;
  - Remove.

  Test names without the prefix are ignored. `tests/lock_pin_settings_mutants.py`: 12 copies of the shell,
  each failing it.
- **The flake's module check**:
  - the PIN's service text (pam_exec with `expose_authtok`, pam_faildelay, pam_deny and no pam_permit, pam_unix for the account);
  - its checker running `lock_pin check` with no state folder or test variable;
  - `flow-lock-pin` on the lock's PATH and in the system.

  `tests/flow_lock_flake_mutants.sh` has 7 more copies.

**In the guest.** The final run of 87a12bb, in one hold of the screen lock (`docs/screenshots/2026-12-05-lock-pin/installed-run.log`):
- **On main's build** (61ea992's `lr8kz4q8…`, from the checkout):
  - the whole lock smoke passed, and all 38 lock mutants were caught;
  - the Settings smoke passed, and its 12 mutants were caught.
- **Builds:** the module check passed, and all 15 flake mutants failed it.
- **Installed:** one switch to the branch's build (`ifx29yvd…`, `switch-to-configuration test`, logged in `installs.log`). It exited
  4 because systemd's zram swap unit failed to start; Flow's units started. Then:
  - the installed smoke passed every group, `pin-installed` included: through the shipped `flow-lock-pin` service, a wrong PIN was
    refused after 1.5 s and the right one, pressed on the pad, unlocked;
  - its 38 mutants were caught.
- **Back:** the system profile re-activated, the guest unlocked, and no test PAM file or PIN left.

The run before (a779c6f) is in `first-final-run-a779c6f.log`. Its module check failed on a Nix regex that named a store path
(fixed in 9ae3fc3), which made its flake mutants meaningless. Its installed smoke stopped at an early network reading ("Offline"
while NetworkManager said Ethernet), so the smoke now waits up to 5 s for it.

Not checked: touch itself (the pad is pressed with a virtual pointer), a large font and the screen reader on the pad, and a
tablet after 5 wrong PINs (only the password then works, and the lock has no on-screen keyboard yet: a follow-up).

### Lock screen PIN: root-owned store (2026-12-05)

The PIN's hash and its count of wrong tries now live in a store that root owns, and every change needs the account password
(ADR-0018, which amends ADR-0017). Before, they were the user's own files in `~/.local/state/flow`, so `echo 1234 | flow-lock-pin
set`, `flow-lock-pin reset` or writing the file worked with no password.

- **The store** (`session/lock_pin_store.py`): `flow-lock-pin.socket` (`/run/flow-lock-pin.sock`, mode 666, `Accept=yes`,
  8 connections, 4 for each uid) starts one `flow-lock-pin@.service` for each connection. The service runs as root with no
  capabilities, `ProtectSystem=strict`, `ProtectHome`, no network, `AF_UNIX` only, the `@system-service` system calls, and
  `/var/lib/flow-lock-pin` (0700) as the only writable place. Its Python path holds `lock_pin_store` alone. Each request is one
  JSON line, 4 KiB at most, arriving within 5 s. The caller is the uid from `SO_PEERCRED`. `set`, `clear` and `reset` (when the
  count is above 0) check the password with `pam_authenticate` and `pam_acct_mgmt`, through PAM's own service
  `flow-lock-pin-password` (pam_unix). Checks run one at a time for each user, and a refusal takes at least 2 s, so the store is no
  faster a way to guess the password than the lock. The scrypt hash and the count keep ADR-0017's rules. A hash is read only when
  it is a regular root file that no one else may write, and its scrypt cost must stay within 300 MiB.
- **The client** (`flow-lock-pin`, `session/lock_pin.py`) sends its commands to the socket. `set`, `clear` and `reset` read the
  password from standard input, and ask for it in a terminal. Exit 3 means a wrong password, 2 a bad PIN. `check`, for pam_exec, is
  unchanged for PAM.
- **What you see:**
  - **The lock**, after a password unlock while wrong PINs are counted, hands that password to `flow-lock-pin reset`.
  - **Settings** holds the password from its first step until the PIN is confirmed, and drops it on Cancel, when Settings or Desk
    closes, and after a minute. **Remove PIN** asks for the password first ("To remove the PIN, first your password").
  - **An old PIN** is not imported: the lock asks for the password, and Settings says "A PIN set before Flow kept it safe from
    other programs no longer works: set it up again." The old files are deleted after the next accepted set or removal.

Not closed, as ADR-0018 says: anyone with a moment at an unlocked session can still leave code that runs as the user later (a
key binding, an autostart entry), and such code can end a Wayland lock.

- **`tests/test_lock_pin.py`** (44 tests; on macOS one is skipped, `SO_PEERCRED`): every request with and without the password,
  the 2 s pace and one check at a time across connections, a PIN changed while a check waits, ADR-0017's rules root-side, the
  store's trust checks, the scrypt bounds and memory cap, the PAM conversation (one prompt only, errors as `PAM_CONV_ERR`), bad
  and slow requests, the caller taken from the peer and never from the request, and the client's exit codes, legacy files and
  pam_exec checks. `tests/lock_pin_unit_mutants.py`: 62 neutralised copies, each failing a test (`unit-mutants-mac.log`,
  `unit-mutants-guest.log`; `peer-uid-swapped`, which makes the store trust the uid in the request, can only fail on Linux, and
  was caught in the guest).
- **`tests/niri_flow_lock_smoke.py`**, group `pin`, against a store of the test's own: a store run as root by
  `systemd-socket-activate` from a folder that root makes (`tests/pin_store.py`). Without the password nothing changes
  (`pin.no-password`): `set` with the PIN alone, or with a wrong or no password, and `clear` all fail. A wrong password takes 2 s,
  the hash stays, and the user can't list the store or read or write its files. Reset without the password leaves the count.
  `pin.real-password`: a throwaway account with a random password sets and clears a PIN through the shipped PAM text, a wrong
  password changes nothing, and once the account has expired its right password is refused. `pin-installed` repeats this on the
  shipped socket, store and service. `tests/flow_lock_mutants.py` has 18 rows for the PIN, including `no-account-check`.
- **`tests/niri_lock_pin_settings_smoke.py`**, in both appearances: the old-PIN line; Set up PIN with the password held, the hash
  root's 600; the store refusing a password changed after the first step; Cancel drops the password; Remove PIN asks for it
  (wrong, then right); `held.close` and `held.minute` drop it when Desk closes and after 60 s. `tests/lock_pin_settings_mutants.py`:
  23 copies of the shell.
- **The flake's module check** adds the socket (path, 666, `Accept`, the limits), the service's sandbox, its `ExecStart` (no
  `--store` or `--password-service`), the store-only Python path, libpam, and the password service's text (pam_unix only).
  `tests/flow_lock_flake_mutants.sh` has 18 more copies (33 in all), one of them `MaxConnectionsPerSource = 0` (systemd's
  "no limit").

**In the guest** (`docs/screenshots/2026-12-05-lock-pin-root-store/guest-run.log`). One switch to the branch's build (`cx84k2cx…`,
0ce34a0, `switch-to-configuration test`, logged in `installs.log`; systemd's zram swap unit failed to start, Flow's units started),
then the tests: a first hold at 0ce34a0's tests, a third at 27f36a9's (between them only `pin.real-password`'s client changed).
Across the holds:
- `test_lock_pin` and `test_flow_lock` passed (73 tests).
- The `pin` group passed (both appearances), including `pin.no-password` and `pin.real-password`.
- `pin-installed` passed: through the shipped socket, store and PAM service, nothing changed without the password (a wrong one
  refused after 2 s); a throwaway account set and cleared a PIN with its real password, and its expired account was refused; a
  wrong PIN was refused, and the right one unlocked.
- The Settings smoke passed in both appearances, `held.close` and `held.minute` included.
- Mutants: all 18 PIN rows of the lock (`no-account-check` among them), all 62 unit mutants (`unit-mutants-guest.log`;
  `peer-uid-swapped` caught by `test_the_peer_is_the_kernels_uid`), and all 23 of Settings. The module check passed, and all 32
  flake mutants failed it.
- The installed socket kept 4 connections from one uid open and closed the 5th and 6th at once (the probe and its output are
  at the end of the log, with the switch back).
- After a second nemesis pass (`guest-run-nemesis-2.log`, the same build): the Settings smoke passed again in both appearances, the
  module check passed, and all 33 flake mutants failed it, the new `store-per-source-zero` at its assertion.
- Back: the system profile (main's `lr8kz4q8…`) re-activated and logged; the stale socket file and the empty store folder that
  this branch's install left deleted; no test store, PAM file, throwaway account or process left; the guest unlocked.

Not checked: a real user's own password (the guest's user has none; a throwaway account stands in), a machine whose `flow-lock`
PAM service has modules beyond `pam_unix`, and touch on the pad.

### Displays & Docks (2026-12-05)

Phase 1 of spec §10.2 (F-019): status and DisplayLink's driver. Phase 2, controls for resolution, refresh rate, scale,
rotation and arrangement (spec §10.1), is not started; the page says they are set in Niri's configuration for now.
[ADR-0016](engineering/ADR-0016-displays-status-reader.md) records the design.

**What is built.**
- `flow-displays` (`session/displays.py`) prints one JSON object: each DRM connector with its card, whether a display is
  connected, the card's kernel driver and its backend (`displaylink` for EVDI, `virtual` for a virtual machine's GPU,
  `native` for the machine's own graphics, firmware framebuffers included); Niri's outputs with make, model, mode, scale,
  whether Niri shows anything on them, and their card; and DisplayLink: Flow's switch, EVDI loaded with its version
  (`/sys/devices/evdi/version`: EVDI 1.15.1 has none under `/sys/module/evdi`) and device count, `dlm.service` installed
  and active, docks (USB vendor 17e9) with product name and USB speed, EVDI cards, whether a DisplayLink output is in use,
  and what stops a dock from working (`driver-off`, `evdi-missing`, `service-stopped`). About 60 ms per run in the guest.
- Settings, **Displays & Docks** (a section of Desk's Settings, after Session recovery): each display by its Flow name
  (Main, External N, from the controller's displays; *Off* for an output Niri does not use), make and model, connector,
  mode and refresh, scale and backend; DisplayLink's switch, driver, EVDI, EVDI cards, service and docks; when a dock
  does not work, the problem and its fix in steps, with the configuration lines and commands selectable to copy (for
  the driver: the download page and the `mv` and `nix-prefetch-url` commands from nixpkgs' `displaylink` package);
  Refresh.
- Quick settings' **Displays** row: "1 display", "2 displays · DisplayLink" when an output on an EVDI card is in use, or
  "DisplayLink dock not working" in the warning colour. A click opens the page.
- A **notification**, "DisplayLink dock not working", once per plug-in of a dock that does not work, through the
  low-battery warning's path; taken back when the dock works or goes. The plug-ins warned about are kept in
  `$XDG_RUNTIME_DIR`, so a shell restart does not warn again.
- `services.flow.displaylink.enable` (off by default) adds `"displaylink"` and `"modesetting"` to
  `services.xserver.videoDrivers`, which turns on nixpkgs' DisplayLink module (EVDI, `dlm.service`, its udev rule) and no X
  server. Allowing the unfree package (`allowUnfreePackages`) and downloading the driver are the user's, as the option's
  description says.
- The reader runs when Quick settings opens, when Desk opens with Settings shown, on Refresh, at shell start, and 1.2 s after udev
  reports a USB device or DRM card (`udevadm monitor`, resident in the shell). Never on a timer.

**What was checked.**
- 20 unit tests on fake sysfs trees (`tests/test_displays.py`): no EVDI; EVDI loaded with no device; EVDI's version
  where older versions put it; the switch on with EVDI not loaded; the switch on
  with systemctl not answering; a dock with the switch off; a dock with the service
  stopped and then running; a driver installed outside Flow; systemctl not answering; an EVDI card with a connected
  connector; an EVDI card with none; an output Niri turned off on an EVDI card (not in use); a laptop with built-in
  and HDMI outputs and one Niri output whose connector name is on two EVDI cards; a connector name on two cards; malformed files (no driver link, odd status, no status, garbage numbers and
  service output, non-object Niri entries); Niri not answering; no DRM or USB at all; the test-only options; `main`.
- The module, evaluated in the guest from the pinned nixpkgs, both ways: with the switch on, the build graph gains
  only `displaylink-6.3.0-48`, its zip (`requireFile`), `evdi-1.15.1`, `unit-dlm.service`, the udev rule and
  `40-displaylink.conf` (a text file for X, which Flow does not run); the X server and xrandr derivations are the same
  five as with it off. CI now evaluates `nixosConfigurations.test-displaylink` (the unfree driver allowed in that
  fixture only) and builds `checks.aarch64-linux.displaylink`, which asserts EVDI, `dlm` and the udev rule with the
  switch on, none of them with it off, no X server either way, and the reader's wrapper passing the switch.
- The guest smoke (`tests/niri_displays_smoke.py`, `tests/run_displays_smoke.sh`), a development shell of this branch,
  main's build installed, no system switch. Results and screenshots are in
  [2026-12-05-displays-docks](screenshots/2026-12-05-displays-docks). EVDI: the guest loads EVDI 1.15.1 at boot
  (its machine configuration, `/etc/floe-test/displaylink.nix`), so the smoke did not build or insmod it. It added
  one device through `/sys/devices/evdi/add`, saw the new card on the page through udev with no refresh, and removed
  the device in a `finally`. Niri kept running with the EVDI card present (its connector stays disconnected: nothing
  connects one without DisplayLinkManager and a dock). A dock with the switch off and a dock with the service stopped
  use the reader's test-only options (`--test-usb-root`, a fake USB tree; `--test-no-service`). The smoke also
  checks: the row's click puts the page's heading on screen; Quick settings opening, and Desk opening at Settings,
  each read a scale changed through `niri msg` (no udev event); one warning per plug-in, a second for a replug, both
  taken back on unplug, and none again from a restarted shell while the same dock stays in. Each check was proven
  able to fail by a mutant of the shell or the reader (`neutralise.sh`, log in the screenshots folder).

**Not checked.** Reaching the fix's commands by keyboard (they take Tab focus and scroll into view, but no smoke
presses Tab); the notification's text when the problem changes while a dock stays in (it keeps the first text, see
ADR-0016); a real dock (none has been passed to the guest); an EVDI connector with a display, and Niri showing an
output on an EVDI card; "EVDI not loaded" in the guest (unit-tested); the installed shell (the smoke runs a development
shell); the module built (it is evaluated; the
driver needs the downloaded file); x86-64; suspend and resume.

**Found and fixed: each shell left its `udevadm monitor` running (2026-12-12).** On 11 Dec one stop of `flow-shell`
in the guest logged "Unit process N (udevadm) remains running after unit stopped" 18 times, one per earlier restart.
Quickshell ends a `Process`'s program only when it quits by itself (its destructor kills it). It has no SIGTERM
handler, so systemd's stop, like SIGKILL, ends it at once and leaves every program it started. The unit's
`KillMode=process` leaves them too, and stays: `mixed` or `control-group` would also end the Flow actions that are
meant to finish after a restart (*Shell restart during a Flow action*, above) and apps that missed their scope. The
controller and the menu reader already ran under `setpriv --pdeathsig TERM`. The monitor did not, and it writes only
when a device comes or goes, so it never noticed its reader was gone. It now runs under the same wrapper.
`tests/niri_shell_children_smoke.py` (`tests/run_shell_children_smoke.sh`) ends a development shell by SIGTERM and by
SIGKILL and, with `--installed`, stops and kills the unit's shell. Each time, every process below the shell (Flow
actions aside) must end within 10 s, the monitor and the controller among them. With the wrapper neutralised
(`command -v setpriv-neutralised`, everything else kept), all four cases fail with the monitor left running, on a
development shell and installed. Main's installed build fails both installed cases the same way, and the branch
passes all four. A reviewer's second mutant, `--pdeathsig clear`, fails both development cases too. Logs and
screenshots: [2026-12-12-udevadm-monitor-leak](screenshots/2026-12-12-udevadm-monitor-leak).
- **A crash still leaves them.** On SIGSEGV, SIGABRT and the like, Quickshell 0.3.2's crash handler forks its crash
  reporter, then replaces itself with a new Quickshell under the same PID (`execve`, `src/crash/handler.cpp`). It
  relaunches the configuration unless the crash came within 10 s of launch. No process dies, so pdeathsig does not
  fire. A SIGSEGV to a development shell of the branch 13 s after launch left the old monitor, controller and
  controller's `gdbus monitor` running beside the new shell's (a reviewer's run in the guest). With
  `QS_DISABLE_CRASH_HANDLER=1` the shell exits instead, and none of the three survived. Neither the smoke nor the fix
  covers this; the controller has the same gap.
- **The upgrade.** The switch to a build with the fix stops a shell without it, which leaves one more monitor. Monitors
  already left in the unit's control group stay until a USB or DRM event (they die writing to their closed pipe) or the
  end of the session, and every later stop logs them as remaining. The controller and its `gdbus monitor` are also
  still logged as remaining on each stop, as they end a moment after the shell; they do end.

**The displays smoke's `evdi` check failed 4 times on the branch, then not again (2026-12-12).** Run on development
shells of the branch to show the wrapped monitor still triggers its read, it failed 4 times in its first 6 runs with
"the reader's connectors of cardN: []", then passed 10 in a row; main passed all 17 runs, alternated with the
branch's. All four failures fell between 06:42 and 06:45 by the guest's clock, while the runner stopped and started
the installed shell around each run (it hit the unit's start limit at 06:45); none came after. The failing page lists
the card but not its connector, which is what a read already running when the device was added gives: the reader
lists the connectors before EVDI's cards, and the check takes the first status that names the card. The monitor's own
read comes 1.2 s after the last event, when both exist: a timeline of both shells' reads (`flow-displays` wrapped to log
each run, a separate `udevadm monitor` beside them) showed it 1.25 s after the events in each. Why only the branch's
runs hit this is not known. The smoke is unchanged. Every run: `displays-evdi-runs.txt` in the screenshots folder.

**Niri never closes a removed DRM card (Niri 26.04, investigated 2026-12-05).** Each EVDI device added and then
removed leaves one open DRM file in Niri, held through two descriptors on the deleted `/dev/dri/cardN`. Each such file
holds one reference to the `evdi` module, so EVDI cannot be unloaded until Niri exits. It also keeps the card's DRM
minor number and its connector in Niri's tables.
- *Evidence.* The guest ran main's build (`lr8kz4q8…-nixos-system-floe-test-26.11.20261107.f4a03c0`) with Niri 26.04,
  kernel 6.18.62 and EVDI 1.15.1; Niri had been running since 4 December. Before: evdi's use count
  (`/sys/module/evdi/refcnt`) 15, EVDI devices 0, and Niri held 30 descriptors on 15 deleted cards (card2–card16, two
  each), one card for each earlier add and remove. One `echo 1 | sudo -n tee /sys/devices/evdi/add`: card17
  (226:17), count 1, use count 16, two descriptors on it. One `remove_all`: count 0, use count still 16, and the
  descriptors 32, now on 16 deleted cards. The two descriptors on each card are one open file (`kcmp`), so there is
  one DRM client per card, which matches the use count. Who holds the second descriptor was not traced. From
  `niri::backend::tty`, Niri logged `removing device: 57873`, then `WARN error creating DrmNode`, and nothing more.
  Its journal has that pair for all 16 removals since it started, one for each card it holds.
- *Cause.* In Niri's `src/backend/tty.rs`, `device_removed()` first calls Smithay's
  `DrmNode::from_dev_id(device_id)` (the `drm` crate 0.14.1, re-exported by Smithay `ff5fa7d`). On Linux that checks
  that `/sys/dev/char/MAJ:MIN/device/drm` exists. The kernel deletes that link before it sends the remove uevent
  (`device_del()` calls `device_remove_sys_dev_entry()` before `kobject_uevent(KOBJ_REMOVE)`), so the check always
  fails for a device that is really gone. For card17 the path existed while the device was present and was gone
  after `remove_all`. Niri logs the warning and returns. It never runs the rest: disconnecting the card's
  connectors, removing the device from its table, its lease global and event source, dropping the `DrmDevice` and
  its GBM device, and closing the session fd. Nothing in that path depends on the driver, so any DRM card that really
  goes away leaks the same way (a GPU unbound, an eGPU unplugged). A card removed while the session is inactive
  goes through the same `device_removed()` when the session comes back, so a VT switch does not release it either.
  Niri's `main` has the same code (`cdd93aa`, 2026-12-05), and so does Smithay's example compositor, anvil.
- *Upstream.* The same warning after a GPU went away is in a log posted to discussion
  [#2247](https://github.com/niri-wm/niri/discussions/2247) (2025-08-18, after the NVIDIA module was unloaded), where
  others report outputs that stay after their GPU is gone. Issue [#3681](https://github.com/niri-wm/niri/issues/3681)
  reports outputs that no longer exist on an EVDI 1.14.15 machine; it was closed as not reproducible, with no logs,
  and this is a likely cause. Neither names the cause. Discussion [#683](https://github.com/niri-wm/niri/discussions/683)
  and issue [#3993](https://github.com/niri-wm/niri/issues/3993) are about Niri holding a GPU that is still present,
  which is a different problem. Searches of niri-wm/niri issues, PRs and discussions, Smithay/smithay and
  Smithay/drm-rs ("error creating DrmNode", `from_dev_id`, `is_device_drm`, EVDI, DisplayLink unplug, GPU unplug)
  found nothing else. A draft issue is in the session notes, not filed.
- *What it costs.* No CPU: Niri used 0.01 s in 10 s. But the kernel frees a card's minor number only when its last
  open file closes, and the leaked minors are not reused (card2 to card17 so far). Primary minors come from 0–63.
  After that the kernel hands out minors from 192 up, and the `drm` crate (0.14.1, and its master today) gives such
  a minor no node type, so Niri's `device_added()` rejects the card. With card0 and card1 in use, a Niri session
  that has leaked 62 cards ignores the next dock until logout. The guest is at card17, so it has 46 cycles left.
  That is read from the kernel and `drm` crate source, not run. Niri also keeps each leaked card's connector: its
  output list is built from every device it still holds. The guest cannot show that, because `niri msg outputs`
  is keyed by name, and simpledrm's card0 has a connected `Unknown-1` of the same name and mode (800×600) as the
  EVDI cards' connectors. The *Off · Unknown display, Unknown-1* row in this section's screenshots is that card0
  output, or a leaked one under the same name. A real dock's connector has its own name, so a leaked one would
  probably show as an extra output that is off.
- *Not checked.* Another driver: the virtio card is the guest's only display, simpledrm is its console framebuffer,
  and this kernel's vkms has no configfs, so loading it would add a connected output to the session that, with this
  bug, could not be removed. A card removed while Niri shows a picture on it: no EVDI connector got one here (Niri
  tried card17's `Unknown-1` at 800×600 and could not create its DRM compositor). Whether a real dock's unplug
  removes its EVDI card at all depends on DisplayLinkManager, which needs a dock to check. That logging out
  releases the cards follows from Niri exiting, but was not tried.
- *What Flow does.* Nothing in code, and Niri is not changed. Flow cannot close another process's descriptors, Niri
  has no newer release with a fix to pin, and patching Niri belongs upstream. It is a known limitation: after a dock
  is unplugged, EVDI stays loaded and its old cards stay open until the user logs out, which restarts Niri. Nothing
  short of that releases them. That matters when EVDI must be reloaded (after a DisplayLink driver update), when a
  removed display stays listed, and after many unplugs in one session (the minor limit above). In the guest, smokes
  that add EVDI devices should keep to one cycle per run, as `tests/niri_displays_smoke.py` does, and Niri should be
  restarted (with the user's consent: it ends their session) before the cards near card60. The reader could count
  the deleted cards Niri holds (`/proc/<niri>/fd`) and the page could suggest logging out. That is not built, and
  is worth building if a real dock shows the leak.

**A hardware test on a real dock** should cover, in [hardware testing](hardware-testing.md#displaylink-dock)'s order:
the switch off (one notification, the page's fix followed as written makes the dock work); the switch on (EVDI loaded,
a card, the service running, the display as *External N* with *DisplayLink*, the row's *· DisplayLink*, no
notification); unplug and plug in again (the same number, no notification; after the unplug, whether the display
leaves `niri msg outputs` and whether Niri holds a deleted `/dev/dri/card*`, see above); the service stopped (one notification,
`sudo systemctl restart dlm` brings it back); mixed outputs (the right backend for each, a window moved between them,
video and the pointer crossing, frame drops noted); suspend and resume on bare metal. Record the dock's name, USB IDs,
USB speed and the monitor's make, model and mode. F-019 passes only for docks tested by name.

### Memory pressure (2026-12-05)

The desktop stays responsive when memory runs out, and an app closed for it is named.
[ADR-0019](engineering/ADR-0019-memory-pressure.md) records the design and its measurements.

**What is built.**
- Flow's shell (with its controller and helpers), `flow-api` and the screenshot portal run in the user manager's
  `session.slice`, beside Niri, D-Bus and PipeWire; on main they were in `app.slice` with the apps. `session.slice` has
  `MemorySwapMax=0` (the desktop's memory never goes to zram) and `CPUWeight=500`. Flow's lock moves its supervisor
  (and so its lock) into a scope of its own there before it locks, whoever started it (swayidle, Super+L); the shell
  starts the on-screen keyboard there.
- `app.slice` has systemd-oomd's `ManagedOOMSwap=kill` (memory and swap both past 90%: the app using the most swap
  goes) and `ManagedOOMMemoryPressure=kill` at 60% for 10 s (an app thrashing). session.slice has no `ManagedOOM`
  setting; the module warns if `systemd.oomd.enableUserSlices` or `enableRootSlice` is on.
- An app Flow opens from its desktop entry (Search, pins, Groups, recovery, the shell's Files, connection editor and
  Wi-Fi settings, and flow-api's FocusSpace on a closed pin) runs in `app-flow-<desktop id>-<random>.scope`, systemd's
  desktop convention, so the scope says which app it is.
- The controller reads oomd's `Killed` signal (`gdbus monitor` on the system bus; restarted with a backoff if it ends),
  keeps this user's app.slice kills, names the app from the unit (`session/oom_notice.py`: Flow's, Niri's and Flatpak's
  scopes, D-Bus-started services; the desktop entry's `Name=`), and the shell posts "*App* was closed" ("Memory ran out.
  Unsaved work in *App* may be lost."; "An app was closed" and "…in it…" when nothing names it) at critical urgency:
  the banner stays up until the Island or the notifications are opened, and the notice stays in the inbox. The controller's stats list the last 100 notices.

**What was checked.** In the guest (4 CPUs, 7.7 GiB, 4 GiB of zram) by `tests/niri_memory_pressure_smoke.py`, with a
memory hog opened from its desktop entry by Flow's own launch path, the shell under test in session.slice, and a
sampler timing Niri, the controller and the shell twice a second:
- memory running out (`swap` group): oomd closed the hog for `memory-used` at 26.5–27.3 s with swap at 90%, and the
  kernel's killer did nothing; on main's policy the kernel's killer closed it every time, with no notice;
- the hog ran in `app-flow-flow\x2dtest\x2dmemory\x2dhog-<random>.scope` in app.slice, and oomd closed nothing else;
- Niri answered within 15 ms and the shell within 310 ms throughout; session.slice held no swap at any sample; Niri,
  the shell and its controller were the same processes afterwards;
- the banner "Memory Hog was closed" showed within 0.3 s of the kill and was still up 7 s later, and the notice was in
  the inbox;
- memory held full for 150 s below oomd's limit (`hold`): nothing closed, session.slice held no swap (175 MiB on main's
  slices);
- one app thrashing (`pressure`): oomd closed it for `memory-pressure`; CPU (`cpu`): a burst of the desktop's work took
  about 1.5 times as long beside busy apps, against 2.15 at main's weight.

Switching each piece off makes the check it serves fail (`tests/run_memory_pressure_mutants.sh`, the flake's
`tests/memory_pressure_flake_mutants.sh`, `tests/memory_pressure_unit_mutants.py`; the table is in the ADR). The lock
smoke checks the lock runs in its session.slice scope for every way it starts. Screenshots and logs:
`docs/screenshots/2026-12-05-memory-pressure/`.

Unit tests: `tests/test_launching.py` (scope names, escaping as `systemd-escape` does), `tests/test_oom_notice.py` (the
signal's text, units to apps, the controller's watch, restart and backoff, the notice reaching a client of the
controller; the shell's notice text and urgency, read from shell.qml, which no unit test runs). `flake.nix`'s module check asserts the slices and the policy.

**Not covered.** The kernel's own killer, when it acts first, closes an app with no notice (memory filling faster than oomd's checks, every 150 ms, can do it; no run here did). A kill while the
controller is restarting is not announced. swayidle is spawned by Niri into app.slice and could in principle be chosen
(it is the smallest candidate, so the last); without it the screen no longer locks by itself. Real hardware, real apps (Firefox, an IDE) filling memory, and the
1 GiB devices of docs/performance.md were not run.

## A touchpad swipe lands on a place (2026-12-10)

For [ADR-0020](engineering/ADR-0020-floe-or-omarchy-trial.md)'s bar check 3, chosen in
[ADR-0021](engineering/ADR-0021-swipe-lands-on-a-place.md) (option B). Niri 26.04 has no gesture binds: its
three-finger sideways swipe scrolls the view and snaps to the nearest column edge, so it could stop inside a side-by-side
Group or pass several places after a flick. Now the resident controller also reads the touchpad through libinput
(`session/swipe.py`) and sees the same swipe. When the fingers lift, it focuses the next place from the one the swipe
began on, through `flow-spaces navigate`, the path of Super+Left and Super+Right. Niri still draws the drag; its
animation turns towards Floe's place. The direction comes from the fingers' travel alone: past about 6 mm, one place
that way; short of it, or past the last place, the place it began on. Swipes are ignored while Niri's overview is open
and while the session isn't the seat's active one. A udev rule gives the seat's user read and write access to touchpads only, not
keyboards. If libinput can't be loaded, the controller says so in its log and swipes are Niri's own, as before.

- **Two displays.** Niri moves the display under the pointer, which need not have focus. The controller records each
  display's active window when a swipe begins, and the swipe lands on the display whose active window Niri changed.
  If none changed, the swipe may have been on another display that Niri snapped back or that had no place to go, so
  nothing moves; a swipe that ended while another landed lands on the focused display then, from where that landing
  went.
- **A Layer.** A swipe from a Layer moves from the space beneath it, the tiled window the controller saw last active
  there, and a short one leaves the Layer focused.
- **A whole Group.** A side-by-side Group is brought whole into view by a swipe, Super+Left/Right, the wheel or
  Super+N: Flow focuses the Group's two ends before the app, since Niri scrolls only as far as the focused column
  needs. Before, Super+2 onto a Group from a full-screen app showed two thirds of that app and one of the Group.

**Shown in the guest** (Niri 26.04, 1280×800, the branch's build installed), by `tests/niri_swipe_places_smoke.py
--layer --displays` with a uinput touchpad. The places were a Figma-like app, a three-app side-by-side Group, a
browser-like app and a stacked Group. 52 swipe landings and 29 Super+N presses were all where expected: slow, quick,
half, short of the distance, two and three in a row, four from a Layer (one raised over a place before Niri had
recorded its focus), and with Virtual-2 on and focus on the first display: two that landed on Virtual-2, two there
that Niri snapped back or had nowhere to go and that moved nothing, a flick from a Layer on the first display that
landed, one on Virtual-2 while a Layer had focus on the first display, which stayed its active window, and the three known-limit cases below. They were judged from the screen's pixels: the place whole on the display and nothing
else but a 4 px sliver. Landing took 333 ms at the median from the fingers lifting, Niri's animation included. Each
part switched off failed the same smoke: the landing, 35 landings off target; the Group's ends, 9; finding the display
Niri moved, 4; moving nothing when that isn't known, 5; `focus-tiling` beneath a Layer, 1; giving that Layer its focus
back after a swipe on the other display; the space beneath a Layer; the controller's record of it; and watching the
session in the controller's environment, which the smoke refused. A swipe that begins or ends while a landing runs
waits for it; two flicks did begin during one, but whether starting them from Niri's state instead lands them
elsewhere wasn't shown, so only the unit tests show the waiting matters. The controller watches the user's graphical
session as logind names it, not `XDG_SESSION_ID`: an earlier run found the installed controller watching a session
that had ended, taken from the user manager's environment. Screenshots and logs are in
[2026-12-10-swipe-places](screenshots/2026-12-10-swipe-places).

**Not shown, or not right:**
- The trial's Intel MacBook Air touchpad (bcm5974, through libinput) is untested on the Air: its units per
  millimetre, palm rejection and jitter. The 6 mm distance comes from the guest's uinput touchpad, about 9.7 libinput
  units per millimetre.
- A real monitor through the dock.
- **Known limits, with two displays,** both shown in the guest. Niri's IPC doesn't say which display the pointer is
  on, so Floe goes by which display's active window changed:
  - A half swipe on the focused display that Niri snaps back stays where it was, with or without a Layer; with one
    display it lands on the next place. Nothing changed, so Floe can't tell it from a swipe on the other display.
  - A swipe on the other display while a Layer is its active window keeps Niri's own snap there, which can stop inside
    a Group. Niri leaves the Layer as that display's active window, and Floe can't ask what moved beneath it without
    moving focus to that display. On the focused display Floe asks (`focus-tiling`), so a Layer there is handled.
- Typing and Niri's window switcher: Floe's libinput sees no keyboard, so disable-while-typing doesn't hold back a
  three-finger swipe just after a key, and Floe lands swipes while the window switcher is open, which Niri ignores.
- The controller's CPU (0.02% at rest, 2.9% while a finger moves) is the guest's, on its host's processor, not
  the Air's.
- Any process of the seat's user can open the touchpad read and write under the udev rule (logind's ACL): it could
  write touchpad clicks or grab the touchpad (ADR-0021, Exposure).
- Switching to another session or a text console (logind's active session) isn't tried in the guest, nor a touchpad
  plugged in while the session isn't active, which the controller doesn't open until it starts again.
- A controller busy for longer than a swipe when it begins lands one place past Niri's snap.
- Overview and switcher clicks on a Group's app still focus the app alone, so the Group they bring into view can be cut.

## ADR-0020's daily log, recorded by Floe (2026-12-12)

The trial's daily log ([ADR-0020](engineering/ADR-0020-floe-or-omarchy-trial.md), *3. The daily log*) is kept every
workday, so on Floe it has to take a minute. Floe now records the counts as they happen (`session/trial_log.py`), and
`flow-trial-log` prints the day's line, takes the user's two judgments (`add --missed "no" --comfort 4`), corrects a
count, and exports `log.md` for `docs/screenshots/<date>-direction-trial/`. ADR-0020 §3 lists what fills each field
and what counts. Nothing was added to the lock screen or Search.

- **Who records what:** the controller reads Niri's events for Rearrangements and app windows closing (a core dump
  then looked up in the user's journal by a helper of its own, as systemd-coredump writes it a moment later); the
  `flow-shell` unit's `ExecStopPost` records the shell failing and its `ExecStartPost` its return; a drop-in on
  `niri.service` records each session's start (with the build) and end, and a session that never ended; the lock
  notes the places at lock and checks them at unlock; automatic recovery checks them at each Niri session's first
  shell start; `flow-spaces` records a resize with Flow's keys and marks Flow's own Niri actions. Each writes only when
  its wrapper sets `FLOW_TRIAL_LOG=1` (`services.flow.trialLog.enable`, on by default), so the unit tests never write
  to the user's log. A development copy of the shell run on an installed Floe does: it calls the installed
  `flow-trial-log`, and so do the guest tests, which back up and put back the log's folder.
- **What a run in the guest found.** The first runs counted Notes as rearranged when Draw crashed (Niri tells the
  window a close moved before the close itself), counted the shell's exit 255 at every log out as a crash, and missed
  a place that closed and opened again between two of the controller's refreshes. A change is now judged only once
  1 s has passed with no window opening or closing either side of it, a shell that fails within 10 s of a clean
  session end is part of that end, and a window closing marks its app missing from its pinned place at once.
- **What the review found.** A process that crashed closed all its windows and was counted once per window; it is
  now looked for once and counted once (its process ID and signal). A Group's member that crashed and opened again
  was never *back*, as only a place left with no window could come back; a crash is now judged by its pinned place
  and app. The line names apps by their desktop entries' names, read when it is printed (an app removed since shows
  its ID). Recovery claims its check with `O_EXCL` after it has run, a lost session goes on the day it was last seen,
  `export` keeps Floe's rows for days the local log lacks, and the lock reads the time asleep as it starts. Whether
  Firefox's and Chromium's crashes dump core here is untested, so a browser crash may be missing; ADR-0020 says so.
- **What a second review found.** A crash's line is written once its core dump is found, which for a large process takes
  seconds, so an app opened again quickly had its *back* written first and read *not back*: back is now judged by the
  events' times. A place counted as back when any window of the crashed app was left in it, when another app of a Group
  reopened, or when an emptied place had any window again; the controller now waits until the place has the app's
  windows back to as many as when the latest of them closed, that one counted. A crashed window in no place was given
  its app's pinned place; it now has none. A process with windows in two places was named by the first to close; the
  controller now looks for its core dump once per process and place, and the line names every place of one crash. A
  systemd-oomd kill was given the places of every window of its app; it now gets those of the windows of the unit it
  stopped (each window's process's unit read from its cgroup). A process ID used again more than 10 s later is another
  crash. The guest smoke passed again on the fixed build, and failed at the app crash with the core dump lookup
  neutralised, or with a crash's place never judged back (`back`); in that run the crash's line came first, so the
  reordering itself, and another app's return not counting, are shown by the unit tests only. The controller keeps what
  it waits for in memory: a controller restart between a crash and the app's return leaves the crash *not back*. Logs
  are in [2026-12-12-trial-log-back-by-time](screenshots/2026-12-12-trial-log-back-by-time).

**Shown in the guest** (Niri 26.04, 1280×800, the branch's build installed with `switch-to-configuration test`) by
`tests/niri_trial_log_smoke.py` (`tests/run_trial_log_smoke.sh`): two pinned stand-in apps, Draw and Notes (Foot running
`cat`). One run went through, each step checked in `flow-trial-log today`: a drag of Draw's edge with Super and the
right button on a uinput keyboard and Niri's virtual pointer (Rearrangements `1: Draw`), then Super+2, Super+1, and Flow
moving Draw's place after Notes and back (`flow-spaces right` and `left`; still 1); the shell's main process killed by
SIGKILL (`shell (killed by SIGKILL; back in 2 s)`); Draw killed by SIGSEGV, its core found in the user's journal, and
Draw opened again by Super+1 (`Draw (SIGSEGV; place Draw back)`); a log out by Niri's quit with Notes' desktop entry
removed, and back in through the display manager (Lost places `1: flow-trial-notes (after log out, recovery paused)`,
Notes named by its ID as its entry was gone; the crashes and the rearrangement unchanged); then `add` and `export`. The
day's line:

```
| 2026-12-12 | Floe | system w23pnklq (Floe unknown) | 1: Draw | 1: flow-trial-notes (after log out, recovery paused) | 2: shell (killed by SIGKILL; back in 2 s), Draw (SIGSEGV; place Draw back) | no | 4 |
```

Each count was then neutralised in turn, in a copy of the installed session Python bind-mounted over its store path
(its `__pycache__` removed, the change checked in force before the run): the rearrangement rule, the rule that
Flow's own moves don't count (Flow's two moves then counted: `3: Draw (2), Notes`), the shell unit's failure, the
core dump lookup and the lost-place check. Each run failed at its own step and was put back. The unit tests
(`tests/test_trial_log.py`, `TrialLogTest` and `MainTest` in `tests/test_flow_controller.py`, and the systemd-oomd
case in `tests/test_oom_notice.py`) cover the counting and the line, and `tests/trial_log_unit_mutants.py` changes
99 rules, guards and hooks one at a time, each caught. Logs are in
[2026-12-12-trial-log](screenshots/2026-12-12-trial-log).

At one of the five log outs in these runs the shell's unit started the shell twice within a second (its restart
after the shell's exit 255 as Niri went, then the new session's start); the first was stopped about a second later.
The daily log now copes (its check is once per Niri session); whether recovery is affected wasn't traced.

**Not shown:** a real lock with a suspend (the unlock check is unit-tested, and the lock's calls are checked against
`flow_lock`'s supervisor in a unit test); a reboot (*restart*) and a power loss (*session that never ended*),
unit-tested only; systemd-oomd stopping an app (unit-tested with a stand-in monitor); a Group's member crashing or
resized by the pointer, a crashed app with another of its windows left in its place, and a process with windows in two
places (the controller's unit tests cover each); the Floe commit on the guest, which builds from a `path:` input and so
reads *unknown*; the trial machine.

## The on-screen keyboard from both ways in (2026-12-12)

`flow-keyboard` (ADR-0007) is started two ways: Niri's Super+Shift+K, with Niri's environment, and Quick settings'
*On-screen keyboard* row, with the shell's (flow-shell.service, through `systemd-run --scope`). Its PID file was keyed
on `XDG_SESSION_ID`. A user service takes that from whatever was last imported into the user manager, so the shell's
id can be another session's or one that has ended, as with the swipe controller (ADR-0021) and flow-lock. With two
ids there were two PID files: neither way could hide the keyboard the other showed, and each started a second one.

- **Now:** the PID file is keyed on `WAYLAND_DISPLAY`, the display the keyboard shows on, which Niri gives both ways
  (libwayland's `wayland-0` when unset). The script is `session/flow-keyboard.sh`; `modules/flow.nix` wraps it with
  wvkbd, procps and util-linux on its PATH. A second Niri session of the same user has its own display, so its own
  keyboard.
- **Tests:** `tests/test_flow_keyboard.py` runs the script with a stand-in wvkbd: the same display under two session
  ids (and none) toggles one keyboard, another display starts its own, display names become one file name, and a PID
  file naming another process is never signalled. With the key back on `XDG_SESSION_ID` two of its tests fail; with the
  keyboard keeping the lock's descriptor, two time out. It needs Linux (SIGRTMIN, `ps`) and skips elsewhere.
- **In the guest:** `tests/niri_keyboard_toggle_smoke.py` restarts the installed shell with `XDG_SESSION_ID=607` in the
  user manager (Niri had 163), then clicks the row with the pointer and presses Super+Shift+K on a uinput keyboard.
  On the branch's build (`sviqy9ki…`, commit 56809e0) the row showed a keyboard, the chord hid it and showed it again,
  and the row hid it, with one wvkbd throughout and one PID file, `flow-keyboard-wayland-1.pid`. On main's build
  (`msifr9zq…`) the chord started a second keyboard (`flow-keyboard-163.pid` and `flow-keyboard-607.pid`). The smoke
  puts the manager's `XDG_SESSION_ID` back as soon as the shell has restarted. Screenshots and logs are in
  `docs/screenshots/2026-12-12-keyboard-pidfile/`.

Open:
- A keyboard shown before an upgrade to this change has a PID file under the old name, so the first toggle after the
  switch starts a second keyboard. Hide it before switching, or log out.
- The keyboard's memory-pressure protection (ADR-0019) depends on which way started it: the row puts it in a
  `flow-keyboard-*.scope` in session.slice, while Super+Shift+K leaves it in Niri's spawn scope.

## ADR-0020's check 6 in the guest: a call in the trial's web app (2026-12-12)

Check 6 is a Teams call with audio, a microphone, the camera and screen sharing. Until now only Firefox's portal screen
casting had passed in the guest (F-012). Teams can't be signed into there (no real Microsoft sign-in in tests), so
`tests/niri_call_smoke.py` (runner `tests/run_call_smoke.sh`) makes the call with a page that calls itself:
`tests/call/index.html`, served from 127.0.0.1, sends the camera and the microphone (`getUserMedia`) and the screen
(`getDisplayMedia`) through one `RTCPeerConnection` to another, shows and plays what arrives, and reports it to the
smoke. It opens the way the trial opens Teams (ADR-0022): a Chromium `--app` window from a desktop entry with the
installed Teams entry's Chromium and flags, launched with gio in a systemd scope of its own (Flow's helpers launch apps
the same way, in scopes they name), with the Niri session's environment.
It sits side by side in a pinned Group with two more web apps of the same profile (plain pages standing in for
ChatGPT and Messages), at the trial's 553, 300 and 426 px. The differences from Teams' entry are a profile of the
run's own and `--password-store=basic` (the guest's automatic login unlocks no keyring; ADR-0022, *The keyring*).

**The fake devices**, made by the smoke for the run and removed after it, never part of Floe's module:
- **Camera.** v4l2loopback, built for the running kernel (`nixosConfigurations.floe-test`'s
  `boot.kernelPackages.v4l2loopback`) and loaded with `insmod`, fed GStreamer's SMPTE bars at 640×480.
- **Microphone.** A 440 Hz tone (`pw-cat`) played into a null sink, whose monitor a remapped source offers as the
  microphone.
- **Speakers.** A null sink whose monitor is recorded. Both are the defaults by their WirePlumber priority, so the
  user's chosen defaults aren't written: the runner checks WirePlumber's `default-nodes` is as before once WirePlumber
  stops after the run.

The smoke removes them however it ends: on SIGTERM and SIGHUP (an ssh drop) too, through its clean-up, and the runner
removes what a smoke killed outright leaves (its windows, folders, feeders, PulseAudio modules and v4l2loopback).

**Results.** On main's build (`msifr9zq…`), all 27 checks passed, 3 times in a row, each time with the user's Flow
state and WirePlumber's default devices the same afterwards (the rest of WirePlumber's state, where it remembers the
volume of every node it has seen, is put back as it was). Ended mid-call by SIGTERM to the runner, the smoke cleaned up
itself; killed outright, the runner closed its windows and removed its feeders, PulseAudio modules, folders and camera. The shots and logs are in
`docs/screenshots/2026-12-12-check-6-call`.
- **The prompt.** Chromium asks for the camera and the microphone inside the call's window: no window of its own, a
  live preview of the bars and a microphone meter. The page has nothing until *Allow this time*.
- **The camera.** Chromium holds the camera's device, and about 29 frames a second arrive at 640×480, with the seven
  bars in order.
- **The microphone.** Chromium's capture stream is in PipeWire, and the received audio has an RMS level
  of 0.06 to 0.11 (from WebRTC's `totalAudioEnergy` over two seconds of its `totalSamplesDuration`). With the source
  muted it falls to 0.009 or less (WebRTC's own processing still sends a little), and when unmuted it comes back,
  louder than at first (0.33 to 0.60).
- **Sound out.** The tone plays out on the default sink: 800 to 1800 at 440 Hz (in sample units), 1 or less at
  1 kHz, and 0 at 440 Hz while muted.
- **Sharing the screen.** *Share screen* opens Chromium's own picker, with *Chromium Tab*, *Window* and *Entire
  Screen*. The sibling web apps are listed as tabs. *Entire Screen* opens the portal's *Share Screen* dialog
  (xdg-desktop-portal-gnome, Floe's ScreenCast backend since F-012) at once, for the picker's thumbnail. Share there,
  then Share in Chromium's picker, starts a new portal session: Niri casts the output to Chromium through PipeWire, and
  the page gets the screen at 1280×800. A received frame matched grim's screenshot in 160 of 160 blocks, with both web
  apps' colours where they are.
- **Sharing a window.** The portal's window list names each window by its title, plus Niri's *Dynamic Cast Target*.
  A row of another web app's window gives the page that window: about its width (314 px for the 300 px window, 434 px for
  the 426 px one) and its colour.
- **Stopping.** The share ends three ways, each ending Niri's cast and its PipeWire stream and closing Chromium's bar:
  the page stops its track; Chromium's own *Stop sharing* bar; Niri's `stop-cast`, which is what a Floe control
  would run.
- **Hanging up.** Every track ends, nothing holds the camera's device, and Chromium's capture stream leaves PipeWire.
- **The Group.** Through every share it keeps its three windows, their widths and its pin.

**Neutralised.** `--neutralise session-type` launches the apps with `XDG_SESSION_TYPE=tty`, as a launch from an ssh
login has. Chromium then shares through XWayland instead of the portal: *Entire screen* shows a black thumbnail, no
portal dialog opens, and the smoke fails at `screen` ("Timed out waiting for the portal's Share Screen dialog").
Shared anyway, that path gives the page 1280×800 frames that are black but for the cursor. Floe's own launches
carry the session's `XDG_SESSION_TYPE=wayland`: Niri, the installed shell and the user manager each have it (read in
the guest from `/proc/PID/environ` and `systemctl --user show-environment`), and apps launched from them inherit it. So this isn't a fault of Floe's, but it is what an app started outside the session gets. The first
exploratory runs did that, from ssh.

**Findings from the guest.**
- **The sharing bar took focus (fixed since, below).** Chromium's *"… is sharing your screen."* bar is a floating
  window of its own, with an empty app ID, in the middle of the screen. Floe treats it as a Layer: it isn't a space
  and is never saved, and the Group keeps its layout. It took the keyboard focus from the call as the share started,
  and the Island then named it (*LAYER http://… is sharing…*, with *Close*). Someone typing in Teams' chat after
  starting a share would have typed into the bar until they clicked back, and Space or Enter there presses *Stop
  sharing*. See *Chromium's sharing bar: the call keeps the focus*.
- **GStreamer's PipeWire sink stopped the guest's PipeWire.** `pipewiresink` (GStreamer 1.28, PipeWire 1.6.11) left
  every node suspended, until the user's PipeWire restarted. A PipeWire restart then cut xdg-desktop-portal's
  connection ("Failed connect to PipeWire: No node factory discovered"), and the portal had to restart too. The smoke
  plays its tone through `pw-cat` and checks first that the microphone has it. That is a test tool's fault, not
  Floe's, but a session whose PipeWire restarts needs the portal restarted before it can share a screen.
- **Chromium uses the camera directly** (V4L2, `/dev/video*`), not through PipeWire or the camera portal: WirePlumber
  lists the device as a `Video/Source` node that stays suspended during the call.

**Camera, microphone and screen in use: Floe shows nothing (follow-up).** During the call and the share, neither the
Island nor Quick settings shows that the camera, the microphone or the screen is in use (`05-island-while-sharing`,
`06-quick-settings-while-sharing`). A web app has no tab strip, so Chromium's tab dot is gone too. The only sign is
Chromium's sharing bar, while the screen is shared. It isn't a small change, so it isn't built here:
- **The microphone and the screen are in PipeWire.** An app recording has a `Stream/Input/Audio` node linked from a
  source; filter on `application.process.binary` to leave out loopbacks such as the Bluetooth headset's
  `bluez_input`. Niri's cast is a `Stream/Output/Video` node named `niri`, which exists only while it casts (also
  `niri msg casts`).
- **The camera isn't.** Chromium opens `/dev/video*` itself, so PipeWire's node state can't show it. It would show
  with Chromium's `WebRtcPipeWireCamera` feature (the camera portal and PipeWire), a change to the trial's flags that
  the FaceTime HD camera (facetimehd, V4L2) would have to be tried with. Otherwise it means reading which processes
  hold a video device open.
- **Where it shows is a design question.** ADR-0014 rests nothing over an app on a plain screen. A privacy sign that
  only shows when the Island is opened isn't one, so an in-use dot that rests on screen would be an exception to
  ADR-0014, for the user to decide.
- **Proposed in [ADR-0023](engineering/ADR-0023-camera-microphone-screen-in-use.md)** (12 December 2026, since
  accepted and built: below): the options for where the sign shows and how the camera is found, and a first step for
  the guest. For the screen, Niri 26.04's event stream is simpler than the PipeWire node: it reports casts
  (`CastsChanged`, `CastStartedOrChanged`, `CastStopped`), with their target and whether they are streaming
  (`is_active`).

**Camera, microphone and screen in use: the capsule (2026-12-12).** ADR-0023's first step, built (branch
`claude/in-use-sign`). While an app uses the camera, the microphone or the screen, a capsule of their glyphs rests at
the top centre of each plain screen, 3 px below the edge, over apps, and takes no clicks. The Island open on that
screen hides it and shows the glyphs in its top row, as Desk, Overview, the clock pill and a notched screen's band do.
A notched screen in fullscreen shows no sign (the band is under a fullscreen window).
- **Detection:** the resident controller reads PipeWire's graph from `pw-dump --monitor` (`session/in_use.py`) and
  Niri's cast events. The microphone is an app's `Stream/Input/Audio` linked from an `Audio/Source` (or a subclass of
  it, such as a noise filter's) or an `Audio/Duplex` interface, the camera an
  app's `Stream/Input/Video` linked from a `Video/Source`, and the screen an active cast. PipeWire's and WirePlumber's
  own streams (a headset's loopback) don't count. The process is read from the stream's client.
- **The camera through PipeWire:** the trial's Chromium has `WebRtcPipeWireCamera` in its wrapper, so every launch
  has it, whichever entry started the browser process. The camera portal asks once, for every unsandboxed app
  (`01-camera-portal`).
- **Naming:** by the windows of the stream's process or its nearest ancestor with one. The trial's three web apps are
  one Chromium process, so the sign names all three.
- **In the guest** (`tests/run_call_smoke.sh` on the branch's installed build, `docs/screenshots/2026-12-12-in-use-sign`):
  the call smoke's in-use checks pass, from before the apps start to hang-up, through three ways of stopping a share
  and the camera turned off, with the clock pill, a notched screen's band, a notification banner and a second
  display. Seven neutralised shells each fail their own check, and 40 changes to the reader and the controller each fail a unit test
  (`tests/test_in_use.py`, on `pw-dump` output saved in the guest). From *Allow* to hang-up the controller used 0.18 s
  of CPU and `pw-dump` 0.03 s.
- **Not yet:** Firefox's camera (it reads V4L2 unless `media.webrtc.camera.allow-pipewire` is on, which Flow doesn't set); the
  Island's panel naming each app, with Stop sharing; the FaceTime HD camera through the portal and
  PipeWire, a real headset and a real Teams call, on the Air.

**Chromium's sharing bar: the call keeps the focus (2026-12-12).** The resident controller hands the focus back
(`session/flow_controller.py`, `focus_back_to`). When Niri tells of a new window that is floating, has no app ID
(none, or empty) and belongs to the process of the focused window, and that focused window is a Chromium web app
(`chrome-…`, as ADR-0022's Teams is), the controller notes the new window. If Niri focuses it within a second of its
opening, the controller focuses the web app again, once, with one `FocusWindow` action on Niri's socket. A Chromium
browser process owns every window of its profile, so the bar and the call share a process ID. The focus then stays
where it was, and a click on the bar later is the user's own.

Why this and not a Niri window rule:
- **A rule on the title is localised.** The bar's only text of its own is *"… is sharing your screen."*, in
  Chromium's language, and it has no app ID to match.
- **A rule on the missing app ID is too wide.** A rule can single out windows without an app ID (`exclude
  app-id="."`, with `open-focused false`; not tried), but its `is-floating` matcher doesn't apply when a window
  opens, and nothing in a rule can say "the process of the focused web app". Every window without an app ID would
  then open unfocused, tiled ones too, such as an X11 app without a class.
- **"The same process" alone is too wide too.** Every X11 window has xwayland-satellite's process ID, so an X11
  app's floating dialog of no class, opened over that app, would lose the focus to it. Hence the web app.
- **The cost** is a moment in which the bar has the focus: from Niri's event, through the controller, to one
  request on Niri's socket. It wasn't measured: a reader in the smoke, on a thread of its own, saw the two focus
  changes under a millisecond apart, which is when it read them, not when Niri sent them. The user has just clicked
  *Share* and isn't typing then.

Not handed back: a window with an app ID; a tiled one; one of another process; one opened over anything but a
Chromium web app, or with nothing focused; one that Niri focuses more than a second after it opened; one whose web
app has closed meanwhile. A Chromium browser window (not `--app`), whose app ID isn't `chrome-…`, isn't covered: the
trial shares from its web apps. Chromium's Picture-in-Picture windows weren't looked at; one of no app ID opened
from a focused web app wouldn't take the focus either. Should Chromium give the bar an app ID, the hand-back stops
and the smoke fails. Should it open the bar unfocused, the smoke still passes, and its detail shows no hand-back.

The smoke's `known` line is now a check, for the screen and the window shares: *"the call keeps the keyboard focus
while Chromium's sharing bar shows, and a word typed reaches the call"*. After the bar opens, Niri's focused window
must be the call's, and a word of eight random letters typed with wtype must reach the page, which shows and reports
what it gets (`Typed: …`). The detail gives the controller's hand-backs during the share. The word is new each run,
after a lone Shift: Niri doesn't resend a virtual keymap equal to the last one, and a run that typed the same word as
the run before got `1234` in the page, with the call focused.

**Results in the guest** (`docs/screenshots/2026-12-12-share-bar-focus`, every install in `/etc/floe-test/installs.log`):
- **Before, on main's build** (`msifr9zq…`): the smoke printed `"known" … "still": true`, the bar focused, its app ID
  `""`, and the Island named it as a Layer.
- **The branch's build** (`50aq331c…`, from c948307; 0846eca changes only the smoke and its runner): 5 runs, each with
  29 checks passing, both focus checks among them. In every share the controller handed the focus back once, the bar
  and the call were of one process, and the page got the word typed. In the last two runs the runner's exit status
  was 0 with the user's state unchanged. The three before them ended with status 1 from the runner's own state check:
  the daily log had the installed shell's restart in it. The runner now leaves the daily log out of its comparison
  after it starts the installed shell again, and only there (not run in the guest since).
- **Neutralised** (c948307's smoke): the installed controller's `focus_back_to` answering None (a copy of the
  store's Python with its `__pycache__` removed, on `PATH` as `flow-controller` for the smoke's shell). The smoke
  failed at the screen check: the bar focused, no hand-back, nothing typed in the page.
- Main's build (`sfjvajpr…`, 09e5960) was put back after each hold.

The runs wrote the installed shell's restarts (`unit-start`, `controller-start`) into the guest's daily log for
12 December, as every runner that restarts the installed shell does on a trial build.
**What still needs the Air** (ADR-0020's check 6): a real Teams sign-in and call, with Teams' own permission prompts
and share UI; the FaceTime HD camera through facetimehd; the real microphone and speakers; a Bluetooth headset's
profile switch during the call (*Bluetooth devices* above); and Teams' load on the Air's 2 to 8 GB.

Not covered: Chromium's *Allow while visiting the site* and *Never allow* (the run's profile is new each time, so it
asks every time); a share with the portal's *Cancel*; tab sharing (Chromium's own, no portal); a second display; the
installed shell (the smoke runs one from the installed `shell.qml` on a state folder of its own); and audio
through a real device, whose latency and echo cancellation a null sink doesn't have.

## ADR-0020's check 4 in the guest: the trial's apps stacked, and the lid (2026-12-13)

Check 4 asks that lock and unlock, lid-close suspend and resume, and a reboot each bring all three places back, with
the Group in its layout and sizes. Until now the trial's apps had passed it side by side only, and suspend not at all.

**A stacked Group of the trial's apps.** `tests/niri_trial_apps_smoke.py` takes `--layout stack`
(`FLOW_GROUP_LAYOUT=stack` for `tests/run_trial_apps_smoke.sh`): Teams, ChatGPT and Google Messages stacked in one
column, Teams made one step taller with Flow's own Taller (`flow-spaces member-taller`), and ChatGPT focused. After the
lock, the real reboot and both log outs it checks the order, each height against the saved shares within 32 px (Teams
more than 64 px taller than ChatGPT), and the focused member (Super+3 lands on it), as well as all the side-by-side
run's checks.

**The fault it found, fixed here.** On main's build, at the reboot, the Group came back with its heights (347, 187 and
266 px), then less than a second later at 267, 187 and 346, with the saved shares of Teams and Messages swapped to
match (the `own-resize` neutralised run below reproduces it). A watch of the windows every 50 ms showed the cause.
About 0.4 s after recovery's last request, Chromium committed a height late (367, 152 and 281), after recovery had let
go of Flow's locks. Niri shared the difference among the column, and the controller took that for a drag with the
mouse: Niri as released says nothing of drags, so it settled it, measured a drag that never happened, and saved it
(`settles: 1` in its counters). The pages were the guest's sign-in and certificate-error pages, so the timing is
Chromium's on those, not measured on the real Teams and ChatGPT pages.

Now a Group size whose changes stop within 1 s (`flow_controller.AFTERGLOW`) after a Flow action the controller saw
changing sizes let go of Flow's locks, or after a settle ended, is the app's own, the late end of that action, unless
Flow's Niri reports a drag. The second counts from the let-go, not from the last size: an action may hold the locks
for seconds after it (Taller waits for the apps), so once the controller sees a size change under the locks it looks
every 0.1 s (`BUSY_RETRY`) until they are free, and a commit that comes before it looks again counts the let-go as
now. `flow-spaces settle-resize` then gets `"own": true` and puts the Group's saved heights or
widths back (`spaces.put_back_sizes`): it saves nothing and shows no toast, and an app that won't take its size keeps
what it has. Each change decides anew, so a drag that goes on past the second is a hand's and is settled as before. At
most two put-backs per Group in 10 s (`OWN_PUT_BACKS`, `OWN_WINDOW`), so an app that keeps changing its own size isn't
fought. After an action or recovery the user's input isn't read for this: a key may have started the action (Taller),
and the user may touch the pointer while recovery runs. A first version took any resize with the input still for the
app's own; a touch of the keyboard or pointer within a second of the late commit made it a hand's again, so it was
replaced. After a settle the input counts: a settle follows a drag, and a change made while the shell says the input
is busy is the next drag, not the settle's late end. The guest's direct-resize smoke found this: a second drag begun
just after the first one's settle was put back. Recovery is told apart by its own lock, not Flow's: it takes
Flow's locks only for its checks, not while Niri resizes its apps, so whether the controller saw its heights as
Flow's was down to timing. Two stacked runs after the first round lost that race at the reboot: the late commit came
about 5 s before recovery finished, and was settled as a drag with the heights swapped, as on main. Now every size
that changes while recovery holds its marker's lock is its apps' own, and its settle waits until recovery is done (a
put-back on the way would look to recovery's checks like a change of the user's). Any window's size that changes
with Flow's locks held counts too, not only a Group app's: an action's new windows may not be in the controller's
last state yet, as a refresh waits for the locks. What this leaves: with Niri as released, a drag that ends within a
second after a Flow action changed sizes, or while recovery runs, is put back (Flow's Niri says it is a drag), and
any resize waits for recovery to finish before it is settled. The controller's
counters keep each gap (`own_gaps_ms`) and count put-backs apart from settles. The second is the guest's measure: the
Air, with the real pages, should size it from those gaps. The smoke checks after each phase that the controller
settled no resize as a drag and put back each app's own (it never drags), as well as the heights.

**The lid.** The smoke's `suspend` phase (`FLOW_SUSPEND=pm-test`) runs after the lock. It swaps the session's swayidle
for one with the lock smoke's test PAM service, as `tests/niri_flow_lock_smoke.py` does (its `swap_idle`, shared now),
and reads swayidle's inhibitor from logind. It plugs in a uinput lid switch (`EV_SW`/`SW_LID`, named *Flow test lid
switch*, in `tests/uinput.py`), which udev tags `power-switch`. It waits for logind's *Watching system buttons on …
(Flow test lid switch)*, sets `/sys/power/pm_test` to `freezer`, and closes the lid. Then it waits for systemd-sleep's
*System returned from sleep operation*, checks Flow's lock is up and secure, opens the lid, unlocks with the test
token, and unplugs the switch. pm_test stays at `freezer` until the lid is open: logind suspends again for a lid still
closed once `HoldoffTimeoutSec` (30 s) has passed since the resume, and on the guest that must not be a real sleep.
It goes back to `none` then, and in a `finally`, as does logind's drop-in, on a hang-up or a stop too. Each run checks both again with `systemd-analyze cat-config systemd/logind.conf`, at the end of the phase and
at put-back. The checks:
- logind's journal has *Lid closed.*, *Suspending...*, then systemd-sleep's *Performing sleep operation 'suspend'...*,
  the kernel's *PM: suspend entry (s2idle)* and *PM: suspend exit*, in that order, and *Lid opened.* after;
- the kernel's freezer test in the journal: *Freezing user space processes completed*, *PM: suspend debug: Waiting
  for 5 second(s)* and *Restarting tasks: Done*;
- swayidle held logind's `sleep` lock in `delay` mode, and its before-sleep started Flow's lock before the kernel's
  suspend entry (0.2 to 0.35 s before it, on the boot clock), and the lock was secure after the resume;
- the same windows, by their Niri IDs, with the same places, sizes, focus and pins after the unlock, and no Flow error;
- the daily log's places line for that unlock: moment *unlock*, three places expected, none lost.

**What this covers, and what it doesn't.** The guest can't wake itself. Its RTC (`rtc-efi`) takes no alarm
(`rtcwake -m no -s 60` answers *Invalid argument*), so a real suspend would leave the shared VM asleep. So the phase
goes through the kernel's freezer test, which freezes every task, waits 5 s and thaws them, with the clocks running.
It covers the lid event reaching logind, logind suspending for it, the lock before sleep, systemd-suspend running, and
the tasks freezing and thawing. It does not cover a real sleep with the clocks stopped, devices suspended and resumed,
or the daily log's *resume* moment: with the clocks running the boot clock doesn't move ahead of the monotonic one, so
the log records *unlock*. The phase has `--how rtc` for a machine that can wake itself, expecting *resume* there. That
real resume is **new work** for the Air. Before the first run, one bare freezer test (`bare-freeze.sh`, no lid device:
`echo freezer > pm_test; echo freeze > /sys/power/state`) came back by itself in 5.04 s, with pm_test back at `none`.

**Results.** On this branch's build with main merged (`9hs84785…`, 04eb25a; the later commits change tests and docs
only), stacked, with the suspend, three runs in a row passed all 131 checks (`run-60.log` to `run-62.log`), as did two
before them (`run-50.log`, `run-51.log`). After each phase they check that the controller settled nothing as a drag;
its counters show the fix at work: in every run it put the saved heights back once at the reboot, after a size
changed while recovery ran (`own_put_backs: 1`, gap 0 ms). One side-by-side run with the suspend passed all 131
checks (`run-side-by-side.log`). The guest's direct-resize smoke passed on the development shell and on the installed
one (`direct-resize-checkout.log`, `direct-resize-installed.log`), without `--edges`: the guest runs Niri as released.
Earlier, on a build that told recovery by Flow's locks alone, two stacked runs in a row failed at the reboot with the
heights swapped (`run-reboot-recovery-race.log`), which led to the recovery fix above. Since main was merged, some
runs fail in prepare: Flow's own Taller, which the smoke uses to make Teams taller, refuses its step when the web
apps commit it slower than its reads (about three seconds; `run-taller-refused.log`, one of six such runs, none
before the merge). Prepare waits 10 s for the pages to load first, and such a run is run again. That is main's Taller,
not this change, and is **new work**: whether Taller should wait longer for a slow app. Each run installs this
branch's build within its first hold (`FLOW_GUEST_SETUP`, logged in the guest's `installs.log`), and each log's
`system:` lines name the build each hold ran.

Neutralised, each on the same build (the logs are in the screenshots folder). Each failed:
- **`own-resize`** (a controller that settles an app's own change as a drag, as main does): at the reboot,
  *the Group keeps its … proportions* failed with the saved shares of Teams and Messages swapped (0.3337 and 0.4338).
- **`stack-heights`**, recovery never restoring a stacked Group's heights, with `own-resize` too (the put-back alone
  would bring the heights back after an app's late commit): at the reboot the heights were 267, 267 and 266 px.
- **`lid-ignore`** (`HandleLidSwitch=ignore` in a logind drop-in): *Timed out waiting for the system to come back from
  its sleep*.
- **`before-sleep`** (swayidle without its before-sleep): *no flow-lock supervisor after the resume: the session isn't
  locked*.
- **`trial-log-off`** (a flow-lock without `FLOW_TRIAL_LOG=1`): no places line in the daily log.
- **The unit tests** (`unit-mutants.log`, `tests/direct_resize_unit_mutants.py`): each of the 104 rows, the
  controller's and spaces' changes among them, fails a test in `tests/test_flow_controller.py` or
  `tests/test_direct_resize.py`. Two rows, one whose anchor moved and one a new test now kills, were fixed and rerun
  at the end of the log.

Screenshots and logs: [2026-12-13-check-4-suspend](screenshots/2026-12-13-check-4-suspend).

## The trial's third web app is Google Chat (2026-12-15)

The usability audit's F4 (`docs/engineering/USABILITY_AUDIT_2026-12.md`, PR 167): Google Messages for web pairs only with
an Android phone, and the user has an iPhone. On 15 December 2026 the user chose Google Chat in its place (ADR-0022,
ADR-0020 check 2).

- `modules/flow.nix`: `webApp "Chat" "https://chat.google.com/"`, an entry named `chrome-chat.google.com__-Default.desktop`
  (Chromium's `--app` ID for that URL); `flake.nix`'s module check asserts the entry's URL and ID, and that no web app
  still names messages.google.com. Notifications need no code: `session/notify_sender.py` maps a window by its host, and
  chat.google.com is a host of its own (its unit tests use it).
- **Saved Groups, pins, sessions and snapshots.** `groups.RENAMED_APPS` maps the old ID to the new one, and
  `groups.rename_deep` swaps it where an app ID stands in saved JSON: the strings under `members`, `apps`, `app_id` and
  `last_focused_app`, and the keys under `stack_ratios` and `windows` (`bound.windows`). A label or a window's title that
  happens to equal the ID stays. Where the old and new IDs meet, the new one's entry stays and the old one's goes, and a
  list holds the new ID once. A Group that held both loses its saved proportions (they named an app more), keeps the
  new app's bound window, and is dropped if one member is left: one odd Group never makes `groups.load` refuse the file.
  Of two app pins, one of each ID, the new one's stays (one pin per app), and a dropped Group is named on stderr. It runs when `groups.load`, `pin_store.read`,
  `spaces.saved_groups`, recovery's reads of `session.json` (and of a set-aside session), `trial_log.saved_apps` and
  `snapshot.parse` read; `snapshot.parse` renames before it validates, so a space listing both apps holds one (a space
  that listed an app twice is still refused), and a both-IDs space with `proportions` is refused, not repaired. **Not
  covered:** a `session.json` whose windows or embedded Group hold both IDs is renamed but not repaired (two entries, ratios
  of three for two members), and recovery then stops on it with its usual error; only the old ID alone is handled there.
  The files change on disk only at the next write, so an idle registry keeps the old ID until
  then. Recovery of a side-by-side Group from a `session.json` the old build wrote is covered by the unit tests of the
  swap, not run in the guest. Delete the map once no saved file of the trial can hold the old ID.
- **Tested.** The unit suite (1464 tests, 16 skipped) passes; `RenamedAppTest` fails with `renamed()` returning its argument
  and passes again. In the guest (the VM on this Mac, signed out, on this branch's build): `niri_trial_apps_smoke.py prepare`
  opened the five apps from the installed entries, Chat's `chrome-chat.google.com__-Default.desktop` in 0.3 s, and made
  Teams, ChatGPT and Google Chat a side-by-side Group (553, 300 and 426 px) with three pins (`docs/screenshots/2026-12-15-google-chat/`);
  the installed `groups.py` read an old-form `groups.json` with the new ID (`pin-migration-guest.txt`). The collision fix (this branch's `groups.py`, run with the guest's Python, not installed): a `groups.json` with a Group of
  Teams, the old Chat and the new Chat, a Group of only the two, and an unrelated Group loads, with the first reduced to Teams
  and Chat (the new app's bound window kept), the second dropped and the third unchanged (`both-ids-guest.txt`).
- **Not tested.** Chat's page: signed out it goes to accounts.google.com, which the guest's network answers with a
  certificate error, so what the page shows is for the Air. A notification from Chat (the guest has none to send; the
  mapping is the host's, as for Teams and ChatGPT, and the unit tests cover it). The notify-to-place and trial-apps smokes' reboot and log-out phases
  with the renamed app (their code was changed, only `prepare` was run).

## What needs bare metal (2026-11-22)

The UTM guest can test what reaches it as software or as a USB device: a simulated Wi-Fi network, and USB
Wi-Fi and Bluetooth dongles, headsets and DisplayLink docks passed through from the Mac (see
[hardware testing](hardware-testing.md)). These stay untestable there:
- **Touch.** The guest has no touchscreen; UTM gives it a USB keyboard and pointing devices. A uinput
  touchscreen could feed Niri synthetic touches, but not a real digitizer's noise and palm contacts, its
  mapping onto a rotated or second display, or gestures at a real panel's rate.
- **Rotation sensors.** There is no accelerometer for iio-sensor-proxy to read. The rotation tests above
  set the output's transform through Niri, which skips the sensor, its debounce, and the order in which a
  real device reports a turn.
- **Alt-mode docks and real monitor identity.** USB-C alt-mode and Thunderbolt docks never reach the VM:
  their picture is not USB traffic. The guest's displays are virtio-gpu's `Virtual-1` and `Virtual-2`, with
  no real make, model or serial number, so per-display pins have never seen a real monitor's identity, two
  monitors of the same model, a monitor that reports itself differently on another port, or a KVM switch.
  The guest's hotplug is a virtual output disconnected through its DRM connector. A DisplayLink dock is the one real monitor the guest
  can get, through USB redirection.
- **GPU performance.** The guest renders with virgl over HVF, so its frame times say nothing about an
  Intel, AMD or Arm GPU. [Performance](performance.md) records the guest's numbers only;
  `tests/niri_scale_probe.py` is meant to be run on the first real machine.
- **Suspend and resume.** QEMU's guest suspend is not a laptop's firmware path: the lid switch, s2idle or
  S3, Wi-Fi and displays coming back, and the lock screen on resume are untested.
- **Battery and power.** There is no battery or backlight: low-battery behaviour, power profiles and
  brightness are untested.
- **The warm-reboot hang** (F-001): a warm reboot hung in UTM. Whether UTM, the guest's firmware or the
  session causes it needs a real machine to tell.
- **Physical input devices:** a touchpad's smooth scrolling, its three-finger swipe (see *A touchpad swipe lands on
  a place*) and libinput's acceleration (see *Pointer in
  the guest tests*), and keyboard layouts and media keys from a real keyboard. A USB keyboard or mouse
  could be passed through, but the Mac's own touchpad cannot.
- **Built-in hardware a laptop has and a VM does not:** hybrid or discrete GPUs (PRIME, NVIDIA), a real
  panel's fractional scale, audio jack detection and HDMI or DisplayPort audio, internal PCIe Wi-Fi and
  Bluetooth (such as Intel's iwlwifi) as opposed to USB dongles, and built-in cameras.

**An x86-64 test machine.** Flow's module has nothing architecture-specific, but the flake only builds for
aarch64-linux: the evaluation fixture `nixosConfigurations.test`, `checks.aarch64-linux.*` and
`packages.aarch64-linux.flow-pointer`, and CI's module job runs on an Arm runner. A spare x86-64 laptop as
a second test machine would need:
- the flake's checks and `flow-pointer` for x86_64-linux too, and a CI job on an x86-64 runner that builds
  them;
- a machine flake like the guest's `/etc/floe-test`: its own `hardware-configuration.nix` and boot loader,
  its GPU's Mesa driver and firmware, NetworkManager, automatic login into the Niri session, a test user
  with passwordless `sudo` and SSH by key, Flow as a path input, and the test tools (`wtype`, `grim`,
  `flow-pointer`, `iw`, `hostapd`, `usbutils`);
- a way back in when a test breaks the session: a text console, or the Plasma fallback;
- the hardware the gaps above need: a 2-in-1 with a touchscreen and an accelerometer, a battery and a lid
  that Linux suspends with; two monitors of the same model and a USB-C alt-mode dock.

### Ethernet (2026-12-05)

**What was already true.** The installed shell's *Network* row reads `nmcli`'s connectivity, which counts any link, so the
guest's wired `enp0s1` showed *Connected* before this change (checked on the installed shell, main's build, with
`controls`: `Network, Connected`). The earlier *Network unavailable* screenshots came from the Wi-Fi smoke's stub `nmcli`,
which answers that state on purpose, not from a private bus. What was missing was saying *which* link: the Wi-Fi picker is the only
place the shell named a network.

**What is shown.** Under *Network*, one read-only row per wired device NetworkManager manages, *Ethernet · enp0s1*, with
*Connected*, *Cable unplugged*, *Not connected*, *Connecting…* or *Disconnecting…* (`wiredStatus` in `session/shell.qml`). Nothing is
shown when there is no such device. The cable is checked first: NetworkManager keeps a connection with a static address up
when the carrier drops (seen in the guest with `ignore-carrier` unset), so *Connected* alone would hide an unplugged
cable; a DHCP connection is expected to drop with the carrier (not tested). "Cable unplugged" means no carrier, so it also reads that way for a port set administratively down (the test does that to the peer); a disconnected port with a carrier was not tested. The Network row, its
connectivity labels and the Wi-Fi picker are as they were. Wi-Fi and Ethernet each have their place and neither replaces
the other: Quickshell 0.3.2 does not expose NetworkManager's primary connection, so there is no "which one is in use" to show; the Island
shows no network state (the lock screen shows one line since 2026-12-05: Ethernet if any wired device is connected, else Wi-Fi and its
name, else Offline; see *Flow lock*), and Search's *Quick Settings* entry only opens the panel. Devices NetworkManager
leaves alone (`nmManaged` false) are not listed. A read-only `network_view()` IPC function reads the rows from the items
themselves (visible, the words drawn) with the devices' own state.

Quickshell's API (read from the pinned store's `quickshell-network.qmltypes` and the 0.3.2 source): `WiredDevice` has
`hasLink` (the carrier), `linkSpeed` and `network`; `NetworkDevice` has `name`, `connected`, `state`, `nmManaged`, `address`. The wired
device's `Network` is named after the **device**, not the profile, so the row names the device. Quickshell lists only
devices NetworkManager types Ethernet or Wi-Fi (`backend.cpp` switches on those two): a **veth** is type 20 (Veth) and is
not listed, so the test cannot use one. No glyph: the shell's icons are paths drawn in `iconPaths`, with no external source recorded, and none in
Quick settings' rows; adding an Ethernet one would mean drawing it.

**Tested.** `tests/niri_ethernet_smoke.py` (`tests/run_ethernet_smoke.sh`; screenshots and logs in
`docs/screenshots/2026-12-05-ethernet/`) makes two linked `netdevsim` ports, `eni4242np1` (static address, connects) and `eni4243np1`,
and never touches `enp0s1` (it refuses to run on the ssh link and compares the real addresses and default route before and
after). It compares the rows, as the shell draws them, with the kernel's carrier (`ip link`) and NetworkManager's state: before, the guest's
real link; the ports added; the carrier dropped (peer down) and back; a port set unmanaged and managed again; the ports removed, the rows as
before; and that the IPC agrees with the words drawn. Dark and light runs passed. Eight behaviours were undone in copies and each failed a
check (`neutralised.log`). The Wi-Fi smoke (`niri_wifi_hwsim_smoke.py`) passes with this change (`wifi-hwsim.log`, with the installed nm-applet stopped for the run and not restarted by it); the focus-walk smoke passes too (`focus-walk.log`) after one test change: the extra row makes Quick settings 48 px taller once NetworkManager's devices load, and the smoke now re-reads the panel's size at each try instead of keeping the first one.

**Not tested.** A real cable unplugged and a real USB Ethernet adapter (netdevsim stands in); DHCP (the test link has a static address, so it also
does not show what a DHCP link says without a carrier); Wi-Fi and Ethernet connected at once (the Wi-Fi smoke's radios
are separate and were not combined with the ports); the transient *Connecting…* and *Disconnecting…* labels; link speed (not shown).
