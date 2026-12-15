"""The keyboard shortcuts sheet (Super+Shift+/): session/shortcuts.json lists every bind in session/niri.kdl, each under
what it does there, and the shell draws and filters that list.

The keys, the filter, Escape, Tab and the arrows on screen are checked in the guest (docs/screenshots/*-shortcuts-sheet/);
here, the list against niri.kdl, and the shell's own functions for drawing and filtering it, run in node.
"""

import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import unittest

ROOT = Path(__file__).parents[1]
NIRI = (ROOT / "session/niri.kdl").read_text()
SHELL = (ROOT / "session/shell.qml").read_text()
SHEET = json.loads((ROOT / "session/shortcuts.json").read_text())


def niri_binds(text=NIRI):
    """Each bind in niri.kdl's binds block: its keys, and what it does, as shortcuts.json's action names it."""
    block = text[text.index("\nbinds {\n") + len("\nbinds {\n"):]
    block = block[:block.index("\n}\n")]
    binds = {}
    for line in block.splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        found = re.fullmatch(r'(\S+)((?:\s+[\w-]+=(?:"[^"]*"|\S+))*)\s*\{\s*(.*?);?\s*\}', line)
        if not found:
            raise AssertionError(f"Not a bind this test can read: {line}")
        words = shlex.split(found.group(3))
        if words[0] == "spawn" and words[1] == "@shell@":
            action = words[words.index("call") + 1:]   # the shell's IPC: target, function, arguments
        elif words[0] == "spawn":
            action = [words[1].strip("@")] + words[2:]   # a helper: its name in niri.kdl, then its arguments
        else:
            action = words   # Niri's own action
        if found.group(1) in binds:
            raise AssertionError(f"{found.group(1)} is bound twice")
        binds[found.group(1)] = " ".join(action)
    return binds


def sheet_shortcuts(sheet=SHEET):
    return [(section["title"], shortcut) for section in sheet["sections"] for shortcut in section["shortcuts"]]


def shell_function(name):
    start = SHELL.index(f"    function {name}(")
    return SHELL[start:SHELL.index("\n    }\n", start) + len("\n    }\n")]


