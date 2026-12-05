#!/usr/bin/env python3
r"""Flow's Quick settings Power mode row against a mocked power-profiles-daemon, in the test guest.

Quick settings' *Power mode* row offers Power saver, Balanced and Performance (Performance only where the daemon lists it),
marks the current one, and shows a short line when the daemon says performance is degraded. It shows whenever the daemon
answers, laptop or desktop, and not otherwise. Quickshell 0.3.2's ``PowerProfiles`` has no "the daemon is there" (with none
it logs a warning and reports Balanced with no Performance), so the shell asks the daemon with ``busctl`` at start and each time Quick settings opens.
The test starts a private dbus-daemon and python-dbusmock's ``upower_power_profiles_daemon`` template on it (the
name Quickshell uses is ``org.freedesktop.UPower.PowerProfiles``; the ``power_profiles_daemon`` template is the older
``net.hadess`` one, which Quickshell never calls), and the development shell with ``DBUS_SYSTEM_BUS_ADDRESS`` pointing there:

- with no daemon on the bus, the row is hidden while Quick settings is open (the Network row is there);
- with the mock at Balanced the row shows Power saver, Balanced and Performance, Balanced selected, each choice with the accessible
  name "Power mode: <label>", and no degraded line;
- a real pointer click on Power saver sets the mock's ``ActiveProfile`` to ``power-saver`` and the row follows; Performance too;
- ``busctl set-property`` in the mock (``balanced``) shows in the row: the mock is the source of truth;
- from the focused Balanced choice Right moves focus to Performance and Left back, without changing the profile (wtype);
- a mock whose ``Profiles`` has no performance profile: Performance is not offered (changed live, then re-checked);
- the daemon leaves the bus: opening Quick settings again hides the row; a new daemon (at power-saver) and another open show it,
  marking Power saver, and a click reaches it (Quickshell reconnects);
- ``PerformanceDegraded`` = ``lap-detected`` and ``high-operating-temperature`` show a line each, and empty clears it.

Not checked: a real daemon, real hardware (drivers, which profiles a machine has), holds, or a daemon that dies while Quick settings stays open.

Run it with ``tests/run_power_profiles_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``). ``FLOW_PP_SHOTS`` may name a directory for screenshots (``FLOW_PP_LIGHT=1`` runs in the
light appearance); ``FLOW_SHELL`` names the shell.qml.
"""

import itertools
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pointer import Pointer  # noqa: E402

