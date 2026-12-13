#!/usr/bin/env python3
"""ADR-0020's three places with the trial's own apps (ADR-0022), on the installed system: after a lock and unlock, a
real reboot, and a log out and back in.

The places: Figma (``flow-figma``, Firefox in a profile of its own) pinned first, the browser (Firefox) pinned second,
and Teams, ChatGPT and Google Messages, Chromium web apps from the installed entries, as a pinned Group: side by side
with unequal widths (Teams one step wider), or with ``prepare --layout stack`` stacked in one column, Teams on top,
with unequal heights (Teams one step taller). Either way ChatGPT has focus. Every app opens from the desktop entry the
installed system has for it. A stacked Group must come back in its order, each app at its saved share of the column's
height (within recovery's own slack of 32 px), and with ChatGPT focused.

Phases, one command each, sharing a run folder that outlives the reboot (as ``tests/niri_reboot_pins_smoke.py``, whose
helpers this uses):

- ``prepare RUN [--layout side-by-side|stack] [--neutralise WHAT]``: backs up the real Flow state, settings and recovery markers, and moves aside the
  apps' own folders (Firefox's and Chromium's profiles and caches, the Figma profile, the keyrings, Chromium's NSS
  database). Writes a plain-text login keyring: the guest logs in automatically, so nothing unlocks the real one, which a
  password login's PAM does on the trial machine (without it Chromium asks for it, floating over the places, and loads no
  page). Opens the five apps, makes the Group and the pins, waits for the automatic save, and checks the baseline.
  ``--neutralise`` puts a copy of an installed entry in ``~/.local/share/applications`` (which comes first) without one
  of ADR-0022's choices: ``web`` (the web apps without ``--ozone-platform=wayland``), ``figma-name`` (flow-figma without
  ``--name flow-figma``), ``figma-page1`` (flow-figma making its profile with ``browser.startup.page=1``, so a clean
  quit, as Flow's restart and log out are, loses its tab; a crash doesn't). Put-back removes it.
  ``--neutralise logout`` makes the log out phase run a copy of flow-logout's steps that leaves the apps running,
  ``--neutralise logout-shell`` one that leaves the shell running while the apps close, ``--neutralise
  logout-browsers`` one that doesn't close Firefox's and Chromium's windows, so their scopes' stop ends them, and
  ``--neutralise logout-chromium`` one that closes Firefox's only, and ``--neutralise logout-nowait`` one that stops the
  scopes without waiting for the browsers to quit (the last three change its copy of flow-close-browsers).
  ``--neutralise restart-browsers`` makes the reboot phase run a copy of flow-power's steps whose flow-close-browsers
  doesn't close the browsers' windows, so systemd's stop at the restart ends them, and ``--neutralise
  restart-chromium`` one that closes Firefox's only. ``--neutralise stack-heights`` (with ``--layout stack``) runs
  the shell from a user drop-in, kept until put-back, whose PATH has wrappers of a copy of the installed Flow Python
  where recovery never asks a stacked Group's apps for their saved heights, nor the controller after an app's own
  resize; it checks that the controller runs the copy. ``--neutralise own-resize`` does the same with a controller
  that takes every Group resize Flow didn't make for a hand's. ``--neutralise browser-page1`` writes
  ``browser.startup.page=1`` (Firefox's own default) into the browser's profile once Firefox has made it, as a user's
  own setting overrides Flow's default of 3.
- ``lock RUN``: locks the session with the installed ``flow-lock`` and unlocks it, through the lock smoke's test PAM
  service (``tests/niri_flow_lock_smoke.py``); the same windows, by their Niri IDs, in the same places and sizes after.
- ``reboot RUN``: first, where logind would ask before a restart from this ssh session (it answers CanReboot with
  "challenge"; from the session's own units "yes"), ``flow-power reboot`` from here: it must fail and change nothing,
  the shell running, the same windows (Niri IDs), places and pins (skipped where there is no ``flow-power``). Then
  Flow's own Restart, as Search runs it (``flow-search --open command restart``, from a user unit in session.slice as
  the shell's own: ``flow-power reboot``, which stops the shell, closes the browsers' windows and waits for them, then
  reboots), after the shell's stop and settings change of the reboot smoke's reboot, so the shell is already stopped
  when flow-power runs (its own stop of the shell is the module check's). First it starts
  ``watch-exits RUN`` as a system unit (``sudo -n systemd-run``) ordered before the user's manager, so that the
  shutdown stops it only once the user's manager, and with it every app, has stopped: it then records how the browsers
  exited, as the log out phase does, and whether any of their processes still ran then; ``check --after reboot``
  checks both. (A watch in this ssh session can't see that: systemd stops the session before the user's manager,
  whose stop is what sends Firefox SIGTERM.)
- ``logout RUN [--by search|chord]``: Flow's own Log out, as Search runs it (``flow-logout``: the shell, then the
  apps, then Niri), then SDDM logs in again. ``--by chord`` presses Niri's Super+Shift+E on a uinput keyboard
  (``tests/uinput.py``, ``sudo -n``: Niri's bindings act on real input only), checks that the chord alone ended nothing,
  then answers its question with Enter. Whatever asks, the phase then checks that the apps closed
  first: no Firefox or Chromium process may still run once Niri has ended (under Niri's own quit, Firefox ran on
  without its display, and its crash reporters opened beside the places at the next login). And that the browsers
  quit, not crashed, as read when Niri ends and checked after the next login: each Firefox profile's
  ``sessionCheckpoints.json`` has Firefox's shutdown checkpoints, and Chromium's profile has ``exit_type`` Normal (a
  SIGTERM, as a scope's stop sends, leaves no checkpoints, and Chromium's SessionEnded or Crashed).
- ``check RUN --after reboot|relogin``: waits for automatic recovery and checks the places again, and that the browser
  isn't on Firefox's *Restore Session* page (where a second crash in a row brings it) but on the tab it had; and that
  the browsers quit, not crashed, at the restart or log out before it.
- ``put-back RUN``: closes the apps, puts their folders back where they were (the same folders, by inode) and the real
  state as the reboot smoke's put-back does.

Prints one JSON line per check; exits 1 at the first that fails. ``tests/run_trial_apps_smoke.sh`` runs the phases from
the host.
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
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import niri_reboot_pins_smoke as base  # noqa: E402
from niri_reboot_pins_smoke import Failed, check, wait_for, niri, read, ipc, load  # noqa: E402

APPS = {"figma": "flow-figma", "browser": "firefox", "teams": "chrome-teams.microsoft.com__-Default",
        "chatgpt": "chrome-chatgpt.com__-Default", "messages": "chrome-messages.google.com__web_-Default"}
NAMES = {app: name for name, app in APPS.items()}
GROUP = ["teams", "chatgpt", "messages"]
COLUMNS = [["figma"], ["browser"], ["teams"], ["chatgpt"], ["messages"]]  # side by side
STACK_COLUMNS = [["figma"], ["browser"], GROUP]  # stacked: one column, Teams on top
LAYOUTS = ("side-by-side", "stack")
# How far a stacked app's height may be from its saved share of the column and count as restored, in logical pixels:
# recovery's own slack (spaces.HEIGHT_SLACK), two lines of text. Teams' extra step is 10% of the column, far more.
HEIGHT_SLACK = 32
GROUP_LABEL = "Talk"
FOCUS = "chatgpt"  # focused when saved; the Group's last focused member, which Super+3 reaches
HOME = Path.home()
# The apps' own folders, moved aside for the run and back after it.
APP_DIRS = [HOME / ".mozilla", HOME / ".config/mozilla", HOME / ".cache/mozilla", HOME / ".config/chromium",
            HOME / ".cache/chromium", HOME / ".pki", HOME / ".local/share/flow"]
# The login keyring's files, moved aside the same way. Not the folder: the running keyring daemon watches it.
KEYRINGS = HOME / ".local/share/keyrings"
KEYRING_FILES = [KEYRINGS / "login.keyring", KEYRINGS / "default"]
KEYRING = ("[keyring]\ndisplay-name=Login\nctime=0\nmtime=0\nlock-on-idle=false\nlock-after=false\n")
NEUTRALISE = {
    "web": ("chrome-", " --ozone-platform=wayland", ""),
    "figma-name": ("flow-figma", "--name flow-figma ", ""),
    "figma-page1": ("flow-figma", 'user_pref("browser.startup.page", 3);', 'user_pref("browser.startup.page", 1);'),
    # Not entries: the log out phase runs a copy of flow-logout's steps that leaves the apps running, that leaves the
    # shell running while the apps close, that doesn't close the browsers' windows or Chromium's, or that doesn't wait
    # for the browsers to quit (the last three in its copy of flow-close-browsers). The reboot phase runs a copy of
    # flow-power's steps that doesn't close the browsers' windows.
    "logout": ("", "systemctl --user stop --no-block 'app-*.scope'", ":"),
    "logout-shell": ("", "systemctl --user stop flow-shell\n", ""),
    "logout-browsers": ("", 'niri msg action close-window --id "${window%:*}"', ":"),
    "logout-chromium": ("", "|*/chromium|*/chrome)", ")"),
    "logout-nowait": ("", '[ -n "$running" ] || break', "break"),
    "restart-browsers": ("", 'niri msg action close-window --id "${window%:*}"', ":"),
    "restart-chromium": ("", "|*/chromium|*/chrome)", ")"),
    # Not an entry either: the browser's profile gets browser.startup.page=1 (Firefox's own default) in its user.js
    # once it has made the profile, as a user who chose it in Firefox's settings would have.
    "browser-page1": ("", "", 'user_pref("browser.startup.page", 1);\n'),
    # Nor this: the shell runs from a drop-in with Flow's Python copied into the run folder, where recovery never
    # gives a stacked Group back its heights (the call to spaces.restore_heights answers None, "nothing to do"), nor
    # does the controller after an app's own resize (PYTHON_FILES): it would put them back after a late commit.
    "stack-heights": ("", "spaces.restore_heights(", "(lambda *_, **__: None)("),
    # The same way, a controller that takes every Group resize Flow didn't make for a hand's: Chromium's late commit of
    # a height recovery asked for is settled as a drag, and its sizes saved.
    "own-resize": ("", "        elif own is not None:\n", "        elif False:\n"),
    # The suspend phase's: logind told to ignore the lid (a drop-in in /etc/systemd/logind.conf.d), swayidle run without
    # its before-sleep, and the lock run from a copy of flow-lock without FLOW_TRIAL_LOG=1 (no daily log).
    "lid-ignore": ("", "", ""),
    "before-sleep": ("", "", ""),
    "trial-log-off": ("", "", ""),
}
# The neutralisations of Flow's Python: each file changed, and how (what is there, what replaces it).
PYTHON_FILES = {"stack-heights": [("restore.py", *NEUTRALISE["stack-heights"][1:]),
                                  ("flow_controller.py", *NEUTRALISE["own-resize"][1:])],
                "own-resize": [("flow_controller.py", *NEUTRALISE["own-resize"][1:])]}
# The user unit drop-in a neutralisation of Flow's Python runs the shell from, removed at put-back.
DROPIN = HOME / ".config/systemd/user/flow-shell.service.d/zz-flow-trial-neutralised.conf"
# The tab the browser has open, and its window title: a page Firefox never opens by itself.
BROWSER_TAB = "about:robots"
BROWSER_TAB_TITLE = "Gort! Klaatu barada nikto! — Mozilla Firefox"
# Firefox's window title on its page for a session it could not bring back on its own.
RESTORE_SESSION = "Restore Session — Mozilla Firefox"
# The checkpoints Firefox writes into sessionCheckpoints.json as it quits; it writes the file anew at each start.
SHUTDOWN = ["quit-application", "sessionstore-final-state-write-complete", "profile-before-change"]


# Windows ---------------------------------------------------------------------------------------------------------

def ours():
    return [w for w in read("windows") if w.get("app_id") in NAMES]


def window(name):
    found = [w for w in read("windows") if w.get("app_id") == APPS[name]]
    if len(found) != 1:
        raise Failed(f"{name}: {len(found)} windows of {APPS[name]}, not one: "
                     f"{[(w.get('app_id'), w.get('title')) for w in read('windows')]}")
    return found[0]


def columns():
    focused = next(w for w in read("workspaces") if w["is_focused"])
    placed = sorted((w["layout"]["pos_in_scrolling_layout"], NAMES.get(w.get("app_id"), f"other:{w.get('app_id')}"))
                    for w in read("windows") if w["workspace_id"] == focused["id"] and not w["is_floating"]
                    and w["layout"].get("pos_in_scrolling_layout"))
    found = {}
    for (column, _), name in placed:
        found.setdefault(column, []).append(name)
    return [found[c] for c in sorted(found)]


def floating():
    return [(w.get("app_id"), w.get("title")) for w in read("windows") if w.get("is_floating")]


def focused_name():
    ident = next(w for w in read("workspaces") if w["is_focused"])["active_window_id"]
    return next((NAMES[w["app_id"]] for w in ours() if w["id"] == ident), None)


def focus(name):
    niri("action", "focus-window", "--id", window(name)["id"])
    wait_for(lambda: focused_name() == name, f"focus on {name}")


def widths():
    return {name: window(name)["layout"]["tile_size"][0] for name in GROUP}


def heights():
    return {name: window(name)["layout"]["tile_size"][1] for name in GROUP}


def sizes(label, reads=(0, 1, 2)):
    """Each Group member's tile and committed window size, a few times a second apart: an app that refuses a size
    shows a window larger than its tile."""
    for wait in reads:
        time.sleep(wait and 1)
        print(json.dumps({"sizes": label, "read": wait, **{n: [window(n)["layout"]["tile_size"],
                                                              window(n)["layout"]["window_size"]] for n in GROUP}}),
              flush=True)


def steady_heights(timeout=10):
    """The Group's heights once two reads half a second apart agree."""
    previous = [heights()]

    def same():
        now = heights()
        steady, previous[0] = now == previous[0], now
        return steady and now
    time.sleep(0.5)
    return wait_for(same, "the stacked apps' heights to settle", timeout=timeout, step=0.5)


