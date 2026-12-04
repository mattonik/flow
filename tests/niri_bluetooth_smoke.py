#!/usr/bin/env python3
r"""Flow's Quick settings Bluetooth row against a virtual controller, in the test guest.

Quick settings' *Bluetooth* row shows the default BlueZ adapter (``Bluetooth.defaultAdapter``): "Off", "On", "On · NAME"
for one connected device, "On · N connected" for more, and "No Bluetooth" with no adapter, when its On/Off button is
disabled too. The test, with a real pointer:

- starts the development shell with no controller: the row says "No Bluetooth", the button is disabled;
- makes a virtual controller (``hci_vhci``: ``/dev/vhci`` is opened and ``0xff 0x00`` written, which creates one; closing
  the file removes it) and answers its HCI commands, enough for BlueZ to list it. The row says "Off" and
  ``bluetoothctl show`` says ``Powered: no``;
- (BlueZ lists a vhci controller powered on, whatever AutoEnable says, so the test powers it off with bluetoothctl first);
- a click on "On" powers it (``bluetoothctl show``: ``Powered: yes``) and the row says "On"; a click on "Off" powers it off;
- the controller is removed: the row says "No Bluetooth", and the button is disabled.

The controller is a child run with sudo (``/dev/vhci`` is root's), that ends when the test's pipe to it closes, however the
test ends. Nothing here pairs, scans or connects: no device exists, so "On · NAME" and "On · N connected" are source-checked
only (tests/test_system_panels.py). The guest needs BlueZ enabled (its own configuration.nix does; a Flow build does too, but the test cannot tell which
is why bluetooth.service runs); the test refuses to run where a controller already exists.

Run it with ``tests/run_bluetooth_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``), with ``bluetoothctl``, ``flow-pointer`` and ``grim``. ``FLOW_BT_SHOTS`` may name a
directory for screenshots; ``FLOW_SHELL`` names the shell.qml to run.
"""

import json
import os
from pathlib import Path
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time

from pointer import Pointer

# What a controller answers, after the status byte, to the commands BlueZ and the kernel send while bringing it up; any
# other command gets a bare success.
RETURNS = {
    0x1001: bytes([9, 0, 0, 9, 0xFF, 0xFF, 0, 0]),  # Read Local Version
    0x1002: bytes(64),  # Read Local Supported Commands: none
    0x1003: bytes(8),  # Read Local Supported Features
    0x1004: bytes(10),  # Read Local Extended Features
    0x1005: struct.pack("<HBHH", 1021, 96, 8, 8),  # Read Buffer Size
    0x1009: bytes([0x02, 0, 0, 0xAA, 0xBB, 0xCC]),  # Read BD_ADDR
    0x0C14: bytes(248),  # Read Local Name
    0x0C23: bytes(3),  # Read Class of Device
    0x0C25: bytes(2),  # Read Voice Setting
    0x0C38: bytes([1]),  # Read Number of Supported IAC
    0x0C39: bytes([1, 0x33, 0x8B, 0x9E]),  # Read Current IAC LAP
}


def controller():
    """Run as root (``--controller``): creates a virtual controller and answers its commands until stdin closes."""
    fd = os.open("/dev/vhci", os.O_RDWR)
    os.write(fd, b"\xff\x00")
    print("ready", flush=True)
    while True:
        ready = select.select([fd, sys.stdin], [], [])[0]
        if sys.stdin in ready and not sys.stdin.readline():
            return  # the test is gone: closing fd removes the controller
        if fd in ready:
            data = os.read(fd, 1024)
            if data[0] == 1:  # an HCI command: answer it with Command Complete
                opcode = struct.unpack("<H", data[1:3])[0]
                params = bytes([0]) + RETURNS.get(opcode, b"")
                os.write(fd, bytes([4, 0x0E, 3 + len(params), 1]) + struct.pack("<H", opcode) + params)


