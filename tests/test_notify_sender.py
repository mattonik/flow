"""A notification's sender to its window (session/notify_sender.py), the notifications not yet seen, the controller's
``{"unread": ...}``, and ``flow-spaces focus-sender``, which a click on a notification runs."""
import contextlib
import fcntl
import io
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
sys.path.append(str(Path(__file__).parent))  # after session/: tests/pin_store.py is a smoke, not the module
import flow_controller  # noqa: E402
import notify_sender  # noqa: E402
import spaces  # noqa: E402
from test_flow_controller import ControllerCase, window as controller_window  # noqa: E402
from test_system_panels import SHELL, block_at, component, function_body, own, panel  # noqa: E402

TEAMS = "chrome-teams.microsoft.com__-Default"
CHATGPT = "chrome-chatgpt.com__-Default"
MESSAGES = "chrome-messages.google.com__web_-Default"
CHROMIUM_PID = 500  # one process for Chromium's three web apps and its browser windows (ADR-0022)


def window(ident, app_id, pid, workspace=1, column=1, focused=False, stamp=0):
    return {"id": ident, "app_id": app_id, "title": app_id, "pid": pid, "workspace_id": workspace,
            "is_floating": False, "is_focused": focused, "focus_timestamp": {"secs": stamp, "nanos": 0},
            "layout": {"pos_in_scrolling_layout": [column, 1]}}


def sender(ident=1, app_name="", desktop_entry="", pid=None, body=""):
    return {"id": ident, "app_name": app_name, "desktop_entry": desktop_entry, "pid": pid, "body": body}


# What Chromium 157 sent in the guest (docs/IMPLEMENTATION_STATUS.md, *Notifications to their place*): no app name, an
# empty desktop-entry hint and no sender-pid, whichever web app sent it; the page's origin, with its port, is the first
# line of the body.
def chromium(host, text="Ada: are you free?", ident=1):
    return sender(ident, "", "", None, f"{host}:443\n\n{text}")


TRIAL = [window(1, "flow-figma", 300, column=1, focused=True, stamp=50),
         window(2, "firefox", 200, column=2, stamp=40),
         window(3, TEAMS, CHROMIUM_PID, column=3, stamp=30),
         window(4, CHATGPT, CHROMIUM_PID, column=4, stamp=20),
         window(5, MESSAGES, CHROMIUM_PID, column=5, stamp=10)]


