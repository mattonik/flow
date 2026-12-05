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
- low-battery warnings (the panel is closed first, as it hides banners). Quickshell 0.3.2 does not expose UPower's
  WarningLevel, so the shell uses NixOS's defaults, Low 20% and Critical 5%. Discharging at 25%: none; 20%: exactly one
  "Battery low", as a banner and in the inbox (``inbox`` IPC); 19% and 18%: none again; 4%: one "Battery critically low",
  none again at 3%; charging: both are taken back; unplugged at 18%: exactly one "Battery low" (critical is not repeated);
- the battery goes: the row is hidden again.

The thresholds are the machine's: the installed launcher exports ``FLOW_BATTERY_LOW`` and ``FLOW_BATTERY_CRITICAL`` from
``services.upower.percentageLow`` and ``percentageCritical``, and the shell falls back to 20 and 5 without them. The run above is
the ``defaults`` scenario (neither variable); two more run after it (``FLOW_BATTERY_SCENARIOS=custom`` runs one alone):
``custom`` runs the shell with low 30 and critical 10 (``battery_view`` reports both; 35% and 31%: no warning; 30%: exactly one
"Battery low", the Island in the warning colour; 11%: still only Low; 10%: "Battery critically low", the danger colour), and
``invalid`` with low 30 and critical 40 (``battery_view`` reports 20 and 5, the shell log holds exactly one complaint, and the
warnings come at 20 and 5). ``text`` (low "0x1e", which JavaScript reads as 30), ``range`` (low 101) and ``half`` (only low set) check the same view and one complaint.

