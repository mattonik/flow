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
  ``finally`` (``remove_all``), and the page shows "None" again. If EVDI was not loaded, the test loads it and tries
  to unload it afterwards, which fails while Niri runs: Niri 26.04 keeps every removed card open. It refuses to start
  when EVDI already has a device (someone else's).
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
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).parent))
from pointer import Pointer  # noqa: E402

WARNING = "DisplayLink dock not working"
CHECKS = ["row", "reads", "page", "evdi", "dock-off", "service"]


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


def expected_backend(output):
    """The backend label for a connector's card, from its driver in sysfs: the guest's drivers only."""
    for connector in Path("/sys/class/drm").glob(f"card*-{output}"):
        card = connector.name.split("-", 1)[0]
        driver = os.path.basename(os.readlink(Path("/sys/class/drm") / card / "device" / "driver"))
        return {"virtio-pci": "Virtual", "evdi": "DisplayLink", "simple-framebuffer": "Built-in graphics"}.get(driver, f"<driver {driver}>")
    return f"<no connector {output}>"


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
                            lambda: f"the page to show {label() if callable(label) else label} ({view()})", timeout=timeout)

        def niri_outputs():
            out = subprocess.run(["niri", "msg", "-j", "outputs"], text=True, stdout=subprocess.PIPE, check=True, timeout=10).stdout
            return json.loads(out)

        enabled = [name for name, o in niri_outputs().items() if o.get("logical")]
        count = f"{len(enabled)} display" + ("" if len(enabled) == 1 else "s")
        shell_process = None
        pointer = Pointer(env=env)
        try:
            def start_shell():
                process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                           stdout=open(tmp / "shell.log", "a"), stderr=subprocess.STDOUT)
                children.append(process)
                wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
                wait_for(lambda: (v := view()) and v["status"] and v["monitor"] and v, lambda: f"the first read and the monitor ({view()})")
                return process

            shell_process = start_shell()

            # row: the count, and a click opens the page.
            ipc("quick_open")
            got = wait_for(lambda: (v := view()) and v["row"]["visible"] and v["row"]["value"] == count and v,
                           lambda: f"the Displays row to say {count!r} ({view()})")
            if got["row"]["warning"]:
                raise RuntimeError(f"row: the Displays row is in the warning colour with nothing wrong: {got['row']}")
            time.sleep(0.6)  # the panel fades in over 220 ms
            screenshot("1-quick-settings-displays-row.png")
            pointer.click(pointer.hover(target("quick_row:Displays"), "the Displays row"))
            got = page_says(lambda v: not v["row"]["visible"] and v["page"]["in_view"],
                            "on screen after a click on the Displays row (Desk was closed)")
            steps.append(f"row: Quick settings' Displays row says {count!r} (Niri's enabled outputs: {enabled}); a click on it "
                         "closes Quick settings and opens Desk with Displays & Docks' heading on screen")

            # reads: Niri's scale changes with no udev event; opening Quick settings, then the page, each reads again.
            if only in (None, "reads"):
                name = enabled[0]
                before = niri_outputs()[name]["logical"]["scale"]
                other = 1.5 if before != 1.5 else 1.25

                def reader_scale(v):
                    return next((o["scale"] for o in v["status"]["outputs"] if o["name"] == name), None) if v and v["status"] else None
                ipc("toggle")
                wait_for(lambda: ipc("desk_state") == "closed", "Desk to close")
                try:
                    subprocess.run(["niri", "msg", "output", name, "scale", f"{other:g}"], check=True, timeout=10)
                    time.sleep(2)  # a read now would only come from a udev event, and there is none
                    if reader_scale(view()) == other:
                        raise RuntimeError(f"reads: the shell read the new scale with nothing opened ({view()['status']['outputs']})")
                    ipc("quick_open")
                    wait_for(lambda: reader_scale(view()) == other, lambda: f"reads: Quick settings opening to read scale {other:g} ({reader_scale(view())})")
                    ipc("quick")
                finally:
                    subprocess.run(["niri", "msg", "output", name, "scale", f"{before:g}"], check=True, timeout=10)
                time.sleep(2)
                ipc("displays_open")
                page_says(lambda v: reader_scale(v) == before and v["page"]["in_view"],
                          lambda: f"reads: the page opening to read scale {before:g} ({reader_scale(view())})")
                steps.append(f"reads: with {name}'s scale set to {other:g} through Niri (no udev event) the shell read nothing; "
                             f"opening Quick settings read {other:g}; set back to {before:g}, opening the page from a closed Desk "
                             "read it, with the section on screen")

            # page: the displays and the guest's DisplayLink facts.
            if only in (None, "page"):
                rows = got["page"]["displays"]
                main = [r for r in rows if r.startswith("Main  ·  ")]
                if len(main) != 1 or not all(o in " ".join(rows) for o in enabled):
                    raise RuntimeError(f"page: the displays listed are {rows}, not Main and {enabled}")
                # What each row must say, from Niri and sysfs directly, not from the reader the page shows.
                for name, o in niri_outputs().items():
                    if not o.get("logical"):
                        continue
                    m = o["modes"][o["current_mode"]]
                    mode, scale = f"{m['width']} × {m['height']}", o["logical"]["scale"]
                    backend = expected_backend(name)
                    line = next((r for r in rows if f", {name}  ·  {mode}" in r), None)
                    # Whole fields: "Virtual" is also in "Virtual-1", and "scale 1" in "scale 1.5".
                    if not line or f"  ·  scale {scale:g}  ·  " not in line or not line.endswith(f"  ·  {backend}"):
                        raise RuntimeError(f"page: no row for {name} with {mode}, scale {scale:g} and {backend}: {rows}")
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
                wait_for(lambda: warnings(), lambda: f"a warning ({inbox()})")
                time.sleep(2.5)  # a second one would take a moment to cross the bus
                if warnings() != [WARNING]:
                    raise RuntimeError(f"dock-off: warned more than once for one plug-in: {inbox()}")
                steps.append("dock-off: with a fake dock (test-only USB tree, no service) and the switch off, Refresh (pointer) "
                             "makes the page say the driver is off, with the configuration lines, the download page and "
                             "nix-prefetch-url; Docks says 'Flow test dock (USB 3 · 5 Gbit/s)'; exactly one warning in the inbox")
                if ipc("desk_state") == "open":
                    ipc("toggle")  # the row's shot over the empty workspace, not over Desk
                ipc("quick_open")
                got = wait_for(lambda: (v := view()) and v["row"]["visible"] and v["row"]["value"] == WARNING and v,
                               lambda: f"the row to say {WARNING!r} ({view()})")
                if not got["row"]["warning"]:
                    raise RuntimeError(f"dock-off: the row is not in the warning colour: {got['row']}")
                time.sleep(0.6)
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
                # A shell restart keeps what it warned about (the runtime directory), so the same plug-in is not warned again.
                fake_dock(usb, 13)
                ipc("displays_refresh")
                wait_for(lambda: warnings() == [WARNING], lambda: f"a warning for plug-in 9:13 ({inbox()})")
                stop(shell_process)
                shell_process = start_shell()
                time.sleep(2.5)
                if warnings():
                    raise RuntimeError(f"dock-off: the restarted shell warned again for the same plug-in: {inbox()}")
                if view()["warned"] != ["9:13"]:
                    raise RuntimeError(f"dock-off: the restarted shell's guard is {view()['warned']}, not ['9:13']")
                steps.append("dock-off: plugged in again (9:13) and warned; a restarted shell (same runtime directory) does not warn again")
                shutil.rmtree(usb)
                ipc("displays_refresh")
                wait_for(lambda: (v := view()) and v["warned"] == [], lambda: f"the guard to forget the unplugged dock ({view()['warned']})")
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
    # timeout(1) and kill send SIGTERM: end through SystemExit, so the finally blocks run (the EVDI device's removal).
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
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
