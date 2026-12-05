"""flow-lock-pin (session/lock_pin.py; docs/engineering/ADR-0017-lock-pin.md): the PIN's hash, its file, the count of wrong PINs
and the check pam_exec runs. Every PIN here is a test value."""

import base64
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "session"))
import lock_pin  # noqa: E402

SESSION = Path(__file__).parents[1] / "session"


def cli(state, *args, stdin=b"", env=None):
    return subprocess.run([sys.executable, "-S", "-P", "-m", "lock_pin", "--state", str(state), *args], input=stdin,
                          capture_output=True, cwd=SESSION, env={**os.environ, **(env or {}), "PYTHONPATH": str(SESSION)},
                          timeout=60)


class PinTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "state" / "flow"
        self.uid = os.getuid()

    def tearDown(self):
        self.tmp.cleanup()

    def count(self):
        return lock_pin.failures_now(self.state)

    def test_a_set_pin_is_accepted_and_others_are_not(self):
        self.assertTrue(lock_pin.set_pin(self.state, "4826"))
        self.assertTrue(lock_pin.check(self.state, self.uid, "4826"))
        self.assertFalse(lock_pin.check(self.state, self.uid, "4827"))
        self.assertFalse(lock_pin.check(self.state, self.uid, "48260"))

    def test_only_4_to_12_digits_can_be_set(self):
        for bad in ("", "123", "1234567890123", "12a4", " 1234", "1234 ", "١٢٣٤", "12\n34"):
            self.assertFalse(lock_pin.set_pin(self.state, bad), repr(bad))
            self.assertFalse((self.state / lock_pin.PIN_FILE).exists(), repr(bad))
        for good in ("0000", "123456789012"):
            self.assertTrue(lock_pin.set_pin(self.state, good), good)

    def test_the_hash_file_is_private_and_holds_no_pin(self):
        lock_pin.set_pin(self.state, "735915")
        path = self.state / lock_pin.PIN_FILE
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        text = path.read_text()
        self.assertNotIn("735915", text)
        kind, log_n, r, p, salt, key = text.strip().split(":")
        self.assertEqual((kind, log_n, r, p), ("scrypt", "15", "8", "1"))
        # A fresh salt each time: the same PIN never hashes the same.
        lock_pin.set_pin(self.state, "735915")
        self.assertNotEqual(path.read_text(), text)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), [lock_pin.PIN_FILE, lock_pin.FAILURES_FILE])

    def test_after_the_limit_even_the_right_pin_is_refused_until_a_password_unlock(self):
        lock_pin.set_pin(self.state, "2580")
        for n in range(1, lock_pin.LIMIT + 1):
            self.assertFalse(lock_pin.check(self.state, self.uid, "1111"))
            self.assertEqual(self.count(), n)
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        self.assertFalse(lock_pin.check(self.state, self.uid, "1111"))
        self.assertEqual(self.count(), lock_pin.LIMIT)
        self.assertTrue(lock_pin.status(self.state, self.uid)["locked_out"])
        lock_pin.reset(self.state)
        self.assertTrue(lock_pin.check(self.state, self.uid, "2580"))

    def test_the_right_pin_forgets_the_wrong_ones(self):
        lock_pin.set_pin(self.state, "2580")
        for _ in range(lock_pin.LIMIT - 1):
            lock_pin.check(self.state, self.uid, "1111")
        self.assertTrue(lock_pin.check(self.state, self.uid, "2580"))
        self.assertEqual(self.count(), 0)

    def test_a_new_pin_starts_with_no_wrong_tries(self):
        lock_pin.set_pin(self.state, "2580")
        for _ in range(lock_pin.LIMIT):
            lock_pin.check(self.state, self.uid, "1111")
        lock_pin.set_pin(self.state, "8520")
        self.assertTrue(lock_pin.check(self.state, self.uid, "8520"))

    def test_a_try_that_is_not_digits_counts_and_no_pin_counts_nothing(self):
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        self.assertEqual(self.count(), 0)
        lock_pin.set_pin(self.state, "2580")
        self.assertFalse(lock_pin.check(self.state, self.uid, "password"))
        self.assertEqual(self.count(), 1)

    def test_clear_removes_the_pin_and_its_count(self):
        lock_pin.set_pin(self.state, "2580")
        lock_pin.check(self.state, self.uid, "1111")
        lock_pin.clear(self.state)
        self.assertEqual(list(self.state.iterdir()), [])
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        self.assertEqual(lock_pin.status(self.state, self.uid)["set"], False)

    def test_a_try_is_counted_before_it_is_checked(self):
        lock_pin.set_pin(self.state, "2580")
        with mock.patch.object(lock_pin, "matches", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                lock_pin.check(self.state, self.uid, "2580")
        self.assertEqual(self.count(), 1)

    def test_a_try_waits_for_the_count_of_another(self):
        """The count's file is locked while a try is counted: a check started while another holds it waits."""
        import fcntl
        import time
        lock_pin.set_pin(self.state, "2580")
        fd = os.open(self.state / lock_pin.FAILURES_FILE, os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX)
        process = subprocess.Popen([sys.executable, "-S", "-P", "-m", "lock_pin", "--state", str(self.state), "check"],
                                   stdin=subprocess.PIPE, cwd=SESSION, env={**os.environ, "PYTHONPATH": str(SESSION)})
        process.stdin.write(b"1111\0")
        process.stdin.close()
        time.sleep(1.5)
        self.assertIsNone(process.poll(), "the check did not wait for the count's lock")
        self.assertEqual(self.count(), 0)
        os.close(fd)
        self.assertEqual(process.wait(timeout=30), 1)
        self.assertEqual(self.count(), 1)

    def test_a_count_being_written_is_never_empty(self):
        """The count's file holds the new count before its end is cut: a write cut short never leaves it empty (read as 0)."""
        lock_pin.set_pin(self.state, "2580")
        with lock_pin.Failures(self.state) as failures:
            failures.set(4)
            with mock.patch.object(lock_pin.os, "ftruncate", side_effect=OSError("killed here")):
                with self.assertRaises(OSError):
                    failures.set(3)
        self.assertEqual(lock_pin.failures_now(self.state), 3)
        with lock_pin.Failures(self.state) as failures:
            failures.set(10)
            failures.set(4)
        self.assertEqual((self.state / lock_pin.FAILURES_FILE).read_text(), "4\n")

    def test_a_count_that_cannot_be_read_refuses(self):
        lock_pin.set_pin(self.state, "2580")
        (self.state / lock_pin.FAILURES_FILE).write_text("garbage\n")
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        self.assertTrue(lock_pin.status(self.state, self.uid)["locked_out"])

    def test_a_pin_file_others_may_write_or_a_link_is_refused(self):
        lock_pin.set_pin(self.state, "2580")
        path = self.state / lock_pin.PIN_FILE
        path.chmod(0o620)
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        self.assertFalse(lock_pin.status(self.state, self.uid)["set"])
        path.chmod(0o600)
        target = Path(self.tmp.name) / "elsewhere"
        path.rename(target)
        path.symlink_to(target)
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        # Another user's file (as this test can only pretend: the uid it is checked against).
        path.unlink()
        target.rename(path)
        self.assertFalse(lock_pin.check(self.state, self.uid + 1, "2580"))
        # Not a regular file: a FIFO (refused at once, not waited on) or a folder.
        path.rename(target)
        os.mkfifo(path, 0o600)
        done = subprocess.run([sys.executable, "-S", "-P", "-m", "lock_pin", "--state", str(self.state), "status"],
                              env=dict(os.environ, PYTHONPATH=str(SESSION)), capture_output=True, text=True, timeout=10)
        self.assertFalse(json.loads(done.stdout)["set"])
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))
        path.unlink()
        path.mkdir(mode=0o700)
        self.assertFalse(lock_pin.check(self.state, self.uid, "2580"))

    def test_a_stored_hash_out_of_bounds_or_malformed_never_matches(self):
        good = lock_pin.encode("2580")
        self.assertTrue(lock_pin.matches("2580", good))
        kind, log_n, r, p, salt, key = good.strip().split(":")
        for bad in (f"bcrypt:{log_n}:{r}:{p}:{salt}:{key}", f"scrypt:{log_n}:{r}:{p}:{salt}:!!", f"scrypt:{log_n}:{r}:{p}:{salt}",
                    "", "scrypt:x:8:1:a:b"):
            self.assertFalse(lock_pin.matches("2580", bad), bad)
        # The bounds themselves: derive answers the stored key whatever it is asked, so only a bound can refuse (and an
        # out-of-bounds cost is never derived at all, so it can't take the time or memory it names).
        b64 = lambda data: base64.b64encode(data).decode()
        stored = base64.b64decode(key)
        with mock.patch.object(lock_pin, "derive", return_value=stored) as derive:
            self.assertTrue(lock_pin.matches("2580", good))
            derive.reset_mock()
            for bad in (f"scrypt:21:{r}:{p}:{salt}:{key}", f"scrypt:13:{r}:{p}:{salt}:{key}", f"scrypt:{log_n}:7:{p}:{salt}:{key}",
                        f"scrypt:{log_n}:17:{p}:{salt}:{key}", f"scrypt:{log_n}:{r}:5:{salt}:{key}",
                        f"scrypt:{log_n}:{r}:1000000:{salt}:{key}", f"scrypt:{log_n}:{r}:{p}:{b64(b'abc')}:{key}",
                        f"scrypt:{log_n}:{r}:{p}:{salt}:{b64(stored[:16])}"):
                self.assertFalse(lock_pin.matches("2580", bad), bad)
            derive.assert_not_called()

    def test_status_says_what_the_lock_and_settings_need(self):
        with tempfile.TemporaryDirectory() as folder:
            pam = os.path.join(folder, "pam.d")
            os.mkdir(pam)
            Path(pam, "flow-lock-pin").write_text("")
            Path(folder, "flow-lock-pin").write_text("")  # what "../flow-lock-pin" would reach
            with mock.patch.object(lock_pin, "PAM_DIR", pam):
                self.assertEqual(lock_pin.status(self.state, self.uid, "flow-lock-pin"),
                                 {"set": False, "failures": 0, "limit": lock_pin.LIMIT, "locked_out": False, "service": True})
                self.assertFalse(lock_pin.status(self.state, self.uid, "no-such")["service"])
                self.assertFalse(lock_pin.status(self.state, self.uid, "../flow-lock-pin")["service"])
        lock_pin.set_pin(self.state, "2580")
        lock_pin.check(self.state, self.uid, "1111")
        found = json.loads(cli(self.state, "status").stdout)
        self.assertEqual((found["set"], found["failures"], found["locked_out"]), (True, 1, False))


