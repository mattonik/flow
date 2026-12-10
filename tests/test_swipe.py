"""A touchpad swipe lands on a place (ADR-0021): Floe reads the swipe as Niri does, and lands it from where it
began through ``flow-spaces navigate``. The guest run is tests/niri_swipe_places_smoke.py."""
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import flow_controller as fc  # noqa: E402
import spaces  # noqa: E402
import swipe  # noqa: E402

swipe._real = swipe.is_touchpad  # the udev reading, pointed at a test folder below

ROOT = Path(__file__).parents[1]


def gesture(s, fingers, *moves):
    s.begin(fingers)
    for dx, dy in moves:
        s.update(dx, dy)
    return s.end()


class SwipeTest(unittest.TestCase):
    def test_fingers_moving_left_go_to_the_next_place_with_natural_scrolling(self):
        self.assertEqual(gesture(swipe.Swipe(), 3, *[(-20, 0)] * 20), "right")
        self.assertEqual(gesture(swipe.Swipe(), 3, *[(20, 0)] * 20), "left")
        self.assertEqual(gesture(swipe.Swipe(natural=False), 3, *[(-20, 0)] * 20), "left")

    def test_one_swipe_is_one_place_however_far_or_fast(self):
        self.assertEqual(gesture(swipe.Swipe(), 3, (-5000, 0)), "right")

    def test_a_short_swipe_stays(self):
        self.assertEqual(gesture(swipe.Swipe(), 3, *[(-10, 0)] * 5), "stay")  # 40 units from the deciding update
        self.assertEqual(gesture(swipe.Swipe(), 3, *[(-10, 0)] * 7), "right")  # 60

    def test_only_niris_sideways_three_finger_swipe(self):
        self.assertIsNone(gesture(swipe.Swipe(), 4, *[(-20, 0)] * 20))  # Niri's overview
        self.assertIsNone(gesture(swipe.Swipe(), 3, *[(0, -20)] * 20))  # Niri's workspaces
        self.assertIsNone(gesture(swipe.Swipe(), 3, (-5, 0), (5, 0)))  # never far enough to decide
        # Decided as Niri decides, on the first 16 units, whatever follows.
        self.assertIsNone(gesture(swipe.Swipe(), 3, (0, -14), (-8, 0), *[(-40, 0)] * 20))

    def test_travel_counts_from_the_update_that_decides(self):
        s = swipe.Swipe()
        s.begin(3)
        self.assertFalse(s.update(-10, 0))
        self.assertTrue(s.update(-10, 0))  # 20 units: sideways, and these 10 move the view
        self.assertEqual(s.travel, 10)

    def test_floes_touchpad_scrolls_naturally_as_swipe_assumes(self):
        kdl = (ROOT / "session/niri.kdl").read_text()
        self.assertRegex(re.search(r"touchpad \{([^}]*)\}", kdl).group(1), r"\bnatural-scroll\b")
        self.assertTrue(swipe.Swipe().natural)

    def test_only_touchpads_are_opened(self):
        with tempfile.TemporaryDirectory() as folder:
            record, path = Path(folder, "c13:69"), b"/dev/input/event5"
            device = type("Stat", (), {"st_rdev": os.makedev(13, 69)})()
            with patch.object(os, "stat", return_value=device), patch.object(swipe, "is_touchpad",
                                                                              lambda p: swipe.__dict__["_real"](p, folder)):
                self.assertFalse(swipe.is_touchpad(path.decode()))  # no udev record
                record.write_text("E:ID_INPUT=1\nE:ID_INPUT_KEYBOARD=1\n")
                with patch.object(os, "open") as opened:
                    self.assertLess(swipe.Touchpads.open_restricted(path, 0, None), 0)
                    opened.assert_not_called()
                record.write_text("E:ID_INPUT=1\nE:ID_INPUT_TOUCHPAD=1\n")
                with patch.object(os, "open", return_value=7):
                    self.assertEqual(swipe.Touchpads.open_restricted(path, 0, None), 7)

    def test_no_libraries_no_reader(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(swipe.open_touchpads())


def window(ident, app, column):
    return {"id": ident, "app_id": app, "title": app, "workspace_id": 1,
            "is_floating": False, "layout": {"pos_in_scrolling_layout": [column, 1]}}


@patch.object(spaces, "command")
class NavigateFromTest(unittest.TestCase):
    """``navigate <direction>@<window>``: from the place the swipe began on, whatever Niri focused since."""

    def setUp(self):
        self.group = {"id": "g", "label": "Talk", "members": ["a", "b", "c"], "layout": "side-by-side"}
        self.windows = [window(1, "figma", 1), window(2, "a", 2), window(3, "b", 3), window(4, "c", 4),
                        window(5, "browser", 5)]
        self.pin = {"id": "p", "group_id": "g", "members": ["a", "b", "c"], "app_id": "a",
                    "window_ids": [2, 3, 4], "session": "session", "last_focused_app": "b"}

    def run_op(self, arg, active):
        return spaces.run([self.pin], "navigate", arg, {"id": 1, "active_window_id": active}, self.windows,
                          "session", [self.group])

    def test_lands_on_the_whole_group_next_to_where_the_swipe_began(self, command):
        # Niri's snap focused the Group's last app (4); the swipe began on Figma (1).
        self.run_op("right@1", 4)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])

    def test_niris_focus_inside_the_group_does_not_become_the_groups_choice(self, command):
        self.run_op("left@5", 3)
        self.assertEqual(self.pin["last_focused_app"], "b")
        self.run_op("left@5", 2)
        self.assertEqual(self.pin["last_focused_app"], "b")
        self.assertEqual(command.call_args_list[-1], call("action", "focus-window", "--id", 3))

    def test_stay_and_past_either_end_land_where_the_swipe_began(self, command):
        for arg, niri_focus, back in (("stay@5", 4, 5), ("right@5", 4, 5), ("left@1", 2, 1)):
            command.reset_mock()
            self.run_op(arg, niri_focus)
            self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", back)], arg)

    def test_super_n_brings_the_whole_group_into_view(self, command):
        # Super+2 from Figma: the Group's other end first, then the app it remembers (pin's last_focused_app, b).
        spaces.run([self.pin], "focus", "p", {"id": 1, "active_window_id": 1}, self.windows, "session", [self.group])
        self.assertEqual(command.call_args_list[:3], [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])
        self.assertEqual(command.call_args_list[3], call("action", "close-overview"))

    def test_a_key_past_the_end_still_does_nothing(self, command):
        self.run_op("right", 5)
        command.assert_not_called()

    def test_a_window_gone_or_a_bad_direction_is_refused(self, command):
        with self.assertRaisesRegex(ValueError, "no longer on this workspace"):
            self.run_op("right@99", 1)
        with self.assertRaisesRegex(ValueError, "left, right or stay"):
            self.run_op("up@1", 1)
        command.assert_not_called()


