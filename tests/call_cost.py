"""What the in-use sign costs during a call (ADR-0023; docs/performance.md, *The in-use sign during a call*): the parts of
tests/niri_call_smoke.py's cost phase that read /proc, PipeWire and the controller's socket.

Nothing here times a child with ``subprocess``'s ``timeout=``: that polls in doubling steps (about 20 ms reads as 33).
CPU is counted over the window, from /proc's tick counters at its two ends, never as ``ps``'s lifetime average.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "session"))
import in_use  # noqa: E402

TICK = os.sysconf("SC_CLK_TCK")


def cpu_ticks(pid):
    """User plus system CPU seconds of process ``pid`` so far, or None when it has gone."""
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return None
    return (int(fields[11]) + int(fields[12])) / TICK


def rss_kib(pid):
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


def children(pid, comm):
    """The pids of ``pid``'s children named ``comm``."""
    try:
        found = [int(c) for c in Path(f"/proc/{pid}/task/{pid}/children").read_text().split()]
    except OSError:
        return []
    named = []
    for child in found:
        try:
            if Path(f"/proc/{child}/comm").read_text().strip() == comm:
                named.append(child)
        except OSError:
            pass
    return named


def percent(before, after, seconds):
    """CPU use as a percentage of one core, from two ``cpu_ticks`` readings ``seconds`` apart."""
    if before is None or after is None or seconds <= 0:
        return None
    return round((after - before) / seconds * 100, 2)


def median(values):
    values = sorted(values)
    return None if not values else values[len(values) // 2]


class GraphWatch(threading.Thread):
    """The smoke's own ``pw-dump --monitor``, read with the controller's code: when each pid is first listed as
    recording from the microphone, and when it is no longer. ``at`` is time.monotonic()."""

    def __init__(self):
        super().__init__(daemon=True)
        self.process = subprocess.Popen(in_use.MONITOR, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, env=in_use.environment())
        self.graph, self.monitor = in_use.Graph(), in_use.Monitor()
        self.events = []  # (at, pids recording from the microphone)
        self.lock = threading.Lock()
        self.arrays = 0
        self.bytes = 0
        self.start()

    def run(self):
        last = None
        fd = self.process.stdout.fileno()
        while True:
            data = os.read(fd, 1 << 20)
            if not data:
                return
            self.bytes += len(data)
            for objects in self.monitor.feed(data):
                self.arrays += 1
                self.graph.apply(objects)
                pids = frozenset(pid for _, pid in in_use.streams(self.graph, "microphone"))
                if pids != last:
                    last = pids
                    with self.lock:
                        self.events.append((time.monotonic(), pids))

    def first(self, pid, present, after):
        """When ``pid`` was first seen recording (``present``) or not, after ``after``; None if not yet."""
        with self.lock:
            for at, pids in self.events:
                if at >= after and (pid in pids) == present:
                    return at
        return None

    def stop(self):
        self.process.terminate()
        self.process.wait()
        self.join(5)


class PushWatch(threading.Thread):
    """A client of the controller that watches: each ``{"in_use": ...}`` it is sent, with the time it came."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.connection.connect(str(path))
        self.connection.sendall(b'{"watch": true}\n')
        self.pushes = []  # (at, in_use)
        self.lock = threading.Lock()
        self.start()

    def run(self):
        try:
            for line in self.connection.makefile("rb"):
                at = time.monotonic()
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and "in_use" in message:
                    with self.lock:
                        self.pushes.append((at, message["in_use"]))
        except OSError:
            pass

    def first(self, pid, present, after):
        """When a push first named ``pid`` among the microphone's users (``present``) or not, after ``after``."""
        with self.lock:
            for at, state in self.pushes:
                found = any(entry.get("pid") == pid for entry in state.get("microphone") or [])
                if at >= after and found == present:
                    return at
        return None

    def close(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.connection.close()
        self.join(5)


def window(controller, seconds, stats):
    """Sample ``controller`` (a pid) and its pw-dump children for ``seconds``: CPU over the window, RSS, and what the
    controller counted of pw-dump's output (``stats()`` is its ``{"get": "stats"}`` reply)."""
    pw = children(controller, "pw-dump")
    before = {"controller": cpu_ticks(controller), **{f"pw-dump {p}": cpu_ticks(p) for p in pw}}
    counted = stats()
    started = time.monotonic()
    rss = [rss_kib(controller)]
    while time.monotonic() - started < seconds:
        time.sleep(min(1.0, seconds - (time.monotonic() - started)))
        rss.append(rss_kib(controller))
    elapsed = time.monotonic() - started
    after = {name: cpu_ticks(int(name.split()[-1])) if name != "controller" else cpu_ticks(controller)
             for name in before}
    later = stats()
    arrays = later["pipewire_arrays"] - counted["pipewire_arrays"]
    return {"seconds": round(elapsed, 1),
            "controller_cpu_percent": percent(before["controller"], after["controller"], elapsed),
            "pw_dump_cpu_percent": round(sum(percent(before[n], after[n], elapsed) or 0 for n in before
                                             if n != "controller"), 2),
            "arrays_per_second": round(arrays / elapsed, 2),
            "bytes_per_second": round((later["pipewire_bytes"] - counted["pipewire_bytes"]) / elapsed),
            "pipewire_ms_per_second": round((later["pipewire_ms"] - counted["pipewire_ms"]) / elapsed, 2),
            "pushes": later["in_use_pushes"] - counted["in_use_pushes"],
            "rss_kib_max": max(r for r in rss if r), "rss_kib_end": rss[-1]}