def stacked(record):
    return record.get("layout") == "stack"


def expected_columns(record):
    return STACK_COLUMNS if stacked(record) else COLUMNS


def height_misses(record):
    """Each stacked member's height against its saved share of the column (the members' heights together), in
    logical pixels: {name: [height, wanted]} for those more than HEIGHT_SLACK off; {} when all have theirs."""
    shares = record["group"].get("stack_ratios") or {}
    have = heights()
    column = sum(have.values())
    wanted = {n: round(shares.get(APPS[n], 0) * column) for n in GROUP}
    return {n: [have[n], wanted[n]] for n in GROUP if abs(have[n] - wanted[n]) > HEIGHT_SLACK}


def installed_entry(app):
    """The system's own desktop entry for ``app`` (not a user's copy)."""
    for folder in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        path = Path(folder) / "applications" / f"{app}.desktop"
        if path.is_file():
            return path
    return None


def open_app(name, timeout=30):
    app = APPS[name]
    started = time.monotonic()
    base.launch(base.desktop_file(app))
    wait_for(lambda: any(w["app_id"] == app for w in read("windows")), f"a window of {app}", timeout=timeout)
    took = time.monotonic() - started
    wait_for(lambda: focused_name() == name, f"{name} to take focus", timeout=10)
    return took


def screenshot(run, name, group=False):
    """The Group's place as the screen shows it (``group``), or Niri's overview of the row from its first column."""
    before = focused_name()
    if group:
        base.key(3)
        wait_for(lambda: focused_name() in GROUP, "the Group's place")
        time.sleep(1)
        subprocess.run(["grim", str(run / name)], check=False, timeout=30)
    else:
        focus("figma")
        niri("action", "open-overview")
        time.sleep(1.5)
        subprocess.run(["grim", str(run / name)], check=False, timeout=30)
        niri("action", "close-overview")
        time.sleep(0.5)
    focus(before)


# State ----------------------------------------------------------------------------------------------------------

def session_shape(data):
    return {"windows": [(e.get("app_id"), e.get("column"), e.get("focused")) for e in data["windows"]],
            "groups": [(g.get("id"), g.get("label"), g.get("members"), g.get("layout", "stack"))
                       for g in data.get("groups", [])]}


def expected_session(record):
    rows = [(APPS[name], index, name == FOCUS) for index, column in enumerate(expected_columns(record), 1)
            for name in column]
    return {"windows": rows, "groups": [(record["group"]["id"], GROUP_LABEL, [APPS[n] for n in GROUP],
                                         record.get("layout", "side-by-side"))]}


