#!/usr/bin/env python3
"""flow-trial-log: the counts of ADR-0020's daily log that Floe can know, recorded as they happen.

docs/engineering/ADR-0020-floe-or-omarchy-trial.md, *3. The daily log*. One line per day: date, system, build;
Rearrangements; Lost places; Crashes; Missed; Comfort. Floe records what it sees in a small event log, one JSON
object per line, in ``$XDG_STATE_HOME/flow/trial/<YYYY-MM-DD>.jsonl`` (the local day the event came), mode 600:

- ``session-start``, with the build (the system's NixOS generation, its store path's hash and Floe's commit), and
  ``session-end`` with how Niri's unit ended (niri.service's ExecStartPost and ExecStopPost). A session that
  started and never ended (power lost, a freeze, a forced power-off) is ``session-lost``, found at the next start.
- ``unit-failed`` and ``unit-start`` for flow-shell (its ExecStopPost, only when systemd says it failed, and its
  ExecStartPost); ``controller-exit`` (the shell, when its controller ends with an error) and ``controller-start``.
- ``app-crash``: an app whose window closed and whose process dumped core (the user's journal, as coredumpctl reads
  it), or that systemd-oomd closed (the controller sees both), by its desktop ID and process ID, with the place's
  name and its pinned place's ID when the window was in one: one event for each place the process (for systemd-oomd,
  its unit) had windows in. ``place-back`` (the controller): a pinned place has an app's windows back to as many as
  it had when the latest of them closed, that one counted.
- ``places``: after an unlock (``unlock``, or ``resume`` when the machine slept while locked) and at the first shell
  start after a login (``restart`` or ``log out``), the places expected back and those that did not come back.
- ``rearranged``: a hand move or resize of a place's window (the controller, from Niri's events; ``Rearrangements``
  says what counts), or a resize with Flow's keys (Super+Minus and Super+Equal, with or without Shift) of one.
- ``edit``: what ``flow-trial-log add`` set: Missed, Comfort, and corrected counts.

A place is a pinned place or a Group, named by its apps' names (their desktop entries' Name, else their IDs), never by a
window's title. Nothing else is recorded: no titles, message content, documents or account names.

    flow-trial-log today [--date YYYY-MM-DD]
    flow-trial-log add [--date YYYY-MM-DD] [--missed "no" | "yes: …"] [--comfort 1-5]
                       [--rearrangements N] [--lost N] [--crashes N]
    flow-trial-log export DIR

``export`` writes DIR/log.md, the table for docs/screenshots/<date>-direction-trial/: a row per day the log has, and
the rows of other systems already in DIR/log.md kept as they are. The other commands are what Floe's parts run.

Recording is on only where ``FLOW_TRIAL_LOG=1`` (Flow's installed wrappers and units, ``services.flow.trialLog``), so a
test never writes to a real state folder. A development copy of the shell run on an installed Floe still does: it
calls the installed ``flow-trial-log``.
"""
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import groups as group_store

SYSTEM = "Floe"
# Hand changes this close to the one before are the same rearrangement: a drag, or a key pressed a few times.
GAP = 3.0
# Niri's reflow when a window opens or closes is not by hand: changes this soon after one are left out.
SETTLE = 1.0
# Flow's own layout (a refresh putting pinned places first, an action, a settle, recovery) is any Niri change this soon
# after Flow last sent Niri an action, or while Flow's locks are held.
FLOW_GRACE = 1.5
SHELL_BACK = 120.0  # s within which a restart counts as the shell or controller coming back
# s: a shell that fails this close to the session's end failed with it; an app crash's events (one per place, as its
# windows' checkers find the core) this close together, of one process, are one crash, so a process ID used again
# later is another
SAME_CRASH = 10.0
COREDUMP_MESSAGE = "fc2e22bc6ee647b6b90729ab34a250b1"  # systemd-coredump's journal message ID
CORE_WAIT = 30.0  # s for the journal to show a core dump of a window's process after its window closed
HEADER = ("| Date | System | Build | Rearrangements | Lost places | Crashes | Missed | Comfort |\n"
          "|---|---|---|---|---|---|---|---|\n")


