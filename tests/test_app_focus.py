"""Choosing an app that already has a window goes to that window; Shift+Enter or Shift+click opens a new one.

The parts: which windows are an app's (session/launching.py: its desktop id and StartupWMClass, so a Chromium or
Helium web app is told from its browser), which of them to go to (the one focused last), ``flow-spaces focus-app``
(it goes there on any workspace, as a notification's click does), ``flow-search --open app`` (it starts the app only
when no window is open; ``app-new`` always starts it), the "Running" row, and the shell's Shift. The shell's part is
read from its source; tests/niri_search_installed_smoke.py presses the keys in the guest (``focus-open``).
"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
sys.path.append(str(Path(__file__).parent))  # after session/: tests/pin_store.py is a smoke, not the module
import launching  # noqa: E402
import spaces  # noqa: E402
import test_notify_sender  # noqa: E402  (the module only: a TestCase named here would run here again)
from test_notify_sender import window  # noqa: E402
from test_search import search  # noqa: E402
from test_system_panels import SHELL, function_body  # noqa: E402

FIGMA = "flow-figma"                       # Figma's Firefox profile (modules/flow.nix)
CHATGPT = "chrome-chatgpt.com__-Default"   # Floe's Chromium web app: its entry names its Wayland app ID
TEAMS_ID = "chrome-teams.microsoft.com__-Default"
PWA = "chrome-agimnkijcaahngcdmfeangaknmldooml-Default"  # a web app Chromium installed itself (StartupWMClass=crx_…)
HELIUM_PWA = "helium-agimnkijcaahngcdmfeangaknmldooml-Default"  # the same, installed by Helium


def entry(folder, name, wm_class=None, extra=""):
    path = Path(folder) / name
    path.write_text("[Desktop Entry]\nType=Application\nName=X\nExec=x\n"
                    + (f"StartupWMClass={wm_class}\n" if wm_class else "") + extra)
    return path


class MatchTest(unittest.TestCase):
    """Which windows are an app's."""

    def test_an_app_is_its_desktop_id_and_its_startup_wm_class_case_folded(self):
        self.assertEqual(launching.window_app_ids("org.gnome.Nautilus.desktop"), {"org.gnome.nautilus"})
        self.assertEqual(launching.window_app_ids(f"{PWA}.desktop", "crx_agimnkijcaahngcdmfeangaknmldooml"),
                         {PWA.casefold(), "crx_agimnkijcaahngcdmfeangaknmldooml"})
        self.assertEqual(launching.window_app_ids("foot", " "), {"foot"})
        self.assertTrue(launching.is_app_window({"app_id": "Org.Gnome.Nautilus"}, {"org.gnome.nautilus"}))
        self.assertFalse(launching.is_app_window({"app_id": None}, {"foot"}))
        self.assertFalse(launching.is_app_window({}, {"foot"}))

    def test_an_entry_names_its_startup_wm_class_from_its_desktop_entry_section_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = entry(folder, "flow-figma.desktop", "flow-figma")
            self.assertEqual(launching.entry_app_ids(path), {"flow-figma"})
            other = entry(folder, "a.desktop", extra="[Desktop Action new]\nStartupWMClass=firefox\n")
            self.assertEqual(launching.entry_app_ids(other), {"a"})
            xwayland = entry(folder, "code.desktop", "Code")
            self.assertEqual(launching.entry_app_ids(xwayland), {"code"})
            spaced = entry(folder, "b.desktop", extra="StartupWMClass = b-window\n")
            self.assertEqual(launching.entry_app_ids(spaced), {"b", "b-window"})

    def test_web_apps_and_their_browsers_are_told_apart(self):
        windows = [window(1, "chromium-browser", 10), window(2, CHATGPT, 10), window(3, PWA, 10),
                   window(4, "firefox", 20), window(5, FIGMA, 30), window(6, HELIUM_PWA, 40), window(7, "helium", 40),
                   # A window named by its entry's StartupWMClass, not its desktop id.
                   window(8, "crx_agimnkijcaahngcdmfeangaknmldooml", 10)]
        cases = {("chromium-browser.desktop", "chromium-browser"): [1],
                 (f"{CHATGPT}.desktop", CHATGPT): [2],
                 (f"{PWA}.desktop", "crx_agimnkijcaahngcdmfeangaknmldooml"): [3, 8],
                 ("firefox.desktop", "firefox"): [4],
                 ("flow-figma.desktop", "flow-figma"): [5],
                 (f"{HELIUM_PWA}.desktop", None): [6],
                 ("helium.desktop", "helium"): [7]}
        for (desktop, wm_class), expected in cases.items():
            with self.subTest(desktop=desktop):
                ids = launching.window_app_ids(desktop, wm_class)
                self.assertEqual([w["id"] for w in windows if launching.is_app_window(w, ids)], expected)


