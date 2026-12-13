#!/usr/bin/env python3
r"""Flow's lock screen (session/lock.qml, supervised by flow-lock, session/flow_lock.py; ADR-0015) in the test guest's Niri.

It locks the real session, so it never types a real password: it installs a PAM service of its own,
``/etc/pam.d/flow-lock-test`` (``sudo -n``, guest only), whose ``pam_exec`` script accepts one token the test generates into its
work folder, and starts every lock with ``FLOW_LOCK_TEST_PAM_SERVICE=flow-lock-test``. The service, the script and the token are
deleted at the end. Whatever happens, it ends with the session unlocked: it stops the supervisors and locks it started (by their
exact PIDs), and if Niri still reports the session locked, it runs ``tests/flow_lock_escape.qml``, a client that takes the dead lock
over and unlocks it (no password). If even that fails, it says so loudly.

Groups (``--only`` picks some; each is a full lock and unlock):

- ``main``: ``flow-lock``; Niri reports the session locked (logind's LockedHint, which Niri sets) and the lock says it is secure,
  with the test's PAM service; a lock surface on every enabled output, by name; each shows the time, the date, the user's name,
  the keyboard layout (Niri's) and the network as NetworkManager sees the real wired link, and nothing else (every text on every
  surface is accounted for, so no window title, app name or notification can be there); a second output switched on while
  locked gets a surface with the time, and its screen shows the lock's colour, not Niri's red of a dead lock; a notification
  (taken by the session's notification server) shows nowhere: not on any surface and not in the screen's top band; a wrong
  token says "Wrong password" and stays locked; SIGTERM to the lock, then SIGKILL: Niri reports the session locked at every
  sample until the supervisor's new lock (a new PID) is secure again; the right token unlocks: the supervisor exits 0 and Niri
  reports the session unlocked.
- ``crash``: SIGSEGV to a fresh lock: as above, the session stays locked and the supervisor's new lock is secure (a fresh
  supervisor, since three exits within a minute hand over to swaylock); no core of the crashed lock is kept; Quickshell's crash
  handler left no report and no word in the lock's log; the token unlocks.
- ``false-exit``: a lock.qml that exits 0 after the right token without asking Niri to unlock: the supervisor sees logind still
  reporting the session locked and starts a new lock, which is secure; the session stays locked. Escape route.
- ``pam-missing``: the lock's PAM service missing from /etc/pam.d (a test name with no file): swaylock within 3 s. Escape route.
- ``daemon``: ``flow-lock -f`` returns 0, and at that moment Niri already reports the session locked; a second ``flow-lock`` and
  a second ``flow-lock -f`` return 0 and start no lock; the token unlocks and the background supervisor ends.
- ``search`` (``--installed``): Search's *Lock screen* (``flow-search --open command lock``) returns once locked, with Flow's lock.
- ``lock-session``: the session's swayidle swapped (through Niri) for the system's swayidle command running the flow-lock under
  test with the test's variable; ``loginctl lock-session`` locks with Flow's lock; the original swayidle is started again.
- ``pam-name``: a test variable that does not start with flow-lock-test (``login``) is ignored: the lock uses ``flow-lock``. That
  lock needs the real password, so it ends by the escape route. On a build without ``/etc/pam.d/flow-lock`` (a checkout run on
  main's build) the test's service stands in for it during the group, so the lock's own rule is checked there too.
- ``battery``: the lock against a mocked UPower on a private bus (``DBUS_SYSTEM_BUS_ADDRESS``; NetworkManager is not on that bus,
  so the network is not shown in this group): discharging at 15% reads "Battery 15% · low" in the theme's warning colour, 4%
  "Battery 4% · critically low" in its danger colour, charging at 50% "Battery 50% · charging" in neither; screenshots at Low in
  the dark and the light appearance (``floe-appearance.ini`` in a test config folder); with FLOW_BATTERY_LOW=30 and
  FLOW_BATTERY_CRITICAL=10 (a machine's own UPower thresholds, as the wrapper exports them), 25% low and 10% critically low;
  with a pair it must not take (10 and 30, or ``x`` and 5) it falls back to 20 and 5: 15% low.
- ``fallback``: lock.qml with a syntax error, with a missing module (both: swaylock within 3 s, "at once"), and one that never
  locks (swaylock after the 5 s limit): each time Niri reports the session locked and the supervisor's child is swaylock, not
  Quickshell. It ends by the escape route: stop the supervisor, kill swaylock (both by PID), take the dead lock over.
- ``storm``: the lock killed three times within a minute: swaylock takes over. Escape route as above.
- ``pin`` (the lock's PIN, ADR-0017, ADR-0018): a PIN store of the test's own (tests/pin_store.py: the wrapper's lock_pin_store,
  copied for root, run as root by systemd-socket-activate on a socket and store in the work folder, with the token's service as
  its password service), and a PIN service of the test's own, ``/etc/pam.d/flow-lock-test-pin``, whose ``pam_exec`` runs the
  lock's own checker (``lock_pin``, from the wrapper's PYTHONPATH) against that store, which holds a random test PIN set with the
  token as the password; the lock gets them through FLOW_LOCK_TEST_PIN_SERVICE, FLOW_LOCK_TEST_PIN_SOCKET and
  FLOW_LOCK_TEST_PIN_STATE. The hash is root's, mode 600. Without the password nothing changes (``pin.no-password``): ``set`` with
  the PIN alone (ADR-0017's one-liner) or a wrong password, ``reset`` and ``clear`` with a wrong or no password all fail and leave
  the hash and the count as they were; a refused password takes 2 s; the user can't list the store, read or write the hash or the
  count, or make a file in it. A real password (``pin.real-password``): a throwaway account (``useradd``, a random password by
  ``chpasswd``, deleted at the end with its files) sets a PIN with its password through a second test store, whose password
  service is a copy of the shipped flow-lock-pin-password (pam_unix) under a flow-lock-test name; a wrong password changes
  nothing; it clears the PIN with its password; once the account has expired, its right password is refused. In the dark and
  the light appearance:
  the lock asks for the PIN, with the number pad and "Use password instead" on every surface; a wrong PIN pressed on the pad
  with the pointer says "Wrong PIN · 4 tries left" and stays locked; the right PIN pressed on the pad unlocks, and the count is
  back to 0. Then, in each appearance, five wrong PINs typed: the lock turns the PIN off ("PIN turned off after 5 wrong
  tries..."), asks for the password with no pad and no "Use PIN", and the right PIN is refused by the checker; the password token
  unlocks, handing the token to the store, and the count is back to 0. "Use password instead" shows the password field and "Use PIN"; "Use PIN" brings the pad
  back; in password mode the PIN is a wrong password; the token unlocks. Three digits and OK say "A PIN has 4 to 12 digits" and
  count no try; four digits then letters typed in PIN mode (a password from habit) go to the password check, not the PIN's. A PIN set whose service is missing from /etc/pam.d (a
  rollback): the password, with no pad and no "Use PIN". A test PIN service that does not start with
  flow-lock-test (``login``) is ignored, and so is the test state folder with it: the lock asks flow-lock-pin about the user's
  own state, which holds no PIN.
- ``pin-installed`` (``--installed``): the shipped flow-lock-pin PAM service and the shipped store (/run/flow-lock-pin.sock,
  /var/lib/flow-lock-pin), with a test PIN's hash planted there by root (``sudo -n``: the test has no password to give; refused if
  the user has a PIN; the files it made are deleted at the end). The socket is root's, mode 666, the store root's, mode 700, and
  flow-lock-pin-password is installed. The installed ``flow-lock-pin``: ``set`` with the PIN alone or a wrong password, and
  ``clear`` with a wrong one, fail, after 2 s for a wrong password, and leave the hash as it was; the user can't list the store or
  touch its files. The same throwaway-account steps as ``pin.real-password``, with the installed ``flow-lock-pin`` and the shipped
  store and password service. The lock asks for the PIN; a wrong one is refused after the service's delay of a second and says 4 tries
  left; ``flow-lock-pin reset`` with a wrong password then fails and the count stays 1; the right PIN, pressed on the pad,
  unlocks, and the count is 0.

Run it over ssh: the locks keep the ssh session's ``XDG_SESSION_ID``, which must not be the graphical session's (the
preflight checks), so flow-lock has to find the graphical session itself. Arguments: ``--lock PATH`` the flow-lock wrapper to test (default: the one on PATH, the installed one), ``--work DIR`` (a folder of
the test's own), ``--shots DIR``, ``--only GROUPS``, ``--installed``. The battery group needs ``FLOW_DBUSMOCK_PYTHON`` and
``FLOW_DBUSMOCK_PYTHONPATH`` (tests/run_flow_lock_smoke.sh sets them). Run it with the screen lock held.
"""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ESCAPE = HERE / "flow_lock_escape.qml"
SERVICE = "flow-lock-test"
# Seconds from flow-lock's start to a secure lock, at most. before-sleep waits for it under logind's InhibitDelayMaxSec (20 s
# in Flow, 5 s by default); the guest takes well under a second.
LOCK_BOUND = 3.0
PAM_FILE = Path("/etc/pam.d") / SERVICE
FLOW_LOCK_PAM = Path("/etc/pam.d/flow-lock")
CRASH_REPORTS = Path.home() / ".cache/quickshell/crashes"
UPOWER = "org.freedesktop.UPower"
DISPLAY = "/org/freedesktop/UPower/devices/DisplayDevice"
STATES = {"charging": 1, "discharging": 2}
SECOND = "/sys/class/drm/card1-Virtual-2"
PIN_SERVICE = "flow-lock-test-pin"
PIN_PAM_FILE = Path("/etc/pam.d") / PIN_SERVICE
KEYPAD = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"]
sys.path.insert(0, str(HERE))


def proc_cgroup(pid):
    try:
        return Path(f"/proc/{pid}/cgroup").read_text().strip().split("::", 1)[-1]
    except OSError:
        return ""


class Failed(RuntimeError):
    pass


def run(*args, check=True, timeout=20, env=None, input=None):
    done = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=env, input=input)
    if check and done.returncode:
        raise Failed(f"{' '.join(args)} exited {done.returncode}: {done.stderr.strip()[-500:]}")
    return done


