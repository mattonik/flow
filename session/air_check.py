"""flow-air-check: the first-boot report of Floe on an Intel MacBook Air (ADR-0020's trial; docs/intel-mac-install.md).

One line per item, PASS, FAIL or MANUAL, for what the trial's bar can read from the machine itself:

    the machine    model, chip, memory, kernel, GPU driver and Wi-Fi chip (ADR-0020's *Record the machine*)
    check 1        the booted generation, an earlier one to fall back to, and the EFI fallback loader the Mac starts
    check 5        Broadcom's wl driver, NetworkManager's Wi-Fi device and connection, UPower's battery, and the
                   thresholds Floe's running shell warns at beside UPower's own
    check 6        the FaceTime HD camera, and a microphone in PipeWire
    check 7        Figma's font helper (flow-figma-agent) answering with every font file fontconfig lists
    check 8        Niri's outputs: MANUAL, with what to do, until a second monitor is plugged in
    check 4        what logind does when the lid closes, whether it may suspend, and that swayidle holds the suspend
                   until Floe's lock is up

MANUAL marks what only a person can see (a warning on screen, a call, the places after a resume) or a step to take
first. It reads and runs only read-only things; with -o it also writes the report to that file, to commit with the
trial's log. Run it as the user, in Floe's session: PipeWire and Niri answer only there. The EFI partition is often
readable only by root, so the fallback loader is then judged by what systemd-boot recorded at boot.

    flow-air-check [-o FILE]

Exit status: 0 with no FAIL, 1 with one or more. nixosModules.intel-mac installs it, and sets what it compares with:
FLOW_AIR_BROADCOM_WIFI and FLOW_AIR_CAMERA (the module's two options, 1 or 0), FLOW_AIR_FIGMA_FONTS
(services.flow.figmaFonts.enable, 1 or 0) and FLOW_AIR_ESP (the EFI partition's mount point).
"""

import argparse
import http.client
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request

PASS, FAIL, MANUAL = "PASS", "FAIL", "MANUAL"

# systemd-boot's variables (the Boot Loader Interface's vendor GUID).
LOADER_GUID = "4a67b082-0a4c-41cf-b6c7-440b29bb8c4f"
# The Wi-Fi chip of the 2013 to 2017 Airs, which only Broadcom's wl drives.
BCM4360 = "14e4:43a0"
# What Floe's lock needs before a suspend (modules/flow.nix sets logind's InhibitDelayMaxSec to 20).
LOCK_DELAY_USEC = 20_000_000
SUSPENDING = ("suspend", "suspend-then-hibernate", "hybrid-sleep")
# Where figma.com asks for the machine's fonts (modules/flow.nix, services.flow.figmaFonts.enable).
FIGMA_AGENT = "http://127.0.0.1:44950"


def run_command(argv, timeout=10):
    """(exit status, standard output) of a read-only command; 127 when it isn't installed, 124 when it hangs."""
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    return done.returncode, done.stdout


def http_get(url, timeout=5):
    """(status, body) of a GET on this machine, never through a proxy; status 0 when nothing answers in HTTP."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        error.close()
        return error.code, ""
    except (OSError, http.client.HTTPException):
        return 0, ""


class Machine:
    """The files, commands and local URLs the report reads. Tests give it a folder of recorded files and recorded command
    output and answers."""

    def __init__(self, root="/", run=run_command, env=None, get=http_get):
        self.root = Path(root)
        self.run = run
        self.env = os.environ if env is None else env
        self.get = get

    def path(self, name):
        return self.root / name.lstrip("/")

    def read(self, name):
        try:
            return self.path(name).read_text(errors="replace").strip()
        except OSError:
            return None

    def link(self, name):
        try:
            return os.readlink(self.path(name))
        except OSError:
            return None

    def listdir(self, name):
        try:
            return sorted(os.listdir(self.path(name)))
        except OSError:
            return []

    def efi_variable(self, name):
        """A systemd-boot variable's text: efivarfs gives four bytes of attributes, then UTF-16 ending in a NUL."""
        try:
            data = self.path(f"/sys/firmware/efi/efivars/{name}-{LOADER_GUID}").read_bytes()
        except OSError:
            return None
        return data[4:].decode("utf-16-le", errors="replace").rstrip("\0")


