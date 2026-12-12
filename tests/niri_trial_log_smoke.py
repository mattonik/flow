#!/usr/bin/env python3
"""ADR-0020's daily log on the installed system: what ``flow-trial-log today`` says after real events.

``run RUN`` backs up the real Flow state, settings file, recovery markers and the log's marks into RUN (as
tests/niri_reboot_pins_smoke.py does), empties the state folder, turns recovery on, and opens two stand-in apps
(Foot running ``cat``, so nothing private is on screen), Draw and Notes, each pinned. Then, checking the day's line
after each step:

1. a hand resize: Super held and the right button dragged from Draw's right third, 120 px left, through a real keyboard
   (uinput) and Niri's virtual pointer. Rearrangements: ``1: Draw``. Super+2 and Super+1 then focus the places,
   which scrolls the row, and Flow moves Draw's place after Notes and back (``flow-spaces right`` and ``left``):
   Flow's own layout, still 1.
2. a shell crash: the shell's main process killed by SIGKILL (``systemctl --user kill --kill-whom=main``); its unit
   restarts it. Crashes: ``1: shell (killed by SIGKILL; back in N s)``.
3. an app crash: Draw's process killed by SIGSEGV, which dumps core; Super+1 opens Draw again in its place. Crashes:
   ``2: …, Draw (SIGSEGV; place Draw back)`` (the app by its entry's name).
4. a log out with a place removed: Notes' desktop entry is taken away, Niri quits and the display manager logs in
   again; automatic recovery cannot open Notes. Lost places: ``flow-trial-notes (after log out, …)``, named by its
   desktop ID as its entry is gone (the places with no window, as Niri shows them, must be what the log names).
   Crashes stay 2 (the session ended cleanly, though the shell exits 255 when Niri goes) and Rearrangements 1
   (recovery's moves are Flow's).
5. ``add --missed no --comfort 4`` and ``export``: the line and RUN/log.md carry them.

Whatever happens, the windows are closed and the real state, settings, desktop entries and markers put back byte
for byte (the real ``session.json.current`` removed, as any pause does, since the Niri session is new); the
``trial`` folder the restarted shell's unit then writes in the real state is removed when the backup had none.

``--neutralise NAME`` first copies the installed session Python (the store path every Flow wrapper puts on
PYTHONPATH) into RUN, changes one thing in its trial_log.py, removes its ``__pycache__``, checks the change took, and
bind-mounts the copy over the store path for the run (``sudo -n mount --bind``; unmounted before the shell starts
again at put-back). NAME is one of ``rearrangements``, ``flow-made``, ``shell-crash``, ``app-crash``, ``back`` (a
crash's place back only by another app) and ``lost``: each must make the run fail at its own step.

``put-back RUN`` puts back a run that stopped before its own put-back. ``tests/run_trial_log_smoke.sh`` runs this from
the host. The guest must have Flow installed with ``services.flow.trialLog.enable``, one display, no window open,
and ``sudo -n`` for the display manager, uinput and mount. Prints one JSON line per check; exits 1 at the first
that fails.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import niri_reboot_pins_smoke as base  # noqa: E402
from niri_reboot_pins_smoke import Failed, check, niri, read, wait_for  # noqa: E402

APPS = {"draw": "flow-trial-draw", "notes": "flow-trial-notes"}
TITLES = {"draw": "Draw", "notes": "Notes"}
NAMES = {app: name for name, app in APPS.items()}
LINE = re.compile(r"^\| (\S+) \| Floe \| (.*?) \| (.*?) \| (.*?) \| (.*?) \| (.*?) \| (.*?) \|$")
# What each neutralisation changes in the installed trial_log.py, and a probe that says, run against it, whether
# the change is in force (prints "neutralised" or "intact").
NEUTRALISE = {
    "rearrangements": ("            if after.get(\"id\") in self.places:\n",
                       "            if after.get(\"id\") in self.places and False:\n",
                       "r = trial_log.Rearrangements(); r.places = {1: 'A'}\n"
                       "w = lambda s: {'id': 1, 'workspace_id': 1, 'layout': {'tile_size': s, 'pos_in_scrolling_layout': [1, 1]}}\n"
                       "r.changes([(w([1, 1]), w([2, 1]))], 100.0, lambda: False)\n"
                       "print('intact' if r.due(200.0) else 'neutralised')"),
    "flow-made": (" or now - self.opened < SETTLE or flow_made():",
                  " or now - self.opened < SETTLE:",
                  "r = trial_log.Rearrangements(); r.places = {1: 'A'}\n"
                  "w = lambda s: {'id': 1, 'workspace_id': 1, 'layout': {'tile_size': s, 'pos_in_scrolling_layout': [1, 1]}}\n"
                  "r.changes([(w([1, 1]), w([2, 1]))], 100.0, lambda: True)\n"
                  "print('neutralised' if r.due(200.0) else 'intact')"),
    "shell-crash": ("    if result in (\"\", \"success\"):\n",
                    "    if result in (\"\", \"success\") or True:\n",
                    "print('intact' if trial_log.unit_stopped('x', {'SERVICE_RESULT': 'signal'}) else 'neutralised')"),
    "app-crash": ("        if str(entry.get(\"COREDUMP_PID\")) == str(pid):\n",
                  "        if str(entry.get(\"COREDUMP_PID\")) == str(pid) and False:\n",
                  "print('intact' if trial_log.find_core_dump(7, 0, lambda: '{\"COREDUMP_PID\": \"7\", "
                  "\"COREDUMP_SIGNAL_NAME\": \"SIGSEGV\"}') else 'neutralised')"),
    "back": ("e.get(\"app\") == event.get(\"app\")\n",
             "e.get(\"app\") == \"neutralised\"\n",
             "c = trial_log.crashes([{'t': 1, 'kind': 'app-crash', 'app': 'a', 'pid': 7, 'place': 'P', 'pin': 'p'},\n"
             "                       {'t': 2, 'kind': 'place-back', 'pin': 'p', 'app': 'a'}], name=lambda a: a)\n"
             "print('intact' if c == ['a (crashed; place P back)'] else 'neutralised')"),
    "lost": ("lost=[p[\"name\"] for p in expected if not p[\"open\"]]",
             "lost=[p[\"name\"] for p in expected if not p[\"open\"] and False]",
             "import pathlib, sys\n"
             "e = trial_log.login_check(pathlib.Path(sys.argv[1]), {'a'}, {}, True, "
             "{'p': {'name': 'P', 'open': False, 'apps': ['a']}}, 'b')\n"
             "print('intact' if e and e.get('lost') else 'neutralised')"),
}


# The run ---------------------------------------------------------------------------------------------------------

def ours():
    return [w for w in read("windows") if w.get("app_id") in NAMES]


def window(name):
    found = [w for w in read("windows") if w.get("app_id") == APPS[name]]
    if len(found) != 1:
        raise Failed(f"{name}: {len(found)} windows of {APPS[name]}, not one")
    return found[0]


def focused_name():
    ident = next(w for w in read("workspaces") if w["is_focused"])["active_window_id"]
    return next((NAMES[w["app_id"]] for w in ours() if w["id"] == ident), None)


def open_app(name):
    base.launch(base.applications() / f"{APPS[name]}.desktop")
    wait_for(lambda: any(w["app_id"] == APPS[name] for w in read("windows")), f"a window of {APPS[name]}", timeout=30)
    wait_for(lambda: focused_name() == name, f"{name} to take focus", timeout=10)


def focus(name):
    niri("action", "focus-window", "--id", window(name)["id"])
    wait_for(lambda: focused_name() == name, f"focus on {name}")


def trial_log(*args):
    done = subprocess.run(["flow-trial-log", *args], text=True, capture_output=True, timeout=60)
    if done.returncode:
        raise Failed(f"flow-trial-log {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def line():
    """The day's line, as fields: date, build, rearrangements, lost places, crashes, missed, comfort."""
    text = trial_log("today").strip()
    found = LINE.match(text)
    if not found:
        raise Failed(f"flow-trial-log today printed no line of the log: {text!r}")
    return dict(zip(("date", "build", "rearrangements", "lost", "crashes", "missed", "comfort"), found.groups()),
                text=text)


