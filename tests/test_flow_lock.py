"""flow-lock's supervisor (session/flow_lock.py, ADR-0015) against stand-in lock and swaylock programs.

Each stand-in reads its next step from a plan file, one line per start, and records how it was started:

- quickshell: ``ready0`` (reports locked, then exits 0 as after a successful unlock), ``ready3`` (locked, then exits 3:
  the lock was lost), ``readykill`` (locked, then dies of SIGKILL), ``exit255`` (fails to load), ``exit0`` (exits 0
  without ever locking), ``hang`` (never locks), ``ready-wait`` (locked, then waits for a file to exist and exits 0).
- swaylock: ``ready0`` (writes to --ready-fd, exits 0), ``fail2`` (exits 2 before locking), ``readykill``, ``exit0`` (exits 0
  without locking), ``hang`` (never locks, ignores SIGTERM).
- loginctl: ``show-user UID -p Display --value`` prints the contents of ``display`` (the user's graphical session), or an empty
  line without it, as logind does for a user with no Display; ``show-session`` of that session prints the contents of
  ``lockedhint`` (yes or no), as logind's LockedHint, and fails without it; of a session listed in ``ended``, fails, as logind
  does for an ended session; of any other session, prints ``no``, as logind does for a live ssh session. Every stage's
  environment has ``XDG_SESSION_ID=607``, not the graphical session: flow-lock must not go by it.
"""
import os
from pathlib import Path
import re
import resource
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import flow_lock  # noqa: E402

QUICKSHELL = r"""#!/bin/sh
dir=$(dirname "$0")
step=$(head -n 1 "$dir/quickshell.plan"); sed -i.bak 1d "$dir/quickshell.plan"
printf '%s|%s|%s|%s|%s|%s|%s|%s\n' "$*" "$FLOW_LOCK_READY" "$QS_DISABLE_CRASH_HANDLER" "$FLOW_LOCK_APPEARANCE" \
    "$FLOW_LOCK_REDUCE_MOTION" "$FLOW_LOCK_TEST_PAM_SERVICE" "$(ulimit -c)" "${FLOW_LOCK_ACCENT-unset}" >> "$dir/quickshell.calls"
case $step in
    ready0) echo $$ > "$FLOW_LOCK_READY"; exit 0 ;;
    ready3) echo $$ > "$FLOW_LOCK_READY"; exit 3 ;;
    readykill) echo $$ > "$FLOW_LOCK_READY"; kill -9 $$ ;;
    ready-wait) echo $$ > "$FLOW_LOCK_READY"; while [ ! -e "$dir/go" ] && [ -d "$dir" ]; do sleep 0.02; done; exit 0 ;;
    exit255) exit 255 ;;
    exit0) exit 0 ;;
    hang) echo $$ > "$dir/hang.pid"; trap '' TERM; exec sleep 60 ;;
    *) echo "no plan" >&2; exit 99 ;;
esac
"""

LOGINCTL = r"""#!/bin/sh
dir=$(dirname "$0")
echo "$*" >> "$dir/loginctl.calls"
case $1 in
    show-user) [ -f "$dir/display" ] && exec cat "$dir/display"; echo; exit 0 ;;
    show-session)
        if [ -f "$dir/display" ] && [ "$2" = "$(cat "$dir/display")" ]; then
            [ -f "$dir/lockedhint" ] && exec cat "$dir/lockedhint"
            exit 1
        fi
        [ -f "$dir/ended" ] && grep -qx "$2" "$dir/ended" && exit 1
        echo no ;;
    *) exit 1 ;;
esac
"""

SSH_SESSION = "607"  # XDG_SESSION_ID in every stage: live and unlocked (an ssh session's) unless the stage ends it

BUSCTL = r"""#!/bin/sh
dir=$(dirname "$0")
echo "$*" >> "$dir/busctl.calls"
"""

SWAYLOCK = r"""#!/bin/sh
dir=$(dirname "$0")
echo "$*" >> "$dir/swaylock.calls"
step=$(head -n 1 "$dir/swaylock.plan"); sed -i.bak 1d "$dir/swaylock.plan"
fd=
while [ $# -gt 0 ]; do [ "$1" = --ready-fd ] && fd=$2; shift; done
case $step in
    ready0) [ -n "$fd" ] && echo > "/dev/fd/$fd"; exit 0 ;;
    readykill) [ -n "$fd" ] && echo > "/dev/fd/$fd"; kill -9 $$ ;;
    fail2) exit 2 ;;
    exit0) exit 0 ;;
    hang) echo $$ > "$dir/swaylock-hang.pid"; trap '' TERM; exec sleep 60 ;;
    *) echo "no plan" >&2; exit 99 ;;
esac
"""