def line(status, check, item, detail):
    return (status, check, item, detail)


def driver_of(machine, device):
    target = machine.link(f"{device}/driver")
    return os.path.basename(target) if target else None


def pci_id(machine, device):
    vendor, product = machine.read(f"{device}/vendor"), machine.read(f"{device}/device")
    if not vendor or not product:
        return None
    return f"{vendor.removeprefix('0x')}:{product.removeprefix('0x')}"


def wifi_chips(machine):
    """(PCI id, driver) of each network controller of the Wi-Fi kind (PCI class 0x0280)."""
    chips = []
    for name in machine.listdir("/sys/bus/pci/devices"):
        device = f"/sys/bus/pci/devices/{name}"
        if (machine.read(f"{device}/class") or "").startswith("0x0280"):
            chips.append((pci_id(machine, device), driver_of(machine, device)))
    return chips


def module_loaded(machine, name):
    return machine.path(f"/sys/module/{name}").is_dir()


def flag(machine, name):
    return machine.env.get(name) == "1"


# The machine (ADR-0020's *Record the machine*).

def record_machine(machine):
    lines = []
    model = machine.read("/sys/class/dmi/id/product_name")
    if model and model.startswith("MacBookAir"):
        lines.append(line(PASS, "machine", "model", model))
    else:
        lines.append(line(FAIL, "machine", "model", f"{model or 'unreadable'}, not a MacBook Air"))

    cpuinfo = machine.read("/proc/cpuinfo") or ""
    names = re.findall(r"^model name\s*:\s*(.+)$", cpuinfo, re.M)
    threads = len(re.findall(r"^processor\s*:", cpuinfo, re.M))
    if names:
        lines.append(line(PASS, "machine", "chip", f"{names[0].strip()}, {threads} threads"))
    else:
        lines.append(line(FAIL, "machine", "chip", f"no model name in /proc/cpuinfo ({threads} processors)"))

    meminfo = re.search(r"^MemTotal:\s*(\d+) kB", machine.read("/proc/meminfo") or "", re.M)
    if meminfo:
        lines.append(line(PASS, "machine", "memory", f"{int(meminfo.group(1)) / 2**20:.1f} GiB"))
    else:
        lines.append(line(FAIL, "machine", "memory", "no MemTotal in /proc/meminfo"))

    kernel = machine.read("/proc/sys/kernel/osrelease")
    lines.append(line(PASS, "machine", "kernel", kernel) if kernel
                 else line(FAIL, "machine", "kernel", "/proc/sys/kernel/osrelease unreadable"))

    cards = []
    for card in machine.listdir("/sys/class/drm"):
        if re.fullmatch(r"card\d+", card):
            driver = driver_of(machine, f"/sys/class/drm/{card}/device")
            if driver:
                ident = pci_id(machine, f"/sys/class/drm/{card}/device")
                cards.append((driver, f"{driver} ({ident})" if ident else driver))
    described = ", ".join(text for _, text in cards) or "no graphics card"
    if any(driver == "i915" for driver, _ in cards):
        lines.append(line(PASS, "machine", "GPU driver", described))
    else:
        lines.append(line(FAIL, "machine", "GPU driver", f"{described}; the Air's Intel graphics use i915"))

    chips = wifi_chips(machine)
    if chips:
        lines.append(line(PASS, "machine", "Wi-Fi chip", ", ".join(
            f"{ident}{' (Broadcom BCM4360)' if ident == BCM4360 else ''}, driver {driver or 'none'}"
            for ident, driver in chips)))
    else:
        lines.append(line(FAIL, "machine", "Wi-Fi chip", "no Wi-Fi controller on the PCI bus"))
    return lines


# Check 1: installs and boots, with a fallback.

