"""The focus-walk smoke's own judgements, which run only in the guest: label-in-name matching, reading
order, focus-ring sampling and screenshot decoding. tests/niri_focus_walk_smoke.py imports nothing outside the standard
library until it runs, so its helpers can be checked here."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).parent))
import niri_focus_walk_smoke as smoke  # noqa: E402


def control(name, x, y, w=40, h=40, card=None):
    return {"name": name, "start": [x, y, w, h], "card": card}


class LabelInNameTest(unittest.TestCase):
    def test_the_visible_text_must_start_a_word_of_the_name(self):
        for name, label in [("Floe: return to work", "floe."), ("Open selected: foot", "↗  Open selected"),
                            ("Show keyboard shortcuts", "Shortcuts"), ("Decrease volume by 5%", "− 5%"),
                            ("Move to Built-in Display: foot", "Move to Built-in Displa")]:
            with self.subTest(name=name, label=label):
                self.assertTrue(smoke.contains(name, label))
        for name, label in [("Unpin foot", "Pin"), ("Enclose panel", "Close"), ("Reopen", "Open"),
                            ("Volume at 5", "5%"),
                            ("Return to work", "floe."), ("Open foot", "Open selected"), ("Search", "")]:
            with self.subTest(name=name, label=label):
                self.assertFalse(smoke.contains(name, label))


class ReadingOrderTest(unittest.TestCase):
    def test_rows_top_to_bottom_each_left_to_right(self):
        controls = [control("c", 0, 100), control("b", 60, 4, h=44), control("a", 0, 0, h=48)]
        self.assertEqual([c["name"] for c in smoke.reading_order(controls)], ["a", "b", "c"])

    def test_a_row_is_read_left_to_right_even_when_its_left_item_sits_lower(self):
        controls = [control("right", 200, 0, h=60), control("left", 0, 10, h=40)]
        self.assertEqual([c["name"] for c in smoke.reading_order(controls)], ["left", "right"])

    def test_an_item_joins_a_row_by_its_centre_not_its_top(self):
        # "tall" starts inside the first row (0 to 40), left of "a", but is centred below it: a row of its own.
        controls = [control("a", 100, 0), control("tall", 0, 30, h=100)]
        self.assertEqual([c["name"] for c in smoke.reading_order(controls)], ["a", "tall"])

    def test_a_card_is_read_whole_before_the_next(self):
        first, second = [0, 90, 220, 200], [230, 90, 220, 104]
        controls = [control("header", 0, 0), control("B", 240, 100, 200, 84, second),
                    control("A2", 110, 190, 90, 44, first), control("A", 10, 100, 200, 84, first),
                    control("A1", 10, 190, 90, 44, first)]
        self.assertEqual([c["name"] for c in smoke.reading_order(controls)], ["header", "A", "A1", "A2", "B"])

    def test_a_group_cards_apps_are_each_read_with_their_own_buttons(self):
        # The switcher's Group of three as the shell lays it out: the card's button, a column per app 12 px apart (the
        # app, then its ↑ ↓ × below it), then Rename's row. Each column is a block in the card (``groups``, outermost
        # first), so its buttons follow their app, not the row across all three apps. The cards sit in the switcher's
        # scrolling row (``views``), so a column is three blocks deep.
        card, after = [10, 0, 464, 240], [484, 0, 220, 240]
        columns = [[20 + 152 * i, 68, 140, 90] for i in range(3)]

        def c(name, x, y, w=44, h=44, groups=(card,)):
            return {"name": name, "start": [x, y, w, h], "card": groups[0], "groups": [list(g) for g in groups],
                    "views": [[0, 0, 1280, 300]]}

        controls = [c("Space 2 + Space 3 + Space 4", 20, 10, 444, 52)]
        for i, column in enumerate(columns):
            x = column[0]
            controls += [c(f"Space {i + 2}", x, 68, 140, groups=(card, column)), c(f"↑ {i}", x, 114, groups=(card, column)),
                         c(f"↓ {i}", x + 48, 114, groups=(card, column)), c(f"× {i}", x + 96, 114, groups=(card, column))]
        controls += [c("Rename", 20, 164, 90), c("Side by side", 114, 164, 120), c("Space 5", 494, 10, 200, 84, (after,))]
        self.assertEqual([x["name"] for x in smoke.reading_order(list(reversed(controls)))],
                         [x["name"] for x in controls])



class ColumnCheckTest(unittest.TestCase):
    """``check_columns``: the switcher's Group step holds the shell's declared app columns to the card's layout."""

    @staticmethod
    def group(apps=3, step=152, inner=None, gap=4, layout=("↑", "↓", "×")):
        """A Group card as ``controls("switcher")`` gives it. step: from one app column (140 px wide) to the next;
        inner: the card's column's width, as the shell sizes it (``members.length * 152 - 12``); gap: between the
        buttons in a column."""
        inner = apps * 152 - 12 if inner is None else inner
        card = [10, 0, inner + 20, 300]
        listed = [{"kind": "button", "text": "Trio", "rect": [20, 10, inner, 52], "groups": [card]}]
        for i in range(apps):
            x = 20 + step * i
            column = [x, 68, 140, 90]
            listed.append({"kind": "button", "text": f"Space {i + 2}", "rect": [x, 68, 140, 44], "groups": [card, column]})
            for j, glyph in enumerate(layout):
                listed.append({"kind": "glyph", "text": glyph, "rect": [x + (44 + gap) * j, 114, 44, 44],
                               "groups": [card, column]})
        listed.append({"kind": "button", "text": "Rename", "rect": [20, 164, 90, 44], "groups": [card]})
        return listed

    def fails(self, listed, message):
        with self.assertRaisesRegex(RuntimeError, message):
            smoke.check_columns(listed)

    def test_the_shells_group_card_passes(self):
        smoke.check_columns(self.group())
        smoke.check_columns(self.group(layout=("‹", "›")))

    def test_columns_spilling_out_of_their_card_fail(self):
        # 12 px between the columns in a card still sized for 4 px (n × 144 − 4): the last × ends 6 px past the card.
        self.fails(self.group(inner=3 * 144 - 4), "not inside its card")

    def test_columns_as_close_as_the_buttons_inside_one_fail(self):
        self.fails(self.group(step=144, inner=3 * 144 - 4), "4 px apart, not 3 times the 4 px")

    def test_a_column_that_is_not_an_app_over_its_buttons_fails(self):
        self.fails(self.group(layout=()), "not an app with its move buttons")
        listed = self.group()
        rename = listed[-1]
        listed[-1] = dict(rename, groups=listed[1]["groups"])
        self.fails(listed, "not an app with its move buttons")
        listed = self.group()
        listed[2] = dict(listed[2], rect=[200, 114, 44, 44])
        self.fails(listed, "not an app with its move buttons|not inside its card")

    def test_columns_stacked_or_too_deep_or_missing_fail(self):
        listed = self.group()
        for c in listed[1 + 4:1 + 8]:
            c["rect"] = [c["rect"][0] - 152, c["rect"][1] + 100, *c["rect"][2:]]
            c["groups"] = [c["groups"][0], [20, 168, 140, 90]]
        self.fails(listed, "not side by side")
        listed = self.group()
        listed[3] = dict(listed[3], groups=listed[3]["groups"] + [[0, 0, 1, 1]])
        self.fails(listed, "not an app's column in a card")
        self.fails(self.group(apps=2), "2 app columns in its cards, not 3")

    def test_a_stacked_cards_apps_are_not_columns(self):
        stack = [dict(c, groups=c["groups"][:1]) for c in self.group(layout=())]
        smoke.check_columns(stack, apps=0)
        with self.assertRaisesRegex(RuntimeError, "3 app columns in its cards, not 0"):
            smoke.check_columns(self.group(layout=()), apps=0)