def run_shell(script, data):
    """Runs the shell's shortcutKeys, shortcutRowsOf and filterShortcuts in node, as they are in shell.qml."""
    if not shutil.which("node"):
        raise unittest.SkipTest("node is not installed")
    functions = "".join(shell_function(name).replace(f"    function {name}(", f"function {name}(", 1)
                        for name in ("shortcutKeys", "shortcutRowsOf", "filterShortcuts"))
    program = functions + "\nconst data = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n" + script
    result = subprocess.run(["node", "-e", program], input=json.dumps(data), text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


class SheetMatchesNiriTest(unittest.TestCase):
    def test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there(self):
        # A JSON object keeps the last of two equal keys: count them in the text, not in the parsed list.
        text = (ROOT / "session/shortcuts.json").read_text()
        for bind in niri_binds():
            with self.subTest(bind=bind):
                self.assertEqual(text.count(f'"{bind}":'), 1, f"{bind} is not listed once")
        listed = {bind: does for _, shortcut in sheet_shortcuts() for bind, does in shortcut["binds"].items()}
        self.assertEqual(listed, niri_binds())

    def test_a_shortcuts_binds_share_their_modifiers(self):
        # The sheet draws the first bind's modifiers once, then each bind's own key.
        for _, shortcut in sheet_shortcuts():
            with self.subTest(title=shortcut["title"]):
                self.assertEqual(len({tuple(bind.split("+")[:-1]) for bind in shortcut["binds"]}), 1)

    def test_every_shortcut_is_in_a_named_section_with_a_title(self):
        self.assertEqual([section["title"] for section in SHEET["sections"]],
                         ["Spaces and apps", "Surfaces", "Resizing", "Displays", "Session"])
        for section, shortcut in sheet_shortcuts():
            with self.subTest(section=section, shortcut=shortcut):
                self.assertTrue(shortcut["title"].strip())
                self.assertTrue(shortcut["binds"])
                self.assertEqual(set(shortcut), {"title", "binds"} | ({"detail"} if "detail" in shortcut else set()))

    def test_the_reader_finds_a_changed_bind(self):
        # The reader itself: a bind renamed or rebound in niri.kdl comes out different.
        changed = NIRI.replace('Super+Q { close-window; }', 'Super+W { close-window; }')
        self.assertIn("Super+W", niri_binds(changed))
        self.assertNotIn("Super+Q", niri_binds(changed))
        rebound = NIRI.replace('"call" "desk" "search"; }', '"call" "desk" "apps"; }')
        self.assertEqual(niri_binds(rebound)["Super+K"], "desk apps")
        self.assertEqual(niri_binds()["Super+K"], "desk search")
        self.assertEqual(niri_binds()["Super+Return"], "terminal")
        self.assertEqual(niri_binds()["Super+Shift+Left"], "move-column-left")
        self.assertEqual(niri_binds()["Super+Shift+E"], "logoutAsk")   # a property with a quoted, spaced value


class SheetOpensTest(unittest.TestCase):
    def test_super_shift_slash_opens_floes_sheet_and_niris_overlay_only_without_a_shell(self):
        self.assertEqual(niri_binds()["Super+Shift+Slash"], "shortcutsAsk")
        self.assertIn('function shortcuts(): string { root.toggleShortcuts(); return "toggled" }', SHELL)
        nix = (ROOT / "modules/flow.nix").read_text()
        ask = nix[nix.index('  shortcutsAsk = pkgs.writeShellScript "flow-shortcuts-ask"'):]
        ask = ask[:ask.index("\n  '';\n")]
        self.assertIn("ipc -p /etc/flow/shell.qml call desk shortcuts", ask)
        self.assertIn('[ "$shown" = toggled ] || exec ${lib.getExe config.programs.niri.package} msg action show-hotkey-overlay', ask)
        self.assertIn("    inherit logoutAsk shortcutsAsk;\n", nix)
        # Nothing else opens Niri's overlay: not the bind itself, not the shell.
        self.assertNotIn("show-hotkey-overlay", NIRI)
        self.assertNotIn("show-hotkey-overlay", SHELL)

    def test_the_installed_shell_reads_the_list_beside_it(self):
        self.assertIn('path: Quickshell.shellDir + "/shortcuts.json"', SHELL)
        self.assertIn('{ name = "shortcuts.json"; path = ../session/shortcuts.json; }',
                      (ROOT / "modules/flow.nix").read_text())

    def test_the_desk_and_overview_buttons_open_the_sheet(self):
        self.assertIn('else if (modelData === "Shortcuts") root.toggleShortcuts()', SHELL)
        overview_button = SHELL[SHELL.index('text: "?  Shortcuts"'):]
        self.assertIn("onClicked: root.toggleShortcuts()", overview_button[:overview_button.index("}")])

    def test_one_surface_at_a_time(self):
        toggle = shell_function("toggleShortcuts")
        for closed in ("spacesOverviewOpen = false", "notificationsOpen = false", "quickSettingsOpen = false",
                       "appMenuOpen = false", "switcherOpen = false", "closeLauncher()", "closeIsland()"):
            self.assertIn(closed, toggle)
        over = SHELL[SHELL.index("readonly property bool surfaceOverShortcuts:"):]
        over = over[:over.index("\n    onSurfaceOverShortcutsChanged")]
        for surface in ("searchOpen", "switcherOpen", "spacesOverviewOpen", "overviewPending", "quickSettingsOpen",
                        "notificationsOpen", "appMenuOpen", 'islandOpenedBy === "shortcut"'):
            self.assertIn(surface, over)
        self.assertIn('if (overviewOpen) Quickshell.execDetached(["niri", "msg", "action", "close-overview"])', toggle)
        self.assertIn("onSurfaceOverShortcutsChanged: if (surfaceOverShortcuts) shortcutsOpen = false", SHELL)
        self.assertIn("onDeskOpenChanged: { if (!deskOpen) overviewHeld = false; else shortcutsOpen = false }", SHELL)
        # A sheet opened over Desk has the keyboard: Desk lets go of it, as it does for Search.
        desk = SHELL[SHELL.index("        id: deskWindow"):]
        self.assertIn("root.searchOpen || root.shortcutsOpen ? WlrKeyboardFocus.None : WlrKeyboardFocus.Exclusive",
                      desk[:desk.index("WlrKeyboardFocus.Exclusive") + 30])
        # Overview's snapshots are taken only in the plain work view, never of the sheet; automatic Group layout waits
        # for it to close; and the app menu doesn't follow the sheet's surface as if it were an app.
        self.assertIn("&& !searchOpen && !shortcutsOpen && !appMenuOpen", SHELL)
        self.assertRegex(SHELL, r"readonly property bool autoLayoutIdle: [^\n]*&& !shortcutsOpen\n")
        self.assertRegex(SHELL, r"readonly property bool appIdentityBlocked: [^\n]*\|\| shortcutsOpen\n")


class SheetDrawsAndFiltersTest(unittest.TestCase):
    def test_keys_are_drawn_with_shared_modifiers_arrows_and_digit_runs(self):
        cases = [["Super+K"], ["Super+Left", "Super+Right"], ["Super+1", "Super+2", "Super+3", "Super+4", "Super+5",
                                                              "Super+6", "Super+7", "Super+8", "Super+9"],
                 ["Super+WheelScrollUp", "Super+WheelScrollDown", "Super+WheelScrollLeft"], ["Super+Shift+Slash"],
                 ["Super+Minus", "Super+Equal"], ["Super+Return"], ["Super+1", "Super+3"]]
        self.assertEqual(run_shell("console.log(JSON.stringify(data.map(shortcutKeys)))", cases), [
            {"mods": ["Super"], "keys": ["K"], "spoken": ["K"]},
            {"mods": ["Super"], "keys": ["←", "→"], "spoken": ["Left", "Right"]},
            {"mods": ["Super"], "keys": ["1–9"], "spoken": ["1 to 9"]},
            {"mods": ["Super"], "keys": ["Scroll"], "spoken": ["scroll wheel"]},
            {"mods": ["Super", "Shift"], "keys": ["/"], "spoken": ["Slash"]},
            {"mods": ["Super"], "keys": ["-", "="], "spoken": ["Minus", "Equals"]},
            {"mods": ["Super"], "keys": ["Enter"], "spoken": ["Enter"]},
            {"mods": ["Super"], "keys": ["1", "3"], "spoken": ["1", "3"]},
        ])

    def test_the_filter_narrows_by_title_section_and_keys(self):
        queries = ["", "resize", "RESIZING", "super+k", "shift+k", "desk", "pinned display", "lock", "files", "shift+enter",
                   "nothing like this"]
        got = run_shell("const rows = shortcutRowsOf(data.sheet.sections);\n"
                        "console.log(JSON.stringify(data.queries.map(q => filterShortcuts(rows, q).map(r => r.title))))",
                        {"sheet": SHEET, "queries": queries})
        every = [shortcut["title"] for _, shortcut in sheet_shortcuts()]
        self.assertEqual(dict(zip(queries, got)), {
            "": every,
            "resize": ["Narrower or wider", "Shorter or taller"],   # their action: no title or section says "resize"
            "RESIZING": ["Narrower or wider", "Shorter or taller"],
            "super+k": ["Search"],
            "shift+k": ["On-screen keyboard"],
            "desk": ["Go to a pinned space", "Overview", "Show or hide the Desk"],   # by what they say, not their desk IPC
            "pinned display": ["A pinned space on an external display"],
            "lock": ["Lock the screen"],
            "files": ["Search"],   # what Search covers, in its detail line
            "shift+enter": ["Search"],   # Search's own key for a new window, no bind of Niri's
            "nothing like this": [],
        })

    def test_rows_carry_their_section_and_spoken_keys(self):
        rows = run_shell("console.log(JSON.stringify(shortcutRowsOf(data.sections)))", SHEET)
        self.assertEqual(len(rows), len(sheet_shortcuts()))
        search = next(row for row in rows if row["title"] == "Search")
        self.assertEqual((search["section"], search["mods"], search["keys"], search["spoken"]),
                         ("Surfaces", ["Super"], ["K", "Space"], "Super K or Space"))
        displays = next(row for row in rows if row["section"] == "Displays")
        self.assertEqual((displays["mods"], displays["keys"], displays["spoken"]), (["Super", "Alt"], ["1–9"], "Super Alt 1 to 9"))


if __name__ == "__main__":
    unittest.main()
