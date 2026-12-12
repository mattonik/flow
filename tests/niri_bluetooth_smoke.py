#!/usr/bin/env python3
r"""Flow's Quick settings Bluetooth row against a virtual controller, in the test guest.

Quick settings' *Bluetooth* row shows the default BlueZ adapter (``Bluetooth.defaultAdapter``): "Off", "On", "On · NAME"
for one connected device, "On · N connected" for more, and "No Bluetooth" with no adapter, when its On/Off button is
disabled too. The test, with a real pointer:

- starts the development shell with no controller: the row says "No Bluetooth", the button is disabled;
- makes a virtual controller (``hci_vhci``: ``/dev/vhci`` is opened and ``0xff 0x00`` written, which creates one; closing
  the file removes it) and answers its HCI commands, enough for BlueZ to list it. The row says "Off" and
  ``bluetoothctl show`` says ``Powered: no``;
- (BlueZ lists a vhci controller powered on, so the test powers it off with bluetoothctl first);
- a click on "On" powers it (``bluetoothctl show``: ``Powered: yes``) and the row says "On"; a click on "Off" powers it off;
- the controller is removed: the row says "No Bluetooth", and the button is disabled.

Then devices, on Quick settings' Bluetooth page, against BlueZ's own controller emulator (``btvirt -l2``, built by the
runner from tests/btvirt.nix): two virtual controllers that reach each other over an emulated radio. The shell's default
adapter is one; the other is the peer, in the place of a headset: named "Flow Test Headset", discoverable and pairable.
The emulated peer has no agent of its own, so it would refuse the host's profile connections; as a fixture, it finds the
host and trusts it first (a headset accepts the computer it pairs with). With the pointer, and the keyboard for one action:

- the Bluetooth row opens the page; Scan lists the peer under Nearby (BlueZ discovering);
- Pair: BlueZ says Paired, Bonded (a key kept: the adapter is made pairable for the pair, and put back after) and Trusted,
  and the host connects. The row moves to My devices and says Connected, the main row "On · Flow Test Headset";
- PipeWire makes the peer's sink and its microphone loopback the defaults (WirePlumber's own priorities: nothing in
  Flow sets a default), and the Sound and Microphone rows name it;
- Tab to Disconnect and Return: BlueZ disconnects, the row says Not connected, and focus is back on the row; Connect
  connects again; Forget…, then Forget: BlueZ no longer knows the device, and the row goes;
- a pair with the peer turned off fails and the page says so above Bluetooth settings (BlueZ removes the device it
  never paired, and its row with it), with the adapter not pairable; the same pair cancelled ends in BlueZ within
  1.5 s of Cancel, well before it would fail by itself, with no message;
- Bluetooth settings closes Quick settings and opens GNOME's Bluetooth panel, which lists the other controller (its
  default adapter is whichever controller BlueZ lists first, so both are made discoverable; read over AT-SPI,
  with ``org.a11y.Status.IsEnabled`` put back after) and does not say "No Bluetooth Found": gnome-settings-daemon's
  rfkill service, which it needs, started over D-Bus. The test stops that service first, so the panel starts it cold, as
  at a session's first Bluetooth settings. This step needs the branch's build installed (its ``flow-bluetooth-settings``
  and D-Bus service); the rfkill service then stays for the session, as it would.

The controllers are children run with sudo (``/dev/vhci`` is root's), that end when the test's pipe to them closes, however
the test ends; BlueZ's stored settings for the emulated controllers' addresses are removed after. What only a real headset
shows: a code (the emulated peer pairs with none), the headset's own profiles (the peer offers PipeWire's roles), its
battery, switching to the headset profile for a call, and reconnecting when it is turned on. The guest needs BlueZ enabled
(its own configuration.nix does; a Flow build does too, and the test cannot tell which of the two is running
bluetooth.service); the test refuses to run where a controller already exists.

Run it with ``tests/run_bluetooth_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``), with ``bluetoothctl``, ``flow-pointer``, ``wtype`` and ``grim``, and the Python
``flow-appmenu`` runs (PyGObject, pyatspi). ``FLOW_BT_SHOTS`` may name a directory for screenshots; ``FLOW_SHELL`` names
the shell.qml to run; ``FLOW_BTVIRT`` the btvirt binary.
"""

