#!/usr/bin/env python3
"""The on-screen keyboard from both of its ways in, with the shell's XDG_SESSION_ID stale: one keyboard, toggled by each.

Run in the guest's Niri session on the installed system, holding /tmp/floe-screen.lock, with no keyboard open:

    python3 tests/niri_keyboard_toggle_smoke.py [--shots DIR] [--stale ID]

Niri's Super+Shift+K runs flow-keyboard with Niri's environment, and Quick settings' On-screen keyboard row with
flow-shell.service's, which takes XDG_SESSION_ID from whatever was last imported into the user manager. So the test
sets the manager's XDG_SESSION_ID to an id no session has (``--stale``, default 607, which the guest's shell once had)
and restarts the installed shell, which then has it while Niri keeps its own. Then, on the real paths (a pointer click
on the row through flow-pointer, Super+Shift+K on a uinput keyboard Niri reads through libinput):

1. the row shows a keyboard (wvkbd's layer surface is on screen);
2. Super+Shift+K hides that keyboard, and no second one starts;
3. Super+Shift+K shows it again;
4. the row hides it.

After each step exactly one wvkbd runs, the one step 1 started. The manager's XDG_SESSION_ID is put back as it was
(or unset) as soon as the shell has restarted with the stale one. At the end, passed or not, the keyboard is closed and
the shell restarted again with the manager's environment. It leaves the run's PID file (naming the closed keyboard,
which the toggle never signals) and deletes, at the start, every PID file it finds, as none can be live while no
keyboard runs.
"""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pointer import Pointer  # noqa: E402
import uinput  # noqa: E402

INSTALLED_SHELL = "/etc/flow/shell.qml"
ROW = "quick_row:On-screen keyboard"


def wait_for(test, label, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def run(*args):
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)


def ipc(*call):
    try:
        return run("quickshell", "ipc", "-p", INSTALLED_SHELL, "call", "desk", *call).stdout.strip()
    except subprocess.SubprocessError:
        return ""


def keyboards():
    return sorted(int(pid) for pid in run("pgrep", "-u", str(os.getuid()), "-x", "wvkbd-mobintl").stdout.split())


def shown():
    """Whether wvkbd's layer surface is on screen (wvkbd destroys it when hidden)."""
    return any(layer["namespace"] == "wvkbd" for layer in json.loads(run("niri", "msg", "-j", "layers").stdout))


def stop_keyboards():
    for pid in keyboards():
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def pid_files():
    return sorted(p.name for p in Path(os.environ["XDG_RUNTIME_DIR"]).glob("flow-keyboard-*.pid"))


def session_id(pid):
    environ = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    return next((line[15:].decode() for line in environ if line.startswith(b"XDG_SESSION_ID=")), None)


def manager_session_id():
    return next((line[15:] for line in run("systemctl", "--user", "show-environment").stdout.splitlines()
                 if line.startswith("XDG_SESSION_ID=")), None)


def restart_shell():
    # Each run restarts the shell twice; the unit allows 5 starts in 60 s, and a quick rerun must not leave it stopped.
    subprocess.run(["systemctl", "--user", "reset-failed", "flow-shell"], timeout=10)
    subprocess.run(["systemctl", "--user", "restart", "flow-shell"], check=True, timeout=30)
    wait_for(lambda: ipc("desk_state") == "closed", "the installed shell to answer after its restart", timeout=30)
    return int(run("systemctl", "--user", "show", "-p", "MainPID", "--value", "flow-shell").stdout)


