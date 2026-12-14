"""flow-lock: Flow's lock screen and its supervisor (docs/engineering/ADR-0015-flow-lock.md).

The lock is a separate Quickshell program (lock.qml, Wayland's session-lock protocol and PAM). This supervisor starts it, starts
it again when it exits without a successful unlock, and falls back to swaylock when it cannot start, so the session is never left
open by a broken lock and its user is never left without a way to unlock. It never unlocks anything itself, and its own death
leaves its lock running: a session lock outlives its client in Niri, and a new client can take a dead lock over.

    flow-lock [-f]

-f returns once the screen is locked (swayidle's before-sleep and lock, Search's Lock screen); the supervisor goes on in the
background. Without it, flow-lock returns when the session is unlocked. A user's own swaylock configuration wins: with one,
flow-lock runs swaylock with it and these arguments, as Flow did before. The installed wrapper passes the programs and files
before "--": --quickshell, --qml, --swaylock and --themes (swaylock-<mode>.conf and swaylock-<mode>-<accent>.conf from the design tokens).

Exit status: 0 once unlocked (or, with -f, once locked; or when another flow-lock already supervises the lock); 1 if no lock
could be started at all. Once the session has been locked, it never gives up: it keeps trying until a lock unlocks it.
"""

import fcntl
import os
import re
import resource
import select
import signal
import subprocess
import sys
import time

READY_TIMEOUT = 5.0  # seconds for a started lock to report that the compositor has locked
DAEMON_TIMEOUT = 15.0  # seconds flow-lock -f waits for the screen to be locked
RESTARTS = 3  # lock exits (without unlocking) within RESTART_WINDOW before swaylock takes over
RESTART_WINDOW = 60.0
SWAYLOCK_TRIES = 20  # swaylock starts that fail before locking, then flow-lock gives up
SWAYLOCK_PAUSE = 0.5
POLL = 0.05
LOST = 3  # lock.qml's exit status when the compositor refused or ended its lock
UNLOCK_CONFIRM = 3.0  # seconds for logind to report the session unlocked after the lock exited 0
RETRY_PAUSE = 2.0  # after every lock failed while the session is still locked (a dead lock holds it)
PAM_DIR = "/etc/pam.d"
SLICE_TIMEOUT = 1.0  # seconds the user manager has to move the supervisor into the desktop's slice before the lock goes on
TEST_SERVICE = re.compile(r"flow-lock-test[a-z0-9-]*")  # lock.qml takes FLOW_LOCK_TEST_PAM_SERVICE only with this name


def log(message):
    print(f"flow-lock: {message}", file=sys.stderr, flush=True)


def config_home(env):
    return env.get("XDG_CONFIG_HOME") or os.path.join(env.get("HOME", ""), ".config")


def user_swaylock_config(env):
    """The user's own swaylock configuration, which swaylock reads when it is given none."""
    return any(os.path.exists(path) for path in (os.path.join(env.get("HOME", ""), ".swaylock", "config"),
                                                 os.path.join(config_home(env), "swaylock", "config")))


def appearance(env):
    """(light, reduce_motion) from the Desk's settings: Qt's Settings writes lightMode= and reduceMotion= true|false into
    floe-appearance.ini. Anything unreadable is the default, dark with motion."""
    try:
        with open(os.path.join(config_home(env), "floe-appearance.ini"), encoding="utf-8", errors="replace") as file:
            lines = {line.strip() for line in file.read(65536).splitlines()}
    except OSError:
        return False, False
    return "lightMode=true" in lines, "reduceMotion=true" in lines


def accent(env):
    """The Desk's accent (ADR-0024): the id in floe-appearance.ini's accent=, or "" (the default swatch) when it is
    missing, unreadable or not an id. lock.qml's theme shows the default for an id it doesn't know."""
    try:
        with open(os.path.join(config_home(env), "floe-appearance.ini"), encoding="utf-8", errors="replace") as file:
            lines = file.read(65536).splitlines()
    except OSError:
        return ""
    for line in lines:
        if line.startswith("accent="):
            value = line[len("accent="):].strip()
            return value if re.fullmatch(r"[a-z][a-z-]{0,31}", value) else ""
    return ""


def swaylock_config(themes, light, chosen):
    """swaylock's configuration in Flow's colours: swaylock-<mode>-<accent>.conf, or the default accent's
    swaylock-<mode>.conf when there is none for it."""
    mode = "light" if light else "dark"
    if chosen:
        path = os.path.join(themes, f"swaylock-{mode}-{chosen}.conf")
        if os.path.isfile(path):
            return path
    return os.path.join(themes, f"swaylock-{mode}.conf")


