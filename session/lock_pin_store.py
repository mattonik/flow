"""The lock screen's PIN store, run as root (docs/engineering/ADR-0018-lock-pin-root-store.md).

flow-lock-pin.socket (modules/flow.nix) starts one of these per connection (Accept=yes), with the connection as its standard input
and output. It reads one JSON request, answers one JSON line and exits. The caller is the uid the kernel gives for the socket's
peer (SO_PEERCRED), never a field of the request, so a user asks about their own PIN and nobody else's.

    {"op": "status"}                                  set, failures, limit, locked_out
    {"op": "check", "pin": "..."}                     the try is counted, then compared (ADR-0017's rules)
    {"op": "set", "password": "...", "pin": "..."}    the account password, then a new hash and the count to 0
    {"op": "clear", "password": "..."}                the account password, then no PIN
    {"op": "reset", "password": "..."}                the count to 0: the password is checked only when the count is above 0

The store is a folder only root may enter (/var/lib/flow-lock-pin, StateDirectory, 700): <uid> holds the hash line, <uid>.failures
the count of wrong PINs in a row, and <uid>.password is held (flock) while that user's password is checked. The password is checked
by PAM (pam_authenticate and pam_acct_mgmt, through libpam with ctypes) with the service flow-lock-pin-password. Checks for one
user run one at a time, and a refused one takes PASSWORD_DELAY seconds at least: no faster than the lock's own password check,
whatever the PAM service says and however many connections the caller opens.

    python3 -S -P -m lock_pin_store --libpam PATH [--store DIR --password-service flow-lock-test...]

Only the guest's smokes pass --store and --password-service, and the latter only with a flow-lock-test name (ADR-0018).
"""

import base64
import ctypes
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import socket
import stat
import struct
import sys
import time

LIMIT = 5  # wrong PINs in a row before every PIN is refused until a password unlock (reset) or a new PIN
PIN = re.compile(r"[0-9]{4,12}")
# scrypt: N = 2^15, r = 8, p = 1 needs 32 MiB and about 45 ms per check on Apple silicon. A stored hash may use other costs within these bounds.
COST = (15, 8, 1)
BOUNDS = ((14, 20), (8, 16), (1, 4))
SALT_BYTES = 16
KEY_BYTES = 32
MAX_MEMORY = 300 * 1024 * 1024  # scrypt needs 128 * r * N bytes; a stored cost within BOUNDS that needs more is refused too
STORE = Path("/var/lib/flow-lock-pin")
PASSWORD_SERVICE = "flow-lock-pin-password"
TEST_SERVICE = re.compile(r"flow-lock-test[a-z0-9-]*")
MAX_REQUEST = 4096  # bytes of the request line
REQUEST_SECONDS = 5  # for the request to arrive
USAGE = "usage: python3 -S -P -m lock_pin_store --libpam PATH [--store DIR] [--password-service flow-lock-test...]"
PASSWORD_DELAY = 2.0  # seconds a refused password takes at least, as pam_unix's own delay at the lock


# ---- The hash (ADR-0017) ------------------------------------------------------------------------------------------------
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
    log_n, r, _p = cost
    if 128 * r * (1 << log_n) > MAX_MEMORY - 1024 * 1024:  # hashlib.scrypt would raise; it is never asked
        return False
    return hmac.compare_digest(derive(pin, salt, *cost), key)


# ---- The store ----------------------------------------------------------------------------------------------------------
def store_ok(store):
    """The store is a real folder of this process's user that no one else may enter: else nothing in it is trusted."""
    try:
        info = os.lstat(store)
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077


def hash_path(store, uid):
    return store / str(uid)


def write_private(path, text):
    """path holds text, mode 600, replaced at once (a temporary file renamed over it, then the folder synced)."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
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


def read_owned(path):
    """path's text, if it is a regular file of this process's user that no one else may write; else None. O_NONBLOCK: a FIFO
    there opens at once (and is refused) instead of holding the check."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            return None
        return os.read(fd, 4096).decode(errors="replace")
    finally:
        os.close(fd)


def read_count(text):
    # An unreadable count is taken as the limit: a broken file never gives back tries.
    text = text.strip()
    return int(text) if text.isdigit() else (0 if text == "" else LIMIT)


