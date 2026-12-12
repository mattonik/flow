"""The check 6 guest test's own parts that run without a session: what it hears, what it sees and what it launches."""

import math
import shlex
import struct
import unittest
import zlib

import niri_call_smoke as smoke
from niri_portals_smoke import Image, png

TEAMS_EXEC = "/nix/store/abc-chromium-157/bin/chromium --ozone-platform=wayland --app=https://teams.microsoft.com/"


def gradient(width, height):
    """A PNG whose pixel at (x, y) is (x, y, 0): every block of a grid has a mean of its own."""
    raw = b"".join(b"\0" + b"".join(bytes((x, y, 0)) for x in range(width)) for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def sine(frequency, amplitude, seconds=0.5, rate=smoke.RATE):
    return [int(amplitude * math.sin(2 * math.pi * frequency * i / rate)) for i in range(int(rate * seconds))]


class ToneTest(unittest.TestCase):
    def test_a_tone_is_heard_at_its_frequency_only(self):
        samples = sine(440, 8000)
        self.assertAlmostEqual(smoke.tone_amplitude(samples, 440), 8000, delta=80)
        self.assertLess(smoke.tone_amplitude(samples, 1000), 80)

    def test_another_tone_is_not_heard_at_440(self):
        self.assertLess(smoke.tone_amplitude(sine(1000, 8000), 440), 80)

    def test_silence_and_nothing(self):
        self.assertEqual(smoke.tone_amplitude([0] * 4800, 440), 0)
        self.assertEqual(smoke.tone_amplitude([], 440), 0)


class EnergyTest(unittest.TestCase):
    def test_a_steady_level_from_two_readings(self):
        # A level of 0.1 for 2 s adds 0.1² × 2 to the total.
        self.assertAlmostEqual(smoke.energy_rms(0.5, 0.5 + 0.02, 2), 0.1)

    def test_no_time_or_no_energy(self):
        self.assertEqual(smoke.energy_rms(0.5, 0.5, 2), 0)
        self.assertEqual(smoke.energy_rms(0.5, 0.6, 0), 0)
        self.assertEqual(smoke.energy_rms(0.6, 0.5, 2), 0)  # a reset stream counts as silence, not an error


class BarsTest(unittest.TestCase):
    def test_the_pattern_as_a_codec_moves_it(self):
        measured = [[255, 255, 255], [255, 254, 4], [1, 255, 253], [4, 254, 2], [255, 0, 249], [254, 0, 4], [0, 1, 249]]
        self.assertTrue(smoke.bars_match(measured))

    def test_bars_out_of_order_or_missing(self):
        self.assertFalse(smoke.bars_match(list(reversed(smoke.SMPTE))))
        self.assertFalse(smoke.bars_match(smoke.SMPTE[:6]))
        self.assertFalse(smoke.bars_match([]))

    def test_a_grey_frame_is_not_the_pattern(self):
        self.assertFalse(smoke.bars_match([(128, 128, 128)] * 7))


class BlocksTest(unittest.TestCase):
    def test_the_same_picture_matches_every_block(self):
        image = Image(png(64, 40, (10, 200, 30)))
        means = smoke.block_means(image, 16, 10)
        self.assertEqual(len(means), 160)
        self.assertEqual(smoke.matching_blocks(means, means), 160)
        self.assertEqual(means[0], (10, 200, 30))

    def test_each_block_is_the_mean_of_its_own_part_of_the_picture(self):
        # 4 × 2 blocks of 16 × 20 pixels: block (c, r) spans x 16c to 16c+15 and y 20r to 20r+19, means 16c+7.5 and
        # 20r+9.5.
        means = smoke.block_means(Image(gradient(64, 40)), 4, 2)
        expected = [(16 * c + 7.5, 20 * r + 9.5) for r in range(2) for c in range(4)]
        self.assertEqual(len(means), 8)
        for (red, green, _), (x, y) in zip(means, expected):
            self.assertAlmostEqual(red, x, delta=2)
            self.assertAlmostEqual(green, y, delta=2)

    def test_another_colour_matches_none(self):
        a = smoke.block_means(Image(png(64, 40, (10, 200, 30))), 16, 10)
        b = smoke.block_means(Image(png(64, 40, (10, 140, 30))), 16, 10)
        self.assertEqual(smoke.matching_blocks(a, b), 0)
        self.assertEqual(smoke.matching_blocks(a, b, tolerance=60), 160)


class WindowFrameTest(unittest.TestCase):
    def test_the_window_and_its_border(self):
        # Measured in the guest: 314 px for a 300 px window, 434 px for a 426 px one.
        self.assertTrue(smoke.window_frame_fits(314, 300))
        self.assertTrue(smoke.window_frame_fits(434, 426))
        self.assertTrue(smoke.window_frame_fits(300, 300))

    def test_the_screen_or_a_narrower_frame_is_not_the_window(self):
        self.assertFalse(smoke.window_frame_fits(1280, 300))
        self.assertFalse(smoke.window_frame_fits(299, 300))
        self.assertFalse(smoke.window_frame_fits(333, 300))


class ExecTest(unittest.TestCase):
    def test_the_installed_chromium_and_flags_with_the_runs_profile_and_page(self):
        argv = shlex.split(smoke.call_exec(TEAMS_EXEC, "http://127.0.0.1:4000/call/", "/tmp/profile dir"))
        self.assertEqual(argv, ["/nix/store/abc-chromium-157/bin/chromium", "--ozone-platform=wayland",
                                "--user-data-dir=/tmp/profile dir", "--password-store=basic",
                                "--app=http://127.0.0.1:4000/call/"])

    def test_a_flag_the_module_adds_comes_along(self):
        argv = shlex.split(smoke.call_exec(TEAMS_EXEC.replace("--app=", "--enable-features=X --app="), "U", "P"))
        self.assertIn("--enable-features=X", argv)
        self.assertEqual(argv[-1], "--app=U")

    def test_an_entry_that_is_not_a_chromium_app_is_refused(self):
        with self.assertRaises(ValueError):
            smoke.call_exec("/bin/firefox --app=https://teams.microsoft.com/", "U", "P")
        with self.assertRaises(ValueError):
            smoke.call_exec("/nix/store/x/bin/chromium --ozone-platform=wayland", "U", "P")


if __name__ == "__main__":
    unittest.main()
