#!/usr/bin/env python3
r"""Flow's Quick settings Battery row against a mocked UPower, in the test guest.

Quick settings' *Battery* row shows UPower's display device (``UPower.displayDevice``) when it is a laptop battery, and is
absent otherwise: "76%", then " · charging", " · full", or " · 2 h 10 min left" while discharging with a time. The test:

- starts a private dbus-daemon and ``python3 -m dbusmock -t upower`` on it, and the development shell with
  ``DBUS_SYSTEM_BUS_ADDRESS`` pointing there (Quickshell's UPower reads the system bus, which this variable redirects; the
  real system bus is untouched);
- with no battery the row is hidden while the panel is open (the Network row is there);
- a discharging battery at 76% with 7800 s: the row says "76% · 2 h 10 min left" (the mock's AddDischargingBattery makes the
  battery; its display device, which upowerd would sum it into, is set through SetDeviceProperties);
- 75.6% reads "76%" and 75.4% "75%" (rounded; Quickshell gives the percentage as 0-1); 2700 s reads "45 min left", 7200 s
  "2 h left", and no time (0 s) leaves the bare percentage;
- charging reads "76% · charging", and full "100% · full";
- the battery goes: the row is hidden again.

Not checked: a real battery, suspend, the lid, per-device batteries, or upowerd itself (this mock is not it).

Run it with ``tests/run_battery_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``). The runner passes ``FLOW_DBUSMOCK_PYTHON`` (a python that imports dbusmock) and
``FLOW_DBUSMOCK_PYTHONPATH`` (its PYTHONPATH, given to the mock alone). ``FLOW_BATTERY_SHOTS`` may name a directory for screenshots; ``FLOW_SHELL`` names the shell.qml.
"""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

UPOWER = "org.freedesktop.UPower"
BASE = "/org/freedesktop/UPower/devices/"
DISPLAY = BASE + "DisplayDevice"
DEVICE_IFACE = "org.freedesktop.UPower.Device"
STATES = {"unknown": 0, "charging": 1, "discharging": 2, "empty": 3, "full": 4}


def wait_for(test, label, timeout=15, pause=0.25):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


