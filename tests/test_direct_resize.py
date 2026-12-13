"""Resizing a Group's apps directly: the resize keys, and settling a resize Flow did not make (a mouse drag)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
sys.path.append(str(Path(__file__).parent))  # after session/: tests/pin_store.py is another module
import groups as group_store
import spaces
from test_member_resize import StubbornNiri
from test_stack_heights import isolated_runtime

APPS = {1: "a", 2: "b", 3: "c", 9: "other"}
HEIGHT = 700


def side():
    return {"id": "g", "label": "Trio", "members": ["a", "b", "c"], "layout": "side-by-side",
            "side_ratios": [0.5, 0.25, 0.25]}


def stack(**extra):
    return {"id": "g", "label": "Trio", "members": ["a", "b", "c"], "layout": "stack", **extra}


class DirectResizeTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(spaces.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name)
        isolated_runtime(self)

    def niri(self, columns, active=1, widths=None, minimum=None, cell=None):
        niri = StubbornNiri([list(c) for c in columns], APPS, active, minimum=minimum)
        niri.widths = dict(widths or {})
        niri.cell = cell
        for item in (patch.object(spaces, "snapshot", side_effect=niri.snapshot),
                     patch.object(spaces, "display_state", side_effect=niri.display_state),
                     patch.object(spaces, "command", side_effect=niri)):
            item.start()
            self.addCleanup(item.stop)
        return niri

    def side_niri(self, **kw):
        return self.niri([[9], [1], [2], [3]], widths={9: 100.0, 1: 50.0, 2: 25.0, 3: 25.0}, **kw)

    def stack_niri(self, shares=(0.5, 0.25, 0.25), **kw):
        niri = self.niri([[9], [1, 2, 3]], widths={9: 100.0, 1: 100.0, 2: 100.0, 3: 100.0}, **kw)
        self.assertTrue(spaces.apply_heights([1, 2, 3], list(shares), HEIGHT))
        niri.log.clear()
        return niri

    def run_op(self, niri, op, arg, registry):
        ws, windows = niri.snapshot()
        return spaces.run([], op, arg, ws, windows, "s", registry)

    def must(self, call, *args):
        """A call that must not raise: a refusal or a crash there fails the test, not errors it."""
        try:
            return call(*args)
        except Exception as exc:
            self.fail(f"{getattr(call, '__name__', call)} raised {exc!r}")

    def widths(self, niri):
        return [niri.widths[i] for i in (1, 2, 3)]

    def shares(self, niri):
        return [round(100 * niri.tile_height(i) / HEIGHT) for i in (1, 2, 3)]

    def sets(self, niri):
        return [args for args in niri.log if args[:2] in (("action", "set-window-width"), ("action", "set-window-height"),
                                                          ("action", "set-column-width"))]

    def tiles(self, niri):
        """Each app's tile, as the controller passes it to a settle: where the apps were before a drag."""
        _, windows = niri.snapshot()
        return {str(w["id"]): list(w["layout"]["tile_size"]) for w in windows if w["id"] in (1, 2, 3)}

    def settle(self, niri, registry, before, ident=1, edges=None):
        settle = {"window": ident, "before": before}
        if edges:
            settle["edges"] = edges
        return self.run_op(niri, "settle-resize", json.dumps(settle), registry)

    def drag_height(self, niri, ident, percent):
        """A drag of an app's edge in a stack, as Niri makes it: the app is focused and gets a fixed height, the others
        share the rest by their weights."""
        niri("action", "set-window-height", "--id", str(ident), f"{percent}%")
        niri.active = ident
        niri.log.clear()

    # The keys

    def test_the_keys_step_a_group_app_as_the_switcher_does(self):
        niri, registry = self.side_niri(), [side()]
        self.run_op(niri, "resize", "wider", registry)
        self.assertEqual(self.widths(niri), [60.0, 15.0, 25.0])
        self.assertEqual(group_store.ratios(registry[0]), [0.6, 0.15, 0.25])
        niri.active = 3
        self.run_op(niri, "resize", "narrower", registry)
        self.assertEqual(self.widths(niri), [60.0, 25.0, 15.0])
        with self.assertRaisesRegex(ValueError, "already as narrow"):
            self.run_op(niri, "resize", "narrower", registry)
        with self.assertRaisesRegex(ValueError, "Only apps in a stack"):
            self.run_op(niri, "resize", "taller", registry)
        self.assertNotIn(("action", "set-column-width", "+10%"), niri.log)

    def test_the_keys_step_heights_in_a_stacked_group(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        niri.active = 2
        self.run_op(niri, "resize", "taller", registry)
        self.assertEqual(self.shares(niri), [50, 35, 15])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.35, "c": 0.15})
        with self.assertRaisesRegex(ValueError, "Only apps side by side can be made wider or narrower"):
            self.run_op(niri, "resize", "wider", registry)
        self.assertFalse([a for a in niri.log if a[1] in ("set-column-width", "set-window-width")])

    def test_outside_a_group_the_keys_take_niris_own_steps(self):
        niri = self.niri([[9], [1], [2]], active=9, widths={9: 100.0, 1: 50.0, 2: 50.0})
        for direction, action in (("narrower", ("set-column-width", "-10%")), ("wider", ("set-column-width", "+10%")),
                                  ("shorter", ("set-window-height", "-10%")), ("taller", ("set-window-height", "+10%"))):
            niri.log.clear()
            self.run_op(niri, "resize", direction, [side()])
            self.assertEqual(niri.log, [("action", *action)])
        niri.floating.append(niri.columns.pop(1)[0])  # a Layer of a Group's app is not in the Group
        niri.active, niri.log = 1, []
        self.must(self.run_op, niri, "resize", "wider", [{**side(), "members": ["a", "b"], "side_ratio": 0.5}])
        self.assertEqual(niri.log, [("action", "set-column-width", "+10%")])
        with self.assertRaises(Exception) as refused:
            self.run_op(niri, "resize", "bigger", [side()])
        self.assertIsInstance(refused.exception, ValueError)
        self.assertRegex(str(refused.exception), "Choose wider")

    # Settling a drag, side by side

    def test_a_dragged_app_keeps_its_width_and_the_next_app_fills_the_row(self):
        for ident, dragged, expected in ((1, 60.0, [60.0, 15.0, 25.0]), (2, 35.0, [50.0, 35.0, 15.0]),
                                         (3, 20.0, [50.0, 30.0, 20.0]), (1, 40.0, [40.0, 35.0, 25.0])):
            with self.subTest(ident=ident, dragged=dragged):
                niri, registry = self.side_niri(), [side()]
                niri.widths[ident] = dragged
                # The controller names any app of the Group: the one that changed is found.
                self.run_op(niri, "settle-resize", "2", registry)
                self.assertEqual(self.widths(niri), expected)
                self.assertEqual(group_store.ratios(registry[0]), [e / 100 for e in expected])

    def test_a_row_that_fills_the_display_is_left_alone(self):
        # Flow's own step, or nothing the user changed; also short of the display by what apps that snap to cells
        # leave (WIDTH_SNAP each, 24 of 1000 px for three).
        for row in ({1: 40.0, 2: 35.0}, {1: 48.0, 2: 24.6, 3: 25.0}, {1: 50.1, 2: 25.0}):
            with self.subTest(row=row):
                niri, registry = self.side_niri(), [side()]
                niri.widths.update(row)
                ws, windows = niri.snapshot()
                self.assertFalse(spaces.settle_resize("1", ws, windows, registry, "s"))
                self.assertEqual(self.sets(niri), [])
                self.assertEqual(group_store.ratios(registry[0]), [0.5, 0.25, 0.25])
        for row in ({1: 47.0}, {1: 50.5}):  # 30 px short, 5 px over
            with self.subTest(row=row):
                niri, registry = self.side_niri(), [side()]
                niri.widths.update(row)
                ws, windows = niri.snapshot()
                self.assertTrue(spaces.settle_resize("1", ws, windows, registry, "s"))
                self.assertAlmostEqual(sum(self.widths(niri)), 100.0)

    def test_a_drag_below_the_minimum_share_is_put_back(self):
        niri, registry = self.side_niri(), [side()]
        niri.widths[1] = 66.0
        with self.assertRaisesRegex(ValueError, "narrower than 15% of the display; the Group keeps its widths"):
            self.run_op(niri, "settle-resize", "1", registry)
        self.assertEqual(self.widths(niri), [50.0, 25.0, 25.0])
        self.assertEqual(group_store.ratios(registry[0]), [0.5, 0.25, 0.25])
        niri.widths[3] = 13.0  # the dragged app itself below the minimum
        with self.assertRaisesRegex(ValueError, "narrower than 15%"):
            self.run_op(niri, "settle-resize", "1", registry)
        self.assertEqual(self.widths(niri), [50.0, 25.0, 25.0])

    def test_a_width_an_app_refuses_is_put_back(self):
        niri, registry = self.side_niri(minimum={2: 20.0}), [side()]
        niri.widths[1] = 60.0
        with self.assertRaisesRegex(ValueError, "size limits prevent that width; the Group keeps its widths"):
            self.run_op(niri, "settle-resize", "1", registry)
        self.assertEqual(self.widths(niri), [50.0, 25.0, 25.0])
        self.assertEqual(group_store.ratios(registry[0]), [0.5, 0.25, 0.25])

    def test_a_settled_width_comes_back_after_a_stack(self):
        niri, registry = self.side_niri(), [side()]
        niri.widths[1] = 60.0
        self.run_op(niri, "settle-resize", "1", registry)
        for _ in range(2):
            ws, windows = niri.snapshot()
            spaces.change_group_layout(self.state, registry, [], "g", ws, windows, "s")
        self.assertEqual(registry[0]["layout"], "side-by-side")
        self.assertEqual(self.widths(niri), [60.0, 15.0, 25.0])

    def test_windows_that_are_not_a_whole_group_here_are_left_alone(self):
        niri = self.side_niri()
        niri.widths[1] = 60.0
        ws, windows = niri.snapshot()
        self.assertFalse(spaces.settle_resize("9", ws, windows, [side()], "s"))
        self.assertFalse(spaces.settle_resize("1", ws, windows, [{**side(), "pending_layout": "stack"}], "s"))
        self.assertFalse(spaces.settle_resize("1", ws, windows, [], "s"))
        self.assertEqual(self.sets(niri), [])

    # Settling a drag in a stack

    def test_a_dragged_app_keeps_its_height_and_the_next_app_takes_the_difference(self):
        for ident, dragged, expected in ((1, 60, [60, 15, 25]), (2, 35, [50, 35, 15]), (3, 16, [50, 34, 16]),
                                         (1, 40, [40, 35, 25])):
            for cell in (None, 16):
                with self.subTest(ident=ident, dragged=dragged, cell=cell):
                    niri = self.stack_niri(cell=cell)
                    registry = [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
                    self.drag_height(niri, ident, dragged)
                    self.run_op(niri, "settle-resize", "3", registry)
                    for got, want in zip(self.shares(niri), expected):
                        self.assertLessEqual(abs(got - want), 3 if cell else 0)
                    saved = group_store.stack_ratios(registry[0])
                    for app, want in zip("abc", expected):
                        self.assertLessEqual(abs(saved[app] - want / 100), 0.03 if cell else 0.006)
                    # No window keeps a fixed height: tabs stay full height, and the shares carry to another display.
                    self.assertEqual([i for i in (1, 2, 3) if niri.height_data.get(i, ("weight", 1))[0] == "fixed"], [])

    def test_the_dragged_app_is_the_focused_one_even_when_another_moved_further(self):
        """Niri focuses the window a drag resizes, and shares what it gives up among the others by their weights: the
        middle app dragged 6% shorter can leave the first 8% taller (as Foot rounds to lines). The middle app keeps its
        height, and the last app (its next) takes the difference; the first goes back to where it was."""
        niri = self.stack_niri(shares=(0.43, 0.33, 0.24))
        registry = [stack(stack_ratios={"a": 0.43, "b": 0.33, "c": 0.24})]
        before = self.tiles(niri)
        self.assertTrue(spaces.apply_heights([1, 2, 3], [0.51, 0.27, 0.22], HEIGHT))
        niri.active = 2
        niri.log.clear()
        self.settle(niri, registry, before, ident=3)  # the window named only finds the Group
        self.assertEqual(self.shares(niri), [43, 27, 30])
        self.assertEqual({k: round(v, 2) for k, v in group_store.stack_ratios(registry[0]).items()},
                         {"a": 0.43, "b": 0.27, "c": 0.30})
        # Focus on an app the resize did not change (a resize made some other way): the one that moved furthest.
        niri = self.stack_niri(shares=(0.43, 0.33, 0.24))
        registry = [stack(stack_ratios={"a": 0.43, "b": 0.33, "c": 0.24})]
        before = self.tiles(niri)
        niri("action", "set-window-height", "--id", "1", "53%")
        niri.active = 9
        niri.log.clear()
        self.settle(niri, registry, before, ident=3)
        self.assertEqual(self.shares(niri), [53, 23, 24])

    def test_a_drag_is_measured_from_where_the_apps_were_not_from_their_saved_shares(self):
        """Foot leaves each app up to a line short of what it was given, so the screen can be a line or two from the
        saved shares: a drag of the middle app is a drag of the middle app, and the last app gives."""
        niri = self.stack_niri(shares=(0.43, 0.29, 0.24), cell=16)
        registry = [stack(stack_ratios={"a": 0.43, "b": 0.33, "c": 0.24})]  # b saved a few lines taller
        before = self.tiles(niri)
        self.drag_height(niri, 2, 34)
        self.settle(niri, registry, before, ident=3)
        got = self.shares(niri)
        self.assertLessEqual(abs(got[0] - 43), 3)  # the first app is where it was
        self.assertLessEqual(abs(got[1] - 34), 3)
        self.assertLess(got[2], 21)  # the last app gave the difference
        self.assertLessEqual(abs(group_store.stack_ratios(registry[0])["c"] - got[2] / 100), 0.03)

    def test_a_width_is_put_back_where_it_was(self):
        niri, registry = self.side_niri(), [{**side(), "side_ratios": [0.4, 0.3, 0.3]}]  # saved shares out of date
        before = self.tiles(niri)
        niri.widths[1] = 66.0
        with self.assertRaisesRegex(ValueError, "narrower than 15%"):
            self.settle(niri, registry, before)
        self.assertEqual(self.widths(niri), [50.0, 25.0, 25.0])

    def test_the_settle_argument(self):
        self.assertEqual(spaces.settle_arg("7"), ("7", None, None, False))
        self.assertEqual(spaces.settle_arg('{"window": 7, "before": {"7": [600.0, 800], "8": [10, 20]}}'),
                         ("7", {"7": [600.0, 800], "8": [10, 20]}, None, False))
        for bad in ('{"7": [600, 0]}', '{"7": [600]}', '{"7": "600x800"}', '{"7": [true, 800]}', '[]'):
            self.assertEqual(spaces.settle_arg(f'{{"window": 7, "before": {bad}}}'), ("7", None, None, False), bad)
        left = {"top": False, "bottom": False, "left": True, "right": False}
        self.assertEqual(spaces.settle_arg(json.dumps({"window": 7, "edges": {"8": left}})),
                         ("7", None, {"8": left}, False))
        for bad in ({"8": {**left, "top": 1}}, {"8": {"left": True}}, {"8": True}, ["left"]):
            self.assertEqual(spaces.settle_arg(json.dumps({"window": 7, "edges": bad})), ("7", None, None, False), bad)
        # Only true says the app changed its own size.
        self.assertEqual(spaces.settle_arg('{"window": 7, "own": true}'), ("7", None, None, True))
        for bad in ("1", '"true"', "null"):
            self.assertEqual(spaces.settle_arg(f'{{"window": 7, "own": {bad}}}'), ("7", None, None, False), bad)
        # A size for only some apps stands for none of them: the saved shares do.
        niri = self.stack_niri()
        registry = [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        partial = {k: v for k, v in self.tiles(niri).items() if k != "3"}
        self.drag_height(niri, 1, 60)
        self.must(self.settle, niri, registry, partial)
        self.assertEqual(self.shares(niri), [60, 15, 25])

    # An app's own change, the late end of an action or recovery (the controller tells)

    def own(self, niri, registry, before=None, ident=1):
        settle = {"window": ident, "before": before or self.tiles(niri), "own": True}
        return self.must(self.run_op, niri, "settle-resize", json.dumps(settle), registry)

    def test_an_apps_own_height_brings_back_the_saved_heights_and_saves_nothing(self):
        """Chromium commits a height it was asked for after the action let go: Niri shares out the difference, and
        a settle would take it for a drag and save it. The saved heights come back instead."""
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        before = self.tiles(niri)
        self.drag_height(niri, 2, 15)
        self.assertNotEqual(self.shares(niri), [50, 25, 25])
        self.own(niri, registry, before, ident=2)
        self.assertEqual(self.shares(niri), [50, 25, 25])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.25, "c": 0.25})

    def test_an_apps_own_width_brings_back_the_saved_widths_and_saves_nothing(self):
        niri, registry = self.side_niri(), [side()]
        before = self.tiles(niri)
        niri.widths[2] = 35.0
        self.own(niri, registry, before, ident=2)
        self.assertEqual(self.widths(niri), [50.0, 25.0, 25.0])
        self.assertEqual(group_store.ratios(registry[0]), [0.5, 0.25, 0.25])

    def test_an_apps_own_change_it_will_not_give_back_is_kept_with_no_word(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        self.drag_height(niri, 1, 60)
        niri.min_height[1] = 0.6 * HEIGHT
        self.own(niri, registry)
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.25, "c": 0.25})

    def test_an_own_change_outside_a_whole_group_says_nothing(self):
        """The window left the Group, or the Group is not whole here, by the time the put-back runs: no word, as the
        user did nothing."""
        niri, registry = self.side_niri(), [side()]
        self.own(niri, registry, ident=9)
        niri.columns.pop()  # the last app gone: the Group is not whole here
        niri.widths[2] = 35.0
        self.own(niri, registry, ident=1)
        self.assertEqual(self.sets(niri), [])

    def test_an_app_full_width_is_not_given_back_its_width(self):
        """Fullscreen or maximized: the app's own choice, and its row comes back when it leaves it."""
        niri, registry = self.side_niri(), [side()]
        niri.widths[2] = 100.0
        self.own(niri, registry, ident=2)
        self.assertEqual(self.sets(niri), [])

    def test_saved_widths_for_other_members_are_not_put_back(self):
        niri, registry = self.side_niri(), [side()]
        niri.widths[2] = 35.0
        with patch.object(group_store, "ratios", return_value=[0.5, 0.5]):  # saved for two, three on screen
            self.own(niri, registry, ident=2)
        self.assertEqual(self.sets(niri), [])

    def test_a_row_put_back_waits_for_the_apps_to_take_their_widths(self):
        niri, registry = self.side_niri(), [side()]
        niri.widths[2] = 35.0
        with patch.object(spaces, "settled_ratios", wraps=spaces.settled_ratios) as waited:
            self.own(niri, registry, ident=2)
        self.assertEqual([c.args[:2] for c in waited.call_args_list], [([1, 2, 3], [0.5, 0.25, 0.25])])

    def test_a_stack_gets_its_heights_by_app_whatever_its_order_on_screen(self):
        """The column top to bottom is b, a, c: each app gets its own saved share."""
        niri = self.niri([[9], [2, 1, 3]], widths={9: 100.0, 1: 100.0, 2: 100.0, 3: 100.0})
        self.assertTrue(spaces.apply_heights([2, 1, 3], [0.25, 0.5, 0.25], HEIGHT))
        registry = [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        before = self.tiles(niri)
        self.drag_height(niri, 1, 30)
        self.own(niri, registry, before)
        self.assertEqual(self.shares(niri), [50, 25, 25])  # a, b, c

    def test_a_stack_with_its_saved_heights_is_not_asked_again(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        self.own(niri, registry)
        self.assertEqual(self.sets(niri), [])

    def test_a_row_with_its_saved_widths_is_not_asked_again(self):
        niri, registry = self.side_niri(), [side()]
        self.own(niri, registry)
        self.assertEqual(self.sets(niri), [])

    # The edge a drag held, as Flow's Niri reports it

    def edges(self, ident, *held):
        return {str(ident): {e: e in held for e in ("top", "bottom", "left", "right")}}

    def test_a_drag_of_a_middle_apps_left_edge_moves_the_app_on_its_left(self):
        """Niri widens the middle app by its left edge (and keeps its right edge on screen): the first app gives, the
        last keeps its width, and the dragged edge stays where it was let go. Its right edge: the last app gives."""
        for held, dragged, expected in (("left", 35.0, [40.0, 35.0, 25.0]), ("left", 15.0, [60.0, 15.0, 25.0]),
                                        ("right", 35.0, [50.0, 35.0, 15.0]), ("right", 15.0, [50.0, 15.0, 35.0])):
            with self.subTest(held=held, dragged=dragged):
                niri, registry = self.side_niri(), [side()]
                before = self.tiles(niri)
                niri.widths[2] = dragged
                niri.active = 3  # focus says nothing: the edges name the app
                self.settle(niri, registry, before, ident=3, edges=self.edges(2, held, "top"))
                self.assertEqual(self.widths(niri), expected)
                self.assertEqual(group_store.ratios(registry[0]), [e / 100 for e in expected])

    def test_the_held_app_is_the_dragged_one_whatever_else_moved(self):
        """A late commit of another app (the focused one, here) moved it too: the edges, not focus or distance, name
        the app dragged, and the app on its held edge's side gives."""
        niri, registry = self.side_niri(), [side()]
        before = self.tiles(niri)
        niri.widths.update({2: 35.0, 3: 20.0})
        niri.active = 3
        self.settle(niri, registry, before, edges=self.edges(2, "left"))
        self.assertEqual(self.widths(niri), [45.0, 35.0, 20.0])
        # Refused by the first app's size limits: the held app and its neighbour go back, the other stays as it is.
        niri, registry = self.side_niri(minimum={1: 48.0}), [side()]
        before = self.tiles(niri)
        niri.widths.update({2: 35.0, 3: 20.0})
        niri.active = 3
        with self.assertRaisesRegex(ValueError, "size limits prevent that width"):
            self.settle(niri, registry, before, edges=self.edges(2, "left"))
        self.assertEqual(self.widths(niri), [50.0, 25.0, 20.0])

    def test_an_outer_edge_moves_the_next_app(self):
        """The first app's left edge and the last app's right edge are the display's: no app is on their side, and the
        next app gives (the previous one, for the last), as without edges."""
        for ident, held, dragged, expected in ((1, "left", 60.0, [60.0, 15.0, 25.0]),
                                               (3, "right", 20.0, [50.0, 30.0, 20.0])):
            with self.subTest(ident=ident, held=held):
                niri, registry = self.side_niri(), [side()]
                before = self.tiles(niri)
                niri.widths[ident] = dragged
                self.settle(niri, registry, before, edges=self.edges(ident, held))
                self.assertEqual(self.widths(niri), expected)
        # In a stack, the last app's bottom edge, with focus on the middle app, which Niri's sharing moved too: the edge
        # names the app dragged, and the middle app gives.
        niri = self.stack_niri()
        registry = [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        before = self.tiles(niri)
        self.drag_height(niri, 3, 15)
        niri.active = 2
        self.settle(niri, registry, before, edges=self.edges(3, "bottom"))
        self.assertEqual(self.shares(niri), [50, 35, 15])

    def test_edges_across_the_layout_or_of_another_window_are_not_the_drags(self):
        """A side-by-side drag that holds only a top or bottom edge, or edges of a window outside the Group, say
        nothing about the row: the app that changed is found, and the next app gives, as without edges."""
        for edges in (self.edges(2, "top"), self.edges(9, "left"), self.edges(2)):
            with self.subTest(edges=edges):
                niri, registry = self.side_niri(), [side()]
                before = self.tiles(niri)
                niri.widths[2] = 35.0
                niri.active = 2
                self.settle(niri, registry, before, edges=edges)
                self.assertEqual(self.widths(niri), [50.0, 35.0, 15.0])

    def test_a_left_edge_drag_below_the_minimum_is_put_back(self):
        niri, registry = self.side_niri(), [side()]
        before = self.tiles(niri)
        niri.widths[2] = 70.0  # the first app would be 5%
        with self.assertRaisesRegex(ValueError, "narrower than 15%"):
            self.settle(niri, registry, before, edges=self.edges(2, "left"))
        self.assertEqual(self.widths(niri), [50.0, 25.0, 25.0])
        self.assertEqual(group_store.ratios(registry[0]), [0.5, 0.25, 0.25])

    def test_a_drag_of_a_middle_apps_top_edge_moves_the_app_above(self):
        """Niri shares what a stacked app takes among all the others by their weights, whichever edge: by its top edge
        the first app gives the difference and the last goes back to where it was; by its bottom edge, the last."""
        for held, dragged, expected in (("top", 35, [40, 35, 25]), ("top", 16, [59, 16, 25]),
                                        ("bottom", 35, [50, 35, 15]), ("bottom", 16, [50, 16, 34])):
            for cell in (None, 16):
                with self.subTest(held=held, dragged=dragged, cell=cell):
                    niri = self.stack_niri(cell=cell)
                    registry = [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
                    before = self.tiles(niri)
                    self.drag_height(niri, 2, dragged)
                    niri.active = 1
                    self.settle(niri, registry, before, ident=3, edges=self.edges(2, held, "right"))
                    for got, want in zip(self.shares(niri), expected):
                        self.assertLessEqual(abs(got - want), 3 if cell else 0)
                    saved = group_store.stack_ratios(registry[0])
                    for app, want in zip("abc", expected):
                        self.assertLessEqual(abs(saved[app] - want / 100), 0.03 if cell else 0.006)

    def test_the_app_above_is_the_one_above_on_screen(self):
        """A stack whose apps are on screen in another order than the Group lists them (c, b, a from the top): a drag
        of the middle app's top edge moves the app above it on screen."""
        niri = self.niri([[9], [3, 2, 1]], widths={9: 100.0, 1: 100.0, 2: 100.0, 3: 100.0})
        self.assertTrue(spaces.apply_heights([3, 2, 1], [0.5, 0.25, 0.25], HEIGHT))
        niri.log.clear()
        registry = [stack(stack_ratios={"a": 0.25, "b": 0.25, "c": 0.5})]
        before = self.tiles(niri)
        self.drag_height(niri, 2, 35)
        self.settle(niri, registry, before, edges=self.edges(2, "top"))
        self.assertEqual(self.shares(niri), [25, 35, 40])

    def test_a_top_edge_drag_below_the_minimum_is_put_back(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        before = self.tiles(niri)
        self.drag_height(niri, 2, 65)  # the first app would be 10%
        with self.assertRaisesRegex(ValueError, "shorter than 15% of the column"):
            self.settle(niri, registry, before, edges=self.edges(2, "top"))
        self.assertEqual(self.shares(niri), [50, 25, 25])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.25, "c": 0.25})

    def test_a_stack_within_a_line_of_its_heights_is_left_alone(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        self.drag_height(niri, 1, 51)
        ws, windows = niri.snapshot()
        self.assertFalse(spaces.settle_resize("1", ws, windows, registry, "s"))
        self.assertEqual(self.sets(niri), [])

    def test_a_height_below_the_minimum_share_is_put_back(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        self.drag_height(niri, 1, 68)
        with self.assertRaisesRegex(ValueError, "shorter than 15% of the column; the Group keeps its heights"):
            self.run_op(niri, "settle-resize", "1", registry)
        self.assertEqual(self.shares(niri), [50, 25, 25])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.25, "c": 0.25})

    def test_a_height_an_app_refuses_is_put_back(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        self.drag_height(niri, 1, 60)
        niri.min_height[2] = 0.2 * HEIGHT
        with self.assertRaisesRegex(ValueError, "size limits prevent that height; the Group keeps its heights"):
            self.run_op(niri, "settle-resize", "1", registry)
        self.assertEqual(self.shares(niri), [50, 25, 25])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.25, "c": 0.25})

    def test_a_stack_with_no_saved_heights_saves_those_on_screen(self):
        niri, registry = self.stack_niri(), [stack()]
        self.drag_height(niri, 1, 60)
        self.run_op(niri, "settle-resize", "1", registry)
        self.assertEqual(self.sets(niri), [])
        self.assertIsNotNone(group_store.stack_ratios(registry[0]), "the heights on screen were not saved")
        self.assertEqual({k: round(v, 2) for k, v in group_store.stack_ratios(registry[0]).items()},
                         {"a": 0.6, "b": 0.2, "c": 0.2})

    def test_tabs_are_left_alone(self):
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        niri.toggle_tabbed([1, 2, 3])
        ws, windows = niri.snapshot()
        self.assertFalse(self.must(spaces.settle_resize, "1", ws, windows, registry, "s"))
        self.assertEqual(self.sets(niri), [])

    def test_heights_a_drag_changed_while_tabs_showed_come_back_when_they_go(self):
        """A drag while tabs show resizes them as one, leaving a height fixed: leaving tabs brings back the saved
        heights, and a settle measured from the tabs (the controller's sizes before the view changed) does nothing."""
        niri, registry = self.stack_niri(), [stack(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        niri.toggle_tabbed([1, 2, 3])
        tabs = self.tiles(niri)
        self.drag_height(niri, 2, 85)
        niri.active = 1
        self.run_op(niri, "group-view", "g", registry)
        self.assertEqual(self.shares(niri), [50, 25, 25])
        niri("action", "set-window-height", "--id", "2", "85%")  # as if the heights had not come back
        niri.log.clear()
        ws, windows = niri.snapshot()
        self.assertFalse(self.must(spaces.settle_resize, "1", ws, windows, registry, "s", tabs))
        self.assertEqual(self.sets(niri), [])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.5, "b": 0.25, "c": 0.25})

    def test_a_display_of_another_size_is_not_a_drag(self):
        """A display turned, rescaled or rid of its band changes every app's size outside Flow, as a drag does: Niri's
        weights and Flow's proportions already follow it, so nothing is settled, saved or put back."""
        for shares, focused, taller in (((0.7, 0.3), 2, 900), ((0.34, 0.33, 0.33), 1, 900), ((0.34, 0.33, 0.33), 2, 900),
                                        ((0.5, 0.25, 0.25), 1, 1000), ((0.4, 0.4, 0.2), 1, 900), ((0.5, 0.25, 0.25), 2, 600)):
            with self.subTest(shares=shares, focused=focused, height=taller):
                ids, apps = (1, 2, 3)[:len(shares)], "abc"[:len(shares)]
                niri = self.niri([[9], list(ids)], widths={9: 100.0, **{i: 100.0 for i in ids}})
                self.assertTrue(spaces.apply_heights(list(ids), list(shares), HEIGHT))
                saved = dict(zip(apps, shares))
                registry = [{**stack(stack_ratios=saved), "members": list(apps)}]
                before = {k: v for k, v in self.tiles(niri).items() if int(k) in ids}
                niri.logical = {"width": 1000, "height": taller}
                niri.active, niri.log = focused, []
                ws, windows = niri.snapshot()
                self.assertFalse(self.must(spaces.settle_resize, "1", ws, windows, registry, "s", before))
                self.assertEqual(self.sets(niri), [])
                self.assertEqual(group_store.stack_ratios(registry[0]), saved)
        # Side by side: the same row on a narrower or wider display.
        for width in (800, 1280):
            with self.subTest(width=width):
                niri, registry = self.side_niri(), [side()]
                before = self.tiles(niri)
                niri.widths.update({1: 50.0 * 1000 / width, 2: 25.0 * 1000 / width, 3: 25.0 * 1000 / width})
                niri.logical = {"width": width, "height": HEIGHT}
                niri.active, niri.log = 2, []
                ws, windows = niri.snapshot()
                self.assertFalse(self.must(spaces.settle_resize, "1", ws, windows, registry, "s", before))
                self.assertEqual(self.sets(niri), [])
                self.assertEqual(registry[0]["side_ratios"], [0.5, 0.25, 0.25])

    def test_an_app_full_width_is_not_a_drag(self):
        """An app made fullscreen or maximized side by side: no width is asked of it, and no refusal is told."""
        niri, registry = self.side_niri(), [side()]
        before = self.tiles(niri)
        niri.widths[1] = 100.0
        niri.active, niri.log = 1, []
        ws, windows = niri.snapshot()
        self.assertFalse(self.must(spaces.settle_resize, "1", ws, windows, registry, "s", before))
        self.assertEqual(self.sets(niri), [])
        self.assertEqual(registry[0]["side_ratios"], [0.5, 0.25, 0.25])


if __name__ == "__main__":
    unittest.main()