class ScrolledReadingOrderTest(unittest.TestCase):
    """The walk's expected order (``cycle_of``, which ``walk`` uses) with scrolling views (``controls()``'s
    ``views``, outermost first). That the shell gives ``views`` and that ``walk`` uses ``cycle_of`` are checked only
    in the guest, and there nothing tells outermost-first from innermost-first: the switcher's row of cards comes last
    in its view, so either reads the same."""

    @staticmethod
    def names(listed):
        return [listed[i]["name"] for i in smoke.cycle_of(listed)]

    @staticmethod
    def c(name, rect, views=(), card=None):
        return {"name": name, "rect": rect, "views": [list(v) for v in views], "card": card}

    def test_a_button_scrolled_up_behind_the_islands_row_is_read_after_it(self):
        # Desk with Settings open, as the guest drew it (27 November 2026): Desk's view starts at 56, below the
        # Island's row (0 to 44), and Search is scrolled up to 9, so only 56 to 68 of it shows. Its rectangle,
        # read with the window's, is centred in the Island's row and left of floe.
        view = [(0, 56, 1280, 700)]
        listed = [self.c("floe.", [408, 0, 56, 44]), self.c("Apps", [464, 0, 57, 44]),
                  self.c("Search anything", [185, 9, 590, 59], view), self.c("Pin", [185, 187, 218, 44], view),
                  self.c("Return to work", [971, 1096, 124, 44], view)]
        self.assertEqual(self.names(listed), ["floe.", "Apps", "Search anything", "Pin", "Return to work"])

    def test_the_order_in_a_view_does_not_depend_on_its_scroll(self):
        # A row of a 64 px tile left of a 44 px button, top-aligned, with the view starting at 56: read with what
        # shows of each, it came out button first while the row straddled the view's top or bottom edge.
        view = [(0, 56, 1280, 700)]
        for y in (300, 100, 40, 10, -20, -200, 740, 780, 1400):
            with self.subTest(y=y):
                listed = [self.c("above", [600, 0, 44, 44]), self.c("tile", [100, y, 300, 64], view),
                          self.c("button", [410, y, 100, 44], view), self.c("next row", [100, y + 80, 100, 44], view)]
                self.assertEqual(self.names(listed), ["above", "tile", "button", "next row"])

    def test_a_card_scrolled_up_behind_a_panels_header_is_read_after_it(self):
        # A list of cards whose view starts at 63, under a header row (13 to 57) with Clear all: a card scrolled
        # up to 13 has its Open folder centred in the header's row, left of Clear all.
        view = [(20, 63, 330, 500)]
        listed = [self.c("Clear all", [250, 13, 90, 44]), self.c("open", [40, 20, 120, 44], view),
                  self.c("close", [300, 13, 44, 44], view), self.c("next open", [40, 120, 120, 44], view)]
        self.assertEqual(self.names(listed), ["Clear all", "open", "close", "next open"])

    def test_a_panels_title_bar_is_read_after_its_rows(self):
        # ADR-0025 rule 4: Tab goes through Quick settings' rows first, then its title bar's tools and Close.
        view = [(20, 63, 330, 500)]
        listed = [self.c("Clear all", [250, 13, 90, 44]), self.c("Close", [300, 13, 44, 44]),
                  self.c("first row", [40, 80, 120, 44], view), self.c("second row", [40, 130, 120, 44], view)]
        for control in listed[:2]:
            control["tail"] = True
        self.assertEqual(self.names(listed), ["first row", "second row", "Clear all", "Close"])

    def test_a_view_in_a_scrolled_view_is_read_in_its_place(self):
        # A view scrolled down with a row of cards in it (a horizontal view of its own, as the switcher's spaces
        # are): a control above the outer view's top (20), the row of cards at 0, and a card's controls a block.
        outer, inner = (0, 20, 800, 700), (0, 0, 800, 200)
        card = [10, 0, 200, 180]
        listed = [self.c("space", [20, 10, 180, 44], (outer, inner), card),
                  self.c("pin", [20, 120, 80, 44], (outer, inner), card),
                  self.c("Close", [700, -30, 80, 44], (outer,)),
                  self.c("next space", [220, 10, 180, 44], (outer, inner), [210, 0, 200, 180]),
                  self.c("Layers", [20, 220, 120, 44], (outer,))]
        self.assertEqual(self.names(listed), ["Close", "space", "pin", "next space", "Layers"])

    def test_a_row_of_cards_scrolled_sideways_is_read_between_its_arrows(self):
        # A row of cards scrolled right, between a ‹ and a › of the outer view (the switcher's ‹ › sit above its row
        # instead): the first card is off to the left, past ‹. Read in the outer view's terms, it comes before ‹.
        outer, inner = (0, 20, 800, 700), (40, 20, 720, 200)
        listed = [self.c("‹", [0, 90, 36, 44], (outer,)),
                  self.c("first", [-150, 30, 180, 44], (outer, inner), [-160, 20, 200, 180]),
                  self.c("second", [60, 30, 180, 44], (outer, inner), [50, 20, 200, 180]),
                  self.c("›", [764, 90, 36, 44], (outer,))]
        self.assertEqual(self.names(listed), ["‹", "first", "second", "›"])


