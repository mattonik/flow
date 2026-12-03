#!/usr/bin/env python3
"""What a development Flow shell does in the background while nothing changes: Overview's snapshots of spaces
and automatic session saving.

Run inside a Niri session from the Flow checkout with the installed shell stopped (``systemctl --user stop
flow-shell``), ``FLOW_SHELL`` naming the development ``shell.qml``, and ``foot``, ``grim`` and ``flow-recovery``
on PATH. The shell gets its own runtime directory, state and configuration, with automatic session recovery
turned on. Five terminals open on the focused display's empty workspace, which must be free; each has an app ID
of its own with a desktop entry in the smoke's own data folder, so automatic saving finds nothing to stop it.
All are closed afterwards.

Every ``grim`` and ``flow-recovery`` the shell starts goes through a recorder first on its PATH, which logs the
time and arguments and runs the real one.

Checked:
- a walk through the five spaces, 2.5 s on each: a snapshot of each (one may be there from startup); a second
  walk, with nothing on them changed: no snapshot (main took one each time a space settled);
- a space whose window's title changed: its snapshot taken again when it settles;
- once a change has been saved, 65 s of nothing changing: no automatic save (main saved every 30 s);
- a focus change, over 30 s after the last save: saved within 5 s (the controller saves 2 s after a change);
- focus overshooting to another space and back for 4 s: the save after it leaves the saved session as it was;
- a space whose snapshot is over a minute old: taken again when it settles;
- a window joining another's column with focus unchanged, which changes only the spaces: saved;
- a second window of one app: saved, both windows, with no pause;
- a window of an app with no desktop entry (recovery cannot reopen it) closed again after the save that found it:
  no pause, and saving goes on; one that stays: saving pauses at the next save, a toast and Settings say so with
  the Desk left closed, and a change after it is tried but not saved; a shell restart while it is paused says so
  again in a toast, keeps the reason, leaves the Desk closed and keeps trying (the pause lifts); once that window
  closes, the next save lifts the pause: a toast says so, session.json leaves the app out and is marked current;
  such a window again, then closed, twice: the first of those pauses and its lift are told, the second and its
  lift, within ten minutes, are not (told once while saving flaps).

Automatic saves are the controller's (it reports them on its socket), or main's ``flow-recovery auto-save`` runs.

Prints one JSON line per check and a final ``{"result": ...}``; exits 1 if any check failed.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from isolated_state import IsolatedState
from niri_performance_smoke import RECORDER, NiriSocket, controller_stats, cpu, niri, read, runs, wait_for

SPACES = "abcde"
UNKNOWN = "x"  # a terminal's app ID with no desktop entry: recovery could not reopen it, so saving refuses it
# s on each space. A focus change reaches the shell with the controller's next refresh, up to 1 s later (its
# maximum wait); the space then settles for 0.7 s before its snapshot, which takes about 0.1 s.
DWELL = 2.5
SAVE_EVERY = 30  # s at most between automatic saves (main's timer, the controller's AUTO_SAVE_EVERY)
# Each terminal retitles itself with what its title file holds, once it appears.
TITLER = r"""f={file}; while :; do
  if [ -e "$f" ]; then printf '\033]2;%s\007' "$(cat "$f")"; rm -f "$f"; fi
  sleep 0.1; done"""


def main():
    shell = os.environ.get("FLOW_SHELL")
    real = {name: shutil.which(name) for name in ("grim", "flow-recovery")}
    if not shell or not shutil.which("foot") or not all(real.values()):
        raise RuntimeError("Run with FLOW_SHELL set and foot, grim and flow-recovery on PATH")
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode == 0:
        raise RuntimeError("Stop the installed shell first: it reacts to the same events")
    bash = shutil.which("bash")
    start_workspace = next(w for w in read("workspaces") if w["is_focused"])
    output = start_workspace["output"]
    empty = max((w for w in read("workspaces") if w["output"] == output), key=lambda w: w["idx"])
    if any(w["workspace_id"] == empty["id"] for w in read("windows")):
        raise RuntimeError("The focused display has no empty workspace")
    results, terminals, shell_process, sock = [], [], None, None

    def check(name, value, limit, ok, unit=""):
        results.append(ok)
        print(json.dumps({"check": name, "value": value, "limit": limit, "unit": unit, "ok": ok}), flush=True)

    with IsolatedState("flow-background-") as tmp:
        tmp = Path(tmp)
        runtime, bin_dir, config, data, titles = (tmp / name for name in ("runtime", "bin", "config", "data", "titles"))
        runtime.mkdir(mode=0o700)
        for folder in (bin_dir, config, data / "applications", titles):
            folder.mkdir(parents=True)
        (config / "flow-settings.ini").write_text("[General]\nsessionRecovery=true\n")
        for name in SPACES:
            (data / "applications" / f"flow-bg-{name}.desktop").write_text(
                f"[Desktop Entry]\nType=Application\nName=Background {name}\nExec=foot --app-id flow-bg-{name}\n")
        logs = {name: tmp / f"{name}.log" for name in real}
        for name in real:
            (bin_dir / name).write_text(RECORDER.format(bash=bash, log=logs[name], real=real[name]))
            (bin_dir / name).chmod(0o755)
        wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
        env = dict(os.environ, XDG_STATE_HOME=str(tmp), XDG_RUNTIME_DIR=str(runtime), XDG_CONFIG_HOME=str(config),
                   XDG_DATA_HOME=str(data), PATH=f"{bin_dir}:{os.environ['PATH']}",
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(Path(os.environ["XDG_RUNTIME_DIR"]) / wayland))
        session = tmp / "flow" / "session.json"

        def ipc(*call):
            return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call], env=env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()

        def saves(start, end=None):
            """When automatic saves began: the controller's, as it reports them, or the ``flow-recovery
            auto-save`` runs a shell from before the controller saved started."""
            found = [stamp for stamp, _ in (controller_stats(runtime, tmp) or {}).get("saves", [])]
            found += [stamp for stamp, _, args in runs(logs["flow-recovery"], 0, time.time() + 1) if args == "auto-save"]
            return sorted(stamp for stamp in found if start <= stamp <= (end or time.time() + 1))

        def snapshots(start, end=None):
            return [stamp for stamp, _, _ in runs(logs["grim"], start, end or time.time() + 1)]

        def saved_columns():
            try:
                return {w["window_id"]: w["column"] for w in json.loads(session.read_text())["windows"]}
            except (OSError, ValueError, KeyError):
                return {}

        def saved_focus():
            try:
                return next((w["window_id"] for w in json.loads(session.read_text())["windows"] if w["focused"]), None)
            except (OSError, ValueError, KeyError):
                return None

        def terminal(name):
            process = subprocess.Popen(["foot", "--app-id", f"flow-bg-{name}", "-T", f"background {name}",
                                        "sh", "-c", TITLER.format(file=titles / name)],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            terminals.append(process)
            return wait_for(lambda: next((w["id"] for w in read("windows") if w.get("pid") == process.pid), None),
                            f"terminal {name}")

        try:
            niri("action", "focus-workspace", empty["idx"])
            tiles = [terminal(name) for name in SPACES]
            shell_started = time.time()
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pid = shell_process.pid
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell")
            def spaces_shown():
                try:
                    return len(json.loads(ipc("spaces_view"))["spaces"])
                except (ValueError, KeyError):
                    return 0
            wait_for(lambda: spaces_shown() >= len(SPACES), "the shell's five spaces")
            sock = NiriSocket()

            def visit(ident, seconds=DWELL):
                sock.focus(ident)
                time.sleep(seconds)

            def saved_after(mark, label):
                """Wait for the first automatic save after ``mark`` to finish; its time."""
                stamp = wait_for(lambda: next(iter(saves(mark)), None), label, timeout=SAVE_EVERY + 10)
                time.sleep(2)  # it saves in about 60 ms in the guest; its process ends well within this
                return stamp

            def settles(ident):
                """Focus a space and let it settle: how many snapshots it took."""
                start = time.time()
                sock.focus(ident)
                try:
                    wait_for(lambda: snapshots(start), "a snapshot", timeout=DWELL + 1)
                except RuntimeError:
                    pass
                time.sleep(1)
                return len(snapshots(start))

            def saved_within(test, label, timeout=SAVE_EVERY + 10):
                """Seconds until the saved session passes ``test``, or None after ``timeout``."""
                start = time.time()
                try:
                    wait_for(test, label, timeout=timeout)
                    return round(time.time() - start, 1)
                except RuntimeError:
                    return None


            # Snapshots: every space once, then again with nothing on them changed.
            for ident in tiles:
                visit(ident)
            time.sleep(1)
            first = snapshots(0)
            check("a first walk through the five spaces: snapshots", len(first), f">= {len(SPACES) - 1}",
                  len(first) >= len(SPACES) - 1)
            start = time.time()
            reaped = cpu(pid)[1]
            for ident in tiles:
                visit(ident)
            time.sleep(1)  # a late snapshot of the last space counts
            again = snapshots(start)
            print(json.dumps({"measure": "second walk: CPU of the shell's helpers",
                              "value": round(100 * (cpu(pid)[1] - reaped) / (time.time() - start), 2),
                              "unit": "% of a core"}), flush=True)
            check("a second walk through unchanged spaces: snapshots", len(again), "0", len(again) == 0)

            # A space whose window changed its title: the shell's state for that space is not what it was.
            visit(tiles[1])
            (titles / SPACES[0]).write_text("background a, retitled")
            wait_for(lambda: "a, retitled" in ipc("window_labels"), "the new title in the shell's state")
            taken = settles(tiles[0])
            check("a space whose title changed: snapshots when it settles", taken, "1", taken == 1)

            # Startup: automatic recovery starts with nothing saved, then saves what it finds. After the walks,
            # so that the startup snapshot is not over a minute old by their end.
            try:
                first_save = round(saved_after(0, "the first automatic save") - shell_started, 1)
            except RuntimeError:
                first_save = None
            check("startup: the first automatic save", first_save, f"< {SAVE_EVERY + 5}",
                  first_save is not None and first_save < SAVE_EVERY + 5, "s after the shell started")

            # Automatic saving: once what changed is saved, nothing more while nothing changes.
            time.sleep(SAVE_EVERY + 5)  # the save of the walk's changes, if one is still due
            start = time.time()
            time.sleep(65)
            idle = saves(start, time.time())
            check("65 s with nothing changed: automatic saves", len(idle), "0", len(idle) == 0)

            # A change, over 30 s after the last save: saved within seconds (main: by its next 30 s tick).
            sock.focus(tiles[2])
            took = saved_within(lambda: saved_focus() == tiles[2], "the save of a focus change")
            check("a focus change, the last save over 30 s ago: saved", took, "< 5",
                  took is not None and took < 5, "s")

            # Focus overshooting to another space and back, for 4 s: what the next save finds is what is saved.
            time.sleep(2)
            stamp, start = session.stat().st_mtime_ns if session.exists() else None, time.time()
            end = start + 4
            while time.time() < end:
                sock.focus(tiles[3])
                sock.focus(tiles[2])
                time.sleep(0.3)
            try:  # the controller saves after the events (main's shell, which saw no change, does not)
                wait_for(lambda: saves(start), "a save after the overshoots", timeout=SAVE_EVERY + 10)
                time.sleep(2)
            except RuntimeError:
                pass
            rewritten = stamp is None or session.stat().st_mtime_ns != stamp
            check("focus overshooting and coming back, nothing changed in the end: the saved session rewritten", rewritten, "False",
                  not rewritten and saved_focus() == tiles[2])

            # A space last snapshotted over a minute ago (tiles[3], in the first walk) is taken again.
            taken = settles(tiles[3])
            check("a space snapshotted over a minute ago: snapshots when it settles", taken, "1", taken == 1)

            # A change only to the spaces (the window to the right joins the focused one's column; focus stays).
            wait_for(lambda: saved_focus() == tiles[3], "the save of the visit", timeout=SAVE_EVERY + 10)
            niri("action", "consume-window-into-column")
            took = saved_within(lambda: saved_columns().get(tiles[4]) == saved_columns().get(tiles[3]),
                                "the save of a column change", SAVE_EVERY + 10)
            check("a window joining another's column, focus unchanged: saved", took, f"< {SAVE_EVERY + 5}",
                  took is not None and took < SAVE_EVERY + 5, "s")

            # A second window of one app: saved, both of them, as recovery reopens each.
            start = time.time()
            second = terminal(SPACES[0])
            try:
                wait_for(lambda: second in saved_columns(), "the save of the second window", timeout=SAVE_EVERY + 10)
            except RuntimeError:
                pass
            apps = [w.get("app_id") for w in json.loads(session.read_text()).get("windows", [])]
            state = json.loads(ipc("recovery_state") or "{}")
            check("a second window of one app: saved, both windows, no pause",
                  f"saved {apps}, paused {state.get('paused')}", "True",
                  apps.count(f"flow-bg-{SPACES[0]}") == 2 and not state.get("paused"))
            terminals[-1].terminate()
            terminals[-1].wait(timeout=10)

            # A window recovery could not reopen (no desktop entry), closed again after the save that found it: a
            # quick command in a terminal. Saving goes on, and nothing opens over the work.
            start = time.time()
            terminal(UNKNOWN)
            try:
                wait_for(lambda: saves(start), "the save that finds the window", timeout=SAVE_EVERY + 10)
            except RuntimeError:
                pass
            terminals[-1].terminate()
            terminals[-1].wait(timeout=10)
            closed = time.time()
            try:
                wait_for(lambda: saves(closed), "a save after it closed", timeout=SAVE_EVERY + 10)
                time.sleep(2)
            except RuntimeError:
                pass
            went_on = bool(saves(closed)) and ipc("desk_state") == "closed"
            check("a window recovery could not reopen, closed after the save that found it: saving goes on", went_on,
                  "True", went_on)
            if ipc("desk_state") != "closed":
                ipc("leave")

            # One that stays: saving pauses at the next save. A toast says so and Settings holds the reason, but
            # the Desk stays closed over the user's work. Nothing is saved after it.
            terminal(UNKNOWN)
            seen = {"toast": "", "desk": set()}

            def paused_now():
                toast = ipc("toast")
                seen["toast"] = seen["toast"] or (toast if toast.startswith("Automatic saving paused") else "")
                seen["desk"].add(ipc("desk_state"))
                return json.loads(ipc("recovery_state"))["paused"]
            try:
                wait_for(paused_now, "automatic saving to pause", timeout=2 * SAVE_EVERY + 15)
                paused = time.time()
                for _ in range(10):  # the toast follows the pause in the same handler; the Desk would too
                    paused_now()
                    time.sleep(0.2)
            except RuntimeError:
                paused = None
            state = json.loads(ipc("recovery_state"))
            shown = (paused is not None and bool(seen["toast"]) and seen["desk"] == {"closed"}
                     and state["message"].startswith("Automatic saving paused") and "no matching installed" in state["message"])
            check("a window recovery could not reopen that stays: automatic saving pauses, a toast and Settings say why, "
                  "the Desk stays closed", f"toast {seen['toast']!r}, desk {sorted(seen['desk'])}, settings "
                  f"{state['message']!r}", "True", shown)
            def toasts_for(seconds):
                """The toasts shown over ``seconds`` (each lasts 1.8 s; read every 0.2 s)."""
                shown, end = [], time.time() + seconds
                while time.time() < end:
                    toast = ipc("toast")
                    if toast and (not shown or shown[-1] != toast):
                        shown.append(toast)
                    time.sleep(0.2)
                return shown

            if paused:
                time.sleep(1)
                sock.focus(tiles[1])
                during = toasts_for(SAVE_EVERY + 5)
                tried = [written for stamp, written in (controller_stats(runtime, tmp) or {}).get("saves", [])
                         if stamp > paused + 0.5]
                check("paused: a change after it is tried, not saved, and not told again", f"{tried}, toasts {during}",
                      "tries, none written, no toast",
                      bool(tried) and not any(tried) and not any(t.startswith("Automatic saving") for t in during))

                # A shell restart while paused (an upgrade, a crash): told again in a toast, the Desk left closed.
                shell_process.terminate()
                shell_process.wait(timeout=10)
                shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                seen = {"toast": "", "desk": set()}

                def restarted():
                    toast = ipc("toast")
                    seen["toast"] = seen["toast"] or (toast if toast.startswith("Automatic saving is paused") else "")
                    if ipc("desk_state"):
                        seen["desk"].add(ipc("desk_state"))
                    return seen["toast"]
                try:
                    wait_for(restarted, "the restarted shell's toast", timeout=20)
                except RuntimeError:
                    pass
                for _ in range(10):
                    restarted()
                    time.sleep(0.2)
                state = json.loads(ipc("recovery_state") or "{}")
                told = (bool(seen["toast"]) and seen["desk"] == {"closed"} and state.get("paused")
                        and state.get("lifts") and state.get("saving")
                        and "no matching installed" in state.get("pause_reason", ""))  # the reason from before
                check("a shell restart while paused: a toast, the reason kept, the Desk closed, saving tried",
                      f"toast {seen['toast']!r}, desk {sorted(seen['desk'])}, reason {state.get('pause_reason')!r}, "
                      f"lifts {state.get('lifts')}, saving {state.get('saving')}", "True", told)

                # The window closes: the next save lifts the pause, a toast says so, and session.json leaves the app
                # out, as recovery could not reopen it.
                terminals[-1].terminate()
                terminals[-1].wait(timeout=10)
                seen = {"toast": ""}

                def resumed():
                    toast = ipc("toast")
                    seen["toast"] = seen["toast"] or (toast if toast == "Automatic saving resumed" else "")
                    return seen["toast"] and not json.loads(ipc("recovery_state") or "{}").get("paused", True)
                try:
                    wait_for(resumed, "the pause to lift", timeout=SAVE_EVERY + 15)
                except RuntimeError:
                    pass
                state = json.loads(ipc("recovery_state") or "{}")
                apps = [w.get("app_id") for w in json.loads(session.read_text()).get("windows", [])]
                current = session.with_name(session.name + ".current").exists()
                lifted = (bool(seen["toast"]) and not state.get("paused") and state.get("saving")
                          and f"flow-bg-{UNKNOWN}" not in apps and current)
                check("the window closed: the pause lifts, a toast says so, the app not saved, marked current",
                      f"toast {seen['toast']!r}, paused {state.get('paused')}, saved {apps}, current {current}",
                      "True", lifted)

                # A pause and its lift can follow each other (moving between workspaces): told once while saving
                # flaps. This shell told its lift; its first pause from a save is told, and so is that pause's lift;
                # the pause and lift after them, within ten minutes of it (autoSaveToldAgain), are not.
                def cycle(name):
                    try:  # the last toast gone first, so it is not counted for this cycle
                        wait_for(lambda: not ipc("toast") or None, f"{name}: the last toast to go", timeout=5)
                    except RuntimeError:
                        pass
                    shown, last = [], {"toast": ""}

                    def watch():  # each toast once, as it appears (a toast lasts 1.8 s; read every 0.1 s or so)
                        toast = ipc("toast")
                        if toast and toast != last["toast"]:
                            shown.append(toast)
                        last["toast"] = toast

                    def watch_for(seconds):
                        end = time.time() + seconds
                        while time.time() < end:
                            watch()
                            time.sleep(0.1)
                    terminal(UNKNOWN)

                    def paused_again():
                        watch()
                        return json.loads(ipc("recovery_state") or "{}").get("paused")
                    try:
                        wait_for(paused_again, f"{name}: the pause", timeout=2 * SAVE_EVERY + 15)
                    except RuntimeError:
                        return None, shown
                    watch_for(3)
                    terminals[-1].terminate()
                    terminals[-1].wait(timeout=10)

                    def lifted_again():
                        watch()
                        return not json.loads(ipc("recovery_state") or "{}").get("paused", True) or None
                    try:
                        wait_for(lifted_again, f"{name}: the lift", timeout=SAVE_EVERY + 15)
                    except RuntimeError:
                        return False, shown
                    watch_for(3)
                    return True, shown
                both = ["Automatic saving paused. Open Settings to review the session", "Automatic saving resumed"]
                for name, expected in (("a second pause", both), ("a third pause", [])):
                    lifted, shown = cycle(name)
                    told = [t for t in shown if t.startswith("Automatic saving")]
                    check(f"{name} and its lift in one shell: told {'both' if expected else 'nothing'}",
                          f"lifted {lifted}, toasts {told}", f"lifted, {expected}", lifted is True and told == expected)
        finally:
            if sock:
                sock.close()
            if shell_process:
                shell_process.terminate()
                try:
                    shell_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    shell_process.kill()
            for process in terminals:
                process.terminate()
            for process in terminals:
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
            niri("action", "focus-workspace", start_workspace["idx"])
    passed = all(results)
    print(json.dumps({"result": "pass" if passed else "fail"}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
