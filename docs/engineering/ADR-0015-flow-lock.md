# ADR-0015: Flow's own lock screen

**Status:** Accepted, 5 December 2026. The user chose Flow's own Quickshell lock over hyprlock and over keeping swaylock. This replaces
the lock decision in [the reuse audit](REUSE_AUDIT_2026-11-13.md) §7 ("keep Flow-verified swaylock").

## Context

Spec §11: "Lock screen: minimal dark UI, account selector where permitted, battery/network status without leaking active
documents." Flow locked with swaylock, coloured from the design tokens (`design/generated/swaylock-*.conf`). swaylock draws a ring
and a line of text; it cannot show the battery or the network, so the spec's line cannot be met with it. The audit kept swaylock
because it was the verified locker; it did not weigh the spec's status line.

The options offered were Flow's own lock in Quickshell, hyprlock, and keeping swaylock. hyprlock shows widgets, but in its own
configuration language and theme, with its own battery and network scripts, and it is a Hyprland-project program that Flow would
theme from outside. Flow's own lock reuses the toolkit the shell is written in, the design tokens (`FloeTheme.qml`) and the same
UPower and NetworkManager clients the shell's Battery and Network rows use.

A locker is security-critical: a bug in it can leave a session open, or lock its user out. So the decision rests on what the
pinned programs do, read in their source and tried in the guest, below.

### What the pinned programs do

**Quickshell 0.3.2** (source of tag v0.3.2, the version in the pinned nixpkgs):

- `WlSessionLock` (`Quickshell.Wayland`) speaks `ext-session-lock-v1`. `locked: true` asks for the lock; `secure` turns true
  when the compositor sends `locked`, that is when every output shows a lock surface. It makes one `WlSessionLockSurface` per
  screen, and again for a screen added while locked (`screenAdded` → `onScreensChanged`).
- Only `unlock()` (from `locked: false`) sends `unlock_and_destroy`. A `WlSessionLock` destroyed while locked, or a process that
  dies, leaves the session locked, on purpose ("The session will stay locked in case this was accidental").
- When the compositor ends the lock (`finished`: it refused the lock, or ended it itself), Quickshell calls `unlock()` itself and
  `locked` turns false. A `locked` that turns false without Flow's own `unlock()` is how the lock learns it was refused or lost.
- If the surface component cannot be created, `WlSessionLock` aborts the lock. Before the lock is taken that means no lock; for a
  screen added while locked it would call `unlock()`, which is fail-open. A component that was created once is created again the
  same way, so this needs a broken component, which would have failed at the start already. The lock treats any `locked → false`
  it did not ask for as lost and exits with code 3, and the supervisor locks again at once (below).
- `PamContext` (`Quickshell.Services.Pam`) forks a child that runs `pam_start_confdir(config, user, …, configDirectory)` and
  `pam_authenticate` only (no `pam_acct_mgmt`, as swaylock). Its messages (`PAM_ERROR_MSG`, `PAM_TEXT_INFO`, prompts) reach QML
  as `message`, `messageIsError` and `responseRequired`.
- A configuration that fails to load makes Quickshell exit at once (`exit(-1)`, status 255). `Qt.exit(code)` ends it with that
  code.
- Quickshell's crash handler, on a fatal signal, `execve`s Quickshell again in the same process to show a crash report. For a lock
  that would keep a PID alive that is no longer the lock. Flow's lock runs with `QS_DISABLE_CRASH_HANDLER=1`, so a crash is an exit
  the supervisor sees.
- Quickshell reloads a configuration whose files change. The lock's files are a store path, which never changes, and the lock
  also sets `Quickshell.watchFiles = false`.

**Niri 26.04** (source of tag v26.04; tried in the guest on 5 December 2026):

- A lock request while another client is still locking, or while a live client holds the lock, is refused (`finished`).
- **When the lock client dies without unlocking, the session stays locked**, and Niri shows a dark red screen on every output. A
  new client may take the lock over at once: "locking session (replacing existing dead lock)".
