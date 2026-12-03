"""The accessibility bus takes its registry down with it (modules/flow.nix).

at-spi2-registryd is started by the accessibility bus as a transient unit of its own, outside the bus's unit, and
does not exit when its bus goes. Without a stop hook on the bus's unit every bus restart leaves one more registry
running in a user manager that outlives the session. The guest showed 15 after 10 hours (2026-12-03).

This polices the module's source text only; the behaviour was shown on the guest (PR description).
"""
import re
import unittest
from pathlib import Path

NIX = (Path(__file__).resolve().parents[1] / "modules/flow.nix").read_text()


class RegistryStopsWithBusTest(unittest.TestCase):
    def hook(self):
        found = re.search(r'systemd\.user\.services\.at-spi-dbus-bus\.serviceConfig\.ExecStopPost\s*=\s*"([^"]*)";', NIX)
        self.assertIsNotNone(found, "the bus's unit has no ExecStopPost: its registry outlives it")
        return found.group(1)

    def test_stop_hook_stops_the_registry_units(self):
        hook = self.hook()
        self.assertRegex(hook, r"systemctl --user stop ")
        # The transient unit is named dbus-<client's unique name>-org.a11y.atspi.Registry@<n>.service.
        pattern = re.search(r"stop '([^']+)'", hook).group(1)
        regex = re.compile("^" + re.escape(pattern).replace(r"\*", ".*") + "$")
        self.assertTrue(regex.match("dbus-:1.1023-org.a11y.atspi.Registry@0.service"))
        self.assertFalse(regex.match("dbus-broker.service"))
        self.assertFalse(regex.match("dbus-:1.5-org.freedesktop.Notifications@0.service"))

    def test_a_missing_registry_does_not_fail_the_bus_unit(self):
        # The "-" prefix keeps a failing systemctl (user manager shutting down) from failing the bus unit's stop.
        self.assertTrue(self.hook().startswith("-"))


if __name__ == "__main__":
    unittest.main()
