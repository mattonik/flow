"""Don't lose the work: saving that pauses, the pinned spaces at a stale login, and stale pins.

- Closing an app of a pinned Group, or of a side-by-side Group, no longer makes automatic saving refuse and pause:
  the Group is saved whole, its closed apps as records with no window (restore.save).
- A login whose saved session is out of date still reopens the pinned spaces (restore.pins_for_login,
  restore.pinned_session).
- One action opens every app of a closed Group (flow-recovery open-group; spaces.GroupClosed from its pin).
- A pin whose app is gone says *Not installed*; a closed Group offers *Open all* and *Forget Group*.
- A guest smoke's put-back keeps the user's session.json.current (a put-back that unmarked it paused saving and set the user's session aside).
- The shell keeps a pause in view: the opened Island, Quick settings, and Log out, Restart and Power off.

``tests/keep_work_unit_mutants.py`` neutralises each of these in a copy of the tree and checks that a test here fails.
"""
import contextlib
import fcntl
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
spec = importlib.util.spec_from_file_location("restore", Path(__file__).parents[1] / "session/restore.py")
restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(restore)
spaces = restore.spaces
spec = importlib.util.spec_from_file_location("reboot_smoke", Path(__file__).parents[1] / "tests/niri_reboot_pins_smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)
SHELL = (Path(__file__).parents[1] / "session/shell.qml").read_text()
spec = importlib.util.spec_from_file_location("keep_work_smoke", Path(__file__).parents[1] / "tests/niri_keep_work_smoke.py")
keep_work_smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keep_work_smoke)


def window(ident, app, column, row=1):
    return {"id": ident, "app_id": app, "workspace_id": 1, "title": app, "is_floating": False,
            "layout": {"pos_in_scrolling_layout": [column, row]}}


TALK = {"id": "talk", "label": "Talk", "members": ["teams", "chatgpt", "chat"], "layout": "side-by-side",
        "side_ratios": [0.3, 0.4, 0.3]}
TALK_PIN = {"id": "talk-pin", "label": "Talk", "group_id": "talk", "app_id": "teams", "members": TALK["members"],
            "display": None}
MAIL_PIN = {"id": "mail-pin", "label": "Mail", "app_id": "mail", "display": None}


def installed(*gone):
    """Every app has a desktop entry, but ``gone``."""
    return patch.object(spaces, "desktop_file",
                        side_effect=lambda app, dirs: None if app in gone else Path(f"/apps/{app}.desktop"))


