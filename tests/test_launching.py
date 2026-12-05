"""Apps Flow opens get their own systemd scope when the installed shell asks for it (FLOW_APP_SCOPES=1).

Without it (a development shell, tests) the commands are unchanged; the other test files rely on that. An app opened
from its desktop entry gets a scope named for it, ``app-flow-<desktop id>-<random>.scope`` (systemd's desktop
convention), so that a notice of systemd-oomd closing it can name the app (session/oom_notice.py; ADR-0019).
These tests go through the real call sites: opening a missing Group member. Search's --open is covered in test_search.py.
"""
import importlib.util
from pathlib import Path
import re
import subprocess
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import launching
import oom_notice

spec = importlib.util.spec_from_file_location("spaces_for_launching", Path(__file__).parents[1] / "session/spaces.py")
spaces = importlib.util.module_from_spec(spec)
spec.loader.exec_module(spaces)

SCOPE = ["systemd-run", "--user", "--scope", "--collect", "--quiet"]


def window(ident, app, column):
    return {"id": ident, "app_id": app, "title": app, "workspace_id": 1,
            "is_floating": False, "layout": {"pos_in_scrolling_layout": [column, 1]}}


class LaunchingTest(unittest.TestCase):
    def test_only_the_installed_shell_asks_for_scopes(self):
        with patch.dict(launching.os.environ, {"FLOW_APP_SCOPES": "1"}):
            args = launching.app_command(["gio", "launch", "/x/a.desktop"])
            self.assertRegex(args[5], r"^--unit=app-flow-a-[0-9a-f]{8}\.scope$")
            self.assertEqual(args, [*SCOPE, args[5], "--", "gio", "launch", "/x/a.desktop"])
            # Anything but an app's desktop entry gets an unnamed scope: nothing to name it by.
            self.assertEqual(launching.app_command(["gio", "open", "file:///a"]), [*SCOPE, "--", "gio", "open", "file:///a"])
        for value in ("", "0", "yes"):
            with patch.dict(launching.os.environ, {"FLOW_APP_SCOPES": value}):
                self.assertEqual(launching.app_command(["gio", "launch", "a.desktop"]), ["gio", "launch", "a.desktop"])

    def test_every_launch_gets_a_scope_of_its_own(self):
        names = {launching.scope_name("org.mozilla.firefox") for _ in range(50)}
        self.assertEqual(len(names), 50)

    def test_scope_names_escape_as_systemd_does_and_read_back(self):
        for app_id, escaped in (("org.gnome.Nautilus", "org.gnome.Nautilus"), ("gnome-control-center", r"gnome\x2dcontrol\x2dcenter"),
                                (".hidden", r"\x2ehidden"), ("café app", r"caf\xc3\xa9\x20app"), ("a/b", r"a\x2fb")):
            with self.subTest(app_id=app_id):
                self.assertEqual(launching.unit_escape(app_id), escaped)
                name = launching.scope_name(app_id)
                self.assertRegex(name, r"^app-flow-" + re.escape(escaped) + r"-[0-9a-f]{8}\.scope$")
                self.assertEqual(oom_notice.app_id_of(name), app_id)

    @unittest.skipUnless(shutil.which("systemd-escape"), "systemd-escape is not installed")
    def test_escaping_matches_systemd_escape(self):
        for app_id in ("gnome-control-center", "org.gnome.Nautilus", "café app", ".x"):
            with self.subTest(app_id=app_id):
                expected = subprocess.run(["systemd-escape", "--", app_id], capture_output=True, text=True, check=True).stdout.strip()
                self.assertEqual(launching.unit_escape(app_id), expected)

    def open_missing_member(self, env):
        group = {"id": "g", "label": "Work", "members": ["terminal", "files"]}
        ws = {"id": 1, "active_window_id": 1}
        windows = [window(1, "terminal", 1)]
        with tempfile.TemporaryDirectory() as directory:
            apps = Path(directory) / "applications"
            apps.mkdir()
            desktop = apps / "files.desktop"
            desktop.touch()
            with patch.dict(spaces.os.environ, {"XDG_DATA_HOME": directory, "XDG_DATA_DIRS": directory, **env}), \
                 patch.object(spaces, "command"), patch.object(spaces.time, "sleep"), \
                 patch.object(spaces.subprocess, "run") as run, \
                 patch.object(spaces, "snapshot", side_effect=[(ws, windows), (ws, windows + [window(2, "files", 2)])]):
                spaces.run([], "open-group-member", "g", ws, windows, "session", [group])
            return run.call_args.args[0], str(desktop)

    def test_a_name_systemd_would_refuse_falls_back_to_an_unnamed_scope(self):
        with patch.dict(launching.os.environ, {"FLOW_APP_SCOPES": "1"}):
            long_id = "应用" * 20  # 120 UTF-8 bytes, each \xNN in the name: past systemd's 255 characters
            args = launching.app_command(["gio", "launch", f"/x/{long_id}.desktop"])
            self.assertEqual(args, [*SCOPE, "--", "gio", "launch", f"/x/{long_id}.desktop"])
            fits = launching.app_command(["gio", "launch", "/x/org.example.App.desktop"])
            self.assertTrue(fits[5].startswith("--unit=app-flow-org.example.App-"))

    def test_the_shells_own_launches_name_their_scopes_as_launching_does(self):
        """shell.qml passes each desktop id already escaped (no JavaScript copy of the escaping): each must be what
        launching.unit_escape gives for that id, and launchApp must put it in the scope's name."""
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        calls = re.findall(r'root\.launchApp\(\[("[^"]+")\], "((?:[^"\\]|\\\\)*)"\)', qml)
        ids = {"nautilus": "org.gnome.Nautilus", "flow-connection-editor": "nm-connection-editor",
               "flow-wifi-settings": "gnome-wifi-panel"}
        self.assertEqual({command.strip('"') for command, _ in calls}, set(ids))
        for command, unit_id in calls:
            self.assertEqual(unit_id.replace("\\\\", "\\"), launching.unit_escape(ids[command.strip('"')]), command)
        launch = qml[qml.index("function launchApp("):qml.index("function launchDesktopPart(")]
        self.assertIn('"--unit=app-flow-" + unitId + "-" + scopeSuffix() + ".scope"', launch)
        self.assertIn(".concat(scope, [\"--\"], command)", launch)
        part = qml[qml.index("function launchDesktopPart("):qml.index("// The installed shell does not live-reload")]
        self.assertIn('"--slice=session.slice"', part)
        self.assertIn('root.launchDesktopPart(["flow-keyboard"], "keyboard")', qml)

    def test_a_group_member_opened_from_the_installed_shell_gets_its_own_scope(self):
        args, desktop = self.open_missing_member({"FLOW_APP_SCOPES": "1"})
        self.assertRegex(args[5], r"^--unit=app-flow-files-[0-9a-f]{8}\.scope$")
        self.assertEqual(args, [*SCOPE, args[5], "--", "gio", "launch", desktop])
        args, desktop = self.open_missing_member({"FLOW_APP_SCOPES": ""})
        self.assertEqual(args, ["gio", "launch", desktop])


if __name__ == "__main__":
    unittest.main()