def verify(how, record, session):
    """The three places, in Niri session ``session``."""
    want_columns = expected_columns(record)
    wait_for(lambda: columns() == want_columns, lambda: f"{how}: columns {want_columns}, have {columns()}", timeout=30)
    order = "stacked in one column, Teams on top" if stacked(record) else "side by side"
    check(f"{how}: Figma, the browser, then Teams, ChatGPT and Messages {order}, and no other window",
          columns() == want_columns and not floating(), f"{columns()}; floating: {floating()}")
    ids = {name: window(name)["id"] for name in APPS}
    check(f"{how}: one window per app, from the installed entries' app IDs", True,
          ", ".join(f"{name} {APPS[name]} {ident}" for name, ident in ids.items()))
    check(f"{how}: focus on {FOCUS}, as saved", focused_name() == FOCUS, str(focused_name()))

    group_id = record["group"]["id"]
    mine = [g for g in load("groups.json")["groups"] if set(g["members"]) & {APPS[n] for n in GROUP}]
    check(f"{how}: one Group holds Teams, ChatGPT and Messages", len(mine) == 1 and mine[0]["id"] == group_id,
          json.dumps(mine))
    if base.group_identity(mine[0]) != record["group"]:
        group_diagnosis(how)
    check(f"{how}: the Group keeps its ID, name, members, layout and proportions",
          base.group_identity(mine[0]) == record["group"], f"{base.group_identity(mine[0])} (before: {record['group']})")
    wanted = {APPS[n]: ids[n] for n in GROUP}

    def bound_here():
        found = next((g for g in load("groups.json")["groups"] if g["id"] == group_id), {}).get("bound") or {}
        return found if found.get("session") == session and found.get("windows") == wanted else None
    try:
        bound = wait_for(bound_here, f"{how}: the Group bound", timeout=15)
    except Failed:
        bound = None
    check(f"{how}: the Group is bound to the new windows in this Niri session", bound is not None,
          json.dumps(bound or next((g for g in load("groups.json")["groups"] if g["id"] == group_id), {}).get("bound")))
    if stacked(record):
        # Recovery gives each app its saved share of the column's height, within its own slack, and waits for the
        # apps to take them.
        try:
            wait_for(lambda: not height_misses(record), "the Group's heights", timeout=15)
        except Failed:
            pass
        now = heights()
        check(f"{how}: each stacked app's height is its saved share of the column (within {HEIGHT_SLACK} px), "
              "Teams one step taller", not height_misses(record) and now["teams"] - now["chatgpt"] > 2 * HEIGHT_SLACK,
              f"{now} (before: {record['heights']}; shares {record['group'].get('stack_ratios')}; "
              f"off: {height_misses(record)})")
    else:
        # Recovery sets the widths and waits for the apps to take them; a pixel either way is Niri's rounding.
        wait_for(lambda: all(abs(widths()[n] - record["widths"][n]) <= 1 for n in GROUP),
                 lambda: f"{how}: the Group's widths {record['widths']}, have {widths()}", timeout=15)
        check(f"{how}: the Group's widths as before, unequal", len(set(record["widths"].values())) > 1,
              f"{widths()} (before: {record['widths']})")

    pins = load("spaces.json")["pins"]
    check(f"{how}: the same three pins, in the same order", [base.pin_identity(p) for p in pins] == record["pins"],
          f"{[base.pin_identity(p) for p in pins]} (before: {record['pins']})")
    expected = [[ids[n] for n in GROUP] if "members" in p else [ids[NAMES[p["app_id"]]]] for p in pins]
    bound_pins = [(p.get("session"), p.get("window_ids") if "members" in p else [p.get("window_id")]) for p in pins]
    check(f"{how}: each pin reaches its new windows in this Niri session",
          bound_pins == [(session, e) for e in expected], json.dumps(bound_pins))

    def shown():
        return [(p["id"], p["window_ids"]) for p in json.loads(ipc("spaces_view"))["pins"]]
    want = [(p["id"], e) for p, e in zip(pins, expected)]
    wait_for(lambda: shown() == want, lambda: f"{how}: the shell to show {want}, it shows {shown()}")
    check(f"{how}: the shell shows the three pins with their windows", True)
    check(f"{how}: no Flow error in the shell", ipc("spaces_error") == "", ipc("spaces_error"))

    reached = []
    for digit, name in ((1, "figma"), (2, "browser"), (3, FOCUS)):
        base.key(digit)
        wait_for(lambda: focused_name() == name, lambda: f"{how}: Super+{digit} to focus {name}, focus is on "
                                                         f"{focused_name()}", timeout=10)
        reached.append(f"Super+{digit}: {name}")
    check(f"{how}: Super+1 to 3 reach Figma, the browser and the Group's last focused member", True, ", ".join(reached))

    try:
        wait_for(lambda: window("figma")["title"] == record["figma_title"], "Figma's title", timeout=30)
    except Failed:
        pass
    title = window("figma")["title"]
    check(f"{how}: Figma's tab is the one it had (Firefox brought it back)", title == record["figma_title"],
          f"{title!r} (before: {record['figma_title']!r})")
    # The browser's tab comes back too: after the restart's and the log out's clean quits by browser.startup.page=3,
    # the default Flow's policy sets (after a crash, by Firefox's own recovery). Its title, "Mozilla Firefox" while a
    # page loads.
    try:
        wait_for(lambda: window("browser")["title"] == record["titles"]["browser"], "the browser's tab", timeout=30)
    except Failed:
        pass
    title = window("browser")["title"]
    check(f"{how}: the browser isn't on Firefox's Restore Session page", title != RESTORE_SESSION, repr(title))
    check(f"{how}: the browser's tab is the one it had ({BROWSER_TAB})",
          title == record["titles"]["browser"] == BROWSER_TAB_TITLE,
          f"{title!r} (before: {record['titles']['browser']!r})")

    for name in base.STATE_FILES:
        try:
            load(name)
        except ValueError as exc:
            raise Failed(f"{how}: {name} is not valid JSON: {exc}") from None
    wait_for(lambda: not base.stray(), lambda: f"{how}: no unknown file in the state folder: {base.stray()}", timeout=5)
    check(f"{how}: the state files parse, and nothing else is in the folder", True)
    wait_for(lambda: session_shape(load("session.json")) == expected_session(record),
             lambda: f"{how}: session.json to hold {expected_session(record)}, it holds "
                     f"{session_shape(load('session.json'))}", timeout=60)
    check(f"{how}: session.json holds the five apps in their columns and the Group", True)
    wait_for(lambda: (base.state_folder() / base.CURRENT).exists(), f"{how}: {base.CURRENT}", timeout=60)
    check(f"{how}: {base.CURRENT} beside session.json", True)
    return ids


# Phases ----------------------------------------------------------------------------------------------------------

def neutralised_python(record, what):
    """``stack-heights`` or ``own-resize``: a copy of the installed Flow Python in the run folder, its file in
    PYTHON_FILES changed, and the shell run from a drop-in (it outlives the reboot and the log out) with that copy's
    wrappers first on its PATH, so the controller, flow-recovery and flow-spaces all run it."""
    run = Path(record["run"])
    wrappers = {}
    for path in sorted(Path("/run/current-system/sw/bin").glob("flow-*")):
        try:
            text = path.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        found = re.search(r'PYTHONPATH="(/nix/store/[^"]*-flow-session-python)"', text)
        if found:
            wrappers[path.name] = (text, found.group(1))
    stores = {store for _, store in wrappers.values()}
    if "flow-controller" not in wrappers or len(stores) != 1:
        raise Failed(f"neutralise {what}: wrappers of one Flow Python, the controller's among them: {wrappers}")
    python = run / "neutralised-python"
    shutil.copytree(stores.pop(), python, symlinks=False)
    for folder in [python, *python.rglob("*")]:
        if folder.is_dir():
            folder.chmod(0o755)
    # Nix compiles unchecked-hash bytecode: Python would run the original restore.py from it.
    for cache in list(python.rglob("__pycache__")):
        shutil.rmtree(cache)
    for name, old, new in PYTHON_FILES[what]:
        changed = python / name
        changed.chmod(0o644)
        text = changed.read_text()
        if text.count(old) != 1:
            raise Failed(f"neutralise {what}: {old!r} not once in {changed}")
        changed.write_text(text.replace(old, new))
    bin_dir = run / "neutralised-bin"
    bin_dir.mkdir()
    for name, (text, store) in wrappers.items():
        (bin_dir / name).write_text(text.replace(store, str(python)))
        (bin_dir / name).chmod(0o755)
    unit = subprocess.run(["systemctl", "--user", "show", "flow-shell", "-p", "ExecStart", "--value"], text=True,
                          stdout=subprocess.PIPE, check=True, timeout=30).stdout
    shell = Path(re.search(r"path=(\S+)", unit).group(1).rstrip(" ;"))
    script = shell.read_text()
    line = next(l for l in script.splitlines() if l.startswith("exec ") and "quickshell" in l)
    copy = run / "flow-shell"
    copy.write_text(script.replace(line, f'export PATH="{bin_dir}:$PATH"\n{line}', 1))
    copy.chmod(0o755)
    DROPIN.parent.mkdir(parents=True, exist_ok=True)
    DROPIN.write_text(f"[Service]\nExecStart=\nExecStart={copy}\n")
    record["dropin"] = str(DROPIN)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, timeout=60)
    without = ", ".join(f"{name} without {old!r}" for name, old, _ in PYTHON_FILES[what])
    check(f"prepare: neutralised ({what}): the shell runs {copy} (drop-in {DROPIN}), its Flow Python {python}: "
          f"{without}", True, ", ".join(sorted(wrappers)))


def controller_python():
    """The PYTHONPATH of this user's running flow_controller, or None."""
    for proc in Path("/proc").iterdir():
        try:
            if proc.name.isdigit() and proc.stat().st_uid == os.getuid() \
                    and b"flow_controller" in (proc / "cmdline").read_bytes():
                env = dict(v.split(b"=", 1) for v in (proc / "environ").read_bytes().split(b"\0") if b"=" in v)
                return env.get(b"PYTHONPATH", b"").decode()
        except OSError:
            pass
    return None


def remove_dropin(record):
    if record.get("dropin") and Path(record["dropin"]).exists():
        Path(record["dropin"]).unlink()
        try:
            Path(record["dropin"]).parent.rmdir()
        except OSError:
            pass
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=60)


def neutralise(what, record):
    prefix, old, new = NEUTRALISE[what]
    if what in PYTHON_FILES:
        record["entries"] = []
        neutralised_python(record, what)
        return
    if what in ("browser-page1", "lid-ignore", "before-sleep", "trial-log-off"):
        record["entries"] = []
        return
    if what.startswith(("logout", "restart")):
        record["entries"] = []
        phase, command = ("log out", "flow-logout") if what.startswith("logout") else ("reboot", "flow-power")
        check(f"prepare: neutralised ({what}): the {phase} phase runs a copy of {command} without {old.strip()!r}", True)
        return
    for app in APPS.values():
        if not app.startswith(prefix):
            continue
        source = installed_entry(app)
        text = source.read_text()
        if what.startswith("figma"):
            # The entry runs the launcher: a copy of the launcher, changed, in the run folder.
            launcher = Path(re.search(r"^Exec=(\S+)", text, re.M).group(1))
            script = launcher.read_text()
            if old not in script:
                raise Failed(f"neutralise {what}: {old!r} not in {launcher}")
            copy = Path(record["run"]) / "flow-figma"
            copy.write_text(script.replace(old, new))
            copy.chmod(0o755)
            text = text.replace(str(launcher), str(copy))
        elif old not in text:
            raise Failed(f"neutralise {what}: {old!r} not in {source}")
        else:
            text = text.replace(old, new)
        target = base.applications() / f"{app}.desktop"
        target.write_text(text)
        record["entries"].append(str(target))
    check(f"prepare: neutralised ({what}): {', '.join(record['entries'])}", bool(record["entries"]))