class SavingTest(unittest.TestCase):
    """A closed app of a Group never pauses automatic saving."""

    def saved(self, windows, groups, pins, old=None):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.json"
            if old is not None:
                path.write_text(json.dumps(old))
            restore.save(path, {"id": 1, "active_window_id": windows[0]["id"]}, windows, "now", pins=pins,
                         registered=json.loads(json.dumps(groups)))
            return json.loads(path.read_text())

    def rows(self, data):
        return [(e["app_id"], e["column"], e["window_id"], e.get("group")) for e in data["windows"]]

    def test_a_pinned_side_by_side_group_with_an_app_closed_is_saved_whole(self):
        # Teams closed, ChatGPT and Chat still side by side after Firefox: saved whole, so automatic saving never
        # pauses until Teams is open again.
        with installed():
            data = self.saved([window(1, "firefox", 1), window(3, "chatgpt", 2), window(4, "chat", 3)], [TALK], [TALK_PIN])
        self.assertEqual(self.rows(data), [("firefox", 1, 1, None), ("teams", 2, None, "talk"),
                                           ("chatgpt", 3, 3, "talk"), ("chat", 4, 4, "talk")])
        self.assertEqual(data["groups"], [TALK])
        # Every app closed: the Group after the rest, so the next login reopens it.
        with installed():
            data = self.saved([window(1, "firefox", 1)], [TALK], [TALK_PIN])
        self.assertEqual(self.rows(data), [("firefox", 1, 1, None), ("teams", 2, None, "talk"),
                                           ("chatgpt", 3, None, "talk"), ("chat", 4, None, "talk")])

    def test_a_side_by_side_group_with_an_app_closed_stays_where_its_open_apps_are(self):
        # Before Firefox: Teams goes back before ChatGPT, and Firefox stays after the Group.
        with installed():
            data = self.saved([window(3, "chatgpt", 1), window(4, "chat", 2), window(1, "firefox", 3)], [TALK], [TALK_PIN])
        self.assertEqual(self.rows(data), [("teams", 1, None, "talk"), ("chatgpt", 2, 3, "talk"),
                                           ("chat", 3, 4, "talk"), ("firefox", 4, 1, None)])

    def test_a_closed_apps_record_is_the_last_saves_when_there_is_exactly_one(self):
        teams = {"app_id": "teams", "label": "Teams — chat", "column": 1, "window_id": 7, "focused": False}
        open_apps = [window(3, "chatgpt", 1), window(4, "chat", 2)]
        # Pinned: its one record is kept, not a new one.
        with installed():
            data = self.saved(open_apps, [TALK], [TALK_PIN], {"version": 1, "windows": [{**teams, "group": "talk"}]})
        self.assertEqual(data["windows"][0]["label"], "Teams — chat")
        # Not pinned, with two records of it: which is the Group's is a guess, so no Group is saved.
        group = {**TALK, "id": "other"}
        two = {"version": 1, "windows": [{**teams, "group": "other"}, {**teams, "label": "Teams — call", "group": "other"}]}
        with installed():
            data = self.saved(open_apps, [group], [], two)
        self.assertEqual(self.rows(data), [("chatgpt", 1, 3, None), ("chat", 2, 4, None)])
        # A pinned stacked Group: its closed app's one record kept too.
        pair = {"id": "pair", "label": "Pair", "members": ["one", "two"]}
        pin = {"id": "p", "group_id": "pair", "app_id": "one", "members": ["one", "two"]}
        old = {"version": 1, "windows": [{"app_id": "two", "label": "Two — notes", "column": 1, "window_id": 9,
                                          "focused": False, "group": "pair"}]}
        with installed():
            data = self.saved([window(1, "one", 1)], [pair], [pin], old)
        self.assertEqual([(e["app_id"], e["label"]) for e in data["windows"]], [("one", "one"), ("two", "Two — notes")])

    def test_the_saved_group_with_an_app_closed_comes_back_whole_at_the_next_login(self):
        # What save keeps is what restore takes: at the next login, nothing open, every app opens in saved order,
        # the closed one too, and the Group is one Group again with its widths asked for.
        with installed():
            data = self.saved([window(1, "firefox", 1), window(3, "chatgpt", 2), window(4, "chat", 3)], [TALK], [TALK_PIN])
        ws, live = {"id": 1, "active_window_id": None}, []

        def launch(desktop):
            live.append(window(10 + len(live), desktop.stem, len(live) + 1))
        with installed():
            report, count = restore.restore(data, ws, [], [], launch, lambda: (ws, live), restore_actions(ws, live),
                                            wait=lambda _: None, pinned={"teams", "chatgpt", "chat"},
                                            pinned_groups=[TALK_PIN], session="later", registered=[TALK])
        self.assertEqual((report, count), ([], 4))
        group = spaces.group_windows({"group_id": "talk", "members": TALK["members"], "session": None}, ws, live, "later", [TALK])
        self.assertEqual([w["app_id"] for w in group or []], TALK["members"])

    def test_an_unpinned_side_by_side_group_never_saved_with_its_closed_app_is_saved_without_it(self):
        group = {**TALK, "id": "other"}
        with installed():
            data = self.saved([window(3, "chatgpt", 1), window(4, "chat", 2)], [group], [])
        self.assertEqual(self.rows(data), [("chatgpt", 1, 3, None), ("chat", 2, 4, None)])
        # Saved in it before: the last save's record of the closed app keeps the Group whole.
        old = {"version": 1, "windows": [{"app_id": "teams", "label": "Teams — chat", "column": 1, "window_id": 7,
                                          "focused": False, "group": "other"}]}
        with installed():
            data = self.saved([window(3, "chatgpt", 1), window(4, "chat", 2)], [group], [], old)
        self.assertEqual(self.rows(data), [("teams", 1, None, "other"), ("chatgpt", 2, 3, "other"), ("chat", 3, 4, "other")])
        self.assertEqual(data["windows"][0]["label"], "Teams — chat")

    def test_a_pinned_stacked_group_never_saved_with_an_app_closed_is_saved_from_the_group(self):
        group = {"id": "pair", "label": "Pair", "members": ["one", "two"]}
        pin = {"id": "p", "group_id": "pair", "app_id": "one", "members": ["one", "two"]}
        with installed():
            data = self.saved([window(1, "one", 1), window(2, "other", 2)], [group], [pin])
        self.assertEqual(self.rows(data), [("one", 1, 1, "pair"), ("two", 1, None, "pair"), ("other", 2, 2, None)])

    def test_a_group_with_an_app_closed_whose_open_apps_are_not_side_by_side_refuses(self):
        # Firefox between ChatGPT and Chat, or Chat on another workspace: which columns are the Group's is a guess.
        between = [window(3, "chatgpt", 1), window(1, "firefox", 2), window(4, "chat", 3)]
        elsewhere = [window(1, "firefox", 1), window(3, "chatgpt", 2), {**window(4, "chat", 3), "workspace_id": 2}]
        for windows in (between, elsewhere):
            with self.subTest(windows=[w["app_id"] for w in windows]), installed(), \
                    self.assertRaisesRegex(ValueError, "Check side-by-side Groups and pins"):
                self.saved(windows, [TALK], [TALK_PIN])

    def test_a_group_with_an_app_closed_whose_apps_another_pin_claims_refuses(self):
        mail = {"id": "chat-pin", "label": "Chat", "app_id": "chat", "display": None}
        with installed(), self.assertRaisesRegex(ValueError, "Check side-by-side Groups and pins"):
            self.saved([window(3, "chatgpt", 1), window(4, "chat", 2)], [TALK], [TALK_PIN, mail])

    def test_an_unpinned_group_with_any_closed_app_never_saved_in_it_is_not_saved_as_a_group(self):
        # Teams and ChatGPT closed, and only Teams in the last save: ChatGPT's record would be made up.
        group = {**TALK, "id": "other"}
        old = {"version": 1, "windows": [{"app_id": "teams", "label": "Teams — chat", "column": 1, "window_id": 7,
                                          "focused": False, "group": "other"}]}
        with installed():
            data = self.saved([window(4, "chat", 1)], [group], [], old)
        self.assertEqual(self.rows(data), [("chat", 1, 4, None)])

    def test_a_closed_apps_record_from_another_group_or_none_is_not_its_own(self):
        group = {**TALK, "id": "other"}
        for owner in ("talk", None):
            record = {"app_id": "teams", "label": "Teams — chat", "column": 1, "window_id": 7, "focused": False,
                      **({"group": owner} if owner else {})}
            with self.subTest(owner=owner), installed():
                data = self.saved([window(3, "chatgpt", 1), window(4, "chat", 2)], [group], [],
                                  {"version": 1, "windows": [record]})
            self.assertEqual(self.rows(data), [("chatgpt", 1, 3, None), ("chat", 2, 4, None)])

    def test_a_closed_apps_record_saved_under_its_old_app_id_is_kept(self):
        old_id, new_id = next(iter(restore.group_store.RENAMED_APPS.items()))
        group = {**TALK, "id": "other", "members": ["teams", "chatgpt", new_id]}
        old = {"version": 1, "windows": [{"app_id": old_id, "label": "Messages — inbox", "column": 3, "window_id": 7,
                                          "focused": False, "group": "other"}]}
        with installed():
            data = self.saved([window(1, "teams", 1), window(3, "chatgpt", 2)], [group], [], old)
        self.assertEqual(self.rows(data), [("teams", 1, 1, "other"), ("chatgpt", 2, 3, "other"), (new_id, 3, None, "other")])
        self.assertEqual(data["windows"][2]["label"], "Messages — inbox")

    def test_a_side_by_side_group_with_an_app_closed_beside_a_stacked_group_refuses_for_now(self):
        # Mixed layouts are not saved yet (restore.restore cannot reopen both): the pause stays, as on main.
        pair = {"id": "pair", "label": "Pair", "members": ["one", "two"]}
        windows = [window(1, "one", 1, 1), window(2, "two", 1, 2), window(3, "chatgpt", 2), window(4, "chat", 3)]
        with installed(), self.assertRaisesRegex(ValueError, "Mixed stacked and side-by-side"):
            self.saved(windows, [pair, TALK], [TALK_PIN])

    def test_only_a_pin_on_this_display_makes_a_stacked_groups_closed_app_a_record(self):
        # Pinned on another display, the Group is that display's to reopen: no record is made for it here, and the
        # save refuses as main does for a Group with an app closed.
        pair = {"id": "pair", "label": "Pair", "members": ["one", "two"]}
        windows = [window(1, "one", 1), window(2, "other", 2)]
        for display, rows in (("eDP-1", [("one", 1, 1, "pair"), ("two", 1, None, "pair"), ("other", 2, 2, None)]),
                              ("HDMI-1", None)):
            pin = {"id": "p", "group_id": "pair", "app_id": "one", "members": ["one", "two"], "display": display}
            with self.subTest(pin_on=display), tempfile.TemporaryDirectory() as directory, installed():
                path = Path(directory) / "session.json"
                save = lambda: restore.save(path, {"id": 1, "active_window_id": 1}, windows, "now", pins=[pin],
                                            registered=[pair], display="eDP-1")
                if rows is None:
                    self.assertRaisesRegex(ValueError, "separated pinned Group", save)
                else:
                    save()
                    self.assertEqual(self.rows(json.loads(path.read_text())), rows)

    def test_an_automatic_save_with_an_app_of_the_pinned_group_closed_does_not_pause(self):
        windows = [window(1, "firefox", 1), window(3, "chatgpt", 2), window(4, "chat", 3)]
        with tempfile.TemporaryDirectory() as directory, installed(), \
                patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), \
                patch.object(spaces, "session_id", return_value="now"), \
                patch.object(spaces, "snapshot", return_value=({"id": 1, "active_window_id": 1}, windows)), \
                patch.object(restore, "focused_display", return_value=(None, set())):
            state = Path(directory) / "flow"
            state.mkdir()
            restore.group_store.write(state / "groups.json", [TALK])
            (state / "groups.initialized").touch()
            restore.pin_store.write(state / "spaces.json", [TALK_PIN], {})
            path = state / "session.json"
            restore.automatic("auto-ready", path)
            answer = restore.automatic("auto-save", path, wait=False)
            self.assertNotIn("error", answer)
            self.assertTrue(answer["written"])
            marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
            self.assertEqual(marker.read_text(), "ready")
            self.assertTrue(restore.current_mark(path).exists())