- Niri sets logind's `LockedHint` when it is fully locked and clears it on unlock, on the session named by its own
  `XDG_SESSION_ID`: SDDM's Wayland login that ran `niri-session`, which logind makes the user's `Display` (a Wayland
  session outranks an ssh one). So `loginctl show-session <Display> -p LockedHint` is Niri's own report. flow-lock asks
  logind for that session (`loginctl show-user <uid> -p Display`) rather than reading its own `XDG_SESSION_ID` (2026-12-12):
  Search's *Lock screen* runs it from the shell, a user service, which has whatever was last imported into the user manager
  when it started; the shell's swipe controller once had an ended session's id (607) in the test guest.
- Niri does not handle logind's `Unlock` signal: `loginctl unlock-session` does nothing to a Niri lock.
- With several outputs, keys go to the lock surface of the output under the pointer, so the typed password is shared by all
  surfaces.

In the guest (`docs/screenshots/2026-12-05-flow-lock/escape-check.log`): a test lock client was secure 561 ms after it started,
`LockedHint` was `yes`; after `kill -9` it stayed `yes` and every output showed Niri's red screen; a second client then took the
lock over, unlocked it, and `LockedHint` read `no`. That second client is the way out for tests (below), and it needs no password.

## Decision

### Two programs

**`flow-lock`** (`session/flow_lock.py`, standard library only, run as `python3 -S -P -m flow_lock` from the session's compiled
Python) is the supervisor. Everything that locked the screen before still runs it: swayidle's `lock` (so `loginctl lock-session`)
and `before-sleep` (`flow-lock -f`), Super+L, and Search's *Lock screen* (`flow-lock -f`). It is never part of the shell, so a
shell restart (F-018) or a shell crash cannot touch the lock.

**The lock** is `lock.qml`, a small, separate Quickshell configuration: `quickshell -p <store>/lock.qml`. Its folder holds only
`lock.qml` and `FloeTheme.qml` (the design tokens), and it imports nothing of the shell. The supervisor runs it by its store path,
not through `/etc`, so a NixOS switch while locked cannot change the files under a running lock.

### Fails closed

The supervisor:

1. **A user's own swaylock configuration still wins.** With `~/.swaylock/config` or `$XDG_CONFIG_HOME/swaylock/config`, `flow-lock`
   runs swaylock with that configuration and its arguments, as before. Someone who configured swaylock chose swaylock. That path
   is unchanged and has no supervisor, as before.
2. **One supervisor per user.** It takes `$XDG_RUNTIME_DIR/flow-lock.lock` (`flock`, not waiting). A second `flow-lock` (Super+L
   while locked, a lock-session during a lock) finds it taken and exits 0 once the session is locked (logind's `LockedHint`, or
   the supervisor's marker where that can't be read). If the first supervisor ends before that (it was unlocking, or it failed),
   the second takes the `flock` and locks itself; after 15 s without either it exits 1.
3. **Starts the lock** with `FLOW_LOCK_READY` naming a file in `$XDG_RUNTIME_DIR`, which the lock writes once `secure` is true,
   that is once Niri has confirmed the lock.
4. **Falls back to swaylock at once** if the lock exits before it is ready (a QML error, a missing module, a refused lock), or is
   not ready within 5 s (it is then killed), or if the PAM service it would use is missing from `/etc/pam.d` (it would turn down
   every password; a rollback while locked could do that, since the running lock keeps its store path). swaylock runs with Flow's theme and `--ready-fd`. A Quickshell lock killed after it
   took the lock leaves a dead lock, which swaylock takes over.
5. **Starts the lock again** when it exits for any reason other than a successful unlock (killed, crashed, lost the lock), at once.
   A restarted lock takes over the dead lock. After three such exits within 60 s it falls back to swaylock.
