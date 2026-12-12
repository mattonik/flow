"""ADR-0020's daily log (session/trial_log.py): what Floe records, and how a day's line is counted from it."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
sys.path.append(str(Path(__file__).parent))  # test_flow_lock's stand-ins
import trial_log as tl  # noqa: E402

DAY = "2026-12-14"
T0 = datetime.datetime.fromisoformat(DAY + "T09:00").timestamp()
NAMES = {"flow-figma": "Figma", "firefox": "Firefox", "chromium-teams": "Teams", "chromium-chatgpt": "ChatGPT",
         "chromium-messages": "Messages", "foot": "Foot"}


def name(app_id):
    return NAMES.get(app_id)


def at(minutes):
    return T0 + minutes * 60


class LogCase(unittest.TestCase):
    """A state folder of its own, with recording on."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        (self.tmp / "runtime").mkdir()
        patcher = patch.dict(os.environ, {"XDG_STATE_HOME": str(self.tmp / "state"), "FLOW_TRIAL_LOG": "1",
                                          "XDG_RUNTIME_DIR": str(self.tmp / "runtime")})
        patcher.start()
        self.addCleanup(patcher.stop)
        names = patch("spaces.app_name", name)  # the apps' names, not this machine's desktop entries
        names.start()
        self.addCleanup(names.stop)

    def events(self, day=DAY):
        return tl.read_day(day)

    def line(self, day=DAY):
        return tl.day_line(day)


class RecordTest(LogCase):
    def test_events_go_to_their_local_day_as_one_line_each(self):
        tl.record("rearranged", t=at(0), place="Figma", how="by hand")
        tl.record("rearranged", t=at(24 * 60), place="Firefox", how="by hand")
        self.assertEqual([e["place"] for e in self.events()], ["Figma"])
        path = tl.log_dir() / f"{DAY}.jsonl"
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        self.assertEqual(len(path.read_text().splitlines()), 1)

    def test_nothing_is_written_unless_recording_is_on(self):
        with patch.dict(os.environ, {"FLOW_TRIAL_LOG": ""}):
            tl.record("rearranged", t=at(0), place="Figma")
            tl.flow_acted()
        self.assertFalse(tl.log_dir().exists())
        self.assertFalse((self.tmp / "runtime" / "flow-layout-acted").exists())

    def test_a_line_that_does_not_parse_is_skipped(self):
        tl.record("rearranged", t=at(0), place="Figma")
        with (tl.log_dir() / f"{DAY}.jsonl").open("a") as file:
            file.write('{"half\n')
        tl.record("rearranged", t=at(5), place="Figma")
        self.assertEqual(len(self.events()), 2)


