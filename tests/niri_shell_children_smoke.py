#!/usr/bin/env python3
"""The shell's own processes end with it, in the test guest.

Quickshell ends the program a ``Process`` started only when it quits by itself. SIGTERM (systemd's stop) or SIGKILL
ends Quickshell at once and leaves them running, and the ``flow-shell`` unit's ``KillMode=process`` leaves them too
(it keeps apps that missed a scope of their own, and Flow actions in flight, which are meant to outlive a restart). A
helper that runs for the shell's whole life therefore asks the kernel to stop it with the shell (``setpriv --pdeathsig
TERM`` in ``session/shell.qml``): the displays monitor (``udevadm monitor``), which writes only when a USB device or a
DRM card comes or goes and so would never notice on its own, and the controller.

Not covered: a crash. Quickshell's crash handler (SIGSEGV, SIGABRT and the like) replaces the process with a new
Quickshell under the same PID (``execve``), so no parent dies, pdeathsig does not fire, and the old helpers keep
running beside the new shell's.

Development mode (the default) starts a development shell (``FLOW_SHELL``, default this checkout's
``session/shell.qml``) with runtime, state and configuration folders of its own, waits until it answers IPC and runs
the displays monitor and the controller, and records every process below it, except a Flow action (``flow-spaces``,
``flow-recovery``) and what it started, which outlive the shell by design. It ends that shell with SIGTERM, then
a second one with SIGKILL, and checks that each recorded process has ended 10 s later (a short read the shell was
running, such as ``busctl --timeout=5``, ends by itself in that time).

``--installed`` does the same with the installed shell: ``systemctl --user stop flow-shell``, then, started again,
SIGKILL of its main process (the unit starts another, Restart=on-failure). The unit is left as it was found.

A process that outlived its shell is killed (it is identified by PID and start time, so never a later process with the
same PID) and reported. Run it with ``tests/run_shell_children_smoke.sh``. Prints ``ok`` per check, then ``PASS`` or
``FAIL``.
"""

import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).parent))
from isolated_state import IsolatedState, shell_config  # noqa: E402

INSTALLED_SHELL = "/etc/flow/shell.qml"
GRACE = 10  # s for the shell's short reads to end by themselves
# Flow actions outlive a shell restart on purpose (docs/IMPLEMENTATION_STATUS.md, "Shell restart during a Flow action").
ACTIONS = ("-m spaces", "-m restore", "flow-spaces", "flow-recovery")
# The long-running helpers the test exists for: without them below the shell, it would prove nothing.
NEEDED = {"the displays monitor": "udevadm monitor", "the controller": "flow_controller"}


class Failed(RuntimeError):
    pass


def wait_for(test, label, timeout=20, step=0.2):
    end = time.monotonic() + timeout
    while True:
        value = test()
        if value:
            return value
        if time.monotonic() >= end:
            raise Failed(f"Timed out waiting for {label() if callable(label) else label}")
        time.sleep(step)


def stat(pid):
    """(parent PID, start time in clock ticks) of ``pid``, or None once it has gone."""
    try:
        text = (Path("/proc") / str(pid) / "stat").read_text()
    except OSError:
        return None
    fields = text[text.rindex(")") + 2:].split()  # after "pid (comm) "; comm may hold spaces and ")"
    return int(fields[1]), int(fields[19])