def prepare(run, what=None, layout="side-by-side"):
    if what in PYTHON_FILES and layout != "stack":
        raise Failed(f"--neutralise {what} needs --layout stack")
    if DROPIN.exists():
        raise Failed(f"{DROPIN} is left from an earlier run: put that run back first")
    if (run / "record.json").exists():
        raise Failed(f"{run} holds an earlier run: put it back first (put-back {run})")
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode:
        raise Failed("The installed shell, the flow-shell unit, must be running")
    if read("windows"):
        raise Failed("No window may be open: the reboot would close it")
    if len([o for o in read("outputs").values() if o.get("current_mode") is not None]) != 1:
        raise Failed("Connect one display only")
    entries = {name: installed_entry(app) for name, app in APPS.items()}
    if not all(entries.values()):
        raise Failed(f"The installed system lacks entries: {[n for n, p in entries.items() if not p]}")
    if any((base.applications() / f"{app}.desktop").exists() for app in APPS.values()):
        raise Failed("A user's copy of a trial app's entry would hide the installed one")
    state, settings = base.state_folder(), base.settings_file()
    run.mkdir(parents=True, exist_ok=True)
    start = next(w for w in read("workspaces") if w["is_focused"])
    record = {"phase": "backing up", "run": str(run), "created": time.time(), "boot": base.boot_id(),
              "session": base.niri_session(), "state": str(state), "state_existed": state.exists(),
              "settings": str(settings), "settings_existed": settings.exists(), "entries": [],
              "markers": sorted(p.name for p in base.runtime().glob("flow-recovery-*")),
              "start": [start["output"], start["idx"]], "aside": {}, "neutralised": what, "layout": layout}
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
    # The apps' folders: renamed into the run folder (the same file system), so they come back as they were.
    aside = run / "aside"
    aside.mkdir()
    record["keyrings_existed"] = KEYRINGS.exists()
    for index, path in enumerate(APP_DIRS + KEYRING_FILES):
        if path.exists():
            target = aside / str(index)
            path.rename(target)
            record["aside"][str(path)] = [str(target), target.stat().st_ino]
            base.write_record(run, record)
    record["phase"] = "backed up"
    base.write_record(run, record)

    for name in record["markers"]:
        (base.runtime() / name).unlink(missing_ok=True)
    shutil.rmtree(state, ignore_errors=True)
    state.mkdir(mode=0o700, parents=True)
    text = settings.read_text() if settings.exists() else "[General]\n"
    text = re.sub(r"(?m)^(autoRecovery|sessionRecovery)=.*\n?", "", text)
    lines = "[General]\nautoRecovery=false\nsessionRecovery=true\n"
    text = text.replace("[General]\n", lines, 1) if "[General]\n" in text else lines + text
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(text)
    KEYRINGS.mkdir(mode=0o700, parents=True, exist_ok=True)
    (KEYRINGS / "login.keyring").write_text(KEYRING)
    (KEYRINGS / "login.keyring").chmod(0o600)
    (KEYRINGS / "default").write_text("login")
    base.applications().mkdir(parents=True, exist_ok=True)
    if what:
        neutralise(what, record)
        base.write_record(run, record)

    subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=True, timeout=60)
    base.wait_for_session(timeout=60)
    wait_for(lambda: (lambda r: r["setting"] and not r["paused"] and not r["working"])(base.recovery()),
             lambda: f"automatic recovery ready: {base.recovery()}", timeout=30)
    check("prepare: the installed shell runs with automatic recovery on, ready", True)
    if what in PYTHON_FILES:
        python = wait_for(controller_python, "the controller", timeout=30)
        check(f"prepare: neutralised ({what}): the controller runs the changed copy",
              python == str(run / "neutralised-python"), python)

    took = {name: round(open_app(name), 1) for name in APPS}
    # A tab Firefox never opens by itself, chosen in the browser, so its title after a restart shows the tabs came back
    # (its first-run page may come by itself). Through the running browser, as a link opened from another app is. A
    # new profile's first-run tabs can open later and take the choice, so it is opened again until it keeps it 5 s.
    for attempt in range(1, 4):
        subprocess.run(["firefox", "--name", APPS["browser"], BROWSER_TAB], check=True, timeout=30)
        try:
            wait_for(lambda: window("browser")["title"] == BROWSER_TAB_TITLE, "the tab", timeout=10)
            time.sleep(5)
        except Failed:
            pass
        if window("browser")["title"] == BROWSER_TAB_TITLE:
            break
    title = window("browser")["title"]
    check(f"prepare: the browser opened {BROWSER_TAB} in a new tab and kept it chosen",
          title == BROWSER_TAB_TITLE, f"{title!r}, after {attempt} opening(s)")
    if what == "browser-page1":
        profiles = browser_profiles()
        if len(profiles) != 1:
            raise Failed(f"neutralise {what}: {len(profiles)} browser profiles, not one: {profiles}")
        (profiles[0] / "user.js").write_text(NEUTRALISE[what][2])
        check(f"prepare: neutralised ({what}): {profiles[0] / 'user.js'} sets browser.startup.page=1", True)
    check("prepare: each app opened from its installed entry", True,
          ", ".join(f"{name} {entries[name]} in {took[name]} s" for name in APPS))
    wait_for(lambda: columns() == [[n] for n in APPS], lambda: f"the five apps in a row, have {columns()}")
    check("prepare: one window per app, no floating window (no keyring prompt)", not floating(), str(floating()))
    focus("teams")
    base.spaces("stack")
    base.spaces("stack")
    wait_for(lambda: columns() == [["figma"], ["browser"], GROUP], lambda: f"the three web apps stacked: {columns()}")
    group_id = next(s["group_id"] for s in base.spaces("create-group")["spaces"] if s.get("group_id"))
    renamed = subprocess.run(["flow-recovery", "rename-group", group_id, GROUP_LABEL], text=True,
                             stdout=subprocess.PIPE, timeout=60)
    if renamed.returncode or "error" in json.loads(renamed.stdout):
        raise Failed(f"rename-group: {renamed.stdout}")
    # Pins change only while no Group is side by side, so the pins come first.
    focus("figma")
    base.spaces("pin")
    focus("browser")
    base.spaces("pin")
    base.spaces("pin-group", group_id)
    if layout == "stack":
        # Teams one step (10% of the column) taller, from ChatGPT below it, once the web apps have taken the column's
        # even heights (Chromium commits a new size about a second late). Set-up, not under test: the web apps have
        # taken over three seconds to commit the step, past Taller's reads, which refused it; more often while their
        # pages still load after the launch. So they get time to load first, and a refused step is tried once more
        # once the column is back at its even heights.
        time.sleep(10)
        for attempt in (1, 2):
            if attempt == 2:
                wait_for(lambda: (lambda h: max(h.values()) - min(h.values()) <= HEIGHT_SLACK)(heights()),
                         lambda: f"the even heights back after the refused step: {heights()}", timeout=30)
            steady_heights()
            seen, done = [], []

            def watch():  # the column's heights while the step runs, printed if it is refused
                start = time.monotonic()
                while not done:
                    try:
                        now = heights()
                    except (Failed, OSError, subprocess.SubprocessError, ValueError):
                        now = None
                    if not seen or seen[-1][1] != now:
                        seen.append((round(time.monotonic() - start, 3), now))
                    time.sleep(0.02)
            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()
            try:
                base.spaces("member-taller", str(window("teams")["id"]))
            except Failed:
                done.append(True)
                watcher.join()
                print(json.dumps({"heights during the refused step": seen, "attempt": attempt}), flush=True)
                sizes("member-taller refused")
                if attempt == 2:
                    raise
                continue
            done.append(True)
            watcher.join()
            break
        wait_for(lambda: (lambda g: g.get("stack_ratios"))(next(g for g in load("groups.json")["groups"]
                                                                if g["id"] == group_id)),
                 "the Group to save its heights")
    else:
        focus("teams")  # a layout change acts on the Group that has focus
        base.spaces("group-layout", group_id)
        wait_for(lambda: columns() == COLUMNS, lambda: f"the Group side by side: {columns()}")
        base.spaces("member-wider", str(window("teams")["id"]))
    focus(FOCUS)
    wait_for(lambda: next(g for g in load("groups.json")["groups"] if g["id"] == group_id).get("last_focused_app")
             == APPS[FOCUS], f"the Group to remember {FOCUS} as focused")
    base.spaces("refresh")
    # Firefox titles its window once the page has loaded (here, an error page: the guest's network inspects TLS).
    time.sleep(10)
    record["group"] = base.group_identity(next(g for g in load("groups.json")["groups"] if g["id"] == group_id))
    record["pins"] = [base.pin_identity(p) for p in load("spaces.json")["pins"]]
    record["widths"] = widths()
    record["heights"] = heights()
    record["figma_title"] = window("figma")["title"]
    record["titles"] = {name: window(name)["title"] for name in APPS}
    members = record["group"].get("members") == [APPS[n] for n in GROUP]
    if layout == "stack":
        shares = record["group"].get("stack_ratios") or {}
        check("prepare: the Group is Teams, ChatGPT and Messages stacked, Teams on top and one step taller, ChatGPT "
              "focused", members and record["group"].get("layout", "stack") == "stack" and columns() == STACK_COLUMNS
              and shares.get(APPS["teams"], 0) > shares.get(APPS["chatgpt"], 1) and not height_misses(record)
              and record["heights"]["teams"] - record["heights"]["chatgpt"] > 2 * HEIGHT_SLACK
              and focused_name() == FOCUS, json.dumps([record["group"], record["heights"], focused_name()]))
    else:
        check("prepare: the Group is Teams, ChatGPT and Messages side by side, Teams one step wider",
              members and record["group"].get("layout") == "side-by-side"
              and record["widths"]["teams"] > record["widths"]["chatgpt"], json.dumps([record["group"], record["widths"]]))
    check("prepare: three pins, Figma, the browser, then the Group",
          [p.get("app_id") for p in record["pins"]] == [APPS["figma"], APPS["browser"], APPS["teams"]]
          and record["pins"][2].get("group_id") == group_id, json.dumps(record["pins"]))
    wait_for(lambda: (base.state_folder() / "session.json").exists()
             and session_shape(load("session.json")) == expected_session(record),
             lambda: "the automatic save: " + (json.dumps(session_shape(load("session.json")))
                                               if (base.state_folder() / "session.json").exists() else "none yet"),
             timeout=90, step=0.5)
    check("prepare: the controller's automatic save holds the session", True)
    verify("before the restarts", record, base.niri_session())
    screenshot(run, "1-before.png")
    screenshot(run, "1-before-group.png", group=True)
    wait_for(lambda: session_shape(load("session.json")) == expected_session(record),
             lambda: f"session.json back to {FOCUS} focused: {session_shape(load('session.json'))}", timeout=60, step=0.5)
    if stacked(record):
        shares_trace("prepare: end")
    nothing_settled("prepare")
    record["phase"] = "prepared"
    record["checked"] = {"boot": base.boot_id(), "session": base.niri_session()}
    base.write_record(run, record)
    return {"result": "prepared", "group": group_id, "titles": record["titles"]}


