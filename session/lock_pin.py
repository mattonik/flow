"""flow-lock-pin: the lock screen's PIN (docs/engineering/ADR-0017-lock-pin.md, ADR-0018-lock-pin-root-store.md).

A PIN of 4 to 12 digits opens Flow's lock screen, and nothing else: it is checked by its own PAM service, flow-lock-pin, which
no login, sudo or keyring uses. Its hash and the count of wrong tries are kept by root (session/lock_pin_store.py, behind
/run/flow-lock-pin.sock), out of the user's reach: setting, changing or removing the PIN, or forgetting wrong tries, needs the
account password, which root checks. This program is the user's side of that socket.

    flow-lock-pin status [--service NAME]   one JSON line: set, failures, limit, locked_out, legacy (and service)
    flow-lock-pin set                         the password, then the PIN, one line each on stdin (asked for in a terminal)
    flow-lock-pin clear                       the password on stdin: removes the PIN
    flow-lock-pin reset                       the password on stdin: the wrong tries are forgotten (a password unlock)
    flow-lock-pin check                       for pam_exec (expose_authtok): exit 0 only for the right PIN

Exit status: 0 done, 1 the store did not answer (or a refused check), 2 not a PIN of 4 to 12 digits (or two that differ),
3 a wrong password.

A PIN set before ADR-0018 lived in ~/.local/state/flow/lock-pin, which the user could write: it is never imported (anyone at the
session could have planted it). status says whether it is still there ("legacy"), and a set or clear that root accepted deletes it.
Only tests pass --socket (another store's socket) and --state (another folder for that old file).
"""

import getpass
import json
import os
from pathlib import Path
import pwd
import re
import socket
import sys

SOCKET = "/run/flow-lock-pin.sock"
SERVICE = re.compile(r"[a-z0-9-]+")
PAM_DIR = "/etc/pam.d"
LEGACY_FILES = ("lock-pin", "lock-pin-failures")
ANSWER_SECONDS = 30  # a refused password takes 2 s, and waits for the user's other checks to finish first
DONE, NO_ANSWER, BAD_PIN, WRONG_PASSWORD = 0, 1, 2, 3


def default_state(uid=None):
    """The folder of ADR-0017's old files, from the password database (pam_exec's environment is empty)."""
    return Path(pwd.getpwuid(os.getuid() if uid is None else uid).pw_dir) / ".local/state/flow"


def ask(path, request):
    """The store's answer (a dict) to one request, or None if it did not answer."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(ANSWER_SECONDS)
            connection.connect(path)
            connection.sendall((json.dumps(request) + "\n").encode())
            data = b""
            while b"\n" not in data and len(data) < 4096:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                data += chunk
        answer = json.loads(data.partition(b"\n")[0].decode())
    except (OSError, ValueError):
        return None
    return answer if isinstance(answer, dict) else None


def forget_legacy(state):
    """ADR-0017's files, gone once root holds the PIN (or none): the old hash can be guessed offline, and is likely the same PIN."""
    for name in LEGACY_FILES:
        try:
            (state / name).unlink()
        except FileNotFoundError:
            pass
        except OSError as error:
            print(f"flow-lock-pin: couldn't delete {state / name}: {error}", file=sys.stderr)


def status(path, state, service=None):
    answer = ask(path, {"op": "status"})
    if not answer or answer.get("ok") is not True:
        return None
    found = {key: answer.get(key) for key in ("set", "failures", "limit", "locked_out")}
    found["legacy"] = os.path.lexists(state / LEGACY_FILES[0])
    if service is not None:
        found["service"] = bool(SERVICE.fullmatch(service)) and os.path.isfile(os.path.join(PAM_DIR, service))
    return found


def change(path, state, request):
    """set, clear or reset: the exit status for root's answer."""
    answer = ask(path, request)
    if answer is None:
        return NO_ANSWER
    if answer.get("ok") is True:
        if request["op"] in ("set", "clear"):
            forget_legacy(state)
        return DONE
    return {"pin": BAD_PIN, "password": WRONG_PASSWORD}.get(answer.get("error"), NO_ANSWER)


def read_secrets(command):
    """The password (and for set, the new PIN): asked for in a terminal, else one line each on stdin."""
    if sys.stdin.isatty():
        password = getpass.getpass("Password: ")
        if command != "set":
            return password, None
        pin = getpass.getpass("New PIN (4 to 12 digits): ")
        if getpass.getpass("The new PIN again: ") != pin:
            print("The two PINs differ.", file=sys.stderr)
            return password, None
        return password, pin
    password = sys.stdin.readline().rstrip("\n")
    return password, (sys.stdin.readline().rstrip("\n") if command == "set" else None)


def pam_check(path):
    """pam_exec's side: the user from PAM_USER, which must be the user running this (a PIN never opens anything for another
    user, and the store answers only for the uid of the process that connects); the PIN from stdin, as expose_authtok writes it
    (ending in a NUL)."""
    if os.environ.get("PAM_TYPE", "auth") != "auth":
        return 1
    try:
        user = pwd.getpwnam(os.environ["PAM_USER"]) if os.environ.get("PAM_USER") else pwd.getpwuid(os.getuid())
    except KeyError:
        return 1
    if user.pw_uid != os.getuid():
        return 1
    pin = sys.stdin.buffer.read(64).split(b"\0", 1)[0].decode(errors="replace").rstrip("\n")
    answer = ask(path, {"op": "check", "pin": pin})
    return 0 if answer is not None and answer.get("ok") is True else 1


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    path, state = SOCKET, None
    while args[:1] in (["--socket"], ["--state"]) and len(args) >= 2:
        if args[0] == "--socket":
            path = args[1]
        else:
            state = Path(args[1])
        args = args[2:]
    command = args[0] if args else ""
    if command == "check":
        return pam_check(path)
    state = state or default_state()
    if command == "status":
        service = args[2] if args[1:2] == ["--service"] and len(args) >= 3 else None
        found = status(path, state, service)
        if found is None:
            print("flow-lock-pin: the PIN store did not answer", file=sys.stderr)
            return NO_ANSWER
        print(json.dumps(found))
        return DONE
    if command in ("set", "clear", "reset"):
        password, pin = read_secrets(command)
        if command == "set" and pin is None:
            return BAD_PIN
        request = {"op": command, "password": password}
        if command == "set":
            request["pin"] = pin
        code = change(path, state, request)
        if code != DONE and sys.stdin.isatty():
            print({NO_ANSWER: "The PIN store did not answer.", BAD_PIN: "A PIN has 4 to 12 digits.",
                   WRONG_PASSWORD: "Wrong password."}[code], file=sys.stderr)
        return code
    print(__doc__.split("\n\n")[2], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