class DayLineTest(LogCase):
    """A day's line, in the ADR's columns, from what was recorded."""

    def start(self, t=at(0)):
        tl.record("session-start", t=t, generation=225, system="msifr9zq", floe="52ee96b")

    def test_a_day_with_a_shell_crash_an_app_crash_and_its_recovery(self):
        self.start()
        tl.record("unit-failed", t=at(60), unit="flow-shell", result="signal", code="killed", status="KILL")
        tl.record("unit-start", t=at(60) + 3, unit="flow-shell")
        tl.record("app-crash", t=at(120), app="flow-figma", pid=40, signal="SIGSEGV", place="Figma", pin="fig")
        tl.record("place-back", t=at(122), pin="fig", app="flow-figma", place="Figma")
        self.assertEqual(self.line(), f"| {DAY} | Floe | generation 225 (Floe 52ee96b) | 0 | 0 | "
                         "2: shell (killed by SIGKILL; back in 3 s), Figma (SIGSEGV; place Figma back) |  |  |")

    def test_a_crash_whose_place_did_not_come_back(self):
        self.start()
        tl.record("app-crash", t=at(120), app="chromium-teams", signal="SIGABRT", place="Teams + ChatGPT + Messages",
                  pin="grp")
        tl.record("place-back", t=at(100), pin="grp", app="chromium-teams")  # before the crash: not its recovery
        tl.record("place-back", t=at(130), pin="grp", app="chromium-chatgpt")  # another app of the place
        tl.record("place-back", t=at(130), pin="fig", app="chromium-teams")  # another place
        tl.record("unit-failed", t=at(200), unit="flow-shell", result="core-dump", code="dumped", status="SEGV")
        self.assertIn("2: Teams (SIGABRT; place Teams + ChatGPT + Messages not back), "
                      "shell (SIGSEGV, core dumped; not back)", self.line())

    def test_a_place_that_comes_back_after_midnight_still_counts_as_back(self):
        tl.record("app-crash", t=at(14 * 60 + 50), app="flow-figma", signal="SIGSEGV", place="Figma", pin="fig")
        tl.record("place-back", t=at(15 * 60 + 10), pin="fig", app="flow-figma")  # 00:10 the next day
        self.assertIn("Figma (SIGSEGV; place Figma back)", self.line())

    def test_a_place_back_before_its_crash_was_written_is_back(self):
        """The crash's line is written once its core dump is found, which for a large process takes seconds: the app
        may be back in its place, and that written, first."""
        tl.record("place-back", t=at(120) + 3, pin="fig", app="flow-figma", place="Figma")
        tl.record("app-crash", t=at(120), app="flow-figma", pid=40, signal="SIGSEGV", place="Figma", pin="fig")
        self.assertIn("1: Figma (SIGSEGV; place Figma back)", self.line())

    def test_a_crash_is_back_only_by_its_own_app_after_it(self):
        tl.record("app-crash", t=at(120), app="foot", pid=41, signal="SIGSEGV", place="Foot + Figma", pin="grp")
        tl.record("place-back", t=at(120) - 0.01, pin="grp", app="foot")  # just before the crash
        tl.record("place-back", t=at(125), pin="grp", app="flow-figma")  # another app of the place, after it
        tl.record("place-back", t=at(125), pin="grp", app="*")  # an older log's "any window"
        self.assertIn("1: Foot (SIGSEGV; place Foot + Figma not back)", self.line())

    def test_a_crash_of_a_process_with_windows_in_two_places_names_both(self):
        tl.record("app-crash", t=at(120), app="firefox", pid=77, signal="SIGSEGV")  # a window in no place first
        tl.record("app-crash", t=at(120), app="firefox", pid=77, signal="SIGSEGV", place="Firefox", pin="web")
        tl.record("app-crash", t=at(120), app="firefox", pid=77, signal="SIGSEGV", place="Firefox + Teams", pin="grp")
        tl.record("place-back", t=at(121), pin="web", app="firefox")
        self.assertIn("| 1: Firefox (SIGSEGV; place Firefox back; place Firefox + Teams not back) |", self.line())

    def test_a_process_id_used_again_later_is_another_crash(self):
        tl.record("app-crash", t=at(120), app="foot", pid=50, signal="SIGSEGV")
        tl.record("app-crash", t=at(300), app="foot", pid=50, signal="SIGSEGV")
        self.assertIn("| 2: Foot (SIGSEGV), Foot (SIGSEGV) |", self.line())

    def test_one_systemd_oomd_kill_is_one_crash_with_each_place(self):
        for place, pin in (("Firefox", "web"), ("Firefox + Teams", "grp")):
            tl.record("app-crash", t=at(120), app="firefox", signal="systemd-oomd", place=place, pin=pin)
        tl.record("app-crash", t=at(120) + 2, app="firefox", signal="systemd-oomd")  # a second kill
        self.assertIn("| 2: Firefox (systemd-oomd; place Firefox not back; place Firefox + Teams not back), "
                      "Firefox (systemd-oomd) |", self.line())

    def test_a_shell_back_after_midnight_is_back(self):
        tl.record("unit-failed", t=at(15 * 60 - 0.5), unit="flow-shell", result="signal", code="killed", status="KILL")
        tl.record("unit-start", t=at(15 * 60 + 0.1), unit="flow-shell")  # 00:00:06 the next day
        self.assertIn("1: shell (killed by SIGKILL; back in 36 s)", self.line())

    def test_a_group_app_back_in_its_place_is_back(self):
        tl.record("app-crash", t=at(120), app="chromium-chatgpt", signal="SIGSEGV", place="Teams + ChatGPT", pin="grp")
        tl.record("place-back", t=at(121), pin="grp", app="chromium-chatgpt")
        self.assertIn("1: ChatGPT (SIGSEGV; place Teams + ChatGPT back)", self.line())

    def test_a_process_whose_windows_all_closed_crashed_once(self):
        for place in ("Firefox", "Firefox", None):  # three windows, one process
            tl.record("app-crash", t=at(120), app="firefox", pid=77, signal="SIGSEGV", place=place)
        tl.record("app-crash", t=at(300), app="firefox", pid=78, signal="SIGSEGV")
        self.assertIn("| 2: Firefox (SIGSEGV; place Firefox), Firefox (SIGSEGV) |", self.line())

    def test_a_lost_place(self):
        self.start()
        tl.record("places", t=at(1), moment="log out", expected=3, lost=["Teams + ChatGPT + Messages"])
        tl.record("places", t=at(300), moment="resume", expected=3, lost=[])
        tl.record("places", t=at(400), moment="restart", expected=2, lost=["Figma"], note="recovery paused")
        self.assertIn("| 2: Teams + ChatGPT + Messages (after log out), Figma (after restart, recovery paused) |",
                      self.line())

    def test_only_flow_made_layout_changes_count_zero(self):
        """Flow's own layout (a refresh, an action, a settle, recovery) is never a rearrangement."""
        watch = tl.Rearrangements()
        watch.state(GROUP_STATE, name)
        before = window(7, "chromium-teams", 1, 600)
        for step in range(5):
            watch.changes([(before, window(7, "chromium-teams", 1, 620 + step))], at(step), lambda: True)
        for places in watch.due(at(10)):  # as the controller records them
            tl.record("rearranged", t=at(10), place=" & ".join(places), how="by hand")
        self.start()
        self.assertIn(" | 0 | 0 | 0 |", self.line())

    def test_rearrangements_close_together_are_one(self):
        for seconds in (0, 1, 2.5, 5, 7.9, 30):
            tl.record("rearranged", t=at(10) + seconds, place="Figma")
        tl.record("rearranged", t=at(20), place="Firefox", how="Flow's keys")
        self.assertEqual(tl.count_rearrangements(self.events()), 3)  # 0-7.9 s, 30 s, and the key press
        self.assertIn("| 3: Figma (2), Firefox |", self.line())

    def test_a_shell_that_failed_with_the_session_is_the_session_crash(self):
        self.start()
        tl.record("unit-failed", t=at(30), unit="flow-shell", result="exit-code", code="exited", status="1")
        tl.record("session-end", t=at(30) + 1, result="core-dump", code="dumped", status="SEGV")
        self.assertIn("| 1: session (Niri SIGSEGV, core dumped) |", self.line())

    def test_a_shell_that_fails_as_the_session_ends_cleanly_is_no_crash(self):
        """At a log out Niri goes first, and the shell, its compositor gone, exits 255 before systemd stops it."""
        self.start()
        tl.record("unit-failed", t=at(30), unit="flow-shell", result="exit-code", code="exited", status="255")
        tl.record("session-end", t=at(30) + 1, result="success", code="exited", status="0")
        tl.record("unit-failed", t=at(40), unit="flow-shell", result="exit-code", code="exited", status="255")
        self.assertIn("| 1: shell (exit status 255; not back) |", self.line())

    def test_a_shell_crash_it_came_back_from_just_before_a_log_out_counts(self):
        self.start()
        tl.record("unit-failed", t=at(30), unit="flow-shell", result="signal", code="killed", status="KILL")
        tl.record("unit-start", t=at(30) + 2, unit="flow-shell")
        tl.record("session-end", t=at(30) + 8, result="success", code="exited", status="0")
        self.assertIn("| 1: shell (killed by SIGKILL; back in 2 s) |", self.line())

    def test_a_session_that_never_stopped(self):
        tl.record("session-lost", t=at(1), since=at(-600))
        self.start(at(1))
        self.assertIn("| 1: session (ended without stopping: power lost, a freeze or a forced power-off) |", self.line())

    def test_a_session_lost_is_on_the_day_it_was_last_seen(self):
        tl.record("session-start", t=at(-60))
        tl.record("lock", t=at(30))
        (tl.state_dir() / "trial" / "session-open").write_text(json.dumps({"t": at(-60)}))
        tl.session_start()  # days later
        self.assertEqual([(e["t"], e["since"]) for e in self.events() if e["kind"] == "session-lost"],
                         [(round(at(30), 3), at(-60))])

    def test_a_session_lost_after_midnight_is_on_the_day_it_was_last_seen(self):
        tl.record("session-start", t=at(-60))
        tl.record("lock", t=at(24 * 60 + 30))  # 09:30 the next day
        (tl.state_dir() / "trial" / "session-open").write_text(json.dumps({"t": at(-60)}))
        tl.session_start()
        next_day = (datetime.date.fromisoformat(DAY) + datetime.timedelta(days=1)).isoformat()
        self.assertEqual([e["t"] for e in self.events(next_day) if e["kind"] == "session-lost"],
                         [round(at(24 * 60 + 30), 3)])
        self.assertIn("| 1: session (ended without stopping", self.line(next_day))
        self.assertNotIn("session (ended", self.line())

    def test_a_clean_session_end_is_no_crash(self):
        self.start()
        tl.record("session-end", t=at(30), result="success", code="exited", status="0")
        self.assertIn(" | 0 | 0 | 0 |", self.line())

    def test_the_controller_coming_back(self):
        tl.record("controller-exit", t=at(5), how="exit status 1")
        tl.record("controller-start", t=at(5) + 2)
        self.assertIn("controller (exit status 1; back in 2 s)", self.line())

    def test_several_builds_in_a_day(self):
        self.start()
        tl.record("session-start", t=at(60), generation=226, system="aaaa1111", floe="0123abc")
        self.start(at(70))
        self.assertIn("| generation 225 (Floe 52ee96b); generation 226 (Floe 0123abc) |", self.line())

    def test_a_day_with_no_session_start_shows_the_running_build_today(self):
        tl.record("rearranged", t=at(0), place="Figma")
        self.assertIn("| system abcd1234 (Floe unknown) |",
                      tl.day_line(DAY, current_build={"generation": None, "system": "abcd1234", "floe": "unknown"}))

    def test_the_users_fields_and_corrected_counts(self):
        self.start()
        tl.record("rearranged", t=at(10), place="Figma")
        tl.record("places", t=at(20), moment="unlock", expected=3, lost=["Firefox"])
        tl.record("edit", t=at(180), missed="no", comfort=4)
        tl.record("edit", t=at(190), comfort=3, lost=0, missed="yes: Omarchy's | dock")
        self.assertTrue(self.line().endswith("| 1: Figma | 0 (recorded 1: Firefox (after unlock)) | 0 | yes: Omarchy's \\| dock | 3 |"))

    def test_add_from_the_command_line(self):
        self.start()
        with patch("sys.stdout"), patch.dict(os.environ, {"FLOW_TRIAL_LOG": ""}):  # the user's word, kept regardless
            tl.main(["add", "--date", DAY, "--missed", "no", "--comfort", "5"])
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                tl.main(["add", "--date", DAY, "--missed", "maybe"])
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                tl.main(["add", "--date", DAY, "--comfort", "6"])
            for command in ("add", "today"):
                with self.assertRaises(SystemExit), patch("sys.stderr"):
                    tl.main([command, "--date", "14 December", "--comfort", "3"][:5 if command == "add" else 3])
        self.assertTrue(self.line().endswith("| no | 5 |"))
        self.assertEqual(os.environ["FLOW_TRIAL_LOG"], "1")  # not left changed


