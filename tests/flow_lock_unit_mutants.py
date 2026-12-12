#!/usr/bin/env python3
"""Neutralised copies of the supervisor (session/flow_lock.py) against tests/test_flow_lock.py: each must fail a test.

    python3 tests/flow_lock_unit_mutants.py [NAME,...]

Each mutant changes one line (exactly one match; symbols kept) in a copy of session/ and tests/ in a temporary folder, and runs
the unit tests there. The guest-side mutants are tests/flow_lock_mutants.py.
"""
import shutil, subprocess, sys, tempfile
from pathlib import Path
repo = Path(__file__).resolve().parents[1]; work = Path(tempfile.mkdtemp(prefix="flow-lock-mutants-")) / "w"
M = [
 ("confirm-unlock", "if wait_for(lambda: session_locked(self.env) is not True, UNLOCK_CONFIRM):", "if True:"),
 ("give-up-after-locking", "        if self.has_locked or session_locked(self.env):\n            return None", "        if False:\n            return None"),
 ("swaylock-no-timeout", "readable, _, _ = select.select([ready], [], [], READY_TIMEOUT)", "readable, _, _ = select.select([ready], [], [], None)"),
 ("swaylock-no-kill", "                swaylock.kill()\n", "                pass\n"),
 ("no-pam-check", "if not os.path.exists(os.path.join(PAM_DIR, service)):", "if False:"),
 ("busy-returns-at-once", "            hint = session_locked(env)\n", "            hint = True\n"),
 ("busy-timeout-succeeds", "                return 1\n            time.sleep(0.1)", "                return 0\n            time.sleep(0.1)"),
 ("hup-not-ignored", "    signal.signal(signal.SIGHUP, signal.SIG_IGN)\n", "    pass\n"),
 ("int-not-ignored", "    signal.signal(signal.SIGINT, signal.SIG_IGN)\n", "    pass\n"),
 ("lock-same-session", "stdin=subprocess.DEVNULL, start_new_session=True)\n        except OSError as error:\n            log(f\"cannot start the lock", "stdin=subprocess.DEVNULL, start_new_session=False)\n        except OSError as error:\n            log(f\"cannot start the lock"),
 ("swaylock-exit0-unlocks", "            if status == 0 and is_ready:", "            if status == 0:"),
 ("swaylock-death-counts", "                remove(self.marker)\n                time.sleep(SWAYLOCK_PAUSE)\n                continue", "                failures += 1\n                time.sleep(SWAYLOCK_PAUSE)\n                continue"),
 ("no-kill-on-timeout", "                lock.kill()\n", "                pass\n"),
 ("cores-on", "    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))\n", "    pass\n"),
 ("session-from-environment", 'return loginctl(env, "show-user", str(os.getuid()), "-p", "Display", "--value") or None', 'return env.get("XDG_SESSION_ID") or None'),
 ("empty-display-is-a-session", '"-p", "Display", "--value") or None', '"-p", "Display", "--value")'),
 ("lock-test-rule-wider", 'TEST_SERVICE = re.compile(r"flow-lock-test[a-z0-9-]*")', 'TEST_SERVICE = re.compile(r".+")'),
]
only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
bad = []
for name, old, new in M:
    if only and name not in only: continue
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    f = work / "session" / "flow_lock.py"; t = f.read_text()
    assert t.count(old) == 1, (name, t.count(old))
    f.write_text(t.replace(old, new))
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", "-v", "tests.test_flow_lock"], cwd=work, capture_output=True, text=True, timeout=150)
    except subprocess.TimeoutExpired as e:
        err = (e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
        last = [l for l in err.splitlines() if l.startswith("test_")][-1:]
        print(f"caught? {name}: the suite hung (150 s), last test started: {last}", flush=True); continue
    fails = [l for l in r.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
    print(f"{'caught' if r.returncode else 'MISSED'}  {name}: {'; '.join(fails) if fails else r.stderr.strip().splitlines()[-1]}", flush=True)
    if not r.returncode: bad.append(name)
shutil.rmtree(work.parent, ignore_errors=True)
print("missed:", bad or "none")
sys.exit(1 if bad else 0)