class ResolveTest(unittest.TestCase):
    def test_a_web_app_is_found_by_its_pages_origin_though_it_shares_chromiums_process_and_entry(self):
        for host, ident in (("teams.microsoft.com", 3), ("chatgpt.com", 4), ("messages.google.com", 5)):
            with self.subTest(host=host):
                self.assertEqual(notify_sender.resolve(chromium(host), TRIAL), (TRIAL[ident - 1], "found"))
        # A host is the whole host: chat.com isn't chatgpt.com, nor chat.com.au.
        others = [window(6, "chrome-chatgpt.com__-Default", CHROMIUM_PID), window(7, "chrome-chat.com.au__-Default", CHROMIUM_PID)]
        self.assertEqual(notify_sender.resolve(chromium("chat.com"), others), (None, "none"))
        # Chromium's pid (were it sent) names all three web apps: on its own it decides nothing.
        found, how = notify_sender.resolve(sender(pid=CHROMIUM_PID), TRIAL)
        self.assertEqual((found, how), (None, "ambiguous"))

    def test_the_origin_is_only_a_bare_host_on_the_first_line_before_a_blank_one(self):
        for body, host in (("teams.microsoft.com\n\nhi", "teams.microsoft.com"), ("chatgpt.com", "chatgpt.com"),
                           ("https://Teams.Microsoft.com/\n\nhi", "teams.microsoft.com"),
                           ("localhost.test:8000\n\nhi", "localhost.test"),
                           ("teams.microsoft.com\nhi", ""), ("Ada wrote\n\nhi", ""), ("", ""), (None, "")):
            with self.subTest(body=body):
                self.assertEqual(notify_sender.origin({"body": body}), host)

    def test_a_page_with_no_web_app_window_has_no_window_chromium_names_nothing_else(self):
        windows = TRIAL[:2] + [window(6, "chromium-browser", CHROMIUM_PID, column=6)] + TRIAL[2:]
        self.assertEqual(notify_sender.resolve(chromium("example.org"), windows), (None, "none"))
        # A Chromium that names its entry (CHROME_DESKTOP set) goes to the browser window.
        named = {**chromium("example.org"), "desktop_entry": "chromium-browser"}
        self.assertEqual(notify_sender.resolve(named, windows), (windows[2], "found"))

    def test_the_senders_process_tells_two_profiles_of_one_browser_apart(self):
        # Figma's Firefox (its own profile and app ID, flow-figma) names Firefox's entry like the browser place, and
        # sends its own pid.
        figma = sender(app_name="Firefox", desktop_entry="firefox", pid=300, body="figma.com\n\nComment")
        self.assertEqual(notify_sender.resolve(figma, TRIAL), (TRIAL[0], "found"))
        browser = sender(app_name="Firefox", desktop_entry="firefox", pid=200)
        self.assertEqual(notify_sender.resolve(browser, TRIAL), (TRIAL[1], "found"))
        # Without a pid, the entry decides.
        self.assertEqual(notify_sender.resolve(sender(desktop_entry="firefox.desktop"), TRIAL), (TRIAL[1], "found"))

    def test_any_app_by_its_entry_or_its_name(self):
        windows = [window(1, "org.gnome.Nautilus", 10), window(2, "foot", 11)]
        self.assertEqual(notify_sender.resolve(sender(desktop_entry="org.gnome.Nautilus"), windows)[0], windows[0])
        self.assertEqual(notify_sender.resolve(sender(app_name="foot"), windows)[0], windows[1])
        name_of = {"org.gnome.Nautilus": "Files", "foot": "Foot"}.get
        self.assertEqual(notify_sender.resolve(sender(app_name="Files"), windows, name_of)[0], windows[0])
        self.assertEqual(notify_sender.resolve(sender(app_name="Files"), windows), (None, "none"))

    def test_duplicate_windows_of_the_app_go_to_the_one_focused_last(self):
        windows = [window(1, "foot", 10, stamp=5), window(2, "foot", 11, stamp=9), window(3, "foot", 12, stamp=1)]
        self.assertEqual(notify_sender.resolve(sender(desktop_entry="foot"), windows), (windows[1], "chosen"))
        windows[2]["is_focused"] = True  # focused now, whatever the stamps say
        self.assertEqual(notify_sender.resolve(sender(desktop_entry="foot"), windows), (windows[2], "chosen"))
        # The sender's own process narrows it first.
        self.assertEqual(notify_sender.resolve(sender(desktop_entry="foot", pid=10), windows), (windows[0], "found"))

    def test_no_window_moves_nothing(self):
        for who in (sender(app_name="Slack", desktop_entry="slack", pid=999), chromium("slack.com"), sender()):
            with self.subTest(who=who):
                self.assertEqual(notify_sender.resolve(who, TRIAL), (None, "none"))
        self.assertEqual(notify_sender.resolve(chromium("teams.microsoft.com"), []), (None, "none"))