def places():
    """What a lock must not change: each window's ID, place and size, focus, and the pins' windows."""
    return {"windows": sorted((w["id"], w["app_id"], w["workspace_id"], tuple(w["layout"]["pos_in_scrolling_layout"]),
                               tuple(w["layout"]["tile_size"])) for w in ours()),
            "focus": focused_name(), "columns": columns(),
            "pins": [(p["id"], p.get("window_ids") or [p.get("window_id")]) for p in load("spaces.json")["pins"]]}


def lock(run):
    import niri_flow_lock_smoke as locking

    record = base.read_record(run)
    if record["phase"] != "prepared":
        raise Failed(f"Not ready for the lock: {record['phase']}")
    before = places()
    if stacked(record):
        shares_trace("lock: before")

    class Places(locking.Smoke):
        def group_places(self):
            process = self.start()
            pid, state = self.secure_lock(process.pid, "places")
            self.step("places.locked", f"Flow's lock {pid} is secure, PAM service {state['pam_service']}")
            time.sleep(2)
            run_shot = run / "2-locked.png"
            subprocess.run(["grim", str(run_shot)], check=False, timeout=30)
            self.unlock(process, process.pid, "places")
            self.step("places.unlocked", "the right token unlocked it")

    smoke = Places(argparse.Namespace(lock="flow-lock", work=str(run / "lock"), shots=None, only=None, installed=True))
    smoke.run(["places"])
    check("lock: locked with Flow's lock and unlocked", True)
    after = wait_for(lambda: (p := places()) == before and p, lambda: f"lock: the places as before: {before}, "
                                                                     f"have {places()}", timeout=10)
    check("lock: the same windows (Niri IDs), places, sizes, focus and pins after the unlock", True,
          json.dumps(after["columns"]))
    check("lock: no Flow error in the shell", ipc("spaces_error") == "", ipc("spaces_error"))
    if stacked(record):
        shares_trace("lock: after")
    nothing_settled("lock")
    shutil.rmtree(run / "lock", ignore_errors=True)
    return {"result": "pass", "after": "lock"}


# Suspend ---------------------------------------------------------------------------------------------------------

PM_TEST = Path("/sys/power/pm_test")
LOGIND_DROPIN = Path("/etc/systemd/logind.conf.d/zz-flow-trial-lid.conf")
LOGIND = ["busctl", "--system", "--", "get-property", "org.freedesktop.login1", "/org/freedesktop/login1",
          "org.freedesktop.login1.Manager"]


def logind(prop):
    """A property of logind's Manager, as busctl prints its value (e.g. ``s "suspend"``, ``b false``)."""
    return subprocess.run(LOGIND + [prop], text=True, stdout=subprocess.PIPE, timeout=30).stdout.strip()


def journal_cursor():
    out = subprocess.run(["sudo", "-n", "journalctl", "-n", "0", "--show-cursor", "-q"], text=True,
                         stdout=subprocess.PIPE, check=True, timeout=30).stdout
    return re.search(r"-- cursor: (\S+)", out).group(1)


def journal_since(cursor):
    """The system journal's entries after ``cursor``: (monotonic µs, identifier, message)."""
    out = subprocess.run(["sudo", "-n", "journalctl", "--after-cursor", cursor, "-o", "json", "--no-pager", "-q"],
                         text=True, stdout=subprocess.PIPE, check=True, timeout=60).stdout
    found = []
    for line in out.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        message = entry.get("MESSAGE")
        if isinstance(message, list):  # journald's bytes, for a message that isn't UTF-8
            message = bytes(message).decode(errors="replace")
        found.append((int(entry.get("_SOURCE_MONOTONIC_TIMESTAMP") or entry.get("__MONOTONIC_TIMESTAMP") or 0),
                      entry.get("SYSLOG_IDENTIFIER") or entry.get("_COMM") or "", message or ""))
    return found


def journal_line(entries, who, pattern):
    """The first entry of ``who`` whose message matches ``pattern``, or None."""
    return next((e for e in entries if e[1] == who and re.search(pattern, e[2])), None)


def asleep():
    """Seconds this boot has spent suspended: the boot clock runs on in a suspend, the monotonic clock doesn't."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def start_boottime(pid):
    """When process ``pid`` started, in seconds of the boot clock (/proc's start time)."""
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[19]) / os.sysconf("SC_CLK_TCK")


def trial_records(kind, since):
    """The daily log's events of ``kind`` since ``since`` (time.time()), from the test's state folder."""
    found = []
    for path in sorted((base.state_folder() / "trial").glob("*.jsonl")):
        for line in path.read_text().splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("kind") == kind and event.get("t", 0) >= since:
                found.append(event)
    return found


def set_pm_test(level):
    subprocess.run(["sudo", "-n", "tee", str(PM_TEST)], input=level + "\n", text=True, stdout=subprocess.DEVNULL,
                   check=True, timeout=30)


def pm_test_level():
    return re.search(r"\[(\w+)\]", PM_TEST.read_text()).group(1) if PM_TEST.exists() else None


def lid_ignored(on):
    """``lid-ignore``: logind told to ignore the lid (a drop-in, and SIGHUP to reload), or that taken back."""
    if on:
        subprocess.run(["sudo", "-n", "mkdir", "-p", str(LOGIND_DROPIN.parent)], check=True, timeout=30)
        subprocess.run(["sudo", "-n", "tee", str(LOGIND_DROPIN)], input="[Login]\nHandleLidSwitch=ignore\n", text=True,
                       stdout=subprocess.DEVNULL, check=True, timeout=30)
    elif LOGIND_DROPIN.exists():
        subprocess.run(["sudo", "-n", "rm", "-f", str(LOGIND_DROPIN)], check=True, timeout=30)
    else:
        return
    subprocess.run(["sudo", "-n", "systemctl", "kill", "-s", "HUP", "systemd-logind"], check=True, timeout=30)
    want = 's "ignore"' if on else 's "suspend"'
    wait_for(lambda: logind("HandleLidSwitch") == want, f"logind's HandleLidSwitch {want}", timeout=10)


def logind_config():
    """logind's configuration as systemd reads it, each file's name included (systemd-analyze cat-config). Raises
    when that can't be read: an answer without the drop-in must mean there is none."""
    text = subprocess.run(["systemd-analyze", "cat-config", "systemd/logind.conf"], text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=30, check=True).stdout
    if "/etc/systemd/logind.conf" not in text:
        raise Failed(f"systemd-analyze cat-config names no /etc/systemd/logind.conf: {text[:200]!r}")
    return text


def suspend_put_back():
    """The kernel's suspend test and logind's lid setting back as they were, and whether they are: the test at none,
    and no drop-in in logind's configuration. The test first, and each on its own: a failure in one stops neither."""
    for step in (lambda: set_pm_test("none") if pm_test_level() not in (None, "none") else None,
                 lambda: lid_ignored(False)):
        try:
            step()
        except (Failed, OSError, subprocess.SubprocessError) as exc:
            print(json.dumps({"suspend put-back": str(exc)}), flush=True)
    try:
        return pm_test_level() in (None, "none") and LOGIND_DROPIN.name not in logind_config()
    except (Failed, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"suspend put-back": str(exc)}), flush=True)
        return False


def lock_wrapper_without_log(run):
    """``trial-log-off``: a copy of the installed flow-lock whose supervisor doesn't record (no FLOW_TRIAL_LOG=1)."""
    wrapper = Path(shutil.which("flow-lock")).resolve()
    text = wrapper.read_text()
    if "export FLOW_TRIAL_LOG=1\n" not in text:
        raise Failed(f"neutralise trial-log-off: no FLOW_TRIAL_LOG=1 in {wrapper}")
    copy = run / "flow-lock"
    copy.write_text(text.replace("export FLOW_TRIAL_LOG=1\n", ""))
    copy.chmod(0o755)
    return str(copy)