class Stage:
    """A temporary folder with the stand-ins, a runtime directory and a home."""

    def __init__(self, quickshell=(), swaylock=()):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        for name, body, plan in (("quickshell", QUICKSHELL, quickshell), ("swaylock", SWAYLOCK, swaylock),
                                 ("loginctl", LOGINCTL, ()), ("busctl", BUSCTL, ())):
            path = self.dir / name
            path.write_text(body)
            path.chmod(0o755)
            (self.dir / f"{name}.plan").write_text("".join(f"{step}\n" for step in plan))
        self.pam = self.dir / "pam.d"
        self.pam.mkdir()
        (self.pam / "flow-lock").write_text("auth required pam_unix.so\n")
        self.runtime = self.dir / "run"
        self.runtime.mkdir(mode=0o700)
        self.home = self.dir / "home"
        (self.home / ".config").mkdir(parents=True)
        self.themes = self.dir / "themes"
        self.themes.mkdir()
        self.env = {"HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.runtime), "PATH": f"{self.dir}:{os.environ['PATH']}",
                    "XDG_SESSION_ID": SSH_SESSION}
        self.programs = {"quickshell": str(self.dir / "quickshell"), "qml": "/store/lock.qml",
                         "swaylock": str(self.dir / "swaylock"), "themes": str(self.themes)}

    def argv(self, *user):
        return [arg for name, value in self.programs.items() for arg in (f"--{name}", value)] + ["--", *user]

    def end_ssh_session(self):
        """XDG_SESSION_ID names a session that has ended (as the shell's swipe controller had in the test guest)."""
        (self.dir / "ended").write_text(f"{SSH_SESSION}\n")

    def hint(self, value):
        """logind's LockedHint as the stand-in loginctl reports it, for session 7, the user's graphical session."""
        (self.dir / "display").write_text("7\n")
        (self.dir / "lockedhint").write_text(f"{value}\n")

    def script(self, *settings):
        """python -c for flow-lock as a process of its own, with the stage's PAM folder and these module settings."""
        return "; ".join(["import sys, flow_lock", f"flow_lock.PAM_DIR = {str(self.pam)!r}", *settings, "sys.exit(flow_lock.main())"])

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
        # The stand-in busctl moves nothing: no cgroup to wait for, unless a test gives one.
        patch.object(flow_lock, "own_cgroup", lambda: None).start()
        self.rlimit = patch.object(flow_lock.resource, "setrlimit").start()
        self.addCleanup(patch.stopall)

    def stage(self, **plans):
        stage = Stage(**plans)
        self.addCleanup(stage.close)
        patcher = patch.object(flow_lock, "PAM_DIR", str(stage.pam))
        patcher.start()
        self.addCleanup(patcher.stop)
        return stage

    def run_main(self, stage, *user):
        return flow_lock.main(stage.argv(*user), stage.env)

    def test_the_supervisor_moves_into_the_desktops_slice_before_it_locks(self):
        stage = self.stage(quickshell=["ready0"])
        self.assertEqual(self.run_main(stage), 0)
        pid = os.getpid()
        self.assertEqual(stage.calls("busctl"), [
            f"--user -- call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager "
            f"StartTransientUnit ssa(sv)a(sa(sv)) flow-lock-{pid}.scope fail 3 PIDs au 1 {pid} Slice s session.slice "
            f"CollectMode s inactive-or-failed 0"])
        self.assertEqual(len(stage.calls("quickshell")), 1)

    def test_the_lock_starts_only_once_the_supervisor_is_in_its_scope(self):
        """The user manager moves the PID after it answers: the supervisor waits for the move, so the lock it starts is
        in the scope too."""
        stage = self.stage(quickshell=["ready0"])
        scope = f"/user.slice/user-1/user@1.service/session.slice/flow-lock-{os.getpid()}.scope"
        reads = iter(["/user.slice/user-1/session-2.scope"] * 3 + [scope] * 100)
        seen = []
        real = flow_lock.Supervisor.run
        with patch.object(flow_lock, "own_cgroup", lambda: next(reads)), \
                patch.object(flow_lock.Supervisor, "run", lambda self: seen.append(next(reads)) or real(self)):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(seen, [scope])

    def test_a_move_that_never_comes_does_not_stop_the_lock(self):
        stage = self.stage(quickshell=["ready0"])
        with patch.object(flow_lock, "own_cgroup", lambda: "/user.slice/user-1/session-2.scope"), \
                patch.object(flow_lock, "SLICE_TIMEOUT", 0.2):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 1)

    def test_a_user_manager_that_does_not_answer_does_not_stop_the_lock(self):
        stage = self.stage(quickshell=["ready0"])
        (stage.dir / "busctl").write_text("#!/bin/sh\nexec sleep 30\n")
        with patch.object(flow_lock, "SLICE_TIMEOUT", 0.2):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 1)

    def test_an_unlock_ends_the_supervisor_with_success(self):
        stage = self.stage(quickshell=["ready0"])
        self.assertEqual(self.run_main(stage), 0)
        [call] = stage.calls("quickshell")
        argv, ready, no_crash_handler, look, motion, _, _, _ = call.split("|")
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
        start = time.monotonic()
        with patch.object(flow_lock, "READY_TIMEOUT", 0.3):
            self.assertEqual(self.run_main(stage), 0)
        self.assertLess(time.monotonic() - start, 10)  # the hang ignores SIGTERM and would sleep 60 s
        pid = int((stage.dir / "hang.pid").read_text())
        self.assertFalse(Path(f"/proc/{pid}").exists() if Path("/proc").exists() else _alive(pid))
        self.assertEqual(len(stage.calls("swaylock")), 1)

    def test_an_exit_zero_that_leaves_the_session_locked_is_no_unlock(self):
        stage = self.stage(quickshell=["ready0", "ready0"])
        stage.hint("yes")
        original = flow_lock.session_locked
        def unlocked_later(env):
            # The second lock's exit 0 is a real unlock: logind turns to "no".
            if len(stage.calls("quickshell")) >= 2:
                stage.hint("no")
            return original(env)
        with patch.object(flow_lock, "UNLOCK_CONFIRM", 0.3), patch.object(flow_lock, "session_locked", side_effect=unlocked_later):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 2)
        self.assertIn("show-session 7 -p LockedHint --value", stage.calls("loginctl"))

    def test_an_unreadable_locked_hint_trusts_exit_zero(self):
        stage = self.stage(quickshell=["ready0"])
        (stage.dir / "display").write_text("7\n")  # and no lockedhint file: the stand-in loginctl fails
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 1)

    def test_no_graphical_session_trusts_exit_zero(self):
        stage = self.stage(quickshell=["ready0"])  # no display file: logind names no Display
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 1)
        self.assertFalse([call for call in stage.calls("loginctl") if call.startswith("show-session")])

    def test_the_locked_hint_is_the_graphical_sessions_whatever_XDG_SESSION_ID_says(self):
        # Search's Lock runs flow-lock from the shell, a user service, with the user manager's XDG_SESSION_ID: an ssh
        # session's. Niri sets LockedHint on its own session, the user's Display.
        stage = self.stage()
        stage.hint("yes")
        self.assertIs(flow_lock.session_locked(stage.env), True)
        self.assertEqual(stage.calls("loginctl"), [f"show-user {os.getuid()} -p Display --value",
                                                   "show-session 7 -p LockedHint --value"])

    def test_a_second_daemonize_with_an_ssh_sessions_id_returns_at_once_while_locked(self):
        # swayidle's before-sleep while Search's lock is up: logind's word, not a 15 s wait that ends in failure.
        stage = self.stage(quickshell=["ready-wait"])
        stage.hint("yes")
        first = subprocess.Popen([sys.executable, "-c", stage.script(), *stage.argv()],
                                 env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)))
        try:
            self.assertTrue(flow_lock.wait_for(lambda: (stage.runtime / "flow-lock.locked").exists(), 10))
            with patch.object(flow_lock, "DAEMON_TIMEOUT", 1.0):
                self.assertEqual(self.run_main(stage, "-f"), 0)
            self.assertEqual(len(stage.calls("quickshell")), 1)
        finally:
            stage.hint("no")
            (stage.dir / "go").touch()
            first.wait(10)

    def test_a_dead_lock_holding_the_graphical_session_is_never_given_up(self):
        # Nothing could lock, and this supervisor never locked, but the graphical session is locked (a dead lock holds it):
        # try again, never exit 1 and leave the screen locked with no lock to unlock it.
        for ended in (False, True):
            with self.subTest(ended_session=ended):
                stage = self.stage(quickshell=["exit255"], swaylock=["fail2"])
                stage.hint("yes")
                if ended:
                    stage.end_ssh_session()
                with patch.object(flow_lock, "SWAYLOCK_TRIES", 1):
                    self.assertIsNone(flow_lock.Supervisor(stage.programs, stage.env, str(stage.runtime)).attempt())

    def test_an_exit_zero_with_an_ended_sessions_id_is_no_unlock(self):
        # XDG_SESSION_ID names an ended session, whose hint can't be read: the graphical session's still says locked.
        stage = self.stage(quickshell=["ready0", "ready0"])
        stage.hint("yes")
        stage.end_ssh_session()
        original = flow_lock.session_locked
        def unlocked_later(env):
            if len(stage.calls("quickshell")) >= 2:
                stage.hint("no")
            return original(env)
        with patch.object(flow_lock, "UNLOCK_CONFIRM", 0.3), patch.object(flow_lock, "session_locked", side_effect=unlocked_later):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 2)

    def test_a_missing_pam_service_falls_back_to_swaylock_at_once(self):
        stage = self.stage(quickshell=["ready0"], swaylock=["ready0"])
        (stage.pam / "flow-lock").unlink()
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(stage.calls("quickshell"), [])
        self.assertEqual(len(stage.calls("swaylock")), 1)

    def test_the_test_pam_service_is_checked_by_the_locks_rule(self):
        stage = self.stage(quickshell=["ready0"], swaylock=["ready0"])
        stage.env["FLOW_LOCK_TEST_PAM_SERVICE"] = "flow-lock-test"
        self.assertEqual(self.run_main(stage), 0)  # no flow-lock-test in the stage's PAM folder
        self.assertEqual(stage.calls("quickshell"), [])
        stage.env["FLOW_LOCK_TEST_PAM_SERVICE"] = "login"  # not a test name: flow-lock, which is there
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 1)
        rule = re.search(r"/\^(flow-lock-test[^$]*)\$/", (Path(flow_lock.__file__).parent / "lock.qml").read_text()).group(1)
        self.assertEqual(rule, flow_lock.TEST_SERVICE.pattern)

    def test_swaylock_exiting_zero_before_it_locked_is_no_unlock(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["exit0", "ready0"])
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("swaylock")), 2)

    def test_swaylock_that_never_locks_is_stopped(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["hang", "ready0"])
        with patch.object(flow_lock, "READY_TIMEOUT", 0.3):
            start = time.monotonic()
            self.assertEqual(self.run_main(stage), 0)
        self.assertLess(time.monotonic() - start, 10)
        self.assertFalse(_alive(int((stage.dir / "swaylock-hang.pid").read_text())))
        self.assertEqual(len(stage.calls("swaylock")), 2)

    def test_swaylock_dying_locked_does_not_count_as_a_failed_start(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["readykill", "readykill", "readykill", "ready0"])
        with patch.object(flow_lock, "SWAYLOCK_TRIES", 1):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("swaylock")), 4)
        self.assertEqual(len(stage.calls("quickshell")), 1)  # no new round: swaylock never gave up

    def test_once_locked_it_never_gives_up(self):
        # Flow's lock dies locked three times, swaylock can't lock (all its tries): the session holds a dead lock, so the
        # supervisor starts over, and the next Flow lock unlocks.
        stage = self.stage(quickshell=["readykill", "readykill", "readykill", "ready0"], swaylock=["fail2", "fail2"])
        with patch.object(flow_lock, "SWAYLOCK_TRIES", 2), patch.object(flow_lock, "RETRY_PAUSE", 0.01):
            self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(len(stage.calls("quickshell")), 4)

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
        _, _, _, look, motion, _, _, accent = stage.calls("quickshell")[0].split("|")
        self.assertEqual((look, motion, accent), ("light", "1", ""))
        self.assertIn("swaylock-light.conf", stage.calls("swaylock")[0])

    def test_the_accent_reaches_both_locks(self):
        # ADR-0024: lock.qml's theme takes FLOW_LOCK_ACCENT; swaylock its accent's configuration when there is one.
        stage = self.stage(quickshell=["exit255"], swaylock=["ready0"])
        (stage.themes / "swaylock-light-fjord.conf").write_text("color=000000\n")
        (stage.home / ".config" / "floe-appearance.ini").write_text("[General]\nlightMode=true\naccent=fjord\n")
        self.assertEqual(self.run_main(stage), 0)
        self.assertEqual(stage.calls("quickshell")[0].split("|")[7], "fjord")
        self.assertIn(f"--config {stage.themes}/swaylock-light-fjord.conf ", stage.calls("swaylock")[0])

    def test_an_accent_that_is_not_an_id_is_the_default(self):
        for value in ("../../etc/passwd", "Fjord", "fjord x", "", "a" * 40):
            with self.subTest(value=value):
                stage = self.stage(quickshell=["exit255"], swaylock=["ready0"])
                (stage.home / ".config" / "floe-appearance.ini").write_text(f"[General]\naccent={value}\n")
                self.assertEqual(self.run_main(stage), 0)
                self.assertEqual(stage.calls("quickshell")[0].split("|")[7], "")
                self.assertIn(f"--config {stage.themes}/swaylock-dark.conf ", stage.calls("swaylock")[0])

    def test_without_a_runtime_folder_swaylock_still_takes_the_accent(self):
        stage = self.stage()
        (stage.themes / "swaylock-dark-lichen.conf").write_text("color=000000\n")
        (stage.home / ".config" / "floe-appearance.ini").write_text("[General]\naccent=lichen\n")
        stage.env.pop("XDG_RUNTIME_DIR")
        with patch.object(flow_lock.os, "execve", side_effect=SystemExit("exec")) as execve:
            with self.assertRaises(SystemExit):
                self.run_main(stage)
        self.assertIn(f"{stage.themes}/swaylock-dark-lichen.conf", execve.call_args[0][1])

    def test_an_accent_without_a_swaylock_file_uses_the_modes(self):
        self.assertEqual(flow_lock.swaylock_config("/t", False, "nonesuch"), "/t/swaylock-dark.conf")
        self.assertEqual(flow_lock.swaylock_config("/t", True, ""), "/t/swaylock-light.conf")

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
        first = subprocess.Popen([sys.executable, "-c", stage.script(), *stage.argv()],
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
        # The caller's soft core limit raised to the hard one first, so the lock's 0 comes from flow-lock.
        hard = resource.getrlimit(resource.RLIMIT_CORE)[1]
        code = subprocess.run([sys.executable, "-c", stage.script(), *stage.argv("-f")],
                              env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)), timeout=20,
                              preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (hard, hard))).returncode
        self.assertEqual(code, 0)
        self.assertTrue((stage.runtime / "flow-lock.locked").exists())
        # No core dumps for the lock (its core could hold a typed password).
        self.assertEqual(stage.calls("quickshell")[0].split("|")[6], "0")
        (stage.dir / "go").touch()
        self.assertTrue(flow_lock.wait_for(lambda: not (stage.runtime / "flow-lock.locked").exists(), 10))

    def test_a_second_daemonize_returns_1_when_the_first_never_locks(self):
        stage = self.stage(quickshell=["hang"])
        first = subprocess.Popen([sys.executable, "-c", stage.script("flow_lock.READY_TIMEOUT = 30"), *stage.argv()],
                                 env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)))
        try:
            self.assertTrue(flow_lock.wait_for(lambda: (stage.dir / "hang.pid").exists(), 10))
            with patch.object(flow_lock, "DAEMON_TIMEOUT", 0.5):
                self.assertEqual(self.run_main(stage, "-f"), 1)
        finally:
            first.kill()
            first.wait(10)
            os.kill(int((stage.dir / "hang.pid").read_text()), signal.SIGKILL)

    def test_a_second_flow_lock_takes_over_when_the_first_ends(self):
        stage = self.stage(quickshell=["hang", "ready0"])
        first = subprocess.Popen([sys.executable, "-c", stage.script("flow_lock.READY_TIMEOUT = 30"), *stage.argv()],
                                 env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)))
        try:
            self.assertTrue(flow_lock.wait_for(lambda: (stage.dir / "hang.pid").exists(), 10))
            threading.Timer(0.5, first.kill).start()  # the first supervisor goes away without locking
            self.assertEqual(self.run_main(stage), 0)
            self.assertEqual(len(stage.calls("quickshell")), 2)
        finally:
            first.wait(10)
            os.kill(int((stage.dir / "hang.pid").read_text()), signal.SIGKILL)

    def test_hangup_and_interrupt_reach_neither_the_supervisor_nor_its_lock_and_terminate_spares_the_lock(self):
        stage = self.stage(quickshell=["ready-wait"])
        first = subprocess.Popen([sys.executable, "-c", stage.script(), *stage.argv()],
                                 env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)), start_new_session=True,
                                 preexec_fn=_default_signals)
        try:
            self.assertTrue(flow_lock.wait_for(lambda: (stage.runtime / "flow-lock.locked").exists(), 10))
            lock = int(next(stage.runtime.glob("flow-lock.ready.*")).read_text())
            for sig in (signal.SIGHUP, signal.SIGINT):
                os.killpg(first.pid, sig)  # the supervisor's process group, as a terminal sends them
                os.kill(lock, sig)
            time.sleep(0.5)
            self.assertIsNone(first.poll())
            self.assertTrue(_alive(lock))
            # SIGTERM to the supervisor's whole process group ends the supervisor, not its lock (a session of its own).
            os.killpg(first.pid, signal.SIGTERM)
            self.assertEqual(first.wait(10), -signal.SIGTERM)
            time.sleep(0.2)
            self.assertTrue(_alive(lock))
        finally:
            (stage.dir / "go").touch()
            first.wait(10)

    def test_daemonize_fails_when_nothing_could_lock(self):
        stage = self.stage(quickshell=["exit255"], swaylock=["fail2"] * 3)
        script = stage.script("flow_lock.SWAYLOCK_TRIES = 3", "flow_lock.SWAYLOCK_PAUSE = 0.01")
        code = subprocess.run([sys.executable, "-c", script, *stage.argv("-f")],
                              env=dict(stage.env, PYTHONPATH=str(Path(flow_lock.__file__).parent)), timeout=20).returncode
        self.assertEqual(code, 1)

    def test_the_wrapper_must_name_every_program(self):
        with self.assertRaises(SystemExit):
            flow_lock.parse(["--quickshell", "q", "--"])
        with self.assertRaises(SystemExit):
            flow_lock.parse(["-f"])