import itertools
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
import traceback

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


def run_btvirt(path):
    """Run as root (``--btvirt PATH``): two emulated controllers, until stdin closes."""
    process = subprocess.Popen([path, "-l2"], stdin=subprocess.DEVNULL, stdout=sys.stderr, stderr=sys.stderr)
    print("ready", flush=True)
    try:
        while process.poll() is None:
            if select.select([sys.stdin], [], [], 1)[0] and not sys.stdin.readline():
                break
    finally:
        if process.poll() is not None:   # btvirt 5.87 now and then dies of SIGSEGV or SIGBUS mid-inquiry
            print(f"btvirt ended by itself, with {process.returncode}", file=sys.stderr, flush=True)
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


PEER_NAME = "Flow Test Headset"
# The addresses btvirt gives its two controllers; BlueZ keeps settings and keys under them in /var/lib/bluetooth.
BTVIRT_ADDRESSES = ("00:AA:01:00:00:00", "00:AA:01:01:00:01")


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
    done = subprocess.run(["pgrep", "-f", "niri_bluetooth_smoke.py --(controller|btvirt)"], text=True, stdout=subprocess.PIPE)
    btvirt = subprocess.run(["pgrep", "-x", "btvirt"], text=True, stdout=subprocess.PIPE)
    return [int(p) for p in (done.stdout + btvirt.stdout).split() if int(p) != os.getpid()]


def bluez(path, interface, name):
    """A BlueZ property, over busctl's JSON; None when the object or property is not there."""
    done = subprocess.run(["busctl", "--system", "--json=short", "get-property", "org.bluez", path, interface, name],
                          text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    return json.loads(done.stdout)["data"] if done.returncode == 0 and done.stdout else None


def set_bluez(path, interface, name, kind, value):
    subprocess.run(["busctl", "--system", "set-property", "org.bluez", path, interface, name, kind, str(value).lower()
                    if kind == "b" else str(value)], check=True, timeout=10)


def device_path(adapter, address):
    return f"/org/bluez/{adapter}/dev_" + address.replace(":", "_")


def discover(adapter, seconds):
    """BlueZ discovery on one adapter for a while, from a D-Bus connection of the test's own (a discovery ends with its
    client). Not bluetoothctl's interactive mode: that registers an agent, which changes how BlueZ pairs."""
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    call = lambda method: bus.call_sync("org.bluez", f"/org/bluez/{adapter}", "org.bluez.Adapter1", method, None, None,
                                        Gio.DBusCallFlags.NONE, 10000, None)
    call("StartDiscovery")
    time.sleep(seconds)
    try:
        call("StopDiscovery")
    except GLib.Error as exc:   # the adapter went meanwhile: what the caller waits for says so
        print(f"StopDiscovery on {adapter}: {exc.message}", file=sys.stderr)


def stop_controller(process):
    if process and process.poll() is None:
        try:
            process.stdin.close()
            process.wait(timeout=10)
        except (OSError, subprocess.SubprocessError):
            subprocess.run(["sudo", "-n", "kill", str(process.pid)], check=False)
            process.wait(timeout=10)


def check(shell, shots, steps, children, btvirt):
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
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"),
                   PIPEWIRE_RUNTIME_DIR=str(real_runtime))   # the session's PipeWire, for the Sound and Microphone rows

        def ipc(*call):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            text = ipc("bluetooth_view")
            try:
                found = json.loads(text or "null")
            except ValueError:
                found = None
            if found is not None and not (isinstance(found, dict) and "page" in found):
                print(f"bluetooth_view answered {text!r}", file=sys.stderr)
                return None
            return found

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def target(name="quick_bluetooth_toggle"):
            try:
                return json.loads(ipc("pointer_target", name) or "null")
            except ValueError:
                return None

        def click(name, label=None):
            pointer.click(pointer.hover(lambda: target(name), label or name))

        primer = itertools.cycle(["Shift_L", "Control_L"])

        def key(*args):
            """wtype, with a lone modifier first so each call's keymap differs from the last (tests/niri_wifi_hwsim_smoke.py)."""
            subprocess.run(["wtype", "-k", next(primer), *args], check=True, timeout=10)
            time.sleep(0.15)

        def row(name):
            v = view() or {}
            return next((d for d in v.get("paired", []) + v.get("nearby", []) if d["name"] == name), None)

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
            # The kernel powers a vhci controller on at registration and bluetoothd leaves it so. The test powers it off
            # first, and the row must follow that outside change.
            if powered():
                subprocess.run(["bluetoothctl", "power", "off"], stdout=subprocess.DEVNULL, check=True, timeout=20)
                steps.append("BlueZ listed the controller powered on (the kernel does that to a vhci one, whatever AutoEnable says); "
                             "bluetoothctl powered it off, so the row's Off follows an outside change")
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

            devices(ipc, view, target, click, key, row, screenshot, pointer, steps, children, btvirt)
        finally:
            if shell_process:
                shell_process.terminate()
                try:
                    shell_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    shell_process.kill()


