"""A PIN store of the test's own (session/lock_pin_store.py; docs/engineering/ADR-0018-lock-pin-root-store.md), for the guest's
smokes: run as root with ``sudo -n``, by ``systemd-socket-activate --inetd --accept`` (one process per connection, as the shipped
flow-lock-pin.socket with Accept=yes), on a socket and a store folder in the test's work folder, with a test password service
(a ``flow-lock-test`` one, whose pam_exec script accepts the test's token). The code it runs is a root-owned copy, so nothing the
user can write runs as root. ``stop`` ends it by its PID and deletes all of it.

Also, for the installed runs: planting a test PIN's hash into the shipped store (which only root may write), and deleting only the
files the test made there.
"""

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

SHIPPED_STORE = Path("/var/lib/flow-lock-pin")
SHIPPED_SOCKET = Path("/run/flow-lock-pin.sock")


def sudo(*args, input=None, check=True):
    done = subprocess.run(["sudo", "-n", *map(str, args)], input=input, text=True, capture_output=True, timeout=30)
    if check and done.returncode:
        raise RuntimeError(f"sudo {' '.join(map(str, args))} exited {done.returncode}: {done.stderr.strip()[-300:]}")
    return done


def libpam():
    """Linux-PAM's library, beside the modules that /etc/pam.d/login names."""
    modules = re.search(r"(/nix/store/[^ ]+)/lib/security/pam_unix\.so", Path("/etc/pam.d/login").read_text())
    if not modules:
        raise RuntimeError("cannot find Linux-PAM in /etc/pam.d/login")
    path = Path(modules.group(1)) / "lib" / "libpam.so.0"
    if not path.exists():
        raise RuntimeError(f"no {path}")
    return path


def root_file(path):
    """(owner, mode as octal text, sha256) of a file only root may read."""
    owner, mode = sudo("stat", "-c", "%U %a", path).stdout.split()
    digest = sudo("sha256sum", path).stdout.split()[0]
    return owner, mode, digest


def root_exists(path):
    return sudo("test", "-e", path, check=False).returncode == 0


def plant(store, uid, stored_line):
    """Writes a hash line as root, mode 600 (the store's own way of writing it, without the password check)."""
    sudo("sh", "-c", 'umask 077 && cat > "$1"', "sh", Path(store) / str(uid), input=stored_line)


def user_cannot_touch(store, uid):
    """Problems, if this (unprivileged) process can list the store, read or write the PIN's file, or make a file in it."""
    problems = []
    attempts = [("list the store", lambda: os.listdir(store)),
                ("read the hash", lambda: open(Path(store) / str(uid)).close()),
                ("write the hash", lambda: open(Path(store) / str(uid), "a").close()),
                ("write the count", lambda: open(Path(store) / f"{uid}.failures", "w").close()),
                ("make a file", lambda: open(Path(store) / f"{uid}.planted", "x").close())]
    for what, attempt in attempts:
        try:
            attempt()
        except PermissionError:
            continue
        except OSError as error:
            problems.append(f"{what}: {type(error).__name__} {error}, not a refusal")
            continue
        problems.append(f"{what}: allowed")
    return problems


class TestStore:
    def __init__(self, work, code, password_service, python=None):
        self.work = Path(work)
        self.code_source = Path(code) / "lock_pin_store.py"
        self.password_service = password_service
        if not password_service.startswith("flow-lock-test"):
            raise ValueError("a test store takes a flow-lock-test password service only")
        self.python = python or shutil.which("python3")
        self.store = self.work / "pin-store"
        self.code = self.work / "pin-store-code"
        self.socket = self.work / "pin.sock"
        self.pidfile = self.work / "pin-store.pid"
        self.log = self.work / "pin-store.log"
        self.pid = None
        self.process = None

    def start(self):
        for path in (self.store, self.code, self.socket):
            if os.path.lexists(path):
                raise RuntimeError(f"{path} exists already: another run's? Not touching it")
        sudo("install", "-d", "-m", "700", "-o", "root", "-g", "root", self.store)
        sudo("install", "-d", "-m", "755", "-o", "root", "-g", "root", self.code)
        sudo("install", "-m", "644", "-o", "root", "-g", "root", self.code_source, self.code / "lock_pin_store.py")
        activate = shutil.which("systemd-socket-activate")
        # The PID is the activator's (exec). The socket is made 666 below, as the shipped one is, so that the user may connect.
        script = ('echo $$ > "$1"; exec "$2" --inetd --accept -l "$3" -E PYTHONPATH="$4" "$5" -S -P -m lock_pin_store '
                  '--libpam "$6" --store "$7" --password-service "$8"')
        self.process = subprocess.Popen(["sudo", "-n", "sh", "-c", script, "sh", str(self.pidfile), activate, str(self.socket),
                                         str(self.code), self.python, str(libpam()), str(self.store), self.password_service],
                                        stdin=subprocess.DEVNULL, stdout=open(self.log, "a"), stderr=subprocess.STDOUT)
        end = time.monotonic() + 10
        while time.monotonic() < end and not (self.socket.exists() and self.pidfile.exists() and self.pidfile.read_text().strip()):
            if self.process.poll() is not None:
                raise RuntimeError(f"the test store exited {self.process.returncode}: {self.log.read_text()[-300:]}")
            time.sleep(0.1)
        if not self.socket.exists():
            raise RuntimeError(f"the test store made no socket: {self.log.read_text()[-300:]}")
        self.pid = int(self.pidfile.read_text())
        # sudo's umask wins over the script's: the socket comes up 644, which the user can't connect to.
        sudo("chmod", "666", self.socket)

    def running(self):
        return self.pid is not None and sudo("kill", "-0", self.pid, check=False).returncode == 0

    def stop(self):
        """Ends the activator by its PID (never by a pattern), waits for it and its connections to go, and deletes it all."""
        if self.pid is not None:
            sudo("kill", self.pid, check=False)
            end = time.monotonic() + 10
            while time.monotonic() < end and self.running():
                time.sleep(0.1)
            if self.running():
                sudo("kill", "-KILL", self.pid, check=False)
            self.pid = None
        if self.process is not None:
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
            self.process = None
        # A connection's process exits after one request, 5 s at most without one: none outlives the store's folder below.
        left = subprocess.run(["pgrep", "-f", "-x", f".* -m lock_pin_store .*--store {re.escape(str(self.store))} .*"],
                              capture_output=True, text=True).stdout.split()
        for pid in left:
            sudo("kill", pid, check=False)
        for path in (self.store, self.code, self.socket, self.pidfile):
            if os.path.lexists(path) or root_exists(path):
                sudo("rm", "-rf", path, check=False)

    def hash_file(self, uid=None):
        return self.store / str(os.getuid() if uid is None else uid)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()
