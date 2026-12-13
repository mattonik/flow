"""flow-air-check (session/air_check.py), the first-boot report on the Intel MacBook Air (ADR-0020).

Each machine is a temporary folder of sysfs, procfs and /run files, and the output of nmcli, upower, pw-dump, niri msg and
busctl. The UTM guest's are adapted from what it gave on 11 December 2026 (Niri's mode lists cut, Virtual-2 on, two
generations kept of its 64). A 2017 Air's are in the same
formats with the Air's values (a MacBookAir7,2 with the BCM4360 and the FaceTime HD camera): no Air has run this yet.
Nothing here writes outside the temporary folders."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SESSION = Path(__file__).parents[1] / "session"
sys.path.insert(0, str(SESSION))
import air_check  # noqa: E402

GUID = air_check.LOADER_GUID
SYSTEM = "/nix/store/0n5w1ilx9d4m1sxqkd2l8jy1vfj6rr2q-nixos-system-air-26.11.20261107.f4a03c0"
OLDER = "/nix/store/m8a0qbzb4v1fa1cw4v8xg1z1qdxv7wmd-nixos-system-air-26.11.20261107.f4a03c0"
UPOWER_CONF = "[UPower]\nUsePercentageForPolicy=true\nPercentageLow=20\nPercentageCritical=5\nPercentageAction=2\n"
ENV = {"FLOW_AIR_BROADCOM_WIFI": "1", "FLOW_AIR_CAMERA": "1", "FLOW_AIR_FIGMA_FONTS": "1", "FLOW_AIR_ESP": "/boot"}
LOGIND = ("busctl", "--system", "get-property", "org.freedesktop.login1", "/org/freedesktop/login1",
          "org.freedesktop.login1.Manager", "HandleLidSwitch", "HandleLidSwitchExternalPower", "HandleLidSwitchDocked",
          "InhibitDelayMaxUSec")
CAN_SUSPEND = ("busctl", "--system", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
               "org.freedesktop.login1.Manager", "CanSuspend")
NMCLI = ("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device")
UPOWER = ("upower", "-i", "/org/freedesktop/UPower/devices/DisplayDevice")
NIRI = ("niri", "msg", "-j", "outputs")
INHIBITORS = ("busctl", "--system", "--json=short", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
              "org.freedesktop.login1.Manager", "ListInhibitors")
# The guest's, 11 December 2026: swayidle's delay is Floe's lock before sleep (modules/flow.nix).
INHIBITORS_OUT = json.dumps({"type": "a(ssssuu)", "data": [[
    ["sleep", "swayidle", "Swayidle is preventing sleep", "delay", 1000, 920],
    ["sleep", "NetworkManager", "NetworkManager needs to turn off networks", "delay", 0, 689],
    ["sleep", "UPower", "Pause device polling", "delay", 0, 1009],
    ["handle-power-key", "niri", "Power key handling", "block", 1000, 880]]]})
FONT_FILES = "http://127.0.0.1:44950/figma/font-files"
AGENT_STATE = ("systemctl", "--user", "show", "flow-figma-agent.service", "-p", "ActiveState", "--value")
FC_LIST = ("fc-list", "--format", "%{file}\n")
# fontconfig's files for the two families the helper answers with by default, and a bitmap font it doesn't serve.
FC_FILES = ("/nix/store/x-fonts/share/fonts/DejaVuSans.ttf\n/nix/store/x-fonts/share/fonts/NotoSerif.ttf\n"
            "/nix/store/x-fonts/share/fonts/misc/6x13.pcf.gz\n")


def font_files(*families):
    """figma-agent's answer (the guest's, 13 December 2026, cut to these families, one file each)."""
    return json.dumps({"fontFiles": {f"/nix/store/x-fonts/share/fonts/{f.replace(' ', '')}.ttf": [
        {"family": f, "style": "Regular", "postscript": f.replace(" ", "") + "-Regular", "weight": 400, "stretch": 5,
         "italic": False, "modified_at": 1, "user_installed": True}] for f in families},
        "modified_at": None, "modified_fonts": None, "package": "125.9.10", "version": 23})


SHELL_CMDLINE = b"/nix/store/rnp95immrcprpwka9d1hjdw2vjs28nrw-quickshell-0.3.2/bin/quickshell\0-p\0/etc/flow/shell.qml\0"


def shell_environ(low="20", critical="5"):
    return (b"HOME=/home/you\0FLOW_APP_SCOPES=1\0" + f"FLOW_BATTERY_CRITICAL={critical}\0".encode()
            + f"FLOW_BATTERY_LOW={low}\0".encode() + b"PATH=/run/current-system/sw/bin\0")


def efi_variable(text):
    return b"\x06\x00\x00\x00" + (text + "\0").encode("utf-16-le")


def niri_output(name, make, model, width, height, x=0):
    return {"name": name, "make": make, "model": model, "serial": None, "physical_size": [286, 179],
            "modes": [{"width": width, "height": height, "refresh_rate": 59954, "is_preferred": True}],
            "current_mode": 0, "is_custom_mode": False, "vrr_supported": False, "vrr_enabled": False,
            "logical": {"x": x, "y": 0, "width": width, "height": height, "scale": 1.0, "transform": "Normal"}}


def pw_node(ident, media_class, description):
    return {"id": ident, "type": "PipeWire:Interface:Node",
            "info": {"props": {"media.class": media_class, "node.description": description, "node.name": f"n{ident}"}}}


AIR_CPUINFO = "".join(f"processor\t: {n}\nvendor_id\t: GenuineIntel\nmodel name\t: Intel(R) Core(TM) i5-5350U CPU @ "
                      "1.80GHz\n\n" for n in range(4))
AIR_FILES = {
    "sys/class/dmi/id/product_name": "MacBookAir7,2\n",
    "proc/cpuinfo": AIR_CPUINFO,
    "proc/meminfo": "MemTotal:        8055976 kB\nMemFree:         6100000 kB\n",
    "proc/sys/kernel/osrelease": "6.18.62\n",
    "sys/class/drm/card1/device/vendor": "0x8086\n",
    "sys/class/drm/card1/device/device": "0x1626\n",
    "sys/bus/pci/devices/0000:00:02.0/class": "0x030000\n",
    "sys/bus/pci/devices/0000:00:02.0/vendor": "0x8086\n",
    "sys/bus/pci/devices/0000:00:02.0/device": "0x1626\n",
    "sys/bus/pci/devices/0000:03:00.0/class": "0x028000\n",
    "sys/bus/pci/devices/0000:03:00.0/vendor": "0x14e4\n",
    "sys/bus/pci/devices/0000:03:00.0/device": "0x43a0\n",
    "sys/bus/pci/devices/0000:04:00.0/class": "0x048000\n",
    "sys/bus/pci/devices/0000:04:00.0/vendor": "0x14e4\n",
    "sys/bus/pci/devices/0000:04:00.0/device": "0x1570\n",
    "sys/module/wl/refcnt": "0\n",
    "sys/module/facetimehd/refcnt": "0\n",
    "sys/module/i915/refcnt": "3\n",
    "sys/class/net/wlp3s0/device/vendor": "0x14e4\n",
    "sys/class/video4linux/video0/name": "Apple Facetime HD\n",
    "sys/class/power_supply/ADP1/type": "Mains\n",
    "sys/class/power_supply/BAT0/type": "Battery\n",
    "sys/class/power_supply/BAT0/capacity": "84\n",
    "etc/UPower/UPower.conf": UPOWER_CONF,
    "proc/1/cmdline": b"/run/current-system/systemd/lib/systemd/systemd\0",
    "proc/2817/cmdline": b"/nix/store/q2-quickshell-0.3.2/bin/quickshell\0-p\0/etc/flow/lock.qml\0",
    "proc/2817/environ": shell_environ("99", "98"),
    "proc/3104/cmdline": SHELL_CMDLINE,
    "proc/3104/environ": shell_environ(),
    "sys/power/mem_sleep": "s2idle [deep]\n",
    "boot/EFI/BOOT/BOOTX64.EFI": b"MZ\x90\x00 ... systemd-boot 258 ...",
    f"sys/firmware/efi/efivars/LoaderImageIdentifier-{GUID}": efi_variable("\\EFI\\BOOT\\BOOTX64.EFI"),
}
AIR_LINKS = {
    "sys/class/drm/card1/device/driver": "../../../bus/pci/drivers/i915",
    "sys/bus/pci/devices/0000:00:02.0/driver": "../../../bus/pci/drivers/i915",
    "sys/bus/pci/devices/0000:03:00.0/driver": "../../../bus/pci/drivers/wl",
    "sys/bus/pci/devices/0000:04:00.0/driver": "../../../bus/pci/drivers/facetimehd",
    "sys/class/net/wlp3s0/device/driver": "../../../bus/pci/drivers/wl",
    "sys/class/video4linux/video0/device/driver": "../../../bus/pci/drivers/facetimehd",
    "run/booted-system": SYSTEM,
    "run/current-system": SYSTEM,
    "nix/var/nix/profiles/system": "system-2-link",
    "nix/var/nix/profiles/system-1-link": OLDER,
    "nix/var/nix/profiles/system-2-link": SYSTEM,
}
AIR_UPOWER = """  native-path:          (null)
  power supply:         yes
  updated:              Mon 14 Dec 2026 09:12:40 AM CET (31 seconds ago)
  has history:          no
  has statistics:       no
  battery
    present:             yes
    state:               discharging
    warning-level:       none
    energy:              38.1 Wh
    energy-full:         45.2 Wh
    energy-rate:         6.2 W
    charge-cycles:       N/A
    time to empty:       6.1 hours
    percentage:          84%
    icon-name:          'battery-full-symbolic'