def command(pid):
    try:
        return (Path("/proc") / str(pid) / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        return ""


def descendants(root):
    """{(pid, start time): command line} of every process below ``root``, but for Flow actions and theirs."""
    parents = {}
    for proc in Path("/proc").iterdir():
        if proc.name.isdigit() and (info := stat(proc.name)):
            parents[int(proc.name)] = info
    found, todo = {}, [root]
    while todo:
        parent = todo.pop()
        for pid, (ppid, start) in parents.items():
            if ppid == parent:
                line = command(pid)
                if any(action in line for action in ACTIONS):
                    continue
                found[(pid, start)] = line
                todo.append(pid)
    return found


def alive(process):
    pid, start = process
    info = stat(pid)
    return info is not None and info[1] == start


def helpers_running(root):
    """The shell's descendants once every helper in NEEDED runs among them, else None."""
    below = descendants(root)
    lines = list(below.values())
    return below if all(any(pattern in line for line in lines) for pattern in NEEDED.values()) else None


def outlived(processes, steps, failures, how):
    """Wait GRACE s for ``processes`` to end; kill and report any that did not."""
    end = time.monotonic() + GRACE
    while time.monotonic() < end and any(alive(p) for p in processes):
        time.sleep(0.2)
    left = {p: line for p, line in processes.items() if alive(p)}
    for pid, _start in left:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    if left:
        failures.append(f"{how}: {len(left)} of the shell's {len(processes)} processes outlived it by {GRACE} s and were "
                     "killed: " + "; ".join(f"{pid} ({line})" for (pid, _), line in sorted(left.items())))
    else:
        steps.append(f"{how}: all {len(processes)} processes below the shell ended within {GRACE} s, "
                     + ", ".join(NEEDED) + " among them")


def development(shell, steps, failures):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    with IsolatedState("flow-children-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=shell_config(tmp), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"))

        def ipc_closed():
            done = subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", "desk_state"], env=env, text=True,
                                  capture_output=True, timeout=10)
            return done.stdout.strip() == "closed"

        for how, sig in (("a development shell ended by SIGTERM (a stop)", signal.SIGTERM),
                         ("a development shell ended by SIGKILL", signal.SIGKILL)):
            with open(Path(tmp) / "shell.log", "a") as log:
                process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL, stdout=log,
                                           stderr=subprocess.STDOUT)
            try:
                wait_for(ipc_closed, "the development shell to answer IPC")
                wait_for(lambda: helpers_running(process.pid),
                         lambda: f"{', '.join(NEEDED)} below the shell ({sorted(descendants(process.pid).values())})")
                time.sleep(2)  # the reads at start are under way
                below = descendants(process.pid)
                process.send_signal(sig)
                process.wait(timeout=10)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
            outlived(below, steps, failures, how)


def installed(steps, failures):
    def unit(*args):
        return subprocess.run(["systemctl", "--user", *args, "flow-shell"], text=True, capture_output=True, timeout=60)

    def main_pid():
        return int(unit("show", "-p", "MainPID", "--value").stdout.strip() or 0)

    def ready():
        pid = main_pid()
        if not pid:
            return None
        done = subprocess.run(["quickshell", "ipc", "-p", INSTALLED_SHELL, "call", "desk", "desk_state"], text=True,
                              capture_output=True, timeout=10)
        return pid if done.stdout.strip() in ("open", "closed") and helpers_running(pid) else None

    was = unit("is-active").stdout.strip() == "active"
    try:
        if not was:
            unit("start")
        pid = wait_for(ready, lambda: f"the installed shell with {', '.join(NEEDED)} ({unit('is-active').stdout.strip()})")
        time.sleep(2)
        below = descendants(pid)
        if unit("stop").returncode:
            raise Failed("systemctl --user stop flow-shell failed")
        outlived(below, steps, failures, "the installed shell stopped (systemctl --user stop flow-shell)")

        unit("start")
        pid = wait_for(ready, "the installed shell started again")
        time.sleep(2)
        below = descendants(pid)
        os.kill(pid, signal.SIGKILL)
        wait_for(lambda: (new := ready()) and new != pid and new, "the unit to start another shell (Restart=on-failure)")
        outlived(below, steps, failures, "the installed shell killed (SIGKILL; the unit started another)")
    finally:
        if was and unit("is-active").stdout.strip() != "active":
            unit("start")
        elif not was:
            unit("stop")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--installed", action="store_true", help="the flow-shell unit instead of a development shell")
    args = parser.parse_args()
    steps, failures = [], []
    # timeout(1), kill and the runner's trap send SIGTERM: end through SystemExit, so the finally blocks stop the shells.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        if args.installed:
            installed(steps, failures)
        else:
            if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode == 0:
                raise SystemExit("stop the installed shell first: systemctl --user stop flow-shell")
            development(os.environ.get("FLOW_SHELL") or str(Path(__file__).parents[1] / "session" / "shell.qml"), steps,
                        failures)
    except Exception as exc:
        failures.append(str(exc))
    if failures:
        for step in steps:
            print("ok   " + step)
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    for step in steps:
        print("ok   " + step)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
