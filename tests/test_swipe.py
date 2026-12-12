"""A touchpad swipe lands on a place (ADR-0021): Floe reads the swipe as Niri does, and lands it from where it
began through ``flow-spaces navigate``. The guest run is tests/niri_swipe_places_smoke.py."""
import contextlib
import ctypes
import io
import json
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

IS_TOUCHPAD = swipe.is_touchpad  # the udev reading, pointed at a test folder below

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
        pads = object.__new__(swipe.Touchpads)  # libinput isn't needed to ask logind
        answers = {b"c2": 1, b"c3": 0, b"c4": -2}  # active, not active, logind's error
        pads.sd = type("Systemd", (), {"sd_session_is_active": staticmethod(lambda s: answers[s])})()
        self.assertTrue(pads.session_active("c2"))
        self.assertFalse(pads.session_active("c3"))
        self.assertTrue(pads.session_active("c4"))  # can't tell: as before
        with patch.object(swipe.Touchpads, "session", return_value="c3"), patch.dict(os.environ, {"XDG_SESSION_ID": "c2"}):
            self.assertFalse(pads.session_active())  # logind's graphical session, not the environment's
        with patch.object(swipe.Touchpads, "session", return_value=None):
            self.assertTrue(pads.session_active())
        pads.sd = None
        self.assertTrue(pads.session_active("c3"))

    def test_the_session_is_loginds_graphical_one(self):
        pads = object.__new__(swipe.Touchpads)
        name = ctypes.create_string_buffer(b"c7")
        freed, asked = [], []

        def display(uid, found):
            asked.append(uid)
            found._obj.value = ctypes.addressof(name)
            return 0
        pads.sd = type("Systemd", (), {"sd_uid_get_display": staticmethod(display)})()
        pads.libc = type("Libc", (), {"free": staticmethod(lambda p: freed.append(p.value))})()
        with patch.dict(os.environ, {"XDG_SESSION_ID": "c2"}):
            self.assertEqual(pads.session(), "c7")
        self.assertEqual((asked, freed), ([os.getuid()], [ctypes.addressof(name)]))
        pads.sd = type("Systemd", (), {"sd_uid_get_display": staticmethod(lambda uid, found: -61)})()  # no display
        self.assertIsNone(pads.session())
        pads.sd = None
        self.assertIsNone(pads.session())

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
                                                                              lambda p: IS_TOUCHPAD(p, folder)):
                self.assertFalse(swipe.is_touchpad(path.decode()))  # no udev record
                record.write_text("E:ID_INPUT=1\nE:ID_INPUT_KEYBOARD=1\n")
                with patch.object(os, "open", return_value=7) as opened:
                    self.assertLess(swipe.Touchpads.open_restricted(path, 0, None), 0)
                    opened.assert_not_called()
                record.write_text("E:ID_INPUT=1\nE:ID_INPUT_TOUCHPAD=1\n")
                with patch.object(os, "open", return_value=7):
                    self.assertEqual(swipe.Touchpads.open_restricted(path, 0, None), 7)

    def test_no_libraries_no_reader(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(swipe.open_touchpads())

    def test_a_reader_that_fails_any_way_leaves_swipes_to_niri(self):
        libraries = {"FLOW_LIBINPUT": "libinput.so", "FLOW_LIBUDEV": "libudev.so"}
        for error in (OSError("missing"), AttributeError("no such symbol")):
            with self.subTest(error=error), patch.dict(os.environ, libraries, clear=True), \
                    patch.object(swipe, "Touchpads", side_effect=error), \
                    contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertIsNone(swipe.open_touchpads())
            self.assertIn("no touchpad swipes", log.getvalue())

    def test_the_log_says_whether_the_session_check_is_on(self):
        libraries = {"FLOW_LIBINPUT": "libinput.so", "FLOW_LIBUDEV": "libudev.so"}
        for session, said in (("4", "on, for session 4"), (None, "off")):
            pads = type("Pads", (), {"session": lambda _, s=session: s})()
            with self.subTest(session=session), patch.dict(os.environ, libraries, clear=True), \
                    patch.object(swipe, "Touchpads", return_value=pads), \
                    contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertIs(swipe.open_touchpads(), pads)
            self.assertIn(f"the session check is {said}", log.getvalue())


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

    def test_only_a_side_by_side_groups_ends_are_focused_first(self, command):
        members = [{"id": i} for i in (2, 3, 4)]
        spaces.focus_space({"group_layout": "stacked", "members": members}, members[1])
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 3)])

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

    def test_with_two_displays_a_swipe_that_moved_neither_moves_nothing(self, command):
        # Niri snapped a swipe on B back, or it had nowhere to go: Floe can't tell which display it was, so the focused
        # display's place is only made whole again.
        for niri_active in (11, 13):  # snapped back on B; B's last place, past its end
            command.reset_mock()
            self.windows = self.windows[:5]
            self.second_display(niri_active)
            self.run_op(f"right@1,{niri_active}", 1)
            self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 1)], niri_active)

    def test_with_two_displays_an_empty_display_or_a_layer_there_moves_nothing(self, command):
        self.other = [{"id": 2, "output": "B", "is_active": True, "is_focused": False, "active_window_id": None}]
        self.run_op("right@1", 1)  # B empty: the controller lists no window for it
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 1)])
        command.reset_mock()
        self.windows = self.windows[:5]
        self.second_display(20)
        self.windows.append({**window(20, "notes", 0), "workspace_id": 2, "is_floating": True, "layout": {}})
        self.run_op("right@1,20:11", 1)  # a Layer on B stays B's active window, wherever Niri moved beneath it
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 1)])

    def test_with_two_displays_a_swipe_that_ended_during_a_landing_lands_here_if_nothing_moved(self, command):
        # It starts from where the landing before it landed (1), which may have undone Niri's snap of it here.
        self.second_display(11)
        self.run_op("right@~1,11", 1)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])

    def test_with_two_displays_a_swipe_that_ended_during_a_landing_lands_on_the_display_niri_moved(self, command):
        self.second_display(12)  # Niri moved B from 11, where it was when the swipe began
        self.run_op("right@~1,11", 1)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", 12)])

    def test_with_two_displays_and_nothing_to_make_whole_here_nothing_is_done(self, command):
        self.second_display(11)
        self.run_op("right@11", None)  # the focused display had no window when the swipe began
        command.assert_not_called()

    def test_with_one_display_a_swipe_that_moved_nothing_still_lands(self, command):
        self.run_op("right@1", 1)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])

    def test_the_space_beneath_a_layer_is_the_controllers_record_over_niris_stamps(self, command):
        self.layer()  # Niri's stamps say Figma (1), but Figma had focus too briefly for Niri to stamp it last
        self.run_op("right@9:5", 9)  # the controller saw the browser (5) active last: past the end, the Layer stays
        self.assertEqual(command.call_args_list[-1], call("action", "focus-window", "--id", 9))
        command.reset_mock()
        self.run_op("left@9:5", 9)
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])
        command.reset_mock()
        self.run_op("right@9:77", 9)  # a window that isn't tiled there: Niri's stamps after all
        self.assertEqual(command.call_args_list, [call("action", "focus-window", "--id", i) for i in (2, 4, 3)])

    def test_navigate_says_which_window_it_landed_on(self, command):
        spaces.LANDED[0] = None
        self.run_op("right@1", 4)
        self.assertEqual(spaces.LANDED[0], 3)  # the Group's remembered app, focused last
        self.layer()
        self.run_op("stay@9", 9)
        self.assertEqual(spaces.LANDED[0], 9)

    def test_niri_is_asked_beneath_a_focused_layer_only_with_two_displays(self, command):
        self.layer()
        focused = {"id": 1, "output": "A", "is_active": True, "is_focused": True, "active_window_id": 9}
        other = {"id": 2, "output": "B", "is_active": True, "is_focused": False, "active_window_id": 11}
        self.assertFalse(spaces.layer_to_probe("right@9:5", focused, [focused], self.windows))
        self.assertTrue(spaces.layer_to_probe("right@9:5,11", focused, [focused, other], self.windows))
        self.assertFalse(spaces.layer_to_probe("right@5,11", {**focused, "active_window_id": 5}, [focused, other],
                                               self.windows))  # a tiled window
        self.assertFalse(spaces.layer_to_probe("right", focused, [focused, other], self.windows))  # a key
        command.assert_not_called()

    def test_its_printed_state_has_the_landing_and_only_this_runs(self, command):
        def landing(state, op, arg, reshape=True):
            if arg == "right@1":
                spaces.LANDED[0] = 3
            return {"pins": []}
        with patch.object(spaces, "_run_locked", side_effect=landing), patch("builtins.print") as printed:
            self.assertEqual(spaces.run_locked(Path("/nonexistent"), "navigate", "right@1")["landed"], 3)
            self.assertEqual(json.loads(printed.call_args.args[0])["landed"], 3)
            # A landing that focused nothing (nothing moved) doesn't report the last one's window.
            self.assertIsNone(spaces.run_locked(Path("/nonexistent"), "navigate", "stay@1")["landed"])
            self.assertNotIn("landed", spaces.run_locked(Path("/nonexistent"), "refresh", None))


