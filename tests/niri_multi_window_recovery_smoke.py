#!/usr/bin/env python3
"""Several windows of one app, on the installed system, after a log out and back in: every window comes back.

Two Kate windows and two foot windows, Kate's first and foot's first stacked as the Group *Notes*, the others
spaces of their own; foot's second window pinned, which puts it first: ``[foot] [Kate, foot] [Kate]``. Automatic saving saves all four (it used
to pause at a second window of one app), and automatic recovery at the next login reopens all four, rebuilds the
Group from one window of each app and binds it to them, and binds foot's pin to its second window, leaving the
others spaces of their own. While recovery opens foot's second window, the resident controller has bound the pin to
foot's first, the only one then: recovery must not take that for the user's edit.

Phases, one command each, sharing a run folder, with the helpers of ``niri_reboot_pins_smoke.py`` (beside this
file), whose state handling this follows:

- ``prepare RUN --kate KATE``: backs up the real Flow state, settings file and recovery markers into RUN, empties the
  state folder, turns automatic recovery on, and adds a desktop entry for Kate (from the store path given, with its
  configuration and data in RUN, so the real home gets none). Opens the four windows from their desktop entries as
  Flow does, stacks Kate's first over foot's first, makes them a Group, pins foot's second window and waits for the
  controller's automatic save. Checks the baseline.
- ``logout RUN``: stops the shell, takes the recovery setting out of the settings file (recovery after it is the
  default's), ends the Niri session and restarts the display manager, which logs in again.
- ``check RUN``: waits for automatic recovery and checks the four windows, the Group and its binding, and the save
  after it.
- ``put-back RUN``: closes the test's windows and puts the real state, settings, desktop entry and markers back
  byte for byte (``niri_reboot_pins_smoke.put_back``).

Run it in the guest as the session's user; with ``--screen-lock PATH`` each phase holds that lock. Kate, as shipped,
does not reopen its own windows: recovery starts it twice. Its windows come back empty, as
"Welcome — Kate": what was in them comes back only where an app reopens it itself. Prints one JSON line per check;
exits 1 at the first that fails.
"""

import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import niri_reboot_pins_smoke as base  # noqa: E402
from niri_reboot_pins_smoke import Failed, check, wait_for, niri, read, ipc, load, recovery  # noqa: E402

KATE, FOOT = "org.kde.kate", "foot"
NAMES = {KATE: "kate", FOOT: "foot"}
GROUP_LABEL = "Notes"
# Left to right, by app, before the pin: the Group (Kate over foot), then Kate's second window, then foot's.
STACKED = [["kate", "foot"], ["kate"], ["foot"]]
# Pinned, foot's second window goes first, as Flow puts pinned spaces.
COLUMNS = [["foot"], ["kate", "foot"], ["kate"]]


def columns():
    """The focused workspace's tiled windows, column by column, by app: [["kate", "foot"], ["kate"], ...]."""
    focused = next(w for w in read("workspaces") if w["is_focused"])
    placed = sorted((w["layout"]["pos_in_scrolling_layout"], NAMES.get(w.get("app_id"), f"other:{w.get('app_id')}"))
                    for w in read("windows") if w["workspace_id"] == focused["id"] and not w["is_floating"]
                    and w["layout"].get("pos_in_scrolling_layout"))
    found = {}
    for (column, _), name in placed:
        found.setdefault(column, []).append(name)
    return [found[c] for c in sorted(found)]


def in_column(column):
    """The IDs of the focused workspace's windows in ``column``, top to bottom."""
    focused = next(w for w in read("workspaces") if w["is_focused"])
    return [w["id"] for w in sorted((w for w in read("windows") if w["workspace_id"] == focused["id"]
                                     and not w["is_floating"] and (w["layout"].get("pos_in_scrolling_layout")
                                                                   or [0])[0] == column),
                                    key=lambda w: w["layout"]["pos_in_scrolling_layout"][1])]


def test_windows(_run):
    return [w for w in read("windows") if w.get("app_id") in NAMES]


def open_window(app):
    """One more window of ``app``, opened from its desktop entry as Flow opens apps."""
    count = sum(w.get("app_id") == app for w in read("windows"))
    base.launch(base.desktop_file(app))
    wait_for(lambda: sum(w.get("app_id") == app for w in read("windows")) > count, f"a new window of {app}",
             timeout=30)
    newest = max((w for w in read("windows") if w.get("app_id") == app), key=lambda w: w["id"])
    niri("action", "focus-window", "--id", newest["id"])
    return newest["id"]


def saved_shape():
    return [(e.get("app_id"), e.get("column"), bool(e.get("group")), bool(e.get("pin")))
            for e in load("session.json")["windows"]]


# The Group's two marked, and foot's second window pinned: an app pin with a second window of its app.
EXPECTED = [(FOOT, 1, False, True), (KATE, 2, True, False), (FOOT, 2, True, False), (KATE, 3, False, False)]


def foot_pin():
    return [p for p in load("spaces.json")["pins"] if p.get("app_id") == FOOT and "members" not in p]


def group():
    return next(g for g in load("groups.json")["groups"] if g.get("label") == GROUP_LABEL)


