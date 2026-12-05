"""flow-lock-pin: the lock screen's PIN (docs/engineering/ADR-0017-lock-pin.md).

A PIN of 4 to 12 digits opens Flow's lock screen, and nothing else: it is checked by its own PAM service, flow-lock-pin, which
no login, sudo or keyring uses. Its hash lives in the user's state folder, ~/.local/state/flow/lock-pin (mode 600), because Flow's
lock runs as the user and a PAM module it runs can read nothing the user can't; the user accepted that a PIN hash readable by
their own processes can be guessed offline by code already running as them (ADR-0017).

    flow-lock-pin [--state DIR] status [--service NAME]   one JSON line: set, failures, limit, locked_out (and service)
    flow-lock-pin [--state DIR] set                         a PIN from stdin (one line); exit 2 if it is not 4 to 12 digits
    flow-lock-pin [--state DIR] clear                       removes the PIN
    flow-lock-pin [--state DIR] reset                       a password unlock: the wrong tries are forgotten
    flow-lock-pin [--state DIR] check                       for pam_exec (expose_authtok): exit 0 only for the right PIN

The folder is always ~/.local/state/flow of the user (from the password database, not $HOME or $XDG_STATE_HOME, which PAM can't
see), unless --state names another: only the test guest's PAM file and tests do.

After LIMIT wrong PINs in a row the PIN is refused, right or not, until a password unlock (reset) or a new PIN. Each try is
counted before it is checked, under a lock of the count's file, so a check that is killed or runs in parallel still counts.
"""

import base64
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import stat
import sys

LIMIT = 5  # wrong PINs in a row before the PIN is refused until a password unlock
PIN = re.compile(r"[0-9]{4,12}")
SERVICE = re.compile(r"[a-z0-9-]+")
# scrypt: N = 2^15, r = 8, p = 1 needs 32 MiB and about 45 ms per check on Apple silicon. A stored hash may use other costs within these bounds.
COST = (15, 8, 1)
BOUNDS = ((14, 20), (8, 16), (1, 4))
SALT_BYTES = 16
KEY_BYTES = 32
MAX_MEMORY = 300 * 1024 * 1024  # scrypt needs 128 * r * N bytes: 268 MiB at the upper bounds
PAM_DIR = "/etc/pam.d"
PIN_FILE = "lock-pin"
FAILURES_FILE = "lock-pin-failures"


def default_state(uid=None):
    return Path(pwd.getpwuid(os.getuid() if uid is None else uid).pw_dir) / ".local/state/flow"


def derive(pin, salt, log_n, r, p):
    return hashlib.scrypt(pin.encode(), salt=salt, n=1 << log_n, r=r, p=p, maxmem=MAX_MEMORY, dklen=KEY_BYTES)


def encode(pin, cost=COST):
    salt = secrets.token_bytes(SALT_BYTES)
    log_n, r, p = cost
    key = derive(pin, salt, log_n, r, p)
    b64 = lambda data: base64.b64encode(data).decode()
    return f"scrypt:{log_n}:{r}:{p}:{b64(salt)}:{b64(key)}\n"


def matches(pin, stored):
    """Whether pin is the PIN stored (one line of encode's format); False for anything malformed or out of bounds."""
    try:
        kind, log_n, r, p, salt, key = stored.strip().split(":")
        cost = tuple(int(value) for value in (log_n, r, p))
        salt, key = base64.b64decode(salt, validate=True), base64.b64decode(key, validate=True)
    except (ValueError, TypeError):
        return False
    if kind != "scrypt" or len(salt) < SALT_BYTES or len(key) != KEY_BYTES:
        return False
    if any(not low <= value <= high for value, (low, high) in zip(cost, BOUNDS)):
        return False
    return hmac.compare_digest(derive(pin, salt, *cost), key)


def write_private(path, text):
    """path holds text, mode 600, replaced at once (a temporary file renamed over it)."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        try:
            os.write(fd, text.encode())
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def read_owned(path, uid):
    """path's text, if it is a regular file of uid that no one else may write; else None. O_NONBLOCK: a FIFO planted there
    opens at once (and is refused) instead of holding the check."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o022:
            return None
        return os.read(fd, 4096).decode(errors="replace")
    finally:
        os.close(fd)