def loginctl(env, *args):
    """loginctl's answer, or None when it fails or can't be run."""
    try:
        done = subprocess.run(["loginctl", *args], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def graphical_session(env):
    """The user's graphical session, as logind names it (the user's Display), or None. Niri sets LockedHint on the session it
    was started in, SDDM's Wayland login. Not XDG_SESSION_ID: Search's Lock runs flow-lock from the shell, a user service,
    which has whatever was last imported into the user manager when it started (the shell's swipe controller once had an
    ended session's, in the test guest)."""
    return loginctl(env, "show-user", str(os.getuid()), "-p", "Display", "--value") or None


def session_locked(env):
    """logind's LockedHint for the user's graphical session (Niri sets it once every output shows a lock, and clears it on
    unlock): True, False, or None when it can't be read (no graphical session, no loginctl)."""
    session = graphical_session(env)
    if session is None:
        return None
    return {"yes": True, "no": False}.get(loginctl(env, "show-session", session, "-p", "LockedHint", "--value"))


def pam_service(env):
    """The PAM service lock.qml will use (the same rule)."""
    name = env.get("FLOW_LOCK_TEST_PAM_SERVICE", "")
    return name if TEST_SERVICE.fullmatch(name) else "flow-lock"


def remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


class Supervisor:
    def __init__(self, programs, env, runtime, notify=None):
        self.programs = programs
        self.env = env
        self.runtime = runtime
        self.notify = notify  # flow-lock -f's caller waits on this pipe for one byte
        self.marker = os.path.join(runtime, "flow-lock.locked")
        self.ready_file = os.path.join(runtime, f"flow-lock.ready.{os.getpid()}")
        self.light, self.reduce_motion = appearance(env)
        self.accent = accent(env)
        self.has_locked = False

    def locked(self):
        """The screen is locked (Flow's lock or swaylock): tell flow-lock -f's caller, and a second flow-lock -f."""
        self.has_locked = True
        with open(self.marker, "w", encoding="utf-8") as file:
            file.write(f"{os.getpid()}\n")
        if self.notify is not None:
            try:
                os.write(self.notify, b"L")
                os.close(self.notify)
            except OSError:
                pass
            self.notify = None

    def run_lock(self):
        """Runs lock.qml once: "unlocked", "failed" (never locked), "lost" (its lock was refused or ended) or "died"."""
        remove(self.ready_file)
        env = dict(self.env, FLOW_LOCK_READY=self.ready_file, QS_DISABLE_CRASH_HANDLER="1",
                   FLOW_LOCK_APPEARANCE="light" if self.light else "dark", FLOW_LOCK_ACCENT=self.accent,
                   FLOW_LOCK_REDUCE_MOTION="1" if self.reduce_motion else "0")
        try:
            # A session of its own: a terminal's hangup or Ctrl-C reaches neither it nor its lock.
            lock = subprocess.Popen([self.programs["quickshell"], "-p", self.programs["qml"]], env=env,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            log(f"cannot start the lock: {error}")
            return "failed"
        deadline = time.monotonic() + READY_TIMEOUT
        while not os.path.exists(self.ready_file):
            status = lock.poll()
            if status is not None:
                log(f"the lock exited ({status}) before it locked")
                return "failed"
            if time.monotonic() > deadline:
                log(f"the lock did not lock within {READY_TIMEOUT:g} s; stopping it")
                lock.kill()
                lock.wait()
                return "failed"
            time.sleep(POLL)
        self.locked()
        status = lock.wait()
        remove(self.ready_file)
        if status == 0:
            # lock.qml exits 0 only after PAM succeeded and it asked Niri to unlock; logind says whether Niri did.
            if wait_for(lambda: session_locked(self.env) is not True, UNLOCK_CONFIRM):
                return "unlocked"
            log("the lock exited 0, but logind still reports the session locked")
        else:
            log(f"the lock exited ({status}) without unlocking")
        remove(self.marker)  # until the next lock is up
        return "lost" if status == LOST else "died"

    def run_swaylock(self):
        """swaylock in Flow's theme, until it unlocks (True) or cannot lock at all (False)."""
        config = swaylock_config(self.programs["themes"], self.light, self.accent)
        failures = 0
        while failures < SWAYLOCK_TRIES:
            ready, ready_w = os.pipe()
            try:
                swaylock = subprocess.Popen([self.programs["swaylock"], "--config", config, "--ready-fd", str(ready_w)],
                                            env=self.env, stdin=subprocess.DEVNULL, pass_fds=(ready_w,),
                                            start_new_session=True)
            except OSError as error:
                os.close(ready)
                os.close(ready_w)
                log(f"cannot start swaylock: {error}")
                return False
            os.close(ready_w)
            # A newline once locked; nothing (end of file) if swaylock exits first.
            readable, _, _ = select.select([ready], [], [], READY_TIMEOUT)
            is_ready = bool(readable) and os.read(ready, 1) == b"\n"
            os.close(ready)
            if not readable:
                log(f"swaylock did not lock within {READY_TIMEOUT:g} s; stopping it")
                swaylock.kill()
            if is_ready:
                self.locked()
            status = swaylock.wait()
            if status == 0 and is_ready:
                return True
            if is_ready:
                # It held the lock and died: the session is still locked, and the next swaylock takes it over.
                log(f"swaylock exited ({status}) without unlocking")
                remove(self.marker)
                time.sleep(SWAYLOCK_PAUSE)
                continue
            failures += 1
            log(f"swaylock exited ({status}) before it locked")
            time.sleep(SWAYLOCK_PAUSE)
        log(f"swaylock could not lock {SWAYLOCK_TRIES} times; giving up")
        return False

    def attempt(self):
        """Flow's lock, started again as needed, then swaylock: 0 once unlocked; 1 if nothing could lock and the session was
        never locked; None if nothing could lock but the session is locked (a dead lock holds it, so give up is no option)."""
        service = pam_service(self.env)
        if not os.path.exists(os.path.join(PAM_DIR, service)):
            # The lock would turn down every password (PAM's "other" service); swaylock's service still works.
            log(f"no PAM service {service} in {PAM_DIR}")
        else:
            exits = []
            while True:
                outcome = self.run_lock()
                if outcome == "unlocked":
                    return 0
                if outcome == "failed":
                    break
                now = time.monotonic()
                exits = [t for t in exits if now - t < RESTART_WINDOW] + [now]
                if len(exits) >= RESTARTS:
                    log(f"the lock exited {RESTARTS} times within {RESTART_WINDOW:g} s")
                    break
        log("falling back to swaylock")
        if self.run_swaylock():
            return 0
        if self.has_locked or session_locked(self.env):
            return None
        return 1

    def run(self):
        remove(self.marker)
        try:
            while True:
                result = self.attempt()
                if result is not None:
                    return result
                log(f"the session is still locked and no lock is running; trying again in {RETRY_PAUSE:g} s")
                time.sleep(RETRY_PAUSE)
        finally:
            remove(self.marker)
            remove(self.ready_file)


def trial_log(env, what):
    """ADR-0020's daily log (session/trial_log.py): ``lock`` notes the places open as the lock goes on, ``unlock`` the
    ones without a window once it is off. In a process of its own, never waited for: the lock never waits on Flow's
    state. Only where the installed wrapper says so (FLOW_TRIAL_LOG=1). The time slept so far is read here, as the lock
    starts: before a suspend the lock is on before the machine sleeps, and the process noting places may run after."""
    if env.get("FLOW_TRIAL_LOG") != "1":
        return None
    extra = []
    if what == "lock" and hasattr(time, "CLOCK_BOOTTIME"):
        extra = ["--asleep", f"{time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC):.3f}"]
    try:
        return subprocess.Popen([sys.executable, "-S", "-P", "-m", "trial_log", what, *extra], env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        log(f"the daily log's {what} did not start: {exc}")
        return None


def into_desktop_slice(env):
    """The supervisor, and the locks it starts after this, go into a scope of their own in the user manager's
    session.slice (ADR-0019): never in swap, ahead of apps for CPU, never closed by systemd-oomd. Started from swayidle or a
    Niri binding, flow-lock is in that launcher's app scope, where oomd could close it with the session locked. Asked of
    the user manager with a short timeout; whatever the answer, the lock goes on where it is."""
    pid = os.getpid()
    deadline = time.monotonic() + SLICE_TIMEOUT
    try:
        done = subprocess.run(
            ["busctl", "--user", "--", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
             "org.freedesktop.systemd1.Manager", "StartTransientUnit", "ssa(sv)a(sa(sv))", f"flow-lock-{pid}.scope", "fail",
             "3", "PIDs", "au", "1", str(pid), "Slice", "s", "session.slice", "CollectMode", "s", "inactive-or-failed", "0"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            timeout=SLICE_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log(f"not moved into session.slice: {exc}")
        return
    if done.returncode:
        log(f"not moved into session.slice: {done.stderr.strip()}")
        return
    # The call returns once the job is queued; the move follows. A lock started before it would stay behind.
    scope = f"/flow-lock-{pid}.scope"
    while (cgroup := own_cgroup()) is not None and not cgroup.endswith(scope):
        if time.monotonic() > deadline:
            log(f"not yet in {scope} after {SLICE_TIMEOUT:g} s; locking from {cgroup}")
            return
        time.sleep(0.01)


def own_cgroup():
    """This process's cgroup (v2), or None where there is none to read (not Linux)."""
    try:
        with open("/proc/self/cgroup") as f:
            return f.read().strip().split("::", 1)[-1]
    except OSError:
        return None


def wait_for(test, timeout):
    end = time.monotonic() + timeout
    while not test():
        if time.monotonic() > end:
            return False
        time.sleep(POLL)
    return True


def parse(argv):
    """(programs, user arguments): the wrapper's options before "--", the caller's after it."""
    if "--" not in argv:
        raise SystemExit("flow-lock: the installed wrapper passes its programs before --")
    split = argv.index("--")
    own, user = argv[:split], argv[split + 1:]
    programs = {}
    for name, value in zip(own[::2], own[1::2]):
        if name.startswith("--") and name[2:] in ("quickshell", "qml", "swaylock", "themes"):
            programs[name[2:]] = value
    missing = {"quickshell", "qml", "swaylock", "themes"} - programs.keys()
    if missing or len(own) % 2:
        raise SystemExit(f"flow-lock: the wrapper's options are incomplete ({', '.join(sorted(missing)) or own})")
    return programs, user


def main(argv=None, env=None):
    programs, user = parse(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ if env is None else env)
    if user_swaylock_config(env):
        os.execve(programs["swaylock"], [programs["swaylock"], *user], env)
    daemon = any(arg in ("-f", "--daemonize") for arg in user)
    ignored = [arg for arg in user if arg not in ("-f", "--daemonize")]
    if ignored:
        log(f"ignoring {' '.join(ignored)} (swaylock's options apply only with a swaylock configuration of your own)")
    runtime = env.get("XDG_RUNTIME_DIR", "")
    light = appearance(env)[0]
    if not runtime or not os.path.isdir(runtime):
        log("no XDG_RUNTIME_DIR; locking with swaylock")
        config = swaylock_config(programs["themes"], light, accent(env))
        os.execve(programs["swaylock"], [programs["swaylock"], "--config", config, *(["-f"] if daemon else [])], env)
    # One supervisor per user: another flow-lock (Super+L while locked, a second lock-session) leaves the lock to it once the
    # session is locked (logind's word, else the supervisor's marker), and takes over if that supervisor ends first (it was
    # unlocking, or failed).
    lock_fd = os.open(os.path.join(runtime, "flow-lock.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    marker = os.path.join(runtime, "flow-lock.locked")
    deadline = time.monotonic() + DAEMON_TIMEOUT
    while True:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            hint = session_locked(env)
            if hint or (hint is None and os.path.exists(marker)):
                os.close(lock_fd)
                return 0
            if time.monotonic() > deadline:
                os.close(lock_fd)
                log(f"another flow-lock runs, and the session is not locked after {DAEMON_TIMEOUT:g} s")
                return 1
            time.sleep(0.1)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # No core dumps, for the supervisor and the locks it starts: a lock's core could hold a typed password, and systemd-coredump
    # keeps a crashed process from exiting (so from being replaced) until it has written the whole core.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    notify = None
    if daemon:
        ready, notify = os.pipe()
        if os.fork():
            os.close(notify)
            os.close(lock_fd)  # the supervisor's copy keeps the flock
            readable, _, _ = select.select([ready], [], [], DAEMON_TIMEOUT)
            return 0 if readable and os.read(ready, 1) == b"L" else 1
        os.close(ready)
        os.setsid()
        devnull = os.open(os.devnull, os.O_RDONLY)
        os.dup2(devnull, 0)
        os.close(devnull)
    into_desktop_slice(env)
    trial_log(env, "lock")
    try:
        result = Supervisor(programs, env, runtime, notify).run()
        if result == 0:
            trial_log(env, "unlock")
        return result
    finally:
        os.close(lock_fd)  # the flock ends with the supervisor


if __name__ == "__main__":
    sys.exit(main())
