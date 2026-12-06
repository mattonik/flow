"""Shows that the unit tests of ADR-0019 (memory pressure) fail when what they cover is switched off: each mutant is a copy
of the tree (in a temporary folder) with one exact line or value replaced, its symbols kept, and the named tests must fail.

    python3 tests/memory_pressure_unit_mutants.py CHECKOUT [MUTANT...]

``pdeathsig`` needs Linux (its test is skipped elsewhere, and then counts as missed).
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

src = Path(sys.argv[1])
M = [
 ("lock-call-site", "session/flow_lock.py", "    into_desktop_slice(env)\n    try:", "    try:", "tests.test_flow_lock"),
 ("lock-wait-move", "session/flow_lock.py", "    while (cgroup := own_cgroup()) is not None and not cgroup.endswith(scope):", "    while False:", "tests.test_flow_lock"),
 ("lock-slice-value", "session/flow_lock.py", '"Slice", "s", "session.slice"', '"Slice", "s", "app.slice"', "tests.test_flow_lock"),
 ("long-name", "session/launching.py", "    if unit and len(unit) > UNIT_NAME_MAX:", "    if False:", "tests.test_launching"),
 ("shell-scope", "session/shell.qml", '.concat(scope, ["--"], command)', '.concat([], ["--"], command)', "tests.test_launching"),
 ("shell-id", "session/shell.qml", 'root.launchApp(["flow-connection-editor"], "nm\\\\x2dconnection\\\\x2deditor")', 'root.launchApp(["flow-connection-editor"], "nm-connection-editor")', "tests.test_launching"),
 ("keyboard-slice", "session/shell.qml", '"--slice=session.slice",\n', '\n', "tests.test_launching"),
 ("urgency-value", "session/shell.qml", "readonly property int memoryNoticeUrgency: 2", "readonly property int memoryNoticeUrgency: 1", "tests.test_oom_notice"),
 ("urgency-call-site", "session/shell.qml", '"urgency", "y", String(memoryNoticeUrgency), "-1"])', '"urgency", "y", "1", "-1"])', "tests.test_oom_notice"),
 ("id-not-shown", "session/oom_notice.py", 'return {"app": name_of(app_id) if app_id else None, "app_id"', 'return {"app": (name_of(app_id) if app_id else None) or app_id, "app_id"', "tests.test_oom_notice"),
 ("healthy-reset", "session/flow_controller.py", "                self.oom_ends = 0\n", "                pass\n", "tests.test_oom_notice"),
 ("retry-cap", "session/flow_controller.py", "min(OOM_RETRY * 2 ** self.oom_ends, OOM_RETRY_MAX)", "OOM_RETRY * 2 ** self.oom_ends", "tests.test_oom_notice"),
 ("partial-line", "session/flow_controller.py", '*lines, self.oom_buffer = self.oom_buffer.split(b"\\n")', 'lines, self.oom_buffer = self.oom_buffer.split(b"\\n"), b""', "tests.test_oom_notice"),
 ("watcher-kill", "session/flow_controller.py", "                self.oom.kill()\n", "                pass\n", "tests.test_oom_notice"),
 ("pdeathsig", "session/flow_controller.py", "        prctl(PR_SET_PDEATHSIG, signal.SIGTERM)\n", "        pass\n", "tests.test_oom_notice.WatchTest.test_the_watcher_dies_with_a_controller_killed_by_sigkill"),
]
only = sys.argv[2:]
bad = 0
# First the tree as it is: each module the mutants name must pass, or a failure below proves nothing.
for module in sorted({".".join(tests.split(".")[:2]) for *_, tests in M if not only or _[0] in only}):
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "t"
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs", "*.png"))
        r = subprocess.run([sys.executable, "-m", "unittest", module], cwd=dst, capture_output=True, text=True, timeout=300)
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
        r = subprocess.run([sys.executable, "-m", "unittest", tests], cwd=dst, capture_output=True, text=True, timeout=300)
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
