#!/usr/bin/env python3
"""A session saved before automatic saving paused is set aside at the next login, in a development Flow shell.

Run inside a Niri session from the Flow checkout with the installed shell stopped (``systemctl --user stop
flow-shell``), ``FLOW_SHELL`` naming the development ``shell.qml``, and ``foot`` and ``flow-recovery`` on PATH.
The shell gets its own state and configuration, with automatic session recovery on, and a runtime directory of its
own for each login: a new one is a Niri instance's first shell start (no marker), as after a logout. The focused
display's empty workspace must be free; the smoke works there and closes every window it opened.

Checked:
- one terminal, ``flow-pr-one``: automatic saving saves it and marks session.json current;
- a second window of the same app that stays: saving pauses, and the mark is gone;
- with the shell stopped and started again with a new runtime directory (the next login), the saved session is
  set aside because saving had stopped, not reopened (main reopened it), with the toast and the Settings line;
- Reopen it reopens the saved terminal on the display's empty workspace (Reopened 1 of 1).

Prints one JSON line per check and a final ``{"result": ...}``; exits 1 if any check failed.
"""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys

from isolated_state import IsolatedState
from niri_performance_smoke import niri, read, wait_for

SAVE_EVERY = 30  # s at most between automatic saves (the controller's AUTO_SAVE_EVERY)
APP = "flow-pr-one"