def restore_actions(ws, windows):
    """Niri's focus, move and width actions on ``windows``, as test_restore's NiriActions does them."""
    from test_restore import NiriActions
    return NiriActions(ws, windows)


class PinnedSessionTest(unittest.TestCase):
    def state(self, directory, pins, groups):
        state = Path(directory) / "flow"
        state.mkdir()
        restore.group_store.write(state / "groups.json", groups)
        (state / "groups.initialized").touch()
        displays = {p["display"]: {"connector": p["display"]} for p in pins if p.get("display")}
        restore.pin_store.write(state / "spaces.json", pins, displays)
        return state

    def test_the_pinned_spaces_as_a_session_in_pin_order_leaving_out_what_is_not_installed(self):
        gone = {"id": "gone-pin", "label": "Gone", "app_id": "gone", "display": None}
        with tempfile.TemporaryDirectory() as directory, installed("gone"):
            state = self.state(directory, [MAIL_PIN, gone, TALK_PIN], [{**TALK, "bound": {"session": "old", "windows": {}}}])
            data = restore.pinned_session(state, None)
            self.assertEqual([(e["app_id"], e["column"], e.get("group"), e.get("pin"), e["window_id"]) for e in data["windows"]],
                             [("mail", 1, None, "mail-pin", None), ("teams", 2, "talk", None, None),
                              ("chatgpt", 3, "talk", None, None), ("chat", 4, "talk", None, None)])
            self.assertEqual(data["groups"], [TALK])  # this Niri session's binding is no part of it
            # Open all: the Group alone.
            only = restore.pinned_session(state, None, "talk")
            self.assertEqual([e["app_id"] for e in only["windows"]], TALK["members"])
            with self.assertRaisesRegex(ValueError, "no longer exists"):
                restore.pinned_session(state, None, "dissolved")
        with tempfile.TemporaryDirectory() as directory, installed("mail", "teams"):
            self.assertIsNone(restore.pinned_session(self.state(directory, [MAIL_PIN, TALK_PIN], [TALK]), None))

    def test_only_this_displays_pins_and_one_kind_of_group_whole_and_settled(self):
        main, ext = {**MAIL_PIN, "display": "main"}, {**MAIL_PIN, "id": "ext-pin", "app_id": "files", "display": "ext"}
        talk = {**TALK_PIN, "display": "main"}
        pair = {"id": "pair", "label": "Pair", "members": ["one", "two"]}
        pair_pin = {"id": "pair-pin", "label": "Pair", "group_id": "pair", "app_id": "one", "members": ["one", "two"],
                    "display": "main"}
        with tempfile.TemporaryDirectory() as directory, installed():
            state = self.state(directory, [main, ext, talk, pair_pin], [TALK, pair])
            left = []
            data = restore.pinned_session(state, "main", left=left)
            # Another display's pin stays there; the stacked Group after a side-by-side one waits (one kind at once),
            # and says so.
            self.assertEqual([e["app_id"] for e in data["windows"]], ["mail", *TALK["members"]])
            self.assertEqual(left, ["Pair: Its Group is of the other layout; open it with its pin"])
            self.assertEqual(data["display"], "main")
            with self.assertRaisesRegex(ValueError, "pinned on another display"):
                restore.pinned_session(state, "ext", "talk")
        with tempfile.TemporaryDirectory() as directory, installed():
            state = self.state(directory, [main, talk], [{**TALK, "pending_layout": "stack"}])
            self.assertEqual([e["app_id"] for e in restore.pinned_session(state, "main")["windows"]], ["mail"])
            # Open all says why it opens nothing.
            with self.assertRaisesRegex(ValueError, "Finish the Group's layout change first; nothing was opened"):
                restore.pinned_session(state, "main", "talk")
        with tempfile.TemporaryDirectory() as directory, installed("chat"):
            state = self.state(directory, [talk], [TALK])
            with self.assertRaisesRegex(ValueError, "Not every app of this Group is installed"):
                restore.pinned_session(state, "main", "talk")
            self.assertIsNone(restore.pinned_session(state, "main"))

    def test_one_restore_of_a_closed_pinned_group_opens_every_app_as_the_group(self):
        ws = {"id": 1, "active_window_id": 1}
        live = [window(1, "firefox", 1)]
        launched = []

        def launch(desktop):
            launched.append(desktop.stem)
            live.append(window(10 + len(live), desktop.stem, 1 + max(w["layout"]["pos_in_scrolling_layout"][0] for w in live)))
        with tempfile.TemporaryDirectory() as directory, installed():
            data = restore.pinned_session(self.state(directory, [TALK_PIN], [TALK]), None, "talk")
            report, count = restore.restore(data, ws, list(live), [], launch, lambda: (ws, live),
                                            restore_actions(ws, live), wait=lambda _: None,
                                            pinned={"teams", "chatgpt", "chat"}, pinned_groups=[TALK_PIN],
                                            session="now", registered=[TALK])
        self.assertEqual((launched, count), (TALK["members"], 3))
        self.assertNotIn("manual recovery", " ".join(report))
        group = spaces.group_windows({"group_id": "talk", "members": TALK["members"], "session": None}, ws, live, "now", [TALK])
        self.assertEqual([w["app_id"] for w in group or []], TALK["members"])

    def open_group(self, live):
        """flow-recovery open-group talk, as the shell runs it, with ``live`` the windows open: its answer, the apps
        it launched and the pins after it."""
        ws = {"id": 1, "active_window_id": 1, "is_focused": True, "output": "eDP-1"}
        launched = []

        def run(args, **_kwargs):
            if "launch" in args:
                app = Path(args[-1]).stem
                launched.append(app)
                live.append(window(10 + len(live), app, 1 + max(w["layout"]["pos_in_scrolling_layout"][0] for w in live)))
            return Mock(returncode=0)
        with tempfile.TemporaryDirectory() as directory, installed():
            state = self.state(directory, [MAIL_PIN, TALK_PIN], [TALK])
            with patch.object(restore, "state_path", return_value=state / "session.json"), \
                    patch.object(sys, "argv", ["flow-recovery", "open-group", "talk"]), \
                    patch.object(spaces, "snapshot", side_effect=lambda: (ws, live)), \
                    patch.object(spaces, "command", side_effect=restore_actions(ws, live)), \
                    patch.object(spaces, "session_id", return_value="now"), \
                    patch.object(restore.subprocess, "run", side_effect=run), \
                    patch.object(restore, "focused_display", return_value=(None, set())), \
                    patch.object(restore.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as out:
                try:
                    restore.main()
                    answer = json.loads(out.getvalue())
                except ValueError as exc:  # what flow-recovery prints for it (restore's __main__)
                    answer = {"error": str(exc)}
            self.assertFalse((state / "session.json").exists())  # the saved session is neither read nor written
            return answer, launched, restore.pin_store.read(state / "spaces.json")[0]

    def test_the_open_group_command_opens_every_closed_app_in_one_run(self):
        # flow-recovery open-group, as the shell runs it for Open all, Super+number, the Desk card and Search:
        # under Flow's locks, the Group alone, beside the work that is open, and bound to its pin.
        live = [window(1, "firefox", 1)]
        answer, launched, pins = self.open_group(live)
        self.assertEqual(launched, TALK["members"])  # Mail, pinned too, is not opened
        self.assertEqual((answer["message"], answer["complete"]), ("Opened 3 of 3 apps.", True))
        talk = next(p for p in pins if p["id"] == "talk-pin")
        self.assertEqual((talk["session"], [next(w["app_id"] for w in live if w["id"] == i) for i in talk["window_ids"]]),
                         ("now", TALK["members"]))

    def test_the_open_group_command_never_takes_a_window_opened_for_something_else(self):
        # ChatGPT open on another workspace: restoring would take it into the Group as its ChatGPT. Nothing opens.
        answer, launched, pins = self.open_group([window(1, "firefox", 1), {**window(3, "chatgpt", 1), "workspace_id": 2}])
        self.assertEqual((answer["error"], launched), ("An app of this Group is open; open its other apps from Spaces", []))
        self.assertIsNone(next(p for p in pins if p["id"] == "talk-pin").get("session"))


class LoginTest(unittest.TestCase):
    """A login whose saved session is out of date: set aside, and the pinned spaces reopened."""

    def login(self, directory, pins, work=(), restored='{"message":"Restored 4 windows.","complete":true}', code=0,
              gone=(), seen=None):
        state = Path(directory) / "flow"
        state.mkdir()
        restore.group_store.write(state / "groups.json", [TALK])
        (state / "groups.initialized").touch()
        restore.pin_store.write(state / "spaces.json", pins, {})
        path = state / "session.json"
        stale = json.dumps({"version": 1, "windows": [{"app_id": "firefox", "column": 1}]})
        path.write_text(stale)  # no session.json.current: saving stopped after it was written
        run = Mock(return_value=Mock(returncode=code, stdout=restored),
                   side_effect=seen and (lambda *a, **k: seen("run") or run.return_value))
        write = restore.write_snapshot
        with patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}), installed(*gone), \
                patch.object(restore, "write_snapshot", side_effect=lambda *a: (seen and seen("write"), write(*a))[1]), \
                patch.object(spaces, "session_id", return_value="login"), \
                patch.object(spaces, "snapshot", return_value=({"id": 1, "output": "eDP-1"}, [])), \
                patch.object(restore, "focused_display", return_value=(None, set())), \
                patch.object(restore, "under_way_long_enough", return_value=work is None or bool(work)), \
                patch.object(restore, "work_under_way", return_value=None if work is None else list(work)), \
                patch.object(restore.subprocess, "run", run):
            answer = restore.automatic("auto-start", path)
        aside = sorted(state.glob("session-before-automatic-recovery-*.json"))
        return answer, run, path, stale, aside

    def test_a_stale_session_is_set_aside_and_the_pinned_spaces_are_reopened(self):
        with tempfile.TemporaryDirectory() as directory:
            answer, run, path, stale, aside = self.login(directory, [MAIL_PIN, TALK_PIN])
            self.assertNotIn("error", answer)
            self.assertEqual([p.read_text() for p in aside], [stale])  # the session itself is kept
            self.assertEqual((answer["set_aside"], answer["pinned"]), (str(aside[0]), True))
            self.assertIn("only the pinned spaces were reopened", answer["message"])
            run.assert_called_once()  # the restore, of the pinned spaces
            self.assertEqual([e["app_id"] for e in json.loads(path.read_text())["windows"]], ["mail", *TALK["members"]])
            self.assertTrue(restore.current_mark(path).exists())

    def test_pinned_spaces_that_do_not_all_open_never_pause_saving(self):
        # The saved session is kept aside, so a pause protects nothing: saving goes on from what did open, and the
        # answer says what did not (no error, so the shell does not pause either).
        for restored, code in (('{"message":"Restored 3 windows. teams: did not open","complete":false}', 0),
                               ('{"error":"Workspace changed; session recovery stopped"}', 1), ("Traceback", 1)):
            with self.subTest(restored=restored), tempfile.TemporaryDirectory() as directory:
                # Mail is gone too: what was left out before the restore is said with what it did not open.
                answer, run, path, stale, aside = self.login(directory, [MAIL_PIN, TALK_PIN], restored=restored, code=code,
                                                             gone=("mail",))
                self.assertNotIn("error", answer)
                self.assertEqual((answer["pinned"], answer["complete"]), (True, False))
                self.assertIn("Not every pinned space opened", answer["notices"][0])
                self.assertEqual(answer["notices"][1:], ["Mail: Not installed"])
                marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
                self.assertEqual(marker.read_text(), "ready")
                self.assertEqual([p.read_text() for p in aside], [stale])

    def test_a_pin_left_out_at_login_is_said_and_never_pauses_saving(self):
        # Mail is no longer installed: the Group still opens, and the answer says Mail did not and why.
        with tempfile.TemporaryDirectory() as directory:
            answer, run, path, stale, aside = self.login(directory, [MAIL_PIN, TALK_PIN], gone=("mail",))
            run.assert_called_once()
            self.assertEqual([e["app_id"] for e in json.loads(path.read_text())["windows"]], TALK["members"])
            self.assertEqual((answer["pinned"], answer["complete"]), (True, False))
            self.assertEqual(answer["notices"], ["Mail: Not installed"])
            marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
            self.assertEqual(marker.read_text(), "ready")

    def test_pins_none_of_which_can_open_are_said(self):
        # The one pinned app uninstalled: nothing opens, the session is set aside as before, and Settings says why.
        with tempfile.TemporaryDirectory() as directory:
            answer, run, path, stale, aside = self.login(directory, [MAIL_PIN], gone=("mail",))
            run.assert_not_called()
            self.assertNotIn("pinned", answer)
            self.assertEqual((answer["notices"], [p.read_text() for p in aside]), (["Mail: Not installed"], [stale]))
            self.assertIn("it was not reopened", answer["message"])

    def test_the_pinned_spaces_are_written_under_flows_locks_and_saving_is_on_while_they_open(self):
        # The pins and Groups read, and session.json written, as one: an action running meanwhile waits. And a
        # restore killed half way leaves saving on, as it will after it: the saved session is aside, not at risk.
        seen = []

        def check(step):
            state = Path(directory) / "flow"
            if step == "write":
                with (state / "spaces.lock").open("a") as held:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                marker = next(p for p in Path(directory).glob("flow-recovery-*") if p.suffix != ".lock")
                seen.append(marker.read_text())
            seen.append(step)
        with tempfile.TemporaryDirectory() as directory:
            self.login(directory, [MAIL_PIN, TALK_PIN], seen=check)
        self.assertEqual(seen[:3], ["write", "ready", "run"])

    def test_with_no_pins_or_with_work_open_nothing_is_reopened_as_before(self):
        # Work open, or Niri's windows unreadable (which may hide work): nothing opens into it.
        for pins, work in (([], ()), ([MAIL_PIN, TALK_PIN], ("foot",)), ([MAIL_PIN, TALK_PIN], None)):
            with self.subTest(pins=len(pins), work=work), tempfile.TemporaryDirectory() as directory:
                answer, run, path, stale, aside = self.login(directory, pins, work)
                run.assert_not_called()
                self.assertNotIn("pinned", answer)
                self.assertEqual(([p.read_text() for p in aside], path.exists()), ([stale], False))
                self.assertIn("it was not reopened", answer["message"])