_SET_SIGNAL = signal.signal  # the real one: SupervisorTest patches signal.signal (flow_lock.signal is the same module)


def _default_signals():
    """SIGHUP and SIGINT at their defaults in the child, whatever the test runner inherited (a background job ignores SIGINT,
    and so would flow-lock without ignoring it itself)."""
    _SET_SIGNAL(signal.SIGHUP, signal.SIG_DFL)
    _SET_SIGNAL(signal.SIGINT, signal.SIG_DFL)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class ShippedConfigTest(unittest.TestCase):
    """The test-only variables (FLOW_LOCK_TEST_*: the lock's PAM services, the PIN's store socket and old state folder) are read by the lock, the
    supervisor and Settings, and set by the guest smokes, never by what Flow installs."""

    def test_no_shipped_file_sets_a_test_variable(self):
        root = Path(__file__).parents[1]
        readers = {"lock.qml": ['Quickshell.env("FLOW_LOCK_TEST_PAM_SERVICE")', 'Quickshell.env("FLOW_LOCK_TEST_PIN_SERVICE")',
                                'Quickshell.env("FLOW_LOCK_TEST_PIN_STATE")',
                                'Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET")'],
                   "shell.qml": ['Quickshell.env("FLOW_LOCK_TEST_PAM_SERVICE")', 'Quickshell.env("FLOW_LOCK_TEST_PIN_SERVICE")',
                                 'Quickshell.env("FLOW_LOCK_TEST_PIN_STATE")',
                                'Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET")'],
                   "flow_lock.py": ['env.get("FLOW_LOCK_TEST_PAM_SERVICE"']}
        skip = {"tests", "docs", ".git", ".claude", "__pycache__"}
        for path in sorted(root.rglob("*")):
            if not path.is_file() or skip & set(path.relative_to(root).parts):
                continue
            text = path.read_text(errors="replace")
            if path.name in readers and path.parent.name == "session":
                for read in readers[path.name]:
                    self.assertIn(read, text, path)
                # Read only: never assigned, exported or put in an environment.
                self.assertNotRegex(text, r"FLOW_LOCK_TEST_\w+\s*[=:]|[\[(,]\s*FLOW_LOCK_TEST_\w+\s*=", path)
                # And no other test variable than those read above.
                self.assertEqual(set(re.findall(r"FLOW_LOCK_TEST_\w+", text)),
                                 set(re.findall(r"FLOW_LOCK_TEST_\w+", " ".join(readers[path.name]))), path)
            else:
                # (The module check's grep for the bare prefix in the built wrapper names no variable.)
                self.assertNotRegex(text, r"FLOW_LOCK_TEST_\w", path)

if __name__ == "__main__":
    unittest.main()
