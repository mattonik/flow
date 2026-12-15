#!/usr/bin/env python3
"""Explicit, best-effort recovery of one Flow workspace."""
import contextlib
import json
import os
import re
import fcntl
import hashlib
from collections import Counter
from pathlib import Path
import subprocess
import sys
import time
import uuid
import spaces
import groups as group_store
import pin_store
import orphan_io
import trial_log
from launching import app_command


def state_path():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow" / "session.json"


class Notice(str):
    """A line of recovery's result that is no failure: every saved window came back, and this says what else is
    there: a window the app opened that was not saved."""


# Not a notice: automatic recovery confirms the saved order (2026-11-22), so one it cannot confirm pauses saving
# rather than let the next save replace it.
PINNED_ORDER = "Pinned spaces keep their positions; session order needs manual recovery"


def pins_unchanged_or_rebound(before, after, session, windows, workspace=None, groups=()):
    if len(before) != len(after):
        return False
    for old, new in zip(before, after):
        if old == new:
            continue
        if old.get("display") is None and new.get("display") is not None:
            # Assigning an unassigned pin to its display is not a user change.
            old = {**old, "display": new["display"]}
            if old == new:
                continue
        bindings = ("session", "window_id", "window_ids", "last_focused_app")
        if old.get("session") != session and new.get("session") == session:
            # A pin from an earlier Niri session bound now: Flow's own work, not the user's. The controller binds it
            # to its app's one window while recovery opens more of them; recovery binds it to the window its
            # record names at the end. Only the binding may differ, and only to open windows of its own apps.
            if {k: v for k, v in old.items() if k not in bindings} != {k: v for k, v in new.items() if k not in bindings}:
                return False
            by_id = {w.get("id"): w for w in windows}
            if "members" in old:  # a Group pin: one open window of each member, in member order
                ids = new.get("window_ids") or []
                if ([by_id[i].get("app_id") if i in by_id else None for i in ids] != old["members"]
                        or new.get("window_id") not in ids):
                    return False
            elif not (new.get("window_id") in by_id and by_id[new["window_id"]].get("app_id") == old.get("app_id")):
                return False
            continue
        if "members" in old:
            excluded = bindings
            if ({k: v for k, v in old.items() if k not in excluded} != {k: v for k, v in new.items() if k not in excluded}
                    or not workspace or new.get("session") != session):
                return False
            candidate = {"group_id": old.get("group_id"), "members": old["members"], "session": None}
            pair = spaces.group_windows(candidate, workspace, windows, session, groups)
            if not pair or new.get("window_ids") != [w["id"] for w in pair] or new.get("window_id") not in new["window_ids"]:
                return False
            if any(old.get(k) != new.get(k) for k in ("window_id", "window_ids")):
                return False
            if old.get("last_focused_app") != new.get("last_focused_app"):
                active = next((w for w in pair if w["id"] == workspace.get("active_window_id")), None)
                if not active or new.get("last_focused_app") != active.get("app_id"):
                    return False
            continue
        return False  # an app pin's binding changed within this Niri session, or was dropped
    return True


def groups_unchanged_or_focused(before, after, workspace, windows):
    if len(before) != len(after):
        return False
    # Focus tracking and window bindings change with ordinary navigation; anything else is a real edit.
    volatile = ("last_focused_app", "bound")
    for old, new in zip(before, after):
        if old == new:
            continue
        if {k: v for k, v in old.items() if k not in volatile} != {k: v for k, v in new.items() if k not in volatile}:
            return False
        if old.get("last_focused_app") == new.get("last_focused_app"):
            continue
        active = next((w for w in windows if w.get("id") == workspace.get("active_window_id")), None)
        if not active or new.get("last_focused_app") not in old.get("members", []) or active.get("app_id") != new.get("last_focused_app"):
            return False
    return True


def saved_order_matches(entries, restored, workspace, windows):
    """Whether every saved window is back in its saved column and row.

    Windows that are not in the saved session, such as apps opened at login, are spaces of their own: a column
    holding only such windows is left out, and the saved windows' columns count without it. A column that mixes
    them with saved windows is not the saved one."""
    current = [w for w in windows if w.get("workspace_id") == workspace["id"] and not w.get("is_floating")]
    saved_ids = {w["id"] for _, w in restored}
    if len(restored) != len(entries) or not saved_ids <= {w["id"] for w in current}:
        return False
    placed = [w for w in current if w.get("layout", {}).get("pos_in_scrolling_layout")]
    if len(placed) != len(current):
        return False  # a tiled window without a place: nothing can be confirmed
    kept = sorted({w["layout"]["pos_in_scrolling_layout"][0] for w in placed if w["id"] in saved_ids})
    if any(w["id"] not in saved_ids and w["layout"]["pos_in_scrolling_layout"][0] in kept for w in placed):
        return False
    renumbered = {column: index for index, column in enumerate(kept, 1)}
    rows = Counter()
    for entry, saved_window in restored:
        column = entry.get("column")
        if not isinstance(column, int) or isinstance(column, bool) or column < 1:
            return False
        rows[column] += 1
        live = next((w for w in placed if w["id"] == saved_window["id"]), None)
        if not live:
            return False
        live_column, live_row = live["layout"]["pos_in_scrolling_layout"]
        if [renumbered[live_column], live_row] != [column, rows[column]]:
            return False
    return True


def order_after_pins(entries, restored, workspace, windows, pins, socket, groups=()):
    """Whether the live row is the saved one, or will be once the next refresh puts pinned spaces first.

    The refresh moves pinned spaces to the front, in pin order, whenever it runs: before recovery looks, or after.
    So both rows are compared as it leaves them. Pins in another order than the saved session (reordered since the
    last save) then keep their new order, and the other windows follow them in their saved order."""
    if saved_order_matches(entries, restored, workspace, windows):
        return True
    rows, saved = Counter(), []
    for entry, window in restored:
        column = entry.get("column")
        if not isinstance(column, int) or isinstance(column, bool) or column < 1:
            return False
        rows[column] += 1
        saved.append({**window, "workspace_id": workspace["id"], "is_floating": False,
                      "layout": {**window.get("layout", {}), "pos_in_scrolling_layout": [column, rows[column]]}})
    columns = {w["id"]: w["layout"]["pos_in_scrolling_layout"][0]
               for w in spaces.pin_ordered(workspace, saved, pins, socket, groups)}
    moved = [({**entry, "column": columns[window["id"]]}, window) for entry, window in restored]
    return saved_order_matches([entry for entry, _ in moved], moved, workspace,
                               spaces.pin_ordered(workspace, windows, pins, socket, groups))


@contextlib.contextmanager
def flow_locks(state, wait=True):
    """Flow's locks, as every action takes them: session.lock, then spaces.lock. Without ``wait``, a held
    session.lock raises BlockingIOError (every holder of spaces.lock holds session.lock first)."""
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / "session.lock").open("a") as session, (state / "spaces.lock").open("a") as held:
        fcntl.flock(session, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        fcntl.flock(held, fcntl.LOCK_EX)
        yield


class Refused(ValueError):
    """The automatic save will not save what is there: windows it could not recover, a Group mid-change, or a
    Niri it could not read (no focused workspace while displays come and go, no answer)."""


def save_locked(path, checked=False, if_changed=False, reading=None):
    """Save session, under Flow's locks, which the caller holds. ``checked``: the automatic save, which refuses
    rather than save windows it could not recover, and writes only a changed snapshot (``if_changed``).
    ``reading``: Niri's focused workspace and windows, read under the same locks."""
    registered = group_store.load(path.parent)
    pins = pin_store.read(path.parent / "spaces.json")[0]
    pinned_apps(pins)
    workspace, windows = reading or spaces.snapshot()
    try:
        display = focused_display(workspace, path.parent)[0]
    except (ValueError, OSError) as exc:
        if checked:
            raise Refused(str(exc)) from exc
        raise
    dirs = spaces.data_dirs()
    if checked:
        entries = [{"app_id": w.get("app_id"), "column": (w.get("layout", {}).get("pos_in_scrolling_layout") or [None])[0]}
                   for w in windows if w.get("workspace_id") == workspace["id"] and not w.get("is_floating")]
        warnings = recovery_warnings(entries, dirs)
        if not entries or warnings:
            raise Refused("Automatic saving paused until the session can be saved; the saved session was preserved. "
                          + "; ".join(warnings))
    before = path.read_bytes() if path.exists() else None
    try:
        count = save(path, workspace, windows, spaces.session_id(), pins, registered, display, if_changed=if_changed)
    except ValueError as exc:  # save()'s refusals: a Group mid-change, pins to check
        if checked:
            raise Refused(str(exc)) from exc
        raise
    if checked and not current_mark(path).exists():  # saving runs: what is open stays saved (CURRENT_BESIDE)
        mark_current(path)
    warnings = recovery_warnings(json.loads(path.read_text(encoding="utf-8"))["windows"], dirs)
    return {"message": f"Saved {count} open windows. Save documents in each app before restarting: Flow reopens "
                       "the windows, and what is in them comes back only where the app reopens it itself." +
            (" " + "; ".join(warnings) if warnings else ""), "written": path.read_bytes() != before}


PAUSED = "Automatic saving is paused; review and save the session."
# Where automatic recovery puts a saved session it does not reopen, so a save cannot replace it unseen: one file
# each time, named by when, so a second set-aside never replaces the first.
SET_ASIDE = "session-before-automatic-recovery-{}.json"
# Beside a set-aside file once Reopen it tried to open anything from it, with how it went: a second reopen would
# open those apps twice, and the shell that knew it may have restarted since. Its first line is the state:
# ``started`` (written before the first launch: a reopen that never finished, or whose last word could not be
# written), ``complete``, ``partial`` or ``stopped``; the second says how, for the user.
REOPENED = ".reopened"
# Beside a set-aside file the user dismissed in Settings: no longer shown there, and kept (Flow never removes one).
DISMISSED = ".dismissed"
# Beside session.json while automatic saving keeps it what is open: an automatic save puts it there, as does the
# Save session that resumes saving (auto-ready), and every pause removes it, since from then on session.json is the
# session from before the pause, and the pause itself lasts only as long as its Niri instance (the marker is in
# XDG_RUNTIME_DIR). A pause only removes, so a full disk (the save that failed) does not keep it; a folder where
# nothing can be removed (read-only after a disk error) does, and the next login reopens as before. A later login
# sets aside a session.json without it, however old, rather than reopen it.
CURRENT_BESIDE = ".current"


class Recorded(ValueError):
    """A set-aside file another reopen has recorded (``"recorded": true`` in the answer): Settings stops offering
    Reopen it, which can only be refused now."""


def write_record(record, state, how="", first=False):
    """Write a set-aside file's reopen record; False if it could not be written (a full disk, say). Written as
    Flow's state files are (state_files): a write that fails leaves the record as it was, never empty, and one that
    finished survives a power cut. The ``first`` (``started``) is put there only if no record is: another reopen
    that got there first raises FileExistsError."""
    import state_files
    try:
        state_files.replace_durably(record, f"{state}\n{how}\n".encode(), pause="session.reopened", exclusive=first)
        return True
    except FileExistsError:
        raise
    except OSError as exc:
        print(f"flow-recovery: could not record the reopen in {record}: {exc}", file=sys.stderr)
        return False


def read_record(record):
    """A reopen record's state and how it went. A one-line record from before the state line was written
    (dd8a386) is read from its sentence."""
    lines = record.read_text(encoding="utf-8").strip().splitlines()
    if len(lines) != 1:
        return (lines[0], "\n".join(lines[1:])) if lines else ("started", "")
    line = lines[0]
    if re.fullmatch(r"reopened (\d+) of \1 windows", line):
        return "complete", line
    if line.startswith("reopened "):
        return "partial", line
    return ("stopped" if line.startswith("stopped: ") else "started"), line


def current_mark(path):
    return path.with_name(path.name + CURRENT_BESIDE)


def mark_current(path):
    """Automatic saving runs, from session.json (CURRENT_BESIDE): after an automatic save, a Save session that resumes
    saving, or a login's recovery that reopened it all. One that cannot be written leaves the next login to set the
    session aside, the safe way."""
    import state_files
    try:
        state_files.replace_durably(current_mark(path), b"")
    except OSError as exc:
        print(f"flow-recovery: could not mark {path} as what is open: {exc}", file=sys.stderr)


def not_current(path):
    """session.json is no longer what is open: a pause, or an error the shell pauses on. Removed durably, so a power
    cut does not bring the mark back; an error is told, and the pause still comes."""
    import state_files
    try:
        state_files.remove_durably(current_mark(path))
    except OSError as exc:
        print(f"flow-recovery: could not unmark {path} as what is open: {exc}", file=sys.stderr)


def stale_after_pause(path):
    """Whether session.json has no mark: saving stopped after it was written."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False  # unreadable: the restore says what is wrong
    return isinstance(data, dict) and not current_mark(path).exists()


def pause_marker(marker, path, reason="", lifts=False):
    """Pause automatic saving for this session, with why: a shell started again later says it again. session.json
    (``path``) is no longer what is open (not_current), so a later login does not reopen it. ``lifts``: automatic
    saving's own pause (``paused``), which its next clean save lifts; any other (``blocked``) waits for Save session."""
    not_current(path)
    marker.write_text(("paused" if lifts else "blocked") + ("\n" + reason if reason else ""))


def set_aside(path):
    """Move a saved session recovery will not reopen out of the automatic save's way; where it went, or ""."""
    if not path.exists():
        return ""
    stamp, n = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), 0  # UTC, so the names sort by when
    while (aside := path.with_name(SET_ASIDE.format(f"{stamp}-{n:02d}"))).exists():
        n += 1
    path.replace(aside)
    return str(aside)