class GuestSmokeTest(unittest.TestCase):
    def test_each_guest_neutralisation_finds_its_text_once(self):
        # Else the guest's neutralised run fails at its start, proving nothing about the step it is for.
        for what, (name, old, new) in keep_work_smoke.NEUTRALISE.items():
            with self.subTest(what=what):
                self.assertEqual((Path(__file__).parents[1] / "session" / name).read_text().count(old), 1)


class SpacesTest(unittest.TestCase):
    def setUp(self):
        self.ws = {"id": 1, "active_window_id": 1}
        self.windows = [window(1, "firefox", 1)]
        self.groups = [json.loads(json.dumps(TALK))]

    def test_a_closed_pinned_group_asks_for_all_its_apps_to_open(self):
        # Super+number, its Desk card, Search: every app of it opens at once, not one click per app.
        pin = dict(TALK_PIN)
        with installed(), patch.object(spaces, "command") as command:
            with self.assertRaises(spaces.GroupClosed) as raised:
                spaces.run([pin], "focus", "talk-pin", self.ws, self.windows, "now", self.groups)
            # One app of it open, even on another workspace: Open all would take that window into the Group (a
            # one-record app's restore adopts any window of it), so its apps open one at a time.
            with self.assertRaisesRegex(ValueError, r"closed; open it from Spaces \(Open missing app\)"):
                spaces.run([pin], "focus", "talk-pin", self.ws, self.windows + [window(3, "chatgpt", 2)], "now", self.groups)
            command.assert_not_called()
        self.assertEqual(spaces.error_answer(raised.exception),
                         {"error": "Opening the Group's apps", "open_group": "talk", "pin": "talk-pin"})
        with installed("chat"), self.assertRaisesRegex(ValueError, "not installed; unpin it"):
            spaces.run([pin], "focus", "talk-pin", self.ws, self.windows, "now", self.groups)

    def test_a_pin_whose_app_is_gone_says_not_installed(self):
        with installed("gone"):
            pins = spaces.run([dict(MAIL_PIN), {"id": "g", "label": "Gone", "app_id": "gone"}, dict(TALK_PIN)],
                              "refresh", None, self.ws, self.windows, "now", self.groups)
        self.assertEqual([(p["id"], p["available"], p["installed"]) for p in pins],
                         [("mail-pin", False, True), ("g", False, False), ("talk-pin", False, True)])
        with installed("firefox"):  # open is installed, whatever the desktop entry says
            pins = spaces.run([{"id": "f", "app_id": "firefox"}], "refresh", None, self.ws, self.windows, "now", [])
        self.assertEqual((pins[0]["available"], pins[0]["installed"]), (True, True))

    def test_only_a_group_with_an_app_closed_says_closed(self):
        # Every app open but out of order (or elsewhere): unavailable, not closed, so nothing offers Open all.
        apart = [window(1, "firefox", 1), window(4, "chat", 2), window(3, "chatgpt", 3), window(2, "teams", 4)]
        with installed():
            (pin,) = spaces.run([dict(TALK_PIN)], "refresh", None, self.ws, self.windows, "now", self.groups)
            self.assertEqual((pin["available"], pin["closed"]), (False, True))
            (pin,) = spaces.run([dict(TALK_PIN)], "refresh", None, self.ws, apart, "now", self.groups)
            self.assertEqual((pin["available"], pin["closed"]), (False, False))
            (pin,) = spaces.run([dict(TALK_PIN)], "refresh", None, self.ws, self.windows + [window(3, "chatgpt", 2)],
                                "now", self.groups)
            self.assertEqual((pin["available"], pin["closed"]), (False, False))  # one app open elsewhere: not closed
            (pin,) = spaces.run([dict(MAIL_PIN)], "refresh", None, self.ws, self.windows, "now", self.groups)
            self.assertFalse(pin["closed"])

    def test_a_group_with_every_app_closed_offers_open_all_and_forget(self):
        with installed():
            (entry,) = spaces.incomplete_groups(self.ws, self.windows, self.groups, [TALK_PIN])
            self.assertEqual((entry["can_open_all"], entry["can_forget_group"], entry["can_open"]), (True, True, True))
            (entry,) = spaces.incomplete_groups(self.ws, self.windows + [window(3, "chatgpt", 2)], self.groups, [])
            self.assertEqual((entry["can_open_all"], entry["can_forget_group"], entry["can_open"]), (False, False, True))
        with installed("chat"):
            (entry,) = spaces.incomplete_groups(self.ws, self.windows, self.groups, [])
        self.assertEqual((entry["can_open_all"], entry["can_open"], entry["status"]), (False, False, "Not installed: chat."))

    def test_a_group_whose_bound_windows_closed_offers_no_open_all_with_an_app_of_it_open(self):
        # In the Niri session that bound it, every member counts as closed once its bound window is gone, though a
        # ChatGPT window opened since is open: Open all would take that window into the Group.
        bound = [{**TALK, "bound": {"session": "now", "windows": {"teams": 90, "chatgpt": 91, "chat": 92}}}]
        with installed(), patch.object(spaces, "SESSION", "now"):
            (entry,) = spaces.incomplete_groups(self.ws, self.windows + [window(3, "chatgpt", 2)], bound, [TALK_PIN])
        self.assertEqual((entry["can_open_all"], entry["can_forget_group"]), (False, False))
        self.assertEqual(entry["status"], "A window of a Group app is open outside the Group; open the others one at a time.")

    def test_forget_group_removes_the_group_and_its_pin_only_with_its_apps_closed(self):
        pins = [dict(MAIL_PIN), dict(TALK_PIN)]
        with installed(), patch.object(spaces, "command"):
            with self.assertRaisesRegex(ValueError, "dissolve it instead"):
                spaces.run(pins, "forget-group", "talk", self.ws, self.windows + [window(3, "chat", 2)], "now", self.groups)
            self.assertEqual((len(self.groups), len(pins)), (1, 2))
            spaces.run(pins, "forget-group", "talk", self.ws, self.windows, "now", self.groups)
        self.assertEqual((self.groups, [p["id"] for p in pins]), ([], ["mail-pin"]))


