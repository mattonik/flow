#!/usr/bin/env python3
"""Makes the Wi-Fi picker's neutralised copies that neutralised.log ran: one copy of a checkout per behaviour, with
that behaviour undone and its symbols kept. Each edit must match exactly once, or the script stops.

    python3 neutralise.py CHECKOUT OUT_DIR

CHECKOUT is a tree of this branch (git archive of it, say); OUT_DIR gets one folder per neutralisation. Each folder
is then run as tests/run_wifi_hwsim_smoke.sh is, and should fail at the step neutralised.log names.
m12 puts back the agent wrapper from before the shared agent (eb27db8), read with git from the repository CHECKOUT
belongs to, or from FLOW_REPO."""

import os
import shutil
import subprocess
import sys

Q, N = "session/shell.qml", "modules/flow.nix"
WRAPPER = ("  withSecretAgent = name", "  # GNOME Settings with the agent")

NEUTRALISED = {
    "m1-no-ask": [(Q, 'wifiAsk = reason === ConnectionFailReason.NoSecrets && password ? "password" : ""', 'wifiAsk = ""')],
    "m2-keep-profile": [(Q, "all[i].forget()", "void 0")],
    "m3-no-psk": [(Q, "else network.connectWithPsk(password)", "else network.connect()")],
    "m4-no-agent": [(N, '          ${pkgs.networkmanagerapplet}/bin/nm-applet >/dev/null 2>&1 9>&- &\n', "          true &\n")],
    "m5-agent-stays": [(N, '[ -z "$agent" ] || kill "$agent" 2>/dev/null', ":")],
    "m6-forget-unasked": [(Q, 'root.wifiAsk = "forget"\n', 'root.wifiAsk = "forget"; parent.network.forget()\n')],
    "m7-shows-saved": [(Q, 'network.known && !root.wifiFreshFor(network) ? "Saved"', 'network.known ? "Saved"')],
    "m8-unseen-kept": [(Q, "            if (wifiFreshFor(network)) wifiGiveUp()\n            return", "            return")],
    "m9-agent-owned-joinable": [(Q, "if (network.known) return !wifiAgentOwned(network)", "if (network.known) return true")],
    "m10-two-joins": [(Q, "        if (wifiPending) return\n", ""),
                      (Q, "!parent.network.stateChanging && !root.wifiPending", "!parent.network.stateChanging")],
    "m11-steals-row": [(Q, " || (wifiTarget && wifiTarget !== network)", "")],
    "m12-agent-per-window": [(N, "@WRAPPER@", None)],
    "m13-retry-drops-profile": [(Q, "        if (!wifiFreshFor(network)) {", "        if (true) {")],
    "m14-closed-kept": [(Q, "if (!wifiShown || !Networking.wifiEnabled ||", "if (!Networking.wifiEnabled ||")],
    "m15-connected-offers-settings": [(Q, "visible: !!parent.network && !parent.connected && !root.wifiSupported(parent.network)",
                                       "visible: !!parent.network && !root.wifiSupported(parent.network)")],
    "m16-forgets-every-profile": [(Q, "if (fresh.made.includes(all[i].uuid)) all[i].forget()", "all[i].forget()")],
}


def wrapper(text):
    start = text.index(WRAPPER[0])
    return text[start:text.index(WRAPPER[1], start)]


def main(checkout, out):
    repo = os.environ.get("FLOW_REPO", checkout)
    old = subprocess.run(["git", "-C", repo, "show", "eb27db8:modules/flow.nix"], check=True, text=True,
                         stdout=subprocess.PIPE).stdout
    old_wrapper = old[old.index(WRAPPER[0]):old.index("  wifiSettings = withSecretAgent")]
    for name, edits in NEUTRALISED.items():
        target = os.path.join(out, name)
        shutil.copytree(checkout, target, ignore=shutil.ignore_patterns(".git"))
        for path, before, after in edits:
            file = os.path.join(target, path)
            text = open(file).read()
            if before == "@WRAPPER@":
                before, after = wrapper(text), old_wrapper
            if text.count(before) != 1:
                sys.exit(f"{name}: {before[:60]!r} matches {text.count(before)} times in {path}")
            open(file, "w").write(text.replace(before, after))
    print(f"{len(NEUTRALISED)} neutralised copies in {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