def set_aside_file(path, name):
    """The set-aside file ``name`` beside ``path``: one automatic recovery set aside there, not a link."""
    given = Path(name)
    source = path.with_name(given.name)
    prefix, suffix = SET_ASIDE.split("{}")
    beside = given.parent == Path() or given.parent.resolve() == path.parent.resolve()
    if not beside or source.is_symlink() or not (source.name.startswith(prefix) and source.name.endswith(suffix)):
        raise ValueError(f"Name a saved session that automatic recovery set aside in {path.parent}")
    return source


def reopen_refusal(source):
    """The state of a set-aside file's reopen record and why a reopen is refused now; ("", "") with no record."""
    record = source.with_name(source.name + REOPENED)
    if not record.exists():
        return "", ""
    state, how = read_record(record)
    again = f". To try again anyway, remove {record}"
    if state == "complete":
        return state, f"{source.name} was reopened already ({how}){again}"
    if state in ("partial", "stopped"):
        return state, (f"{source.name} was reopened already ({how}); open the rest yourself, as reopening it "
                       f"again would open the others twice{again}")
    return state, (f"{source.name} may be open in part: a reopen of it started and did not say how it "
                   f"ended; check your workspaces before opening the rest{again}")


def set_aside_source(path, name):
    """The set-aside file ``name`` beside ``path`` for Restore to read, so reopening it never goes through
    session.json, which the next automatic save replaces."""
    source = set_aside_file(path, name)
    if refusal := reopen_refusal(source)[1]:
        raise Recorded(refusal)
    return source


def kept_aside(path, first=""):
    """The set-aside saved session Settings shows, after a shell restart too: ``first`` (set aside just now), else
    the newest beside ``path`` that still needs the user, neither dismissed (DISMISSED) nor reopened in full. As
    ``{"file", "left"}``, ``left`` being why Reopen it is refused, from its record ("": no record, offered); None
    when there is none. An older one comes next once the newest is reopened in full: each is a session the user may
    want back. A dismissed one ends the look, as Dismiss stops showing it and every older one (a pause still on at
    each logout sets one aside at each login). A link is skipped, as Restore refuses one."""
    prefix, suffix = SET_ASIDE.split("{}")
    for source in [Path(first)] * bool(first) + sorted(path.parent.glob(prefix + "*" + suffix), reverse=True):
        if source.is_symlink() or not source.is_file():
            continue
        if source.with_name(source.name + DISMISSED).exists():
            return None
        try:
            state, refusal = reopen_refusal(source)
        except (OSError, ValueError) as exc:  # unreadable: shown, as Restore would refuse it
            state, refusal = "", f"Could not read {source.name}{REOPENED}: {exc}"
        if state != "complete":
            return {"file": str(source), "left": refusal + "." if refusal else ""}
    return None


def dismiss(path, name):
    """Settings' Dismiss: stops showing a set-aside saved session and every older one (kept_aside). The files are
    kept, and ``flow-recovery restore`` still reopens them. One removed by hand meanwhile needs nothing written. Answers with the one Settings shows
    next (``"aside"``)."""
    source = set_aside_file(path, name)
    if not source.is_file():
        return {"message": f"{source.name} is no longer there.", **aside_answer(path)}
    source.with_name(source.name + DISMISSED).touch()
    return {"message": f"Settings no longer shows it; the saved session is kept as {source}.", **aside_answer(path)}


def aside_answer(path, first=""):
    """``{"aside": kept_aside(...)}`` for an answer, or nothing if the folder cannot be read: the answer it joins
    reports what was done (a start's marker and set-aside, a reopen), which a failed look for the line must not
    replace with an error. Without ``"aside"`` the shell keeps the line it has."""
    try:
        return {"aside": kept_aside(path, first)}
    except OSError as exc:
        print(f"flow-recovery: could not look for set-aside saved sessions in {path.parent}: {exc}", file=sys.stderr)
        return {}


def back_to(workspace, target):
    """Focus ``workspace`` again after a set-aside reopen that moved the user to ``target`` and opened nothing,
    if they are still there (not if they went elsewhere meanwhile)."""
    try:
        now = spaces.snapshot()[0]
        if workspace["id"] != target["id"] and now["id"] == target["id"]:
            spaces.command("action", "focus-workspace", workspace["idx"])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass


def set_aside_answer(message, path):
    """``message``, with the saved session set aside and where: ``set_aside`` for the shell's notice."""
    aside = set_aside(path)
    return {"message": message + (f" The saved session is kept as {aside}." if aside else ""),
            **({"set_aside": aside} if aside else {})}


# With no marker, open windows count as work under way only this long after Niri started. A login's first shell
# starts with Niri (flow-shell is wanted by niri.service) and asks within seconds, however slow the boot; an app
# started with the session may be open by then.
UNDER_WAY_AFTER = 600


def niri_age(proc=Path("/proc")):
    """Seconds since this Niri instance started, on the boot clock, which a wall-clock jump after login (no RTC,
    NTP, a VM resumed late) does not move: Niri's process start (its PID is in the socket's name,
    ``niri.<display>.<pid>.sock``) against the uptime. The socket's creation by the wall clock otherwise."""
    socket = os.environ.get("NIRI_SOCKET", "")
    pid = re.search(r"\.(\d+)\.sock$", socket)
    if pid:
        try:
            stat = (proc / pid.group(1) / "stat").read_text()
            if stat[stat.index("(") + 1:stat.rindex(")")].startswith("niri"):
                started = int(stat[stat.rindex(")") + 2:].split()[19]) / os.sysconf("SC_CLK_TCK")  # field 22
                return float((proc / "uptime").read_text().split()[0]) - started
        except (OSError, ValueError, IndexError):
            pass
    return time.time() - os.stat(socket).st_ctime


def under_way_long_enough():
    """Whether this Niri instance has run past UNDER_WAY_AFTER; an instance whose age cannot be read counts."""
    try:
        return niri_age() > UNDER_WAY_AFTER
    except OSError:
        return True


def work_under_way():
    """The apps of the windows open in this Niri instance, by app ID: work, once the instance has run a while with
    no marker (a rollback to an older generation and a switch forward, a shell that failed at login and was started
    later). Whether or not the saved session lists them: a user's work is mostly the apps it lists. Windows Niri
    gives no app ID come first, as "an app without an ID", so a shortened list still names them. None when Niri
    cannot be read: work may be open, and recovery reopens nothing into it."""
    try:
        _, windows = spaces.query("Workspaces", "Windows")
    except (OSError, ValueError, AttributeError):
        return None
    apps = sorted({w["app_id"] for w in windows if w.get("app_id")})
    return (["an app without an ID"] if any(not w.get("app_id") for w in windows) else []) + apps


def pins_for_login(path):
    """At a login whose saved session was set aside as out of date: session.json becomes the pinned spaces alone
    (pinned_session), so the login reopens them. Whether it did, and the pins it left out, each with why; None when it
    did not look at them. Not into work already open, as for a saved session; an error reading what is there reopens
    nothing, as before."""
    try:
        if under_way_long_enough() and work_under_way() != []:
            return None
        left = []
        with flow_locks(path.parent, True):  # pins, Groups and session.json read and written as one
            workspace, _ = spaces.snapshot()
            data = pinned_session(path.parent, focused_display(workspace, path.parent)[0], left=left)
            if data:
                write_snapshot(path, data)
            return bool(data), left
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"flow-recovery: the pinned spaces were not reopened: {exc}", file=sys.stderr)
        return None


def recovery_marker():
    """This Niri instance's recovery marker (``automatic``)."""
    return Path(os.environ["XDG_RUNTIME_DIR"]) / ("flow-recovery-" + hashlib.sha256(spaces.session_id().encode()).hexdigest())


def saving_stopped():
    """Whether automatic saving is stopped in this Niri instance (``paused``, ``blocked``, any state but ``ready``
    and ``off``, as ``automatic`` reads them): a Save session then leaves session.json unmarked, as the user may work
    on past it until saving resumes (auto-ready marks it). A marker that cannot be read counts as stopped."""
    try:
        return recovery_marker().read_text().partition("\n")[0] not in ("ready", "off")
    except (FileNotFoundError, KeyError):  # no marker (recovery never ran here): a Save session is the session
        return False
    except (OSError, ValueError):
        return True