"""
AIR_COMMANDS = {
    NMCLI: "wlp3s0:wifi:connected\nlo:loopback:connected (externally)\np2p-dev-wlp3s0:wifi-p2p:disconnected\n",
    UPOWER: AIR_UPOWER,
    NIRI: json.dumps({"eDP-1": niri_output("eDP-1", "Apple Computer Inc", "Color LCD", 1440, 900)}),
    ("pw-dump",): json.dumps([
        {"id": 0, "type": "PipeWire:Interface:Core", "info": {"props": {}}},
        pw_node(48, "Audio/Sink", "Built-in Audio Analog Stereo"),
        pw_node(49, "Audio/Source", "Built-in Audio Analog Stereo"),
        pw_node(57, "Video/Source", "Apple Facetime HD"),
    ]),
    LOGIND: 's "suspend"\ns ""\ns "ignore"\nt 20000000\n',
    CAN_SUSPEND: 's "yes"\n',
    INHIBITORS: INHIBITORS_OUT,
    FC_LIST: FC_FILES,
}

# The UTM guest, adapted from 11 December 2026's: QEMU's aarch64 machine, Virtual-2 on, booted through UTM's own boot entry.
GUEST = "/nix/store/wlw4699s5addj7z6hhq2x0b445zb0mlk-nixos-system-floe-test-26.11.20261107.f4a03c0"
GUEST_BOOTED = "/nix/store/bjf61rmmsslxpdnyrjz735q2gxp6vpwl-nixos-system-floe-test-26.11.20261107.f4a03c0"
GUEST_FILES = {
    "sys/class/dmi/id/product_name": "QEMU Virtual Machine\n",
    "proc/cpuinfo": "".join(f"processor\t: {n}\nBogoMIPS\t: 48.00\nCPU implementer\t: 0x61\nCPU architecture: 8\n"
                            "CPU variant\t: 0x0\nCPU part\t: 0x000\nCPU revision\t: 0\n\n" for n in range(4)),
    "proc/meminfo": "MemTotal:        8086952 kB\n",
    "proc/sys/kernel/osrelease": "6.18.62\n",
    "sys/class/drm/card1/device/vendor": "0x1af4\n",
    "sys/class/drm/card1/device/device": "0x1050\n",
    "sys/class/drm/card0-Unknown-1/status": "disconnected\n",
    "sys/bus/pci/devices/0000:00:01.0/class": "0x020000\n",
    "sys/bus/pci/devices/0000:00:01.0/vendor": "0x1af4\n",
    "sys/bus/pci/devices/0000:00:01.0/device": "0x1000\n",
    "sys/bus/pci/devices/0000:00:02.0/class": "0x038000\n",
    "etc/UPower/UPower.conf": "[UPower]\nPercentageAction=2\nPercentageCritical=5\nPercentageLow=20\nTimeAction=120\n"
                              "UsePercentageForPolicy=true\n",
    "proc/76996/cmdline": SHELL_CMDLINE,
    "proc/76996/environ": shell_environ(),
    "sys/power/mem_sleep": "[s2idle]\n",
    "boot/EFI/BOOT/BOOTAA64.EFI": b"MZ ... systemd-boot 262 ...",
    f"sys/firmware/efi/efivars/LoaderImageIdentifier-{GUID}": efi_variable("\\EFI\\systemd\\systemd-bootaa64.efi"),
}
GUEST_LINKS = {
    "sys/class/drm/card0/device/driver": "../../../bus/platform/drivers/simple-framebuffer",
    "sys/class/drm/card1/device/driver": "../../../bus/pci/drivers/virtio-pci",
    "sys/bus/pci/devices/0000:00:01.0/driver": "../../../bus/pci/drivers/virtio-pci",
    "run/booted-system": GUEST_BOOTED,
    "run/current-system": GUEST,
    "nix/var/nix/profiles/system": "system-224-link",
    "nix/var/nix/profiles/system-223-link": GUEST,
    "nix/var/nix/profiles/system-224-link": GUEST_BOOTED,
}
GUEST_COMMANDS = {
    NMCLI: "enp0s1:ethernet:connected\nlo:loopback:connected (externally)\n",
    UPOWER: """/org/freedesktop/UPower/devices/DisplayDevice
  power supply:         no
  updated:              Fri 11 Dec 2026 04:54:13 PM UTC (702 seconds ago)
  has history:          no
  has statistics:       no
  unknown
    warning-level:       none
    percentage:          0%
    icon-name:          'battery-missing-symbolic'

