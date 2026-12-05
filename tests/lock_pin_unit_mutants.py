#!/usr/bin/env python3
"""Each check of flow-lock-pin (session/lock_pin.py) must fail a test of tests/test_lock_pin.py when its behaviour is neutralised in
a copy, with every name kept. Prints one line per mutant and exits 1 if any survived.

    python3 tests/lock_pin_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
work = Path(tempfile.mkdtemp(prefix="lock-pin-mutants-")) / "tree"
M = [
    ("no-limit", "        if count >= LIMIT:\n            return False\n        failures.set(count + 1)\n",
     "        failures.set(count + 1)\n"),
    ("count-after-check", "        failures.set(count + 1)\n        if not matches(pin, stored):\n            return False\n",
     "        if not matches(pin, stored):\n            failures.set(count + 1)\n            return False\n"),
    ("no-forget-on-success", "        failures.set(0)\n        return True\n", "        return True\n"),
    ("any-pin", 'PIN = re.compile(r"[0-9]{4,12}")', 'PIN = re.compile(r".+")'),
    ("readable-file", "os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)", "os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)"),
    ("no-owner-check", " or info.st_uid != uid or info.st_mode & 0o022:", ":"),
    ("follows-links", "os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)", "os.O_RDONLY | os.O_NONBLOCK)"),
    ("any-user", "    if user.pw_uid != os.getuid():\n        return 1\n", ""),
    ("any-pam-type", 'if os.environ.get("PAM_TYPE", "auth") != "auth":', 'if os.environ.get("PAM_TYPE", "auth") == "never":'),
    ("no-bounds", "    if any(not low <= value <= high for value, (low, high) in zip(cost, BOUNDS)):\n        return False\n", ""),
    ("garbage-count-is-zero", '        return int(text) if text.isdigit() else (0 if text == "" else LIMIT)\n',
     "        return int(text) if text.isdigit() else 0\n"),
    ("no-count-lock", "        fcntl.flock(self.fd, fcntl.LOCK_EX)\n", "        pass\n"),
    ("bad-try-not-counted", "        if stored is not None:\n            with Failures(state) as failures:\n                failures.set(min(failures.get() + 1, LIMIT))\n", ""),
    ("fixed-salt", "    salt = secrets.token_bytes(SALT_BYTES)\n", '    salt = b"\\0" * SALT_BYTES\n'),
    ("state-from-home", "    return Path(pwd.getpwuid(os.getuid() if uid is None else uid).pw_dir) / \".local/state/flow\"\n",
     "    return Path.home() / \".local/state/flow\"\n"),
    ("nul-kept", '.split(b"\\0", 1)[0]', ''),
    ("reset-forgets-nothing", "def reset(state):\n    with Failures(state) as failures:\n        failures.set(0)\n",
     "def reset(state):\n    with Failures(state) as failures:\n        pass\n"),
    ("new-pin-keeps-count", "    write_private(state / PIN_FILE, encode(pin))\n    with Failures(state) as failures:\n        failures.set(0)\n",
     "    write_private(state / PIN_FILE, encode(pin))\n"),
    ("status-never-locked-out", '"locked_out": count >= LIMIT}', '"locked_out": False}'),
    ("service-any-path", "bool(SERVICE.fullmatch(service)) and ", ""),
    # From the nemesis review: each bound on its own, a file that is not regular, a FIFO waited on, and the count's write order.
    ("log-n-low-unbounded", "BOUNDS = ((14, 20), (8, 16), (1, 4))", "BOUNDS = ((1, 20), (8, 16), (1, 4))"),
    ("r-unbounded", "BOUNDS = ((14, 20), (8, 16), (1, 4))", "BOUNDS = ((14, 20), (1, 10**6), (1, 4))"),
    ("p-unbounded", "BOUNDS = ((14, 20), (8, 16), (1, 4))", "BOUNDS = ((14, 20), (8, 16), (1, 10**6))"),
    ("salt-length-unchecked", "len(salt) < SALT_BYTES or ", ""),
    ("key-length-unchecked", " or len(key) != KEY_BYTES", ""),
    ("not-regular-ok", "if not stat.S_ISREG(info.st_mode) or info.st_uid", "if info.st_uid"),
    ("fifo-blocks", "os.O_NOFOLLOW | os.O_NONBLOCK)", "os.O_NOFOLLOW)"),
    ("count-cut-first", "        os.pwrite(self.fd, data, 0)\n        os.ftruncate(self.fd, len(data))\n",
     "        os.ftruncate(self.fd, 0)\n        os.pwrite(self.fd, data, 0)\n"),
    ("count-not-cut", "        os.ftruncate(self.fd, len(data))\n", ""),
]
only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
bad = []
for name, old, new in M:
    if only and name not in only:
        continue
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    f = work / "session" / "lock_pin.py"
    t = f.read_text()
    assert t.count(old) == 1, (name, t.count(old))
    f.write_text(t.replace(old, new))
    r = subprocess.run([sys.executable, "-m", "unittest", "-v", "tests.test_lock_pin"], cwd=work, capture_output=True, text=True,
                       timeout=300)
    fails = [line for line in r.stderr.splitlines() if line.startswith(("FAIL:", "ERROR:"))]
    print(f"{'caught' if r.returncode else 'MISSED'}  {name}: {fails[0] if fails else r.stderr.strip().splitlines()[-1]}", flush=True)
    if not r.returncode:
        bad.append(name)
shutil.rmtree(work.parent, ignore_errors=True)
print("missed:", bad or "none")
sys.exit(1 if bad else 0)
