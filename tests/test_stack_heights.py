"""Taller and Shorter for apps in a stacked Group, and its heights wherever a stack is made or restored."""
import contextlib
import io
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
from fake_niri import FakeNiri, MultiNiri

APPS = {1: "a", 2: "b", 3: "c", 4: "d", 9: "other"}
HEIGHT = 700


def trio(layout="stack", **extra):
    return {"id": "g", "label": "Trio", "members": ["a", "b", "c"], "layout": layout, **extra}


def isolated_runtime(test):
    """A runtime directory of the test's own, where the shell's bands (``flow-bands.json``) are written."""
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    patcher = patch.dict(spaces.os.environ, {"XDG_RUNTIME_DIR": directory.name})
    patcher.start()
    test.addCleanup(patcher.stop)
    return Path(directory.name)


class StackHeightsTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(spaces.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name)
        self.runtime = isolated_runtime(self)

    def niri(self, columns=([9], [1, 2, 3]), active=1, cell=None):
        niri = FakeNiri(list(columns), APPS, active)
        niri.cell = cell
        for item in (patch.object(spaces, "snapshot", side_effect=niri.snapshot),
                     patch.object(spaces, "display_state", side_effect=niri.display_state),
                     patch.object(spaces, "command", side_effect=niri)):
            item.start()
            self.addCleanup(item.stop)
        return niri

    def heights(self, niri, ids=(1, 2, 3)):
        return [niri.tile_height(i) for i in ids]

    def shares(self, niri, ids=(1, 2, 3)):
        """Whole percentages of the column's height: Niri shares out whole pixels."""
        return [round(100 * h / HEIGHT) for h in self.heights(niri, ids)]

    def run_op(self, niri, op, arg, registry):
        ws, windows = niri.snapshot()
        return spaces.run([], op, arg, ws, windows, "s", registry)

    def step(self, niri, op, arg, registry):
        """A step that must be taken: a refusal fails the test."""
        try:
            return self.run_op(niri, op, arg, registry)
        except ValueError as exc:
            self.fail(f"{op} {arg} was refused: {exc}")

    def change(self, registry, niri):
        """A layout change that must finish."""
        ws, windows = niri.snapshot()
        try:
            spaces.change_group_layout(self.state, registry, [], "g", ws, windows, "s")
        except ValueError as exc:
            self.fail(f"the layout change stopped: {exc}")

    def space(self, niri, registry):
        ws, windows = niri.snapshot()
        height = spaces.usable_height(ws, HEIGHT)  # as run_locked gives it
        return next(s for s in spaces.display_spaces(ws, windows, registry, (), 1000, height) if s.get("group_id"))

    def fixed(self, niri, ids=(1, 2, 3)):
        return [i for i in ids if niri.height_data.get(i, ("weight", 1))[0] == "fixed"]

    # Niri's column heights

    def test_heights_are_reached_and_left_as_weights_for_every_size_of_group(self):
        cases = {2: ([0.7, 0.3], [0.5, 0.5], [0.15, 0.85]),
                 3: ([0.6, 0.25, 0.15], [0.15, 0.15, 0.7], [0.2, 0.5, 0.3]),
                 4: ([0.4, 0.2, 0.25, 0.15], [0.15, 0.55, 0.15, 0.15], [0.25, 0.25, 0.25, 0.25])}
        for n, targets in cases.items():
            for cell in (None, 16):
                niri = self.niri(columns=([9], [1, 2, 3, 4][:n]), cell=cell)
                ids = [1, 2, 3, 4][:n]
                for ratios in targets:
                    with self.subTest(n=n, cell=cell, ratios=ratios):
                        found = spaces.apply_heights(ids, ratios, HEIGHT)
                        self.assertTrue(found)
                        for share, ratio in zip(self.heights(niri, ids), ratios):
                            # Exact to the pixel, or within a cell where the app snaps to cells.
                            self.assertLessEqual(abs(share - ratio * HEIGHT), (cell or 1) + 1)
                        # No window keeps a fixed height: tabs are full height, and a display of another height
                        # keeps the shares.
                        self.assertEqual(self.fixed(niri, ids), [])

    def test_an_app_that_snaps_to_lines_gets_one_pass(self):
        """Foot commits less than it is given, to whole lines; a second pass would not help."""
        niri = self.niri(cell=16)
        niri.logical = {"width": 1280, "height": 800}
        found = spaces.apply_heights([1, 2, 3], [0.4325, 0.235, 0.3325], 800)
        self.assertEqual(found, [346, 186, 250])
        asked = [args for args in niri.log if args[1] == "set-window-height"]
        self.assertEqual(len(asked), 3)  # two in the pass, one to leave weights only

    def test_weights_carry_the_shares_to_a_display_of_another_height_and_tabs_are_full_height(self):
        niri = self.niri()
        spaces.apply_heights([1, 2, 3], [0.5, 0.3, 0.2], HEIGHT)
        niri.logical = {"width": 1000, "height": 1400}
        self.assertEqual(self.heights(niri), [700, 420, 280])
        niri.logical = {"width": 1000, "height": HEIGHT}
        niri.toggle_tabbed(niri.columns[1])
        self.assertEqual(self.heights(niri), [HEIGHT] * 3)

    def test_a_tabbed_column_is_left_alone(self):
        niri = self.niri()
        niri.toggle_tabbed(niri.columns[1])
        self.assertIsNone(spaces.apply_heights([1, 2, 3], [0.5, 0.3, 0.2], HEIGHT))
        self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_heights_that_are_further_off_than_two_lines_are_not_taken(self):
        """Lines are as tall on a tall display: 50 px is too far off at 1400 px too, though it is under 5%."""
        niri = self.niri()
        niri.logical = {"width": 1000, "height": 1400}
        niri.min_height = {3: 330}  # asked for 280
        self.assertIsNone(spaces.apply_heights([1, 2, 3], [0.5, 0.3, 0.2], 1400))
        niri = self.niri()
        niri.min_height = {3: 160}  # asked for 140: within two lines
        self.assertIsNotNone(spaces.apply_heights([1, 2, 3], [0.5, 0.3, 0.2], HEIGHT))

    # Apps that commit slowly

    def test_slow_apps_get_their_heights_when_a_group_returns_to_a_stack(self):
        """Until a slow app commits, Niri reports its old height: a column just made from full-height windows
        looks taller than the display, which is how tabs look, and one that is still settling looks settled."""
        for lag in (3, 6, 12):
            with self.subTest(lag=lag):
                niri = self.niri(columns=([9], [1], [2], [3]))
                niri.lag = lag
                niri.widths.update({1: 50.0, 2: 25.0, 3: 25.0})
                registry = [trio("side-by-side", side_ratios=[0.5, 0.25, 0.25],
                                 stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
                group_store.write(self.state / "groups.json", registry)
                niri.snapshot()
                self.change(registry, niri)
                for _ in range(lag + 1):
                    niri.snapshot()
                self.assertEqual(self.shares(niri), [20, 50, 30])

    def test_slow_apps_are_added_with_an_equal_share(self):
        for lag in (3, 6, 12):
            with self.subTest(lag=lag):
                niri = self.niri(columns=([9], [1, 2, 3], [4]))
                registry = [trio(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
                spaces.apply_heights([1, 2, 3], [0.5, 0.25, 0.25], HEIGHT)
                niri.lag = lag
                niri.snapshot()
                self.step(niri, "add-to-group", "g", registry)
                for _ in range(lag + 1):
                    niri.snapshot()
                self.assertEqual(self.shares(niri, (1, 2, 3, 4)), [38, 19, 19, 25])

    def test_an_app_that_does_not_answer_is_refused_within_a_few_seconds_and_not_asked_again(self):
        niri, registry = self.niri(), [trio()]
        niri.lag = 10 ** 6
        niri.snapshot()
        start = niri.reads
        with self.assertRaisesRegex(ValueError, "size limits prevent that height"):
            self.run_op(niri, "member-taller", "1", registry)
        self.assertLessEqual(niri.reads - start, spaces.HEIGHT_READS + 10)
        self.assertEqual(len([args for args in niri.log if args[1] == "set-window-height"]), 6)  # two passes, no put-back

    def test_one_app_that_does_not_answer_holds_the_step_and_its_put_back_a_few_seconds(self):
        for hung in (1, 2):  # the two apps the step trades height between
            with self.subTest(hung=hung):
                niri, registry = self.niri(), [trio()]
                niri.snapshot()
                niri.hung = {hung}
                start = niri.reads
                with self.assertRaisesRegex(ValueError, "size limits prevent that height"):
                    self.run_op(niri, "member-taller", "1", registry)
                self.assertLessEqual(niri.reads - start, spaces.HEIGHT_READS + 10)

    def test_apps_that_snap_to_lines_do_not_wait_out_a_request_smaller_than_a_line(self):
        """Foot asked for a few pixels more keeps its height: that is not an app that has yet to commit."""
        for ratios in ([0.4, 0.2, 0.2, 0.2], [0.25] * 4, [0.3, 0.3, 0.2, 0.2], [0.2, 0.35, 0.25, 0.2]):
            for index in range(4):
                for op in ("member-taller", "member-shorter"):
                    with self.subTest(ratios=ratios, app=index + 1, op=op):
                        niri = self.niri(columns=([9], [1, 2, 3, 4]))
                        registry = [{"id": "g", "label": "Four", "members": ["a", "b", "c", "d"], "layout": "stack"}]
                        spaces.apply_heights([1, 2, 3, 4], ratios, HEIGHT)
                        niri.cell = 16
                        before = niri.reads
                        try:
                            self.run_op(niri, op, str(index + 1), registry)
                        except ValueError as exc:
                            self.assertRegex(str(exc), "already as")
                        self.assertLess(niri.reads - before, 30, "a wait ran out")

    def test_slow_apps_get_their_heights_when_a_group_is_rejoined(self):
        niri = self.niri(columns=([9], [1], [2], [3]), active=1)
        niri.lag = 6
        niri.snapshot()
        registry = [trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
        self.step(niri, "rejoin-group", "g", registry)
        for _ in range(7):
            niri.snapshot()
        self.assertEqual(self.shares(niri), [20, 50, 30])

    def test_slow_apps_taken_to_a_taller_display_get_their_heights(self):
        """Slow apps keep their old heights a while: the column does not fill the taller display yet."""
        niri = self.niri()
        spaces.apply_heights([1, 2, 3], [0.5, 0.3, 0.2], HEIGHT)
        niri.height_data[1] = ("fixed", 350)  # a height in pixels, which a taller display does not scale
        niri.lag = 6
        niri.snapshot()
        niri.logical = {"width": 1000, "height": 2 * HEIGHT}
        ws, windows = niri.snapshot()
        found = [w for w in windows if w["id"] in (1, 2, 3)]
        self.assertTrue(spaces.restore_heights(trio(stack_ratios={"a": 0.5, "b": 0.3, "c": 0.2}), found))
        for _ in range(7):
            niri.snapshot()
        self.assertEqual([round(100 * niri.tile_height(i) / (2 * HEIGHT)) for i in (1, 2, 3)], [50, 30, 20])

    def test_heights_that_overfill_the_column_are_not_taken(self):
        self.assertFalse(spaces.heights_settled([205] * 4, [0.25] * 4, HEIGHT))  # each 30 px over
        self.assertTrue(spaces.heights_settled([170] * 4, [0.25] * 4, HEIGHT))

    # A notched MacBook's band

    def test_heights_are_shares_of_the_column_below_the_shell_band(self):
        """Niri's columns get the output less the band the shell keeps for itself (an exclusive zone)."""
        niri, registry = self.niri(), [trio()]
        (self.runtime / "flow-bands.json").write_text(json.dumps({"Virtual-1": 100}))
        niri.band = 100
        usable = HEIGHT - 100
        spaces.apply_heights([1, 2, 3], [1 / 3] * 3, usable)
        self.assertEqual(self.space(niri, registry)["shares"], [33, 33, 33])  # the projection's own height
        self.step(niri, "member-taller", "1", registry)
        self.assertEqual([round(100 * h / usable) for h in self.heights(niri)], [43, 23, 33])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.4333, "b": 0.2333, "c": 0.3333})

    def test_an_app_added_below_a_band_takes_an_equal_share_of_the_column(self):
        niri = self.niri(columns=([9], [1, 2, 3], [4]))
        (self.runtime / "flow-bands.json").write_text(json.dumps({"Virtual-1": 100}))
        niri.band = 100
        registry = [trio(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        spaces.apply_heights([1, 2, 3], [0.5, 0.25, 0.25], HEIGHT - 100)
        self.step(niri, "add-to-group", "g", registry)
        self.assertEqual([round(100 * h / (HEIGHT - 100)) for h in self.heights(niri, (1, 2, 3, 4))], [38, 19, 19, 25])

    def test_a_band_for_another_output_or_an_unreadable_file_reserves_nothing(self):
        for text in (json.dumps({"DP-1": 100}), "not json", json.dumps({"Virtual-1": "100"}), json.dumps([100])):
            with self.subTest(text=text):
                (self.runtime / "flow-bands.json").write_text(text)
                self.assertEqual(spaces.usable_height({"output": "Virtual-1"}, HEIGHT), HEIGHT)

    # The step

    def test_taller_takes_height_from_the_app_below_and_is_saved(self):
        niri, registry = self.niri(), [trio()]
        self.step(niri, "member-taller", "1", registry)
        self.assertEqual(self.shares(niri), [43, 23, 33])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.4329, "b": 0.2343, "c": 0.3329})
        # The last app trades with the one above it; a middle app with the one below.
        self.step(niri, "member-shorter", "3", registry)
        self.assertEqual(self.shares(niri), [43, 33, 23])
        self.step(niri, "member-shorter", "1", registry)
        self.assertEqual(self.shares(niri), [33, 43, 23])
        self.assertEqual(niri.layout(), [["other"], ["a", "b", "c"]])
        self.assertEqual(self.fixed(niri), [])
        # Widths are another layout's: none are saved or asked for.
        self.assertNotIn("side_ratios", registry[0])
        self.assertFalse([args for args in niri.log if args[1] == "set-window-width"])

    def test_steps_stop_at_the_minimum_share_without_changing_anything(self):
        niri, registry = self.niri(), [trio()]
        self.step(niri, "member-shorter", "2", registry)  # 33/23/43
        before = self.heights(niri)
        with self.assertRaisesRegex(ValueError, "already as short"):
            self.run_op(niri, "member-shorter", "2", registry)
        with self.assertRaisesRegex(ValueError, "already as tall"):
            self.run_op(niri, "member-taller", "1", registry)  # b would be 13%
        self.assertEqual(self.heights(niri), before)
        space = self.space(niri, registry)
        self.assertEqual(space["shares"], [33, 23, 43])
        self.assertEqual((space["can_taller"], space["can_shorter"]), ([False, True, False], [True, False, True]))
        self.assertFalse(space["tabbed"])

    def test_a_refused_step_puts_both_apps_back(self):
        """b keeps at least 200 px (29%), so 43/23/33 is refused, and both apps go back to their heights."""
        niri, registry = self.niri(), [trio(stack_ratios={"a": 0.3333, "b": 0.3334, "c": 0.3333})]
        niri.min_height = {2: 200}
        before = self.heights(niri)
        with self.assertRaisesRegex(ValueError, "size limits prevent that height; the Group keeps its heights"):
            self.run_op(niri, "member-taller", "1", registry)
        for now, then in zip(self.heights(niri), before):
            self.assertLessEqual(abs(now - then), 1)
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.3333, "b": 0.3334, "c": 0.3333})

    def test_the_buttons_and_the_steps_agree_on_columns_with_a_gap(self):
        """Apps that snap to cells leave a gap at the foot of the column. The app moves by exactly one step and
        the app it trades with takes the gap; a disabled step is the one that is refused."""
        for ratios in ([0.34, 0.33, 0.33], [0.5, 0.25, 0.25], [0.6, 0.25, 0.15], [0.25, 0.35, 0.4]):
            for index in range(3):
                for op, flag, step in (("member-taller", "can_taller", 70), ("member-shorter", "can_shorter", -70)):
                    with self.subTest(ratios=ratios, app=index + 1, op=op):
                        niri, registry = self.niri(cell=16), [trio()]
                        niri.cell = None
                        spaces.apply_heights([1, 2, 3], ratios, HEIGHT)
                        niri.cell = 16
                        before = self.heights(niri)
                        space = self.space(niri, registry)
                        if space[flag][index]:
                            self.step(niri, op, str(index + 1), registry)
                            saved = group_store.stack_ratios(registry[0])
                            self.assertIsNotNone(saved, "the step's heights were not saved")
                            values = [saved[app] for app in "abc"]
                            self.assertAlmostEqual(values[index] * HEIGHT, before[index] + step, delta=1)
                            self.assertAlmostEqual(sum(values), 1, places=3)
                        else:
                            with self.assertRaisesRegex(ValueError, "already as"):
                                self.run_op(niri, op, str(index + 1), registry)
                            self.assertEqual(self.heights(niri), before)

    def test_tabs_show_no_heights_and_are_not_resized(self):
        niri, registry = self.niri(), [trio()]
        niri.toggle_tabbed(niri.columns[1])
        space = self.space(niri, registry)
        self.assertTrue(space["tabbed"])
        self.assertNotIn("shares", space)
        with self.assertRaisesRegex(ValueError, "Tabs have no heights"):
            self.run_op(niri, "member-taller", "1", registry)
        self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_a_column_already_at_its_heights_is_not_asked_again(self):
        niri = self.niri()
        spaces.apply_heights([1, 2, 3], [0.2, 0.5, 0.3], HEIGHT)
        niri.log.clear()
        ws, windows = niri.snapshot()
        found = [w for w in windows if w["id"] in (1, 2, 3)]
        self.assertTrue(spaces.restore_heights(trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}), found))
        self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_the_step_follows_the_rows_on_screen_when_the_order_changed(self):
        niri, registry = self.niri(columns=([9], [2, 1, 3])), [trio()]
        self.assertEqual(self.space(niri, registry)["order_changed"], True)
        self.step(niri, "member-taller", "2", registry)  # the top row, which trades with a below it
        self.assertEqual(self.shares(niri, (2, 1, 3)), [43, 23, 33])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.2343, "b": 0.4329, "c": 0.3329})

    def test_side_by_side_apps_are_not_made_taller(self):
        niri, registry = self.niri(columns=([9], [1], [2], [3])), [trio("side-by-side")]
        with self.assertRaisesRegex(ValueError, "Only apps in a stack"):
            self.run_op(niri, "member-taller", "1", registry)

    # Adding and removing apps

    def test_an_added_app_takes_an_equal_share_and_the_others_keep_their_proportions(self):
        niri = self.niri(columns=([9], [1, 2, 3], [4]))
        registry = [trio(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        spaces.apply_heights([1, 2, 3], [0.5, 0.25, 0.25], HEIGHT)
        self.step(niri, "add-to-group", "g", registry)
        self.assertEqual(niri.layout(), [["other"], ["a", "b", "c", "d"]])
        self.assertEqual(self.shares(niri, (1, 2, 3, 4)), [38, 19, 19, 25])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.375, "b": 0.1875, "c": 0.1875, "d": 0.25})

    def test_an_app_that_refuses_its_share_is_not_added(self):
        niri = self.niri(columns=([9], [1, 2, 3], [4]))
        registry = [trio(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        spaces.apply_heights([1, 2, 3], [0.5, 0.25, 0.25], HEIGHT)
        niri.min_height = {4: 400}
        with self.assertRaisesRegex(ValueError, "prevent an equal share; the app was not added"):
            self.run_op(niri, "add-to-group", "g", registry)
        self.assertEqual(niri.layout(), [["other"], ["a", "b", "c"], ["d"]])
        self.assertEqual(self.shares(niri), [50, 25, 25])
        self.assertEqual(registry[0]["members"], ["a", "b", "c"])
        self.assertEqual(niri.widths[4], 100.0)

    def test_an_app_added_to_tabs_takes_the_same_share_it_would_in_a_stack(self):
        niri = self.niri(columns=([9], [1, 2, 3], [4]))
        niri.toggle_tabbed(niri.columns[1])
        registry = [trio(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})]
        self.step(niri, "add-to-group", "g", registry)
        self.assertEqual(niri.layout(), [["other"], ["a", "b", "c", "d"]])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.375, "b": 0.1875, "c": 0.1875, "d": 0.25})
        self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_an_added_app_keeps_niri_heights_when_none_are_saved(self):
        niri, registry = self.niri(columns=([9], [1, 2, 3], [4])), [trio()]
        self.run_op(niri, "add-to-group", "g", registry)
        self.assertEqual(self.shares(niri, (1, 2, 3, 4)), [25] * 4)
        self.assertNotIn("stack_ratios", registry[0])
        self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_the_remaining_apps_keep_their_proportions_when_one_is_removed(self):
        niri = self.niri()
        registry = [trio(stack_ratios={"a": 0.5, "b": 0.3, "c": 0.2})]
        spaces.apply_heights([1, 2, 3], [0.5, 0.3, 0.2], HEIGHT)
        niri.height_data[1] = ("fixed", 350)  # a height from Niri's own keys, which a removal would keep in pixels
        self.step(niri, "remove-from-group", "2", registry)
        self.assertEqual(niri.layout(), [["other"], ["a", "c"], ["b"]])
        self.assertEqual(self.shares(niri, (1, 3)), [71, 29])
        self.assertEqual(group_store.stack_ratios(registry[0]), {"a": 0.7143, "c": 0.2857})

    # Where a stack is made or restored

    def test_returning_to_a_stack_restores_its_heights_and_both_layouts_keep_theirs(self):
        niri = self.niri(columns=([9], [1], [2], [3]))
        niri.widths.update({1: 50.0, 2: 25.0, 3: 25.0})
        registry = [trio("side-by-side", side_ratios=[0.5, 0.25, 0.25],
                         stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
        group_store.write(self.state / "groups.json", registry)
        self.change(registry, niri)
        self.assertEqual(niri.layout(), [["other"], ["a", "b", "c"]])
        self.assertEqual(self.shares(niri), [20, 50, 30])
        saved = group_store.load(self.state)[0]
        self.assertEqual((saved["layout"], saved["side_ratios"]), ("stack", [0.5, 0.25, 0.25]))
        self.change(registry, niri)
        self.assertEqual([niri.widths[i] for i in (1, 2, 3)], [50.0, 25.0, 25.0])
        saved = group_store.load(self.state)[0]
        self.assertEqual(group_store.stack_ratios(saved), {"a": 0.2, "b": 0.5, "c": 0.3})

    def test_leaving_a_stack_keeps_heights_changed_with_niri_keys(self):
        niri = self.niri()
        registry = [trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
        group_store.write(self.state / "groups.json", registry)
        spaces.apply_heights([1, 2, 3], [0.6, 0.2, 0.2], HEIGHT)
        self.change(registry, niri)
        self.assertEqual(group_store.stack_ratios(group_store.load(self.state)[0]), {"a": 0.6, "b": 0.2, "c": 0.2})

    def test_leaving_tabs_keeps_the_saved_heights(self):
        niri = self.niri()
        niri.toggle_tabbed(niri.columns[1])
        registry = [trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
        group_store.write(self.state / "groups.json", registry)
        self.change(registry, niri)
        self.assertEqual(group_store.stack_ratios(group_store.load(self.state)[0]), {"a": 0.2, "b": 0.5, "c": 0.3})

    def test_leaving_a_stack_saves_its_heights_as_side_by_side_saves_widths(self):
        niri = self.niri()
        niri.height_data[1] = ("fixed", 350)  # Niri's own keys, before Flow kept any heights
        registry = [trio()]
        group_store.write(self.state / "groups.json", registry)
        self.change(registry, niri)
        self.assertEqual(group_store.stack_ratios(group_store.load(self.state)[0]), {"a": 0.5, "b": 0.25, "c": 0.25})
        self.change(registry, niri)
        self.assertEqual(self.shares(niri), [50, 25, 25])

    def test_a_stack_without_saved_heights_keeps_niri_heights(self):
        niri = self.niri(columns=([9], [1], [2], [3]))
        registry = [trio("side-by-side")]
        group_store.write(self.state / "groups.json", registry)
        self.change(registry, niri)
        self.assertEqual(self.shares(niri), [33, 33, 33])
        self.assertFalse([args for args in niri.log if "height" in args[1]])
        self.assertNotIn("stack_ratios", group_store.load(self.state)[0])

    def test_a_refused_height_does_not_stop_the_change_to_a_stack(self):
        niri = self.niri(columns=([9], [1], [2], [3]))
        niri.min_height = {1: 400}
        registry = [trio("side-by-side", stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
        group_store.write(self.state / "groups.json", registry)
        self.change(registry, niri)
        saved = group_store.load(self.state)[0]
        self.assertEqual((saved["layout"], saved.get("pending_layout")), ("stack", None))
        self.assertEqual(group_store.stack_ratios(saved), {"a": 0.2, "b": 0.5, "c": 0.3})

    def test_rejoining_a_group_restores_its_heights(self):
        niri = self.niri(columns=([9], [1], [2], [3]), active=1)
        registry = [trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3})]
        self.step(niri, "rejoin-group", "g", registry)
        self.assertEqual(niri.layout(), [["other"], ["a", "b", "c"]])
        self.assertEqual(self.shares(niri), [20, 50, 30])


class StackHeightsRecoveryTest(unittest.TestCase):
    """Recovery joins a stacked Group's apps into one column and gives them the heights saved with it."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("restore", Path(__file__).parents[1] / "session/restore.py")
        self.restore = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.restore)

    def recover(self, saved_group, minimum=None, act=None, band=0):
        runtime = isolated_runtime(self)
        niri = FakeNiri([[1], [2], [3]], APPS, 3)
        niri.min_height = minimum or {}
        if band:
            (runtime / "flow-bands.json").write_text(json.dumps({"Virtual-1": band}))
            niri.band = band
        saved = {"version": 1, "windows": [{"app_id": app, "column": 1, **({"focused": True} if app == "c" else {})}
                                           for app in "abc"], "groups": [saved_group]}
        with patch.object(self.restore.spaces, "display_state", side_effect=niri.display_state):
            ws, windows = niri.snapshot()
            report, count = self.restore.restore(saved, ws, windows, [], lambda _: None, niri.snapshot, act or niri,
                                                 wait=lambda _: None)
        return niri, report, count

    def test_a_recovered_stack_takes_its_saved_heights(self):
        niri, report, count = self.recover(trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}))
        self.assertEqual((report, count), ([], 3))
        self.assertEqual(niri.layout(), [["a", "b", "c"]])
        self.assertEqual([round(100 * niri.tile_height(i) / HEIGHT) for i in (1, 2, 3)], [20, 50, 30])

    def test_a_recovered_stack_below_a_band_takes_its_saved_heights(self):
        niri, report, count = self.recover(trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}), band=100)
        self.assertEqual((report, count), ([], 3))
        self.assertEqual([round(100 * niri.tile_height(i) / (HEIGHT - 100)) for i in (1, 2, 3)], [20, 50, 30])

    def test_a_recovered_stack_without_saved_heights_keeps_niri_heights(self):
        niri, report, count = self.recover(trio())
        self.assertEqual((report, count), ([], 3))
        self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_refused_heights_are_reported_and_the_group_is_recovered(self):
        niri, report, count = self.recover(trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}), minimum={1: 400})
        self.assertEqual(report, ["Application size constraints prevented recovery of Group heights"])
        self.assertEqual((count, niri.layout()), (3, [["a", "b", "c"]]))


    def test_a_saved_session_with_heights_that_are_not_shares_recovers_without_them(self):
        for bad in ({"a": "0.2", "b": "0.5", "c": "0.3"}, {"a": 0, "b": 0.5, "c": 0.5}):
            with self.subTest(bad=bad):
                try:
                    niri, report, count = self.recover(trio(stack_ratios=bad))
                except (TypeError, ZeroDivisionError) as exc:
                    self.fail(f"recovery stopped at the saved heights: {exc!r}")
                self.assertEqual((report, count), ([], 3))
                self.assertFalse([args for args in niri.log if "height" in args[1]])

    def test_a_workspace_change_while_heights_are_restored_stops_recovery(self):
        """Recovery stops when the user moves to another workspace, as it does at every other step."""
        holder = {}

        def act(*args):
            if args[1] == "set-window-height":
                holder["niri"].workspace = 2  # the user went elsewhere
            return holder["niri"](*args)

        original = FakeNiri.__init__

        def remember(self, *a, **k):
            original(self, *a, **k)
            holder["niri"] = self

        with patch.object(FakeNiri, "__init__", remember):
            with self.assertRaises(ValueError):
                self.recover(trio(stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}), act=act)


class StackHeightsStoreTest(unittest.TestCase):
    def test_saved_heights_are_keyed_by_app_and_validated(self):
        good = trio(stack_ratios={"a": 0.5, "b": 0.25, "c": 0.25})
        self.assertEqual(group_store.validate({"version": 1, "groups": [good]}), [good])
        for bad in ({"a": 0.5, "b": 0.5, "c": 0.5}, [0.5, 0.25, 0.25], {"a": 1.0, "b": 0.0}, {"a": True, "b": 0.5},
                    {"": 0.5, "b": 0.5}, {"a": 0.2, "b": 0.2, "c": 0.2, "d": 0.2, "e": 0.2}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Invalid saved Groups"):
                group_store.validate({"version": 1, "groups": [trio(stack_ratios=bad)]})

    def test_heights_left_behind_by_a_generation_that_changed_the_members_are_not_used(self):
        """An older generation keeps the field but not its apps: a fourth app, or one gone, makes it unused,
        and the next change of members drops it."""
        group = trio(stack_ratios={"a": 0.5, "b": 0.5})
        self.assertEqual(group_store.validate({"version": 1, "groups": [group]}), [group])
        self.assertIsNone(group_store.stack_ratios(group))
        group_store.remap_ratios(group, ["a", "b"])
        self.assertNotIn("stack_ratios", group)

    def test_a_new_app_gets_an_even_share_and_the_others_the_rest_in_proportion(self):
        group = trio(stack_ratios={"a": 0.5, "b": 0.3, "c": 0.2})
        group_store.remap_ratios(group, ["a", "b", "c", "d"])
        self.assertEqual(group_store.stack_ratios(group), {"a": 0.375, "b": 0.225, "c": 0.15, "d": 0.25})

    def test_reordering_and_removing_carry_each_app_its_height(self):
        group = trio(stack_ratios={"a": 0.5, "b": 0.3, "c": 0.2})
        group_store.remap_ratios(group, ["c", "a", "b"])
        self.assertEqual(group_store.stack_ratios(group), {"a": 0.5, "b": 0.3, "c": 0.2})
        group_store.remap_ratios(group, ["c", "a"])
        self.assertEqual(group_store.stack_ratios(group), {"a": 0.7143, "c": 0.2857})


class StackHeightsDisplayTest(unittest.TestCase):
    """Moving a stacked Group, or stacking one to fit, keeps its heights on the other display."""

    LAPTOP = {"make": "BOE", "model": "Panel", "serial": None,
              "logical": {"x": 0, "y": 0, "width": 1280, "height": 800}}
    PORTRAIT = {"make": "Dell", "model": "U2723QE", "serial": "SN1",
                "logical": {"x": 1280, "y": 0, "width": 1080, "height": 1920}}

    def setUp(self):
        patcher = patch.object(spaces.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name)
        (self.state / "groups.initialized").touch()
        self.runtime = isolated_runtime(self)

    def setup(self, layout, focused, group):
        self.niri = MultiNiri(layout, APPS, focused, {"eDP-1": self.LAPTOP, "DP-1": self.PORTRAIT})
        (self.state / "groups.json").write_text(json.dumps({"version": 1, "groups": [group]}))
        displays = {"port:eDP-1|BOE|Panel": {"connector": "eDP-1", "label": "BOE Panel"},
                    "edid:Dell|U2723QE|SN1": {"connector": "DP-1", "label": "Dell U2723QE"}}
        (self.state / "spaces.json").write_text(json.dumps({"version": 2, "displays": displays, "pins": []}))

    def invoke(self, *args):
        with patch.object(sys, "argv", ["flow-spaces", *args]), \
             patch.object(spaces, "snapshot", side_effect=self.niri.snapshot), \
             patch.object(spaces, "display_state", side_effect=self.niri.display_state), \
             patch.object(spaces, "full_state", side_effect=lambda: (*spaces.snapshot(), *spaces.display_state())), \
             patch.object(spaces, "session_id", return_value="session"), \
             patch.object(spaces, "command", side_effect=self.niri), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            spaces.run_locked(self.state)
        return json.loads(output.getvalue())

    def shares(self, output, ids=(1, 2, 3)):
        column, height = self.niri.column_list(ids[0])
        heights = self.niri.column_heights(column, height)
        return [round(100 * heights[i] / height) for i in ids]

    def test_a_stack_with_a_height_in_pixels_keeps_its_shares_on_a_taller_display(self):
        self.setup({"eDP-1": [[1, 2, 3], [9]], "DP-1": [[4]]}, focused=1,
                   group=trio(stack_ratios={"a": 0.5, "b": 0.3, "c": 0.2}))
        self.niri.height_data.update({1: ("fixed", 400), 2: ("weight", 1.5), 3: ("weight", 1.0)})
        result = self.invoke("move-to-display", "edid:Dell|U2723QE|SN1")
        self.assertEqual(self.niri.layout()["DP-1"], [["d"], ["a", "b", "c"]])
        self.assertEqual(self.shares("DP-1"), [50, 30, 20])
        space = next(s for s in result["spaces"] if s.get("group_id"))
        self.assertEqual(space["shares"], [50, 30, 20])

    def test_the_shell_is_shown_the_heights_after_a_step_and_no_heights_for_tabs(self):
        self.setup({"eDP-1": [[1, 2, 3], [9]], "DP-1": [[4]]}, focused=1, group=trio())
        result = self.invoke("member-taller", "1")
        space = next(s for s in result["spaces"] if s.get("group_id"))
        self.assertEqual(space["shares"], [43, 23, 33])
        self.niri.toggle_tabbed(self.niri.columns["eDP-1"][0])
        space = next(s for s in self.invoke("refresh")["spaces"] if s.get("group_id"))
        self.assertTrue(space["tabbed"])
        self.assertNotIn("shares", space)

    def test_the_shell_is_shown_shares_of_the_column_below_its_band(self):
        self.setup({"eDP-1": [[1, 2, 3], [9]], "DP-1": [[4]]}, focused=1, group=trio())
        (self.runtime / "flow-bands.json").write_text(json.dumps({"eDP-1": 80}))
        self.niri.band = 80
        space = next(s for s in self.invoke("refresh")["spaces"] if s.get("group_id"))
        self.assertEqual(space["shares"], [33, 33, 33])

    def test_a_group_stacked_for_a_portrait_display_takes_its_stack_heights(self):
        self.setup({"eDP-1": [[1], [2], [3], [9]], "DP-1": [[4]]}, focused=1,
                   group=trio("side-by-side", auto_layout=True, side_ratios=[0.5, 0.25, 0.25],
                              stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}))
        self.niri.widths.update({1: 50.0, 2: 25.0, 3: 25.0})
        result = self.invoke("move-to-display", "edid:Dell|U2723QE|SN1")
        self.assertIn("stacked for the portrait", result["notice"])
        self.assertEqual(self.niri.layout()["DP-1"], [["d"], ["a", "b", "c"]])
        self.assertEqual(self.shares("DP-1"), [20, 50, 30])
        saved = json.loads((self.state / "groups.json").read_text())["groups"][0]
        self.assertEqual((saved["layout"], saved["side_ratios"]), ("stack", [0.5, 0.25, 0.25]))

    def test_automatic_portrait_layout_stacks_with_the_saved_heights(self):
        self.setup({"eDP-1": [[9]], "DP-1": [[1], [2], [3]]}, focused=1,
                   group=trio("side-by-side", auto_layout=True, side_ratios=[0.5, 0.25, 0.25],
                              stack_ratios={"a": 0.2, "b": 0.5, "c": 0.3}))
        self.niri.widths.update({1: 50.0, 2: 25.0, 3: 25.0})
        self.invoke("auto-layout")
        self.assertEqual(self.niri.layout()["DP-1"], [["a", "b", "c"]])
        self.assertEqual(self.shares("DP-1"), [20, 50, 30])


if __name__ == "__main__":
    unittest.main()