def wait_for(test, label, timeout=15, pause=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise Failed(f"Timed out waiting for {label() if callable(label) else label}")


def cmdline(pid):
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
    except OSError:
        return ""


def kind(pid):
    """What a process runs, by its argv[0] ("quickshell", "swaylock", ...): Nix's wrappers keep argv[0] as the program's
    name, while /proc's comm names the wrapped binary."""
    argv0 = cmdline(pid).split(" ", 1)[0]
    return os.path.basename(argv0).lstrip(".").removesuffix("-wrapped")


def kill(pid, sig):
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass


def children(pid):
    out = run("pgrep", "-P", str(pid), check=False).stdout
    return [int(p) for p in out.split()]


def ppm_pixels(data):
    """(width, height, rgb bytes) of a binary PPM (grim -t ppm)."""
    fields, pos = [], 0
    while len(fields) < 4:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            pos = data.index(b"\n", pos) + 1
            continue
        end = pos
        while not data[end:end + 1].isspace():
            end += 1
        fields.append(data[pos:end])
        pos = end
    if fields[0] != b"P6" or fields[3] != b"255":
        raise Failed(f"grim's PPM is not 8-bit P6: {fields}")
    return int(fields[1]), int(fields[2]), data[pos + 1:]


def hex_rgb(color):
    color = color.lstrip("#")[-6:]
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


class Smoke:
    def __init__(self, args):
        self.args = args
        self.work = Path(args.work).resolve()
        self.shots = Path(args.shots).resolve() if args.shots else None
        self.lock = shutil.which(args.lock) if "/" not in args.lock else str(Path(args.lock).resolve())
        if not self.lock:
            raise Failed(f"no flow-lock at {args.lock}")
        wrapper = Path(self.lock).read_text()
        qml = re.search(r"--qml (\S+)", wrapper)
        if not qml:
            raise Failed(f"{self.lock} names no --qml: not a flow-lock wrapper")
        self.qml = qml.group(1)
        self.wrapper = wrapper
        # The lock's Python, for the PIN's checker (lock_pin) as the lock under test has it.
        python_path = re.search(r'export PYTHONPATH="([^"]+)"', wrapper)
        python = re.search(r"exec (\S+) -S -P -m flow_lock", wrapper)
        self.python = (python.group(1), python_path.group(1)) if python and python_path else None
        self.pin_state = self.work / "pin-state"  # ADR-0017's old folder, which the lock ignores
        self.pin_store = None  # tests/pin_store.py's TestStore, while pin runs
        self.planted = []  # files of the shipped store that pin-installed made
        self.right_pin = "".join(secrets.choice("0123456789") for _ in range(6))
        self.wrong_pin = str((int(self.right_pin) + 1 + secrets.randbelow(999998)) % 1000000).zfill(6)
        self.pin_pam = False
        self.pointer = None
        self.runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        self.session = run("loginctl", "show-user", os.environ.get("USER", "floe"), "-p", "Display", "--value").stdout.strip()
        self.steps = []
        self.supervisors = set()  # every flow-lock supervisor this test started or saw
        self.locks = set()  # every lock process (quickshell, swaylock) seen under them
        self.token = secrets.token_hex(12)
        self.nonce = secrets.token_hex(4)
        self.second_was = None
        self.bus = self.mock = None
        self.restore_idle = None
        self.leds = {}  # capslock LEDs the test set, with their values before
        self.stand_in_pam = False  # pam-name wrote a stand-in /etc/pam.d/flow-lock (a build without one)
        self.pam_config = ""
        self.reports_before = None  # Quickshell's crash reports before the crash group (a mutant with its handler on adds one)
        self.crashed = []  # locks this test crashed: systemd-coredump keeps their cores, which the test removes

    # ---- reporting ------------------------------------------------------------------------------------------------------
    def step(self, name, detail=""):
        self.steps.append(f"{name}: {detail}" if detail else name)
        print(f"ok {name}{': ' + detail if detail else ''}", flush=True)

    def fail(self, name, detail):
        raise Failed(f"{name}: {detail}")

    # ---- the session ----------------------------------------------------------------------------------------------------
    def locked_hint(self):
        return run("loginctl", "show-session", self.session, "-p", "LockedHint", "--value").stdout.strip() == "yes"

    def niri_events(self, since, expect=None):
        """Niri's own log of the session lock since `since` (an epoch time): "lock", "replace" (a dead lock taken over),
        "unlock" and "refuse", in order. The journal lags Niri by up to a second or so: with `expect`, it waits up to 5 s for
        that event, then 1 s more for anything after it."""
        if expect:
            wait_for(lambda: expect in self.read_niri_events(since), f"Niri to log {expect!r}", timeout=5, pause=0.2)
            time.sleep(1)
        return self.read_niri_events(since)

    def read_niri_events(self, since):
        out = run("journalctl", "--user", "-u", "niri.service", "--since", f"@{since:.6f}", "-o", "cat", "--no-pager").stdout
        names = {"locking session (replacing existing dead lock)": "replace", "locking session": "lock",
                 "unlocking session": "unlock", "refusing lock": "refuse"}
        events = []
        for line in re.sub(r"\x1b\[[0-9;]*m", "", out).splitlines():  # Niri colours its log, also in the journal
            found = re.search(r"niri::niri: (locking session \(replacing existing dead lock\)|locking session|unlocking session|refusing lock)", line)
            if found:
                events.append(names[found.group(1)])
        return events

    def outputs(self):
        outputs = json.loads(run("niri", "msg", "-j", "outputs").stdout)
        return sorted(name for name, output in outputs.items() if output.get("logical"))

    def second(self, on):
        status = Path(SECOND) / "status"
        if not status.exists():
            raise Failed(f"no {status}: the guest's second output is needed")
        run("sudo", "-n", "tee", str(status), input="on" if on else "off")
        run("sudo", "-n", "udevadm", "trigger", "--action=change", "/sys/class/drm/card1")
        wait_for(lambda: ("Virtual-2" in self.outputs()) == on, f"Virtual-2 to be {'on' if on else 'off'}")

    def shot(self, output=None):
        args = ["grim", "-t", "ppm", *(["-o", output] if output else []), "-"]
        return ppm_pixels(subprocess.run(args, stdout=subprocess.PIPE, timeout=20, check=True).stdout)

    def save_shot(self, name):
        if self.shots:
            self.shots.mkdir(parents=True, exist_ok=True)
            run("grim", str(self.shots / name))

    # ---- the test PAM service -------------------------------------------------------------------------------------------
    def install_pam(self):
        if PAM_FILE.exists():
            raise Failed(f"{PAM_FILE} exists already: another run's? Not touching it")
        modules = re.search(r"(/nix/store/[^ ]+/lib/security)/pam_unix\.so", Path("/etc/pam.d/login").read_text())
        if not modules:
            raise Failed("cannot find Linux-PAM's modules in /etc/pam.d/login")
        pam = self.work / "pam"
        pam.mkdir(mode=0o700, exist_ok=True)
        token = pam / "token"
        token.write_text(self.token)
        token.chmod(0o600)
        tools = {name: shutil.which(name) for name in ("cat", "head", "tr")}
        script = pam / "check-token"
        # pam_exec runs it with an empty environment, so every program by its path.
        script.write_text(f"""#!/bin/sh
# Test-only (tests/niri_flow_lock_smoke.py): accepts exactly the token in {token}, nothing else.
expected=$({tools['cat']} {token}) || exit 1
[ -n "$expected" ] || exit 1
typed=$({tools['head']} -c 512 | {tools['tr']} -d '\\000\\n')
[ "$typed" = "$expected" ]
""")
        script.chmod(0o700)
        # pam_exec returns a system error, not an authentication failure, when the script fails: pam_deny then makes a wrong
        # token an ordinary failure ("Wrong password").
        lib = modules.group(1)
        config = (f"# Test-only, from tests/niri_flow_lock_smoke.py in {self.work}; deleted when it ends.\n"
                  f"auth [success=done default=ignore] {lib}/pam_exec.so expose_authtok quiet {script}\n"
                  f"auth required {lib}/pam_deny.so\n"
                  f"account required {lib}/pam_permit.so\n")
        run("sudo", "-n", "tee", str(PAM_FILE), input=config)
        self.pam_config = config
        self.step("pam", f"{PAM_FILE} installed, token in {token}")

    def remove_pam(self):
        run("sudo", "-n", "rm", "-f", str(PAM_FILE), check=False)
        if self.pin_pam:
            run("sudo", "-n", "rm", "-f", str(PIN_PAM_FILE), check=False)
            self.pin_pam = False
        if self.pin_store is not None:
            self.pin_store.stop()
            self.pin_store = None
        if self.stand_in_pam:
            # Only the stand-in this run wrote (pam-name, a build without Flow's lock); a shipped one is never touched.
            run("sudo", "-n", "rm", "-f", str(FLOW_LOCK_PAM), check=False)
            self.stand_in_pam = False
        shutil.rmtree(self.work / "pam", ignore_errors=True)

    # ---- running a lock -------------------------------------------------------------------------------------------------
    def env(self, light=False, test_service=SERVICE, system_bus=None, pin_service=None, pin_state=None):
        config = self.work / ("config-light" if light else "config-dark")
        config.mkdir(exist_ok=True)
        (config / "floe-appearance.ini").write_text(f"[General]\nlightMode={'true' if light else 'false'}\nreduceMotion=false\n")
        # XDG_SESSION_ID stays the ssh session's (the test runs in a session of its own): flow-lock finds the graphical session,
        # whose LockedHint Niri sets, from logind, as it must when Search's Lock runs it from a shell with a stale id.
        env = dict(os.environ, XDG_CONFIG_HOME=str(config), FLOW_LOCK_TEST_PAM_SERVICE=test_service, FLOW_LOCK_TEST_RUN=self.nonce)
        if system_bus:
            env["DBUS_SYSTEM_BUS_ADDRESS"] = system_bus
        if pin_service:
            env["FLOW_LOCK_TEST_PIN_SERVICE"] = pin_service
            env["FLOW_LOCK_TEST_PIN_STATE"] = str(pin_state or self.pin_state)
            if self.pin_store is not None:
                env["FLOW_LOCK_TEST_PIN_SOCKET"] = str(self.pin_store.socket)
        return env

    def start(self, *args, lock=None, **env):
        log = open(self.work / "lock.log", "a")
        log.write(f"\n==== {' '.join([lock or self.lock, *args])} at {time.strftime('%H:%M:%S')}\n")
        log.flush()
        process = subprocess.Popen([lock or self.lock, *args], env=self.env(**env), stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT)
        self.supervisors.add(process.pid)
        return process

    def marker_supervisor(self):
        """The supervisor the marker names, if it is a live one: a supervisor stopped by SIGTERM (as the escape does) leaves
        its marker behind, which the next flow-lock removes."""
        try:
            pid = int((self.runtime / "flow-lock.locked").read_text().split()[0])
        except (OSError, ValueError, IndexError):
            return None
        if " -m flow_lock " not in cmdline(pid):
            return None
        self.supervisors.add(pid)
        return pid

    def lock_child(self, supervisor, name="quickshell"):
        found = None
        for pid in children(supervisor):
            if kind(pid) in ("quickshell", "swaylock"):
                self.locks.add(pid)
                if kind(pid) == name:
                    found = pid
        return found

    def state(self, pid):
        try:
            out = run("quickshell", "ipc", "--pid", str(pid), "call", "lock", "state", check=False, timeout=10).stdout
            return json.loads(out) if out.strip().startswith("{") else None
        except (subprocess.SubprocessError, ValueError):
            return None

    def secure_lock(self, supervisor, label, old=None):
        """The supervisor's lock (not `old`), once it reports secure and Niri reports the session locked: (pid, state)."""
        def ready():
            pid = self.lock_child(supervisor)
            if not pid or pid == old:
                return None
            state = self.state(pid)
            return (pid, state) if state and state["secure"] and state["locked"] and self.locked_hint() else None
        pid, state = wait_for(ready, f"{label}: a secure Flow lock under supervisor {supervisor}", timeout=20)
        # In the desktop's slice, where systemd-oomd never closes it (ADR-0019), whoever started it.
        scope = f"/session.slice/flow-lock-{supervisor}.scope"
        where = {name: proc_cgroup(p) for name, p in (("supervisor", supervisor), ("lock", pid))}
        if not all(c.endswith(scope) for c in where.values()):
            self.fail(f"{label}.slice", f"the supervisor and its lock are not in {scope}: {where}")
        self.step(f"{label}.slice", f"the supervisor and its lock run in {scope}")
        return pid, state

    def type_token(self, token):
        run("wtype", token)
        time.sleep(0.2)
        run("wtype", "-k", "Return")

    def unlock(self, process, supervisor, label):
        self.type_token(self.token)
        def ended():
            return process.poll() is not None if process is not None else "flow_lock" not in cmdline(supervisor)
        wait_for(ended, f"{label}: the supervisor to end after the right token", timeout=15)
        if process is not None and process.returncode != 0:
            self.fail(label, f"the supervisor exited {process.returncode} after the right token")
        wait_for(lambda: not self.locked_hint(), f"{label}: Niri to report the session unlocked", timeout=5)

    # ---- the way out ----------------------------------------------------------------------------------------------------
    def tagged(self):
        """Every process of this run (FLOW_LOCK_TEST_RUN, which every supervisor the test starts carries and passes on to its
        locks) that is a supervisor or a lock: found even when the test never learned its PID (a daemonized supervisor that
        returned before writing its marker)."""
        tag = f"FLOW_LOCK_TEST_RUN={self.nonce}".encode()
        found = []
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                if tag in (entry / "environ").read_bytes().split(b"\0"):
                    found.append(int(entry.name))
            except OSError:
                continue
        return found

    def stop_everything(self):
        """Stops this run's supervisors, then its locks, until none is left: a supervisor may start a lock in between."""
        for _ in range(5):
            for pid in self.tagged():
                if "flow_lock" in cmdline(pid):
                    self.supervisors.add(pid)
                elif kind(pid) in ("quickshell", "swaylock"):
                    self.locks.add(pid)
            live = [pid for pid in self.supervisors if "flow_lock" in cmdline(pid)]
            for pid in live:
                self.locks.update(child for child in children(pid) if kind(child) in ("quickshell", "swaylock"))
                kill(pid, signal.SIGTERM)
            time.sleep(0.2)
            locks = [pid for pid in self.locks if kind(pid) in ("quickshell", "swaylock")]
            for pid in locks:
                kill(pid, signal.SIGKILL)
            time.sleep(0.5)
            if not live and not locks:
                return

    def escape(self, label):
        """Stops this test's supervisors and locks, then takes the dead lock over and unlocks it: no password."""
        self.stop_everything()
        if not self.locked_hint():
            return
        for attempt in range(3):
            self.stop_everything()
            code = subprocess.run(["quickshell", "-p", str(ESCAPE)], env=dict(os.environ, QS_DISABLE_CRASH_HANDLER="1"),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode
            time.sleep(0.5)
            if not self.locked_hint():
                self.step(f"{label}.escape", f"the dead lock was taken over and unlocked (attempt {attempt + 1}, exit {code})")
                return
        raise Failed("THE GUEST IS STILL LOCKED after three escapes: unlock it by hand (tests/flow_lock_escape.qml)")

    def stop_leftovers(self):
        """Nothing of this run may outlive it: a lock, a supervisor, or a child of either (Quickshell's crash reporter, in a
        mutant with the crash handler on, lives on after its lock)."""
        left = {pid: cmdline(pid).strip()[:120] for pid in self.tagged()}
        for pid in left:
            kill(pid, signal.SIGKILL)
        if left:
            raise Failed(f"processes of this run outlived it (stopped now): {left}")

    def stop_mock(self):
        for child in (self.mock, self.bus):
            if child and child.poll() is None:
                child.terminate()

    def second_off(self):
        if self.second_was is False and "Virtual-2" in self.outputs():
            self.second(False)

    def cores(self, pid):
        return run("sudo", "-n", "find", "/var/lib/systemd/coredump", "-name", f"core.*.{pid}.*", check=False).stdout.split()

    def remove_cores(self):
        """A core of a lock this test crashed (only if core dumps were not off, as in a mutant) is the test's: removed."""
        for pid in self.crashed:
            run("sudo", "-n", "find", "/var/lib/systemd/coredump", "-name", f"core.*.{pid}.*", "-delete", check=False)
        if self.reports_before is not None and CRASH_REPORTS.is_dir():
            for report in set(CRASH_REPORTS.glob("*")) - self.reports_before:
                shutil.rmtree(report, ignore_errors=True)

    # ---- what a lock shows ----------------------------------------------------------------------------------------------
    def expected_network(self):
        devices = run("nmcli", "-t", "-f", "TYPE,STATE", "device", check=False).stdout.splitlines()
        if any(line.startswith("ethernet:connected") for line in devices):
            return "Ethernet"
        if any(line.startswith("wifi:connected") for line in devices):
            return "Wi-Fi"
        return "Offline"

    def user_name(self):
        login = os.environ.get("USER", "floe")
        full = run("getent", "passwd", login).stdout.split(":")[4].split(",")[0].strip()
        return full or login

    def layout(self):
        layouts = json.loads(run("niri", "msg", "-j", "keyboard-layouts").stdout)
        return layouts["names"][layouts["current_idx"]]

    def check_texts(self, label, state, allowed_extra=()):
        """Every text on every surface is one the lock is meant to show."""
        name, layout, network = self.user_name(), self.layout(), state["network"]
        for surface in state["surfaces"]:
            texts = [t["text"] for t in surface["texts"]]
            if not any(re.fullmatch(r"\d{1,2}:\d{2}(\s?[AP]M)?", t) for t in texts):
                self.fail(label, f"{surface['screen']} shows no time: {texts}")
            if not any(re.match(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) \d{1,2} \w+$", t) for t in texts):
                self.fail(label, f"{surface['screen']} shows no date: {texts}")
            pin = state.get("pin") or {}
            entry = "PIN" if pin.get("mode") else "Password"
            pad = KEYPAD + ["Use password instead"] if pin.get("mode") else ["Use PIN"] if pin.get("available") else []
            for expected in (name, f"Keyboard: {layout}", entry, *pad):
                if expected not in texts:
                    self.fail(label, f"{surface['screen']} does not show {expected!r}: {texts}")
            if network and network not in texts:
                self.fail(label, f"{surface['screen']} does not show the network {network!r}: {texts}")
            if state["battery"] and state["battery"] not in texts:
                self.fail(label, f"{surface['screen']} does not show the battery {state['battery']!r}: {texts}")
            known = {name, f"Keyboard: {layout}", entry, "Checking…", network, state["battery"], state["message"],
                     "Caps Lock is on", *pad, *allowed_extra}
            others = [t for t in texts if t not in known and not re.fullmatch(r"\d{1,2}:\d{2}(\s?[AP]M)?", t)
                      and not re.match(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) \d{1,2} \w+$", t)]
            if others:
                self.fail(label, f"{surface['screen']} shows text the lock should not: {others}")

    def check_surfaces(self, label, state):
        screens = sorted(s["screen"] for s in state["surfaces"])
        outputs = self.outputs()
        if screens != outputs:
            self.fail(label, f"lock surfaces on {screens}, outputs {outputs}")
        return screens

    # ---- groups ---------------------------------------------------------------------------------------------------------
    def group_main(self):
        expected_network = self.expected_network()
        started = time.monotonic()
        process = self.start()
        pid, state = self.secure_lock(process.pid, "main")
        took = time.monotonic() - started
        if took > LOCK_BOUND:
            self.fail("main.locks", f"the lock was secure only {took:.1f} s after flow-lock started (limit {LOCK_BOUND:g} s)")
        self.step("main.locks", f"Niri reports the session locked {took:.1f} s after flow-lock started; "
                                f"lock {pid} secure, PAM service {state['pam_service']}")
        if state["pam_service"] != SERVICE:
            self.fail("main.locks", f"the lock uses PAM service {state['pam_service']!r}, not the test's")
        screens = self.check_surfaces("main.surfaces", state)
        self.step("main.surfaces", f"a lock surface on each output: {screens}")
        # Quickshell's NetworkManager client answers a moment after the lock starts: it can still read Offline at first.
        try:
            state = wait_for(lambda: (s := self.state(pid)) and s["network"].startswith(expected_network) and s,
                             "the network", timeout=5, pause=0.2)
        except Failed:
            self.fail("main.shows", f"network {(self.state(pid) or {}).get('network')!r}, NetworkManager says {expected_network}")
        self.check_texts("main.shows", state)
        self.step("main.shows", f"time, date, {self.user_name()!r}, 'Keyboard: {self.layout()}', network {state['network']!r}; "
                                f"battery {state['battery'] or 'hidden (no laptop battery)'}; no other text")
        self.save_shot("dark.png")

        # A second output while locked.
        self.second_was = "Virtual-2" in self.outputs()
        if not self.second_was:
            self.second(True)
        state = wait_for(lambda: (s := self.state(pid)) and len(s["surfaces"]) == len(self.outputs()) and s,
                         "a lock surface on the new output")
        self.check_surfaces("main.hotplug", state)
        self.check_texts("main.hotplug", state)
        time.sleep(0.5)
        width, height, pixels = self.shot("Virtual-2")
        corner = tuple(pixels[(10 * width + 10) * 3:(10 * width + 10) * 3 + 3])
        if corner != hex_rgb(state["colors"]["canvas"]):
            self.fail("main.hotplug", f"Virtual-2's corner is {corner}, not the lock's canvas {state['colors']['canvas']}")
        self.step("main.hotplug", f"Virtual-2 switched on while locked: surfaces {sorted(s['screen'] for s in state['surfaces'])}, "
                                  f"each with the time; Virtual-2 shows the lock's canvas")
        self.save_shot("dark-two-outputs.png")

        # A notification while locked.
        summary, body = f"FLOWLOCK-SUMMARY-{self.nonce}", f"FLOWLOCK-BODY-{self.nonce} quarterly-report.odt"
        reply = run("busctl", "--user", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", "flow-lock-smoke", "0", "", summary, body,
                    "0", "0", "8000").stdout.strip()
        if not reply.startswith("u "):
            self.fail("main.notification", f"no notification server took it: {reply!r}")
        time.sleep(2)
        state = self.state(pid)
        everything = json.dumps(state)
        if summary in everything or self.nonce in everything:
            self.fail("main.notification", "the notification's text is on the lock")
        self.check_texts("main.notification", state)
        width, height, pixels = self.shot(state["surfaces"][0]["screen"])
        canvas = hex_rgb(state["colors"]["canvas"])
        band = max(1, height // 6)
        odd = sum(1 for i in range(0, width * band * 3, 3) if tuple(pixels[i:i + 3]) != canvas)
        if odd:
            self.fail("main.notification", f"{odd} pixels in the top sixth of {state['surfaces'][0]['screen']} are not the canvas")
        if not self.locked_hint():
            self.fail("main.notification", "the session is no longer locked")
        self.step("main.notification", f"notification {reply.split()[1]} taken by the session's server; its text is on no surface "
                                       f"and the screen's top band is plain canvas")

        if not self.second_was:
            self.second(False)
            state = wait_for(lambda: (s := self.state(pid)) and len(s["surfaces"]) == 1 and s, "the lock surface to go with Virtual-2")
            self.step("main.unplug", f"Virtual-2 off again: surfaces {[s['screen'] for s in state['surfaces']]}")

        # A wrong token.
        self.type_token(f"wrong-{self.nonce}")
        state = wait_for(lambda: (s := self.state(pid)) and s["failures"] == 1 and not s["checking"] and s,
                         "main.wrong: the lock to count a failed attempt")
        if not state["message"].startswith("Wrong password") or not self.locked_hint() or process.poll() is not None:
            self.fail("main.wrong", f"after a wrong token: message {state['message']!r}, locked {self.locked_hint()}, "
                                    f"supervisor {process.poll()}")
        self.check_texts("main.wrong", state)
        self.step("main.wrong", f"a wrong token: {state['message']!r} on the lock, still locked")
        self.save_shot("dark-wrong.png")

        # Caps Lock. wtype's virtual keyboard can't turn Niri's Caps Lock on, so the test sets what the lock reads: with a
        # capslock LED (which Niri sets from its Caps Lock), the LED, put back afterwards; without one, a capital typed without
        # Shift (the lock's fallback).
        leds = sorted(Path("/sys/class/leds").glob("*::capslock"))
        if leds:
            self.leds = {led: (led / "brightness").read_text().strip() for led in leds}
            for led in leds:
                run("sudo", "-n", "tee", str(led / "brightness"), input="1\n")
            run("wtype", "a")
            how = f"the capslock LED set to 1 ({', '.join(led.name for led in leds)}) and a key typed"
        else:
            run("wtype", "A")
            how = "a capital typed without Shift (no capslock LED)"
        try:
            caps = wait_for(lambda: (s := self.state(pid)) and s["caps_lock"] and s, "main.caps: 'Caps Lock is on'", timeout=3)
            hint = [t for surface in caps["surfaces"] for t in surface["texts"] if t["text"] == "Caps Lock is on"]
            if not hint or any(hex_rgb(t["color"]) != hex_rgb(caps["colors"]["warning"]) for t in hint):
                self.fail("main.caps", f"no 'Caps Lock is on' in the warning colour: {hint}")
            self.save_shot("dark-caps-lock.png")
        finally:
            self.put_back_leds()
        run("wtype", "-k", "Escape")
        self.step("main.caps", f"{how}: 'Caps Lock is on' in the warning colour")

        # The lock killed, gracefully and not. Quickshell 0.3.2 has no SIGTERM handler, so SIGTERM ends it without running QML,
        # as SIGKILL does; a later Quickshell might. (A third exit within a minute would hand over to swaylock: the crash has its
        # own group.)
        for sig, label in ((signal.SIGTERM, "main.term"), (signal.SIGKILL, "main.kill")):
            pid = self.kill_round(process, pid, sig, label)

        self.unlock(process, process.pid, "main.unlock")
        self.step("main.unlock", "the right token: the supervisor exited 0 and Niri reports the session unlocked")

    def kill_round(self, process, old, sig, label):
        """Sends sig to the lock old: Niri must report the session locked at every sample, log only that a dead lock was taken
        over, and the supervisor's new lock must be secure. Returns the new lock's PID."""
        since = time.time()
        kill(old, sig)
        samples, unlocked = 0, 0
        deadline = time.monotonic() + 20
        new = None
        while time.monotonic() < deadline:
            samples += 1
            if not self.locked_hint():
                unlocked += 1
            candidate = self.lock_child(process.pid)
            if candidate and candidate != old and (s := self.state(candidate)) and s["secure"]:
                new = candidate
                break
            time.sleep(0.05)
        if unlocked:
            self.fail(label, f"Niri reported the session unlocked in {unlocked} of {samples} samples after {sig.name}")
        if not new:
            self.fail(label, f"no new secure lock within 20 s after {sig.name} (supervisor {process.poll()})")
        events = self.niri_events(since, expect="replace")
        if events != ["replace"]:
            self.fail(label, f"Niri's log after {sig.name}: {events}, not one dead lock taken over and no unlock")
        self.step(label, f"{sig.name} to lock {old}: Niri logged only 'replacing existing dead lock' (no unlock) and reported "
                         f"the session locked at all {samples} samples; the supervisor's new lock {new} is secure")
        return new

    def group_crash(self):
        # SIGSEGV is a crash. With Quickshell's crash handler (which flow-lock turns off) the PID would live on as a crash
        # reporter instead of exiting; with core dumps on (flow-lock turns them off), systemd-coredump keeps it from exiting
        # until the core is written, and the core could hold a typed password.
        # Quickshell 0.3.2's crash handler gives up on a crash within 10 s of launch (it exits 255, as a lock without it would),
        # and relaunches after that: so the lock crashes only after it has run for 12 s.
        started = time.monotonic()
        reports = set(CRASH_REPORTS.glob("*")) if CRASH_REPORTS.is_dir() else set()
        self.reports_before = reports  # cleanup removes any report made after this, whichever check failed
        log_from = (self.work / "lock.log").stat().st_size if (self.work / "lock.log").exists() else 0
        process = self.start(light=True)
        pid, state = self.secure_lock(process.pid, "crash")
        if not state["light"]:
            self.fail("crash.light", "the lock is not in the light appearance with lightMode=true")
        time.sleep(1)
        self.save_shot("light.png")
        time.sleep(max(0.0, started + 12 - time.monotonic()))
        self.crashed.append(pid)
        self.kill_round(process, pid, signal.SIGSEGV, "crash.segv")
        time.sleep(3)
        if self.cores(pid):
            self.fail("crash.cores", f"systemd-coredump kept a core of the crashed lock {pid}")
        self.step("crash.cores", f"no core of the crashed lock {pid} in /var/lib/systemd/coredump")
        # Whether the crash handler's relaunch then holds or fails (seen both: it once relaunched with no config and exited
        # 255, so the supervisor recovered anyway), the handler must not have run at all: no crash report, no word from it.
        new_reports = (set(CRASH_REPORTS.glob("*")) if CRASH_REPORTS.is_dir() else set()) - reports
        with open(self.work / "lock.log", errors="replace") as log:
            log.seek(log_from)
            handler = [line.strip() for line in log if "Quickshell has crashed" in line or "Quickshell has been restarted" in line]
        if new_reports or handler:
            self.fail("crash.handler", f"Quickshell's crash handler ran for the lock: {handler[:2]} {sorted(map(str, new_reports))}")
        self.step("crash.handler", f"Quickshell's crash handler did not run: no report in {CRASH_REPORTS}, no word in the lock's log")
        self.unlock(process, process.pid, "crash.unlock")
        self.step("crash.unlock", "the right token unlocks the restarted lock")

    def group_daemon(self):
        started = time.monotonic()
        code = subprocess.run([self.lock, "-f"], env=self.env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=30).returncode
        took = time.monotonic() - started
        hint = self.locked_hint()
        supervisor = self.marker_supervisor()
        if code != 0 or not hint or not supervisor:
            self.fail("daemon.returns", f"flow-lock -f exited {code}; locked when it returned: {hint}; supervisor {supervisor}")
        if took > LOCK_BOUND:
            self.fail("daemon.returns", f"flow-lock -f returned only after {took:.1f} s (limit {LOCK_BOUND:g} s)")
        pid, state = self.secure_lock(supervisor, "daemon")
        self.step("daemon.returns", f"flow-lock -f returned 0 after {time.monotonic() - started:.1f} s, with Niri already reporting "
                                    f"the session locked; supervisor {supervisor} goes on, lock {pid}")
        for args in ((), ("-f",)):
            try:
                code = subprocess.run([self.lock, *args], env=self.env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, timeout=10).returncode
            except subprocess.TimeoutExpired:
                self.fail("daemon.second", f"a second flow-lock {' '.join(args)} did not return within 10 s")
            locks = [p for p in children(supervisor) if p != pid]
            if code != 0 or locks or self.lock_child(supervisor) != pid:
                self.fail("daemon.second", f"a second flow-lock {' '.join(args)} exited {code}; other locks {locks}")
        self.step("daemon.second", "a second flow-lock and flow-lock -f returned 0 and started no lock")
        self.unlock(None, supervisor, "daemon.unlock")
        if "flow_lock" in cmdline(supervisor):
            self.fail("daemon.unlock", f"supervisor {supervisor} still runs")
        self.step("daemon.unlock", "the token unlocked; the background supervisor ended")

    def group_search(self):
        code = subprocess.run(["flow-search", "--open", "command", "lock"], env=self.env(), stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30).returncode
        hint = self.locked_hint()
        supervisor = self.marker_supervisor()
        if code != 0 or not hint or not supervisor:
            self.fail("search.lock", f"flow-search --open command lock exited {code}; locked: {hint}; supervisor {supervisor}")
        pid, state = self.secure_lock(supervisor, "search")
        self.step("search.lock", f"Search's Lock screen returned 0 with the session locked by Flow's lock {pid}")
        self.unlock(None, supervisor, "search.unlock")
        self.step("search.unlock", "unlocked with the token")

    def swayidle(self):
        """(pid, argv) of the session's one swayidle, or None while there isn't exactly one."""
        idle = [int(p) for p in run("pgrep", "-x", "swayidle", check=False).stdout.split()]
        if len(idle) != 1:
            return None
        try:
            return idle[0], Path(f"/proc/{idle[0]}/cmdline").read_bytes().split(b"\0")[:-1]
        except OSError:
            return None

    def group_lock_session(self):
        """swayidle runs flow-lock -f on logind's Lock. The running one was started by Niri at login with the flow-lock of that
        time, so it is swapped, through Niri, for this system's swayidle command (from /etc/niri/config.kdl) running the
        flow-lock under test, with the test's PAM variable; the original command is started again through Niri afterwards."""
        self.swap_idle("lock-session")
        # swayidle's process exists before it has subscribed to logind's Lock signal, and a Lock sent in between is lost
        # (seen: no flow-lock at all within 15 s). So swap_idle waits for swayidle on the system bus, then the test sends
        # Lock, and sends it again only if no flow-lock of this run started within 2 s; the step names the attempt that
        # started one.
        started = None
        for attempt in range(1, 6):
            sent = time.monotonic()
            run("loginctl", "lock-session", self.session)
            try:
                started = wait_for(lambda: [p for p in self.tagged() if " -m flow_lock " in cmdline(p)], "", timeout=2)
                break
            except Failed:
                continue
        if started is None:
            raise Failed("no flow-lock started within 2 s of any of 5 loginctl lock-session")
        supervisor = wait_for(self.marker_supervisor, "a flow-lock supervisor after loginctl lock-session")
        took = time.monotonic() - sent
        if took > LOCK_BOUND:
            self.fail("lock-session.signal", f"the session locked {took:.1f} s after Lock (attempt {attempt}), over {LOCK_BOUND} s")
        self.step("lock-session.signal", f"loginctl lock-session (attempt {attempt}) started flow-lock -f {started}; supervisor "
                                         f"{supervisor} locked {took:.1f} s after that Lock")
        pid, state = self.secure_lock(supervisor, "lock-session")
        self.step("lock-session.lock", f"loginctl lock-session: swayidle ran flow-lock -f, Flow's lock {pid} is secure")
        self.unlock(None, supervisor, "lock-session.unlock")
        self.step("lock-session.unlock", "unlocked with the token")
        self.put_back_idle()

    def swap_idle(self, label, lock=None, drop=(), env=()):
        """The session's swayidle swapped, through Niri, for this system's swayidle command (from /etc/niri/config.kdl)
        with ``lock`` (default: the flow-lock under test) in place of its flow-lock, without the events in ``drop``
        (e.g. ``before-sleep``), and with the test's PAM variable and ``env``; returns once it is on the system bus.
        put_back_idle starts the original again."""
        idle = self.swayidle()
        if not idle:
            raise Failed(f"{label}: the session runs no swayidle, or more than one")
        original_pid, original = idle
        line = next((l for l in Path("/etc/niri/config.kdl").read_text().splitlines() if "swayidle" in l and "spawn-at-startup" in l),
                    None)
        if line is None:
            raise Failed(f"{label}: no spawn-at-startup swayidle line in /etc/niri/config.kdl")
        # swayidle's commands are shell strings ("<store>/bin/flow-lock -f"): the flow-lock in them becomes the one under test.
        lock = lock or self.lock
        command = [re.sub(r"\S*/bin/flow-lock\b", lock, arg) for arg in re.findall(r'"([^"]*)"', line)]
        if not any(arg.startswith(lock + " ") for arg in command):
            raise Failed(f"{label}: no flow-lock in Niri's swayidle command: {command}")
        for event in drop:  # an event and its command
            if event not in command:
                raise Failed(f"{label}: no {event} in Niri's swayidle command: {command}")
            at = command.index(event)
            del command[at:at + 2]
        self.restore_idle = original  # set first: once the SIGTERM is sent, cleanup must start the original again
        kill(original_pid, signal.SIGTERM)
        wait_for(lambda: "swayidle" not in cmdline(original_pid), "the session's swayidle to stop")
        run("niri", "msg", "action", "spawn", "--", "env", f"FLOW_LOCK_TEST_PAM_SERVICE={SERVICE}",
            f"FLOW_LOCK_TEST_RUN={self.nonce}", *env, *command)
        test_pid = wait_for(lambda: (idle := self.swayidle()) and idle[0], "the test's swayidle")
        self.step(f"{label}.swayidle", f"swayidle {original_pid} swapped through Niri for {test_pid}: {' '.join(command)}")
        wait_for(lambda: str(test_pid) in run("busctl", "--system", "list", "--no-legend", check=False).stdout.split(),
                 "the test's swayidle on the system bus")
        return test_pid

    def put_back_idle(self):
        original, self.restore_idle = self.restore_idle, None
        if original is None:
            return
        for pid in [int(p) for p in run("pgrep", "-x", "swayidle", check=False).stdout.split()]:
            kill(pid, signal.SIGTERM)
        wait_for(lambda: not run("pgrep", "-x", "swayidle", check=False).stdout.strip(), "the test's swayidle to stop")
        run("niri", "msg", "action", "spawn", "--", *(arg.decode() for arg in original))
        pid, args = wait_for(self.swayidle, "the session's swayidle to start again")
        if args != original:
            raise Failed(f"swayidle runs {args}, not the original {original}")
        self.step("lock-session.restored", f"the session's swayidle runs again through Niri ({pid}), as before")

    def put_back_leds(self):
        leds, self.leds = self.leds, {}
        for led, value in leds.items():
            run("sudo", "-n", "tee", str(led / "brightness"), input=f"{value}\n", check=False)

    def group_pam_name(self):
        where = "the system's"
        if not FLOW_LOCK_PAM.exists():
            # A build without Flow's lock installed (a checkout run on main's build): without a flow-lock service the
            # supervisor would go to swaylock and the lock's own rule would go untested, so the test's service stands in for it
            # (the same token check), written only if absent and deleted by remove_pam.
            self.stand_in_pam = True
            run("sudo", "-n", "tee", str(FLOW_LOCK_PAM), input=self.pam_config.replace("Test-only", "Test-only stand-in"))
            where = "a test stand-in for the build's missing"
        process = self.start(test_service="login")
        pid, state = self.secure_lock(process.pid, "pam-name")
        if state["pam_service"] != "flow-lock":
            self.fail("pam-name", f"FLOW_LOCK_TEST_PAM_SERVICE=login made the lock use {state['pam_service']!r}")
        self.step("pam-name", f"FLOW_LOCK_TEST_PAM_SERVICE=login is ignored: the lock uses flow-lock ({where} /etc/pam.d/flow-lock)")
        self.escape("pam-name")
        if self.stand_in_pam:
            run("sudo", "-n", "rm", "-f", str(FLOW_LOCK_PAM))
            self.stand_in_pam = False

    def group_battery(self):
        python = os.environ.get("FLOW_DBUSMOCK_PYTHON")
        if not python:
            raise Failed("the battery group needs FLOW_DBUSMOCK_PYTHON (tests/run_flow_lock_smoke.sh)")
        self.bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE,
                                    text=True)
        address = self.bus.stdout.readline().strip()
        if not address.startswith("unix:"):
            raise Failed(f"the private bus did not start ({address!r})")
        mock_env = dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=address, PYTHONPATH=os.environ.get("FLOW_DBUSMOCK_PYTHONPATH", ""))
        self.mock = subprocess.Popen([python, "-m", "dbusmock", "-t", "upower"], env=mock_env, stdin=subprocess.DEVNULL,
                                     stdout=open(self.work / "mock.log", "w"), stderr=subprocess.STDOUT)
        wait_for(lambda: run("busctl", "--address", address, "status", UPOWER, check=False).returncode == 0,
                 "the mock to own org.freedesktop.UPower")

        def call(path, iface, method, *args):
            run("busctl", "--address", address, "call", UPOWER, path, iface, method, *args)

        def display(**props):
            sigs = {"Type": "u", "State": "u", "PowerSupply": "b", "IsPresent": "b", "Percentage": "d", "TimeToEmpty": "x"}
            args = []
            for key, value in props.items():
                args += [key, sigs[key], str(value).lower() if sigs[key] == "b" else str(value)]
            call(DISPLAY, "org.freedesktop.DBus.Mock", "SetDeviceProperties", "oa{sv}", DISPLAY, str(len(props)), *args)

        call("/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "AddDischargingBattery", "ssdx", "BAT0", "Test battery", "15", "3600")
        # The mock's display device has no PowerSupply, which makes a battery a laptop's: added first, as the battery smoke does.
        call(DISPLAY, "org.freedesktop.DBus.Mock", "AddProperty", "ssv", "org.freedesktop.UPower.Device", "PowerSupply", "b", "true")
        display(Type=2, IsPresent=True, PowerSupply=True, Percentage=15, TimeToEmpty=3600, State=STATES["discharging"])

        def shows(pid, text, role, label):
            def got():
                state = self.state(pid)
                if not state or state["battery"] != text:
                    return None
                colors = [t["color"] for s in state["surfaces"] for t in s["texts"] if t["text"] == text]
                return state if colors and all(c == state["colors"][role] if role else
                                               c not in (state["colors"]["warning"], state["colors"]["danger"]) for c in colors) else None
            return wait_for(got, lambda: f"{label}: the lock to show {text!r} in {role or 'neither warning nor danger'} "
                                         f"({self.state(pid)})")

        for light in (False, True):
            look = "light" if light else "dark"
            display(Percentage=15, State=STATES["discharging"])
            process = self.start(light=light, system_bus=address)
            pid, state = self.secure_lock(process.pid, f"battery.{look}")
            if state["light"] != light:
                self.fail(f"battery.{look}", f"the lock's appearance is {'light' if state['light'] else 'dark'}")
            state = shows(pid, "Battery 15% · low", "warning", f"battery.{look}")
            self.check_texts(f"battery.{look}", state)
            self.save_shot(f"{look}-low-battery.png")
            self.step(f"battery.{look}.low", f"15% discharging: 'Battery 15% · low' in the warning colour {state['colors']['warning']}")
            if not light:
                display(Percentage=4)
                state = shows(pid, "Battery 4% · critically low", "danger", "battery.critical")
                self.save_shot("dark-critical-battery.png")
                self.step("battery.critical", f"4%: 'Battery 4% · critically low' in the danger colour {state['colors']['danger']}")
                display(Percentage=50, State=STATES["charging"])
                shows(pid, "Battery 50% · charging", None, "battery.charging")
                self.step("battery.charging", "50% charging: 'Battery 50% · charging', neither warning nor danger")
            self.unlock(process, process.pid, f"battery.{look}.unlock")
        # A machine's own UPower thresholds (services.upower.percentageLow and percentageCritical, which the installed wrapper
        # exports as FLOW_BATTERY_LOW and FLOW_BATTERY_CRITICAL): a wrapper with 30 and 10.
        display(Percentage=25, State=STATES["discharging"])
        process = self.start(lock=self.threshold_wrapper(30, 10), system_bus=address)
        pid, _ = self.secure_lock(process.pid, "battery.thresholds")
        shows(pid, "Battery 25% · low", "warning", "battery.thresholds")
        display(Percentage=10)
        shows(pid, "Battery 10% · critically low", "danger", "battery.thresholds")
        self.step("battery.thresholds", "with FLOW_BATTERY_LOW=30 and FLOW_BATTERY_CRITICAL=10: 25% reads low (warning), 10% "
                                        "critically low (danger)")
        self.unlock(process, process.pid, "battery.thresholds.unlock")
        # Pairs the lock must not take (critical not below low; not a number): it falls back to 20 and 5, as the shell does,
        # so 15% reads low (taken literally, 10 and 30 would make it critically low, and 'x' nothing).
        display(Percentage=15)
        for low, critical in ((10, 30), ("x", 5)):
            process = self.start(lock=self.threshold_wrapper(low, critical), system_bus=address)
            pid, _ = self.secure_lock(process.pid, "battery.invalid")
            shows(pid, "Battery 15% · low", "warning", "battery.invalid")
            self.unlock(process, process.pid, "battery.invalid.unlock")
        self.step("battery.invalid", "FLOW_BATTERY_LOW=10 with CRITICAL=30, and LOW=x: the lock falls back to 20 and 5, so 15% "
                                     "reads low (warning)")
        for child in (self.mock, self.bus):
            child.terminate()
            child.wait(timeout=10)
        self.mock = self.bus = None

    def threshold_wrapper(self, low, critical):
        lines = [line for line in self.wrapper.splitlines() if not line.startswith("export FLOW_BATTERY_")]
        wrapper = self.work / f"flow-lock-thresholds-{low}-{critical}"
        wrapper.write_text("\n".join([lines[0], f"export FLOW_BATTERY_LOW={low}", f"export FLOW_BATTERY_CRITICAL={critical}",
                                      *lines[1:]]) + "\n")
        wrapper.chmod(0o755)
        return str(wrapper)

    def broken_wrapper(self, name, change):
        folder = self.work / f"broken-{name}"
        folder.mkdir(exist_ok=True)
        source = Path(self.qml).parent
        qml = (source / "lock.qml").read_text()
        changed = change(qml)
        if changed == qml:
            raise Failed(f"the {name} change did not apply")
        (folder / "lock.qml").write_text(changed)
        shutil.copy(source / "FloeTheme.qml", folder / "FloeTheme.qml")
        wrapper = self.work / f"flow-lock-{name}"
        wrapper.write_text(self.wrapper.replace(f"--qml {self.qml}", f"--qml {folder / 'lock.qml'}"))
        wrapper.chmod(0o755)
        return str(wrapper)

    def expect_swaylock(self, process, label, within):
        started = time.monotonic()
        swaylock = wait_for(lambda: self.lock_child(process.pid, "swaylock"), f"{label}: swaylock under the supervisor",
                            timeout=within + 5)
        took = time.monotonic() - started
        wait_for(self.locked_hint, f"{label}: Niri to report the session locked", timeout=5)
        others = [p for p in children(process.pid) if p != swaylock]
        if took > within or others:
            self.fail(label, f"swaylock after {took:.1f} s (limit {within} s); other children {others}")
        return swaylock, took

    def group_fallback(self):
        variants = (("syntax", lambda q: q.replace("ShellRoot {", "ShellRoot {{", 1), 3),
                    ("module", lambda q: q.replace("import Quickshell.Wayland", "import Quickshell.Wayland\nimport Quickshell.NoSuchModule", 1), 3),
                    ("never", lambda q: q.replace("        locked: true\n", "        locked: false\n", 1), 5 + 3))
        for name, change, within in variants:
            process = self.start(lock=self.broken_wrapper(name, change))
            swaylock, took = self.expect_swaylock(process, f"fallback.{name}", within)
            self.step(f"fallback.{name}", f"lock.qml with {'a syntax error' if name == 'syntax' else 'a missing module' if name == 'module' else 'no lock'}: "
                                          f"swaylock {swaylock} took over after {took:.1f} s; Niri reports the session locked")
            if name == "syntax":
                self.save_shot("fallback-swaylock.png")
            self.escape(f"fallback.{name}")

    def group_false_exit(self):
        """A lock that exits 0 after the right password without unlocking (lock.qml's unlock request left out): logind still
        reports the session locked, so the supervisor starts a lock again, which takes the dead lock over."""
        process = self.start(lock=self.broken_wrapper("false-exit", lambda q: q.replace("        lock.locked = false\n", "        void 0\n", 1)))
        pid, _ = self.secure_lock(process.pid, "false-exit")
        self.type_token(self.token)
        new, _ = self.secure_lock(process.pid, "false-exit: a new lock after the lock exited 0 with the session locked", old=pid)
        if not self.locked_hint() or process.poll() is not None:
            self.fail("false-exit", f"locked {self.locked_hint()}, supervisor {process.poll()}")
        self.step("false-exit", f"lock {pid} exited 0 with the session still locked: the supervisor went on with lock {new}; "
                                "Niri reports the session locked")
        self.escape("false-exit")

    def group_pam_missing(self):
        """A PAM service the lock would use but /etc/pam.d lacks (a test name with no file; on a real system, a rollback while
        locked): Flow's lock would turn down every password, so swaylock takes over at once."""
        process = self.start(test_service=SERVICE + "-missing")
        swaylock, took = self.expect_swaylock(process, "pam-missing", 3)
        self.step("pam-missing", f"no /etc/pam.d/{SERVICE}-missing: swaylock {swaylock} after {took:.1f} s, no Flow lock started")
        self.escape("pam-missing")

    def group_storm(self):
        process = self.start()
        pid, _ = self.secure_lock(process.pid, "storm")
        for n in range(3):
            kill(pid, signal.SIGKILL)
            if n < 2:
                pid, _ = self.secure_lock(process.pid, f"storm kill {n + 1}", old=pid)
        swaylock, took = self.expect_swaylock(process, "storm", 5)
        self.step("storm", f"the lock killed three times within a minute: swaylock {swaylock} took over; Niri reports the session locked")
        self.escape("storm")

    # ---- the PIN (ADR-0017) ---------------------------------------------------------------------------------------------
    def pin_cli(self, *args, state=None, input=None, env=None, check=True):
        """The lock's own lock_pin (the wrapper's Python and PYTHONPATH) on the test's store and old state folder."""
        if not self.python:
            raise Failed(f"{self.lock} names no Python and PYTHONPATH for flow_lock")
        python, path = self.python
        return run(python, "-S", "-P", "-m", "lock_pin", "--socket", str(self.pin_store.socket), "--state",
                   str(state or self.pin_state), *args, input=input, env=dict(os.environ, PYTHONPATH=path, **(env or {})),
                   check=check, timeout=60)

    def pin_status(self, state=None):
        return json.loads(self.pin_cli("status", state=state).stdout)

    def install_pin(self):
        """The test's store (root, tests/pin_store.py), the test's PIN service (the lock's checker against it), and a test PIN
        set with the token as the password."""
        import pin_store
        if PIN_PAM_FILE.exists():
            raise Failed(f"{PIN_PAM_FILE} exists already: another run's? Not touching it")
        modules = re.search(r"(/nix/store/[^ ]+/lib/security)/pam_unix\.so", Path("/etc/pam.d/login").read_text())
        python, path = self.python or (None, None)
        if not python:
            raise Failed(f"{self.lock} names no Python and PYTHONPATH for flow_lock")
        self.pin_store = pin_store.TestStore(self.work, path, SERVICE, python=python)
        self.pin_store.start()
        pam = self.work / "pam"
        pam.mkdir(mode=0o700, exist_ok=True)
        script = pam / "check-pin"
        script.write_text(f"""#!/bin/sh
# Test-only (tests/niri_flow_lock_smoke.py): the lock's own PIN checker, against the test's store {self.pin_store.socket}.
export PYTHONPATH="{path}"
exec {python} -S -P -m lock_pin --socket {self.pin_store.socket} check
""")
        script.chmod(0o700)
        lib = modules.group(1)
        config = (f"# Test-only, from tests/niri_flow_lock_smoke.py in {self.work}; deleted when it ends.\n"
                  f"auth [success=done default=ignore] {lib}/pam_exec.so expose_authtok quiet {script}\n"
                  f"auth required {lib}/pam_deny.so\n"
                  f"account required {lib}/pam_permit.so\n")
        run("sudo", "-n", "tee", str(PIN_PAM_FILE), input=config)
        self.pin_pam = True
        self.pin_cli("set", input=f"{self.token}\n{self.right_pin}\n")
        owner, mode, _ = pin_store.root_file(self.pin_store.hash_file())
        stored = run("sudo", "-n", "cat", str(self.pin_store.hash_file())).stdout
        if (owner, mode) != ("root", "600") or not stored.startswith("scrypt:15:8:1:") or self.right_pin in stored:
            self.fail("pin.set", f"the hash is {owner}'s, mode {mode}, and holds {stored[:20]!r}...")
        self.step("pin.set", f"the test store on {self.pin_store.socket} (root, pid {self.pin_store.pid}), {PIN_PAM_FILE} installed; "
                             f"a random test PIN of {len(self.right_pin)} digits set with the token as the password (the hash "
                             f"root's, mode 600, scrypt:15:8:1)")

    def no_password(self, label, cli, store, uid, password_service_delay=2.0):
        """Without the password nothing changes: set (the PIN alone, or a wrong password), clear and reset; and the user can't
        reach the store's files. cli(*args, input=) runs a flow-lock-pin; store is the store's folder."""
        import pin_store
        before = pin_store.root_file(Path(store) / str(uid))
        wrong = "wrong-" + secrets.token_hex(4)
        results = {}
        for name, args, given in (("set, the PIN alone", ["set"], "1234\n"),
                                  ("set, a wrong password", ["set"], f"{wrong}\n1234\n"),
                                  ("set, no password", ["set"], "\n1234\n"),
                                  ("clear, a wrong password", ["clear"], f"{wrong}\n"),
                                  ("clear, no password", ["clear"], "\n")):
            started = time.monotonic()
            done = cli(*args, input=given)
            results[name] = (done.returncode, time.monotonic() - started)
        refused = {name: code for name, (code, _) in results.items() if code == 0}
        if refused:
            self.fail(label, f"accepted without the password: {refused}")
        if results["set, a wrong password"][0] != 3 or results["clear, a wrong password"][0] != 3:
            self.fail(label, f"a wrong password did not exit 3: {results}")
        slow = results["set, a wrong password"][1]
        if slow < password_service_delay - 0.1:
            self.fail(label, f"a wrong password was refused after {slow:.2f} s, under the store's {password_service_delay} s")
        after = pin_store.root_file(Path(store) / str(uid))
        if after != before:
            self.fail(label, f"the hash changed: {before} -> {after}")
        problems = pin_store.user_cannot_touch(store, uid)
        if problems:
            self.fail(label, f"the user reaches the store: {problems}")
        self.step(label, "without the password nothing changes: " + ", ".join(f"{n} exit {c}" for n, (c, _) in results.items())
                  + f"; a wrong password refused after {slow:.1f} s; the hash unchanged ({after[0]}, mode {after[1]}); the user "
                  "can't list the store, read or write the hash or the count, or make a file there")

    def real_password(self, label, client, stores):
        """A real account's real password, checked by pam_unix: a throwaway account (tests/pin_store.py) sets a PIN with its
        password and clears it; a wrong password changes nothing; once the account has expired, its right password changes
        nothing either (pam_acct_mgmt). client is the command that runs flow-lock-pin, as that account."""
        import pin_store
        pin = "".join(secrets.choice("0123456789") for _ in range(6))
        with pin_store.ThrowawayUser(stores) as user:
            hash_file = Path(stores[0]) / str(user.uid)
            codes = {}
            codes["set"] = user.run(*client, "set", input=f"{user.password}\n{pin}\n").returncode
            status = user.run(*client, "status")
            stored = pin_store.root_exists(hash_file) and pin_store.root_file(hash_file)
            if codes["set"] != 0 or not stored or stored[:2] != ("root", "600") or '"set": true' not in status.stdout:
                self.fail(label, f"{user.name}'s right password: set exit {codes['set']}, the hash {stored}, status "
                                 f"{status.stdout.strip() or status.stderr.strip()[-200:]}")
            codes["clear, a wrong password"] = user.run(*client, "clear", input="wrong-" + secrets.token_hex(4) + "\n").returncode
            if codes["clear, a wrong password"] != 3 or pin_store.root_file(hash_file) != stored:
                self.fail(label, f"a wrong password for {user.name}: {codes}")
            codes["clear"] = user.run(*client, "clear", input=f"{user.password}\n").returncode
            if codes["clear"] != 0 or pin_store.root_exists(hash_file):
                self.fail(label, f"{user.name}'s right password, clear: {codes}")
            user.expire()
            codes["set, the account expired"] = user.run(*client, "set", input=f"{user.password}\n{pin}\n").returncode
            if codes["set, the account expired"] != 3 or pin_store.root_exists(hash_file):
                self.fail(label, f"{user.name}'s right password after the account expired: {codes}")
            name = user.name
        if subprocess.run(["id", name], capture_output=True).returncode == 0:
            self.fail(label, f"{name} is still there")
        self.step(label, "a throwaway account with a random password (pam_unix, /etc/shadow): "
                  + ", ".join(f"{n} exit {c}" for n, c in codes.items()) + "; the account and its files deleted")

    def reset_needs_password(self, label, cli, status):
        """With a wrong try counted, reset with a wrong or no password fails and the count stays."""
        count = status()["failures"]
        if count < 1:
            self.fail(label, f"needs a wrong try counted, the count is {count}")
        codes = [cli("reset", input=given).returncode for given in ("wrong-" + secrets.token_hex(4) + "\n", "\n")]
        if codes != [3, 3] or status()["failures"] != count:
            self.fail(label, f"reset without the password: exits {codes}, count {status()['failures']} (was {count})")
        self.step(label, f"reset with a wrong password and with none: exits {codes}, the count stays {count}")

    def target(self, pid, name):
        out = run("quickshell", "ipc", "--pid", str(pid), "call", "lock", "target", name, check=False, timeout=10).stdout.strip()
        return json.loads(out) if out.startswith("[") else None

    def click(self, pid, name, label):
        """Clicks the lock's item `name` (lock.qml's target) with the virtual pointer (tests/pointer.py; touch itself is not
        checked)."""
        if self.pointer is None:
            from pointer import Pointer
            # The installed shell runs under the lock, which covers every output: the pointer can reach only the lock.
            self.pointer = Pointer(allow_installed_shell=True)
        box = wait_for(lambda: self.target(pid, name), f"{label}: {name} on the lock", timeout=5)
        self.pointer.click((round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)))

    def press(self, pid, keys, label, ok=True):
        """Presses keys on the number pad (digits and ⌫), checks what the field holds, then presses OK."""
        typed = 0
        for key in keys:
            self.click(pid, f"key:{key}", label)
            typed = max(0, typed - 1) if key == "⌫" else typed + 1
        wait_for(lambda: (s := self.state(pid)) and s["pin"]["typed"] == typed, f"{label}: {typed} digits in the field", timeout=5)
        if ok:
            self.click(pid, "key:OK", label)

    def pin_lock(self, label, light=False, **env):
        process = self.start(light=light, **env)
        pid, _ = self.secure_lock(process.pid, label)
        state = wait_for(lambda: (s := self.state(pid)) and s["pin"]["mode"] and s, f"{label}: the lock to ask for the PIN")
        return process, pid, state

    def wrong_pin_said(self, pid, label, message):
        last = {}
        def said():
            last["state"] = self.state(pid)
            return last["state"] and not last["state"]["checking"] and last["state"]["message"] == message and last["state"]
        try:
            state = wait_for(said, f"{label}: the lock to say {message!r}", timeout=15)
        except Failed:
            self.fail(label, f"after a wrong PIN the lock says {(last.get('state') or {}).get('message')!r}, not {message!r}")
        if not self.locked_hint():
            self.fail(label, "the session is unlocked after a wrong PIN")
        return state

    def pin_unlocked(self, process, label):
        wait_for(lambda: process.poll() is not None, f"{label}: the supervisor to end after the unlock", timeout=15)
        if process.returncode != 0:
            self.fail(label, f"the supervisor exited {process.returncode}")
        wait_for(lambda: not self.locked_hint(), f"{label}: Niri to report the session unlocked", timeout=5)

    def group_pin(self):
        # pin.name falls back to the shipped store: the user must have no PIN there (and a build with one installed).
        shipped = run("flow-lock-pin", "status", check=False)
        if shipped.returncode or json.loads(shipped.stdout)["set"]:
            raise Failed(f"the shipped store has a PIN for the user, or did not answer: {shipped.stdout or shipped.stderr}")
        self.install_pin()
        uid = os.getuid()
        self.no_password("pin.no-password", lambda *a, input: self.pin_cli(*a, input=input, check=False), self.pin_store.store, uid)
        self.pin_real_password()
        pin = {"pin_service": PIN_SERVICE}
        for light in (False, True):
            tag = "light" if light else "dark"
            process, pid, state = self.pin_lock(f"pin.{tag}", light=light, **pin)
            if state["pin"]["service"] != PIN_SERVICE or state["light"] != light:
                self.fail(f"pin.{tag}", f"the lock's PIN service is {state['pin']['service']!r}, light {state['light']}")
            self.check_texts(f"pin.{tag}.keypad", state)
            self.step(f"pin.{tag}.keypad", f"the lock asks for the PIN: 'PIN', the pad (0-9, ⌫, OK) and 'Use password instead' "
                                           f"on {[s['screen'] for s in state['surfaces']]}")
            self.save_shot(f"pin-keypad-{tag}.png")
            self.press(pid, self.wrong_pin, f"pin.{tag}.wrong")
            state = self.wrong_pin_said(pid, f"pin.{tag}.wrong", "Wrong PIN · 4 tries left")
            self.check_texts(f"pin.{tag}.wrong", state)
            if self.pin_status()["failures"] != 1 or process.poll() is not None:
                self.fail(f"pin.{tag}.wrong", f"count {self.pin_status()['failures']}, supervisor {process.poll()}")
            self.step(f"pin.{tag}.wrong", f"a wrong PIN pressed on the pad: {state['message']!r}, still locked, count 1")
            self.save_shot(f"pin-wrong-{tag}.png")
            if not light:
                self.reset_needs_password("pin.reset-no-password", lambda *a, input: self.pin_cli(*a, input=input, check=False),
                                          self.pin_status)
            # ⌫ takes a digit back: one too many, then deleted.
            self.press(pid, [*self.right_pin, "1", "⌫"], f"pin.{tag}.right")
            self.pin_unlocked(process, f"pin.{tag}.right")
            if self.pin_status()["failures"] != 0:
                self.fail(f"pin.{tag}.right", f"the count is {self.pin_status()['failures']} after the right PIN")
            self.step(f"pin.{tag}.right", "the right PIN pressed on the pad (a digit too many taken back with ⌫): unlocked, "
                                          "the supervisor exited 0, count 0")

        for light in (False, True):
            tag = "light" if light else "dark"
            process, pid, state = self.pin_lock(f"pin.off-{tag}", light=light, **pin)
            for n in range(1, 6):
                self.type_token(self.wrong_pin)
                if n < 5:
                    left = 5 - n
                    self.wrong_pin_said(pid, f"pin.off-{tag} {n}", f"Wrong PIN · {left} {'try' if left == 1 else 'tries'} left")
            off = "PIN turned off after 5 wrong tries. Unlock with your password to turn it on again."
            state = self.wrong_pin_said(pid, f"pin.off-{tag}", off)
            state = wait_for(lambda: (s := self.state(pid)) and not s["pin"]["mode"] and s, f"pin.off-{tag}: the password field")
            if state["pin"]["available"] or not self.pin_status()["locked_out"]:
                self.fail(f"pin.off-{tag}", f"after five wrong PINs: {state['pin']}")
            self.check_texts(f"pin.off-{tag}", state)
            refused = self.pin_cli("check", input=self.right_pin + "\0", env={"PAM_TYPE": "auth"}, check=False)
            if refused.returncode == 0:
                self.fail(f"pin.off-{tag}", "the checker took the right PIN after five wrong ones")
            self.step(f"pin.off-{tag}", f"five wrong PINs typed: {off!r}; 'Password', no pad, no 'Use PIN'; the checker refuses "
                                        f"the right PIN (exit {refused.returncode})")
            self.save_shot(f"pin-turned-off-{tag}.png")
            self.unlock(process, process.pid, f"pin.off-{tag}.password")
            if self.pin_status()["failures"] != 0:
                self.fail(f"pin.off-{tag}.password", f"the count is {self.pin_status()['failures']} after the password unlock")
            self.step(f"pin.off-{tag}.password", "the password token unlocks, and the count is back to 0: the lock handed the token "
                                                 "to the store, which checked it before forgetting the wrong tries")

        process, pid, state = self.pin_lock("pin.typing", **pin)
        self.press(pid, self.wrong_pin[:3], "pin.short")
        state = wait_for(lambda: (s := self.state(pid)) and s["message"] == "A PIN has 4 to 12 digits" and s, "pin.short: the message")
        if self.pin_status()["failures"] != 0 or not state["pin"]["mode"]:
            self.fail("pin.short", f"three digits and OK: count {self.pin_status()['failures']}, {state['pin']}")
        self.step("pin.short", "three digits and OK: 'A PIN has 4 to 12 digits', no try counted")
        run("wtype", "-k", "Escape")
        habit = self.wrong_pin[:4] + "Summer"
        self.type_token(habit)
        state = wait_for(lambda: (s := self.state(pid)) and s["failures"] == 1 and not s["checking"] and s,
                         "pin.habit: the lock to answer a password typed in PIN mode")
        if (not state["message"].startswith("Wrong password") or state["pin"]["mode"] or self.pin_status()["failures"] != 0
                or not self.locked_hint()):
            self.fail("pin.habit", f"digits and letters typed in PIN mode: {state['message']!r}, {state['pin']}, "
                                   f"count {self.pin_status()['failures']}")
        self.step("pin.habit", "four digits then letters typed in PIN mode (a password from habit): the letter switches to the "
                               "password, keeping the digits; 'Wrong password', no PIN try counted")
        self.unlock(process, process.pid, "pin.typing")

        process, pid, state = self.pin_lock("pin.instead", **pin)
        self.click(pid, "switch", "pin.instead")
        state = wait_for(lambda: (s := self.state(pid)) and not s["pin"]["mode"] and s, "pin.instead: the password field")
        self.check_texts("pin.instead", state)
        if self.target(pid, "key:1"):
            self.fail("pin.instead", "the pad is still shown")
        self.step("pin.instead", "'Use password instead': 'Password', no pad, and 'Use PIN'")
        self.save_shot("pin-use-password-dark.png")
        self.click(pid, "switch", "pin.back")
        state = wait_for(lambda: (s := self.state(pid)) and s["pin"]["mode"] and s, "pin.back: the pad again")
        self.check_texts("pin.back", state)
        self.click(pid, "switch", "pin.instead")
        wait_for(lambda: (s := self.state(pid)) and not s["pin"]["mode"], "pin.instead: the password field again")
        self.type_token(self.right_pin)
        state = wait_for(lambda: (s := self.state(pid)) and s["failures"] == 1 and not s["checking"] and s,
                         "pin.as-password: the lock to answer")
        if not state["message"].startswith("Wrong password") or not self.locked_hint():
            self.fail("pin.as-password", f"the PIN typed as the password: {state['message']!r}, locked {self.locked_hint()}")
        self.step("pin.back", "'Use PIN' brings the pad back; in password mode the PIN is 'Wrong password'")
        self.unlock(process, process.pid, "pin.instead.password")
        self.step("pin.instead.password", "the password token unlocks")

        process = self.start(pin_service=PIN_SERVICE + "-missing")
        pid, state = self.secure_lock(process.pid, "pin.no-service")
        state = wait_for(lambda: (s := self.state(pid)) and s["pin"]["status"] is not None and s, "pin.no-service: the PIN status",
                         timeout=5)
        if state["pin"]["mode"] or state["pin"]["available"] or not state["pin"]["status"]["set"]:
            self.fail("pin.no-service", f"a PIN set, its service missing from /etc/pam.d: {state['pin']}")
        self.check_texts("pin.no-service", state)
        self.step("pin.no-service", f"a PIN set but no /etc/pam.d/{PIN_SERVICE}-missing (a rollback): the lock asks for the password, "
                                    "with no pad and no 'Use PIN'")
        self.unlock(process, process.pid, "pin.no-service")

        process = self.start(pin_service="login")
        pid, state = self.secure_lock(process.pid, "pin.name")
        state = wait_for(lambda: (s := self.state(pid)) and s["pin"]["status"] is not None and s, "pin.name: the PIN status", timeout=5)
        if state["pin"]["service"] != "flow-lock-pin" or state["pin"]["mode"] or (state["pin"]["status"] or {}).get("set"):
            self.fail("pin.name", f"FLOW_LOCK_TEST_PIN_SERVICE=login with the test's store and state: {state['pin']}")
        if state["pin"]["socket"] != "" or state["pin"]["state"] != "":
            self.fail("pin.name", f"the lock took the test's socket or state folder with a service named login: {state['pin']}")
        self.step("pin.name", "FLOW_LOCK_TEST_PIN_SERVICE=login is ignored with its socket and state folder: the lock asks the "
                              "shipped store about the user, who has no PIN there")
        self.unlock(process, process.pid, "pin.name")

    def group_pin_installed(self):
        import pin_store
        uid = os.getuid()
        for path in ("/etc/pam.d/flow-lock-pin", "/etc/pam.d/flow-lock-pin-password", pin_store.SHIPPED_SOCKET):
            if not os.path.exists(path):
                raise Failed(f"no {path}: not a build with the lock's root-owned PIN store")
        socket_owner = run("stat", "-c", "%U %a", str(pin_store.SHIPPED_SOCKET)).stdout.split()
        store_owner = run("sudo", "-n", "stat", "-c", "%U %a", str(pin_store.SHIPPED_STORE)).stdout.split()
        if socket_owner != ["root", "666"] or store_owner != ["root", "700"]:
            self.fail("pin-installed", f"the socket is {socket_owner}, the store {store_owner}")
        found = json.loads(run("flow-lock-pin", "status").stdout)
        if found["set"]:
            raise Failed("the user has a PIN in the shipped store; not touching it")
        names = [str(uid), f"{uid}.failures", f"{uid}.password"]
        self.planted = [pin_store.SHIPPED_STORE / n for n in names if not pin_store.root_exists(pin_store.SHIPPED_STORE / n)]
        sys.path.insert(0, self.python[1])
        import lock_pin_store
        pin_store.plant(pin_store.SHIPPED_STORE, uid, lock_pin_store.encode(self.right_pin))
        self.step("pin-installed.plant", f"socket {socket_owner}, store {store_owner}; a test PIN's hash planted by root in "
                                         f"{pin_store.SHIPPED_STORE}/{uid} (the test has no password to give)")
        installed = lambda *a, input: run("flow-lock-pin", *a, input=input, check=False, timeout=60)
        self.no_password("pin-installed.no-password", installed, pin_store.SHIPPED_STORE, uid)
        self.real_password("pin-installed.real-password", [os.path.realpath(shutil.which("flow-lock-pin"))],
                           [pin_store.SHIPPED_STORE])
        process, pid, state = self.pin_lock("pin-installed")
        if state["pin"]["service"] != "flow-lock-pin" or not state["pin"]["status"]["service"]:
            self.fail("pin-installed", f"the lock's PIN: {state['pin']}")
        started = time.monotonic()
        self.type_token(self.wrong_pin)
        state = self.wrong_pin_said(pid, "pin-installed.wrong", "Wrong PIN · 4 tries left")
        took = time.monotonic() - started
        # pam_faildelay's 1 s is randomised by libpam to 0.5-1.5 s (pam_fail_delay(3)).
        if took < 0.45:
            self.fail("pin-installed.wrong", f"the wrong PIN was refused after {took:.2f} s, without the service's delay")
        self.step("pin-installed.wrong", f"the shipped flow-lock-pin service: a wrong PIN refused after {took:.1f} s, "
                                         f"{state['message']!r}")
        self.reset_needs_password("pin-installed.reset-no-password", installed,
                                  lambda: json.loads(run("flow-lock-pin", "status").stdout))
        self.save_shot("pin-installed-wrong.png")
        self.press(pid, self.right_pin, "pin-installed.right")
        self.pin_unlocked(process, "pin-installed.right")
        if json.loads(run("flow-lock-pin", "status").stdout)["failures"] != 0:
            self.fail("pin-installed.right", "the count is not 0 after the right PIN")
        self.step("pin-installed.right", "the right PIN pressed on the pad, through the shipped service and store: unlocked, count 0")

    def pin_real_password(self):
        """pin.real-password: the test's store with a copy of the shipped password service (pam_unix), under a flow-lock-test
        name, so that this run's lock_pin_store, and its mutants, check a real password."""
        import pin_store
        shipped = Path("/etc/pam.d/flow-lock-pin-password")
        if not shipped.exists():
            raise Failed(f"no {shipped}: not a build with the lock's root-owned PIN store")
        service = f"flow-lock-test-unix-{self.nonce}"
        copy = Path("/etc/pam.d") / service
        if copy.exists():
            raise Failed(f"{copy} exists already")
        python, path = self.python
        run("sudo", "-n", "tee", str(copy), input=shipped.read_text())
        store = pin_store.TestStore(self.work, path, service, python=python)
        try:
            store.start()
            # The client from the store's root-owned copy: the account can't read the test's work folder.
            client = ["/usr/bin/env", f"PYTHONPATH={store.code}", os.path.realpath(python), "-S", "-P", "-m",
                      "lock_pin", "--socket", str(store.socket), "--state", "/var/empty"]
            self.real_password("pin.real-password", client, [store.store])
        finally:
            store.stop()
            run("sudo", "-n", "rm", "-f", str(copy), check=False)

    def remove_user_pin(self):
        """Only the files of the shipped store that pin-installed made."""
        made, self.planted = self.planted, []
        for path in made:
            run("sudo", "-n", "rm", "-f", str(path), check=False)

    # ---- the run --------------------------------------------------------------------------------------------------------
    def preflight(self):
        if self.locked_hint():
            raise Failed("the session is locked already")
        with open(self.runtime / "flow-lock.lock", "a") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(file, fcntl.LOCK_UN)
            except BlockingIOError:
                raise Failed("a flow-lock supervisor runs already") from None
        for config in (Path.home() / ".swaylock" / "config",):
            if config.exists():
                raise Failed(f"{config} exists: flow-lock would run swaylock with it")
        ssh = os.environ.get("XDG_SESSION_ID", "")
        if not ssh or ssh == self.session:
            raise Failed(f"XDG_SESSION_ID is {ssh or 'unset'}, not an ssh session apart from the graphical session {self.session}")
        self.step("preflight", f"system {os.readlink('/run/current-system')}; lock {self.lock} (qml {self.qml}); session {self.session}; "
                               f"the locks' XDG_SESSION_ID {ssh} (ssh)")

    def run(self, groups):
        self.work.mkdir(parents=True, exist_ok=True)
        self.preflight()
        self.install_pam()
        error = None
        try:
            for group in groups:
                getattr(self, "group_" + group.replace("-", "_"))()
        except BaseException as exc:  # anything: the session must end unlocked
            error = exc
        finally:
            # Every step runs whatever the others do, and none hides the group's own failure (it is printed instead); only
            # a guest left locked outranks it.
            for name, step in (("escape", lambda: self.escape("cleanup")), ("swayidle", self.put_back_idle),
                               ("leftovers", self.stop_leftovers), ("pam", self.remove_pam), ("leds", self.put_back_leds),
                               ("cores", self.remove_cores), ("mock", self.stop_mock), ("second output", self.second_off),
                               ("user PIN", self.remove_user_pin)):
                try:
                    step()
                except BaseException as exc:
                    print(f"cleanup: {name}: {type(exc).__name__}: {exc}", flush=True)
                    if error is not None and name == "escape":
                        print(f"group: {type(error).__name__}: {error}", flush=True)
                    if error is None or name == "escape":
                        error = exc
        if error:
            raise error
        print(json.dumps({"result": "pass", "steps": self.steps}, indent=1, ensure_ascii=False))


GROUPS = ["main", "crash", "false-exit", "pam-missing", "daemon", "lock-session", "pam-name", "battery", "fallback", "storm", "pin"]
INSTALLED = ["search", "pin-installed"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lock", default="flow-lock")
    parser.add_argument("--work", required=True)
    parser.add_argument("--shots")
    parser.add_argument("--only")
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    groups = args.only.split(",") if args.only else GROUPS + (INSTALLED if args.installed else [])
    unknown = set(groups) - set(GROUPS + INSTALLED)
    if unknown:
        raise Failed(f"no such group: {', '.join(sorted(unknown))}")
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    Smoke(args).run(groups)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Flow lock test failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