def automatic(op, path, wait=True, pause=True):
    """An automatic-recovery step. Without ``wait``, recovery's or Flow's locks held elsewhere raise
    BlockingIOError (the resident controller saves this way, and tries again later). Without ``pause``, a save
    that refuses what is there says so (``"refused": true``) and leaves recovery ready: the controller tries
    once more before it pauses, as what it refused may not last (a second terminal for a quick command).

    The marker belongs to one Niri instance (``spaces.session_id``: boot, socket path, inode and creation). A
    shell writes it at its first start in that instance whatever the setting: ``auto-start`` (on), or
    ``auto-seen`` (off: ``off``). So ``auto-start`` reopens the saved session only at a Niri instance's first
    shell start, and a first start past UNDER_WAY_AFTER with windows open is work under way (below). A shell
    started again finds the marker: ``ready``, ``paused`` (automatic saving's own pause, which its next clean save
    lifts: ``"lifts": true``), ``blocked`` (any other pause, until Save session; with its reason: ``"paused": true``,
    the user was told when it came) or ``off`` (recovery switched on since, by hand: nothing is reopened into the
    windows already there). With no marker, windows open
    (``work_under_way``) in an instance past UNDER_WAY_AFTER on the boot clock mean it is under way: a rollback
    and back, or a shell that failed at login and was started later; nothing is reopened into them. A login's
    first shell asks within seconds of Niri's start, and an app started with the session may be open then. Whenever
    recovery does not reopen a saved session it sets it aside (SET_ASIDE), so the next automatic save does not
    replace it unseen, and says where (``"set_aside"``)."""
    marker = recovery_marker()
    with marker.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        state, _, reason = (marker.read_text() if marker.exists() else "").partition("\n")
        if op == "auto-pause":
            pause_marker(marker, path)
            return {"message": "Save session to start automatic recovery."}
        if op == "auto-ready":  # after a Save session: saving runs again, from what it saved
            marker.write_text("ready")
            if path.exists():
                mark_current(path)
            return {"message": "Automatic session recovery is ready."}
        if op == "auto-seen":
            if not state:
                marker.write_text("off")
            return {"message": "Automatic session recovery is off."}
        if op == "auto-start":
            # Each set-aside comes before "ready": killed between the two, a start finds no marker and does it again,
            # where "ready" first would let the next automatic save replace the session unseen.
            if state == "off":
                answer = set_aside_answer("Automatic session recovery is ready. It was switched on during this "
                                          "session, so nothing was reopened; it saves this session from now on.", path)
                marker.write_text("ready")
                return answer
            if state:
                return {"message": "Automatic session recovery is ready."} if state == "ready" else {
                    "error": reason or PAUSED, "paused": True, **({"lifts": True} if state == "paused" else {})}
            aside = {}
            if path.exists() and stale_after_pause(path):
                aside = set_aside_answer("Automatic session recovery is ready. Automatic saving stopped, or "
                                         "recovery did not finish, in an earlier session, so the saved session may "
                                         "be out of date; it was not reopened.", path)
                # The pinned spaces are the user's places whatever the saved session missed: they are reopened,
                # as a login with saving on reopens them.
                opened, left = pins_for_login(path) or (False, [])
                if not opened:  # nothing pinned, or nothing of it could open: said why, for Settings
                    marker.write_text("ready")
                    return {**aside, **({"notices": left} if left else {})}
                aside = {**aside, "pinned": True, **({"complete": False, "left": left} if left else {}),
                         "message": aside["message"].replace("it was not reopened.", "only the pinned spaces were reopened.")}
            else:
                open_apps = work_under_way() if path.exists() and under_way_long_enough() else []
                if open_apps is None:
                    answer = set_aside_answer("Automatic session recovery is ready. Niri's windows could not be read, "
                                              "so nothing was reopened into what may be open.", path)
                    marker.write_text("ready")
                    return answer
                if open_apps:
                    answer = set_aside_answer("Automatic session recovery is ready. Work was already open ("
                                              + ", ".join(open_apps[:3]) + (", …" if len(open_apps) > 3 else "")
                                              + "), so nothing was reopened into it.", path)
                    marker.write_text("ready")
                    return answer
            told = {k: v for k, v in aside.items() if k in ("set_aside", "pinned", "complete")}
            left = aside.get("left", [])  # pins a stale login's reopening left out, and why
            if told.get("pinned"):
                # Only the pins reopen, the saved session kept aside: a pause would protect nothing, killed or not.
                marker.write_text("ready")
            else:
                pause_marker(marker, path)  # until it is known how the restore went: killed or hung, it stays paused
            if path.exists():
                result = subprocess.run([sys.executable, __file__, "restore"], capture_output=True, text=True)
                try:
                    output = json.loads(result.stdout)
                except json.JSONDecodeError:
                    output = None
                message = (output or {}).get("message", "")
                complete = (output is not None and not result.returncode and message.startswith("Restored ")
                            and output.get("complete"))
                if not complete and told.get("pinned"):
                    # Only the pins were to reopen, from a session made of them: the saved session is kept aside, so
                    # a pause would protect nothing, and saving goes on from what is open.
                    marker.write_text("ready")
                    said = (output or {}).get("error") or message or "Automatic recovery failed"
                    return {"message": aside["message"], **told, "complete": False,
                            "notices": [f"Not every pinned space opened: {said}", *left]}
                if output is None:
                    pause_marker(marker, path, "Automatic recovery failed; the saved session was preserved.")
                    return {"error": "Automatic recovery failed; the saved session was preserved."}
                if not complete:
                    error = (output.get("error") or message or "Automatic recovery failed") + " " + PAUSED
                    pause_marker(marker, path, error)
                    return {"error": error}
                mark_current(path)  # every saved window is back: what is open again
                notes = [line for line in output.get("notices") or [] if isinstance(line, str)] + left
                if notes:  # nobody reads the restore's answer at a login: what it noted is the shell's to show
                    marker.write_text("ready")
                    return {"message": aside.get("message", "Automatic session recovery is ready."), "notices": notes, **told}
            marker.write_text("ready")
            return {"message": aside.get("message", "Automatic session recovery is ready."), **told}
        # Automatic saving's own pause lifts at its next clean save: what it refused (an app with no desktop entry,
        # a Niri that did not answer) or failed on (a full disk) may not last. Any other pause waits for Save session.
        if state not in ("ready", "paused"):
            return {"error": PAUSED}
        lifting = state == "paused"
        lifts = {"lifts": True}
        try:
            with flow_locks(path.parent, wait):
                # Paused under the locks, so a Save session cannot come between this save and its pause and have its
                # mark removed after it.
                try:
                    try:
                        workspace, windows = spaces.snapshot()
                    except (ValueError, OSError) as exc:
                        raise Refused(str(exc)) from exc
                    if not any(w.get("workspace_id") == workspace["id"] for w in windows):
                        return {"message": "Automatic saving skipped an empty workspace."}
                    answer = save_locked(path, checked=True, if_changed=True, reading=(workspace, windows))
                    if lifting:
                        marker.write_text("ready")
                        answer = {**answer, "resumed": True}
                    return answer
                except BlockingIOError:
                    raise
                except Refused as exc:
                    if pause:
                        pause_marker(marker, path, str(exc), lifts=True)
                    return {"error": str(exc), "refused": True, **(lifts if pause else {})}
                except (ValueError, KeyError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
                    pause_marker(marker, path, str(exc), lifts=True)
                    return {"error": str(exc), **lifts}
                except Exception:  # noqa: BLE001 — a bug in saving pauses it, as a crashed save did; it would repeat
                    pause_marker(marker, path, "Automatic saving failed; the saved session was preserved.")
                    return {"error": "Automatic saving failed; the saved session was preserved."}
        except BlockingIOError:
            raise
        except OSError as exc:  # Flow's locks could not be taken
            pause_marker(marker, path, str(exc), lifts=True)
            return {"error": str(exc), **lifts}


def write_snapshot(path, data):
    import state_files
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    state_files.replace_durably(path, json.dumps(data, ensure_ascii=False).encode(), pause="session.write")


def pinned_apps(pins):
    if not isinstance(pins, list) or any(not isinstance(pin, dict) or not isinstance(pin.get("app_id"), str)
            or ("members" in pin and not group_store.valid_members(pin["members"])) for pin in pins):
        raise ValueError("Invalid pinned spaces; recovery was not started")
    return {app for pin in pins for app in pin.get("members", [pin["app_id"]])}


def recovery_warnings(entries, dirs):
    counts = Counter(entry.get("app_id") for entry in entries)
    warnings = []
    if any(not isinstance(app, str) or not app for app in counts):
        warnings.append("Windows without an application ID need manual recovery")
    for app in sorted(app for app in counts if isinstance(app, str) and app):
        if not spaces.desktop_file(app, dirs):
            warnings.append(f"{app}: no matching installed application; reopen manually")
    if any(entry.get("column") is None for entry in entries):
        warnings.append("Floating or untiled windows need manual recovery")
    return warnings


def valid_side_pins(group, pins):
    claims = [p for p in pins if set(group["members"]) & set(p.get("members", [p.get("app_id")]))]
    return not claims or (len(claims) == 1 and claims[0].get("group_id") == group["id"]
                          and claims[0].get("members") == group["members"]
                          and claims[0].get("app_id") == group["members"][0])


def closed_record(app, column, group=None, pin=None):
    """A saved record for an app with no window open: a Group's closed app, or a pinned one, for recovery to open."""
    record = {"app_id": app, "window_id": None, "label": spaces.app_name(app) or app, "focused": False, "column": column}
    if group:
        record["group"] = group
    if pin:
        record["pin"] = pin
    return record


def with_closed_members(entries, side_closed, kept_record):
    """``entries`` with every app of the side-by-side Groups saved with an app closed (``side_closed``, as save
    finds them): each Group's apps in member order, a column each, from where its first open app is (at the end when
    none is open), the columns numbered from 1 again. A closed app's record is the last save's (``kept_record``), or
    one made from the Group. Also which records are each Group's, by id()."""
    by_column, loose, runs, skip, tail, members_of = {}, [], {}, set(), [], {}
    for entry in entries:
        if entry["column"] is None:
            loose.append(entry)
        else:
            by_column.setdefault(entry["column"], []).append(entry)
    for group, present, missing in side_closed:
        open_records = {w["app_id"]: next(e for e in entries if e["window_id"] == w["id"]) for w in present}
        records = []
        for app in group["members"]:
            if app in open_records:
                record = open_records[app]
            else:
                kept = kept_record(group, app)
                record = ({**kept, "window_id": None, "focused": False} if kept
                          else closed_record(app, None, group=group["id"]))
            records.append(record)
            members_of[id(record)] = group["id"]
        if present:
            first = [w["layout"]["pos_in_scrolling_layout"][0] for w in present]
            runs[first[0]] = records
            skip.update(first)
        else:
            tail.append(records)
    ordered = []
    for column in sorted(by_column):
        if column in runs:
            ordered += [[record] for record in runs[column]]
        elif column not in skip:
            ordered.append(by_column[column])
    for records in tail:
        ordered += [[record] for record in records]
    result = []
    for index, records in enumerate(ordered, 1):
        for record in records:
            record["column"] = index
            result.append(record)
    return result + loose, members_of


def pinned_session(state, display, group_id=None, left=None):
    """A saved session of the pinned spaces alone, as a login reopens them, or of the Group ``group_id`` (its pin's,
    if it has one): what recovery reopens at a login whose saved session is out of date, and what Open all reopens.
    Every pin of ``display`` in pin order, a column each (a side-by-side Group's apps one each), as records with no
    window. A pin whose apps are not all installed is left out, as is a Group of the other layout than the first
    pinned Group's (recovery reopens one kind at a time); their labels go in ``left``. None when nothing is left."""
    pins = pin_store.read(state / "spaces.json")[0]
    registered = group_store.load(state)
    dirs = spaces.data_dirs()
    if group_id is not None:
        group = next((g for g in registered if g.get("id") == group_id), None)
        if not group:
            raise ValueError("That Group no longer exists")
        chosen = [next((p for p in pins if p.get("group_id") == group_id and "members" in p),
                       {"group_id": group_id, "members": group["members"], "display": display})]
        if display is not None and chosen[0].get("display") != display:
            raise ValueError("This Group is pinned on another display; open it there")
    else:
        chosen = spaces.local_pins(pins, display)
    entries, groups, side = [], [], None
    for pin in chosen:
        def left_out(reason):
            """Open all says why it opens nothing; a login leaves the pin out, says so, and opens the rest."""
            if group_id is not None:
                raise ValueError(reason + "; nothing was opened")
            if left is not None:
                left.append(f"{pin.get('label') or pin.get('app_id') or 'A pinned space'}: {reason}")
        apps = pin.get("members") or [pin.get("app_id")]
        if not all(isinstance(app, str) and spaces.desktop_file(app, dirs) for app in apps):
            left_out("Not every app of this Group is installed" if "members" in pin else "Not installed")
            continue
        column = max((e["column"] for e in entries), default=0) + 1
        if "members" not in pin:
            entries.append(closed_record(pin["app_id"], column, pin=pin.get("id")))
            continue
        group = next((g for g in registered if g.get("id") == pin.get("group_id")), None)
        if not group or set(group["members"]) != set(apps):
            left_out("The Group's pin no longer has its apps; pin the Group again")
            continue
        if group.get("pending_layout"):
            left_out("Finish the Group's layout change first")
            continue
        if side is not None and side != (group.get("layout") == "side-by-side"):
            left_out("Its Group is of the other layout; open it with its pin")
            continue
        side = group.get("layout") == "side-by-side"
        entries += [closed_record(app, column + index if side else column, group=group["id"])
                    for index, app in enumerate(group["members"])]
        groups.append({k: v for k, v in group.items() if k != "bound"})
    if not entries:
        return None
    return {"version": 1, "session": "", "windows": entries, "groups": groups, **({"display": display} if display else {})}


def save(path, workspace, windows, session=None, pins=(), registered=None, display=None, if_changed=False):
    """Save the focused workspace's tiled windows and Groups; how many windows. With ``if_changed`` a snapshot
    that would be the same as the saved one is not written again.

    One record per window, every window of an app: its app ID, title (``label``), column (a stack's rows in list
    order), whether it had focus, its Group (``group``, the Group's ID) and its pin (``pin``, an app pin's ID). A
    Group's or a pin's window is the one this Niri session (``session``) bound to it, so a second window of the app
    is a space of its own. ``window_id`` tells windows apart only within this Niri session: recovery in another one
    matches by title and order."""
    kept, spaces.SESSION = spaces.SESSION, session  # this session's Group bindings tell same-app windows apart
    try:
        return save_windows(path, workspace, windows, session, pins, registered, display, if_changed)
    finally:
        spaces.SESSION = kept


def save_windows(path, workspace, windows, session, pins, registered, display, if_changed):
    # A Layer of a Group app is not another member candidate; only tiled windows count.
    tiled = [w for w in windows if not w.get("is_floating")]

    def unknown(group):
        """A registered Group (groups.json keeps it) not bound in this Niri session, as at a new login, with an
        app that has several windows: which are its own is a guess, and Spaces shows none of them as the Group.
        It is saved as no Group."""
        return (registered is not None and not (session and (group.get("bound") or {}).get("session") == session)
                and any(sum(w.get("app_id") == app for w in tiled) > 1 for app in group["members"]))
    side_groups = [g for g in registered or [] if g.get("layout") == "side-by-side" and not unknown(g)]
    if any(g.get("pending_layout") for g in registered or []):
        raise ValueError("Finish Group layout changes before saving; the snapshot was not replaced")
    pinned_ids = {pin.get("group_id") for pin in spaces.local_pins(pins, display) if "members" in pin}
    old_windows = []
    if path.exists() and registered:
        try:
            old_windows = [e for e in group_store.rename_deep(json.loads(path.read_text(encoding="utf-8"))).get("windows", [])
                           if isinstance(e, dict)]
        except (ValueError, AttributeError):
            old_windows = []

    def closed(group, app):
        return not any(spaces.member_candidates(group, app, tiled))

    def kept_record(group, app):
        """A closed app's record as the last save had it in its Group, when there is exactly one."""
        found = [e for e in old_windows if e.get("app_id") == app and e.get("group") == group["id"]]
        return found[0] if len(found) == 1 else None
    # A side-by-side Group with an app closed is saved whole, the closed apps as records with no window, so the next
    # login reopens it as the Group (a pinned one always, another as far as the last save had its closed apps), and
    # automatic saving goes on: closing an app never pauses it. One whose open apps are apart or out of order refuses.
    side_closed = []  # (group, its open windows in member order, its closed apps)
    every_side = list(side_groups)  # never saved as a stack, whichever way it is saved
    for group in every_side:
        missing = [app for app in group["members"] if closed(group, app)]
        if not missing:
            continue
        side_groups.remove(group)
        if not valid_side_pins(group, pins):
            raise ValueError("Check side-by-side Groups and pins before saving; the snapshot was not replaced")
        if group["id"] not in pinned_ids and any(not kept_record(group, app) for app in missing):
            continue  # its closed apps were never saved in it: the open ones are saved as windows of their own
        present = []
        for app in group["members"]:
            if app in missing:
                continue
            match, others = spaces.member_candidates(group, app, tiled)
            present.append(match or (others[0] if len(others) == 1 else None))
        cols = [position[0] if (position := (w or {}).get("layout", {}).get("pos_in_scrolling_layout")) else None
                for w in present]
        if (any(w is None or w.get("workspace_id") != workspace["id"] or not spaces.eligible(w, workspace, windows)
                for w in present)
                or (present and cols != list(range(cols[0], cols[0] + len(cols))))):
            raise ValueError("Check side-by-side Groups and pins before saving; the snapshot was not replaced")
        side_closed.append((group, present, missing))
    for group in side_groups:
        candidate = {"group_id": group["id"], "members": group["members"], "session": None}
        if (not valid_side_pins(group, pins)
                or not spaces.group_windows(candidate, workspace, windows, session, registered)):
            raise ValueError("Check side-by-side Groups and pins before saving; the snapshot was not replaced")
    # Layers (floating windows) are temporary and never part of a saved session.
    current = [w for w in windows if w.get("workspace_id") == workspace["id"] and not w.get("is_floating")]
    current.sort(key=lambda w: w.get("layout", {}).get("pos_in_scrolling_layout") or [99999, 0])
    entries = [{"app_id": w.get("app_id"), "window_id": w["id"], "label": w.get("title") or w.get("app_id") or "Unknown application",
                "focused": w["id"] == workspace.get("active_window_id"),
                "column": ((w.get("layout", {}).get("pos_in_scrolling_layout") or [None])[0]
                           if not w.get("is_floating") else None)} for w in current]
    previous = spaces.saved_groups(path) if registered is None else registered
    old = group_store.rename_deep(json.loads(path.read_text(encoding="utf-8"))) if previous and path.exists() else {}
    group_ids = {}  # each Group's open windows, by ID
    for group in previous:
        apps = group["members"]
        if group in every_side:
            continue
        candidates = [spaces.member_candidates(group, app, tiled) for app in apps]
        found = [match or (others[0] if len(others) == 1 else None) for match, others in candidates]
        if unknown(group):
            continue
        if (any(not match and len(others) > 1 for match, others in candidates)
                or any(w and w.get("workspace_id") != workspace["id"] for w in found)):
            raise ValueError("Saved Group members are ambiguous or on another workspace; session was not replaced")
        group_ids[group["id"]] = {w["id"] for w in found if w}
        present = [e for e in entries if e["window_id"] in group_ids[group["id"]]]
        if all(found):
            if registered is not None:
                column = present[0]["column"]
                if (column is None or any(e["column"] != column for e in present)
                        or sum(e["column"] == column for e in entries) != len(apps)):
                    raise ValueError("Rejoin or dissolve the separated Group before saving; session was not replaced")
            continue
        missing = [app for app, w in zip(apps, found) if not w]
        old_entries = old.get("windows", [])

        def saved_member(app):
            return [e for e in old_entries if isinstance(e, dict) and e.get("app_id") == app
                    and e.get("group") == group["id"]]
        # A pinned Group's closed apps the last save did not have in it are saved from the Group itself, so the next
        # login reopens the Group, and closing one of its apps never pauses automatic saving.
        made = {} if group["id"] not in pinned_ids else {
            app: closed_record(app, None, group=group["id"]) for app in missing if len(saved_member(app)) != 1}
        if registered is not None and any(len(saved_member(app)) != 1 and app not in made for app in missing):
            continue
        if present:
            column = present[0]["column"]
            if (column is None or any(e["column"] != column for e in present)
                    or sum(e["column"] == column for e in entries) != len(present)):
                raise ValueError("A saved Group member is in another stack; session was not replaced")
        else:
            column = max((e["column"] for e in entries if e["column"] is not None), default=0) + 1
        for app in missing:
            matches = [made[app]] if app in made else saved_member(app)
            if len(matches) != 1:
                raise ValueError("Saved Group membership is ambiguous; session was not replaced")
            entries.append({**matches[0], "column": column, "window_id": None, "focused": False})
        # Preserve the saved order so the recovery routine can reconstruct the stack.
        order = {app: index for index, app in enumerate(apps)}
        entries.sort(key=lambda e: (e["column"] if e["column"] is not None else 99999,
                                    order.get(e["app_id"], 0) if e["column"] == column else 0))
    side_members = {}  # id() of each record of a side-by-side Group saved with an app closed, to its Group's ID
    if side_closed:
        entries, side_members = with_closed_members(entries, side_closed, kept_record)
    columns = {}
    for entry in entries:
        if entry["column"] is not None:
            columns.setdefault(entry["column"], []).append(entry)
    groups, member_of = [], {}  # member_of: each Group member's record, by id(), to its Group's ID
    for group in side_groups:
        candidate = {"group_id": group["id"], "members": group["members"], "session": None}
        pair = spaces.group_windows(candidate, workspace, windows, session, registered)
        saved = dict(group)
        saved.pop("bound", None)  # window IDs of this Niri session: the records say which windows they are
        if spaces.measured_ratios(pair):
            group_store.set_ratios(saved, spaces.measured_ratios(pair))
        groups.append(saved)
        for entry in entries:
            if entry["window_id"] in {w["id"] for w in pair}:
                member_of[id(entry)] = group["id"]
    for group, _, _ in side_closed:  # its proportions as the Group keeps them: a closed app has no width to measure
        groups.append({k: v for k, v in group.items() if k != "bound"})
    member_of.update(side_members)
    app_counts = Counter(e["app_id"] for e in entries)
    for members in columns.values():
        apps = [entry["app_id"] for entry in members]
        if not group_store.valid_members(apps):
            continue
        # The Group's own windows (its reopened members' records too), not another stack of the same apps.
        matches = [g for g in previous if set(g["members"]) == set(apps) and g["id"] in group_ids
                   and all(e["window_id"] in group_ids[g["id"]] if e["window_id"] is not None
                           else e.get("group") == g["id"] for e in members)]
        if len(matches) == 1:
            # bound: this Niri session's window IDs, which mean nothing in another; the records say the windows.
            groups.append({k: v for k, v in matches[0].items() if k != "bound"} | {"members": apps})
        elif registered is None and not matches and all(app_counts[app] == 1 for app in apps):
            groups.append({"id": uuid.uuid4().hex, "label": " + ".join(entry["label"] for entry in members), "members": apps})
        else:
            continue
        member_of.update((id(entry), groups[-1]["id"]) for entry in members)
    for entry in entries:
        if id(entry) in member_of:
            entry["group"] = member_of[id(entry)]
    for pin in pins:
        window = None if "members" in pin else spaces.resolve(pin, windows, session)
        for entry in entries:
            if window and entry["window_id"] == window["id"]:
                entry["pin"] = pin["id"]
    if (side_groups or side_closed) and len(groups) != len(side_groups) + len(side_closed):
        raise ValueError("Mixed stacked and side-by-side Groups cannot yet be saved; the snapshot was not replaced")
    for pin in pins:
        matches = [g for g in previous if g["id"] == pin.get("group_id")]
        if len(matches) == 1 and not unknown(matches[0]) and not any(g["id"] == matches[0]["id"]
                                         and set(g["members"]) == set(matches[0]["members"]) for g in groups):
            raise ValueError("Rejoin or unpin the separated pinned Group before saving; session was not replaced")
    data = {"version": 1, "session": session, "windows": entries,
            "groups": groups}
    if display:
        data["display"] = display
    if not (if_changed and path.exists() and path.read_text(encoding="utf-8") == json.dumps(data, ensure_ascii=False)):
        write_snapshot(path, data)  # as json.dump writes it, so an unchanged snapshot reads the same
    return len(current)


# After an app's first launch, how long its window count must stay the same before Flow starts it again for the
# saved windows still missing, so an app that reopens its own windows does not get each one twice. A window that
# comes later than this still takes its record by title, in one more settle after the launches; the window started
# for it is named. In polls of 0.5 s.
SETTLE_POLLS = 4
# How long recovery waits for a side-by-side Group's apps to take the widths it asked for, before it says an app's size
# limits refused them; in polls of 0.1 s, after 0.2 s. An app that refuses looks the same as one that is late, so only
# time tells them apart. In the guest, a Chromium web app's first window after a cold boot took its width between 1.2
# and 2 s after the request (docs/engineering/ADR-0022-trial-apps.md), so a wait of about 1.2 s paused recovery there.
WIDTH_POLLS = 100


def pair_windows(saved, live):
    """One app's saved records paired with the tiled windows recovery opened for it (``live``): a record with the
    title of exactly one of those windows first, then the rest in saved order against the order the windows opened
    (Niri's IDs grow), as a title several of them share (a fresh window's default title) tells none apart. Returns
    the pairs and the records left without a window."""
    free = sorted(live, key=lambda w: w["id"])
    titles = Counter(w.get("title") or w.get("app_id") for w in free)
    pairs, left = [], []
    for entry in saved:
        title = entry.get("label")
        same = next((w for w in free if title and titles[title] == 1
                     and (w.get("title") or w.get("app_id")) == title), None)
        if same:
            free.remove(same)
            pairs.append((entry, same))
        else:
            left.append(entry)
    pairs += zip(left, free)
    return pairs, left[len(free):]


def restore(data, workspace, windows, dirs, launch, get_snapshot, action, wait=time.sleep, pinned=(), session=None,
            pinned_groups=(), registered=None, display=None, here=False, bind=None):
    """Reopen ``data``'s windows on ``workspace``; the report and how many were restored.

    An app with one saved window is taken as restored by an open window of it, anywhere, as before. An app with
    several is started once, given time to reopen windows of its own (SETTLE_POLLS), and started again for each saved
    window still missing; its records take only the windows recovery opened for it, by title, then in order
    (pair_windows). A window of it that recovery did not open (the user's, or one from an earlier run) takes no
    record, Group or pin: with one open, the app is not started and its records are named. Only windows come back:
    what is in them only where the app reopens it itself. ``bind(groups, pins, ours)`` binds the windows found to
    their Groups (``{group ID: {app: window ID}}``) and app pins (``{pin ID: window ID}``) in this Niri session,
    before anything moves, so a second window of a Group's or a pin's app stays a space of its own; ``ours`` are
    the windows recovery restored, and what it could not bind comes back for the report. With ``here`` (a
    set-aside session reopened on an empty workspace, while the user's work is open elsewhere) recovery sees only
    ``workspace``'s windows, in every reading: a saved app or Group is matched only there, so the work is never
    taken for it or moved."""
    kept, spaces.SESSION = spaces.SESSION, session  # this session's Group bindings, as ``bind`` makes them, count
    try:
        return restore_windows(data, workspace, windows, dirs, launch, get_snapshot, action, wait, pinned, session,
                               pinned_groups, registered, display, here, bind)
    finally:
        spaces.SESSION = kept


def restore_windows(data, workspace, windows, dirs, launch, get_snapshot, action, wait, pinned, session,
                    pinned_groups, registered, display, here, bind):
    # A side-by-side Group the file does not name (a save left it out, unknown at that login) is no part of it.
    in_file = {g.get("id") for g in data.get("groups") or [] if isinstance(g, dict)} \
        if isinstance(data.get("groups", []), list) else set()
    side_groups = [g for g in registered or [] if g.get("layout") == "side-by-side" and g.get("id") in in_file]
    if (any(g.get("pending_layout") for g in registered or []) or
            any(not valid_side_pins(g, pinned_groups) or
                (set(g["members"]) & set(pinned) and not any(p.get("group_id") == g["id"] for p in pinned_groups))
                for g in side_groups)):
        raise ValueError("Session recovery cannot safely restore conflicting pins or a transitioning Group; keep its layout and resolve it manually")
    if data.get("version") != 1 or not isinstance(data.get("windows"), list):
        raise ValueError("Unsupported or invalid saved session")
    entries = data["windows"]
    saved_groups = data.get("groups", []) if isinstance(data.get("groups", []), list) else []
    if any(not isinstance(e, dict) or not isinstance(e.get("app_id"), (str, type(None))) for e in entries):
        raise ValueError("Saved session includes a window without an application ID")
    for group in side_groups:
        matching = [g for g in saved_groups if isinstance(g, dict) and g.get("id") == group["id"]
                    and g.get("members") == group["members"] and g.get("layout") == "side-by-side"]
        if len(matching) == 1 and not group_store.valid_ratios(matching[0]):
            raise ValueError("Invalid saved Group proportions; recovery stopped")
        pair = [[e for e in entries if e.get("app_id") == app and e.get("group") == group["id"]]
                for app in group["members"]]
        if (len(matching) != 1 or any(len(found) != 1 for found in pair)
                or not isinstance(pair[0][0].get("column"), int) or isinstance(pair[0][0].get("column"), bool)
                or pair[0][0]["column"] < 1
                or any(found[0].get("column") != pair[0][0]["column"] + i for i, found in enumerate(pair))):
            raise ValueError("Saved side-by-side Group is incomplete or changed; session recovery stopped")
    window_ids = Counter(e.get("window_id") for e in entries if isinstance(e.get("window_id"), int))
    columns = {}
    for entry in entries:
        column = entry.get("column")
        if isinstance(column, int) and not isinstance(column, bool) and column > 0:
            columns.setdefault(column, []).append(entry)
    groups = [group for group in columns.values() if len(group) > 1]
    if side_groups and groups:
        raise ValueError("Mixed stacked and side-by-side Groups require manual recovery")
    group_ids = {id(entry) for group in groups for entry in group}
    report, restored = [], []
    original = workspace.get("active_window_id")
    workspace_id = workspace["id"]
    workspace_changed = False
    if here:
        windows = [w for w in windows if w.get("workspace_id") == workspace_id]

    def checked_snapshot():
        nonlocal workspace_changed
        current, live = get_snapshot()
        if current["id"] != workspace_id:
            workspace_changed = True
            raise ValueError("Workspace changed; session recovery stopped")
        return current, [w for w in live if w.get("workspace_id") == workspace_id] if here else live

    def column_members(window, current, live):
        position = window and window.get("layout", {}).get("pos_in_scrolling_layout")
        if not position:
            return []
        return [w for w in live if w.get("workspace_id") == current["id"] and not w.get("is_floating")
                and (w.get("layout", {}).get("pos_in_scrolling_layout") or [None])[0] == position[0]]

    def group_column_matches(member_ids, current, live):
        members = [next((w for w in live if w.get("id") == ident), None) for ident in member_ids]
        positions = [w.get("layout", {}).get("pos_in_scrolling_layout") if w else None for w in members]
        return (all(positions) and all(pos[0] == positions[0][0] for pos in positions)
                and all(a[1] < b[1] for a, b in zip(positions, positions[1:]))
                and {w["id"] for w in column_members(members[0], current, live)} == set(member_ids))

    same_session = bool(session and data.get("session") == session)

    app_counts = Counter(e["app_id"] for e in entries)
    saved_apps = {}  # each app with several records: its records not matched by ID, in saved order
    taken = set()  # windows matched to a record by ID
    pairs = []
    for entry in entries:
        app_id, window_id = entry["app_id"], entry.get("window_id")
        exact = [w for w in windows if app_id and same_session and isinstance(window_id, int)
                 and not isinstance(window_id, bool) and window_ids[window_id] == 1 and w.get("id") == window_id
                 and w.get("app_id") == app_id]
        if exact:
            taken.add(window_id)
            pairs.append((entry, exact[0]))
        elif app_id and app_counts[app_id] > 1:
            saved_apps.setdefault(app_id, []).append(entry)
    # Each app with several records: its windows when recovery first reached it. With a tiled one there not
    # matched by ID, the app is not started; any window that opens after it is started is recovery's.
    before_launch, blocked = {}, set()

    def own(app_id):  # the tiled windows recovery opened for the app
        return [w for w in windows if w.get("app_id") == app_id and w.get("id") not in taken
                and not w.get("is_floating") and app_id in before_launch and w["id"] not in before_launch[app_id]]

    def usable(entry, match):  # a window a record may take, judged against ``windows`` as they are now
        valid_group_window = (id(entry) in group_ids and match.get("workspace_id") == workspace["id"]
                              and not match.get("is_floating")
                              and match.get("layout", {}).get("pos_in_scrolling_layout"))
        return spaces.eligible(match, workspace, windows) or valid_group_window

    def named(entry):  # which of an app's windows, when it had several
        several = app_counts[entry["app_id"]] > 1
        return f"{entry['app_id']} ({entry.get('label') or entry['app_id']})" if several else entry["app_id"]
    # Launched in saved order, so windows open in it, an app with several records started again only for a record
    # its windows do not cover yet; told: an app whose windows did not open, and why (reported once).
    needed, started, told = Counter(), Counter(), {}
    for entry in entries:
        app_id = entry["app_id"]
        if not app_id:
            report.append("Unknown application: reopen manually")
            continue
        if any(e is entry for e, _ in pairs):
            continue
        if app_counts[app_id] == 1:  # one saved window: an open window of the app is it, as before
            matches = [w for w in windows if w.get("app_id") == app_id]
            if len(matches) > 1:
                report.append(f"{app_id}: multiple running windows require manual recovery")
                continue
            if not matches:
                desktop = spaces.desktop_file(app_id, dirs)
                if not desktop:
                    report.append(f"{app_id}: no matching installed application")
                    continue
                try:
                    launch(desktop)
                except (OSError, subprocess.SubprocessError):
                    report.append(f"{app_id}: launch failed")
                    continue
                for _ in range(30):
                    wait(0.5)
                    workspace, windows = checked_snapshot()
                    matches = [w for w in windows if w.get("app_id") == app_id]
                    if matches:
                        break
            if len(matches) != 1 or not usable(entry, matches[0]):
                report.append(f"{app_id}: window unavailable, on another workspace, or ambiguous")
                continue
            restored.append((entry, matches[0]))
            continue
        if app_id in blocked or app_id in told:
            continue
        if app_id not in before_launch:
            if any(w.get("app_id") == app_id and w.get("id") not in taken and not w.get("is_floating")
                   for w in windows):
                blocked.add(app_id)
                continue
            before_launch[app_id] = {w["id"] for w in windows if w.get("app_id") == app_id}
        needed[app_id] += 1
        if len(own(app_id)) >= needed[app_id]:
            continue
        desktop = spaces.desktop_file(app_id, dirs)
        if not desktop:
            report.append(f"{app_id}: no matching installed application")
            told[app_id] = True
            continue
        # The app's first start: its windows may keep coming (an app that reopens its own).
        first = not started[app_id]
        count = len(own(app_id))
        try:
            launch(desktop)
        except (OSError, subprocess.SubprocessError):
            report.append(f"{app_id}: launch failed")
            told[app_id] = True
            continue
        started[app_id] += 1
        # Up to 15 s (30 polls) for its first window, then until none has come for SETTLE_POLLS; 30 s in all.
        seen, steady = count, 0
        for poll in range(60):
            wait(0.5)
            workspace, windows = checked_snapshot()
            now = len(own(app_id))
            if now >= len(saved_apps[app_id]) or (now > count and not first) or (now == count and poll >= 29):
                break
            steady = steady + 1 if now > count and now == seen else 0
            seen = now
            if steady >= SETTLE_POLLS:
                break
        if len(own(app_id)) <= count:
            told[app_id] = False  # nothing came (an app that only raises a window it has open): not started again
    if started:
        # An app reopening windows of its own may still add one, or title one, after the last start: one more
        # settle before records are paired, so a late window takes its record and the window started for it is
        # named.
        for _ in range(SETTLE_POLLS):
            wait(0.5)
            workspace, windows = checked_snapshot()
    for app_id, saved in saved_apps.items():
        if app_id in blocked:
            for entry in saved:
                report.append(f"{named(entry)}: not reopened, as a window of {app_id} that recovery did not open "
                              "is open; Flow does not guess which saved window it is")
            continue
        found, left = pair_windows(saved, own(app_id))
        taken.update(w["id"] for _, w in found)
        pairs += found
        for entry in () if told.get(app_id) else left:
            report.append(f"{named(entry)}: window unavailable, on another workspace, or ambiguous")
        for extra in own(app_id):
            report.append(Notice(f"{app_id}: a window that was not saved opened "
                                 f"({extra.get('title') or app_id}); it stays where it is"))
    for entry, match in pairs:
        if not usable(entry, match):
            report.append(f"{named(entry)}: window unavailable, on another workspace, or ambiguous")
            continue
        restored.append((entry, match))
    # The pin of a record of an app with several that did not come back (blocked, or its window never opened):
    # the resident controller may have pinned another window of the app meanwhile, as it does without recovery.
    back = {id(entry) for entry, _ in restored}
    for app_id, saved in saved_apps.items():
        for entry in saved:
            if isinstance(entry.get("pin"), str) and id(entry) not in back:
                report.append(f"{named(entry)}: its pin is not restored to its saved window; Flow may pin another "
                              f"window of {app_id}, as it does without recovery")
    saved_order = {id(entry): index for index, entry in enumerate(entries)}
    restored.sort(key=lambda pair: saved_order[id(pair[0])])
    found_groups = {gid: {e["app_id"]: w["id"] for e, w in restored if e.get("group") == gid}
                    for gid in {e.get("group") for e, _ in restored} if isinstance(gid, str)}
    found_pins = {e["pin"]: w["id"] for e, w in restored if isinstance(e.get("pin"), str)}
    if bind and session and (found_groups or found_pins):
        # Every window recovery opened is its own, a paired one or one that was not saved (the controller may
        # have bound a pin to it while it was the app's only window); a blocked app's windows never are.
        ours = {w["id"] for _, w in restored} | {w["id"] for app in before_launch for w in own(app)}
        report.extend(bind(found_groups, found_pins, ours) or [])
    desired_focus = next((w["id"] for e, w in restored if e.get("focused")), original)
    try:
        if side_groups:
            current, live = checked_snapshot()
            if not saved_order_matches(entries, restored, current, live):
                report.append("Side-by-side Group order needs manual recovery")
            else:
                for group in side_groups:
                    candidate = {"group_id": group["id"], "members": group["members"], "session": None}
                    pair = spaces.group_windows(candidate, current, live, session or "", registered)
                    if not pair:
                        # Every saved window is in its saved order, so the apps are there: another window that is
                        # not in the session sits between them.
                        report.append("Side-by-side Group order needs manual recovery: another window is between "
                                      "its apps; choose Repair Group layout")
                        continue
                    ids = [w["id"] for w in pair]
                    active = current.get("active_window_id")
                    saved_group = next(g for g in saved_groups if g.get("id") == group["id"])
                    ratios = group_store.ratios(saved_group)
                    for index, ident in enumerate(ids):
                        current, live = checked_snapshot()
                        pair = spaces.group_windows(candidate, current, live, session or "", registered)
                        if not pair or [w["id"] for w in pair] != ids or current.get("active_window_id") != active:
                            report.append("Side-by-side Group changed during recovery; check manually")
                            break
                        action("action", "set-window-width", "--id", ident, f"{round(ratios[index] * 100, 2):g}%")
                    # Niri acknowledges width requests before the client commits its new size.
                    wait(0.2)
                    for attempt in range(WIDTH_POLLS + 1):
                        current, live = checked_snapshot()
                        pair = spaces.group_windows(candidate, current, live, session or "", registered)
                        if not pair or [w["id"] for w in pair] != ids or current.get("active_window_id") != active:
                            report.append("Side-by-side Group changed during recovery; check manually")
                            break
                        widths = spaces.measured_ratios(pair)
                        if widths:
                            try:
                                display = spaces.display_width(current)
                            except ValueError:
                                report.append("Group proportions were not checked: Niri did not report the display's size")
                                break
                        if not widths or spaces.widths_settled(widths, ratios, display):
                            break
                        if attempt == WIDTH_POLLS:
                            report.append("Application size constraints prevented recovery of Group proportions")
                        else:
                            wait(0.1)
        elif not groups:
            local = spaces.local_pins(pinned_groups, display)
            for index, (_, window) in enumerate(restored, 1):
                current, live = checked_snapshot()
                if any(w.get("workspace_id") == workspace_id and w.get("app_id") in pinned for w in live):
                    if not order_after_pins(entries, restored, current, live, local, session or "", registered or ()):
                        report.append(PINNED_ORDER)
                    break
                action("action", "focus-window", "--id", window["id"])
                current, live = checked_snapshot()
                if any(w.get("workspace_id") == workspace_id and w.get("app_id") in pinned for w in live):
                    # A pinned app appeared meanwhile (one opened at login, say): judged as at the top of the loop.
                    if not order_after_pins(entries, restored, current, live, local, session or "", registered or ()):
                        report.append(PINNED_ORDER)
                    break
                action("action", "move-column-to-index", index)
        else:
            group_entry_ids = {id(entry) for group in groups for entry in group}
            group_destinations = []
            groups_ok = True
            for group in groups:
                group_apps = [entry["app_id"] for entry in group]
                n = len(group_apps)
                valid = group_store.valid_members
                snapshot_matches = [g for g in saved_groups if isinstance(g, dict) and valid(g.get("members"))
                                    and set(g["members"]) == set(group_apps)]
                if registered is not None and snapshot_matches:
                    live_matches = [g for g in registered if g.get("id") == snapshot_matches[0].get("id")
                                    and set(g.get("members", [])) == set(group_apps)]
                    if len(snapshot_matches) != 1 or len(live_matches) != 1:
                        report.append("Saved Group was dissolved or changed; group not restored")
                        groups_ok = False
                        continue
                # A pin whose window's record is outside this column (an app pin's record, a pinned Group's
                # records) holds other windows of its apps: it does not claim this column's.
                outside = [e for e in entries if not any(e is member for member in group)]
                pins_elsewhere = {e.get("pin") for e in outside} - {None}
                groups_elsewhere = {e.get("group") for e in outside} - {None}

                def claimed_elsewhere(pin):
                    return (pin.get("group_id") in groups_elsewhere if "members" in pin
                            else pin.get("id") in pins_elsewhere)
                claiming_pins = [pin for pin in pinned_groups if isinstance(pin, dict) and not claimed_elsewhere(pin)
                                 and any(app in pin.get("members", [pin.get("app_id")]) for app in group_apps)]
                pin = claiming_pins[0] if len(claiming_pins) == 1 else {}
                members = pin.get("members")
                saved_matches = [saved for saved in saved_groups if isinstance(saved, dict)
                                 and saved.get("id") == pin.get("group_id")]
                membership_matches = [saved for saved in saved_groups if isinstance(saved, dict)
                                      and valid(saved.get("members")) and set(saved["members"]) == set(group_apps)]
                pinned_group = (isinstance(pin.get("group_id"), str) and valid(members)
                                and set(members) == set(group_apps) and len(saved_matches) == len(membership_matches) == 1
                                and valid(saved_matches[0].get("members"))
                                and set(saved_matches[0]["members"]) == set(group_apps))
                pinned_elsewhere = {app for pin in pinned_groups if isinstance(pin, dict) and claimed_elsewhere(pin)
                                    for app in pin.get("members", [pin.get("app_id")])}
                pinned_member = any(app in pinned and app not in pinned_elsewhere for app in group_apps)
                # A stack of windows of one app is no Group, but is put back as one.
                one_app = len(set(group_apps)) == 1  # a stack of one app's windows: no Group, of any height
                if (not (2 <= n <= group_store.MAX_MEMBERS or one_app and n >= 2) or any(not app for app in group_apps)
                        or (snapshot_matches and not valid(group_apps)) or (pinned_member and not pinned_group)):
                    report.append("Group requires manual recovery (ambiguous, pinned, or unsupported size)")
                    groups_ok = False
                    continue
                workspace, live = checked_snapshot()
                found = []
                for entry in group:
                    match = next((w for e, w in restored if e is entry), None)
                    match = match and next((w for w in live if w.get("id") == match["id"]), None)
                    if not match or match.get("workspace_id") != workspace["id"] or match.get("is_floating"):
                        break
                    found.append(match)
                if len(found) != n:
                    report.append("Group members unavailable or ambiguous; group not restored")
                    groups_ok = False
                    continue
                positions = [w.get("layout", {}).get("pos_in_scrolling_layout") for w in found]
                if any(not pos for pos in positions):
                    report.append("Group members are not tiled; group not restored")
                    groups_ok = False
                    continue
                member_ids = tuple(w["id"] for w in found)
                columns = [pos[0] for pos in positions]
                if len(set(columns)) == 1:
                    if not group_column_matches(member_ids, workspace, live):
                        report.append("Existing group differs from saved group; check manually")
                        groups_ok = False
                    else:
                        group_destinations.append((group[0]["column"], found[0]["id"], member_ids))
                    continue
                if not all(spaces.eligible(w, workspace, live) for w in found):
                    report.append("Group members are not single windows; group not restored")
                    groups_ok = False
                    continue
                if pinned_group:
                    forward = columns == list(range(columns[0], columns[0] + n))
                    backward = columns == list(range(columns[0], columns[0] - n, -1))
                    # Joined as Rejoin Group joins one (spaces.stack_columns): the columns after the Group close up
                    # as its apps join one column, in the same order, and pinned ones go back in pin order at the
                    # next refresh.
                    if not (forward or backward):
                        report.append("Pinned Group apps are apart or out of order; group not restored")
                        groups_ok = False
                        continue
                    try:
                        spaces.stack_columns(list(member_ids), "left" if forward else "right", workspace_id,
                                             "Group members moved unexpectedly; group not restored",
                                             act=action, look=checked_snapshot)
                    except spaces.ColumnsMoved as exc:  # anything else, such as a changed workspace, stops recovery
                        report.append(str(exc))
                        groups_ok = False
                        continue
                else:
                    moved_ok = True
                    for index in range(1, n):
                        first = next(w for w in live if w.get("id") == found[0]["id"])
                        current = next(w for w in live if w.get("id") == found[index]["id"])
                        first_col = first["layout"]["pos_in_scrolling_layout"][0]
                        current_col = current["layout"]["pos_in_scrolling_layout"][0]
                        # Taking a column from the left shifts the first member one place left.
                        target = first_col + index - (current_col < first_col)
                        if current_col != target:
                            action("action", "focus-window", "--id", found[index]["id"])
                            action("action", "move-column-to-index", target)
                            workspace, live = checked_snapshot()
                        placed = [next((w for w in live if w.get("id") == member["id"]), None) for member in found[:index + 1]]
                        if (not all(spaces.eligible(w, workspace, live) for w in placed)
                                or [w["layout"]["pos_in_scrolling_layout"][0] for w in placed]
                                != list(range(placed[0]["layout"]["pos_in_scrolling_layout"][0],
                                              placed[0]["layout"]["pos_in_scrolling_layout"][0] + index + 1))):
                            moved_ok = False
                            break
                    if not moved_ok:
                        report.append("Group members moved unexpectedly; group not restored")
                        groups_ok = False
                        continue
                    action("action", "focus-window", "--id", found[0]["id"])
                    for _ in range(n - 1):
                        action("action", "consume-window-into-column")
                workspace, live = checked_snapshot()
                if not group_column_matches(member_ids, workspace, live):
                    report.append("Group members moved unexpectedly; group not restored")
                    groups_ok = False
                    continue
                # The joined column shares its height evenly; the saved Group's heights come back, as far as
                # its apps take them. The Group is together either way.
                if len(snapshot_matches) == 1:
                    joined = [next(w for w in live if w.get("id") == ident) for ident in member_ids]
                    try:
                        taken = spaces.restore_heights(snapshot_matches[0], joined, look=checked_snapshot,
                                                       act=action, pause=wait)
                    except ValueError as exc:  # a changed column is reported; a changed workspace, checked next, stops recovery
                        report.append(f"Group heights were not restored: {exc}")
                    else:
                        if taken is False:
                            report.append("Application size constraints prevented recovery of Group heights")
                    workspace, live = checked_snapshot()
                    if not group_column_matches(member_ids, workspace, live):
                        report.append("Group members moved unexpectedly; group not restored")
                        groups_ok = False
                        continue
                group_destinations.append((group[0]["column"], found[0]["id"], member_ids))

            if groups_ok and len(restored) != len(entries):
                report.append("Session is incomplete; saved ordering needs manual recovery")
            elif groups_ok and any(not isinstance(entry.get("column"), int)
                                   or isinstance(entry.get("column"), bool) or entry["column"] <= 0
                                   for entry in entries):
                report.append("Saved columns are incomplete; session ordering needs manual recovery")
            elif groups_ok:
                destinations = group_destinations + [
                    (entry["column"], window["id"], None) for entry, window in restored
                    if id(entry) not in group_entry_ids
                ]
                destinations.sort(key=lambda item: item[0])
                if destinations:
                    workspace, live = checked_snapshot()
                    if any(w.get("workspace_id") == workspace_id and w.get("app_id") in pinned for w in live):
                        if not order_after_pins(entries, restored, workspace, live,
                                                spaces.local_pins(pinned_groups, display), session or "",
                                                registered or ()):
                            report.append(PINNED_ORDER)
                        destinations = []
                    else:
                        valid = all(group_column_matches(ids, workspace, live) if ids else
                                    spaces.eligible(next((w for w in live if w.get("id") == ident), None), workspace, live)
                                    for _, ident, ids in destinations)
                        if not valid:
                            report.append("Saved destinations changed during recovery; session order needs manual recovery")
                            destinations = []
                if destinations:
                    for target, (_, ident, member_ids) in enumerate(destinations, 1):
                        workspace, live = checked_snapshot()
                        window = next((w for w in live if w.get("id") == ident), None)
                        valid = group_column_matches(member_ids, workspace, live) if member_ids else spaces.eligible(window, workspace, live)
                        if not valid:
                            report.append("Saved destinations changed during recovery; remaining order needs manual recovery")
                            break
                        position = window.get("layout", {}).get("pos_in_scrolling_layout")
                        if position[0] != target:
                            action("action", "focus-window", "--id", ident)
                            workspace, live = checked_snapshot()
                            window = next((w for w in live if w.get("id") == ident), None)
                            valid = group_column_matches(member_ids, workspace, live) if member_ids else spaces.eligible(window, workspace, live)
                            if not valid:
                                report.append("Saved destinations changed during recovery; remaining order needs manual recovery")
                                break
                            action("action", "move-column-to-index", target)
    finally:
        if desired_focus and not workspace_changed:
            checked_snapshot()
            action("action", "focus-window", "--id", desired_focus)
    return report, len(restored)


def focused_display(workspace, state=None):
    """The focused workspace's display key and every connected display key, keyed as pins are."""
    displays = pin_store.read(state / "spaces.json")[1] if state else {}
    identities, _ = pin_store.identities(spaces.query("Outputs")[0], pin_store.shared_serials(displays), displays)
    record = identities.get(workspace.get("output"))
    return (record["key"] if record else None), {r["key"] for r in identities.values()}


def snapshot_display(workspace, outputs, displays, pins):
    """The focused display, for a snapshot's plan: its key and label, its pin count, how many are connected."""
    identities, _ = pin_store.identities(outputs, pin_store.shared_serials(displays), displays)
    record = identities.get(workspace.get("output"))
    key = record["key"] if record else None
    return {"key": key, "label": record["label"] if record else workspace.get("output") or "this display",
            "pins": len(spaces.local_pins(pins, key)) if key else 0, "connected": len(identities)}


def export_snapshot(state, target):
    """Write the focused workspace as a portable snapshot to a new file (ADR-0012)."""
    import snapshot
    with flow_locks(state):
        groups = group_store.load(state, create=False)
        pins, displays = pin_store.read(state / "spaces.json")
        workspace, windows, outputs, _ = spaces.full_state()
        display = snapshot_display(workspace, outputs, displays, pins)
        spaces.SESSION = spaces.session_id()  # this session's Group bindings tell same-app windows apart
        try:
            listed = spaces.display_spaces(workspace, windows, groups, pins)
        finally:
            spaces.SESSION = None
        here = spaces.local_pins(pins, display["key"]) if display["key"] else pins
        data, left = snapshot.export(listed, here, groups, spaces.app_name)
    layers = sum(1 for w in windows if w.get("workspace_id") == workspace["id"] and w.get("is_floating"))
    if layers:
        left.insert(0, f"{layers} Layer{'s' if layers > 1 else ''} (floating windows): Layers are not exported")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never replaces a file
    with os.fdopen(fd, "wb") as out:
        out.write(snapshot.dump(data))
    count = len(data["spaces"])
    return {"message": f"Exported {count} space{'s' if count > 1 else ''} to {target}.", "left_out": left}


def launchable(path):
    """Whether a desktop entry is an app a user could have had open: ``Type=Application``, neither hidden nor
    kept out of menus. A snapshot's IDs come from a file, not from this machine's windows (ADR-0012)."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return False
    section, keys = None, {}
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Desktop Entry]" and "=" in line:
            key, value = line.split("=", 1)
            keys.setdefault(key.strip(), value.strip())
    return (keys.get("Type") == "Application" and keys.get("Hidden", "false") != "true"
            and keys.get("NoDisplay", "false") != "true")


def import_plan(state, data, dirs):
    """The import's plan for this machine as it is now, and what it was computed from. Call under Flow's locks."""
    import snapshot
    groups = group_store.load(state, create=False)
    pins, displays = pin_store.read(state / "spaces.json")
    pinned_apps(pins)
    workspace, windows, outputs, workspaces = spaces.full_state()
    display = snapshot_display(workspace, outputs, displays, pins)
    def installed(desktop):
        path = spaces.desktop_file(snapshot.app_id(desktop), dirs)
        return bool(path) and launchable(path)

    report = snapshot.plan(data, windows, groups, pins, installed, display)
    return report, {"groups": groups, "pins": pins, "workspace": workspace, "windows": windows,
                    "workspaces": workspaces, "display": display}


def empty_workspace(workspace, windows, workspaces, done="imported"):
    """The focused display's empty workspace: the focused one when it is empty, else Niri's last one there."""
    used = {w.get("workspace_id") for w in windows}
    if workspace["id"] not in used:
        return workspace
    mine = sorted((w for w in workspaces if w.get("output") == workspace.get("output")), key=lambda w: w["idx"])
    if not mine or mine[-1]["id"] in used:
        raise ValueError(f"This display has no empty workspace; nothing was {done}")
    return mine[-1]


def import_snapshot(state, data, confirm, dirs):
    """Import a previewed snapshot onto a new workspace; ``confirm`` is the preview's digest (ADR-0012)."""
    import snapshot
    with flow_locks(state):
        report, seen = import_plan(state, data, dirs)
        if confirm != report["confirm"]:
            raise ValueError("This is not the confirmation of the current preview: something changed here since, "
                             "or it belongs to another snapshot. Nothing was imported; preview again")
        if not report["open"]:
            raise ValueError("Nothing in the snapshot can open here; nothing was imported")
        target = empty_workspace(seen["workspace"], seen["windows"], seen["workspaces"])
        if target["id"] != seen["workspace"]["id"]:
            spaces.command("action", "focus-workspace", target["idx"])
        workspace, windows = spaces.snapshot()
        if workspace["id"] != target["id"] or any(w.get("workspace_id") == target["id"] for w in windows):
            raise ValueError("The new workspace did not come into focus empty; nothing was imported")
        restore_data, created = snapshot.restore_input(report)
        expected = seen["groups"] + created
        if created:
            group_store.write(state / "groups.json", expected)
    session, pins = spaces.session_id(), seen["pins"]

    def checked_state():
        with flow_locks(state):
            now_groups = group_store.load(state, create=False)
            now_pins = pin_store.read(state / "spaces.json")[0]
            current = spaces.snapshot()
            if (not groups_unchanged_or_focused(expected, now_groups, *current)
                    or not pins_unchanged_or_rebound(pins, now_pins, session, current[1], current[0], now_groups)):
                raise ValueError("Groups or pinned spaces changed; the import stopped")
            return current

    def launch(desktop):
        current, _ = checked_state()
        if current["id"] != workspace["id"]:
            raise ValueError("Workspace changed; the import stopped")
        subprocess.run(app_command(["gio", "launch", str(desktop)]), check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        notes, _ = restore(restore_data, workspace, windows, dirs, launch, checked_state, spaces.command,
                           session=session, registered=created, display=seen["display"]["key"])
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        kept = ("; Groups it registered stay: " + ", ".join(g["label"] for g in created)) if created else ""
        raise ValueError(f"The import stopped: {exc}{kept}") from exc
    left = list(report["left_out"])
    opened, broken = [], []
    with flow_locks(state):
        current, live = spaces.snapshot()
        registered = group_store.load(state, create=False)
        for space in report["open"]:
            apps = [snapshot.app_id(d) for d in space["apps"]]
            found = [w for w in live if w.get("app_id") in apps and w.get("workspace_id") == workspace["id"]]
            if len(found) != len(apps):
                missing = [d for d in space["apps"] if not any(w.get("app_id") == snapshot.app_id(d) for w in found)]
                left.append({**({"group": space["group"]["name"]} if space.get("group") else {"app": space["apps"][0]}),
                             "reason": "did not open: " + ", ".join(missing)})
                if not space.get("group"):
                    continue
            if space.get("group"):
                group = next(g for g in created if g["members"] == apps)
                candidate = {"group_id": group["id"], "members": group["members"], "session": None}
                if len(found) != len(apps) or not spaces.group_windows(candidate, current, live, session, registered):
                    # A Group recovery could not build is not left registered apart: its apps stay single spaces.
                    broken.append(group["id"])
                    if len(found) == len(apps):
                        left.append({"group": space["group"]["name"],
                                     "reason": "not created: Flow could not arrange its apps as the Group; "
                                               "they stay open as spaces of their own"})
                    continue
            opened.append(space)
        if broken:
            group_store.write(state / "groups.json", [g for g in registered if g["id"] not in broken])
    pins_report = []
    for space in sorted((s for s in report["open"] if s.get("pin")), key=lambda s: s["pin"]):
        name = space["group"]["name"] if space.get("group") else space["apps"][0]
        if space not in opened:
            pins_report.append({"space": name, "pinned": False, "reason": "did not open"})
            continue
        if space.get("group"):
            group_id = next(g["id"] for g in created if g["members"] == [snapshot.app_id(d) for d in space["apps"]])
            op, arg = "pin-group", group_id
        else:
            op = "pin"
            arg = str(next(w["id"] for w in live if w.get("app_id") == snapshot.app_id(space["apps"][0])
                           and w.get("workspace_id") == workspace["id"]))
        try:
            # As flow-spaces runs an action: session.lock held, and run_locked takes spaces.lock itself.
            with (state / "session.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if spaces.snapshot()[0]["id"] != workspace["id"]:
                    raise ValueError("Workspace changed")
                spaces.run_locked(state, op, arg, emit=False)
            pins_report.append({"space": name, "pinned": True})
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            pins_report.append({"space": name, "pinned": False, "reason": str(exc)})
    message = f"Imported {len(opened)} of {len(report['open'])} spaces onto a new workspace."
    if left:
        message += " Left out: " + "; ".join(f"{e.get('group') or e.get('app')}: {e['reason']}" for e in left) + "."
    unpinned = [p for p in pins_report if not p["pinned"]]
    if unpinned:
        message += " Not pinned: " + "; ".join(f"{p['space']}: {p['reason']}" for p in unpinned) + "."
    if notes:
        message += " " + "; ".join(notes) + "."
    return {"message": message, "acted": True, "workspace": target["idx"], "opened": opened, "left_out": left,
            "pins": pins_report, "notes": notes}


def main():
    path = state_path()
    op = sys.argv[1] if len(sys.argv) > 1 else "status"
    if op in ("export", "preview", "import"):
        import snapshot
        needed = {"export": 3, "preview": 3, "import": 4}[op]
        if len(sys.argv) != needed:
            raise ValueError({"export": "Name a new file to export to", "preview": "Name a snapshot file to preview",
                              "import": "Name the snapshot file and the confirmation from its preview"}[op])
        if op == "export":
            print(json.dumps(export_snapshot(path.parent, sys.argv[2])))
            return
        with open(sys.argv[2], "rb") as source:
            data = snapshot.parse(source.read(snapshot.MAX_BYTES + 1))  # parse refuses more than MAX_BYTES
        if op == "preview":
            with flow_locks(path.parent):
                print(json.dumps(import_plan(path.parent, data, spaces.data_dirs())[0]))
            return
        print(json.dumps(import_snapshot(path.parent, data, sys.argv[3], spaces.data_dirs())))
        return
    if op in ("auto-start", "auto-save", "auto-ready", "auto-pause", "auto-seen"):
        # Once per Niri instance, at the first shell start that gets this far (one stopped before it, as when the
        # shell's unit restarts it twice at a login, leaves it to the next): after recovery, ADR-0020's daily log
        # notes the places that didn't come back (session/trial_log.py). What the saved session held is read first:
        # recovery may set it aside.
        checked, saved = None, set()
        if op in ("auto-start", "auto-seen") and trial_log.enabled():
            try:
                checked = trial_log.runtime_file("flow-trial-login-"
                                                 + recovery_marker().name.removeprefix("flow-recovery-"))
                saved = trial_log.saved_apps(path) if checked is not None and not checked.exists() else set()
            except Exception as exc:  # noqa: BLE001 — the daily log never fails recovery
                checked = None
                print(f"flow-recovery: the daily log's places not checked: {exc}", file=sys.stderr)
        try:
            answer = automatic(op, path)
        except (ValueError, KeyError, OSError, json.JSONDecodeError, subprocess.SubprocessError):
            if op in ("auto-start", "auto-ready"):  # the shell pauses on its error (autoRecoveryBlocked)
                not_current(path)
            raise
        if op in ("auto-start", "auto-seen"):  # a shell's start, a restart too: the set-aside session it shows
            answer.update(aside_answer(path, answer.get("set_aside", "")))
        if checked is not None:
            try:
                os.close(os.open(checked, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))  # one shell start checks
                trial_log.login_check(path.parent, saved, answer, op == "auto-start")
            except FileExistsError:
                pass  # checked already, by an earlier start or one beside this
            except Exception as exc:  # noqa: BLE001 — the daily log never fails recovery's answer
                print(f"flow-recovery: the daily log's places not checked: {exc}", file=sys.stderr)
        print(json.dumps(answer))
        return
    if op == "dismiss":
        if len(sys.argv) != 3:
            raise ValueError("Name the set-aside saved session to dismiss")
        print(json.dumps(dismiss(path, sys.argv[2])))
        return
    if op == "status":
        print(json.dumps({"saved": path.exists()}))
        return
    if op == "restore" and len(sys.argv) > 3:
        raise ValueError("Restore reads session.json or one set-aside saved session")
    if op == "open-group" and len(sys.argv) != 3:
        raise ValueError("Name the Group to open")
    source = set_aside_source(path, sys.argv[2]) if op == "restore" and len(sys.argv) == 3 else path
    here = source != path
    # Open all: a Group's apps reopened as recovery reopens a pinned Group at login, from the Group alone
    # (pinned_session), never from the saved session.
    grouping = op == "open-group"
    if op in ("save", "rename-group", "restore", "open-group"):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (path.parent / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with (path.parent / "spaces.lock").open("a") as spaces_lock:
                fcntl.flock(spaces_lock, fcntl.LOCK_EX)
                registered = group_store.load(path.parent)
                if op == "save":
                    result = save_locked(path)
                    if not saving_stopped():  # a deliberate save, as main reopened it; paused, auto-ready marks it
                        mark_current(path)
                    del result["written"]
                    print(json.dumps(result))
                elif op == "rename-group":
                    if len(sys.argv) != 4:
                        raise ValueError("Group name and ID are required")
                    group_store.rename(registered, sys.argv[2], sys.argv[3])
                    group_store.write(path.parent / "groups.json", registered)
                    print(json.dumps({"message": "Group renamed"}))
                else:
                    workspace, windows = spaces.snapshot()
                    original_snapshot = None if grouping else source.read_bytes()
                    data = None if grouping else group_store.rename_deep(json.loads(original_snapshot))
                    dirs = (os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"), *os.environ.get("XDG_DATA_DIRS", "/run/current-system/sw/share:/usr/share").split(":"))
                    pins_path = path.parent / "spaces.json"
                    pins = pin_store.read(pins_path)[0]
                    pinned_apps(pins)
                    session = spaces.session_id()
                    display, connected = focused_display(workspace, path.parent)
                    if grouping:
                        data = pinned_session(path.parent, display, sys.argv[2])
                        if not data:
                            raise ValueError("Not every app of this Group is installed; nothing was opened")
                        # Opened only with none of its apps open anywhere: an open window of one would be taken
                        # into the Group, though the user opened it for something else.
                        if any(w.get("app_id") in {e["app_id"] for e in data["windows"]} for w in windows):
                            raise ValueError("An app of this Group is open; open its other apps from Spaces")
                    if data.get("display") and data["display"] != display and data["display"] in connected:
                        raise ValueError("This session was saved on another connected display; "
                                         "focus that display to restore it")
                    started_from = workspace
                    if here:
                        # Work is open (that is why it was set aside): reopened on the display's empty workspace.
                        workspaces, windows = spaces.query("Workspaces", "Windows")
                        target = empty_workspace(workspace, windows, workspaces, "reopened")
                        if target["id"] != workspace["id"]:
                            spaces.command("action", "focus-workspace", target["idx"])
                        workspace, windows = spaces.snapshot()
                        if workspace["id"] != target["id"] or any(w.get("workspace_id") == target["id"] for w in windows):
                            back_to(started_from, target)
                            raise ValueError("The empty workspace did not come into focus empty; nothing was reopened")
        if op in ("restore", "open-group"):
            def checked_locked():
                """Niri's focused workspace and windows, if the saved session, Groups and pins are as recovery
                left them. Under Flow's locks, which the caller holds."""
                now_groups = group_store.load(path.parent)
                now_pins = pin_store.read(pins_path)[0]
                pinned_apps(now_pins)
                current = spaces.snapshot()
                if ((original_snapshot is not None and source.read_bytes() != original_snapshot)
                        or not groups_unchanged_or_focused(registered, now_groups, *current)
                        or not pins_unchanged_or_rebound(pins, now_pins, session, current[1], current[0], now_groups)):
                    raise ValueError("Session, Groups or pinned spaces changed; session recovery stopped")
                return current

            def checked_state():
                with flow_locks(path.parent):
                    return checked_locked()

            def bind(groups_found, pins_found, ours=()):
                """Bind the windows recovery found to their Groups and app pins in this Niri session (restore's
                ``bind``): in groups.json and spaces.json, and in what each later check compares them with. ``ours``:
                the windows recovery restored. A Group or pin bound in this Niri session to an open window that is
                not recovery's (the user's) stays with it: recovery never takes it from them, and names it. A Group with a member
                missing is not bound to the rest, and is named."""
                kept = []
                with flow_locks(path.parent):
                    _, live = checked_locked()
                    others = {w.get("id") for w in live if w.get("id") not in set(ours)}

                    def held(bound_in, bound_ids):
                        return bound_in == session and bool(set(bound_ids) & others)
                    now_groups = group_store.load(path.parent)
                    now_pins, displays = pin_store.read(pins_path)
                    groups_to_bind, pins_to_bind = {}, {}
                    for group in now_groups:
                        found = groups_found.get(group.get("id"))
                        if not found or not set(found) <= set(group["members"]):
                            continue
                        bound = group.get("bound") or {}
                        if bound.get("session") == session and bound.get("windows") == found:
                            continue  # bound to these windows already (a choice the user made stays marked)
                        if held(bound.get("session"), (bound.get("windows") or {}).values()):
                            kept.append(f"Group {group.get('label') or ' + '.join(group['members'])}: not rebuilt, as "
                                        "it holds open windows recovery did not open; the reopened ones are spaces "
                                        "of their own")
                            continue
                        if set(found) != set(group["members"]):
                            kept.append(f"Group {group.get('label') or ' + '.join(group['members'])}: not rebuilt, as "
                                        "not every member came back")
                            continue
                        groups_to_bind[group["id"]] = found
                    for pin in now_pins:
                        found = pins_found.get(pin.get("id"))
                        if found is None:
                            continue
                        if held(pin.get("session"), [pin.get("window_id")]):
                            kept.append(f"{pin.get('app_id')}: its pin holds an open window recovery did not open; "
                                        "the reopened one is a space of its own")
                            continue
                        pins_to_bind[pin["id"]] = found
                    for group in now_groups + registered:
                        if group.get("id") in groups_to_bind:
                            group["bound"] = {"session": session, "windows": dict(groups_to_bind[group["id"]])}
                    group_pins = False
                    for pin in now_pins + pins:
                        if pin.get("id") in pins_to_bind:
                            pin["session"], pin["window_id"] = session, pins_to_bind[pin["id"]]
                        bound = groups_to_bind.get(pin.get("group_id")) if "members" in pin else None
                        if bound and all(app in bound for app in pin["members"]):
                            # A Group pin goes with its Group, in member order, as the controller's refresh binds
                            # it once the Group is rebuilt: done here, that refresh is no change under recovery.
                            ids = [bound[app] for app in pin["members"]]
                            pin["session"], pin["window_id"], pin["window_ids"] = session, ids[0], ids
                            group_pins = True
                    if groups_to_bind:
                        group_store.write(path.parent / "groups.json", now_groups)
                    if pins_to_bind or group_pins:
                        pin_store.write(pins_path, now_pins, displays)
                return kept
            launched = []  # tried
            # Launches gio reported done: their windows may land anywhere, or come late, so any keeps the record.
            # One gio reports failed is taken to have opened nothing: reasoned from GLib, not checked live
            # (g_desktop_app_info launch reports spawn errors at once; D-Bus activation returns without waiting).
            started = []
            record = source.with_name(source.name + REOPENED)

            def launch(desktop):
                current, _ = checked_state()
                if current["id"] != workspace["id"]:
                    raise ValueError("Workspace changed; session recovery stopped")
                if here and not launched:
                    try:
                        recorded = write_record(record, "started", "a reopen started", first=True)
                    except FileExistsError:
                        raise Recorded(f"Another reopen of {source.name} started first; nothing was reopened here, "
                                       "and that one is left to it") from None
                    if not recorded:
                        raise ValueError(f"Could not record the reopen beside {source.name}; nothing was reopened")
                launched.append(desktop)
                subprocess.run(app_command(["gio", "launch", str(desktop)]), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                started.append(desktop)

            def nothing_started():
                """Every launch failed: nothing opened, so the reopen may be tried again; the user back too."""
                record.unlink(missing_ok=True)
                launched.clear()
                back_to(started_from, workspace)
            # A set-aside session may predate Groups registered since: only those it saved are its own, as an
            # import passes only the Groups it created.
            saved_ids = {g.get("id") for g in data.get("groups") or [] if isinstance(g, dict)}
            try:
                report, count = restore(data, workspace, windows, dirs, launch, checked_state, spaces.command,
                                        pinned=pinned_apps(pins), session=session, pinned_groups=pins,
                                        registered=[g for g in registered if g.get("id") in saved_ids] if here else registered,
                                        display=display, here=here, wait=time.sleep, bind=bind)  # read now: tests stub it
            except Exception as exc:  # noqa: BLE001 — for a reopen, whatever stopped it is told with what opened
                if not here:
                    raise
                why = (str(exc) or type(exc).__name__).rstrip(".")
                if started:
                    write_record(record, "stopped", f"stopped: {why}")
                elif launched:
                    nothing_started()
                elif not isinstance(exc, Recorded):  # refused before opening anything: the user back where they were
                    back_to(started_from, workspace)  # (not when another reopen took it: that workspace is its own)
                # Settings offers Reopen it again only if nothing was tried: a second run would open those twice.
                print(json.dumps({"error": why + ".", "launched": len(launched),
                                  **({"recorded": True} if isinstance(exc, Recorded) else {})}))
                sys.exit(1)
            failures = [line for line in report if not isinstance(line, Notice)]  # notices: every window is back
            notices = [str(line) for line in report if isinstance(line, Notice)]
            done = (f"Reopened {count} of {len(data['windows'])} windows on an empty workspace." if here
                    else f"Opened {count} of {len(data['windows'])} apps." if grouping
                    else f"Restored {count} windows.")
            if here and launched and not started:
                nothing_started()
            elif here and launched:
                # If this cannot be written, ``started`` stays, and still refuses a second reopen.
                write_record(record, "partial" if failures else "complete",
                             done.removesuffix(" on an empty workspace.").lower())
            elif here:
                back_to(started_from, workspace)
            # Complete: every saved window is back. Settings offers a set-aside session until then, or until
            # anything was launched; once it is complete, Settings shows the next one there is (``"aside"``).
            print(json.dumps({"message": done + (" " + "; ".join(report) if report else ""), "complete": not failures,
                              **({"notices": notices} if notices else {}),
                              "launched": len(launched), **(aside_answer(path) if here else {})}))
        return
    raise ValueError("Unknown recovery action")


if __name__ == "__main__":
    # A shell restart does not end this action, but it closes the pipes it prints to (session/orphan_io.py).
    kept = orphan_io.guard()
    code = 0
    try:
        main()
    except (ValueError, KeyError, OSError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"error": str(exc), **({"recorded": True} if isinstance(exc, Recorded) else {})}))
        code = 1
    finally:
        orphan_io.finish(kept)
    sys.exit(code)