class CommandTest(unittest.TestCase):
    """The command as Settings, the lock and pam_exec run it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "flow"

    def tearDown(self):
        self.tmp.cleanup()

    def test_set_reads_one_line_and_refuses_a_bad_pin(self):
        self.assertEqual(cli(self.state, "set", stdin=b"13579\n").returncode, 0)
        self.assertEqual(cli(self.state, "set", stdin=b"12\n").returncode, 2)
        self.assertTrue(lock_pin.matches("13579", (self.state / lock_pin.PIN_FILE).read_text()))

    def test_check_takes_the_pin_as_pam_exec_writes_it_and_answers_by_exit_status(self):
        cli(self.state, "set", stdin=b"13579\n")
        user = pwd.getpwuid(os.getuid()).pw_name
        env = {"PAM_USER": user, "PAM_TYPE": "auth", "PAM_SERVICE": "flow-lock-pin"}
        self.assertEqual(cli(self.state, "check", stdin=b"13578\0", env=env).returncode, 1)
        self.assertEqual(cli(self.state, "check", stdin=b"13579\0", env=env).returncode, 0)
        self.assertEqual(lock_pin.failures_now(self.state), 0)

    def test_check_opens_nothing_for_another_user_or_outside_auth(self):
        cli(self.state, "set", stdin=b"13579\n")
        other = next(p.pw_name for p in pwd.getpwall() if p.pw_uid != os.getuid())
        self.assertEqual(cli(self.state, "check", stdin=b"13579\0", env={"PAM_USER": other, "PAM_TYPE": "auth"}).returncode, 1)
        self.assertEqual(cli(self.state, "check", stdin=b"13579\0", env={"PAM_USER": "no-such-user-here", "PAM_TYPE": "auth"}).returncode, 1)
        user = pwd.getpwuid(os.getuid()).pw_name
        self.assertEqual(cli(self.state, "check", stdin=b"13579\0", env={"PAM_USER": user, "PAM_TYPE": "account"}).returncode, 1)

    def test_check_run_by_another_uid_than_the_pam_users_refuses(self):
        """Only the user's own process checks their PIN: a root process (a service other than the lock's, say) given PAM_USER
        gets a refusal, even with the right PIN and a file its user owns."""
        import io
        cli(self.state, "set", stdin=b"13579\n")
        me = pwd.getpwuid(os.getuid())
        stdin = mock.Mock(buffer=io.BytesIO(b"13579\0"))
        with mock.patch.dict(os.environ, {"PAM_USER": me.pw_name, "PAM_TYPE": "auth"}), mock.patch("sys.stdin", stdin):
            with mock.patch.object(lock_pin.os, "getuid", return_value=me.pw_uid + 1):
                self.assertEqual(lock_pin.pam_check(self.state), 1)
            stdin.buffer.seek(0)
            self.assertEqual(lock_pin.pam_check(self.state), 0)

    def test_reset_and_clear(self):
        cli(self.state, "set", stdin=b"13579\n")
        for _ in range(lock_pin.LIMIT):
            cli(self.state, "check", stdin=b"11111\0")
        self.assertTrue(json.loads(cli(self.state, "status").stdout)["locked_out"])
        cli(self.state, "reset")
        self.assertFalse(json.loads(cli(self.state, "status").stdout)["locked_out"])
        cli(self.state, "clear")
        self.assertFalse(json.loads(cli(self.state, "status").stdout)["set"])

    def test_without_state_it_is_the_users_own_folder_from_the_password_database(self):
        self.assertEqual(lock_pin.default_state(), Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local/state/flow")
        with mock.patch.dict(os.environ, {"HOME": "/nowhere", "XDG_STATE_HOME": "/nowhere"}):
            self.assertEqual(lock_pin.default_state(), Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local/state/flow")


if __name__ == "__main__":
    unittest.main()
