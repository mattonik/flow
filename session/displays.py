#!/usr/bin/env python3
"""Displays & Docks status, for Settings' page of that name and Quick settings' Displays row (spec §10.2, F-019).

One run prints one JSON object and exits. The shell runs it when Quick settings or the page opens, on the page's Refresh,
and after a USB or DRM device comes or goes (``udevadm monitor``); never on a timer
(docs/engineering/ADR-0016-displays-status-reader.md). It changes nothing.

``connectors``: each DRM connector in sysfs (``/sys/class/drm/cardN-NAME``): its card, whether a display is connected,
the kernel driver behind the card (``cardN/device/driver``) and the backend that driver means: ``displaylink`` (EVDI,
the virtual card DisplayLink's userspace driver fills), ``virtual`` (a virtual machine's GPU) or ``native`` (the
machine's own graphics, firmware framebuffers included); ``unknown`` when the card has no driver link.

``outputs``: Niri's outputs (``niri msg -j outputs``): name, make, model, current mode, scale and whether Niri shows
anything on it, with the connector each one is. Niri names an output by its connector without the card; two cards with
a connector of the same name (two EVDI cards each have a DVI-I-1) make the card ambiguous (``card`` null), and the
backend is then the one all those cards share, or ``unknown``.

``displaylink``:
- ``switch``: Flow's ``services.flow.displaylink.enable``, as the module's wrapper passes it (``FLOW_DISPLAYLINK`` 1 or
  0); null when nothing passed it (a checkout run by hand).
- ``evdi``: whether the module is loaded, its version (``/sys/devices/evdi/version``; ``/sys/module/evdi/version`` on
  versions that put it there) and how many EVDI devices it has.
- ``service``: whether NixOS's ``dlm.service`` (DisplayLinkManager) is installed and active. udev starts it when a dock
  arrives, so a stopped service without a dock is normal.
- ``docks``: USB devices of DisplayLink's vendor (17e9) with their product names and USB speed; ``plug`` (bus and device
  number) is new each time a dock is plugged in, so the shell warns once per plug-in.
- ``problem``: what stops a dock from working, or "": ``driver-off`` (a dock, no driver installed), ``evdi-missing``
  (the driver is on but EVDI is not loaded: the switch has not been booted into yet) or ``service-stopped`` (a dock,
  the driver installed, the service not running).
- ``in_use``: an output Niri shows something on is on an EVDI card.

Test-only options (no caller in the session passes them): ``--test-usb-root DIR`` reads USB devices from DIR instead of
sysfs, which is how a guest without a dock gets one; ``--test-no-service`` reports dlm.service as not installed.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

DISPLAYLINK_VENDOR = "17e9"
SERVICE = "dlm.service"
# Drivers of virtual machines' GPUs. virtio-gpu's card hangs off its PCI function, whose driver is virtio-pci.
VIRTUAL_DRIVERS = {"virtio-pci", "virtio_gpu", "virtio-gpu", "virtio-mmio", "bochs-drm", "bochs", "qxl", "vmwgfx",
                   "cirrus", "cirrus-qemu", "vkms", "hyperv_drm", "vboxvideo"}
CONNECTOR = re.compile(r"^(card\d+)-(.+)$")


def _read(path):
    """A sysfs file's text, stripped, or None when it is missing or unreadable."""
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return None


