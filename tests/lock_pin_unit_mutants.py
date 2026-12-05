#!/usr/bin/env python3
"""Each rule of the PIN's root store (session/lock_pin_store.py) and of flow-lock-pin (session/lock_pin.py) must fail a test of
tests/test_lock_pin.py when its behaviour is neutralised in a copy, with every name kept. Prints one line per mutant and exits 1
if any survived. peer-uid-swapped is caught only where SO_PEERCRED exists (Linux: run it in the guest).

    python3 tests/lock_pin_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
work = Path(tempfile.mkdtemp(prefix="lock-pin-mutants-")) / "tree"
S, C = "lock_pin_store.py", "lock_pin.py"
BOUNDS = "BOUNDS = ((14, 20), (8, 16), (1, 4))"
M = [
    # ADR-0017's rules, now root-side.
    (S, "no-limit", [("        if count >= LIMIT:\n            return False\n        failures.set(count + 1)\n", "        failures.set(count + 1)\n")]),
    (S, "count-after-check", [("        failures.set(count + 1)\n        if not matches(pin, stored):\n            return False\n",
                               "        if not matches(pin, stored):\n            failures.set(count + 1)\n            return False\n")]),
    (S, "no-forget-on-success", [("        failures.set(0)\n        return True\n", "        return True\n")]),
    (S, "any-pin", [('PIN = re.compile(r"[0-9]{4,12}")', 'PIN = re.compile(r".+")')]),
    (S, "readable-file", [("os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)", "os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)")]),
    (S, "no-owner-check", [(" or info.st_uid != os.geteuid() or info.st_mode & 0o022:", ":")]),
    (S, "follows-links", [("os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)", "os.O_RDONLY | os.O_NONBLOCK)")]),
    (S, "no-bounds", [("    if any(not low <= value <= high for value, (low, high) in zip(cost, BOUNDS)):\n        return False\n", "")]),
    (S, "garbage-count-is-zero", [('    return int(text) if text.isdigit() else (0 if text == "" else LIMIT)\n',
                                   "    return int(text) if text.isdigit() else 0\n")]),
    (S, "no-held-lock", [("        fcntl.flock(self.fd, fcntl.LOCK_EX)\n", "        pass\n")]),
    (S, "bad-try-not-counted", [("        if not PIN.fullmatch(pin):\n            failures.set(min(count + 1, LIMIT))\n            return False\n",
                                 "        if not PIN.fullmatch(pin):\n            return False\n")]),
    (S, "fixed-salt", [("    salt = secrets.token_bytes(SALT_BYTES)\n", '    salt = b"\\0" * SALT_BYTES\n')]),
    (S, "reset-forgets-nothing", [("def reset(store, uid):\n    with Failures(store, uid) as failures:\n        failures.set(0)\n",
                                   "def reset(store, uid):\n    with Failures(store, uid) as failures:\n        pass\n")]),
    (S, "new-pin-keeps-count", [("        write_private(hash_path(store, uid), stored)\n        failures.set(0)\n",
                                 "        write_private(hash_path(store, uid), stored)\n")]),
    (S, "status-never-locked-out", [('"locked_out": count >= LIMIT}', '"locked_out": False}')]),
    (S, "log-n-low-unbounded", [(BOUNDS, "BOUNDS = ((1, 20), (8, 16), (1, 4))")]),
    (S, "r-unbounded", [(BOUNDS, "BOUNDS = ((14, 20), (1, 10**6), (1, 4))")]),
    (S, "p-unbounded", [(BOUNDS, "BOUNDS = ((14, 20), (8, 16), (1, 10**6))")]),
    (S, "salt-length-unchecked", [("len(salt) < SALT_BYTES or ", "")]),
    (S, "key-length-unchecked", [(" or len(key) != KEY_BYTES", "")]),
    (S, "not-regular-ok", [("if not stat.S_ISREG(info.st_mode) or info.st_uid", "if info.st_uid")]),
    (S, "fifo-blocks", [("os.O_NOFOLLOW | os.O_NONBLOCK)", "os.O_NOFOLLOW)")]),
    (S, "count-cut-first", [("        os.pwrite(self.fd, data, 0)\n        os.ftruncate(self.fd, len(data))\n",
                             "        os.ftruncate(self.fd, 0)\n        os.pwrite(self.fd, data, 0)\n")]),
    (S, "count-not-cut", [("        os.ftruncate(self.fd, len(data))\n", "")]),
    # ADR-0018: the password guards every change, at the lock's pace, and the caller is the kernel's.
    (S, "set-no-password", [("        if not password_ok(store, uid, password, authenticate):\n            return {\"ok\": False, \"error\": \"password\"}\n"
                             "        return {\"ok\": set_pin(store, uid, pin)}\n", "        return {\"ok\": set_pin(store, uid, pin)}\n")]),
    (S, "clear-no-password", [("        if not password_ok(store, uid, password, authenticate):\n            return {\"ok\": False, \"error\": \"password\"}\n"
                               "        clear(store, uid)\n", "        clear(store, uid)\n")]),
    (S, "reset-no-password", [("        if not password_ok(store, uid, password, authenticate):\n            return {\"ok\": False, \"error\": \"password\"}\n"
                               "        reset(store, uid)\n", "        reset(store, uid)\n")]),
    (S, "password-before-pin", [("        if not PIN.fullmatch(pin):\n            return {\"ok\": False, \"error\": \"pin\"}\n"
                                 "        if not password_ok(store, uid, password, authenticate):\n            return {\"ok\": False, \"error\": \"password\"}\n",
                                 "        if not password_ok(store, uid, password, authenticate):\n            return {\"ok\": False, \"error\": \"password\"}\n"
                                 "        if not PIN.fullmatch(pin):\n            return {\"ok\": False, \"error\": \"pin\"}\n")]),
    (S, "password-no-delay", [("            time.sleep(max(0.0, PASSWORD_DELAY - (time.monotonic() - started)))\n", "            pass\n")]),
    (S, "password-delay-always", [("        if not ok:\n            time.sleep(", "        if True:\n            time.sleep(")]),
    (S, "password-in-parallel", [('    with Held(store, f"{uid}.password"):\n', "    if True:\n")]),
    (S, "shipped-delay-short", [("\nPASSWORD_DELAY = 2.0", "\nPASSWORD_DELAY = 0.5")]),
    (S, "nul-password-passed", [(' and "\\0" not in password', "")]),
    (S, "empty-password-passed", [(' and password != ""', "")]),
    (S, "store-trusted", [("    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077\n",
                           "    return True\n")]),
    (S, "store-not-checked", [("    if not store_ok(store):\n        return {\"ok\": False, \"error\": \"store\"}\n", "")]),
    (S, "uid-from-request", [("handle(request, uid, store, authenticate)\n",
                              'handle(request, request.get("uid", uid) if isinstance(request, dict) else uid, store, authenticate)\n')]),
    (S, "no-length-limit", [("    while b\"\\n\" not in data and len(data) <= MAX_REQUEST:\n", "    while b\"\\n\" not in data:\n"),
                            ("chunk = connection.recv(MAX_REQUEST + 1 - len(data))", "chunk = connection.recv(65536)"),
                            ("    if not newline or len(line) > MAX_REQUEST:\n", "    if not newline:\n")]),
    (S, "no-timeout", [("        connection.settimeout(max(0.01, deadline - time.monotonic()))\n", "        connection.settimeout(None)\n")]),
    (S, "peer-uid-swapped", [("    _pid, uid, _gid = struct.unpack", "    uid, _pid, _gid = struct.unpack")]),
    (S, "shipped-store-elsewhere", [('STORE = Path("/var/lib/flow-lock-pin")', 'STORE = Path("/tmp/flow-lock-pin")')]),
    (S, "any-password-service", [("(service is not None and not TEST_SERVICE.fullmatch(service))", "False")]),
    (S, "delay-outside-turn", [("        if not ok:\n            time.sleep(max(0.0, PASSWORD_DELAY - (time.monotonic() - started)))\n        return bool(ok)\n",
                                "    if not ok:\n        time.sleep(max(0.0, PASSWORD_DELAY - (time.monotonic() - started)))\n    return bool(ok)\n")]),
    (S, "delay-counts-the-queue", [('    with Held(store, f"{uid}.password"):\n        started = time.monotonic()\n',
                                    '    started = time.monotonic()\n    with Held(store, f"{uid}.password"):\n')]),
    (S, "memory-unbounded", [("    if 128 * r * (1 << log_n) > MAX_MEMORY - 1024 * 1024:", "    if False:")]),
    (S, "hash-read-before-lock", [("        stored = read_owned(hash_path(store, uid))\n        if stored is None:\n            return False\n        count = failures.get()\n",
                                   "        count = failures.get()\n"),
                                  ("    if read_owned(hash_path(store, uid)) is None:\n        return False  # no PIN: nothing to count\n",
                                   "    stored = read_owned(hash_path(store, uid))\n    if stored is None:\n        return False  # no PIN: nothing to count\n")]),
    (S, "conv-answers-every-prompt", [("        if len(prompts) + len(answered) > 1:\n", "        if False:\n")]),
    (S, "conv-answers-messages", [("        for index in prompts:\n", "        for index in range(count):\n")]),
    (S, "conv-failure-is-success", [("        except Exception:\n            return PAM_CONV_ERR\n", "        except Exception:\n            return PAM_SUCCESS\n")]),
    (S, "conv-no-count-bound", [("        if count <= 0 or count > 32:\n", "        if count < 0:\n")]),
    # flow-lock-pin, the user's side.
    (C, "any-user", [("    if user.pw_uid != os.getuid():\n        return 1\n", "")]),
    (C, "any-pam-type", [('if os.environ.get("PAM_TYPE", "auth") != "auth":', 'if os.environ.get("PAM_TYPE", "auth") == "never":')]),
    (C, "nul-kept", [('.split(b"\\0", 1)[0]', "")]),
    (C, "state-from-home", [("    return Path(pwd.getpwuid(os.getuid() if uid is None else uid).pw_dir) / \".local/state/flow\"\n",
                             "    return Path.home() / \".local/state/flow\"\n")]),
    (C, "service-any-path", [("bool(SERVICE.fullmatch(service)) and ", "")]),
    (C, "check-ok-without-answer", [('return 0 if answer is not None and answer.get("ok") is True else 1',
                                     'return 0 if answer is None or answer.get("ok") is True else 1')]),
    (C, "legacy-forgotten-on-refusal", [("    if answer.get(\"ok\") is True:\n        if request[\"op\"] in (\"set\", \"clear\"):\n            forget_legacy(state)\n",
                                         "    if request[\"op\"] in (\"set\", \"clear\"):\n        forget_legacy(state)\n    if answer.get(\"ok\") is True:\n        if True:\n            pass\n")]),
    (C, "legacy-kept", [("            forget_legacy(state)\n", "            pass\n")]),
    (C, "legacy-not-reported", [('found["legacy"] = os.path.lexists(state / LEGACY_FILES[0])', 'found["legacy"] = False')]),
    (C, "no-password-sent", [('request = {"op": command, "password": password}', 'request = {"op": command, "password": ""}')]),
    (C, "exit-codes-swapped", [('{"pin": BAD_PIN, "password": WRONG_PASSWORD}', '{"pin": WRONG_PASSWORD, "password": BAD_PIN}')]),
    (C, "shipped-socket-elsewhere", [('SOCKET = "/run/flow-lock-pin.sock"', 'SOCKET = "/tmp/flow-lock-pin.sock"')]),
]
only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
bad = []
for file, name, replacements in M:
    if only and name not in only:
        continue
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    f = work / "session" / file
    t = f.read_text()
    for old, new in replacements:
        assert t.count(old) == 1, (name, old, t.count(old))
        t = t.replace(old, new)
    f.write_text(t)
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", "-v", "tests.test_lock_pin"], cwd=work, capture_output=True, text=True,
                           timeout=120)
        fails = [line for line in r.stderr.splitlines() if line.startswith(("FAIL:", "ERROR:"))]
        caught, said = r.returncode != 0, fails[0] if fails else r.stderr.strip().splitlines()[-1]
    except subprocess.TimeoutExpired:
        caught, said = True, "the tests hung (timed out after 120 s)"
    print(f"{'caught' if caught else 'MISSED'}  {name}: {said}", flush=True)
    if not caught:
        bad.append(name)
shutil.rmtree(work.parent, ignore_errors=True)
print("missed:", bad or "none")
sys.exit(1 if bad else 0)
