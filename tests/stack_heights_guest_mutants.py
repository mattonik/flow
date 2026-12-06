"""Shows that the stack heights smoke fails when what it covers is switched off, in a Niri session (the guest): each
mutant is a copy of CHECKOUT with one exact text replaced, its symbols kept, and the smoke must fail.

    python3 tests/stack_heights_guest_mutants.py CHECKOUT WORK [MUTANT...]

WORK is a folder for the copies, emptied for each one. Hold the screen lock around it, as for the smoke. A removed
app's heights are not here: Niri's weights keep the others' proportions without Flow, and the case where they
would not (a height fixed with Niri's keys) is the unit tests' (``remove-no-heights``), as is the order of rows.
"""
import shutil
import subprocess
import sys
from pathlib import Path

S = "session/spaces.py"
M = [
 ("no-unfix", S, '        ask(median, heights[median])\n        act("action", "reset-window-height", "--id", ids[median])\n',
  ""),
 # No pause and the first read: each height request follows the last without waiting for the apps to commit.
 ("no-commit-wait", S, "        pause(0.05)\n        _, live = look()", "        _, live = look()"),
 ("no-commit-wait", S, "        if now == last and (expected is None", "        if True or now == last and (expected is None"),
 ("direct-shares", S, "            x = q * height * heights[k + 1] / (rest + q * heights[k + 1])", "            x = ratios[k] * height"),
 ("tabs-not-seen", S, "    return len(heights) > 1 and sum(heights) > height + len(heights)", "    return False"),
 ("not-saved", S, '        group_store.set_stack_ratios(group, {w["app_id"]: v for w, v in zip(found, values)})\n        remember_focus',
  "        remember_focus"),
 ("layout-no-heights", S, "            restore_heights(group, checked(goal))\n", ""),
 ("add-keeps-niri", S, "            if measured and not tabbed(measured, height):", "            if False:"),
 # The band is seen only with the development shell keeping one (--band).
 ("no-band", S, '    return logical_height - reserved_height(workspace.get("output"))', "    return logical_height"),
 ("no-projection", S, '            if heights and not space["tabbed"]:\n                # Shares',
  '            if False:\n                # Shares'),
 ("switcher-widths-only", "session/shell.qml",
  'visible: memberColumn.grouped && !!memberColumn.space.shares && (side || !memberColumn.space.tabbed)',
  'visible: memberColumn.grouped && !!memberColumn.space.shares && side'),
]
src, work = Path(sys.argv[1]), Path(sys.argv[2])
only = sys.argv[3:]
shots = ["--shots", str(work / "shots")]
EXTRA = {"switcher-widths-only": shots, "no-band": shots + ["--band"]}
bad = 0
# A mutant of several entries (one name) gets all its replacements in one copy.
for name in dict.fromkeys(m[0] for m in M):
    if only and name not in only:
        continue
    copy = work / "mutant"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns("__pycache__"))
    broken = False
    for _, path, old, new in (m for m in M if m[0] == name):
        f = copy / path
        text = f.read_text()
        if text.count(old) != 1:
            broken = True
            break
        f.write_text(text.replace(old, new))
    if broken:
        print(f"BROKEN {name}: old text found {text.count(old)} times", flush=True); bad += 1; continue
    # The switcher's mutant is seen only by the development shell's check, the band's only with its band.
    extra = EXTRA.get(name, [])
    r = subprocess.run([sys.executable, "-B", str(copy / "tests/niri_group_stack_heights_smoke.py"), *extra],
                       capture_output=True, text=True, timeout=600)
    line = (r.stderr.strip().splitlines() or [""])[-1]
    if r.returncode and "test failed" in line:
        print(f"ok   {name}: {line}", flush=True)
    else:
        print(f"MISS {name}: exit {r.returncode} {line or r.stdout.strip().splitlines()[-1:]}", flush=True); bad += 1
shutil.rmtree(work / "mutant", ignore_errors=True)
print(f"{bad} missed or broken")
