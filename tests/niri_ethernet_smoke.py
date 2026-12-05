#!/usr/bin/env python3
r"""Flow's Quick settings *Ethernet* rows against a test link NetworkManager manages, in the test guest.

Quick settings' *Network* row shows NetworkManager's connectivity; under it, each wired device NetworkManager manages has an
*Ethernet* row (read-only) that says whether its cable is there and what it is connected to. Quickshell 0.3.2's
``WiredDevice`` gives ``hasLink`` (the carrier), ``connected``, ``state`` and the connection's name. The test makes a link of
its own, a veth pair (``flowe0``, which NetworkManager manages with a static address in a /24 the guest does not use, and its
peer ``flowe1``), and reads the development shell's ``network_view`` (read through the items themselves: the rows' visibility
and the words their labels draw) against what NetworkManager itself says (``nmcli``, the oracle):

- before: the shell lists the wired devices NetworkManager manages, no more (the unmanaged peer is not listed once it exists),
  one row each, saying "Connected · <connection>" as NetworkManager's own state does;
- the test link connected: a row for ``flowe0`` that says "Connected · flow-eth-test", beside the real link's (with two wired
  devices, each row is labelled with its device's name);
- its carrier dropped (``ip link set flowe1 down``; NetworkManager keeps a static-address connection up, so the state stays
  Connected): the row says "Cable unplugged"; and back to Connected when the carrier returns;
- the link removed: the rows are what they were before, word for word;
- each time, the IPC's own status and the words the row labels draw agree.

The guest's real link (the one the ssh session runs on, ``enp0s1`` here) is never touched: the test refuses to run when its
names are the link the route to the ssh client uses, and compares the real addresses and default route before and after. The
veth pair and its profile are removed afterwards, also when the test fails; a run killed with SIGKILL leaves them, and
``niri_ethernet_smoke.py --cleanup`` removes them (it needs no session).

Not checked: a real cable unplugged, a USB Ethernet adapter, DHCP (a DHCP connection drops on its own with the carrier;
the static one used here does not), and Wi-Fi and Ethernet connected together.

Run it with ``tests/run_ethernet_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``); it needs ``grim`` for screenshots and passwordless ``sudo``. ``FLOW_ETH_SHOTS`` may name
a directory for screenshots (``FLOW_ETH_LIGHT=1`` runs in the light appearance); ``FLOW_SHELL`` names the shell.qml.
"""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

CARD, PEER, PROFILE = "flowe0", "flowe1", "flow-eth-test"
SUBNET = "10.214.88"


def run(*args, check=True, timeout=30):
    return subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check, timeout=timeout)


def sudo(*args, check=True):
    return run("sudo", "-n", *args, check=check)


def nmcli(*args, check=True):
    return run("nmcli", *args, check=check)


def wait_for(test, label, timeout=20, pause=0.25):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def stop(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)


OWNED = False  # set just before the test makes its link: only then is a link of these names the test's to remove


def remove_test_link(force=False):
    """Delete the test profile and veth pair (deleting one end removes both). Only these names, never another link, and
    never the ssh session's."""
    if not (OWNED or force) or ssh_link() in (CARD, PEER):
        return
    sudo("nmcli", "connection", "delete", PROFILE, check=False)
    sudo("ip", "link", "delete", CARD, check=False)


def ssh_link():
    """The link the route to the ssh client (else the default route) uses: not to be touched."""
    client = os.environ.get("SSH_CONNECTION", "").split()[:1]
    route = json.loads(run("ip", "-j", "route", "get", *(client or ["1.1.1.1"])).stdout or "[]")
    return route[0]["dev"] if route else None


def addresses():
    """Every address and default route of the links that are not the test link's, for a before and after."""
    links = json.loads(run("ip", "-j", "address").stdout)
    kept = {link["ifname"]: sorted(f'{a["local"]}/{a["prefixlen"]}' for a in link["addr_info"])
            for link in links if link["ifname"] not in (CARD, PEER)}
    routes = [r for r in json.loads(run("ip", "-j", "route", "show", "default").stdout or "[]")]
    return {"addresses": kept, "default": sorted((r["dev"], r.get("gateway", "")) for r in routes)}


