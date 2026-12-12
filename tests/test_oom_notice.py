"""systemd-oomd's kills, named for the shell (session/oom_notice.py), and the controller that watches them
(session/flow_controller.py; ADR-0019)."""
import os
import subprocess
from pathlib import Path
import sys
import textwrap
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
# After session/: tests/pin_store.py must not stand in for session/pin_store.py.
sys.path.append(str(Path(__file__).parent))
import flow_controller as fc  # noqa: E402
import oom_notice  # noqa: E402
from test_flow_controller import ControllerCase  # noqa: E402

UID = 1000
APPS = "/user.slice/user-1000.slice/user@1000.service/app.slice"
# As gdbus monitor printed it in the test guest (systemd 262, GLib 2.90).
GUEST_LINE = ("/org/freedesktop/oom1: org.freedesktop.oom1.Manager.Killed ('/user.slice/user-1000.slice/user@1000.service/"
              "flowtest.slice/flowtest-mp.slice/app-flowtest-hog-1007169.scope', 'memory-pressure')")


def line(cgroup, reason="memory-pressure"):
    escaped = cgroup.replace("\\", "\\\\").replace("'", "\\'")
    return f"/org/freedesktop/oom1: org.freedesktop.oom1.Manager.Killed ('{escaped}', '{reason}')"


class ParseTest(unittest.TestCase):
    def test_the_guest_line_parses(self):
        self.assertEqual(oom_notice.parse_killed(GUEST_LINE),
                         ("/user.slice/user-1000.slice/user@1000.service/flowtest.slice/flowtest-mp.slice/"
                          "app-flowtest-hog-1007169.scope", "memory-pressure"))

    def test_other_lines_are_not_kills(self):
        for text in ("Monitoring signals from all objects owned by org.freedesktop.oom1",
                     "The name org.freedesktop.oom1 is owned by :1.0",
                     "/org/freedesktop/oom1: org.freedesktop.DBus.Properties.PropertiesChanged ('x', {}, @as [])", ""):
            with self.subTest(text=text):
                self.assertIsNone(oom_notice.parse_killed(text))

    def test_gvariant_escapes_are_undone(self):
        # A D-Bus-started app's slice holds backslashes, which GVariant's text form doubles.
        cgroup = APPS + r"/app-dbus\x2d:1.2\x2dorg.gnome.Nautilus.slice/dbus-:1.2-org.gnome.Nautilus@0.service"
        self.assertEqual(oom_notice.parse_killed(line(cgroup)), (cgroup, "memory-pressure"))
        self.assertEqual(oom_notice.parse_killed(line(APPS + "/it's.scope", "memory-used")), (APPS + "/it's.scope", "memory-used"))
        self.assertEqual(oom_notice.parse_killed('x org.freedesktop.oom1.Manager.Killed ("/a\'b", "memory-used")'), ("/a'b", "memory-used"))