def settles(field, test, label, timeout=45):
    """Waits for the day's ``field`` to pass ``test``; checks it, with the line as the detail."""
    seen = {}

    def ok():
        seen.update(line())
        return test(seen[field])
    try:
        wait_for(ok, label, timeout=timeout, step=1)
    except Failed:
        check(label, False, seen.get("text", ""))
    check(label, True, seen["text"])
    return seen


def prepare(run):
    if (run / "record.json").exists():
        raise Failed(f"{run} holds an earlier run: put it back first (put-back {run})")
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode:
        raise Failed("The installed shell, the flow-shell unit, must be running")
    if not shutil.which("flow-trial-log"):
        raise Failed("flow-trial-log is not installed: services.flow.trialLog.enable is off, or Flow is older")
    if read("windows"):
        raise Failed("No window may be open: the log out would close it")
    if len([o for o in read("outputs").values() if o.get("current_mode") is not None]) != 1:
        raise Failed("Connect one display only")
    entries = {app: base.applications() / f"{app}.desktop" for app in APPS.values()}
    if any(p.exists() for p in entries.values()):
        raise Failed("A test desktop entry exists already")
    state, settings = base.state_folder(), base.settings_file()
    run.mkdir(parents=True, exist_ok=True)
    record = {"phase": "backing up", "created": time.time(), "boot": base.boot_id(), "session": base.niri_session(),
              "state": str(state), "state_existed": state.exists(), "settings": str(settings),
              "settings_existed": settings.exists(), "entries": [str(p) for p in entries.values()],
              # Recovery's markers, and the log's mark that a Niri session's places were checked: the test's shell
              # start must be its session's first, on the test's empty state.
              "markers": sorted(p.name for pattern in ("flow-recovery-*", "flow-trial-login-*")
                                for p in base.runtime().glob(pattern)),
              "trial_runtime": sorted(p.name for p in trial_runtime())}
    base.write_record(run, record)
    base.stop_shell()
    backup = run / "backup"
    shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir()
    if state.exists():
        shutil.copytree(state, backup / "flow", symlinks=True)
    if settings.exists():
        shutil.copy2(settings, backup / "flow-settings.ini")
    for name in record["markers"]:
        shutil.copy2(base.runtime() / name, backup / name)
    record["phase"] = "backed up"  # from here on put-back restores
    base.write_record(run, record)

    for name in record["markers"]:
        (base.runtime() / name).unlink(missing_ok=True)
    shutil.rmtree(state, ignore_errors=True)
    state.mkdir(mode=0o700, parents=True)
    text = settings.read_text() if settings.exists() else "[General]\n"
    text = re.sub(r"(?m)^(autoRecovery|sessionRecovery)=.*\n?", "", text)
    lines = "[General]\nsessionRecovery=true\n"
    text = text.replace("[General]\n", lines, 1) if "[General]\n" in text else lines + text
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(text)
    base.applications().mkdir(parents=True, exist_ok=True)
    for app, path in entries.items():
        name = TITLES[NAMES[app]]
        path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec=foot --app-id {app} --title {name} cat\n")

    subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=True, timeout=60)
    base.wait_for_session(timeout=60)
    wait_for(lambda: (lambda r: r["setting"] and not r["paused"] and not r["working"])(base.recovery()),
             lambda: f"automatic recovery ready: {base.recovery()}", timeout=30)
    check("prepare: the installed shell runs, with automatic recovery on and ready, on an empty state", True)
    for name in ("draw", "notes"):
        open_app(name)
    focus("draw")
    base.spaces("pin")
    focus("notes")
    base.spaces("pin")
    pins = [p.get("app_id") for p in base.load("spaces.json")["pins"]]
    check("prepare: Draw and Notes pinned, in that order", pins == [APPS["draw"], APPS["notes"]], json.dumps(pins))
    focus("draw")
    record["phase"] = "prepared"
    base.write_record(run, record)
    first = line()
    check("prepare: the day's line starts with no rearrangement, lost place or crash, and the build",
          (first["rearrangements"], first["lost"], first["crashes"]) == ("0", "0", "0") and first["build"],
          first["text"])
    return record


