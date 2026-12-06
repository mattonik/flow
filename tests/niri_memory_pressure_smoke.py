#!/usr/bin/env python3
r"""Floe under memory pressure (docs/engineering/ADR-0019-memory-pressure.md), in the test guest's Niri session.

A deliberate memory hog (tests/memory_hog.py) is opened as a user opens an app: from its desktop entry, by Flow's own
launch path (``flow-search --open app``, as Search runs it, from inside the desktop's slice as the shell runs it). The
shell under test runs as a transient unit in the installed flow-shell unit's slice, with its own state, config (the
appearance) and data folders: the hog's desktop entry is there, so the shell can name it. Run it with the installed shell
stopped and the guest's screen lock held (tests/run_memory_pressure_smoke.sh does both).

Groups (``--group``):

- ``swap`` (memory runs out): the hog grows past the guest's memory and zram, keeping every page in use. Checked: the
  shell under test and Niri are in session.slice; the hog runs in this user's app.slice, in a scope named for its desktop
  entry (``app-flow-flow\x2dtest\x2dmemory\x2dhog-<random>.scope``, session/launching.py); swap filled past 85% (else
  nothing below means anything); systemd-oomd killed the hog, for ``memory-used`` (its ``Killed`` signal for the hog's
  cgroup), and nothing else; Niri, the shell and its controller are the same processes afterwards and the shell's unit
  never restarted; session.slice held no swap at any sample, and Niri and the shell none at the end; every answer came,
  and Niri (its socket), the controller (its socket) and the shell (a new ``quickshell ipc`` client each time) answered
  within the limits below, from a sampler in session.slice; the shell showed "Memory Hog was closed" as a banner within
  5 s of the kill, the banner was still up 7 s later (critical urgency: a normal banner goes after about 5.4 s) and the
  notice is in its inbox.
- ``pressure`` (one app thrashing): the hog's own scope is held to 128 MiB with no swap, so it stalls in reclaim and only
  app.slice is under pressure. Checked as above, but pressure on app.slice past 60% in place of the swap, the kill for
  ``memory-pressure``, and no limits on the answers.
- ``cpu``: twice as many busy processes as CPUs in an app scope for 40 s. The answers within their limits, and a burst
  of work in session.slice (as many processes as CPUs) under 1.75 times as long as alone.

``--measure`` prints every sample and leaves out the limits, for choosing values. ``--neutralise`` switches one value off
at run time, through a runtime drop-in removed at the end: ``oomd`` (app.slice's ManagedOOMSwap and
ManagedOOMMemoryPressure back to auto), ``swap`` (session.slice's MemorySwapMax back to infinity), ``cpu`` (its CPUWeight
back to 100). Call sites are neutralised by running mutant copies: ``--search-session`` (the session/ folder flow-search
runs: launching.py), ``--controller-session`` (the one the shell's controller runs) and ``--shell`` (shell.qml);
``--shell-slice`` moves the shell under test. tests/run_memory_pressure_mutants.sh runs them all.

Arguments: ``--work DIR`` (a folder of the run's own), ``--checkout DIR`` (default: this file's), ``--appearance
dark|light``, ``--shots DIR`` (a screenshot of the banner, once it has stayed up 7 s). Nothing is left running: the shell, the sampler, the
launcher and the bursts are transient units of the run's own tag, stopped at the end; the hog is stopped by its pid if
it outlives its own deadline.
"""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
UID = os.getuid()
USER = f"/sys/fs/cgroup/user.slice/user-{UID}.slice/user@{UID}.service"
APP_ID = "flow-test-memory-hog"
APP_NAME = "Memory Hog"
HOG_DEADLINE = 150.0  # s: the hog exits by itself after this, whatever happens
WAIT = HOG_DEADLINE + 30  # s the smoke waits for the hog to go before it stops it by pid
SAMPLE = 0.5  # s between samples
# Limits through the pressure, at most, for any one answer (the guest's figures are in ADR-0019).
NIRI_LIMIT_MS = 250
CONTROLLER_LIMIT_MS = 250
SHELL_LIMIT_MS = 1500
SHELL_CPU_LIMIT_MS = 1500
BANNER_WAIT = 5.0
BANNER_STAYS = 7.0  # s the banner must stay up: critical stays, normal goes after 5 s seen (5.4 s, niri_notification_banner_smoke)
CPU_SECONDS = 40
BURST_WORK = 90_000_000  # loop steps: about 1.6 s of one CPU in the guest
# An even share against twice as many busy apps as CPUs takes about 2x (2.15x measured); session.slice's CPUWeight=500
# gives it five sixths, about 1.2x in theory (1.46x measured with a third of this burst).
BURST_LIMIT = 1.75
# Each piece switched off at run time, by a runtime drop-in the run removes at the end.
NEUTRALISE = {"oomd": [("app.slice", "ManagedOOMMemoryPressure=auto"), ("app.slice", "ManagedOOMSwap=auto")],
              "swap": [("session.slice", "MemorySwapMax=infinity")],
              "cpu": [("session.slice", "CPUWeight=100")]}

