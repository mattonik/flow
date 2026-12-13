# UTM performance observations

2026-11-11, existing ARM64 NixOS VM, UTM QEMU/virgl, 8 GiB RAM, one display, with Nautilus, Kate, KWrite, Ark, two terminals and the Flow shell open. This is a small interactive development VM, not a controlled benchmark or a measure of physical-device performance.

- At the sampling point, Linux reported 7,897 MiB RAM total and 6,626 MiB available; the root filesystem had 9.4 GiB free (71% used). No swap was configured.
- Process RSS at that point: Quickshell about 158 MiB, Niri about 156 MiB, Nautilus about 206 MiB, Kate about 135 MiB. RSS includes shared pages and these figures must not be summed to estimate total use.
- Three `flow-spaces refresh` invocations took 53–73 ms wall time. This is a process-launch-plus-IPC measurement, not a frame-time measurement; the shell currently refreshes every three seconds.
- Reading the focused Kate accessibility menu took 887–936 ms across three runs before the change and 907–926 ms after it. The expensive full traversal remains on demand when opening the menu.
- The new focused-application identity request, which does not traverse accessibility menus, took 41–55 ms over three runs. Flow uses it on focus changes instead of reading the entire menu eagerly.

Measurements were taken with the VM running interactively and its caches warm, using wall-clock timestamps; they are indicative only. CPU percentages from `ps` are lifetime averages and are not an idle-load benchmark. No controlled startup latency, frame pacing, GPU utilization, battery usage, touch latency or physical hardware measurements were collected. For useful comparisons, repeat with the same guest configuration, workload and sample method; measure frame times separately before making smoothness claims.

## Event-driven space refresh

The shell now schedules a debounced refresh for Niri window and workspace events, with a 30-second fallback while the event stream is running and a three-second fallback if it stops. It retries the event stream after five seconds. In the ARM64 VM, a temporary wrapper counted two startup refreshes and no further refreshes over the next ten idle seconds; changing focus caused new refreshes. The switcher displayed the existing applications and stack. Killing the event-stream process resulted in a new event-stream process after the retry. This is a process-count smoke test, not a CPU or battery benchmark.

## Under a stream of compositor events (2026-11-22)

An audit of the guest found idle cheap (Quickshell 0.17% of a core, 177 MB RSS) but every Niri event costly. Each event restarted a 150 ms timer that then ran `flow-spaces refresh`. A terminal retitling itself every 0.3 s caused a refresh per title, and one retitling every 0.05 s held the timer off, so the shell's state stayed stale for as long as the titles kept changing. Each `flow-spaces` run took 58–81 ms, of which Flow's own logic was about 2 ms. Four `niri msg` processes took 24–31 ms, compiling `spaces.py` 13 ms, and the bash wrapper also forked `id`. Two timers polled when nothing happened. The opt-in app menu asked `flow-appmenu identity` every 1.5 s while it held no menu, for example on an empty workspace. Automatic layout ran `flow-spaces auto-layout` every 2 s while a Group had automatic layout or a shaped Layer was open. Search ran a writing `flow-spaces refresh` inside `flow-search`.

What changed:

- **Refreshes are coalesced.** A refresh runs 150 ms after the last Niri event, but never more than 1 s after the first unanswered one, and never sooner than 0.5 s after the previous refresh began. These are three timers, not clock arithmetic, so a clock that jumps cannot hold refreshes back. A refresh or automatic layout pass that starts for any reason answers the events before it.
- **A title change needs no refresh.** The shell keeps Niri's windows as the event stream describes them: the full list, opened or changed windows, closed windows, focus, focus timestamps and layouts. A `WindowOpenedOrChanged` that differs from the known window only in its title relabels that window in place. Anything else, or a window not yet known, asks for a refresh. The rules stay in `flow-spaces`, which sends with each label taken from a window's title what the label is without one (`untitled`). A space named after its windows also says how to join their labels (`label_join`). The shell applies only `title || untitled`, and never touches a Group's name. After every `flow-spaces` answer it applies the stream's titles again, because a refresh that read Niri before a title change can finish after it. When the stream stops, its windows are forgotten, so the fallback refreshes' labels stand.
- **`flow-spaces` reads Niri over its socket.** One connection answers outputs, workspaces and windows, about 2 ms for all three. Workspaces are no longer read twice. Actions still go through `niri msg`.
- **Helpers start faster.** Flow's Python is compiled into the store, and the wrappers run `python3 -P -m <module>`. That loads the compiled bytecode and never imports from the caller's folder. `flow-spaces` and `flow-recovery` also pass `-S`, which skips `site` (4 ms). The state writers import `tempfile` only when they write (about 2.7 ms), and the wrappers use `$USER` instead of forking `id`. What is left of a run: the interpreter (6 ms), standard-library imports (about 12 ms for `json`, `pathlib`, `subprocess` and `socket`, which share `re`, `enum` and `collections`), bash (1 ms) and Flow's logic (1–2 ms). A resident process is the next step (phase 2).
- **Search observes.** `flow-search` reads pins and windows with `flow-spaces observe`, which never reconciles pins, moves windows or writes state.
- **The app menu asks on focus.** It asks for the focused app's identity when focus moves, when the menu is turned on, and when Desk, Niri's overview or the menu closes. It never asks twice for the same focus: `identity` reads only Niri, so asking again gives the same answer.
- **Automatic layout runs when it is needed.** `flow-spaces` reports the focused display's orientation. The shell runs a pass when a Group with automatic layout does not suit it: after a rotation, a move or the toggle. A pass that leaves the same Groups unsuited is not repeated until something changes. A display that changes size also asks for a refresh, which reshapes the Layers Flow shaped.

### The performance smoke

`tests/niri_performance_smoke.py` starts a development shell with its own state and the app menu on, on the focused display's empty workspace. That workspace holds two terminals and a third shaped as a Layer. Recorders on the shell's PATH log every `flow-spaces`, `flow-search` and `flow-appmenu` it starts. Since the resident app-menu reader (below), `flow-appmenu` is the real one, and the shell runs on a private session bus of the smoke's own, so the reader switches that bus's accessibility on, never the session's. CPU comes from `/proc`: the shell's own, and its reaped children's. The shell times its own surfaces through an `open_took` IPC call, from the request to the content. For Desk, until its first frame is drawn and the controller's answer to the refresh it asked for has come, whichever is later; the controller times that answer itself (since 2026-11-29, below). Run it in the guest with the installed shell stopped:

```sh
systemctl --user stop flow-shell
FLOW_SHELL=$PWD/session/shell.qml PATH=<this checkout's helpers>:$PATH python3 tests/niri_performance_smoke.py
systemctl --user start flow-shell
```

Main was measured with its own `shell.qml` plus only the read-only instrumentation the smoke reads (`window_labels`, `open_took`), and with the installed helpers, which were main's. The 2026-11-22 change was measured with its shell and with helpers built from its `checks.aarch64-linux.module`. Both runs used the same guest, one after the other.

| Check | Limit | Main | 2026-11-22 |
|---|---|---|---|
| idle: shell CPU | < 1 % of a core | 0.47% | 0.13% |
| idle: flow-spaces runs | <= 3 | 30 ✗ | 2 |
| idle: flow-appmenu runs | <= 3 | 40 ✗ | 0 |
| flow-spaces refresh median | < 30 ms | 66 ms ✗ | 22 ms |
| flow-spaces observe median | < 30 ms | 67 ms ✗ | 22 ms |
| flow-search --json median | < 200 ms | 160 ms | 108 ms |
| flow-search asks flow-spaces | observe only | refresh ✗ | observe |
| Overview shown | < 200 ms | 43 ms | 41 ms |
| Desk with a fresh answer | < 150 ms | 128 ms | 67 ms |
| search rows shown | < 300 ms | 236 ms | 143 ms |
| title every 0.3 s: flow-spaces runs | <= 12 | 37 ✗ | 0 |
| title every 0.3 s: children CPU | < 10 % of a core | 32.02% ✗ | 0.0% |
| title every 0.3 s: shell CPU | < 5 % of a core | 3.78% | 3.87% |
| title every 0.05 s: longest stale label | < 1.5 s | 2.13 s ✗ | 1.04 s |
| title every 0.05 s: shell CPU | < 10 % of a core | 1.63% | 1.87% |
| focus every 0.05 s: longest gap between refreshes | < 1.5 s | 2.0 s ✗ | 1.05 s |
| focus every 0.25 s: flow-spaces runs | <= 16 | 26 ✗ | 12 |
| **Result** | | **fail** (10 of 17 checks) | **pass** (17 of 17) |

Helpers ran 11 times after 3 that were not counted; surfaces opened 5 times. Every sample is in the smoke's output. Main's 2 s gaps come from its automatic-layout poll, which ran only because a shaped Layer was open. Without one, the labels and refreshes stayed stale for as long as the stream lasted. On the title storms the shell's own CPU is unchanged (3.8–3.9% and 1.6–1.9%), while its children's dropped from 32% to nothing.

Desk skips its own refresh when one is already running, as it did before. That run's answer is nearly as fresh, but the check waits for a refresh begun after Desk opened. Once, on the code merged with main, that meant the next event-driven refresh, and Desk read 151–167 ms. The same shell measured 44–45 ms in a separate probe and 51 ms when the smoke was run again.

Helpers are timed with a plain blocking wait. A first version of the smoke passed `timeout=` to `subprocess.run`, and Python then waits for the child by polling at doubling intervals, about 0.5, 1.5, 3.5, 7.5, 15.5, 31.5, 63.5 and 127.5 ms. A 20 ms `flow-spaces` read as 33–35 ms, and main read as 65 or 116–127 ms. `strace` had shown no wait inside the process. Each helper is timed 11 times, after 3 runs that are not counted, because the first run after the guest has been idle takes several times as long.

Each fix was neutralised in turn, keeping its symbols, and the smoke was run again with a 20 s idle phase. Each one fails its own check:

| Neutralised | How | Failing check (limit) |
|---|---|---|
| In-place titles | a title-only change asks for a refresh | title every 0.3 s: 21 runs (≤ 12) |
| Title cap | relabel on every title (1 ms throttle) | shell CPU 7.3% at 0.3 s (< 5), 16.1% at 0.05 s (< 10) |
| Maximum wait | `refreshMaxWait` 10⁸ ms | focus every 0.05 s: 6.05 s without a refresh (< 1.5) |
| Minimum interval | `refreshMinInterval` 1 ms | focus every 0.25 s: 24 runs (≤ 16) |
| App menu on focus | identity timer repeating every 1.5 s | idle: 13 `flow-appmenu` in 20 s (≤ 3 in 60 s) |
| Automatic layout on demand | the 2 s poll restored beside the new check | idle: 10 `flow-spaces` in 20 s (≤ 3 in 60 s) |
| Socket | `snapshot`, `display_state` and `full_state` through `niri msg` again | refresh 43 ms, observe 41 ms (< 30) |
| Bytecode | wrappers run `spaces.py`, `restore.py` and `search.py` by path, with `site` | refresh 42 ms, observe 41 ms (< 30) |
| Search observes | `flow-search` runs `refresh` | asks `refresh` (observe only) |

No variant failed any other check.

The title-every-0.05-s check is guarded by two fixes, the in-place titles and the maximum wait: either one alone keeps the label fresh within 1.5 s. Neutralising one at a time therefore leaves it passing.

## A resident controller (2026-11-22)

Phase 2 moves Flow's refresh into a resident process, `flow-controller` ([ADR-0011](engineering/ADR-0011-resident-controller.md)). The shell starts it. It reads Niri's event stream from Niri's socket into the ADR-0004 projection and refreshes in-process when the events ask for it, by phase 1's rules. It sends the state to the shell and to the Platform API over a Unix socket. The shell keeps no event stream of its own and starts no `flow-spaces` to refresh; the session runs one event stream instead of two, and the API reads state without starting a process.

The performance smoke now counts the controller's refreshes (it reports them on its socket) and adds the controller's CPU to the helpers'. It has three new checks: the helpers' CPU at idle and under focus changes every 0.25 s, and the controller's own refresh time. Phase 1, as installed from main, and the controller were measured one after the other in the guest:

| Check | Limit | Phase 1 (main) | Controller |
|---|---|---|---|
| idle: shell CPU | < 1 % of a core | 0.27% | 0.17% |
| idle: helpers CPU | < 1 % of a core | 0.27% | 0.07% |
| idle: refreshes | <= 3 | 2 | 2 |
| idle: flow-appmenu runs | <= 3 | 0 | 0 |
| flow-spaces refresh median | < 30 ms | 21 ms | 23 ms |
| flow-spaces observe median | < 30 ms | 20 ms | 21 ms |
| flow-search --json median | < 200 ms | 104 ms | 109 ms |
| flow-search asks flow-spaces | observe only | observe | observe |
| Overview shown | < 200 ms | 39 ms | 40 ms |
| Desk with a fresh answer | < 150 ms | 64 ms | 54 ms |
| search rows shown | < 300 ms | 172 ms | 146 ms |
| title every 0.3 s: refreshes | <= 12 | 0 | 11 |
| title every 0.3 s: helpers CPU | < 10 % of a core | 0.0% | 0.55% |
| title every 0.3 s: shell CPU | < 5 % of a core | 4.15% | 2.84% |
| title every 0.05 s: longest stale label | < 1.5 s | 1.08 s | 1.02 s |
| title every 0.05 s: shell CPU | < 10 % of a core | 3.6% | 2.86% |
| focus every 0.05 s: longest gap between refreshes | < 1.5 s | 1.05 s | 1.06 s |
| focus every 0.25 s: refreshes | <= 16 | 12 | 12 |
| focus every 0.25 s: helpers CPU | < 2.5 % of a core | 8.51% ✗ | 1.06% |
| controller refresh mean | < 10 ms | — | 6.16 ms |

Phase 1 fails one check, the one this phase is for: a refresh as a process costs about 20 ms of CPU, so 12 refreshes in 6 s kept 8.5% of a core busy, against 1.1% for the controller. In the controller a refresh takes about 6 ms. Under a title changing every 0.3 s the controller refreshes once a second (11 times), where phase 1 relabelled in the shell. Both stay within the limits, and the shell itself spends less (2.9% against 4.2%), because each refresh hands it the whole state once a second instead of a relabelling per title.

With the controller neutralised to start `flow-spaces refresh` processes instead of refreshing in-process, the smoke fails the helpers' CPU under focus changes (8.2%) and the controller's refresh time (40 ms on average). The controller's own behaviour is unit-tested (`tests/test_flow_controller.py`): when it refreshes, the title-only test (with focus timestamps), the forwarded events, the answer to a refresh asked for and that it skips the minimum interval, retrying every 0.1 s while an action holds the lock without spinning, desktop names read afresh, a client that floods dropped, reshaping left to a process of its own, a failing refresh not stopping the loop, and one controller per runtime folder and Flow state. Each of these, neutralised, fails its test.

## Hidden surfaces and the busy indicator (2026-11-22)

The last part of phase 2. A probe in the guest measured a development shell with five terminals as spaces (`surface-probe`, not committed; the smoke now checks the same). The display runs at 120 Hz.

| Shell, on main | CPU (one core) |
|---|---|
| Idle | 0.5–0.7% |
| Focus moving every 0.25 s | 6.2–6.5% |
| An activity without a known amount, the island showing it | 20% |
| The same, with Overview open | 20.7% |

