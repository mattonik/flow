#!/usr/bin/env python3
"""Keeping the work, on the installed system: saving that pauses is seen, a pinned Group comes back after a log out with saving paused, and a pin whose app is
gone says so.

``run RUN --mail THUNDERBIRD`` starts as tests/niri_reboot_pins_smoke.py's ``prepare`` does (the real state backed
up into RUN; Mail pinned, then the Group Studio + Notes pinned, Files and Scratch open, saved). Then, each step
checked before the next:

1. ``closed``: the pinned Group made side by side, and Notes closed. Automatic saving goes on (every save refused
   this, so saving paused, and the next login set the session aside): session.json is saved again with Scratch
   focused, and still holds the whole Group, side by side. Then Notes opens for the Group again (the switcher's Open
   missing app) and the Group is a stack again.
2. ``paused``: Notes taken out of the stack by hand: the pinned Group is separated, and automatic saving pauses (a
   pause the user did not ask for). The shell says so: ``saving_paused``, the Island's *Saving
   paused*, Quick settings' row, Log out's footer and the Desk's tagline (screenshots 2–5).
3. ``login``: Niri quits and the display manager logs in again. The saved session is stale, so it is set aside, and
   the pinned spaces open: Mail, and Studio over Notes, nothing else (screenshot 6).
4. ``open-all``: Studio and Notes closed; Super+2, one action, opens both in their stack again (screenshot 7).
5. ``not-installed``: Mail's desktop entry taken away and its window closed: the pin says *Not installed*
   (``spaces_view``; screenshot 8, the Desk with its *Unpin*).

Whatever happens, the run is put back (tests/niri_reboot_pins_smoke.py's ``put_back``: the real state, settings,
desktop entries and markers byte for byte, recovery paused for this new Niri session with the real mark kept).

``--neutralise NAME`` first runs the installed system with one fix undone: the session Python's copy (``restore.py``
or ``spaces.py``) or the shell's (``shell.qml``) changed in RUN, ``__pycache__`` removed, and bind-mounted over the
store path (``sudo -n mount --bind``; unmounted before the shell starts again at put-back). Each must fail its own
step: ``save-whole`` at 1, ``sign`` at 2, ``pins-at-login`` at 3, ``open-group`` at 4, ``installed`` at 5.

``put-back RUN`` puts back a run that stopped before its own put-back. The guest must have Flow installed, log in
to Niri automatically, have one display, no window open, and ``sudo -n`` for the display manager and mount. Prints
one JSON line per check; exits 1 at the first that fails.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import niri_reboot_pins_smoke as base  # noqa: E402
from niri_reboot_pins_smoke import APPS, Failed, check, columns, ipc, niri, read, recovery, wait_for  # noqa: E402

PAUSED_TEXT = "Automatic saving is paused: what is open now won’t come back after a log out or restart."
LOG_OUT_TEXT = "Saving is paused: what is open now won’t come back. Choose Save session first."
PINNED = [["mail"], ["studio", "notes"]]
# What each neutralisation changes, and in which file: the session Python's or the shell's.
NEUTRALISE = {
    "save-whole": ("restore.py", "        return not any(spaces.member_candidates(group, app, tiled))\n",
                   "        return False\n"),
    "sign": ("shell.qml", "    readonly property bool savingPaused: recoveryAnswered && ",
             "    readonly property bool savingPaused: false && "),
    "pins-at-login": ("restore.py", "                opened, left = pins_for_login(path) or (False, [])\n",
                      "                opened, left = False, []\n"),
    "open-group": ("spaces.py", "                if closed_apps and all_closed(group, windows):\n                    raise GroupClosed",
                   "                if False:\n                    raise GroupClosed"),
    "installed": ("spaces.py", '"available": live, "installed": live or installed(p.get("members") or [p.get("app_id")]),',
                  '"available": live, "installed": True,'),
}


def screenshot(run, name):
    """The whole screen, as it is."""
    subprocess.run(["grim", str(run / name)], check=False, timeout=30)


def not_paused(step):
    state = recovery()
    if state["paused"] or state["saving_paused"]:
        raise Failed(f"{step}: automatic saving paused: {state['message']} {state['pause_reason']}")
    return state


def saved(step, focused):
    """session.json saved with ``focused`` focused, Mail and the Group whole; saving not paused meanwhile."""
    def done():
        not_paused(step)
        data = base.load("session.json")
        apps = [(e.get("app_id"), e.get("focused")) for e in data["windows"]]
        groups = [g.get("members") for g in data.get("groups", [])]
        return ((APPS[focused], True) in apps and groups == [[APPS["studio"], APPS["notes"]]]
                and {APPS["studio"], APPS["notes"], APPS["mail"]} <= {a for a, _ in apps}) and data
    return wait_for(done, lambda: f"{step}: an automatic save with {focused} focused: "
                    f"{json.dumps(base.session_shape(base.load('session.json')))}", timeout=120, step=0.5)


def layout(group_id):
    return next(g for g in base.load("groups.json")["groups"] if g["id"] == group_id).get("layout", "stack")


def closed(run, record):
    """Notes closed while the pinned Group is side by side, which every save refused, so saving paused. Then Notes
    back for the Group (Open missing app) and the Group a stack again, as it started."""
    group = record["group"]["id"]
    base.focus("studio")
    base.spaces("group-layout", group)
    wait_for(lambda: layout(group) == "side-by-side" and columns()[1:3] == [["studio"], ["notes"]],
             lambda: f"the Group side by side: {columns()}", timeout=30)
    niri("action", "close-window", "--id", base.window("notes")["id"])
    wait_for(lambda: not [w for w in read("windows") if w.get("app_id") == APPS["notes"]], "Notes to close")
    base.focus("scratch")
    base.spaces("refresh")
    data = saved("closed", "scratch")
    check("closed: with Notes, an app of the pinned side-by-side Group, closed, automatic saving went on and kept "
          "the Group whole", [g.get("layout") for g in data["groups"]] == ["side-by-side"],
          json.dumps(base.session_shape(data)))
    check("closed: the saved session is what is open (session.json.current)",
          (base.state_folder() / base.CURRENT).exists())
    base.focus("studio")
    base.spaces("open-group-member", group)
    wait_for(lambda: columns()[1:3] == [["studio"], ["notes"]], lambda: f"Notes back beside Studio: {columns()}")
    base.spaces("group-layout", group)
    wait_for(lambda: layout(group) == "stack" and columns()[1] == ["studio", "notes"],
             lambda: f"the Group a stack again: {columns()}", timeout=30)
    not_paused("closed")


def paused(run):
    # Notes taken out of the stack by hand: the pinned Group is separated, which a save cannot keep, so saving
    # pauses, as for any refusal.
    base.focus("notes")
    niri("action", "expel-window-from-column")
    wait_for(lambda: ["notes"] in columns() and ["studio"] in columns(),
             lambda: f"Notes in a column of its own: {columns()}")
    base.spaces("refresh")
    state = wait_for(lambda: (lambda r: r["paused"] and not r["working"] and r)(recovery()),
                     lambda: f"automatic saving to pause: {recovery()}", timeout=150, step=0.5)
    check("paused: the separated pinned Group paused automatic saving", True, state["message"])
    check("paused: the shell says saving is paused", recovery()["saving_paused"], json.dumps(recovery()))
    check("paused: session.json is no longer marked what is open", not (base.state_folder() / base.CURRENT).exists())
    ipc("island")
    wait_for(lambda: json.loads(ipc("island_state"))["open"], "the Island to open")
    screenshot(run, "2-island-saving-paused.png")
    ipc("island")
    ipc("quick_open")
    time.sleep(1)
    screenshot(run, "3-quick-settings-saving-paused.png")
    ipc("quick")
    check("paused: Log out asks, and its footer says what would be lost",
          ipc("logout") == "asked" and wait_for(lambda: json.loads(ipc("search_view"))["footer"] == LOG_OUT_TEXT,
                                                lambda: f"Log out's footer: {json.loads(ipc('search_view'))['footer']}",
                                                timeout=10))
    time.sleep(0.5)
    screenshot(run, "4-log-out-saving-paused.png")
    subprocess.run(["wtype", "-k", "Escape"], check=False, timeout=10)
    wait_for(lambda: ipc("search_state") == "closed", "search to close")
    wait_for(lambda: ipc("desk_open") == "open", "the Desk to open")  # it opens the Desk, then says it is open
    time.sleep(1)
    screenshot(run, "5-desk-saving-paused.png")
    ipc("leave")


def logout(run, record):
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
    check("login: logged out and in again, a new Niri session", True, base.niri_session())


def login(run):
    state = wait_for(lambda: (lambda r: not r["working"] and r["message"] and r)(recovery()),
                     lambda: f"automatic recovery to answer: {recovery()}", timeout=120, step=0.5)
    check("login: the stale saved session was set aside", bool(state["set_aside"]), json.dumps(state))
    wait_for(lambda: columns() == PINNED, lambda: f"the pinned spaces, Mail then Studio over Notes: {columns()}",
             timeout=90, step=0.5)
    check("login: the pinned spaces came back, and nothing else", True, json.dumps(state["message"]))
    base.screenshot(run, "6-after-login-pins-back.png")


def open_all(run):
    for name in ("studio", "notes"):
        niri("action", "close-window", "--id", base.window(name)["id"])
    wait_for(lambda: columns() == [["mail"]], lambda: f"only Mail open: {columns()}")
    base.spaces("refresh")
    wait_for(lambda: not json.loads(ipc("spaces_view"))["pins"][1]["window_ids"], "the Group's pin to have no window")
    base.key(2)
    wait_for(lambda: columns() == PINNED, lambda: f"Super+2 to open Studio over Notes: {columns()} {ipc('toast')}",
             timeout=60, step=0.5)
    check("open-all: Super+2 on the closed Group's pin opened both its apps in their stack", True)
    base.screenshot(run, "7-open-all.png")


def not_installed(run):
    entry = base.applications() / f"{APPS['mail']}.desktop"
    entry.replace(run / entry.name)
    niri("action", "close-window", "--id", base.window("mail")["id"])
    wait_for(lambda: ["mail"] not in columns(), "Mail to close")
    base.spaces("refresh")
    wait_for(lambda: json.loads(ipc("spaces_view"))["pins"][0]["installed"] is False,
             lambda: f"Mail's pin to say not installed: {ipc('spaces_view')}", timeout=20)
    check("not-installed: Mail's pin, its app gone, says Not installed", True)
    wait_for(lambda: ipc("desk_open") == "open", "the Desk to open")  # it opens the Desk, then says it is open
    time.sleep(1)
    screenshot(run, "8-not-installed-unpin.png")
    ipc("leave")


# Neutralising ----------------------------------------------------------------------------------------------------

def installed_path(what):
    """What the copy is mounted over: the session Python's folder every Flow wrapper names, or the shell's store
    file itself (/etc/flow/shell.qml links to a store path of its own)."""
    if NEUTRALISE[what][0] == "shell.qml":
        return Path(os.path.realpath(base.SHELL))
    wrapper = Path(shutil.which("flow-recovery")).resolve().read_text()
    found = re.search(r'(/nix/store/[^":]*-flow-session-python)', wrapper)
    if not found:
        raise Failed("flow-recovery's wrapper names no session Python: its shape has changed")
    return Path(found.group(1))


def neutralise(run, what):
    name, old, new = NEUTRALISE[what]
    store = installed_path(what)
    copy = run / "neutralised"
    shutil.rmtree(copy, ignore_errors=True)
    if store.is_dir():
        shutil.copytree(store, copy, symlinks=True)
        subprocess.run(["chmod", "-R", "u+w", str(copy)], check=True)
        shutil.rmtree(copy / "__pycache__", ignore_errors=True)  # Nix's .pyc are unchecked: the edit would not run
        source, mounted = copy / name, store / name
    else:
        shutil.copyfile(store, copy)
        source, mounted = copy, store
    text = source.read_text()
    if text.count(old) != 1:
        raise Failed(f"neutralise {what}: {old.strip()!r} is not once in {source}")
    source.write_text(text.replace(old, new))
    subprocess.run(["sudo", "-n", "mount", "--bind", str(copy), str(store)], check=True, timeout=30)
    check(f"neutralise {what}: {store} is the changed copy", new in mounted.read_text())
    return store


def unmount(store):
    subprocess.run(["sudo", "-n", "umount", str(store)], check=False, timeout=30)
    check(f"neutralised: {store} unmounted, as installed again",
          subprocess.run(["findmnt", str(store)], stdout=subprocess.DEVNULL).returncode != 0)


def run_test(run, mail):
    base.prepare(run, mail)
    record = base.read_record(run)
    screenshot(run, "1-before.png")
    closed(run, record)
    paused(run)
    logout(run, record)
    login(run)
    open_all(run)
    not_installed(run)
    return {"result": "pass"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    phases = parser.add_subparsers(dest="phase", required=True)
    for name in ("run", "put-back"):
        phase = phases.add_parser(name)
        phase.add_argument("run", type=Path)
        if name == "run":
            phase.add_argument("--mail", required=True, help="Thunderbird's store path")
            phase.add_argument("--neutralise", choices=sorted(NEUTRALISE))
    args = parser.parse_args()
    base.session_environment()
    run = args.run.expanduser().resolve()
    if args.phase == "put-back":
        print(json.dumps(base.put_back(run)), flush=True)
        return
    run.mkdir(parents=True, exist_ok=True)
    store = neutralise(run, args.neutralise) if args.neutralise else None
    try:
        if store is not None and NEUTRALISE[args.neutralise][0] == "shell.qml":
            base.stop_shell()  # prepare starts it again, on the changed copy
            subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=True, timeout=60)
            base.wait_for_session(timeout=60)
        result = run_test(run, args.mail)
    finally:
        if store is not None:
            base.stop_shell()
            unmount(store)  # never start the real shell on the neutralised copy
        if (run / "record.json").exists():
            base.session_environment()
            base.put_back(run)
    print(json.dumps({**result, "niri": niri("version").strip()}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Keep-work test failed: {exc}", file=sys.stderr)
        sys.exit(1)