class ExportTest(LogCase):
    def test_export_writes_every_day_and_keeps_the_rows_it_has_no_log_for(self):
        tl.record("rearranged", t=at(0), place="Figma")
        tl.record("rearranged", t=at(24 * 60), place="Figma")
        target = self.tmp / "out"
        target.mkdir()
        omarchy = f"| {DAY} | Omarchy | 3.1.0 | 0 | 0 | 0 | yes: groups | 4 |"
        earlier = "| 2026-12-13 | Floe | old | 9 | 9 | 9 | no | 3 |"  # a day logged elsewhere
        (target / "log.md").write_text(tl.HEADER + omarchy + "\n" + earlier + f"\n| {DAY} | Floe | stale | 5 | 5 | 5 |  |  |\n")
        tl.export(target)
        rows = [line for line in (target / "log.md").read_text().splitlines() if line.startswith("| 2026")]
        self.assertEqual(rows, [earlier, f"| {DAY} | Floe |  | 1: Figma | 0 | 0 |  |  |", omarchy,
                                "| 2026-12-15 | Floe |  | 1: Figma | 0 | 0 |  |  |"])


def window(ident, app, column, width, workspace=1, focused=False):
    return {"id": ident, "app_id": app, "workspace_id": workspace, "is_focused": focused, "title": "private title",
            "layout": {"pos_in_scrolling_layout": [column, 1], "tile_size": [float(width), 800.0]}}