class UnreadTest(unittest.TestCase):
    def test_new_notifications_are_unread_by_their_window_until_the_app_is_focused(self):
        unread = notify_sender.Unread()
        changed = unread.sync([chromium("teams.microsoft.com", ident=1), chromium("teams.microsoft.com", ident=2),
                               chromium("messages.google.com", ident=3)], windows=TRIAL)
        self.assertTrue(changed)
        self.assertEqual(unread.counts(TRIAL), {"3": 2, "5": 1})
        focused = [{**w, "is_focused": w["id"] == 3} for w in TRIAL]
        self.assertTrue(unread.seen(focused))
        self.assertEqual(unread.counts(focused), {"5": 1})
        self.assertFalse(unread.seen(focused))  # nothing more to drop

    def test_one_arriving_while_its_app_is_focused_is_seen_at_once(self):
        unread = notify_sender.Unread()
        focused = [{**w, "is_focused": w["id"] == 4} for w in TRIAL]
        unread.sync([chromium("chatgpt.com")], windows=focused)
        self.assertEqual(unread.counts(focused), {})
        # No window focused (Desk or Overview holds the keyboard): unread.
        nobody = [{**w, "is_focused": False} for w in TRIAL]
        unread.sync([chromium("chatgpt.com"), chromium("chatgpt.com", ident=2)], windows=nobody)
        self.assertEqual(unread.counts(nobody), {"4": 1})

    def test_dismissed_ones_go_seen_ones_stay_seen_and_a_replaced_one_is_unread_again(self):
        unread = notify_sender.Unread()
        rows = [chromium("teams.microsoft.com", ident=1), chromium("messages.google.com", ident=2)]
        unread.sync(rows, windows=TRIAL)
        unread.sync(rows[1:], windows=TRIAL)  # 1 dismissed
        self.assertEqual(unread.counts(TRIAL), {"5": 1})
        focused = [{**w, "is_focused": w["id"] == 5} for w in TRIAL]
        unread.seen(focused)
        unread.sync(rows[1:], windows=TRIAL)  # sent again unchanged (another one went): still seen
        self.assertEqual(unread.counts(TRIAL), {})
        unread.sync([chromium("messages.google.com", "Bo: and now?", ident=2)], renewed=[2], windows=TRIAL)
        self.assertEqual(unread.counts(TRIAL), {"5": 1})

    def test_one_with_no_window_shows_nowhere_until_its_window_opens(self):
        unread = notify_sender.Unread()
        unread.sync([chromium("teams.microsoft.com")], windows=TRIAL[:2])
        self.assertEqual(unread.counts(TRIAL[:2]), {})
        self.assertEqual(unread.counts(TRIAL), {"3": 1})

    def test_rows_that_are_not_notifications_are_ignored_and_the_count_is_bounded(self):
        unread = notify_sender.Unread()
        unread.sync([None, {"id": "x"}, {"id": True}, *[chromium("chatgpt.com", ident=i) for i in range(150)]],
                    windows=TRIAL)
        self.assertEqual(len(unread.senders), notify_sender.MAX_UNREAD)
        self.assertEqual(min(unread.senders), 50)  # the oldest went


