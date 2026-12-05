"""The lock screen's PIN: the root-owned store (session/lock_pin_store.py; docs/engineering/ADR-0018-lock-pin-root-store.md) and
flow-lock-pin, its user side (session/lock_pin.py; ADR-0017). Every PIN and password here is a test value; the store runs in this
process as this user, on a socket in a temporary folder, with its password check replaced."""

import base64
import fcntl
import io
import json
import os
from pathlib import Path
import pwd
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

SESSION = Path(__file__).parents[1] / "session"
sys.path.insert(0, str(SESSION))
import lock_pin  # noqa: E402
import lock_pin_store as store_module  # noqa: E402

PASSWORD = "correct horse 7"


def short_folder():
    # A Unix socket's path has 104 bytes at most on macOS, less than its temporary folder leaves.
    return tempfile.TemporaryDirectory(prefix="pin-", dir="/tmp" if os.path.isdir("/tmp") else None)


class StoreTest(unittest.TestCase):
    """The store's rules, called directly."""

    def setUp(self):
        self.tmp = short_folder()
        self.store = Path(self.tmp.name) / "store"
        self.store.mkdir(mode=0o700)
        self.uid = os.getuid()
        self.user = pwd.getpwuid(self.uid).pw_name
        self.asked = []
        delay = mock.patch.object(store_module, "PASSWORD_DELAY", 0.2)
        delay.start()
        self.addCleanup(delay.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def authenticate(self, user, password):
        self.asked.append((user, password))
        return user == self.user and password == PASSWORD

    def ask(self, **request):
        return store_module.handle(request, self.uid, self.store, self.authenticate)

    def count(self):
        return store_module.failures_now(self.store, self.uid)

    def set(self, pin):
        self.assertEqual(self.ask(op="set", password=PASSWORD, pin=pin), {"ok": True})

    def check(self, pin):
        return self.ask(op="check", pin=pin)["ok"]

    # ---- the password guards every change ----
    def test_set_needs_the_account_password(self):
        for wrong in (None, "", "wrong", PASSWORD + "x", 12, ["x"], PASSWORD + "\0"):
            self.assertEqual(self.ask(op="set", password=wrong, pin="4826"), {"ok": False, "error": "password"}, repr(wrong))
        self.assertFalse(store_module.hash_path(self.store, self.uid).exists())
        self.assertFalse(self.ask(op="status")["set"])
        self.set("4826")
        self.assertIn((self.user, PASSWORD), self.asked)
        self.assertTrue(self.check("4826"))

    def test_a_password_that_cannot_be_a_password_never_reaches_pam(self):
        for wrong in (None, "", 12, ["x"], PASSWORD + "\0"):
            self.ask(op="set", password=wrong, pin="4826")
        self.assertEqual(self.asked, [])

    def test_a_new_pin_over_an_old_one_needs_the_password_too(self):
        self.set("4826")
        self.assertEqual(self.ask(op="set", password="wrong", pin="1111"), {"ok": False, "error": "password"})
        self.assertTrue(self.check("4826"))
        self.assertFalse(self.check("1111"))

    def test_clear_needs_the_password(self):
        self.set("4826")
        self.assertEqual(self.ask(op="clear", password="wrong"), {"ok": False, "error": "password"})
        self.assertEqual(self.ask(op="clear"), {"ok": False, "error": "password"})
        self.assertTrue(self.ask(op="status")["set"])
        self.assertEqual(self.ask(op="clear", password=PASSWORD), {"ok": True})
        self.assertFalse(self.ask(op="status")["set"])
        self.assertEqual(list(self.store.iterdir()), [self.store / f"{self.uid}.password"])

    def test_reset_needs_the_password_while_there_are_wrong_tries_to_forget(self):
        self.set("4826")
        self.asked.clear()
        self.assertEqual(self.ask(op="reset"), {"ok": True})  # nothing to forget: no change, no password needed
        self.assertEqual(self.asked, [])
        for _ in range(store_module.LIMIT):
            self.check("1111")
        self.assertEqual(self.ask(op="reset", password="wrong"), {"ok": False, "error": "password"})
        self.assertEqual(self.ask(op="reset"), {"ok": False, "error": "password"})
        self.assertEqual(self.count(), store_module.LIMIT)
        self.assertEqual(self.ask(op="reset", password=PASSWORD), {"ok": True})
        self.assertEqual(self.count(), 0)
        self.assertTrue(self.check("4826"))

    def test_a_bad_pin_is_refused_before_the_password_is_checked(self):
        for bad in ("", "123", "1234567890123", "12a4", " 1234", "1234 ", "١٢٣٤", "12\n34", None, 1234):
            self.assertEqual(self.ask(op="set", password=PASSWORD, pin=bad), {"ok": False, "error": "pin"}, repr(bad))
        self.assertEqual(self.asked, [])
        self.assertFalse(store_module.hash_path(self.store, self.uid).exists())
        for good in ("0000", "123456789012"):
            self.set(good)

    def test_unknown_requests_are_refused(self):
        for request in ({"op": "nope"}, {}, ["status"], "status", None):
            answer = store_module.handle(request, self.uid, self.store, self.authenticate)
            self.assertEqual(answer, {"ok": False, "error": "request"}, repr(request))

    # ---- the password's pace ----
    def test_a_refused_password_takes_the_delay(self):
        started = time.monotonic()
        self.ask(op="set", password="wrong", pin="4826")
        self.assertGreaterEqual(time.monotonic() - started, 0.2)
        started = time.monotonic()
        self.set("4826")
        self.assertLess(time.monotonic() - started, 0.2, "a right password waited for the delay")

    def test_password_checks_of_one_user_run_one_at_a_time(self):
        """A check waits while another of the same user's holds its turn, so more connections never guess faster."""
        fd = os.open(self.store / f"{self.uid}.password", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        answers = []
        thread = threading.Thread(target=lambda: answers.append(self.ask(op="set", password=PASSWORD, pin="4826")))
        thread.start()
        time.sleep(0.6)
        self.assertEqual(self.asked, [], "a password was checked while another check held the turn")
        os.close(fd)
        thread.join(10)
        self.assertEqual(answers, [{"ok": True}])

    def test_more_connections_never_guess_faster(self):
        """Four wrong passwords at once, with a PAM that answers at once: one at a time, each taking the delay inside the turn,
        so four take four delays (ADR-0018, the password at the lock's pace)."""
        threads = [threading.Thread(target=lambda: self.ask(op="set", password="wrong", pin="4826")) for _ in range(4)]
        started = time.monotonic()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)
        self.assertGreaterEqual(time.monotonic() - started, 4 * 0.2 - 0.05)

    def test_a_pin_changed_while_a_check_waits_is_the_one_checked(self):
        """The hash is read under the count's lock: a check that waited while the PIN was removed never takes the old one."""
        self.set("2580")
        fd = os.open(self.store / f"{self.uid}.failures", os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX)
        answers = []
        thread = threading.Thread(target=lambda: answers.append(self.check("2580")))
        thread.start()
        time.sleep(0.5)
        store_module.hash_path(self.store, self.uid).unlink()  # as clear does, under the same lock
        os.close(fd)
        thread.join(10)
        self.assertEqual(answers, [False])

    # ---- the PIN's check (ADR-0017's rules, now root-side) ----
    def test_a_set_pin_is_accepted_and_others_are_not(self):
        self.set("4826")
        self.assertTrue(self.check("4826"))
        self.assertFalse(self.check("4827"))
        self.assertFalse(self.check("48260"))

    def test_the_hash_file_is_private_and_holds_no_pin(self):
        self.set("735915")
        path = store_module.hash_path(self.store, self.uid)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        text = path.read_text()
        self.assertNotIn("735915", text)
        kind, log_n, r, p, salt, key = text.strip().split(":")
        self.assertEqual((kind, log_n, r, p), ("scrypt", "15", "8", "1"))
        self.set("735915")
        self.assertNotEqual(path.read_text(), text)  # a fresh salt each time

    def test_after_the_limit_even_the_right_pin_is_refused_until_a_reset(self):
        self.set("2580")
        for n in range(1, store_module.LIMIT + 1):
            self.assertFalse(self.check("1111"))
            self.assertEqual(self.count(), n)
        self.assertFalse(self.check("2580"))
        self.assertFalse(self.check("1111"))
        self.assertEqual(self.count(), store_module.LIMIT)
        self.assertTrue(self.ask(op="status")["locked_out"])
        self.ask(op="reset", password=PASSWORD)
        self.assertTrue(self.check("2580"))

    def test_the_right_pin_forgets_the_wrong_ones(self):
        self.set("2580")
        for _ in range(store_module.LIMIT - 1):
            self.check("1111")
        self.assertTrue(self.check("2580"))
        self.assertEqual(self.count(), 0)

    def test_a_new_pin_starts_with_no_wrong_tries(self):
        self.set("2580")
        for _ in range(store_module.LIMIT):
            self.check("1111")
        self.set("8520")
        self.assertTrue(self.check("8520"))

    def test_a_try_that_is_not_digits_counts_and_no_pin_counts_nothing(self):
        self.assertFalse(self.check("2580"))
        self.assertEqual(self.count(), 0)
        self.set("2580")
        self.assertFalse(self.check("password"))
        self.assertEqual(self.count(), 1)

    def test_a_try_is_counted_before_it_is_checked(self):
        self.set("2580")
        with mock.patch.object(store_module, "matches", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.check("2580")
        self.assertEqual(self.count(), 1)

    def test_a_try_waits_for_the_count_of_another(self):
        self.set("2580")
        fd = os.open(self.store / f"{self.uid}.failures", os.O_RDWR)
        fcntl.flock(fd, fcntl.LOCK_EX)
        answers = []
        thread = threading.Thread(target=lambda: answers.append(self.check("1111")))
        thread.start()
        time.sleep(0.6)
        self.assertEqual((answers, self.count()), ([], 0), "the check did not wait for the count's lock")
        os.close(fd)
        thread.join(10)
        self.assertEqual((answers, self.count()), ([False], 1))

    def test_a_count_being_written_is_never_empty(self):
        self.set("2580")
        with store_module.Failures(self.store, self.uid) as failures:
            failures.set(4)
            with mock.patch.object(store_module.os, "ftruncate", side_effect=OSError("killed here")):
                with self.assertRaises(OSError):
                    failures.set(3)
        self.assertEqual(self.count(), 3)
        with store_module.Failures(self.store, self.uid) as failures:
            failures.set(10)
            failures.set(4)
        self.assertEqual((self.store / f"{self.uid}.failures").read_text(), "4\n")

    def test_a_count_that_cannot_be_read_refuses(self):
        self.set("2580")
        (self.store / f"{self.uid}.failures").write_text("garbage\n")
        self.assertFalse(self.check("2580"))
        self.assertTrue(self.ask(op="status")["locked_out"])

    def test_a_hash_file_others_may_write_a_link_or_not_a_file_is_refused(self):
        self.set("2580")
        path = store_module.hash_path(self.store, self.uid)
        path.chmod(0o620)
        self.assertFalse(self.check("2580"))
        self.assertFalse(self.ask(op="status")["set"])
        path.chmod(0o600)
        target = Path(self.tmp.name) / "elsewhere"
        path.rename(target)
        path.symlink_to(target)
        self.assertFalse(self.check("2580"))
        path.unlink()
        target.rename(path)
        with mock.patch.object(store_module.os, "geteuid", return_value=self.uid + 1):
            self.assertIsNone(store_module.read_owned(path))  # another user's file
        path.rename(target)
        os.mkfifo(path, 0o600)
        started = time.monotonic()
        self.assertFalse(self.check("2580"))
        self.assertLess(time.monotonic() - started, 5, "a FIFO held the check")
        path.unlink()
        path.mkdir(mode=0o700)
        self.assertFalse(self.check("2580"))

    def test_a_store_others_may_enter_or_a_link_is_not_trusted(self):
        self.set("2580")
        self.store.chmod(0o750)
        self.assertEqual(self.ask(op="status"), {"ok": False, "error": "store"})
        self.assertEqual(self.ask(op="check", pin="2580"), {"ok": False, "error": "store"})
        self.store.chmod(0o700)
        link = Path(self.tmp.name) / "link"
        link.symlink_to(self.store)
        self.assertEqual(store_module.handle({"op": "status"}, self.uid, link, self.authenticate), {"ok": False, "error": "store"})
        with mock.patch.object(store_module.os, "geteuid", return_value=self.uid + 1):
            self.assertFalse(store_module.store_ok(self.store))
        self.assertTrue(self.check("2580"))

    def test_each_user_has_their_own_pin(self):
        self.set("2580")
        other = self.uid + 1
        self.assertEqual(store_module.handle({"op": "check", "pin": "2580"}, other, self.store, self.authenticate), {"ok": False})
        self.assertFalse(store_module.handle({"op": "status"}, other, self.store, self.authenticate)["set"])

    def test_a_stored_hash_out_of_bounds_or_malformed_never_matches(self):
        good = store_module.encode("2580")
        self.assertTrue(store_module.matches("2580", good))
        kind, log_n, r, p, salt, key = good.strip().split(":")
        for bad in (f"bcrypt:{log_n}:{r}:{p}:{salt}:{key}", f"scrypt:{log_n}:{r}:{p}:{salt}:!!", f"scrypt:{log_n}:{r}:{p}:{salt}",
                    "", "scrypt:x:8:1:a:b"):
            self.assertFalse(store_module.matches("2580", bad), bad)
        b64 = lambda data: base64.b64encode(data).decode()
        stored = base64.b64decode(key)
        with mock.patch.object(store_module, "derive", return_value=stored) as derive:
            self.assertTrue(store_module.matches("2580", good))
            derive.reset_mock()
            for bad in (f"scrypt:21:{r}:{p}:{salt}:{key}", f"scrypt:13:{r}:{p}:{salt}:{key}", f"scrypt:{log_n}:7:{p}:{salt}:{key}",
                        f"scrypt:{log_n}:17:{p}:{salt}:{key}", f"scrypt:{log_n}:{r}:5:{salt}:{key}",
                        f"scrypt:{log_n}:{r}:1000000:{salt}:{key}", f"scrypt:{log_n}:{r}:{p}:{b64(b'abc')}:{key}",
                        f"scrypt:{log_n}:{r}:{p}:{salt}:{b64(stored[:16])}",
                        # Within each bound, but 128 * r * N over the memory scrypt is given (2 GiB, 320 MiB).
                        f"scrypt:20:16:{p}:{salt}:{key}", f"scrypt:18:10:{p}:{salt}:{key}"):
                self.assertFalse(store_module.matches("2580", bad), bad)
            derive.assert_not_called()

    def test_status_says_what_the_lock_and_settings_need(self):
        self.assertEqual(self.ask(op="status"), {"ok": True, "set": False, "failures": 0, "limit": store_module.LIMIT,
                                                 "locked_out": False})
        self.set("2580")
        self.check("1111")
        found = self.ask(op="status")
        self.assertEqual((found["set"], found["failures"], found["locked_out"]), (True, 1, False))

    def test_only_a_test_password_service_is_taken_and_only_with_libpam(self):
        def run(*args):
            return subprocess.run([sys.executable, "-S", "-P", "-m", "lock_pin_store", *args], cwd=SESSION, capture_output=True,
                                  env={**os.environ, "PYTHONPATH": str(SESSION)}, stdin=subprocess.DEVNULL, timeout=30).returncode
        self.assertEqual(run("--libpam", "/no/libpam.so", "--password-service", "login"), 2)
        self.assertEqual(run("--libpam", "/no/libpam.so", "--password-service", "flow-lock-pin"), 2)
        self.assertEqual(run("--store", str(self.store)), 2)
        self.assertEqual(run("--libpam", "/no/libpam.so", "extra"), 2)


class ConversationTest(unittest.TestCase):
    """PAM's conversation, as libpam calls it: an array of message pointers and a place for the answers' array."""

    def call(self, callback, styles):
        import ctypes
        messages = [store_module._Message(style, b"Password: ") for style in styles]
        pointers = (ctypes.POINTER(store_module._Message) * max(1, len(messages)))(*[ctypes.pointer(m) for m in messages])
        answers = ctypes.POINTER(store_module._Response)()
        result = callback(len(styles), pointers, ctypes.byref(answers), None)
        if result != store_module.PAM_SUCCESS:
            return result, None
        return result, [ctypes.string_at(answers[i].resp) if answers[i].resp else None for i in range(len(styles))]

    def test_the_first_prompt_gets_the_password_and_messages_get_nothing(self):
        info, off, on = 4, store_module.PAM_PROMPT_ECHO_OFF, store_module.PAM_PROMPT_ECHO_ON
        self.assertEqual(self.call(store_module.conversation(b"s3cret"), [info, off]), (0, [None, b"s3cret"]))
        self.assertEqual(self.call(store_module.conversation(b"s3cret"), [on]), (0, [b"s3cret"]))

    def test_a_second_prompt_ends_the_check(self):
        off = store_module.PAM_PROMPT_ECHO_OFF
        callback = store_module.conversation(b"s3cret")
        self.assertEqual(self.call(callback, [off])[0], 0)
        self.assertEqual(self.call(callback, [off]), (store_module.PAM_CONV_ERR, None))  # a new password, say
        self.assertEqual(self.call(store_module.conversation(b"s3cret"), [off, off]), (store_module.PAM_CONV_ERR, None))

    def test_no_messages_too_many_or_a_failure_inside_is_an_error_never_success(self):
        callback = store_module.conversation(b"s3cret")
        self.assertEqual(self.call(callback, []), (store_module.PAM_CONV_ERR, None))
        self.assertEqual(self.call(callback, [4] * 33), (store_module.PAM_CONV_ERR, None))
        broken = mock.Mock()
        broken.calloc.side_effect = RuntimeError("no memory")
        self.assertEqual(self.call(store_module.conversation(b"s3cret", broken), [store_module.PAM_PROMPT_ECHO_OFF]),
                         (store_module.PAM_CONV_ERR, None))


class ShippedTest(unittest.TestCase):
    def test_the_shipped_delay_is_no_shorter_than_the_locks(self):
        """pam_unix's own delay at the lock is 2 s (randomised by libpam): a refused password at the store takes no less."""
        self.assertGreaterEqual(store_module.PASSWORD_DELAY, 2.0)
        self.assertEqual((store_module.STORE, store_module.PASSWORD_SERVICE),
                         (Path("/var/lib/flow-lock-pin"), "flow-lock-pin-password"))


class SocketTest(unittest.TestCase):
    """One request per connection, as flow-lock-pin@ gets it."""

    def setUp(self):
        self.tmp = short_folder()
        self.store = Path(self.tmp.name) / "store"
        self.store.mkdir(mode=0o700)
        self.uid = os.getuid()

    def tearDown(self):
        self.tmp.cleanup()

    def exchange(self, payload, peer=None, close=True):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with ours, theirs:
            ours.sendall(payload)
            if close:
                ours.shutdown(socket.SHUT_WR)
            store_module.serve(theirs, self.store, lambda user, password: password == PASSWORD,
                               peer=peer or (lambda connection: self.uid))
            return json.loads(ours.recv(4096).decode())

    def test_the_caller_is_the_peer_never_a_field_of_the_request(self):
        self.assertTrue(self.exchange(json.dumps({"op": "set", "password": PASSWORD, "pin": "2580"}).encode() + b"\n")["ok"])
        other = self.uid + 1
        answer = self.exchange(json.dumps({"op": "status", "uid": self.uid}).encode() + b"\n", peer=lambda connection: other)
        self.assertFalse(answer["set"])
        self.assertTrue(self.exchange(b'{"op": "status", "uid": 12345}\n')["set"])

    def test_a_request_too_long_cut_short_or_not_json_is_refused(self):
        refused = {"ok": False, "error": "request"}
        self.assertEqual(self.exchange(b'{"op": "status"}'), refused)  # no end of line
        self.assertEqual(self.exchange(b"not json\n"), refused)
        self.assertEqual(self.exchange(b"\xff\xfe\n"), refused)
        long = json.dumps({"op": "status", "pad": "x" * store_module.MAX_REQUEST}).encode() + b"\n"
        self.assertEqual(self.exchange(long), refused)
        self.assertTrue(self.exchange(b'{"op": "status"}\n')["ok"])

    def test_a_request_that_never_comes_is_given_up(self):
        with mock.patch.object(store_module, "REQUEST_SECONDS", 0.5):
            started = time.monotonic()
            self.assertEqual(self.exchange(b'{"op": "sta', close=False), {"ok": False, "error": "request"})
            self.assertLess(time.monotonic() - started, 3)

    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED"), "SO_PEERCRED is Linux's")
    def test_the_peer_is_the_kernels_uid(self):
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        with ours, theirs:
            self.assertEqual(store_module.peer_uid(theirs), os.getuid())


class Store:
    """A store on a Unix socket, in this process, one connection at a time (as Accept=yes, but in a thread)."""

    def __init__(self, folder):
        self.folder = folder
        self.store = folder / "store"
        self.store.mkdir(mode=0o700)
        self.path = str(folder / "s")
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(self.path)
        self.server.listen(8)
        self.requests = []
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def authenticate(self, user, password):
        return user == pwd.getpwuid(os.getuid()).pw_name and password == PASSWORD

    def run(self):
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            with connection:
                try:
                    with mock.patch.object(store_module, "PASSWORD_DELAY", 0.1):
                        store_module.serve(connection, self.store, self.authenticate, peer=lambda c: os.getuid())
                except OSError:
                    pass

    def close(self):
        self.server.close()

    def failures(self):
        return store_module.failures_now(self.store, os.getuid())


class CommandTest(unittest.TestCase):
    """flow-lock-pin as Settings, the lock, a terminal and pam_exec run it."""

    def setUp(self):
        self.tmp = short_folder()
        self.folder = Path(self.tmp.name)
        self.server = Store(self.folder)
        self.state = self.folder / "home" / ".local/state/flow"
        self.state.mkdir(parents=True, mode=0o700)

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def cli(self, *args, stdin=b"", env=None, socket_path=None):
        return subprocess.run([sys.executable, "-S", "-P", "-m", "lock_pin", "--socket", socket_path or self.server.path,
                               "--state", str(self.state), *args], input=stdin, capture_output=True, cwd=SESSION,
                              env={**os.environ, **(env or {}), "PYTHONPATH": str(SESSION)}, timeout=60)

    def status(self):
        return json.loads(self.cli("status").stdout)

    def set_pin(self, pin="13579"):
        self.assertEqual(self.cli("set", stdin=f"{PASSWORD}\n{pin}\n".encode()).returncode, 0)

    def test_set_reads_the_password_then_the_pin_and_says_what_failed(self):
        self.assertEqual(self.cli("set", stdin=b"wrong\n13579\n").returncode, lock_pin.WRONG_PASSWORD)
        # ADR-0017's `echo 13579 | flow-lock-pin set`: the PIN alone is read as the password, and no PIN follows.
        self.assertEqual(self.cli("set", stdin=b"13579\n").returncode, lock_pin.BAD_PIN)
        self.assertEqual(self.cli("set", stdin=b"13579\n13579\n").returncode, lock_pin.WRONG_PASSWORD)
        self.assertEqual(self.cli("set", stdin=f"{PASSWORD}\n12\n".encode()).returncode, lock_pin.BAD_PIN)
        self.assertFalse(self.status()["set"])
        self.set_pin()
        self.assertTrue(self.status()["set"])
        self.assertEqual(self.cli("set", stdin=f"{PASSWORD}\n2468\n".encode(), socket_path=str(self.folder / "none")).returncode,
                         lock_pin.NO_ANSWER)

    def test_clear_and_reset_need_the_password(self):
        self.set_pin()
        for _ in range(lock_pin_store_limit()):
            self.cli("check", stdin=b"11111\0")
        self.assertTrue(self.status()["locked_out"])
        self.assertEqual(self.cli("reset", stdin=b"\n").returncode, lock_pin.WRONG_PASSWORD)
        self.assertEqual(self.cli("reset", stdin=b"wrong\n").returncode, lock_pin.WRONG_PASSWORD)
        self.assertTrue(self.status()["locked_out"])
        self.assertEqual(self.cli("reset", stdin=f"{PASSWORD}\n".encode()).returncode, 0)
        self.assertFalse(self.status()["locked_out"])
        self.assertEqual(self.cli("clear", stdin=b"wrong\n").returncode, lock_pin.WRONG_PASSWORD)
        self.assertTrue(self.status()["set"])
        self.assertEqual(self.cli("clear", stdin=f"{PASSWORD}\n".encode()).returncode, 0)
        self.assertFalse(self.status()["set"])

    def test_check_takes_the_pin_as_pam_exec_writes_it_and_answers_by_exit_status(self):
        self.set_pin()
        user = pwd.getpwuid(os.getuid()).pw_name
        env = {"PAM_USER": user, "PAM_TYPE": "auth", "PAM_SERVICE": "flow-lock-pin"}
        self.assertEqual(self.cli("check", stdin=b"13578\0", env=env).returncode, 1)
        self.assertEqual(self.server.failures(), 1)
        self.assertEqual(self.cli("check", stdin=b"13579\0", env=env).returncode, 0)
        self.assertEqual(self.server.failures(), 0)
        # No store to answer (a rollback, say): a refusal.
        self.assertEqual(self.cli("check", stdin=b"13579\0", env=env, socket_path=str(self.folder / "none")).returncode, 1)

    def test_check_opens_nothing_for_another_user_or_outside_auth(self):
        self.set_pin()
        other = next(p.pw_name for p in pwd.getpwall() if p.pw_uid != os.getuid())
        self.assertEqual(self.cli("check", stdin=b"13579\0", env={"PAM_USER": other, "PAM_TYPE": "auth"}).returncode, 1)
        self.assertEqual(self.cli("check", stdin=b"13579\0", env={"PAM_USER": "no-such-user-here", "PAM_TYPE": "auth"}).returncode, 1)
        user = pwd.getpwuid(os.getuid()).pw_name
        self.assertEqual(self.cli("check", stdin=b"13579\0", env={"PAM_USER": user, "PAM_TYPE": "account"}).returncode, 1)
        self.assertEqual(self.server.failures(), 0, "a refused PAM_USER or PAM_TYPE still reached the store")

    def test_check_run_by_another_uid_than_the_pam_users_refuses(self):
        self.set_pin()
        me = pwd.getpwuid(os.getuid())
        stdin = mock.Mock(buffer=io.BytesIO(b"13579\0"))
        with mock.patch.dict(os.environ, {"PAM_USER": me.pw_name, "PAM_TYPE": "auth"}), mock.patch("sys.stdin", stdin):
            with mock.patch.object(lock_pin.os, "getuid", return_value=me.pw_uid + 1):
                self.assertEqual(lock_pin.pam_check(self.server.path), 1)
            stdin.buffer.seek(0)
            self.assertEqual(lock_pin.pam_check(self.server.path), 0)

    def test_status_reports_the_old_file_and_the_service(self):
        self.assertFalse(self.status()["legacy"])
        (self.state / "lock-pin").write_text("scrypt:15:8:1:planted\n")
        found = self.status()
        self.assertEqual((found["legacy"], found["set"]), (True, False))  # never imported
        with tempfile.TemporaryDirectory() as folder:
            pam = os.path.join(folder, "pam.d")
            os.mkdir(pam)
            Path(pam, "flow-lock-pin").write_text("")
            Path(folder, "flow-lock-pin").write_text("")  # what "../flow-lock-pin" would reach
            with mock.patch.object(lock_pin, "PAM_DIR", pam):
                self.assertTrue(lock_pin.status(self.server.path, self.state, "flow-lock-pin")["service"])
                self.assertFalse(lock_pin.status(self.server.path, self.state, "no-such")["service"])
                self.assertFalse(lock_pin.status(self.server.path, self.state, "../flow-lock-pin")["service"])
        self.assertEqual(self.cli("status", socket_path=str(self.folder / "none")).returncode, lock_pin.NO_ANSWER)

    def test_the_old_files_go_once_root_has_accepted_a_set_or_clear(self):
        for name in lock_pin.LEGACY_FILES:
            (self.state / name).write_text("old\n")
        self.cli("set", stdin=b"wrong\n13579\n")
        self.assertTrue((self.state / "lock-pin").exists(), "a refused set deleted the old file")
        self.set_pin()
        self.assertEqual(list(self.state.iterdir()), [])
        (self.state / "lock-pin").write_text("old\n")
        self.cli("clear", stdin=b"wrong\n")
        self.assertTrue((self.state / "lock-pin").exists(), "a refused clear deleted the old file")
        self.assertEqual(self.cli("clear", stdin=f"{PASSWORD}\n".encode()).returncode, 0)
        self.assertEqual(list(self.state.iterdir()), [])

    def test_the_user_cannot_write_the_store(self):
        """What the store holds is out of the user's reach only because root owns it; here, the store must refuse a folder that
        isn't private, so a store set up wrongly is never trusted."""
        self.set_pin()
        self.server.store.chmod(0o777)
        self.assertEqual(self.cli("status").returncode, lock_pin.NO_ANSWER)
        self.server.store.chmod(0o700)

    def test_without_state_it_is_the_users_own_folder_from_the_password_database(self):
        self.assertEqual(lock_pin.default_state(), Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local/state/flow")
        with mock.patch.dict(os.environ, {"HOME": "/nowhere", "XDG_STATE_HOME": "/nowhere"}):
            self.assertEqual(lock_pin.default_state(), Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local/state/flow")
        self.assertEqual(lock_pin.SOCKET, "/run/flow-lock-pin.sock")


def lock_pin_store_limit():
    return store_module.LIMIT


if __name__ == "__main__":
    unittest.main()