def verify(how, session):
    wait_for(lambda: columns() == COLUMNS, lambda: f"{how}: columns {COLUMNS}, have {columns()}", timeout=60)
    check(f"{how}: two Kate and two foot windows: the pinned foot, Kate's first over foot's first, Kate's second, no other window",
          True, str(columns()))
    stacked = in_column(2)
    found = group()
    check(f"{how}: the Group keeps its members, in order", found["members"] == [KATE, FOOT], json.dumps(found))

    def bound():
        b = group().get("bound") or {}
        return b if b.get("session") == session and sorted(b.get("windows", {}).values()) == sorted(stacked) else None
    try:
        binding = wait_for(bound, f"{how}: the Group bound to the stacked windows", timeout=20)
    except Failed:
        binding = None
    check(f"{how}: the Group is bound to the stacked windows in this Niri session, not to the others of its apps",
          binding is not None, json.dumps(group().get("bound")))

    pinned = in_column(1)

    def pin_bound():
        found_pins = foot_pin()
        return (found_pins if len(found_pins) == 1 and found_pins[0].get("session") == session
                and [found_pins[0].get("window_id")] == pinned else None)
    try:
        wait_for(pin_bound, f"{how}: foot's pin bound to its second window", timeout=20)
    except Failed:
        pass
    check(f"{how}: foot's pin is bound to foot's second window in this Niri session, not to the Group's foot",
          pin_bound() is not None, json.dumps(foot_pin()))

    def shown():
        view = json.loads(ipc("spaces_view"))
        groups = [s.get("group_id") for s in view["spaces"] if s.get("group_id")]  # a space's own ID is opaque
        return groups, [p["window_ids"] for p in view["pins"]]
    want = ([found["id"]], [pinned])
    wait_for(lambda: shown() == want, lambda: f"{how}: the shell to show {want}, it shows {shown()}", timeout=20)
    check(f"{how}: the shell shows the Group once and foot's pin on its second window; the others are spaces of "
          "their own", True)
    check(f"{how}: no Flow error in the shell", ipc("spaces_error") == "", ipc("spaces_error"))
    wait_for(lambda: saved_shape() == EXPECTED,
             lambda: f"{how}: session.json to hold {EXPECTED}, it holds {saved_shape()}", timeout=90, step=0.5)
    check(f"{how}: session.json holds all four windows, the Group's two marked", True, str(saved_shape()))
    state = recovery()
    check(f"{how}: automatic saving on and not paused", state["setting"] and not state["paused"], json.dumps(state))


def screenshot(run, name):
    niri("action", "focus-column-first")
    niri("action", "focus-column-right")  # the middle column in the middle, so Overview shows all three
    niri("action", "open-overview")
    time.sleep(1.5)
    base.subprocess.run(["grim", str(run / name)], check=False, timeout=30)
    niri("action", "close-overview")
    time.sleep(0.5)