**The busy indicator.** An activity without a known amount shows a breathing dot in the island, in Overview's island and in Desk's, and a sweeping bar on Desk's card. One clock drove them, a `NumberAnimation` advancing on every frame. Each frame repainted the island's surface, so a 6 px dot held a fifth of a core for as long as the activity lasted. Three variants were tried with the island showing the activity (the Overview figures were taken with Overview's own island left out of the clock, a bug, so they are not given):

| Variant | Island showing |
|---|---|
| Main: every frame | 20% |
| Every frame, only while shown | 19.8% |
| Only while shown, stepping every 80 ms | 3.1% |
| Only while shown, the dot on the render thread (`OpacityAnimator`) | 17.1% |

The cost is the frame rate, not the bindings. So the clock is a `Timer` that steps every 80 ms (12.5 times a second, enough for a breathing dot), every 16 ms while a sweeping bar is on screen (Desk), and advances by elapsed time. The clock runs only while an indicator is on screen: an island whose chip shows a breathing dot (the work island, Overview's, or Desk's, each saying whether its dot breathes) in a window that is shown, or Desk showing a sweeping bar. So it stops for an activity with a known amount, for a chip too narrow for its dot, and with reduced motion. The first version left Overview's own island out and froze a visible dot there; the review found it. A second version counted indicators as they appeared and went away, and missed some: the clock kept running after the activity ended. The smoke caught that through the clock's own IPC call.

**Hidden surfaces.** Desk, Overview, the switcher and the Notifications panel stay hidden most of the time, yet each state push rebuilt their lists (pins, spaces, Layers, Groups' repair cards, activities, notifications), as did the work indicator's Group members while Desk or Overview hid it. A hidden surface's lists are now empty, so it builds nothing. They are built when it opens. Overview builds its cards while it takes the snapshot that comes before it, so its first frame already shows every snapshot: [before and after, 50 ms after opening](screenshots/2026-11-22-overview-first-frame).

The windows themselves were not moved into `LazyLoader`s. Their cost while hidden was the lists, now gone. What stays is their static parts: deleting Desk, Overview, search and the switcher outright took the shell from 175 to 164 MB, the most `LazyLoader`s could save while those surfaces are closed. In exchange, a `LazyLoader` would rebuild a whole window (Desk's ambient grid, its shapes, every binding) on every open, against the 150 and 200 ms budgets, where a list built at open costs a handful of delegates. Code outside the windows also refers to ids inside them in about 50 places. A follow-up could key the lists by ID, so that a visible list does not rebuild its delegates on every push either.

The same probe, run twice on each, main and this change one after the other:

| Shell (one core) | Main | 2026-11-22 |
|---|---|---|
| Idle | 0.4–0.5% | 0.3–0.5% |
| Focus moving every 0.25 s | 6.2–7.1% | 1.1–1.2% |
| An activity without a known amount, the island showing it | 19.4% | 2.7–3.1% |
| The same, with Overview open (its own island breathing) | 20.8–20.9% | 4.7–4.9% |
| RSS at start | 180–181 MB | 174–176 MB |
| RSS after opening Desk, Overview and search once | 191–192 MB | 186 MB |

The performance smoke, main (as installed) and this change one after the other; the rows this change concerns (the focus row from later runs across five spaces). Main's shell has no `busy_clock` call, so its clock rows cannot be read. Its Overview figure ends when Overview is set to show, before any card is built, where this change's ends at the first frame with every card (160 ms, within the 200 ms limit).

| Check | Limit | Main | 2026-11-22 |
|---|---|---|---|
| idle: shell CPU | < 1 % of a core | 0.38% | 0.25% |
| Overview's first frame | < 200 ms | 43 ms | 160 ms |
| Desk with a fresh answer | < 150 ms | 115 ms | 97 ms |
| search rows shown | < 300 ms | 177 ms | 154 ms |
| title every 0.3 s: shell CPU | < 5 % of a core | 2.39% | 0.37% |
| title every 0.05 s: shell CPU | < 10 % of a core | 2.11% | 0.62% |
| focus every 0.25 s: shell CPU (five spaces, later runs) | < 2.5 % of a core | 4.85–5.31% ✗ | 1.06% |
| busy activity, island showing: shell CPU | < 5 % of a core | 20.19% ✗ | 2.8% |
| busy activity, island showing: the dot breathes | every 80 ms | — ✗ | 80 |
| busy activity in Overview: shell CPU | < 5 % of a core | 20.79% ✗ | 4.29% |
| busy activity in Overview: the dot breathes | every 80 ms | — ✗ | 80 |
| busy activity on Desk: the bar sweeps | every 16 ms | — ✗ | 16 |
| an activity with a known amount: the clock stops | stopped | — ✗ | stopped |
| no activity: the clock stops | stopped | — ✗ | stopped |

The other checks pass on both, as in the controller's table above. The whole guest suite passes with this change (the two-display smoke needs a second active output).

Each change neutralised in turn, keeping its symbols (idle 20 s):

| Neutralised | How | Failing check (limit) |
|---|---|---|
| Hidden surfaces build nothing | every list built again while hidden | shell CPU under focus changes every 0.25 s across five spaces: 5.78% (< 2.5) |
| 12.5 Hz | the clock steps every 8 ms | shell CPU with the island showing a busy activity 21.8% (< 5), in Overview 25.8% (< 5); the clock's interval 8 ms (80 and 16) |
| Only while an indicator shows | the clock runs while any activity exists | the clock does not stop for an activity with a known amount |

The focus phase flips across five spaces, since what a push costs grows with the spaces each surface lists. With two, main read 0.6–2.0% and this change 0.6–1.1%, too close to tell apart. With five, this change read 1.06% twice and main 4.85–5.31%; the limit is 2.5%.

## A resident app-menu reader (2026-11-22)

With the opt-in app menu on, the shell used to start `flow-appmenu identity` after every focus change and `flow-appmenu` for every menu it opened and every command, each a new Python with PyGObject (0.08–0.14 s of start-up, plus the menu walk). Now it starts one `flow-appmenu serve` while the setting is on, supervised like the controller, and sends it JSON lines: a probe when focus settles, a read when the menu opens, a command. A window's first probe chooses its accessible frame and remembers it and whether it has a menu; later probes answer from memory with one request on Niri's socket ([F-020](IMPLEMENTATION_STATUS.md)).

The performance smoke runs the real reader now, on its own session bus, adds the reader's CPU to the helpers', and has three changed or new checks: no `flow-appmenu` run at idle, one `flow-appmenu serve` for the whole run, and the median probe of an app without a menu under 50 ms, as the shell times it from its request to the answer. The probes counted are those while a Nautilus window (GTK 4: on the shell's accessibility bus, with no menu bar) opens on the smoke's bus and focus then moves between it and a terminal (on no accessibility bus) every 0.5 s for 5 s. With this change, in the guest:

| Check | Limit | Resident reader |
|---|---|---|
| idle: shell CPU | < 1 % of a core | 0.25% |
| idle: helpers CPU (the reader included) | < 1 % of a core | 0.03% |
| idle: flow-appmenu runs | 0 | 0 |
| app menu: probe of an app without a menu (a terminal, Nautilus), median | < 50 ms | 4 ms |
| app menu: flow-appmenu processes started | 1 (serve) | 1 |
| focus every 0.25 s: helpers CPU | < 2.5 % of a core | 1.06% |

Every other check passed too (30 of 30). The probes were 2–7 ms but one: Nautilus's first, as its window opened, took 348 ms, while it chose the frame and looked for a menu bar in an app still starting up. A window's first probe is paid once; the median is the cost of a focus change. Probes of apps with a menu, measured separately in a fresh reader: a window's first probe 20–40 ms (LibreOffice's first 170 ms), later ones 4–13 ms; reading the whole menu 108 ms (Mousepad, 230 items) to 352 ms (LibreOffice, 683 items).

The shell now runs on the smoke's own session bus, so no figure in this run includes the session bus's traffic; runs before this change are not like for like in that respect. The helpers were the installed ones for `flow-spaces` and `flow-search` (unchanged here) and this checkout's `flow-appmenu`. A first run with wrappers that ran `spaces.py` by path, without bytecode, read 36 ms for refresh and observe, as the bytecode row above predicts, and timed out waiting for the 0.05 s storm's final title; with the installed helpers neither happened.

Each change neutralised in turn, keeping its symbols (idle 20 s):

| Neutralised | How | Failing check (limit) |
|---|---|---|
| A resident reader | each probe also starts a Python that reads the bus, as a process per call would | probe median 91 ms (< 50) |
| The reader blocks until a request comes | a 1 ms GLib timer keeps its loop awake | idle helpers CPU 2.35% (< 1), and 3.62% under focus changes every 0.25 s (< 2.5) |
| No process per focus change | main's `shell.qml`, which starts `flow-appmenu identity` after each focus change | 41 `flow-appmenu` processes (1); no probe timings |

No variant failed any other check but main's shell, whose Desk read 151 ms (< 150) once among its processes.

## Startup, many spaces, frames and HiDPI (2026-11-22)

Phase 3 of the plan was meant for real hardware: frame pacing, the cost of the icons' multisampled layers, battery, snapshots on a HiDPI display, startup time and realistic numbers of apps. No physical machine runs Flow yet, so `tests/niri_scale_probe.py` measures all of it on whatever it runs on and reports the display it ran on. It ran in the UTM guest (ARM64, virgl, 1280 × 800 at 120 Hz, and 3840 × 2160 at 60 Hz and scale 2 for the HiDPI rows); the same command on a laptop gives that laptop's numbers. Frame times come from Qt itself: the probe runs the shell with `qt.scenegraph.time.renderloop` logging on and reads, for every frame of every shell window, the time to sync, render and swap, and the time since the window's previous frame. The guest's GPU timings are virgl's, which says nothing about an Intel, AMD or Arm GPU; what follows separates what holds anywhere from what is the guest's.

**What main measured** (scale 1; empty terminals as spaces, two runs):

| | 5 spaces | 24 spaces |
|---|---|---|
| Startup: IPC answering / first frame / every space shown | 323 / 326 / 708 ms | 364 / 370 / 744 ms |
| Shell memory (RSS) / controller | 175 / 23 MB | 175 / 23 MB |
| Idle, 20 s: frames drawn | 0 | 0 |
| Idle wakeups per second: shell / controller / Niri | 0–0.9 / 0 / 3.4–4.2 | 0–0.8 / 0 / 6.8–7.3 |
| Focus every 0.25 s: shell / helpers CPU | 1.5–2.3% / 0.8–1.1% | 1.7–3.3% / 0.8–1.1% |
| The controller's refresh | 4.0–4.6 ms | 5.0–5.7 ms |
| The state the controller sends the shell | 2.8 KB | 10.6 KB |
| Overview / Desk / search, shell's own timing (medians of 5) | 90–121 / 52–61 / 156–164 ms | 101–123 / 44–52 / 125–190 ms |

Idle holds up: the shell draws nothing, the clock's minute aside, and wakes less than once a second. Its controller does not wake at all. Twenty-four spaces cost the shell no memory at start (before Overview has shown a card; see below for with it) and the controller about a millisecond per refresh; every surface stays within its budget.

**Every surface's window is built afresh each time it shows.** Quickshell 0.3.2 deletes a layer-shell window whenever it is hidden (`WlrLayershell::deleteOnInvisible()` always returns true, to avoid a Wayland protocol error) and builds a new one, with its own OpenGL context and scene graph, when it shows again. So each opening of Desk, Overview or search builds that surface's window, and each closing builds the island, the home indicator and the work indicator again, which hide while Desk or Overview is open. The frame log shows it: an opening draws at least one new window, a closing at least two (counted by window address, which a new window can reuse). What that costs the render threads (sync and render, not the swap's wait for the display) is small: 10–23 ms an opening and 13–21 ms a closing, at either size. The long gaps the log shows, 150–310 ms, are the first frame of a new window waiting on virgl, mostly in its swap. Keeping the three small windows mapped with their content hidden was tried: closing then built nothing, but Overview's opening slowed from 149 to 296 ms, because the small windows now redrew in the same moment as Overview's first frame. Keeping Desk or Overview mapped while hidden is no better a trade: Niri would blend an invisible full-screen layer into every frame it draws. Nothing was changed.

**The icons' multisampled layers.** Each `FlowIcon` draws into a layer with 4× multisampling, because the curve renderer's strokes break up under virgl. With the layers off, the guest showed no difference in any opening or closing, so they stay. Whether they cost anything on a real GPU is for the probe to show there.

**HiDPI: Overview waited for a slow snapshot.** Overview takes a snapshot of the space on screen before it shows. At 3840 × 2160 and scale 2, Overview's first frame took 347–414 ms against its 200 ms budget. Most of it was `grim` scaling the picture down to 640 px wide: on a screen of text that took 172 ms, where the capture at the display's own resolution took 87 ms (16 against 27 ms at 1280 × 800). The scaling costs the same at any size asked for, 164–187 ms from 960 down to 640 px. So the shell now takes the snapshot at the display's resolution, and Overview's card decodes it at the card's own size (Qt adds the display's scale; JPEG scales while it decodes), in the picture's own proportions, so a snapshot taken on another display is not stretched. With 24 spaces at 4K and Overview open, the shell held 180.4 MB against main's 180.7. It shows the same crop: [before and after, at scale 1 and at 4K](screenshots/2026-11-22-native-snapshots). The cost is the files: about 0.9 MB per space at 4K with a screen of text, against 33 KB, in the session's runtime folder, which is memory. With 24 spaces on a 4K display that is about 20 MB; a space's file goes when the space does. Snapshots are also taken whenever a space settles, so this halves their CPU there too.

Overview's opening time (`open_took`) now also waits until every card on screen shows its snapshot, so decoding a larger file cannot hide behind it.

| At 3840 × 2160, scale 2 (8 spaces, medians of 5) | Main | This change | Neutralised (grim scaling again) |
|---|---|---|---|
| Overview's first frame, every card showing its snapshot | 347 and 414 ms ✗ | 179 and 218 ms | 443 ms ✗ |
| Startup to every space shown | 707 and 734 ms | 580 and 599 ms | |

Main's figures end at its first frame with every card, before the cards' pictures were decoded; this change's wait for them. The 218 ms run misses the 200 ms budget: what is left is the new window's first frame at 4K under virgl, about 150 ms.

**Startup waited for a timer.** The shell starts its controller and connects to it on a 250 ms timer, but the controller listens about 30 ms after it starts. It now prints `listening` when it does, and the shell connects on that line. The timer stays as a fallback, should the line not come or the connection drop, and now tries every second: the controller prints the line after every restart as well. The shell shows every space 110–150 ms sooner: 565 against 708 ms with five spaces, 690 against 744 with 24, and the 4K figures above. `tests/test_flow_controller.py` checks that the line comes once the socket takes connections, and not before; printed before, or not at all, the test fails. The controller counts how soon its first watcher (the shell) came, and the performance smoke checks that it was within 100 ms of the controller listening: 8 and 49 ms in two runs. With the shell's side of the line removed it was 964 ms, and the check fails. (With the timer still at 250 ms, a shell without the line came 143–225 ms after the controller listened, and could have come within the limit; that, too, is why the timer is now a second.)

**Not measured:** battery itself (the guest has none; wakeups stand in for it), and frame times on a real GPU. On a laptop: stop `flow-shell` and run `tests/niri_scale_probe.py` as `tests/niri_performance_smoke.py` is run, with `FLOW_SHELL` set.

## Background work: snapshots and automatic saving (2026-11-23)

A review of main after phase 3 found two jobs the shell repeated while nothing had changed, which no check measured. `tests/niri_background_smoke.py` measures both, and is run as `tests/niri_performance_smoke.py` is, with `flow-recovery` and `grim` on PATH. It opens five terminals as spaces, each with an app ID and a desktop entry of its own so automatic saving has nothing to pause for, and starts a development shell with automatic recovery on. Every `grim` and `flow-recovery` the shell starts goes through a recorder that logs it.

**Snapshots of a settled space.** Overview's card for a space shows the picture taken when that space last settled on screen, 0.7 s after it became active. The shell took one on every arrival, also of a space it had just taken that had not changed. Walking back and forth between spaces cost a capture each time: 16 ms of `grim` at 1280 × 800 and 87 ms at 3840 × 2160 (see above). A settled space is now taken again only when its picture is not current. A picture is current when it is under a minute old and was taken of the same look of the space: what the shell knows of it (its windows, their titles and which one is focused, a side-by-side Group's shares) and the display's size. The state of a Group's controls (whether it can widen, narrow, add or remove an app) is not part of the look. Opening Overview from the plain work view takes the space on screen afresh, unless the space is still settling; opened from Desk or a panel, or within 0.7 s of arriving, Overview shows the stored picture, as before.

What a card can miss now is what the look does not hold: a change inside a window that leaves its title alone, a Layer opened or moved over the space, or a change of theme. It can miss these for up to a minute past the visit its picture came from. Before, a card could miss everything since the space's last visit.

**Automatic saving.** With automatic session recovery on, the shell ran `flow-recovery auto-save` every 30 s whether or not anything had changed. A save costs about 59 ms of CPU in the guest (median of 10, with two windows). That is two Python processes, a few Niri requests and a synced write of the saved session. Every 30 s, it comes to 0.2% of a core, about what the idle shell itself spends (0.17% in the audit of 2026-11-22).

The shell now runs a save only while a change is unsaved: a change to the windows, spaces, pins or displays its controller sent. A save records the focused workspace's windows with their titles, columns and focus, the Groups and the display, and checks against the pins: all of it is in those. The one exception is a side-by-side Group's exact widths, which the state rounds to whole percents. A width change smaller than that waits for the next change of another kind (Flow's own resize steps are 10%). `save()` in `session/restore.py` says so, for whoever adds to what it records.

A change counts as saved only once a save has answered without an error. A save that dies without an answer leaves it unsaved, and the next tick saves it. A save also reads Niri itself, which can be between two states the controller never sent: focus overshooting to the next space and coming back before the controller's next refresh, 0.15 to 1 s later. A save that began within a second of a Niri event the shell saw, or of a change, therefore leaves the change unsaved too, and the next tick saves it again. The controller forwards the shell only some of Niri's events (focus and the window list), so a change Niri reports only in the others, undone before the next refresh while a save runs, is still saved wrong until the next change: a column moved and moved back, a title that changes and changes back, a window sent to another workspace and brought back.

The better place for automatic saving is the controller, which holds the exact state it sends and can save in-process: no Python start-ups and no list of what a save depends on. The next section moves it there, and replaces the rules of this one.

| `tests/niri_background_smoke.py` (UTM guest) | Main | This change | Neutralised |
|---|---|---|---|
| A first walk through the five spaces, 2.5 s on each: snapshots (at least 4) | 6 | 5 | |
| A second walk, nothing on them changed: snapshots | 5 ✗ | 0 | 5 ✗ (pictures never current) |
| The helpers' CPU over the second walk | 0.73% | 0.0% | |
| A space whose window's title changed: snapshots when it settles | 1 | 1 | 0 ✗ (look not compared) |
| 65 s with nothing changed, after the last change was saved: automatic saves | 2 ✗ | 0 | 2 ✗ (saving every 30 s again) |
| A focus change: saved by the next automatic save (under 33 s) | 15.9 s | 15.6 s | never ✗ (no change noted) |
| A save within a second of a Niri event (focus overshooting and back around the tick): saves over it and the next tick | 2 | 2 | 1 ✗ (the event not counted) |
| A space whose picture is over a minute old: snapshots when it settles | 1 | 1 | 0 ✗ (age not compared) |
| A window joining another's column, focus unchanged, the first save dying: saved by the next (under 63 s) | 55.2 s | 56.9 s | never ✗ (spaces' changes not noted, or a change marked saved when its save began) |

Main fails two of the nine checks, and this change passes all of them. Each fix, neutralised with its symbols kept, fails its own check (two at a time where they touch different checks; marking a change saved when its save begins also defeats the Niri-event rule). The handlers for pins, other pins and displays are not covered: a save checks against the pins but records none, and a move to another display changes the spaces too. Automatic recovery was off by default then; since 2026-11-26 it is on, and the performance smoke switches it off in its own settings, so its numbers are unchanged.

## Automatic saving in the controller (2026-11-23)

The previous change left automatic saving in the shell: a 30 s timer that ran `flow-recovery auto-save`, two Python processes, gated on a list of five state properties that stood for what a save records, and on rules for a save that died or caught a passing state. All of that is gone. The resident controller (ADR-0011) saves instead, in its own process, through the same code: `restore.automatic("auto-save", ..., wait=False)`.

- **When.** 2 s after the first refresh since its last save that Niri's events or a client asked for, and never sooner than 30 s after the previous save. A safety refresh that nothing asked for (every 30 s) does not call for a save, unless the event stream is down and refreshes are all there is. What a save records changes only with Niri's events or Flow's own actions, and both ask for a refresh, so no list of what a save depends on is kept.
- **A passing state.** The save reads Niri afresh. If it catches focus overshooting to the next space, the events that bring it back ask for a refresh, and so for another save, which records where it came to rest. The previous change's remaining hole (a column moved and moved back while a save ran) closes the same way.
- **Unchanged.** A snapshot the same as the saved one is not written again, so a save after events that changed nothing costs no write.
- **A refusal.** The checked save refuses what it could not recover: two windows of one app, an app without a desktop entry, a Group mid-change, or a Niri it could not read (no focused workspace while displays come and go, no answer in 10 s). Main's 30 s tick met a state lasting d seconds about d/30 of the time. A save 2 s after a change meets every such state that lasts 2 s, such as a second terminal for a quick command. So the first refusal is kept from the shell and leaves recovery ready, with the change unsaved. Only a refusal at the next save, 30 s later, pauses recovery. The shell's asking again (after its own Save session, say) starts that grace afresh.
- **Never waiting.** Recovery's marker lock and Flow's `session.lock` are tried without waiting, and a held one is tried again a second later. So the controller's loop never waits on `flow-recovery auto-start` (which holds the marker lock while it reopens apps) or on an action. A save reads Niri once, under the locks, over Niri's socket (the outputs too, which `flow-recovery` read with a `niri msg` process).
- **Who asks.** The shell asks while the setting is on, recovery is not paused, and no Save session, Restore session or Group rename runs. A save during a restore would replace the session being restored and stop it; the shell's timer used to wait for these the same way. The shell gets each result. An error pauses recovery and opens Desk to say so, as before. A good result never lifts a pause: one that ends as the setting is switched must not undo the pause the switch made. `flow-recovery restore` run by hand is not covered, as it was not before.
- **The same folders.** `flow-recovery` now looks for apps' desktop entries where the controller and `flow-spaces` do (the Nix profiles too). So the save's check that an app can be reopened and the restore that reopens it agree.

An automatic save that found nothing to write costs about 1 ms of CPU in the controller (5.5 ms of wall time, most of it Niri answering; medians of 10 in the guest, with two windows). `flow-recovery auto-save` cost 57 ms of CPU for the same save. `flow-recovery auto-save` still works from the command line, and now runs in one process.

| `tests/niri_background_smoke.py` (UTM guest) | Main (with the previous change) | This change | Neutralised |
|---|---|---|---|
| Startup: the first automatic save | 30.5 s | 3.5 s | never ✗ (the shell never asks; or asks only on connecting, while recovery is still paused) |
| 65 s with nothing changed: automatic saves | 0 | 0 | |
| A focus change, the last save over 30 s ago: saved (under 5 s) | 16.2 and 16.3 s ✗ | 2.2 and 2.3 s | |
| Focus overshooting and back for 4 s, nothing changed in the end: the saved session rewritten | no | no | yes ✗ (an unchanged snapshot written again) |
| A window joining another's column, focus unchanged: saved | 30.7 s | 29.9 and 30.0 s | |
| A second window of one app, closed after the save that found it: saving goes on | no ✗ (paused at once) | yes | no ✗ (every refusal pauses) |
| A second window of one app that stays: saving pauses and Desk shows it | already paused | yes | no ✗ (errors ignored) |
| Paused: automatic saves after a change | 0 | 0 | |

Main fails two of the 13 checks (three, counting the one its earlier pause skips), and this change passes all 13 in the last run of each version. The performance smoke passes all 31 on both, run back to back once the host was quiet. While another VM loaded the host (load average 72), both failed different timing checks.

The snapshot checks pass on both, as before. `tests/test_flow_controller.py` and `tests/test_restore.py` cover the controller's side: no save until a client asks, none after a refresh nothing asked for, the wait and the interval, refreshes with the stream down, a held lock tried again a second later and never in a spin, a bug reported without stopping the loop, only the asking clients told, a refusal kept back once (and afresh after asking again), Niri read once under the locks with no process, a Niri that cannot be read refused rather than paused on, an unchanged snapshot left alone, and a bug pausing recovery. `tests/test_shell_autosave.py` reads the shell's conditions for asking and its wiring from the source, as no smoke runs a Restore session. Each of those mechanisms, neutralised, fails its test. A fresh agent's NEMESIS review found the refusals on short-lived states, the save during a restore and the `niri msg` per save; its re-check found that a Niri error had become a pause at once. The first version counted a refresh only once its coalescer was due. When the 30 s safety refresh came first and answered the events, that change was never saved; the unit test with a short safety interval caught it.


## The busy indicator counted in frames (2026-11-28)

The performance smoke began to fail one check in the guest: shell CPU with a busy activity in Overview, 6.4% against a limit of 5%. No change in the shell caused it. A probe (a copy of the smoke, not committed, that also reads each thread's CPU from `/proc/PID/task/*/stat`) ran four shells one after the other in one hold of the guest's screen lock, each with four 10 s samples in Overview:

| Shell | Island showing a busy activity | Overview showing it | Overview, the activity with a known amount |
|---|---|---|---|
| `2ec0043` (2026-11-22, the run that read 4.29%) | 4.7% | 5.7–7.3% | 0–0.4% |
| `9cab1cc` (2026-11-22, later) | 4.6% | 5.8–7.2% | 0–0.4% |
| `0d0c2fd` (main before the device island) | 5.2% | 6.5–8.1% | 0–0.4% |
| `280ef0e` (main, four runs) | 4.4–6.1% | 5.1–7.3% | 0–0.4% |

The 2026-11-22 shell that set the limit reads like main now. Its cost is one frame for every step of the busy clock, 12.5 a second. Qt's GUI thread, where the bindings and JavaScript run, takes 1.3–2.2% of a core for them and stays steady; the render thread takes 2–5%, and is what moves from run to run. What drawing a frame costs is the guest's (virgl, and whatever else the host is doing), and it has risen since the limit was set with 0.1–0.7 points to spare.

What the limit was for is the clock that advanced on every frame, about 20% of a core (19.4–20.9% above; a clock stepping every 8 ms read 21.8–25.8%). The busy checks now measure two things the shell controls instead of the whole shell's CPU:

- **Frames drawn**, across all the shell's windows over 10 s, at most 13 a second: the clock's 12.5, with room for a stray frame or two (a minute ticking over). The shell runs with Qt's render-loop timing on (`qt.scenegraph.time.renderloop`, as `tests/niri_scale_probe.py` does; its log reader moved into the smoke) and the smoke counts the lines. None counted fails too: that is the log not being read, not a shell that draws nothing.
- **The GUI thread's CPU**, under 4% of a core: work on every step that draws nothing (JavaScript in the clock, a binding in a hidden window) shows there and not in the frames.

The log's lines arrive as they are written: in this change's runs, 80 ms apart (the median; none closer than 61 ms), and the render loop's own times between frames give the same rate. With the log off, the other checks read the same within their run-to-run spread, the focus check perhaps 0.2 points lower (each focus move draws, and each frame logs two lines). One hold, alternating:

| Check | Limit | Log on (two runs) | Log off (two runs) |
|---|---|---|---|
| idle: shell CPU | < 1 % of a core | 0.02%, 0.05% | 0.05%, 0.2% |
| Overview's first frame | < 200 ms | 105, 102 ms | 107, 95 ms |
| title every 0.3 s: shell CPU | < 5 % of a core | 0.28%, 0.18% | 0.28%, 0.28% |
| title every 0.05 s: shell CPU | < 10 % of a core | 0.38%, 0.49% | 0.5%, 0.38% |
| focus every 0.25 s: shell CPU | < 2.5 % of a core | 1.51%, 1.52% | 1.22%, 1.36% |

The new checks, in the same hold, on this change and on two mutants, each with the clock left as it is (so its own checks, every 80 ms, pass on both):

| Check | Limit | This change (two runs) | Every-frame animation on the dot | Heavy JavaScript on each clock step |
|---|---|---|---|---|
| island showing: frames drawn | 0 < frames <= 13 a second | 12.5, 12.6 | 128.1 ✗ | 12.5 |
| island showing: GUI thread CPU | < 4 % of a core | 2.0%, 2.3% | 4.0% | 32.4% ✗ |
| in Overview: frames drawn | 0 < frames <= 13 a second | 12.5, 12.5 | 111.0 ✗ | 12.5 |
| in Overview: GUI thread CPU | < 4 % of a core | 1.4%, 1.4% | 6.3% ✗ | 32.9% ✗ |

The first mutant's dot runs a `NumberAnimation` on its rotation while it breathes; the second adds a million-step loop to the clock's step. A single window drew in every run. The every-frame animation drew more than the display's 120 Hz because the guest's render loop started frames every 7.5–9 ms: virgl does not hold a swap to the display's rate. The smoke passes all 33 checks on this change in both runs with the log on (and fails only the two frame checks with it off), and again on main as installed (8e0488d: 12.5 frames a second with the island showing the activity and in Overview, the GUI thread at 2.2% and 1.6%).

## Desk's opening checked in two parts (2026-11-29)

"Desk with a fresh answer" passed every run on main as installed (8e0488d), but at 138, 48, 125 and 144 ms of its 150 ms, and the samples fell in two groups, about 40–60 ms and about 125–165 ms. A copy of the shell that recorded each step of 100 openings in the guest showed where the time goes:

- The controller ran Desk's refresh 3–13 ms after Desk asked for it, every time, and never found Flow's lock held.
- The shell read the answer within a millisecond of Desk's first frame in 99 of the 100 (the other read it at 5 ms, the frame coming at 52): Qt's GUI thread waits on a new window's first frame, so the check was in fact timing that frame.
- That frame's sync took 4–8 ms and its render 6–14 ms (once 36); its swap took 11–24 ms or 59–124 ms. Every opening builds a new window (Quickshell deletes a hidden layer-shell window, as the 2026-11-22 section says), and its first swap waits on virgl. One run of 25 openings was all fast; three others mostly alternated.
- It is not QtWayland's frame-callback timeout (100 ms): with `QT_WAYLAND_FRAME_CALLBACK_TIMEOUT` at 300 or at 20 the slow openings took up to 147 and 153 ms, as before, not about 340 or 60.

So the check is now two:

- **Desk's first frame and its fresh answer**, under 200 ms, Overview's limit, as it pays the same virgl swap. The shell's time now runs until its first frame is drawn and the refresh it asked for has come, whichever is later; before, it ended with the answer, which now and then came first (5 ms in the 100 above, 7 ms in a run of an earlier version of this change). The limit is the guest's, not Desk's: on a run where the swaps are fast, Desk's own work could grow by about 140 ms and still pass. `tests/niri_scale_probe.py`, which takes this check's name and limit, reports the render work of each opening without the swap, which is where such growth would show.
- **Desk's refresh answered by the controller**, under 50 ms. The controller now records, for each refresh a client asked for, its id and how long it waited from when the controller read the ask to the answer, each ask its own when one comes again before the answer (`answered`, with its counters). The shell's `open_took` gives the id of Desk's ask (`refresh`), and the smoke looks it up. This is what Desk's ask is for: without it the refresh would wait for the events' coalescing, 150 ms after the last event and at least 500 ms after the previous refresh began. The time an ask spends in the socket before the controller reads it (while the loop runs a refresh or a save) is not counted. A shell from before this change names no ask, and the check is skipped for it, as for main as installed; this change's shell with a controller from before it fails the check, each sample saying to put this change's `flow-controller` first on PATH (the shell starts the one on PATH).

The smoke has 34 checks. In one hold (2026-11-29, from 18:27Z), in the guest with main 8e0488d installed (`4x8z0ryy`), the development shell, controller and smoke of this change (b834065), on three mutants of them, and on this change's shell with the installed controller:

| Check | Limit | This change (two runs) | The controller coalescing Desk's ask like an event | 250 ms of work after Desk asks, before its first frame | 250 ms of work as Desk shows, before it asks | The installed controller |
|---|---|---|---|---|---|---|
| Desk's first frame and its fresh answer | < 200 ms | 46, 51 ms | 201 ms ✗ | 290 ms ✗ | 302 ms ✗ | 43 ms |
| Desk's refresh answered by the controller | < 50 ms | 5.0, 4.0 ms | 199.4 ms ✗ | 4.6 ms | 3.7 ms | null ✗ |

The first mutant's controller treats a client's ask as one more event (`Coalescer.now()` records an event instead of asking for a refresh at once). The second shell runs a 250 ms loop through `Qt.callLater` when Desk's window shows; the third runs it at once, in `onVisibleChanged`, which comes before `toggleDesk` sends the ask, so it shows the answer's check timing the controller alone. Each run failed only the checks marked; the other 32 passed. Across six rounds of this change's runs the first mutant's frame check read 202, 227, 201, 202, 194 and 201 ms: it passed once, which is why the controller's answer has a check of its own; its answer's median read 192–227 ms. This change's runs passed all 34 checks in every round that ran (the round on 7541685 stopped five checks in, on a name in the smoke that shadowed one of its functions, fixed in 9c23add); Desk's frame median ran from 44 to 140 ms between runs and the answer's from 2.7 to 10 ms.

## One gigabyte of memory (2026-12-03)

Flow is meant to run on devices with as little as 1 GB of memory. To see how far it is from that, the UTM test guest was cloned into a second VM with 1024 MiB (Linux sees 929 MiB), the same system (main 51b3c16, `xx4dz8sr…`), four cores, UTM QEMU with HVF and virgl, and no swap, as main 51b3c16's module set up none. The clone is an APFS copy-on-write copy of the guest's disk, taken after a `sync` in the guest; the shared guest was not touched. Each run below started from a fresh boot with an empty saved session, and the stages were:

1. idle, about 80 s after automatic login;
2. a terminal (foot) and Files (Nautilus), then 30 s;
3. Firefox 159 with a new profile and one page, the Wikipedia article on Linux, then 60 s;
4. two more tabs, GitHub's `torvalds/linux` and BBC News (a new profile also opens Firefox's privacy notice), then 30 s and 60 s;
5. a new terminal, timed from the spawn until Niri lists its window.

The second run had 512 MiB of zram (zstd) turned on by hand after boot; that module set up no swap. *Available* is `MemAvailable`, and *stall* is the share of the last 10 s in which every task was waiting for memory (`full avg10` in `/proc/pressure/memory`).

| Stage | No swap: available | No swap: stall | zram: available | zram: stall | zram: swap used |
|---|---|---|---|---|---|
| Idle | 391 MiB | 0% | 384 MiB | 0% | 1 MiB |
| Terminal and Files | 331 MiB | 0% | 414 MiB | 0.3% | 118 MiB |
| Firefox, one tab | 48 MiB | 37% | 346 MiB | 0.7% | 509 MiB |
| Firefox, four tabs | 35 MiB | 40% | 226 MiB | 0% (0.6% over 60 s) | 511 MiB, full |
| A new terminal appears | 4,987 ms | 46% after | 178 ms | 1.1% after | |
| Firefox killed for lack of memory | once, 30 s after the last sample | | never | | |

Without swap, the Wikipedia page was still blank after 60 s ([`noswap-firefox-1-tab.png`](screenshots/2026-12-03-1gb-memory/noswap-firefox-1-tab.png)), and BBC News was still loading when its 60 s were up. With zram it had rendered ([`zram-firefox-1-tab.png`](screenshots/2026-12-03-1gb-memory/zram-firefox-1-tab.png)), and all four tabs had loaded. At the end zram held 522 MB of pages in 106 MB compressed (4.9 to 1) and used 111 MB of memory in all. Its 512 MiB were full, so one more heavy tab would probably have brought the kernel's out-of-memory killer back. Tried later on the branch's build, it did, at six to eight tabs ([below](#six-and-eight-tabs-at-both-zram-sizes-2026-12-04)). The no-swap run's stages also took longer than their waits: the measuring script itself took about 50 s to run under that stall.

At idle, both runs used about 540 MB. Quickshell held 81–86 MiB (proportional set size) and Niri 63–64 MiB. Next came Xwayland (36–39 MiB), WirePlumber (30–31), the GNOME desktop portal (28–35), nm-applet (28–29), Flow's screenshot portal (Python, 21–23), the GTK desktop portal (17–21) and Flow's controller (15). With zram and Firefox open, Quickshell and Niri fell to about 10 MiB each, because their pages had moved into zram. A new terminal still appeared in 178 ms, but how long Overview or Desk take to open under that load was not measured. The 8 GiB guest, after 10 hours that day, used about 860 MB; 82 MiB of that was 15 copies of `at-spi2-registryd`, where one is expected. That is being fixed separately.

**Recovery at login.** In an earlier run, the clone still held the previous run's saved session, and automatic recovery reopened Firefox and five terminals at login. Before anything was started, Firefox already held 249 MiB, 25 MiB was available, and the stall was at 34% ([`recovery-reopen-idle.log`](screenshots/2026-12-03-1gb-memory/recovery-reopen-idle.log); Firefox loaded no pages in that run). On a small device, reopening every saved window at once can by itself push the system into the out-of-memory killer.

**What this does not show.**
- Graphics memory: virgl keeps the GPU's memory on the Mac, but an integrated GPU takes it from the same RAM.
- A slow CPU: HVF gives the VM Apple's cores, and compressing pages into zram costs more on a small ARM core.
- `nixos-rebuild` on a 1 GB device (measured since: below).
- A larger zram (measured since: below), and Electron apps.
- Whether Flow's own surfaces still open within their limits once their pages have moved into zram.

**What it means.** Without swap, 1 GB holds the shell, a terminal and Files, with about 330 MiB to spare. A single Firefox tab of an ordinary page is too much: the system spends over a third of its time waiting for memory, and the kernel kills Firefox. With zram this run stayed responsive with four tabs, but its low stall did not repeat in the next nine runs, three of them on the same build ([below](#mains-build-again-with-512-mib-of-zram-2026-12-04)). It came back in four runs the next afternoon and went again within half an hour, with the build unchanged ([below](#build-or-time-of-day-2026-12-04)), so stall figures compare only between runs made close together. What zram reliably gives at 1 GiB is that Firefox is not killed and every page loads, up to four tabs; at six to eight, only twice the memory kept Firefox running ([below](#six-and-eight-tabs-at-both-zram-sizes-2026-12-04)). The first step for small devices is zram in the module (NixOS's `zramSwap`). After that come what the session runs at idle (the shell, the compositor, Xwayland, two desktop portals, nm-applet and Flow's Python helpers, about 300 MiB together) and recovery reopening every saved window at once.

The logs and scripts are in [`screenshots/2026-12-03-1gb-memory`](screenshots/2026-12-03-1gb-memory): `mem.sh` takes each sample, and `stages.sh` runs the stages in the clone (both as they are in the clone). `mem.sh`'s header also asks for the uptime with `uptime -p`, which the guest's `uptime` does not support, so the field is empty in every log; in `noswap-stages.log` and `zram-stages.log` the empty field was cut. Setting the four kernel settings back and resizing zram to 512 MiB, in the runs below, were done by hand after boot.

### After the first fixes (2026-12-03)

Three changes on `claude/1gb-memory` came out of the run above:

- **zram in the module.** zstd, twice the memory's size and at most 4 GiB (1.8 GiB in the clone), through NixOS's `zramSwap`.
- **No X11 bell.** PipeWire's X11 bell module connected to the X display when PipeWire started. Niri's xwayland-satellite starts Xwayland on the first X connection, so Xwayland ran at every login for no X app. The module now turns the bell off (`module.x11.bell = false`), and Xwayland starts with the first X app.
- **The screenshot portal exited when idle.** Flow's screenshot portal stays running from its first use, which the portal broker makes at login. This version released its D-Bus name after 60 s with no request open, answered anything already sent to it, and exited; D-Bus started it again for the next request. It was dropped afterwards, for what it cost (below): the portal runs at idle again.

The branch was installed in the clone. `nixos-rebuild switch` took 77 s at 1 GiB, with 1 GiB of zram turned on by hand. At its lowest it left 57 MiB available, and it used up to 840 MiB of zram; without swap it would probably not have finished. Each run below started from a fresh boot, with the same stages as above.

The first version also changed four kernel settings, after omarchy-a: `vm.swappiness` 180, `vm.page-cluster` 0, `vm.watermark_scale_factor` 125 and `vm.watermark_boost_factor` 0. Runs 1 to 3 set them back to the kernel's defaults after boot. The last run is the earlier run's 512 MiB of zram on this build. *Stall in all* is how long, over the whole run, every task was waiting for memory (`full total` in `/proc/pressure/memory`).

| Run | Idle: available | Four tabs: available | Four tabs: swap used | New terminal | Stall in all | Firefox killed |
|---|---|---|---|---|---|---|
| zram 2×, the four kernel settings | 423 MiB | 277 MiB | 810 MiB | 562 ms | 19.4 s | no |
| zram 2×, kernel defaults, run 1 | 430 MiB | 317 MiB | 768 MiB | 637 ms | 19.9 s | no |
| zram 2×, kernel defaults, run 2 | 443 MiB | 324 MiB | 861 MiB | 329 ms | 20.1 s | no |
| zram 2×, kernel defaults, run 3 | 462 MiB | 245 MiB | 744 MiB | 1,170 ms | 20.3 s | no |
| zram 512 MiB, kernel defaults | 453 MiB | 245 MiB | 511 MiB, full | 527 ms | 21.7 s | no |

- **Idle.** No Xwayland and no screenshot portal ran at idle in any of these runs. The session's proportional set size at idle fell from 541 to 486 MiB, and 423–462 MiB was available, against 384–391 MiB before. With the portal running again, as it now does, expect about 22 MiB (its proportional set size) of that back.
- **The kernel settings.** They made no difference that this test can see: the stall in all was 19.4 s with them and 19.9–20.3 s without. They are left out. omarchy-a measured them on an iPad 5, whose slow cores compress pages far more slowly than the Mac's; a slow ARM device may still show a difference.
- **The zram size.** It didn't change the stall either: 21.7 s with 512 MiB. The earlier run's 3.3 s was not the build: main's build, run three more times with 512 MiB of zram, stalled 19.0–24.5 s ([below](#mains-build-again-with-512-mib-of-zram-2026-12-04)). What the size changes is headroom. 512 MiB was full at one tab, and the kernel then had to drop file cache. Twice the memory still had about 1 GB free at four tabs. Past four tabs that headroom decides whether Firefox survives: with 512 MiB the kernel killed it in both runs at six to eight tabs, with twice the memory it ran eight ([below](#six-and-eight-tabs-at-both-zram-sizes-2026-12-04)). omarchy-a found the same on a 1 GB iPad Air: Firefox filled zram the size of the memory, and systemd-oomd killed it; with twice the memory, it ran.
- **Response.** With a 1.8 GiB zram, a new terminal appeared in 329–1,170 ms under four tabs ([`zram2x-firefox-1-tab.png`](screenshots/2026-12-03-1gb-memory/zram2x-firefox-1-tab.png) is the one-tab page, rendered).

**What the portal change cost, and why it was dropped.** The broker reads the portal's version once its name appears. A request that starts the portal arrives before that, so the broker skips its own permission check, and Flow's portal asks itself (see `session/screenshot_portal.py`, Consent). An app whose answer is stored, allow or deny, is asked again by a dialog for the first screenshot after each idle minute. Nothing is ever captured without a consent dialog or a stored allow. In the clone, the portals smoke's `screenshot` check passed with that version, which made the smoke wake the portal first (that step went with the idle exit). Without that step, run after the portal had exited, it failed at its first request: the app's Deny answered 1 (the portal's own Cancel) and stored nothing, where the broker's check answers 2 and stores "no". Before the idle exit it happened only after the portal had left the bus, for example after a crash: the broker starts the portal at login and reads its version then. About 22 MiB was not worth a dialog in place of every stored answer once a minute, so the change was taken out again. Keeping it would need the portal to check stored answers itself, in the code that decides consent.

### Main's build again, with 512 MiB of zram (2026-12-04)

The first zram run stalled 3.3 s in all, every run on the branch about 20 s. To tell the build from chance, the clone booted main 51b3c16's build again (`xx4dz8sr…`, the first runs' system) three times, with 512 MiB of zstd zram turned on by hand about 80 s after login, just before the idle sample, and the same `stages.sh`. Each boot started with an empty saved session ([`control-run.sh`](screenshots/2026-12-04-1gb-control/control-run.sh)).

| Run | Idle: available | Four tabs: available | Firefox processes, one tab / four | New terminal | Stall in all | Firefox killed |
|---|---|---|---|---|---|---|
| First zram run (2026-12-03) | 384 MiB | 226 MiB | 9 / 12 | 178 ms | 3.3 s | no |
| Control 1 | 379 MiB | 131 MiB | 12 / 15 | 2,025 ms | 22.3 s | no |
| Control 2 | 400 MiB | 124 MiB | 12 / 15 | 2,698 ms | 24.5 s | no |
| Control 3 | 381 MiB | 186 MiB | 9 / 12 | 1,971 ms | 19.0 s | no |
| The branch, 512 MiB (above) | 453 MiB | 245 MiB | 12 / 12 | 527 ms | 21.7 s | no |

- **The first run was the odd one.** Main's build stalled as long as the branch's, so the branch did not make it worse. Nor was it Firefox's process count: control 3 ran the first run's 9 and 12 processes and still stalled 19.0 s. It did not repeat in three runs on its own build. Low stalls like it came back that afternoon on the branch's build, and went again within half an hour with the build unchanged ([below](#build-or-time-of-day-2026-12-04)).
- **The branch's build left more room.** At four tabs main's build had 124–186 MiB available, against 245 MiB for the branch's with the same zram, and a new terminal took 2.0–2.7 s, against 0.5 s. That build had neither Xwayland nor the screenshot portal at idle, about 60 MiB together; the portal is back at idle now. One branch run at 512 MiB is too few to say how much of the terminal's time that explains.
- **Nothing was killed.** zram was full (511 MiB) at one tab in all three runs, and the kernel killed nothing. Wikipedia had rendered at one tab and BBC News at four, behind its cookie dialog ([`control-firefox-4-tabs.png`](screenshots/2026-12-04-1gb-control/control-firefox-4-tabs.png), the same in all three runs).

The logs are in [`screenshots/2026-12-04-1gb-control`](screenshots/2026-12-04-1gb-control). The one-tab screenshots show the same rendered page as [`zram2x-firefox-1-tab.png`](screenshots/2026-12-03-1gb-memory/zram2x-firefox-1-tab.png) (controls 1 and 3 byte for byte), so they are not kept. The first zram run's four-tab screenshot differs from every later run's only in BBC News's headline; its one-tab page, where its stall was already lower, was the same. Afterwards the clone was set back to boot the branch's build, with its saved session put back.

### Six and eight tabs, at both zram sizes (2026-12-04)

The earlier runs stopped at four tabs. These four ran the branch's build at `041dc9b` (`68w51285…`) in the same clone, each from a fresh boot with an empty saved session. The first two kept the module's zram (twice the memory, 1.8 GiB). The other two replaced it with 512 MiB of zstd zram by hand about 80 s after login, just before the idle sample. After the earlier stages, two more tabs were opened (The Guardian and MDN's JavaScript page, 30 s and 60 s), then two more (YouTube and the Wikipedia article on Firefox, the same waits), each pair followed by a sample. Then a new terminal was timed ([`tabs-run.sh`](screenshots/2026-12-04-1gb-tabs/tabs-run.sh)).

| Run | Four tabs: stall so far | Six tabs: available, swap used | Eight tabs: available, swap used | New terminal | Stall in all | Firefox killed |
|---|---|---|---|---|---|---|
| zram 2×, run 1 | 3.2 s | 291 MiB, 947 MiB | 186 MiB, 1,016 MiB | 84 ms | 7.0 s | no |
| zram 2×, run 2 | 4.1 s | 246 MiB, 940 MiB | 211 MiB, 1,233 MiB | 213 ms | 7.9 s | no |
| zram 512 MiB, run 1 | 3.0 s | 76 MiB, 511 MiB (full) | 27 MiB, 511 MiB (full) | 920 ms | 164.2 s | yes, as the new terminal started |
| zram 512 MiB, run 2 | 2.6 s | killed before the sample | (a new Firefox, below) | 126 ms | 5.7 s | yes, while The Guardian loaded |

- **Twice the memory held eight tabs.** All eight had opened with their titles and the last page had rendered ([`tabs2x-8-tabs.png`](screenshots/2026-12-04-1gb-tabs/tabs2x-8-tabs.png); both runs show the same), at least 186 MiB stayed available, and Firefox ran 20 processes. zram held up to 1.3 GB of pages in 278 MB compressed.
- **512 MiB did not.** zram was full at one tab in both runs.
  - In run 1 the stall rose from 3.0 s at four tabs to 34.3 s at six and 154.7 s at eight. At eight, YouTube was still blank ([`tabs512-1-8-tabs.png`](screenshots/2026-12-04-1gb-tabs/tabs512-1-8-tabs.png)), and the last tab never opened: Firefox no longer answered, and the launch showed Firefox's "Close Firefox" dialog instead. The eight-tab sample itself took about three minutes. The kernel killed Firefox's main process as the new terminal started.
  - In run 2 the kernel killed Firefox while The Guardian loaded, before it could thrash, so the stall stayed low. The MDN launch opened no window. The YouTube launch started Firefox again, which restored the killed session without MDN ([`tabs512-2-after-kill.png`](screenshots/2026-12-04-1gb-tabs/tabs512-2-after-kill.png)), so its eight-tab sample is of a new Firefox.
- **Up to four tabs, the size made no difference**, as before: 2.6–3.0 s at 512 MiB, 3.2–4.1 s at twice the memory. Past four, it decides whether Firefox keeps running. This is what the module's twice-the-memory zram is for.
- **These runs stalled far less than the earlier ones.** Through four tabs all four stalled 2.6–4.1 s. Every earlier zram run but the first stalled 19.0–24.5 s in all (17.2 s with the Firefox settings), over the same stages plus the new terminal, on the branch's earlier build yesterday and on main's this morning. Most of the difference is in the minute after Firefox first starts: 1.6–2.8 s of stall here, 9.6–11.4 s in yesterday's three runs with twice the memory. It was not the build: run again that evening, this build stalled as long as the earlier ones ([below](#build-or-time-of-day-2026-12-04)). Nor the kernel settings: every run since the first fixes used the kernel's defaults (`vm.swappiness` 60, `vm.page-cluster` 3, `vm.watermark_scale_factor` 10, `vm.watermark_boost_factor` 15000), with the same kernel and arguments. Nor how Firefox started: the same command, with a new profile each run. The comparison between the two sizes rests on the logs: all four stalled 2.6–4.1 s through four tabs, so their conditions matched at least that far.

The scripts, logs, zram's `mm_stat` and the kernel log's out-of-memory lines are in [`screenshots/2026-12-04-1gb-tabs`](screenshots/2026-12-04-1gb-tabs). With the module's zram on, turning swap off made systemd stop its own zram units, which removed the device while `zramctl` was resizing it. The 512 MiB runs therefore stop those units and mask them until the next reboot first. Afterwards the clone was left booting this build, with its saved session put back.

### Build or time of day (2026-12-04)

To tell the build from the time of day, the clone booted 3189ab1's build (`jizn0x5f…`, generation 198) twice, then 041dc9b's (`68w51285…`) once more, all within half an hour. 3189ab1's build had not been run before. Yesterday's runs with twice the memory booted the build before it (`yz5qqrx3…`), which differs only in setting the four kernel settings at boot, and those runs set them back by hand. Each run was [`tabs-run.sh`](screenshots/2026-12-04-1gb-tabs/tabs-run.sh) with twice the memory, from a fresh boot with an empty saved session.

| Run (start, UTC) | Build | Four tabs: stall so far | First minute of Firefox: stall | Eight tabs: available | New terminal | Stall in all | Firefox killed |
|---|---|---|---|---|---|---|---|
| 13:38, 13:46 (above) | 041dc9b's | 3.2 s, 4.1 s | 1.9 s, 2.8 s | 186 MiB, 211 MiB | 84 ms, 213 ms | 7.0 s, 7.9 s | no |
| 18:42 | 3189ab1's | 18.2 s | 11.1 s | 230 MiB | 851 ms | 35.3 s | no |
| 18:52 | 3189ab1's | 15.2 s | 9.4 s | 189 MiB | 942 ms | 36.3 s | no |
| 19:03 | 041dc9b's | 17.7 s | 9.6 s | 252 MiB | 1,204 ms | 39.4 s | no |

- **The build made no difference.** Within half an hour of each other, both builds stalled 15–18 s through four tabs. Yesterday's three runs with twice the memory stalled 19.2–19.6 s there, and every other earlier zram run but the first 15.9–21.0 s. 041dc9b's build stalled 3–4 s at 13:38 and 13:46, and 18 s at 19:03.
- **Something outside the build changed between 18:18 and 18:42.** What is not known.
  - The host is a candidate, not shown. The Mac's load average was 2.6–3.1 at about 17:40, with no run going. At about 19:10, during the last run's final samples, it was 6.3–9.9. That figure includes the clone's own load, and another VM (on Apple's Virtualization framework) was using about half a core.
  - The clone also took longer to reach its session: 16–29 s after boot in these three runs, against 6 s in the four low ones ([`runs-output.txt`](screenshots/2026-12-04-1gb-tabs/runs-output.txt)).
  - A busy host would slow the guest's page faults and its compression of pages into zram, which the guest counts as stall. The Mac's own memory pressure was not recorded, and could explain the same pattern.
  - Future runs should record the Mac's load and memory pressure with every sample. Until then, stall figures compare only between runs made close together.
- **Twice the memory held eight tabs in these runs too.** In all three, the eight tabs had opened and the last page had rendered: two eight-tab screenshots are byte for byte [`tabs2x-8-tabs.png`](screenshots/2026-12-04-1gb-tabs/tabs2x-8-tabs.png), and the third shows the same tabs and page. Nothing was killed, at least 189 MiB stayed available, and zram held about 1.1 GB of pages in 230 MB. Firefox ran 17 or 20 processes. A new terminal took 0.85–1.2 s, against 0.08–0.2 s at 13:38 and 13:46.

The logs are in [`screenshots/2026-12-04-1gb-tabs`](screenshots/2026-12-04-1gb-tabs), as `gen198-*` and `gen199-3`. Afterwards the clone was set back to boot 041dc9b's build, with its saved session put back.

### Other memory options, measured (2026-12-03)

These ran in the same clone, on the branch, with zram twice the memory and the kernel's default settings.

**Which memory counts.** Proportional set size overstates what a process costs a small device: its shared libraries are pages the kernel can drop and read back from disk. That is why the shell and Niri fell to about 10 MiB each once Firefox needed the room. The memory that stays is anonymous memory (the heap, JavaScript, Qt's objects). At idle it came to 281 MiB in all ([`idle-anonymous.txt`](screenshots/2026-12-03-1gb-memory/idle-anonymous.txt)):

| Process | Anonymous memory |
|---|---|
| Quickshell (Flow's shell) | 47 MiB |
| Niri | 35 MiB |
| nm-applet | 21 MiB |
| the portal broker | 17 MiB |
| nsncd | 15 MiB |
| polkitd | 12.5 MiB |
| WirePlumber | 12 MiB |
| NetworkManager | 12 MiB |
| the GNOME portal | 11.5 MiB |
| Flow's controller | 11 MiB |
| at-spi | 11 MiB |
| SDDM, after the automatic login | 9 MiB |

**The shell's own QML is small.** Flow's shell used 108.6 MiB. A bare Quickshell, with one bar and run alone, used 86.7 MiB ([`shell-breakdown.txt`](screenshots/2026-12-03-1gb-memory/shell-breakdown.txt), from `breakdown.py`). So Flow's 51 windows and 4,500 lines of QML cost about 22 MiB, 14 MiB of it anonymous. Building the panels only when they first open would save at most that much. Most of the rest is Qt's and the graphics stack's libraries, which the kernel can drop.

**`MALLOC_ARENA_MAX=2` does nothing for the shell.** Restarted with it, the shell used 108 MiB; restarted without it, 108 MiB.

**Firefox's settings help a little.** omarchy-a's settings went into the profile's `user.js` ([`firefox-settings-user.js`](screenshots/2026-12-03-1gb-memory/firefox-settings-user.js)), with no pre-launched content process added:
- two content processes;
- unload tabs when memory is low;
- no link prefetching.

At four tabs Firefox ran 12 processes, against 15 in the four runs with twice the memory and stock settings; but the 512 MiB rerun, the first zram run and one of the three control runs also ran 12 with stock settings, so the settings may not be what cut them. zram held 682 MiB, against 744–861 MiB. The stall in all was 17.2 s, against 19.4–21.7 s in the other runs on this build (and 3.3 s in the first zram run, on main's build) ([`firefox-settings-stages.log`](screenshots/2026-12-03-1gb-memory/firefox-settings-stages.log)). That is one run, and the change is small. Firefox's site isolation gives each site a process of its own whatever `dom.ipc.processCount` says, and turning that isolation off would weaken its security. The module could set these settings through NixOS's `programs.firefox.preferences`.

**Not measured.**
- Qt's depth and stencil buffers (`QSG_NO_DEPTH_BUFFER`, `QSG_NO_STENCIL_BUFFER`): under virgl, the GPU's memory is the Mac's.
- The kernel's multi-generational LRU: only its base is on (`/sys/kernel/mm/lru_gen/enabled` is `0x0001`, and `min_ttl_ms` is 0).

systemd-oomd watching the user's apps, and the desktop kept out of swap, were measured on their own: [ADR-0019](engineering/ADR-0019-memory-pressure.md#measurements).


## The in-use sign during a call (2026-12-13)

[ADR-0023](engineering/ADR-0023-camera-microphone-screen-in-use.md)'s controller reads `pw-dump --monitor` all the time and parses every JSON array it prints. Nobody had measured it during a call. `tests/niri_call_smoke.py` has a cost phase (`check_cost`, helpers in `tests/call_cost.py`). With the camera and the microphone of a call in Chromium and a screen share running, it samples 30 s of the controller and its `pw-dump`: CPU from `/proc`'s tick counters at the two ends of the window (not `ps`'s lifetime average), the arrays and bytes the controller read, the time it spent on them (new counters in its `{"get": "stats"}`: `pipewire_arrays`, `pipewire_bytes`, `pipewire_ms`, `in_use_pushes`) and its RSS. Then eight times it starts and stops a `pw-cat` recording the call's microphone, and times each from the stream showing in the smoke's own `pw-dump --monitor` (read with the controller's code) to the `{"in_use": …}` the controller pushed to a watching client. Children are timed with a blocking wait, never `timeout=`.

`--reader off` puts a `pw-dump` that prints nothing first on the controller's PATH, so the difference to a normal run is the sign's cost. `--reader chatty` puts one that prints 200 changes a second (2 KB each), for the limits to refuse. In the ARM64 guest (UTM, main f141242 installed, the branch's `flow-controller` on PATH), one hold of the screen lock each. The reader-on run was repeated (the first run's figures in brackets); the off run was on a build another session had installed for a while (a font change), which does not touch the controller:

| | Limit | Reader on | Reader off | `pw-dump` printing 200 changes a second |
|---|---|---|---|---|
| Controller CPU, 30 s of the call | < 1 % of a core | 0.03% (0.03%) | 0.0% | 2.7% (2.27%) over the limit |
| `pw-dump` CPU | < 1 % of a core | 0.0% (0.0%) | — | not counted (the stand-in is a `python3` process) |
| Arrays read a second | <= 10 | 0.0 | 0 | 183.8 over |
| Bytes read a second | — | 0 | 0 | 408,914 |
| Controller time on them | < 5 ms/s | 0.0 ms/s | 0 | 18.97 ms/s over |
| Controller RSS | < 64 MiB | 40.3 MiB (31.1) | 31.0 MiB | 30.1 MiB |
| Controller's push after the smoke's own reader saw the change, median (max) of 16 | < 100 ms (< 250) | 0.6 ms (1.6) [2.1 (7.0), unsigned] | — | — |
| From `pw-cat` starting to the push, median of 8 | — | 23.3 ms | — | — |
| From `pw-cat` being stopped to the push, median of 8 | — | 2.5 ms | — | — |

Over the limit in the last column means the figure, as the run stopped at its first failed check (controller CPU); the other limits did not run against the stand-in.

What the figures show, for this call (a page of its own with fake devices, one 30 s window per run, two runs with the reader on):

- **A steady call cost nothing.** With the camera, the microphone and a screen share running, PipeWire printed nothing in 30 s: no array, no byte, in both runs. The controller used one CPU tick in 30 s with the reader on and none with it off, and `pw-dump` none (the run checks that it found `pw-dump` to count). What the sign costs is paid when a stream starts or stops.
- **A start or a stop costs about 3 ms and 80 KB.** The 16 transitions of `pw-cat` made the controller read 138 arrays and 1.34 MB and spend 44 ms on them (134, 1.35 MB and 67 ms in the first run): about 8.6 arrays, 84 KB and 3–4 ms each. The whole 110 s call, with its 70 checks, read 378 arrays and 2.9 MB and took the controller 111 ms of its CPU.
- **The push waits for nothing but the graph.** It is sent within about a millisecond of the smoke's own reader finishing with the same change, before it in 5 of 16 cases (the figure is signed: negative when the controller was first, so this shows only that the controller adds no debounce of its own, not how long PipeWire took to print). It is not debounced, and need not be: a push happens only when what is in use changes (16 pushes for 16 transitions). From the recorder starting, the push came after 23 ms (the process starting included), from its stop after 2.5 ms.
- **RSS** varied more between runs (31.1 and 40.3 MiB with the reader on, 31.0 with it off; shared pages included) than the reader can account for.
- **A graph that changed often would fail.** The stand-in costs the controller 2.7% of a core and 19 ms of every second, and fails the CPU check. A real call is far below this on the guest, so no filter, skipping of arrays or debounce was added.

The budgets are `COST_LIMITS` in the smoke, and the full run checks them (reader on), with the figures having to exist (a missing `pw-dump` or an unreadable `/proc` fails). Each is a margin over the figures, in the units of the idle and focus-change budgets above: the controller's CPU stays under the idle shell's 1%, a steady call reads next to nothing, and a push follows a change within 100 ms. The smoke has 70 checks now (the 61 of the call itself, two for the cost phase and the seven budgets), and the checks for the stand-ins, which fail if the stand-in was not the one the controller ran. All passed with the reader on; with it off the run stops after the cost phase (it has no capsule to check) and passed too.

Not measured: a real Teams call, whose streams may change their parameters while it runs. If they do, the arrays a second and the controller's CPU limits above are the ones that would show it.