6. **Only exit status 0 after ready, confirmed by logind, means unlocked.** The lock exits 0 only after PAM succeeded and it asked
   Niri to unlock. The supervisor then waits up to 3 s for logind's `LockedHint` (which Niri sets) to read `no`; if it still
   reads `yes`, the unlock did not happen, and it counts as a death (a new lock takes the dead one over). Without a readable hint
   (logind names no graphical session, or its hint can't be read), exit 0 is trusted.
7. **Retries swaylock** that fails before it is ready (Niri may still be finishing another client's lock, or swaylock is not ready
   within 5 s and is killed), every 0.5 s, 20 times. A swaylock that dies after it locked is started again and does not count.
   If every try fails and the session was never locked, it gives up with an error (exit 1): another live client holds the lock,
   or the compositor refuses every locker. **Once the session was locked, it never gives up**: a dead lock holds the session, so it
   starts over (Flow's lock, then swaylock) every 2 s until a lock unlocks.
8. **Never unlocks anything itself**, and its own death does not touch the lock. It ignores SIGHUP and SIGINT (so do the locks it
   starts, which also run in a session of their own). SIGTERM ends the supervisor and leaves its lock running; a second
   `flow-lock` (Super+L is allowed while locked) can then take a dead lock over.
9. **Turns core dumps off** (`RLIMIT_CORE` 0) for itself and the locks it starts. A lock's core could hold a typed password, and
   systemd-coredump keeps a crashed process from exiting until it has written the whole core: in the guest a crashed lock with
   core dumps on was not replaced within 20 s, because the supervisor saw no exit. Quickshell's crash handler is off for the same
   reason (above): after 10 s of running it would relaunch in the crashed lock's process instead of exiting.

`-f` (swaylock's "daemonize", used by swayidle and Search): the supervisor forks, and the caller returns once the lock (Flow's or
swaylock) is ready, or fails after 15 s. `before-sleep` relies on that: swayidle holds the sleep with a logind delay lock until
`flow-lock -f` returns. logind waits for delay locks for `InhibitDelayMaxSec`, 5 s by default, which a lock needing the fallback
(5 s, then swaylock) would overrun; Flow's module sets it to 20 s (`mkDefault`). The guest smoke fails if the lock takes over 3 s.

### What it shows

On every output: the time and date; the user's name (from the password database, else the login name); UPower's display device
when it is a laptop battery, in the warning colour at Low (20 %) and the danger colour at Critical (5 %), as the shell's Battery row
and Island do; the network (Ethernet, Wi-Fi and its network name, or Offline, from Quickshell's NetworkManager client); the
password field with a Caps Lock hint and the keyboard layout; failure messages ("Wrong password", with the count) and PAM's own
messages (a faillock delay, for example).

The lock answers one IPC call, `quickshell ipc --pid <lock> call lock state` (Quickshell's `IpcHandler`, same user only): what each
surface shows (texts and colours), whether it is locked and secure, the PAM service, the failure count and message, Caps Lock, the
layout and the appearance. It is read-only and carries nothing typed (not even the length). The guest smoke reads it.

It shows nothing of the session: no notifications (the lock is not a notification server and does not listen to one), no window
titles, no app names, no documents. While Niri is locked it composites only the lock surfaces, so the shell's banners never show
either. The keyboard layout comes from `niri msg -j keyboard-layouts`, which carries no window data; the lock never reads Niri's
event stream (which carries window titles).

Caps Lock: Niri sets keyboard LEDs from its own Caps Lock state, so the lock reads `/sys/class/leds/*::capslock` after key presses.
A keyboard without that LED falls back to the case of the last letter typed against Shift.

There is no account selector. A lock screen locks one session; choosing another account is a display manager's job (greetd,
for example), which Flow does not ship yet.

Theme and access: it follows the light or dark appearance in `floe-appearance.ini`, as before, and Reduce motion in the same file
(which turns the failure shake off); the supervisor reads both and passes them on. All sizes come from the font's size, so a larger
font scales the layout, and every text wraps. It is keyboard-only: the field has focus on every surface, Return submits, Escape
clears.

### PAM

`security.pam.services.flow-lock = {}`, the module's defaults (unix authentication). `security.pam.services.swaylock` stays, for
the fallback and for users of their own swaylock configuration.

**Tests never type a real password.** The lock reads `FLOW_LOCK_TEST_PAM_SERVICE`; it uses it only when the name starts with
`flow-lock-test` (letters, digits and dashes), and only from `/etc/pam.d`, else `flow-lock`. Nothing Flow ships sets that
variable, and no such service exists on a Flow system. The guest smoke sets it for the lock it starts, and itself installs
`/etc/pam.d/flow-lock-test` (through `sudo -n`, guest only) with `pam_exec` running a script in the test's work folder. The script
accepts one token that the test generates and writes into that folder (mode 600), and nothing else; the test deletes the service,
the script and the token afterwards. The restriction to that prefix means the variable can at most name a root-installed service
of that name; it cannot point the lock at a user-writable PAM configuration (a `configDirectory` from the environment could).

### The way out for tests

If a test leaves the guest locked, the way out needs no password: kill the supervisor and the lock by their exact PIDs, then run a
throwaway Quickshell client that takes the dead lock over and unlocks it (`tests/flow_lock_escape.qml`). This was checked in the
guest before the first lock (above). `loginctl unlock-session` is not a way out: Niri does not handle it.

### What was tested

What Niri 26.04 does when a lock client dies, seen in the guest at every kill the smoke makes (SIGTERM, SIGKILL, SIGSEGV): the
session stays locked. Niri draws a dark red screen on every output, logind's `LockedHint` stays `yes`, and Niri's log has
"replacing existing dead lock" when the next client locks and no unlock in between. A new client (the supervisor's next lock,
swaylock, or the escape) takes the dead lock over. `loginctl unlock-session` does nothing under Niri.

Each mutant is a copy of the supervisor, the lock or the module with one behaviour neutralised and its names kept, and each
must fail a named check: 17 unit mutants (`tests/flow_lock_unit_mutants.py`, each failing a named unit test), 24 smoke mutants
(`tests/flow_lock_mutants.py`, each failing the guest smoke at the check it names) and 8 flake mutants
(`tests/flow_lock_flake_mutants.sh`, each failing the module check). That covers the fail-closed paths, the unlock, the
surfaces on a hotplugged output, what the lock shows and hides, and the battery thresholds; it is not every check. No mutant
targets `lock-session` (its wiring, swayidle's command, is main's and unchanged; the group failed for real when its Lock was
lost, before the retry), the surface list, the unplug, the charging text, or Search's *Lock screen*. The logs are in
`docs/screenshots/2026-12-05-flow-lock/`, and *Flow lock* in the implementation status lists what was not checked.

## Consequences

- The lock screen meets the spec's status line, in Flow's theme, with the same readings as the shell.
- Flow now carries a security-critical program of its own. A same-user process can still end any Wayland lock (kill the locker,
  take over the dead lock, unlock): that is the protocol's model, the same for swaylock. The lock defends the session against
  people at the keyboard, not against code already running as the user.
- The typed password lives in the lock's QML strings until PAM is answered, as in any Quickshell lock; it is never logged and is
  cleared after each attempt.
- A fall back to swaylock looks like the old lock screen (Flow's colours, no status), and asks for the same password.
- Quickshell's own reaction to a broken surface on a hotplugged screen is to unlock; the lock catches the lost lock (exit 3) and
  the supervisor locks again at once, but the session is open until the new lock is up (a Quickshell start, under a second). This
  needs a component that worked at the start and fails later; it was not seen, and the guest smoke does not reach this path (the
  supervisor's side is covered by the unit tests' `ready3`).
