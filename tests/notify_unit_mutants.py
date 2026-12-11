#!/usr/bin/env python3
"""Each part of notifications-to-their-place (session/notify_sender.py, the controller's unread state, flow-spaces
focus-sender and the shell's part) must fail a test of tests/test_notify_sender.py when its behaviour is neutralised in a
copy, with every name kept. Prints one line per mutant and exits 1 if any survived.

    python3 tests/notify_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
work = Path(tempfile.mkdtemp(prefix="notify-mutants-")) / "tree"
N, C, S, Q = "notify_sender.py", "flow_controller.py", "spaces.py", "shell.qml"
M = [
    # The mapping: each tier, the choice among one app's windows, ambiguity.
    (N, "no-origin-tier", [("        [w for w in windows if host and _web_app(w[\"app_id\"], host)],\n", "        [],\n")]),
    (N, "origin-any-line", [("    if newline and not rest.startswith(\"\\n\"):\n        return \"\"\n", "")]),
    (N, "no-pid-tier", [("        by_pid,\n        by_entry,\n", "        [],\n        by_entry,\n")]),
    (N, "entry-before-pid", [("        by_pid,\n        by_entry,\n", "        by_entry,\n        by_pid,\n")]),
    (N, "no-name-tier", [("(w[\"app_id\"].lower() == name\n", "(False\n")]),
    (N, "first-window-not-last-focused", [("            return max(found, key=_recency), ", "            return found[0], ")]),
    (N, "focused-not-first", [("    return (window.get(\"is_focused\") is True, ", "    return (False, ")]),
    (N, "ambiguous-guesses", [("        if len(apps) == 1:\n", "        if apps:\n")]),
    # Unread.
    (N, "new-never-unread", [("            if ident not in self.known or ident in renewed:\n                self.senders[ident] = row\n",
                              "            if ident not in self.known or ident in renewed:\n                pass\n")]),
    (N, "renewed-ignored", [("            if ident not in self.known or ident in renewed:\n", "            if ident not in self.known:\n")]),
    (N, "dismissed-stay", [("            if ident not in rows:\n                del self.senders[ident]\n", "            if ident not in rows:\n                pass\n")]),
    (N, "seen-never", [("        for ident in gone:\n            del self.senders[ident]\n        return bool(gone)\n", "        return False\n")]),
    (N, "not-seen-on-arrival", [("        self.known = set(rows)\n        self.seen(windows, name_of)\n", "        self.known = set(rows)\n")]),
    (N, "host-without-boundary", [('app_id.startswith(f"{prefix}-{host}_")', 'app_id.startswith(f"{prefix}-{host}")')]),
    (N, "unbounded", [("        while len(self.senders) > MAX_UNREAD:\n", "        while False:\n")]),
    (N, "counts-unresolved-too", [("            if window is not None:\n                result[", "            if True:\n                window = window or {\"id\": 0}\n                result[")]),
    # The controller.
    (C, "no-push-on-focus", [("                self.unread.seen(self.niri.windows.values(), spaces.app_name)\n                self.push_unread()\n",
                              "                self.unread.seen(self.niri.windows.values(), spaces.app_name)\n")]),
    (C, "seen-at-every-focus", [("            self.push_unread()\n            if name == \"WindowFocusChanged\" or self.seen_due is None:",
                                 "            self.unread.seen(self.niri.windows.values(), spaces.app_name)\n"
                                 "            self.push_unread()\n            if name == \"WindowFocusChanged\" or self.seen_due is None:")]),
    (C, "seen-while-an-action-runs", [("            if self.flow_busy():\n                self.seen_due = now + SEEN_REST", "            if False:\n                self.seen_due = now + SEEN_REST")]),
    (C, "no-push-on-open-or-close", [('        if name in ("WindowOpenedOrChanged", "WindowsChanged", "WindowClosed", "WindowFocusChanged") \\\n',
                                      '        if name in ("WindowFocusChanged",) \\\n')]),
    (C, "no-unread-on-watch", [("                self.send(client, self.unread_line)\n", "")]),
    (C, "no-sync", [("                self.unread.sync(request[\"notifications\"], renewed, self.niri.windows.values(), spaces.app_name)\n", "")]),
    # flow-spaces focus-sender.
    (S, "group-ends-not-first", [("    for ident in [*ends, member[\"id\"]]:\n", "    for ident in [member[\"id\"]]:\n")]),
    (S, "no-workspace-switch", [("                if window.get(\"workspace_id\") != workspace[\"id\"]:\n                    command(\"action\", \"focus-window\", \"--id\", window[\"id\"])\n",
                                 "                if False:\n                    command(\"action\", \"focus-window\", \"--id\", window[\"id\"])\n")]),
    (S, "no-overview-close", [("            command(\"action\", \"focus-window\", \"--id\", window[\"id\"])  # a Layer\n        command(\"action\", \"close-overview\")\n",
                               "            command(\"action\", \"focus-window\", \"--id\", window[\"id\"])  # a Layer\n")]),
    (S, "focus-not-remembered", [("            focus_space(space, member)\n            remember_focus(space, member)\n", "            focus_space(space, member)\n")]),
    (S, "focus-change-ignored", [("                    if workspace[\"id\"] != window.get(\"workspace_id\"):\n                        raise ValueError(\"Focus changed",
                                  "                    if False:\n                        raise ValueError(\"Focus changed")]),
    (S, "no-window-is-an-error", [("            if window is None:\n                op, arg = \"refresh\", None\n",
                                   "            if window is None:\n                raise ValueError(\"No window\")\n")]),
    # The shell.
    (Q, "whole-body-sent", [("body: originHint(notification.body)", "body: notification.body")]),
    (Q, "hint-is-the-body", [('        const text = String(body || "").trim(), end', '        return String(body || "")\n        const text = String(body || "").trim(), end')]),
    (Q, "click-no-route", [('        spaceAction("focus-sender", sender)\n', "")]),
    (Q, "click-no-default", [("        if (action) action.invoke()\n", "        if (false) action.invoke()\n")]),
    (Q, "replacement-not-renewed", [("root.showBanner(notification); root.tellNotifications(notification.id) }", "root.showBanner(notification); root.tellNotifications() }")]),
    (Q, "dot-ignores-motion", [("onVisibleChanged: if (visible && root.motionQuick) unreadAppear.restart()", "onVisibleChanged: if (visible) unreadAppear.restart()")]),
    (Q, "no-overview-dot", [("                        UnreadDot { x: card.width - width - 10; y: 10; count: root.unreadCount(spaceCard.modelData.members.map(m => m.id)) }\n", "")]),
    (Q, "pin-not-said", [('                                                + (unread ? ", " + unread + " unread" : "")\n', "")]),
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
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "test_notify_sender"], cwd=work / "tests",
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