def enabled():
    return os.environ.get("FLOW_TRIAL_LOG") == "1"


def state_dir():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"


def log_dir():
    return state_dir() / "trial"


def day_of(t):
    return datetime.date.fromtimestamp(t).isoformat()


def record(kind, t=None, force=False, **fields):
    """Append one event to its day's file, and return it. One write of a short line with O_APPEND: lines from several
    processes never interleave. A failure is told on stderr and never raised: the log must not break what records.
    Only while recording is on (``enabled``), unless ``force``d: the user's own ``add``."""
    t = time.time() if t is None else t
    event = {"t": round(t, 3), "kind": kind, **{k: v for k, v in fields.items() if v is not None}}
    if not (force or enabled()):
        return event
    try:
        folder = log_dir()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(folder / f"{day_of(t)}.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            os.write(fd, (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
        finally:
            os.close(fd)
    except OSError as exc:
        print(f"flow-trial-log: could not record {kind}: {exc}", file=sys.stderr, flush=True)
    return event


def read_day(day, folder=None):
    """The events of one day (``YYYY-MM-DD``), in the order written; lines that don't parse are skipped."""
    try:
        text = ((folder or log_dir()) / f"{day}.jsonl").read_text(errors="replace")
    except OSError:
        return []
    events = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and isinstance(event.get("t"), (int, float)) and isinstance(event.get("kind"), str):
            events.append(event)
    return events


def days(folder=None):
    return sorted(p.stem for p in (folder or log_dir()).glob("*.jsonl") if re.fullmatch(r"\d{4}-\d\d-\d\d", p.stem))


# The build ---------------------------------------------------------------------------------------------------------

def generation(system, profiles=Path("/nix/var/nix/profiles")):
    """The number of the newest system generation that is ``system`` (a store path), or None."""
    found = None
    for link in profiles.glob("system-*-link"):
        number = re.fullmatch(r"system-(\d+)-link", link.name)
        if number and os.path.realpath(link) == system:
            found = max(found or 0, int(number.group(1)))
    return found


def build(root=Path("/"), profiles=Path("/nix/var/nix/profiles")):
    """The running system: its generation (None after a switch that made none), its store path's hash, and Floe's
    commit (``/etc/flow-revision``, which the flake writes; "unknown" when built from a folder with no git)."""
    current = os.path.realpath(root / "run/current-system")
    booted = os.path.realpath(root / "run/booted-system")
    try:
        floe = (root / "etc/flow-revision").read_text().strip() or "unknown"
    except OSError:
        floe = "unknown"
    name = Path(current).name
    result = {"generation": generation(current, profiles), "system": name.split("-")[0][:8] if "-" in name else None,
              "floe": floe}
    if booted != current:
        result["booted"] = generation(booted, profiles)
    return result


def describe_build(event):
    generation_ = event.get("generation")
    text = f"generation {generation_}" if generation_ is not None else f"system {event.get('system') or 'unknown'}"
    return f"{text} (Floe {event.get('floe') or 'unknown'})"


# Places ------------------------------------------------------------------------------------------------------------

def app_label(app_id, name=None):
    if name is None:
        import spaces
        name = spaces.app_name
    try:
        return name(app_id) or app_id or "an app without an ID"
    except Exception:  # noqa: BLE001 — a desktop entry that can't be read leaves the ID
        return app_id or "an app without an ID"


def place_windows(state, name=None):
    """{window id: place name} for the windows of the places in a Flow state (``flow-spaces``' output): each pinned
    place's live windows, on every display, and each Group's members on the focused display. A place is named by its
    apps, in order."""
    if not isinstance(state, dict):
        return {}
    apps = {w.get("id"): w.get("app_id") or "" for w in state.get("all_windows") or [] if isinstance(w, dict)}
    places = {}
    for space in state.get("spaces") or []:
        members = [m.get("id") for m in space.get("members") or [] if isinstance(m, dict)]
        if space.get("group_id") and members:
            label = " + ".join(app_label(apps.get(i, ""), name) for i in members)
            places.update({i: label for i in members})
    for pin in (state.get("pins") or []) + (state.get("other_pins") or []):
        ids = [i for i in pin.get("window_ids") or [] if i in apps]
        if ids:
            label = " + ".join(app_label(apps[i], name) for i in ids)
            places.update({i: label for i in ids if i not in places})
    return places


def pin_label(pin, name=None):
    return " + ".join(app_label(app, name) for app in pin.get("members") or [pin.get("app_id") or ""])


def places_now(state, name=None, observe=None):
    """{pin id: {"name", "open", "apps"}} for the pinned places on connected displays, from Flow's observe (which never
    writes), under Flow's lock. ``observe`` stands in for it in tests."""
    import pin_store
    if observe is None:
        import fcntl
        import spaces

        def observe():
            state.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (state / "session.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                return spaces.run_locked(state, "observe", None, emit=False, reshape=False)
    result = observe()
    if not isinstance(result, dict) or result.get("error"):
        raise ValueError((result or {}).get("error") if isinstance(result, dict) else "no state")
    stored = {p.get("id"): p for p in pin_store.read(state / "spaces.json")[0] if isinstance(p, dict)}
    shown = list(result.get("pins") or []) + [p for p in result.get("other_pins") or []
                                               if p.get("display_state") == "connected"]
    places = {}
    for pin in shown:
        record_ = stored.get(pin.get("id"))
        if record_ is None:
            continue
        places[pin["id"]] = {"name": pin_label(record_, name), "open": bool(pin.get("window_ids") or pin.get("available")),
                             "apps": list(record_.get("members") or [record_.get("app_id")])}
    return places


def runtime_file(name):
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return Path(runtime) / name if runtime else None


def asleep():
    """Seconds this boot has spent suspended: the boot clock runs on in suspend, the monotonic clock does not."""
    if not hasattr(time, "CLOCK_BOOTTIME"):  # not Linux
        return 0.0
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def lock_snapshot(state=None, places=None, slept=None):
    """At lock: which places are open, kept in the runtime folder for the unlock. ``slept``: the time asleep as the
    lock started (``asleep``), when the lock read it."""
    path = runtime_file("flow-trial-lock.json")
    if path is None:
        return
    try:
        places = places_now(state or state_dir()) if places is None else places
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"flow-trial-log: places at lock not read: {exc}", file=sys.stderr)
        path.unlink(missing_ok=True)
        return
    path.write_text(json.dumps({"open": [i for i, p in places.items() if p["open"]],
                                "asleep": asleep() if slept is None else slept}))


def unlock_check(state=None, places=None):
    """At unlock: the places open at lock that have no window now. ``resume`` when the machine slept meanwhile."""
    path = runtime_file("flow-trial-lock.json")
    try:
        before = json.loads(path.read_text()) if path else None
    except (OSError, ValueError):
        before = None
    if path:
        path.unlink(missing_ok=True)
    if not isinstance(before, dict) or not isinstance(before.get("open"), list):
        return None
    try:
        places = places_now(state or state_dir()) if places is None else places
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return record("places", moment="unlock", expected=len(before["open"]), error=str(exc)[:200])
    slept = asleep() - float(before.get("asleep") or 0) > 2.0
    expected = [i for i in before["open"] if i in places]  # a place unpinned meanwhile is no longer expected
    return record("places", moment="resume" if slept else "unlock", expected=len(expected),
                  lost=[places[i]["name"] for i in expected if not places[i]["open"]])


def saved_apps(path):
    """The apps of the saved session (session.json): what automatic recovery brings back."""
    try:
        data = group_store.rename_deep(json.loads(path.read_text()))
    except (OSError, ValueError):
        return set()
    return {w.get("app_id") for w in data.get("windows") or [] if isinstance(w, dict) and w.get("app_id")}


def boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return ""


def login_check(state, saved, answer, recovery_on, places=None, boot=None):
    """At a Niri instance's first shell start, once automatic recovery has run: the pinned places whose apps were all
    in the saved session are expected; those without a window now are lost. ``restart`` when the machine booted since
    the last login, else ``log out``."""
    marker = state / "trial" / "last-login"
    boot = boot_id() if boot is None else boot
    try:
        last = marker.read_text().strip()
    except OSError:
        last = None
    try:
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if enabled():
            marker.write_text(boot)
    except OSError:
        pass
    moment = "login" if last is None else ("log out" if last == boot else "restart")
    note = None if recovery_on else "recovery off"
    if isinstance(answer, dict) and answer.get("error"):
        note = "recovery paused"
    elif isinstance(answer, dict) and answer.get("set_aside"):
        note = "session set aside"
    try:
        places = places_now(state) if places is None else places
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return record("places", moment=moment, error=str(exc)[:200], note=note)
    expected = [p for p in places.values() if p["apps"] and set(p["apps"]) <= saved]
    return record("places", moment=moment, expected=len(expected), lost=[p["name"] for p in expected if not p["open"]],
                  note=note)


# Rearrangements ----------------------------------------------------------------------------------------------------

def flow_acted(t=None):
    """Mark that Flow sent Niri an action now (spaces.command): its layout changes are Flow's, not the user's."""
    path = runtime_file("flow-layout-acted")
    if path is not None and enabled():
        try:
            path.touch()
        except OSError:
            pass


def flow_acted_recently(now=None):
    path = runtime_file("flow-layout-acted")
    try:
        return path is not None and (time.time() if now is None else now) - path.stat().st_mtime < FLOW_GRACE
    except OSError:
        return False


def _column(window):
    pos = (window.get("layout") or {}).get("pos_in_scrolling_layout")
    return pos[0] if isinstance(pos, list) and pos else None


def _size(window):
    return (window.get("layout") or {}).get("tile_size")


class Rearrangements:
    """What counts as a rearrangement, from Niri's events as the controller reads them. A change counts when:

    - it is to a window of a place (``place_windows``): a pinned place's or a Group member's;
    - it is a new size (``tile_size``), a move to another workspace, or a move to another column of the window that
      has focus (Niri moves the focused column; the neighbour it swaps with is not counted on its own);
    - in one event, sizes changed in one column only (a display's mode, scale or connection resizes every column);
    - no window opened or closed in the SETTLE s before or after it (Niri's reflow then: Niri may tell the windows that
      moved before the window that closed), so a change is judged only SETTLE s after it (``due``);
    - Flow did not make it: no Flow action, settle, landing or recovery held Flow's locks, and Flow sent Niri no action
      in the FLOW_GRACE s before it.

    Changes that count GAP s or less apart are one rearrangement, whichever places they touch: one drag, a key
    pressed several times, or a Group's member and its neighbour put back together. A resize with Flow's keys of a
    place's window is recorded by flow-spaces, and merged with these the same way when the day is counted.

    Not seen: a window floated, fullscreened or maximized by its app counts if its size changes as a hand resize would;
    so does a display's change on a workspace with one column, as nothing tells it from a hand resize; a change within
    FLOW_GRACE of a Flow action is Flow's even if the user made it."""

    def __init__(self):
        self.places = {}
        self.last = float("-inf")  # the last change that counted
        self.opened = float("-inf")  # the last window opened or closed
        self.pending = []  # (time, place names) of changes that count unless a window opens or closes soon after

    def state(self, state, name=None):
        self.places = place_windows(state, name)

    def opened_or_closed(self, now):
        self.opened = now
        self.pending = [(t, names) for t, names in self.pending if now - t >= SETTLE]

    def changes(self, changes, now, flow_made):
        """``changes``: (before, after) Niri window records of one event. ``flow_made()``: whether Flow made it (asked
        only when a change would count). A change that counts waits SETTLE s in ``pending``."""
        hand = []
        sized_columns = set()
        for before, after in changes:
            if not isinstance(before, dict) or not isinstance(after, dict):
                continue
            if _size(before) and _size(after) and _size(before) != _size(after):
                sized_columns.add((after.get("workspace_id"), _column(after)))
                kind = "size"
            elif before.get("workspace_id") != after.get("workspace_id") and after.get("workspace_id") is not None:
                kind = "workspace"
            elif _column(before) != _column(after) and _column(before) is not None and after.get("is_focused"):
                kind = "column"
            else:
                continue
            if after.get("id") in self.places:
                hand.append((after["id"], kind))
        if not hand or len(sized_columns) > 1 or now - self.opened < SETTLE or flow_made():
            return
        self.pending.append((now, sorted({self.places[i] for i, _ in hand})))

    def next_due(self):
        return self.pending[0][0] + SETTLE if self.pending else None

    def due(self, now):
        """The changes SETTLE s old with no window opened or closed since: for each that begins a rearrangement (more
        than GAP s after the last that counted), its places' names."""
        begun = []
        while self.pending and now - self.pending[0][0] >= SETTLE:
            t, names = self.pending.pop(0)
            if t - self.last > GAP:
                begun.append(names)
            self.last = t
        return begun


def rearranged_places(events):
    """The place of each rearrangement in a day's events: ``rearranged`` events GAP s or less apart are one, named by
    its first."""
    found = sorted((e["t"], e.get("place") or "a place") for e in events if e["kind"] == "rearranged")
    return [place for i, (t, place) in enumerate(found) if i == 0 or t - found[i - 1][0] > GAP]


def count_rearrangements(events):
    return len(rearranged_places(events))


def tally(names):
    """``["Draw", "Notes", "Draw"]`` as ``["Draw (2)", "Notes"]``: each once, in the order first seen."""
    counts = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    return [f"{name} ({n})" if n > 1 else name for name, n in counts.items()]


# Crashes -----------------------------------------------------------------------------------------------------------

SIGNALS = {"1": "SIGHUP", "2": "SIGINT", "3": "SIGQUIT", "4": "SIGILL", "5": "SIGTRAP", "6": "SIGABRT", "7": "SIGBUS",
           "8": "SIGFPE", "9": "SIGKILL", "11": "SIGSEGV", "13": "SIGPIPE", "15": "SIGTERM"}


def how_unit_ended(result, code, status):
    """systemd's $SERVICE_RESULT, $EXIT_CODE and $EXIT_STATUS, in a few words."""
    status = status or ""
    signal_ = status if status.startswith("SIG") else (f"SIG{status}" if status.isalpha() else SIGNALS.get(status, status))
    if result == "core-dump" or code == "dumped":
        return f"{signal_}, core dumped"
    if result == "signal" or code == "killed":
        return f"killed by {signal_}"
    if result == "exit-code" or code == "exited":
        return f"exit status {status}"
    return result or "failed"


def unit_stopped(unit, env=None):
    """A unit's ExecStopPost: a failure is recorded (a clean stop, at a log out or a switch, is not)."""
    env = os.environ if env is None else env
    result = env.get("SERVICE_RESULT", "")
    if result in ("", "success"):
        return None
    return record("unit-failed", unit=unit, result=result, code=env.get("EXIT_CODE"), status=env.get("EXIT_STATUS"))


def session_start(state=None):
    """niri.service started: the build, and a session before it that never ended."""
    marker = (state or state_dir()) / "trial" / "session-open"
    try:
        open_ = json.loads(marker.read_text())
    except (OSError, ValueError):
        open_ = None
    if isinstance(open_, dict):
        # The lost session's crash goes on the day it was last seen: its last event, as late as anything shows.
        since = open_.get("t")
        last = since if isinstance(since, (int, float)) else None
        if last is not None:
            for day in days():
                if day >= day_of(since):
                    last = max([last] + [e["t"] for e in read_day(day)])
        record("session-lost", t=last, since=since)
    event = record("session-start", **build())
    if enabled():
        try:
            marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            marker.write_text(json.dumps({"t": event["t"], "boot": boot_id()}))
        except OSError:
            pass
    return event


def session_end(state=None, env=None):
    env = os.environ if env is None else env
    ((state or state_dir()) / "trial" / "session-open").unlink(missing_ok=True)
    return record("session-end", result=env.get("SERVICE_RESULT") or "success", code=env.get("EXIT_CODE"),
                  status=env.get("EXIT_STATUS"))


def find_core_dump(pid, since, journal=None):
    """The signal of a core dump of ``pid`` in the user's journal since ``since`` (seconds), or None."""
    if journal is None:
        def journal():
            done = subprocess.run(["journalctl", "--user", "--no-pager", "-o", "json", f"MESSAGE_ID={COREDUMP_MESSAGE}",
                                   f"COREDUMP_PID={pid}", f"--since=@{int(since)}"],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
            return done.stdout
    for line in journal().splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if str(entry.get("COREDUMP_PID")) == str(pid):
            return entry.get("COREDUMP_SIGNAL_NAME") or SIGNALS.get(str(entry.get("COREDUMP_SIGNAL")), "a signal")
    return None


def app_closed(pid, app, place, closed, pin=None, wait=CORE_WAIT, journal=None, sleep=time.sleep, clock=time.time):
    """A window of ``app`` (its process ``pid``) closed at ``closed``: if the process dumped core, it crashed. The
    journal is asked again, less and less often, for up to ``wait`` s: systemd-coredump writes its entry once the core
    is written, which for a large process takes seconds. ``place`` and ``pin``: the place the window was in and its
    pinned place's id, when it was in one; a window in no place has none, even if its app is pinned elsewhere."""
    deadline, pause = clock() + wait, 0.5
    while True:
        try:
            signal_ = find_core_dump(pid, closed - 60, journal)
        except (OSError, subprocess.SubprocessError):
            signal_ = None
        if signal_:
            return record("app-crash", t=closed, app=app, pid=pid, signal=signal_, place=place, pin=pin)
        if clock() >= deadline:
            return None
        pause = min(pause * 2, 8.0, max(deadline - clock(), 0.1))
        sleep(pause)


# The day's line ----------------------------------------------------------------------------------------------------

def _text(value):
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def crashes(events, following=(), name=None):
    """The crashes of a day's events, each in a few words, in the order their lines were written (an app crash's once
    its core dump is found). ``following``: the events after the day's (the
    next day's), where a crash's place or shell may come back after midnight."""
    out = []
    events, following = list(events), list(following)
    # A shell that failed as its session ended, not started again between the two, went with it (it loses its
    # compositor first): the session's crash, if the session's end failed, and no crash if it ended cleanly.
    session_ends = [e["t"] for e in events + following if e["kind"] == "session-end"]
    starts = [(e["t"], e.get("unit")) for e in events + following if e["kind"] == "unit-start"]
    crashed, latest = [], {}  # each crash: (its first event, its slot in out, its places as (place, pin), in order)
    for i, event in enumerate(events):
        kind, later = event["kind"], events[i + 1:] + following
        if kind == "session-end" and event.get("result") not in (None, "success"):
            out.append(f"session (Niri {how_unit_ended(event.get('result'), event.get('code'), event.get('status'))})")
        elif kind == "session-lost":
            out.append("session (ended without stopping: power lost, a freeze or a forced power-off)")
        elif kind == "unit-failed":
            if any(abs(event["t"] - t) <= SAME_CRASH and not any(
                    unit == event.get("unit") and min(t, event["t"]) < at < max(t, event["t"]) for at, unit in starts)
                   for t in session_ends):
                continue  # the shell ended with the session
            unit = "shell" if event.get("unit") == "flow-shell" else event.get("unit") or "a unit"
            back = next((e["t"] for e in later if e["kind"] == "unit-start" and e.get("unit") == event.get("unit")
                         and 0 <= e["t"] - event["t"] <= SHELL_BACK), None)
            how = how_unit_ended(event.get("result"), event.get("code"), event.get("status"))
            out.append(f"{unit} ({how}; " + (f"back in {round(back - event['t'])} s)" if back is not None else "not back)"))
        elif kind == "controller-exit":
            back = next((e["t"] for e in later if e["kind"] == "controller-start"
                         and 0 <= e["t"] - event["t"] <= SHELL_BACK), None)
            out.append(f"controller ({event.get('how') or 'failed'}; "
                       + (f"back in {round(back - event['t'])} s)" if back is not None else "not back)"))
        elif kind == "app-crash":
            # One crash, many events: each place its process had windows in has its own, and its windows' checkers
            # (or one systemd-oomd kill, recorded at one time) each record it.
            key = (event["pid"], event.get("signal")) if event.get("pid") is not None else \
                (None, event.get("app"), event.get("signal"), event["t"])
            first = latest.get(key)
            if first is not None and abs(event["t"] - first[0]["t"]) <= SAME_CRASH:  # not a reused process ID
                if (event.get("place"), event.get("pin")) not in first[2]:
                    first[2].append((event.get("place"), event.get("pin")))
                continue
            latest[key] = (event, len(out), [(event.get("place"), event.get("pin"))])
            crashed.append(latest[key])
            out.append(None)  # filled in below, once every place of the crash is known
    everything = events + following
    for event, index, places in crashed:
        where = ""
        for place, pin in places:
            if not place:
                continue
            where += f"; place {place}"
            if pin:
                # Back: the pinned place had as many of this app's windows again, at any time after the crash. Its
                # line may be written before the crash's: the crash's is written once the core dump is found.
                back = any(e["kind"] == "place-back" and e.get("pin") == pin and e.get("app") == event.get("app")
                           and e["t"] >= event["t"] for e in everything)
                where += " back" if back else " not back"
        out[index] = (f"{app_label(event['app'], name) if event.get('app') else 'an app'} "
                      f"({event.get('signal') or 'crashed'}{where})")
    return out


def lost_places(events):
    out = []
    for event in events:
        if event["kind"] == "places":
            note = f", {event['note']}" if event.get("note") else ""
            out.extend(f"{name} (after {event.get('moment')}{note})" for name in event.get("lost") or [])
    return out


def edits(events):
    """The fields ``add`` set, the latest of each."""
    result = {}
    for event in events:
        if event["kind"] == "edit":
            result.update({k: v for k, v in event.items() if k not in ("t", "kind")})
    return result


def cell(count, details, corrected=None):
    listed = f"{count}: " + ", ".join(details) if details else str(count)
    if corrected is None or corrected == count:
        return _text(listed)
    return _text(f"{corrected} (recorded {listed})")


def summary(day, events, following=(), current_build=None):
    """The day's fields. ``following``: the next day's events, where a crash's place may come back after midnight."""
    fixed = edits(events)
    builds = []
    for event in events:
        if event["kind"] == "session-start":
            text = describe_build(event)
            if text not in builds:
                builds.append(text)
    if not builds and current_build:
        builds.append(describe_build(current_build))
    crash_list = crashes(events, following)
    lost = lost_places(events)
    rearranged = rearranged_places(events)
    missed = fixed.get("missed", "")
    comfort = fixed.get("comfort", "")
    return {"date": day, "system": SYSTEM, "build": "; ".join(builds),
            "rearrangements": cell(len(rearranged), tally(rearranged), fixed.get("rearrangements")),
            "lost": cell(len(lost), lost, fixed.get("lost")),
            "crashes": cell(len(crash_list), crash_list, fixed.get("crashes")),
            "missed": _text(missed), "comfort": _text(comfort)}


def row(fields):
    return ("| " + " | ".join(fields[k] for k in ("date", "system", "build", "rearrangements", "lost", "crashes",
                                                   "missed", "comfort")) + " |")


def day_line(day, folder=None, current_build=None):
    following = read_day((datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat(), folder)
    return row(summary(day, read_day(day, folder), following, current_build))


def export(target, folder=None, current_build=None, today=None):
    """Write ``target``/log.md: the header, then a row per day the log has, with the rows already in the file kept:
    the other systems', and Floe's for days this log doesn't have (written on another machine, or deleted here). The
    path written."""
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    path = target / "log.md"
    kept, recorded = [], set(days(folder))
    try:
        for line in path.read_text().splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("| ") and len(cells) >= 2 and re.fullmatch(r"\d{4}-\d\d-\d\d", cells[0]) \
                    and (cells[1] != SYSTEM or cells[0] not in recorded):
                kept.append((cells[0], cells[1], line))
    except OSError:
        pass
    rows = [(d, SYSTEM, day_line(d, folder, current_build if d == today else None)) for d in sorted(recorded)]
    body = "".join(line + "\n" for _, _, line in sorted(kept + rows))
    path.write_text("# The daily log\n\nADR-0020, *3. The daily log*: one line per day per system. Floe's counts are "
                    "recorded by Floe (`flow-trial-log`); Missed and Comfort are the user's.\n\n" + HEADER + body)
    return path


# Command line ------------------------------------------------------------------------------------------------------

def _date(text):
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        import argparse
        raise argparse.ArgumentTypeError("is YYYY-MM-DD") from None


def main(argv=None):
    import argparse  # here, not at the top: flow-spaces imports this module on every run
    parser = argparse.ArgumentParser(prog="flow-trial-log", description="ADR-0020's daily log, as Floe records it.")
    commands = parser.add_subparsers(dest="command", required=True)
    today = commands.add_parser("today", help="print the day's line")
    today.add_argument("--date", type=_date)
    add = commands.add_parser("add", help="fill in Missed and Comfort, or correct a count")
    add.add_argument("--date", type=_date)
    add.add_argument("--missed")
    add.add_argument("--comfort", type=int, choices=range(1, 6))
    for name, what in (("rearrangements", "the rearrangements"), ("lost", "the lost places"),
                       ("crashes", "the crashes (Floe sees no crash that left no core dump, as a browser's own crash "
                                   "reporter may)")):
        add.add_argument(f"--{name}", type=int, metavar="N", help=f"{what}, if the count is wrong")
    out = commands.add_parser("export", help="write DIR/log.md")
    out.add_argument("directory")
    # What Floe's parts run.
    for name in ("session-start", "session-end", "unlock", "controller-start"):
        commands.add_parser(name)
    commands.add_parser("lock").add_argument("--asleep", type=float)
    for name in ("unit-start", "unit-stop"):
        commands.add_parser(name).add_argument("unit")
    exited = commands.add_parser("controller-exit")
    exited.add_argument("code")
    exited.add_argument("status", nargs="?", default="0")
    closed = commands.add_parser("app-closed")
    closed.add_argument("--pid", type=int, required=True)
    closed.add_argument("--app", required=True)
    closed.add_argument("--place")
    closed.add_argument("--pin")
    closed.add_argument("--at", type=float, required=True)
    args = parser.parse_args(argv)
    now_day = datetime.date.today().isoformat()
    if args.command == "today":
        day = args.date or now_day
        print(day_line(day, current_build=build() if day == now_day else None))
    elif args.command == "add":
        if args.missed is not None and not re.match(r"(?i)\s*(yes|no)\b", args.missed):
            parser.error('--missed starts with "yes" or "no", e.g. --missed "yes: a dock that kept the layout"')
        fields = {k: getattr(args, k) for k in ("missed", "comfort", "rearrangements", "lost", "crashes")}
        if all(v is None for v in fields.values()):
            parser.error("give --missed, --comfort or a corrected count")
        day = args.date or now_day
        t = datetime.datetime.fromisoformat(day + "T12:00").timestamp()
        record("edit", t=t, force=True, **{k: (v.strip() if isinstance(v, str) else v) for k, v in fields.items()})
        print(day_line(day, current_build=build() if day == now_day else None))
    elif args.command == "export":
        print(export(args.directory, current_build=build(), today=now_day))
    elif args.command == "session-start":
        session_start()
    elif args.command == "session-end":
        session_end()
    elif args.command == "unit-start":
        record("unit-start", unit=args.unit)
    elif args.command == "unit-stop":
        unit_stopped(args.unit)
    elif args.command == "controller-start":
        record("controller-start")
    elif args.command == "controller-exit":
        how = f"exit status {args.code}" if args.status in ("0", "") else "crashed"
        record("controller-exit", how=how)
    elif args.command == "lock":
        lock_snapshot(slept=args.asleep)
    elif args.command == "unlock":
        unlock_check()
    elif args.command == "app-closed":
        app_closed(args.pid, args.app, args.place, args.at, args.pin)
    return 0


if __name__ == "__main__":
    sys.exit(main())