def main():
    shell = os.environ.get("FLOW_SHELL")
    if not shell or not shutil.which("foot") or not shutil.which("flow-recovery"):
        raise RuntimeError("Run with FLOW_SHELL set and foot and flow-recovery on PATH")
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode == 0:
        raise RuntimeError("Stop the installed shell first: it reacts to the same events")
    start_workspace = next(w for w in read("workspaces") if w["is_focused"])
    output = start_workspace["output"]
    empty = max((w for w in read("workspaces") if w["output"] == output), key=lambda w: w["idx"])
    if any(w["workspace_id"] == empty["id"] for w in read("windows")):
        raise RuntimeError("The focused display has no empty workspace")
    results, terminals, shell_process = [], [], None

    def check(name, value, ok):
        results.append(ok)
        print(json.dumps({"check": name, "value": value, "ok": ok}), flush=True)

    with IsolatedState("flow-pause-relogin-") as tmp:
        tmp = Path(tmp)
        config, data = tmp / "config", tmp / "data"
        for folder in (config, data / "applications"):
            folder.mkdir(parents=True)
        (config / "flow-settings.ini").write_text("[General]\nsessionRecovery=true\n")
        (data / "applications" / f"{APP}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Pause relogin\nExec=foot --app-id {APP}\n")
        wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
        session = tmp / "flow" / "session.json"
        mark = session.with_name(session.name + ".current")
        login = {"n": 0, "env": None}

        def new_login():
            login["n"] += 1
            runtime = tmp / f"runtime-{login['n']}"
            runtime.mkdir(mode=0o700)
            login["env"] = dict(os.environ, XDG_STATE_HOME=str(tmp), XDG_RUNTIME_DIR=str(runtime),
                                XDG_CONFIG_HOME=str(config), XDG_DATA_HOME=str(data),
                                WAYLAND_DISPLAY=wayland if wayland.startswith("/")
                                else str(Path(os.environ["XDG_RUNTIME_DIR"]) / wayland))

        def ipc(*call):
            return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call], env=login["env"],
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()

        def state():
            try:
                return json.loads(ipc("recovery_state") or "{}")
            except ValueError:
                return {}

        def start_shell():
            return subprocess.Popen(["quickshell", "-p", shell], env=login["env"], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def stop_shell(process):
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()

        def terminal():
            process = subprocess.Popen(["foot", "--app-id", APP], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            terminals.append(process)
            return wait_for(lambda: next((w["id"] for w in read("windows") if w.get("pid") == process.pid), None),
                            "the terminal")

        def windows_of(workspace=None):
            return [w for w in read("windows") if w.get("app_id") == APP
                    and (workspace is None or w["workspace_id"] == workspace)]

        try:
            niri("action", "focus-workspace", empty["idx"])
            new_login()
            shell_process = start_shell()
            wait_for(lambda: state().get("saving") or None, "the shell to ask for saving", timeout=30)
            terminal()

            def saved_one():
                try:
                    apps = [w["app_id"] for w in json.loads(session.read_text())["windows"]]
                except (OSError, ValueError, KeyError):
                    return None
                return apps == [APP] and mark.exists() or None
            try:
                wait_for(saved_one, "the save of one terminal", timeout=SAVE_EVERY + 15)
            except RuntimeError:
                pass
            saved_bytes = session.read_bytes() if session.exists() else b""
            check("one terminal: saved, and session.json marked current",
                  f"saved {session.exists()}, current {mark.exists()}", session.exists() and mark.exists())

            terminal()  # a second window of the same app, which stays
            try:
                wait_for(lambda: state().get("paused") or None, "saving to pause", timeout=2 * SAVE_EVERY + 15)
            except RuntimeError:
                pass
            now = state()
            check("a second window that stays: saving pauses, the mark is gone, session.json as it was",
                  f"paused {now.get('paused')}, current {mark.exists()}",
                  bool(now.get("paused")) and not mark.exists() and session.read_bytes() == saved_bytes)

            # The next login: the shell stopped, started again with a new runtime directory (no marker).
            stop_shell(shell_process)
            new_login()
            shell_process = start_shell()
            # The toast lasts 1.8 s and the first automatic save soon replaces the message: both looked for at once.
            seen = {"toast": "", "message": "", "aside": None}

            def set_aside_told():
                if (t := ipc("toast")).startswith("Nothing was reopened"):
                    seen["toast"] = t
                now = state()
                if "may be out of date" in now.get("message", ""):
                    seen["message"] = now["message"]
                if now.get("set_aside"):
                    seen["aside"] = Path(now["set_aside"])
                return all(seen.values()) or None
            try:
                wait_for(set_aside_told, "the set-aside toast, message and line", timeout=30)
            except RuntimeError:
                pass
            toast, message, aside = seen["toast"], seen["message"], seen["aside"]
            kept = bool(aside) and aside.exists() and aside.read_bytes() == saved_bytes and not session.exists()
            check("the next login: the session saved before the pause set aside because saving stopped, a toast",
                  f"{aside}, toast {toast!r}, message {message!r}",
                  kept and bool(toast) and "may be out of date" in message)
            if not kept:
                return 1

            for process in terminals:  # the work of the last login, gone with it
                process.terminate()
            for process in terminals:
                process.wait(timeout=10)
            terminals.clear()
            wait_for(lambda: not windows_of() or None, "the terminals to close")
            ipc("reopen_set_aside")
            try:
                wait_for(lambda: (s := state()) and not s.get("working") and s.get("message", "").startswith("Reopened")
                         or None, "Reopen to finish", timeout=60)
            except RuntimeError:
                pass
            after = state()
            reopened = windows_of()
            check("Reopen it: the saved terminal reopened on an empty workspace",
                  f"message {after.get('message')!r}, windows {[(w['workspace_id']) for w in reopened]}",
                  after.get("message", "").startswith("Reopened 1 of 1") and len(reopened) == 1)
        finally:
            if shell_process:
                stop_shell(shell_process)
            for process in terminals:
                process.terminate()
            for process in terminals:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
            for window in windows_of():
                if window.get("pid"):
                    try:
                        os.kill(window["pid"], signal.SIGTERM)
                    except ProcessLookupError:
                        pass
            niri("action", "focus-workspace", start_workspace["idx"])
    ok = all(results) and len(results) == 4
    print(json.dumps({"result": "pass" if ok else "fail"}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
