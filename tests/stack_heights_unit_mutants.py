"""Shows that the unit tests of stack heights fail when what they cover is switched off: each mutant is a copy of the
tree (in a temporary folder) with one exact line or value replaced, its symbols kept, and the named tests must fail.

    python3 tests/stack_heights_unit_mutants.py CHECKOUT [MUTANT...]

Committed heights are waited for (``column_heights``) only where an app is slower than Niri; the fake Niri commits
at once, so that wait is shown in the guest (``niri_group_stack_heights_smoke.py``).
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

src = Path(sys.argv[1])
T = "tests.test_stack_heights"
S = "session/spaces.py"
M = [
 # Niri's column heights
 ("no-unfix", S, '        ask(median, heights[median])\n        act("action", "reset-window-height", "--id", ids[median])\n',
  "", T),
 ("unfix-without-conversion", S, "        if median == fixed:\n            # Giving", "        if False:\n            # Giving", T),
 ("direct-shares", S, "            x = q * height * heights[k + 1] / (rest + q * heights[k + 1])",
  "            x = ratios[k] * height", T),
 ("one-pass", S, "        if not clamped:\n            break", "        break", T),
 ("always-two-passes", S, "        if not clamped:\n            break", "        if False:\n            break", T),
 ("clamp-not-seen", S, "            clamped = clamped or any(h > e + 1 for h, e in zip(heights, expected))",
  "            clamped = False", T),
 ("tabs-not-seen", S, "    return len(heights) > 1 and sum(heights) > height + len(heights)", "    return False", T),
 ("no-final-check", S, "    return heights if widths_settled(heights, ratios, height) else None", "    return heights", T),
 # The step
 ("shares-of-total", S, "        before = [h / height for h in measured]\n        direction = 1 if op == \"member-taller\"",
  "        before = [h / sum(measured) for h in measured]\n        direction = 1 if op == \"member-taller\"", T),
 ("no-put-back", S, "            try:\n                apply_heights(ids, before, height)\n", "            try:\n                pass\n", T),
 ("not-saved", S, "        group_store.set_stack_ratios(group, {w[\"app_id\"]: v for w, v in zip(found, values)})\n        remember_focus",
  "        remember_focus", T),
 ("member-order", S, "        found = sorted(found, key=lambda w: position(w)[1])\n", "", T),
 ("no-buttons", S, '                space["can_taller"] = [can_resize(exact, i, 1) for i in range(len(exact))]',
  '                space["can_taller"] = [True for i in range(len(exact))]', T),
 ("shown-of-total", S, "                exact = [h / (height or sum(heights)) for h in heights]",
  "                exact = [h / sum(heights) for h in heights]", T),
 # Adding and removing
 ("add-keeps-niri", S, "            if measured and not tabbed(measured, size[1]):", "            if False:", T),
 ("add-refusal-kept", S, '                        command("action", "consume-or-expel-window-right", "--id", neighbor["id"])\n',
  "", T),
 ("remove-no-heights", S, "            try:\n                restore_heights(group, kept)", "            try:\n                pass", T),
 # Where a stack is made or restored
 ("layout-no-heights", S, "            restore_heights(group, checked(goal))\n", "", T),
 ("layout-refusal-fails", S, "            restore_heights(group, checked(goal))\n",
  "            if restore_heights(group, checked(goal)) is False:\n                raise ValueError(\"refused\")\n", T),
 ("leave-not-kept", S, "                group_store.set_stack_ratios(group, {w[\"app_id\"]: h for w, h in zip(ordered, heights)})",
  "                pass", T),
 ("move-no-heights", S, "        try:\n            restore_heights(group, ordered)", "        try:\n            pass", T),
 ("rejoin-no-heights", S, "        try:\n            restore_heights(group, joined)", "        try:\n            pass", T),
 ("recovery-no-heights", "session/restore.py", "                if len(snapshot_matches) == 1:\n                    joined",
  "                if False:\n                    joined", T),
 ("recovery-not-reported", "session/restore.py",
  '                            report.append("Application size constraints prevented recovery of Group heights")',
  "                            pass", T),
 # Saved with the Group
 ("any-shares-valid", "session/groups.py", '    return "stack_ratios" not in group or (\n        isinstance(shares, dict)',
  '    return True or (\n        isinstance(shares, dict)', T),
 ("stale-shares-used", "session/groups.py", '    if not isinstance(shares, dict) or set(shares) != set(group["members"]):',
  '    if not isinstance(shares, dict):', T),
 ("remap-drops", "session/groups.py", "    if stack:\n        set_stack_ratios(", "    if False:\n        set_stack_ratios(", T),
]
only = sys.argv[2:]
bad = 0
# First the tree as it is: each module the mutants name must pass, or a failure below proves nothing.
for module in sorted({".".join(tests.split(".")[:2]) for *_, tests in M if not only or _[0] in only}):
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "t"
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs", "*.png"))
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", module], cwd=dst, capture_output=True, text=True,
                           timeout=300)
        tail = (r.stderr.strip().splitlines() or [""])[-1]
        print(f"{'ok  ' if r.returncode == 0 else 'BROKEN'} unchanged: {module} {'passes' if r.returncode == 0 else 'fails'} ({tail})")
        bad += r.returncode != 0
for name, path, old, new, tests in M:
    if only and name not in only:
        continue
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "t"
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs", "*.png"))
        f = dst / path
        text = f.read_text()
        if text.count(old) != 1:
            print(f"BROKEN {name}: old text found {text.count(old)} times"); bad += 1; continue
        f.write_text(text.replace(old, new))
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", tests], cwd=dst, capture_output=True, text=True,
                           timeout=300)
        tail = (r.stderr.strip().splitlines() or [""])[-1]
        failures = int(m.group(1)) if (m := re.search(r"failures=(\d+)", tail)) else 0
        errors = int(m.group(1)) if (m := re.search(r"errors=(\d+)", tail)) else 0
        if r.returncode != 0 and failures and not errors:
            print(f"ok   {name}: {tests} fails ({tail})")
        elif r.returncode != 0:
            # An error (a test that could not run) is not the mutation caught.
            print(f"?    {name}: {tests} fails without a clean failure ({tail})"); bad += 1
        else:
            print(f"MISS {name}: {tests} still passes ({tail})"); bad += 1
print(f"{bad} missed or broken")