class NameTest(unittest.TestCase):
    def test_units_name_their_apps(self):
        cases = {
            "app-flow-org.mozilla.firefox-1a2b3c4d.scope": "org.mozilla.firefox",  # Flow's launch
            r"app-flow-gnome\x2dcontrol\x2dcenter-0000abcd.scope": "gnome-control-center",
            "app-niri-foot-1234.scope": "foot",  # Niri's spawn
            "app-flatpak-org.gnome.Calculator-5678.scope": "org.gnome.Calculator",
            "app-foot-99.scope": "foot",  # no launcher named
            "app-gnome-org.gnome.Nautilus@1a2b.service": "org.gnome.Nautilus",
            "app-org.gnome.Nautilus@1a2b.service": "org.gnome.Nautilus",
            "dbus-:1.2-org.gnome.Nautilus@0.service": "org.gnome.Nautilus",
            "xdg-desktop-portal-gnome.service": "xdg-desktop-portal-gnome",
            "run-p1007329-i1007330.scope": None,  # systemd-run with no name
            "app-a-b-c-d-e.scope": None,  # not the convention's shape
            "dbus-:1.2-org.a11y.atspi.Registry@0.service": "org.a11y.atspi.Registry",
            "app.slice": None,
            "getty@tty1.service": None,
        }
        for unit, app_id in cases.items():
            with self.subTest(unit=unit):
                self.assertEqual(oom_notice.app_id_of(unit), app_id)

    def test_a_kill_in_this_users_app_slice_is_a_notice(self):
        names = {"org.mozilla.firefox": "Firefox"}.get
        self.assertEqual(oom_notice.notice(APPS + "/app-flow-org.mozilla.firefox-1a2b3c4d.scope", "memory-pressure", UID, names),
                         {"app": "Firefox", "app_id": "org.mozilla.firefox", "unit": "app-flow-org.mozilla.firefox-1a2b3c4d.scope",
                          "reason": "memory-pressure"})
        # No desktop entry: not named by its id (a helper's id means nothing to the user); the shell says "An app".
        self.assertEqual(oom_notice.notice(APPS + "/app-niri-hog-1.scope", "memory-pressure", UID, names),
                         {"app": None, "app_id": "hog", "unit": "app-niri-hog-1.scope", "reason": "memory-pressure"})
        self.assertIsNone(oom_notice.notice(APPS + "/dbus-:1.2-org.a11y.atspi.Registry@0.service", "memory-used", UID,
                                            names)["app"])
        # Nothing to name it by: the shell says "An app".
        self.assertEqual(oom_notice.notice(APPS + "/run-p1-i2.scope", "memory-pressure", UID, names),
                         {"app": None, "app_id": None, "unit": "run-p1-i2.scope", "reason": "memory-pressure"})
        # The leaf's own name first, its slice's after.
        nested = APPS + r"/app-dbus\x2d:1.2\x2dorg.gnome.Nautilus.slice/dbus-:1.2-org.gnome.Nautilus@0.service"
        self.assertEqual(oom_notice.notice(nested, "memory-pressure", UID, {"org.gnome.Nautilus": "Files"}.get)["app"], "Files")

    def test_kills_elsewhere_are_not_this_users_apps(self):
        for cgroup in ("/user.slice/user-1001.slice/user@1001.service/app.slice/app-niri-foot-1.scope",  # another user
                       "/user.slice/user-1000.slice/user@1000.service/session.slice/niri.service",  # never, but not an app
                       "/user.slice/user-1000.slice/user@1000.service/app.slice",  # the slice itself, empty by then
                       "/user.slice/user-1000.slice/user@1000.service/app.slice/",
                       "/system.slice/foo.service",
                       "/user.slice/user-10000.slice/user@10000.service/app.slice/app-niri-foot-1.scope"):
            with self.subTest(cgroup=cgroup):
                self.assertIsNone(oom_notice.notice(cgroup, "memory-pressure", UID))


FAKE_MONITOR = textwrap.dedent("""\
    import sys, time
    print("Monitoring signals from all objects owned by org.freedesktop.oom1", flush=True)
    split = sys.argv[3:] == ["split"]  # each line in two writes, apart, as a pipe may deliver it
    for line in open(sys.argv[1]):
        if split:
            sys.stdout.write(line[:len(line) // 2])
            sys.stdout.flush()
            time.sleep(0.2)
            line = line[len(line) // 2:]
        sys.stdout.write(line)
    sys.stdout.flush()
    time.sleep(float(sys.argv[2]))
    """)