GROUP_STATE = {
    "spaces": [{"id": 7, "group_id": "g", "members": [{"id": 7}, {"id": 8}]}, {"id": 9, "members": [{"id": 9}]}],
    "pins": [{"id": "p1", "window_ids": [10]}, {"id": "p2", "window_ids": []}],
    "other_pins": [{"id": "p3", "window_ids": [11]}],
    "all_windows": [{"id": i, "app_id": a, "title": "private title"} for i, a in
                    ((7, "chromium-teams"), (8, "chromium-chatgpt"), (9, "foot"), (10, "flow-figma"), (11, "firefox"))],
}


class RearrangementsTest(unittest.TestCase):
    """What counts as a hand rearrangement, from Niri's events."""

    def setUp(self):
        self.watch = tl.Rearrangements()
        self.watch.state(GROUP_STATE, name)

    def change(self, before, after, now, flow=False):
        """The places of the rearrangement the change begins, once it has settled; else None."""
        self.watch.changes([(before, after)], now, lambda: flow)
        begun = self.watch.due(now + tl.SETTLE)
        return begun[0] if begun else None

    def test_places_are_named_by_their_apps_never_their_titles(self):
        self.assertEqual(self.watch.places, {7: "Teams + ChatGPT", 8: "Teams + ChatGPT", 10: "Figma", 11: "Firefox"})

    def test_a_hand_resize_of_a_place_counts_once_however_long_the_drag(self):
        self.assertEqual(self.change(window(10, "flow-figma", 1, 600), window(10, "flow-figma", 1, 640), 100.0),
                         ["Figma"])
        for step in range(1, 20):  # the drag goes on, a size every quarter second
            self.assertIsNone(self.change(window(10, "flow-figma", 1, 640), window(10, "flow-figma", 1, 640 + step),
                                          100.0 + step * 0.25))
        self.assertEqual(self.change(window(10, "flow-figma", 1, 700), window(10, "flow-figma", 1, 600),
                                     100.0 + 4.75 + tl.GAP + 0.1), ["Figma"])

    def test_a_window_that_is_no_place_does_not_count(self):
        self.assertIsNone(self.change(window(9, "foot", 3, 600), window(9, "foot", 3, 700), 100.0))

    def test_a_move_to_another_workspace_counts(self):
        self.assertEqual(self.change(window(11, "firefox", 2, 600), window(11, "firefox", 1, 600, workspace=2), 100.0),
                         ["Firefox"])

    def test_a_window_that_leaves_every_workspace_does_not_count(self):
        """Niri shows a window with no workspace as it goes (its app closing it, or the display it was on)."""
        self.assertIsNone(self.change(window(11, "firefox", 2, 600), window(11, "firefox", 2, 600, workspace=None), 100.0))

    def test_a_column_move_counts_for_the_focused_window_only(self):
        self.assertIsNone(self.change(window(10, "flow-figma", 1, 600), window(10, "flow-figma", 2, 600), 100.0))
        self.assertEqual(self.change(window(10, "flow-figma", 1, 600), window(10, "flow-figma", 2, 600, focused=True),
                                     100.0), ["Figma"])

    def test_reflow_after_a_window_opens_or_closes_does_not_count(self):
        self.watch.opened_or_closed(100.0)
        self.assertIsNone(self.change(window(7, "chromium-teams", 1, 600), window(7, "chromium-teams", 1, 800),
                                      100.0 + tl.SETTLE - 0.1))
        self.assertEqual(self.change(window(7, "chromium-teams", 1, 800), window(7, "chromium-teams", 1, 600),
                                     100.0 + tl.SETTLE + 0.1), ["Teams + ChatGPT"])

    def test_every_column_resized_at_once_is_a_display_change(self):
        changes = [(window(10, "flow-figma", 1, 600), window(10, "flow-figma", 1, 480)),
                   (window(11, "firefox", 2, 600), window(11, "firefox", 2, 480))]
        self.watch.changes(changes, 100.0, lambda: False)
        self.assertEqual(self.watch.due(200.0), [])

    def test_a_change_just_before_a_window_closes_is_its_reflow(self):
        """Niri may tell the windows a close moved before the close itself."""
        self.watch.changes([(window(10, "flow-figma", 2, 600), window(10, "flow-figma", 1, 600, focused=True))], 100.0,
                           lambda: False)
        self.assertEqual(self.watch.next_due(), 100.0 + tl.SETTLE)
        self.assertEqual(self.watch.due(100.0 + tl.SETTLE - 0.1), [])
        self.watch.opened_or_closed(100.0 + tl.SETTLE - 0.1)
        self.assertEqual((self.watch.due(200.0), self.watch.next_due()), ([], None))
        self.assertEqual(self.change(window(10, "flow-figma", 1, 600), window(10, "flow-figma", 1, 640), 300.0),
                         ["Figma"])

    def test_flow_made_changes_do_not_count_nor_extend_a_rearrangement(self):
        self.assertIsNone(self.change(window(10, "flow-figma", 1, 600), window(10, "flow-figma", 1, 640), 100.0,
                                      flow=True))
        self.assertEqual(self.change(window(10, "flow-figma", 1, 640), window(10, "flow-figma", 1, 600), 101.0),
                         ["Figma"])

    def test_flow_made_is_asked_only_when_a_change_would_count(self):
        asked = []
        self.watch.changes([(window(9, "foot", 3, 600), window(9, "foot", 3, 700))], 100.0,
                           lambda: asked.append(1) or False)
        self.assertEqual(asked, [])

    def test_flow_acted_marks_the_runtime_folder(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, {"XDG_RUNTIME_DIR": folder, "FLOW_TRIAL_LOG": "1"}):
            self.assertFalse(tl.flow_acted_recently())
            tl.flow_acted()
            self.assertTrue(tl.flow_acted_recently())
            self.assertFalse(tl.flow_acted_recently(now=Path(folder, "flow-layout-acted").stat().st_mtime
                                                    + tl.FLOW_GRACE + 0.1))