""",
    NIRI: json.dumps({
        "Unknown-1": dict(niri_output("Unknown-1", "Unknown", "Unknown", 800, 600), current_mode=None, logical=None),
        "Virtual-2": niri_output("Virtual-2", "Unknown", "Unknown", 1024, 768, x=1280),
        "Virtual-1": niri_output("Virtual-1", "Red Hat, Inc.", "QEMU Monitor", 1280, 800),
    }),
    ("pw-dump",): json.dumps([
        {"id": 30, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "Dummy-Driver"}}},
        {"id": 31, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "Freewheel-Driver"}}},
        {"id": 45, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Midi/Bridge",
                                                                          "node.name": "Midi-Bridge"}}},
    ]),
    LOGIND: 's "suspend"\ns ""\ns "ignore"\nt 20000000\n',
    CAN_SUSPEND: 's "challenge"\n',
    INHIBITORS: INHIBITORS_OUT,
    FC_LIST: FC_FILES,
}


class FakeMachine:
    """A folder of files, and the commands' recorded output (a missing command exits 127, as one not installed does)."""

    def __init__(self, files, links, commands, env=ENV, urls=None):
        self.tmp = tempfile.TemporaryDirectory(prefix="air-check-")
        # Local URLs' recorded answers, (status, body); nothing answers any other.
        self.urls = {FONT_FILES: (200, font_files("DejaVu Sans", "Noto Serif"))} if urls is None else dict(urls)
        self.root = Path(self.tmp.name)
        for name, content in files.items():
            self.write(name, content)
        for name, target in links.items():
            self.link(name, target)
        self.commands = {tuple(argv): out for argv, out in commands.items()}
        self.env = dict(env)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())

    def link(self, name, target):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            path.unlink()
        path.symlink_to(target)

    def remove(self, name):
        path = self.root / name
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    def run(self, argv):
        out = self.commands.get(tuple(argv))
        return (127, "") if out is None else (0, out)

    def get(self, url):
        return self.urls.get(url, (0, ""))

    def machine(self):
        return air_check.Machine(self.root, run=self.run, env=self.env, get=self.get)

    def report(self):
        return {(check, item): (status, detail) for status, check, item, detail in air_check.report(self.machine())}

    def close(self):
        # A folder the test made unreadable must be readable again to be removed.
        for folder, _, _ in os.walk(self.root):
            os.chmod(folder, 0o755)
        self.tmp.cleanup()