class ControllerUnreadTest(ControllerCase):
    def setUp(self):
        super().setUp()
        self.niri.windows = [{**controller_window(7, "Figma", 1), "app_id": "flow-figma"},
                             {**controller_window(8, "Teams", 2), "app_id": TEAMS, "is_focused": False}]

    def unread(self, seen):
        return [m["unread"] for m in seen if "unread" in m]

    def test_a_watcher_gets_the_unread_windows_and_each_change(self):
        seen = self.watching()
        self.assertEqual(self.unread(seen)[-1], {})  # the current one, when it starts watching
        self.ask({"notifications": [chromium("teams.microsoft.com", ident=4)], "renewed": []})
        self.wait_until(lambda seen: {"8": 1} in self.unread(seen))
        self.ask({"notifications": [chromium("teams.microsoft.com", ident=4), chromium("teams.microsoft.com", ident=5)]})
        self.wait_until(lambda seen: {"8": 2} in self.unread(seen))
        # Going to Teams clears them.
        self.niri.send({"WindowFocusChanged": {"id": 8}})
        self.wait_until(lambda seen: {} in self.unread(seen))
        # A third arrives while Teams has the focus: never unread. Then one replaced while Figma has it: unread again.
        rows = [chromium("teams.microsoft.com", ident=n) for n in (4, 5, 6)]
        self.ask({"notifications": rows})
        self.assertEqual(self.unread(self.messages(0.2)), [])
        self.niri.send({"WindowFocusChanged": {"id": 7}})
        self.messages(0.1)
        self.ask({"notifications": rows, "renewed": [6]})
        self.wait_until(lambda seen: {"8": 1} in self.unread(seen))
        self.ask({"notifications": rows[:2]})  # 6 dismissed
        self.wait_until(lambda seen: {} in self.unread(seen))

    def test_only_the_app_the_focus_rests_on_is_seen(self):
        # A notification from each of the Group's apps; a Flow action focuses its ends, then ChatGPT.
        self.niri.windows += [{**controller_window(9, "ChatGPT", 2), "app_id": CHATGPT, "is_focused": False},
                              {**controller_window(10, "Messages", 2), "app_id": MESSAGES, "is_focused": False}]
        self.watching()
        self.ask({"notifications": [chromium("teams.microsoft.com", ident=1), chromium("chatgpt.com", ident=2),
                                    chromium("messages.google.com", ident=3)]})
        self.wait_until(lambda seen: {"8": 1, "9": 1, "10": 1} in self.unread(seen))
        for ident in (8, 10, 9):
            self.niri.send({"WindowFocusChanged": {"id": ident}})
        seen = self.wait_until(lambda seen: {"8": 1, "10": 1} in self.unread(seen))
        self.assertNotIn({"10": 1}, self.unread(seen))
        self.assertNotIn({"8": 1}, self.unread(seen))
        self.assertEqual(self.unread(self.messages(flow_controller.SEEN_REST + 0.2)), [])

    def test_no_app_is_seen_while_a_flow_action_runs(self):
        self.watching()
        self.ask({"notifications": [chromium("teams.microsoft.com")]})
        self.wait_until(lambda seen: {"8": 1} in self.unread(seen))
        with (self.controller.state_dir / "session.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.niri.send({"WindowFocusChanged": {"id": 8}})
            self.assertEqual(self.unread(self.messages(flow_controller.SEEN_REST + 0.3)), [])
        self.wait_until(lambda seen: {} in self.unread(seen))  # Teams still has the focus once the action is done

    def test_a_window_opening_or_closing_moves_the_dot(self):
        self.watching()
        self.ask({"notifications": [chromium("chatgpt.com")]})  # no ChatGPT window yet: no dot
        self.assertEqual(self.unread(self.messages(0.2)), [])
        chat = {**controller_window(9, "ChatGPT", 2), "app_id": CHATGPT, "is_focused": False}
        self.niri.windows.append(chat)
        self.niri.send({"WindowOpenedOrChanged": {"window": chat}})
        self.wait_until(lambda seen: {"9": 1} in self.unread(seen))
        self.niri.windows.remove(chat)
        self.niri.send({"WindowClosed": {"id": 9}})
        self.wait_until(lambda seen: {} in self.unread(seen))

    def test_a_late_watcher_gets_the_current_count(self):
        self.watching()
        self.ask({"notifications": [chromium("teams.microsoft.com")]})
        self.wait_until(lambda seen: {"8": 1} in self.unread(seen))
        other = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(other.close)
        other.connect(str(flow_controller.socket_path()))
        other.sendall(b'{"watch": true}\n')
        other.settimeout(0)
        received = b""
        for _ in range(200):
            self.messages(0.01)
            try:
                received += other.recv(1 << 20)
            except BlockingIOError:
                pass
            if b'"unread"' in received:
                break
        self.assertIn({"unread": {"8": 1}}, [json.loads(line) for line in received.split(b"\n") if line])


class FocusSenderTest(unittest.TestCase):
    """flow-spaces focus-sender: Figma's place on workspace 1, a side-by-side Group of the three web apps on 2."""

    GROUP = {"id": "g", "label": "Chat", "members": [TEAMS, CHATGPT, MESSAGES], "layout": "side-by-side",
             "ratios": [0.43, 0.24, 0.33]}

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.state = Path(self.directory.name)
        (self.state / "groups.initialized").touch()
        (self.state / "groups.json").write_text(json.dumps({"version": 1, "groups": [self.GROUP]}))
        self.outputs = {"Virtual-1": {"make": "Red Hat, Inc.", "model": "QEMU Monitor", "serial": None,
                                      "logical": {"width": 1280, "height": 800}}}
        self.workspaces = [{"id": 1, "output": "Virtual-1", "is_active": True, "is_focused": True, "active_window_id": 1},
                           {"id": 2, "output": "Virtual-1", "is_active": False, "is_focused": False, "active_window_id": 3}]
        self.windows = [window(1, "flow-figma", 300, workspace=1, column=1, focused=True),
                        window(3, TEAMS, CHROMIUM_PID, workspace=2, column=1),
                        window(4, CHATGPT, CHROMIUM_PID, workspace=2, column=2),
                        window(5, MESSAGES, CHROMIUM_PID, workspace=2, column=3)]
        self.actions = []

    def focused(self):
        return next(w for w in self.workspaces if w["is_focused"]), self.windows

    def niri(self, *args):
        self.actions.append(args)
        if args[:2] == ("action", "focus-window"):
            target = next(w for w in self.windows if w["id"] == int(args[-1]))
            for ws in self.workspaces:
                ws["is_focused"] = ws["is_active"] = ws["id"] == target["workspace_id"]
                if ws["is_focused"]:
                    ws["active_window_id"] = target["id"]
            for w in self.windows:
                w["is_focused"] = w["id"] == target["id"]
        return ""

    def invoke(self, *args):
        with patch.object(sys, "argv", ["flow-spaces", *args]), \
             patch.object(spaces, "snapshot", side_effect=self.focused), \
             patch.object(spaces, "display_state", side_effect=lambda: (self.outputs, self.workspaces)), \
             patch.object(spaces, "full_state", side_effect=lambda: (*spaces.snapshot(), *spaces.display_state())), \
             patch.object(spaces, "session_id", return_value="session"), \
             patch.object(spaces, "app_name", return_value=None), \
             patch.object(spaces, "command", side_effect=self.niri), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            spaces.run_locked(self.state)
        return json.loads(output.getvalue())

    def focus_calls(self):
        return [int(a[-1]) for a in self.actions if a[:2] == ("action", "focus-window")]

    def test_a_click_goes_to_the_group_on_its_workspace_with_the_whole_group_in_view(self):
        result = self.invoke("focus-sender", json.dumps(chromium("chatgpt.com")))
        # Niri's focus-window takes the view to workspace 2 at ChatGPT; then the Group's ends, then ChatGPT again.
        self.assertEqual(self.focus_calls(), [4, 3, 5, 4])
        self.assertIn(("action", "close-overview"), self.actions)
        self.assertEqual(self.focused()[0]["id"], 2)
        self.assertEqual(next(w["id"] for w in self.windows if w["is_focused"]), 4)
        self.assertEqual(result["action"], "focus-sender")
        self.assertEqual(json.loads((self.state / "groups.json").read_text())["groups"][0]["last_focused_app"], CHATGPT)

    def test_on_the_focused_workspace_it_only_brings_the_group_into_view(self):
        self.workspaces[0]["is_focused"] = self.workspaces[0]["is_active"] = False
        self.workspaces[1]["is_focused"] = self.workspaces[1]["is_active"] = True
        self.invoke("focus-sender", json.dumps(chromium("teams.microsoft.com")))
        self.assertEqual(self.focus_calls(), [5, 3])  # the far end, then Teams (the near end) last
        # From Teams, Messages: the Group remembers Messages, though Niri's active window was Teams when it began.
        self.actions.clear()
        self.invoke("focus-sender", json.dumps(chromium("messages.google.com")))
        self.assertEqual(self.focus_calls(), [3, 5])
        self.assertEqual(json.loads((self.state / "groups.json").read_text())["groups"][0]["last_focused_app"], MESSAGES)

    def test_focus_taken_elsewhere_on_the_way_stops_it(self):
        moves = self.niri

        def niri(*args):
            if args[:2] == ("action", "focus-window") and str(args[-1]) == "4":
                self.actions.append(args)  # another client took the focus back: the view stays on workspace 1
                return ""
            return moves(*args)
        self.niri = niri
        with self.assertRaisesRegex(ValueError, "Focus changed"):
            self.invoke("focus-sender", json.dumps(chromium("chatgpt.com")))
        self.assertEqual(self.focus_calls(), [4])

    def test_a_single_app_place_is_focused_once(self):
        figma = sender(app_name="Firefox", desktop_entry="firefox", pid=300)
        self.workspaces[0]["is_focused"] = False
        self.workspaces[1]["is_focused"] = True
        self.invoke("focus-sender", json.dumps(figma))
        self.assertEqual(self.focus_calls(), [1, 1])  # to its workspace, then in view

    def test_no_window_or_ambiguous_moves_nothing_and_is_no_error(self):
        for who in (chromium("slack.com"), sender(pid=CHROMIUM_PID)):
            with self.subTest(who=who):
                self.actions.clear()
                result = self.invoke("focus-sender", json.dumps(who))
                self.assertEqual(self.focus_calls(), [])
                self.assertNotIn("error", result)

    def test_a_sender_that_is_not_json_is_refused(self):
        with self.assertRaisesRegex(ValueError, "could not be read"):
            self.invoke("focus-sender", "not json")
        with self.assertRaisesRegex(ValueError, "could not be read"):
            self.invoke("focus-sender", "[1]")


class ShellSourceTest(unittest.TestCase):
    """The shell's part, read from its source (the harness cannot run QML); tests/niri_notify_to_place_smoke.py runs it."""

    def test_a_click_on_a_notification_runs_its_default_action_then_goes_to_its_window(self):
        body = function_body("openNotification")
        self.assertIn('const action = notification.actions.find(a => a.identifier === "default")', body)
        self.assertIn("notificationsOpen = false", body)
        self.assertIn("if (action) action.invoke()\n        else notification.dismiss()", body)
        # The sender is read before the action runs: invoking it may dismiss and destroy the notification.
        self.assertLess(body.index("const sender = JSON.stringify(notificationSender(notification))"), body.index("action.invoke()"))
        self.assertLess(body.index("action.invoke()"), body.index('spaceAction("focus-sender", sender)'))

    def test_the_panels_row_is_the_notifications_button_and_the_default_action_has_none_of_its_own(self):
        notifications = panel("notificationsOpen")
        [row] = [b for b in re.findall(r"FlowButton \{.*?onClicked: [^\n]+", notifications, re.S) if "openNotification" in b]
        self.assertIn("onClicked: root.openNotification(modelData)", row)
        self.assertIn('Accessible.name: "Open " + (modelData.appName ? modelData.appName + ": " : "") + modelData.summary', row)
        self.assertIn('visible: modelData.text !== "" && modelData.identifier !== "default"', notifications)

    def test_the_controller_hears_of_every_notification_and_each_replacement(self):
        self.assertIn("function onValuesChanged() { root.tellNotifications() }", SHELL)
        self.assertIn("const changed = () => { root.showBanner(notification); root.tellNotifications(notification.id) }", SHELL)
        self.assertIn("root.tellInputIdle(); root.tellNotifications() }", SHELL)  # again on each connection
        sender = function_body("notificationSender")
        for field in ("id: notification.id", "app_name: notification.appName", "desktop_entry: notification.desktopEntry",
                      'notification.hints["sender-pid"]', "body: originHint(notification.body)"):
            self.assertIn(field, sender)
        self.assertIn("else if (message.unread) {", SHELL)

    def test_only_what_names_a_web_page_leaves_the_shell_of_a_notifications_body(self):
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        bodies = ["chatgpt.com:443\n\nAda: are you free?", "chatgpt.com", "chatgpt.com\n", "chatgpt.com\nAda: hi",
                  " teams.microsoft.com \n\nBob: lunch?", "Ada: are you free?\n\nchatgpt.com", "Ada\n\nsecret",
                  "", "x" * 400 + "\n\nmore", "a.b\n\n" + "y" * 200_000, "\n chatgpt.com\n\nAda", "chatgpt.com\n \n"]
        run = "const hint = " + function_body("originHint").strip().replace("function originHint", "function") + \
              "\nlet input = ''; process.stdin.on('data', d => input += d).on('end', () => " \
              "process.stdout.write(JSON.stringify(JSON.parse(input).map(hint))))"
        result = subprocess.run(["node", "-e", run], input=json.dumps(bodies), text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        for body, hint in zip(bodies, json.loads(result.stdout)):
            with self.subTest(body=body[:40]):
                self.assertEqual(notify_sender.origin({"body": hint}), notify_sender.origin({"body": body}))
                self.assertLessEqual(len(hint), 302)  # an origin and a line break or two
                for words in ("Ada", "Bob", "secret", "more", "yyy"):
                    self.assertNotIn(words, hint)

    def test_the_dot_follows_the_theme_and_reduce_motion_and_is_not_read_on_its_own(self):
        dot = own(component("UnreadDot"))
        self.assertIn("visible: count > 0", dot)
        self.assertIn("color: floeTheme.accent", dot)
        self.assertIn("Accessible.ignored: true", dot)
        self.assertIn("onVisibleChanged: if (visible && root.motionQuick) unreadAppear.restart()", dot)
        self.assertIn("duration: root.motionQuick", component("UnreadDot"))

    def test_the_switcher_overview_and_desk_show_the_dot_and_say_it(self):
        switcher = block_at(SHELL.rindex("    PanelWindow {", 0, SHELL.index("        id: switcherWindow")))
        overview = block_at(SHELL.rindex("    PanelWindow {", 0, SHELL.index("        id: spacesOverview")))
        desk = block_at(SHELL.rindex("    PanelWindow {", 0, SHELL.index("        id: deskWindow")))
        members = "count: root.unreadCount(spaceCard.modelData.members.map(m => m.id))"
        self.assertIn("UnreadDot { x: spaceButton.width - width - 6; y: 6; " + members + " }", switcher)
        self.assertIn("+ root.unreadPhrase(modelData.members)", switcher)
        self.assertIn("UnreadDot { x: memberButton.width - width - 4; y: 4; count: root.unreadCount([memberColumn.modelData.id]) }", switcher)
        self.assertIn('" in group" + root.unreadPhrase([memberColumn.modelData])', switcher)
        self.assertIn("UnreadDot { x: card.width - width - 10; y: 10; " + members + " }", overview)
        self.assertIn('Accessible.name: "Return to " + spaceCard.modelData.label + root.unreadPhrase(spaceCard.modelData.members)', overview)
        self.assertIn("readonly property int unread: root.unreadCount(modelData.window_ids)", desk)
        self.assertIn('+ (unread ? ", " + unread + " unread" : "")', desk)
        self.assertIn("UnreadDot { x: pinnedSpaceButton.width - width - 8; y: 8; count: pinnedSpaceButton.unread; ring: floeTheme.canvas }", desk)

    def test_the_phrase_names_each_app_of_a_group_and_only_the_count_for_one_app(self):
        phrase = function_body("unreadPhrase")
        self.assertIn('if (members.length === 1) { const n = unreadCount([members[0].id]); return n ? ", " + n + " unread" : "" }', phrase)
        self.assertIn('part[0] + " " + part[1] + " unread"', phrase)


if __name__ == "__main__":
    unittest.main()