class ChoiceTest(unittest.TestCase):
    """Which of an app's windows to go to."""

    def test_the_window_focused_last_on_any_workspace(self):
        ids = launching.window_app_ids("flow-figma.desktop")
        windows = [window(1, FIGMA, 1, workspace=1, stamp=30), window(2, FIGMA, 1, workspace=2, stamp=50),
                   window(3, FIGMA, 1, workspace=3, stamp=40), window(4, "firefox", 2, stamp=90)]
        self.assertEqual(launching.app_window(ids, windows)["id"], 2)
        # The window that has the keyboard now beats any time.
        windows[0]["is_focused"] = True
        self.assertEqual(launching.app_window(ids, windows)["id"], 1)

    def test_equal_times_go_to_the_older_window(self):
        ids = launching.window_app_ids("foot.desktop")
        self.assertEqual(launching.app_window(ids, [window(9, "foot", 1), window(4, "foot", 1)])["id"], 4)

    def test_no_window_or_one_not_yet_placed_is_none(self):
        ids = launching.window_app_ids("foot.desktop")
        self.assertIsNone(launching.app_window(ids, []))
        self.assertIsNone(launching.app_window(ids, [window(1, "firefox", 1)]))
        self.assertIsNone(launching.app_window(ids, [dict(window(1, "foot", 1), workspace_id=None)]))


class FocusAppTest(unittest.TestCase):
    """flow-spaces focus-app, on focus-sender's fake Niri: Figma's place on workspace 1 (focused), the three web
    apps' Group on 2, and a second Figma window on 2 that had the keyboard last."""

    GROUP = test_notify_sender.FocusSenderTest.GROUP
    focused = test_notify_sender.FocusSenderTest.focused
    niri = test_notify_sender.FocusSenderTest.niri
    invoke = test_notify_sender.FocusSenderTest.invoke
    focus_calls = test_notify_sender.FocusSenderTest.focus_calls

    def setUp(self):
        test_notify_sender.FocusSenderTest.setUp(self)
        self.windows.append(window(6, FIGMA, 301, workspace=2, column=4, stamp=90))
        # While Search or Apps holds the keyboard, no window has Niri's focus (the place's Figma had it at 50).
        self.windows[0].update(is_focused=False, focus_timestamp={"secs": 50, "nanos": 0})
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def entry(self, name, wm_class=None):
        return str(entry(self.folder.name, name, wm_class))

    def test_it_goes_to_the_apps_window_focused_last_on_its_workspace(self):
        result = self.invoke("focus-app", self.entry("flow-figma.desktop", "flow-figma"))
        self.assertEqual(self.focus_calls(), [6, 6])  # to its workspace, then in view
        self.assertEqual(self.focused()[0]["id"], 2)
        self.assertEqual(result["focused"], 6)
        self.assertEqual(result["action"], "focus-app")
        self.assertIn(("action", "close-overview"), self.actions)

    def test_a_web_app_goes_to_its_window_in_the_group_with_the_group_in_view(self):
        result = self.invoke("focus-app", self.entry(f"{CHATGPT}.desktop", CHATGPT))
        self.assertEqual(self.focus_calls(), [4, 3, 5, 4])
        self.assertEqual(result["focused"], 4)

    def test_an_app_with_no_window_moves_nothing_writes_nothing_and_says_so(self):
        # Pins out of order: a refresh would reorder the columns (reconcile) and write spaces.json; focus-app only
        # observes, as search's listing does.
        (self.state / "spaces.json").write_text(json.dumps({"version": 2, "displays": {}, "pins": [
            {"id": "p1", "app_id": TEAMS_ID, "label": "Teams", "display": None},
            {"id": "p2", "app_id": FIGMA, "label": "Figma", "display": None}]}))
        files = lambda: sorted((f.name, f.read_bytes()) for f in self.state.iterdir() if f.suffix != ".lock")
        before = files()
        result = self.invoke("focus-app", self.entry("org.gnome.Nautilus.desktop"))
        self.assertEqual(self.actions, [])
        self.assertIsNone(result["focused"])
        self.assertNotIn("error", result)
        self.assertEqual(files(), before)

    def test_focus_taken_elsewhere_on_the_way_is_an_error(self):
        moves = self.niri

        def niri(*args):
            if args[:2] == ("action", "focus-window") and str(args[-1]) == "6":
                self.actions.append(args)
                return ""
            return moves(*args)
        self.niri = niri
        with self.assertRaisesRegex(spaces.WindowNotShown, "Focus changed; the app's window was not shown") as caught:
            self.invoke("focus-app", self.entry("flow-figma.desktop"))
        # flow-spaces says the window was found, so flow-search starts no second one; other errors don't say it.
        self.assertEqual(spaces.error_answer(caught.exception),
                         {"error": "Focus changed; the app's window was not shown", "found": True})
        self.assertEqual(spaces.error_answer(ValueError("Invalid saved spaces")), {"error": "Invalid saved spaces"})

    def test_only_an_existing_desktop_entry_is_read(self):
        for arg in ("", "/nonexistent/a.desktop", __file__):
            with self.subTest(arg=arg), self.assertRaisesRegex(ValueError, "No matching installed application"):
                self.invoke("focus-app", arg)