def check(shell, shots, steps, children):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    with tempfile.TemporaryDirectory(prefix="flow-battery-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        (Path(tmp) / "config").mkdir()
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")

        # A private bus, with the mock on it: nothing here touches the real system bus.
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE, text=True)
        children.append(bus)
        address = bus.stdout.readline().strip()
        if not address.startswith("unix:"):
            raise RuntimeError(f"The private bus did not start ({address!r})")
        mock_env = dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=address, PYTHONPATH=os.environ.get("FLOW_DBUSMOCK_PYTHONPATH", ""))
        mock_log = open(Path(tmp) / "mock.log", "w")
        mock = subprocess.Popen([os.environ["FLOW_DBUSMOCK_PYTHON"], "-m", "dbusmock", "-t", "upower"], env=mock_env,
                                stdin=subprocess.DEVNULL, stdout=mock_log, stderr=subprocess.STDOUT)
        children.append(mock)

        def call(path, iface, method, *args):
            return subprocess.run(["busctl", "--address", address, "call", UPOWER, path, iface, method, *args], text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=True).stdout

        wait_for(lambda: subprocess.run(["busctl", "--address", address, "status", UPOWER], stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL).returncode == 0, "the mock to own org.freedesktop.UPower")

        def display(**props):
            """SetDeviceProperties on the display device (the mock does not sum batteries into it as upowerd does)."""
            sigs = {"Type": "u", "State": "u", "PowerSupply": "b", "IsPresent": "b", "Percentage": "d", "TimeToEmpty": "x", "TimeToFull": "x"}
            args = []
            for key, value in props.items():
                args += [key, sigs[key], str(value).lower() if sigs[key] == "b" else str(value)]
            call(DISPLAY, "org.freedesktop.DBus.Mock", "SetDeviceProperties", "oa{sv}", DISPLAY, str(len(props)), *args)

        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"),
                   DBUS_SYSTEM_BUS_ADDRESS=address)

        def ipc(*call_):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call_], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            try:
                return json.loads(ipc("battery_view") or "null")
            except ValueError:
                return None

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def says(status, label):
            """Wait for the row to say ``status`` (visible), and return the view."""
            got = wait_for(lambda: (v := view()) and v["status"] == status and v["row_visible"] and v,
                           lambda: f"the row to say {status!r} ({label}; view {view()})")
            if got["available"] is not True:
                raise RuntimeError(f"The row says {status!r} but is not available: {got}")
            return got

        shell_process = None
        try:
            shell_log = open(Path(tmp) / "shell.log", "w")
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=shell_log, stderr=subprocess.STDOUT)
            children.append(shell_process)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            ipc("quick_open")
            wait_for(lambda: json.loads(ipc("pointer_target", "quick_network") or "null"), "the panel to show the Network row")

            # 1. No battery: the row is hidden while the panel is open.
            none = wait_for(lambda: (v := view()) and v["available"] is False and v,
                            lambda: f"the row to be unavailable with no battery ({view()})")
            if none["row_visible"] or none["status"] != "":
                raise RuntimeError(f"No battery, but the Battery row shows: {none}")
            steps.append("With no battery (the mock's display device is not a battery) the panel is open and the Battery row is hidden")

            # 2. A discharging battery at 76%, 7800 s.
            call("/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "AddDischargingBattery", "ssdx", "BAT0", "Test battery", "76", "7800")
            call(DISPLAY, "org.freedesktop.DBus.Mock", "AddProperty", "ssv", DEVICE_IFACE, "PowerSupply", "b", "true")
            display(Type=2, IsPresent=True, PowerSupply=True, State=STATES["discharging"], Percentage=76, TimeToEmpty=7800, TimeToFull=0)
            got = says("76% · 2 h 10 min left", "discharging 76%, 7800 s")
            if got["state"] != "Discharging" or abs(got["percentage"] - 0.76) > 1e-9:
                raise RuntimeError(f"Unexpected raw values: {got}")
            steps.append("Discharging at 76% with 7800 s: the row says '76% · 2 h 10 min left' (raw percentage 0.76: Quickshell's scale is 0-1)")
            screenshot("1-battery-discharging.png")

            # 3. Rounding, and the time's other shapes.
            display(Percentage=75.6)
            says("76% · 2 h 10 min left", "75.6% rounds up")
            display(Percentage=75.4)
            says("75% · 2 h 10 min left", "75.4% rounds down")
            steps.append("75.6% reads '76%' and 75.4% reads '75%'")
            display(Percentage=76, TimeToEmpty=2700)
            says("76% · 45 min left", "2700 s")
            display(TimeToEmpty=7200)
            says("76% · 2 h left", "7200 s")
            display(TimeToEmpty=20)
            says("76%", "20 s, under half a minute")
            display(TimeToEmpty=0)
            says("76%", "no time from UPower")
            steps.append("2700 s reads '45 min left', 7200 s '2 h left', and 20 s or no time leaves the bare '76%' (never '0 min left')")

            # 4. Charging.
            display(State=STATES["charging"], TimeToEmpty=0, TimeToFull=1800)
            got = says("76% · charging", "charging")
            if got["state"] != "Charging":
                raise RuntimeError(f"Unexpected raw state: {got}")
            steps.append("Charging: the row says '76% · charging'")
            screenshot("2-battery-charging.png")

            # 5. Full.
            display(State=STATES["full"], Percentage=100, TimeToFull=0)
            says("100% · full", "fully charged")
            steps.append("Fully charged: the row says '100% · full'")
            screenshot("3-battery-full.png")

            # 6. The battery goes: the display device stops being one, and the row hides again.
            call("/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "RemoveDevice", "o", BASE + "BAT0")
            display(Type=0, IsPresent=False, PowerSupply=False, State=0, Percentage=0)
            gone = wait_for(lambda: (v := view()) and v["available"] is False and v,
                            lambda: f"the row to hide after the battery is removed ({view()})")
            if gone["row_visible"]:
                raise RuntimeError(f"The battery is gone but the row shows: {gone}")
            steps.append("With the battery removed the row is hidden again")
        finally:
            stop(shell_process)


def main():
    shell = os.environ.get("FLOW_SHELL")
    if not shell or not os.environ.get("FLOW_DBUSMOCK_PYTHON"):
        raise RuntimeError("Run with FLOW_SHELL and FLOW_DBUSMOCK_PYTHON set (tests/run_battery_smoke.sh)")
    tools = [name for name in ("busctl", "dbus-daemon", "grim", "quickshell", "niri") if not shutil.which(name)]
    if tools:
        raise RuntimeError(f"Not on PATH: {', '.join(tools)}")
    others = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.strip()
    if others:
        raise RuntimeError(f"Another shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    shots = Path(os.environ["FLOW_BATTERY_SHOTS"]) if os.environ.get("FLOW_BATTERY_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    steps, error, children = [], None, []
    try:
        check(shell, shots, steps, children)
    except BaseException as exc:  # anything, so the clean-up below still runs
        error = exc
    finally:
        for child in reversed(children):  # the shell, the mock, then the bus
            stop(child)
    if error:
        raise RuntimeError(f"{type(error).__name__}: {error}")
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Battery test failed: {exc}", file=sys.stderr)
        sys.exit(1)