class Pad:
    def __init__(self):
        self.r, self.w = os.pipe()
        self.events = []

    def fileno(self):
        return self.r

    def read(self):
        events, self.events = self.events, []
        return events

    def close(self):
        os.close(self.r)
        os.close(self.w)


class Process:
    def __init__(self, code=None):
        self.returncode = code

    def poll(self):
        return self.returncode


class ControllerSwipeTest(unittest.TestCase):
    def setUp(self):
        server, other = socket.socketpair()
        self.addCleanup(server.close)
        self.addCleanup(other.close)
        self.pad = Pad()
        self.addCleanup(self.pad.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.controller = fc.Controller(Path(folder.name), "/nonexistent", server, touchpads=self.pad)
        self.addCleanup(self.controller.close)
        self.focus = [1]
        patcher = patch.object(fc.Controller, "focused_window", lambda _: self.focus[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.started = []
        self.processes = []

        def popen(argv, **_):
            self.started.append(argv)
            self.processes.append(Process())
            return self.processes[-1]
        patcher = patch.object(fc.subprocess, "Popen", side_effect=popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def swipe(self, *moves, fingers=3):
        self.pad.events = [("begin", fingers), *(("update", dx, dy) for dx, dy in moves), ("end",)]
        self.controller.read_touchpads(0.0)

    def test_a_swipe_lands_from_the_window_focused_when_it_began(self):
        self.pad.events = [("begin", 3)]
        self.controller.read_touchpads(0.0)
        self.focus[0] = 4  # Niri's snap, before the fingers lift
        self.pad.events = [("update", -400, 0), ("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started, [["flow-spaces", "navigate", "right@1"]])

    def test_short_swipes_stay_and_other_gestures_are_niris(self):
        self.swipe((-50, 0))
        self.swipe((-400, 0), fingers=4)
        self.swipe((0, -400))
        self.assertEqual(self.started, [["flow-spaces", "navigate", "stay@1"]])

    def test_not_in_niris_overview(self):
        self.controller.niri_event({"OverviewOpenedOrClosed": {"is_open": True}}, 0.0)
        self.swipe((-400, 0))
        self.assertEqual(self.started, [])
        self.controller.niri_event({"OverviewOpenedOrClosed": {"is_open": False}}, 0.0)
        self.swipe((-400, 0))
        self.assertEqual(len(self.started), 1)

    def test_a_swipe_during_a_landing_starts_where_that_one_lands(self):
        self.swipe((-400, 0))
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)
        self.processes[0].returncode = 0
        self.focus[0] = 2  # where the first landed
        self.controller.step(0.0)
        self.focus[0] = 7  # Niri's snap for the second swipe
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "right@2"])

    def test_a_swipe_that_ended_during_a_landing_lands_after_it(self):
        self.swipe((-400, 0))
        self.swipe((400, 0))
        self.assertEqual(len(self.started), 1)
        self.processes[0].returncode = 1
        self.focus[0] = 2
        self.controller.step(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "left@2"])
        self.assertEqual((self.controller.stats["swipes"], self.controller.stats["swipe_failures"]), (2, 1))
        self.assertEqual([entry[1:4] for entry in self.controller.swipes], [["right", 1, 1], ["left", 2, None]])


if __name__ == "__main__":
    unittest.main()
