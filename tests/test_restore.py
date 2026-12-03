import calendar
import contextlib
import fcntl
import io
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
spec = importlib.util.spec_from_file_location("restore", Path(__file__).parents[1] / "session/restore.py")
restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(restore)


def full_disk(*states):
    """Writes of a reopen record in one of ``states`` fail as on a full disk: its data is refused."""
    import state_files
    write = state_files.replace_durably

    def failing(path, data, *args, **kwargs):
        if restore.REOPENED in path.name and data.decode().startswith(states):
            raise OSError(28, "No space left on device")
        return write(path, data, *args, **kwargs)
    return patch.object(state_files, "replace_durably", failing)


def asides(directory):
    """The saved sessions recovery set aside in ``directory``, by name: oldest first."""
    return sorted(Path(directory).glob("session-before-automatic-recovery-*.json"))


def no_windows():
    """A Niri that answers with no window open: auto-start reopens the saved session (one that cannot be read, past
    ten minutes, counts as work under way)."""
    return patch.object(restore.spaces, "query", return_value=([], []))


def window(ident, app, column):
    return {"id": ident, "app_id": app, "workspace_id": 1, "title": app,
            "layout": {"pos_in_scrolling_layout": [column, 1]}}


class NiriActions:
    def __init__(self, workspace, windows):
        self.workspace = workspace
        self.windows = windows
        self.focused = workspace.get("active_window_id")

    def __call__(self, _kind, action, *args):
        if action == "focus-window":
            self.focused = args[1]
            self.workspace["active_window_id"] = self.focused
            return
        columns = {}
        for item in self.windows:
            column = item["layout"]["pos_in_scrolling_layout"][0]
            columns.setdefault(column, []).append(item)
        ordered = [columns[key] for key in sorted(columns)]
        if action == "move-column-to-index":
            item = next(w for w in self.windows if w["id"] == self.focused)
            source = next(i for i, members in enumerate(ordered) if item in members)
            moving = ordered.pop(source)
            ordered.insert(args[0] - 1, moving)
        elif action == "consume-window-into-column":
            item = next(w for w in self.windows if w["id"] == self.focused)
            target = next(i for i, members in enumerate(ordered) if item in members)
            if target + 1 < len(ordered):
                ordered[target] += ordered.pop(target + 1)
        elif action == "consume-or-expel-window-left":
            item = next(w for w in self.windows if w["id"] == args[1])
            target = next(i for i, members in enumerate(ordered) if item in members)
            if target > 0:
                ordered[target - 1] += ordered.pop(target)
        elif action == "consume-or-expel-window-right":
            item = next(w for w in self.windows if w["id"] == args[1])
            target = next(i for i, members in enumerate(ordered) if item in members)
            if target + 1 < len(ordered):
                moving = ordered.pop(target)
                ordered[target] += moving
        for column, members in enumerate(ordered, 1):
            for row, item in enumerate(members, 1):
                item["layout"]["pos_in_scrolling_layout"] = [column, row]