class Held:
    """A file of the store, open and under an exclusive lock until closed: the count (<uid>.failures), or the password's turn
    (<uid>.password)."""

    def __init__(self, store, name):
        self.fd = os.open(store / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.close(self.fd)  # releases the lock


class Failures(Held):
    """The count of wrong PINs in a row."""

    def __init__(self, store, uid):
        super().__init__(store, f"{uid}.failures")

    def get(self):
        os.lseek(self.fd, 0, os.SEEK_SET)
        return read_count(os.read(self.fd, 64).decode(errors="replace"))

    def set(self, count):
        # The new count first, then the end cut: a check killed in between leaves a count, never an empty file (which reads 0).
        data = f"{count}\n".encode()
        os.pwrite(self.fd, data, 0)
        os.ftruncate(self.fd, len(data))
        os.fsync(self.fd)


def failures_now(store, uid):
    text = read_owned(store / f"{uid}.failures")
    return 0 if text is None else read_count(text)


def status(store, uid):
    count = failures_now(store, uid)
    return {"set": read_owned(hash_path(store, uid)) is not None, "failures": count, "limit": LIMIT, "locked_out": count >= LIMIT}


def set_pin(store, uid, pin):
    if not PIN.fullmatch(pin):
        return False
    stored = encode(pin)
    with Failures(store, uid) as failures:
        write_private(hash_path(store, uid), stored)
        failures.set(0)
    return True


def clear(store, uid):
    with Failures(store, uid):
        hash_path(store, uid).unlink(missing_ok=True)
    (store / f"{uid}.failures").unlink(missing_ok=True)


def reset(store, uid):
    with Failures(store, uid) as failures:
        failures.set(0)


def check(store, uid, pin):
    """True only for the right PIN, while fewer than LIMIT wrong ones came in a row. The try is counted first. The hash is read
    under the count's lock, which set and clear hold too, so a PIN just changed or removed never opens once more."""
    if read_owned(hash_path(store, uid)) is None:
        return False  # no PIN: nothing to count
    with Failures(store, uid) as failures:
        stored = read_owned(hash_path(store, uid))
        if stored is None:
            return False
        count = failures.get()
        if not PIN.fullmatch(pin):
            failures.set(min(count + 1, LIMIT))
            return False
        if count >= LIMIT:
            return False
        failures.set(count + 1)
        if not matches(pin, stored):
            return False
        failures.set(0)
        return True


# ---- The password -------------------------------------------------------------------------------------------------------
class _Message(ctypes.Structure):
    _fields_ = [("msg_style", ctypes.c_int), ("msg", ctypes.c_char_p)]


class _Response(ctypes.Structure):
    _fields_ = [("resp", ctypes.c_void_p), ("resp_retcode", ctypes.c_int)]


_CONVERSE = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(_Message)),
                             ctypes.POINTER(ctypes.POINTER(_Response)), ctypes.c_void_p)


class _Conversation(ctypes.Structure):
    _fields_ = [("conv", _CONVERSE), ("appdata_ptr", ctypes.c_void_p)]


PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON = 1, 2
PAM_SUCCESS, PAM_CONV_ERR = 0, 19


def _libc():
    libc = ctypes.CDLL(None)
    libc.calloc.restype = ctypes.c_void_p
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.strdup.restype = ctypes.c_void_p
    libc.strdup.argtypes = [ctypes.c_char_p]
    libc.free.argtypes = [ctypes.c_void_p]
    return libc


def conversation(secret, libc=None):
    """PAM's conversation function (a ctypes callback) for one check: the first prompt with hidden or shown input gets secret
    (bytes), messages get no answer, and a second prompt (a new password, say) ends the check. The answers are malloc'd, for PAM
    to free."""
    libc = libc or _libc()
    answered = []

    def answer(count, messages, responses):
        if count <= 0 or count > 32:
            return PAM_CONV_ERR
        prompts = [index for index in range(count)
                   if messages[index].contents.msg_style in (PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON)]
        if len(prompts) + len(answered) > 1:
            return PAM_CONV_ERR
        block = libc.calloc(count, ctypes.sizeof(_Response))
        if not block:
            return PAM_CONV_ERR
        answers = ctypes.cast(block, ctypes.POINTER(_Response))
        for index in prompts:
            answered.append(True)
            answers[index].resp = libc.strdup(secret)
        responses[0] = answers
        return PAM_SUCCESS

    def converse(count, messages, responses, data):
        # An exception in a ctypes callback returns 0, PAM_SUCCESS, with no answers set: every failure is PAM_CONV_ERR instead.
        try:
            return answer(count, messages, responses)
        except Exception:
            return PAM_CONV_ERR

    return _CONVERSE(converse)


