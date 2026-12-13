#!/usr/bin/env python3
"""Time the stacked web apps' height commits on the guest, with GNOME's color-scheme/accent-color set (main since
PR 159) and reset (before it). Run with the installed Flow Python on sys.path, after the trial smoke's prepare.

Each trial, in one condition: every app asked for +80 px and back (latency to its first change, and until it is
stable), then a whole Taller step (apply_heights from even thirds to 43/23/33) and back, with an unbounded read
budget, recording the reads it used (Taller has 60) and the seconds.
"""
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import spaces

APPS = ["chrome-teams.microsoft.com__-Default", "chrome-chatgpt.com__-Default", "chrome-messages.google.com__web_-Default"]
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
KEYS = {"/org/gnome/desktop/interface/color-scheme": "'prefer-dark'",
        "/org/gnome/desktop/interface/accent-color": "'teal'"}


def windows():
    workspace, live = spaces.snapshot()
    found = [next(w for w in live if w.get("app_id") == a) for a in APPS]
    found.sort(key=lambda w: spaces.position(w)[1])
    return workspace, found


def heights(ids):
    _, live = spaces.snapshot()
    return spaces.measured_heights([next(w for w in live if w["id"] == i) for i in ids])


def cpu():
    parts = [int(v) for v in Path("/proc/stat").read_text().split("\n")[0].split()[1:]]
    return sum(parts), parts[3] + parts[4]


def busy_since(start):
    total, idle = cpu()
    return round(1 - (idle - start[1]) / max(1, total - start[0]), 3)


def single(ids, height, k, delta):
    before = heights(ids)
    t0 = time.monotonic()
    spaces.command("action", "set-window-height", "--id", ids[k], f"{round(100 * (before[k] + delta) / height, 2)}%")
    first = None
    last, stable = before, None
    while time.monotonic() - t0 < 6:
        time.sleep(0.02)
        now = heights(ids)
        if first is None and now[k] != before[k]:
            first = time.monotonic() - t0
        if first is not None and now == last:
            stable = time.monotonic() - t0
            if all(abs(a - b) <= 1 for a, b in zip(now, last)) and abs(now[k] - (before[k] + delta)) <= 40:
                break
        last = now
    spaces.command("action", "reset-window-height", "--id", ids[k])
    time.sleep(1.5)
    return {"k": k, "first": round(first, 3) if first is not None else None, "stable": round(stable, 3) if stable else None}


def step(ids, height, ratios):
    reads = [0]
    pause_total = [0.0]

    def pause(s):
        reads[0] += 1
        pause_total[0] += s
        time.sleep(s)
    t0 = time.monotonic()
    c0 = cpu()
    budget = [100000]
    got = spaces.apply_heights(ids, ratios, height, pause=pause, budget=budget)
    took = time.monotonic() - t0
    return {"ratios": ratios, "ok": got is not None, "reads": reads[0], "s": round(took, 2), "cpu": busy_since(c0),
            "heights": got or heights(ids)}


def condition(on):
    for key, value in KEYS.items():
        if on:
            subprocess.run(["dconf", "write", key, value], check=True)
        else:
            subprocess.run(["dconf", "reset", key], check=True)


def main():
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    out = []
    for t in range(2 * trials):
        on = t % 2 == (0 if (t // 2) % 2 == 0 else 1)  # ABBA order
        condition(on)
        time.sleep(8)  # the pages take the scheme
        with (STATE / "session.lock").open("a") as s, (STATE / "spaces.lock").open("a") as p:
            fcntl.flock(s, fcntl.LOCK_EX)
            fcntl.flock(p, fcntl.LOCK_EX)
            workspace, found = windows()
            ids = [w["id"] for w in found]
            height = spaces.display_height(workspace)
            even = [1 / 3] * 3
            spaces.apply_heights(ids, even, height, budget=[100000])
            time.sleep(1)
            row = {"trial": t, "scheme": "on" if on else "reset", "height": height,
                   "scheme_now": subprocess.run(["dconf", "read", "/org/gnome/desktop/interface/color-scheme"],
                                                text=True, capture_output=True).stdout.strip(),
                   "load": Path("/proc/loadavg").read_text().split()[:3]}
            row["singles"] = [single(ids, height, k, d) for k in range(3) for d in (80,)]
            spaces.apply_heights(ids, even, height, budget=[100000])
            time.sleep(1)
            row["taller"] = step(ids, height, [0.4333, 0.2333, 0.3333])
            time.sleep(1)
            row["back"] = step(ids, height, even)
        print(json.dumps(row), flush=True)
        out.append(row)
    for name in ("on", "reset"):
        rows = [r for r in out if r["scheme"] == name]
        firsts = sorted(s["first"] for r in rows for s in r["singles"] if s["first"] is not None)
        reads = sorted(r[k]["reads"] for r in rows for k in ("taller", "back"))
        print(json.dumps({"summary": name, "commit_first_s": firsts, "step_reads": reads,
                          "over_60": sum(1 for v in reads if v > 60), "steps": len(reads)}), flush=True)
    condition(True)


if __name__ == "__main__":
    main()