class CrashSourcesTest(LogCase):
    def test_a_unit_that_stopped_cleanly_is_no_crash(self):
        self.assertIsNone(tl.unit_stopped("flow-shell", {"SERVICE_RESULT": "success", "EXIT_CODE": "killed",
                                                         "EXIT_STATUS": "TERM"}))
        failed = tl.unit_stopped("flow-shell", {"SERVICE_RESULT": "signal", "EXIT_CODE": "killed", "EXIT_STATUS": "KILL"})
        self.assertEqual((failed["unit"], failed["result"], failed["status"]), ("flow-shell", "signal", "KILL"))

    def test_a_session_that_never_ended_is_found_at_the_next_start(self):
        with patch.object(tl, "build", return_value={"generation": 225, "system": "msifr9zq", "floe": "52ee96b"}):
            tl.session_start()
            tl.session_end(env={"SERVICE_RESULT": "success"})
            tl.session_start()
            tl.session_start()  # the one before never ended
        kinds = [e["kind"] for e in tl.read_day(datetime.date.today().isoformat())]
        self.assertEqual(kinds, ["session-start", "session-end", "session-start", "session-lost", "session-start"])

    def test_a_closed_window_whose_process_dumped_core_is_a_crash(self):
        journal = lambda: "\n".join([json.dumps({"COREDUMP_PID": "41", "COREDUMP_SIGNAL_NAME": "SIGSEGV"}),
                                     json.dumps({"COREDUMP_PID": "4242", "COREDUMP_SIGNAL_NAME": "SIGBUS"})])
        event = tl.app_closed(4242, "flow-figma", "Figma", at(5), pin="fig", journal=journal, sleep=lambda _: None)
        self.assertEqual((event["app"], event["pid"], event["signal"], event["place"], event["pin"], event["t"]),
                         ("flow-figma", 4242, "SIGBUS", "Figma", "fig", round(at(5), 3)))

    def test_a_window_closed_without_a_core_dump_is_no_crash(self):
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds
        asked = []
        self.assertIsNone(tl.app_closed(4242, "foot", None, at(5), wait=30, journal=lambda: asked.append(clock[0]) or "",
                                        sleep=sleep, clock=lambda: clock[0]))
        # It asked again until the wait was over, less and less often.
        self.assertEqual(asked, [0.0, 1.0, 3.0, 7.0, 15.0, 23.0, 30.0])
        self.assertEqual(self.events(), [])

    def test_systemd_results_in_a_few_words(self):
        self.assertEqual(tl.how_unit_ended("signal", "killed", "KILL"), "killed by SIGKILL")
        self.assertEqual(tl.how_unit_ended("core-dump", "dumped", "SEGV"), "SIGSEGV, core dumped")
        self.assertEqual(tl.how_unit_ended("exit-code", "exited", "1"), "exit status 1")
        self.assertEqual(tl.how_unit_ended("watchdog", None, None), "watchdog")


def pins_file(state, pins):
    state.mkdir(parents=True, exist_ok=True)
    displays = {p["display"]: {"label": "A display"} for p in pins if p.get("display")}
    (state / "spaces.json").write_text(json.dumps({"version": 2, "displays": displays, "pins": pins}))


