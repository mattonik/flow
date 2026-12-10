"""Neutralise each new swipe behaviour in a copy of the tree (symbols kept) and run the tests that should catch it."""
import shutil, subprocess, sys, tempfile
from pathlib import Path
SRC = Path(sys.argv[1])
TESTS = ["tests.test_swipe", "tests.test_display_pins", "tests.test_spaces", "tests.test_oom_notice",
         "tests.test_flow_controller", "tests.test_layers"]
M = [
 ("gesture display ignored", "session/spaces.py",
  'moved = next((b for b in began if b[1].get("active_window_id") != b[0]["id"]), None)', 'moved = None'),
 ("ambiguous swipe lands anyway", "session/spaces.py", 'if moved is None and len(active) > 1:', 'if False:'),
 ("ambiguous swipe makes the focused place whole elsewhere", "session/spaces.py",
  'if began[0][1]["id"] != workspace["id"]:', 'if False:'),
 ("layer beneath record ignored", "session/spaces.py",
  'window = beneath if beneath in tiled else max(', 'window = max('),
 ("layer base fallback not by focus time", "session/spaces.py",
  'else max(tiled, key=focus_time, default=None)', 'else min(tiled, key=focus_time, default=None)'),
 ("layer base not found", "session/spaces.py",
  'window = beneath if beneath in tiled else max(tiled, key=focus_time, default=None)', 'window = window'),
 ("layer not kept on stay", "session/spaces.py", '                if layer and target == index:', '                if False:'),
 ("inactive workspace accepted", "session/spaces.py",
  'if window is not None and window.get("workspace_id") in active:',
  'if window is not None:\n            active.setdefault(window.get("workspace_id"), {"id": window.get("workspace_id")})'),
 ("run_locked display not moved", "session/spaces.py",
  '            arg, workspace, swipe = swipe_start(arg, workspace, workspaces, windows)\n            display = here(workspace)',
  '            arg, _, swipe = swipe_start(arg, workspace, workspaces, windows)'),
 ("key may stay", "session/spaces.py", ' or (arg == "stay" and swipe is None)', ''),
 ("landing not recorded", "session/spaces.py", '                LANDED[0] = member["id"]\n', ''),
 ("kept Layer not recorded on stay", "session/spaces.py",
  '                    command("action", "focus-window", "--id", layer["id"])\n                    LANDED[0] = layer["id"]\n',
  '                    command("action", "focus-window", "--id", layer["id"])\n'),
 ("landed not printed", "session/spaces.py", 'result["landed"] = LANDED[0]', 'result["landed"] = None'),
 ("landed not reset", "session/spaces.py", '    LANDED[0] = None\n    try:', '    try:'),
 ("no refresh hold in step", "session/flow_controller.py",
  ' or now >= safety) and not self.swiping():', ' or now >= safety):'),
 ("no refresh hold in deadline", "session/flow_controller.py",
  'for due in (None if swiping else self.coalescer.due(),', 'for due in (self.coalescer.due(),'),
 ("no swipe deadline", "session/flow_controller.py",
  '            deadlines.append(self.swipe_since + SWIPE_HOLD)', '            pass'),
 ("hold has no limit", "session/flow_controller.py",
  ' and \\\n            time.monotonic() - self.swipe_since < SWIPE_HOLD', ''),
 ("landing doesn't restart the hold", "session/flow_controller.py",
  '        self.swipe_since = time.monotonic()  # the hold on refreshes', '        pass  #'),
 ("inactive session lands", "session/flow_controller.py",
  ' and not self.overview_open and self.touchpads.session_active():', ' and not self.overview_open:'),
 ("began_on always asks", "session/flow_controller.py", 'if self.niri.ready and not ask else', 'if False else'),
 ("began_on never asks after landing", "session/flow_controller.py",
  'self.swipe_from = self.began_on(ask=True, landed=landed)', 'self.swipe_from = self.began_on(landed=landed)'),
 ("waiting swipe ignores landed", "session/flow_controller.py",
  'start = self.began_on(ask=True, landed=landed)', 'start = self.began_on(ask=True)'),
 ("LANDING ignores landed", "session/flow_controller.py",
  'self.swipe_from = self.began_on(ask=True, landed=landed)', 'self.swipe_from = self.began_on(ask=True)'),
 ("landed not read", "session/flow_controller.py",
  'landed = result.get("landed") if isinstance(result, dict) else None', 'landed = None'),
 ("began_on landed ignored", "session/flow_controller.py", '                ident = landed', '                pass'),
 ("began_on focused not first", "session/flow_controller.py",
  'key=lambda w: not w.get("is_focused"))', 'key=lambda w: bool(w.get("is_focused")))'),
 ("began_on beneath dropped", "session/flow_controller.py",
  'starts.append(f"{ident}:{beneath}" if floating and beneath is not None else str(ident))', 'starts.append(str(ident))'),
 ("tiled not tracked", "session/flow_controller.py", '            self.track_tiled(name, event)\n', ''),
 ("tiled record takes Layers", "session/flow_controller.py",
  '            if window and not window.get("is_floating"):\n                self.tiled_active[data', '            if window:\n                self.tiled_active[data'),
 ("overview mid-swipe lands", "session/flow_controller.py",
  'if direction is None or start is None or self.overview_open:', 'if direction is None or start is None:'),
 ("no landing poll deadline", "session/flow_controller.py",
  '            deadlines.append(time.monotonic() + LANDING_POLL)', '            pass'),
 ("touchpad not routed", "session/flow_controller.py",
  '            elif key.data == "touchpad":\n                self.read_touchpads(now)', '            elif key.data == "touchpad":\n                pass'),
 ("main gives no touchpads", "session/flow_controller.py",
  'oom_notice.MONITOR, touchpads).serve()', 'oom_notice.MONITOR, None).serve()'),
 ("session_active ignores logind", "session/swipe.py",
  'return self.sd.sd_session_is_active(session.encode()) != 0', 'return True'),
 ("left boundary", "session/swipe.py", "<= -DISTANCE", "< -DISTANCE"),
 ("right boundary", "session/swipe.py", ">= DISTANCE", "> DISTANCE"),
 ("decide >=", "session/swipe.py", "abs(cx) > abs(cy)", "abs(cx) >= abs(cy)"),
]
def apply(tree, path, old, new):
    f = tree / path; s = f.read_text()
    if s.count(old) != 1: return False
    f.write_text(s.replace(old, new)); return True
src_swipe = (SRC / "session/swipe.py").read_text()
import re
ONLY = sys.argv[2:]
for name, path, old, new in M:
    if ONLY and name not in ONLY: continue
    with tempfile.TemporaryDirectory() as d:
        tree = Path(d) / "t"
        shutil.copytree(SRC, tree, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs"))
        if not apply(tree, path, old, new):
            print(f"NOT APPLIED  {name}"); continue
        r = subprocess.run([sys.executable, "-m", "unittest", *TESTS], cwd=tree, capture_output=True, text=True)
        tail = r.stderr.strip().splitlines()[-1]
        print(f"{'killed  ' if r.returncode else 'SURVIVED'}  {name}: {tail}")