def devices(ipc, view, target, click, key, row, screenshot, pointer, steps, children, btvirt):
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Gio, GLib
    import pyatspi

    # The set-up is not what is tested, and btvirt 5.87 is not steady: now and then it dies mid-inquiry (SIGSEGV or
    # SIGBUS, three times in about twenty runs in the guest), or its host controller comes up unpowered. Three tries.
    def setup():
        process = subprocess.Popen(["sudo", "-n", sys.executable, os.path.abspath(__file__), "--btvirt", btvirt],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        children.append(process)
        attempt[0] = process
        if process.stdout.readline().strip() != "ready":
            raise RuntimeError("btvirt did not start")
        wait_for(lambda: len(controllers()) == 2, lambda: f"btvirt's two controllers ({controllers()})")
        adapters = wait_for(lambda: all(bluez(f"/org/bluez/{c}", "org.bluez.Adapter1", "Powered") for c in controllers())
                            and controllers(), "BlueZ to list both controllers powered", timeout=30)
        host = wait_for(lambda: (v := view()) and v["adapter"] in adapters and v["status"] == "On" and v["adapter"],
                        lambda: f"the row to say On for one of {adapters} ({view()})", timeout=20)
        peer = next(a for a in adapters if a != host)
        host_address = bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Address")
        peer_address = bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", "Address")
        if {host_address, peer_address} != set(BTVIRT_ADDRESSES):
            raise RuntimeError(f"btvirt's addresses are {host_address} and {peer_address}, not {BTVIRT_ADDRESSES}: the clean-up would miss them")
        host_dev, peer_dev = device_path(host, peer_address), device_path(peer, host_address)
        for name, kind, value in (("Alias", "s", PEER_NAME), ("DiscoverableTimeout", "u", 0), ("Discoverable", "b", True),
                                  ("Pairable", "b", True)):
            set_bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", name, kind, value)
        # The fixture: the peer finds the host and trusts it, so it accepts the host's profile connections with no agent.
        set_bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Discoverable", "b", True)
        # BlueZ's discovery on a dual-mode controller scans LE first, for about 5 s, then BR/EDR, where the host answers.
        wait_for(lambda: discover(peer, 12) or bluez(peer_dev, "org.bluez.Device1", "Address"), "the peer to find the host",
                 timeout=40, pause=1)
        set_bluez(peer_dev, "org.bluez.Device1", "Trusted", "b", True)
        set_bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Discoverable", "b", False)
        if bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Pairable") is not False:
            raise RuntimeError("The host's adapter is pairable before any pair: is an agent registered? The test would prove nothing")
        time.sleep(2)   # the peer's inquiry has ended: a controller in inquiry does not answer one
        return process, host, peer, host_address, peer_address, host_dev, peer_dev

    attempt = [None]
    for tries in itertools.count(1):
        try:
            process, host, peer, host_address, peer_address, host_dev, peer_dev = setup()
            break
        except (RuntimeError, GLib.Error) as exc:
            crashed = attempt[0] is not None and attempt[0].poll() is not None
            stop_controller(attempt[0])
            wait_for(lambda: not controllers(), "btvirt's controllers to be removed")
            for address in BTVIRT_ADDRESSES:
                subprocess.run(["sudo", "-n", "rm", "-rf", f"/var/lib/bluetooth/{address}"], check=False)
            if tries == 3:
                raise
            steps.append(f"Set-up try {tries} failed ({'btvirt crashed: ' if crashed else ''}{exc}); trying again")
    steps.append(f"btvirt made two controllers: the shell's {host} ({host_address}) and the peer {peer} ({peer_address}, "
                 f"'{PEER_NAME}'); the peer found the host and trusts it; the host's adapter is not pairable (no agent)")

    # The page, and a scan.
    click("quick_row:Bluetooth", "the Bluetooth row")
    page = wait_for(lambda: (v := view()) and v["page"] == "bluetooth" and v["title"] == "Bluetooth" and v,
                    lambda: f"the Bluetooth page ({view()})")
    if page["paired"] or page["nearby"]:
        raise RuntimeError(f"The page lists devices before a scan: {page}")
    screenshot("4-bluetooth-page.png")
    click("quick_button:Scan", "Scan")
    wait_for(lambda: (v := view()) and v["scanning"] and v["discovering"], lambda: f"a scan ({view()})")
    found = wait_for(lambda: row(PEER_NAME), f"{PEER_NAME} under Nearby", timeout=40)
    if found["paired"] or found["value"] != "" or not any(d["name"] == PEER_NAME for d in view()["nearby"]):
        raise RuntimeError(f"{PEER_NAME} is not listed as a nearby device: {view()}")
    steps.append(f"The Bluetooth row opened the page (no devices); Scan started discovery and listed {PEER_NAME} under Nearby")
    screenshot("5-bluetooth-nearby.png")

    # Pair: bonded, trusted, connected; the scan stops for it.
    click(f"quick_row:{PEER_NAME}", f"{PEER_NAME}'s row")
    wait_for(lambda: (v := view()) and v["open"] == PEER_NAME, lambda: f"the row to open ({view()})")
    click("quick_button:Pair", "Pair")
    # The pair leaves a bare link up (BlueZ: Connected) for a moment; the row says Connected only once the connect
    # that follows it has ended, so the row first.
    wait_for(lambda: (r := row(PEER_NAME)) and r["value"].startswith("Connected") and not view()["pending"],
             lambda: f"the row to show Connected ({view()})", timeout=60)
    props = {n: bluez(host_dev, "org.bluez.Device1", n) for n in ("Paired", "Bonded", "Trusted", "Connected", "ServicesResolved")}
    if not all(props.values()):
        raise RuntimeError(f"After Pair BlueZ says {props}: the pair kept no key, or the device is not trusted")
    wait_for(lambda: bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Pairable") is False,
             "the adapter to be not pairable again after the pair")
    connected = wait_for(lambda: (r := row(PEER_NAME)) and r["paired"] and r["value"].startswith("Connected") and (v := view())
                         and not v["scanning"] and not v["pending"] and any(d["name"] == PEER_NAME for d in v["paired"]) and v,
                         lambda: f"the row to show Connected under My devices ({view()})", timeout=20)
    if connected["status"] != f"On · {PEER_NAME}":
        raise RuntimeError(f"The Bluetooth row says {connected['status']!r} with {PEER_NAME} connected")
    steps.append(f"Pair: BlueZ says Paired, Bonded and Trusted, and connected it; the adapter is not pairable again; the scan "
                 f"stopped; the row is under My devices and says {row(PEER_NAME)['value']!r}")
    screenshot("6-bluetooth-connected.png")

    # Audio: WirePlumber makes the peer the default output and input; the rows name it.
    audio = wait_for(lambda: (v := view()) and v["sink"].startswith("bluez_output.") and v["source"].startswith("bluez_input.")
                     and PEER_NAME in v["sound"] and PEER_NAME in v["microphone"] and v,
                     lambda: f"the peer's sink and microphone as the defaults, named in the rows ({view()})", timeout=30)
    steps.append(f"PipeWire made the peer's nodes the defaults ({audio['sink']}, {audio['source']}); Sound says "
                 f"{audio['sound']!r} and Microphone {audio['microphone']!r}")
    if os.environ.get("FLOW_BT_PWDUMP"):
        # For ADR-0023's unit tests: PipeWire's graph with the headset connected, idle and while an app records its
        # microphone (pw-record, saved after 1.5 s), into the folder FLOW_BT_PWDUMP names.
        folder = Path(os.environ["FLOW_BT_PWDUMP"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "headset-idle.json").write_text(subprocess.run(["pw-dump"], capture_output=True, text=True,
                                                                 check=True).stdout)
        recorder = subprocess.Popen(["pw-record", "--target", audio["source"], "/dev/null"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.5)
            (folder / "headset-recording.json").write_text(subprocess.run(["pw-dump"], capture_output=True, text=True,
                                                                          check=True).stdout)
        finally:
            recorder.terminate()
            recorder.wait(5)
    click("quick_button:‹ Quick settings", "Back")
    wait_for(lambda: (v := view()) and v["page"] == "", lambda: f"the main page ({view()})")
    screenshot("7-quick-settings-headset.png")
    click("quick_row:Bluetooth", "the Bluetooth row")
    wait_for(lambda: (v := view()) and v["page"] == "bluetooth", lambda: f"the Bluetooth page ({view()})")

    # The keyboard: open the row, Tab to Disconnect, Return. Focus goes back to the row.
    click(f"quick_row:{PEER_NAME}", f"{PEER_NAME}'s row")
    wait_for(lambda: (v := view()) and v["open"] == PEER_NAME, lambda: f"the row to open ({view()})")
    for _ in range(4):
        if view()["focus"] == f"Disconnect {PEER_NAME}":
            break
        key("-k", "Tab")
    if view()["focus"] != f"Disconnect {PEER_NAME}":
        raise RuntimeError(f"Tab did not reach Disconnect: {view()}")
    key("-k", "Return")
    wait_for(lambda: bluez(host_dev, "org.bluez.Device1", "Connected") is False, f"BlueZ to disconnect {PEER_NAME}")
    gone = wait_for(lambda: (r := row(PEER_NAME)) and r["value"] == "Not connected" and (v := view()) and v,
                    lambda: f"the row to say Not connected ({view()})")
    if not gone["focus"].startswith(PEER_NAME) or gone["open"]:
        raise RuntimeError(f"After Disconnect from the keyboard, focus is not back on the closed row: {gone}")
    steps.append(f"From the keyboard: Tab reached 'Disconnect {PEER_NAME}', Return disconnected it (BlueZ: Connected no), "
                 f"the row says 'Not connected', and focus is back on the row ({gone['focus']!r})")
    screenshot("8-bluetooth-not-connected.png")

    # Connect again, with the pointer.
    click(f"quick_row:{PEER_NAME}", f"{PEER_NAME}'s row")
    click("quick_button:Connect", "Connect")
    wait_for(lambda: bluez(host_dev, "org.bluez.Device1", "Connected") is True, f"BlueZ to connect {PEER_NAME} again", timeout=40)
    wait_for(lambda: (r := row(PEER_NAME)) and r["value"].startswith("Connected"), lambda: f"the row to say Connected ({view()})")
    steps.append("Connect connected it again (BlueZ: Connected yes), with the adapter not pairable: the pair's key was kept")

    # Forget: asked first; BlueZ no longer knows the device.
    click(f"quick_row:{PEER_NAME}", f"{PEER_NAME}'s row")
    click("quick_button:Forget…", "Forget…")
    wait_for(lambda: (v := view()) and v["ask"] == "forget", lambda: f"Forget to ask first ({view()})")
    if bluez(host_dev, "org.bluez.Device1", "Paired") is not True:
        raise RuntimeError("Forget… removed the device before it was confirmed")
    click("quick_button:Forget", "Forget")
    wait_for(lambda: bluez(host_dev, "org.bluez.Device1", "Address") is None, "BlueZ to forget the device")
    wait_for(lambda: (v := view()) and not v["paired"] and not row(PEER_NAME), lambda: f"the row to go ({view()})")
    steps.append("Forget… asked first; Forget removed the device from BlueZ and its row went")

    # A pair that fails (the peer is off), then one cancelled. BlueZ forgets a device it never paired when a pair ends,
    # so each starts from a scan that finds the peer with it on, and turns it off after.
    def peer_found_then_off():
        set_bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", "Powered", "b", True)
        set_bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", "Discoverable", "b", True)
        click("quick_button:Scan", "Scan")
        wait_for(lambda: row(PEER_NAME), f"{PEER_NAME} under Nearby again", timeout=40)
        click("quick_button:Stop", "Stop")
        wait_for(lambda: (v := view()) and not v["scanning"], lambda: f"the scan to stop ({view()})")
        set_bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", "Powered", "b", False)
        click(f"quick_row:{PEER_NAME}", f"{PEER_NAME}'s row")
        wait_for(lambda: (v := view()) and v["open"] == PEER_NAME, lambda: f"the row to open ({view()})")

    def gone():
        return bluez(host_dev, "org.bluez.Device1", "Address") is None

    peer_found_then_off()
    timeout_was = bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "PairableTimeout")
    click("quick_button:Pair", "Pair")
    pair_at = time.monotonic()
    # While it runs the adapter is pairable, with BlueZ's own timeout to close that if the shell dies.
    window = wait_for(lambda: (v := view()) and v["pending"] and bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Pairable")
                      and bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "PairableTimeout"),
                      lambda: f"the adapter pairable, with a timeout, during the pair ({view()})")
    if window != 90:
        raise RuntimeError(f"During the pair the adapter's PairableTimeout is {window}, not 90")
    failed = wait_for(lambda: (v := view()) and v["message"] and v,
                      lambda: f"the failed pair to say so ({view()})", timeout=40)
    wait_for(gone, "BlueZ to remove the device its failed pair never paired", timeout=20, pause=0.1)
    fails_after = time.monotonic() - pair_at   # how long a pair to the turned-off peer takes to fail by itself
    if not failed["message"].startswith(f"Couldn't pair {PEER_NAME}.") or not target("quick_row:Bluetooth settings"):
        raise RuntimeError(f"The page does not say the pair failed, with Bluetooth settings below: {failed}")
    if bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Pairable") is not False:
        raise RuntimeError("The failed pair left the adapter pairable")
    if bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "PairableTimeout") != timeout_was:
        raise RuntimeError(f"The failed pair did not put the adapter's PairableTimeout back to {timeout_was}")
    screenshot("9-bluetooth-pair-failed.png")
    steps.append(f"A pair with the peer off failed: the page says {failed['message']!r} above Bluetooth settings (the row "
                 f"{'stays' if row(PEER_NAME) else 'went: BlueZ removed the device it never paired'}); during it the adapter was "
                 f"pairable with PairableTimeout 90, after it not pairable, with PairableTimeout {timeout_was} again")

    # Cancel: the same pair, cancelled. BlueZ must end it then, well before it would fail by itself; a pair cancelled
    # only on the page would still run its course.
    peer_found_then_off()
    click("quick_button:Pair", "Pair")
    pair_at = time.monotonic()
    wait_for(lambda: (v := view()) and v["pending"] and v["pending"]["action"] == "pair", lambda: f"the pair to start ({view()})")
    click(f"quick_row:{PEER_NAME}", f"{PEER_NAME}'s row")
    click("quick_button:Cancel", "Cancel pairing")
    cancel_at = time.monotonic()
    if fails_after - (cancel_at - pair_at) < 3:
        raise RuntimeError(f"A pair fails by itself after {fails_after:.1f} s, and Cancel came {cancel_at - pair_at:.1f} s in: "
                           "too close to tell a cancel from a failure")
    cancelled = wait_for(lambda: (v := view()) and not v["pending"] and v, lambda: f"the pair to be cancelled ({view()})")
    wait_for(gone, f"BlueZ to end the cancelled pair (a pair left to fail takes {fails_after:.1f} s)", timeout=1.5, pause=0.1)
    ended_after = time.monotonic() - cancel_at
    time.sleep(max(0, fails_after - (time.monotonic() - pair_at)) + 1)   # past when it would have failed
    after = view()
    if after["message"] or bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Pairable"):
        raise RuntimeError(f"A cancelled pair left a message or a pairable adapter: {after}")
    steps.append(f"Pair, then Cancel {cancel_at - pair_at:.1f} s in: BlueZ ended it {ended_after:.1f} s later (left alone it "
                 f"fails after {fails_after:.1f} s); nothing pending ({cancelled['pending']}), no message, the adapter not pairable")

    # Bluetooth settings: GNOME's panel, with gnome-settings-daemon's rfkill service, lists a device. Its default adapter
    # is whichever of the two powered controllers BlueZ lists first, which varies; it searches from that one, so both
    # are discoverable, and the panel must list the other.
    set_bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", "Powered", "b", True)
    for adapter in (peer, host):
        set_bluez(f"/org/bluez/{adapter}", "org.bluez.Adapter1", "Discoverable", "b", True)
    names = {bluez(f"/org/bluez/{peer}", "org.bluez.Adapter1", "Alias"), bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Alias")}
    session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def a11y(value=None):
        if value is None:
            return session_bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Get",
                                         GLib.Variant("(ss)", ("org.a11y.Status", "IsEnabled")), None,
                                         Gio.DBusCallFlags.NONE, 5000, None).unpack()[0]
        session_bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                              GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", value))),
                              None, Gio.DBusCallFlags.NONE, 5000, None)

    def niri_windows():
        return json.loads(subprocess.run(["niri", "msg", "-j", "windows"], text=True, stdout=subprocess.PIPE, timeout=10).stdout)

    def find(node, test, depth=0):
        if node is None or depth > 40:
            return None
        if test(node):
            return node
        for i in range(node.childCount):
            hit = find(node.getChildAtIndex(i), test, depth + 1)
            if hit is not None:
                return hit
        return None

    was_enabled = a11y()
    a11y(True)
    # Cold, as at a session's first Bluetooth settings: a gsd-rfkill an earlier run started would hide its start-up race
    # (it owns its name before it exports its object, and a panel that reads in between says No Bluetooth Found).
    for unit in subprocess.run(["systemctl", "--user", "list-units", "--no-legend", "--plain", "dbus-*org.gnome.SettingsDaemon.Rfkill*"],
                               text=True, stdout=subprocess.PIPE, timeout=10).stdout.split():
        if unit.endswith(".service"):
            subprocess.run(["systemctl", "--user", "stop", unit], timeout=20)
    if subprocess.run(["pgrep", "-x", "gsd-rfkill"], stdout=subprocess.DEVNULL).returncode == 0:
        raise RuntimeError("gsd-rfkill is still running, so the panel would not start it")
    before = {w["id"] for w in niri_windows()}
    window = None
    try:
        click("quick_row:Bluetooth settings", "Bluetooth settings")
        wait_for(lambda: not target("quick_row:Bluetooth settings") and (v := view()) and v["page"] == "", "Quick settings to close")
        window = wait_for(lambda: next((w for w in niri_windows() if w["id"] not in before and w.get("app_id") == "org.gnome.Settings"), None),
                          "GNOME's Settings to open", timeout=30)
        pointer.park()

        def panel():
            try:
                desktop = pyatspi.Registry.getDesktop(0)
                app = next((a for a in (desktop.getChildAtIndex(i) for i in range(desktop.childCount))
                            if a is not None and a.get_process_id() == window["pid"]), None)
                if app is None:
                    return None
                app.clear_cache()
                missing = find(app, lambda n: n.name == "No Bluetooth Found" and n.getState().contains(pyatspi.STATE_SHOWING))
                listed = find(app, lambda n: n.name in names and n.getState().contains(pyatspi.STATE_SHOWING))
                return ("missing" if missing else listed.name if listed else None)
            except GLib.Error:
                return None

        try:
            shown = wait_for(panel, f"GNOME's Bluetooth panel to list one of {sorted(names)} or say No Bluetooth Found", timeout=60, pause=1)
        except RuntimeError:
            screenshot("10-gnome-bluetooth-panel.png")   # what it shows instead
            raise
        owner = subprocess.run(["busctl", "--user", "status", "org.gnome.SettingsDaemon.Rfkill"], text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout
        screenshot("10-gnome-bluetooth-panel.png")
        if shown == "missing":
            raise RuntimeError("GNOME's Bluetooth panel says No Bluetooth Found")
        if "gsd-rfkill" not in owner:
            raise RuntimeError(f"gnome-settings-daemon's rfkill service is not what answers: {owner[:200]!r}")
        steps.append(f"Bluetooth settings closed Quick settings and opened GNOME's Bluetooth panel, which lists {shown!r} (the "
                     f"{'peer: its adapter is the host' if shown == PEER_NAME else 'host: its adapter is the peer'}); gsd-rfkill, not "
                     "running before, answers org.gnome.SettingsDaemon.Rfkill")
    finally:
        if window:
            subprocess.run(["niri", "msg", "action", "close-window", "--id", str(window["id"])], timeout=10)
        a11y(was_enabled)
        set_bluez(f"/org/bluez/{host}", "org.bluez.Adapter1", "Discoverable", "b", False)

    # The controllers go: the row says so.
    stop_controller(process)
    wait_for(lambda: not controllers(), "btvirt's controllers to be removed")
    wait_for(lambda: (v := view()) and v["status"] == "No Bluetooth", lambda: f"the row to say No Bluetooth ({view()})", timeout=20)
    steps.append("With btvirt's controllers removed the row says 'No Bluetooth'")


def cleanup():
    for pid in controller_pids():
        subprocess.run(["sudo", "-n", "kill", str(pid)], check=False)
    time.sleep(1)
    for address in BTVIRT_ADDRESSES:
        subprocess.run(["sudo", "-n", "rm", "-rf", f"/var/lib/bluetooth/{address}"], check=False)
    return controllers()


def main():
    if sys.argv[1:] == ["--controller"]:
        controller()
        return
    if sys.argv[1:2] == ["--btvirt"]:
        run_btvirt(sys.argv[2])
        return
    if sys.argv[1:] == ["--cleanup"]:
        left = cleanup()
        print("Controllers left: " + (", ".join(left) or "none"))
        return
    shell = os.environ.get("FLOW_SHELL")
    if not shell:
        raise RuntimeError("Run with FLOW_SHELL set (tests/run_bluetooth_smoke.sh)")
    btvirt = os.environ.get("FLOW_BTVIRT")
    if not btvirt or not os.access(btvirt, os.X_OK):
        raise RuntimeError("Run with FLOW_BTVIRT naming btvirt (tests/run_bluetooth_smoke.sh builds it)")
    tools = [name for name in ("bluetoothctl", "busctl", "flow-pointer", "wtype", "grim", "quickshell", "niri", "sudo") if not shutil.which(name)]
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
        check(shell, shots, steps, children, btvirt)
    except Exception as exc:  # anything, so the clean-up below still runs
        error = exc
        if not isinstance(exc, RuntimeError):  # a fault in the test itself: where
            traceback.print_exc()
    finally:
        for child in children:
            if child.args and ("--controller" in child.args or "--btvirt" in child.args):
                stop_controller(child)
        left = cleanup()
    problems = [f"Clean-up: a controller stays: {left}"] if left else []
    if error or problems:
        passed = "".join(f"\n  passed: {step}" for step in steps)
        raise RuntimeError("\n".join(([f"{type(error).__name__}: {error}"] if error else []) + problems) + passed)
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Bluetooth test failed: {exc}", file=sys.stderr)
        sys.exit(1)