PINS = [{"id": "fig", "label": "Inbox - private", "app_id": "flow-figma", "display": None},
        {"id": "web", "label": "private", "app_id": "firefox", "display": None},
        {"id": "grp", "label": "Chat", "app_id": "chromium-teams", "group_id": "g",
         "members": ["chromium-teams", "chromium-chatgpt", "chromium-messages"], "display": None},
        {"id": "gone", "label": "x", "app_id": "foot", "display": "edid:gone"}]


def observed(open_ids, other=()):
    return lambda: {"pins": [{"id": i, "window_ids": [1] if i in open_ids else []} for i in ("fig", "web", "grp")
                             if i not in other],
                    "other_pins": [{"id": i, "display_state": "connected", "window_ids": [1] if i in open_ids else []}
                                   for i in other] + [{"id": "gone", "display_state": "disconnected", "window_ids": []}]}


class PlacesTest(LogCase):
    def setUp(self):
        super().setUp()
        self.state = tl.state_dir()
        pins_file(self.state, PINS)

    def test_a_crash_of_a_window_in_no_place_has_none_though_its_app_is_pinned(self):
        journal = lambda: json.dumps({"COREDUMP_PID": "7", "COREDUMP_SIGNAL_NAME": "SIGSEGV"})  # noqa: E731
        with patch.object(tl, "app_label", side_effect=lambda app, n=None: name(app) or app):
            self.assertEqual([tl.app_closed(7, "firefox", None, at(5), journal=journal).get(k) for k in ("place", "pin")],
                             [None, None])  # firefox is pinned ("web"), this window was not in it
            self.assertEqual([tl.app_closed(7, "firefox", "Web", at(5), "g", journal=journal)[k] for k in ("place", "pin")],
                             ["Web", "g"])

    def test_places_on_connected_displays_by_their_apps_names(self):
        places = tl.places_now(self.state, name, observe=observed({"fig"}, other=("web",)))
        self.assertEqual({k: (v["name"], v["open"]) for k, v in places.items()},
                         {"fig": ("Figma", True), "web": ("Firefox", False), "grp": ("Teams + ChatGPT + Messages", False)})

    def test_unlock_names_the_places_open_at_lock_without_a_window_now(self):
        with patch.object(tl, "asleep", return_value=100.0):
            tl.lock_snapshot(self.state, tl.places_now(self.state, name, observe=observed({"fig", "grp"})))
        with patch.object(tl, "asleep", return_value=100.5):
            event = tl.unlock_check(self.state, tl.places_now(self.state, name, observe=observed({"fig"})))
        self.assertEqual((event["moment"], event["expected"], event["lost"]), ("unlock", 2, ["Teams + ChatGPT + Messages"]))
        self.assertFalse((self.tmp / "runtime" / "flow-trial-lock.json").exists())

    def test_an_unlock_after_the_machine_slept_is_a_resume(self):
        with patch.object(tl, "asleep", return_value=100.0):
            tl.lock_snapshot(self.state, tl.places_now(self.state, name, observe=observed({"fig"})))
        with patch.object(tl, "asleep", return_value=3700.0):
            event = tl.unlock_check(self.state, tl.places_now(self.state, name, observe=observed({"fig"})))
        self.assertEqual((event["moment"], event["lost"]), ("resume", []))

    def test_the_time_asleep_the_lock_read_is_kept(self):
        """The lock reads the time asleep as it starts; the places may be noted after the machine slept."""
        with patch.object(tl, "asleep", return_value=3700.0):
            tl.lock_snapshot(self.state, tl.places_now(self.state, name, observe=observed({"fig"})), slept=100.0)
            event = tl.unlock_check(self.state, tl.places_now(self.state, name, observe=observed({"fig"})))
        self.assertEqual(event["moment"], "resume")

    def test_the_lock_reads_the_time_asleep_as_it_starts(self):
        import flow_lock
        clocks = {"boot": 200.0, "monotonic": 150.0}
        with patch.object(flow_lock.subprocess, "Popen") as popen, \
                patch.object(flow_lock.time, "CLOCK_BOOTTIME", "boot", create=True), \
                patch.object(flow_lock.time, "CLOCK_MONOTONIC", "monotonic"), \
                patch.object(flow_lock.time, "clock_gettime", side_effect=clocks.get):
            flow_lock.trial_log({"FLOW_TRIAL_LOG": "1"}, "lock")
        self.assertEqual(popen.call_args.args[0][-4:], ["trial_log", "lock", "--asleep", "50.000"])
        with patch("sys.stdout"), patch.object(tl, "lock_snapshot") as snapshot:
            tl.main(["lock", "--asleep", "50.000"])
        self.assertEqual(snapshot.call_args.kwargs, {"slept": 50.0})

    def test_only_the_lock_reads_the_time_asleep(self):
        """``unlock`` takes no --asleep: given one, its process would stop on the argument and check nothing."""
        import flow_lock
        with patch.object(flow_lock.subprocess, "Popen") as popen, \
                patch.object(flow_lock.time, "CLOCK_BOOTTIME", "boot", create=True), \
                patch.object(flow_lock.time, "CLOCK_MONOTONIC", "monotonic"), \
                patch.object(flow_lock.time, "clock_gettime", side_effect={"boot": 200.0, "monotonic": 150.0}.get):
            flow_lock.trial_log({"FLOW_TRIAL_LOG": "1"}, "unlock")
        self.assertEqual(popen.call_args.args[0][-3:], ["-m", "trial_log", "unlock"])
        with patch("sys.stderr"), self.assertRaises(SystemExit):
            tl.main(["unlock", "--asleep", "50.000"])

    def test_places_niri_does_not_answer_for_are_told_not_raised(self):
        with patch.object(tl, "places_now", side_effect=subprocess.CalledProcessError(1, ["niri"])), \
                patch("sys.stderr"):
            tl.lock_snapshot(self.state)
            self.assertFalse((self.tmp / "runtime" / "flow-trial-lock.json").exists())
            (self.tmp / "runtime" / "flow-trial-lock.json").write_text(json.dumps({"open": ["fig"], "asleep": 0}))
            unlock = tl.unlock_check(self.state)
            login = tl.login_check(self.state, {"flow-figma"}, {}, True, boot="b")
        self.assertEqual([(e["moment"], "niri" in e["error"]) for e in (unlock, login)], [("unlock", True), ("login", True)])

    def test_an_unlock_with_no_lock_noted_records_nothing(self):
        self.assertIsNone(tl.unlock_check(self.state, {}))
        self.assertEqual(self.events(datetime.date.today().isoformat()), [])

    def test_at_login_only_places_the_saved_session_held_are_expected(self):
        saved = {"flow-figma", "chromium-teams", "chromium-chatgpt", "chromium-messages"}  # Firefox was closed
        places = tl.places_now(self.state, name, observe=observed({"grp"}))
        first = tl.login_check(self.state, saved, {"message": "ready"}, True, places, boot="boot-1")
        again = tl.login_check(self.state, saved, {"message": "ready"}, True, places, boot="boot-1")
        rebooted = tl.login_check(self.state, saved, {"error": "paused", "paused": True}, True, places, boot="boot-2")
        self.assertEqual([(e["moment"], e["expected"], e["lost"], e.get("note")) for e in (first, again, rebooted)],
                         [("login", 2, ["Figma"], None), ("log out", 2, ["Figma"], None),
                          ("restart", 2, ["Figma"], "recovery paused")])

    def test_the_reason_a_place_was_not_brought_back(self):
        saved = {"flow-figma"}
        places = tl.places_now(self.state, name, observe=observed(set()))
        notes = [tl.login_check(self.state, saved, answer, on, places, boot="b").get("note")
                 for answer, on in (({"message": "ready"}, False), ({"set_aside": "2026-12-14"}, True))]
        self.assertEqual(notes, ["recovery off", "session set aside"])

    def test_a_place_flow_finds_available_is_open(self):
        """A pinned place whose app runs but whose window Flow shows elsewhere (``available``) is not lost."""
        places = tl.places_now(self.state, name, observe=lambda: {
            "pins": [{"id": "fig", "window_ids": [], "available": True}, {"id": "web", "window_ids": []}]})
        self.assertEqual({k: v["open"] for k, v in places.items()}, {"fig": True, "web": False})

    def test_the_controller_exiting_in_a_few_words(self):
        tl.main(["controller-exit", "1"])
        tl.main(["controller-exit", "9", "1"])  # a signal, as the shell's Process reports a crash
        self.assertEqual([e["how"] for e in self.events(datetime.date.today().isoformat())],
                         ["exit status 1", "crashed"])

    def test_the_saved_sessions_apps(self):
        path = self.tmp / "session.json"
        path.write_text(json.dumps({"windows": [{"app_id": "flow-figma", "label": "x"}, {"app_id": "firefox"}, {}]}))
        self.assertEqual(tl.saved_apps(path), {"flow-figma", "firefox"})
        self.assertEqual(tl.saved_apps(self.tmp / "missing.json"), set())