The Island (``SystemIsland``, read through ``battery_view``'s ``island``, from the items themselves) shows the battery next to
its clock: hidden with no battery; "64%" while discharging at 64%; "+64%" while charging; in the warning colour at Low and the
danger colour at Critical (tokens of ``FloeTheme``, each different from the normal text colour); an accessible name such as
"Battery 64 percent, 2 h left". The activity chip's budget takes the item's width off: at an 800 px wide output (the Island's
room is the screen less 40) nothing overlaps, at 560 px the chip is still a chip, and at 480 px it compacts to a dot (without the item's width taken off the budget it would not). The output's mode is put back afterwards.

Not checked: a real battery, suspend, the lid, per-device batteries, or upowerd itself (this mock is not it).

Run it with ``tests/run_battery_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``). The runner passes ``FLOW_DBUSMOCK_PYTHON`` (a python that imports dbusmock) and
``FLOW_DBUSMOCK_PYTHONPATH`` (its PYTHONPATH, given to the mock alone). ``FLOW_BATTERY_SHOTS`` may name a directory for screenshots (``FLOW_BATTERY_LIGHT=1`` runs in the light appearance); ``FLOW_SHELL`` names the shell.qml.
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


# The thresholds the shell is run with: none (the installed launcher exports them from services.upower.percentage*; a
# development shell has neither variable), a machine's own pair, and a pair the shell must refuse (critical not below low).
# Each other value is (low, critical), None for a variable left unset.
SCENARIOS = {"defaults": None, "custom": ("30", "10"), "invalid": ("30", "40"), "text": ("0x1e", "5"), "range": ("101", "10"), "half": ("30", None)}
REJECTED = {"invalid": "critical 40 is not below low 30", "text": "low 0x1e is not a plain decimal number", "range": "low 101 is above 100",
            "half": "only low is set"}


def check(shell, shots, steps, children, scenario="defaults"):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    with tempfile.TemporaryDirectory(prefix="flow-battery-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        (Path(tmp) / "config").mkdir()
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        if os.environ.get("FLOW_BATTERY_LIGHT"):
            (Path(tmp) / "config" / "floe-appearance.ini").write_text("[General]\nlightMode=true\n")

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
        env.pop("FLOW_BATTERY_LOW", None)
        env.pop("FLOW_BATTERY_CRITICAL", None)
        for name, value in zip(("FLOW_BATTERY_LOW", "FLOW_BATTERY_CRITICAL"), SCENARIOS[scenario] or ()):
            if value is not None:
                env[name] = value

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

        def inbox():
            try:
                return json.loads(ipc("inbox") or "null") or []
            except ValueError:
                return []

        def warnings():
            return [summary for summary in inbox() if summary.startswith("Battery")]

        def settle():
            time.sleep(2.5)  # a notification takes a moment to cross the bus: absence is only shown after waiting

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

        widths = set()

        def island_says(text, label, charging=False, colour="text_primary"):
            """Wait for the Island's battery item to show ``text`` in the colour of token ``colour``; return its view."""
            def got():
                v = view()
                i = v and v["island"]
                return i if i and i["visible"] and i["text"] == text else None
            i = wait_for(got, lambda: f"the Island to show {text!r} ({label}; {(view() or {}).get('island')})")
            if i["color"] != i[colour]:
                raise RuntimeError(f"The Island's {text!r} is {i['color']}, not {colour} {i[colour]}: {i}")
            if len({i["warning"], i["danger"], i["text_primary"]}) != 3:
                raise RuntimeError(f"The warning, danger and text colours are not three: {i}")
            widths.add(round(i["battery"]["width"], 1))
            if len(widths) != 1:
                raise RuntimeError(f"The battery item's width changes with its text ({sorted(widths)}): {i}")
            if i["text"].startswith("+") != charging:
                raise RuntimeError(f"The charging mark is {'missing' if charging else 'there'}: {i}")
            return i

        def narrow_check(width, steps_label):
            """The chip and the battery item on an output ``width`` px wide: where they are, and that nothing overlaps."""
            def got():
                v = view()
                i = v and v["island"]
                return i if i and i["screen_width"] == width and i["chip"]["visible"] else None
            i = wait_for(got, lambda: f"the island view at {width} px with the chip ({(view() or {}).get('island')})")
            battery, chip, clock, controls = i["battery"], i["chip"], i["clock"], i["controls"]
            if not (chip["x"] + chip["width"] <= clock["x"] + 0.5 and clock["x"] + clock["width"] <= battery["x"] + 0.5):
                raise RuntimeError(f"At {width} px the chip, clock and battery overlap: {i}")
            if battery["x"] + battery["width"] > controls["x"] + controls["width"] + 0.5 or controls["width"] > i["island"]["width"] + 0.5 \
                    or controls["x"] < i["island"]["x"] - 0.5 or controls["x"] + controls["width"] > i["screen_width"] + 0.5:
                raise RuntimeError(f"At {width} px the controls spill out of the Island or the screen: {i}")
            steps.append(steps_label(i))
            return i

        def thresholds_scenario():
            """The shell run with FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL: what it reads, and where it warns."""
            got = view()
            low, critical = (30, 10) if scenario == "custom" else (20, 5)
            if got["low_percent"] != low or got["critical_percent"] != critical:
                raise RuntimeError(f"With {SCENARIOS[scenario]} the shell uses {got['low_percent']} and {got['critical_percent']}, not {low} and {critical}: {got}")
            logged = [line for line in (Path(tmp) / "shell.log").read_text().splitlines() if "battery: FLOW_BATTERY" in line]
            if scenario in REJECTED:
                time.sleep(1)  # a warning per frame would be many lines by now
                logged = [line for line in (Path(tmp) / "shell.log").read_text().splitlines() if "battery: FLOW_BATTERY" in line]
                if len(logged) != 1:
                    raise RuntimeError(f"With {SCENARIOS[scenario]} ({REJECTED[scenario]}) the shell should log one warning, not {len(logged)}: {logged}")
                steps.append(f"{SCENARIOS[scenario]} ({REJECTED[scenario]}): the shell uses 20 and 5 (battery_view) and logs one warning ({logged[0].split('battery: ')[-1]!r})")
                if scenario != "invalid":
                    return
            elif logged:
                raise RuntimeError(f"A valid pair (or none) is logged as a problem: {logged}")
            else:
                steps.append(f"{'FLOW_BATTERY_LOW=30 and FLOW_BATTERY_CRITICAL=10' if low == 30 else 'Neither variable set'}: battery_view reports {low} and {critical}, and the shell logs no complaint")
            call("/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "AddDischargingBattery", "ssdx", "BAT0", "Test battery", "76", "7800")
            call(DISPLAY, "org.freedesktop.DBus.Mock", "AddProperty", "ssv", DEVICE_IFACE, "PowerSupply", "b", "true")
            display(Type=2, IsPresent=True, PowerSupply=True, Percentage=low + 5, TimeToEmpty=5400, TimeToFull=0, State=STATES["discharging"])
            wait_for(lambda: (v := view()) and v["state"] == "Discharging" and v, f"discharging at {low + 5}%")
            settle()
            if warnings() or ipc("banner"):
                raise RuntimeError(f"Discharging at {low + 5}% (above Low {low}) warns: {inbox()} / {ipc('banner')!r}")
            island_says(f"{low + 5}%", "above Low")
            steps.append(f"Discharging at {low + 5}%, five above Low {low}: no warning, the Island in the normal colour")
            display(Percentage=low + 1)
            settle()
            if warnings() or ipc("banner"):
                raise RuntimeError(f"Discharging at {low + 1}% (above Low {low}) warns: {inbox()} / {ipc('banner')!r}")
            display(Percentage=low)
            wait_for(lambda: warnings() == ["Battery low"], lambda: f"exactly one 'Battery low' at {low}% ({inbox()}, {view()})")
            if ipc("banner") != "Battery low":
                raise RuntimeError(f"The low warning is in the inbox but the banner says {ipc('banner')!r}")
            island_says(f"{low}%", "Low", colour="warning")
            steps.append(f"{low + 1}%: none; {low}% (Low): exactly one 'Battery low' (banner and inbox), the Island's '{low}%' in the warning colour")
            if scenario == "custom" and shots:
                time.sleep(1)  # the banner's fade in; it stays 5 s
                screenshot("9-custom-low-banner.png")
            if scenario == "custom":  # the Low-to-Critical edge sits where the machine says, not at 5
                display(Percentage=critical + 1)
                settle()
                if warnings() != ["Battery low"]:
                    raise RuntimeError(f"At {critical + 1}% (above Critical {critical}) the inbox is {inbox()}")
                island_says(f"{critical + 1}%", "still Low", colour="warning")
            display(Percentage=critical)
            wait_for(lambda: warnings() == ["Battery low", "Battery critically low"], lambda: f"one critical warning at {critical}% ({inbox()}, {view()})")
            island_says(f"{critical}%", "Critical", colour="danger")
            steps.append(f"{critical + 1 if scenario == 'custom' else 'Above ' + str(critical)}%: still Low only; {critical}% (Critical): one 'Battery critically low', the Island's '{critical}%' in the danger colour")
            if scenario == "custom" and shots:  # for the record only: the checks above are done
                ipc("island")
                wait_for(lambda: json.loads(ipc("island_state") or "{}").get("open"), "the Island to open")
                for percent, name, colour in ((critical, "10-custom-critical-island.png", "danger"),
                                              (low, "11-custom-low-island.png", "warning"),
                                              (low + 5, "12-custom-normal-island.png", "text_primary")):
                    display(Percentage=percent)
                    island_says(f"{percent}%", "for the screenshot", colour=colour)
                    time.sleep(1)  # the panels' fade
                    screenshot(name)

        shell_process = None
        original = None
        try:
            shell_log = open(Path(tmp) / "shell.log", "w")
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=shell_log, stderr=subprocess.STDOUT)
            children.append(shell_process)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            if scenario != "defaults":
                return thresholds_scenario()
            ipc("quick_open")
            wait_for(lambda: json.loads(ipc("pointer_target", "quick_network") or "null"), "the panel to show the Network row")

            # 1. No battery: the row is hidden while the panel is open.
            none = wait_for(lambda: (v := view()) and v["available"] is False and v,
                            lambda: f"the row to be unavailable with no battery ({view()})")
            if none["row_visible"] or none["status"] != "":
                raise RuntimeError(f"No battery, but the Battery row shows: {none}")
            if none["low_percent"] != 20 or none["critical_percent"] != 5:
                raise RuntimeError(f"With neither FLOW_BATTERY_LOW nor FLOW_BATTERY_CRITICAL the shell uses {none['low_percent']} and {none['critical_percent']}, not 20 and 5: {none}")
            steps.append("With neither FLOW_BATTERY_LOW nor FLOW_BATTERY_CRITICAL set (a development shell) the thresholds are 20 and 5")
            steps.append("With no battery (the mock's display device is not a battery) the panel is open and the Battery row is hidden")
            if none["island"]["visible"]:
                raise RuntimeError(f"No battery, but the Island shows one: {none['island']}")
            steps.append("With no battery the Island shows no battery item")

            # 2. A discharging battery at 76%, 7800 s.
            call("/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "AddDischargingBattery", "ssdx", "BAT0", "Test battery", "76", "7800")
            call(DISPLAY, "org.freedesktop.DBus.Mock", "AddProperty", "ssv", DEVICE_IFACE, "PowerSupply", "b", "true")
            # The mock sets properties one at a time, in this order: the percentage before the state, or the shell would see
            # "discharging at 0%" for a moment and warn.
            display(Type=2, IsPresent=True, PowerSupply=True, Percentage=76, TimeToEmpty=7800, TimeToFull=0, State=STATES["discharging"])
            got = says("76% · 2 h 10 min left", "discharging 76%, 7800 s")
            if got["state"] != "Discharging" or abs(got["percentage"] - 0.76) > 1e-9:
                raise RuntimeError(f"Unexpected raw values: {got}")
            steps.append("Discharging at 76% with 7800 s: the row says '76% · 2 h 10 min left' (raw percentage 0.76: Quickshell's scale is 0-1)")
            screenshot("1-battery-discharging.png")
            island_says("76%", "discharging at 76%")
            display(Percentage=64)
            i = island_says("64%", "discharging at 64%")
            if i["accessible"] != "Battery 64 percent, 2 h 10 min left":
                raise RuntimeError(f"The Island's accessible name is {i['accessible']!r}: {i}")
            steps.append("Discharging at 64%: the Island shows '64%' (no charging mark, the normal text colour), accessible name 'Battery 64 percent, 2 h 10 min left'")
            display(Percentage=76)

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
            i = island_says("+76%", "charging at 76%", charging=True)
            if i["accessible"] != "Battery 76 percent, charging":
                raise RuntimeError(f"The Island's accessible name while charging is {i['accessible']!r}")
            steps.append("Charging: the Island shows '+76%' (the mark), accessible name 'Battery 76 percent, charging'")
            screenshot("2-battery-charging.png")

            # 5. Full.
            display(State=STATES["full"], Percentage=100, TimeToFull=0)
            says("100% · full", "fully charged")
            island_says("+100%", "fully charged", charging=True)
            steps.append("Fully charged: the row says '100% · full'")
            screenshot("3-battery-full.png")

            # 6. Warnings. The panel closes first: it hides banners. UPower's levels are not exposed by Quickshell 0.3.2, so
            # the shell uses NixOS's defaults, Low 20% and Critical 5%.
            ipc("quick")
            display(State=STATES["discharging"], Percentage=25, TimeToEmpty=5400, TimeToFull=0)
            wait_for(lambda: (v := view()) and v["state"] == "Discharging" and v, "discharging at 25%")
            settle()
            if warnings() or ipc("banner"):
                raise RuntimeError(f"Discharging at 25% warns: {inbox()} / {ipc('banner')!r}")
            steps.append("Discharging at 25%: no warning (inbox empty, no banner)")
            island_says("25%", "discharging at 25%")

            display(Percentage=20)
            wait_for(lambda: warnings() == ["Battery low"], lambda: f"exactly one 'Battery low' at 20% ({inbox()}, {view()})")
            if ipc("banner") != "Battery low":
                raise RuntimeError(f"The low warning is in the inbox but the banner says {ipc('banner')!r}")
            steps.append("At 20% (Low): exactly one 'Battery low', as a banner and in the inbox")
            island_says("20%", "Low", colour="warning")
            steps.append("At 20% (Low) the Island's '20%' is in the warning colour")
            screenshot("4-battery-low.png")

            display(Percentage=19, TimeToEmpty=5100)
            settle()
            display(Percentage=18.4)
            settle()
            if warnings() != ["Battery low"]:
                raise RuntimeError(f"Still low, a small change, and the inbox is {inbox()}")
            display(State=STATES["unknown"])  # UPower can report Unknown for a moment: it is not a charge, so no reset
            display(State=STATES["discharging"])
            settle()
            if warnings() != ["Battery low"]:
                raise RuntimeError(f"Low, unknown, low again: a second warning: {inbox()}")
            steps.append("Still low (19%, then 18%; a moment of Unknown and back to discharging): no second warning")

            display(Percentage=4)
            wait_for(lambda: warnings() == ["Battery low", "Battery critically low"], lambda: f"one critical warning at 4% ({inbox()})")
            wait_for(lambda: ipc("banner") == "Battery critically low", lambda: f"the critical banner ({ipc('banner')!r})")
            settle()
            display(Percentage=3)
            settle()
            if warnings() != ["Battery low", "Battery critically low"]:
                raise RuntimeError(f"Critical warns again: {inbox()}")
            if ipc("banner") != "Battery critically low":  # 5 s on, and more: a critical banner stays until the panel takes it
                raise RuntimeError(f"The critical banner went after 5 s: {ipc('banner')!r}")
            steps.append("At 4% (Critical): one 'Battery critically low' (banner and inbox), none again at 3%")
            island_says("3%", "Critical", colour="danger")
            steps.append("At 3% (Critical) the Island's '3%' is in the danger colour")
            screenshot("5-battery-critical.png")

            display(State=STATES["charging"], TimeToEmpty=0, TimeToFull=1800)
            wait_for(lambda: not warnings() and not ipc("banner"), lambda: f"charging to take the warnings back ({inbox()}, {ipc('banner')!r})")
            steps.append("Charging: both warnings are taken back (inbox empty, no banner)")

            # The mock changes properties one at a time, so unplugging with the percentage in the same call would show the
            # shell "discharging at 3%" for a moment (a Critical warning that upowerd's single signal would not cause):
            # the percentage is set while still charging, then the state.
            display(Percentage=18, TimeToEmpty=3000)
            display(State=STATES["discharging"], TimeToFull=0)
            wait_for(lambda: warnings() == ["Battery low"], lambda: f"one 'Battery low' after unplugging at 18% ({inbox()})")
            settle()
            if warnings() != ["Battery low"]:
                raise RuntimeError(f"After unplugging at 18%: {inbox()}")
            steps.append("Unplugged again at 18%: exactly one 'Battery low' (the charge reset the guard; critical is not repeated)")

            # 6b. The Island's chip on narrow outputs (the Island's room is the screen's width less 40). An activity is
            # published through the private runtime directory's file, as the platform service does.
            display(State=STATES["discharging"], Percentage=64, TimeToEmpty=7800)
            island_says("64%", "discharging at 64% again")
            (runtime / "flow-activities.json").write_text(json.dumps({"version": 1, "activities": [
                {"owner": "Files", "title": "Copying a long folder of holiday photos", "progress": -1}]}))
            wait_for(lambda: ipc("activity_list") not in (None, "[]"), "the activity to reach the shell")
            outputs = json.loads(subprocess.run(["niri", "msg", "--json", "outputs"], env=env, text=True, stdout=subprocess.PIPE, timeout=10).stdout)
            name, out = next((n, o) for n, o in outputs.items() if o["current_mode"] is not None)
            mode = out["modes"][out["current_mode"]]
            original = (name, f"{mode['width']}x{mode['height']}@{mode['refresh_rate'] / 1000:.3f}")
            ipc("island")
            wait_for(lambda: json.loads(ipc("island_state") or "{}").get("open"), "the Island to open")
            time.sleep(1)  # the panels' fade
            screenshot("6-island-battery.png")
            display(Percentage=20)
            island_says("20%", "Low, Island open", colour="warning")
            time.sleep(1)
            screenshot("6b-island-low.png")
            display(Percentage=3)
            island_says("3%", "Critical, Island open", colour="danger")
            time.sleep(1)
            screenshot("6c-island-critical.png")
            display(Percentage=64)
            island_says("64%", "back to 64%")
            for width, height in ((800, 600), (560, 420), (480, 360)):
                subprocess.run(["niri", "msg", "output", name, "custom-mode", f"{width}x{height}@60"], env=env, check=True, timeout=10)
                if width == 800:
                    i = narrow_check(800, lambda i: f"At 800 px wide: the chip (budget {i['chip']['budget']:.0f}, compact {i['chip']['compact']}), the clock and the "
                                     f"battery item ({i['battery']['width']:.0f} wide) are in a row with nothing overlapping, inside the Island and the screen")
                    time.sleep(1)
                    screenshot("7-island-battery-800.png")
                elif width == 560:
                    i = narrow_check(560, lambda i: f"At 560 px wide: the chip's budget is {i['chip']['budget']:.0f} (260 or the room less 300 less the battery item "
                                     f"{i['battery']['width']:.0f}), compact {i['chip']['compact']}, nothing overlaps")
                    if i["chip"]["compact"]:
                        raise RuntimeError(f"At 560 px the chip is already a dot: {i}")
                else:
                    i = narrow_check(480, lambda i: f"At 480 px wide: the chip's budget is {i['chip']['budget']:.0f}, so it compacts to a dot (compact {i['chip']['compact']}) and nothing overlaps")
                    if not i["chip"]["compact"]:
                        raise RuntimeError(f"At 480 px the chip does not compact: {i}")
                    time.sleep(1)
                    screenshot("8-island-battery-480.png")
            subprocess.run(["niri", "msg", "output", name, "custom-mode", original[1]], env=env, check=True, timeout=10)
            original = None
            (runtime / "flow-activities.json").unlink()
            ipc("island")
            wait_for(lambda: not json.loads(ipc("island_state") or "{}").get("open"), "the Island to close")

            # 7. The battery goes: the display device stops being one, and the row hides again.
            call("/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "RemoveDevice", "o", BASE + "BAT0")
            display(Type=0, IsPresent=False, PowerSupply=False, State=0, Percentage=0)
            gone = wait_for(lambda: (v := view()) and v["available"] is False and v,
                            lambda: f"the row to hide after the battery is removed ({view()})")
            if gone["row_visible"]:
                raise RuntimeError(f"The battery is gone but the row shows: {gone}")
            steps.append("With the battery removed the row is hidden again")
            gone = wait_for(lambda: (v := view()) and v["island"]["visible"] is False and v,
                            lambda: f"the Island's item to hide with the battery gone ({view()})")
            steps.append("With the battery removed the Island's item is hidden again")
        finally:
            if original:  # a failed run leaves the output as it found it
                subprocess.run(["niri", "msg", "output", original[0], "custom-mode", original[1]], env=env, timeout=10)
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
        for scenario in os.environ.get("FLOW_BATTERY_SCENARIOS", ",".join(SCENARIOS)).split(","):
            steps.append(f"== {scenario} ==")
            check(shell, shots, steps, children, scenario)
            for child in reversed(children):  # each scenario has a bus, a mock and a shell of its own
                stop(child)
            children.clear()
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