def air(test):
    fake = FakeMachine(AIR_FILES, AIR_LINKS, AIR_COMMANDS)
    test.addCleanup(fake.close)
    return fake


def statuses(report):
    return {key: status for key, (status, _) in report.items()}


class Air2017Test(unittest.TestCase):
    """A 2017 Air with everything working, one display, and no second monitor yet."""

    def test_everything_passes_but_what_a_person_must_do(self):
        report = air(self).report()
        self.assertEqual(statuses(report), {
            ("machine", "model"): "PASS",
            ("machine", "chip"): "PASS",
            ("machine", "memory"): "PASS",
            ("machine", "kernel"): "PASS",
            ("machine", "GPU driver"): "PASS",
            ("machine", "Wi-Fi chip"): "PASS",
            ("check 1", "booted generation"): "PASS",
            ("check 1", "fallback generation"): "PASS",
            ("check 1", "EFI fallback loader"): "PASS",
            ("check 5", "wl driver"): "PASS",
            ("check 5", "Wi-Fi device"): "PASS",
            ("check 5", "Wi-Fi connection"): "PASS",
            ("check 5", "battery"): "PASS",
            ("check 5", "battery warnings"): "PASS",
            ("check 5", "low-battery warning"): "MANUAL",
            ("check 6", "camera"): "PASS",
            ("check 6", "microphone"): "PASS",
            ("check 6", "call"): "MANUAL",
            ("check 7", "font helper"): "PASS",
            ("check 7", "a real file"): "MANUAL",
            ("check 8", "outputs"): "MANUAL",
            ("check 4", "lid and suspend"): "PASS",
            ("check 4", "lock before sleep"): "PASS",
            ("check 4", "suspend and resume"): "MANUAL",
        })

    def test_the_machine_is_recorded(self):
        report = air(self).report()
        self.assertEqual(report["machine", "model"][1], "MacBookAir7,2")
        self.assertEqual(report["machine", "chip"][1], "Intel(R) Core(TM) i5-5350U CPU @ 1.80GHz, 4 threads")
        self.assertEqual(report["machine", "memory"][1], "7.7 GiB")
        self.assertEqual(report["machine", "kernel"][1], "6.18.62")
        self.assertEqual(report["machine", "GPU driver"][1], "i915 (8086:1626)")
        self.assertEqual(report["machine", "Wi-Fi chip"][1], "14e4:43a0 (Broadcom BCM4360), driver wl")

    def test_boot(self):
        report = air(self).report()
        self.assertEqual(report["check 1", "booted generation"][1],
                         f"2, the current one ({SYSTEM})")
        self.assertEqual(report["check 1", "fallback generation"][1], "1 earlier, the latest 1: systemd-boot's menu lists them")
        self.assertEqual(report["check 1", "EFI fallback loader"][1],
                         "/boot/EFI/BOOT/BOOTX64.EFI is systemd-boot; this boot started \\EFI\\BOOT\\BOOTX64.EFI")

    def test_wifi_battery_camera_and_lid(self):
        report = air(self).report()
        self.assertEqual(report["check 5", "Wi-Fi device"][1], "wlp3s0 (wl)")
        self.assertEqual(report["check 5", "Wi-Fi connection"][1], "wlp3s0 connected")
        self.assertEqual(report["check 5", "battery"][1], "84%, discharging (UPower); BAT0 reads 84%")
        self.assertIn("at 20% Floe's warning shows, and at 5% its critical one; UPower acts at 2%",
                      report["check 5", "low-battery warning"][1])
        self.assertEqual(report["check 6", "camera"][1], "/dev/video0, Apple Facetime HD (facetimehd)")
        self.assertEqual(report["check 6", "microphone"][1], "PipeWire source Built-in Audio Analog Stereo")
        self.assertTrue(report["check 8", "outputs"][1].startswith("one on, eDP-1 1440x900 at scale 1: plug a monitor"))
        self.assertTrue(report["check 4", "lid and suspend"][1].startswith(
            "lid closed: suspend, on power suspend, docked ignore; suspend allowed: yes; sleep state deep; waits 20 s"))

    def test_a_second_monitor_passes(self):
        fake = air(self)
        fake.commands[NIRI] = json.dumps({
            "eDP-1": niri_output("eDP-1", "Apple Computer Inc", "Color LCD", 1440, 900),
            "DP-1": niri_output("DP-1", "Dell Inc.", "DELL U2720Q", 2560, 1440, x=1440)})
        report = fake.report()
        self.assertEqual(report["check 8", "outputs"], ("PASS", "2 on: DP-1 2560x1440 at scale 1, eDP-1 1440x900 at scale 1"))
        self.assertEqual(report["check 8", "plugged in and out"][0], "MANUAL")


