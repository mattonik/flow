"""Shows that the direct resize smoke fails when what it covers is switched off, in a Niri session (the guest): each
mutant is a copy of CHECKOUT with one exact text replaced, its symbols kept, and the smoke (development shell mode)
must fail on one of its own checks.

    python3 tests/direct_resize_guest_mutants.py CHECKOUT WORK [MUTANT...]

WORK is a folder for the copies, emptied for each one. Hold the screen lock around it, as for the smoke.

Some mutants matter only with one Niri: the input-idle wait only where Niri says nothing of drags (as released), the
edges only where it reports them (Flow's patch, patches/niri-resize-edges.patch). Each is run where it matters and
listed as skipped elsewhere, so run this once on each Niri.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

S, C, Q = "session/spaces.py", "session/flow_controller.py", "session/shell.qml"
RELEASED, EDGES = False, True  # the Niri a mutant needs: as released, or Flow's (untagged: either)
M = [
 # The keys reach the step through the shell.
 ("shell-no-resize", Q, '            root.spaceAction("resize", direction)\n', ""),
 # A refusal is a toast, from a key or a settle, and leaves no error for Desk.
 ("key-refusal-silent", Q, "                        root.showToast(result.error)\n                    } else if (result.error) {",
  "                    } else if (result.error) {"),
 ("key-refusal-kept", Q, '                    if (result.error && spacesProcess.command[1] === "resize") {',
  '                    if (result.error && spacesProcess.command[1] === "resize-never") {'),
 ("settle-refusal-silent", Q, "                else if (message.resize_refused) root.showToast(message.resize_refused)\n",
  "                else if (message.resize_refused) {}\n"),
 # A drag is settled at all, and only once it ends.
 ("no-settle", C, "            self.settle(now)\n", "            pass\n"),
 ("no-input-idle", C, "        if not self.niri_edges and any(c.input_busy for c in self.clients):", "        if False:", RELEASED),
 ("shell-no-idle", Q, "        onIsIdleChanged: root.tellInputIdle()", "        onIsIdleChanged: {}", RELEASED),
 ("idle-respects-inhibitors", Q, "        respectInhibitors: false\n        onIsIdleChanged", "        respectInhibitors: true\n        onIsIdleChanged",
  RELEASED),
 # With Flow's Niri: no settle while it says a drag goes on, and the app on the held edge's side gives.
 ("drag-not-held", C, "        if not self.resized or self.settler is not None or self.dragging:",
  "        if not self.resized or self.settler is not None:", EDGES),
 ("edges-not-passed", C, '            settle["edges"] = {str(drag[0]): drag[1]}', "            pass", EDGES),
 ("edges-ignored-side", S, '        held = held_edge(found, edges, ("left", "right"))', "        held = None", EDGES),
 ("edges-ignored-stack", S, '    held = held_edge(found, edges, ("top", "bottom"))', "    held = None", EDGES),
 # The dragged app is the focused one: in a stack Niri shares a drag among the other apps.
 ("no-focus-pick", S, '    index = next((i for i, w in enumerate(found) if w.get("is_focused")), None)', "    index = None",
  RELEASED),
 # Leaving tabs brings back the saved heights.
 ("tabs-no-restore", S, "            try:\n                restore_heights(group, found)\n            except",
  "            try:\n                pass\n            except"),
]
src, work = Path(sys.argv[1]), Path(sys.argv[2])
only = sys.argv[3:]
windows = json.loads(subprocess.run(["niri", "msg", "--json", "windows"], capture_output=True, text=True,
                                    check=True).stdout)
if not windows:
    sys.exit("Open a window first: the Niri running is told by a window's layout")
edges = "interactive_resize_edges" in windows[0].get("layout", {})
print(f"Niri {'with' if edges else 'without'} interactive_resize_edges", flush=True)
bad = 0
for name, path, old, new, *needs in M:
    if only and name not in only:
        continue
    if needs and needs[0] != edges:
        print(f"skip {name}: for a Niri {'with' if needs[0] else 'without'} interactive_resize_edges", flush=True)
        continue
    copy = work / "mutant"
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns("__pycache__"))
    f = copy / path
    text = f.read_text()
    if text.count(old) != 1:
        print(f"BROKEN {name}: old text found {text.count(old)} times", flush=True); bad += 1; continue
    f.write_text(text.replace(old, new))
    r = subprocess.run([sys.executable, "-B", str(copy / "tests/niri_group_direct_resize_smoke.py")],
                       capture_output=True, text=True, timeout=900)
    line = (r.stderr.strip().splitlines() or [""])[-1]
    if r.returncode and line.startswith("RuntimeError: "):  # one of the smoke's own checks
        print(f"ok   {name}: {line[:300]}", flush=True)
    else:
        print(f"MISS {name}: exit {r.returncode} {line[:300] or r.stdout.strip().splitlines()[-1:]}", flush=True); bad += 1
shutil.rmtree(work / "mutant", ignore_errors=True)
print(f"{bad} missed or broken")