def wait_for(test, label, timeout=15, pause=0.25):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def controllers():
    path = Path("/sys/class/bluetooth")
    return sorted(p.name for p in path.iterdir() if p.name.startswith("hci") and ":" not in p.name) if path.is_dir() else []


def powered():
    """``bluetoothctl show``'s Powered: True, False, or None with no controller."""
    done = subprocess.run(["bluetoothctl", "show"], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    for line in done.stdout.splitlines():
        if line.strip().startswith("Powered:"):
            return line.split(":", 1)[1].strip() == "yes"
    return None


def controller_pids():
    done = subprocess.run(["pgrep", "-f", "niri_bluetooth_smoke.py --controller"], text=True, stdout=subprocess.PIPE)
    return [int(p) for p in done.stdout.split() if int(p) != os.getpid()]


def stop_controller(process):
    if process and process.poll() is None:
        try:
            process.stdin.close()
            process.wait(timeout=10)
        except (OSError, subprocess.SubprocessError):
            subprocess.run(["sudo", "-n", "kill", str(process.pid)], check=False)
            process.wait(timeout=10)


def check(shell, shots, steps, children):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    with tempfile.TemporaryDirectory(prefix="flow-bt-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        (Path(tmp) / "config").mkdir()
        # Automatic recovery is on by default; it is not this test's subject.
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"))

        def ipc(*call):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            try:
                return json.loads(ipc("bluetooth_view") or "null")
            except ValueError:
                return None

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def target():
            try:
                return json.loads(ipc("pointer_target", "quick_bluetooth_toggle") or "null")
            except ValueError:
                return None

        pointer = Pointer()
        shell_process = None
        try:
            shell_log = open(Path(tmp) / "shell.log", "w")
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=shell_log, stderr=subprocess.STDOUT)
            children.append(shell_process)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            ipc("quick_open")

            # No controller: the row is there, and says so.
            wait_for(target, "the Bluetooth row")
            none = wait_for(lambda: (v := view()) and v["status"] == "No Bluetooth" and v,
                            lambda: f"the row to say No Bluetooth before any controller ({view()})")
            if none["available"] or none["button_enabled"]:
                raise RuntimeError(f"The row says No Bluetooth but is not disabled: {none}")
            steps.append("With no controller the row says 'No Bluetooth' and the button is disabled")

            # A virtual controller: BlueZ lists it powered off, and the row says Off with an On button.
            process = subprocess.Popen(["sudo", "-n", "python3", os.path.abspath(__file__), "--controller"], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, text=True)
            children.append(process)
            if process.stdout.readline().strip() != "ready":
                raise RuntimeError("The virtual controller did not start (is hci_vhci loaded, and sudo -n allowed?)")
            wait_for(controllers, "the virtual controller in /sys/class/bluetooth")
            wait_for(lambda: powered() is not None, "BlueZ to list the controller", timeout=20)
            # Measured in the guest: the kernel powers a vhci controller on at registration and bluetoothd leaves it so even with
            # AutoEnable=false, so powerOnBoot = false cannot be told from true here. The test powers it off, as a real
            # controller would start, and the row must follow that outside change.
            if powered():
                subprocess.run(["bluetoothctl", "power", "off"], stdout=subprocess.DEVNULL, check=True, timeout=20)
                steps.append("BlueZ listed the controller powered on (the kernel does that to a vhci one, whatever AutoEnable says); "
                             "bluetoothctl powered it off, as a real controller would start")
            off = wait_for(lambda: (v := view()) and v["status"] == "Off" and v,
                           lambda: f"the row to say Off (view {view()}; bluetoothctl powered: {powered()})", timeout=20)
            if powered() is not False:
                raise RuntimeError(f"The row says Off but bluetoothctl says Powered: {powered()}")
            if not (off["available"] and off["button_enabled"] and off["button_text"] == "On"):
                raise RuntimeError(f"The row's button is not ready to turn Bluetooth on: {off}")
            steps.append("With a controller the row says 'Off', bluetoothctl says Powered: no, and the button reads 'On' and is enabled")
            screenshot("1-bluetooth-off.png")

            # On, by a click on the button.
            pointer.click(pointer.hover(target, "the Bluetooth On button"))
            wait_for(lambda: powered() is True, lambda: f"the controller to power on ({powered()}, {view()})", timeout=15)
            on = wait_for(lambda: (v := view()) and v["status"] == "On" and v["button_text"] == "Off" and v,
                          lambda: f"the row to say On with an Off button ({view()})")
            steps.append(f"A click on On powered the controller (bluetoothctl: Powered: yes); the row says {on['status']!r} and offers Off")
            screenshot("2-bluetooth-on.png")

            # Off, by a click on the same button.
            pointer.click(pointer.hover(target, "the Bluetooth Off button"))
            wait_for(lambda: powered() is False, lambda: f"the controller to power off ({powered()}, {view()})", timeout=15)
            wait_for(lambda: (v := view()) and v["status"] == "Off" and v["button_text"] == "On",
                     lambda: f"the row to say Off again ({view()})")
            steps.append("A click on Off powered it off (Powered: no); the row says 'Off' and offers On")

            # The controller goes: the row says so and the button is disabled.
            stop_controller(process)
            wait_for(lambda: not controllers(), "the controller to be removed")
            gone = wait_for(lambda: (v := view()) and v["status"] == "No Bluetooth" and v,
                            lambda: f"the row to say No Bluetooth after the controller is removed ({view()})", timeout=20)
            if gone["available"] or gone["button_enabled"]:
                raise RuntimeError(f"The row says No Bluetooth but is not disabled: {gone}")
            steps.append("With the controller removed the row says 'No Bluetooth' and the button is disabled")
            screenshot("3-bluetooth-none.png")
        finally:
            if shell_process:
                shell_process.terminate()
                try:
                    shell_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    shell_process.kill()


def cleanup():
    for pid in controller_pids():
        subprocess.run(["sudo", "-n", "kill", str(pid)], check=False)
    time.sleep(1)
    return controllers()


def main():
    if sys.argv[1:] == ["--controller"]:
        controller()
        return
    if sys.argv[1:] == ["--cleanup"]:
        left = cleanup()
        print("Controllers left: " + (", ".join(left) or "none"))
        return
    shell = os.environ.get("FLOW_SHELL")
    if not shell:
        raise RuntimeError("Run with FLOW_SHELL set (tests/run_bluetooth_smoke.sh)")
    tools = [name for name in ("bluetoothctl", "flow-pointer", "grim", "quickshell", "niri", "sudo") if not shutil.which(name)]
    if tools:
        raise RuntimeError(f"Not on PATH: {', '.join(tools)}")
    if controllers() or controller_pids():
        raise RuntimeError(f"A controller exists already ({controllers()}): another run, or a real one. If it is a killed run's, "
                           "remove it with: python3 tests/niri_bluetooth_smoke.py --cleanup")
    if subprocess.run(["systemctl", "is-active", "--quiet", "bluetooth.service"]).returncode != 0:
        raise RuntimeError("bluetooth.service is not running: BlueZ is not enabled in this system")
    others = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.strip()
    if others:
        raise RuntimeError(f"Another shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    shots = Path(os.environ["FLOW_BT_SHOTS"]) if os.environ.get("FLOW_BT_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    steps, error, children = [], None, []
    try:
        check(shell, shots, steps, children)
    except Exception as exc:  # anything, so the clean-up below still runs
        error = exc
    finally:
        for child in children:
            if child.args and "--controller" in child.args:
                stop_controller(child)
        left = cleanup()
    problems = [f"Clean-up: a controller stays: {left}"] if left else []
    if error or problems:
        raise RuntimeError("\n".join(([f"{type(error).__name__}: {error}"] if error else []) + problems))
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Bluetooth test failed: {exc}", file=sys.stderr)
        sys.exit(1)