class WatchTest(ControllerCase):
    """The controller runs the watcher, sends each kill of this user's to watching clients, and restarts the watcher."""

    def monitor(self, lines, linger=30.0, split=False):
        script, feed = self.tmp / "fake_monitor.py", self.tmp / "feed.txt"
        script.write_text(FAKE_MONITOR)
        feed.write_text("".join(text + "\n" for text in lines))
        self.controller.oom_command = [sys.executable, str(script), str(feed), str(linger), *(["split"] if split else [])]
        self.addCleanup(lambda: self.controller.oom is not None and self.controller.oom_ended(time.monotonic()))

    def test_each_kill_of_this_users_apps_reaches_watchers(self):
        uid = os.getuid()
        apps = f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice"
        self.monitor([line(f"{apps}/app-flow-hog-0badcafe.scope"),
                      line(f"/user.slice/user-{uid + 1}.slice/user@{uid + 1}.service/app.slice/app-niri-x-1.scope"),
                      line(f"{apps}/run-p1-i2.scope")])
        self.ask({"watch": True})
        seen = self.wait_until(lambda seen: sum("oom_killed" in m for m in seen) >= 2)
        self.assertEqual([m["oom_killed"] for m in seen if "oom_killed" in m],
                         [{"app": None, "app_id": "hog", "unit": "app-flow-hog-0badcafe.scope", "reason": "memory-pressure"},
                          {"app": None, "app_id": None, "unit": "run-p1-i2.scope", "reason": "memory-pressure"}])
        self.assertTrue(self.controller.oom is not None and self.controller.oom.poll() is None)
        self.ask({"get": "stats"})
        [reply] = [m["reply"] for m in self.wait_until(lambda seen: any("reply" in m for m in seen)) if "reply" in m]
        self.assertTrue(reply["oom_watching"])
        self.assertEqual([n["unit"] for _, n in reply["oom_notices"]], ["app-flow-hog-0badcafe.scope", "run-p1-i2.scope"])

    def test_a_kill_is_a_crash_in_the_daily_log_with_its_place(self):
        uid = os.getuid()
        self.monitor([line(f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/app-flow-hog-0badcafe.scope")])
        self.controller.trial = True
        self.controller.trial_state = lambda result: None  # the places below stand
        self.controller.unit_places = {"app-flow-hog-0badcafe.scope": [("Hog", "p"), ("Hog + Foot", "q")],
                                       "app-flow-hog-0ther.scope": [("Hog", "r")]}  # another launch of the app
        with patch.dict(os.environ, {"FLOW_TRIAL_LOG": "1"}):
            self.ask({"watch": True})
            self.wait_until(lambda seen: any("oom_killed" in m for m in seen))
        import trial_log
        crashes = [e for d in trial_log.days() for e in trial_log.read_day(d) if e["kind"] == "app-crash"]
        self.assertEqual([(e["app"], e["signal"], e["place"], e["pin"]) for e in crashes],
                         [("hog", "systemd-oomd", "Hog", "p"), ("hog", "systemd-oomd", "Hog + Foot", "q")])
        self.assertEqual(len({e["t"] for e in crashes}), 1)  # one kill

    def test_the_app_is_named_by_its_desktop_entry(self):
        uid = os.getuid()
        apps = self.tmp / "data/applications"
        apps.mkdir(parents=True)
        (apps / "org.example.Hog.desktop").write_text("[Desktop Entry]\nName=Memory Hog\nExec=hog\n")
        fc.spaces.app_name.cache_clear()
        self.addCleanup(fc.spaces.app_name.cache_clear)
        with patch.dict(os.environ, {"XDG_DATA_HOME": str(self.tmp / "data"), "XDG_DATA_DIRS": str(self.tmp / "none")}):
            self.monitor([line(f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/app-flow-org.example.Hog-12345678.scope")])
            self.ask({"watch": True})
            seen = self.wait_until(lambda seen: any("oom_killed" in m for m in seen))
        self.assertEqual([m["oom_killed"]["app"] for m in seen if "oom_killed" in m], ["Memory Hog"])

    def test_a_watcher_that_ends_is_started_again_later(self):
        self.monitor([], linger=0)
        with patch.object(fc, "OOM_RETRY", 0.3):
            self.ask({"watch": True})
            self.wait_until(lambda _: self.controller.oom_ends >= 1 and self.controller.oom is None)
            ended = time.monotonic()
            self.wait_until(lambda _: self.controller.oom is not None)
            self.assertGreaterEqual(time.monotonic() - ended, 0.2)
            # Ending again soon after waits twice as long.
            self.wait_until(lambda _: self.controller.oom_ends >= 2 and self.controller.oom is None)
            self.assertAlmostEqual(self.controller.oom_retry - time.monotonic(), 0.6, delta=0.15)

    def test_a_line_that_comes_in_two_reads_is_read_whole(self):
        uid = os.getuid()
        self.monitor([line(f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/app-flow-hog-0badcafe.scope")], split=True)
        self.ask({"watch": True})
        seen = self.wait_until(lambda seen: any("oom_killed" in m for m in seen))
        self.assertEqual([m["oom_killed"]["unit"] for m in seen if "oom_killed" in m], ["app-flow-hog-0badcafe.scope"])

    def test_the_wait_doubles_up_to_a_minute_and_starts_again_after_a_healthy_run(self):
        controller, now = self.controller, 1000.0
        waits = []
        for _ in range(7):  # the watcher cannot start at all, seven times running
            controller.oom_ended(now)
            waits.append(controller.oom_retry - now)
        self.assertEqual(waits, [5.0, 10.0, 20.0, 40.0, 60.0, 60.0, 60.0])
        # A watcher that ran for a minute or more before it ended is waited for as the first time.
        controller.oom_command = [sys.executable, "-c", "import time; time.sleep(30)"]
        controller.start_oom(now)
        controller.oom_ended(now + fc.OOM_HEALTHY)
        self.assertEqual(controller.oom_retry - (now + fc.OOM_HEALTHY), 5.0)
        # One that ended sooner is not.
        controller.start_oom(now)
        controller.oom_ended(now + 1)
        self.assertEqual(controller.oom_retry - (now + 1), 10.0)

    def test_a_watcher_still_running_is_stopped_when_it_ends(self):
        self.controller.oom_command = [sys.executable, "-c", "import time; time.sleep(30)"]
        self.controller.start_oom(time.monotonic())
        process = self.controller.oom
        start = time.monotonic()
        self.controller.oom_ended(start)
        self.assertLess(time.monotonic() - start, 5)  # killed, not waited for
        self.assertLess(process.returncode, 0)

    @unittest.skipUnless(sys.platform.startswith("linux"), "PR_SET_PDEATHSIG is Linux's")
    def test_the_watcher_dies_with_a_controller_killed_by_sigkill(self):
        """A stand-in controller starts its watcher with die_with_parent, as start_oom does, and is killed with SIGKILL."""
        pidfile = self.tmp / "watcher.pid"
        parent = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""\
            import subprocess, sys, time
            sys.path.insert(0, {str(Path(fc.__file__).parent)!r})
            import flow_controller
            child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], preexec_fn=flow_controller.die_with_parent)
            open({str(pidfile)!r}, "w").write(str(child.pid))
            time.sleep(60)
            """)])
        self.addCleanup(lambda: parent.poll() is None and parent.kill())
        deadline = time.monotonic() + 10
        while not (pidfile.exists() and pidfile.read_text()) and time.monotonic() < deadline:
            time.sleep(0.05)
        watcher = int(pidfile.read_text())
        self.addCleanup(lambda: Path(f"/proc/{watcher}").exists() and os.kill(watcher, 9))
        parent.kill()
        parent.wait()
        deadline = time.monotonic() + 5
        while Path(f"/proc/{watcher}").exists() and "sleep" in Path(f"/proc/{watcher}/cmdline").read_text(errors="replace") \
                and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(Path(f"/proc/{watcher}").exists() and "sleep" in Path(f"/proc/{watcher}/cmdline").read_text(errors="replace"))

    def test_a_missing_gdbus_is_tried_again_and_the_controller_serves_on(self):
        self.controller.oom_command = [str(self.tmp / "no-such-gdbus")]
        with patch.object(fc, "OOM_RETRY", 0.2):
            self.watching()
            self.assertIsNone(self.controller.oom)
            self.assertGreaterEqual(self.controller.oom_ends, 1)

    def test_no_command_watches_nothing(self):
        self.watching()
        self.assertIsNone(self.controller.oom_command)
        self.assertIsNone(self.controller.oom)

    def test_the_installed_controller_watches_oomd(self):
        # main() gives the controller oom_notice.MONITOR, gdbus watching oomd's object on the system bus.
        self.assertEqual(oom_notice.MONITOR[:3], ["gdbus", "monitor", "--system"])
        self.assertIn("org.freedesktop.oom1", oom_notice.MONITOR)
        source = Path(fc.__file__).read_text()
        self.assertIn("Controller(Path(state_home()) / \"flow\", niri_path, server, listened, oom_notice.MONITOR, touchpads,\n", source)


class ShellNoticeTest(unittest.TestCase):
    """The shell's notice (shell.qml cannot run here: the guest smoke shows the banner staying up)."""

    def test_the_notice_is_critical_and_short(self):
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        self.assertIn("readonly property int memoryNoticeUrgency: 2\n", qml)  # stays until the notifications are opened
        self.assertIn('"urgency", "y", String(memoryNoticeUrgency), "-1"])', qml)
        self.assertIn('function memoryNoticeTitle(app) { return app ? app + " was closed" : "An app was closed" }', qml)
        self.assertIn('function memoryNoticeBody(app) { return "Memory ran out. Unsaved work in " + (app || "it") + " may be lost." }', qml)
        self.assertIn("memoryNoticeTitle(app), memoryNoticeBody(app),", qml)


if __name__ == "__main__":
    unittest.main()