def opened(focused=None, error=None, found=False, launch=0, spaces_fails=None, answer=None):
    """A stand-in for subprocess.run: flow-spaces focus-app answers ``focused`` (or ``error``, with ``found``, or the
    raw ``answer``); gio returns ``launch``."""
    def run(args, **kwargs):
        if args[:2] == ["flow-spaces", "focus-app"]:
            if spaces_fails:
                raise spaces_fails
            if answer is not None:
                return SimpleNamespace(returncode=0, stdout=answer)
            said = ({"error": error, **({"found": True} if found else {})} if error else {"focused": focused, "pins": []})
            return SimpleNamespace(returncode=1 if error else 0, stdout=json.dumps(said))
        return SimpleNamespace(returncode=launch)
    return Mock(side_effect=run)


class OpenTest(unittest.TestCase):
    """flow-search --open app and app-new."""

    def open(self, kind, run):
        with patch.object(search.subprocess, "run", run), contextlib.redirect_stderr(io.StringIO()) as said:
            code = search.main(["--open", kind, "/a/flow-figma.desktop"])
        return code, [c.args[0] for c in run.call_args_list], said.getvalue()

    def test_an_app_with_a_window_open_is_focused_and_not_started(self):
        code, calls, _ = self.open("app", opened(focused=6))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [["flow-spaces", "focus-app", "/a/flow-figma.desktop"]])

    def test_an_app_with_no_window_is_started(self):
        code, calls, _ = self.open("app", opened(focused=None))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [["flow-spaces", "focus-app", "/a/flow-figma.desktop"],
                                 ["gio", "launch", "/a/flow-figma.desktop"]])

    def test_app_new_always_starts_it_without_looking(self):
        code, calls, _ = self.open("app-new", opened(focused=6))
        self.assertEqual(code, 0)
        self.assertEqual(calls, [["gio", "launch", "/a/flow-figma.desktop"]])

    def test_a_window_found_but_not_shown_is_a_failure_and_no_second_window(self):
        code, calls, said = self.open("app", opened(error="Focus changed; the app's window was not shown", found=True))
        self.assertEqual(code, 1)
        self.assertEqual(len(calls), 1)
        self.assertIn("Focus changed", said)

    def test_a_busy_flow_is_a_failure_and_no_second_window(self):
        code, calls, said = self.open("app", opened(spaces_fails=search.subprocess.TimeoutExpired("flow-spaces", 10)))
        self.assertEqual((code, len(calls)), (1, 1))
        self.assertIn("Flow is busy", said)
        with patch.object(search.subprocess, "run", opened(focused=6)) as run, contextlib.redirect_stderr(io.StringIO()):
            search.main(["--open", "app", "/a/x.desktop"])
        self.assertEqual(run.call_args.kwargs["timeout"], search.FOCUS_WAIT)

    def test_when_flow_spaces_cannot_look_the_app_is_started(self):
        # Broken saved spaces, no workspace, no flow-spaces, no answer: none of them may stop an app opening.
        for run in (opened(error="Invalid saved spaces; state was not changed"), opened(error="No active workspace"),
                    opened(spaces_fails=FileNotFoundError("flow-spaces")), opened(answer=""), opened(answer="null"),
                    opened(answer="[1]")):
            with self.subTest(run=run):
                code, calls, said = self.open("app", run)
                self.assertEqual(code, 0)
                self.assertEqual(calls[-1], ["gio", "launch", "/a/flow-figma.desktop"])
                self.assertRegex(said, "starting (it|the app)")


