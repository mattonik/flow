import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import groups
import restore
import spaces


OUTPUTS = ({"Virtual-1": {"logical": {"width": 1280, "height": 800}}},
           [{"id": 1, "output": "Virtual-1", "is_active": True, "is_focused": True}])


def window(ident, app, column, row=1):
    return {"id": ident, "app_id": app, "title": app, "workspace_id": 1,
            "is_floating": False, "layout": {"pos_in_scrolling_layout": [column, row]}}


class GroupRegistryTest(unittest.TestCase):
    def test_optional_layout_fields_preserve_legacy_and_unknown_fields(self):
        legacy = {"id": "legacy", "label": "Old", "members": ["a", "b"], "extra": 4}
        laid_out = {"id": "new", "label": "New", "members": ["c", "d"],
                    "layout": "side-by-side", "pending_layout": "stack", "extra": 5}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "groups.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            groups.write(path, [legacy, laid_out])
            self.assertEqual(groups.load(Path(directory)), [legacy, laid_out])
            self.assertNotIn("layout", groups.load(Path(directory))[0])

    def test_invalid_optional_layout_fields_leave_registry_unchanged(self):
        for field in ("layout", "pending_layout"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                state = Path(directory)
                path = state / "groups.json"
                path.write_text(json.dumps({"version": 1, "groups": [
                    {"id": "g", "label": "Work", "members": ["a", "b"], field: "diagonal"}]}))
                before = path.read_bytes()
                with self.assertRaisesRegex(ValueError, "Invalid saved Groups"):
                    groups.load(state)
                self.assertEqual(path.read_bytes(), before)

    def test_pending_layout_must_differ_from_current_layout(self):
        for group in ({"pending_layout": "stack"}, {"layout": "side-by-side", "pending_layout": "side-by-side"}):
            with self.subTest(group=group), self.assertRaisesRegex(ValueError, "Invalid saved Groups"):
                groups.validate({"version": 1, "groups": [{"id": "g", "label": "Work", "members": ["a", "b"], **group}]})

    def test_a_missing_registry_is_not_taken_for_an_empty_one_once_it_was_created(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            self.assertEqual(groups.load(state), [])
            self.assertEqual(groups.load(state, create=False), [])
            (state / "groups.json").unlink()
            with self.assertRaisesRegex(ValueError, "registry is missing"):
                groups.load(state)
            self.assertFalse((state / "groups.json").exists())

    def test_rename_trims_the_name_and_refuses_a_bad_one_or_an_unknown_group(self):
        registry = [{"id": "g", "label": "Work", "members": ["a", "b"]},
                    {"id": "h", "label": "Play", "members": ["c", "d"]}]
        groups.rename(registry, "g", "  Studio  ")
        self.assertEqual([g["label"] for g in registry], ["Studio", "Play"])
        for ident, label in (("g", " "), ("g", ""), ("g", "x" * 81), ("missing", "New name")):
            with self.subTest(ident=ident, label=label), self.assertRaises(ValueError):
                groups.rename(registry, ident, label)
        self.assertEqual([g["label"] for g in registry], ["Studio", "Play"])
        groups.rename(registry, "h", "x" * 80)
        self.assertEqual(registry[1]["label"], "x" * 80)

    def test_create_rename_dissolve_without_replacing_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "flow"
            state.mkdir()
            snapshot = state / "session.json"
            snapshot.write_text('{"version":1,"windows":[],"groups":[]}')
            original = snapshot.read_bytes()
            ws = {"id": 1, "active_window_id": 1}
            windows = [window(1, "a", 1), window(2, "b", 1, 2)]
            def action(kind, name, *args):
                # The bottom member is expelled so the separated windows keep the stack's order.
                self.assertEqual((kind, name, args), ("action", "consume-or-expel-window-right", ("--id", 2)))
                windows[0]["layout"]["pos_in_scrolling_layout"] = [1, 1]
                windows[1]["layout"]["pos_in_scrolling_layout"] = [2, 1]
            def invoke(op, *args):
                with patch.dict(os.environ, {"XDG_STATE_HOME": directory}), patch.object(sys, "argv", ["flow-spaces", op, *args]), \
                     patch.object(spaces, "snapshot", side_effect=lambda: (ws, windows)), \
                     patch.object(spaces, "session_id", return_value="session"), patch.object(spaces, "command", side_effect=action), \
                     patch.object(spaces, "display_state", return_value=OUTPUTS), \
                     patch.object(spaces, "full_state", side_effect=lambda: (*spaces.snapshot(), *spaces.display_state())), \
                     contextlib.redirect_stdout(io.StringIO()) as output:
                    spaces.main()
                return json.loads(output.getvalue())
            created = invoke("create-group")
            ident = created["spaces"][0]["group_id"]
            self.assertTrue(ident)
            self.assertEqual(snapshot.read_bytes(), original)
            self.assertEqual(groups.load(state)[0]["id"], ident)
            def rename(label):
                with patch.dict(os.environ, {"XDG_STATE_HOME": directory}), \
                     patch.object(sys, "argv", ["flow-recovery", "rename-group", ident, label]), \
                     contextlib.redirect_stdout(io.StringIO()):
                    restore.main()
            rename("  Writing  ")  # trimmed, as groups.rename does
            self.assertEqual(invoke("refresh")["spaces"][0]["label"], "Writing")
            registry = (state / "groups.json").read_bytes()
            with self.assertRaises(ValueError):
                rename(" ")
            self.assertEqual((state / "groups.json").read_bytes(), registry)
            pin = invoke("pin-group", ident)["pins"][0]
            self.assertEqual((pin["label"], pin["group_id"]), ("Writing", ident))
            invoke("unpin", pin["id"])
            separated = invoke("dissolve-group", ident)
            self.assertEqual(len(separated["spaces"]), 2)
            self.assertEqual(groups.load(state), [])
            self.assertEqual(snapshot.read_bytes(), original)

    def test_restore_does_not_recreate_dissolved_group(self):
        pair = [window(1, "a", 1), window(2, "b", 2)]
        ws = {"id": 1, "active_window_id": 1}
        data = {"version": 1, "groups": [{"id": "g", "label": "Work", "members": ["a", "b"]}],
                "windows": [{"app_id": "a", "column": 1}, {"app_id": "b", "column": 1}]}
        actions = []
        report, count = restore.restore(data, ws, pair, [], lambda _: None, lambda: (ws, pair),
                                        lambda *a: actions.append(a), registered=[])
        self.assertEqual(count, 2)
        self.assertTrue(any("dissolved" in item for item in report))
        self.assertFalse(any("consume" in str(action) for action in actions))

    def test_group_actions_reject_stale_focus_and_pinned_members(self):
        ws = {"id": 1, "active_window_id": 1}
        pair = [window(1, "a", 1), window(2, "b", 1, 2)]
        with patch.object(spaces, "snapshot", return_value=({**ws, "active_window_id": 2}, pair)), \
             patch.object(spaces, "command") as command, self.assertRaisesRegex(ValueError, "focus changed"):
            spaces.run([], "create-group", None, ws, pair, "session", [])
        command.assert_not_called()
        pin = {"id": "p", "app_id": "a", "window_id": 1}
        with patch.object(spaces, "command") as command, self.assertRaisesRegex(ValueError, "Unpin"):
            spaces.run([pin], "create-group", None, ws, pair, "session", [])
        command.assert_not_called()

    def test_failed_separation_keeps_group_identity(self):
        ws = {"id": 1, "active_window_id": 1}
        pair = [window(1, "a", 1), window(2, "b", 1, 2)]
        registered = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
        with patch.object(spaces, "snapshot", return_value=(ws, pair)), patch.object(spaces, "command"), \
             self.assertRaisesRegex(ValueError, "Group remains saved"):
            spaces.run([], "dissolve-group", "g", ws, pair, "session", registered)
        self.assertEqual([g["id"] for g in registered], ["g"])

    def test_named_group_is_not_removed_by_generic_unstack(self):
        ws = {"id": 1, "active_window_id": 1}
        pair = [window(1, "a", 1), window(2, "b", 1, 2)]
        registered = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
        with patch.object(spaces, "command") as command, self.assertRaisesRegex(ValueError, "Dissolve Group"):
            spaces.run([], "unstack", None, ws, pair, "session", registered)
        command.assert_not_called()

    def test_dissolve_is_not_refused_for_a_pin_after_it(self):
        # As Rejoin Group may close columns up, dissolving may move the columns after the Group right, a pinned
        # one included: no refusal, one expel, and the Group is gone.
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "a", 1), window(2, "b", 1, 2), window(3, "pinned", 2)]
        registered = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
        pins = [{"id": "p", "label": "Pinned", "app_id": "pinned", "window_id": 3, "display": "elsewhere"}]

        def separate(*args):
            windows[1]["layout"]["pos_in_scrolling_layout"] = [2, 1]
            windows[2]["layout"]["pos_in_scrolling_layout"] = [3, 1]

        with patch.object(spaces, "snapshot", return_value=(ws, windows)), \
             patch.object(spaces, "command", side_effect=separate) as command:
            spaces.run(pins, "dissolve-group", "g", ws, windows, "session", registered)
        command.assert_called_once_with("action", "consume-or-expel-window-right", "--id", 2)
        self.assertEqual(registered, [])

    def test_dissolve_expels_only_a_window_that_still_shares_the_column(self):
        # Before its step the app is alone (the stack changed meanwhile): the same action would join it to the
        # next column, a pinned one here, so nothing is done and the Group stays saved.
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "a", 1), window(2, "b", 1, 2), window(3, "pinned", 2)]
        alone = [window(1, "a", 1), window(2, "b", 2), window(3, "pinned", 3)]
        registered = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
        pins = [{"id": "p", "label": "Pinned", "app_id": "pinned", "window_id": 3, "display": "elsewhere"}]
        with patch.object(spaces, "snapshot", side_effect=[(ws, windows), (ws, alone)]), \
             patch.object(spaces, "command") as command, self.assertRaisesRegex(ValueError, "Could not confirm separation"):
            spaces.run(pins, "dissolve-group", "g", ws, windows, "session", registered)
        command.assert_not_called()
        self.assertEqual(registered[0]["id"], "g")

    def test_dissolve_confirms_the_apps_side_by_side_in_stack_order(self):
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "a", 1), window(2, "b", 1, 2), window(3, "other", 2)]
        apart = [window(1, "a", 1), window(3, "other", 2), window(2, "b", 3)]  # b landed past another column
        registered = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
        with patch.object(spaces, "snapshot", side_effect=[(ws, windows), (ws, windows), (ws, apart)]), \
             patch.object(spaces, "command"), self.assertRaisesRegex(ValueError, "Could not confirm separation"):
            spaces.run([], "dissolve-group", "g", ws, windows, "session", registered)
        self.assertEqual(registered[0]["id"], "g")

    def test_dissolve_allows_a_pin_to_the_left(self):
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(3, "pinned", 1), window(1, "a", 2), window(2, "b", 2, 2)]
        registered = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
        pins = [{"id": "p", "label": "Pinned", "app_id": "pinned", "window_id": 3}]
        def separate(*args):
            windows[2]["layout"]["pos_in_scrolling_layout"] = [3, 1]
        with patch.object(spaces, "snapshot", return_value=(ws, windows)), patch.object(spaces, "command", side_effect=separate) as command:
            spaces.run(pins, "dissolve-group", "g", ws, windows, "session", registered)
        command.assert_called_once_with("action", "consume-or-expel-window-right", "--id", 2)
        self.assertEqual(windows[0]["layout"]["pos_in_scrolling_layout"], [1, 1])
        self.assertEqual(registered, [])

    def test_save_uses_registry_without_inventing_new_groups(self):
        ws = {"id": 1, "active_window_id": 1}
        pair = [window(1, "a", 1), window(2, "b", 1, 2)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            restore.save(path, ws, pair, registered=[])
            self.assertEqual(json.loads(path.read_text())["groups"], [])
            registry = [{"id": "g", "label": "Writing", "members": ["a", "b"]}]
            restore.save(path, ws, pair, registered=registry)
            self.assertEqual(json.loads(path.read_text())["groups"], registry)
            self.assertEqual(registry[0]["id"], "g")

    def test_save_preserves_snapshot_when_a_registered_group_is_separated(self):
        ws = {"id": 1, "active_window_id": 1}
        pair = [window(1, "a", 1), window(2, "b", 2)]
        registry = [{"id": "g", "label": "Writing", "members": ["a", "b"]}]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text('{"version":1,"windows":[],"groups":[]}')
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "separated Group"):
                restore.save(path, ws, pair, registered=registry)
            self.assertEqual(path.read_bytes(), before)

    def test_failed_registry_write_retains_old_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "groups.json"
            old = [{"id": "g", "label": "Writing", "members": ["a", "b"]}]
            groups.write(path, old)
            before = path.read_bytes()
            with patch.object(groups.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
                groups.write(path, [])
            self.assertEqual(path.read_bytes(), before)

    def test_restore_releases_locks_before_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            (state / "session.json").write_text('{"version":1,"windows":[{"app_id":"a","column":1}],"groups":[]}')
            ws = {"id": 1, "active_window_id": 1}
            windows = []
            def launch(*args, **kwargs):
                for name in ("session.lock", "spaces.lock"):
                    with (state / name).open("a") as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                windows.append(window(1, "a", 1))
            with patch.dict(os.environ, {"XDG_STATE_HOME": directory}), patch.object(sys, "argv", ["flow-recovery", "restore"]), \
                 patch.object(spaces, "snapshot", side_effect=lambda: (ws, windows)), \
                 patch.object(spaces, "desktop_file", return_value=Path("/tmp/a.desktop")), \
                 patch.object(spaces, "session_id", return_value="session"), patch.object(spaces, "command"), \
                 patch.object(restore, "focused_display", return_value=(None, set())), \
                 patch.object(restore.subprocess, "run", side_effect=launch), patch.object(restore.time, "sleep"), \
                 contextlib.redirect_stdout(io.StringIO()):
                restore.main()
            self.assertEqual(len(windows), 1)

    def test_restore_stops_when_snapshot_changes_during_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            path = state / "session.json"
            path.write_text('{"version":1,"windows":[{"app_id":"a","column":1}],"groups":[]}')
            ws = {"id": 1, "active_window_id": 1}
            windows = []
            def launch(*args, **kwargs):
                path.write_text('{"version":1,"windows":[],"groups":[]}')
                windows.append(window(1, "a", 1))
            with patch.dict(os.environ, {"XDG_STATE_HOME": directory}), patch.object(sys, "argv", ["flow-recovery", "restore"]), \
                 patch.object(spaces, "snapshot", side_effect=lambda: (ws, windows)), \
                 patch.object(spaces, "desktop_file", return_value=Path("/tmp/a.desktop")), \
                 patch.object(spaces, "session_id", return_value="session"), patch.object(spaces, "command") as command, \
                 patch.object(restore, "focused_display", return_value=(None, set())), \
                 patch.object(restore.subprocess, "run", side_effect=launch), contextlib.redirect_stdout(io.StringIO()), \
                 self.assertRaisesRegex(ValueError, "session recovery stopped"):
                restore.main()
            command.assert_not_called()

    def test_failed_dissolve_registry_write_keeps_saved_group(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            original = [{"id": "g", "label": "Work", "members": ["a", "b"]}]
            groups.write(state / "groups.json", original)
            groups.load(state)
            ws = {"id": 1, "active_window_id": 1}
            pair = [window(1, "a", 1), window(2, "b", 1, 2)]
            def separate(*args):
                pair[0]["layout"]["pos_in_scrolling_layout"] = [1, 1]
                pair[1]["layout"]["pos_in_scrolling_layout"] = [2, 1]
            with patch.dict(os.environ, {"XDG_STATE_HOME": directory}), \
                 patch.object(sys, "argv", ["flow-spaces", "dissolve-group", "g"]), \
                 patch.object(spaces, "snapshot", side_effect=lambda: (ws, pair)), \
                 patch.object(spaces, "session_id", return_value="session"), patch.object(spaces, "command", side_effect=separate), \
                 patch.object(spaces, "display_state", return_value=OUTPUTS), \
                 patch.object(spaces, "full_state", side_effect=lambda: (*spaces.snapshot(), *spaces.display_state())), \
                 patch.object(groups.os, "replace", side_effect=OSError("disk full")), \
                 self.assertRaisesRegex(ValueError, "stack its apps and retry"):
                spaces.main()
            self.assertEqual(groups.load(state), original)


class RenamedAppTest(unittest.TestCase):
    """Google Messages for web became Google Chat (ADR-0022): saved Groups and pins must not keep the old app as a member."""
    OLD = "chrome-messages.google.com__web_-Default"
    NEW = "chrome-chat.google.com__-Default"

    def test_a_saved_group_and_pin_are_read_with_the_new_app(self):
        import pin_store
        members = ["chrome-teams.microsoft.com__-Default", "chrome-chatgpt.com__-Default", self.OLD]
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            (state / "groups.json").write_text(json.dumps({"version": 1, "groups": [
                {"id": "g", "label": "Talk", "members": members, "last_focused_app": self.OLD}]}))
            (state / "groups.initialized").write_text("")
            pin = {"id": "p", "group_id": "g", "app_id": members[0], "members": members, "display": None}
            (state / "spaces.json").write_text(json.dumps({"version": 2, "displays": {}, "pins": [pin]}))
            group = groups.load(state)[0]
            saved = pin_store.read(state / "spaces.json")[0][0]
        self.assertEqual(group["members"], members[:2] + [self.NEW])
        self.assertEqual(group["last_focused_app"], self.NEW)
        self.assertEqual(saved["members"], group["members"])
        self.assertEqual(saved["app_id"], members[0])

    def test_a_stacked_group_keeps_its_heights_and_bindings(self):
        teams = "chrome-teams.microsoft.com__-Default"
        group = {"id": "g", "label": "Talk", "members": [teams, self.OLD], "layout": "stack",
                 "stack_ratios": {teams: 0.6, self.OLD: 0.4},
                 "bound": {"session": "s", "windows": {teams: 1, self.OLD: 2}}}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            (state / "groups.json").write_text(json.dumps({"version": 1, "groups": [group]}))
            (state / "groups.initialized").write_text("")
            loaded = groups.load(state)[0]
        self.assertEqual(groups.stack_ratios(loaded), {teams: 0.6, self.NEW: 0.4})
        self.assertEqual(loaded["bound"]["windows"], {teams: 1, self.NEW: 2})

    def load_one(self, *saved):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            (state / "groups.json").write_text(json.dumps({"version": 1, "groups": list(saved)}))
            (state / "groups.initialized").write_text("")
            return groups.load(state)

    def test_a_group_holding_both_ids_keeps_the_new_one_with_the_new_ones_entries(self):
        teams = "chrome-teams.microsoft.com__-Default"
        loaded = self.load_one(
            {"id": "g", "label": "Talk", "members": [teams, self.OLD, self.NEW], "side_ratios": [0.4, 0.3, 0.3],
             "stack_ratios": {teams: 0.4, self.OLD: 0.3, self.NEW: 0.3},
             "bound": {"session": "s", "windows": {teams: 1, self.OLD: 2, self.NEW: 3}}},
            {"id": "h", "label": "Other", "members": ["a", "b"]})
        self.assertEqual([g["id"] for g in loaded], ["g", "h"])  # one odd Group never loses the others
        self.assertEqual(loaded[0]["members"], [teams, self.NEW])
        self.assertEqual(loaded[0]["bound"]["windows"], {teams: 1, self.NEW: 3})  # the new app's window, not the old one's
        self.assertNotIn("side_ratios", loaded[0])  # proportions of three apps do not fit two
        self.assertNotIn("stack_ratios", loaded[0])

    def test_a_stack_ratios_entry_of_the_new_app_beats_the_old_ones(self):
        teams = "chrome-teams.microsoft.com__-Default"
        loaded = self.load_one({"id": "g", "label": "Talk", "members": [teams, self.NEW],
                                "stack_ratios": {self.NEW: 0.5, self.OLD: 0.1, teams: 0.5},
                                "bound": {"session": "s", "windows": {self.NEW: 7, self.OLD: 8, teams: 6}}})
        self.assertEqual(groups.stack_ratios(loaded[0]), {teams: 0.5, self.NEW: 0.5})
        self.assertEqual(loaded[0]["bound"]["windows"], {self.NEW: 7, teams: 6})

    def test_a_group_left_with_one_member_is_dropped_not_fatal(self):
        loaded = self.load_one({"id": "g", "label": "Talk", "members": [self.OLD, self.NEW]},
                               {"id": "h", "label": "Other", "members": ["a", "b"]})
        self.assertEqual([g["id"] for g in loaded], ["h"])

    def test_a_label_is_never_renamed(self):
        loaded = self.load_one({"id": "g", "label": self.OLD, "members": ["a", self.OLD]})
        self.assertEqual((loaded[0]["label"], loaded[0]["members"]), (self.OLD, ["a", self.NEW]))
        session = {"windows": [{"app_id": self.OLD, "label": self.OLD, "title": self.OLD}]}
        self.assertEqual(groups.rename_deep(session)["windows"][0],
                         {"app_id": self.NEW, "label": self.OLD, "title": self.OLD})

    def test_a_pin_of_the_old_app_next_to_one_of_the_new_app_is_dropped(self):
        pins = groups.migrate([{"id": "x", "app_id": self.OLD}, {"id": "y", "app_id": self.NEW}])
        self.assertEqual(pins, [{"id": "y", "app_id": self.NEW}])  # one pin per app: the new app's stays

    def test_a_snapshot_listing_both_apps_is_checked_as_one_app(self):
        import snapshot
        space = {"apps": [self.OLD + ".desktop", self.NEW + ".desktop"]}
        raw = json.dumps({"format": snapshot.FORMAT, "version": 1, "spaces": [space]}).encode()
        self.assertEqual(snapshot.parse(raw)["spaces"][0]["apps"], [self.NEW + ".desktop"])
        space["group"] = {"name": "Talk", "layout": "side-by-side", "proportions": [0.5, 0.5]}
        raw = json.dumps({"format": snapshot.FORMAT, "version": 1, "spaces": [space]}).encode()
        with self.assertRaises(ValueError):  # two shares for the one app that is left
            snapshot.parse(raw)

    def test_a_snapshot_listing_an_app_twice_is_still_refused(self):
        import snapshot
        raw = json.dumps({"format": snapshot.FORMAT, "version": 1, "spaces": [
            {"apps": ["a.desktop", "a.desktop"], "group": {"name": "Talk", "layout": "stack"}}]}).encode()
        with self.assertRaisesRegex(ValueError, "already in the snapshot"):
            snapshot.parse(raw)

    def test_members_that_are_not_names_are_refused_not_a_crash(self):
        for members in ([["a"], self.OLD], [{"x": 1}, self.OLD]):
            with self.subTest(members=members), self.assertRaises(ValueError):
                self.load_one({"id": "g", "label": "Talk", "members": members})

    def test_saved_groups_follow_the_app(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "groups.json"
            path.write_text(json.dumps({"groups": [{"id": "g", "label": "T", "members": ["a", self.OLD]},
                                                   {"id": "h", "label": "U", "members": [self.OLD, self.NEW, "b"]}]}))
            saved = spaces.saved_groups(path)
        self.assertEqual([g["members"] for g in saved], [["a", self.NEW], [self.NEW, "b"]])

    def test_snapshot_parse_follows_the_app(self):
        import snapshot
        raw = json.dumps({"format": snapshot.FORMAT, "version": 1, "spaces": [
            {"apps": ["a.desktop", self.OLD + ".desktop"], "group": {"name": "Talk", "layout": "stack"}}]}).encode()
        self.assertEqual(snapshot.parse(raw)["spaces"][0]["apps"], ["a.desktop", self.NEW + ".desktop"])

    def test_the_daily_logs_saved_apps_follow_the_app(self):
        import trial_log
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text(json.dumps({"windows": [{"app_id": self.OLD}]}))
            self.assertEqual(trial_log.saved_apps(path), {self.NEW})

    def test_saving_matches_a_missing_member_to_its_old_saved_window(self):
        ws = {"id": 1, "active_window_id": 1}
        only_a = [window(1, "a", 1)]
        registry = [{"id": "g", "label": "Talk", "members": ["a", self.NEW]}]
        saved = {"version": 1, "groups": [], "windows": [
            {"app_id": "a", "group": "g", "column": 1}, {"app_id": self.OLD, "group": "g", "column": 1}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            path.write_text(json.dumps(saved))
            restore.save(path, ws, only_a, registered=registry)
            apps = [e["app_id"] for e in json.loads(path.read_text())["windows"]]
        self.assertEqual(apps, ["a", self.NEW])

    def test_recovery_reopens_a_saved_old_app_as_the_new_one(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "flow"
            state.mkdir()
            (state / "session.json").write_text(json.dumps(
                {"version": 1, "windows": [{"app_id": self.OLD, "column": 1}], "groups": []}))
            ws = {"id": 1, "active_window_id": 1}
            windows = []

            def launch(*args, **kwargs):
                windows.append(window(1, self.NEW, 1))
            with patch.dict(os.environ, {"XDG_STATE_HOME": directory}), patch.object(sys, "argv", ["flow-recovery", "restore"]), \
                 patch.object(spaces, "snapshot", side_effect=lambda: (ws, windows)), \
                 patch.object(spaces, "desktop_file", return_value=Path("/tmp/a.desktop")) as desktop_file, \
                 patch.object(spaces, "session_id", return_value="session"), patch.object(spaces, "command"), \
                 patch.object(restore, "focused_display", return_value=(None, set())), \
                 patch.object(restore.subprocess, "run", side_effect=launch), patch.object(restore.time, "sleep"), \
                 contextlib.redirect_stdout(io.StringIO()):
                restore.main()
        self.assertEqual({call.args[0] for call in desktop_file.call_args_list}, {self.NEW})

    def test_a_single_app_pin_of_the_old_app_follows_it(self):
        self.assertEqual(groups.migrate([{"id": "x", "app_id": self.OLD}]), [{"id": "x", "app_id": self.NEW}])


if __name__ == "__main__":
    unittest.main()