def managed_ethernet():
    """NetworkManager's own list: the ethernet devices it manages."""
    found = []
    for line in nmcli("-t", "-f", "DEVICE,TYPE,STATE", "device").stdout.splitlines():
        device, kind, state = line.split(":", 2)
        if kind == "ethernet" and state != "unmanaged":
            found.append(device)
    return sorted(found)


def nm_says(device):
    """What NetworkManager says a wired device's row should: "Cable unplugged" with no carrier, "Connected · <profile>" when
    connected, else its own state."""
    out = nmcli("-g", "WIRED-PROPERTIES.CARRIER,GENERAL.STATE,GENERAL.CONNECTION", "device", "show", device).stdout.splitlines()
    carrier, state, connection = out[0], out[1], out[2]
    if carrier == "off":
        return "Cable unplugged"
    return f"Connected · {connection}" if state.startswith("100") else state


def make_test_link():
    """A veth pair, the card managed by NetworkManager with a static address, up."""
    taken = [a for addrs in addresses()["addresses"].values() for a in addrs if a.startswith(SUBNET + ".")]
    if taken:
        raise RuntimeError(f"The guest already uses {SUBNET}.0/24: {taken}")
    global OWNED
    OWNED = True
    sudo("ip", "link", "add", CARD, "type", "veth", "peer", "name", PEER)
    sudo("ip", "link", "set", PEER, "up")
    sudo("ip", "link", "set", CARD, "up")
    sudo("nmcli", "connection", "add", "type", "ethernet", "ifname", CARD, "con-name", PROFILE,
         "connection.autoconnect", "no", "ipv4.method", "manual", "ipv4.addresses", f"{SUBNET}.1/24", "ipv6.method", "disabled")
    sudo("nmcli", "connection", "up", PROFILE)