class RingTest(unittest.TestCase):
    FOCUS, BACKGROUND = (189, 218, 209), (28, 45, 54)

    def shot(self, box, thickness=2, size=(200, 120)):
        """A screenshot of a ring whose outer edge is ``box`` (float x, y, w, h), drawn with antialiased edges."""
        width, height = size
        x, y, w, h = box

        def cover(lo, hi, a, b):
            return max(0.0, min(hi, b) - max(lo, a))

        rows = []
        for py in range(height):
            row = bytearray()
            for px in range(width):
                inside_x, inside_y = cover(px, px + 1, x, x + w), cover(py, py + 1, y, y + h)
                hole_x = cover(px, px + 1, x + thickness, x + w - thickness)
                hole_y = cover(py, py + 1, y + thickness, y + h - thickness)
                amount = inside_x * inside_y - hole_x * hole_y
                row += bytes(round(f * amount + b * (1 - amount)) for f, b in zip(self.FOCUS, self.BACKGROUND)) + b"\xff"
            rows.append(row)
        return width, height, 4, rows

    def drawn(self, ring_box, control_y):
        button = {"kind": "button", "ring": [40, control_y, 100, 44, -3]}
        return smoke.ring_drawn(self.shot(ring_box), button, (0, 0), 200, self.FOCUS)

    def test_a_ring_three_px_outside_is_found_at_whole_and_half_pixels(self):
        self.assertIs(self.drawn((37, 17, 106, 50), 20), True)
        self.assertIs(self.drawn((37, 17.5, 106, 50), 20.5), True)

    def test_a_ring_two_px_away_from_its_place_is_not(self):
        self.assertIsNot(self.drawn((35, 15, 110, 54), 20), True)
        self.assertIsNot(self.drawn((39, 19, 102, 46), 20), True)

    def test_no_ring_is_not_a_ring(self):
        self.assertIs(self.drawn((0, 0, 0, 0), 20), False)