class RecoveryTest(unittest.TestCase):
    def test_saved_order_matches_the_saved_windows_beside_columns_of_others(self):
        ws = {"id": 1}
        a, b, c = window(1, "a", 1), window(2, "b", 2), window(3, "c", 2)
        c["layout"]["pos_in_scrolling_layout"] = [2, 2]
        entries = [{"column": 1}, {"column": 2}, {"column": 2}]
        restored = list(zip(entries, [a, b, c]))
        self.assertTrue(restore.saved_order_matches(entries, restored, ws, [a, b, c]))
        # A window not in the saved session, such as an app opened at login, in a column of its own: before, between
        # or after the saved columns, the saved windows keep their order. Stacked into a saved column, it does not.
        for column in (1, 2, 3):
            shifted = [w | {"layout": {"pos_in_scrolling_layout": [w["layout"]["pos_in_scrolling_layout"][0]
                                                                   + (w["layout"]["pos_in_scrolling_layout"][0] >= column),
                                                                   w["layout"]["pos_in_scrolling_layout"][1]]}}
                       for w in (a, b, c)]
            with self.subTest(login_column=column):
                self.assertTrue(restore.saved_order_matches(entries, list(zip(entries, shifted)), ws,
                                                            shifted + [window(4, "d", column)]))
        stacked = window(4, "d", 2) | {"layout": {"pos_in_scrolling_layout": [2, 3]}}
        self.assertFalse(restore.saved_order_matches(entries, restored, ws, [a, b, c, stacked]))
        # A tiled window without a place in the strip: nothing can be confirmed.
        self.assertFalse(restore.saved_order_matches(entries, restored, ws, [a, b, c, window(4, "d", 3) | {"layout": {}}]))
        # An open Layer floats above the restored work and is not part of it.
        layer = {**window(5, "notes", 1), "is_floating": True, "layout": {"pos_in_scrolling_layout": None}}
        self.assertTrue(restore.saved_order_matches(entries, restored, ws, [a, b, c, layer]))
        self.assertFalse(restore.saved_order_matches(entries, restored, ws, [a, c, b | {"layout": {"pos_in_scrolling_layout": [3, 1]}}]))
        self.assertFalse(restore.saved_order_matches(entries, restored[:-1], ws, [a, b, c]))

    def test_automatic_save_refuses_windows_it_could_not_reopen_without_overwriting_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "app", 1), window(2, None, 2)])
            with stack:
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                path.parent.mkdir()
                path.write_text("previous snapshot")
                restore.automatic("auto-ready", path)
                marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
                once = restore.automatic("auto-save", path, wait=False, pause=False)
                self.assertTrue(once["refused"], once)
                self.assertIn("without an application ID", once["error"])
                self.assertEqual(marker.read_text(), "ready")  # a refusal without pause leaves recovery ready
                paused = restore.automatic("auto-save", path, wait=False)
                self.assertTrue(paused["refused"], paused)
                state, _, reason = marker.read_text().partition("\n")
                self.assertEqual(state, "paused")  # automatic saving's own: its next clean save lifts it
                self.assertIn("without an application ID", reason)  # kept for a shell started again later
                still = restore.automatic("auto-save", path, wait=False)  # tried again, refused again: still paused
                self.assertEqual((still["refused"], still["lifts"]), (True, True))
                self.assertEqual(path.read_text(), "previous snapshot")

    def test_a_group_mid_change_is_a_refusal_too(self):
        group = {"id": "g", "label": "G", "members": ["one", "two"], "layout": "stack", "pending_layout": "side-by-side"}
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "one", 1), window(2, "two", 2)], groups=[group])
            with stack:
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                once = restore.automatic("auto-save", path, wait=False, pause=False)
                self.assertTrue(once["refused"], once)
                self.assertIn("Group layout", once["error"])
                marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
                self.assertEqual(marker.read_text(), "ready")

    def test_a_niri_that_cannot_be_read_is_a_refusal_not_a_pause_at_once(self):
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "one", 1)])
            with stack:
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
                for failure in (ValueError("No active workspace"), TimeoutError("timed out")):
                    restore.spaces.snapshot.side_effect = failure
                    once = restore.automatic("auto-save", path, wait=False, pause=False)
                    self.assertTrue(once["refused"], once)
                    self.assertEqual(marker.read_text(), "ready")
                restore.spaces.snapshot.side_effect = None
                with patch.object(restore, "focused_display", side_effect=TimeoutError("timed out")):  # its outputs
                    self.assertTrue(restore.automatic("auto-save", path, wait=False, pause=False)["refused"])
                self.assertEqual(marker.read_text(), "ready")
                self.assertTrue(restore.automatic("auto-save", path, wait=False, pause=False)["written"])

    def test_a_recovery_step_from_the_command_line_waits_for_the_marker_lock(self):
        import threading
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"):
            path = Path(directory) / "session.json"
            restore.automatic("auto-pause", path)
            held = next(Path(directory).glob("flow-recovery-*.lock")).open("a")
            fcntl.flock(held, fcntl.LOCK_EX)
            threading.Timer(0.3, held.close).start()  # closing releases it
            started = time.monotonic()
            self.assertIn("ready", restore.automatic("auto-ready", path)["message"])
            self.assertGreaterEqual(time.monotonic() - started, 0.25)

    def test_an_open_layer_neither_pauses_automatic_saving_nor_enters_the_snapshot(self):
        layer = {"id": 9, "app_id": "notes", "workspace_id": 1, "title": "notes", "is_floating": True,
                 "layout": {"pos_in_scrolling_layout": None}}
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "app", 1), layer])
            with stack:
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])
                self.assertEqual([w["app_id"] for w in json.loads(path.read_text())["windows"]], ["app"])

    def test_automatic_start_restores_only_once_per_compositor_session(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"), no_windows(), \
                patch.object(restore.subprocess, "run", return_value=Mock(returncode=0, stdout='{"message":"Restored 2 windows.","complete":true}')) as run:
            path = Path(directory) / "session.json"
            path.write_text("saved")
            self.assertIn("ready", restore.automatic("auto-start", path)["message"])
            self.assertIn("ready", restore.automatic("auto-start", path)["message"])
            self.assertEqual(run.call_count, 1)

    def test_automatic_start_reopens_only_at_a_niri_instances_first_shell_start(self):
        # A shell's first start in a Niri instance writes its marker whatever the setting (auto-start when on,
        # auto-seen when off). A shell started again 10 s later, with recovery switched on since, finds "off" and
        # reopens nothing into the windows already open; the saved session is set aside, not replaced unseen.
        saved = json.dumps({"version": 1, "windows": []})
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"), \
                patch.object(restore.subprocess, "run",
                             return_value=Mock(returncode=0, stdout='{"message":"Restored 2 windows.","complete":true}')) as run:
            path = Path(directory) / "session.json"
            path.write_text(saved)
            restore.current_mark(path).write_text("")
            self.assertIn("off", restore.automatic("auto-seen", path)["message"])
            answer = restore.automatic("auto-start", path)
            self.assertNotIn("error", answer)
            run.assert_not_called()
            self.assertEqual((path.exists(), [p.read_text() for p in asides(directory)]), (False, [saved]))
            self.assertEqual(answer["set_aside"], str(asides(directory)[0]))
            marker = next(Path(directory).glob("flow-recovery-*[0-9a-f]"))
            self.assertEqual(marker.read_text(), "ready")
            restore.automatic("auto-seen", path)  # a later shell with the setting off leaves the marker alone
            self.assertEqual(marker.read_text(), "ready")

    def test_automatic_start_at_a_late_first_start(self):
        # A first shell start long after Niri started has no marker either. With no window open yet (a slow boot)
        # it reopens the saved session: the wall clock ten minutes on and a socket made now are for a clock window
        # like the one the marker replaced, which, put back, fails here. With a window open past ten minutes it is
        # work under way (a shell that failed at login and was started later): nothing reopened, the session kept.
        saved = json.dumps({"version": 1, "windows": []})
        for open_apps, restores in (([], True), (["foot"], False)):
            with self.subTest(open_apps=open_apps), tempfile.TemporaryDirectory() as directory:
                socket = Path(directory) / "niri.wayland-1.4242.sock"
                socket.write_text("")
                with patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory, "NIRI_SOCKET": str(socket)}), \
                        patch.object(restore.spaces, "session_id", return_value="session"), \
                        patch.object(restore.time, "time", return_value=time.time() + 600), \
                        patch.object(restore, "niri_age", return_value=3600), \
                        patch.object(restore.spaces, "query",
                                     return_value=([], [window(n, app, n) for n, app in enumerate(open_apps, 1)])), \
                        patch.object(restore.subprocess, "run",
                                     return_value=Mock(returncode=0, stdout='{"message":"Restored 2 windows.","complete":true}')) as run:
                    path = Path(directory) / "session.json"
                    path.write_text(saved)
                    restore.current_mark(path).write_text("")
                    answer = restore.automatic("auto-start", path)
                    self.assertNotIn("error", answer)
                    self.assertEqual(run.call_count, 1 if restores else 0)
                    self.assertEqual((path.exists(), [p.read_text() for p in asides(directory)]),
                                     (True, []) if restores else (False, [saved]))

    def test_automatic_start_reopens_nothing_into_work_already_under_way(self):
        # No marker, but windows open in a Niri instance past ten minutes: a rollback and back, or a shell that
        # failed at login and was started later. The apps the saved session lists are work too (the user's usual
        # ones). Early, open windows are apps started with the session; with none open nothing is disturbed.
        saved = json.dumps({"version": 1, "windows": [{"app_id": "one", "column": 1}]})
        for open_apps, age, restores in ((["one", "editor"], 3600, False), (["one"], 3600, False),
                                         (["one", "editor"], 30, True), ([], 3600, True)):
            with self.subTest(open_apps=open_apps, age=age), tempfile.TemporaryDirectory() as directory, \
                    patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="session"), \
                    patch.object(restore, "niri_age", return_value=age), \
                    patch.object(restore.spaces, "query",
                                 return_value=([], [window(n, app, n) for n, app in enumerate(open_apps, 1)])), \
                    patch.object(restore.subprocess, "run",
                                 return_value=Mock(returncode=0, stdout='{"message":"Restored 1 windows.","complete":true}')) as run:
                path = Path(directory) / "session.json"
                path.write_text(saved)
                restore.current_mark(path).write_text("")
                answer = restore.automatic("auto-start", path)
                self.assertNotIn("error", answer)
                self.assertEqual(run.call_count, 1 if restores else 0)
                self.assertEqual(len(asides(directory)), 0 if restores else 1)
                if not restores:
                    self.assertIn("one", answer["message"])

    def test_work_under_way_names_a_window_without_an_app_id(self):
        # A window Niri gives no app ID (missing or null) is still work: named once, first, before the apps that
        # have one, so the message's three names keep it even when app IDs sort ahead of it (capitals, "aa").
        # With only such windows open, nothing is reopened into them.
        saved = json.dumps({"version": 1, "windows": [{"app_id": "one", "column": 1}]})
        no_id = [window(1, None, 1), {"id": 3, "workspace_id": 1}]
        ahead = [window(n, app, n) for n, app in enumerate(("abc", "ab", "aa", "Alacritty"), 4)]  # not in order
        for open_windows, named in ((no_id, "an app without an ID"),
                                    (no_id + [window(2, "one", 2)], "an app without an ID, one"),
                                    (ahead + no_id, "an app without an ID, Alacritty, aa, …")):
            with self.subTest(named=named), tempfile.TemporaryDirectory() as directory, \
                    patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="session"), \
                    patch.object(restore, "niri_age", return_value=3600), \
                    patch.object(restore.spaces, "query", return_value=([], open_windows)), \
                    patch.object(restore.subprocess, "run",
                                 return_value=Mock(returncode=0, stdout='{"message":"Restored 1 windows.","complete":true}')) as run:
                path = Path(directory) / "session.json"
                path.write_text(saved)
                restore.current_mark(path).write_text("")
                answer = restore.automatic("auto-start", path)
                run.assert_not_called()
                self.assertIn(f"Work was already open ({named}), so nothing was reopened", answer["message"])

    def test_automatic_start_reopens_nothing_into_a_niri_it_cannot_read_past_ten_minutes(self):
        # Whether work is open cannot be told, so none is assumed: the session is set aside, Reopen it brings it
        # back. Early on, the restore itself reads Niri, and pauses if it cannot.
        saved = json.dumps({"version": 1, "windows": [{"app_id": "one", "column": 1}]})
        for failure, age, restores in ((OSError("no socket"), 3600, False), (ValueError("bad reply"), 3600, False),
                                       (OSError("no socket"), 30, True)):
            with self.subTest(failure=failure, age=age), tempfile.TemporaryDirectory() as directory, \
                    patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="session"), \
                    patch.object(restore, "niri_age", return_value=age), \
                    patch.object(restore.spaces, "query", side_effect=failure), \
                    patch.object(restore.subprocess, "run",
                                 return_value=Mock(returncode=0, stdout='{"message":"Restored 1 windows.","complete":true}')) as run:
                path = Path(directory) / "session.json"
                path.write_text(saved)
                restore.current_mark(path).write_text("")
                answer = restore.automatic("auto-start", path)
                self.assertNotIn("error", answer)
                self.assertEqual(run.call_count, 1 if restores else 0)
                self.assertEqual([p.read_text() for p in asides(directory)], [] if restores else [saved])
                if not restores:
                    self.assertIn("could not be read", answer["message"])

    def test_niri_age_is_read_on_the_boot_clock(self):
        # Niri's start from /proc against the uptime; a socket whose PID is not Niri's falls back to its ctime.
        ticks = os.sysconf("SC_CLK_TCK")
        with tempfile.TemporaryDirectory() as directory:
            proc = Path(directory) / "proc"
            (proc / "4242").mkdir(parents=True)
            fields = ["S"] + ["0"] * 18 + [str(100 * ticks)] + ["0"] * 10  # field 22: started 100 s after boot
            (proc / "4242" / "stat").write_text("4242 (niri) " + " ".join(fields))
            (proc / "uptime").write_text("400.00 800.00\n")
            socket = Path(directory) / "niri.wayland-1.4242.sock"
            socket.write_text("")
            with patch.dict("os.environ", {"NIRI_SOCKET": str(socket)}):
                self.assertAlmostEqual(restore.niri_age(proc), 300.0)
                (proc / "4242" / "stat").write_text("4242 (python3) " + " ".join(fields))
                self.assertLess(restore.niri_age(proc), 60)  # the socket file was just made

    def test_an_instance_whose_age_cannot_be_read_counts_as_under_way(self):
        with patch.object(restore, "niri_age", side_effect=OSError("no socket")):
            self.assertTrue(restore.under_way_long_enough())
        with patch.object(restore, "niri_age", return_value=30):
            self.assertFalse(restore.under_way_long_enough())

    def test_a_second_set_aside_keeps_the_first(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text("first")
            restore.set_aside(path)
            path.write_text("second")
            restore.set_aside(path)
            self.assertEqual([p.read_text() for p in asides(directory)], ["first", "second"])  # by name, by when

    def test_a_set_aside_is_named_by_the_time_in_utc_whatever_the_local_zone(self):
        # Names sort by when only in one zone: in local time a later set-aside could sort first after a DST change
        # or a move, and the newest by name is the one Settings offers. UTC+14 sets local time 14 hours apart.
        self.addCleanup(time.tzset)  # after patch.dict has put TZ back
        with patch.dict("os.environ", {"TZ": "FLW-14"}), tempfile.TemporaryDirectory() as directory:
            time.tzset()
            path = Path(directory) / "session.json"
            path.write_text("saved")
            before = time.time()
            aside = Path(restore.set_aside(path))
            after = time.time()
        stamp = aside.name.removeprefix("session-before-automatic-recovery-").removesuffix("-00.json")
        written = calendar.timegm(time.strptime(stamp, "%Y%m%dT%H%M%SZ"))
        self.assertLessEqual(int(before) - 1, written)
        self.assertLessEqual(written, after + 1)

    def test_settings_is_told_the_newest_set_aside_session_that_still_needs_the_user(self):
        # Read from disk at each shell start, so a restart (an upgrade's switch, a crash) keeps the line: with no
        # record, Reopen it; with a record, its refusal; reopened in full, the next older one; dismissed, none older.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            self.assertIsNone(restore.kept_aside(path))
            older, newer = (path.with_name(restore.SET_ASIDE.format(f"2026112{day}T100000Z-00")) for day in (5, 6))
            for aside in (older, newer):
                aside.write_text("{}")
            path.write_text("{}")
            path.with_name(restore.SET_ASIDE.format("20261127T100000Z-00")).symlink_to(path)  # Restore refuses links
            self.assertEqual(restore.kept_aside(path), {"file": str(newer), "left": ""})
            record = newer.with_name(newer.name + restore.REOPENED)
            for written, said in (("partial\nreopened 1 of 2 windows\n",
                                   f"{newer.name} was reopened already (reopened 1 of 2 windows); open the rest "
                                   "yourself, as reopening it again would open the others twice. To try again anyway, "
                                   f"remove {record}."),
                                  ("stopped\nstopped: Workspace changed\n",
                                   f"{newer.name} was reopened already (stopped: Workspace changed); open the rest "
                                   "yourself, as reopening it again would open the others twice. To try again anyway, "
                                   f"remove {record}."),
                                  ("started\na reopen started\n",
                                   f"{newer.name} may be open in part: a reopen of it started and did not say how it "
                                   f"ended; check your workspaces before opening the rest. To try again anyway, remove "
                                   f"{record}.")):
                with self.subTest(record=written):
                    record.write_text(written)
                    self.assertEqual(restore.kept_aside(path), {"file": str(newer), "left": said})
                    # The same words a Reopen it of it is refused with, which Settings shows then.
                    with self.assertRaises(restore.Recorded) as refused:
                        restore.set_aside_source(path, newer.name)
                    self.assertEqual(str(refused.exception) + ".", said)
            record.write_bytes(b"\xff\n")  # unreadable: shown with why, not an error for the whole start
            shown = restore.kept_aside(path)
            self.assertEqual(shown["file"], str(newer))
            self.assertTrue(shown["left"].startswith(f"Could not read {record.name}: "), shown["left"])
            record.write_text("complete\nreopened 2 of 2 windows\n")
            self.assertEqual(restore.kept_aside(path), {"file": str(older), "left": ""})
            # Set aside just now: that one, whatever the names sort as (a clock set wrong at an earlier set-aside).
            self.assertEqual(restore.kept_aside(path, str(older)), {"file": str(older), "left": ""})
            older.with_name(older.name + restore.DISMISSED).touch()
            self.assertIsNone(restore.kept_aside(path))
            self.assertEqual((older.read_text(), newer.read_text()), ("{}", "{}"))  # never removed
            # A newer one dismissed ends the look: an older one not dealt with is not shown again.
            older.with_name(older.name + restore.DISMISSED).unlink()
            newer.with_name(newer.name + restore.REOPENED).unlink()
            newer.with_name(newer.name + restore.DISMISSED).touch()
            self.assertIsNone(restore.kept_aside(path))
            newest = path.with_name(restore.SET_ASIDE.format("20261128T100000Z-00"))
            newest.write_text("{}")
            self.assertEqual(restore.kept_aside(path), {"file": str(newest), "left": ""})  # one set aside since

    def test_dismiss_stops_showing_a_set_aside_session_and_keeps_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            older, newer = (path.with_name(restore.SET_ASIDE.format(f"2026112{day}T100000Z-00")) for day in (5, 6))
            for aside in (older, newer):
                aside.write_text("{}")
            # Each login after a pause still on at logout sets one aside: Dismiss stops showing it and every older one.
            answer = restore.dismiss(path, str(newer))
            self.assertIsNone(answer["aside"])
            self.assertIn(str(newer), answer["message"])
            self.assertEqual((older.read_text(), newer.read_text()), ("{}", "{}"))
            for aside in (newer, older):  # the command line still reopens them
                self.assertEqual(restore.set_aside_source(path, aside.name), aside)
            for name in (str(path), "elsewhere/" + newer.name):  # not one recovery set aside there
                with self.subTest(name=name), self.assertRaises(ValueError):
                    restore.dismiss(path, name)
            self.assertFalse(path.with_name(path.name + restore.DISMISSED).exists())
            # Removed by hand while Settings showed it: the line goes, and nothing is written.
            third = path.with_name(restore.SET_ASIDE.format("20261127T100000Z-00"))
            third.write_text("{}")
            self.assertEqual(restore.kept_aside(path), {"file": str(third), "left": ""})
            third.unlink()
            self.assertEqual(restore.dismiss(path, third.name)["aside"], None)
            self.assertFalse(third.with_name(third.name + restore.DISMISSED).exists())

    def test_a_shell_start_is_told_the_set_aside_session_whatever_the_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            aside = path.with_name(restore.SET_ASIDE.format("20261126T100000Z-00"))
            aside.write_text("{}")
            just_now = path.with_name(restore.SET_ASIDE.format("20200101T100000Z-00"))
            just_now.write_text("{}")
            for op, answer, told in (("auto-start", {"message": "ready"}, str(aside)),
                                     ("auto-seen", {"message": "off"}, str(aside)),
                                     ("auto-start", {"message": "ready", "set_aside": str(just_now)}, str(just_now)),
                                     ("auto-start", {"error": "paused", "paused": True}, str(aside))):
                with self.subTest(op=op, answer=answer), patch.object(sys, "argv", ["flow-recovery", op]), \
                        patch.object(restore, "state_path", return_value=path), \
                        patch.object(restore, "automatic", return_value=dict(answer)), \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    restore.main()
                    self.assertEqual(json.loads(out.getvalue()), {**answer, "aside": {"file": told, "left": ""}})
            for op in ("auto-save", "auto-ready", "auto-pause"):  # not a start: nothing to show anew
                with self.subTest(op=op), patch.object(sys, "argv", ["flow-recovery", op]), \
                        patch.object(restore, "state_path", return_value=path), \
                        patch.object(restore, "automatic", return_value={"message": "ok"}), \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    restore.main()
                    self.assertEqual(json.loads(out.getvalue()), {"message": "ok"})
            # A folder that cannot be read for the line leaves the start's own answer whole, without "aside" (the
            # shell then keeps the line it has): not an error, which would pause automatic saving.
            answer = {"message": "ready", "set_aside": str(just_now)}
            with patch.object(sys, "argv", ["flow-recovery", "auto-start"]), \
                    patch.object(restore, "state_path", return_value=path), \
                    patch.object(restore, "automatic", return_value=dict(answer)), \
                    patch.object(restore, "kept_aside", side_effect=PermissionError(13, "Permission denied")), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                restore.main()
            self.assertEqual(json.loads(out.getvalue()), answer)
            with patch.object(sys, "argv", ["flow-recovery", "dismiss", aside.name]), \
                    patch.object(restore, "state_path", return_value=path), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                restore.main()
            self.assertIsNone(json.loads(out.getvalue())["aside"])  # Dismiss covers the older one too

    def test_a_failed_recovery_keeps_its_reason_for_a_shell_started_again(self):
        saved = json.dumps({"version": 1, "windows": []})
        for stdout, reason in (('{"message":"Restored 1 windows. app: launch failed"}', "app: launch failed"),
                               ("not json", "Automatic recovery failed")):
            with self.subTest(stdout=stdout), tempfile.TemporaryDirectory() as directory, \
                    patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="session"), \
                    patch.object(restore.spaces, "query", return_value=([], [])), \
                    patch.object(restore.subprocess, "run", return_value=Mock(returncode=0, stdout=stdout)):
                path = Path(directory) / "session.json"
                path.write_text(saved)
                restore.current_mark(path).write_text("")
                self.assertIn(reason, restore.automatic("auto-start", path)["error"])
                again = restore.automatic("auto-start", path)
                self.assertTrue(again.get("paused"))
                self.assertIn(reason, again["error"])

    def reopen_set_aside(self, missing=(), empty=True, registered=(), aside_session=None, focus_moves=True,
                         groups=(), leave_after_launch=False, crowded_on_focus=False, record_before=None,
                         other_display=False, killed_at_launch=False, user_away_on_focus=False, gio_fails=(),
                         broken_after_launch=None, lands_on=None, slow=False, runs=1, race=False, older=False):
        """Settings' Reopen it run through the command line against a fake Niri: the user's foot and firefox on
        workspace 1 (focused), workspace 2 after it on the display empty unless ``empty`` is false. The set-aside
        session lists the same two apps; ``missing`` have no desktop entry; ``registered`` are the Groups now
        registered, ``groups`` those the session saved; ``aside_session`` is the session it was saved in (with the
        work's window IDs); ``focus_moves`` false, Niri ignores focus-workspace; ``leave_after_launch``, the user goes back to the
        work after the first launch; ``crowded_on_focus``, a window lands on workspace 2 as it is focused;
        ``record_before``, the record a reopen before left beside the file; ``other_display``, it was saved on another
        connected display; ``killed_at_launch``, the reopen is killed as its first app starts;
        ``user_away_on_focus``, the user goes back to workspace 1 as 2 is focused; ``gio_fails``, the apps whose
        launch fails (``leave_after_launch`` then applies after it too); ``race``, another reopen records itself
        as the empty workspace is focused; ``lands_on``, the workspace launched
        windows land on (else the focused one); ``slow``, launches work but no window has come by the end;
        ``broken_after_launch``, the error a bug raises once one app
        started; ``older``, another set-aside file, older, lies beside it; ``runs``, how many times it is run in a row, in the same state and Niri (``self.answers``
        holds each answer, ``self.launches`` how many apps each run launched). Waits take no time.
        ``self.record`` is then what the reopen wrote beside the file, ``self.exit_code`` its
        exit status. Returns the printed answer, the Niri
        actions, the windows and the file's bytes before and after; session.json is rewritten at each launch,
        as an automatic save of the work would."""
        world = {"focused": 1, "windows": [
            {"id": 10, "app_id": "foot", "workspace_id": 1, "layout": {"pos_in_scrolling_layout": [1, 1]}},
            {"id": 11, "app_id": "firefox", "workspace_id": 1, "layout": {"pos_in_scrolling_layout": [2, 1]}}]}
        if not empty:
            world["windows"].append({"id": 12, "app_id": "editor", "workspace_id": 2,
                                     "layout": {"pos_in_scrolling_layout": [1, 1]}})
        actions = self.niri_actions = []  # kept for a test whose reopen raises

        def workspaces():
            return [{"id": n, "idx": n, "output": "Virtual-1", "is_focused": n == world["focused"],
                     "active_window_id": None} for n in (1, 2)]

        def on(ws):
            return sorted((w for w in world["windows"] if w["workspace_id"] == ws),
                          key=lambda w: w["layout"]["pos_in_scrolling_layout"][0])

        def command(_kind, action, *args):
            actions.append((action, *args))
            if action == "focus-workspace" and focus_moves:
                world["focused"] = args[0]
                if user_away_on_focus and args[0] == 2:
                    world["focused"] = 1
                if race and args[0] == 2:
                    record.write_text("started\nanother reopen\n")
                if crowded_on_focus and args[0] == 2:
                    world["windows"].append({"id": 30, "app_id": "late", "workspace_id": 2,
                                             "layout": {"pos_in_scrolling_layout": [1, 1]}})
            elif action == "focus-window":
                world["focused_window"] = args[1]
            elif action == "move-column-to-index":
                columns = on(world["focused"])
                moving = next(w for w in columns if w["id"] == world["focused_window"])
                columns.remove(moving)
                columns.insert(args[0] - 1, moving)
                for column, w in enumerate(columns, 1):
                    w["layout"]["pos_in_scrolling_layout"] = [column, 1]

        launches = []

        def run(argv, **kwargs):  # gio launch: the app opens on the focused workspace, at its end
            launches.append(argv[-1])
            if killed_at_launch:
                raise KeyboardInterrupt  # as a signal would end it: no answer, no last word on disk
            app = Path(argv[-1]).stem
            if app in gio_fails:
                if leave_after_launch:
                    world["focused"] = 1
                raise subprocess.CalledProcessError(1, argv)
            if broken_after_launch and any(w["workspace_id"] == 2 for w in world["windows"]):
                raise broken_after_launch
            path.write_text("an automatic save of the work")
            if slow:
                return Mock(returncode=0)
            ws = lands_on or world["focused"]
            world["windows"].append({"id": 20 + len(world["windows"]), "app_id": app, "workspace_id": ws,
                                     "layout": {"pos_in_scrolling_layout": [len(on(ws)) + 1, 1]}})
            if leave_after_launch:
                world["focused"] = 1
            return Mock(returncode=0)

        aside_data = {"version": 1, "windows": [{"app_id": "firefox", "column": 1, "window_id": 11},
                                                {"app_id": "foot", "column": 2, "window_id": 10}]}
        if aside_session:
            aside_data["session"] = aside_session
        if groups:
            aside_data["groups"] = list(groups)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text(json.dumps({"version": 1, "windows": []}))
            aside = path.with_name(restore.SET_ASIDE.format("20261126T102642Z-00"))
            if other_display:
                aside_data["display"] = "other"
            aside.write_text(json.dumps(aside_data))
            before = aside.read_bytes()
            if older:
                self.older = path.with_name(restore.SET_ASIDE.format("20261125T090000Z-00"))
                self.older.write_text("{}")
            record = aside.with_name(aside.name + restore.REOPENED)
            if record_before is not None:
                record.write_text(record_before)
            with patch.object(restore, "state_path", return_value=path), \
                    patch.object(sys, "argv", ["flow-recovery", "restore", str(aside)]), \
                    patch.object(restore.spaces, "query", side_effect=lambda *_: (workspaces(), world["windows"])), \
                    patch.object(restore.spaces, "snapshot",
                                 side_effect=lambda: (next(w for w in workspaces() if w["is_focused"]), world["windows"])), \
                    patch.object(restore.spaces, "command", side_effect=command), \
                    patch.object(restore.spaces, "desktop_file",
                                 side_effect=lambda app, _dirs: None if app in missing else Path(f"/apps/{app}.desktop")), \
                    patch.object(restore.spaces, "session_id", return_value="session"), \
                    patch.object(restore.group_store, "load", return_value=list(registered)), \
                    patch.object(restore.subprocess, "run", side_effect=run), \
                    patch.object(restore, "focused_display",
                                 return_value=("mine", {"mine", "other"}) if other_display else (None, set())), \
                    patch.object(restore, "groups_unchanged_or_focused", return_value=True), \
                    patch.object(restore, "pins_unchanged_or_rebound", return_value=True), \
                    patch.object(restore.time, "sleep"), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.answers, self.launches = [], []
                for attempt in range(runs):
                    out.seek(0)
                    out.truncate()
                    self.exit_code, so_far = 0, len(launches)
                    try:
                        restore.main()
                    except SystemExit as exc:  # an error after the move to the empty workspace, printed with what opened
                        self.exit_code = exc.code
                    except KeyboardInterrupt:
                        self.exit_code = "killed"
                    except ValueError as exc:
                        if attempt == runs - 1 and runs == 1:
                            raise
                        out.write(json.dumps({"error": str(exc)}))  # as __main__ answers a refusal
                    self.answers.append(json.loads(out.getvalue() or "{}"))
                    self.launches.append(len(launches) - so_far)
            self.record = record.read_text() if record.exists() else None
            return self.answers[-1], actions, world["windows"], before, aside.read_bytes()

    def test_reopening_a_set_aside_session_leaves_the_work_alone(self):
        # The session was set aside because work is open, mostly in the apps it lists: reopened on the display's
        # empty workspace, each app launched there, the user's own windows of them neither taken for it nor moved.
        answer, actions, windows, before, after = self.reopen_set_aside()
        self.assertEqual(answer, {"message": "Reopened 2 of 2 windows on an empty workspace.", "complete": True,
                                  "launched": 2, "aside": None})  # reopened in full: Settings shows none now
        self.assertEqual(actions[0], ("focus-workspace", 2))
        self.assertFalse([a for a in actions if a[0] == "focus-window" and a[-1] in (10, 11)])
        self.assertEqual([(w["id"], w["workspace_id"], w["layout"]["pos_in_scrolling_layout"]) for w in windows[:2]],
                         [(10, 1, [1, 1]), (11, 1, [2, 1])])
        self.assertEqual(sorted((w["app_id"], w["layout"]["pos_in_scrolling_layout"][0])
                                for w in windows if w["workspace_id"] == 2), [("firefox", 1), ("foot", 2)])
        self.assertEqual(after, before)  # read in place, kept; session.json rewritten meanwhile did not stop it

    def test_a_complete_reopen_answers_with_the_set_aside_session_settings_shows_next(self):
        answer, _, _, _, _ = self.reopen_set_aside(older=True)
        self.assertTrue(answer["complete"])
        self.assertEqual(answer["aside"], {"file": str(self.older), "left": ""})
        answer, _, _, _, _ = self.reopen_set_aside(missing=("foot",), older=True)  # partial: the same file, refused
        self.assertFalse(answer["complete"])
        self.assertIn("reopened already (reopened 1 of 2 windows)", answer["aside"]["left"])

    def test_a_set_aside_session_is_reopened_beside_groups_registered_since(self):
        # A side-by-side Group the session does not mention (made after it was saved) is not its to restore: as
        # an import, only the Groups it saved are passed, or every Reopen would refuse it as incomplete.
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        answer, _, _, _, _ = self.reopen_set_aside(registered=[group])
        self.assertIs(answer["complete"], True)

    def test_a_set_aside_session_from_this_instance_is_not_matched_to_the_work_by_window_id(self):
        # Set aside in this Niri instance (recovery switched on during it): its window IDs are the work's own.
        answer, actions, windows, _, _ = self.reopen_set_aside(aside_session="session")
        self.assertEqual((answer["complete"], answer["launched"]), (True, 2))
        self.assertEqual([(w["id"], w["workspace_id"]) for w in windows[:2]], [(10, 1), (11, 1)])

    def test_a_set_aside_session_is_not_reopened_onto_a_workspace_that_did_not_come_empty(self):
        # Niri did not move focus: refused, nothing launched, and the user left where they were.
        with self.assertRaisesRegex(ValueError, "did not come into focus empty; nothing was reopened"):
            self.reopen_set_aside(focus_moves=False)
        # Focused, but a window landed there first: refused, and the user is put back on workspace 1.
        with self.assertRaisesRegex(ValueError, "did not come into focus empty"):
            self.reopen_set_aside(crowded_on_focus=True)
        self.assertEqual(self.niri_actions, [("focus-workspace", 2), ("focus-workspace", 1)])

    def test_a_refused_reopen_puts_the_user_back(self):
        # Refused by restore before anything opened (a Group of the session mid-change): back on workspace 1.
        group = {"id": "g", "label": "Work", "members": ["firefox", "foot"], "layout": "side-by-side",
                 "pending_layout": "stacked"}
        answer, actions, _, _, _ = self.reopen_set_aside(registered=[group], groups=[group])
        self.assertEqual(answer["launched"], 0)
        self.assertIn("error", answer)
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2), ("focus-workspace", 1)])

    def test_a_reopen_stopped_after_a_launch_says_what_it_opened(self):
        # The user went back to the work after the first app opened: stopped, the launch counted, so Settings does
        # not offer a second run that would open it twice; and the user is not moved again.
        answer, actions, _, _, _ = self.reopen_set_aside(leave_after_launch=True)
        self.assertEqual(answer, {"error": "Workspace changed; session recovery stopped.", "launched": 1})
        self.assertEqual(self.exit_code, 1)
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2)])
        self.assertEqual(self.record, "stopped\nstopped: Workspace changed; session recovery stopped\n")

    def test_a_set_aside_session_reopened_once_is_not_reopened_again(self):
        # On disk, as the shell that knew may have restarted, and the command line knows nothing else.
        answer, _, _, _, _ = self.reopen_set_aside()
        self.assertEqual(self.record, "complete\nreopened 2 of 2 windows\n")
        self.reopen_set_aside(missing=("foot",))
        self.assertEqual(self.record, "partial\nreopened 1 of 2 windows\n")
        for record, said in (("complete\nreopened 2 of 2 windows\n", r"reopened already \(reopened 2 of 2 windows\)\. "),
                             ("partial\nreopened 1 of 2 windows\n",
                              r"reopened already \(reopened 1 of 2 windows\); open the rest yourself, .*twice\. "),
                             ("stopped\nstopped: Workspace changed\n",
                              r"reopened already \(stopped: Workspace changed\); open the rest yourself"),
                             ("started\na reopen started\n", r"may be open in part: .*check your workspaces"),
                             # One line, as dd8a386 wrote it: read from its sentence.
                             ("reopened 2 of 2 windows\n", r"reopened already \(reopened 2 of 2 windows\)\. "),
                             ("reopened 1 of 2 windows\n", r"reopened already \(reopened 1 of 2 windows\); open the rest"),
                             ("stopped: Workspace changed\n", r"reopened already \(stopped: Workspace changed\); open the rest"),
                             ("stopped while reopening\n", r"may be open in part"),
                             ("", r"may be open in part")):  # empty: a power cut before its data reached the disk
            with self.subTest(record=record), \
                    self.assertRaisesRegex(ValueError, said + r".*To try again anyway, remove .*\.reopened$"):
                self.reopen_set_aside(record_before=record)
            self.assertEqual(self.niri_actions, [])

    def test_a_reopen_killed_as_it_launches_is_recorded_before_the_launch(self):
        # Killed with the first app starting, it never answers: the record written before that launch still stops
        # a second reopen from opening it twice.
        self.reopen_set_aside(killed_at_launch=True)
        self.assertEqual((self.exit_code, self.record), ("killed", "started\na reopen started\n"))

    def test_a_refused_reopen_leaves_a_user_who_moved_on_where_they_are(self):
        # The user went back to their work themselves as the empty workspace was focused: refused, and not moved.
        with self.assertRaisesRegex(ValueError, "did not come into focus empty"):
            self.reopen_set_aside(user_away_on_focus=True)
        self.assertEqual(self.niri_actions, [("focus-workspace", 2)])

    def test_a_reopen_whose_every_launch_failed_is_not_recorded(self):
        # Nothing opened: not taken for a reopen, so it is offered and may be tried again, and the user is put back.
        answer, actions, _, _, _ = self.reopen_set_aside(gio_fails=("foot", "firefox"))
        self.assertEqual((answer["launched"], answer["complete"]), (0, False))
        self.assertIn("firefox: launch failed", answer["message"])
        self.assertIsNone(self.record)
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2), ("focus-workspace", 1)])

    def test_a_reopen_stopped_by_any_error_after_a_launch_says_what_it_opened(self):
        answer, _, _, _, _ = self.reopen_set_aside(broken_after_launch=TypeError("a bug"))
        self.assertEqual(answer, {"error": "a bug.", "launched": 2})
        self.assertEqual(self.record, "stopped\nstopped: a bug\n")
        # An error with no message is named by its type, in the answer and the record alike.
        answer, _, _, _, _ = self.reopen_set_aside(broken_after_launch=TypeError())
        self.assertEqual((answer["error"], self.record), ("TypeError.", "stopped\nstopped: TypeError\n"))

    def test_a_reopen_whose_last_record_cannot_be_written_still_answers_that_it_reopened(self):
        # The record from before the first launch stays whole, and refuses a second reopen.
        with full_disk("complete", "partial"):
            answer, _, _, _, _ = self.reopen_set_aside()
        self.assertEqual((answer["complete"], answer["launched"]), (True, 2))
        self.assertEqual(self.record, "started\na reopen started\n")

    def test_a_reopen_whose_apps_open_elsewhere_keeps_its_record(self):
        # Launched, but the windows land on another workspace (a window rule) or too late to be matched: nothing
        # restored here, yet they opened, so it is not offered again and a second run is refused.
        answer, actions, windows, _, _ = self.reopen_set_aside(lands_on=3)
        self.assertEqual((answer["complete"], answer["launched"]), (False, 2))
        self.assertEqual(self.record, "partial\nreopened 0 of 2 windows\n")
        self.assertEqual(sorted(w["app_id"] for w in windows if w["workspace_id"] == 3), ["firefox", "foot"])

    def test_reopening_twice_opens_nothing_the_second_time_when_the_first_opened_elsewhere_or_late(self):
        # The regression in dd8a386: launched, but nothing restored on the empty workspace (windows on another
        # workspace, or not come yet), the record was removed and a second reopen opened every app again.
        for case in ({"lands_on": 3}, {"slow": True}):
            with self.subTest(**case):
                self.reopen_set_aside(runs=2, **case)
                self.assertEqual(self.launches, [2, 0])
                self.assertIn("reopened already", self.answers[1]["error"])

    def test_a_reopen_whose_apps_are_slow_to_open_keeps_its_record(self):
        # Launched, and no window yet anywhere when it ends: they may still come, so it is not offered again.
        answer, actions, _, _, _ = self.reopen_set_aside(slow=True)
        self.assertEqual((answer["complete"], answer["launched"]), (False, 2))
        self.assertEqual(self.record, "partial\nreopened 0 of 2 windows\n")
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2)])  # left there

    def test_a_reopen_stopped_with_every_launch_failed_is_not_recorded(self):
        # Stopped (the user went back to the work) after launches that all failed: nothing opened, so it may be
        # tried again, and the user is left where they went.
        answer, actions, _, _, _ = self.reopen_set_aside(gio_fails=("foot", "firefox"), leave_after_launch=True)
        self.assertEqual(answer, {"error": "Workspace changed; session recovery stopped.", "launched": 0})
        self.assertIsNone(self.record)
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2)])

    def test_a_reopen_started_meanwhile_elsewhere_is_left_to_it(self):
        # Another reopen of the file (Settings and the command line at once) recorded itself after this one's
        # check: this one opens nothing, and leaves the other's record.
        # Nor moves the user off the workspace that one is opening apps on, which would stop it.
        answer, actions, _, _, _ = self.reopen_set_aside(race=True)
        self.assertEqual(self.launches, [0])
        self.assertEqual((answer["launched"], answer["recorded"]), (0, True))
        self.assertIn("Another reopen of", answer["error"])
        self.assertEqual(self.record, "started\nanother reopen\n")
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2)])

    def test_a_reopen_with_one_launch_failed_keeps_its_record(self):
        answer, _, _, _, _ = self.reopen_set_aside(gio_fails=("foot",))
        self.assertEqual((answer["complete"], answer["launched"]), (False, 2))
        self.assertTrue(self.record.startswith("partial\n"))

    def test_a_reopen_whose_stop_cannot_be_recorded_still_says_what_it_opened(self):
        with full_disk("stopped"):
            answer, _, _, _, _ = self.reopen_set_aside(leave_after_launch=True)
        self.assertEqual(answer, {"error": "Workspace changed; session recovery stopped.", "launched": 1})
        self.assertEqual(self.record, "started\na reopen started\n")  # still refuses a second reopen

    def test_a_reopen_that_cannot_record_itself_opens_nothing(self):
        # And leaves no record (not an empty one, which would refuse every later try).
        with full_disk("started"):
            answer, actions, _, _, _ = self.reopen_set_aside()
        self.assertEqual((answer["launched"], self.record), (0, None))
        self.assertIn("Could not record the reopen", answer["error"])
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2), ("focus-workspace", 1)])

    def test_a_refused_reopen_says_through_the_command_line_that_the_file_is_recorded(self):
        # So Settings stops offering Reopen it, which can only be refused now (after a shell restart, say).
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            aside = state / restore.SET_ASIDE.format("20261126T102642Z-00")
            aside.write_text('{"version": 1, "windows": []}')
            aside.with_name(aside.name + restore.REOPENED).write_text("complete\nreopened 2 of 2 windows\n")
            result = subprocess.run([sys.executable, str(Path(__file__).parents[1] / "session/restore.py"), "restore",
                                     str(aside)], capture_output=True, text=True, timeout=60,
                                    env={**os.environ, "XDG_STATE_HOME": directory})
            answer = json.loads(result.stdout)
            self.assertEqual((result.returncode, answer.get("recorded")), (1, True), result.stderr)
            self.assertIn("reopened already (reopened 2 of 2 windows)", answer["error"])

    def test_a_record_write_that_the_system_refuses_leaves_the_record_as_it_was(self):
        # For real: a child that may write no byte (a full disk's EFBIG/ENOSPC), the record before kept whole.
        import resource
        child = ("import sys; sys.path.insert(0, sys.argv[1]); import restore; from pathlib import Path; "
                 "print(restore.write_record(Path(sys.argv[2]), sys.argv[3], 'how', first=sys.argv[3] == 'started'))")
        for before, state in ((None, "started"), ("started\na reopen started\n", "complete")):
            with self.subTest(before=before), tempfile.TemporaryDirectory() as directory:
                record = Path(directory) / ("x.json" + restore.REOPENED)
                if before:
                    record.write_text(before)
                result = subprocess.run(
                    [sys.executable, "-c", child, str(Path(__file__).parents[1] / "session"), str(record), state],
                    capture_output=True, text=True, timeout=60,
                    preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)))
                self.assertEqual(result.stdout.strip(), "False", result.stderr)
                self.assertEqual(record.read_text() if record.exists() else None, before)
                self.assertEqual(sorted(p.name for p in Path(directory).iterdir()), [record.name] if before else [])

    def test_a_set_aside_session_from_another_connected_display_is_refused_where_the_user_is(self):
        with self.assertRaisesRegex(ValueError, "saved on another connected display"):
            self.reopen_set_aside(other_display=True)
        self.assertEqual(self.niri_actions, [])  # refused before any move to the empty workspace

    def test_a_reopen_that_opened_nothing_puts_the_user_back(self):
        answer, actions, _, _, _ = self.reopen_set_aside(missing=("foot", "firefox"))
        self.assertEqual((answer["launched"], answer["complete"]), (0, False))
        self.assertEqual([a for a in actions if a[0] == "focus-workspace"], [("focus-workspace", 2), ("focus-workspace", 1)])
        self.assertIsNone(self.record)

    def test_a_set_aside_session_passes_the_groups_it_saved(self):
        group = {"id": "g", "label": "Work", "members": ["firefox", "foot"]}
        with patch.object(restore, "restore", wraps=restore.restore) as run:
            self.reopen_set_aside(registered=[group, {"id": "h", "label": "Other", "members": ["a", "b"]}],
                                  groups=[group])
        self.assertEqual(run.call_args.kwargs["registered"], [group])

    def test_a_set_aside_session_reopened_in_part_is_not_complete(self):
        answer, _, _, _, _ = self.reopen_set_aside(missing=("foot",))
        self.assertEqual((answer["complete"], answer["launched"]), (False, 1))  # Settings offers it no more
        self.assertIn("foot: no matching installed application", answer["message"])

    def test_a_set_aside_session_is_not_reopened_without_an_empty_workspace(self):
        with self.assertRaisesRegex(ValueError, "no empty workspace; nothing was reopened"):
            self.reopen_set_aside(empty=False)

    def test_restore_reads_only_a_set_aside_file_beside_the_session(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state" / "session.json"
            path.parent.mkdir()
            elsewhere = Path(directory) / restore.SET_ASIDE.format("20261126T102642Z-00")
            for name in (str(path), str(path.with_name("spaces.json")), str(elsewhere),
                         str(path.parent / ".." / elsewhere.name)):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    restore.set_aside_source(path, name)
            beside = path.with_name(elsewhere.name)
            self.assertEqual(restore.set_aside_source(path, str(beside)), beside)
            self.assertEqual(restore.set_aside_source(path, beside.name), beside)  # a bare name: beside session.json
            link = path.with_name(restore.SET_ASIDE.format("20261126T102643Z-00"))
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                restore.set_aside_source(path, str(link))

    def test_restore_takes_at_most_one_file(self):
        with patch.object(sys, "argv", ["flow-recovery", "restore", "a", "b"]), \
                self.assertRaisesRegex(ValueError, "one set-aside saved session"):
            restore.main()

    def test_the_command_line_runs_auto_seen(self):
        with patch.object(sys, "argv", ["flow-recovery", "auto-seen"]), \
                patch.object(restore, "automatic", return_value={}) as automatic, \
                contextlib.redirect_stdout(io.StringIO()):
            restore.main()
        self.assertEqual(automatic.call_args.args[0], "auto-seen")

    def test_automatic_start_says_a_pause_from_earlier_in_the_session_was_already_told(self):
        # With its reason, which a shell started again later shows in Settings.
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"):
            path = Path(directory) / "session.json"
            restore.automatic("auto-pause", path)
            answer = restore.automatic("auto-start", path)
            self.assertTrue(answer.get("paused"))
            self.assertEqual(answer["error"], restore.PAUSED)
            marker = next(Path(directory).glob("flow-recovery-*[0-9a-f]"))
            restore.pause_marker(marker, path, "app: no matching installed application")
            answer = restore.automatic("auto-start", path)
            self.assertEqual((answer.get("paused"), answer["error"]),
                             (True, "app: no matching installed application"))

    def test_automatic_recovery_preserves_snapshot_after_partial_restore(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"), no_windows(), \
                patch.object(restore.subprocess, "run", return_value=Mock(returncode=0, stdout=json.dumps({"message": "Restored 2 windows. Session order needs manual recovery"}))) as run:
            path = Path(directory) / "session.json"
            path.write_text("saved")
            self.assertIn("paused", restore.automatic("auto-start", path)["error"])
            self.assertIn("paused", restore.automatic("auto-start", path)["error"])
            self.assertIn("paused", restore.automatic("auto-save", path)["error"])
            self.assertEqual(run.call_count, 1)
            self.assertEqual(path.read_text(), "saved")

    def test_automatic_save_skips_empty_and_pauses_after_failure(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"), \
                patch.object(restore.spaces, "snapshot", return_value=({"id": 1}, [])) as snapshot, \
                patch.object(restore, "save_locked", side_effect=ValueError("unsafe")) as run:
            path = Path(directory) / "session.json"
            path.write_text("saved")
            restore.automatic("auto-ready", path)
            self.assertIn("empty", restore.automatic("auto-save", path)["message"])
            run.assert_not_called()
            snapshot.return_value = ({"id": 1}, [window(1, "app", 1)])
            self.assertEqual(restore.automatic("auto-save", path)["error"], "unsafe")
            self.assertEqual(restore.automatic("auto-save", path), {"error": "unsafe", "lifts": True})  # tried again
            self.assertEqual(run.call_count, 2)
            self.assertEqual(path.read_text(), "saved")

    def test_a_later_login_sets_aside_a_session_saved_before_a_pause(self):
        # The pause lasts only as long as its Niri instance (the marker is in XDG_RUNTIME_DIR), and session.json
        # is from before it, however long the user worked on. Every pause removes session.json.current, which
        # needs no room (a full disk is the save that failed), so the next login's first start sets the session
        # aside rather than reopen it. A save since the pause (Save session once the second window closed), or a
        # login's recovery that reopened it all, makes it the session again.
        import errno
        import state_files
        two = [window(1, "one", 1), window(2, None, 2)]  # a window it could not reopen: refused
        restored = Mock(returncode=0, stdout='{"message":"Restored 1 windows.","complete":true}')
        for how, reopened in (("refused twice", False), ("Settings", False), ("a full disk", False),
                              ("a bug in saving", False), ("Flow's locks not taken", False),
                              ("a login's recovery failed", False),
                              ("its answer unreadable", False), ("killed while it ran", False),
                              ("Settings, Save session but saving not resumed", False),
                              ("refused twice, saved since", True), ("a login's recovery, all back", True)):
            with self.subTest(how=how), tempfile.TemporaryDirectory() as directory:
                stack, patches = self.saving(directory, two)
                with stack, no_windows(), patch.object(restore.subprocess, "run", return_value=restored) as run:
                    for item in patches:
                        stack.enter_context(item)
                    path = Path(directory) / "flow/session.json"
                    restore.automatic("auto-ready", path)
                    restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two[:1])
                    self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])
                    self.assertTrue(restore.current_mark(path).exists())
                    before = path.read_bytes()
                    restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two)
                    if how.startswith("Settings"):
                        restore.automatic("auto-pause", path)
                    elif how == "a full disk":
                        full = OSError(errno.ENOSPC, "No space left on device")
                        with patch.object(state_files, "replace_durably", side_effect=full), \
                                patch.object(state_files, "create_whole", side_effect=full):
                            restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 2}, two[:1])
                            self.assertIn("No space", restore.automatic("auto-save", path, wait=False)["error"])
                        restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two)  # not lifted
                    elif how == "a bug in saving":
                        with patch.object(restore, "save_locked", side_effect=RuntimeError("a bug")):
                            self.assertIn("failed", restore.automatic("auto-save", path, wait=False)["error"])
                    elif how == "Flow's locks not taken":
                        with patch.object(restore, "flow_locks", side_effect=PermissionError("session.lock")):
                            self.assertIn("session.lock", restore.automatic("auto-save", path, wait=False)["error"])
                    elif how.startswith(("a login's", "its answer", "killed")):  # in a login of its own
                        restore.spaces.session_id.return_value = "this login"
                        run.return_value = {
                            "a login's recovery failed": Mock(returncode=1, stdout='{"error":"Restore failed: x"}'),
                            "its answer unreadable": Mock(returncode=-9, stdout="")}.get(how, restored)
                        if how == "killed while it ran":
                            run.side_effect = KeyboardInterrupt  # the process ends there, as a SIGKILL would
                            with self.assertRaises(KeyboardInterrupt):
                                restore.automatic("auto-start", path)
                            run.side_effect = None
                        else:
                            answer = restore.automatic("auto-start", path)
                            self.assertEqual("error" not in answer, reopened, answer)
                        run.return_value = restored
                        run.reset_mock()
                    else:
                        self.assertTrue(restore.automatic("auto-save", path, wait=False, pause=False)["refused"])
                        self.assertTrue(restore.automatic("auto-save", path, wait=False)["refused"])
                    if not reopened:
                        self.assertIn("paused", restore.automatic("auto-save", path, wait=False)["error"])
                    if how in ("refused twice, saved since", "Settings, Save session but saving not resumed"):
                        restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two[:1])
                        restore.save_locked(path)  # Save session; saving resumes only with the shell's auto-ready
                        before = path.read_bytes()
                        if how == "refused twice, saved since":
                            restore.automatic("auto-ready", path)
                        else:  # a shell restarted before its auto-ready, or `flow-recovery save`: still paused
                            self.assertIn("paused", restore.automatic("auto-save", path, wait=False)["error"])
                    with patch.object(restore.spaces, "session_id", return_value="next login"):
                        answer = restore.automatic("auto-start", path)
                    self.assertNotIn("error", answer)
                    if reopened:
                        self.assertEqual((run.call_count, asides(directory + "/flow")), (1, []))
                        continue
                    run.assert_not_called()
                    self.assertIn("may be out of date", answer["message"])
                    self.assertEqual([p.read_bytes() for p in asides(directory + "/flow")], [before])
                    self.assertEqual(answer["set_aside"], str(asides(directory + "/flow")[0]))
                    self.assertFalse(restore.current_mark(path).exists())  # the set-aside session's
                    # Saved again since, in that login: the login after reopens it.
                    with patch.object(restore.spaces, "session_id", return_value="next login"):
                        restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two[:1])
                        self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])
                    with patch.object(restore.spaces, "session_id", return_value="the login after"):
                        self.assertNotIn("error", restore.automatic("auto-start", path))
                    self.assertEqual(run.call_count, 1)

    def test_automatic_savings_own_pause_lifts_at_its_next_clean_save(self):
        # Two windows of one app, or a save that failed, may not last: once the second window closes, the next
        # automatic save saves and resumes, session.json marked what is open again. While it lasts, each try keeps
        # the pause (its reason now), and a shell started again is told it lifts.
        one, two = [window(1, "one", 1)], [window(1, "one", 1), window(2, None, 2)]
        for how in ("refused", "a full disk", "Flow's locks not taken"):
            with self.subTest(how), tempfile.TemporaryDirectory() as directory:
                stack, patches = self.saving(directory, one)
                with stack:
                    for item in patches:
                        stack.enter_context(item)
                    path = Path(directory) / "flow/session.json"
                    restore.automatic("auto-ready", path)
                    self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])
                    marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
                    restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two)
                    def failing():
                        return (patch.object(restore, "save_locked", side_effect=OSError("No space left on device"))
                                if how == "a full disk" else
                                patch.object(restore, "flow_locks", side_effect=PermissionError("session.lock")))
                    if how == "refused":
                        self.assertNotIn("lifts", restore.automatic("auto-save", path, wait=False, pause=False))
                        answer = restore.automatic("auto-save", path, wait=False)
                    else:
                        with failing():
                            answer = restore.automatic("auto-save", path, wait=False)
                    self.assertTrue(answer["lifts"], answer)
                    self.assertTrue(marker.read_text().startswith("paused\n"))
                    self.assertFalse(restore.current_mark(path).exists())
                    # Tried again, failing as it did (still the window, the disk still full): still paused, lifts.
                    if how == "refused":
                        again = restore.automatic("auto-save", path, wait=False)
                        self.assertTrue(again["refused"])
                    else:
                        with failing():
                            again = restore.automatic("auto-save", path, wait=False)
                    self.assertEqual((again["lifts"], again.get("resumed")), (True, None), again)
                    self.assertTrue(marker.read_text().startswith("paused\n"), marker.read_text())
                    # An empty workspace is skipped, not saved: no lift.
                    restore.spaces.snapshot.return_value = ({"id": 2, "active_window_id": None}, two)
                    self.assertNotIn("resumed", restore.automatic("auto-save", path, wait=False))
                    self.assertTrue(marker.read_text().startswith("paused\n"))
                    restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, two)
                    restarted = restore.automatic("auto-start", path)
                    self.assertEqual((restarted["paused"], restarted["lifts"]), (True, True))
                    restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 1}, one)  # closed
                    resumed = restore.automatic("auto-save", path, wait=False)
                    self.assertTrue(resumed["resumed"], resumed)
                    self.assertNotIn("error", resumed)
                    self.assertEqual(marker.read_text(), "ready")
                    self.assertTrue(restore.current_mark(path).exists())
                    self.assertNotIn("resumed", restore.automatic("auto-save", path, wait=False))

    def test_any_other_pause_waits_for_save_session(self):
        # Recovery switched on in Settings, a bug in saving, and a login's recovery that failed or reopened only
        # part (whose session.json is kept for another try): an automatic save neither tries nor lifts them.
        for how in ("Settings", "a bug in saving", "a login's recovery failed"):
            with self.subTest(how), tempfile.TemporaryDirectory() as directory:
                stack, patches = self.saving(directory, [window(1, "one", 1)])
                with stack, no_windows(), patch.object(restore.subprocess, "run", return_value=Mock(
                        returncode=1, stdout='{"error":"Restore failed: x"}')):
                    for item in patches:
                        stack.enter_context(item)
                    path = Path(directory) / "flow/session.json"
                    restore.automatic("auto-ready", path)
                    self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])
                    before = path.read_bytes()
                    if how == "Settings":
                        restore.automatic("auto-pause", path)
                    elif how == "a bug in saving":
                        with patch.object(restore, "save_locked", side_effect=RuntimeError("a bug")):
                            self.assertNotIn("lifts", restore.automatic("auto-save", path, wait=False))
                    else:
                        restore.spaces.session_id.return_value = "this login"
                        self.assertNotIn("lifts", restore.automatic("auto-start", path))
                    reads = restore.spaces.snapshot.call_count
                    answer = restore.automatic("auto-save", path, wait=False)
                    self.assertEqual(answer, {"error": restore.PAUSED})
                    self.assertEqual(restore.spaces.snapshot.call_count, reads)  # not tried
                    self.assertNotIn("lifts", restore.automatic("auto-start", path))
                    self.assertEqual(path.read_bytes(), before)

    def test_each_set_aside_at_a_first_start_comes_before_ready(self):
        # Killed between the two, a start finds no marker and sets the session aside again; "ready" first would let
        # the next automatic save replace it unseen.
        saved = {"version": 1, "windows": []}
        cases = {"saving stopped": (saved, None, 30, False),
                 "work under way": (saved, ([], [window(1, "foot", 1)]), 3600, True),
                 "Niri unreadable": (saved, OSError("no socket"), 3600, True), "switched on since": (saved, None, 30, True)}
        for name, (data, niri, age, current) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as directory, \
                    patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="session"), \
                    patch.object(restore, "niri_age", return_value=age), \
                    patch.object(restore.spaces, "query", **{"side_effect" if isinstance(niri, Exception) else
                                                             "return_value": niri or ([], [])}), \
                    patch.object(restore.subprocess, "run", side_effect=AssertionError("nothing is reopened")):
                path = Path(directory) / "session.json"
                path.write_text(json.dumps(data))
                if current:
                    restore.current_mark(path).write_text("")
                if name == "switched on since":
                    restore.automatic("auto-seen", path)
                with patch.object(restore, "set_aside", side_effect=KeyboardInterrupt), \
                        self.assertRaises(KeyboardInterrupt):
                    restore.automatic("auto-start", path)
                answer = restore.automatic("auto-start", path)  # the next start: it sets the session aside after all
                self.assertEqual(len(asides(directory)), 1, answer)
                self.assertEqual(answer.get("set_aside"), str(asides(directory)[0]))
                self.assertFalse(path.exists())

    def test_a_save_session_marks_the_saved_session_unless_saving_is_stopped(self):
        # A deliberate save is the session, reopened at the next login as main reopened it; with saving paused, the
        # user may work on past it, so only the auto-ready that resumes saving marks it.
        # A marker that cannot be read, or says what no build writes, counts as stopped, as automatic reads it.
        for state, marked in ((None, True), ("ready", True), ("off", True), ("paused\nfoot: no matching installed application", False),
                              ("blocked", False), ("garbled", False), (b"\xff", False), ("a folder", False)):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory, \
                    patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="session"):
                path = Path(directory) / "flow/session.json"
                path.parent.mkdir()
                if state == "a folder":
                    restore.recovery_marker().mkdir()
                elif isinstance(state, bytes):
                    restore.recovery_marker().write_bytes(state)
                elif state is not None:
                    restore.recovery_marker().write_text(state)

                def saved(target):
                    target.write_text("{}")
                    return {"message": "Saved 1 open windows.", "written": True}
                with patch.object(restore, "state_path", return_value=path), \
                        patch.object(sys, "argv", ["flow-recovery", "save"]), \
                        patch.object(restore, "save_locked", side_effect=saved), \
                        patch.object(restore.group_store, "load", return_value=[]), \
                        patch("sys.stdout", io.StringIO()) as printed:
                    restore.main()
                self.assertIn("Saved", printed.getvalue())
                self.assertEqual(restore.current_mark(path).exists(), marked)
        # A Save session refused (a Group mid-change) leaves session.json as it was, and unmarked.
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(restore.spaces, "session_id", return_value="session"):
            path = Path(directory) / "flow/session.json"
            path.parent.mkdir()
            path.write_text("{}")
            restore.recovery_marker().write_text("ready")
            with patch.object(restore, "state_path", return_value=path), \
                    patch.object(sys, "argv", ["flow-recovery", "save"]), \
                    patch.object(restore, "save_locked", side_effect=restore.Refused("A Group is changing")), \
                    patch.object(restore.group_store, "load", return_value=[]), \
                    patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()):
                try:
                    restore.main()
                except (restore.Refused, SystemExit):
                    pass
            self.assertFalse(restore.current_mark(path).exists())

    def test_a_recovery_command_the_shell_pauses_on_unmarks_the_saved_session(self):
        # An error from auto-start or auto-ready, raised before automatic() could pause (a set-aside that could not
        # be moved): the shell pauses on it, so session.json is no longer kept what is open.
        for op in ("auto-start", "auto-ready"):
            with self.subTest(op), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "session.json"
                path.write_text("{}")
                restore.current_mark(path).write_text("")
                with patch.object(restore, "state_path", return_value=path), \
                        patch.object(sys, "argv", ["flow-recovery", op]), \
                        patch.object(restore, "automatic", side_effect=OSError("Read-only file system")), \
                        self.assertRaises(OSError):
                    restore.main()
                self.assertFalse(restore.current_mark(path).exists())

    def test_an_automatic_save_pauses_under_flows_locks(self):
        # So a Save session cannot come between the refused save and its pause, mark session.json as current, and
        # have that undone by the pause after it.
        held = []

        def unmark(path):
            with (path.parent / "session.lock").open("a") as other:
                try:
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    held.append(False)
                except BlockingIOError:
                    held.append(True)
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "one", 1), window(2, None, 2)])
            with stack, patch.object(restore, "not_current", side_effect=unmark):
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                self.assertTrue(restore.automatic("auto-save", path, wait=False)["refused"])  # paused
                restore.automatic("auto-ready", path)  # Save session, say
                with patch.object(restore, "save_locked", side_effect=OSError("No space left on device")):
                    restore.automatic("auto-save", path, wait=False)
            self.assertEqual(held, [True, True])

    def saving(self, directory, windows, groups=()):
        """What an automatic save reads, patched: a ready marker in ``directory``, one workspace of windows."""
        return contextlib.ExitStack(), [
            patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory, "XDG_STATE_HOME": directory}),
            patch.object(restore.spaces, "session_id", return_value="session"),
            patch.object(restore.spaces, "snapshot", return_value=({"id": 1, "active_window_id": 1}, windows)),
            patch.object(restore.group_store, "load", return_value=list(groups)),
            patch.object(restore, "focused_display", return_value=(None, set())),
            patch.object(restore.spaces, "desktop_file", return_value=Path("/tmp/app.desktop"))]

    def test_an_automatic_save_runs_in_this_process_and_leaves_an_unchanged_snapshot_alone(self):
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "one", 1), window(2, "two", 2)])
            with stack, patch.object(restore.subprocess, "run", side_effect=AssertionError("no process")):
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                first = restore.automatic("auto-save", path, wait=False)
                self.assertTrue(first["written"], first)
                self.assertEqual([w["app_id"] for w in json.loads(path.read_text())["windows"]], ["one", "two"])
                stamp = path.stat().st_mtime_ns
                reads = restore.spaces.snapshot.call_count
                reading = restore.spaces.snapshot.return_value

                def under_the_locks():
                    with (path.parent / "session.lock").open("a") as other, self.assertRaises(BlockingIOError):
                        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # this save holds it
                    return reading
                restore.spaces.snapshot.side_effect = under_the_locks
                again = restore.automatic("auto-save", path, wait=False)
                restore.spaces.snapshot.side_effect = None
                self.assertEqual(restore.spaces.snapshot.call_count - reads, 1)  # Niri read once, under the locks
                self.assertFalse(again["written"], again)
                self.assertEqual(path.stat().st_mtime_ns, stamp)
                restore.spaces.snapshot.return_value = ({"id": 1, "active_window_id": 2},
                                                        [window(1, "one", 1), window(2, "two", 2)])
                self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])
                self.assertEqual([w["focused"] for w in json.loads(path.read_text())["windows"]], [False, True])

    def test_an_automatic_save_without_waiting_gives_way_to_a_held_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "one", 1)])
            with stack:
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                path.parent.mkdir(exist_ok=True)
                marker = next(Path(directory).glob("flow-recovery-*.lock"))
                for held in (path.parent / "session.lock", marker):  # an action; another recovery step
                    with held.open("a") as other:
                        fcntl.flock(other, fcntl.LOCK_EX)
                        with self.assertRaises(BlockingIOError):
                            restore.automatic("auto-save", path, wait=False)
                self.assertFalse(path.exists())
                self.assertTrue(restore.automatic("auto-save", path, wait=False)["written"])

    def test_a_bug_in_an_automatic_save_pauses_it(self):
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = self.saving(directory, [window(1, "one", 1)])
            with stack, patch.object(restore, "save", side_effect=TypeError("bug")):
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                self.assertIn("preserved", restore.automatic("auto-save", path, wait=False)["error"])
                self.assertIn("paused", restore.automatic("auto-save", path, wait=False)["error"])

    def test_recovery_accepts_only_matching_group_focus_updates(self):
        old = [{"id": "g", "label": "Writing", "members": ["one", "two"]}]
        new = [{**old[0], "last_focused_app": "one"}]
        ws, windows = {"id": 1, "active_window_id": 1}, [window(1, "one", 1), window(2, "two", 1)]
        self.assertTrue(restore.groups_unchanged_or_focused(old, new, ws, windows))
        self.assertFalse(restore.groups_unchanged_or_focused(old, [{**new[0], "label": "Other"}], ws, windows))
        self.assertFalse(restore.groups_unchanged_or_focused(old, [{**new[0], "last_focused_app": "two"}], ws, windows))
        self.assertFalse(restore.groups_unchanged_or_focused(old, [], ws, windows))
        # A refreshed window binding is not an edit to the Group.
        bound = [{**old[0], "bound": {"session": "s", "windows": {"one": 1}}}]
        self.assertTrue(restore.groups_unchanged_or_focused(old, bound, ws, windows))

    def test_recovery_accepts_an_old_session_pin_bound_now_to_a_window_of_its_app(self):
        # The controller binds an earlier session's pin to its app's one window while recovery opens more; that is
        # Flow's own binding, which recovery sets to the window its record names at the end.
        old = [{"id": "pin", "app_id": "files", "label": "Home", "session": "old", "window_id": 9}]
        new = [{**old[0], "session": "current", "window_id": 2}]
        windows = [window(2, "files", 1)]
        self.assertTrue(restore.pins_unchanged_or_rebound(old, new, "current", windows))
        self.assertTrue(restore.pins_unchanged_or_rebound(old, new, "current", windows + [window(3, "files", 2)]))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "label": "Other"}], "current", windows))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "window_id": 3}], "current", windows))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "window_id": 3}], "current",
                                                           windows + [window(3, "other", 2)]))
        self.assertFalse(restore.pins_unchanged_or_rebound([{**old[0], "session": "current"}], new, "current", windows))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [], "current", windows))

    def test_group_pin_rebind_requires_its_groups_windows_and_in_this_session_its_focus(self):
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        old = [{"id": "p", "group_id": "g", "label": "Work", "app_id": "one", "members": ["one", "two"],
                "session": "old", "window_id": 10, "window_ids": [10, 11], "last_focused_app": "one"}]
        new = [{**old[0], "session": "current", "window_id": 1, "window_ids": [1, 2], "last_focused_app": "two"}]
        ws, windows = {"id": 1, "active_window_id": 2}, [window(1, "one", 1), window(2, "two", 2)]
        self.assertTrue(restore.pins_unchanged_or_rebound(old, new, "current", windows, ws, [group]))
        self.assertTrue(restore.pins_unchanged_or_rebound(old, new, "current", windows + [window(3, "one", 3)], ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "label": "Changed"}], "current", windows, ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "window_ids": [1, 5]}], "current",
                                                           windows + [window(5, "other", 3)], ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "window_ids": [2, 1]}], "current", windows, ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "window_ids": [1, 1]}], "current", windows, ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(old, [{**new[0], "window_id": 3}], "current", windows, ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound([{**old[0], "session": "current"}], new, "current", windows, ws, [group]))
        # Bound in this session already: its windows and focus must still be the Group's.
        now = [{**old[0], "session": "current", "window_id": 1, "window_ids": [1, 2], "last_focused_app": "two"}]
        self.assertTrue(restore.pins_unchanged_or_rebound(now, now, "current", windows, ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(now, [{**now[0], "window_ids": [2, 1]}], "current", windows, ws, [group]))
        self.assertFalse(restore.pins_unchanged_or_rebound(now, [{**now[0], "last_focused_app": "one"}], "current", windows, ws, [group]))

    def test_pinned_side_group_and_neighbor_preserve_snapshot_order(self):
        ws = {"id": 1, "active_window_id": 3}
        windows = [window(1, "neighbor", 1), window(2, "one", 2), window(3, "two", 3)]
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        pins = [{"id": "n", "app_id": "neighbor"}, {"id": "p", "group_id": "g", "app_id": "one", "members": ["one", "two"]}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, windows, "current", pins=pins, registered=[group])
            saved = json.loads(path.read_text())
            actions = Mock()
            report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                            pinned={"neighbor", "one", "two"}, pinned_groups=pins,
                                            session="current", registered=[group])
            self.assertEqual((report, count), ([], 3))
            self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])
            actions.assert_any_call("action", "set-window-width", "--id", 2, "50%")
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "snapshot was not replaced"):
                restore.save(path, ws, windows, "current", pins=pins + [{"app_id": "two"}], registered=[group])
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaisesRegex(ValueError, "conflicting pins"):
                restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                pinned_groups=pins + [{"app_id": "two"}], session="current", registered=[group])

    def test_save_warnings_identify_windows_that_need_manual_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            apps = Path(directory) / "applications"
            apps.mkdir()
            (apps / "known.desktop").touch()
            entries = [{"app_id": "known", "column": 1}, {"app_id": "known", "column": 2},
                       {"app_id": "missing", "column": None}, {"app_id": None, "column": 3}]
            warnings = restore.recovery_warnings(entries, [directory])
            self.assertFalse(any("known:" in warning for warning in warnings))  # two windows of it: both reopen
            self.assertTrue(any("missing: no matching" in warning for warning in warnings))
            self.assertTrue(any("without an application ID" in warning for warning in warnings))
            self.assertTrue(any("Floating or untiled" in warning for warning in warnings))
            self.assertFalse(any("known: no matching" in warning for warning in warnings))
            self.assertEqual(restore.recovery_warnings([{"app_id": "known", "column": 1}], [directory]), [])

    def test_save_preserves_existing_snapshot_for_side_by_side_or_pending_group(self):
        ws = {"id": 1, "active_window_id": 1}
        for group in ({"id": "g", "members": ["one", "two"], "layout": "side-by-side"},
                      {"id": "g", "members": ["one", "two"], "layout": "stack", "pending_layout": "side-by-side"}):
            with self.subTest(group=group), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "state.json"
                path.write_text('{"version":1,"windows":[]}')
                before = path.read_bytes()
                with self.assertRaisesRegex(ValueError, "snapshot was not replaced"):
                    restore.save(path, ws, [window(1, "one", 1)], registered=[group])
                self.assertEqual(path.read_bytes(), before)

    def test_a_layer_of_a_group_app_does_not_block_saving_the_group(self):
        ws = {"id": 1, "active_window_id": 1}
        stacked = [window(1, "one", 1), {**window(2, "two", 1), "layout": {"pos_in_scrolling_layout": [1, 2]}}]
        layer = {**window(3, "one", 1), "is_floating": True, "layout": {"pos_in_scrolling_layout": None}}
        group = {"id": "g", "label": "Pair", "members": ["one", "two"]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            self.assertEqual(restore.save(path, ws, stacked + [layer], "current", registered=[group]), 2)
            self.assertEqual([w["window_id"] for w in json.loads(path.read_text())["windows"]], [1, 2])

    def test_restore_refuses_to_change_side_by_side_or_transitioning_groups(self):
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "one", 1), window(2, "two", 2)]
        for group in (
                {"id": "g", "members": ["one", "two"], "layout": "side-by-side"},
                {"id": "g", "members": ["one", "two"], "layout": "stack", "pending_layout": "side-by-side"}):
            # The file names the side-by-side Group, but its records do not: incomplete.
            saved = {"version": 1, "groups": [group], "windows": [{"app_id": "one"}, {"app_id": "two"}]}
            with self.subTest(group=group):
                launch, action = Mock(), Mock()
                before = json.dumps(windows, sort_keys=True)
                with self.assertRaisesRegex(ValueError, "cannot safely restore|incomplete or changed"):
                    restore.restore(saved, ws, windows, [], launch, lambda: (ws, windows), action,
                                    registered=[group])
                launch.assert_not_called()
                action.assert_not_called()
                self.assertEqual(json.dumps(windows, sort_keys=True), before)

    @patch.object(restore.spaces, "display_state", return_value=({"Virtual-1": {"logical": {"width": 1000, "height": 700}}}, []))
    def test_side_group_snapshot_recovers_custom_widths(self, _):
        ws = {"id": 1, "active_window_id": 2, "output": "Virtual-1"}
        windows = [window(1, "one", 1), window(2, "two", 2)]
        windows[0]["layout"]["tile_size"] = [650, 700]
        windows[1]["layout"]["tile_size"] = [350, 700]
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, windows, "current", registered=[group])
            saved = json.loads(path.read_text())
            self.assertEqual(saved["groups"][0]["side_ratio"], 0.65)
            actions = Mock()
            restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                            session="current", registered=[group])
            actions.assert_any_call("action", "set-window-width", "--id", 1, "65%")
            actions.assert_any_call("action", "set-window-width", "--id", 2, "35%")
            windows[0]["layout"]["tile_size"] = [900, 700]
            windows[1]["layout"]["tile_size"] = [100, 700]
            report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                        session="current", registered=[group])
            self.assertIn("Application size constraints prevented recovery of Group proportions", report)
            # 650 and 380 are 0.63 and 0.37 of their total, and of the display 0.65 and 0.38, each near
            # 65/35, but the row is wider than the display.
            windows[0]["layout"]["tile_size"] = [650, 700]
            windows[1]["layout"]["tile_size"] = [380, 700]
            report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                        session="current", registered=[group])
            self.assertIn("Application size constraints prevented recovery of Group proportions", report)
            def finish_resize(_):
                windows[0]["layout"]["tile_size"] = [650, 700]
                windows[1]["layout"]["tile_size"] = [350, 700]
            report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                        wait=finish_resize, session="current", registered=[group])
            self.assertEqual(report, [])
            saved["groups"][0]["side_ratio"] = 0
            actions.reset_mock()
            with self.assertRaisesRegex(ValueError, "proportions"):
                restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                session="current", registered=[group])
            actions.assert_not_called()

    def test_side_group_recovery_measures_against_its_own_display(self):
        ws = {"id": 1, "active_window_id": 2, "output": "eDP-1"}
        windows = [window(1, "one", 1), window(2, "two", 2)]
        windows[0]["layout"]["tile_size"] = [832, 700]
        windows[1]["layout"]["tile_size"] = [448, 700]
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side", "side_ratio": 0.65}
        saved = {"version": 1, "session": "current", "groups": [group],
                 "windows": [{"app_id": "one", "column": 1, "group": "g"},
                             {"app_id": "two", "column": 2, "focused": True, "group": "g"}]}
        for outputs, expected in (
                ({"eDP-1": {"logical": {"width": 1280, "height": 800}}}, []),
                ({}, ["Group proportions were not checked: Niri did not report the display's size"])):
            with self.subTest(outputs=outputs), \
                 patch.object(restore.spaces, "display_state", return_value=(outputs, [])):
                report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                                session="current", registered=[group])
            self.assertEqual((report, count), (expected, 2))

    def test_unpinned_side_group_snapshot_and_recovery(self):
        ws = {"id": 1, "active_window_id": 2}
        windows = [window(1, "one", 1), window(2, "two", 2)]
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, windows, "current", registered=[group])
            saved = json.loads(path.read_text())
            self.assertEqual(saved["groups"], [group])
            self.assertEqual([e["column"] for e in saved["windows"]], [1, 2])
            actions = Mock()
            report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                            session="current", registered=[group])
            self.assertEqual((report, count), ([], 2))
            actions.assert_any_call("action", "set-window-width", "--id", 1, "50%")
            actions.assert_any_call("action", "set-window-width", "--id", 2, "50%")
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "snapshot was not replaced"):
                restore.save(path, ws, windows, "current", pins=[{"app_id": "one"}], registered=[group])
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaisesRegex(ValueError, "cannot safely restore"):
                restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                pinned={"one"}, session="current", registered=[group])

    def test_side_group_recovery_beside_a_window_opened_at_login(self):
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side", "side_ratio": 0.6}
        saved = {"version": 1, "groups": [group], "windows": [{"app_id": "one", "column": 1, "group": "g"},
                                                                {"app_id": "two", "column": 2, "group": "g"}]}
        ws = {"id": 1, "active_window_id": 2}
        # Before the Group, the window opened at login is a space of its own, and the saved split is applied.
        windows = [window(9, "login", 1), window(1, "one", 2), window(2, "two", 3)]
        actions = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                        session="current", registered=[group])
        self.assertEqual((report, count), ([], 2))
        actions.assert_any_call("action", "set-window-width", "--id", 1, "60%")
        actions.assert_any_call("action", "set-window-width", "--id", 2, "40%")
        # Between the Group's apps it parts them: the report says so and points to the repair.
        windows = [window(1, "one", 1), window(9, "login", 2), window(2, "two", 3)]
        actions = Mock()
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                    session="current", registered=[group])
        self.assertEqual(report, ["Side-by-side Group order needs manual recovery: another window is between its "
                                  "apps; choose Repair Group layout"])
        self.assertNotIn("set-window-width", [call.args[1] for call in actions.call_args_list])

    def test_side_group_recovery_does_not_resize_wrong_order(self):
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "one", 2), window(2, "two", 1)]
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        saved = {"version": 1, "groups": [group], "windows": [{"app_id": "one", "column": 1, "group": "g"},
                                                                    {"app_id": "two", "column": 2, "group": "g"}]}
        actions = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                        session="current", registered=[group])
        self.assertEqual(count, 2)
        self.assertTrue(any("manual recovery" in message for message in report))
        self.assertNotIn("set-window-width", [call.args[1] for call in actions.call_args_list])

    def test_snapshot_order_and_focus(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            restore.save(path, {"id": 1, "active_window_id": 2}, [window(2, "two", 2), window(1, "one", 1)], "session")
            saved = json.loads(path.read_text())
            self.assertEqual([e["app_id"] for e in saved["windows"]], ["one", "two"])
            self.assertTrue(saved["windows"][1]["focused"])
            self.assertEqual([e["column"] for e in saved["windows"]], [1, 2])
            self.assertEqual((saved["session"], [e["window_id"] for e in saved["windows"]]), ("session", [1, 2]))

    def test_saved_group_keeps_identity_and_label_across_snapshots(self):
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "one", 1), window(2, "two", 1)]
        windows[1]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, windows, "first")
            saved = json.loads(path.read_text())
            group = saved["groups"][0]
            group["label"] = "Studio"
            path.write_text(json.dumps(saved))
            windows[0]["title"] = "Changed title"
            restore.save(path, ws, windows, "second")
            self.assertEqual(json.loads(path.read_text())["groups"], [group])
            windows[0]["layout"]["pos_in_scrolling_layout"] = [1, 2]
            windows[1]["layout"]["pos_in_scrolling_layout"] = [1, 1]
            restore.save(path, ws, windows, "third")
            self.assertEqual(json.loads(path.read_text())["groups"], [{**group, "members": ["two", "one"]}])

    def test_ambiguous_group_is_not_saved_as_a_persistent_identity(self):
        ws = {"id": 1}
        windows = [window(1, "one", 1), window(2, "two", 1), window(3, "one", 2)]
        windows[1]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, windows)
            self.assertEqual(json.loads(path.read_text())["groups"], [])

    def test_missing_group_members_survive_later_saves(self):
        ws = {"id": 1, "active_window_id": 1}
        pair = [window(1, "one", 1), window(2, "two", 1)]
        pair[1]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, pair, "first")
            group = json.loads(path.read_text())["groups"][0]
            self.assertEqual(restore.save(path, ws, [pair[0]], "second"), 1)
            saved = json.loads(path.read_text())
            self.assertEqual(saved["groups"], [group])
            self.assertEqual([(e["app_id"], e["column"], e["window_id"]) for e in saved["windows"]],
                             [("one", 1, 1), ("two", 1, None)])
            restore.save(path, ws, [], "third")
            saved = json.loads(path.read_text())
            self.assertEqual(saved["groups"], [group])
            self.assertEqual([e["app_id"] for e in saved["windows"]], ["one", "two"])

    def test_ambiguous_missing_group_preserves_snapshot(self):
        ws = {"id": 1}
        pair = [window(1, "one", 1), window(2, "two", 1)]
        pair[1]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, pair)
            before = path.read_text()
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                restore.save(path, ws, [pair[0], window(3, "one", 2)])
            self.assertEqual(path.read_text(), before)
            other = window(2, "two", 1)
            other["workspace_id"] = 2
            with self.assertRaisesRegex(ValueError, "another workspace"):
                restore.save(path, ws, [pair[0], other])
            self.assertEqual(path.read_text(), before)

    def test_save_does_not_orphan_a_separated_pinned_group(self):
        ws = {"id": 1}
        pair = [window(1, "one", 1), window(2, "two", 1)]
        pair[1]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, pair)
            before = path.read_text()
            group_id = json.loads(before)["groups"][0]["id"]
            pin = {"app_id": "one", "members": ["one", "two"], "group_id": group_id}
            pair[1]["layout"]["pos_in_scrolling_layout"] = [2, 1]
            with self.assertRaisesRegex(ValueError, "pinned Group"):
                restore.save(path, ws, pair, pins=[pin])
            self.assertEqual(path.read_text(), before)
            restore.save(path, ws, pair)
            self.assertEqual(json.loads(path.read_text())["groups"], [])

    def test_existing_window_is_focused_without_relaunch(self):
        launch, action = Mock(), Mock()
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "one", 1)]
        report, count = restore.restore({"version": 1, "windows": [{"app_id": "one", "focused": True}]}, ws,
                                        windows, [], launch, lambda: (ws, windows), action)
        self.assertEqual((report, count), ([], 1))
        launch.assert_not_called()
        action.assert_any_call("action", "focus-window", "--id", 1)

    def test_single_window_recovery_beside_a_live_pin_not_in_the_session(self):
        ws = {"id": 1, "active_window_id": 2}
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1}]}
        windows = [window(1, "pin", 1), window(2, "one", 2)]
        actions = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                        pinned={"pin"})
        # The pin is not in the saved session: a space of its own, before the saved one, which keeps its order.
        self.assertEqual((report, count), ([], 1))
        self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_pinned_layout_already_in_saved_order_needs_no_manual_recovery(self):
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "pin", 1), window(2, "one", 2), window(3, "two", 2)]
        windows[2]["layout"]["pos_in_scrolling_layout"] = [2, 2]
        saved = {"version": 1, "windows": [{"app_id": "pin", "column": 1},
                                                {"app_id": "one", "column": 2}, {"app_id": "two", "column": 2}]}
        actions = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions, pinned={"pin"})
        self.assertEqual((report, count), ([], 3))
        self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_single_window_recovery_stops_if_a_pin_appears_before_move(self):
        # A pinned app that maps while recovery works (one opened at login): nothing more is moved, and the order
        # is judged as for any pin. In a column of its own it leaves the saved order; stacked with it, it does not.
        ws = {"id": 1, "active_window_id": 1}
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1}]}
        windows = [window(1, "one", 1)]
        stacked = window(2, "pin", 1) | {"layout": {"pos_in_scrolling_layout": [1, 2]}}
        for pin, expected in ((window(2, "pin", 2), []),
                              (stacked, ["Pinned spaces keep their positions; session order needs manual recovery"])):
            with self.subTest(pin=pin["layout"]):
                snapshots = Mock(side_effect=[(ws, windows), (ws, windows + [pin]), (ws, windows + [pin])])
                actions = Mock()
                report, _ = restore.restore(saved, ws, windows, [], Mock(), snapshots, actions, pinned={"pin"})
                self.assertEqual(report, expected)
                self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_single_window_recovery_accepts_pins_reordered_since_the_save(self):
        # Saved with Mail first; the pins were swapped since, and a refresh during the launches put Notes first.
        # The pins keep their new order; the unpinned windows must still be in their saved order.
        saved = {"version": 1, "windows": [{"app_id": "mail", "column": 1}, {"app_id": "notes", "column": 2},
                                           {"app_id": "files", "column": 3}, {"app_id": "scratch", "column": 4}]}
        pins = [{"app_id": "notes"}, {"app_id": "mail"}]
        for unpinned, expected in ((("files", "scratch"), []),
                                   (("scratch", "files"),
                                    ["Pinned spaces keep their positions; session order needs manual recovery"])):
            with self.subTest(unpinned=unpinned):
                ws = {"id": 1, "active_window_id": 1}
                windows = [window(2, "notes", 1), window(1, "mail", 2),
                           window(3, unpinned[0], 3), window(4, unpinned[1], 4)]
                actions = Mock()
                report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                                pinned={"notes", "mail"}, pinned_groups=pins)
                self.assertEqual((report, count), (expected, 4))
                self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_single_window_recovery_accepts_reordered_pins_that_appear_after_the_focus(self):
        # The first look finds no pinned app here (both still on their way, on another workspace); after the first
        # focus they are here, already in their new pin order. Judged as at the top of the loop: restored.
        saved = {"version": 1, "windows": [{"app_id": "mail", "column": 1}, {"app_id": "notes", "column": 2},
                                           {"app_id": "files", "column": 3}, {"app_id": "scratch", "column": 4}]}
        pins = [{"app_id": "notes"}, {"app_id": "mail"}]
        ws = {"id": 1, "active_window_id": 3}
        here = [window(2, "notes", 1), window(1, "mail", 2), window(3, "files", 3), window(4, "scratch", 4)]
        away = [w | {"workspace_id": 2} if w["app_id"] in ("notes", "mail") else w for w in here]
        looks = []

        def snapshot():
            looks.append(1)
            return ws, (away if len(looks) == 1 else here)
        actions = Mock()
        report, count = restore.restore(saved, ws, here, [], Mock(), snapshot, actions,
                                        pinned={"notes", "mail"}, pinned_groups=pins)
        self.assertEqual((report, count), ([], 4))
        self.assertEqual([c.args[1] for c in actions.call_args_list if c.args[1] != "focus-window"], [])
        self.assertGreaterEqual(len(looks), 2)

    def test_single_window_recovery_counts_only_this_displays_pins(self):
        # Notes is pinned to another display, so here only Mail leads: Files and Notes must follow it in their
        # saved order. Counting the other display's pin would put Notes first in both rows and pass them.
        saved = {"version": 1, "windows": [{"app_id": "files", "column": 1}, {"app_id": "notes", "column": 2},
                                           {"app_id": "mail", "column": 3}]}
        pins = [{"app_id": "notes", "display": "ext"}, {"app_id": "mail", "display": "main"}]
        for display, expected in (("main", ["Pinned spaces keep their positions; session order needs manual recovery"]),
                                  (None, [])):
            with self.subTest(display=display):
                ws = {"id": 1, "active_window_id": 1}
                windows = [window(2, "notes", 1), window(3, "mail", 2), window(1, "files", 3)]
                report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(),
                                            pinned={"notes", "mail"}, pinned_groups=pins, display=display)
                self.assertEqual(report, expected)

    def test_single_window_recovery_ignores_pins_on_another_workspace(self):
        ws = {"id": 1, "active_window_id": 1}
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1}]}
        other_pin = window(2, "pin", 1)
        other_pin["workspace_id"] = 2
        windows = [window(1, "one", 2), other_pin]
        actions = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                        pinned={"pin"})
        self.assertEqual((report, count), ([], 1))
        actions.assert_any_call("action", "move-column-to-index", 1)

    def test_unknown_windows_are_not_launched(self):
        launch = Mock()
        saved = {"version": 1, "windows": [{"app_id": "one"}, {"app_id": "one"}, {"app_id": None}]}
        report, count = restore.restore(saved, {"id": 1}, [], [], launch, Mock(), Mock())
        self.assertEqual(count, 0)
        self.assertEqual(report, ["Unknown application: reopen manually", "one: no matching installed application"])
        launch.assert_not_called()

    def test_saved_window_ids_match_only_in_the_original_session(self):
        saved = {"version": 1, "session": "old", "windows": [
            {"app_id": "term", "window_id": 2, "label": "build", "focused": True},
            {"app_id": "term", "window_id": 1, "label": "logs"}]}
        windows = [window(1, "term", 1), window(2, "term", 2)]
        ws = {"id": 1, "active_window_id": 1}
        launch, action = Mock(), Mock()
        report, count = restore.restore(saved, ws, windows, [], launch, lambda: (ws, windows), action, session="old")
        self.assertEqual((report, count), ([], 2))
        action.assert_any_call("action", "focus-window", "--id", 2)
        action.assert_any_call("action", "focus-window", "--id", 1)
        action.assert_called_with("action", "focus-window", "--id", 2)
        # In another Niri session the IDs mean nothing: the titles say which window is which.
        windows[0]["title"], windows[1]["title"] = "build", "logs"
        action = Mock()
        report, count = restore.restore(saved, ws, windows, [], launch, lambda: (ws, windows), action, session="new")
        self.assertEqual((report, count), ([], 2))
        action.assert_called_with("action", "focus-window", "--id", 1)  # "build", saved focused
        launch.assert_not_called()

    def test_a_missing_window_of_an_app_with_others_open_is_launched_again(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "applications").mkdir()
            (Path(directory) / "applications/term.desktop").touch()
            saved = {"version": 1, "session": "old", "windows": [
                {"app_id": "term", "window_id": 1, "column": 1}, {"app_id": "term", "window_id": 2, "column": 2}]}
            ws, windows = {"id": 1}, [window(1, "term", 1)]
            launch = Mock(side_effect=lambda _: windows.append(window(3, "term", 2)))
            report, count = restore.restore(saved, ws, windows, [directory], launch, lambda: (ws, windows), Mock(),
                                            session="old", wait=Mock())
            self.assertEqual((report, count), ([], 2))
            launch.assert_called_once()

    def test_reused_saved_id_does_not_match_two_entries_to_one_window(self):
        saved = {"version": 1, "session": "old", "windows": [
            {"app_id": "term", "window_id": 1, "column": 1}, {"app_id": "term", "window_id": 1, "column": 2}]}
        ws, windows = {"id": 1}, [window(1, "term", 1)]
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock(), session="old")
        # Neither record has the window by its ID, and which of the two it would be is a guess: neither takes it.
        self.assertEqual((report, count), (["term: no matching installed application"], 0))

    def test_restores_saved_group_for_adjacent_unique_windows(self):
        ws = {"id": 1, "active_window_id": 2}
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1},
                                           {"app_id": "two", "column": 1, "focused": True}]}
        windows = [window(1, "one", 1), window(2, "two", 2)]
        action = Mock(side_effect=NiriActions(ws, windows))
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), action)
        self.assertEqual((report, count), ([], 2))
        action.assert_any_call("action", "consume-window-into-column")
        action.assert_called_with("action", "focus-window", "--id", 2)

    def test_a_set_aside_session_reopened_here_reforms_its_groups_beside_the_same_apps_as_work(self):
        # Reopened (``here``) on workspace 2 while the user works in the same apps on workspace 1: recovery reads
        # only workspace 2, so the stacked and the side-by-side Group re-form from the windows just opened there.
        def here(ident, app, column):
            return {**window(ident, app, column), "workspace_id": 2}
        work = [window(11, "one", 1), window(12, "two", 2)]
        ws = {"id": 2, "active_window_id": 2}
        stacked = {"version": 1, "windows": [{"app_id": "one", "column": 1},
                                             {"app_id": "two", "column": 1, "focused": True}]}
        reopened = [here(1, "one", 1), here(2, "two", 2)]
        action = Mock(side_effect=NiriActions(ws, reopened))
        report, count = restore.restore(stacked, ws, reopened + work, [], Mock(), lambda: (ws, reopened + work),
                                        action, here=True)
        self.assertEqual((report, count), ([], 2))
        action.assert_any_call("action", "consume-window-into-column")
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in work], [[1, 1], [2, 1]])
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side"}
        side = {"version": 1, "groups": [group], "windows": [{"app_id": "one", "column": 1, "group": "g"},
                                                              {"app_id": "two", "column": 2, "group": "g"}]}
        reopened = [here(1, "one", 1), here(2, "two", 2)]
        actions = Mock()
        report, count = restore.restore(side, ws, reopened + work, [], Mock(), lambda: (ws, reopened + work), actions,
                                        session="current", registered=[group], here=True)
        self.assertEqual((report, count), ([], 2))
        actions.assert_any_call("action", "set-window-width", "--id", 1, "50%")
        self.assertNotIn(11, [a for call in actions.call_args_list for a in call.args])

    def test_restores_mixed_group_and_singleton_column_order_with_extra_window(self):
        ws = {"id": 1, "active_window_id": 4}
        saved = {"version": 1, "windows": [
            {"app_id": "one", "column": 1},
            {"app_id": "two", "column": 2},
            {"app_id": "three", "column": 2},
            {"app_id": "four", "column": 3, "focused": True},
        ]}
        windows = [window(1, "one", 3), window(2, "two", 2), window(3, "three", 4),
                   window(4, "four", 1), window(5, "extra", 5)]
        actions = Mock(side_effect=NiriActions(ws, windows))
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions)
        columns = {}
        for item in windows:
            columns.setdefault(item["layout"]["pos_in_scrolling_layout"][0], []).append(item["app_id"])
        self.assertEqual((report, count), ([], 4))
        self.assertEqual([set(columns[i]) for i in sorted(columns)],
                         [{"one"}, {"two", "three"}, {"four"}, {"extra"}])
        actions.assert_called_with("action", "focus-window", "--id", 4)

    def test_failed_group_keeps_other_saved_columns_in_place(self):
        ws = {"id": 1, "active_window_id": 3}
        saved = {"version": 1, "windows": [
            {"app_id": "one", "column": 1},
            {"app_id": "two", "column": 2},
            {"app_id": "missing", "column": 2},
            {"app_id": "three", "column": 3, "focused": True},
        ]}
        windows = [window(1, "one", 3), window(2, "two", 1), window(3, "three", 2)]
        before = [w["layout"]["pos_in_scrolling_layout"][:] for w in windows]
        actions = Mock()
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions)
        self.assertTrue(any("Group members unavailable or ambiguous" in message for message in report))
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], before)
        self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_ambiguous_group_does_not_trigger_singleton_reordering(self):
        ws = {"id": 1, "active_window_id": 4}
        saved = {"version": 1, "windows": [
            {"app_id": "one", "column": 1}, {"app_id": "two", "column": 2},
            {"app_id": "three", "column": 2}, {"app_id": "four", "column": 3, "focused": True},
        ]}
        windows = [window(1, "one", 3), window(2, "two", 1), window(5, "two", 4),
                   window(3, "three", 2), window(4, "four", 5)]
        before = [w["layout"]["pos_in_scrolling_layout"][:] for w in windows]
        actions = Mock()
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions)
        self.assertTrue(any("ambiguous" in message for message in report))
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], before)
        self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_moves_group_member_next_to_partner_in_either_direction(self):
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        ws = {"id": 1}
        for order in (("one", "other", "two"), ("two", "other", "one")):
            windows = [window(i, app, i) for i, app in enumerate(order, 1)]
            actions = Mock(side_effect=NiriActions(ws, windows))
            report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions)
            self.assertEqual((report, count), ([], 2))
            actions.assert_any_call("action", "consume-window-into-column")

    def test_existing_group_is_preserved_and_pins_prevent_grouping(self):
        ws = {"id": 1, "active_window_id": 1}
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        windows = [window(1, "one", 1), window(2, "two", 1)]
        windows[1]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        action = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), action)
        self.assertEqual((report, count), ([], 2))
        self.assertNotIn("consume-window-into-column", str(action.call_args_list))
        for app in ("one", "two"):
            with self.subTest(pinned_member=app):
                pinned_action = Mock()
                report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), pinned_action, pinned={app})
                self.assertIn("pinned", report[0])
                self.assertNotIn("move-column-to-index", [call.args[1] for call in pinned_action.call_args_list])

    def test_group_pin_protects_both_members_during_session_restore(self):
        pins = [{"app_id": "one", "members": ["one", "two"]}]
        self.assertEqual(restore.pinned_apps(pins), {"one", "two"})
        self.assertEqual(restore.pinned_apps([{"app_id": "one"}]), {"one"})
        with self.assertRaisesRegex(ValueError, "Invalid pinned spaces"):
            restore.pinned_apps([{"app_id": "one", "members": "two"}])
        with self.assertRaisesRegex(ValueError, "Invalid pinned spaces"):
            restore.pinned_apps([{"app_id": "one", "members": ["one", []]}])

    def test_recovers_adjacent_members_of_the_matching_pinned_group_in_place(self):
        ws = {"id": 1, "active_window_id": 3}
        windows = [window(3, "other", 1), window(1, "one", 2), window(2, "two", 3)]
        pin = {"id": "pin-id", "app_id": "one", "members": ["one", "two"],
               "group_id": "group-id", "window_ids": [11, 12], "session": "old"}
        saved = {"version": 1, "groups": [{"id": "group-id", "label": "Studio", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        pins_before = json.loads(json.dumps([pin]))
        actions = Mock(side_effect=NiriActions(ws, windows))
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                       pinned={"one", "two", "other"}, pinned_groups=[pin])
        self.assertEqual((report, count), ([], 2))  # "other" is not in the saved session: a column of its own
        self.assertEqual(windows[1]["layout"]["pos_in_scrolling_layout"][0],
                         windows[2]["layout"]["pos_in_scrolling_layout"][0])
        self.assertEqual(windows[0]["layout"]["pos_in_scrolling_layout"], [1, 1])
        action_names = [call.args[1] for call in actions.call_args_list]
        self.assertIn("consume-or-expel-window-left", action_names)
        self.assertNotIn("focus-window", action_names[:-1])
        self.assertNotIn("move-column-to-index", action_names)
        self.assertEqual([pin], pins_before)

    def test_pinned_group_recovery_restores_saved_order_from_reversed_columns(self):
        ws = {"id": 1}
        windows = [window(3, "other", 1), window(2, "two", 2), window(1, "one", 3)]
        pin = {"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        actions = Mock(side_effect=NiriActions(ws, windows))
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                       pinned={"one", "two", "other"}, pinned_groups=[pin])
        self.assertEqual((report, count), ([], 2))
        self.assertEqual(windows[0]["layout"]["pos_in_scrolling_layout"], [1, 1])
        self.assertEqual(windows[1]["layout"]["pos_in_scrolling_layout"], [2, 2])
        self.assertEqual(windows[2]["layout"]["pos_in_scrolling_layout"], [2, 1])
        actions.assert_any_call("action", "consume-or-expel-window-right", "--id", 2)

    def test_pinned_group_recovery_accepts_reversed_members_but_rejects_overlapping_pins(self):
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["two", "one"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        group_pin = {"app_id": "one", "members": ["two", "one"], "group_id": "group-id"}
        for pins, expected in (([group_pin], True), ([group_pin, {"app_id": "two"}], False)):
            with self.subTest(pins=pins):
                ws = {"id": 1}
                windows = [window(1, "one", 1), window(2, "two", 2)]
                actions = Mock(side_effect=NiriActions(ws, windows))
                restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                pinned={"one", "two"}, pinned_groups=pins)
                self.assertEqual(any(call.args[1] == "consume-or-expel-window-left"
                                     for call in actions.call_args_list), expected)

    def test_pinned_group_recovery_after_a_restart_shifts_the_windows_it_opened(self):
        # After a restart nothing is open: recovery opens the apps in saved order, so the pinned app's window
        # follows the Group's members, and joining the Group's column shifts it.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1},
                             {"app_id": "other", "column": 2}]}
        pins = [{"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}, {"app_id": "other"}]
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "applications").mkdir()
            for app in ("one", "two", "other"):
                (Path(directory) / "applications" / f"{app}.desktop").touch()
            ws, windows = {"id": 1}, []

            def launch(desktop):
                windows.append(window(len(windows) + 1, desktop.stem, len(windows) + 1))

            actions = Mock(side_effect=NiriActions(ws, windows))
            report, count = restore.restore(saved, ws, [], [directory], launch, lambda: (ws, windows), actions,
                                            lambda _: None, pinned={"one", "two", "other"}, pinned_groups=pins)
        self.assertEqual((report, count), ([], 3))
        actions.assert_any_call("action", "consume-or-expel-window-left", "--id", 2)
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], [[1, 1], [1, 2], [2, 1]])

    def test_pinned_group_recovery_shifts_a_window_that_maps_during_recovery(self):
        # As Rejoin Group does: a window of the user's after the Group's apps closes up behind them too. It is not
        # in the saved session, so it is a space of its own, and the saved windows are in their saved order.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1},
                             {"app_id": "other", "column": 2}]}
        pins = [{"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}, {"app_id": "other"}]
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "applications").mkdir()
            for app in ("one", "two", "other"):
                (Path(directory) / "applications" / f"{app}.desktop").touch()
            ws, windows = {"id": 1}, []

            def launch(desktop):
                windows.append(window(len(windows) + 1, desktop.stem, len(windows) + 1))
                if desktop.stem == "two":  # the user's own window maps as recovery works
                    windows.append(window(9, "notes", len(windows) + 1))

            actions = Mock(side_effect=NiriActions(ws, windows))
            report, _ = restore.restore(saved, ws, [], [directory], launch, lambda: (ws, windows), actions,
                                        lambda _: None, pinned={"one", "two", "other"}, pinned_groups=pins)
        self.assertEqual(report, [])
        actions.assert_any_call("action", "consume-or-expel-window-left", "--id", 2)
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows],
                         [[1, 1], [1, 2], [2, 1], [3, 1]])  # one and two joined; notes and other closed up

    def test_pinned_group_recovery_skips_nonadjacent_or_unmatched_identity(self):
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        pin = {"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}
        for windows, candidate in (
                ([window(1, "one", 1), window(3, "other", 2), window(2, "two", 3)], pin),
                ([window(1, "one", 1), window(2, "two", 2)], {**pin, "group_id": "other-id"})):
            with self.subTest(windows=windows, pin=candidate):
                ws = {"id": 1}
                before = [w["layout"]["pos_in_scrolling_layout"][:] for w in windows]
                actions = Mock()
                report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                            pinned={"one", "two"}, pinned_groups=[candidate])
                self.assertTrue(report)
                self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], before)
                self.assertNotIn("consume-or-expel-window-left", [call.args[1] for call in actions.call_args_list])
                self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_pinned_group_recovery_rebuilds_the_group_before_a_column_that_was_open(self):
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        pin = {"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}
        ws, windows = {"id": 1}, [window(1, "one", 1), window(2, "two", 2), window(3, "other", 3)]
        actions = Mock(side_effect=NiriActions(ws, windows))
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                        pinned={"one", "two"}, pinned_groups=[pin])
        self.assertEqual((report, count), ([], 2))
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], [[1, 1], [1, 2], [2, 1]])

    def test_pinned_group_recovery_accepts_the_order_pin_ordering_brings_back(self):
        # Saved: the pinned Group, then a pinned app. A refresh moved the app ahead while the Group was apart; once
        # rebuilt, the next refresh puts the Group first again, so the session is restored as saved.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1},
                             {"app_id": "notes", "column": 2}]}
        pins = [{"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}, {"app_id": "notes"}]
        ws, windows = {"id": 1}, [window(3, "notes", 1), window(1, "one", 2), window(2, "two", 3)]
        actions = Mock(side_effect=NiriActions(ws, windows))
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                        pinned={"one", "two", "notes"}, pinned_groups=pins,
                                        registered=[{"id": "group-id", "label": "Pair", "members": ["one", "two"]}])
        self.assertEqual((report, count), ([], 3))
        self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], [[1, 1], [2, 1], [2, 2]])

    def test_pinned_group_recovery_checks_each_step_of_the_join(self):
        # A step that does not land (Niri moved the window elsewhere) stops the join before the next one.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two", "three"]}],
                 "windows": [{"app_id": app, "column": 1} for app in ("one", "two", "three")]}
        pin = {"app_id": "one", "members": ["one", "two", "three"], "group_id": "group-id"}
        ws, windows = {"id": 1}, [window(1, "one", 1), window(2, "two", 2), window(3, "three", 3)]
        niri = NiriActions(ws, windows)
        actions = Mock(side_effect=lambda kind, action, *args: None if args[-1:] == (2,) else niri(kind, action, *args))
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                    pinned={"one", "two", "three"}, pinned_groups=[pin])
        self.assertIn("Group members moved unexpectedly; group not restored", report)
        self.assertNotIn(call("action", "consume-or-expel-window-left", "--id", 3), actions.call_args_list)

    def test_pinned_group_recovery_counts_only_this_displays_pins(self):
        # Notes is pinned to another display, so here it is an unpinned window: the next refresh puts only the Group
        # first, and Notes and Files must follow it in their saved order. Counting the other display's pin would
        # put Notes first in both rows and pass them.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "files", "column": 1}, {"app_id": "notes", "column": 2},
                             {"app_id": "one", "column": 3}, {"app_id": "two", "column": 3}]}
        pins = [{"app_id": "notes", "display": "ext"},
                {"app_id": "one", "members": ["one", "two"], "group_id": "group-id", "display": "main"}]
        for display, expected in (("main", ["Pinned spaces keep their positions; session order needs manual recovery"]),
                                  (None, [])):
            with self.subTest(display=display):
                ws = {"id": 1}
                windows = [window(3, "notes", 1), window(1, "one", 2), window(2, "two", 3), window(4, "files", 4)]
                actions = Mock(side_effect=NiriActions(ws, windows))
                report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                            pinned={"one", "two", "notes"}, pinned_groups=pins, display=display,
                                            registered=[{"id": "group-id", "label": "Pair", "members": ["one", "two"]}])
                self.assertEqual(report, expected)

    def test_pinned_group_recovery_accepts_pins_reordered_since_the_save_whenever_the_refresh_runs(self):
        # The pins were swapped after the last save: the Group is now first, Mail second. Recovery joins the Group
        # with Mail still first; a refresh may put the pins in their new order before recovery looks or after.
        # Either way the pins end in pin order and Files follows them, so the session is restored.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "mail", "column": 1}, {"app_id": "one", "column": 2},
                             {"app_id": "two", "column": 2}, {"app_id": "files", "column": 3}]}
        pins = [{"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}, {"app_id": "mail"}]
        registered = [{"id": "group-id", "label": "Pair", "members": ["one", "two"]}]
        for refresh in (False, True):
            with self.subTest(refresh_after_the_join=refresh):
                ws = {"id": 1}
                windows = [window(4, "mail", 1), window(1, "one", 2), window(2, "two", 3), window(3, "files", 4)]
                niri = NiriActions(ws, windows)

                def act(kind, action, *args):
                    niri(kind, action, *args)
                    if refresh and action.startswith("consume"):
                        for live, moved in zip(windows, restore.spaces.pin_ordered(ws, windows, pins, "", registered)):
                            live["layout"] = moved["layout"]

                report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows),
                                                Mock(side_effect=act), pinned={"one", "two", "mail"},
                                                pinned_groups=pins, registered=registered)
                self.assertEqual((report, count), ([], 4))

    def test_pinned_group_recovery_still_reports_unpinned_windows_out_of_saved_order(self):
        # Pins in a new order are accepted; unpinned windows out of their saved order are not.
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two"]}],
                 "windows": [{"app_id": "mail", "column": 1}, {"app_id": "one", "column": 2},
                             {"app_id": "two", "column": 2}, {"app_id": "files", "column": 3},
                             {"app_id": "scratch", "column": 4}]}
        pins = [{"app_id": "one", "members": ["one", "two"], "group_id": "group-id"}, {"app_id": "mail"}]
        ws = {"id": 1}
        windows = [window(4, "mail", 1), window(1, "one", 2), window(2, "two", 3), window(5, "scratch", 4),
                   window(3, "files", 5)]
        actions = Mock(side_effect=NiriActions(ws, windows))
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                    pinned={"one", "two", "mail"}, pinned_groups=pins,
                                    registered=[{"id": "group-id", "label": "Pair", "members": ["one", "two"]}])
        self.assertEqual(report, ["Pinned spaces keep their positions; session order needs manual recovery"])

    def test_pinned_group_recovery_stops_when_the_workspace_changes_during_the_join(self):
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two", "three"]}],
                 "windows": [{"app_id": app, "column": 1} for app in ("one", "two", "three")]}
        pin = {"app_id": "one", "members": ["one", "two", "three"], "group_id": "group-id"}
        ws, windows = {"id": 1}, [window(1, "one", 1), window(2, "two", 2), window(3, "three", 3)]
        niri, moved = NiriActions(ws, windows), []

        def act(kind, action, *args):
            niri(kind, action, *args)
            moved.append(args)  # the user switched workspaces right after the first step

        actions = Mock(side_effect=act)
        with self.assertRaisesRegex(ValueError, "Workspace changed"):
            restore.restore(saved, ws, windows, [], Mock(), lambda: ({"id": 2} if moved else ws, windows), actions,
                            pinned={"one", "two", "three"}, pinned_groups=[pin])
        self.assertNotIn(call("action", "consume-or-expel-window-left", "--id", 3), actions.call_args_list)

    def test_pinned_group_recovery_stops_when_a_later_app_is_no_longer_a_single_window(self):
        saved = {"version": 1, "groups": [{"id": "group-id", "members": ["one", "two", "three"]}],
                 "windows": [{"app_id": app, "column": 1} for app in ("one", "two", "three")]}
        pin = {"app_id": "one", "members": ["one", "two", "three"], "group_id": "group-id"}
        ws, windows = {"id": 1}, [window(1, "one", 1), window(2, "two", 2), window(3, "three", 3)]
        niri = NiriActions(ws, windows)

        def act(kind, action, *args):
            niri(kind, action, *args)
            if args[-1:] == (2,):
                windows[2]["is_floating"] = True  # three became a floating window meanwhile

        actions = Mock(side_effect=act)
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                    pinned={"one", "two", "three"}, pinned_groups=[pin])
        self.assertIn("Group members moved unexpectedly; group not restored", report)
        self.assertNotIn(call("action", "consume-or-expel-window-left", "--id", 3), actions.call_args_list)

    def test_pinned_group_recovery_rejects_duplicate_saved_membership(self):
        saved = {"version": 1, "groups": [{"id": "first", "members": ["one", "two"]},
                                          {"id": "second", "members": ["two", "one"]}],
                 "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        pin = {"app_id": "one", "members": ["one", "two"], "group_id": "first"}
        ws = {"id": 1}
        windows = [window(1, "one", 1), window(2, "two", 2)]
        actions = Mock()
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions,
                                    pinned={"one", "two"}, pinned_groups=[pin])
        self.assertTrue(report)
        self.assertNotIn("consume-or-expel-window-left", [call.args[1] for call in actions.call_args_list])

    def test_live_saved_or_unsaved_pin_blocks_the_new_ordering_pass(self):
        saved = {"version": 1, "windows": [
            {"app_id": "three", "column": 1}, {"app_id": "one", "column": 2},
            {"app_id": "two", "column": 2},
        ]}
        for pins, windows in (
            ({"one"}, [window(9, "pin", 1), window(3, "three", 3), window(1, "one", 2), window(2, "two", 2)]),
            ({"pin"}, [window(9, "pin", 1), window(3, "three", 3), window(1, "one", 2), window(2, "two", 2)]),
        ):
            with self.subTest(pins=pins):
                windows[-1]["layout"]["pos_in_scrolling_layout"] = [2, 2]
                ws = {"id": 1, "active_window_id": windows[0]["id"]}
                before = [w["layout"]["pos_in_scrolling_layout"][:] for w in windows]
                action = Mock()
                report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), action, pinned=pins)
                self.assertTrue(any("pinned" in message.lower() or "Pinned spaces keep" in message for message in report))
                self.assertEqual([w["layout"]["pos_in_scrolling_layout"] for w in windows], before)
                self.assertNotIn("move-column-to-index", [call.args[1] for call in action.call_args_list])

    def test_mixed_group_ordering_requires_valid_columns_for_every_entry(self):
        ws = {"id": 1, "active_window_id": 3}
        saved = {"version": 1, "windows": [
            {"app_id": "one", "column": 1}, {"app_id": "two", "column": 1},
            {"app_id": "three"},
        ]}
        windows = [window(1, "one", 2), window(2, "two", 2), window(3, "three", 1)]
        windows[1]["layout"]["pos_in_scrolling_layout"] = [2, 2]
        actions = Mock()
        report, _ = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions)
        self.assertIn("Saved columns are incomplete", " ".join(report))
        self.assertNotIn("move-column-to-index", [call.args[1] for call in actions.call_args_list])

    def test_launch_only_exact_desktop_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            apps = Path(directory) / "applications"
            apps.mkdir()
            (apps / "one.desktop").write_text("[Desktop Entry]\n")
            self.assertEqual(restore.spaces.desktop_file("one", [directory]), apps / "one.desktop")
            self.assertIsNone(restore.spaces.desktop_file("../one", [directory]))
            launch = Mock()
            ws = {"id": 1, "active_window_id": None}
            after = [window(7, "one", 1)]
            report, count = restore.restore({"version": 1, "windows": [{"app_id": "one"}]}, ws, [], [directory],
                                            launch, lambda: (ws, after), Mock(), lambda _: None)
            self.assertEqual((report, count), ([], 1))
            launch.assert_called_once_with(apps / "one.desktop")

    def test_workspace_change_during_launch_stops_without_actions(self):
        with tempfile.TemporaryDirectory() as directory:
            apps = Path(directory) / "applications"
            apps.mkdir()
            (apps / "one.desktop").touch()
            action, launch = Mock(), Mock()
            with self.assertRaisesRegex(ValueError, "Workspace changed"):
                restore.restore({"version": 1, "windows": [{"app_id": "one"}]}, {"id": 1}, [], [directory],
                                launch, lambda: ({"id": 2}, [window(1, "one", 1)]), action, lambda _: None)
            launch.assert_called_once()
            action.assert_not_called()

    def test_workspace_change_during_group_recovery_does_not_steal_focus(self):
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1}, {"app_id": "two", "column": 1}]}
        ws, windows = {"id": 1, "active_window_id": 1}, [window(1, "one", 1), window(2, "two", 2)]
        action = Mock()
        with self.assertRaisesRegex(ValueError, "Workspace changed"):
            restore.restore(saved, ws, windows, [], Mock(), lambda: ({"id": 2}, windows), action)
        action.assert_not_called()

    def test_workspace_change_during_ordering_stops_before_more_moves_or_focus(self):
        ws = {"id": 1, "active_window_id": 4}
        windows = [window(1, "one", 2), window(2, "two", 1), window(3, "three", 1), window(4, "four", 3)]
        windows[2]["layout"]["pos_in_scrolling_layout"] = [1, 2]
        saved = {"version": 1, "windows": [{"app_id": "one", "column": 1},
                                           {"app_id": "two", "column": 2},
                                           {"app_id": "three", "column": 2},
                                           {"app_id": "four", "column": 3, "focused": True}]}
        snapshots = 0
        def get_snapshot():
            nonlocal snapshots
            snapshots += 1
            return (ws if snapshots < 4 else {"id": 2}, windows)
        action = Mock()
        with self.assertRaisesRegex(ValueError, "Workspace changed"):
            restore.restore(saved, ws, windows, [], Mock(), get_snapshot, action)
        self.assertEqual(action.call_args_list, [
            unittest.mock.call("action", "focus-window", "--id", 1),
        ])


