#!/usr/bin/env python3
"""Super+Shift+E with the shell stopped: flow-logout-ask gets no "asked" and Niri's own question comes instead. Escape
dismisses it and the session goes on; the chord again, then Enter, ends the session; SDDM then logs in again. Run in
the guest, under the screen lock, with no app open, from a folder holding tests/uinput.py.

    fallback.py SHOTS_DIR
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import uinput  # noqa: E402

shots = Path(sys.argv[1])


def environment():
    for line in subprocess.run(["systemctl", "--user", "show-environment"], text=True,
                               stdout=subprocess.PIPE).stdout.splitlines():
        key, _, value = line.partition("=")
        if key in ("NIRI_SOCKET", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
            os.environ[key] = value


def session():
    try:
        environment()
        return os.stat(os.environ["NIRI_SOCKET"]).st_ino
    except (KeyError, OSError):
        return None


def active(unit):
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit]).returncode == 0


def check(name, ok, detail=""):
    print(json.dumps({"check": name, "ok": bool(ok), **({"detail": detail} if detail else {})}), flush=True)
    if not ok:
        sys.exit(1)


line = next(l for l in Path("/etc/niri/config.kdl").read_text().splitlines() if "Super+Shift+E " in l)
print(json.dumps({"binding": line.strip()}), flush=True)
first = session()
check("no app window open", subprocess.run(["niri", "msg", "--json", "windows"], text=True,
                                           stdout=subprocess.PIPE).stdout.strip() == "[]")
subprocess.run(["systemctl", "--user", "stop", "flow-shell"], check=True)
devices = uinput.Devices()
ended = False
try:
    devices.keys("super", "leftshift", "e")
    time.sleep(2.5)  # the IPC call's 2 s timeout, then Niri's question
    subprocess.run(["grim", str(shots / "7-chord-without-shell.png")], check=False)
    check("without the shell, Super+Shift+E alone ended nothing", active("niri") and session() == first)
    devices.keys("esc")
    time.sleep(1.5)
    check("Escape dismissed Niri's question; the same Niri session runs", active("niri") and session() == first)
    devices.keys("super", "leftshift", "e")
    time.sleep(2.5)
    devices.keys("enter")
    end = time.monotonic() + 30
    while active("niri") and time.monotonic() < end:
        time.sleep(0.1)
    ended = not active("niri")
    check("the chord again, then Enter, ended the session (Niri's quit)", ended)
finally:
    devices.close()
    if ended:
        subprocess.run(["sudo", "-n", "systemctl", "restart", "display-manager"], check=True, timeout=60)
        end = time.monotonic() + 120
        while time.monotonic() < end and not (session() not in (None, first) and active("flow-shell")):
            time.sleep(1)
        print(json.dumps({"logged in again": session() not in (None, first),
                          "flow-shell": "active" if active("flow-shell") else "not active"}), flush=True)
    else:
        subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=False)
        print(json.dumps({"flow-shell": "active" if active("flow-shell") else "not active"}), flush=True)