class RunningRowTest(unittest.TestCase):
    """An app with a window open says so, matched from its entry file as focus-app matches it; the shell's footer
    then names Shift+Enter."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def app(self, name, ident, wm_class=None, filename=None):
        found = Mock()
        found.get_display_name.return_value = name
        found.get_id.return_value = ident
        found.should_show.return_value = True
        found.get_icon.return_value = None
        found.get_filename.return_value = str(entry(self.folder.name, filename or ident, wm_class))
        return found

    def test_an_app_with_a_window_on_any_workspace_is_running(self):
        apps = [self.app("Figma", "flow-figma.desktop"), self.app("Firefox", "firefox.desktop", "firefox"),
                self.app("ChatGPT", f"{CHATGPT}.desktop", CHATGPT),
                # Its window is named by its StartupWMClass alone.
                self.app("Notes", "org.example.Notes.desktop", "notes-window"),
                self.app("Files", "org.gnome.Nautilus.desktop")]
        snapshot = {"all_windows": [{"id": 6, "app_id": FIGMA, "workspace_id": 2},
                                    {"id": 4, "app_id": CHATGPT, "workspace_id": 3},
                                    {"id": 7, "app_id": "notes-window", "workspace_id": 1}]}
        rows = [r for r in json.loads(search.as_json(search.results(snapshot, apps))) if r["kind"] == "app"]
        self.assertEqual({r["title"]: (r["detail"], r.get("running", False)) for r in rows},
                         {"Figma": ("Application · Running", True), "Firefox": ("Application", False),
                          "ChatGPT": ("Application · Running", True), "Notes": ("Application · Running", True),
                          "Files": ("Application", False)})
        # Its Layer row says nothing of it.
        self.assertTrue(all("running" not in r for r in json.loads(search.as_json(search.results(snapshot, apps)))
                            if r["kind"] != "app"))

    def test_no_windows_known_or_an_unreadable_entry_means_not_running(self):
        figma = self.app("Figma", "flow-figma.desktop")
        self.assertEqual([r[1] for r in search.results({}, [figma]) if r[2] == "app"], ["Application"])
        figma.get_filename.return_value = "/nonexistent/flow-figma.desktop"
        snapshot = {"all_windows": [{"id": 6, "app_id": FIGMA, "workspace_id": 2}]}
        self.assertEqual([r[1] for r in search.results(snapshot, [figma]) if r[2] == "app"], ["Application"])


class ShellTest(unittest.TestCase):
    """The shell's part, from its source."""

    def test_shift_opens_a_new_window_and_only_for_an_app(self):
        body = function_body("openSearchResult")
        self.assertIn('const kind = result.kind === "app" && newWindow ? "app-new" : result.kind', body)
        self.assertIn('command: ["flow-search", "--open", kind, result.value]', body)
        self.assertIn("openSearchResult(result, !!newWindow)", function_body("runSearchResult"))

    def test_shift_enter_and_shift_click_say_new_window(self):
        shift = "(event.modifiers & Qt.ShiftModifier) !== 0)"
        self.assertIn("Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.runSearchResult("
                      "root.searchMatches[root.searchIndex], " + shift, SHELL)
        self.assertIn("Keys.onEnterPressed: event => { if (!event.isAutoRepeat) root.runSearchResult("
                      "root.searchMatches[root.searchIndex], " + shift, SHELL)
        self.assertIn("onClicked: mouse => root.runSearchResult(resultRow.modelData, "
                      "(mouse.modifiers & Qt.ShiftModifier) !== 0)", SHELL)

    def test_the_footer_names_shift_enter_on_a_running_app(self):
        self.assertIn("text: root.searchFooterText", SHELL)
        self.assertIn('readonly property string searchFooterText: (searchMatches[searchIndex] || {}).running && !searchChoiceWaits', SHELL)
        self.assertIn('"Enter to go to its window  ·  Shift+Enter for a new window  ·  Esc to close"', SHELL)


    def test_the_shortcuts_sheet_names_shift_enter_under_search(self):
        sheet = json.loads((Path(__file__).parents[1] / "session/shortcuts.json").read_text())
        search = [shortcut for section in sheet["sections"] for shortcut in section["shortcuts"]
                  if shortcut["title"] == "Search"]
        self.assertEqual(len(search), 1)
        self.assertIn("Shift+Enter", search[0]["detail"])
        self.assertIn("running app goes to its window", search[0]["detail"])

if __name__ == "__main__":
    unittest.main()