def suspend(run, how):
    """The lid closed on a uinput switch: logind suspends (``how`` "pm-test": through the kernel's freezer test, which
    thaws by itself after 5 s; "rtc": a real suspend, with an RTC alarm armed first to wake it), swayidle's
    before-sleep locks before the sleep, the lid opens, the lock is still there, the token unlocks it, and the places
    are as before, with the daily log's places line for that unlock."""
    import niri_flow_lock_smoke as locking
    import uinput

    record = base.read_record(run)
    if record["phase"] != "prepared":
        raise Failed(f"Not ready for the suspend: {record['phase']}")
    what = record.get("neutralised") or ""
    states = Path("/sys/power/state").read_text().split()
    if "freeze" not in states and "mem" not in states:
        raise Failed(f"The kernel offers no suspend: /sys/power/state {states}")
    if how == "pm-test" and not PM_TEST.exists():
        raise Failed(f"No {PM_TEST}: the kernel has no CONFIG_PM_DEBUG")
    if pm_test_level() not in (None, "none"):
        raise Failed(f"{PM_TEST} is at {pm_test_level()}, not none: another test's, or one not put back")
    if logind("LidClosed") != "b false":
        raise Failed(f"logind reads the lid as closed already: {logind('LidClosed')}")
    settings = {p: logind(p) for p in ("HandleLidSwitch", "HandleLidSwitchExternalPower", "HandleLidSwitchDocked",
                                       "Docked", "InhibitDelayMaxUSec")}
    check("suspend: logind's lid settings, as flow-air-check reports them", settings["Docked"] == "b false",
          json.dumps(settings) + f"; mem_sleep {Path('/sys/power/mem_sleep').read_text().strip()}")
    before, since = places(), time.time()
    lock = lock_wrapper_without_log(run) if what == "trial-log-off" else None
    found = {}

    class Places(locking.Smoke):
        def group_suspend(self):
            # The session's swayidle, as Niri starts it, with the flow-lock under test (its test PAM service).
            idle = self.swap_idle("suspend", lock=lock, drop=("before-sleep",) if what == "before-sleep" else ())
            inhibitors = subprocess.run(["busctl", "--system", "--json=short", "call", "org.freedesktop.login1",
                                         "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "ListInhibitors"],
                                        text=True, stdout=subprocess.PIPE, check=True, timeout=30).stdout
            held = [i for i in json.loads(inhibitors)["data"][0] if i[5] == idle]
            found["inhibitors"] = held
            self.step("suspend.inhibitor", f"swayidle {idle} holds {held or 'nothing'} with logind")
            cursor = journal_cursor()
            slept_before = asleep()
            devices = uinput.Devices()
            try:
                devices.lid("plugged")
                watched = wait_for(lambda: journal_line(journal_since(cursor), "systemd-logind",
                                                        r"^Watching system buttons on /dev/input/event\d+ "
                                                        r"\(Flow test lid switch\)"),
                                   "logind to watch the test's lid switch", timeout=15)
                self.step("suspend.watched", watched[2])
                if how == "pm-test":
                    set_pm_test("freezer")
                else:
                    subprocess.run(["sudo", "-n", "rtcwake", "-m", "no", "-s", "30"], check=True, timeout=30)
                # The freezer test stays set until the lid is open: logind suspends again for a lid still closed
                # once HoldoffTimeoutSec has passed since the resume, and that must not be a real sleep. The
                # finally below and the phase's own put it back however this ends.
                devices.lid("closed")
                found["returned"] = wait_for(
                    lambda: journal_line(journal_since(cursor), "systemd-sleep",
                                         r"^System returned from sleep operation"),
                    "the system to come back from its sleep", timeout=90, step=0.5)
                found["entries"] = journal_since(cursor)
                found["slept"] = asleep() - slept_before
                supervisor = self.marker_supervisor()
                if supervisor is None:
                    raise Failed("suspend: no flow-lock supervisor after the resume: the session isn't locked")
                pid, _ = self.secure_lock(supervisor, "suspend")
                found["lock_started"] = start_boottime(supervisor)
                self.step("suspend.locked", f"Flow's lock {pid} (supervisor {supervisor}) is secure after the resume")
                devices.lid("open")
                wait_for(lambda: logind("LidClosed") == "b false", "logind to read the lid open", timeout=10)
                if how == "pm-test":
                    set_pm_test("none")
                time.sleep(2)
                subprocess.run(["grim", str(run / "7-resumed-locked.png")], check=False, timeout=30)
                self.unlock(None, supervisor, "suspend.unlock")
                self.step("suspend.unlocked", "the right token unlocked it")
                found["opened"] = journal_line(journal_since(cursor), "systemd-logind", r"^Lid opened\.")
                devices.lid("unplugged")
            finally:
                devices.close()

    # A hang-up (ssh lost) or a stop ends the phase through the finally below, which puts the suspend test and
    # logind's lid setting back.
    def stop(number, _):
        raise Failed(f"suspend: stopped by signal {number}")
    handlers = {s: signal.signal(s, stop) for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)}
    if what == "lid-ignore":
        lid_ignored(True)
    try:
        smoke = Places(argparse.Namespace(lock="flow-lock", work=str(run / "lock"), shots=None, only=None,
                                          installed=True))
        smoke.run(["suspend"])
    finally:
        for number in handlers:  # a second hang-up or stop must not cut the put-back short
            signal.signal(number, signal.SIG_IGN)
        try:
            restored = suspend_put_back()
        finally:
            for number, handler in handlers.items():
                signal.signal(number, handler)
    check("suspend: logind's configuration has no test drop-in (systemd-analyze cat-config), and the kernel's "
          "suspend test is back at none", restored, f"pm_test {pm_test_level()}")
    entries = found["entries"]
    closed = journal_line(entries, "systemd-logind", r"^Lid closed\.")
    asked = journal_line(entries, "systemd-logind", r"^Suspending\.\.\.$")
    performed = journal_line(entries, "systemd-sleep", r"^Performing sleep operation")
    entry = journal_line(entries, "kernel", r"^PM: suspend entry \((s2idle|deep|shallow)\)")
    left = journal_line(entries, "kernel", r"^PM: suspend exit")
    opened = found["opened"]  # after the sleep's entries were read
    nothing_settled("suspend")
    check("suspend: logind saw the lid close (journal)", closed is not None, str(closed))
    if how == "pm-test":
        # The kernel's freezer test: every task frozen, held 5 s, then thawed (kernel/power/suspend.c's lines).
        froze = journal_line(entries, "kernel", r"^Freezing user space processes completed")
        held = journal_line(entries, "kernel", r"^PM: suspend debug: Waiting for \d+ second")
        thawed = journal_line(entries, "kernel", r"^Restarting tasks.*[Dd]one")
        check("suspend: the kernel froze the tasks, held them and thawed them (its freezer test, journal)",
              None not in (froze, held, thawed), json.dumps([froze, held, thawed]))
    check("suspend: logind suspended for it, and the kernel went in and came out of its suspend (journal)",
          None not in (closed, asked, performed, entry, left) and closed[0] <= asked[0] <= performed[0] <= entry[0] <= left[0],
          json.dumps([asked, performed, entry, left, journal_line(entries, "kernel", r"^PM: suspend debug")]))
    sleep_lock = [i for i in found["inhibitors"] if "sleep" in i[0].split(":") and i[3] == "delay"]
    check("suspend: swayidle held logind's sleep with a delay lock (its before-sleep)", bool(sleep_lock),
          json.dumps(found["inhibitors"]))
    # The supervisor's start in the boot clock, the kernel's suspend entry in the monotonic clock plus the time slept
    # before it (none, under the freezer test).
    entered = entry[0] / 1e6 + (time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)
                                 - found["slept"])
    check("suspend: swayidle's before-sleep started Flow's lock before the kernel's suspend entry",
          found["lock_started"] < entered, f"lock started at {found['lock_started']:.2f} s, suspend entry at "
                                           f"{entered:.2f} s (boot clock)")
    check("suspend: logind saw the lid open again (journal)", opened is not None, str(opened))
    after = wait_for(lambda: (p := places()) == before and p, lambda: f"suspend: the places as before: {before}, "
                                                                      f"have {places()}", timeout=10)
    check("suspend: the same windows (Niri IDs), places, sizes, focus and pins after the resume and unlock", True,
          json.dumps(after["columns"]))
    check("suspend: no Flow error in the shell", ipc("spaces_error") == "", ipc("spaces_error"))
    # The daily log: a places line at that unlock, "resume" when the boot clock ran ahead of the monotonic one
    # (a real sleep), "unlock" when it didn't (the freezer test thaws without the clocks stopping).
    moment = "resume" if found["slept"] > 2 else "unlock"
    try:
        lines = wait_for(lambda: trial_records("places", since), "the daily log's places line", timeout=10)
    except Failed:
        lines = []
    check(f"suspend: the daily log records the unlock's places, moment {moment!r} (slept {found['slept']:.1f} s), "
          "three expected, none lost", [(e.get("moment"), e.get("expected"), e.get("lost", [])) for e in lines]
          == [(moment, 3, [])], json.dumps(lines))
    screenshot(run, "7-after-suspend.png")
    screenshot(run, "7-after-suspend-group.png", group=True)
    shutil.rmtree(run / "lock", ignore_errors=True)
    return {"result": "pass", "after": "suspend", "slept": round(found["slept"], 1), "how": how}


def shares_trace(label):
    """The stacked Group's saved shares in groups.json and session.json, and its heights on screen, when the run is
    stacked: where a change of the saved shares comes from."""
    def shares(name):
        try:
            return [g.get("stack_ratios") for g in load(name).get("groups", [])]
        except (OSError, ValueError):
            return None
    try:
        now = heights()
    except (Failed, OSError, subprocess.SubprocessError, ValueError, StopIteration):
        now = None
    print(json.dumps({"shares": label, "groups.json": shares("groups.json"), "session.json": shares("session.json"),
                      "heights": now, "controller": settle_stats()}), flush=True)