def titled(ident, app, column, title, row=1):
    return {"id": ident, "app_id": app, "workspace_id": 1, "title": title,
            "layout": {"pos_in_scrolling_layout": [column, row]}}


class OpeningApps:
    """Apps that open windows when launched, as Niri reports them: each launch of an app takes the next of its
    ``opens`` (a list of windows, as ``(title, polls)``: the window appears that many 0.5 s polls after the launch),
    and each window opens in a column of its own at the end of the workspace. A launch beyond them opens a window
    titled by the app, as Kate opens a new one when it runs."""

    def __init__(self, windows, opens):
        self.windows, self.opens, self.pending, self.launched, self.polls = windows, opens, [], [], 0

    def launch(self, desktop):
        app = desktop.stem
        self.launched.append(app)
        opens = self.opens[app].pop(0) if self.opens[app] else [(app, 1)]
        self.pending += [(self.polls + polls, app, title) for title, polls in opens]

    def wait(self, _seconds):
        self.polls += 1
        for item in [p for p in self.pending if p[0] <= self.polls]:
            self.pending.remove(item)
            column = 1 + max((w["layout"]["pos_in_scrolling_layout"][0] for w in self.windows), default=0)
            self.windows.append(titled(100 + len(self.windows), item[1], column, item[2]))


