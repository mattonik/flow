"""Neutralise each behaviour on a copy of the checkout and run the test that covers it: each must fail."""
import shutil, subprocess, sys, tempfile
from pathlib import Path

REPO = Path(sys.argv[1])
M = [
 ('bind missing from the list', 'session/shortcuts.json', '"Super+Return": "terminal"} },\n        { "title": "Close the focused app", "binds": {"Super+Q": "close-window"} }', '"Super+Return": "terminal"} }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('new bind in niri.kdl', 'session/niri.kdl', '    Super+Q { close-window; }\n', '    Super+Q { close-window; }\n    Super+W { close-window; }\n', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('bind listed twice', 'session/shortcuts.json', '{"Super+P": "desk pin"}', '{"Super+P": "desk pin", "Super+P": "desk pin"}', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('Super+K rebound to apps', 'session/niri.kdl', '"call" "desk" "search"; }', '"call" "desk" "apps"; }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('Super+Shift+Right to the workspace below', 'session/niri.kdl', 'Super+Shift+Right { move-column-right; }', 'Super+Shift+Right { move-column-to-workspace-down; }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('Super+Shift+Right to the next monitor', 'session/niri.kdl', 'Super+Shift+Right { move-column-right; }', 'Super+Shift+Right { move-column-to-monitor-right; }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('Super+Equal shorter, not wider', 'session/niri.kdl', '"call" "desk" "resize" "wider"; }', '"call" "desk" "resize" "shorter"; }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('Super+Alt+3 to display 7', 'session/niri.kdl', '"display_digit" "3"; }', '"display_digit" "7"; }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('Super+Down focuses up', 'session/niri.kdl', '"focus-member" "down"; }', '"focus-member" "up"; }', 'test_shortcuts.SheetMatchesNiriTest.test_every_bind_in_niri_kdl_is_listed_once_with_what_it_does_there'),
 ('mixed modifiers', 'session/shortcuts.json', '"Super+Right": "spaces navigate right"', '"Super+Shift+Right": "spaces navigate right"', 'test_shortcuts.SheetMatchesNiriTest.test_a_shortcuts_binds_share_their_modifiers'),
 ('section renamed', 'session/shortcuts.json', '"title": "Displays"', '"title": "Screens"', 'test_shortcuts.SheetMatchesNiriTest.test_every_shortcut_is_in_a_named_section_with_a_title'),
 ('reader keeps the IPC prefix', 'tests/test_shortcuts.py', 'action = words[words.index("call") + 1:]', 'action = words[1:]', 'test_shortcuts.SheetMatchesNiriTest.test_the_reader_finds_a_changed_bind'),
 ('reader drops quoted properties', 'tests/test_shortcuts.py', '(?:"[^"]*"|\\S+)', '\\S+', 'test_shortcuts.SheetMatchesNiriTest.test_the_reader_finds_a_changed_bind'),
 ("Niri's overlay bound directly", 'session/niri.kdl', '{ spawn "@shortcutsAsk@"; }', '{ show-hotkey-overlay; }', 'test_shortcuts.SheetOpensTest.test_super_shift_slash_opens_floes_sheet_and_niris_overlay_only_without_a_shell'),
 ('no fallback without a shell', 'modules/flow.nix', '[ "$shown" = toggled ] || exec', 'true || exec', 'test_shortcuts.SheetOpensTest.test_super_shift_slash_opens_floes_sheet_and_niris_overlay_only_without_a_shell'),
 ('shell answers nothing', 'session/shell.qml', 'function shortcuts(): string { root.toggleShortcuts(); return "toggled" }', 'function shortcuts(): string { root.toggleShortcuts(); return "" }', 'test_shortcuts.SheetOpensTest.test_super_shift_slash_opens_floes_sheet_and_niris_overlay_only_without_a_shell'),
 ('list not installed', 'modules/flow.nix', '    { name = "shortcuts.json"; path = ../session/shortcuts.json; }\n', '', 'test_shortcuts.SheetOpensTest.test_the_installed_shell_reads_the_list_beside_it'),
 ("Desk button opens Niri's overlay", 'session/shell.qml', 'else if (modelData === "Shortcuts") root.toggleShortcuts()', 'else if (modelData === "Shortcuts") Quickshell.execDetached(["niri", "msg", "action", "show-hotkey-overlay"])', 'test_shortcuts.SheetOpensTest.test_the_desk_and_overview_buttons_open_the_sheet'),
 ("Desk button opens Niri's overlay (desk layout test)", 'session/shell.qml', 'else if (modelData === "Shortcuts") root.toggleShortcuts()', 'else if (modelData === "Shortcuts") Quickshell.execDetached(["niri", "msg", "action", "show-hotkey-overlay"])', 'test_desk_layout.DeskRoutesTest.test_the_foot_offers_every_way_on'),
 ('Overview button closes only', 'session/shell.qml', 'onClicked: root.toggleShortcuts()   // closes Overview', 'onClicked: root.closeSpacesOverview()', 'test_shortcuts.SheetOpensTest.test_the_desk_and_overview_buttons_open_the_sheet'),
 ('Island left open', 'session/shell.qml', '        closeLauncher()\n        closeIsland()\n', '        closeLauncher()\n', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ("Niri's overview left open", 'session/shell.qml', '        if (overviewOpen) Quickshell.execDetached(["niri", "msg", "action", "close-overview"])\n        shortcutsQuery = ""', '        shortcutsQuery = ""', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ('Desk keeps the keyboard', 'session/shell.qml', 'root.searchOpen || root.shortcutsOpen ? WlrKeyboardFocus.None', 'root.searchOpen ? WlrKeyboardFocus.None', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ('Search leaves the sheet open', 'session/shell.qml', 'readonly property bool surfaceOverShortcuts: searchOpen || switcherOpen', 'readonly property bool surfaceOverShortcuts: switcherOpen', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ('snapshot with the sheet up', 'session/shell.qml', '&& !searchOpen && !shortcutsOpen && !appMenuOpen', '&& !searchOpen && !appMenuOpen', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ('auto layout under the sheet', 'session/shell.qml', '&& !searchOpen && !shortcutsOpen\n', '&& !searchOpen\n', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ('app menu follows the sheet', 'session/shell.qml', '|| searchOpen || shortcutsOpen\n', '|| searchOpen\n', 'test_shortcuts.SheetOpensTest.test_one_surface_at_a_time'),
 ('no digit runs', 'session/shell.qml', 'const run = keys.length > 2 &&', 'const run = false &&', 'test_shortcuts.SheetDrawsAndFiltersTest.test_keys_are_drawn_with_shared_modifiers_arrows_and_digit_runs'),
 ('no arrows', 'session/shell.qml', 'Left: "←", Right: "→", ', '', 'test_shortcuts.SheetDrawsAndFiltersTest.test_keys_are_drawn_with_shared_modifiers_arrows_and_digit_runs'),
 ('filter keeps everything', 'session/shell.qml', 'return rows.filter(row => words.every(word => row.haystack.includes(word)))', 'return rows', 'test_shortcuts.SheetDrawsAndFiltersTest.test_the_filter_narrows_by_title_section_and_keys'),
 ('filter misses what binds do', 'session/shell.qml', 'binds.join(" "), does.join(" ")].join(" ")', 'binds.join(" ")].join(" ")', 'test_shortcuts.SheetDrawsAndFiltersTest.test_the_filter_narrows_by_title_section_and_keys'),
 ('filter misses the binds', 'session/shell.qml', 'keys.spoken.join(" "), binds.join(" "), does.join(" ")]', 'keys.spoken.join(" "), does.join(" ")]', 'test_shortcuts.SheetDrawsAndFiltersTest.test_the_filter_narrows_by_title_section_and_keys'),
 ('spoken keys without modifiers', 'session/shell.qml', 'spoken: keys.mods.join(" ") + " " + keys.spoken.join(" or ")', 'spoken: keys.spoken.join(" or ")', 'test_shortcuts.SheetDrawsAndFiltersTest.test_rows_carry_their_section_and_spoken_keys'),
]
bad = 0
for name, path, old, new, test in M:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for part in ("session", "tests", "modules"):
            shutil.copytree(REPO / part, tmp / part, ignore=shutil.ignore_patterns("__pycache__"))
        f = tmp / path
        text = f.read_text()
        assert text.count(old) == 1, (name, old)
        f.write_text(text.replace(old, new))
        r = subprocess.run([sys.executable, "-m", "unittest", f"tests.{test}"], cwd=tmp, capture_output=True, text=True)
        failed = r.returncode != 0 and "FAIL:" in r.stderr and "ERROR:" not in r.stderr
        skipped = "skipped=" in r.stderr
        print(("killed " if failed else "SURVIVED ") + name + (" (skipped!)" if skipped else ""))
        bad += not failed
print("all killed" if not bad else f"{bad} survived")