class WlMissingTest(unittest.TestCase):
    """A 2017 Air whose wl didn't load: the BCM4360 has no driver, so NetworkManager has no Wi-Fi device."""

    def setUp(self):
        self.fake = air(self)
        self.fake.remove("sys/module/wl")
        self.fake.remove("sys/bus/pci/devices/0000:03:00.0/driver")
        self.fake.remove("sys/class/net/wlp3s0")
        self.fake.commands[NMCLI] = "lo:loopback:connected (externally)\n"

    def test_wifi_fails_and_the_rest_passes(self):
        report = self.fake.report()
        failed = {key for key, (status, _) in report.items() if status == "FAIL"}
        self.assertEqual(failed, {("check 5", "wl driver"), ("check 5", "Wi-Fi device"), ("check 5", "Wi-Fi connection")})
        self.assertEqual(report["machine", "Wi-Fi chip"], ("PASS", "14e4:43a0 (Broadcom BCM4360), driver none"))
        self.assertIn("sudo modprobe -r wl && sudo modprobe wl", report["check 5", "wl driver"][1])
        self.assertEqual(report["check 5", "Wi-Fi device"][1], "NetworkManager has none")

    def test_a_kernel_broadcom_driver_in_its_place_is_named(self):
        self.fake.write("sys/module/bcma/refcnt", "0\n")
        self.assertTrue(self.fake.report()["check 5", "wl driver"][1].startswith("not loaded, and bcma is: "))

    def test_the_option_off_on_a_bcm4360(self):
        self.fake.env["FLOW_AIR_BROADCOM_WIFI"] = "0"
        self.assertEqual(self.fake.report()["check 5", "wl driver"],
                         ("FAIL", "this BCM4360 needs services.flow.intelMac.broadcomWifi = true"))

    def test_the_option_off_without_a_bcm4360(self):
        self.fake.env["FLOW_AIR_BROADCOM_WIFI"] = "0"
        self.fake.write("sys/bus/pci/devices/0000:03:00.0/device", "0x4353\n")
        self.assertEqual(self.fake.report()["check 5", "wl driver"][0], "PASS")

    def test_exit_status_and_report_file(self):
        out = io.StringIO()
        with tempfile.TemporaryDirectory(prefix="air-check-out-") as folder:
            written = Path(folder) / "machine.md"
            machine = self.fake.machine()
            with mock.patch.object(air_check, "Machine", lambda: machine), contextlib.redirect_stdout(out):
                status = air_check.main(["-o", str(written)])
            self.assertEqual(written.read_text(), out.getvalue())
        self.assertEqual(status, 1)
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith("flow-air-check, "))
        self.assertIn("FAIL    check 5  wl driver: not loaded: try sudo modprobe -r wl && sudo modprobe wl "
                      "(the install guide's step 10)", lines)
        self.assertEqual(lines[-1], "16 PASS, 3 FAIL, 5 MANUAL")


