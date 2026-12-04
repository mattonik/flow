#!/usr/bin/env python3
"""Makes the Bluetooth row's neutralised copies that neutralised.log ran: one copy of a checkout per behaviour, with
that behaviour undone and its symbols kept. Each edit must match exactly once, or the script stops.

    python3 neutralise.py CHECKOUT OUT_DIR

CHECKOUT is a tree of this branch (modules/, session/ and tests/ are enough); OUT_DIR gets one folder per
neutralisation. The shell ones (b1 to b6) are run as tests/run_bluetooth_smoke.sh is, with
FLOW_SHELL=OUT_DIR/NAME/session/shell.qml and the smoke from CHECKOUT. The module one (z1) is installed in the guest
(a NixOS switch from that copy) and then run with the branch's own shell and smoke. Each should fail at the step
neutralised.log names."""

import os
import shutil
import sys

Q = "session/shell.qml"
M = "modules/flow.nix"

NEUTRALISED = {
    # The enabled write: the toggle writes the value it read, so the adapter never changes.
    "b1-no-enabled-write": [(Q, "btAdapter.enabled = !btAdapter.enabled", "btAdapter.enabled = btAdapter.enabled")],
    # The enabled write, one way only: it turns on, never off.
    "b2-never-off": [(Q, "btAdapter.enabled = !btAdapter.enabled", "btAdapter.enabled = true")],
    # The status words: "Off" and "On" said otherwise (each alone; the button's own text is not the status).
    "b3-off-word": [(Q, '!btAdapter.enabled ? "Off" :', '!btAdapter.enabled ? "Disabled" :')],
    "b4-on-word": [(Q, 'btConnected.length === 0 ? "On" :', 'btConnected.length === 0 ? "Enabled" :')],
    # The no-adapter state: the words, and the button's disabled state, each undone with the other kept right.
    "b5-no-adapter-words": [(Q, '!btAvailable ? "No Bluetooth" :', '!btAvailable ? "Off" :')],
    "b6-button-always-enabled": [(Q, 'variant: "quiet"; enabled: root.btAvailable', 'variant: "quiet"; enabled: true')],
    # The module: BlueZ not enabled at all (installed, not run as a shell copy). powerOnBoot = true is not neutralised: the
    # smoke's vhci controller is powered at registration with powerOnBoot = false too (see the smoke), so no check can fail on it.
    "z1-bluez-disabled": [(M, "hardware.bluetooth.enable = true;", "hardware.bluetooth.enable = false;")],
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