class PutBackTest(unittest.TestCase):
    """A guest smoke's put-back after a reboot keeps the user's mark, so their next login reopens their session."""

    def test_a_put_back_in_a_new_niri_session_keeps_the_mark_and_says_why_saving_is_paused(self):
        with tempfile.TemporaryDirectory() as directory:
            home, run_dir, runtime = (Path(directory) / name for name in ("state", "run", "runtime"))
            for folder in (home, run_dir / "backup" / "flow", runtime):
                folder.mkdir(parents=True)
            for folder in (home, run_dir / "backup" / "flow"):
                (folder / "session.json").write_text('{"version": 1, "windows": []}')
                (folder / smoke.CURRENT).write_text("")
            (run_dir / "backup" / "flow-settings.ini").write_text("[General]\n")
            settings = Path(directory) / "flow-settings.ini"
            settings.write_text("[General]\n")
            smoke.write_record(run_dir, {"phase": "checked", "state": str(home), "state_existed": True,
                                         "settings": str(settings), "settings_existed": True, "entries": [],
                                         "markers": [], "boot": "before", "session": "before the reboot"})
            with patch.object(smoke, "test_windows", return_value=[]), patch.object(smoke, "stop_shell"), \
                    patch.object(smoke, "runtime", return_value=runtime), \
                    patch.object(smoke, "boot_id", return_value="after"), \
                    patch.object(smoke, "niri_session", return_value="after the reboot"), \
                    patch.object(smoke.subprocess, "run"), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(smoke.put_back(run_dir), {"result": "put back"})
            self.assertTrue((home / smoke.CURRENT).exists())
            marker = next(runtime.glob("flow-recovery-*"))
            self.assertEqual(marker.read_text(), "blocked\n" + smoke.PUT_BACK_PAUSE)