class Run:
    def __init__(self, shots, stale):
        self.shots, self.stale, self.steps = shots, stale, []

    def shot(self, name):
        if self.shots:
            subprocess.run(["grim", str(self.shots / name)], check=True, timeout=30)

    def expect(self, keyboard, visible, label):
        """Waits until wvkbd's surface is ``visible`` or not, then checks only ``keyboard`` runs."""
        try:
            wait_for(lambda: shown() == visible, f"the keyboard to be {'shown' if visible else 'hidden'} {label}", timeout=5)
            surface = None
        except RuntimeError as exc:
            surface = exc
        time.sleep(0.5)  # a second wvkbd, had one started, has drawn by now
        running = keyboards()
        self.shot(f"{len(self.steps) + 1}-{label.replace(' ', '-')}.png")
        if running != [keyboard]:
            raise RuntimeError(f"{label}: wvkbd processes {running}, expected only {keyboard}; PID files: {pid_files()}")
        if surface:
            raise surface

    def click_row(self, pointer):
        ipc("quick_open")

        def target():
            try:
                return json.loads(ipc("pointer_target", ROW) or "null")
            except ValueError:
                return None
        pointer.click(pointer.hover(target, "the On-screen keyboard row"))

    def check(self, pointer, devices, niri_id, shell_id):
        self.click_row(pointer)
        keyboard = wait_for(lambda: keyboards()[:1], "the row to start a keyboard")[0]
        self.expect(keyboard, True, "after the row")
        self.steps.append(f"The Quick settings row (shell XDG_SESSION_ID={shell_id}) showed a keyboard, pid {keyboard}")
        devices.keys("super", "leftshift", "k")
        self.expect(keyboard, False, "after Super+Shift+K")
        self.steps.append(f"Super+Shift+K (Niri XDG_SESSION_ID={niri_id}) hid that keyboard; no second one started")
        devices.keys("super", "leftshift", "k")
        self.expect(keyboard, True, "after a second Super+Shift+K")
        self.steps.append("Super+Shift+K showed it again")
        self.click_row(pointer)
        self.expect(keyboard, False, "after the row again")
        self.steps.append("The row hid it again; one wvkbd ran throughout")
        self.steps.append(f"PID files: {pid_files()}")

    def run(self):
        if run("systemctl", "--user", "is-active", "flow-shell").stdout.strip() != "active":
            raise RuntimeError("The installed shell (flow-shell.service) must be running")
        if keyboards():
            raise RuntimeError(f"Close the on-screen keyboard first (wvkbd {keyboards()})")
        for name in pid_files():  # with no keyboard running, every one is stale: the run's own are then the only ones
            (Path(os.environ["XDG_RUNTIME_DIR"]) / name).unlink()
        niri_id = session_id(int(run("systemctl", "--user", "show", "-p", "MainPID", "--value", "niri").stdout))
        if niri_id == self.stale:
            raise RuntimeError(f"Niri's XDG_SESSION_ID is {niri_id}; pass another --stale")
        before = manager_session_id()
        pointer = devices = None
        restored = False

        def restore():
            """Puts the manager's XDG_SESSION_ID back as it was: the shell keeps the stale one it started with, and no
            other unit started meanwhile gets it."""
            nonlocal restored
            if not restored:
                restored = True
                subprocess.run(["systemctl", "--user", *(["unset-environment", "XDG_SESSION_ID"] if before is None
                                                         else ["set-environment", f"XDG_SESSION_ID={before}"])], timeout=10)
        try:
            subprocess.run(["systemctl", "--user", "set-environment", f"XDG_SESSION_ID={self.stale}"], check=True, timeout=10)
            try:
                shell_id = session_id(restart_shell())
            finally:
                restore()
            if shell_id != self.stale:
                raise RuntimeError(f"The restarted shell has XDG_SESSION_ID={shell_id}, not {self.stale}")
            self.steps.append(f"The installed shell restarted with XDG_SESSION_ID={shell_id}; Niri has {niri_id}")
            pointer = Pointer(allow_installed_shell=True)
            devices = uinput.Devices()
            self.check(pointer, devices, niri_id, shell_id)
        finally:
            # Each step on its own, so one failing never skips the rest, nor hides the test's own failure.
            for step in (restore, devices and devices.close, pointer and pointer.park, stop_keyboards, restart_shell):
                if step:
                    try:
                        step()
                    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                        print(f"Clean-up step {step.__name__} failed: {exc}", file=sys.stderr)
        return {"result": "pass", "steps": self.steps}


def main():
    for number in (signal.SIGTERM, signal.SIGHUP):  # timeout(1), a dropped ssh session: leave through the clean-up
        signal.signal(number, lambda number, _: sys.exit(128 + number))
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="a folder for a screenshot after each step")
    parser.add_argument("--stale", default="607", help="the XDG_SESSION_ID the shell is given (no session's)")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    print(json.dumps(Run(args.shots, args.stale).run(), indent=1))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        print(f"Keyboard toggle test failed: {exc}", file=sys.stderr)
        sys.exit(1)
