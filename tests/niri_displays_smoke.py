#!/usr/bin/env python3
r"""Settings' Displays & Docks page and Quick settings' Displays row (spec §10.2, F-019 phase 1), in the test guest.

A development shell runs with ``flow-displays`` first on its PATH: a wrapper around this checkout's reader
(``session/displays.py``, next to the shell.qml in ``FLOW_SHELL``), whose switch (``FLOW_DISPLAYLINK``) and test-only
arguments the test sets in files the wrapper reads. Checks (``--only NAME`` runs one, after ``row``):

- ``row``: Quick settings' Displays row says "N display(s)", N being Niri's enabled outputs, and a click on it (the
  pointer, through Niri) closes Quick settings and opens Desk with Settings at Displays & Docks.
- ``page``: the page lists each enabled output by its Flow name (Main, External N, from the controller's displays) with
  make and model, and connector, mode, refresh, scale and backend; the DisplayLink facts are the guest's own: EVDI
  loaded with its version, no EVDI cards, the service "Starts when a dock is plugged in", no docks; no problem and no fix.
- ``evdi``: an EVDI device added through ``/sys/devices/evdi/add`` (as root, with ``sudo -n``) gives a new DRM card
  whose driver is evdi; with no refresh asked for, the page shows "EVDI cards: cardN" (the shell's udevadm monitor saw
  the card arrive), and the reader lists its connector with backend displaylink. The device is removed in a
  ``finally`` (``remove_all``), and the page shows "None" again. If EVDI was not loaded, the test loads it and unloads
  it afterwards; it refuses to start when EVDI already has a device (someone else's).
- ``dock-off``: a DisplayLink dock with the switch off, which the guest cannot have: the reader's test-only
  ``--test-usb-root`` gives it a fake USB tree with one device of vendor 17e9, and ``--test-no-service`` hides the
  guest's dlm.service. After Refresh (the pointer, on the page's button): the page says the driver is off and gives the
  fix, the nix-prefetch-url command among it; the row says "DisplayLink dock not working" in the warning colour; exactly
  one "DisplayLink dock not working" notification (banner and inbox). A second Refresh sends none. The same dock
  plugged in again (a new device number) sends one more. Unplugged, both are taken back and the row counts displays again.
- ``service``: the same fake dock with the guest's real dlm.service (installed, not running, as udev leaves it with no
  real dock): the page says the service is not running and gives ``sudo systemctl restart dlm``.

Not checked: a real dock (none in the guest; docs/IMPLEMENTATION_STATUS.md, *Displays & Docks*, has the hardware test),
an EVDI connector with a display (DisplayLinkManager connects one; nothing here does), Niri showing an output on an EVDI
card, the "EVDI not loaded" problem (the guest loads it at boot; unit tests cover it), and the installed wrapper's switch
(``checks.aarch64-linux.displaylink`` covers it).

Run it with ``tests/run_displays_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``). ``FLOW_DISPLAYS_SHOTS`` may name a directory for screenshots
(``FLOW_DISPLAYS_LIGHT=1`` runs in the light appearance); ``FLOW_SHELL`` names the shell.qml.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).parent))
from pointer import Pointer  # noqa: E402

WARNING = "DisplayLink dock not working"
CHECKS = ["row", "page", "evdi", "dock-off", "service"]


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


def sudo_write(path, text):
    subprocess.run(["sudo", "-n", "sh", "-c", f"printf '%s' '{text}' > {path}"], check=True, timeout=20)


def evdi_cards():
    found = set()
    for card in Path("/sys/class/drm").glob("card[0-9]*"):
        if "-" in card.name:
            continue
        try:
            if os.path.basename(os.readlink(card / "device" / "driver")) == "evdi":
                found.add(card.name)
        except OSError:
            pass
    return found


def fake_dock(root, devnum):
    """A USB device tree with one DisplayLink device, bus 9, the given device number."""
    shutil.rmtree(root, ignore_errors=True)
    device = root / "9-9"
    device.mkdir(parents=True)
    for name, value in {"idVendor": "17e9", "idProduct": "6006", "product": "Flow test dock", "manufacturer": "DisplayLink",
                        "busnum": "9", "devnum": str(devnum), "speed": "5000"}.items():
        (device / name).write_text(value + "\n")


def check(shell, shots, steps, children, only):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    session = Path(shell).resolve().parent
    with tempfile.TemporaryDirectory(prefix="flow-dd-shell-") as tmp:
        tmp = Path(tmp)
        runtime = tmp / "runtime"
        runtime.mkdir(mode=0o700)
        (tmp / "config").mkdir()
        (tmp / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        if os.environ.get("FLOW_DISPLAYS_LIGHT"):
            (tmp / "config" / "floe-appearance.ini").write_text("[General]\nlightMode=true\n")
        # The reader as the shell runs it: flow-displays on PATH. switch and args are files, so a phase changes them for
        # the next run without restarting the shell. args holds the reader's test-only options.
        (tmp / "bin").mkdir()
        (tmp / "switch").write_text("0")
        (tmp / "args").write_text("")
        wrapper = tmp / "bin" / "flow-displays"
        wrapper.write_text("#!/bin/sh\n"
                           f'export FLOW_DISPLAYLINK="$(cat {tmp}/switch)" PYTHONPATH={session}\n'
                           f'exec python3 -S -P -m displays $(cat {tmp}/args) "$@"\n')
        wrapper.chmod(0o755)
        usb = tmp / "usb"

        env = dict(os.environ, XDG_STATE_HOME=str(tmp), XDG_CONFIG_HOME=str(tmp / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"),
                   PATH=f"{tmp / 'bin'}:{os.environ['PATH']}")

        def ipc(*call_):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call_], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            try:
                return json.loads(ipc("displays_view") or "null")
            except ValueError:
                return None

        def target(name):
            def read():
                try:
                    return json.loads(ipc("pointer_target", name) or "null")
                except ValueError:
                    return None
            return read

        def inbox():
            try:
                return json.loads(ipc("inbox") or "null") or []
            except ValueError:
                return []

        def warnings():
            return [summary for summary in inbox() if summary == WARNING]

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def facts():
            v = view()
            return dict(f.split(": ", 1) for f in v["page"]["facts"]) if v else {}

        def page_says(test, label, timeout=15):
            return wait_for(lambda: (v := view()) and v["page"]["shown"] and test(v) and v,
                            lambda: f"the page to show {label} ({view()})", timeout=timeout)

        def niri_outputs():
            out = subprocess.run(["niri", "msg", "-j", "outputs"], text=True, stdout=subprocess.PIPE, check=True, timeout=10).stdout
            return json.loads(out)

        enabled = [name for name, o in niri_outputs().items() if o.get("logical")]
        count = f"{len(enabled)} display" + ("" if len(enabled) == 1 else "s")
        shell_process = None
        pointer = Pointer(env=env)
        try:
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=open(tmp / "shell.log", "w"), stderr=subprocess.STDOUT)
            children.append(shell_process)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            wait_for(lambda: (v := view()) and v["status"] and v["monitor"] and v, lambda: f"the first read and the monitor ({view()})")

            # row: the count, and a click opens the page.
            ipc("quick_open")
            got = wait_for(lambda: (v := view()) and v["row"]["visible"] and v["row"]["value"] == count and v,
                           lambda: f"the Displays row to say {count!r} ({view()})")
            if got["row"]["warning"]:
                raise RuntimeError(f"row: the Displays row is in the warning colour with nothing wrong: {got['row']}")
            screenshot("1-quick-settings-displays-row.png")
            pointer.click(pointer.hover(target("quick_row:Displays"), "the Displays row"))
            got = page_says(lambda v: not v["row"]["visible"], "after a click on the Displays row")
            steps.append(f"row: Quick settings' Displays row says {count!r} (Niri's enabled outputs: {enabled}); a click on it "
                         "closes Quick settings and opens Desk at Settings, Displays & Docks")

            # page: the displays and the guest's DisplayLink facts.
            if only in (None, "page"):
                rows = got["page"]["displays"]
                main = [r for r in rows if r.startswith("Main  ·  ")]
                if len(main) != 1 or not all(o in " ".join(rows) for o in enabled):
                    raise RuntimeError(f"page: the displays listed are {rows}, not Main and {enabled}")
                status = got["status"]
                for o in status["outputs"]:
                    if o["enabled"]:
                        mode = f"{o['mode']['width']} × {o['mode']['height']}"
                        line = next((r for r in rows if f", {o['name']}  ·  {mode}" in r), None)
                        backend = {"native": "Built-in graphics", "virtual": "Virtual", "displaylink": "DisplayLink"}[o["backend"]]
                        if not line or f"scale {o['scale']:g}" not in line or backend not in line:
                            raise RuntimeError(f"page: no row for {o['name']} with {mode}, scale {o['scale']:g} and {backend}: {rows}")
                f = facts()
                evdi_version = Path("/sys/devices/evdi/version").read_text().strip() if Path("/sys/devices/evdi/version").exists() else ""
                want = {"EVDI kernel module": f"EVDI loaded · {evdi_version}" if evdi_version else "Not loaded",
                        "EVDI cards": "None", "Docks": "None detected", "Flow's DisplayLink switch": "Off"}
                if any(f.get(k) != v for k, v in want.items()):
                    raise RuntimeError(f"page: the DisplayLink facts are {f}, not {want}")
                if got["page"]["problem"] or got["page"]["fix"]:
                    raise RuntimeError(f"page: a problem with nothing wrong: {got['page']}")
                steps.append(f"page: lists {rows}; DisplayLink facts {f}; no problem, no fix")
                screenshot("2-displays-docks-page.png")

            # evdi: a real EVDI device, seen through udev with no refresh asked for.
            if only in (None, "evdi"):
                loaded_here = False
                added = False
                if not Path("/sys/module/evdi").is_dir():
                    subprocess.run(["sudo", "-n", "modprobe", "-d", "/run/current-system/kernel-modules", "evdi"], check=True, timeout=30)
                    loaded_here = True
                try:
                    if Path("/sys/devices/evdi/count").read_text().strip() != "0":
                        raise RuntimeError("evdi: EVDI already has a device; not touching someone else's")
                    before = evdi_cards()
                    sudo_write("/sys/devices/evdi/add", "1")
                    added = True
                    card = wait_for(lambda: (evdi_cards() - before) or None, "a new EVDI card in sysfs")
                    card = sorted(card)[0]
                    got = page_says(lambda v: facts().get("EVDI cards") == card, f"EVDI cards: {card}", timeout=20)
                    connectors = [c for c in got["status"]["connectors"] if c["card"] == card]
                    if not connectors or any(c["driver"] != "evdi" or c["backend"] != "displaylink" for c in connectors):
                        raise RuntimeError(f"evdi: the reader's connectors of {card}: {connectors}")
                    if got["row"]["value"] != count and not got["status"]["displaylink"]["in_use"]:
                        raise RuntimeError(f"evdi: the row's count changed with no display on the card: {got['row']}")
                    niri_alive = subprocess.run(["niri", "msg", "version"], stdout=subprocess.DEVNULL, timeout=10).returncode == 0
                    if not niri_alive:
                        raise RuntimeError("evdi: Niri stopped answering after the EVDI card arrived")
                    steps.append(f"evdi: an EVDI device added through /sys/devices/evdi/add is {card}; with no refresh asked for "
                                 f"(udevadm monitor), the page shows 'EVDI cards: {card}' and the reader lists "
                                 f"{[c['connector'] + ' ' + str(c['connected']) for c in connectors]} with backend displaylink; "
                                 f"Niri still answers{'; EVDI was loaded by the test' if loaded_here else ''}")
                    screenshot("3-displays-docks-evdi-card.png")
                finally:
                    if added:
                        sudo_write("/sys/devices/evdi/remove_all", "1")
                    if loaded_here:
                        subprocess.run(["sudo", "-n", "modprobe", "-r", "evdi"], timeout=30)
                page_says(lambda v: facts().get("EVDI cards") == "None", "EVDI cards: None after the device is removed", timeout=20)
                steps.append("evdi: the device removed (remove_all), the page shows 'EVDI cards: None' again")

            # dock-off: a fake dock with the switch off and no service.
            if only in (None, "dock-off"):
                fake_dock(usb, 11)
                (tmp / "args").write_text(f"--test-usb-root {usb} --test-no-service")
                ipc("displays_open")
                pointer.click(pointer.hover(target("displays_refresh"), "the page's Refresh button"))
                got = page_says(lambda v: v["page"]["problem"] != "", "a problem with the fake dock")
                if got["page"]["problem"] != "A DisplayLink dock is plugged in, but DisplayLink's driver is off.":
                    raise RuntimeError(f"dock-off: the problem says {got['page']['problem']!r}")
                fix = "\n".join(got["page"]["fix"])
                for needed in ("services.flow.displaylink.enable = true;", "nix-prefetch-url file://$PWD/displaylink-630.zip",
                               "https://www.synaptics.com/products/displaylink-usb-graphics-software-ubuntu-63"):
                    if needed not in fix:
                        raise RuntimeError(f"dock-off: the fix lacks {needed!r}: {got['page']['fix']}")
                if facts().get("Docks") != "Flow test dock (USB 3 · 5 Gbit/s)":
                    raise RuntimeError(f"dock-off: Docks says {facts().get('Docks')!r}")
                ipc("displays_open")
                time.sleep(0.5)
                screenshot("4-displays-docks-driver-off.png")
                wait_for(lambda: warnings() == [WARNING], lambda: f"exactly one warning ({inbox()})")
                steps.append("dock-off: with a fake dock (test-only USB tree, no service) and the switch off, Refresh (pointer) "
                             "makes the page say the driver is off, with the configuration lines, the download page and "
                             "nix-prefetch-url; Docks says 'Flow test dock (USB 3 · 5 Gbit/s)'; exactly one warning in the inbox")
                ipc("quick_open")
                got = wait_for(lambda: (v := view()) and v["row"]["visible"] and v["row"]["value"] == WARNING and v,
                               lambda: f"the row to say {WARNING!r} ({view()})")
                if not got["row"]["warning"]:
                    raise RuntimeError(f"dock-off: the row is not in the warning colour: {got['row']}")
                screenshot("5-quick-settings-dock-not-working.png")
                ipc("displays_refresh")
                time.sleep(2.5)
                if warnings() != [WARNING]:
                    raise RuntimeError(f"dock-off: a second read warned again: {inbox()}")
                steps.append(f"dock-off: the row says {WARNING!r} in the warning colour; another read sends no second warning")
                fake_dock(usb, 12)
                ipc("displays_refresh")
                wait_for(lambda: warnings() == [WARNING, WARNING], lambda: f"a second warning for the second plug-in ({inbox()})")
                steps.append("dock-off: the dock plugged in again (device number 11, then 12) warns once more")
                shutil.rmtree(usb)
                ipc("displays_refresh")
                wait_for(lambda: not warnings() and (v := view()) and v["row"]["value"] == count and not v["row"]["warning"],
                         lambda: f"the warnings taken back and the row at {count!r} ({inbox()}, {view()})")
                steps.append(f"dock-off: unplugged, both warnings are taken back and the row says {count!r}")
                ipc("quick")

            # service: the fake dock and the guest's real, stopped dlm.service.
            if only in (None, "service"):
                fake_dock(usb, 13)
                (tmp / "args").write_text(f"--test-usb-root {usb}")
                (tmp / "switch").write_text("1")
                ipc("displays_open")
                ipc("displays_refresh")  # the page may be open already, and opening it again reads nothing
                got = page_says(lambda v: v["page"]["problem"] != "", "a problem with the fake dock and the real service")
                if got["status"]["displaylink"]["service"]["installed"] is not True or got["status"]["displaylink"]["service"]["active"]:
                    raise RuntimeError(f"service: the guest's dlm.service is not installed-and-stopped: {got['status']['displaylink']['service']}")
                if got["page"]["problem"] != "A DisplayLink dock is plugged in, but DisplayLink's service is not running." \
                        or "sudo systemctl restart dlm\njournalctl -u dlm -b" not in got["page"]["fix"]:
                    raise RuntimeError(f"service: the page says {got['page']['problem']!r} / {got['page']['fix']}")
                if facts().get("Service") != "Not running":
                    raise RuntimeError(f"service: Service says {facts().get('Service')!r}")
                steps.append("service: the fake dock with the guest's real dlm.service (installed, stopped) and the switch on: "
                             "the page says the service is not running and gives 'sudo systemctl restart dlm'")
                ipc("displays_open")
                time.sleep(0.5)
                screenshot("6-displays-docks-service-stopped.png")
                shutil.rmtree(usb)
        finally:
            stop(shell_process)
            log = (tmp / "shell.log").read_text(errors="replace") if (tmp / "shell.log").exists() else ""
            errors = [line for line in log.splitlines() if "displays" in line.lower() and ("error" in line.lower() or "warn" in line.lower())
                      and "udevadm monitor exited" not in line]
            if errors:
                steps.append("shell log lines about displays: " + " | ".join(errors[:5]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=CHECKS)
    args = parser.parse_args()
    shell = os.environ.get("FLOW_SHELL") or str(Path(__file__).parents[1] / "session" / "shell.qml")
    tools = [name for name in ("quickshell", "niri", "grim", "flow-pointer", "sudo") if not shutil.which(name)]
    if tools:
        raise SystemExit(f"missing: {', '.join(tools)}")
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode == 0:
        raise SystemExit("stop the installed shell first: systemctl --user stop flow-shell")
    shots = Path(os.environ["FLOW_DISPLAYS_SHOTS"]) if os.environ.get("FLOW_DISPLAYS_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    steps, children = [], []
    try:
        check(shell, shots, steps, children, args.only)
    except Exception as exc:
        for step in steps:
            print("ok   " + step)
        print(f"FAIL {exc}")
        return 1
    finally:
        for child in children:
            stop(child)
    for step in steps:
        print("ok   " + step)
    print("PASS" + (f" (only {args.only})" if args.only else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