class BuildTest(unittest.TestCase):
    def test_the_generation_the_running_system_is(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = root / "nix/store"
            for name_ in ("aaaa1111-nixos-system-floe-test", "bbbb2222-nixos-system-floe-test"):
                (store / name_).mkdir(parents=True)
            profiles = root / "profiles"
            profiles.mkdir()
            (profiles / "system-223-link").symlink_to(store / "bbbb2222-nixos-system-floe-test")  # the same again
            (profiles / "system-224-link").symlink_to(store / "aaaa1111-nixos-system-floe-test")
            (profiles / "system-225-link").symlink_to(store / "bbbb2222-nixos-system-floe-test")
            (root / "run").mkdir()
            (root / "run/current-system").symlink_to(store / "bbbb2222-nixos-system-floe-test")
            (root / "run/booted-system").symlink_to(store / "aaaa1111-nixos-system-floe-test")
            (root / "etc").mkdir()
            (root / "etc/flow-revision").write_text("52ee96b\n")
            self.assertEqual(tl.build(root, profiles), {"generation": 225, "system": "bbbb2222", "floe": "52ee96b",
                                                        "booted": 224})
            (root / "etc/flow-revision").unlink()
            self.assertEqual(tl.build(root, profiles)["floe"], "unknown")



class HooksTest(LogCase):
    """Where Floe's parts append to the log: flow-spaces, the lock and recovery."""

    def test_flows_own_niri_actions_mark_the_layout_as_flows(self):
        import spaces
        with patch.object(spaces.subprocess, "check_output", return_value=""):
            spaces.command("msg", "windows")
            self.assertFalse(tl.flow_acted_recently())
            spaces.command("action", "move-column-to-index", 1)
        self.assertTrue(tl.flow_acted_recently())

    def test_a_resize_with_flows_keys_of_a_place_is_a_rearrangement(self):
        import spaces
        state = dict(GROUP_STATE, all_windows=[dict(w, focused=w["id"] == 10) for w in GROUP_STATE["all_windows"]])
        with patch.object(spaces, "_run_locked", side_effect=lambda *a: json.loads(json.dumps(state))), \
                patch.object(spaces, "app_name", side_effect=name):
            spaces.run_locked(self.tmp, "resize", "wider", emit=False)
            spaces.run_locked(self.tmp, "refresh", None, emit=False)
            state["all_windows"] = [dict(w, focused=w["id"] == 9) for w in GROUP_STATE["all_windows"]]
            spaces.run_locked(self.tmp, "resize", "wider", emit=False)  # a window that is no place
        self.assertEqual([(e["place"], e["how"]) for e in self.events(datetime.date.today().isoformat())],
                         [("Figma", "Flow's keys")])

    def test_the_lock_notes_the_places_at_lock_and_checks_them_at_unlock(self):
        import flow_lock
        from test_flow_lock import Stage
        patch.object(flow_lock.signal, "signal").start()
        patch.object(flow_lock, "own_cgroup", lambda: None).start()
        patch.object(flow_lock.resource, "setrlimit").start()
        patch.object(flow_lock, "SWAYLOCK_PAUSE", 0.01).start()
        self.addCleanup(patch.stopall)
        for plan, expected in (({"quickshell": ["ready0"]}, ["lock", "unlock"]),
                               ({"quickshell": ["exit255"], "swaylock": ["fail2"] * 20}, ["lock"])):
            stage = Stage(**plan)
            self.addCleanup(stage.close)
            calls = []
            with patch.object(flow_lock, "PAM_DIR", str(stage.pam)), \
                    patch.object(flow_lock, "trial_log", side_effect=lambda env, what: calls.append(what)):
                flow_lock.main(stage.argv(), stage.env)
            self.assertEqual(calls, expected)

    def test_the_locks_log_process_starts_only_where_the_wrapper_asks(self):
        import flow_lock
        with patch.object(flow_lock.subprocess, "Popen") as popen:
            self.assertIsNone(flow_lock.trial_log({"PATH": "/bin"}, "lock"))
            flow_lock.trial_log({"FLOW_TRIAL_LOG": "1"}, "unlock")
        self.assertEqual(popen.call_args.args[0][-3:], ["-m", "trial_log", "unlock"])

    def test_recovery_checks_the_places_once_per_niri_instance(self):
        import restore
        session = self.tmp / "state" / "flow" / "session.json"
        session.parent.mkdir(parents=True, exist_ok=True)
        session.write_text(json.dumps({"windows": [{"app_id": "flow-figma"}]}))
        checks = []
        # (the shell's start, its Niri instance, whether a shell before it in that instance got as far as recovery)
        for op, instance, before in (("auto-start", "a", False), ("auto-start", "a", True), ("auto-save", "a", True),
                                     ("auto-seen", "b", False), ("auto-start", "c", True), ("auto-start", "c", True)):
            marker = self.tmp / "runtime" / f"flow-recovery-{instance}"
            if not before:
                marker.unlink(missing_ok=True)
            with patch.object(sys, "argv", ["flow-recovery", op]), \
                    patch.object(restore, "recovery_marker", return_value=marker), \
                    patch.object(restore, "automatic", side_effect=lambda op, path: (marker.write_text("ready"),
                                                                                     {"message": "ready"})[1]), \
                    patch.object(restore, "aside_answer", return_value={}), patch("sys.stdout"), \
                    patch.object(tl, "login_check", side_effect=lambda *a: checks.append((op, instance, a[1], a[3]))):
                if instance == "c" and not marker.exists():
                    marker.write_text("paused")  # c's first shell was stopped during its restore, before the check
                restore.main()
        self.assertEqual(checks, [("auto-start", "a", {"flow-figma"}, True), ("auto-seen", "b", {"flow-figma"}, False),
                                  ("auto-start", "c", {"flow-figma"}, True)])

    def test_a_shell_start_beside_another_leaves_the_check_to_it_and_recovery_answers_either_way(self):
        import restore
        marker, checks, said = self.tmp / "runtime" / "flow-recovery-d", [], []

        def recovering(op, path):  # another shell start claims the check while this one's recovery runs
            (self.tmp / "runtime" / "flow-trial-login-d").touch()
            return {"message": "ready"}
        for found in (lambda: marker, lambda: (_ for _ in ()).throw(KeyError("XDG_RUNTIME_DIR"))):
            with patch.object(sys, "argv", ["flow-recovery", "auto-start"]), \
                    patch.object(restore, "recovery_marker", side_effect=found), \
                    patch.object(restore, "automatic", side_effect=recovering), \
                    patch.object(restore, "aside_answer", return_value={}), \
                    patch("builtins.print", side_effect=lambda text, **_: said.append(text)), \
                    patch.object(tl, "login_check", side_effect=lambda *a: checks.append(a)):
                restore.main()
        self.assertEqual(checks, [])
        self.assertEqual([t for t in said if t.startswith("{")], ['{"message": "ready"}'] * 2)


if __name__ == "__main__":
    unittest.main()
