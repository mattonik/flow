#!/usr/bin/env python3
"""Each fix of the usability audit's batch 2 (tests/test_keep_work.py; docs/engineering/USABILITY_AUDIT_2026-12.md,
F1, F13, F15) must fail a unit test when its behaviour is neutralised in a copy of the tree, with every name kept and
the call sites included. Prints one line per mutant and exits 1 if any survived.

    python3 tests/keep_work_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
R, S, Q, H = "session/restore.py", "session/spaces.py", "session/search.py", "session/shell.qml"
B = "tests/niri_reboot_pins_smoke.py"
TESTS = ["test_keep_work", "test_search", "test_shell_autosave"]
M = [
    # Saving with a Group's app closed (restore.save).
    (R, "side-group-app-closed-refuses", [("        return not any(spaces.member_candidates(group, app, tiled))\n",
                                           "        return False\n")]),
    (R, "side-group-closed-apps-not-placed", [("        entries, side_members = with_closed_members(entries, side_closed, kept_record)\n",
                                               "        side_members = {}\n")]),
    (R, "pinned-stacked-group-closed-refuses", [('        made = {} if group["id"] not in pinned_ids else {',
                                                 '        made = {} if True else {')]),
    # A login with a stale saved session.
    (R, "stale-login-never-reopens-pins", [("                if not pins_for_login(path):\n", "                if True:\n")]),
    (R, "pins-for-login-writes-nothing", [("            if data:\n                write_snapshot(path, data)\n            return bool(data)\n",
                                           "            return False\n")]),
    (R, "pins-for-login-into-open-work", [("        if under_way_long_enough() and work_under_way() != []:\n            return False\n",
                                           "")]),
    (R, "pinned-session-empty", [("    if not entries:\n        return None\n    return {", "    if True:\n        return None\n    return {")]),
    (R, "pinned-session-keeps-not-installed", [("        if not all(isinstance(app, str) and spaces.desktop_file(app, dirs) for app in apps):\n            left_out(\"Not every app of this Group is installed\")\n            continue\n", "")]),
    # Open all: flow-recovery open-group.
    (R, "open-group-reads-the-saved-session", [("    grouping = op == \"open-group\"\n", "    grouping = False\n")]),
    (S, "closed-group-pin-unavailable", [("                if closed:\n                    raise GroupClosed", "                if False:\n                    raise GroupClosed")]),
    (S, "error-answer-names-no-group", [('            **({"open_group": exc.group_id, "pin": exc.pin_id} if isinstance(exc, GroupClosed) else {})}',
                                         '            **({})}')]),
    (S, "closed-group-not-installed-not-said", [("                if closed and not installed(closed):", "                if False:")]),
    # Not installed, Open all and Forget Group.
    (S, "pins-always-installed", [('"available": live, "installed": live or installed(p.get("members") or [p.get("app_id")]),',
                                   '"available": live, "installed": True,')]),
    (S, "no-open-all-or-forget", [('        every_closed = len(missing) == len(group["members"])', "        every_closed = False")]),
    (S, "open-offered-when-not-installed", [("        can_open = bool(missing) and installed(missing) and not any(",
                                             "        can_open = bool(missing) and not any(")]),
    (S, "forget-group-keeps-it", [("        groups.remove(group)\n        pins[:] = [p for p in pins if p.get(\"group_id\") != arg]\n",
                                   "        pass\n")]),
    (S, "forget-group-with-apps-open", [('            raise ValueError("An app of this Group is open; dissolve it instead")', "            pass")]),
    (Q, "search-says-unavailable", [('"Pinned space · Not installed" if not pin.get("installed", True)', '"Pinned space · Open" if False')]),
    # The shell (read from its source: test_keep_work.ShellTest).
    (H, "island-mark-hidden", [("                                id: islandSavingPaused\n                                visible: root.savingPaused",
                                "                                id: islandSavingPaused\n                                visible: false")]),
    (H, "quick-settings-row-hidden", [("                id: savingPausedRow\n                visible: root.savingPaused",
                                       "                id: savingPausedRow\n                visible: false")]),
    (H, "log-out-says-nothing", [("    readonly property string searchFooterText: searchEndsSession ? ",
                                  "    readonly property string searchFooterText: false ? ")]),
    (H, "closed-group-error-shown", [("} else if (result.error && result.open_group) {", "} else if (false) {")]),
    (H, "stale-pin-no-unpin", [("                                            visible: !root.editPins && modelData.installed === false",
                                "                                            visible: false")]),
    (R, "side-group-moved-to-the-end", [("            runs[first[0]] = records\n", "            tail.append(records)\n")]),
    (R, "kept-record-takes-the-first", [("        return found[0] if len(found) == 1 else None\n", "        return found[0] if found else None\n")]),
    (R, "made-ignores-the-last-save", [("for app in missing if len(saved_member(app)) != 1}", "for app in missing}")]),
    (R, "pins-of-every-display", [("        chosen = spaces.local_pins(pins, display)\n", "        chosen = list(pins)\n")]),
    (R, "open-group-on-another-display", [('        if display is not None and chosen[0].get("display") != display:\n',
                                           "        if False:\n")]),
    (R, "pinned-group-mid-change", [('        if group.get("pending_layout"):\n', "        if False:\n")]),
    (R, "pinned-groups-of-both-kinds", [('        if side is not None and side != (group.get("layout") == "side-by-side"):\n            continue\n', "")]),
    (R, "pins-into-unreadable-niri", [("        if under_way_long_enough() and work_under_way() != []:\n",
                                       "        if under_way_long_enough() and work_under_way():\n")]),
    (R, "pins-incomplete-pauses", [('                if not complete and told.get("pinned"):\n', "                if False:\n")]),
    (S, "group-pin-closed-when-apart", [('"closed": not live and "members" in p and closed(p),', '"closed": not live and "members" in p,')]),
    (Q, "search-open-all-when-apart", [('"Pinned Group · Open all" if pin.get("closed")', '"Pinned Group · Open all" if pin.get("kind") == "group"')]),
    (H, "desk-open-all-when-apart", [(': modelData.closed ? "Closed · Open all"', ': modelData.kind === "group" ? "Closed · Open all"')]),
    (H, "desk-says-work-is-kept-while-paused", [("text: root.savingPaused ? \"Your tools are here. Saving is paused", "text: false ? \"Your tools are here. Saving is paused")]),
    (H, "open-all-focus-when-incomplete", [("if (!result.error && result.complete && pin)", "if (!result.error && pin)")]),
    (H, "open-all-again-and-again", [("if (result.error && result.open_group && opened && result.pin === opened) {", "if (false) {")]),
    (H, "open-all-focus-while-running", [("if (!openGroupFocus || recoveryProcess.running) return", "if (!openGroupFocus) return")]),
    (H, "pinned-toast-when-incomplete", [("if (result.set_aside && result.pinned && result.complete === false)", "if (false)")]),
    # The guest smokes' put-back.
    (B, "put-back-unmarks-the-session", [('            write_marker("blocked\\n" + PUT_BACK_PAUSE)\n',
                                          '            write_marker("blocked\\n" + PUT_BACK_PAUSE)\n            (state / CURRENT).unlink(missing_ok=True)\n')]),
]


def main():
    only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
    names = [name for _, name, _ in M]
    assert len(names) == len(set(names)), "mutant names repeat"
    survived = []
    for target, name, edits in M:
        if only and name not in only:
            continue
        work = Path(tempfile.mkdtemp(prefix="keep-work-mutants-"))
        try:
            shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            path = work / target
            text = path.read_text()
            for old, new in edits:
                if text.count(old) != 1:
                    print(f"BROKEN   {name}: the text to change is found {text.count(old)} times")
                    survived.append(name)
                    break
                text = text.replace(old, new)
            else:
                path.write_text(text)
                done = subprocess.run([sys.executable, "-B", "-m", "unittest", *TESTS], cwd=work / "tests",
                                      capture_output=True, text=True, timeout=600)
                if done.returncode == 0:
                    print(f"SURVIVED {name}")
                    survived.append(name)
                else:
                    failed = [line.split("(")[0].split(" ", 1)[1].strip() for line in done.stderr.splitlines()
                              if line.startswith(("FAIL: ", "ERROR: "))]
                    print(f"killed   {name}: {', '.join(failed[:3])}{' …' if len(failed) > 3 else ''}")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    print(f"{len(survived)} survived" + (f": {', '.join(survived)}" if survived else ""))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