def _int(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def backend_of(driver):
    if not driver:
        return "unknown"
    if driver == "evdi":
        return "displaylink"
    return "virtual" if driver in VIRTUAL_DRIVERS else "native"


def card_driver(drm, card):
    try:
        return os.path.basename(os.readlink(drm / card / "device" / "driver")) or None
    except OSError:
        return None


def connectors(sysfs):
    drm = Path(sysfs) / "class" / "drm"
    try:
        names = sorted(entry.name for entry in drm.iterdir())
    except OSError:
        return []
    drivers, result = {}, []
    for name in names:
        match = CONNECTOR.match(name)
        if not match:
            continue
        card, connector = match.groups()
        if card not in drivers:
            drivers[card] = card_driver(drm, card)
        status = _read(drm / name / "status")
        result.append({"card": card, "connector": connector, "connected": status == "connected" if status in ("connected", "disconnected") else None,
                       "driver": drivers[card], "backend": backend_of(drivers[card])})
    return result


def _mode(output):
    modes, current = output.get("modes"), output.get("current_mode")
    if not isinstance(modes, list) or not isinstance(current, int) or not 0 <= current < len(modes):
        return None
    mode = modes[current]
    if not isinstance(mode, dict) or not isinstance(mode.get("width"), int) or not isinstance(mode.get("height"), int):
        return None
    refresh = mode.get("refresh_rate")
    return {"width": mode["width"], "height": mode["height"],
            "refresh": round(refresh / 1000, 2) if isinstance(refresh, (int, float)) and refresh > 0 else None}


def outputs(niri_json, drm_connectors):
    """Niri's outputs, each with its connector's card and backend. ``niri_json`` is ``niri msg -j outputs``'s object."""
    result = []
    for name, output in sorted(niri_json.items()):
        if not isinstance(output, dict):
            continue
        same = [c for c in drm_connectors if c["connector"] == name]
        if len(same) > 1:
            same = [c for c in same if c["connected"]] or same
        backends = {c["backend"] for c in same}
        logical = output.get("logical") if isinstance(output.get("logical"), dict) else None
        scale = logical.get("scale") if logical else None
        result.append({"name": name, "make": output.get("make") if isinstance(output.get("make"), str) else "",
                       "model": output.get("model") if isinstance(output.get("model"), str) else "",
                       "mode": _mode(output), "scale": scale if isinstance(scale, (int, float)) else None,
                       "enabled": logical is not None,
                       "card": same[0]["card"] if len(same) == 1 else None,
                       "backend": backends.pop() if len(backends) == 1 else "unknown"})
    return result


def usb_speed(mbps):
    """USB's own name for a link speed in Mbit/s (sysfs ``speed``)."""
    return {"1.5": "USB 1", "12": "USB 1", "480": "USB 2", "5000": "USB 3 · 5 Gbit/s", "10000": "USB 3 · 10 Gbit/s",
            "20000": "USB 3 · 20 Gbit/s"}.get(mbps or "", "")


def docks(usb_root):
    """DisplayLink devices under ``usb_root`` (``/sys/bus/usb/devices``): devices only, not their interfaces (``1-2:1.0``)."""
    try:
        entries = sorted(Path(usb_root).iterdir())
    except OSError:
        return []
    found = []
    for entry in entries:
        if ":" in entry.name or (_read(entry / "idVendor") or "").lower() != DISPLAYLINK_VENDOR:
            continue
        busnum, devnum = _int(_read(entry / "busnum")), _int(_read(entry / "devnum"))
        found.append({"path": entry.name, "product_id": (_read(entry / "idProduct") or "").lower(),
                      "product": _read(entry / "product") or "", "manufacturer": _read(entry / "manufacturer") or "",
                      "speed": usb_speed(_read(entry / "speed")),
                      "plug": f"{busnum}:{devnum}" if busnum is not None and devnum is not None else entry.name})
    return found


def evdi(sysfs):
    sysfs = Path(sysfs)
    loaded = (sysfs / "module" / "evdi").is_dir()
    version = _read(sysfs / "devices" / "evdi" / "version") or _read(sysfs / "module" / "evdi" / "version") or ""
    return {"loaded": loaded, "version": version if loaded else "",
            "devices": _int(_read(sysfs / "devices" / "evdi" / "count")) if loaded else None}


def service(run):
    code, out = run(["systemctl", "show", SERVICE, "-p", "LoadState", "-p", "ActiveState"])
    props = dict(line.split("=", 1) for line in (out or "").splitlines() if "=" in line) if code == 0 else {}
    return {"installed": props.get("LoadState") == "loaded", "active": props.get("ActiveState") == "active",
            "state": props.get("ActiveState", "") if props.get("LoadState") == "loaded" else "",
            "known": code == 0}


def diagnose(switch, evdi_state, service_state, dock_list):
    installed = service_state["installed"] or switch is True
    # systemctl that did not answer says nothing about the driver: no advice to install it.
    if dock_list and not installed and service_state["known"]:
        return "driver-off"
    if installed and not evdi_state["loaded"]:
        return "evdi-missing"
    if dock_list and service_state["installed"] and not service_state["active"]:
        return "service-stopped"
    return ""


def switch_from(env):
    value = env.get("FLOW_DISPLAYLINK")
    return None if value is None else value == "1"


def status(sysfs="/sys", run=None, env=None, usb_root=None, no_service=False):
    run = run or run_command
    env = os.environ if env is None else env
    drm = connectors(sysfs)
    code, out = run(["niri", "msg", "-j", "outputs"])
    niri_error = ""
    try:
        niri_json = json.loads(out) if code == 0 else None
        if not isinstance(niri_json, dict):
            raise ValueError
    except ValueError:
        niri_json, niri_error = {}, "Niri did not list its outputs"
    shown = outputs(niri_json, drm)
    evdi_state = evdi(sysfs)
    service_state = {"installed": False, "active": False, "state": "", "known": True} if no_service else service(run)
    dock_list = docks(usb_root if usb_root is not None else Path(sysfs) / "bus" / "usb" / "devices")
    switch = switch_from(env)
    return {"version": 1, "connectors": drm, "outputs": shown, "niri_error": niri_error,
            "displaylink": {"switch": switch, "evdi": evdi_state, "service": service_state, "docks": dock_list,
                            "cards": sorted({c["card"] for c in drm if c["backend"] == "displaylink"}),
                            "problem": diagnose(switch, evdi_state, service_state, dock_list),
                            "in_use": any(o["enabled"] and o["backend"] == "displaylink" for o in shown)}}


def run_command(argv):
    """(exit code, stdout) of a command, or (None, "") when it cannot run or takes over five seconds."""
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return done.returncode, done.stdout


def main(argv):
    usb_root, no_service = None, False
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg == "--test-usb-root" and args:
            usb_root = args.pop(0)
        elif arg == "--test-no-service":
            no_service = True
        else:
            print(json.dumps({"error": f"Unknown argument {arg!r}"}))
            return 2
    print(json.dumps(status(usb_root=usb_root, no_service=no_service)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