class Failures:
    """The count of wrong PINs in a row, in its own file, under an exclusive lock while open."""

    def __init__(self, state):
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.fd = os.open(state / FAILURES_FILE, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.close(self.fd)  # releases the lock

    def get(self):
        os.lseek(self.fd, 0, os.SEEK_SET)
        text = os.read(self.fd, 64).decode(errors="replace").strip()
        # An unreadable count is taken as the limit: a broken file never gives back tries.
        return int(text) if text.isdigit() else (0 if text == "" else LIMIT)

    def set(self, count):
        # The new count first, then the end cut: a check killed in between leaves a count, never an empty file (which reads 0).
        data = f"{count}\n".encode()
        os.pwrite(self.fd, data, 0)
        os.ftruncate(self.fd, len(data))
        os.fsync(self.fd)


def failures_now(state):
    try:
        text = (state / FAILURES_FILE).read_text().strip()
    except OSError:
        return 0
    return int(text) if text.isdigit() else (0 if text == "" else LIMIT)


def status(state, uid, service=None):
    count = failures_now(state)
    found = {"set": read_owned(state / PIN_FILE, uid) is not None, "failures": count, "limit": LIMIT,
             "locked_out": count >= LIMIT}
    if service is not None:
        found["service"] = bool(SERVICE.fullmatch(service)) and os.path.isfile(os.path.join(PAM_DIR, service))
    return found


def set_pin(state, pin):
    if not PIN.fullmatch(pin):
        return False
    write_private(state / PIN_FILE, encode(pin))
    with Failures(state) as failures:
        failures.set(0)
    return True


def clear(state):
    for name in (PIN_FILE, FAILURES_FILE):
        try:
            (state / name).unlink()
        except FileNotFoundError:
            pass


def reset(state):
    with Failures(state) as failures:
        failures.set(0)


def check(state, uid, pin):
    """True only for the right PIN, while fewer than LIMIT wrong ones came in a row. The try is counted first."""
    stored = read_owned(state / PIN_FILE, uid)
    if stored is None or not PIN.fullmatch(pin):
        if stored is not None:
            with Failures(state) as failures:
                failures.set(min(failures.get() + 1, LIMIT))
        return False
    with Failures(state) as failures:
        count = failures.get()
        if count >= LIMIT:
            return False
        failures.set(count + 1)
        if not matches(pin, stored):
            return False
        failures.set(0)
        return True


def pam_check(state):
    """pam_exec's side: the user from PAM_USER, which must be the user running this (a PIN never opens anything for another
    user); the PIN from stdin, as expose_authtok writes it (ending in a NUL)."""
    if os.environ.get("PAM_TYPE", "auth") != "auth":
        return 1
    try:
        user = pwd.getpwnam(os.environ["PAM_USER"]) if os.environ.get("PAM_USER") else pwd.getpwuid(os.getuid())
    except KeyError:
        return 1
    if user.pw_uid != os.getuid():
        return 1
    pin = sys.stdin.buffer.read(64).split(b"\0", 1)[0].decode(errors="replace").rstrip("\n")
    return 0 if check(state or default_state(user.pw_uid), user.pw_uid, pin) else 1


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    state = None
    if args[:1] == ["--state"] and len(args) >= 2:
        state, args = Path(args[1]), args[2:]
    command = args[0] if args else ""
    uid = os.getuid()
    if command == "check":
        return pam_check(state)
    state = state or default_state()
    if command == "status":
        service = args[2] if args[1:2] == ["--service"] and len(args) >= 3 else None
        print(json.dumps(status(state, uid, service)))
        return 0
    if command == "set":
        return 0 if set_pin(state, sys.stdin.readline().rstrip("\n")) else 2
    if command == "clear":
        clear(state)
        return 0
    if command == "reset":
        reset(state)
        return 0
    print(__doc__.split("\n\n")[2], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