def drag_draw(run):
    """Super held and the right button dragged from Draw's right third, 120 px left: Niri's interactive resize."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import pointer
    import uinput
    focus("draw")
    niri("action", "focus-column-first")
    time.sleep(0.5)  # the row scrolls to its first column in an animation
    output = next(iter(o for o in read("outputs").values() if o.get("logical")))["logical"]
    before = window("draw")["layout"]["tile_size"]
    devices = uinput.Devices()
    mouse = pointer.Pointer(os.environ, allow_installed_shell=True)
    start = (output["x"] + round(before[0]) - 30, output["y"] + output["height"] // 2)
    path = [("move", start[0] - 12 * i, start[1]) for i in range(1, 11)]
    devices.press("super")
    try:
        mouse.run(("move", *start), ("wait", 80), ("down", "right"),
                  *[part for move in path for part in (("wait", 16), move)], ("wait", 60), ("up", "right"))
    finally:
        devices.release()
        mouse.park()
    wait_for(lambda: window("draw")["layout"]["tile_size"] != before,
             lambda: f"Draw to change size from {before}", timeout=10)
    check("drag: Super and the right button resized Draw", True,
          f"{before} became {window('draw')['layout']['tile_size']}")


def flow_moves():
    """Flow's own layout: Super+2 and Super+1 focus the places, and the row scrolls to each; then Flow moves Draw's
    place after Notes and back (``flow-spaces right`` and ``left``, as the switcher's arrows do), each a move of the
    focused window to another column, which would count were it the user's."""
    base.key(2)
    wait_for(lambda: focused_name() == "notes", "Super+2 to focus Notes")
    base.key(1)
    wait_for(lambda: focused_name() == "draw", "Super+1 to focus Draw")
    pin = next(p["id"] for p in base.load("spaces.json")["pins"] if p.get("app_id") == APPS["draw"])
    columns = lambda: tuple(window(n)["layout"]["pos_in_scrolling_layout"][0] for n in ("draw", "notes"))  # noqa: E731
    before = columns()
    for move, label in (("right", "after Notes"), ("left", "back before Notes")):
        time.sleep(4)  # past the GAP that would merge it with the change before
        base.spaces(move, pin)
        wait_for(lambda: (columns()[0] > columns()[1]) == (move == "right"), f"Flow to move Draw's place {label}")
    check("Flow's moves: Super+2, Super+1, and Draw's place moved after Notes and back by Flow", columns() == before,
          f"columns {before}, then {columns()}")


def shell_pid():
    return int(subprocess.check_output(["systemctl", "--user", "show", "-p", "MainPID", "--value", "flow-shell"],
                                       text=True, timeout=10).strip() or 0)


def kill_shell():
    before = shell_pid()
    subprocess.run(["systemctl", "--user", "kill", "--kill-whom=main", "-s", "SIGKILL", "flow-shell"], check=True,
                   timeout=10)
    wait_for(lambda: shell_pid() not in (0, before)
             and not subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode,
             "the shell's unit to start it again", timeout=30, step=0.5)
    base.wait_for_session(timeout=60)
    check("shell crash: the shell's main process killed by SIGKILL, and its unit started it again", True,
          f"{before} became {shell_pid()}")


def crash_draw():
    pid = window("draw")["pid"]
    os.kill(pid, signal.SIGSEGV)
    wait_for(lambda: not any(w["app_id"] == APPS["draw"] for w in read("windows")), "Draw's window to close")
    check("app crash: Draw's process killed by SIGSEGV, its window gone", True, str(pid))
    base.key(1)
    wait_for(lambda: any(w["app_id"] == APPS["draw"] for w in read("windows")), "Super+1 to open Draw again",
             timeout=30)
    check("app crash: Super+1 opened Draw in its place again", True)


def missing_places():
    """The pinned places with no window, as Niri shows them: what the log must name as lost, by the app's name, or its
    desktop ID when its entry is gone."""
    apps = {w.get("app_id") for w in read("windows")}
    names = {APPS[n]: TITLES[n] if (base.applications() / f"{APPS[n]}.desktop").exists() else APPS[n] for n in APPS}
    return sorted(names[p["app_id"]] for p in base.load("spaces.json")["pins"] if p.get("app_id") not in apps)


def keep_evidence(run):
    """The test's own trial log and Niri's windows (app IDs and places only), kept in the run folder."""
    try:
        for path in sorted((base.state_folder() / "trial").glob("*.jsonl")):
            shutil.copy2(path, run / f"trial-{path.name}")
        (run / "windows.json").write_text(json.dumps(
            [{k: w.get(k) for k in ("id", "app_id", "workspace_id", "is_focused", "layout")} for w in read("windows")],
            indent=1))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(json.dumps({"note": f"evidence not kept: {exc}"}), flush=True)


def logout(run, record):
    """Notes' desktop entry taken away; Niri quits and the display manager logs in again."""
    wait_for(lambda: (base.state_folder() / "session.json").exists()
             and {w.get("app_id") for w in base.load("session.json")["windows"]} >= set(APPS.values())
             and (base.state_folder() / base.CURRENT).exists(),
             "the automatic save to hold Draw and Notes", timeout=90, step=0.5)
    entry = base.applications() / f"{APPS['notes']}.desktop"
    entry.replace(run / entry.name)
    before = base.niri_session()
    record["phase"] = "logging out"
    base.write_record(run, record)
    subprocess.run(["niri", "msg", "action", "quit", "--skip-confirmation"], timeout=10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_for(lambda: subprocess.run(["systemctl", "--user", "is-active", "--quiet", "niri"]).returncode != 0,
             "the Niri session to end", timeout=60, step=0.5)
    subprocess.run(["sudo", "-n", "systemctl", "restart", "display-manager"], check=True, timeout=60)

    def new_session():
        try:
            base.session_environment()
            return base.niri_session() != before
        except (Failed, OSError, subprocess.SubprocessError):
            return False
    wait_for(new_session, "a new Niri session", timeout=120, step=1)
    base.wait_for_session()
    wait_for(lambda: not base.recovery()["working"] and (base.recovery()["paused"] or base.recovery()["setting"]),
             lambda: f"automatic recovery to finish: {base.recovery()}", timeout=120, step=1)
    check("log out: logged in again with Notes' desktop entry gone; recovery finished", True,
          json.dumps(base.recovery()))
    record["phase"] = "logged in again"
    base.write_record(run, record)


def run_test(run):
    record = prepare(run)
    drag_draw(run)
    settles("rearrangements", lambda v: v == "1: Draw", "drag: Rearrangements 1: Draw")
    flow_moves()
    time.sleep(2)  # past SETTLE, when a change is judged
    settles("rearrangements", lambda v: v == "1: Draw", "Flow's own moves: Rearrangements still 1")

    kill_shell()
    settles("crashes", lambda v: re.fullmatch(r"1: shell \(killed by SIGKILL; back in \d+ s\)", v) is not None,
            "shell crash: Crashes 1: shell (killed by SIGKILL; back in N s)")

    crash_draw()
    settles("crashes", lambda v: re.fullmatch(r"2: shell \(killed by SIGKILL; back in \d+ s\), "
                                              r"Draw \(SIGSEGV; place Draw back\)", v) is not None,
            "app crash: Crashes 2: …, Draw (SIGSEGV; place Draw back)", timeout=60)

    logout(run, record)
    # The log checks the places once recovery has answered (the shell's recovery state says paused from the moment a
    # restore starts, so it can't tell): its check, then what Niri shows, which must be what it names.
    settles("lost", lambda v: "(after log out" in v, "log out: the log checked the places after the log out")
    lost = missing_places()
    check("log out: Notes has no window after recovery", APPS["notes"] in lost, json.dumps(lost))
    named = f"{len(lost)}: " + ", ".join(re.escape(n) + r" \(after log out(, [a-z ]+)?\)" for n in lost)
    after = settles("lost", lambda v: re.fullmatch(named, v) is not None,
                    f"log out: Lost places {len(lost)}: " + ", ".join(f"{n} (after log out)" for n in lost))
    check("log out: Crashes still 2 (the session ended cleanly), Rearrangements still 1 (recovery's moves are Flow's)",
          after["crashes"].startswith("2: ") and after["rearrangements"] == "1: Draw", after["text"])

    trial_log("add", "--missed", "no", "--comfort", "4")
    done = line()
    check("add: Missed no, Comfort 4", (done["missed"], done["comfort"]) == ("no", "4"), done["text"])
    trial_log("export", str(run))
    exported = (run / "log.md").read_text()
    check("export: log.md holds the day's line", done["text"] in exported.splitlines(), exported)
    print(json.dumps({"line": done["text"]}), flush=True)
    return {"result": "pass", "line": done["text"]}


# Neutralising ----------------------------------------------------------------------------------------------------

def session_python():
    wrapper = Path(shutil.which("flow-trial-log")).resolve().read_text()
    found = re.search(r'^export PYTHONPATH="(/nix/store/[^"]*-flow-session-python)"$', wrapper, re.M)
    if not found:
        raise Failed("flow-trial-log's wrapper names no session Python: its shape has changed")
    return Path(found.group(1))


def probe(python, what, folder):
    """Runs NEUTRALISE's probe against the trial_log in ``python``, with the log off and ``folder`` for any file."""
    folder.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "FLOW_TRIAL_LOG"}
    done = subprocess.run([sys.executable, "-B", "-S", "-P", "-c", "import trial_log\n" + NEUTRALISE[what][2],
                           str(folder)], env={**env, "PYTHONPATH": str(python), "XDG_STATE_HOME": str(folder)},
                          text=True, capture_output=True, timeout=30)
    return done.stdout.strip() or done.stderr.strip()


def neutralise(run, what):
    store = session_python()
    for wrapper in ("flow-controller", "flow-spaces", "flow-recovery"):
        found = shutil.which(wrapper)
        if found and str(store) not in Path(found).resolve().read_text():
            raise Failed(f"{wrapper} runs another session Python than flow-trial-log's {store}")
    copy = run / "session-python"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(store, copy, symlinks=False)
    subprocess.run(["chmod", "-R", "u+w", str(copy)], check=True)
    shutil.rmtree(copy / "__pycache__", ignore_errors=True)  # Nix's .pyc are unchecked: the edit would not run
    source = copy / "trial_log.py"
    old, new, _ = NEUTRALISE[what]
    text = source.read_text()
    if text.count(old) != 1:
        raise Failed(f"neutralise {what}: {old.strip()!r} is not once in {source}")
    source.write_text(text.replace(old, new))
    folder = run / "probe"
    found = probe(copy, what, folder), probe(store, what, folder)
    check(f"neutralise {what}: the copy runs it changed, the store as installed", found == ("neutralised", "intact"),
          f"copy {found[0]}, store {found[1]}")
    subprocess.run(["sudo", "-n", "mount", "--bind", str(copy), str(store)], check=True, timeout=30)
    check(f"neutralise {what}: the copy is bind-mounted over {store}", probe(store, what, folder) == "neutralised")
    return store


def unmount(store):
    subprocess.run(["sudo", "-n", "umount", str(store)], check=False, timeout=30)
    check(f"neutralised: {store} unmounted, as installed again",
          subprocess.run(["findmnt", str(store)], stdout=subprocess.DEVNULL).returncode != 0)


# Put back --------------------------------------------------------------------------------------------------------

def trial_runtime():
    return [*base.runtime().glob("flow-trial-*"), *base.runtime().glob("flow-layout-acted")]


def test_windows():
    return [w for w in read("windows") if w.get("app_id") in NAMES]


def put_back(run, store=None):
    record = base.read_record(run)
    if record["phase"] == "put back":
        return {"result": "already put back"}
    restored = False
    state, settings, backup = Path(record["state"]), Path(record["settings"]), run / "backup"
    try:
        for w in test_windows():
            niri("action", "close-window", "--id", w["id"])
        try:
            wait_for(lambda: not test_windows(), "the test windows to close", timeout=20)
        except Failed:
            for w in test_windows():
                os.kill(w["pid"], signal.SIGTERM)
        if record["phase"] == "backing up":
            return {"result": "nothing was changed"}
        base.stop_shell()
        shutil.rmtree(state, ignore_errors=True)
        if record["state_existed"]:
            shutil.copytree(backup / "flow", state, symlinks=True)
        if record["settings_existed"]:
            shutil.copy2(backup / "flow-settings.ini", settings)
        else:
            settings.unlink(missing_ok=True)
        for entry in record["entries"]:
            Path(entry).unlink(missing_ok=True)
        for path in base.runtime().glob("flow-recovery-*"):
            if path.name not in record["markers"]:
                path.unlink()
        for path in trial_runtime():  # the log's marks for the test's sessions and lock
            if path.name not in record.get("trial_runtime", []):
                path.unlink(missing_ok=True)
        same_session = base.niri_session() == record["session"]
        if same_session:
            for name in record["markers"]:
                if (backup / name).exists():
                    shutil.copy2(backup / name, base.runtime() / name)
        switched_off = settings.exists() and re.search(r"(?m)^sessionRecovery=false$", settings.read_text())
        unmarked = False
        if not switched_off and not same_session:
            # A new Niri session with no marker would restore the real saved session now: paused instead, and the
            # mark removed as any pause removes it (as tests/niri_reboot_pins_smoke.py's put-back does).
            base.write_marker("blocked")
            if (state / base.CURRENT).exists():
                (state / base.CURRENT).unlink()
                unmarked = True
        files = sorted(p.relative_to(state) for p in state.rglob("*")) if state.exists() else None
        saved = sorted(p.relative_to(backup / "flow") for p in (backup / "flow").rglob("*")
                       if not (unmarked and p.name == base.CURRENT and p.parent == backup / "flow")) \
            if record["state_existed"] else None
        restored = (files == saved
                    and all((state / p).read_bytes() == (backup / "flow" / p).read_bytes()
                            for p in files or () if (state / p).is_file())
                    and (settings.read_bytes() == (backup / "flow-settings.ini").read_bytes()
                         if record["settings_existed"] else not settings.exists())
                    and not any(Path(e).exists() for e in record["entries"]))
    finally:
        if store is not None:
            unmount(store)  # never start the real shell on the neutralised copy
        subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=False, timeout=60)
        # The shell's unit, started, notes it in the trial log: in the real state, which had none before the run.
        if record["phase"] != "backing up" and not (backup / "flow" / "trial").exists():
            time.sleep(2)
            shutil.rmtree(state / "trial", ignore_errors=True)
        check("put-back: the real state, settings, desktop entries and markers back byte for byte; the shell started",
              restored or record["phase"] == "backing up")
    record["phase"] = "put back"
    base.write_record(run, record)
    return {"result": "put back"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    phases = parser.add_subparsers(dest="phase", required=True)
    for name in ("run", "put-back"):
        phase = phases.add_parser(name)
        phase.add_argument("run", type=Path)
        if name == "run":
            phase.add_argument("--neutralise", choices=sorted(NEUTRALISE))
    args = parser.parse_args()
    base.session_environment()
    run = args.run.expanduser().resolve()
    if args.phase == "put-back":
        result = put_back(run)
    else:
        run.mkdir(parents=True, exist_ok=True)
        store = neutralise(run, args.neutralise) if args.neutralise else None
        try:
            result = run_test(run)
        finally:
            if (run / "record.json").exists():
                if base.read_record(run)["phase"] not in ("backing up", "put back"):
                    keep_evidence(run)
                put_back(run, store)
            elif store is not None:
                unmount(store)
    print(json.dumps({**result, "niri": niri("version").strip()}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Trial log test failed: {exc}", file=sys.stderr)
        sys.exit(1)