class Pad:
    def __init__(self):
        self.r, self.w = os.pipe()
        self.events = []
        self.active = True

    def session_active(self):
        return self.active

    def session(self):
        return "1"

    def fileno(self):
        return self.r

    def read(self):
        events, self.events = self.events, []
        return events

    def close(self):
        os.close(self.r)
        os.close(self.w)


class Process:
    def __init__(self, stdout=None):
        self.returncode = None
        self.stdout = stdout

    def poll(self):
        return self.returncode

    def finish(self, code=0, landed=None):
        if landed is not None:
            self.stdout.write(json.dumps({"landed": landed}).encode())
        self.returncode = code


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
        self.focus = [["1"]]  # each display's active window, the focused display's first
        self.asked = []  # (ask, landed) of each began_on

        began_on = fc.Controller.began_on

        def asked(controller, ask=False, landed=None, kept=None):
            self.asked.append((ask, landed))
            return began_on(controller, ask, landed, kept)

        self.focused = 0  # which display of self.focus has focus

        def display_starts(_, ask=False, landed=None):
            focus = list(self.focus[0])
            if landed is not None:
                focus[self.focused] = str(landed)
            starts = [(f"display-{n}", n == self.focused, start) for n, start in enumerate(focus)]
            return sorted(starts, key=lambda s: not s[1])
        for name, fake in (("began_on", asked), ("display_starts", display_starts)):
            patcher = patch.object(fc.Controller, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.started = []
        self.processes = []

        def popen(argv, stdout=None, **_):
            self.started.append(argv)
            self.processes.append(Process(stdout))
            return self.processes[-1]
        patcher = patch.object(fc.subprocess, "Popen", side_effect=popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def swipe(self, *moves, fingers=3):
        self.pad.events = [("begin", fingers), *(("update", dx, dy) for dx, dy in moves), ("end",)]
        self.controller.read_touchpads(time.monotonic())

    def test_a_swipe_lands_from_the_windows_active_when_it_began(self):
        self.focus[0] = ["1", "9:11"]
        self.pad.events = [("begin", 3)]
        self.controller.read_touchpads(0.0)
        self.focus[0] = ["4", "9:11"]  # Niri's snap, before the fingers lift
        self.pad.events = [("update", -400, 0), ("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started, [["flow-spaces", "navigate", "right@1,9:11"]])
        self.assertEqual(self.asked, [(False, None)])  # from what Niri's events said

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
        self.pad.active = False
        self.swipe((-400, 0))
        self.assertEqual(self.started, [])

    def test_a_swipe_during_a_landing_starts_where_that_one_landed(self):
        self.swipe((-400, 0))
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)
        self.processes[0].finish(0, landed=2)
        self.controller.step(0.0)
        self.focus[0] = ["7"]  # Niri's snap for the second swipe
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "right@2"])
        self.assertEqual(self.asked[1:], [(True, 2)])  # Niri asked for the other displays: its events may lag

    def test_a_swipe_that_ended_during_a_landing_starts_where_that_one_landed(self):
        self.focus[0] = ["1", "11"]
        self.swipe((-400, 0))
        self.swipe((400, 0))
        self.assertEqual(len(self.started), 1)
        self.focus[0] = ["7", "11"]  # Niri's snap of the second swipe came after the landing's focus
        self.processes[0].finish(1, landed=2)
        self.controller.step(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "left@~2,11"])
        self.assertEqual((self.controller.stats["swipes"], self.controller.stats["swipe_failures"]), (2, 1))
        self.assertEqual([entry[1:4] for entry in self.controller.swipes],
                         [["right", ["1", "11"], 1], ["left", ["2", "11"], None]])

    def test_a_swipe_on_the_other_display_that_ended_during_a_landing_lands_there(self):
        self.focus[0] = ["1", "11"]
        self.swipe((-400, 0))                       # swipe 1, on the focused display
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)         # swipe 2 begins on the other display during swipe 1's landing
        self.focus[0] = ["1", "12"]                 # Niri moves the other display for it as the fingers lift
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)
        self.processes[0].finish(0, landed=2)
        self.controller.step(0.0)
        # The other display is given as it was when swipe 2 began, so navigate sees that Niri moved it.
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "right@~2,11"])
        self.assertEqual([entry[5:] for entry in self.controller.swipes], [[False, False], [True, True]])

    def test_a_landing_that_moved_a_display_is_not_taken_for_niris_move_by_the_swipes_still_waiting(self):
        self.focus[0] = ["1", "11"]
        self.swipe((-400, 0))                       # swipe 1 on the focused display, which Niri snapped back
        self.swipe((-400, 0))                       # swipes 2 and 3 on the other display, during swipe 1's landing
        self.swipe((-400, 0))
        self.focus[0] = ["1", "13"]                 # Niri moved it twice
        self.processes[0].finish(0, landed=2)       # swipe 1 lands on 2
        self.controller.step(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "right@~2,11"])
        self.focus[0], self.focused = ["2", "12"], 1  # swipe 2 lands on 12, on the other display, which takes focus
        self.processes[1].finish(0, landed=12)
        self.controller.step(0.0)
        # The first display is at 2 since swipe 1's landing, not Niri's move: swipe 3 lands where swipe 2 did.
        self.assertEqual(self.started[2], ["flow-spaces", "navigate", "right@~12,2"])

    def test_a_swipe_that_began_during_one_landing_and_ended_during_the_next_keeps_where_the_first_went(self):
        self.focus[0] = ["1", "11"]
        self.swipe((-400, 0))                       # swipe 1, on the focused display, which Niri snapped back
        self.swipe((-400, 0))                       # swipe 2, on the other display, ends during swipe 1's landing
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)         # swipe 3 begins during it too
        self.focus[0] = ["1", "12"]
        self.processes[0].finish(0, landed=2)       # swipe 1 lands on 2; swipe 2's landing starts
        self.controller.step(0.0)
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)         # swipe 3 ends during swipe 2's landing
        self.focus[0], self.focused = ["2", "12"], 1  # swipe 2 lands on 12, which takes focus
        self.processes[1].finish(0, landed=12)
        self.controller.step(0.0)
        self.assertEqual(self.started[2], ["flow-spaces", "navigate", "right@~12,2"])

    def test_a_display_the_kept_starts_dont_name_is_given_as_it_is(self):
        self.focus[0] = ["1", "11"]
        self.assertEqual(self.controller.began_on(kept={"display-0": "9"}), ["1", "11"])  # the focused one is never kept
        self.assertEqual(self.controller.began_on(kept={"display-1": "9"}), ["1", "9"])
        self.assertEqual(self.controller.began_on(kept={"display-7": "9"}), ["1", "11"])  # one that wasn't there

    def test_one_landing_runs_at_a_time_and_each_swipe_moves_one_place(self):
        self.swipe((-400, 0))                       # swipe 1 lands, from 1
        self.swipe((-400, 0))                       # swipe 2 ends during it: it waits
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)         # swipe 3 begins during it
        self.processes[0].finish(0, landed=2)
        self.controller.step(0.0)                   # swipe 2 lands, from 2; swipe 3 still waits on a landing
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)         # swipe 3 ends during swipe 2's landing: it waits
        self.assertEqual(self.started, [["flow-spaces", "navigate", "right@1"], ["flow-spaces", "navigate", "right@~2"]])
        self.processes[1].finish(0, landed=3)
        self.controller.step(0.0)
        self.assertEqual(self.started[2], ["flow-spaces", "navigate", "right@~3"])
        self.processes[2].finish(0, landed=4)
        self.controller.step(0.0)
        self.assertEqual([entry[3] for entry in self.controller.swipes], [0, 0, 0])
        self.assertEqual([entry[5] for entry in self.controller.swipes], [False, True, True])
        self.assertIsNone(self.controller.lander)

    def test_a_swipe_under_way_through_two_landings_starts_from_the_second(self):
        self.swipe((-400, 0))
        self.swipe((-400, 0))                       # waits on the first landing
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)         # begins during the first landing
        self.processes[0].finish(0, landed=2)
        self.controller.step(0.0)                   # the waiting swipe lands from 2
        self.processes[1].finish(0, landed=3)
        self.controller.step(0.0)
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)         # ends once both have finished
        self.assertEqual(self.started[2], ["flow-spaces", "navigate", "right@3"])
        self.assertEqual([entry[5] for entry in self.controller.swipes], [False, True, True])

    def test_swipes_that_end_during_one_landing_each_land_in_turn(self):
        self.swipe((-400, 0))
        self.swipe((-400, 0))
        self.swipe((400, 0))
        self.processes[0].finish(0, landed=2)
        self.controller.step(0.0)
        self.processes[1].finish(0, landed=3)
        self.controller.step(0.0)
        self.assertEqual([argv[2] for argv in self.started], ["right@1", "right@~2", "left@~3"])

    def test_swipes_waiting_on_a_landing_held_up_past_the_hold_are_dropped(self):
        self.swipe((-400, 0))
        self.pad.events = [("begin", 3), ("update", -400, 0), ("end",)]
        self.controller.read_touchpads(10.0)
        self.pad.events = [("begin", 3), ("update", 400, 0), ("end",)]
        self.controller.read_touchpads(10.0 + fc.SWIPE_HOLD - 1)
        self.processes[0].finish(0, landed=2)
        self.controller.step(10.0 + fc.SWIPE_HOLD)  # the first waited the whole hold; the second lands
        self.assertEqual([argv[2] for argv in self.started], ["right@1", "left@~2"])
        self.assertEqual(self.controller.swipe_waiting, [])
        self.assertEqual(self.controller.stats["swipes_dropped"], 1)

    def test_with_nowhere_to_start_from_the_waiting_swipes_are_dropped(self):
        self.swipe((-400, 0))
        self.swipe((-400, 0))
        self.swipe((-400, 0))
        self.focus[0] = None  # no display has a window
        with patch.object(fc.Controller, "began_on", lambda *_, **__: None), \
                patch.object(fc.Controller, "display_starts", lambda *_, **__: []):
            self.processes[0].finish(0)
            self.controller.step(0.0)
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.controller.swipe_waiting, [])
        self.assertEqual(self.controller.stats["swipes_dropped"], 2)

    def test_a_landing_that_did_not_start_is_counted(self):
        with patch.object(fc.subprocess, "Popen", side_effect=OSError("gone")), \
                patch.object(fc.Controller, "fail") as failed:
            self.swipe((-400, 0))
        self.assertIsNone(self.controller.lander)
        self.assertEqual(self.controller.swipes[-1][3], "not started")
        self.assertEqual(self.controller.stats["swipe_failures"], 1)
        failed.assert_called_once()

    def test_a_touchpad_that_fails_to_read_does_not_stop_the_loop(self):
        with patch.object(self.pad, "read", side_effect=OSError("gone")), \
                patch.object(fc.Controller, "fail") as failed:
            self.controller.read_touchpads(0.0)
        failed.assert_called_once_with("Reading the touchpads")

    def test_a_landing_refreshes_flows_state_at_once(self):
        refreshes = []
        with patch.object(fc.Controller, "refresh", lambda _, now: refreshes.append(now) or True):
            self.controller.last_refresh = time.monotonic()  # nothing else due
            self.swipe((-400, 0))
            self.processes[0].finish(0, landed=2)
            self.controller.step(time.monotonic())
            self.assertEqual(len(refreshes), 1)

    def test_not_when_the_overview_was_open_as_the_swipe_began(self):
        self.controller.niri_event({"OverviewOpenedOrClosed": {"is_open": True}}, 0.0)
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(0.0)
        self.controller.niri_event({"OverviewOpenedOrClosed": {"is_open": False}}, 0.0)
        self.pad.events = [("end",)]
        self.controller.read_touchpads(0.0)
        self.assertEqual(self.started, [])

    def test_closing_closes_a_running_landings_output(self):
        self.swipe((-400, 0))
        output = self.controller.lander[1]
        self.controller.close()
        self.assertTrue(output.closed)

    def test_a_landing_that_printed_nothing_asks_niri(self):
        self.swipe((-400, 0))
        self.swipe((400, 0))
        self.focus[0] = ["2"]
        self.processes[0].finish(0)
        self.controller.step(0.0)
        self.assertEqual(self.started[1], ["flow-spaces", "navigate", "left@~2"])
        self.assertEqual(self.asked[-1], (True, None))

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
            self.processes[0].finish(0)
            self.controller.step(time.monotonic())
            self.assertEqual(len(refreshes), 1)

    def test_while_niris_stream_is_up_a_swipe_still_has_a_deadline(self):
        self.controller.stream = object()  # connected: no retry deadline
        try:
            self.pad.events = [("begin", 3)]
            self.controller.read_touchpads(time.monotonic())
            deadline = self.controller.next_deadline()
            self.assertLessEqual(deadline, self.controller.swipe_since + fc.SWIPE_HOLD)
        finally:
            self.controller.stream = None

    def test_a_swipe_that_never_ends_holds_refreshes_no_longer_than_swipe_hold(self):
        self.pad.events = [("begin", 3)]
        self.controller.read_touchpads(time.monotonic())
        self.assertTrue(self.controller.swiping())
        self.controller.swipe_since -= fc.SWIPE_HOLD
        self.assertFalse(self.controller.swiping())

    def test_the_hold_runs_again_from_the_landings_start(self):
        self.pad.events = [("begin", 3), ("update", -400, 0)]
        self.controller.read_touchpads(time.monotonic())
        self.controller.swipe_since -= fc.SWIPE_HOLD - 0.5  # fingers down for most of the hold
        self.pad.events = [("end",)]
        self.controller.read_touchpads(time.monotonic())
        self.controller.swipe_since -= 1.0  # the landing has run for a second
        self.assertTrue(self.controller.swiping())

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
        self.windows = [{"id": i, "workspace_id": ws, "is_floating": False} for i, ws in ((11, 1), (12, 2), (13, 3))]

    def events(self, workspaces=None, windows=None):
        self.controller.niri_event({"WorkspacesChanged": {"workspaces": self.workspaces if workspaces is None
                                                          else workspaces}}, 0.0)
        self.controller.niri_event({"WindowsChanged": {"windows": self.windows if windows is None else windows}}, 0.0)

    def test_each_displays_active_window_the_focused_first_from_niris_events(self):
        self.events()
        with patch.object(fc.spaces, "query") as query:
            self.assertEqual(self.controller.began_on(), ["13", "11"])
            query.assert_not_called()

    def test_niri_is_asked_when_told_to_or_before_its_events(self):
        with patch.object(fc.spaces, "query", return_value=[self.workspaces]) as query:
            self.assertEqual(self.controller.began_on(), ["13", "11"])
            self.events([], [])
            self.assertEqual(self.controller.began_on(ask=True), ["13", "11"])
            self.assertEqual(query.call_count, 2)
            self.assertIsNone(self.controller.began_on())  # no display has a window

    def test_a_landing_stands_for_the_focused_display(self):
        self.events()
        self.assertEqual(self.controller.began_on(landed=17), ["17", "11"])

    def test_a_layer_up_before_the_controller_started_has_the_window_niri_said_was_active(self):
        self.events()  # Niri's first events: 13 active on workspace 3
        self.windows.append({"id": 20, "workspace_id": 3, "is_floating": True})
        self.controller.niri_event({"WindowOpenedOrChanged": {"window": self.windows[-1]}}, 0.0)
        self.controller.niri_event({"WorkspaceActiveWindowChanged": {"workspace_id": 3, "active_window_id": 20}}, 0.0)
        self.assertEqual(self.controller.began_on(), ["20:13", "11"])

    def test_the_record_forgets_workspaces_niri_no_longer_has(self):
        self.events()
        self.events(self.workspaces[:2])
        self.assertEqual(set(self.controller.tiled_active), {1, 2})

    def test_a_layer_comes_with_the_tiled_window_last_active_beneath_it(self):
        self.events()
        self.windows += [{"id": 14, "workspace_id": 3, "is_floating": False},
                         {"id": 20, "workspace_id": 3, "is_floating": True}]
        for ident in (14, 20):  # a window opened and focused, then a Layer focused over it
            self.controller.niri_event({"WindowOpenedOrChanged": {"window": next(w for w in self.windows
                                                                                 if w["id"] == ident)}}, 0.0)
            self.controller.niri_event({"WorkspaceActiveWindowChanged": {"workspace_id": 3,
                                                                         "active_window_id": ident}}, 0.0)
        self.assertEqual(self.controller.began_on(), ["20:14", "11"])


class MainTest(unittest.TestCase):
    def test_main_gives_the_controller_the_touchpads_and_closes_them(self):
        server, lock = unittest.mock.MagicMock(), unittest.mock.MagicMock()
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