class LayoutWatch:
    """The trial's windows as Niri places them (app, column, row, height), each time that changes, every 50 ms in a
    thread: how recovery builds a stacked Group."""
    def __init__(self):
        self.seen, self.done, self.start = [], [], time.monotonic()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()

    def watch(self):
        while not self.done:
            try:
                now = sorted((tuple(w["layout"]["pos_in_scrolling_layout"] or ()), NAMES.get(w.get("app_id"), w.get("app_id")),
                              w["id"], w["layout"]["tile_size"][1]) for w in read("windows")
                             if w["layout"].get("pos_in_scrolling_layout"))
            except (Failed, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                now = None
            if not self.seen or self.seen[-1][1] != now:
                self.seen.append((round(time.monotonic() - self.start, 2), now))
            time.sleep(0.05)

    def stop(self, label):
        self.done.append(True)
        self.thread.join()
        print(json.dumps({"layout watch": label, "changes": self.seen}), flush=True)


def nothing_settled(label):
    """The run never drags: a resize the controller settled as a hand's, or an app's own size it stopped putting back,
    is a resize it took for the wrong one's (its counters, for this session's controller)."""
    stats = settle_stats()
    check(f"{label}: the controller settled no resize as a drag, and put back each app's own",
          stats is not None and stats.get("settles") == 0 and stats.get("own_resizes_kept") == 0, json.dumps(stats))


def settle_stats():
    """The resident controller's counters of resizes Flow didn't make: settles (a hand's), put-backs (an app's own),
    refusals. None when it doesn't answer."""
    import hashlib
    import socket
    state_home = os.environ.get("XDG_STATE_HOME") or str(HOME / ".local/state")
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    path = runtime / f"flow-controller-{hashlib.md5(state_home.encode()).hexdigest()[:12]}.sock"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(5)
            connection.connect(str(path))
            connection.sendall(b'{"get": "stats"}\n')
            with connection.makefile("rb") as answers:
                stats = next((m["reply"] for m in map(json.loads, answers) if "reply" in m), None)
    except (OSError, ValueError, StopIteration):
        return None
    return {k: v for k, v in (stats or {}).items() if "settle" in k or k.startswith("own_")}


def group_diagnosis(how):
    """Who may have changed the Group's saved shares: the controller's settle counters (a resize it took for a hand's),
    the heights now, and the shell's journal since Niri started."""
    stats = settle_stats()
    up = subprocess.run(["systemctl", "--user", "show", "niri", "-p", "ActiveEnterTimestamp", "--value"], text=True,
                        stdout=subprocess.PIPE).stdout.strip()
    journal = subprocess.run(["journalctl", "--user", "-u", "flow-shell", "--since", up or "-5min", "-o", "short-monotonic",
                              "--no-pager", "-q"], text=True, stdout=subprocess.PIPE).stdout.splitlines()
    try:
        saved = [{k: g.get(k) for k in ("members", "stack_ratios")} for g in load("session.json").get("groups", [])]
    except (OSError, ValueError):
        saved = None
    print(json.dumps({"group diagnosis": how, "heights": heights(), "session.json groups": saved,
                      "settles": stats,
                      "journal": [line for line in journal if re.search(r"settle|resiz|refus|recover|height", line, re.I)][-30:]}),
          flush=True)


def diagnose(how, record):
    """What the Group's apps measure, against the saved shares, now and a few seconds later: a refusal or a late
    width."""
    output = next(iter(o for o in read("outputs").values() if o.get("logical")), {}).get("logical", {})
    for wait in (0, 2, 5):
        time.sleep(wait)
        found = {NAMES.get(w["app_id"]): (w["layout"]["tile_size"], w["layout"]["window_size"],
                                         w["layout"].get("pos_in_scrolling_layout")) for w in ours()}
        print(json.dumps({"diagnose": how, "after_s": wait, "display": output.get("width"),
                          "saved_widths": record.get("widths"), "saved_group": record.get("group"), "now": found}),
              flush=True)


def neutralised_steps(run, record, wrapper):
    """A copy, in the run folder, of the steps ``wrapper`` (flow-logout or flow-power) runs in its unit, changed as
    ``record``'s neutralisation says: in the steps, or else in their flow-close-browsers, of which it then runs a changed
    copy."""
    name = {"flow-logout": "flow-logout-now", "flow-power": "flow-power-now"}[wrapper]
    path = Path(re.search(rf"/nix/store/\S*-{name}", Path(shutil.which(wrapper)).read_text()).group(0))
    steps = path.read_text()
    old, new = NEUTRALISE[record["neutralised"]][1:]
    if old not in steps:
        closer = re.search(r"/nix/store/\S*-flow-close-browsers", steps)
        text = Path(closer.group(0)).read_text() if closer else ""
        if old not in text:
            raise Failed(f"neutralise {record['neutralised']}: {old!r} not in {path} or its flow-close-browsers")
        copy = run / "flow-close-browsers"
        copy.write_text(text.replace(old, new))
        copy.chmod(0o755)
        old, new = closer.group(0), str(copy)
    copy = run / name
    copy.write_text(steps.replace(old, new))
    copy.chmod(0o755)
    return copy


def reboot(run):
    """Search's Restart, as the shell runs it, with a watch of how the browsers exit (see the module's docstring)."""
    record = base.read_record(run)
    if record["phase"] not in ("prepared", "checked reboot", "checked relogin"):
        raise Failed(f"Not ready for a reboot: {record['phase']}")
    refused(run)
    base.without_recovery_key("reboot")
    record["phase"] = "rebooting"
    record.pop("browser_exits", None)  # the last log out's
    record.pop("browsers_left", None)
    base.write_record(run, record)
    watch = f"flow-trial-restart-watch-{os.getpid()}"
    subprocess.run(["sudo", "-n", "systemd-run", "--quiet", "--collect", f"--unit={watch}",
                    f"--property=Before=user@{os.getuid()}.service", f"--property=User={os.getuid()}",
                    "--property=TimeoutStopSec=30", sys.executable, str(Path(__file__).resolve()), "watch-exits",
                    str(run)], check=True, timeout=60)
    wait_for(lambda: (run / "watching").exists(), f"the watch {watch} to start", timeout=15)
    unit = ["systemd-run", "--user", "--quiet", "--collect", "--wait", "--slice=session.slice",
            f"--unit=flow-restart-test-{os.getpid()}"]
    if (record.get("neutralised") or "").startswith("restart"):
        command = [str(neutralised_steps(run, record, "flow-power")), "reboot"]
    else:
        command = ["flow-search", "--open", "command", "restart"]
    record["restart_by"] = command
    base.write_record(run, record)
    print(json.dumps({"rebooting": base.boot_id(), "by": " ".join(command), "watch": watch}), flush=True)
    # Not checked: the shutdown may end this ssh session before systemd-run returns. The runner waits for a new boot.
    subprocess.run(unit + command, timeout=60, stdout=subprocess.DEVNULL)
    return {"result": "rebooting"}


def refused(run):
    """flow-power where logind would ask (this ssh session): systemctl at once, refused, and nothing closed."""
    if not shutil.which("flow-power"):
        print(json.dumps({"note": "reboot: no flow-power installed; its refusal not tried"}), flush=True)
        return
    asked = subprocess.run(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager", "CanReboot"], text=True, stdout=subprocess.PIPE,
                           timeout=30).stdout.strip()
    if asked == 's "yes"':
        print(json.dumps({"note": "reboot: logind would restart from this ssh session; the refusal not tried"}),
              flush=True)
        return
    before, boot = places(), base.boot_id()
    tried = subprocess.run(["flow-power", "reboot"], stdin=subprocess.DEVNULL, text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=60)
    time.sleep(2)
    shell = subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode == 0
    check(f"reboot: where logind asks ({asked}), flow-power reboot fails and closes nothing: the same boot, the shell "
          "running, the same windows, places and pins",
          tried.returncode != 0 and base.boot_id() == boot and shell and places() == before,
          f"exit {tried.returncode}: {tried.stdout.strip()!r}; shell running: {shell}")


def watch_exits(run):
    """Run by the reboot phase as a system unit: once the shutdown stops it, after the user's manager, records how the
    browsers exited and whether any of their processes were left."""
    stopped = []
    signal.signal(signal.SIGTERM, lambda *_: stopped.append(time.monotonic()))
    (run / "watching").write_text(str(os.getpid()))
    while not stopped:
        time.sleep(0.5)
    record = base.read_record(run)
    record["browser_exits"] = browser_exits()
    record["browsers_left"] = app_processes()
    base.write_record(run, record)
    (run / "watching").unlink(missing_ok=True)
    os.sync()
    return {"result": "recorded"}


def logout_armed():
    try:
        rows = json.loads(ipc("search_view"))["rows"]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False
    return any(r["title"] == "Log out" and r["armed"] for r in rows)


def by_chord(run, before):
    """Super+Shift+E on a real (uinput) keyboard, then Enter to what asks. What asked is noted, not required: the
    process check shows whether the apps closed first. Returns whether the chord alone left the session running,
    checked once logged in again."""
    import uinput
    devices = uinput.Devices()
    try:
        devices.keys("super", "leftshift", "e")
        try:
            wait_for(logout_armed, "Search's Log out armed", timeout=3, step=0.1)
            asked = "Flow's Search, its Log out chosen and armed"
        except Failed:
            asked = "not Flow's Search (no Log out row armed)"
        time.sleep(1)
        alone = (subprocess.run(["systemctl", "--user", "is-active", "--quiet", "niri"]).returncode == 0
                 and base.niri_session() == before)
        print(json.dumps({"note": f"logout: Super+Shift+E asked: {asked}"}), flush=True)
        if alone:
            subprocess.run(["grim", str(run / "5-chord-asks.png")], check=False, timeout=30)
            devices.keys("enter")
    finally:
        devices.close()
    return alone


def logout(run, by="search"):
    """Flow's own Log out, as Search runs it (flow-search --open command logout, which runs flow-logout), or by Niri's
    Super+Shift+E (``by="chord"``); then SDDM logs in again, as the reboot smoke's log out does."""
    record = base.read_record(run)
    if record["phase"] not in ("prepared", "checked reboot", "checked relogin"):
        raise Failed(f"Not ready for a log out: {record['phase']}")
    before = base.niri_session()
    if stacked(record):
        shares_trace(f"logout ({by}): start")
    record["phase"] = "logging out"
    record["logout_by"] = by
    record.pop("browser_exits", None)  # the restart's or the last log out's
    base.write_record(run, record)
    alone = None
    if by == "chord":
        command = ["Super+Shift+E", "Enter"]
        alone = by_chord(run, before)
    elif (record.get("neutralised") or "").startswith("logout"):
        command = ["systemd-run", "--user", "--quiet", "--collect", "--slice=session.slice",
                   f"--unit=flow-logout-test-{os.getpid()}", str(neutralised_steps(run, record, "flow-logout"))]
    else:
        command = ["flow-search", "--open", "command", "logout"]
    if by != "chord":
        subprocess.run(command, check=True, timeout=30, stdout=subprocess.DEVNULL)
    wait_for(lambda: subprocess.run(["systemctl", "--user", "is-active", "--quiet", "niri"]).returncode != 0,
             "the Niri session to end", timeout=60, step=0.05)
    # The apps close first: none may outlive Niri. Under Niri's own quit both Firefoxes and Chromium ran on after it,
    # without their display, and sometimes crashed (their crash reporters open at the next login, which verify sees).
    left = app_processes()
    record["browser_exits"] = browser_exits()
    base.write_record(run, record)
    check(f"logout: Flow's log out ({' '.join(command)}) ended the Niri session", True)
    # Checked once logged in again, so that a failure leaves a session for put-back.
    subprocess.run(["sudo", "-n", "systemctl", "restart", "display-manager"], check=True, timeout=60)

    def new_session():
        try:
            base.session_environment()
            return base.niri_session() != before
        except (Failed, OSError, subprocess.SubprocessError):
            return False
    wait_for(new_session, "a new Niri session", timeout=120, step=1)
    check("logout: logged in again, a new Niri session", True)
    if alone is not None:
        check("logout: Super+Shift+E alone ended nothing", alone)
    check("logout: no Firefox or Chromium process outlived Niri (the apps closed first)", not left,
          f"still running as Niri ended: {len(left)} processes, {left}")
    return {"result": "logged in again"}


def check_after(run, how):
    record = base.read_record(run)
    expected = {"reboot": "rebooting", "relogin": "logging out"}[how]
    if record["phase"] != expected:
        raise Failed(f"The run's phase is {record['phase']!r}, not {expected!r}")
    started = time.monotonic()
    session = base.niri_session()
    if how == "reboot":
        check("reboot: a new boot", base.boot_id() != record["checked"]["boot"], base.boot_id())
    else:
        check("relogin: the same boot, a new Niri session",
              base.boot_id() == record["checked"]["boot"] and session != record["checked"]["session"], session)
    system = os.readlink("/run/current-system")
    check(f"{how}: the installed system", True, system)
    watch = LayoutWatch() if stacked(record) else None
    if stacked(record):
        shares_trace(f"{how}: logged in, before recovery finished")

    def recovered():
        state = base.recovery()
        if state["paused"] and state["message"] and not state["working"]:
            diagnose(how, record)
            raise Failed(f"{how}: automatic recovery paused: {state['message']}")
        return state["setting"] and not state["paused"] and not state["working"] and state
    try:
        state = wait_for(recovered, lambda: f"{how}: automatic recovery to finish: {base.recovery()}", timeout=180,
                         step=0.5)
    finally:
        if watch:
            time.sleep(3)  # the Group's heights may settle after recovery says it has finished
            watch.stop(f"{how}: from the login to 3 s after recovery finished")
    niri_up = subprocess.run(["systemctl", "--user", "show", "niri", "-p", "ActiveEnterTimestampMonotonic", "--value"],
                             text=True, stdout=subprocess.PIPE).stdout.strip()
    since = time.clock_gettime(time.CLOCK_MONOTONIC) - int(niri_up) / 1e6 if niri_up.isdigit() and niri_up != "0" else None
    check(f"{how}: automatic recovery finished on its own", True,
          f"{time.monotonic() - started:.0f} s after this check started"
          + (f", {since:.0f} s after Niri started" if since else "") + f"; {state['message']}")
    verify(how, record, session)
    exits = record.get("browser_exits") or {}
    firefoxes = exits.get("firefox", {})
    at = {"reboot": "the restart", "relogin": "the log out"}[how]
    if how == "reboot":
        # Read too soon, a running browser's files look like a crash's: the watch must have read after them.
        check("reboot: the restart's watch read after every Firefox and Chromium process had gone",
              "browsers_left" in record and record["browsers_left"] == [], json.dumps(record.get("browsers_left")))
    check(f"{how}: both Firefoxes quit at {at}, not crashed (shutdown checkpoints in each profile)",
          len(firefoxes) == 2 and all(e and all(e.get(c) for c in SHUTDOWN) for e in firefoxes.values()),
          json.dumps(firefoxes))
    check(f"{how}: Chromium quit at {at} as when its windows close (its profile's exit_type Normal, not "
          "SessionEnded or Crashed as after a SIGTERM)",
          exits.get("chromium") == "Normal", json.dumps(exits.get("chromium")))
    shot = {"reboot": "3-after-reboot", "relogin": "4-after-relogin"}[how]
    if how == "relogin" and record.get("logout_by") == "chord":
        shot = "6-after-chord-relogin"
    screenshot(run, f"{shot}.png")
    screenshot(run, f"{shot}-group.png", group=True)
    check(f"{how}: automatic recovery on and not paused",
          (lambda r: r["setting"] and not r["paused"])(base.recovery()), json.dumps(base.recovery()))
    if stacked(record):
        shares_trace(f"{how}: end of the check")
    nothing_settled(how)
    record["phase"] = f"checked {how}"
    record["checked"] = {"boot": base.boot_id(), "session": session}
    base.write_record(run, record)
    return {"result": "pass", "after": how, "system": system}


def browser_profiles():
    """The browser's Firefox profile folders (those with a prefs.js or sessionCheckpoints.json), wherever Firefox made
    them."""
    return sorted({f.parent for folder in (".mozilla/firefox", ".config/mozilla/firefox")
                   for name in ("prefs.js", "sessionCheckpoints.json") for f in HOME.glob(f"{folder}/*/{name}")})


def browser_exits():
    """How the browsers last exited: each Firefox profile's sessionCheckpoints.json (None where it has none), the
    browser's wherever Firefox made it and Figma's; and the exit_type in Chromium's default profile (Normal or
    Crashed)."""
    data = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
    profiles = browser_profiles() + [data / "flow/figma-firefox"]
    found = {}
    for profile in profiles:
        try:
            found[str(profile)] = json.loads((profile / "sessionCheckpoints.json").read_text())
        except (OSError, ValueError):
            found[str(profile)] = None
    try:
        chromium = json.loads((HOME / ".config/chromium/Default/Preferences").read_text())["profile"].get("exit_type")
    except (OSError, ValueError, KeyError):
        chromium = None
    return {"firefox": found, "chromium": chromium}


def app_processes():
    """This user's Firefox and Chromium processes, by their executable."""
    found = []
    for proc in Path("/proc").iterdir():
        try:
            if proc.name.isdigit() and proc.stat().st_uid == os.getuid():
                exe = os.readlink(proc / "exe")
                if re.search(r"-(firefox|chromium)[^/]*/", exe):
                    found.append(int(proc.name))
        except OSError:
            pass
    return found


def put_back(run):
    record = base.read_record(run)
    if record["phase"] == "put back":
        return {"result": "already put back"}
    # A restart's watch, where the restart didn't come (it records on its stop, before the record is put back).
    subprocess.run(["sudo", "-n", "systemctl", "stop", "flow-trial-restart-watch-*"], check=False, timeout=60)
    for w in ours():
        niri("action", "close-window", "--id", w["id"])
    try:
        wait_for(lambda: not app_processes(), "Firefox and Chromium to exit", timeout=30)
    except Failed:
        for pid in app_processes():
            os.kill(pid, signal.SIGTERM)
        try:
            wait_for(lambda: not app_processes(), "Firefox and Chromium to exit after SIGTERM", timeout=10)
        except Failed:
            for pid in app_processes():
                os.kill(pid, signal.SIGKILL)
    for w in read("windows"):  # a keyring prompt, in a neutralised run
        if w.get("app_id") == "gcr-prompter":
            niri("action", "close-window", "--id", w["id"])
    def remove(path):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    back = True
    for path in APP_DIRS + KEYRING_FILES:
        aside = record["aside"].get(str(path))
        if aside and Path(aside[0]).exists():
            remove(path)
            Path(aside[0]).rename(path)
        elif not aside:  # what the run made where nothing was
            remove(path)
        back = back and (path.exists() and path.stat().st_ino == aside[1] if aside else not path.exists())
    if not record.get("keyrings_existed", True) and KEYRINGS.exists() and not any(KEYRINGS.iterdir()):
        KEYRINGS.rmdir()
    check("put-back: the apps' folders and keyring files back (the same ones, by inode), and none the run made",
          back and KEYRINGS.exists() == record.get("keyrings_existed", True),
          json.dumps({p: v[1] for p, v in record["aside"].items()}))
    remove_dropin(record)
    check("put-back: no neutralising drop-in left for the shell", not DROPIN.exists(), str(DROPIN))
    # A suspend phase that stopped half way: logind's lid setting and the kernel's suspend test back. The reboot
    # smoke's put-back runs whatever this finds: it closes its own test windows (none here), then puts back the state
    # and settings, removes the entries, and the markers; it restarts the shell, now the installed one.
    base.test_windows = lambda run: []
    try:
        check("put-back: logind's configuration has no test drop-in (systemd-analyze cat-config), and the kernel's "
              "suspend test at none", suspend_put_back(), f"pm_test {pm_test_level()}")
    finally:
        result = base.put_back(run)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--screen-lock")
    phases = parser.add_subparsers(dest="phase", required=True)
    for name in ("prepare", "lock", "suspend", "reboot", "watch-exits", "logout", "check", "put-back"):
        phase = phases.add_parser(name)
        phase.add_argument("run", type=Path)
        if name == "prepare":
            phase.add_argument("--neutralise", choices=sorted(NEUTRALISE))
            phase.add_argument("--layout", choices=LAYOUTS, default="side-by-side",
                               help="the Group's layout: side by side with unequal widths, or stacked with unequal "
                                    "heights")
        if name == "logout":
            phase.add_argument("--by", choices=("search", "chord"), default="search")
        if name == "suspend":
            phase.add_argument("--how", choices=("pm-test", "rtc"), required=True,
                               help="pm-test: the kernel's freezer test (thaws by itself in 5 s; for a machine that "
                                    "can't wake itself); rtc: a real suspend, woken by an RTC alarm 30 s later")
        if name == "check":
            phase.add_argument("--after", required=True, choices=("reboot", "relogin"))
    args = parser.parse_args()
    held = base.held(args.screen_lock) if args.screen_lock else None
    if args.phase == "check":
        base.wait_for_session()
    elif args.phase != "watch-exits":  # a system unit's, with no session
        base.session_environment()
    run = args.run.expanduser().resolve()
    result = {"prepare": lambda: prepare(run, args.neutralise, args.layout), "lock": lambda: lock(run), "suspend": lambda: suspend(run, args.how),
              "reboot": lambda: reboot(run), "watch-exits": lambda: watch_exits(run),
              "logout": lambda: logout(run, args.by), "check": lambda: check_after(run, args.after),
              "put-back": lambda: put_back(run)}[args.phase]()
    if args.phase != "watch-exits":
        result["niri"] = niri("version").strip()
    print(json.dumps(result), flush=True)
    del held


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Trial apps test failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
