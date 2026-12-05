"""Displays & Docks status reader (session/displays.py) on fake sysfs trees and fake commands."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import displays


def niri_output(name, make="Unknown", model="Unknown", mode=(1280, 800, 60000), scale=1.0, enabled=True):
    return {"name": name, "make": make, "model": model, "serial": None,
            "modes": [{"width": mode[0], "height": mode[1], "refresh_rate": mode[2], "is_preferred": True}],
            "current_mode": 0 if enabled else None,
            "logical": {"x": 0, "y": 0, "width": mode[0], "height": mode[1], "scale": scale, "transform": "Normal"} if enabled else None}


class FakeSystem:
    """A sysfs tree in a temporary directory, and the commands the reader runs."""

    def __init__(self, root):
        self.root = Path(root)
        self.niri = {}
        self.niri_code = 0
        self.niri_text = None
        self.service = "LoadState=not-found\nActiveState=inactive\n"
        self.service_code = 0
        self.calls = []

    def write(self, path, text):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def card(self, card, driver, *connectors):
        """A DRM card whose device's driver link names ``driver``, with connectors given as (name, status)."""
        device = self.root / "devices" / "fake" / card
        device.mkdir(parents=True, exist_ok=True)
        if driver:
            target = self.root / "bus" / "drivers" / driver
            target.mkdir(parents=True, exist_ok=True)
            os.symlink(target, device / "driver")
        drm = self.root / "class" / "drm"
        drm.mkdir(parents=True, exist_ok=True)
        (drm / card).mkdir(exist_ok=True)
        os.symlink(device, drm / card / "device")
        for name, state in connectors:
            self.write(f"class/drm/{card}-{name}/status", state + "\n")
            self.write(f"class/drm/{card}-{name}/enabled", "enabled\n" if state == "connected" else "disabled\n")

    def evdi(self, version="1.15.1", count=0, where="devices"):
        (self.root / "module" / "evdi" / "parameters").mkdir(parents=True, exist_ok=True)
        if version is not None:
            self.write(f"{'devices/evdi' if where == 'devices' else 'module/evdi'}/version", version + "\n")
        self.write("devices/evdi/count", f"{count}\n")

    def usb(self, path, vendor, product_id="0001", product="", busnum=1, devnum=2, speed="480", manufacturer=""):
        base = f"bus/usb/devices/{path}"
        self.write(f"{base}/idVendor", vendor + "\n")
        self.write(f"{base}/idProduct", product_id + "\n")
        if product:
            self.write(f"{base}/product", product + "\n")
        if manufacturer:
            self.write(f"{base}/manufacturer", manufacturer + "\n")
        self.write(f"{base}/busnum", f"{busnum}\n")
        self.write(f"{base}/devnum", f"{devnum}\n")
        self.write(f"{base}/speed", speed + "\n")
        # Its interface, which is no device of its own.
        self.write(f"{base}:1.0/bInterfaceClass", "ff\n")

    def service_on(self, active=False):
        self.service = f"LoadState=loaded\nActiveState={'active' if active else 'inactive'}\n"

    def run(self, argv):
        self.calls.append(argv)
        if argv[:3] == ["niri", "msg", "-j"]:
            return self.niri_code, self.niri_text if self.niri_text is not None else json.dumps(self.niri)
        if argv[0] == "systemctl":
            return self.service_code, self.service
        raise AssertionError(f"unexpected command {argv}")

    def status(self, env=None, **kwargs):
        return displays.status(str(self.root), run=self.run, env={} if env is None else env, **kwargs)


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sys = FakeSystem(self.tmp.name)

    def guest(self):
        """The UTM guest as it was on 2026-12-05: a firmware framebuffer and virtio-gpu with two connectors."""
        self.sys.card("card0", "simple-framebuffer", ("Unknown-1", "connected"))
        self.sys.card("card1", "virtio-pci", ("Virtual-1", "connected"), ("Virtual-2", "disconnected"))
        self.sys.niri = {"Virtual-1": niri_output("Virtual-1", "Red Hat, Inc.", "QEMU Monitor", (1280, 800, 118150)),
                         "Unknown-1": niri_output("Unknown-1", mode=(800, 600, 60000), enabled=False)}

    def test_no_evdi(self):
        self.guest()
        got = self.sys.status(env={"FLOW_DISPLAYLINK": "0"})
        dl = got["displaylink"]
        self.assertEqual(dl["evdi"], {"loaded": False, "version": "", "devices": None})
        self.assertEqual((dl["switch"], dl["docks"], dl["cards"], dl["problem"], dl["in_use"]), (False, [], [], "", False))
        self.assertEqual(dl["service"], {"installed": False, "active": False, "state": "", "known": True})
        self.assertEqual([(c["card"], c["connector"], c["connected"], c["driver"], c["backend"]) for c in got["connectors"]],
                         [("card0", "Unknown-1", True, "simple-framebuffer", "native"),
                          ("card1", "Virtual-1", True, "virtio-pci", "virtual"),
                          ("card1", "Virtual-2", False, "virtio-pci", "virtual")])
        virtual = next(o for o in got["outputs"] if o["name"] == "Virtual-1")
        self.assertEqual(virtual, {"name": "Virtual-1", "make": "Red Hat, Inc.", "model": "QEMU Monitor",
                                   "mode": {"width": 1280, "height": 800, "refresh": 118.15}, "scale": 1.0,
                                   "enabled": True, "card": "card1", "backend": "virtual"})
        off = next(o for o in got["outputs"] if o["name"] == "Unknown-1")
        self.assertEqual((off["enabled"], off["mode"], off["scale"], off["backend"]), (False, None, None, "native"))
        self.assertEqual(got["niri_error"], "")

    def test_evdi_loaded_with_no_device(self):
        self.guest()
        self.sys.evdi(count=0)
        dl = self.sys.status(env={"FLOW_DISPLAYLINK": "1"})["displaylink"]
        self.assertEqual(dl["evdi"], {"loaded": True, "version": "1.15.1", "devices": 0})
        # The switch is on and nothing is plugged in: a stopped service is how udev leaves it, not a problem.
        self.assertEqual((dl["switch"], dl["cards"], dl["docks"], dl["problem"]), (True, [], [], ""))

    def test_evdi_version_where_older_versions_put_it(self):
        self.sys.evdi(version="1.14.4", where="module")
        self.assertEqual(self.sys.status()["displaylink"]["evdi"]["version"], "1.14.4")

    def test_switch_on_but_evdi_not_loaded_wants_a_restart(self):
        self.guest()
        self.sys.service_on()
        dl = self.sys.status(env={"FLOW_DISPLAYLINK": "1"})["displaylink"]
        self.assertEqual(dl["problem"], "evdi-missing")

    def test_dock_with_the_switch_off(self):
        self.guest()
        self.sys.usb("1-2", "17e9", "6006", "Dell Universal Dock D6000", busnum=1, devnum=7, speed="5000", manufacturer="DisplayLink")
        self.sys.usb("1-1", "0627", "0001", "QEMU USB Tablet", busnum=1, devnum=2)
        dl = self.sys.status(env={"FLOW_DISPLAYLINK": "0"})["displaylink"]
        self.assertEqual(dl["docks"], [{"path": "1-2", "product_id": "6006", "product": "Dell Universal Dock D6000",
                                        "manufacturer": "DisplayLink", "speed": "USB 3 · 5 Gbit/s", "plug": "1:7"}])
        self.assertEqual((dl["switch"], dl["problem"], dl["in_use"]), (False, "driver-off", False))

    def test_dock_with_the_switch_on_and_the_service_stopped(self):
        self.guest()
        self.sys.evdi()
        self.sys.service_on(active=False)
        self.sys.usb("2-1", "17E9", "4307", "USB3.0 Hub", busnum=2, devnum=3)
        dl = self.sys.status(env={"FLOW_DISPLAYLINK": "1"})["displaylink"]
        self.assertEqual((dl["docks"][0]["product"], dl["service"]["state"], dl["problem"]), ("USB3.0 Hub", "inactive", "service-stopped"))
        self.sys.service_on(active=True)
        self.assertEqual(self.sys.status(env={"FLOW_DISPLAYLINK": "1"})["displaylink"]["problem"], "")

    def test_driver_installed_outside_flow_is_no_switch_problem(self):
        """A machine that turned DisplayLink on itself (no Flow switch): its service is there, so no advice to switch it on."""
        self.sys.evdi()
        self.sys.service_on(active=True)
        self.sys.usb("1-2", "17e9", product="Dock")
        dl = self.sys.status(env={"FLOW_DISPLAYLINK": "0"})["displaylink"]
        self.assertEqual((dl["switch"], dl["service"]["installed"], dl["problem"]), (False, True, ""))

    def test_systemctl_that_does_not_answer_gives_no_driver_advice(self):
        self.sys.usb("1-2", "17e9", product="Dock")
        self.sys.service_code = None
        dl = self.sys.status(env={})["displaylink"]
        self.assertEqual((dl["service"]["known"], dl["switch"], dl["problem"]), (False, None, ""))

    def test_evdi_card_with_a_connected_connector(self):
        self.guest()
        self.sys.evdi(count=1)
        self.sys.service_on(active=True)
        self.sys.card("card2", "evdi", ("DVI-I-1", "connected"))
        self.sys.usb("1-2", "17e9", product="DisplayLink Dock")
        self.sys.niri["DVI-I-1"] = niri_output("DVI-I-1", "Dell Inc.", "DELL U2720Q", (3840, 2160, 59997), scale=1.5)
        got = self.sys.status(env={"FLOW_DISPLAYLINK": "1"})
        dl = got["displaylink"]
        self.assertEqual((dl["cards"], dl["problem"], dl["in_use"], dl["evdi"]["devices"]), (["card2"], "", True, 1))
        dock = next(o for o in got["outputs"] if o["name"] == "DVI-I-1")
        self.assertEqual((dock["card"], dock["backend"], dock["scale"], dock["mode"]),
                         ("card2", "displaylink", 1.5, {"width": 3840, "height": 2160, "refresh": 60.0}))
        self.assertIn({"card": "card2", "connector": "DVI-I-1", "connected": True, "driver": "evdi", "backend": "displaylink"},
                      got["connectors"])

    def test_an_output_niri_turned_off_on_an_evdi_card_is_not_in_use(self):
        self.sys.evdi(count=1)
        self.sys.card("card2", "evdi", ("DVI-I-1", "connected"))
        self.sys.niri = {"DVI-I-1": niri_output("DVI-I-1", "Dell Inc.", "P2419H", enabled=False)}
        got = self.sys.status()
        self.assertEqual((got["outputs"][0]["backend"], got["outputs"][0]["enabled"], got["displaylink"]["in_use"]),
                         ("displaylink", False, False))

    def test_the_switch_on_counts_as_installed_when_systemctl_does_not_answer(self):
        self.sys.service_code = None
        self.assertEqual(self.sys.status(env={"FLOW_DISPLAYLINK": "1"})["displaylink"]["problem"], "evdi-missing")
        self.assertEqual(self.sys.status(env={"FLOW_DISPLAYLINK": "0"})["displaylink"]["problem"], "")

    def test_evdi_card_without_a_display_is_not_in_use(self):
        self.sys.evdi(count=1)
        self.sys.card("card2", "evdi", ("DVI-I-1", "disconnected"))
        dl = self.sys.status()["displaylink"]
        self.assertEqual((dl["cards"], dl["in_use"]), (["card2"], False))

    def test_mixed_built_in_and_displaylink_outputs(self):
        """A laptop: its panel and HDMI on the GPU, and one Niri output whose connector name, DVI-I-1, is on two EVDI cards.

        Niri's JSON is keyed by output name, so two monitors whose connectors share a name cannot be shown here; what Niri
        does with them needs a real pair of docks."""
        self.sys.card("card0", "i915", ("eDP-1", "connected"), ("HDMI-A-1", "connected"))
        self.sys.card("card1", "evdi", ("DVI-I-1", "connected"))
        self.sys.card("card2", "evdi", ("DVI-I-1", "connected"))
        self.sys.evdi(count=2)
        self.sys.service_on(active=True)
        self.sys.niri = {"eDP-1": niri_output("eDP-1", "BOE", "0x0BCA", (2256, 1504, 60000), scale=1.5),
                         "HDMI-A-1": niri_output("HDMI-A-1", "LG", "27UL850", (3840, 2160, 60000)),
                         "DVI-I-1": niri_output("DVI-I-1", "Dell Inc.", "P2419H", (1920, 1080, 60000))}
        got = self.sys.status(env={"FLOW_DISPLAYLINK": "1"})
        by_name = {o["name"]: o for o in got["outputs"]}
        self.assertEqual({n: (o["card"], o["backend"]) for n, o in by_name.items()},
                         {"eDP-1": ("card0", "native"), "HDMI-A-1": ("card0", "native"), "DVI-I-1": (None, "displaylink")})
        self.assertEqual((got["displaylink"]["cards"], got["displaylink"]["in_use"]), (["card1", "card2"], True))

    def test_a_name_on_two_cards_prefers_the_connected_one(self):
        self.sys.card("card0", "i915", ("DP-1", "disconnected"))
        self.sys.card("card1", "evdi", ("DP-1", "connected"))
        self.sys.niri = {"DP-1": niri_output("DP-1")}
        out = self.sys.status()["outputs"][0]
        self.assertEqual((out["card"], out["backend"]), ("card1", "displaylink"))

    def test_malformed_files(self):
        self.sys.card("card0", None, ("eDP-1", "connected"))          # no driver link
        self.sys.card("card1", "i915", ("DP-1", "weird"))             # an unexpected status
        self.sys.write("class/drm/card1-DP-2/enabled", "enabled\n")   # no status file at all
        self.sys.write("class/drm/renderD128/dev", "226:128\n")       # no connector
        self.sys.evdi(version=None)
        self.sys.write("devices/evdi/count", "many\n")
        self.sys.usb("1-2", "17e9")
        self.sys.write("bus/usb/devices/1-2/busnum", "\x00\xff")
        self.sys.write("bus/usb/devices/1-3/idProduct", "0001\n")    # no vendor
        self.sys.write("bus/usb/devices/1-3/idVendor", "")
        self.sys.service = "garbage without equals\nLoadState\n"
        self.sys.niri = {"eDP-1": {"name": "eDP-1", "make": 3, "modes": "none", "current_mode": 7, "logical": "yes"},
                         "DP-1": "not an object",
                         "DP-2": {"modes": [{"width": "wide"}], "current_mode": 0,
                                  "logical": {"scale": "big"}}}
        got = self.sys.status()
        self.assertEqual([(c["connector"], c["connected"], c["driver"], c["backend"]) for c in got["connectors"]],
                         [("eDP-1", True, None, "unknown"), ("DP-1", None, "i915", "native"), ("DP-2", None, "i915", "native")])
        self.assertEqual([(o["name"], o["make"], o["mode"], o["scale"], o["enabled"]) for o in got["outputs"]],
                         [("DP-2", "", None, None, True), ("eDP-1", "", None, None, False)])
        dl = got["displaylink"]
        self.assertEqual(dl["evdi"], {"loaded": True, "version": "", "devices": None})
        self.assertEqual([(d["path"], d["plug"], d["product"]) for d in dl["docks"]], [("1-2", "1-2", "")])
        self.assertEqual(dl["service"]["installed"], False)

    def test_niri_that_does_not_answer(self):
        self.guest()
        self.sys.niri_code = 1
        got = self.sys.status()
        self.assertEqual((got["outputs"], got["niri_error"]), ([], "Niri did not list its outputs"))
        self.sys.niri_code, self.sys.niri_text = 0, "[1, 2]"
        self.assertEqual(self.sys.status()["niri_error"], "Niri did not list its outputs")
        self.sys.niri_text = "{"
        self.assertEqual(self.sys.status()["niri_error"], "Niri did not list its outputs")

    def test_no_drm_or_usb_at_all(self):
        got = self.sys.status()
        self.assertEqual((got["connectors"], got["displaylink"]["docks"]), ([], []))

    def test_test_only_usb_root_and_no_service(self):
        """The smoke's dock: a fake USB tree read in place of sysfs, and dlm.service reported as not installed."""
        self.guest()
        self.sys.service_on(active=True)
        fake = Path(self.tmp.name) / "fake-usb"
        (fake / "9-9").mkdir(parents=True)
        (fake / "9-9" / "idVendor").write_text("17e9\n")
        (fake / "9-9" / "product").write_text("Flow test dock\n")
        dl = self.sys.status(env={"FLOW_DISPLAYLINK": "0"}, usb_root=str(fake), no_service=True)["displaylink"]
        self.assertEqual(([d["product"] for d in dl["docks"]], dl["service"]["installed"], dl["problem"]),
                         (["Flow test dock"], False, "driver-off"))
        self.assertFalse(any(c[0] == "systemctl" for c in self.sys.calls))

    def test_switch_from_the_environment(self):
        self.assertEqual([displays.switch_from(e) for e in ({}, {"FLOW_DISPLAYLINK": "1"}, {"FLOW_DISPLAYLINK": "0"}, {"FLOW_DISPLAYLINK": ""})],
                         [None, True, False, False])

    def test_main_prints_one_json_object_and_refuses_unknown_arguments(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(displays.main(["--no-such"]), 2)
        self.assertIn("error", json.loads(out.getvalue()))


if __name__ == "__main__":
    unittest.main()