def check_boot(machine):
    lines = []
    booted, current = machine.link("/run/booted-system"), machine.link("/run/current-system")
    if not booted:
        lines.append(line(FAIL, "check 1", "booted generation", "no /run/booted-system: not a booted NixOS"))
    else:
        profiles = "/nix/var/nix/profiles"
        generations = sorted(int(m.group(1)) for name in machine.listdir(profiles)
                             if (m := re.fullmatch(r"system-(\d+)-link", name)))
        number = next((n for n in generations if machine.link(f"{profiles}/system-{n}-link") == booted), None)
        status = "the current one" if booted == current else f"since switched to {current}"
        lines.append(line(PASS, "check 1", "booted generation",
                          f"{number if number is not None else 'not in the profile'}, {status} ({booted})"))
        # ADR-0020's fallback: an earlier generation in systemd-boot's menu (macOS, if kept, is another).
        earlier = [n for n in generations if number is not None and n < number]
        if earlier:
            lines.append(line(PASS, "check 1", "fallback generation",
                              f"{len(earlier)} earlier, the latest {earlier[-1]}: systemd-boot's menu lists them"))
        else:
            lines.append(line(MANUAL, "check 1", "fallback generation",
                              "none earlier yet: after the next nixos-rebuild switch, start the older generation once "
                              "from systemd-boot's menu"))

    esp = machine.env.get("FLOW_AIR_ESP") or "/boot"
    loaded = machine.efi_variable("LoaderImageIdentifier")
    started = f"this boot started {loaded}" if loaded else "systemd-boot recorded no image this boot"
    folder = f"{esp}/EFI/BOOT"
    try:
        names = os.listdir(machine.path(folder))
    except PermissionError:
        names = None
    except OSError:
        names = []
    if names is None:
        # Mounted for root only (umask=077): what systemd-boot recorded is the evidence left to a user.
        if loaded and re.fullmatch(r"\\EFI\\BOOT\\BOOT\w+\.EFI", loaded, re.I):
            lines.append(line(PASS, "check 1", "EFI fallback loader", f"{loaded}, which this boot started from"))
        else:
            lines.append(line(MANUAL, "check 1", "EFI fallback loader",
                              f"{esp} is readable only by root and {started}: look with sudo ls {folder}"))
        return lines
    fallback = next((n for n in names if re.fullmatch(r"boot\w+\.efi", n, re.I)), None)
    if not fallback:
        lines.append(line(FAIL, "check 1", "EFI fallback loader", f"none in {folder}; {started}"))
        return lines
    try:
        is_systemd_boot = b"systemd-boot" in machine.path(f"{folder}/{fallback}").read_bytes()
    except OSError:
        is_systemd_boot = False
    if is_systemd_boot:
        lines.append(line(PASS, "check 1", "EFI fallback loader", f"{folder}/{fallback} is systemd-boot; {started}"))
    else:
        lines.append(line(FAIL, "check 1", "EFI fallback loader", f"{folder}/{fallback} isn't systemd-boot; {started}"))
    return lines


# Check 5: Wi-Fi and the battery.