class OtherFailuresTest(unittest.TestCase):

    def test_exit_status_without_a_failure(self):
        fake = air(self)
        machine = fake.machine()
        with mock.patch.object(air_check, "Machine", lambda: machine), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(air_check.main([]), 0)
        self.assertEqual(out.getvalue().splitlines()[-1], "19 PASS, 0 FAIL, 5 MANUAL")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads a folder of mode 000")
    def test_an_esp_only_root_reads(self):
        fake = air(self)
        os.chmod(fake.root / "boot", 0)
        self.assertEqual(fake.report()["check 1", "EFI fallback loader"],
                         ("PASS", "\\EFI\\BOOT\\BOOTX64.EFI, which this boot started from"))
        fake.write(f"sys/firmware/efi/efivars/LoaderImageIdentifier-{GUID}", efi_variable("\\EFI\\systemd\\systemd-bootx64.efi"))
        self.assertEqual(fake.report()["check 1", "EFI fallback loader"][0], "MANUAL")

    def test_no_fallback_file(self):
        fake = air(self)
        fake.remove("boot/EFI/BOOT/BOOTX64.EFI")
        fake.write("boot/EFI/BOOT/fbx64.efi", b"MZ systemd-boot")
        self.assertEqual(fake.report()["check 1", "EFI fallback loader"],
                         ("FAIL", "none in /boot/EFI/BOOT; this boot started \\EFI\\BOOT\\BOOTX64.EFI"))
        fake.write("boot/EFI/BOOT/BOOTX64.EFI", b"MZ grub")
        self.assertEqual(fake.report()["check 1", "EFI fallback loader"][0], "FAIL")

    def test_a_switch_since_boot_and_not_nixos(self):
        fake = air(self)
        fake.link("run/current-system", "/nix/store/x-nixos-system-air-next")
        self.assertEqual(fake.report()["check 1", "booted generation"],
                         ("PASS", f"2, since switched to /nix/store/x-nixos-system-air-next ({SYSTEM})"))
        fake.link("run/booted-system", OLDER)
        report = fake.report()
        self.assertEqual(report["check 1", "booted generation"][1],
                         f"1, since switched to /nix/store/x-nixos-system-air-next ({OLDER})")
        self.assertEqual(report["check 1", "fallback generation"][0], "MANUAL")
        self.assertTrue(report["check 1", "fallback generation"][1].startswith("none earlier yet: "))
        fake.remove("run/booted-system")
        self.assertEqual(fake.report()["check 1", "booted generation"][0], "FAIL")

    def test_wifi_not_connected(self):
        fake = air(self)
        fake.commands[NMCLI] = "wlp3s0:wifi:disconnected\n"
        self.assertEqual(fake.report()["check 5", "Wi-Fi connection"],
                         ("FAIL", "wlp3s0 disconnected: join a network in Quick settings, then run this again"))

    def test_battery_disagreeing_or_missing(self):
        fake = air(self)
        fake.write("sys/class/power_supply/BAT0/capacity", "70\n")
        self.assertEqual(fake.report()["check 5", "battery"][0], "FAIL")
        fake.write("sys/class/power_supply/BAT0/capacity", "81\n")
        self.assertEqual(fake.report()["check 5", "battery"][0], "PASS")
        fake.commands[UPOWER] = AIR_UPOWER.replace("power supply:         yes", "power supply:         no")
        self.assertEqual(fake.report()["check 5", "battery"], ("FAIL", "UPower has no battery, though BAT0 reads 81%"))
        fake.commands[UPOWER] = AIR_UPOWER
        fake.remove("sys/class/power_supply/BAT0")
        self.assertEqual(fake.report()["check 5", "battery"], ("FAIL", "UPower has no battery"))

    def test_thresholds(self):
        fake = air(self)
        self.assertEqual(fake.report()["check 5", "battery warnings"],
                         ("PASS", "Floe's running shell warns at 20% and 5%, UPower's PercentageLow and PercentageCritical"))
        # A shell started before a switch that changed UPower's thresholds.
        fake.write("proc/3104/environ", shell_environ("30", "5"))
        self.assertEqual(fake.report()["check 5", "battery warnings"],
                         ("FAIL", "Floe's running shell warns at 30% and 5%, not UPower's 20% and 5%: log out and back in"))
        fake.write("proc/3104/environ", shell_environ("20", "10"))
        self.assertEqual(fake.report()["check 5", "battery warnings"][0], "FAIL")
        fake.write("proc/3104/environ", b"HOME=/home/you\0")
        self.assertTrue(fake.report()["check 5", "battery warnings"][1].startswith(
            "Floe's running shell warns at unset% and unset%"))
        fake.remove("proc/3104")
        self.assertEqual(fake.report()["check 5", "battery warnings"],
                         ("FAIL", "no Floe shell of yours is running (quickshell -p /etc/flow/shell.qml)"))

    def test_upower_policy(self):
        fake = air(self)
        fake.write("etc/UPower/UPower.conf", UPOWER_CONF.replace("UsePercentageForPolicy=true", "UsePercentageForPolicy=false"))
        self.assertEqual(fake.report()["check 5", "battery warnings"],
                         ("FAIL", "UPower decides by time left (UsePercentageForPolicy isn't true), Floe by percentage"))
        fake.write("etc/UPower/UPower.conf", UPOWER_CONF.replace("PercentageAction=2", "PercentageAction=5"))
        self.assertTrue(fake.report()["check 5", "battery warnings"][1].startswith(
            "UPower's PercentageLow 20, PercentageCritical 5 and PercentageAction 5 aren't in falling order"))
        fake.write("etc/UPower/UPower.conf", UPOWER_CONF.replace("PercentageLow=20", "PercentageLow=5"))
        self.assertEqual(fake.report()["check 5", "battery warnings"][0], "FAIL")
        fake.remove("etc/UPower/UPower.conf")
        self.assertIn("UPower's PercentageLow unset, PercentageCritical unset and PercentageAction unset aren't",
                      fake.report()["check 5", "battery warnings"][1])

    def test_machine_unreadable(self):
        fake = air(self)
        fake.remove("proc/sys/kernel/osrelease")
        fake.write("proc/meminfo", "MemFree: 1 kB\n")
        report = fake.report()
        self.assertEqual(report["machine", "kernel"][0], "FAIL")
        self.assertEqual(report["machine", "memory"][0], "FAIL")

    def test_no_output_on(self):
        fake = air(self)
        fake.commands[NIRI] = json.dumps({"eDP-1": dict(niri_output("eDP-1", "Apple", "Color LCD", 1440, 900), logical=None)})
        self.assertEqual(fake.report()["check 8", "outputs"], ("FAIL", "Niri has no output on"))
        fake.commands[NIRI] = "not json"
        self.assertEqual(fake.report()["check 8", "outputs"][0], "FAIL")

    def test_unreadable_pw_dump(self):
        fake = air(self)
        fake.commands[("pw-dump",)] = "garbage"
        self.assertEqual(fake.report()["check 6", "microphone"], ("FAIL", "pw-dump's answer wasn't JSON"))

    def test_lock_before_sleep(self):
        fake = air(self)
        held = json.loads(INHIBITORS_OUT)
        rows = held["data"][0]
        held["data"][0] = [row for row in rows if row[1] != "swayidle"]
        fake.commands[INHIBITORS] = json.dumps(held)
        self.assertEqual(fake.report()["check 4", "lock before sleep"],
                         ("FAIL", "swayidle holds no delay on sleep: the lid would suspend before Floe's lock shows"))
        held["data"][0] = [["shutdown", "swayidle", "x", "delay", 1000, 920], ["sleep", "swayidle", "x", "block", 1000, 920]]
        fake.commands[INHIBITORS] = json.dumps(held)
        self.assertEqual(fake.report()["check 4", "lock before sleep"][0], "FAIL")
        held["data"][0] = [["shutdown:sleep", "swayidle", "x", "delay", 1000, 920]]
        fake.commands[INHIBITORS] = json.dumps(held)
        self.assertEqual(fake.report()["check 4", "lock before sleep"][0], "PASS")
        fake.commands[INHIBITORS] = "{}"
        self.assertEqual(fake.report()["check 4", "lock before sleep"][0], "FAIL")

    def test_camera_missing_or_off(self):
        fake = air(self)
        fake.link("sys/class/video4linux/video0/device/driver", "../../../bus/usb/drivers/uvcvideo")
        self.assertEqual(fake.report()["check 6", "camera"][0], "FAIL")
        fake.remove("sys/class/video4linux/video0")
        self.assertEqual(fake.report()["check 6", "camera"],
                         ("FAIL", "no FaceTime HD video device; the facetimehd driver is loaded"))
        fake.env["FLOW_AIR_CAMERA"] = "0"
        self.assertEqual(fake.report()["check 6", "camera"][0], "MANUAL")

    def test_no_microphone(self):
        fake = air(self)
        fake.commands[("pw-dump",)] = json.dumps([pw_node(48, "Audio/Sink", "Built-in Audio Analog Stereo")])
        self.assertEqual(fake.report()["check 6", "microphone"], ("FAIL", "PipeWire has no audio source"))

    def test_figma_font_helper(self):
        fake = air(self)
        self.assertEqual(fake.report()["check 7", "font helper"],
                         ("PASS", "flow-figma-agent answers on 127.0.0.1:44950: 2 fonts in 2 files, every font file "
                                  "fontconfig lists"))
        # A variable font's named instances are fonts of one file.
        answer = json.loads(font_files("Inter"))
        file, = answer["fontFiles"]
        answer["fontFiles"][file] *= 3
        fake.urls[FONT_FILES] = (200, json.dumps(answer))
        fake.commands[FC_LIST] = file + "\n"
        self.assertEqual(fake.report()["check 7", "font helper"][1],
                         "flow-figma-agent answers on 127.0.0.1:44950: 3 fonts in 1 file, every font file fontconfig "
                         "lists")
        answer["fontFiles"][file] = answer["fontFiles"][file][:1]
        fake.urls[FONT_FILES] = (200, json.dumps(answer))
        self.assertEqual(fake.report()["check 7", "font helper"][1],
                         "flow-figma-agent answers on 127.0.0.1:44950: 1 font in 1 file, every font file fontconfig "
                         "lists")
        fake.urls[FONT_FILES] = (200, font_files())
        self.assertEqual(fake.report()["check 7", "font helper"], ("FAIL", "flow-figma-agent answers with no fonts"))
        fake.urls[FONT_FILES] = (200, json.dumps({"fontFiles": {file: {"family": "Inter"}}}))
        self.assertEqual(fake.report()["check 7", "font helper"], ("FAIL", "flow-figma-agent answers with no fonts"))
        fake.urls[FONT_FILES] = (200, "<html>")
        self.assertEqual(fake.report()["check 7", "font helper"],
                         ("FAIL", "its answer wasn't a font list (200); flow-figma-agent is unknown: run this in "
                                  "Floe's session, and see systemctl --user status flow-figma-agent"))
        fake.urls[FONT_FILES] = (404, font_files("DejaVu Sans", "Noto Serif"))
        self.assertEqual(fake.report()["check 7", "font helper"][1].split(";")[0], "its answer wasn't a font list (404)")
        del fake.urls[FONT_FILES]
        fake.commands[AGENT_STATE] = "failed\n"
        self.assertEqual(fake.report()["check 7", "font helper"],
                         ("FAIL", "nothing answers on 127.0.0.1:44950; flow-figma-agent is failed: run this in "
                                  "Floe's session, and see systemctl --user status flow-figma-agent"))
        detail = fake.report()["check 7", "a real file"]
        self.assertEqual(detail[0], "MANUAL")
        self.assertIn("Permissions and helpers, Apps on device, choose Connect", detail[1])

    def test_figma_font_helper_against_fontconfig(self):
        fake = air(self)
        # A font installed where the helper doesn't look: in a folder made after it started.
        fake.commands[FC_LIST] = FC_FILES + "/home/u/.local/share/fonts/Mine.OTF\n"
        self.assertEqual(fake.report()["check 7", "font helper"],
                         ("FAIL", "flow-figma-agent doesn't list 1 of fontconfig's 3 font files, "
                                  "/home/u/.local/share/fonts/Mine.OTF among them: log out and in again, as it finds "
                                  "its font folders when it starts"))
        del fake.commands[FC_LIST]
        self.assertEqual(fake.report()["check 7", "font helper"],
                         ("FAIL", "fontconfig's own list couldn't be read (127)"))

    def test_figma_fonts_off(self):
        fake = air(self)
        fake.env["FLOW_AIR_FIGMA_FONTS"] = "0"
        self.assertEqual(fake.report()["check 7", "font helper"],
                         ("MANUAL", "services.flow.figmaFonts.enable is off: turn it on for this machine's fonts in Figma"))
        del fake.env["FLOW_AIR_FIGMA_FONTS"]
        self.assertEqual(fake.report()["check 7", "font helper"][0], "MANUAL")

    def test_lid_settings(self):
        fake = air(self)
        fake.commands[LOGIND] = 's "ignore"\ns ""\ns "ignore"\nt 20000000\n'
        detail = fake.report()["check 4", "lid and suspend"]
        self.assertEqual(detail[0], "FAIL")
        self.assertTrue(detail[1].startswith("closing the lid does 'ignore', not a suspend; on power it does 'ignore'."))
        fake.commands[LOGIND] = 's "suspend"\ns "lock"\ns "ignore"\nt 20000000\n'
        self.assertTrue(fake.report()["check 4", "lid and suspend"][1].startswith("on power it does 'lock'."))
        fake.commands[LOGIND] = 's "hybrid-sleep"\ns ""\ns "ignore"\nt 20000000\n'
        self.assertEqual(fake.report()["check 4", "lid and suspend"][0], "PASS")
        fake.commands[LOGIND] = 's "suspend"\ns ""\ns "ignore"\nt 19999999\n'
        self.assertEqual(fake.report()["check 4", "lid and suspend"][0], "FAIL")
        fake.commands[LOGIND] = 's "suspend"\ns ""\ns "ignore"\nt 5000000\n'
        self.assertTrue(fake.report()["check 4", "lid and suspend"][1].startswith(
            "logind waits 5 s for the lock, not 20."))
        fake.commands[LOGIND] = 's "suspend"\ns ""\ns "ignore"\nt 20000000\n'
        fake.commands[CAN_SUSPEND] = 's "maybe" "twice"\n'
        self.assertEqual(fake.report()["check 4", "lid and suspend"], ("FAIL", "logind's answer wasn't understood"))
        fake.commands[CAN_SUSPEND] = 's "na"\n'
        self.assertTrue(fake.report()["check 4", "lid and suspend"][1].startswith("logind may not suspend (na)."))

    def test_nothing_installed(self):
        fake = air(self)
        fake.commands.clear()
        report = fake.report()
        for key in [("check 5", "Wi-Fi device"), ("check 5", "Wi-Fi connection"), ("check 5", "battery"),
                    ("check 6", "microphone"), ("check 8", "outputs"), ("check 4", "lid and suspend")]:
            self.assertEqual(report[key][0], "FAIL", key)
        self.assertEqual(report["check 5", "Wi-Fi device"][1], "nmcli isn't installed")
        self.assertEqual(report["check 4", "lid and suspend"][1], "busctl failed (127): is logind running?")
        self.assertEqual(report["check 4", "lock before sleep"], ("FAIL", "busctl failed (127): is logind running?"))