def prepare(run, kate):
    kate = Path(kate).resolve()
    if (run / "record.json").exists():
        raise Failed(f"{run} holds an earlier run: put it back first (put-back {run})")
    if base.subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode:
        raise Failed("The installed shell, the flow-shell unit, must be running")
    if read("windows"):
        raise Failed("No window may be open: the log out would close it")
    entry = base.applications() / f"{KATE}.desktop"
    if entry.exists() or not base.desktop_file(FOOT) or not (kate / "bin/kate").exists():
        raise Failed("A Kate desktop entry exists already, foot's is missing, or there is no Kate at the path given")
    state, settings = base.state_folder(), base.settings_file()
    run.mkdir(parents=True, exist_ok=True)
    start = next(w for w in read("workspaces") if w["is_focused"])
    record = {"phase": "backing up", "created": time.time(), "boot": base.boot_id(), "session": base.niri_session(),
              "state": str(state), "state_existed": state.exists(), "settings": str(settings),
              "settings_existed": settings.exists(), "entries": [str(entry)],
              "markers": sorted(p.name for p in base.runtime().glob("flow-recovery-*")),
              "start": [start["output"], start["idx"]]}
    base.write_record(run, record)
    base.stop_shell()
    backup = run / "backup"
    base.shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir()
    if state.exists():
        base.shutil.copytree(state, backup / "flow", symlinks=True)
    if settings.exists():
        base.shutil.copy2(settings, backup / "flow-settings.ini")
    for name in record["markers"]:
        base.shutil.copy2(base.runtime() / name, backup / name)
    record["phase"] = "backed up"
    base.write_record(run, record)
    for name in record["markers"]:
        (base.runtime() / name).unlink(missing_ok=True)
    base.shutil.rmtree(state, ignore_errors=True)
    state.mkdir(mode=0o700, parents=True)
    text = settings.read_text() if settings.exists() else "[General]\n"
    text = base.re.sub(r"(?m)^(autoRecovery|sessionRecovery)=.*\n?", "", text)
    # As the F-003 smoke: each restart takes the key out again (base.without_recovery_key), so the default decides.
    lines = "[General]\nautoRecovery=false\nsessionRecovery=true\n"
    text = text.replace("[General]\n", lines, 1) if "[General]\n" in text else lines + text
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(text)
    for folder in ("kate-config", "kate-data"):
        (run / folder).mkdir(exist_ok=True)
    base.applications().mkdir(parents=True, exist_ok=True)
    entry.write_text("[Desktop Entry]\nType=Application\nName=Kate\n"
                     f"Exec=env XDG_CONFIG_HOME={run}/kate-config XDG_DATA_HOME={run}/kate-data {kate}/bin/kate -b %U\n")

    base.subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=True, timeout=60)
    base.wait_for_session(timeout=60)
    wait_for(lambda: (lambda r: r["setting"] and not r["paused"] and not r["working"])(recovery()),
             lambda: f"automatic recovery ready: {recovery()}", timeout=30)
    check("prepare: the installed shell runs with automatic recovery on, ready", True)
    first = open_window(KATE)
    open_window(FOOT)
    open_window(KATE)
    open_window(FOOT)
    wait_for(lambda: columns() == [["kate"], ["foot"], ["kate"], ["foot"]], lambda: f"four in a row, have {columns()}")
    niri("action", "focus-window", "--id", first)
    base.spaces("stack")
    wait_for(lambda: columns() == STACKED, lambda: f"Kate over foot, have {columns()}")
    group_id = next(s["group_id"] for s in base.spaces("create-group")["spaces"] if s.get("group_id"))
    renamed = base.subprocess.run(["flow-recovery", "rename-group", group_id, GROUP_LABEL], text=True,
                                  stdout=base.subprocess.PIPE, timeout=60)
    if renamed.returncode or "error" in json.loads(renamed.stdout):
        raise Failed(f"rename-group: {renamed.stdout}")
    niri("action", "focus-window", "--id", in_column(3)[0])
    base.spaces("pin")
    wait_for(lambda: columns() == COLUMNS, lambda: f"the pinned foot first, have {columns()}")
    base.spaces("refresh")
    wait_for(lambda: (state.joinpath("session.json").exists() and saved_shape() == EXPECTED),
             lambda: "the automatic save of all four windows: " + (
                 str(saved_shape()) if state.joinpath("session.json").exists() else "none yet"), timeout=90, step=0.5)
    check("prepare: the controller's automatic save holds all four windows, foot's second one pinned, with no pause", not recovery()["paused"],
          str(saved_shape()))
    verify("before the restart", base.niri_session())
    screenshot(run, "1-before.png")
    record["phase"] = "prepared"
    record["group"] = group_id
    record["checked"] = {"boot": base.boot_id(), "session": base.niri_session()}
    base.write_record(run, record)
    return {"result": "prepared", "group": group_id}


def check_after(run):
    record = base.read_record(run)
    if record["phase"] != "logging out":
        raise Failed(f"The run's phase is {record['phase']!r}, not 'logging out'")
    started = time.monotonic()
    session = base.niri_session()
    check("relogin: the same boot, a new Niri session",
          base.boot_id() == record["checked"]["boot"] and session != record["checked"]["session"], session)

    def recovered():
        state = recovery()
        if state["paused"] and state["message"] and not state["working"]:
            raise Failed(f"relogin: automatic recovery paused: {state['message']}")
        return state["setting"] and not state["paused"] and not state["working"] and state
    state = wait_for(recovered, lambda: f"relogin: automatic recovery to finish: {recovery()}", timeout=120, step=0.5)
    check("relogin: automatic recovery finished on its own, complete", True,
          f"{time.monotonic() - started:.0f} s after this check started; {state['message']}")
    check("relogin: the Group is the one saved", group()["id"] == record["group"], json.dumps(group()))
    titles = sorted(w.get("title") for w in test_windows(run))
    verify("relogin", session)
    screenshot(run, "2-after-relogin.png")
    record["phase"] = "checked relogin"
    record["checked"] = {"boot": base.boot_id(), "session": session}
    base.write_record(run, record)
    return {"result": "pass", "system": base.os.readlink("/run/current-system"), "titles": titles}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--screen-lock", help="hold this lock file while the phase runs")
    phases = parser.add_subparsers(dest="phase", required=True)
    for name in ("prepare", "logout", "check", "put-back"):
        phase = phases.add_parser(name)
        phase.add_argument("run", type=Path)
        if name == "prepare":
            phase.add_argument("--kate", required=True, help="Kate's store path")
    args = parser.parse_args()
    lock = base.held(args.screen_lock) if args.screen_lock else None
    if args.phase == "check":
        base.wait_for_session()
    else:
        base.session_environment()
    run = args.run.expanduser().resolve()
    base.test_windows = test_windows  # put_back closes this test's windows
    result = {"prepare": lambda: prepare(run, args.kate),
              "logout": lambda: base.logout(run),
              "check": lambda: check_after(run), "put-back": lambda: base.put_back(run)}[args.phase]()
    print(json.dumps({**result, "niri": niri("version").strip()}), flush=True)
    del lock


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, StopIteration, base.subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Multi-window recovery test failed: {exc}", file=sys.stderr)
        sys.exit(1)