class ShellTest(unittest.TestCase):
    """The shell's side, read from its source (there is no QML harness; see test_shell_autosave). The guest run
    shows each on screen: docs/screenshots/2026-12-15-keep-work."""

    def test_a_pause_is_kept_in_view_in_the_island_and_quick_settings_with_the_way_back(self):
        self.assertIn("readonly property bool savingPaused: recoveryAnswered && recoveryPreferences.sessionRecovery && autoRecoveryBlocked", SHELL)
        island = SHELL[SHELL.index("id: islandSavingPaused"):][:900]
        self.assertIn("visible: root.savingPaused", island)
        self.assertIn("onClicked: root.quickSettingsOpen = true", island)
        quick = SHELL[SHELL.index("id: savingPausedRow"):][:1800]
        self.assertIn("visible: root.savingPaused", quick)
        self.assertIn("onClicked: root.startSaveSession(true)", quick)
        self.assertIn("onClicked: root.showSavingPause()", quick)
        quick_settings = SHELL.index("id: quickSettingsWindow")
        self.assertLess(SHELL.index("id: savingPausedRow"), SHELL.index("id: networkRow", quick_settings))  # at the top
        # Known only once this start's recovery answered: before it, autoRecoveryBlocked is true by default.
        self.assertIn('if (["auto-start", "auto-seen"].includes(recoveryProcess.command[1])) root.recoveryAnswered = true', SHELL)

    def test_log_out_restart_and_power_off_say_a_pause_in_the_confirmation(self):
        self.assertIn('readonly property bool searchEndsSession: savingPaused && !searchChoiceWaits\n'
                      '        && ["logout", "restart", "poweroff"].includes((searchMatches[searchIndex] || {}).value)', SHELL)
        self.assertIn('readonly property string searchFooterText: searchEndsSession ? "Saving is paused: what is open now '
                      'won’t come back. Choose Save session first."', SHELL)

    def test_a_closed_pinned_group_opens_all_its_apps_then_its_pin(self):
        self.assertIn("} else if (result.error && result.open_group) {\n"
                      "                        // A pinned Group with an app closed: all of them open, then the pin is focused.\n"
                      "                        Qt.callLater(function() { root.openGroup(result.open_group, result.pin) })", SHELL)
        self.assertIn('recoveryProcess.command = ["flow-recovery", "open-group", groupId]', SHELL)
        # Focused only when every app came, and once flow-recovery has ended (spaceAction refuses while it runs).
        self.assertIn('if (!result.error && result.complete && pin) { root.openGroupFocus = pin; Qt.callLater(root.focusOpenedGroup) }', SHELL)
        self.assertIn("if (root.openGroupFocus) Qt.callLater(root.focusOpenedGroup)\n", SHELL)
        # Space actions held back while it ran are drained after it too, not dropped when a pin is to be focused.
        self.assertIn("            if (root.pendingSpaceActions.length) Qt.callLater(root.drainSpaceActions)\n        }", SHELL)
        self.assertIn("if (!openGroupFocus || recoveryProcess.running) return", SHELL)
        # A Super+number chosen while the Group opened wins: the pin is not focused over it, and the focus that does
        # run starts at once, so the answer read next is its own (else another's answer would clear openGroupOpened).
        self.assertIn("        if (pendingSpaceActions.length || spacesProcess.running) return\n"
                      "        openGroupOpened = pin\n        spaceAction(\"focus\", pin)", SHELL)

    def test_a_group_still_closed_after_open_all_is_said_and_never_opened_again(self):
        # An app whose window never came: focusing the pin finds the Group closed again. That is said; opening it
        # again would launch the apps that did come once more, and again at each answer.
        self.assertIn("if (result.error && result.open_group && opened && result.pin === opened) {\n"
                      '                        root.showToast("Not every app of this Group opened")\n'
                      "                    } else if (result.error && result.open_group) {", SHELL)
        self.assertIn("const opened = root.openGroupOpened\n                    root.openGroupOpened = \"\"", SHELL)
        card = SHELL[SHELL.index("id: openGroupAll"):][:700]
        self.assertIn("visible: !!modelData.can_open_all", card)
        self.assertIn('onClicked: root.openGroup(modelData.id, "")', card)
        forget = SHELL[SHELL.index("id: forgetGroup\n"):][:700]
        self.assertIn("visible: !!modelData.can_forget_group", forget)
        self.assertIn('onClicked: root.spaceAction("forget-group", modelData.id)', forget)

    def test_the_desk_never_says_the_work_is_where_it_was_left_while_saving_is_paused(self):
        self.assertIn('text: root.savingPaused ? "Your tools are here. Saving is paused, so what is open now won’t come back '
                      'after a log out."\n                            : "Your tools are here. Your work is right where you left it."', SHELL)

    def test_a_stale_pin_says_not_installed_with_unpin_beside_it(self):
        self.assertIn('modelData.installed === false ? "Not installed"', SHELL)
        # Open all only on a Group with an app closed; one open elsewhere or apart is unavailable.
        self.assertIn(': modelData.closed ? "Closed · Open all" : modelData.kind === "group" ? "Unavailable" : "Open")', SHELL)
        unpin = SHELL[SHELL.index("id: staleUnpinButton"):][:500]
        self.assertIn("visible: !root.editPins && modelData.installed === false", unpin)
        self.assertIn('onClicked: root.spaceAction("unpin", modelData.id)', unpin)


if __name__ == "__main__":
    unittest.main()