# What modules/flow.nix sets, as the user manager shows it: checked before a run, so that a build without one of them
# (an older generation installed) stops the run here, rather than failing a later check for the wrong reason.
POLICY = {("app.slice", "ManagedOOMSwap"): "kill", ("app.slice", "ManagedOOMMemoryPressure"): "kill",
          ("session.slice", "MemorySwapMax"): "0", ("session.slice", "CPUWeight"): "500"}


class Failed(RuntimeError):
    pass


def run(*args, check=True, env=None, timeout=60):
    result = subprocess.run(args, capture_output=True, text=True, env=env, timeout=timeout)
    if check and result.returncode != 0:
        raise Failed(f"{' '.join(map(str, args))} exited {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def systemctl(*args, check=True):
    return run("systemctl", "--user", *args, check=check)


def show(unit, prop):
    return systemctl("show", unit, "-p", prop, "--value").strip()


def cgroup_of(pid):
    try:
        return Path(f"/proc/{pid}/cgroup").read_text().strip().split("::", 1)[1]
    except (OSError, IndexError):
        return None


def read(path, default=""):
    try:
        return Path(path).read_text()
    except OSError:
        return default


def full_avg10(path):
    match = re.search(r"^full avg10=([0-9.]+)", read(path), re.M)
    return float(match[1]) if match else None


def meminfo():
    return {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in read("/proc/meminfo").splitlines())}


def vm_swap_kib(pid):
    match = re.search(r"^VmSwap:\s+(\d+)", read(f"/proc/{pid}/status"), re.M)
    return int(match[1]) if match else None


def wrapper_line(path, prefix):
    """The line of an installed wrapper script that starts with ``prefix``."""
    for line in Path(path).read_text().splitlines():
        if line.startswith(prefix):
            return line
    raise Failed(f"{path} has no line starting {prefix!r}")


def controller_socket(state_home):
    import hashlib
    return Path(os.environ["XDG_RUNTIME_DIR"]) / f"flow-controller-{hashlib.md5(state_home.encode()).hexdigest()[:12]}.sock"


def ask_socket(path, request, reply_key=None):
    """One request and its first answer line, in milliseconds."""
    start = time.monotonic()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(60)
        s.connect(str(path))
        s.sendall(request)
        buffer = b""
        while True:
            data = s.recv(1 << 16)
            if not data:
                raise ConnectionError("closed")
            buffer += data
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if reply_key is None or reply_key.encode() in line:
                    return (time.monotonic() - start) * 1000, line


# The sampler: runs in session.slice (``sample`` subcommand) -------------------------------------------------------