class RunCommandTest(unittest.TestCase):
    """The commands' exit status, as the report and the flake's build check read it: 127 for one that isn't installed."""

    def test_output_and_status(self):
        self.assertEqual(air_check.run_command([sys.executable, "-c", "print('out'); import sys; sys.exit(3)"]), (3, "out\n"))

    def test_not_installed(self):
        self.assertEqual(air_check.run_command(["/no-such-folder/no-such-command"]), (127, ""))

    def test_hanging(self):
        self.assertEqual(air_check.run_command([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2), (124, ""))


class HttpGetTest(unittest.TestCase):
    """http_get, as the report reads the font helper with it: status 0 when nothing answers."""

    def test_answer_error_and_nothing(self):
        import http.server
        import threading

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"fontFiles": {}}' if self.path == "/ok" else b""
                self.send_response(200 if self.path == "/ok" else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        self.assertEqual(air_check.http_get(f"http://127.0.0.1:{port}/ok"), (200, '{"fontFiles": {}}'))
        self.assertEqual(air_check.http_get(f"http://127.0.0.1:{port}/missing"), (404, ""))
        # A proxy in the environment isn't asked for this machine's own port. In a process of its own: urllib keeps the
        # proxies it first read for the whole process.
        env = {**os.environ, "http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "no_proxy": "",
               "NO_PROXY": "", "PYTHONPATH": str(Path(air_check.__file__).parent)}
        done = subprocess.run([sys.executable, "-c", "import air_check, sys; print(air_check.http_get(sys.argv[1]))",
                               f"http://127.0.0.1:{port}/ok"], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.strip(), str((200, '{"fontFiles": {}}')), done.stderr)
        # Nothing listening: a port held, and never listened on.
        held = socket.socket()
        self.addCleanup(held.close)
        held.bind(("127.0.0.1", 0))
        self.assertEqual(air_check.http_get(f"http://127.0.0.1:{held.getsockname()[1]}/ok", timeout=1), (0, ""))

    def test_not_http(self):
        import threading

        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        listener.listen()

        def answer():
            conn, _ = listener.accept()
            with conn:
                conn.recv(1024)
                conn.sendall(b"SSH-2.0-OpenSSH_9.9\r\n")

        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        self.assertEqual(air_check.http_get(f"http://127.0.0.1:{listener.getsockname()[1]}/ok", timeout=2), (0, ""))
        thread.join(5)


class GuestTest(unittest.TestCase):
    """The UTM guest's state: FAIL for what a virtual machine lacks, the rest read as it is."""

    def test_guest(self):
        fake = FakeMachine(GUEST_FILES, GUEST_LINKS, GUEST_COMMANDS)
        self.addCleanup(fake.close)
        report = fake.report()
        self.assertEqual(report["check 7", "font helper"][0], "PASS")
        self.assertEqual({key for key, status in statuses(report).items() if status == "FAIL"}, {
            ("machine", "model"), ("machine", "chip"), ("machine", "GPU driver"), ("machine", "Wi-Fi chip"),
            ("check 5", "wl driver"), ("check 5", "Wi-Fi device"), ("check 5", "Wi-Fi connection"),
            ("check 5", "battery"), ("check 6", "camera"), ("check 6", "microphone")})
        self.assertEqual(report["machine", "model"][1], "QEMU Virtual Machine, not a MacBook Air")
        self.assertEqual(report["machine", "GPU driver"][1],
                         "simple-framebuffer, virtio-pci (1af4:1050); the Air's Intel graphics use i915")
        self.assertEqual(report["check 1", "booted generation"],
                         ("PASS", f"224, since switched to {GUEST} ({GUEST_BOOTED})"))
        self.assertEqual(report["check 1", "EFI fallback loader"],
                         ("PASS", "/boot/EFI/BOOT/BOOTAA64.EFI is systemd-boot; "
                                  "this boot started \\EFI\\systemd\\systemd-bootaa64.efi"))
        self.assertEqual(report["check 5", "Wi-Fi device"][1], "NetworkManager has none")
        self.assertEqual(report["check 6", "camera"][1], "no FaceTime HD video device; the facetimehd driver is not loaded")
        self.assertEqual(report["check 8", "outputs"],
                         ("PASS", "2 on: Virtual-1 1280x800 at scale 1, Virtual-2 1024x768 at scale 1"))
        self.assertEqual(report["check 4", "lid and suspend"][0], "PASS")


if __name__ == "__main__":
    unittest.main()
