"""A touchpad swipe lands on a place (ADR-0021): Floe reads the swipe as Niri does, and lands it from where it
began through ``flow-spaces navigate``. The guest run is tests/niri_swipe_places_smoke.py."""
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import time
import unittest
import unittest.mock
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

    def test_exactly_the_distance_moves_either_way(self):
        self.assertEqual(gesture(swipe.Swipe(), 3, (-10, 0), (-10, 0), (-50, 0)), "right")  # 60 after deciding
        self.assertEqual(gesture(swipe.Swipe(), 3, (10, 0), (10, 0), (50, 0)), "left")

    def test_a_diagonal_start_is_niris_workspace_swipe(self):
        # Niri takes a swipe as sideways only when it went further sideways than up or down.
        self.assertIsNone(gesture(swipe.Swipe(), 3, (-12, -12), *[(-40, 0)] * 20))

    def test_only_the_seats_active_session_lands_swipes(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "c2").write_text("UID=1000\nACTIVE=1\n")
            Path(folder, "c3").write_text("UID=1000\nACTIVE=0\n")
            self.assertTrue(swipe.session_active(folder, "c2"))
            self.assertFalse(swipe.session_active(folder, "c3"))
            self.assertTrue(swipe.session_active(folder, "c9"))  # can't tell: as before
            with patch.dict(os.environ, {"XDG_SESSION_ID": "c3"}):
                self.assertFalse(swipe.session_active(folder))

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
    """``navigate <direction>@<window>,…``: from the place the swipe began on, on the display Niri moved, whatever
    Niri focused since."""

    def setUp(self):
        self.group = {"id": "g", "label": "Talk", "members": ["a", "b", "c"], "layout": "side-by-side"}
        self.windows = [window(1, "figma", 1), window(2, "a", 2), window(3, "b", 3), window(4, "c", 4),
                        window(5, "browser", 5)]
        self.pin = {"id": "p", "group_id": "g", "members": ["a", "b", "c"], "app_id": "a",
                    "window_ids": [2, 3, 4], "session": "session", "last_focused_app": "b"}
        self.other = []  # a second display's active workspace, when a test gives one

    def run_op(self, arg, active):
        focused = {"id": 1, "output": "A", "is_active": True, "is_focused": True, "active_window_id": active}
        direction, workspace, swiped = spaces.swipe_start(arg, focused, [focused, *self.other], self.windows)
        return spaces.run([self.pin], "navigate", direction, workspace, self.windows, "session", [self.group],
                          swipe=swiped)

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

    def test_a_key_cannot_stay(self, command):
        with self.assertRaisesRegex(ValueError, "left or right"):
            self.run_op("stay", 5)

    def test_a_window_gone_or_a_bad_direction_is_refused(self, command):
        with self.assertRaisesRegex(ValueError, "no longer on its display"):
            self.run_op("right@99", 1)
        with self.assertRaisesRegex(ValueError, "left, right or stay"):
            self.run_op("up@1", 1)
        command.assert_not_called()

    def test_a_window_that_left_its_displays_workspace_is_passed_over(self, command):
        self.windows[0] = {**self.windows[0], "workspace_id": 3}  # Figma moved to a workspace not in view
        with self.assertRaisesRegex(ValueError, "no longer on its display"):
            self.run_op("right@1", 5)
        self.run_op("left@1,5", 5)  # the next window it names still lands
        self.assertEqual(command.call_args_list[0], call("action", "focus-window", "--id", 2))

    # A Layer (a floating window). Niri's gesture moves the columns beneath it and leaves it focused.

    def layer(self):
        for w, secs in zip(self.windows, (30, 10, 10, 10, 20)):
            w["focus_timestamp"] = {"secs": secs, "nanos": 0}
        self.windows.append({**window(9, "notes", 0), "is_floating": True, "layout": {},
                             "focus_timestamp": {"secs": 40, "nanos": 0}})

    def test_a_swipe_on_a_layer_moves_from_the_space_beneath_it(self, command):
        self.layer()  # over Figma (focused last of the tiled windows); a flick's snap would pass several places
        self.run_op("right@9", 9)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])
        self.assertEqual(self.pin["last_focused_app"], "b")

    def test_a_short_swipe_on_a_layer_keeps_the_layer(self, command):
        self.layer()
        self.run_op("stay@9", 9)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 1),
                                                  call("action", "focus-window", "--id", 9)])

    def test_a_swipe_on_a_layer_past_the_end_keeps_the_layer(self, command):
        self.layer()
        self.windows[0]["focus_timestamp"]["secs"] = 5  # the browser, the last place, is beneath it
        self.run_op("right@9", 9)
        self.assertEqual(command.call_args_list[-1], call("action", "focus-window", "--id", 9))

    # Two displays. Niri moves the display under the pointer, which need not have focus.

    def second_display(self, niri_active):
        self.windows += [{**window(i, f"app{i}", i - 10), "workspace_id": 2} for i in (11, 12, 13)]
        self.other = [{"id": 2, "output": "B", "is_active": True, "is_focused": False,
                       "active_window_id": niri_active}]

    def test_lands_on_the_display_niri_moved(self, command):
        self.second_display(13)  # a flick under the pointer on B passed two places from 11
        self.run_op("right@1,11", 1)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 12)])

    def test_lands_on_the_focused_display_when_niri_moved_it(self, command):
        self.second_display(11)
        self.run_op("right@1,11", 4)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])

    def test_lands_on_the_focused_display_when_niri_moved_neither(self, command):
        self.second_display(11)
        self.run_op("right@1,11", 1)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])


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
        self.controller.stream_retry = float("inf")  # no Niri here
        self.focus = [[1]]  # each display's active window, the focused display's first
        self.asked = []
        patcher = patch.object(fc.Controller, "began_on", lambda _, ask=False: self.asked.append(ask) or self.focus[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(swipe, "session_active", return_value=True)
        self.active = patcher.start()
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

    def test_a_swipe_lands_from_the_windows_active_when_it_began(self):
        self.focus[0] = [1, 11]
        self.pad.events = [("begin", 3)]
        self.controller.read_touchpads(0.0)
        self.focus[0] = [4, 11]  # Niri's snap, before the fingers lift
        self.pad.events = [("update", -400, 0), ("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started, [["flow-spaces", "navigate", "right@1,11"]])
        self.assertEqual(self.asked, [False])  # from what Niri's events said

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

    def test_not_when_the_overview_opened_during_the_swipe(self):
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)
        self.controller.niri_event({"OverviewOpenedOrClosed": {"is_open": True}}, 0.0)
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started, [])

    def test_not_while_another_session_is_in_front(self):
        self.active.return_value = False
        self.swipe((-400, 0))
        self.assertEqual(self.started, [])

    def test_a_swipe_during_a_landing_starts_where_that_one_lands(self):
        self.swipe((-400, 0))
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)
        self.processes[0].returncode = 0
        self.focus[0] = [2]  # where the first landed
        self.controller.step(0.0)
        self.focus[0] = [7]  # Niri's snap for the second swipe
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "right@2"])
        self.assertEqual(self.asked, [False, True])  # Niri asked once the landing ended: its events may lag

    def test_a_swipe_that_ended_during_a_landing_lands_after_it(self):
        self.swipe((-400, 0))
        self.swipe((400, 0))
        self.assertEqual(len(self.started), 1)
        self.processes[0].returncode = 1
        self.focus[0] = [2]
        self.controller.step(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "left@2"])
        self.assertEqual((self.controller.stats["swipes"], self.controller.stats["swipe_failures"]), (2, 1))
        self.assertEqual([entry[1:4] for entry in self.controller.swipes], [["right", [1], 1], ["left", [2], None]])

    def test_a_running_landing_is_looked_at_soon(self):
        self.swipe((-400, 0))
        self.assertLessEqual(self.controller.next_deadline(), time.monotonic() + fc.LANDING_POLL)

    def test_refreshes_wait_for_the_swipe_and_its_landing(self):
        refreshes = []
        with patch.object(fc.Controller, "refresh", lambda _, now: refreshes.append(now) or True):
            self.controller.coalescer.now()  # Niri's snap moved focus: a refresh is due at once
            self.pad.events = [("begin", 3), ("update", -400, 0)]
            self.controller.read_touchpads(time.monotonic())
            self.controller.step(time.monotonic())
            self.pad.events = [("end",)]
            self.controller.read_touchpads(time.monotonic())
            self.controller.step(time.monotonic())
            self.assertEqual(refreshes, [])
            self.assertGreater(self.controller.next_deadline(), time.monotonic())  # and the loop doesn't spin
            self.processes[0].returncode = 0
            self.controller.step(time.monotonic())
            self.assertEqual(len(refreshes), 1)

    def test_a_swipe_that_never_ends_holds_refreshes_no_longer_than_swipe_hold(self):
        self.pad.events = [("begin", 3)]
        self.controller.read_touchpads(time.monotonic())
        self.assertTrue(self.controller.swiping())
        self.controller.swipe_since -= fc.SWIPE_HOLD
        self.assertFalse(self.controller.swiping())

    def test_the_loop_reads_the_touchpads(self):
        os.write(self.pad.w, b"x")
        self.pad.events = [("begin", 3), ("update", -400, 0), ("end",)]
        with patch.object(fc.Controller, "refresh", return_value=True):
            self.controller.turn(0.0)
        self.assertEqual(self.started, [["flow-spaces", "navigate", "right@1"]])


