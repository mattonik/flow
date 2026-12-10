"""Neutralise each new swipe behaviour in a copy of the tree (symbols kept) and run the tests that should catch it."""
import shutil, subprocess, sys, tempfile
from pathlib import Path
SRC = Path(sys.argv[1])
TESTS = ["tests.test_swipe", "tests.test_display_pins", "tests.test_spaces", "tests.test_oom_notice",
         "tests.test_flow_controller", "tests.test_layers"]
M = [
 ("gesture display ignored", "session/spaces.py",
  'window, gesture = next(((w, ws) for w, ws in began if ws.get("active_window_id") != w["id"]), began[0])',
  'window, gesture = began[0]'),
 ("layer base not found", "session/spaces.py",
  '        window = max(tiled, key=focus_time, default=None)\n', '        window = window\n'),
 ("layer base not by focus time", "session/spaces.py",
  'window = max(tiled, key=focus_time, default=None)', 'window = min(tiled, key=focus_time, default=None)'),
 ("layer not kept on stay", "session/spaces.py",
  '                if layer and target == index:', '                if False:'),
 ("inactive workspace accepted", "session/spaces.py",
  'if window is not None and window.get("workspace_id") in active:',
  'if window is not None:\n            active.setdefault(window.get("workspace_id"), {"id": window.get("workspace_id")})'),
 ("run_locked display not moved", "session/spaces.py",
  '            arg, workspace, swipe = swipe_start(arg, workspace, workspaces, windows)\n            display = here(workspace)',
  '            arg, _, swipe = swipe_start(arg, workspace, workspaces, windows)'),
 ("key may stay", "session/spaces.py", ' or (arg == "stay" and swipe is None)', ''),
 ("no refresh hold in step", "session/flow_controller.py",
  ' and not self.swiping():\n            busy = not self.refresh(now)', ':\n            busy = not self.refresh(now)'),
 ("no refresh hold in deadline", "session/flow_controller.py",
  'for due in (None if swiping else self.coalescer.due(),', 'for due in (self.coalescer.due(),'),
 ("hold has no limit", "session/flow_controller.py",
  ' and \\\n            time.monotonic() - self.swipe_since < SWIPE_HOLD', ''),
 ("inactive session lands", "session/flow_controller.py",
  ' and not self.overview_open and swipe.session_active():', ' and not self.overview_open:'),
 ("began_on always asks", "session/flow_controller.py",
  'if self.niri.ready and not ask else', 'if False else'),
 ("began_on never asks after landing", "session/flow_controller.py",
  'self.swipe_from = self.began_on(ask=True)', 'self.swipe_from = self.began_on()'),
 ("began_on focused not first", "session/flow_controller.py",
  'key=lambda w: not w.get("is_focused"))', 'key=lambda w: bool(w.get("is_focused")))'),
 ("overview mid-swipe lands", "session/flow_controller.py",
  'if direction is None or start is None or self.overview_open:', 'if direction is None or start is None:'),
 ("no landing poll deadline", "session/flow_controller.py",
  '            deadlines.append(time.monotonic() + LANDING_POLL)', '            pass'),
 ("touchpad not routed", "session/flow_controller.py",
  '            elif key.data == "touchpad":\n                self.read_touchpads(now)', '            elif key.data == "touchpad":\n                pass'),
 ("main gives no touchpads", "session/flow_controller.py",
  'oom_notice.MONITOR, touchpads).serve()', 'oom_notice.MONITOR, None).serve()'),
 ("session_active ignores record", "session/swipe.py", 'return "ACTIVE=0\\n" not in record.read()', 'return True'),
 ("left boundary", "session/swipe.py", None, None),
 ("decide >=", "session/swipe.py", None, None),
]
def apply(tree, path, old, new):
    f = tree / path; s = f.read_text()
    if s.count(old) != 1: return False
    f.write_text(s.replace(old, new)); return True
src_swipe = (SRC / "session/swipe.py").read_text()
import re
for name, path, old, new in M:
    if old is None:
        if name == "left boundary":
            m = re.search(r"<= -DISTANCE", src_swipe); old, new = "<= -DISTANCE", "< -DISTANCE"
        else:
            old, new = "abs(cx) > abs(cy)", "abs(cx) >= abs(cy)"
    with tempfile.TemporaryDirectory() as d:
        tree = Path(d) / "t"
        shutil.copytree(SRC, tree, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs"))
        if not apply(tree, path, old, new):
            print(f"NOT APPLIED  {name}"); continue
        r = subprocess.run([sys.executable, "-m", "unittest", *TESTS], cwd=tree, capture_output=True, text=True)
        tail = r.stderr.strip().splitlines()[-1]
        print(f"{'killed  ' if r.returncode else 'SURVIVED'}  {name}: {tail}")