def check_wifi(machine):
    lines = []
    chips = wifi_chips(machine)
    has_bcm4360 = any(ident == BCM4360 for ident, _ in chips)
    if flag(machine, "FLOW_AIR_BROADCOM_WIFI"):
        if module_loaded(machine, "wl"):
            lines.append(line(PASS, "check 5", "wl driver", "loaded"))
        else:
            others = [m for m in ("b43", "bcma", "ssb", "brcmsmac") if module_loaded(machine, m)]
            lines.append(line(FAIL, "check 5", "wl driver",
                              "not loaded" + (f", and {', '.join(others)} is" if others else "")
                              + ": try sudo modprobe -r wl && sudo modprobe wl (the install guide's step 10)"))
    elif has_bcm4360:
        lines.append(line(FAIL, "check 5", "wl driver",
                          "this BCM4360 needs services.flow.intelMac.broadcomWifi = true"))
    else:
        lines.append(line(PASS, "check 5", "wl driver", "not needed: services.flow.intelMac.broadcomWifi is off, "
                                                       "and no BCM4360 is here"))

    rc, out = machine.run(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device"])
    if rc != 0:
        reason = "nmcli isn't installed" if rc == 127 else f"nmcli failed ({rc}): is NetworkManager running?"
        lines.append(line(FAIL, "check 5", "Wi-Fi device", reason))
        lines.append(line(FAIL, "check 5", "Wi-Fi connection", reason))
        return lines
    # Device names, types and states hold no colon, which nmcli -t would escape.
    rows = [row.split(":") for row in out.splitlines()]
    wifi = [row for row in rows if len(row) >= 3 and row[1] == "wifi"]
    if not wifi:
        lines.append(line(FAIL, "check 5", "Wi-Fi device", "NetworkManager has none"))
        lines.append(line(FAIL, "check 5", "Wi-Fi connection", "no Wi-Fi device"))
        return lines
    lines.append(line(PASS, "check 5", "Wi-Fi device", ", ".join(
        f"{device} ({driver_of(machine, f'/sys/class/net/{device}/device') or 'no driver'})"
        for device, *_ in wifi)))
    connected = [row[0] for row in wifi if row[2] == "connected"]
    if connected:
        lines.append(line(PASS, "check 5", "Wi-Fi connection", f"{connected[0]} connected"))
    else:
        lines.append(line(FAIL, "check 5", "Wi-Fi connection", ", ".join(f"{row[0]} {row[2]}" for row in wifi)
                          + ": join a network in Quick settings, then run this again"))
    return lines


def upower_fields(text):
    return {key.strip(): value.strip() for key, value in
            (row.split(":", 1) for row in text.splitlines() if ":" in row)}


def battery_capacity(machine):
    for name in machine.listdir("/sys/class/power_supply"):
        if machine.read(f"/sys/class/power_supply/{name}/type") == "Battery":
            capacity = machine.read(f"/sys/class/power_supply/{name}/capacity")
            if capacity and capacity.isdigit():
                return name, int(capacity)
    return None, None


def upower_thresholds(machine):
    """UPower.conf's percentages, as numbers, and UsePercentageForPolicy, as written."""
    conf = machine.read("/etc/UPower/UPower.conf") or ""
    values = {key: int(value) for key, value in re.findall(r"^(Percentage\w+)=(\d+)\s*$", conf, re.M)}
    policy = re.search(r"^UsePercentageForPolicy=(\S+)\s*$", conf, re.M)
    if policy:
        values["UsePercentageForPolicy"] = policy.group(1)
    return values


def shell_thresholds(machine):
    """FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL in the environment of the user's running Floe shell: what it warns at
    (session/shell.qml reads them once, at its start). None without such a shell; another user's can't be read."""
    for pid in machine.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            argv = machine.path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            if os.path.basename(argv[0]) != b"quickshell" or b"/etc/flow/shell.qml" not in argv:
                continue
            environ = machine.path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        except OSError:
            continue
        values = dict(item.decode(errors="replace").split("=", 1) for item in environ if b"=" in item)
        return values.get("FLOW_BATTERY_LOW"), values.get("FLOW_BATTERY_CRITICAL")
    return None


def check_battery(machine):
    lines = []
    rc, out = machine.run(["upower", "-i", "/org/freedesktop/UPower/devices/DisplayDevice"])
    fields = upower_fields(out) if rc == 0 else {}
    percentage = re.fullmatch(r"(\d+(?:\.\d+)?)%", fields.get("percentage", ""))
    name, capacity = battery_capacity(machine)
    if rc != 0:
        lines.append(line(FAIL, "check 5", "battery", f"upower failed ({rc}): is UPower running?"))
    elif fields.get("power supply") != "yes" or not percentage or capacity is None:
        lines.append(line(FAIL, "check 5", "battery", "UPower has no battery"
                          + ("" if capacity is None else f", though {name} reads {capacity}%")))
    else:
        level = round(float(percentage.group(1)))
        detail = f"{level}%, {fields.get('state', 'state unknown')} (UPower); {name} reads {capacity}%"
        # UPower's level is energy over full energy; the battery's own may round another way.
        lines.append(line(PASS if abs(level - capacity) <= 3 else FAIL, "check 5", "battery", detail))

    conf = upower_thresholds(machine)
    low, critical, action = (conf.get(k) for k in ("PercentageLow", "PercentageCritical", "PercentageAction"))
    shell = shell_thresholds(machine)
    problems = []
    if conf.get("UsePercentageForPolicy") != "true":
        problems.append("UPower decides by time left (UsePercentageForPolicy isn't true), Floe by percentage")
    if None in (low, critical, action) or not action < critical < low:
        shown = ["unset" if value is None else value for value in (low, critical, action)]
        problems.append(f"UPower's PercentageLow {shown[0]}, PercentageCritical {shown[1]} and PercentageAction "
                        f"{shown[2]} aren't in falling order, so UPower uses its own defaults")
    if shell is None:
        problems.append("no Floe shell of yours is running (quickshell -p /etc/flow/shell.qml)")
    elif shell != (str(low), str(critical)):
        problems.append(f"Floe's running shell warns at {shell[0] or 'unset'}% and {shell[1] or 'unset'}%, not UPower's "
                        f"{low}% and {critical}%: log out and back in")
    if problems:
        lines.append(line(FAIL, "check 5", "battery warnings", "; ".join(problems)))
    else:
        lines.append(line(PASS, "check 5", "battery warnings",
                          f"Floe's running shell warns at {low}% and {critical}%, UPower's PercentageLow and "
                          "PercentageCritical"))
    lines.append(line(MANUAL, "check 5", "low-battery warning",
                      f"on battery, at {low or '?'}% Floe's warning shows, and at {critical or '?'}% its critical one"
                      + (f"; UPower acts at {action}%" if action is not None else "")
                      + ": record the level and what showed"))
    return lines


# Check 6: the camera and the microphone.

def check_call(machine):
    lines = []
    if flag(machine, "FLOW_AIR_CAMERA"):
        cameras = []
        for video in machine.listdir("/sys/class/video4linux"):
            driver = driver_of(machine, f"/sys/class/video4linux/{video}/device")
            if driver == "facetimehd":
                cameras.append(f"/dev/{video}, {machine.read(f'/sys/class/video4linux/{video}/name') or 'unnamed'}")
        if cameras:
            lines.append(line(PASS, "check 6", "camera", "; ".join(cameras) + " (facetimehd)"))
        else:
            lines.append(line(FAIL, "check 6", "camera", "no FaceTime HD video device; the facetimehd driver is "
                              + ("loaded" if module_loaded(machine, "facetimehd") else "not loaded")))
    else:
        lines.append(line(MANUAL, "check 6", "camera", "services.flow.intelMac.camera is off: turn it on for check 6"))

    rc, out = machine.run(["pw-dump"])
    try:
        objects = json.loads(out) if rc == 0 else None
    except json.JSONDecodeError:
        objects = None
    if objects is None:
        lines.append(line(FAIL, "check 6", "microphone",
                          f"pw-dump failed ({rc}): run this as your own user, in Floe's session" if rc != 0
                          else "pw-dump's answer wasn't JSON"))
    else:
        sources = [props.get("node.description") or props.get("node.name") or "unnamed"
                   for obj in objects if obj.get("type") == "PipeWire:Interface:Node"
                   for props in [(obj.get("info") or {}).get("props") or {}]
                   if props.get("media.class") == "Audio/Source"]
        if sources:
            lines.append(line(PASS, "check 6", "microphone", "PipeWire source " + ", ".join(sources)))
        else:
            lines.append(line(FAIL, "check 6", "microphone", "PipeWire has no audio source"))
    lines.append(line(MANUAL, "check 6", "call", "one real Teams call: you hear them, they hear you and see your "
                                                 "camera, and your screen shares"))
    return lines


# Check 7: Figma's fonts.

def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


FONT_EXTENSIONS = (".ttf", ".ttc", ".otf", ".otc")


def check_figma(machine):
    lines = []
    helper = FIGMA_AGENT.split("//")[1]
    if not flag(machine, "FLOW_AIR_FIGMA_FONTS"):
        lines.append(line(MANUAL, "check 7", "font helper",
                          "services.flow.figmaFonts.enable is off: turn it on for this machine's fonts in Figma"))
    else:
        status, body = machine.get(f"{FIGMA_AGENT}/figma/font-files")
        try:
            files = json.loads(body).get("fontFiles") if status == 200 else None
        except (json.JSONDecodeError, AttributeError):
            files = None
        if isinstance(files, dict):
            fonts = sum(len(fonts) for fonts in files.values() if isinstance(fonts, list))
            rc, out = machine.run(["fc-list", "--format", "%{file}\n"])
            wanted = {f for f in out.splitlines() if f.lower().endswith(FONT_EXTENSIONS)} if rc == 0 else set()
            missing = sorted(wanted - set(files))
            if not fonts:
                lines.append(line(FAIL, "check 7", "font helper", "flow-figma-agent answers with no fonts"))
            elif rc != 0:
                lines.append(line(FAIL, "check 7", "font helper", f"fontconfig's own list couldn't be read ({rc})"))
            elif missing:
                lines.append(line(FAIL, "check 7", "font helper",
                                  f"flow-figma-agent doesn't list {len(missing)} of fontconfig's {len(wanted)} font "
                                  f"files, {missing[0]} among them: log out and in again, as it finds its font folders "
                                  "when it starts"))
            else:
                lines.append(line(PASS, "check 7", "font helper",
                                  f"flow-figma-agent answers on {helper}: {plural(fonts, 'font')} in "
                                  f"{plural(len(files), 'file')}, every font file fontconfig lists"))
        else:
            rc, out = machine.run(["systemctl", "--user", "show", "flow-figma-agent.service", "-p", "ActiveState",
                                   "--value"])
            state = out.strip() if rc == 0 and out.strip() else "unknown"
            lines.append(line(FAIL, "check 7", "font helper",
                              (f"its answer wasn't a font list ({status})" if status else f"nothing answers on {helper}")
                              + f"; flow-figma-agent is {state}: run this in Floe's session, "
                              "and see systemctl --user status flow-figma-agent"))
    lines.append(line(MANUAL, "check 7", "a real file",
                      "sign in to Figma in its place, open a real file, and under the Figma menu's Preferences, "
                      "Permissions and helpers, Apps on device, choose Connect until it says Connected; then a font "
                      "installed on this machine is in Figma's font list, its text shows at a normal zoom and pan, and "
                      "the file is usable"))
    return lines


# Check 8: a second monitor.

def check_outputs(machine):
    rc, out = machine.run(["niri", "msg", "-j", "outputs"])
    try:
        outputs = json.loads(out) if rc == 0 else None
    except json.JSONDecodeError:
        outputs = None
    if not isinstance(outputs, dict):
        return [line(FAIL, "check 8", "outputs", f"niri msg failed ({rc}): run this in Floe's session")]
    shown = []
    for name, output in sorted(outputs.items()):
        logical = output.get("logical")
        if logical:
            shown.append(f"{name} {logical['width']}x{logical['height']} at scale {logical['scale']:g}")
    if len(shown) >= 2:
        return [line(PASS, "check 8", "outputs", f"{len(shown)} on: " + ", ".join(shown)),
                line(MANUAL, "check 8", "plugged in and out",
                     "unplug the monitor and plug it back: the places stay where they were")]
    if shown:
        return [line(MANUAL, "check 8", "outputs",
                     f"one on, {shown[0]}: plug a monitor into the Mini DisplayPort or Thunderbolt 2 port "
                     "(an adapter for HDMI or DisplayPort) and run this again")]
    return [line(FAIL, "check 8", "outputs", "Niri has no output on")]


# Check 4: the lid and suspend.

def busctl_values(text):
    values = []
    for row in text.splitlines():
        match = re.fullmatch(r'\s*[st]\s+(?:"([^"]*)"|(\d+))\s*', row)
        if match:
            values.append(match.group(1) if match.group(1) is not None else int(match.group(2)))
    return values


def check_lid(machine):
    login = ["busctl", "--system", "get-property", "org.freedesktop.login1", "/org/freedesktop/login1",
             "org.freedesktop.login1.Manager"]
    rc, out = machine.run(login + ["HandleLidSwitch", "HandleLidSwitchExternalPower", "HandleLidSwitchDocked",
                                   "InhibitDelayMaxUSec"])
    values = busctl_values(out) if rc == 0 else []
    can_rc, can_out = machine.run(["busctl", "--system", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                                   "org.freedesktop.login1.Manager", "CanSuspend"])
    can = busctl_values(can_out) if can_rc == 0 else []
    sleep = re.search(r"\[(\w+)\]", machine.read("/sys/power/mem_sleep") or "")
    lines = []
    if rc != 0 or can_rc != 0:
        lines.append(line(FAIL, "check 4", "lid and suspend",
                          f"busctl failed ({rc if rc != 0 else can_rc}): is logind running?"))
    elif len(values) != 4 or len(can) != 1:
        lines.append(line(FAIL, "check 4", "lid and suspend", "logind's answer wasn't understood"))
    else:
        lid, external, docked, delay = values
        # An empty HandleLidSwitchExternalPower means it does what HandleLidSwitch does.
        external = external or lid
        problems = []
        if lid not in SUSPENDING:
            problems.append(f"closing the lid does {lid!r}, not a suspend")
        if external not in SUSPENDING:
            problems.append(f"on power it does {external!r}")
        if can[0] not in ("yes", "challenge"):
            problems.append(f"logind may not suspend ({can[0]})")
        if delay < LOCK_DELAY_USEC:
            problems.append(f"logind waits {delay / 1e6:g} s for the lock, not {LOCK_DELAY_USEC / 1e6:g}")
        detail = (f"lid closed: {lid}, on power {external}, docked {docked}; suspend allowed: {can[0]}; "
                  f"sleep state {sleep.group(1) if sleep else 'unknown'}; waits {delay / 1e6:g} s for the lock")
        lines.append(line(FAIL if problems else PASS, "check 4", "lid and suspend",
                          ("; ".join(problems) + ". " if problems else "") + detail))
    # Floe locks before a suspend through swayidle's before-sleep, which holds a delay lock until flow-lock is up.
    rc, out = machine.run(["busctl", "--system", "--json=short", "call", "org.freedesktop.login1",
                           "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "ListInhibitors"])
    try:
        inhibitors = json.loads(out)["data"][0] if rc == 0 else None
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        inhibitors = None
    if inhibitors is None:
        lines.append(line(FAIL, "check 4", "lock before sleep", f"busctl failed ({rc}): is logind running?"))
    elif any(len(row) >= 4 and "sleep" in row[0].split(":") and row[1] == "swayidle" and row[3] == "delay"
             for row in inhibitors):
        lines.append(line(PASS, "check 4", "lock before sleep", "swayidle delays sleep until Floe's lock is up"))
    else:
        lines.append(line(FAIL, "check 4", "lock before sleep",
                          "swayidle holds no delay on sleep: the lid would suspend before Floe's lock shows"))
    lines.append(line(MANUAL, "check 4", "suspend and resume",
                      "with the three places open, close the lid for a minute, then open it and unlock: "
                      "the places are back, the Group in its layout and sizes"))
    return lines


def report(machine):
    return (record_machine(machine) + check_boot(machine) + check_wifi(machine) + check_battery(machine)
            + check_call(machine) + check_figma(machine) + check_outputs(machine) + check_lid(machine))


def render(lines, when):
    counts = {status: sum(1 for row in lines if row[0] == status) for status in (PASS, FAIL, MANUAL)}
    text = [f"flow-air-check, {when}"]
    text += [f"{status:<6}  {check:<7}  {item}: {detail}" for status, check, item, detail in lines]
    text.append(f"{counts[PASS]} PASS, {counts[FAIL]} FAIL, {counts[MANUAL]} MANUAL")
    return "\n".join(text) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="flow-air-check", description=__doc__.split("\n\n")[0])
    parser.add_argument("-o", "--output", help="also write the report to this file")
    args = parser.parse_args(argv)
    lines = report(Machine())
    text = render(lines, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    sys.stdout.write(text)
    if args.output:
        Path(args.output).write_text(text)
    return 1 if any(row[0] == FAIL for row in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