class ControllerBeganOnTest(unittest.TestCase):
    def setUp(self):
        server, other = socket.socketpair()
        self.addCleanup(server.close)
        self.addCleanup(other.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.controller = fc.Controller(Path(folder.name), "/nonexistent", server)
        self.addCleanup(self.controller.close)
        self.workspaces = [
            {"id": 1, "output": "A", "is_active": True, "is_focused": False, "active_window_id": 11},
            {"id": 2, "output": "A", "is_active": False, "is_focused": False, "active_window_id": 12},
            {"id": 3, "output": "B", "is_active": True, "is_focused": True, "active_window_id": 13},
            {"id": 4, "output": "C", "is_active": True, "is_focused": False, "active_window_id": None}]

    def test_each_displays_active_window_the_focused_first_from_niris_events(self):
        self.controller.niri.apply({"WorkspacesChanged": {"workspaces": self.workspaces}})
        self.controller.niri.apply({"WindowsChanged": {"windows": []}})
        with patch.object(fc.spaces, "query") as query:
            self.assertEqual(self.controller.began_on(), [13, 11])
            query.assert_not_called()

    def test_niri_is_asked_when_told_to_or_before_its_events(self):
        with patch.object(fc.spaces, "query", return_value=[self.workspaces]) as query:
            self.assertEqual(self.controller.began_on(), [13, 11])
            self.controller.niri.apply({"WorkspacesChanged": {"workspaces": []}})
            self.controller.niri.apply({"WindowsChanged": {"windows": []}})
            self.assertEqual(self.controller.began_on(ask=True), [13, 11])
            self.assertEqual(query.call_count, 2)
            self.assertIsNone(self.controller.began_on())  # no display has a window


class MainTest(unittest.TestCase):
    def test_main_gives_the_controller_the_touchpads_and_closes_them(self):
        pads, server, lock = object(), unittest.mock.MagicMock(), unittest.mock.MagicMock()
        closed = []
        pads = type("Pads", (), {"close": lambda _: closed.append(True)})()
        with tempfile.TemporaryDirectory() as runtime, \
                patch.dict(os.environ, {"XDG_RUNTIME_DIR": runtime, "NIRI_SOCKET": "/nonexistent"}), \
                patch.object(fc, "exit_on_sigterm"), patch.object(fc, "listen", return_value=(server, lock)), \
                patch.object(fc.swipe, "open_touchpads", return_value=pads), \
                patch.object(fc, "Controller") as controller, patch("builtins.print"):
            self.assertEqual(fc.main(), 0)
        self.assertIs(controller.call_args.args[5], pads)
        controller.return_value.serve.assert_called_once_with()
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    unittest.main()
