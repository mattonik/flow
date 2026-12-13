#!/usr/bin/env python3
"""A fresh Teams web app window's commit latency over its first 40 s, with GNOME's color-scheme/accent-color set
and reset (ABBA). Its column's width is asked to alternate 40%/50%; the time to the tile's first change is a commit."""
import json
import os
import subprocess
import sys
import time

import spaces

TEAMS = "chrome-teams.microsoft.com__-Default"
KEYS = {"/org/gnome/desktop/interface/color-scheme": "'prefer-dark'",
        "/org/gnome/desktop/interface/accent-color": "'teal'"}


def condition(on):
    for key, value in KEYS.items():
        subprocess.run(["dconf", "write", key, value] if on else ["dconf", "reset", key], check=True)


def width(ident):
    _, live = spaces.snapshot()
    w = next((w for w in live if w["id"] == ident), None)
    return w and w["layout"]["tile_size"][0]


def main():
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    out = []
    for t in range(2 * trials):
        on = t % 2 == (0 if (t // 2) % 2 == 0 else 1)
        condition(on)
        time.sleep(5)
        _, live = spaces.snapshot()
        old = {w["id"] for w in live}
        t0 = time.monotonic()
        subprocess.run(["systemd-run", "--user", "--scope", "--collect", "--quiet", "--", os.environ["GIO"], "launch",
                        "/run/current-system/sw/share/applications/chrome-teams.microsoft.com__-Default.desktop"],
                       check=True, timeout=30, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        new = None
        while new is None and time.monotonic() - t0 < 20:
            time.sleep(0.1)
            _, live = spaces.snapshot()
            new = next((w["id"] for w in live if w["id"] not in old and w.get("app_id") == TEAMS), None)
        samples = []
        flip = 0
        while new is not None and time.monotonic() - t0 < 42:
            before = width(new)
            spaces.command("action", "focus-window", "--id", new)
            asked = time.monotonic()
            spaces.command("action", "set-column-width", ["40%", "50%"][flip])
            flip ^= 1
            first = None
            while time.monotonic() - asked < 4:
                time.sleep(0.02)
                if width(new) != before:
                    first = time.monotonic() - asked
                    break
            samples.append((round(asked - t0, 1), round(first, 3) if first is not None else None))
            time.sleep(1.0)
        if new is not None:
            spaces.command("action", "close-window", "--id", new)
        row = {"trial": t, "scheme": "on" if on else "reset", "load": open("/proc/loadavg").read().split()[:3],
               "samples": samples}
        print(json.dumps(row), flush=True)
        out.append(row)
        time.sleep(6)
    condition(True)


if __name__ == "__main__":
    main()
