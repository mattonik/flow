"""flow-lock's supervisor (session/flow_lock.py, ADR-0015) against stand-in lock and swaylock programs.

Each stand-in reads its next step from a plan file, one line per start, and records how it was started:

- quickshell: ``ready0`` (reports locked, then exits 0 as after a successful unlock), ``ready3`` (locked, then exits 3:
  the lock was lost), ``readykill`` (locked, then dies of SIGKILL), ``exit255`` (fails to load), ``exit0`` (exits 0
  without ever locking), ``hang`` (never locks), ``ready-wait`` (locked, then waits for a file to exist and exits 0).
- swaylock: ``ready0`` (writes to --ready-fd, exits 0), ``fail2`` (exits 2 before locking), ``readykill``.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import flow_lock  # noqa: E402

QUICKSHELL = r"""#!/bin/sh
dir=$(dirname "$0")
step=$(head -n 1 "$dir/quickshell.plan"); sed -i.bak 1d "$dir/quickshell.plan"
printf '%s|%s|%s|%s|%s|%s|%s\n' "$*" "$FLOW_LOCK_READY" "$QS_DISABLE_CRASH_HANDLER" "$FLOW_LOCK_APPEARANCE" \
    "$FLOW_LOCK_REDUCE_MOTION" "$FLOW_LOCK_TEST_PAM_SERVICE" "$(ulimit -c)" >> "$dir/quickshell.calls"
case $step in
    ready0) echo $$ > "$FLOW_LOCK_READY"; exit 0 ;;
    ready3) echo $$ > "$FLOW_LOCK_READY"; exit 3 ;;
    readykill) echo $$ > "$FLOW_LOCK_READY"; kill -9 $$ ;;
    ready-wait) echo $$ > "$FLOW_LOCK_READY"; while [ ! -e "$dir/go" ]; do sleep 0.02; done; exit 0 ;;
    exit255) exit 255 ;;
    exit0) exit 0 ;;
    hang) echo $$ > "$dir/hang.pid"; exec sleep 30 ;;
    *) echo "no plan" >&2; exit 99 ;;
esac
"""

SWAYLOCK = r"""#!/bin/sh
dir=$(dirname "$0")
echo "$*" >> "$dir/swaylock.calls"
step=$(head -n 1 "$dir/swaylock.plan"); sed -i.bak 1d "$dir/swaylock.plan"
fd=
while [ $# -gt 0 ]; do [ "$1" = --ready-fd ] && fd=$2; shift; done
case $step in
    ready0) [ -n "$fd" ] && eval "echo >&$fd"; exit 0 ;;
    readykill) [ -n "$fd" ] && eval "echo >&$fd"; kill -9 $$ ;;
    fail2) exit 2 ;;
    *) echo "no plan" >&2; exit 99 ;;