class SeveralWindowsTest(unittest.TestCase):
    """Several windows of one app are saved, each with its own record, and come back."""

    def apps(self, directory, *apps):
        (Path(directory) / "applications").mkdir()
        for app in apps:
            (Path(directory) / f"applications/{app}.desktop").touch()
        return [directory]

    def test_a_save_keeps_every_window_of_an_app_and_which_one_is_in_its_group(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 1, "foot": 2}}}
        windows = [titled(1, "kate", 1, "a.txt — Kate"), titled(2, "foot", 1, "build", row=2),
                   titled(3, "kate", 2, "b.txt — Kate"), titled(4, "foot", 3, "logs")]
        pins = [{"id": "p", "app_id": "term", "session": "now", "window_id": 6}]
        windows += [titled(5, "term", 4, "one"), titled(6, "term", 5, "two")]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, {"id": 1, "active_window_id": 3}, windows, "now", pins=pins, registered=[group])
            saved = json.loads(path.read_text())
        self.assertEqual([(e["app_id"], e["label"], e["column"], e.get("group"), e.get("pin")) for e in saved["windows"]],
                         [("kate", "a.txt — Kate", 1, "g", None), ("foot", "build", 1, "g", None),
                          ("kate", "b.txt — Kate", 2, None, None), ("foot", "logs", 3, None, None),
                          ("term", "one", 4, None, None), ("term", "two", 5, None, "p")])
        self.assertEqual(saved["groups"], [{"id": "g", "label": "Notes", "members": ["kate", "foot"]}])  # no Niri IDs
        self.assertIs(restore.spaces.SESSION, None)

    def test_a_group_bound_in_this_session_is_saved_beside_other_windows_of_its_apps(self):
        # Bound in this session, the Group is its bound windows; Kate's other window is a space of its own. Not
        # bound in this session (a new login), which stack is the Group is a guess, and Spaces shows it as none:
        # the windows are saved, the Group is not, and saving goes on. groups.json keeps it.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        windows = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "b", row=2), titled(3, "kate", 2, "c")]
        for bound, marks in ((None, [None, None, None]),
                             ({"session": "earlier", "windows": {"kate": 1, "foot": 2}}, [None, None, None]),
                             ({"session": "now", "windows": {"kate": 1, "foot": 2}}, ["g", "g", None])):
            with self.subTest(bound=bound), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "session.json"
                group.pop("bound", None)
                group.update({"bound": bound} if bound else {})
                self.assertEqual(restore.save(path, {"id": 1}, windows, "now", registered=[group]), 3)
                saved = json.loads(path.read_text())
                self.assertEqual([g["id"] for g in saved["groups"]], ["g"] if marks[0] else [])
                self.assertEqual([(e["label"], e.get("group")) for e in saved["windows"]],
                                 list(zip("abc", marks)))

    def test_at_a_new_login_a_group_that_is_not_open_does_not_stop_saving(self):
        # Notes (Kate + foot) was bound in an earlier Niri session. Two terminals are open, no Kate: the Group is
        # open nowhere here, so the windows are saved and the Group is not. Its record stays in groups.json.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        for elsewhere in (False, True):
            windows = [titled(10, "foot", 1, "one"), titled(11, "foot", 2, "two"), titled(12, "term", 3, "x")]
            if elsewhere:
                windows[1]["workspace_id"] = 7
            with self.subTest(elsewhere=elsewhere), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "session.json"
                self.assertEqual(restore.save(path, {"id": 1}, windows, "now", registered=[group]), 3 - elsewhere)
                saved = json.loads(path.read_text())
                self.assertEqual(saved["groups"], [])
                self.assertFalse([e for e in saved["windows"] if "group" in e])

    def test_at_a_new_login_a_group_open_on_another_workspace_is_not_saved_with_this_one(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        windows = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "b", row=2), titled(3, "foot", 1, "c")]
        windows[0]["workspace_id"] = windows[1]["workspace_id"] = 7
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            self.assertEqual(restore.save(path, {"id": 1}, windows, "now", registered=[group]), 1)
            saved = json.loads(path.read_text())
        self.assertEqual((saved["groups"], [(e["label"], e.get("group")) for e in saved["windows"]]),
                         ([], [("c", None)]))

    def test_at_a_new_login_a_group_with_several_windows_of_an_app_is_saved_as_no_group(self):
        # Two stacks of its apps, a stack with two terminals, or a side-by-side Group beside a second window of
        # its app: none is the Group for certain, so none is saved as it, and saving goes on.
        stacked = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                   "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        side = {**stacked, "layout": "side-by-side", "side_ratio": 0.5}
        for group, windows in ((stacked, [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "b", row=2),
                                          titled(3, "kate", 2, "c"), titled(4, "foot", 2, "d", row=2)]),
                               (stacked, [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "b", row=2),
                                          titled(3, "foot", 1, "c", row=3)]),
                               (side, [titled(1, "kate", 1, "a"), titled(2, "foot", 2, "b"),
                                       titled(3, "foot", 3, "c")])):
            with self.subTest(layout=group.get("layout"), windows=len(windows)), \
                    tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "session.json"
                self.assertEqual(restore.save(path, {"id": 1}, windows, "now", registered=[group]), len(windows))
                saved = json.loads(path.read_text())
                self.assertEqual((saved["groups"], [e for e in saved["windows"] if "group" in e]), ([], []))

    def test_a_stack_of_the_same_apps_beside_a_group_is_saved_as_no_group(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 1, "foot": 2}}}
        windows = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "build", row=2),
                   titled(3, "kate", 2, "b"), titled(4, "foot", 2, "logs", row=2)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, {"id": 1}, windows, "now", registered=[group])
            saved = json.loads(path.read_text())
        self.assertEqual([g["id"] for g in saved["groups"]], ["g"])
        self.assertEqual([(e["label"], e.get("group")) for e in saved["windows"]],
                         [("a", "g"), ("build", "g"), ("b", None), ("logs", None)])

    def test_a_closed_group_member_is_saved_from_its_own_record_not_another_window_of_its_app(self):
        # foot's Group window was closed; the last save holds it and another foot window, not in the Group.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 1, "foot": 2}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text(json.dumps({"version": 1, "session": "now", "groups": [group], "windows": [
                {"app_id": "foot", "label": "logs", "column": 1, "window_id": 3},
                {"app_id": "kate", "label": "a", "column": 2, "window_id": 1, "group": "g"},
                {"app_id": "foot", "label": "build", "column": 2, "window_id": 2, "group": "g"}]}))
            restore.save(path, {"id": 1}, [titled(1, "kate", 1, "a"), titled(5, "term", 2, "one")], "now",
                         registered=[group])
            saved = json.loads(path.read_text())
        self.assertEqual([(e["app_id"], e["label"], e["column"], e.get("group")) for e in saved["windows"]],
                         [("kate", "a", 1, "g"), ("foot", "build", 1, "g"), ("term", "one", 2, None)])

    def test_a_stack_beside_a_group_with_a_closed_member_keeps_its_own_order(self):
        # The Group's foot is closed and saved from its record; another stack has foot over Kate. Only the Group's
        # column is put in its members' order, so the other stack is not saved upside down.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 1, "foot": 2}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text(json.dumps({"version": 1, "session": "now", "groups": [group], "windows": [
                {"app_id": "kate", "label": "a", "column": 1, "window_id": 1, "group": "g"},
                {"app_id": "foot", "label": "build", "column": 1, "window_id": 2, "group": "g"}]}))
            restore.save(path, {"id": 1}, [titled(1, "kate", 1, "a"), titled(6, "foot", 2, "top"),
                                           titled(7, "kate", 2, "bottom", row=2)], "now", registered=[group])
            saved = json.loads(path.read_text())
        self.assertEqual([(e["label"], e["column"], e.get("group")) for e in saved["windows"]],
                         [("a", 1, "g"), ("build", 1, "g"), ("top", 2, None), ("bottom", 2, None)])

    def test_an_automatic_save_of_two_windows_of_one_app_is_written(self):
        with tempfile.TemporaryDirectory() as directory:
            stack, patches = RecoveryTest.saving(self, directory, [window(1, "one", 1), window(2, "one", 2)])
            with stack:
                for item in patches:
                    stack.enter_context(item)
                path = Path(directory) / "flow/session.json"
                restore.automatic("auto-ready", path)
                answer = restore.automatic("auto-save", path, wait=False, pause=False)
                self.assertNotIn("error", answer)
                self.assertTrue(answer["written"], answer)
                self.assertEqual([e["app_id"] for e in json.loads(path.read_text())["windows"]], ["one", "one"])
                self.assertIn("Save documents in each app before restarting: Flow reopens the windows, and what is in "
                              "them comes back only where the app reopens it itself.", answer["message"])

    def test_an_app_is_started_once_and_again_only_for_windows_still_missing(self):
        # Kate reopens both its windows from one start, the second a second later; foot opens one per start.
        saved = {"version": 1, "windows": [
            {"app_id": "kate", "label": "a — Kate", "column": 1}, {"app_id": "kate", "label": "b — Kate", "column": 2},
            {"app_id": "foot", "label": "build", "column": 3}, {"app_id": "foot", "label": "logs", "column": 4}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a — Kate", 1), ("b — Kate", 3)]],
                                     "foot": [[("build", 1)], [("logs", 1)]]})
        bind = Mock(return_value=[])
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            session="now", bind=bind)
        self.assertEqual((report, count), ([], 4))
        self.assertEqual(apps.launched, ["kate", "foot", "foot"])
        bind.assert_not_called()  # no Group or pin to bind: Flow's state files are left alone

    def test_an_app_that_opens_no_second_window_is_named_and_started_no_more(self):
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a", "column": 1},
                                           {"app_id": "kate", "label": "b", "column": 2},
                                           {"app_id": "kate", "label": "c", "column": 3}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a", 1)], [], []]})  # a second start only raises its window
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait)
        self.assertEqual(count, 1)
        self.assertEqual(apps.launched, ["kate", "kate"])
        self.assertEqual(report, ["kate (b): window unavailable, on another workspace, or ambiguous",
                                  "kate (c): window unavailable, on another workspace, or ambiguous"])

    def test_a_window_recovery_did_not_expect_is_named_and_left_where_it_is(self):
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a", "column": 1}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a", 1), ("old", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait)
        self.assertEqual(count, 1)
        self.assertEqual(report, ["kate: a window that was not saved opened (old); it stays where it is"])

    def test_windows_come_back_to_their_records_by_title_and_their_group_is_rebuilt_and_bound(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "a — Kate", "column": 1, "group": "g", "window_id": 1},
            {"app_id": "foot", "label": "build", "column": 1, "group": "g", "window_id": 2, "focused": True},
            {"app_id": "kate", "label": "b — Kate", "column": 2, "window_id": 3},
            {"app_id": "foot", "label": "logs", "column": 3, "window_id": 4}]}
        ws, windows = {"id": 1}, []
        # Each app opens the window that was not in the Group first.
        apps = OpeningApps(windows, {"kate": [[("b — Kate", 1), ("a — Kate", 1)]],
                                     "foot": [[("logs", 1)], [("build", 1)]]})
        bind = Mock(return_value=[])
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                            lambda: (ws, windows), Mock(side_effect=NiriActions(ws, windows)),
                                            wait=apps.wait, session="now", registered=[group], bind=bind)
        self.assertEqual((report, count), ([], 4))
        by_title = {w["title"]: w for w in windows}
        bind.assert_called_once()
        self.assertEqual(bind.call_args.args[:2], ({"g": {"kate": by_title["a — Kate"]["id"], "foot": by_title["build"]["id"]}}, {}))
        self.assertEqual({t: w["layout"]["pos_in_scrolling_layout"] for t, w in by_title.items()},
                         {"a — Kate": [1, 1], "build": [1, 2], "b — Kate": [2, 1], "logs": [3, 1]})
        self.assertEqual(ws["active_window_id"], by_title["build"]["id"])

    def test_a_window_the_user_opened_with_a_default_title_is_not_taken_for_a_record_of_that_title(self):
        # Fresh windows get the same title, as the guest recorded: every Kate "Welcome — Kate", every foot
        # "floe@floe-test: ~". At the new login the user's terminal is open already with that title. It could be
        # either saved terminal, the Group's among them: Flow starts foot for both, names the user's and leaves it.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "Welcome — Kate", "column": 1, "group": "g", "window_id": 1},
            {"app_id": "foot", "label": "floe@floe-test: ~", "column": 1, "group": "g", "window_id": 2},
            {"app_id": "kate", "label": "Welcome — Kate", "column": 2, "window_id": 3},
            {"app_id": "foot", "label": "floe@floe-test: ~", "column": 3, "window_id": 4}]}
        for workspace_id in (1, 2):
            with self.subTest(workspace_id=workspace_id):
                users = titled(50, "foot", 1, "floe@floe-test: ~")
                users["workspace_id"] = workspace_id
                ws, windows = {"id": 1}, [users]
                apps = OpeningApps(windows, {"kate": [[("Welcome — Kate", 1)], [("Welcome — Kate", 1)]],
                                             "foot": [[("floe@floe-test: ~", 1)], [("floe@floe-test: ~", 1)]]})
                bind, actions = Mock(return_value=[]), Mock(side_effect=NiriActions(ws, windows))
                with tempfile.TemporaryDirectory() as directory:
                    report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"),
                                                    apps.launch, lambda: (ws, windows), actions, wait=apps.wait,
                                                    session="now", registered=[group], bind=bind)
                self.assertEqual(apps.launched, ["kate", "foot", "kate", "foot"])
                self.assertEqual((report, count), (["foot: an open window has a saved window's title "
                                                    "(floe@floe-test: ~) but Flow cannot tell which saved window it "
                                                    "is; it stays where it is"], 4))
                self.assertEqual(bind.call_args.args[:2], ({"g": {"kate": 101, "foot": 102}}, {}))
                self.assertFalse([c for c in actions.call_args_list if "50" in map(str, c.args)])
                self.assertEqual(users["workspace_id"], workspace_id)

    def test_a_window_the_user_opened_with_a_groups_or_a_pins_own_title_is_not_taken_for_it(self):
        # Even a title no other record shares does not tell which window the user meant to be the Group's member
        # or the pin's: of an app with several records, the app is started for that record and the user's window
        # is named. A plain record with that title would take it.
        for mark, title in (({"group": "g"}, "nvim notes.md"), ({"pin": "p"}, "nvim notes.md"), ({}, "nvim notes.md")):
            with self.subTest(mark=mark):
                group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
                saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
                    {"app_id": "kate", "label": "notes.md — Kate", "column": 1, "group": "g"},
                    {"app_id": "foot", "label": title, "column": 1 if "group" in mark else 2, **mark},
                    {"app_id": "foot", "label": "htop", "column": 3}]}
                ws, windows = {"id": 1}, [titled(50, "foot", 1, title)]
                apps = OpeningApps(windows, {"kate": [[("notes.md — Kate", 1)]],
                                             "foot": [[("foot", 1)], [("htop", 1)]]})
                with tempfile.TemporaryDirectory() as directory:
                    report, _ = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                                lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                                session="now", registered=[group], bind=Mock(return_value=[]))
                self.assertEqual(apps.launched, ["kate", "foot", "foot"] if mark else ["kate", "foot"])
                self.assertEqual(any("cannot tell which saved window" in line for line in report), bool(mark))

    def test_a_window_the_user_opens_while_recovery_waits_for_another_app_is_theirs(self):
        # The user presses the terminal shortcut while Kate starts: foot has not been started yet, so that window
        # is the user's, and the Group's terminal is started for its record.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "notes.md — Kate", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "nvim notes.md", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "htop", "column": 2}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("notes.md — Kate", 1)]], "foot": [[("htop", 1)],
                                                                                 [("nvim notes.md", 1)]]})
        users = titled(77, "foot", 9, "me@host: ~")
        wait = apps.wait

        def user_opens_a_terminal(seconds):
            wait(seconds)
            if apps.polls == 1:
                windows.append(users)
        bind, actions = Mock(return_value=[]), Mock(side_effect=NiriActions(ws, windows))
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                            lambda: (ws, windows), actions, wait=user_opens_a_terminal,
                                            session="now", registered=[group], bind=bind)
        self.assertEqual(apps.launched, ["kate", "foot", "foot"])
        self.assertEqual((report, count), ([], 3))
        foot = next(w["id"] for w in windows if w["title"] == "nvim notes.md")
        self.assertEqual(bind.call_args.args[0], {"g": {"kate": 100, "foot": foot}})
        self.assertFalse([c for c in actions.call_args_list if "77" in map(str, c.args)])
        self.assertNotIn(77, bind.call_args.args[2])

    def test_an_app_slow_to_open_its_first_window_is_waited_for_before_it_is_started_again(self):
        # Kate's first window comes after 5 s (10 polls): up to 15 s are given to it, so Kate is started a second
        # time only after it, for the second saved window, not given up on.
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a — Kate", "column": 1},
                                           {"app_id": "kate", "label": "b — Kate", "column": 2}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a — Kate", 10)], [("b — Kate", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            session="now")
        self.assertEqual(apps.launched, ["kate", "kate"])
        self.assertEqual((report, count), ([], 2))

    def test_an_app_already_running_is_started_again_as_soon_as_its_new_window_opens(self):
        # The user's terminal is open, so foot runs: a start of it opens one window and nothing else is waited
        # for, 1 poll for each start and the settle before pairing, not a settle after the first start.
        saved = {"version": 1, "windows": [{"app_id": "foot", "label": "build", "column": 1},
                                           {"app_id": "foot", "label": "logs", "column": 2}]}
        ws, windows = {"id": 1}, [titled(1, "foot", 1, "me@host: ~")]
        apps = OpeningApps(windows, {"foot": [[("build", 1)], [("logs", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "foot"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            session="now")
        self.assertEqual((apps.launched, report, count), (["foot", "foot"], [], 2))
        self.assertEqual(apps.polls, 2 + restore.SETTLE_POLLS)

    def test_an_app_whose_first_window_comes_late_still_settles_before_it_is_started_again(self):
        # Kate's first window comes after 14 s and its own second one 1.5 s later, from the same launch: 15 s are
        # for the first window only, the settle after it is waited in full, so Kate is not started twice.
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a — Kate", "column": 1},
                                           {"app_id": "kate", "label": "b — Kate", "column": 2}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a — Kate", 28), ("b — Kate", 31)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            session="now")
        self.assertEqual((apps.launched, report, count), (["kate"], [], 2))

    def test_an_app_that_opens_no_window_is_given_up_on_after_15_s(self):
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a — Kate", "column": 1},
                                           {"app_id": "kate", "label": "b — Kate", "column": 2}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[]]})
        with tempfile.TemporaryDirectory() as directory:
            restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch, lambda: (ws, windows),
                            NiriActions(ws, windows), wait=apps.wait, session="now")
        self.assertEqual((apps.launched, apps.polls), (["kate"], 30 + restore.SETTLE_POLLS))

    def test_a_stack_of_five_windows_of_one_app_comes_back(self):
        saved = {"version": 1, "windows": [{"app_id": "foot", "label": f"t{i}", "column": 1} for i in range(5)]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"foot": [[(f"t{i}", 1)] for i in range(5)]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "foot"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait)
        self.assertEqual((report, count), ([], 5))
        self.assertEqual(sorted(tuple(w["layout"]["pos_in_scrolling_layout"]) for w in windows),
                         [(1, row) for row in range(1, 6)])

    def test_an_order_pinned_spaces_keep_stays_a_failure_when_every_window_is_back(self):
        # Kate reopens both its windows from one launch, beside a pinned Mail: recovery does not reorder past a
        # pin, so they sit together. Every saved window is back, but not in its saved order: automatic recovery
        # confirms that order, so the line pauses saving rather than let the next save replace it.
        saved = {"version": 1, "session": "earlier", "windows": [
            {"app_id": "mail", "label": "Inbox", "column": 1, "pin": "p"},
            {"app_id": "kate", "label": "a — Kate", "column": 2}, {"app_id": "foot", "label": "~", "column": 3},
            {"app_id": "kate", "label": "b — Kate", "column": 4}]}
        pins = [{"id": "p", "app_id": "mail", "label": "Mail", "session": "earlier", "window_id": 9}]
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"mail": [[("Inbox", 1)]], "kate": [[("a — Kate", 1), ("b — Kate", 1)]],
                                     "foot": [[("~", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "mail", "kate", "foot"),
                                            apps.launch, lambda: (ws, windows), NiriActions(ws, windows),
                                            wait=apps.wait, pinned={"mail"}, pinned_groups=pins, session="now",
                                            bind=Mock(return_value=[]))
        self.assertEqual((report, count), (["Pinned spaces keep their positions; session order needs manual "
                                            "recovery"], 4))
        self.assertNotIsInstance(report[0], restore.Notice)

    def test_a_users_window_takes_its_own_title_though_a_window_recovery_opened_has_it_too(self):
        # The user's terminal "x" is the one window of theirs with that title: it takes the record "x". The window
        # foot opens for "y" comes up titled "x" as well; it is recovery's own, so it does not make the user's a guess.
        saved = {"version": 1, "session": "earlier", "windows": [{"app_id": "foot", "label": "x", "column": 1},
                                                                 {"app_id": "foot", "label": "y", "column": 2}]}
        ws, windows = {"id": 1}, [titled(1, "foot", 1, "x")]
        apps = OpeningApps(windows, {"foot": [[("x", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "foot"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            session="now")
        self.assertEqual((apps.launched, report, count), (["foot"], [], 2))
        self.assertEqual(windows[0]["layout"]["pos_in_scrolling_layout"], [1, 1])

    def test_a_layer_an_app_opens_with_its_window_is_not_one_of_its_saved_windows(self):
        # Kate opens a dialog as a Layer beside its window; saves never keep Layers, so it is no saved window and
        # Kate is started again for the second.
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a — Kate", "column": 1},
                                           {"app_id": "kate", "label": "b — Kate", "column": 2}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a — Kate", 1), ("Restore session? — Kate", 1)],
                                              [("b — Kate", 1)]]})
        wait = apps.wait

        def dialog_floats(seconds):
            wait(seconds)
            for window in windows:
                if window["title"].startswith("Restore"):
                    window["is_floating"] = True
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=dialog_floats,
                                            session="now")
        self.assertEqual(apps.launched, ["kate", "kate"])
        self.assertEqual((report, count), ([], 2))

    def test_a_window_the_user_opened_is_not_taken_for_one_of_several_records_of_its_app(self):
        # At the new login a terminal is open already, its title in no record. Which of the two saved terminals it
        # would be is a guess: both are opened again (as fresh shells, their titles in no record either, so they are
        # taken in the order they open), and the user's stays theirs, in the Group or not.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "a — Kate", "column": 1, "group": "g", "window_id": 1},
            {"app_id": "foot", "label": "nvim notes.md", "column": 1, "group": "g", "window_id": 2},
            {"app_id": "foot", "label": "htop", "column": 2, "window_id": 3}]}
        for workspace_id in (1, 2):
            with self.subTest(workspace_id=workspace_id):
                users = titled(5, "foot", 1, "user@host:~")
                users["workspace_id"] = workspace_id
                ws, windows = {"id": 1}, [users]
                apps = OpeningApps(windows, {"kate": [[("a — Kate", 1)]],
                                             "foot": [[("~ first", 1)], [("~ second", 1)]]})
                bind = Mock(return_value=[])
                with tempfile.TemporaryDirectory() as directory:
                    report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"),
                                                    apps.launch, lambda: (ws, windows),
                                                    Mock(side_effect=NiriActions(ws, windows)), wait=apps.wait,
                                                    session="now", registered=[group], bind=bind)
                self.assertEqual((report, count), ([], 3))
                self.assertEqual(apps.launched, ["kate", "foot", "foot"])
                by_title = {w["title"]: w for w in windows}
                bind.assert_called_once()
                self.assertEqual(bind.call_args.args[:2], ({"g": {"kate": by_title["a — Kate"]["id"],
                                                    "foot": by_title["~ first"]["id"]}}, {}))
                column = users["layout"]["pos_in_scrolling_layout"][0]
                self.assertEqual([w["id"] for w in windows if w["workspace_id"] == workspace_id
                                  and w["layout"]["pos_in_scrolling_layout"][0] == column], [5])

    def test_a_window_an_app_reopens_late_takes_its_record_and_the_one_started_for_it_is_named(self):
        # Kate reopens its own second window 4 s after the first: after the settle it is started again, and that
        # window opens first. The late one still takes its record by title; the other is named, not guessed.
        saved = {"version": 1, "session": "earlier", "windows": [
            {"app_id": "kate", "label": "a — Kate", "column": 1, "window_id": 1},
            {"app_id": "kate", "label": "b — Kate", "column": 2, "window_id": 2}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a — Kate", 1), ("b — Kate", 8)], [("Welcome — Kate", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), Mock(side_effect=NiriActions(ws, windows)),
                                            wait=apps.wait, session="now")
        self.assertEqual(apps.launched, ["kate", "kate"])
        self.assertEqual((report, count), (["kate: a window that was not saved opened (Welcome — Kate); it stays "
                                            "where it is"], 2))
        by_title = {w["title"]: w["layout"]["pos_in_scrolling_layout"] for w in windows}
        self.assertEqual((by_title["a — Kate"], by_title["b — Kate"]), ([1, 1], [2, 1]))

    def test_a_side_by_side_group_beside_another_window_of_its_app_is_known_by_its_binding(self):
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side", "side_ratio": 0.6}
        saved = {"version": 1, "groups": [group], "windows": [
            {"app_id": "one", "label": "a", "column": 1, "group": "g"},
            {"app_id": "two", "label": "b", "column": 2, "group": "g", "focused": True},
            {"app_id": "one", "label": "c", "column": 3}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"one": [[("a", 1)], [("c", 1)]], "two": [[("b", 1)]]})
        bind = Mock(side_effect=lambda found, *_: group.update(bound={"session": "now", "windows": found["g"]}))
        actions = Mock(side_effect=NiriActions(ws, windows))
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "one", "two"), apps.launch,
                                            lambda: (ws, windows), actions, wait=apps.wait, session="now",
                                            registered=[group], bind=bind)
        self.assertEqual((report, count), ([], 3))
        actions.assert_any_call("action", "set-window-width", "--id", next(w["id"] for w in windows if w["title"] == "a"),
                                "60%")
        self.assertIs(restore.spaces.SESSION, None)

    def test_more_windows_of_an_app_open_before_recovery_than_saved_are_not_guessed_between(self):
        saved = {"version": 1, "windows": [{"app_id": "foot", "label": "build", "column": 1}]}
        ws = {"id": 1}
        windows = [titled(1, "foot", 2, "one"), titled(2, "foot", 1, "two")]
        actions = Mock()
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), actions)
        # Neither is taken: Flow would start foot for the record, but it has no desktop entry here.
        self.assertEqual((report, count), (["foot: no matching installed application"], 0))
        actions.assert_not_called()
        windows[1]["title"] = "build"  # the title tells: that one
        report, count = restore.restore(saved, ws, windows, [], Mock(), lambda: (ws, windows), Mock())
        self.assertEqual((report, count), ([], 1))

    def test_an_app_pin_is_bound_to_the_window_its_record_names(self):
        saved = {"version": 1, "windows": [{"app_id": "term", "label": "one", "column": 1},
                                           {"app_id": "term", "label": "two", "column": 2, "pin": "p"}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"term": [[("two", 1)], [("one", 1)]]})
        bind = Mock(return_value=[])
        with tempfile.TemporaryDirectory() as directory:
            restore.restore(saved, ws, windows, self.apps(directory, "term"), apps.launch, lambda: (ws, windows),
                            NiriActions(ws, windows), wait=apps.wait, session="now", bind=bind)
        bind.assert_called_once()
        self.assertEqual(bind.call_args.args[:2], ({}, {"p": next(w["id"] for w in windows if w["title"] == "two")}))

    def test_flow_recovery_restore_binds_the_windows_it_found_in_the_state_files(self):
        # Saved in an earlier Niri session: a pinned terminal first, the Group Notes (Kate and foot), and a second
        # window each of Kate, foot and the terminal. Restored in a new one, every window opens in saved order and
        # the Group and the pin are bound to their own windows, not to the others of their apps.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "earlier", "windows": {"kate": 2, "foot": 3}}}
        pin = {"id": "p", "app_id": "term", "label": "Term", "session": "earlier", "window_id": 1}
        earlier = [titled(1, "term", 1, "two"), titled(2, "kate", 2, "a"), titled(3, "foot", 2, "build", row=2),
                   titled(4, "kate", 3, "b"), titled(5, "foot", 4, "logs"), titled(6, "term", 5, "one")]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            restore.save(state / "session.json", {"id": 1}, earlier, "earlier", pins=[pin], registered=[group])
            ws, windows = {"id": 1, "idx": 1}, []
            apps = OpeningApps(windows, {"term": [[("two", 1)], [("one", 1)]], "kate": [[("a", 1)], [("b", 1)]],
                                         "foot": [[("build", 1)], [("logs", 1)]]})
            with patch.dict("os.environ", {"XDG_STATE_HOME": directory}), \
                    patch.object(sys, "argv", ["flow-recovery", "restore"]), \
                    patch.object(restore.spaces, "snapshot", side_effect=lambda: (ws, windows)), \
                    patch.object(restore.spaces, "command", side_effect=NiriActions(ws, windows)), \
                    patch.object(restore.spaces, "desktop_file", side_effect=lambda app, _: Path(f"/apps/{app}.desktop")), \
                    patch.object(restore.spaces, "session_id", return_value="now"), \
                    patch.object(restore, "focused_display", return_value=(None, set())), \
                    patch.object(restore.subprocess, "run", side_effect=lambda argv, **_: apps.launch(Path(argv[-1]))), \
                    patch.object(restore.time, "sleep", side_effect=apps.wait), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                restore.main()
            answer = json.loads(out.getvalue())
            self.assertIs(restore.spaces.SESSION, None)
            by_title = {w["title"]: w for w in windows}
            self.assertEqual(answer["message"], "Restored 6 windows.")
            self.assertEqual(apps.launched, ["term", "kate", "foot", "kate", "foot", "term"])
            self.assertEqual({t: w["layout"]["pos_in_scrolling_layout"] for t, w in by_title.items()},
                             {"two": [1, 1], "a": [2, 1], "build": [2, 2], "b": [3, 1], "logs": [4, 1], "one": [5, 1]})
            bound = json.loads((state / "groups.json").read_text())["groups"][0]["bound"]
            self.assertEqual(bound, {"session": "now", "windows": {"kate": by_title["a"]["id"],
                                                                   "foot": by_title["build"]["id"]}})
            pins = json.loads((state / "spaces.json").read_text())["pins"]
            self.assertEqual((pins[0]["session"], pins[0]["window_id"]), ("now", by_title["two"]["id"]))


    def main_restore(self, directory, ws, windows, apps, *args):
        """``flow-recovery restore`` in ``directory``'s state folder, Niri and the apps faked; its answer. ``args``:
        restore's own, such as auto-start's ``--at-login``."""
        with patch.dict("os.environ", {"XDG_STATE_HOME": directory}), \
                patch.object(sys, "argv", ["flow-recovery", "restore", *args]), \
                patch.object(restore.spaces, "snapshot", side_effect=lambda: (ws, windows)), \
                patch.object(restore.spaces, "command", side_effect=NiriActions(ws, windows)), \
                patch.object(restore.spaces, "desktop_file", side_effect=lambda app, _: Path(f"/apps/{app}.desktop")), \
                patch.object(restore.spaces, "session_id", return_value="now"), \
                patch.object(restore, "focused_display", return_value=(None, set())), \
                patch.object(restore.subprocess, "run", side_effect=lambda argv, **_: apps.launch(Path(argv[-1]))), \
                patch.object(restore.time, "sleep", side_effect=apps.wait), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            restore.main()
        return json.loads(out.getvalue())

    def test_a_stack_holding_an_app_of_a_pinned_group_comes_back_beside_it(self):
        # Notes (Kate + foot) is pinned; another stack holds a second foot. That stack's records name no Group and
        # no pin, so the pin is not its business: it is stacked again, as is the Group.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        pin = {"id": "gp", "app_id": "kate", "group_id": "g", "members": ["kate", "foot"], "label": "Notes",
               "session": "earlier", "window_id": 2, "window_ids": [2, 3], "last_focused_app": "kate"}
        for other in ("foot", "term"):
            with self.subTest(other=other):
                saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
                    {"app_id": "kate", "label": "k", "column": 1, "group": "g"},
                    {"app_id": "foot", "label": "f", "column": 1, "group": "g"},
                    {"app_id": "foot", "label": "a", "column": 2}, {"app_id": other, "label": "b", "column": 2}]}
                ws, windows = {"id": 1}, []
                apps = OpeningApps(windows, {"kate": [[("k", 1)]], "foot": [[("f", 1)], [("a", 1)], [("b", 1)]],
                                             "term": [[("b", 1)]]})
                with tempfile.TemporaryDirectory() as directory:
                    report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot", "term"),
                                                    apps.launch, lambda: (ws, windows), NiriActions(ws, windows),
                                                    wait=apps.wait, pinned={"kate", "foot"}, session="now",
                                                    pinned_groups=[pin], registered=[group],
                                                    bind=Mock(return_value=[]))
                self.assertEqual((report, count), ([], 4))
                self.assertEqual(sorted((tuple(w["layout"]["pos_in_scrolling_layout"]), w["title"]) for w in windows),
                                 [((1, 1), "k"), ((1, 2), "f"), ((2, 1), "a"), ((2, 2), "b")])

    def test_a_pinned_group_beside_an_app_pin_on_another_window_of_its_app_comes_back(self):
        # Notes (Kate + foot) is pinned, and so is a second terminal, in a column of its own. The terminal's pin
        # does not claim the Group's foot, so the Group is the pinned Group's.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        pins = [{"id": "gp", "app_id": "kate", "group_id": "g", "members": ["kate", "foot"], "label": "Notes",
                 "session": "earlier", "window_id": 2, "window_ids": [2, 3], "last_focused_app": "kate"},
                {"id": "tp", "app_id": "foot", "label": "Term", "session": "earlier", "window_id": 4}]
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "k", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "f", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "t", "column": 2, "pin": "tp"}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("k", 1)]], "foot": [[("f", 1)], [("t", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            pinned={"kate", "foot"}, session="now", pinned_groups=pins,
                                            registered=[group], bind=Mock(return_value=[]))
        self.assertEqual((report, count), ([], 3))
        self.assertEqual(sorted((tuple(w["layout"]["pos_in_scrolling_layout"]), w["title"]) for w in windows),
                         [((1, 1), "k"), ((1, 2), "f"), ((2, 1), "t")])

    def test_a_stack_of_a_side_by_side_groups_apps_is_saved_as_no_group(self):
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side", "side_ratio": 0.5,
                 "bound": {"session": "now", "windows": {"one": 1, "two": 2}}}
        windows = [titled(1, "one", 1, "a"), titled(2, "two", 2, "b"), titled(3, "one", 3, "c"),
                   titled(4, "two", 3, "d", row=2)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            self.assertEqual(restore.save(path, {"id": 1}, windows, "now", registered=[group]), 4)
            saved = json.loads(path.read_text())
        self.assertEqual([(e["label"], e.get("group")) for e in saved["windows"]],
                         [("a", "g"), ("b", "g"), ("c", None), ("d", None)])

    def test_a_session_saved_without_an_unknown_side_by_side_group_is_reopened_at_the_next_login(self):
        # Work (Kate beside foot) is not bound at this login and foot has two windows, so the save leaves the Group
        # out. The next login reopens that file in full: a side-by-side Group it does not name is no part of it.
        group = {"id": "g", "label": "Work", "members": ["kate", "foot"], "layout": "side-by-side",
                 "side_ratio": 0.6, "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        for live in ([titled(10, "kate", 1, "a"), titled(11, "foot", 2, "~"), titled(12, "foot", 3, "~")],
                     [titled(10, "foot", 1, "~"), titled(11, "foot", 2, "~")]):
            with self.subTest(windows=len(live)), tempfile.TemporaryDirectory() as directory:
                state = Path(directory) / "flow"
                state.mkdir()
                restore.group_store.write(state / "groups.json", [group])
                (state / "groups.initialized").touch()
                restore.pin_store.write(state / "spaces.json", [], {})
                self.assertEqual(restore.save(state / "session.json", {"id": 1}, live, "between",
                                              registered=[group]), len(live))
                ws, windows = {"id": 1, "idx": 1}, []
                apps = OpeningApps(windows, {"kate": [[("a", 1)]], "foot": [[("~", 1)], [("~", 1)]]})
                answer = self.main_restore(directory, ws, windows, apps)
                self.assertEqual((answer["message"], answer["complete"]), (f"Restored {len(live)} windows.", True))
                self.assertEqual(len(apps.launched), len(live))

    def test_at_a_login_the_controllers_binding_to_the_users_windows_does_not_hold_the_pin_or_the_group(self):
        # Saved in an earlier Niri session. At the new login the user's own windows opened first, and the
        # controller's refresh bound the pin, or the side-by-side Group, to them in this session, as it binds
        # whatever it recognises. The saved records win: the reopened windows are bound, and recovery is complete.
        pin = {"id": "p", "app_id": "foot", "label": "Term", "session": "earlier", "window_id": 1}
        group = {"id": "g", "label": "Work", "members": ["kate", "foot"], "layout": "side-by-side",
                 "side_ratio": 0.6, "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        for what in ("pin", "group"):
            with self.subTest(what=what), tempfile.TemporaryDirectory() as directory:
                state = Path(directory) / "flow"
                state.mkdir()
                (state / "groups.initialized").touch()
                if what == "pin":
                    restore.group_store.write(state / "groups.json", [])
                    restore.pin_store.write(state / "spaces.json", [pin], {})
                    restore.save(state / "session.json", {"id": 1},
                                 [titled(1, "foot", 1, "~"), titled(2, "foot", 2, "~"), titled(3, "kate", 3, "k")],
                                 "earlier", pins=[pin], registered=[])
                    restore.pin_store.write(state / "spaces.json", [dict(pin, session="now", window_id=50)], {})
                    windows = [titled(50, "foot", 1, "~")]
                    apps = OpeningApps(windows, {"foot": [[("~", 1)], [("~", 1)]], "kate": [[("k", 1)]]})
                else:
                    restore.group_store.write(state / "groups.json", [group])
                    restore.pin_store.write(state / "spaces.json", [], {})
                    restore.save(state / "session.json", {"id": 1},
                                 [titled(1, "kate", 1, "k"), titled(2, "foot", 2, "~"), titled(3, "kate", 3, "k"),
                                  titled(4, "foot", 4, "~")], "earlier", registered=[group])
                    restore.group_store.write(state / "groups.json", [
                        dict(group, bound={"session": "now", "windows": {"kate": 50, "foot": 51}})])
                    windows = [titled(50, "kate", 1, "k"), titled(51, "foot", 2, "~")]
                    apps = OpeningApps(windows, {"kate": [[("k", 1)], [("k", 1)]], "foot": [[("~", 1)], [("~", 1)]]})
                answer = self.main_restore(directory, {"id": 1, "idx": 1}, windows, apps, restore.AT_LOGIN)
                self.assertIs(answer["complete"], True, answer)
                if what == "pin":
                    self.assertNotEqual(restore.pin_store.read(state / "spaces.json")[0][0]["window_id"], 50)
                else:
                    self.assertFalse({50, 51} & set(restore.group_store.load(state)[0]["bound"]["windows"].values()))

    def test_restore_session_by_hand_leaves_a_group_the_user_rebuilt_in_this_niri_session_on_their_windows(self):
        # An hour into a new login the user rebuilt Notes (Kate over foot) and Flow bound it now; then they press
        # Restore session, whose file is from an earlier Niri session. Unlike at a login, that binding is theirs:
        # Notes keeps both their windows, never half of them and half a reopened copy, and the answer says so.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            (state / "groups.initialized").touch()
            restore.group_store.write(state / "groups.json", [group])
            restore.pin_store.write(state / "spaces.json", [], {})
            restore.save(state / "session.json", {"id": 1},
                         [titled(1, "kate", 1, "notes.md — Kate"), titled(2, "foot", 1, "me: ~/proj", row=2),
                          titled(3, "kate", 2, "todo.md — Kate")], "earlier", registered=[group])
            mine = {"session": "now", "windows": {"kate": 50, "foot": 51}}
            restore.group_store.write(state / "groups.json", [dict(group, bound=mine)])
            windows = [titled(50, "kate", 1, "draft.md — Kate"), titled(51, "foot", 1, "me: ~", row=2)]
            apps = OpeningApps(windows, {"kate": [[("Welcome — Kate", 1)], [("Welcome — Kate", 1)]],
                                         "foot": [[("me: ~", 1)]]})
            answer = self.main_restore(directory, {"id": 1, "idx": 1}, windows, apps)
            self.assertEqual(restore.group_store.load(state)[0]["bound"], mine)
            self.assertIn("Group Notes: stays with its open windows; the reopened ones are not bound to it",
                          answer["notices"])

    def test_recoverys_windows_sharing_a_default_title_take_records_in_order(self):
        # Work (Kate beside foot, or Kate over foot) and a second terminal. Both reopened terminals come up with the
        # default title, which the second terminal's record also has: the title tells neither apart, so the first
        # to open takes the Group's record, as order says, and the Group's apps stay next to each other.
        for layout in ("side-by-side", "stacked"):
            with self.subTest(layout=layout), tempfile.TemporaryDirectory() as directory:
                group = {"id": "g", "label": "Work", "members": ["kate", "foot"], "layout": layout}
                if layout == "side-by-side":
                    group["side_ratio"] = 0.6
                column = 2 if layout == "side-by-side" else 1
                saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
                    {"app_id": "kate", "label": "Welcome — Kate", "column": 1, "group": "g"},
                    {"app_id": "foot", "label": "me@host: ~/proj", "column": column, "group": "g", "focused": True},
                    {"app_id": "foot", "label": "me@host: ~", "column": column + 1}]}
                ws, windows = {"id": 1}, []
                apps = OpeningApps(windows, {"kate": [[("Welcome — Kate", 1)]],
                                             "foot": [[("me@host: ~", 1)], [("me@host: ~", 1)]]})
                def bind(groups, pins, ours):  # as main's: the Group bound in this Niri session
                    group["bound"] = {"session": "now", "windows": dict(groups.get("g", {}))}
                    return []
                report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                                lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                                session="now", registered=[group], bind=bind)
                feet = sorted(w["id"] for w in windows if w["app_id"] == "foot")
                self.assertEqual((report, count), ([], 3))
                self.assertEqual(group["bound"]["windows"]["foot"], feet[0])

    def test_windows_take_records_in_the_order_they_opened_whatever_order_niri_lists_them_in(self):
        saved = [{"app_id": "foot", "label": "~"}, {"app_id": "foot", "label": "~"}]
        pairs, left = restore.pair_windows(saved, [titled(20, "foot", 1, "~"), titled(10, "foot", 2, "~")])
        self.assertEqual(([w["id"] for _, w in pairs], left), ([10, 20], []))

    def test_at_a_new_login_a_pinned_group_that_is_not_open_does_not_stop_saving(self):
        # Notes is pinned and was not bound at this login (recovery set the session aside); Kate has a second
        # window. Which Kate is Notes' would be a guess, so Notes is saved as no Group, and saving goes on.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        pin = {"id": "p", "group_id": "g", "members": ["kate", "foot"], "app_id": "kate", "label": "Notes",
               "session": "earlier", "window_ids": [1, 2], "window_id": 1}
        windows = [titled(10, "kate", 1, "Welcome — Kate"), titled(11, "foot", 1, "~", row=2),
                   titled(12, "kate", 2, "Welcome — Kate")]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            self.assertEqual(restore.save(path, {"id": 1}, windows, "now", pins=[pin], registered=[group]), 3)
            self.assertEqual(json.loads(path.read_text())["groups"], [])

    def test_a_pin_bound_again_by_recovery_is_not_taken_for_an_edit_by_its_later_checks(self):
        # Restore session in the Niri session that saved the file: the pinned terminal had closed, so its pin is
        # bound to the reopened one. Every later check compares the pins with that binding, not the one before.
        pin = {"id": "p", "app_id": "foot", "label": "Term", "session": "now", "window_id": 1}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            restore.save(state / "session.json", {"id": 1}, [titled(1, "foot", 1, "~"), titled(2, "kate", 2, "k"),
                                                            titled(3, "foot", 3, "logs")], "now", pins=[pin],
                         registered=[])
            ws, windows = {"id": 1, "idx": 1}, []
            apps = OpeningApps(windows, {"kate": [[("k", 1)]], "foot": [[("~", 1)], [("logs", 1)]]})
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertEqual((answer["message"], answer["complete"]), ("Restored 3 windows.", True))
            self.assertEqual(restore.pin_store.read(state / "spaces.json")[0][0]["window_id"],
                             next(w["id"] for w in windows if w["title"] == "~"))

    def test_a_users_window_named_in_the_result_does_not_pause_saving_after_recovery_at_login(self):
        # Every saved window came back; the user's own terminal, with the default title both saved ones had, is
        # named and left alone. That is no failure: automatic recovery is ready and the session is current.
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [])
            (state / "groups.initialized").touch()
            restore.save(state / "session.json", {"id": 1}, [titled(1, "foot", 1, "~"), titled(2, "foot", 2, "~")],
                         "earlier", registered=[])
            ws, windows = {"id": 1, "idx": 1}, [titled(50, "foot", 1, "~")]
            answer = self.main_restore(directory, ws, windows, OpeningApps(windows, {"foot": [[("~", 1)], [("~", 1)]]}))
            self.assertEqual(answer["message"], "Restored 2 windows. foot: an open window has a saved window's title "
                                                "(~) but Flow cannot tell which saved window it is; it stays where it is")
            self.assertIs(answer["complete"], True)
            path = state / "session.json"
            restore.mark_current(path)
            with patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                    patch.object(restore.spaces, "session_id", return_value="now"), \
                    patch.object(restore, "under_way_long_enough", return_value=False), \
                    patch.object(restore.subprocess, "run", return_value=subprocess.CompletedProcess(
                        [], 0, json.dumps(answer), "")) as run:
                # Nobody reads the restore's answer at a login: what it named goes to the shell.
                self.assertEqual(restore.automatic("auto-start", path),
                                 {"message": "Automatic session recovery is ready.", "notices": [
                                     "foot: an open window has a saved window's title (~) but Flow cannot tell which "
                                     "saved window it is; it stays where it is"]})
                self.assertEqual(restore.recovery_marker().read_text(), "ready")
                self.assertEqual(run.call_args.args[0][-2:], ["restore", restore.AT_LOGIN])  # a login's rules
            self.assertTrue(restore.current_mark(path).exists())

    def test_the_controller_binding_a_pin_while_recovery_opens_its_apps_second_window_does_not_stop_it(self):
        # A pinned terminal, a second terminal and a Kate, saved in an earlier Niri session. While recovery waits,
        # the resident controller binds the pin to foot's one window, as its refresh does; then foot's second
        # window opens. Recovery goes on, and binds the pin to the window its record names.
        pin = {"id": "p", "app_id": "foot", "label": "Term", "session": "earlier", "window_id": 1}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            restore.save(state / "session.json", {"id": 1}, [titled(1, "foot", 1, "~"), titled(2, "foot", 2, "~"),
                                                            titled(3, "kate", 3, "Welcome — Kate")],
                         "earlier", pins=[pin], registered=[])
            ws, windows = {"id": 1, "idx": 1}, []
            apps = OpeningApps(windows, {"foot": [[("~", 1)], [("~", 1)]], "kate": [[("Welcome — Kate", 1)]]})
            wait = apps.wait

            def controller_refreshes(seconds):
                wait(seconds)
                pins, displays = restore.pin_store.read(state / "spaces.json")
                for each in pins:
                    found = restore.spaces.resolve(each, windows, "now")
                    if found and (each.get("session") != "now" or each.get("window_id") != found["id"]):
                        each["session"], each["window_id"] = "now", found["id"]
                        restore.pin_store.write(state / "spaces.json", pins, displays)
            apps.wait = controller_refreshes
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertEqual(answer["message"], "Restored 3 windows.")
            self.assertEqual(apps.launched, ["foot", "foot", "kate"])
            first = next(w["id"] for w in windows if w["layout"]["pos_in_scrolling_layout"][0] == 1)
            self.assertEqual(restore.pin_store.read(state / "spaces.json")[0][0]["window_id"], first)

    def test_a_group_whose_members_changed_since_the_save_is_not_bound_to_a_window_that_left_it(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            (state / "groups.initialized").touch()
            restore.save(state / "session.json", {"id": 1}, [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "b", row=2),
                                                            titled(3, "foot", 2, "c")], "earlier",
                         registered=[dict(group, bound={"session": "earlier", "windows": {"kate": 1, "foot": 2}})])
            restore.group_store.write(state / "groups.json", [dict(group, members=["kate", "term"])])
            ws, windows = {"id": 1, "idx": 1}, []
            apps = OpeningApps(windows, {"kate": [[("a", 1)]], "foot": [[("b", 1)], [("c", 1)]]})
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertEqual(answer["message"],
                             "Restored 3 windows. Saved Group was dissolved or changed; group not restored")
            self.assertNotIn("bound", restore.group_store.load(state)[0])

    def test_without_a_niri_session_nothing_is_bound(self):
        # Bindings count only in the Niri session that wrote them; with no session ID there is none to write.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "a", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "b", "column": 1, "group": "g"}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a", 1)]], "foot": [[("b", 1)]]})
        bind = Mock(return_value=[])
        with tempfile.TemporaryDirectory() as directory:
            restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait, session=None,
                            registered=[group], bind=bind)
        self.assertEqual(apps.launched, ["kate", "foot"])
        bind.assert_not_called()

    def test_flow_recovery_restore_rebuilds_a_side_by_side_group_beside_another_window_of_its_app(self):
        # The binding recovery writes is the one its later steps find the Group's windows by.
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side", "side_ratio": 0.6,
                 "bound": {"session": "earlier", "windows": {"one": 1, "two": 2}}}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.save(state / "session.json", {"id": 1}, [titled(1, "one", 1, "a"), titled(2, "two", 2, "b"),
                                                            titled(3, "one", 3, "c")], "earlier", registered=[group])
            ws, windows = {"id": 1, "idx": 1}, []
            apps = OpeningApps(windows, {"one": [[("a", 1)], [("c", 1)]], "two": [[("b", 1)]]})
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertEqual(answer["message"], "Restored 3 windows.")
            by_title = {w["title"]: w["id"] for w in windows}
            self.assertEqual(json.loads((state / "groups.json").read_text())["groups"][0]["bound"],
                             {"session": "now", "windows": {"one": by_title["a"], "two": by_title["b"]}})

    def test_a_group_member_reopened_in_the_same_session_is_bound_beside_the_member_still_open(self):
        # Restore session, in the Niri session that saved it: Kate is still open, foot's Group window closed.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 1, "foot": 2}}}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.save(state / "session.json", {"id": 1}, [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "build", row=2)],
                         "now", registered=[group])
            ws, windows = {"id": 1, "idx": 1}, [titled(1, "kate", 1, "a")]
            apps = OpeningApps(windows, {"foot": [[("build", 1)]]})
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertNotIn("stays with", answer["message"])
            self.assertEqual(json.loads((state / "groups.json").read_text())["groups"][0]["bound"],
                             {"session": "now", "windows": {"kate": 1, "foot": windows[-1]["id"]}})

    def test_restore_session_with_everything_open_binds_a_group_to_the_windows_it_found(self):
        # Restore session in the Niri session that saved it, nothing closed, the Group not bound yet: the windows
        # recovery found are its own, not the user's beside it.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        windows = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "build", row=2)]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.save(state / "session.json", {"id": 1}, windows, "now", registered=[group])
            answer = self.main_restore(directory, {"id": 1, "idx": 1}, windows, OpeningApps(windows, {}))
            self.assertNotIn("stays with", answer["message"])
            self.assertEqual(json.loads((state / "groups.json").read_text())["groups"][0]["bound"],
                             {"session": "now", "windows": {"kate": 1, "foot": 2}})

    def test_restoring_a_stale_session_by_hand_leaves_a_group_and_pin_on_the_windows_bound_now(self):
        # Saving was off while the user rebuilt the Group and pin from new windows; Restore session then reopens
        # the old records, whose windows are closed. The copies take neither from the user's open windows.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 10, "foot": 11}}}
        pin = {"id": "p", "app_id": "term", "label": "Term", "session": "now", "window_id": 13}
        stale = [titled(10, "kate", 1, "a"), titled(11, "foot", 1, "f", row=2), titled(12, "kate", 2, "b"),
                 titled(13, "term", 3, "one"), titled(14, "term", 4, "two")]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.save(state / "session.json", {"id": 1}, stale, "now", pins=[pin], registered=[group])
            group["bound"]["windows"], pin["window_id"] = {"kate": 1, "foot": 2}, 3
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            files = {name: (state / name).read_bytes() for name in ("groups.json", "spaces.json")}
            windows = [titled(1, "kate", 1, "x"), titled(2, "foot", 1, "y", row=2), titled(3, "term", 2, "z")]
            apps = OpeningApps(windows, {"kate": [[("a", 1)], [("b", 1)]], "term": [[("one", 1)], [("two", 1)]]})
            answer = self.main_restore(directory, {"id": 1, "idx": 1}, windows, apps)
            self.assertEqual({name: (state / name).read_bytes() for name in files}, files)
            self.assertIn("Group Notes: stays with its open windows; the reopened ones are not bound to it",
                          answer["message"])
            self.assertIn("term: its pin stays with its open window; the reopened one is a space of its own",
                          answer["message"])

    def test_a_group_bound_to_its_windows_already_is_left_as_the_user_chose_it(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "now", "windows": {"kate": 1, "foot": 2}, "chosen": True}}
        windows = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "build", row=2), titled(3, "foot", 2, "logs")]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.save(state / "session.json", {"id": 1}, windows, "now", registered=[group])
            before = (state / "groups.json").read_bytes()
            ws = {"id": 1, "idx": 1}
            answer = self.main_restore(directory, ws, windows, OpeningApps(windows, {}))
            self.assertNotIn("error", answer)
            self.assertEqual((state / "groups.json").read_bytes(), before)

    def test_windows_the_user_opened_with_one_records_title_take_it_only_when_one_of_them_has_it(self):
        # Two terminals titled "~" are open at login; one record has that title, the other is htop's. Either could
        # be the saved "~": foot is started for both records and the user's two are named. With one of them titled
        # "~", it is that record's, and foot is started for htop only.
        saved = {"version": 1, "session": "earlier", "windows": [{"app_id": "foot", "label": "~", "column": 1},
                                                                 {"app_id": "foot", "label": "htop", "column": 2}]}
        named = "foot: an open window has a saved window's title (~) but Flow cannot tell which saved window it is; " \
                "it stays where it is"
        for second, launched, report in (("~", ["foot", "foot"], [named, named]), ("logs", ["foot"], [])):
            with self.subTest(second=second):
                ws, windows = {"id": 1}, [titled(1, "foot", 1, "~"), titled(2, "foot", 2, second)]
                apps = OpeningApps(windows, {"foot": [[("htop", 1)], [("foot", 1)]]})
                with tempfile.TemporaryDirectory() as directory:
                    result = restore.restore(saved, ws, windows, self.apps(directory, "foot"), apps.launch,
                                             lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                             session="now")
                self.assertEqual((apps.launched, result), (launched, (report, 2)))

    def test_two_windows_the_user_opened_with_an_apps_one_saved_title_take_neither(self):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        saved = {"version": 1, "session": "earlier", "groups": [group], "windows": [
            {"app_id": "kate", "label": "a — Kate", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "me@host: ~", "column": 1, "group": "g"}]}
        ws = {"id": 1}
        windows = [titled(1, "foot", 1, "me@host: ~"), titled(2, "foot", 2, "me@host: ~")]
        apps = OpeningApps(windows, {"kate": [[("a — Kate", 1)]], "foot": [[("me@host: ~", 1)]]})
        bind = Mock(return_value=[])
        with tempfile.TemporaryDirectory() as directory:
            restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait, session="now",
                            registered=[group], bind=bind)
        self.assertEqual(apps.launched, ["kate", "foot"])
        self.assertEqual(bind.call_args.args[0], {"g": {"kate": 102, "foot": 103}})

    def test_after_a_crash_windows_the_user_opened_first_do_not_hold_the_group_or_the_pin(self):
        # Saved in an earlier Niri session: the Group Notes (Kate over foot), another Kate and foot, and two
        # terminals, the first pinned. At the new login, before recovery ran, the user opened a Kate and a foot
        # in columns of their own, which are no Group, and a terminal as a Layer, which fills no pin.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        pin = {"id": "p", "app_id": "term", "label": "Term", "session": "earlier", "window_id": 5}
        earlier = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "f", row=2), titled(3, "kate", 2, "b"),
                   titled(4, "foot", 3, "h"), titled(5, "term", 4, "one"), titled(6, "term", 5, "two")]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            restore.save(state / "session.json", {"id": 1}, earlier, "earlier", pins=[pin], registered=[group])
            layer = dict(titled(52, "term", 9, "~"), workspace_id=9, is_floating=True)
            ws, windows = {"id": 1, "idx": 1}, [titled(50, "kate", 1, "Welcome"), titled(51, "foot", 2, "~"), layer]
            apps = OpeningApps(windows, {"kate": [[("a", 1)], [("b", 1)]], "foot": [[("f", 1)], [("h", 1)]],
                                         "term": [[("one", 1)], [("two", 1)]]})
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertNotIn("stays with", answer["message"])
            by_title = {w["title"]: w["id"] for w in windows}
            self.assertEqual(json.loads((state / "groups.json").read_text())["groups"][0]["bound"],
                             {"session": "now", "windows": {"kate": by_title["a"], "foot": by_title["f"]}})
            pins = json.loads((state / "spaces.json").read_text())["pins"]
            self.assertEqual((pins[0]["session"], pins[0]["window_id"]), ("now", by_title["one"]))

    def test_after_a_crash_windows_the_user_opened_side_by_side_do_not_hold_a_side_by_side_group_or_a_pin(self):
        # The saved records win over windows that happen to be open: the user's Kate and foot, opened at login
        # in adjacent columns, look like the side-by-side Group Work but were never bound to it.
        group = {"id": "g", "label": "Work", "members": ["kate", "foot"], "layout": "side-by-side",
                 "side_ratio": 0.6, "bound": {"session": "earlier", "windows": {"kate": 1, "foot": 2}}}
        pin = {"id": "p", "app_id": "term", "label": "Term", "session": "earlier", "window_id": 5}
        earlier = [titled(1, "kate", 1, "a"), titled(2, "foot", 2, "f"), titled(3, "kate", 3, "b"),
                   titled(4, "foot", 4, "h"), titled(5, "term", 5, "one"), titled(6, "term", 6, "two")]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            restore.save(state / "session.json", {"id": 1}, earlier, "earlier", pins=[pin], registered=[group])
            ws, windows = {"id": 1, "idx": 1}, [titled(50, "kate", 1, "Welcome"), titled(51, "foot", 2, "~"),
                                                titled(52, "term", 3, "~ term")]
            apps = OpeningApps(windows, {"kate": [[("a", 1)], [("b", 1)]], "foot": [[("f", 1)], [("h", 1)]],
                                         "term": [[("one", 1)], [("two", 1)]]})
            answer = self.main_restore(directory, ws, windows, apps)
            self.assertNotIn("stays with", answer["message"])
            by_title = {w["title"]: w["id"] for w in windows}
            self.assertEqual(json.loads((state / "groups.json").read_text())["groups"][0]["bound"],
                             {"session": "now", "windows": {"kate": by_title["a"], "foot": by_title["f"]}})
            pins = json.loads((state / "spaces.json").read_text())["pins"]
            self.assertEqual((pins[0]["session"], pins[0]["window_id"]), ("now", by_title["one"]))

    def test_windows_are_put_back_in_saved_order_across_apps(self):
        saved = {"version": 1, "windows": [{"app_id": "term", "label": "x", "column": 1},
                                           {"app_id": "kate", "label": "k", "column": 2},
                                           {"app_id": "term", "label": "y", "column": 3}]}
        ws, windows = {"id": 1}, []
        # The terminals open first, side by side: the order is put back.
        apps = OpeningApps(windows, {"term": [[("x", 1), ("y", 1)]], "kate": [[("k", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "term", "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait)
        self.assertEqual((report, count), ([], 3))
        self.assertEqual({w["title"]: w["layout"]["pos_in_scrolling_layout"][0] for w in windows},
                         {"x": 1, "k": 2, "y": 3})

    def test_a_group_is_rebuilt_beside_a_pinned_window_of_one_of_its_apps(self):
        # foot is pinned, but the pinned foot is the window outside the Group: the Group is no pinned app's.
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"]}
        pin = {"id": "p", "app_id": "foot", "label": "Logs"}
        saved = {"version": 1, "groups": [group], "windows": [
            {"app_id": "kate", "label": "a", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "build", "column": 1, "group": "g"},
            {"app_id": "foot", "label": "logs", "column": 2, "pin": "p"}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a", 1)]], "foot": [[("build", 1)], [("logs", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate", "foot"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait,
                                            pinned={"foot"}, pinned_groups=[pin], session="now", registered=[group],
                                            bind=Mock(return_value=[]))
        self.assertNotIn("Group requires manual recovery (ambiguous, pinned, or unsupported size)", report)
        by_title = {w["title"]: w["layout"]["pos_in_scrolling_layout"] for w in windows}
        self.assertEqual((by_title["a"], by_title["build"]), ([1, 1], [1, 2]))

    def test_a_stack_of_one_apps_windows_is_put_back_as_a_stack(self):
        saved = {"version": 1, "windows": [{"app_id": "kate", "label": "a", "column": 1},
                                           {"app_id": "kate", "label": "b", "column": 1}]}
        ws, windows = {"id": 1}, []
        apps = OpeningApps(windows, {"kate": [[("a", 1)], [("b", 1)]]})
        with tempfile.TemporaryDirectory() as directory:
            report, count = restore.restore(saved, ws, windows, self.apps(directory, "kate"), apps.launch,
                                            lambda: (ws, windows), NiriActions(ws, windows), wait=apps.wait)
        self.assertEqual((report, count), ([], 2))
        self.assertEqual({w["title"]: w["layout"]["pos_in_scrolling_layout"] for w in windows},
                         {"a": [1, 1], "b": [1, 2]})

    def test_a_side_by_side_group_is_saved_without_this_sessions_window_ids(self):
        group = {"id": "g", "label": "Work", "members": ["one", "two"], "layout": "side-by-side", "side_ratio": 0.6,
                 "bound": {"session": "now", "windows": {"one": 1, "two": 2}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, {"id": 1}, [titled(1, "one", 1, "a"), titled(2, "two", 2, "b"),
                                           titled(3, "one", 3, "c")], "now", registered=[group])
            saved = json.loads(path.read_text())
        self.assertEqual([g["id"] for g in saved["groups"]], ["g"])
        self.assertNotIn("bound", saved["groups"][0])
        self.assertEqual([e.get("group") for e in saved["windows"]], ["g", "g", None])

    def test_reopening_a_set_aside_session_leaves_the_users_group_and_pin_on_their_windows(self):
        # The user's work is open on workspace 9: the Group Notes (Kate over foot) and a pinned terminal, bound to
        # their windows in this Niri session. The session saved there was set aside; reopening it beside the work
        # opens copies on the empty workspace, which take neither the Group nor the pin from the user's windows.
        self.reopen_beside_users("now")

    def test_reopening_at_a_new_login_leaves_the_users_group_and_pin_on_their_windows(self):
        # As above, at a new login: the Group and the pin were bound in the Niri session that saved them, and the
        # user's windows make them up again only as the one window of each app.
        self.reopen_beside_users("earlier")

    def test_reopening_beside_windows_that_make_up_no_group_or_pin_binds_the_reopened_ones(self):
        # Since it was saved, the user moved foot out of the stack and made the terminal a Layer: the user's
        # windows hold neither, so the reopened ones take them.
        self.reopen_beside_users("earlier", intact=False)

    def reopen_beside_users(self, bound_in, intact=True):
        group = {"id": "g", "label": "Notes", "members": ["kate", "foot"],
                 "bound": {"session": bound_in, "windows": {"kate": 1, "foot": 2}}}
        pin = {"id": "p", "app_id": "term", "label": "Term", "session": bound_in, "window_id": 3}
        users = [titled(1, "kate", 1, "a"), titled(2, "foot", 1, "build", row=2), titled(3, "term", 2, "one")]
        for w in users:
            w["workspace_id"] = 9
        workspaces = [{"id": 9, "idx": 1, "output": "V"}, {"id": 1, "idx": 2, "output": "V"}]
        focused = {"id": 9}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [group])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [pin], {})
            restore.save(state / "session.json", {"id": 9}, users, bound_in, pins=[pin], registered=[group])
            aside = state / restore.SET_ASIDE.format("20261203T080000Z-00")
            (state / "session.json").rename(aside)
            (state / "session.json").write_text(json.dumps({"version": 1, "windows": []}))
            files = {name: (state / name).read_bytes() for name in ("groups.json", "spaces.json")}
            if not intact:
                users[1]["layout"]["pos_in_scrolling_layout"] = [3, 1]
                users[2]["is_floating"] = True
            opened = []
            apps = OpeningApps(opened, {"kate": [[("a", 1)]], "foot": [[("build", 1)]], "term": [[("one", 1)]]})
            niri = NiriActions({"id": 1}, opened)

            def world():
                ws = dict(next(w for w in workspaces if w["id"] == focused["id"]), is_focused=True)
                return ws, users + opened

            def command(_kind, action, *args):
                if action == "focus-workspace":
                    focused["id"] = next(w["id"] for w in workspaces if w["idx"] == args[0])
                else:
                    niri(_kind, action, *args)
            with patch.dict("os.environ", {"XDG_STATE_HOME": directory}), \
                    patch.object(sys, "argv", ["flow-recovery", "restore", str(aside)]), \
                    patch.object(restore.spaces, "query", side_effect=lambda *_: (workspaces, users + opened)), \
                    patch.object(restore.spaces, "snapshot", side_effect=world), \
                    patch.object(restore.spaces, "command", side_effect=command), \
                    patch.object(restore.spaces, "desktop_file", side_effect=lambda app, _: Path(f"/apps/{app}.desktop")), \
                    patch.object(restore.spaces, "session_id", return_value="now"), \
                    patch.object(restore, "focused_display", return_value=(None, set())), \
                    patch.object(restore.subprocess, "run", side_effect=lambda argv, **_: apps.launch(Path(argv[-1]))), \
                    patch.object(restore.time, "sleep", side_effect=apps.wait), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                restore.main()
            answer = json.loads(out.getvalue())
            self.assertNotIn("error", answer)
            self.assertEqual(sorted(apps.launched), ["foot", "kate", "term"])
            if not intact:
                self.assertNotIn("stays with", answer["message"])
                by_title = {w["title"]: w["id"] for w in opened}
                self.assertEqual(json.loads((state / "groups.json").read_text())["groups"][0]["bound"],
                                 {"session": "now", "windows": {"kate": by_title["a"], "foot": by_title["build"]}})
                pins = json.loads((state / "spaces.json").read_text())["pins"]
                self.assertEqual((pins[0]["session"], pins[0]["window_id"]), ("now", by_title["one"]))
                return
            self.assertEqual({name: (state / name).read_bytes() for name in files}, files)
            self.assertIn("Group Notes: stays with its open windows; the reopened ones are not bound to it",
                          answer["message"])
            self.assertIn("term: its pin stays with its open window; the reopened one is a space of its own",
                          answer["message"])
            # Every saved window was reopened: what stayed with the user is said, and the reopen is complete.
            self.assertTrue(answer["complete"])
            self.assertEqual(len(answer["notices"]), 2)

if __name__ == "__main__":
    unittest.main()