def check(shell, shots, steps, children):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    link = ssh_link()
    if link in (CARD, PEER):
        raise RuntimeError(f"The ssh session runs on {link}, which this test would remove")
    for name in (CARD, PEER):
        if Path("/sys/class/net", name).exists():
            raise RuntimeError(f"{name} exists already (a killed run's? --cleanup removes it)")
    real = managed_ethernet()
    if link not in real:
        raise RuntimeError(f"NetworkManager does not manage the ssh link {link} as ethernet ({real}): nothing to compare")
    before_net = addresses()
    with tempfile.TemporaryDirectory(prefix="flow-eth-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        (Path(tmp) / "config").mkdir()
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        if os.environ.get("FLOW_ETH_LIGHT"):
            (Path(tmp) / "config" / "floe-appearance.ini").write_text("[General]\nlightMode=true\n")
        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"))

        def ipc(*call_):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call_], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            try:
                return json.loads(ipc("network_view") or "null")
            except ValueError:
                return None

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def expected(names):
            """What the rows should be for NetworkManager's managed ethernet devices: {label: status}."""
            return {("Ethernet " + n if len(names) > 1 else "Ethernet"): nm_says(n) for n in names}

        def rows(v):
            """The rows as the shell draws them, {label: status}, with every row on screen; None when a row is not."""
            if not v or not all(r["visible"] and len(r["words"]) == 2 for r in v["rows"]):
                return None
            return {r["words"][0]: r["words"][1] for r in v["rows"]}

        def agrees(v):
            """The IPC's own per-device status is the words each row's labels draw."""
            drawn = rows(v)
            return drawn is not None and len(v["rows"]) == len(v["wired"]) and all(
                drawn.get("Ethernet " + d["name"] if len(v["wired"]) > 1 else "Ethernet") == d["status"] for d in v["wired"])

        def shows(label_, devices):
            """Wait until the shell's rows are what NetworkManager says they should be for ``devices``, drawn as the IPC says."""
            def got():
                v = view()
                return v if v and sorted(d["name"] for d in v["wired"]) == sorted(devices) and agrees(v) \
                    and rows(v) == expected(devices) else None
            return wait_for(got, lambda: f"the rows to be {expected(devices)} ({label_}; view {view()})", timeout=25)

        shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                         stdout=open(Path(tmp) / "shell.log", "a"), stderr=subprocess.STDOUT)
        children.append(shell_process)
        wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
        ipc("quick_open")
        wait_for(lambda: json.loads(ipc("pointer_target", "quick_network") or "null"), "the panel to show the Network row")

        base = shows("before the test link", real)
        base_rows = rows(base)
        if not all(s.startswith("Connected · ") for s in base_rows.values()) and link in real:
            raise RuntimeError(f"The ssh link's row does not say it is connected: {base_rows}")
        steps.append(f"Before: the shell lists NetworkManager's managed ethernet devices {real} and no other, one row each "
                     f"({base_rows}), as nmcli says, and the IPC agrees with the words drawn")

        make_test_link()
        both = sorted(real + [CARD])
        wait_for(lambda: nm_says(CARD) == f"Connected · {PROFILE}", "NetworkManager to connect the test link")
        up = shows("the test link connected", both)
        card = next(d for d in up["wired"] if d["name"] == CARD)
        if not (card["connected"] and card["hasLink"] and card["connection"] == PROFILE):
            raise RuntimeError(f"The shell does not hold {CARD} connected on {PROFILE}: {card}")
        if PEER in [d["name"] for d in up["wired"]]:
            raise RuntimeError(f"The unmanaged peer {PEER} is listed: {up['wired']}")
        screenshot("wired-connected.png")
        steps.append(f"The test link connected: rows {rows(up)}; the shell holds {CARD} as connected, with a carrier, on "
                     f"{PROFILE!r}, and does not list the unmanaged {PEER}")

        sudo("ip", "link", "set", PEER, "down")
        wait_for(lambda: nm_says(CARD) == "Cable unplugged", "NetworkManager to see the carrier drop")
        down = shows("the carrier dropped", both)
        card = next(d for d in down["wired"] if d["name"] == CARD)
        if card["hasLink"] or rows(down)["Ethernet " + CARD] != "Cable unplugged":
            raise RuntimeError(f"{CARD}'s carrier dropped but the shell says {card}")
        screenshot("wired-unplugged.png")
        steps.append(f"The carrier dropped (peer down): the row says 'Cable unplugged' (NetworkManager's state is still "
                     f"{card['state']}); the real link's row stays {rows(down)['Ethernet ' + link]!r}")

        sudo("ip", "link", "set", PEER, "up")
        wait_for(lambda: nm_says(CARD) == f"Connected · {PROFILE}", "NetworkManager to see the carrier return")
        shows("the carrier back", both)
        steps.append("The carrier returned: the row says Connected again")

        remove_test_link()
        wait_for(lambda: not Path("/sys/class/net", CARD).exists(), "the test link to go")
        gone = shows("the test link removed", real)
        if rows(gone) != base_rows:
            raise RuntimeError(f"After the test link the rows are {rows(gone)}, before {base_rows}")
        steps.append(f"The test link removed: the rows are what they were before ({base_rows})")

        after_net = addresses()
        if after_net != before_net:
            raise RuntimeError(f"The real addresses or default route changed: {before_net} -> {after_net}")
        steps.append(f"The real link {link}: addresses and default route unchanged")


def main():
    if "--cleanup" in sys.argv:
        remove_test_link(force=True)
        print(f"Removed {CARD} and {PROFILE} if present")
        return
    shell = os.environ.get("FLOW_SHELL")
    if not shell:
        raise RuntimeError("Run with FLOW_SHELL set (tests/run_ethernet_smoke.sh)")
    tools = [name for name in ("nmcli", "ip", "sudo", "grim", "quickshell") if not shutil.which(name)]
    if tools:
        raise RuntimeError(f"Not on PATH: {', '.join(tools)}")
    others = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.strip()
    if others:
        raise RuntimeError(f"Another shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    shots = Path(os.environ["FLOW_ETH_SHOTS"]) if os.environ.get("FLOW_ETH_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    steps, error, children = [], None, []
    try:
        check(shell, shots, steps, children)
    except BaseException as exc:  # anything, so the clean-up below still runs
        error = exc
    finally:
        for child in reversed(children):
            stop(child)
        remove_test_link()
    if error:
        raise RuntimeError(f"{type(error).__name__}: {error}")
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Ethernet test failed: {exc}", file=sys.stderr)
        sys.exit(1)