esac
"""


class Stage:
    """A temporary folder with the stand-ins, a runtime directory and a home."""

    def __init__(self, quickshell=(), swaylock=()):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for name, body, plan in (("quickshell", QUICKSHELL, quickshell), ("swaylock", SWAYLOCK, swaylock)):
            path = self.dir / name
            path.write_text(body)
            path.chmod(0o755)
            (self.dir / f"{name}.plan").write_text("".join(f"{step}\n" for step in plan))
        self.runtime = self.dir / "run"
        self.runtime.mkdir(mode=0o700)
        self.home = self.dir / "home"
        (self.home / ".config").mkdir(parents=True)
        self.themes = self.dir / "themes"
        self.themes.mkdir()
        self.env = {"HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.runtime), "PATH": os.environ["PATH"]}
        self.programs = {"quickshell": str(self.dir / "quickshell"), "qml": "/store/lock.qml",
                         "swaylock": str(self.dir / "swaylock"), "themes": str(self.themes)}

    def argv(self, *user):
        return [arg for name, value in self.programs.items() for arg in (f"--{name}", value)] + ["--", *user]

    def calls(self, name):
        path = self.dir / f"{name}.calls"
        return path.read_text().splitlines() if path.exists() else []

    def close(self):
        self.tmp.cleanup()


class SupervisorTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("READY_TIMEOUT", 2.0), ("SWAYLOCK_PAUSE", 0.01), ("POLL", 0.01)):
            patcher = patch.object(flow_lock, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # main() ignores SIGHUP and SIGINT and turns core dumps off for good: not for the test runner itself. The tests that run
        # flow-lock as a process of its own see the real calls.
        self.signals = patch.object(flow_lock.signal, "signal").start()
        self.rlimit = patch.object(flow_lock.resource, "setrlimit").start()
        self.addCleanup(patch.stopall)

    def stage(self, **plans):
        stage = Stage(**plans)
        self.addCleanup(stage.close)
        return stage

    def run_main(self, stage, *user):
        return flow_lock.main(stage.argv(*user), stage.env)

    def test_an_unlock_ends_the_supervisor_with_success(self):
        stage = self.stage(quickshell=["ready0"])
        self.assertEqual(self.run_main(stage), 0)
        [call] = stage.calls("quickshell")
        argv, ready, no_crash_handler, look, motion, _, _ = call.split("|")
        self.assertEqual(argv, "-p /store/lock.qml")
        self.assertEqual(Path(ready).parent, stage.runtime)
        self.assertEqual((no_crash_handler, look, motion), ("1", "dark", "0"))
        self.rlimit.assert_called_once_with(flow_lock.resource.RLIMIT_CORE, (0, 0))
        self.assertEqual(stage.calls("swaylock"), [])
        self.assertEqual(sorted(p.name for p in stage.runtime.iterdir()), ["flow-lock.lock"])

    def test_a_killed_lock_is_started_again(self):
        stage = self.stage(quickshell=["readykill", "ready0"])
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 2)
        self.assertEqual(stage.calls("swaylock"), [])

    def test_a_lost_lock_is_started_again(self):
        stage = self.stage(quickshell=["ready3", "ready0"])
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 2)

    def test_three_exits_within_the_window_fall_back_to_swaylock(self):
        stage = self.stage(quickshell=["readykill", "ready3", "readykill", "ready0"], swaylock=["ready0"])
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 3)
        self.assertEqual(len(stage.calls("swaylock")), 1)

    def test_exits_outside_the_window_do_not_count(self):
        stage = self.stage(quickshell=["readykill", "readykill", "readykill", "ready0"])
        with patch.object(flow_lock, "RESTART_WINDOW", 0.0):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 4)
        self.assertEqual(stage.calls("swaylock"), [])

    def test_a_lock_that_fails_to_load_falls_back_to_swaylock_at_once(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["ready0"])
        start = time.monotonic()
        self.assertEqual(self.run_main(stage), 0)
        self.assertLess(time.monotonic() - start, 1.5)
        [call] = stage.calls("swaylock")
        self.assertTrue(call.startswith(f"--config {stage.themes}/swaylock-dark.conf --ready-fd "), call)

    def test_exit_zero_before_locking_is_no_unlock(self):
        stage = self.stage(quickshell=["exit0"], swaylock=["ready0"])
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("swaylock")), 1)

    def test_a_lock_that_never_locks_is_stopped_and_swaylock_takes_over(self):
        stage = self.stage(quickshell=["hang"], swaylock=["ready0"])
        with patch.object(flow_lock, "READY_TIMEOUT", 0.3):
            self.assertEqual(self.run_main(stage), 0)
        pid = int((stage.dir / "hang.pid").read_text())
        self.assertFalse(Path(f"/proc/{pid}").exists() if Path("/proc").exists() else _alive(pid))
        self.assertEqual(len(stage.calls("swaylock")), 1)

    def test_a_missing_quickshell_falls_back_to_swaylock(self):
        stage = self.stage(swaylock=["ready0"])
        stage.programs["quickshell"] = str(stage.dir / "no-such")
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("swaylock")), 1)

    def test_swaylock_is_retried_until_it_locks_and_restarted_after_it_dies_locked(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["fail2", "fail2", "readykill", "ready0"])
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("swaylock")), 4)

    def test_swaylock_that_never_locks_gives_up(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["fail2"] * 5)
        with patch.object(flow_lock, "SWAYLOCK_TRIES", 5):
            self.assertEqual(self.run_main(stage), 1)
        self.assertEqual(len(stage.calls("swaylock")), 5)

    def test_light_appearance_and_reduce_motion_reach_both_locks(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["ready0"])
        (stage.home / ".config" / "floe-appearance.ini").write_text("[General]\nlightMode=true\nreduceMotion=true\n")
        self.assertEqual(self.run_main(stage), 0)
        _, _, _, look, motion, _, _ = stage.calls("quickshell")[0].split("|")
        self.assertEqual((look, motion), ("light", "1"))
        self.assertIn("swaylock-light.conf", stage.calls("swaylock")[0])

    def test_a_users_own_swaylock_config_wins(self):
        stage = self.stage(swaylock=["ready0"])
        (stage.home / ".config" / "swaylock").mkdir()
        (stage.home / ".config" / "swaylock" / "config").write_text("color=000000\n")
        with patch.object(flow_lock.os, "execve", side_effect=SystemExit("exec")) as execve:
            with self.assertRaises(SystemExit):
                self.run_main(stage, "-f", "--show-failed-attempts")
        execve.assert_called_once_with(stage.programs["swaylock"],
                                       [stage.programs["swaylock"], "-f", "--show-failed-attempts"], stage.env)
        self.assertEqual(stage.calls("quickshell"), [])

    def test_a_second_flow_lock_leaves_the_lock_to_the_first(self):
        stage = self.stage(quickshell=["ready-wait"])
        first = subprocess.Popen([sys.executable, "-c", "import sys, flow_lock; sys.exit(flow_lock.main())", *stage.argv()],
                                 env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)))
        try:
            self.assertTrue(flow_lock.wait_for(lambda: (stage.runtime / "flow-lock.locked").exists(), 10))
            self.assertEqual(self.run_main(stage), 0)
            self.assertEqual(self.run_main(stage, "-f"), 0)
            self.assertEqual(len(stage.calls("quickshell")), 1)
        finally:
            (stage.dir / "go").touch()
            self.assertEqual(first.wait(10), 0)
        self.assertFalse((stage.runtime / "flow-lock.locked").exists())

    def test_daemonize_returns_once_locked_and_the_supervisor_goes_on(self):
        stage = self.stage(quickshell=["ready-wait"])
        code = subprocess.run([sys.executable, "-c", "import sys, flow_lock; sys.exit(flow_lock.main())", *stage.argv("-f")],
                              env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)), timeout=20).returncode
        self.assertEqual(code, 0)
        self.assertTrue((stage.runtime / "flow-lock.locked").exists())
        # No core dumps for the lock (its core could hold a typed password).
        self.assertEqual(stage.calls("quickshell")[0].split("|")[6], "0")
        (stage.dir / "go").touch()
        self.assertTrue(flow_lock.wait_for(lambda: not (stage.runtime / "flow-lock.locked").exists(), 10))

    def test_daemonize_fails_when_nothing_could_lock(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["fail2"] * 3)
        script = "import sys, flow_lock; flow_lock.SWAYLOCK_TRIES = 3; flow_lock.SWAYLOCK_PAUSE = 0.01; sys.exit(flow_lock.main())"
        code = subprocess.run([sys.executable, "-c", script, *stage.argv("-f")],
                              env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)), timeout=20).returncode
        self.assertEqual(code, 1)

    def test_the_wrapper_must_name_every_program(self):
        with self.assertRaises(SystemExit):
            flow_lock.parse(["--quickshell", "q", "--"])
        with self.assertRaises(SystemExit):
            flow_lock.parse(["-f"])


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class ShippedConfigTest(unittest.TestCase):
    """The test-only PAM variable is read by the lock and set by the guest smoke, never by what Flow installs."""

    def test_no_shipped_file_sets_the_test_pam_service(self):
        root = Path(__file__).parents[1]
        for path in [root / "modules" / "flow.nix", root / "flake.nix", *sorted((root / "session").iterdir())]:
            if path.is_file() and path.name != "lock.qml":
                self.assertNotIn("FLOW_LOCK_TEST_PAM_SERVICE", path.read_text(errors="replace"), path)
        lock = (root / "session" / "lock.qml").read_text()
        self.assertIn('Quickshell.env("FLOW_LOCK_TEST_PAM_SERVICE")', lock)


if __name__ == "__main__":
    unittest.main()