class PngTest(unittest.TestCase):
    def test_every_filter_type_decodes_to_the_same_pixels(self):
        # Pseudo-random pixels, so the Paeth predictor meets ties that only its own order resolves.
        width, height, bpp, seed = 64, 40, 4, 12345
        values = []
        for _ in range(width * height * bpp):
            seed = (seed * 1103515245 + 12345) % 2 ** 31
            values.append(seed >> 23)
        stride = width * bpp
        rows = [bytes(values[y * stride:(y + 1) * stride]) for y in range(height)]
        raw, prev = b"", bytes(stride)
        for y, row in enumerate(rows):  # filter types 0 to 4 in turn
            kind = y % 5
            out = bytearray()
            for i, value in enumerate(row):
                a = row[i - bpp] if i >= bpp else 0
                b, c = prev[i], prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                paeth = a if abs(p - a) <= abs(p - b) and abs(p - a) <= abs(p - c) else b if abs(p - b) <= abs(p - c) else c
                out.append((value - [0, a, b, (a + b) // 2, paeth][kind]) & 255)
            raw += bytes([kind]) + bytes(out)
            prev = row

        def chunk(kind, body):
            return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

        data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shot.png"
            path.write_bytes(data)
            self.assertEqual(smoke.png_pixels(path), (width, height, bpp, [bytearray(r) for r in rows]))

class RegistryProblemsTest(unittest.TestCase):
    """ADR-0025 rule 7's check (``registry_problems``), on hand-made registries, Niri layer lists and shell flags."""

    FLAGS = {name: False for name in ("desk", "overview", "pending", "search", "switcher", "quick", "notifications",
                                      "shortcuts", "island", "appmenu")}

    @staticmethod
    def surface(name, keyboard="none", visible=False):
        return {"name": name, "namespace": "flow-" + name, "open": visible, "visible": visible, "covered": False,
                "keyboard": keyboard}

    def check(self, surfaces, layers, **flags):
        registry = {"surfaces": [self.surface(*s) for s in surfaces]}
        return smoke.registry_problems(registry, [{"namespace": n, "keyboard_interactivity": k} for n, k in layers],
                                       dict(self.FLAGS, **flags))

    def test_one_open_surface_with_the_keyboard_is_fine(self):
        self.assertEqual(self.check([("quick", "exclusive", True), ("desk",)], [("flow-quick", "Exclusive"), ("flow-edge", "None")],
                                    quick=True), [])
        self.assertEqual(self.check([("quick",)], []), [])

    def test_a_layer_that_is_not_a_floe_surface_asking_for_the_keyboard(self):
        problems = self.check([("quick",)], [("flow-shortcuts-sheet", "Exclusive")])
        self.assertTrue(any("'flow-shortcuts-sheet' asks Niri for the keyboard" in p for p in problems), problems)

    def test_the_keyboard_goes_by_the_flags_not_by_what_a_surface_says_of_itself(self):
        # Desk with Quick settings over it: Quick settings has the keys, whatever Desk reports.
        problems = self.check([("desk", "exclusive", True), ("quick", "none", True)],
                              [("flow-desk", "Exclusive"), ("flow-quick", "None")], desk=True, quick=True)
        self.assertTrue(any("gives the keyboard to ['desk'], and its flags say ['quick']" in p for p in problems), problems)
        self.assertTrue(any("Niri gives the keyboard to ['flow-desk'], not ['flow-quick']" in p for p in problems), problems)
        # A surface asking for the keys while its flag says closed.
        problems = self.check([("search", "exclusive", True)], [("flow-search", "Exclusive")])
        self.assertTrue(any("flags say nothing" in p for p in problems), problems)

    def test_two_open_and_uncovered(self):
        problems = self.check([("quick", "exclusive", True), ("notifications", "exclusive", True)],
                              [("flow-quick", "Exclusive"), ("flow-notifications", "Exclusive")], quick=True, notifications=True)
        self.assertTrue(any("2 surfaces are open and uncovered at once" in p for p in problems), problems)

    def test_niri_disagrees_with_the_shell(self):
        problems = self.check([("quick", "exclusive", True)], [("flow-quick", "None")], quick=True)
        self.assertTrue(any("Niri gives the keyboard to nothing, not ['flow-quick']" in p for p in problems), problems)

    def test_a_hidden_surface_still_mapped(self):
        problems = self.check([("switcher",)], [("flow-switcher", "None")])
        self.assertTrue(any("flow-switcher is not shown but Niri still has its layer" in p for p in problems), problems)

    def test_the_island_at_the_edge_and_its_stack(self):
        # At the edge it asks for no keys; Quick settings opened from it has them.
        self.assertEqual(self.check([("island", "none", True)], [("flow-island", "None")], island=True, island_by="edge"), [])
        self.assertEqual(self.check([("island", "none", True), ("quick", "exclusive", True)],
                                    [("flow-island", "None"), ("flow-quick", "Exclusive")], island=True, island_by="edge", quick=True), [])
        problems = self.check([("island", "none", True)], [("flow-island", "None")], island=True, island_by="shortcut")
        self.assertTrue(any("flags say ['island']" in p for p in problems), problems)

    def test_overview_waiting_for_its_snapshot_has_no_keys_yet(self):
        self.assertEqual(self.check([("overview",)], [], pending=True), [])


if __name__ == "__main__":
    unittest.main()