def pam_password(libpam, service, user, password):
    """Whether PAM's service accepts password for user: pam_authenticate, then pam_acct_mgmt (an expired or locked account is
    refused), with conversation's answers."""
    pam = ctypes.CDLL(libpam)
    callback = conversation(password.encode())
    talk = _Conversation(callback, None)
    handle = ctypes.c_void_p()
    pam.pam_start.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(_Conversation), ctypes.POINTER(ctypes.c_void_p)]
    pam.pam_authenticate.argtypes = pam.pam_acct_mgmt.argtypes = [ctypes.c_void_p, ctypes.c_int]
    pam.pam_end.argtypes = [ctypes.c_void_p, ctypes.c_int]
    result = pam.pam_start(service.encode(), user.encode(), ctypes.byref(talk), ctypes.byref(handle))
    if result != PAM_SUCCESS:
        return False
    try:
        result = pam.pam_authenticate(handle, 0)
        if result == PAM_SUCCESS:
            result = pam.pam_acct_mgmt(handle, 0)
        return result == PAM_SUCCESS
    finally:
        pam.pam_end(handle, result)


def password_ok(store, uid, password, authenticate):
    """Whether password is uid's account password, by authenticate(user name, password). One check at a time for each user, and a
    refusal takes PASSWORD_DELAY seconds at least: opening more connections never guesses faster than the lock does."""
    with Held(store, f"{uid}.password"):
        started = time.monotonic()
        try:
            user = pwd.getpwuid(uid).pw_name
            ok = isinstance(password, str) and password != "" and "\0" not in password and authenticate(user, password)
        except Exception:
            ok = False
        if not ok:
            time.sleep(max(0.0, PASSWORD_DELAY - (time.monotonic() - started)))
        return bool(ok)


# ---- One request --------------------------------------------------------------------------------------------------------
def handle(request, uid, store, authenticate):
    """The answer to one request from uid (a dict, as the socket's JSON line)."""
    if not isinstance(request, dict):
        return {"ok": False, "error": "request"}
    if not store_ok(store):
        return {"ok": False, "error": "store"}
    op = request.get("op")
    pin = request.get("pin") if isinstance(request.get("pin"), str) else ""
    password = request.get("password")
    if op == "status":
        return {"ok": True, **status(store, uid)}
    if op == "check":
        return {"ok": check(store, uid, pin)}
    if op == "set":
        if not PIN.fullmatch(pin):
            return {"ok": False, "error": "pin"}
        if not password_ok(store, uid, password, authenticate):
            return {"ok": False, "error": "password"}
        return {"ok": set_pin(store, uid, pin)}
    if op == "clear":
        if not password_ok(store, uid, password, authenticate):
            return {"ok": False, "error": "password"}
        clear(store, uid)
        return {"ok": True}
    if op == "reset":
        # Nothing to forget: no change, so no password is needed (the lock sends it at each password unlock while a PIN is set).
        if failures_now(store, uid) == 0:
            return {"ok": True}
        if not password_ok(store, uid, password, authenticate):
            return {"ok": False, "error": "password"}
        reset(store, uid)
        return {"ok": True}
    return {"ok": False, "error": "request"}


def peer_uid(connection):
    """The uid of the process at the other end of a Unix socket, as the kernel recorded it at connect()."""
    _pid, uid, _gid = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
    return uid


def read_request(connection):
    """The request's JSON line, or None: too long, cut short, not JSON, or not in time."""
    connection.settimeout(REQUEST_SECONDS)
    data = b""
    deadline = time.monotonic() + REQUEST_SECONDS
    while b"\n" not in data and len(data) <= MAX_REQUEST:
        connection.settimeout(max(0.01, deadline - time.monotonic()))
        try:
            chunk = connection.recv(MAX_REQUEST + 1 - len(data))
        except OSError:
            return None
        if not chunk:
            break
        data += chunk
    line, newline, _ = data.partition(b"\n")
    if not newline or len(line) > MAX_REQUEST:
        return None
    try:
        return json.loads(line.decode())
    except (UnicodeDecodeError, ValueError):
        return None


def serve(connection, store, authenticate, peer=peer_uid):
    uid = peer(connection)
    request = read_request(connection)
    answer = {"ok": False, "error": "request"} if request is None else handle(request, uid, store, authenticate)
    connection.settimeout(REQUEST_SECONDS)
    connection.sendall((json.dumps(answer) + "\n").encode())


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    options = {"--libpam": None, "--store": None, "--password-service": None}
    while args[:1] and args[0] in options and len(args) >= 2:
        options[args[0]], args = args[1], args[2:]
    service = options["--password-service"]
    if args or not options["--libpam"] or (service is not None and not TEST_SERVICE.fullmatch(service)):
        print(USAGE, file=sys.stderr)
        return 2
    os.umask(0o077)
    store = Path(options["--store"]) if options["--store"] else STORE
    libpam = options["--libpam"]
    authenticate = lambda user, password: pam_password(libpam, service or PASSWORD_SERVICE, user, password)
    connection = socket.socket(fileno=os.dup(0))
    try:
        serve(connection, store, authenticate)
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