NAME = "org.freedesktop.UPower.PowerProfiles"
PATH = "/org/freedesktop/UPower/PowerProfiles"
ALL = ["Power saver", "Balanced", "Performance"]
TWO = '2 2 "Profile" s "power-saver" "Driver" s "dbusmock" 2 "Profile" s "balanced" "Driver" s "dbusmock"'
THREE = TWO.replace("2 2 ", "3 2 ", 1) + ' 2 "Profile" s "performance" "Driver" s "dbusmock"'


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
    primer = itertools.cycle(["Shift_L", "Control_L"])
    with tempfile.TemporaryDirectory(prefix="flow-pp-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        (Path(tmp) / "config").mkdir()
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        if os.environ.get("FLOW_PP_LIGHT"):
            (Path(tmp) / "config" / "floe-appearance.ini").write_text("[General]\nlightMode=true\n")

        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE, text=True)
        children.append(bus)
        address = bus.stdout.readline().strip()
        if not address.startswith("unix:"):
            raise RuntimeError(f"The private bus did not start ({address!r})")
        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"),
                   DBUS_SYSTEM_BUS_ADDRESS=address)

        def busctl(*args):
            return subprocess.run(["busctl", "--address", address, *args], text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=10, check=True).stdout.strip()

        def active():
            try:
                return busctl("get-property", NAME, PATH, NAME, "ActiveProfile").split('"')[1]
            except (subprocess.SubprocessError, IndexError):
                return None

        def set_mock(prop, sig, *value):
            busctl("set-property", NAME, PATH, NAME, prop, sig, *value)

        def ipc(*call_):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call_], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            try:
                return json.loads(ipc("power_profile_view") or "null")
            except ValueError:
                return None

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def key(*args):
            subprocess.run(["wtype", "-k", next(primer), *args], check=True, timeout=10)
            time.sleep(0.2)

        def shows(selected, choices, label, degraded=""):
            def got():
                v = view()
                return v if v and v["row_visible"] and v["selected"] == [selected] and v["choices"] == choices and v["degraded"] == degraded else None
            return wait_for(got, lambda: f"the row to show {selected!r} of {choices} degraded {degraded!r} ({label}; view {view()})")

        def target(name):
            def read():
                try:
                    return json.loads(ipc("pointer_target", "quick_power:" + name) or "null")
                except ValueError:
                    return None
            return read

        def start_shell():
            process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                       stdout=open(Path(tmp) / "shell.log", "a"), stderr=subprocess.STDOUT)
            children.append(process)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            ipc("quick_open")
            wait_for(lambda: json.loads(ipc("pointer_target", "quick_network") or "null"), "the panel to show the Network row")
            return process

        shell_process = mock = None
        try:
            # 1. No daemon: the row is hidden.
            shell_process = start_shell()
            none = wait_for(lambda: (v := view()) and v["probe_done"] and v, "the daemon probe to finish")
            if not none or none["row_visible"] or none["answered"]:
                raise RuntimeError(f"No daemon, but the Power mode row shows or the daemon 'answered': {none}")
            steps.append("With no daemon on the bus the panel is open (Network row there) and the Power mode row is hidden")
            stop(shell_process)

            # 2. The mock, with all three profiles, at Balanced.
            mock_env = dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=address, PYTHONPATH=os.environ.get("FLOW_DBUSMOCK_PYTHONPATH", ""))
            mock = subprocess.Popen([os.environ["FLOW_DBUSMOCK_PYTHON"], "-m", "dbusmock", "-t", "upower_power_profiles_daemon"], env=mock_env,
                                    stdin=subprocess.DEVNULL, stdout=open(Path(tmp) / "mock.log", "w"), stderr=subprocess.STDOUT)
            children.append(mock)
            wait_for(lambda: subprocess.run(["busctl", "--address", address, "status", NAME], stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL).returncode == 0, "the mock to own " + NAME)
            shell_process = start_shell()
            v = shows("Balanced", ALL, "the mock's balanced")
            if v["accessible"] != ["Power mode: " + n for n in ALL] or not v["answered"] or not v["has_performance"]:
                raise RuntimeError(f"Unexpected accessible names or flags: {v}")
            steps.append("With the mock at balanced the row shows Power saver, Balanced and Performance, Balanced selected, no degraded line; "
                         "accessible names 'Power mode: Power saver' etc.")
            screenshot("1-power-mode.png")

            # 3. A real click on each other choice sets the mock's ActiveProfile.
            pointer = Pointer()
            pointer.click(pointer.hover(target("power-saver"), "the Power saver choice"))
            wait_for(lambda: active() == "power-saver", lambda: f"the mock's ActiveProfile to be power-saver ({active()}, {view()})")
            shows("Power saver", ALL, "after the click")
            steps.append("A click on Power saver set the mock's ActiveProfile to 'power-saver' (busctl), and the row marks Power saver")
            screenshot("2-power-saver.png")
            pointer.click(pointer.hover(target("performance"), "the Performance choice"))
            wait_for(lambda: active() == "performance", lambda: f"the mock's ActiveProfile to be performance ({active()}, {view()})")
            shows("Performance", ALL, "after the click")
            steps.append("A click on Performance set 'performance', and the row marks Performance")

            # 4. A change made behind the shell's back.
            set_mock("ActiveProfile", "s", "balanced")
            shows("Balanced", ALL, "the mock set to balanced from outside")
            steps.append("busctl set-property ActiveProfile balanced in the mock: the row moves to Balanced")

            # 5. Arrow keys among the choices (the panel has the keyboard focus after the clicks).
            pointer.click(pointer.hover(target("balanced"), "the Balanced choice"))
            wait_for(lambda: (view() or {}).get("focused") == ["Balanced"], lambda: f"focus on Balanced after its click ({view()})")
            # Niri does not resend a virtual keymap equal to the last one: a client focused since would read Right with the
            # physical keymap. Two lone modifiers first make the next call's keymap differ.
            subprocess.run(["wtype", "-k", "Shift_L"], check=True, timeout=10)
            subprocess.run(["wtype", "-k", "Control_L"], check=True, timeout=10)
            key("-k", "Right")
            wait_for(lambda: (view() or {}).get("focused") == ["Performance"], lambda: f"Right to focus Performance ({view()})")
            key("-k", "Left")
            key("-k", "Left")
            wait_for(lambda: (view() or {}).get("focused") == ["Power saver"], lambda: f"two Lefts to focus Power saver ({view()})")
            if active() != "balanced":
                raise RuntimeError(f"Arrow keys changed the profile to {active()!r}")
            steps.append("From the focused Balanced choice Right focuses Performance, and two Lefts Power saver; the profile stays balanced until Enter or a click")
            screenshot("3-power-mode-focus.png")
            key("-k", "Return")
            wait_for(lambda: active() == "power-saver", lambda: f"Return on the focused Power saver to set it ({active()})")
            steps.append("Return on the focused Power saver set 'power-saver'")
            set_mock("ActiveProfile", "s", "balanced")
            shows("Balanced", ALL, "back to balanced")

            # 6. A degraded reason.
            set_mock("PerformanceDegraded", "s", "lap-detected")
            v = shows("Balanced", ALL, "lap detected", "Performance is reduced: the computer is on a lap")
            steps.append("PerformanceDegraded 'lap-detected': the row shows 'Performance is reduced: the computer is on a lap'")
            screenshot("4-power-mode-degraded.png")
            set_mock("PerformanceDegraded", "s", "high-operating-temperature")
            shows("Balanced", ALL, "hot", "Performance is reduced: the computer is hot")
            steps.append("PerformanceDegraded 'high-operating-temperature': 'Performance is reduced: the computer is hot'")
            set_mock("PerformanceDegraded", "s", "")
            shows("Balanced", ALL, "reason cleared")
            steps.append("An empty PerformanceDegraded takes the line away")

            # 7. No performance profile.
            set_mock("Profiles", "aa{sv}", *shlex.split(TWO))
            v = shows("Balanced", ALL[:2], "no performance profile")
            if v["has_performance"]:
                raise RuntimeError(f"The daemon lists no performance profile but the shell says it has one: {v}")
            steps.append("With the mock's Profiles listing no performance profile (changed live) Performance is not offered: Power saver and Balanced")
            screenshot("5-power-mode-two.png")
            set_mock("Profiles", "aa{sv}", *shlex.split(THREE))
            shows("Balanced", ALL, "performance profile back")
            steps.append("With it listed again Performance is back")

            # 8. The daemon goes away and comes back (a switch restarts it): the row follows when Quick settings opens again.
            stop(mock)
            wait_for(lambda: subprocess.run(["busctl", "--address", address, "status", NAME], stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL).returncode != 0, "the mock to leave the bus")

            def reopen():
                ipc("quick")
                time.sleep(0.5)
                ipc("quick_open")
                time.sleep(1)
            reopen()
            gone = wait_for(lambda: (v := view()) and v["probe_done"] and not v["answered"] and v, lambda: f"the row to hide with the daemon gone ({view()})")
            if gone["row_visible"]:
                raise RuntimeError(f"The daemon is gone but the row shows: {gone}")
            steps.append("With the daemon gone, opening Quick settings again hides the row")
            mock = subprocess.Popen([os.environ["FLOW_DBUSMOCK_PYTHON"], "-m", "dbusmock", "-t", "upower_power_profiles_daemon"], env=mock_env,
                                    stdin=subprocess.DEVNULL, stdout=open(Path(tmp) / "mock2.log", "w"), stderr=subprocess.STDOUT)
            children.append(mock)
            wait_for(lambda: active() == "balanced", "the second mock to answer")
            set_mock("ActiveProfile", "s", "power-saver")
            reopen()
            shows("Power saver", ALL, "the daemon back at power-saver")
            steps.append("With the daemon back (a new one, at power-saver) and Quick settings opened again, the row shows and marks Power saver: Quickshell reconnected")
            pointer.click(pointer.hover(target("balanced"), "the Balanced choice"))
            wait_for(lambda: active() == "balanced", lambda: f"a click to reach the restarted daemon ({active()}, {view()})")
            steps.append("A click on Balanced reached the restarted daemon (ActiveProfile balanced)")
        finally:
            stop(shell_process)


def main():
    shell = os.environ.get("FLOW_SHELL")
    if not shell or not os.environ.get("FLOW_DBUSMOCK_PYTHON"):
        raise RuntimeError("Run with FLOW_SHELL and FLOW_DBUSMOCK_PYTHON set (tests/run_power_profiles_smoke.sh)")
    tools = [name for name in ("busctl", "dbus-daemon", "grim", "quickshell", "niri", "wtype", "flow-pointer") if not shutil.which(name)]
    if tools:
        raise RuntimeError(f"Not on PATH: {', '.join(tools)}")
    others = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.strip()
    if others:
        raise RuntimeError(f"Another shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    shots = Path(os.environ["FLOW_PP_SHOTS"]) if os.environ.get("FLOW_PP_SHOTS") else None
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
        for child in reversed(children):
            stop(child)
    if error:
        raise RuntimeError(f"{type(error).__name__}: {error}")
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Power profiles test failed: {exc}", file=sys.stderr)
        sys.exit(1)
