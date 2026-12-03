import json
import re
from pathlib import Path
import shutil
import subprocess
import unittest


class ShellTextTest(unittest.TestCase):
    def test_app_supplied_labels_and_errors_are_plain_text(self):
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        # These shared and direct renderers receive application or process data.
        for expression in ("control.text", "root.spacesError", "root.recoveryMessage",
                           'root.appMenu ? root.appMenu.name : "Application"', "root.appMenuError"):
            with self.subTest(expression=expression):
                renderers = [line for line in qml.splitlines() if "Text {" in line and f"text: {expression}" in line]
                if expression == "control.text":
                    renderers = [line for line in qml.splitlines() if f"text: {expression}" in line]
                self.assertTrue(renderers)
                for renderer in renderers:
                    self.assertIn("textFormat: Text.PlainText", renderer)

    def test_desk_heading_keeps_intentional_markup(self):
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        self.assertRegex(qml, r'(?s)text: "Everything<br>.*?textFormat: Text\.StyledText')

    def test_spaces_errors_have_accessible_dismiss_controls_in_desk_and_switcher(self):
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        self.assertEqual(qml.count('Accessible.name: "Dismiss spaces error"'), 2)
        self.assertEqual(qml.count('onClicked: root.spacesError = ""'), 2)
        self.assertGreaterEqual(qml.count('implicitHeight: 44; text: "Dismiss"'), 2)
        self.assertIn('switcherContent.implicitHeight', qml)


    def test_recovery_settings_say_documents_come_back_only_where_the_app_reopens_them(self):
        # A wording check of the source, not proof that Settings shows it.
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        self.assertIn('text: "Save your documents, then save the current window list before restarting. Recovery '
                      'reopens the windows; what is in them comes back only where the app reopens it itself."', qml)

    def test_notes_from_recovery_at_login_are_said_and_kept_in_settings(self):
        # sayLoginNotes run in node against a stub of the shell, as test_shell_autosave runs autoSaved. No smoke
        # has an app open a window that was not saved, so none sees the toast or the line on screen.
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        body = qml[qml.index("    function sayLoginNotes(command, result) {"):]
        body = body[body.index("{") + 1:body.index("\n    }\n")]
        run = r"""
const [body, steps] = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = [];
for (const [command, result] of steps) {
    const root = {recoveryLoginNotes: "earlier", toasts: [], showToast(text) { this.toasts.push(text); }};
    new Function("root", "command", "result", "with (root) {" + body + "}")(root, command, result);
    out.push([root.recoveryLoginNotes, root.toasts]);
}
console.log(JSON.stringify(out));
"""
        steps = [["auto-start", {"message": "ready", "notices": ["foot: a", "kate: b"]}],
                 ["auto-start", {"message": "ready"}], ["auto-ready", {"message": "ready", "notices": ["x"]}],
                 ["auto-start", {"error": "paused", "notices": ["x"]}]]
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        result = subprocess.run(["node", "-e", run], input=json.dumps([body, steps]), text=True,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            ["foot: a; kate: b", ["Every saved window is back. Settings says what recovery left alone"]],
            ["", []], ["", []], ["", []]])
        self.assertIn("root.sayLoginNotes(recoveryProcess.command[1], result)", qml)
        self.assertIn('text: "At login: " + root.recoveryLoginNotes + "."', qml)

    def test_no_element_id_shares_a_name_with_a_root_property(self):
        # An id outranks a root property in QML's lookup: a bare write to the property from a function on the root
        # then writes to the element and throws, which stops the handler that called it. A Settings Text named as
        # the login-notes property did so, and a shell restarted while paused lost its toast and its reason.
        qml = (Path(__file__).parents[1] / "session/shell.qml").read_text()
        properties = set(re.findall(r"^    (?:readonly )?property \S+ (\w+)", qml, re.M))
        ids = set(re.findall(r"(?:^\s*|\{\s*)id: (\w+)\s*(?:;|$)", qml, re.M))
        self.assertEqual(properties & ids, set())
        self.assertIn("recoveryLoginNotesText", ids)

if __name__ == "__main__":
    unittest.main()
