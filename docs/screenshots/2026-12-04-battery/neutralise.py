#!/usr/bin/env python3
"""Makes the Battery row's neutralised copies that neutralised.log ran: one copy of a checkout per behaviour, with
that behaviour undone and its symbols kept. Each edit must match exactly once, or the script stops.

    python3 neutralise.py CHECKOUT OUT_DIR

CHECKOUT is a tree of this branch (session/ and tests/ are enough); OUT_DIR gets one folder per neutralisation (n1 to
n11), each run as tests/run_battery_smoke.sh is, with FLOW_SHELL=OUT_DIR/NAME/session/shell.qml and the smoke from
CHECKOUT. Each should fail at the step neutralised.log names."""

import os
import shutil
import sys

Q = "session/shell.qml"

NEUTRALISED = {
    # The laptop-battery hide: the row shows for any display device, a battery or not.
    "n1-no-laptop-hide": [(Q, "!!battery && battery.isLaptopBattery", "!!battery && (battery.isLaptopBattery || true)")],
    # The rounding: the percentage is cut, not rounded.
    "n2-floor-not-round": [(Q, "Math.round(battery.percentage * 100)", "Math.floor(battery.percentage * 100)")],
    # The scale: Quickshell's 0-1 percentage shown as it is.
    "n3-scale": [(Q, "Math.round(battery.percentage * 100)", "Math.round(battery.percentage * 1)")],
    # Each state word.
    "n4-charging-word": [(Q, '" · charging"', '" · plugged in"')],
    "n5-full-word": [(Q, '" · full"', '" · complete"')],
    "n6-left-word": [(Q, 'batteryTime(battery.timeToEmpty) + " left"', 'batteryTime(battery.timeToEmpty) + " remaining"')],
    # The time's formatting: the hours' unit, a whole hour's bare "2 h", minutes alone under an hour, and no time from UPower.
    "n7-hours-unit": [(Q, 'Math.floor(minutes / 60) + " h" +', 'Math.floor(minutes / 60) + " hr" +')],
    "n8-whole-hour": [(Q, '(minutes % 60 ? " " + minutes % 60 + " min" : "")', '(" " + minutes % 60 + " min")')],
    "n9-under-an-hour": [(Q, "minutes >= 60 ?", "minutes >= 0 ?")],
    "n10-no-time-guard": [(Q, "Math.round(battery.timeToEmpty / 60) > 0 ?", "Math.round(battery.timeToEmpty / 60) >= 0 ?")],
    # The same guard on seconds, not rounded minutes: 20 s reads "0 min left".
    "n11-guard-on-seconds": [(Q, "Math.round(battery.timeToEmpty / 60) > 0 ?", "battery.timeToEmpty > 0 ?")],
    # Not here: services.upower.enable in modules/flow.nix. The smoke runs a development shell against a mock on a private
    # bus, so it cannot see the module; the unit test covers that line.
}


def main(checkout, out):
    for name, edits in NEUTRALISED.items():
        target = os.path.join(out, name)
        shutil.copytree(checkout, target, ignore=shutil.ignore_patterns(".git"))
        for path, before, after in edits:
            file = os.path.join(target, path)
            text = open(file).read()
            if text.count(before) != 1:
                sys.exit(f"{name}: {before[:60]!r} matches {text.count(before)} times in {path}")
            open(file, "w").write(text.replace(before, after))
    print(f"{len(NEUTRALISED)} neutralised copies in {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
