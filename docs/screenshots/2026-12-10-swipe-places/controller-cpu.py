#!/usr/bin/env python3
"""The installed controller's CPU time with the touchpad still and with one finger moving the pointer: Floe's libinput
context wakes the controller for every motion event. Run in the guest from a checkout, under the screen lock, with the
installed shell (and so its controller) running: python3 controller-cpu.py <checkout>."""
import os
from pathlib import Path
import sys
import time

checkout = Path(sys.argv[1])
sys.path.insert(0, str(checkout / "tests"))
sys.path.insert(0, str(checkout / "session"))
import flow_controller  # noqa: E402  the socket's name, as the shell builds it
from uinput import Devices  # noqa: E402

pid = flow_controller.ask({"get": "stats"})["pid"]
ticks = os.sysconf("SC_CLK_TCK")


def cpu():
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / ticks  # utime and stime


devices = Devices()
time.sleep(2)  # libinput adds the new touchpad
try:
    for label, moving in (("still", False), ("one finger moving", True)):
        start, used, motions = time.monotonic(), cpu(), 0
        while time.monotonic() - start < 60:
            if moving:
                direction = 1 if motions % 2 == 0 else -1
                devices.swipe(1, 2400 * direction, 300 * direction, steps=100, pause_ms=8)  # about a second each
                motions += 1
            else:
                time.sleep(1)
        elapsed, used = time.monotonic() - start, cpu() - used
        print(f"{label}: {used:.2f} s of CPU in {elapsed:.0f} s ({100 * used / elapsed:.2f}% of a core)"
              + (f", {motions} strokes of about 100 motion events" if moving else ""), flush=True)
finally:
    devices.close()
