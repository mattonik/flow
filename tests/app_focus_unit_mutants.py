#!/usr/bin/env python3
"""Each part of choosing a running app (session/launching.py's matching and choice, flow-spaces focus-app,
flow-search --open app and app-new, the Running row and the shell's Shift) must fail a test of
tests/test_app_focus.py when its behaviour is neutralised in a copy, with every name kept. Prints one line per
mutant and exits 1 if any survived.

    python3 tests/app_focus_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
work = Path(tempfile.mkdtemp(prefix="app-focus-mutants-")) / "tree"
L, S, F, Q = "launching.py", "spaces.py", "search.py", "shell.qml"
M = [
    # Which windows are an app's, and which of them.
    (L, "no-wm-class", [('for name in (stem, startup_wm_class or "") if', 'for name in (stem,) if')]),
    (L, "no-desktop-id", [('for name in (stem, startup_wm_class or "") if', 'for name in (startup_wm_class or "",) if')]),
    (L, "case-sensitive", [('return isinstance(app_id, str) and app_id.casefold() in ids',
                            'return isinstance(app_id, str) and app_id in ids')]),
    (L, "any-section", [('elif section == "[Desktop Entry]" and "=" in line:', 'elif "=" in line:')]),
    (L, "no-spaces-around-equals", [('key, value = (part.strip() for part in line.split("=", 1))', 'key, value = line.split("=", 1)')]),
    (L, "first-not-last-focused", [("return max(found, key=recency) if found else None", "return found[0] if found else None")]),
    (L, "unplaced-chosen", [(' and w.get("workspace_id") is not None]', ']')]),
    # flow-spaces focus-app.
    (S, "never-focuses", [("    return launching.app_window(launching.entry_app_ids(path), windows)\n", "    return None\n")]),
    (S, "focused-not-said", [('        result["focused"] = LANDED[0]', '        result["focused"] = None')]),
    (S, "any-path", [('    if path.suffix != ".desktop" or not path.is_file():\n        raise', '    if False:\n        raise')]),
    (S, "focus-change-ignored", [("                    if workspace[\"id\"] != window.get(\"workspace_id\"):\n",
                                  "                    if False:\n")]),
    (S, "not-shown-is-plain", [('raise WindowNotShown("Focus changed', 'raise ValueError("Focus changed')]),
    (S, "found-not-said", [('**({"found": True} if isinstance(exc, WindowNotShown) else {})', '**({})')]),
    (S, "every-error-found", [('**({"found": True} if isinstance(exc, WindowNotShown) else {})', '**({"found": True})')]),
    (S, "no-window-refreshes", [('op, arg = ("refresh" if op == "focus-sender" else "observe"), None', 'op, arg = "refresh", None')]),
    # flow-search --open.
    (F, "always-starts", [("            if focus_app(value):\n                return 0\n", "            if False:\n                return 0\n")]),
    (F, "new-looks-first", [('    if kind == "app":\n        try:', '    if kind in ("app", "app-new"):\n        kind = "app"\n        try:')]),
    (F, "error-starts-anyway", [('        raise ValueError(answer["error"])', '        return False')]),
    (F, "no-flow-spaces-no-app", [("({exc}); starting it\", file=sys.stderr)\n        return False", "({exc}); starting it\", file=sys.stderr)\n        return True")]),
    (F, "spaces-error-no-app", [("starting it\", file=sys.stderr)\n        return False\n    return isinstance", "starting it\", file=sys.stderr)\n        return True\n    return isinstance")]),
    (F, "every-error-blocks", [('        if answer.get("found") is True:\n', '        if True:\n')]),
    (F, "null-answer-focuses", [('gave no answer; starting the app", file=sys.stderr)\n        return False', 'gave no answer; starting the app", file=sys.stderr)\n        return True')]),
    (F, "busy-starts", [('raise ValueError("Flow is busy; try again") from None', 'return False')]),
    (F, "no-timeout", [("text=True, timeout=FOCUS_WAIT)", "text=True)")]),
    (F, "running-ignores-wm-class", [("return app_window(entry_app_ids(path), every) is not None", "return app_window({Path(path).stem.casefold()}, every) is not None")]),
    (F, "no-running-row", [('RUNNING if running(app) else "Application"', '"Application"')]),
    (F, "running-not-flagged", [('**({"running": True} if kind == "app" and detail == RUNNING else {})', '**({})')]),
    # The shell.
    (Q, "shift-ignored", [('const kind = result.kind === "app" && newWindow ? "app-new" : result.kind', 'const kind = result.kind')]),
    (Q, "shift-not-passed", [("openSearchResult(result, !!newWindow)", "openSearchResult(result, false)")]),
    (Q, "return-no-shift", [("Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.runSearchResult(root.searchMatches[root.searchIndex], (event.modifiers & Qt.ShiftModifier) !== 0) }",
                             "Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.runSearchResult(root.searchMatches[root.searchIndex], false) }")]),
    (Q, "click-no-shift", [("onClicked: mouse => root.runSearchResult(resultRow.modelData, (mouse.modifiers & Qt.ShiftModifier) !== 0)",
                            "onClicked: mouse => root.runSearchResult(resultRow.modelData, false)")]),
    (Q, "footer-ignores-wait", [("(searchMatches[searchIndex] || {}).running && !searchChoiceWaits", "(searchMatches[searchIndex] || {}).running")]),
    (Q, "footer-unchanged", [("readonly property string searchFooterText: (searchMatches[searchIndex] || {}).running && !searchChoiceWaits",
                              "readonly property string searchFooterText: false && !searchChoiceWaits")]),
]
only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
bad = []
for file, name, replacements in M:
    if only and name not in only:
        continue
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    f = work / "session" / file
    t = f.read_text()
    for old, new in replacements:
        assert t.count(old) == 1, (name, old, t.count(old))
        t = t.replace(old, new)
    f.write_text(t)
    try:
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "test_app_focus"], cwd=work / "tests",
                           capture_output=True, text=True, timeout=180)
        fails = [line for line in r.stderr.splitlines() if line.startswith(("FAIL:", "ERROR:"))]
        caught, said = r.returncode != 0, fails[0] if fails else r.stderr.strip().splitlines()[-1]
    except subprocess.TimeoutExpired:
        caught, said = True, "the tests hung (timed out after 180 s)"
    print(f"{'caught' if caught else 'MISSED'}  {name}: {said}", flush=True)
    if not caught:
        bad.append(name)
shutil.rmtree(work.parent, ignore_errors=True)
print("missed:", bad or "none")
sys.exit(1 if bad else 0)
