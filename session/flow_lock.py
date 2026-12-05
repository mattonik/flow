"""flow-lock: Flow's lock screen and its supervisor (docs/engineering/ADR-0015-flow-lock.md).

The lock is a separate Quickshell program (lock.qml, Wayland's session-lock protocol and PAM). This supervisor starts it, starts
it again when it exits without a successful unlock, and falls back to swaylock when it cannot start, so the session is never left
open by a broken lock and its user is never left without a way to unlock. It never unlocks anything itself, and its own death
leaves its lock running: a session lock outlives its client in Niri, and a new client can take a dead lock over.

    flow-lock [-f]

-f returns once the screen is locked (swayidle's before-sleep and lock, Search's Lock screen); the supervisor goes on in the
background. Without it, flow-lock returns when the session is unlocked. A user's own swaylock configuration wins: with one,
flow-lock runs swaylock with it and these arguments, as Flow did before. The installed wrapper passes the programs and files
before "--": --quickshell, --qml, --swaylock and --themes (swaylock-dark.conf and swaylock-light.conf from the design tokens).

Exit status: 0 once unlocked (or, with -f, once locked; or when another flow-lock already supervises the lock); 1 if no lock
could be started at all.
"""

import fcntl
import os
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

    def locked(self):
        """The screen is locked (Flow's lock or swaylock): tell flow-lock -f's caller, and a second flow-lock -f."""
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
                   FLOW_LOCK_APPEARANCE="light" if self.light else "dark",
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
            return "unlocked"
        log(f"the lock exited ({status}) without unlocking")
        return "lost" if status == LOST else "died"

    def run_swaylock(self):
        """swaylock in Flow's theme, until it unlocks (True) or cannot lock at all (False)."""
        config = os.path.join(self.programs["themes"], f"swaylock-{'light' if self.light else 'dark'}.conf")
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
            with os.fdopen(ready, "rb") as pipe:
                is_ready = bool(pipe.read(1))  # a newline once locked; nothing if swaylock exits first
            if is_ready:
                self.locked()
            status = swaylock.wait()
            if status == 0 and is_ready:
                return True
            if is_ready:
                # It held the lock and died: the session is still locked, and the next swaylock takes it over.
                log(f"swaylock exited ({status}) without unlocking")
                time.sleep(SWAYLOCK_PAUSE)
                continue
            failures += 1
            log(f"swaylock exited ({status}) before it locked")
            time.sleep(SWAYLOCK_PAUSE)
        log(f"swaylock could not lock {SWAYLOCK_TRIES} times; giving up")
        return False

    def run(self):
        remove(self.marker)
        exits = []
        try:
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
            return 0 if self.run_swaylock() else 1
        finally:
            remove(self.marker)
            remove(self.ready_file)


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
        config = os.path.join(programs["themes"], f"swaylock-{'light' if light else 'dark'}.conf")
        os.execve(programs["swaylock"], [programs["swaylock"], "--config", config, *(["-f"] if daemon else [])], env)
    # One supervisor per user: another flow-lock (Super+L while locked, a second lock-session) leaves the lock to it.
    lock_fd = os.open(os.path.join(runtime, "flow-lock.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock_fd)
        if daemon:
            return 0 if wait_for(lambda: os.path.exists(os.path.join(runtime, "flow-lock.locked")), DAEMON_TIMEOUT) else 1
        return 0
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
    return Supervisor(programs, env, runtime, notify).run()


if __name__ == "__main__":
    sys.exit(main())
