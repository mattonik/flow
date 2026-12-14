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
        # first), so its buttons follow their app, not the row across all three apps.
        card, after = [10, 0, 464, 240], [484, 0, 220, 240]
        columns = [[20 + 152 * i, 68, 140, 90] for i in range(3)]

        def c(name, x, y, w=44, h=44, groups=(card,)):
            return {"name": name, "start": [x, y, w, h], "card": groups[0], "groups": [list(g) for g in groups]}

        controls = [c("Space 2 + Space 3 + Space 4", 20, 10, 444, 52)]
        for i, column in enumerate(columns):
            x = column[0]
            controls += [c(f"Space {i + 2}", x, 68, 140, groups=(card, column)), c(f"↑ {i}", x, 114, groups=(card, column)),
                         c(f"↓ {i}", x + 48, 114, groups=(card, column)), c(f"× {i}", x + 96, 114, groups=(card, column))]
        controls += [c("Rename", 20, 164, 90), c("Side by side", 114, 164, 120), c("Space 5", 494, 10, 200, 84, (after,))]
        self.assertEqual([x["name"] for x in smoke.reading_order(list(reversed(controls)))],
                         [x["name"] for x in controls])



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


if __name__ == "__main__":
    unittest.main()