def sample_main(out, stop, shell, state_home):
    niri = os.environ["NIRI_SOCKET"]
    controller = controller_socket(state_home)
    log = open(out, "a", buffering=1)
    shell_times = []
    lock = threading.Lock()

    def shell_loop():
        while not Path(stop).exists():
            start = time.monotonic()
            # No timeout=: subprocess polls in doubling steps and would round every time up.
            child = subprocess.Popen(["quickshell", "ipc", "-p", shell, "call", "desk", "desk_state"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            code = child.wait()
            with lock:
                shell_times.append([round(time.time(), 3), round((time.monotonic() - start) * 1000, 1), code])
            time.sleep(SAMPLE)

    threading.Thread(target=shell_loop, daemon=True).start()
    while not Path(stop).exists():
        row = {"t": round(time.time(), 3)}
        try:
            row["niri_ms"] = round(ask_socket(niri, b'"Version"\n')[0], 1)
        except OSError as exc:
            row["niri_err"] = str(exc)
        try:
            row["controller_ms"] = round(ask_socket(controller, b'{"get": "stats"}\n', '"reply"')[0], 1)
        except OSError as exc:
            row["controller_err"] = str(exc)
        row["psi_full"] = full_avg10("/proc/pressure/memory")
        row["app_full"] = full_avg10(f"{USER}/app.slice/memory.pressure")
        row["session_full"] = full_avg10(f"{USER}/session.slice/memory.pressure")
        row["session_swap"] = int(read(f"{USER}/session.slice/memory.swap.current", "-1") or -1)
        stat = dict(line.split() for line in read(f"{USER}/session.slice/memory.stat").splitlines() if line.count(" ") == 1)
        row["session_pgmajfault"] = int(stat.get("pgmajfault", -1))
        row["session_file"] = int(stat.get("file", -1))
        row["session_anon"] = int(stat.get("anon", -1))
        info = meminfo()
        row["swap_used_mib"] = (info.get("SwapTotal", 0) - info.get("SwapFree", 0)) // 1024
        row["available_mib"] = info.get("MemAvailable", 0) // 1024
        with lock:
            row["shell"], shell_times[:] = list(shell_times), []
        log.write(json.dumps(row) + "\n")
        time.sleep(SAMPLE)


# The run ----------------------------------------------------------------------------------------------------------

class Run:
    def __init__(self, args):
        self.args = args
        self.tag = secrets.token_hex(3)
        self.work = Path(args.work).resolve()
        self.checkout = Path(args.checkout).resolve()
        self.dir = self.work / f"run-{self.tag}"
        self.units = []  # transient units of ours, stopped at the end
        self.dropins = []  # runtime drop-ins of ours, removed at the end
        self.children = []
        self.hog_pid = None
        self.kills = []  # [monotonic, wall clock, cgroup, reason] from oomd's signal
        self.results = []

    def check(self, ok, what, detail=""):
        self.results.append((bool(ok), what))
        print(f"{'ok  ' if ok else 'FAIL'} {what}{(': ' + detail) if detail else ''}", flush=True)
        if not ok and not self.args.keep_going:
            raise Failed(what)

    # Setup ------------------------------------------------------------------------------------------------------

    def neutralise(self):
        control = Path(os.environ["XDG_RUNTIME_DIR"]) / "systemd/user.control"
        before = {p for p in control.rglob("*.conf")} if control.exists() else set()
        settings = list(NEUTRALISE.get(self.args.neutralise, [])) + [tuple(s.split(":", 1)) for s in self.args.set]
        for unit, setting in settings:
            systemctl("set-property", "--runtime", unit, setting)
        self.dropins = sorted({p for p in control.rglob("*.conf")} - before) if control.exists() else []
        print(f"set at run time: {settings} ({[str(p) for p in self.dropins]})", flush=True)

    def installed_policy(self):
        """Stops the run if the installed system lacks a value of ADR-0019 that was not switched off on purpose."""
        settings = list(NEUTRALISE.get(self.args.neutralise, [])) + [tuple(s.split(":", 1)) for s in self.args.set]
        changed = {(unit, setting.split("=", 1)[0]) for unit, setting in settings}
        wrong = {f"{unit} {prop}={show(unit, prop)!r}": want for (unit, prop), want in POLICY.items()
                 if (unit, prop) not in changed and show(unit, prop) != want}
        if wrong:
            raise Failed(f"the installed system lacks ADR-0019's policy (an older generation?): {wrong}, expected as shown")

    def wrappers(self):
        """flow-search and flow-controller as installed, but running the given session/ folders."""
        bindir = self.dir / "bin"
        bindir.mkdir(parents=True)
        installed = {name: Path(shutil.which(name)).resolve() for name in ("flow-search", "flow-controller")}
        for name, session in (("flow-search", self.args.search_session), ("flow-controller", self.args.controller_session)):
            text = installed[name].read_text()
            new = re.sub(r'^export PYTHONPATH=.*$', f'export PYTHONPATH="{Path(session).resolve()}"', text, count=1, flags=re.M)
            if new == text:
                raise Failed(f"{installed[name]} sets no PYTHONPATH")
            (bindir / name).write_text(new)
            (bindir / name).chmod(0o755)
        self.gdbus = str(Path(wrapper_line(installed["flow-controller"], "export PATH=").split('"')[1].split(":")[0]) / "gdbus")
        if not Path(self.gdbus).exists():
            raise Failed(f"no gdbus at {self.gdbus}")
        return bindir

    def desktop_entry(self):
        apps = self.dir / "data/applications"
        apps.mkdir(parents=True)
        hog = [sys.executable, str(self.checkout / "tests/memory_hog.py"), "--max", str(self.hog_max_mib()),
               "--deadline", str(HOG_DEADLINE), "--pidfile", str(self.dir / "hog.pid"), "--log", str(self.dir / "hog.log")]
        (apps / f"{APP_ID}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nExec={' '.join(hog)}\nTerminal=false\nNoDisplay=true\n")
        return apps / f"{APP_ID}.desktop"

    def hog_max_mib(self):
        if self.args.hog_max:
            return self.args.hog_max
        if self.args.group == "pressure":
            return 1024
        info = meminfo()
        if self.args.group == "hold":
            # A GiB past the memory: swap about three quarters full, below oomd's 90%, so nothing closes it.
            return info["MemTotal"] // 1024 + 1024
        # Past the memory and the swap together, so that it can only end by a kill or its deadline.
        return (info["MemTotal"] + info.get("SwapTotal", 0)) // 1024 + 1024

    def start_shell(self, bindir):
        config = self.dir / "config"
        config.mkdir()
        (config / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        if self.args.appearance == "light":
            (config / "floe-appearance.ini").write_text("[General]\nlightMode=true\n")
        self.state_home = str(self.dir / "state")
        slice_ = self.args.shell_slice or show("flow-shell.service", "Slice")
        unit = f"flow-test-mp-shell-{self.tag}.service"
        path = os.environ.get("PATH", "")
        run("systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}", f"--slice={slice_}",
            "-E", "FLOW_APP_SCOPES=1", "-E", f"PATH={bindir}:{path}", "-E", f"XDG_CONFIG_HOME={config}",
            "-E", f"XDG_STATE_HOME={self.state_home}", "-E", f"XDG_DATA_HOME={self.dir / 'data'}",
            "quickshell", "-p", str(self.shell))
        self.units.append(unit)
        end = time.monotonic() + 30
        while time.monotonic() < end:
            if run("quickshell", "ipc", "-p", str(self.shell), "call", "desk", "desk_state", check=False).strip() in ("open", "closed"):
                break
            time.sleep(0.3)
        else:
            raise Failed("the shell under test did not answer its IPC within 30 s")
        self.shell_pid = int(show(unit, "MainPID"))
        end = time.monotonic() + 15
        while time.monotonic() < end and not controller_socket(self.state_home).exists():
            time.sleep(0.2)
        self.controller_pid = json.loads(ask_socket(controller_socket(self.state_home), b'{"get": "stats"}\n', '"reply"')[1])["reply"]["pid"]
        # The shell owns the session's notification server: a quiet probe (low urgency: no banner) reaches its inbox.
        run("busctl", "--user", "--", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", "flow-test", "0", "", f"probe {self.tag}", "", "0",
            "1", "urgency", "y", "0", "-1")
        end = time.monotonic() + 5
        while f"probe {self.tag}" not in self.ipc("inbox"):
            if time.monotonic() > end:
                raise Failed("the shell under test does not own the session's notification server (is the installed shell stopped?)")
            time.sleep(0.2)

    def ipc(self, function):
        return run("quickshell", "ipc", "-p", str(self.shell), "call", "desk", function, check=False).strip()

    def start_sampler(self):
        unit = f"flow-test-mp-sampler-{self.tag}.service"
        self.samples = self.dir / "samples.jsonl"
        self.stop_file = self.dir / "sampler.stop"
        run("systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}", "--slice=session.slice", "-p", "RuntimeMaxSec=900",
            "-E", f"PATH={os.environ.get('PATH', '')}",
            sys.executable, "-I", str(Path(__file__).resolve()), "sample", str(self.samples), str(self.stop_file),
            str(self.shell), self.state_home)
        self.units.append(unit)

    def watch_oomd(self):
        sys.path.insert(0, str(self.checkout / "session"))
        import oom_notice
        child = subprocess.Popen([self.gdbus, *oom_notice.MONITOR[1:]], stdout=subprocess.PIPE, text=True, bufsize=1)
        self.children.append(child)

        def reader():
            for line in child.stdout:
                killed = oom_notice.parse_killed(line)
                if killed:
                    self.kills.append([time.monotonic(), time.time(), *killed])
        threading.Thread(target=reader, daemon=True).start()
        time.sleep(0.5)

    def launch_hog(self, desktop):
        unit = f"flow-test-mp-launcher-{self.tag}.scope"
        self.units.append(unit)
        self.launched = time.monotonic()
        # From the desktop's slice, as the shell's own `flow-search --open` runs inside its unit.
        run("systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", "--slice=session.slice",
            "--", "env", "FLOW_APP_SCOPES=1", f"XDG_DATA_HOME={self.dir / 'data'}",
            str(self.dir / "bin/flow-search"), "--open", "app", str(desktop))
        end = time.monotonic() + 15
        while not (self.dir / "hog.pid").exists():
            if time.monotonic() > end:
                raise Failed("the hog did not start")
            time.sleep(0.1)
        self.hog_pid = int((self.dir / "hog.pid").read_text())
        self.hog_cgroup = cgroup_of(self.hog_pid)
        print(f"hog pid {self.hog_pid} in {self.hog_cgroup}", flush=True)
        if self.args.group == "pressure" and self.hog_cgroup and "/app.slice/" in self.hog_cgroup:
            # One app thrashing, the rest of the system not: the hog's own scope held to 128 MiB with no swap, so it
            # stalls in reclaim, which counts as memory pressure on app.slice (test apparatus, removed with the scope).
            scope = self.hog_cgroup.rsplit("/", 1)[1]
            systemctl("set-property", "--runtime", scope, "MemoryHigh=128M", "MemorySwapMax=0")
            self.scope_dropins = Path(os.environ["XDG_RUNTIME_DIR"]) / f"systemd/user.control/{scope}.d"

    def hog_alive(self):
        return self.hog_pid is not None and "memory_hog.py" in read(f"/proc/{self.hog_pid}/cmdline").replace("\0", " ")

    def stop_hog(self):
        if self.hog_alive():
            os.kill(self.hog_pid, signal.SIGKILL)
            print(f"stopped the hog (pid {self.hog_pid}) by its pid", flush=True)

    # Checks -----------------------------------------------------------------------------------------------------

    def samples_rows(self):
        return [json.loads(line) for line in read(self.samples).splitlines() if line.strip()]

    def body(self):
        self.dir.mkdir(parents=True)
        self.shell = Path(self.args.shell).resolve()
        print(f"installed system: {os.path.realpath('/run/current-system')}", flush=True)
        if self.args.neutralise or self.args.set:
            self.neutralise()
        self.installed_policy()
        if meminfo().get("SwapTotal", 0) == 0:
            raise Failed("no swap: the swap check would mean nothing (the module turns zram on)")
        held = int(read(f"{USER}/session.slice/memory.swap.current", "0") or 0)
        if held:
            raise Failed(f"session.slice already holds {held >> 10} KiB of swap from before (a mutant run?): swapoff and swapon the zram device first")
        bindir = self.wrappers()
        desktop = self.desktop_entry()
        self.start_shell(bindir)
        niri_pid = int(show("niri.service", "MainPID"))
        self.check(cgroup_of(self.shell_pid).startswith(f"/user.slice/user-{UID}.slice/user@{UID}.service/session.slice/"),
                   "the shell under test runs in session.slice (the installed flow-shell unit's slice)", cgroup_of(self.shell_pid))
        self.check(cgroup_of(niri_pid) == f"/user.slice/user-{UID}.slice/user@{UID}.service/session.slice/niri.service",
                   "Niri runs in session.slice", cgroup_of(niri_pid))
        restarts = show(self.units[0], "NRestarts")
        self.start_sampler()
        self.watch_oomd()
        time.sleep(3)  # a baseline before the hog
        self.baseline_end = time.time()
        self.launch_hog(desktop)
        apps = f"/user.slice/user-{UID}.slice/user@{UID}.service/app.slice/"
        scope = re.fullmatch(re.escape(apps) + r"app-flow-flow\\x2dtest\\x2dmemory\\x2dhog-[0-9a-f]{8}\.scope", self.hog_cgroup or "")
        if not scope:
            self.stop_hog()  # in the desktop's slice it could only end the hard way
        self.check(scope, "the hog runs in app.slice, in a scope named for its desktop entry", self.hog_cgroup)

        end = self.launched + WAIT
        while self.hog_alive() and time.monotonic() < end:
            time.sleep(0.5)
        gone_after = time.monotonic() - self.launched
        timed_out = self.hog_alive()
        self.stop_hog()
        # oomd's signal can reach the monitor after the hog is gone: wait for it a moment.
        signal_wait = time.monotonic() + 3
        while (kill := next((k for k in self.kills if k[2] == self.hog_cgroup), None)) is None and time.monotonic() < signal_wait:
            time.sleep(0.1)
        killed_at, killed_wall = (kill[0], kill[1]) if kill else (None, None)
        banner_seen = banner_up = None
        if killed_at:
            # The banner, looked for from the kill on.
            end = killed_at + BANNER_WAIT
            while time.monotonic() < end + 0.5:
                if self.ipc("banner") == f"{APP_NAME} was closed":
                    banner_seen = time.monotonic() - killed_at
                    break
                time.sleep(0.2)
        if banner_seen is not None:
            # Then that it stays up to BANNER_STAYS (a normal banner would have gone), watched the whole time: gone is two
            # answers in a row without it (one slow or failed `quickshell ipc` is not the banner going), and it must
            # still be there at the end.
            shown = killed_at + banner_seen
            misses = 0
            while time.monotonic() < shown + BANNER_STAYS:
                misses = 0 if self.ipc("banner") == f"{APP_NAME} was closed" else misses + 1
                if misses == 2:
                    banner_up = time.monotonic() - shown
                    break
                time.sleep(0.2)
            if banner_up is None and self.ipc("banner") != f"{APP_NAME} was closed":
                banner_up = time.monotonic() - shown
            if banner_up is None and self.args.shots:
                Path(self.args.shots).mkdir(parents=True, exist_ok=True)
                run("grim", str(Path(self.args.shots) / f"memory-notice-{self.args.group}-{self.args.appearance}.png"))
        Path(self.stop_file).touch()
        time.sleep(1.5)
        rows = self.samples_rows()
        hog_log = [json.loads(line) for line in read(self.dir / "hog.log").splitlines() if line.strip()]
        grown = max((r[1] for r in hog_log if isinstance(r[0], (int, float))), default=0)
        print(f"hog: grew to {grown} MiB; gone {gone_after:.1f} s after launch{' (by its pid, at the deadline)' if timed_out else ''}", flush=True)
        if self.args.measure:
            for row in rows:
                print(json.dumps(row), flush=True)
        window = [r for r in rows if r["t"] > self.baseline_end and (killed_wall is None or r["t"] <= killed_wall + 1)]
        peak_app = max((r["app_full"] or 0 for r in window), default=0)
        peak_swap = max((r["swap_used_mib"] for r in window), default=0)
        swap_total = meminfo().get("SwapTotal", 0) // 1024
        self.report(rows, window)
        if self.args.group == "swap":
            self.check(peak_swap > 0.85 * swap_total, "memory ran out: swap filled past 85% of its size", f"{peak_swap} of {swap_total} MiB at most")
        elif self.args.group == "hold":
            self.check(peak_swap > 0.5 * swap_total, "memory stayed full: swap held past half its size", f"{peak_swap} of {swap_total} MiB at most")
        else:
            self.check(peak_app > 60, "memory pressure on app.slice rose past oomd's 60%", f"peak full avg10 {peak_app}%")
        if self.args.group == "hold":
            self.check(any(r[0] == "deadline" for r in hog_log) and not kill, "nothing closed the hog: it ran to its deadline",
                       f"gone {gone_after:.1f} s after launch; kills seen: {self.kills}")
        else:
            reason = {"swap": "memory-used", "pressure": "memory-pressure"}[self.args.group]
            self.check(kill is not None and kill[3] == reason, f"systemd-oomd killed the hog, for {reason}",
                       f"{killed_at - self.launched:.1f} s after launch, for {kill[3]}" if kill else f"kills seen: {self.kills}")
        others = [k[2:] for k in self.kills if k[2] != self.hog_cgroup]
        self.check(not others, "systemd-oomd killed nothing else", str(others))
        self.check(int(show("niri.service", "MainPID")) == niri_pid, "Niri is the same process")
        self.check(show(self.units[0], "ActiveState") == "active" and int(show(self.units[0], "MainPID")) == self.shell_pid
                   and show(self.units[0], "NRestarts") == restarts, "the shell under test is the same process, never restarted")
        stats = json.loads(ask_socket(controller_socket(self.state_home), b'{"get": "stats"}\n', '"reply"')[1])["reply"]
        self.check(stats["pid"] == self.controller_pid, "the shell's controller is the same process")
        session_swap = max((r["session_swap"] for r in rows), default=-1)
        self.check(session_swap == 0, "session.slice held no swap at any sample", f"{session_swap // 1024} KiB at most")
        swapped = {"niri": vm_swap_kib(niri_pid), "shell": vm_swap_kib(self.shell_pid)}
        self.check(swapped == {"niri": 0, "shell": 0}, "Niri and the shell hold no swap at the end", f"{swapped} KiB")
        if not self.args.measure and self.args.group in ("swap", "hold"):
            self.limits(window)
        if self.args.group == "hold":
            return
        self.check(banner_seen is not None, f'the shell showed "{APP_NAME} was closed" within {BANNER_WAIT:.0f} s of the kill',
                   f"{banner_seen:.1f} s" if banner_seen is not None else f"banner: {self.ipc('banner')!r}")
        self.check(banner_up is None, f"the banner was still up {BANNER_STAYS:.0f} s after it showed (critical urgency)",
                   f"gone after {banner_up:.1f} s" if banner_up is not None else "")
        self.check(f"{APP_NAME} was closed" in json.loads(self.ipc("inbox") or "[]"), "the notice stays in the shell's inbox")

    def body_cpu(self):
        """``cpu``: twice as many busy processes as CPUs, in an app scope, for CPU_SECONDS; the desktop's answers meanwhile."""
        self.dir.mkdir(parents=True)
        self.shell = Path(self.args.shell).resolve()
        print(f"installed system: {os.path.realpath('/run/current-system')}", flush=True)
        if self.args.neutralise or self.args.set:
            self.neutralise()
        self.installed_policy()
        bindir = self.wrappers()
        self.desktop_entry()
        self.start_shell(bindir)
        self.start_sampler()
        time.sleep(3)
        self.baseline_end = time.time()
        unit = f"app-flow-test-cpu-hog-{self.tag}.scope"
        self.units.append(unit)
        busy = "import time\nend = time.monotonic() + %d\nwhile time.monotonic() < end: pass\n" % CPU_SECONDS
        children = " & ".join([f"{sys.executable} -c '{busy}'"] * (2 * os.cpu_count())) + " & wait"
        self.burst_times = {"idle": self.burst()}
        hog = subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit={unit}", "-p",
                                f"RuntimeMaxSec={CPU_SECONDS + 30}", "--", "sh", "-c", children])
        self.children.append(hog)
        time.sleep(5)
        self.burst_times["busy"] = self.burst()
        hog.wait(timeout=CPU_SECONDS + 60)
        end_wall = time.time()
        Path(self.stop_file).touch()
        time.sleep(1.5)
        rows = self.samples_rows()
        window = [r for r in rows if self.baseline_end < r["t"] <= end_wall]
        self.report(rows, window)
        burst = self.burst_times
        print(f"desktop burst: {burst['idle']:.2f} s idle, {burst['busy']:.2f} s beside the busy apps "
              f"({burst['busy'] / burst['idle']:.2f}x)", flush=True)
        if not self.args.measure:
            self.limits(window, cpu=True)
            self.check(burst["busy"] < BURST_LIMIT * burst["idle"],
                       f"a burst of work in session.slice took under {BURST_LIMIT}x as long beside busy apps as alone",
                       f"{burst['busy'] / burst['idle']:.2f}x")

    def burst(self):
        """Seconds for as many processes as CPUs, each doing BURST_WORK loop steps, in session.slice: the desktop drawing
        while apps keep every CPU busy needs this share of the CPU."""
        code = f"for _ in range({BURST_WORK}): pass"
        script = " & ".join([f"{sys.executable} -c '{code}'"] * os.cpu_count()) + " & wait"
        start = time.monotonic()
        run("systemd-run", "--user", "--quiet", "--collect", "--wait", "--pipe", "--slice=session.slice",
            f"--unit=flow-test-mp-burst-{self.tag}-{secrets.token_hex(2)}.service", "sh", "-c", script, timeout=120)
        return time.monotonic() - start

    def report(self, rows, window):
        def summary(values):
            if not values:
                return "none"
            values = sorted(values)
            return f"median {statistics.median(values):.0f} ms, p95 {values[int(len(values) * 0.95) - 1 if len(values) > 1 else 0]:.0f} ms, max {values[-1]:.0f} ms (n={len(values)})"
        base = [r for r in rows if r["t"] <= self.baseline_end]
        for label, part in (("baseline", base), ("pressure", window)):
            print(f"{label}: niri {summary([r['niri_ms'] for r in part if 'niri_ms' in r])}; "
                  f"controller {summary([r['controller_ms'] for r in part if 'controller_ms' in r])}; "
                  f"shell ipc {summary([s[1] for r in part for s in r['shell']])}", flush=True)
        if window:
            print(f"pressure: peak app.slice full avg10 {max(r['app_full'] or 0 for r in window)}%, system {max(r['psi_full'] or 0 for r in window)}%, "
                  f"session.slice {max(r['session_full'] or 0 for r in window)}%; session major faults +"
                  f"{window[-1]['session_pgmajfault'] - window[0]['session_pgmajfault']}; session file pages "
                  f"{window[0]['session_file'] >> 20}→{min(r['session_file'] for r in window) >> 20} MiB; swap used up to "
                  f"{max(r['swap_used_mib'] for r in window)} MiB; available down to {min(r['available_mib'] for r in window)} MiB", flush=True)

    def limits(self, window, cpu=False):
        niri = [r["niri_ms"] for r in window if "niri_ms" in r]
        controller = [r["controller_ms"] for r in window if "controller_ms" in r]
        shell = [s[1] for r in window for s in r["shell"] if s[2] == 0]
        errors = [r for r in window if "niri_err" in r or "controller_err" in r] + [s for r in window for s in r["shell"] if s[2] != 0]
        self.check(not errors, "every answer came", str(errors[:3]))
        self.check(niri and max(niri) < NIRI_LIMIT_MS, f"Niri answered within {NIRI_LIMIT_MS} ms throughout", f"max {max(niri, default=-1):.0f} ms")
        self.check(controller and max(controller) < CONTROLLER_LIMIT_MS, f"the controller answered within {CONTROLLER_LIMIT_MS} ms throughout",
                   f"max {max(controller, default=-1):.0f} ms")
        limit = SHELL_CPU_LIMIT_MS if cpu else SHELL_LIMIT_MS
        self.check(shell and max(shell) < limit, f"the shell answered its IPC within {limit} ms throughout",
                   f"max {max(shell, default=-1):.0f} ms")

    def cleanup(self):
        if hasattr(self, "stop_file"):
            Path(self.stop_file).touch()
        self.stop_hog()
        for child in self.children:
            if child.poll() is None:
                child.terminate()
                child.wait()
        for unit in reversed(self.units):
            systemctl("stop", unit, check=False)
            systemctl("reset-failed", unit, check=False)
        for path in self.dropins:
            path.unlink(missing_ok=True)
        if getattr(self, "scope_dropins", None):
            shutil.rmtree(self.scope_dropins, ignore_errors=True)
        if self.dropins:
            systemctl("daemon-reload")
            print("runtime drop-ins removed", flush=True)
        left = run("pgrep", "-u", str(UID), "-f", f"memory_hog.py .*{re.escape(str(self.dir))}", check=False).split()
        if left:
            print(f"FAIL processes of this run still running: {left}", flush=True)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "sample":
        return sample_main(*sys.argv[2:6])
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True)
    parser.add_argument("--checkout", default=str(HERE.parent))
    parser.add_argument("--shell", default=None)
    parser.add_argument("--search-session", default=None)
    parser.add_argument("--controller-session", default=None)
    parser.add_argument("--group", choices=("swap", "hold", "pressure", "cpu"), default="swap")
    parser.add_argument("--appearance", choices=("dark", "light"), default="dark")
    parser.add_argument("--shots")
    parser.add_argument("--shell-slice", help="the shell under test's slice (default: the installed flow-shell unit's)")
    parser.add_argument("--neutralise", choices=tuple(NEUTRALISE))
    parser.add_argument("--measure", action="store_true")
    parser.add_argument("--set", action="append", default=[], help="UNIT:PROPERTY=VALUE, at run time, for measuring")
    parser.add_argument("--hog-max", type=int, help="MiB the hog grows to and holds (default: past memory and swap)")
    parser.add_argument("--keep-going", action="store_true")
    args = parser.parse_args()
    session = Path(args.checkout) / "session"
    args.shell = args.shell or str(session / "shell.qml")
    args.search_session = args.search_session or str(session)
    args.controller_session = args.controller_session or str(session)
    r = Run(args)
    try:
        r.body_cpu() if args.group == "cpu" else r.body()
    except Failed as exc:
        print(f"FAILED: {exc}", flush=True)
        return 1
    finally:
        r.cleanup()
    failed = [what for ok, what in r.results if not ok]
    print("FAILED: " + "; ".join(failed) if failed else "PASSED", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
