#!/usr/bin/env python3
r"""Flow's Quick settings *Ethernet* rows against test links NetworkManager manages, in the test guest.

Quick settings' *Network* row shows NetworkManager's connectivity; under it, each wired device NetworkManager manages has an
*Ethernet · <device>* row (read-only) that says whether its cable is there and whether it is connected. Quickshell 0.3.2's
``WiredDevice`` gives ``hasLink`` (the carrier), ``connected`` and ``state``; its Network is named after the device, not
the NetworkManager profile. It lists only devices NetworkManager types as Ethernet, which a veth pair is not (type Veth, 20:
Quickshell ignores it), so the test makes a pair of ``netdevsim`` ports (``eni4242np1``, ``eni4243np1``: NetworkManager
types them Ethernet), linked as peers, so that taking one port down drops the other's carrier. ``eni4242np1`` has a static
address in a /24 the guest does not use and connects by itself; its peer has a profile that does not autoconnect. The test
reads the development shell's ``network_view`` (read through the items themselves: the rows' visibility and the words their
labels draw) against what the kernel and NetworkManager say (``ip link``'s LOWER_UP and ``nmcli``'s device state, the oracle):

- before: the shell lists the wired devices NetworkManager manages, no more, one row each, saying "Connected" as NetworkManager does;
- the test links added: rows for both ports, ``eni4242np1`` "Connected", its peer "Not connected";
- the carrier dropped (``ip link set eni4243np1 down``; NetworkManager keeps a static-address connection up, so its state stays
  Connected): the row says "Cable unplugged"; back to "Connected" when the carrier returns;
- a port set unmanaged (``nmcli device set … managed no``) leaves the rows, and returns when managed again;
- the links removed: the rows are what they were before, word for word;
- each time, the IPC's own status and the words the row labels draw agree.

The guest's real link (the one the ssh session runs on, ``enp0s1`` here) is never touched: the test refuses to run when the
route to the ssh client uses one of its ports, and compares the real addresses and default route before and after. The ports,
their profiles and the module (when the test loaded it) are removed afterwards, also when the test fails; a run killed with
SIGKILL leaves them, and ``niri_ethernet_smoke.py --cleanup`` removes them (it needs no session).

Not checked: a real cable unplugged, a USB Ethernet adapter, DHCP (a DHCP connection drops on its own with the carrier;
the static one used here does not), Wi-Fi and Ethernet connected together, and a veth or other device Quickshell does not list.

Run it with ``tests/run_ethernet_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``); it needs ``grim``, ``netdevsim`` in the kernel and passwordless ``sudo``. ``FLOW_ETH_SHOTS`` may
name a directory for screenshots (``FLOW_ETH_LIGHT=1`` runs in the light appearance); ``FLOW_SHELL`` names the shell.qml.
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

SIM = Path("/sys/bus/netdevsim")
CARD_ID, PEER_ID = 4242, 4243
CARD, PEER = f"eni{CARD_ID}np1", f"eni{PEER_ID}np1"
PROFILE, PEER_PROFILE = "flow-eth-test", "flow-eth-test-peer"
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


OWNED = False  # set just before the test makes its links: only then are links of these names the test's to remove
LOADED_BY_TEST = False


def remove_test_links(force=False):
    """Delete the test profiles and netdevsim ports, and the module if the test loaded it. Only these names, never another
    link, and never the ssh session's."""
    if not (OWNED or force) or ssh_link() in (CARD, PEER):
        return
    for profile in (PROFILE, PEER_PROFILE):
        sudo("nmcli", "connection", "delete", profile, check=False)
    for ident in (CARD_ID, PEER_ID):
        if (SIM / "devices" / f"netdevsim{ident}").exists():
            sudo("sh", "-c", f"echo {ident} > {SIM}/del_device", check=False)
    if LOADED_BY_TEST or (force and not list((SIM / "devices").glob("netdevsim*"))):
        sudo("rmmod", "netdevsim", check=False)


def ssh_link():
    """The link the route to the ssh client (else the default route) uses: not to be touched."""
    client = os.environ.get("SSH_CONNECTION", "").split()[:1]
    route = json.loads(run("ip", "-j", "route", "get", *(client or ["1.1.1.1"])).stdout or "[]")
    return route[0]["dev"] if route else None


def addresses():
    """Every address and default route of the links that are not the test links', for a before and after."""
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
    """What the kernel and NetworkManager say a wired device's row should: "Cable unplugged" with no carrier (no LOWER_UP),
    else by NetworkManager's device state."""
    flags = json.loads(run("ip", "-j", "link", "show", device).stdout)[0]["flags"]
    if "LOWER_UP" not in flags:
        return "Cable unplugged"
    state = nmcli("-g", "GENERAL.STATE", "device", "show", device).stdout.strip().split()[0]
    return {"100": "Connected", "30": "Not connected", "110": "Disconnecting…"}.get(state, "Connecting…" if state in
            ("40", "50", "60", "70", "80", "90") else f"state {state}")


def make_test_links():
    """Two linked netdevsim ports, the first with a static address and connecting at once, the second with a profile of its own
    that does not autoconnect (else NetworkManager makes a DHCP profile for it)."""
    global OWNED, LOADED_BY_TEST
    taken = [a for addrs in addresses()["addresses"].values() for a in addrs if a.startswith(SUBNET + ".")]
    if taken:
        raise RuntimeError(f"The guest already uses {SUBNET}.0/24: {taken}")
    OWNED = True
    LOADED_BY_TEST = not Path("/sys/module/netdevsim").exists()
    sudo("modprobe", "netdevsim")
    for profile, device, host, auto in ((PROFILE, CARD, 1, "yes"), (PEER_PROFILE, PEER, 2, "no")):
        sudo("nmcli", "connection", "add", "type", "ethernet", "ifname", device, "con-name", profile,
             "connection.autoconnect", auto, "ipv4.method", "manual", "ipv4.addresses", f"{SUBNET}.{host}/24", "ipv6.method", "disabled")
    for ident in (CARD_ID, PEER_ID):
        sudo("sh", "-c", f"echo '{ident} 1' > {SIM}/new_device")
    for ident, name in ((CARD_ID, CARD), (PEER_ID, PEER)):
        wait_for(lambda: Path("/sys/class/net", name).exists(), f"{name} (netdevsim {ident}'s port)")
    # Linked as peers (a netns fd and an ifindex each), taking one port down drops the other's carrier.
    index = [Path("/sys/class/net", n, "ifindex").read_text().strip() for n in (CARD, PEER)]
    sudo("sh", "-c", f'exec 3</proc/self/ns/net; echo "3:{index[0]} 3:{index[1]}" > {SIM}/link_device')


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
            return {"Ethernet · " + n: nm_says(n) for n in names}

        def rows(v):
            """The rows as the shell draws them, {label: status}, with every row on screen; None when a row is not."""
            if not v or not all(r["visible"] and len(r["words"]) == 2 for r in v["rows"]):
                return None
            return {r["words"][0]: r["words"][1] for r in v["rows"]}

        def agrees(v):
            """The IPC's own per-device status is the words each row's labels draw."""
            drawn = rows(v)
            return drawn is not None and len(v["rows"]) == len(v["wired"]) and all(
                drawn.get("Ethernet · " + d["name"]) == d["status"] for d in v["wired"])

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

        base = shows("before the test links", real)
        base_rows = rows(base)
        if base_rows["Ethernet · " + link] != "Connected":
            raise RuntimeError(f"The ssh link's row does not say it is connected: {base_rows}")
        steps.append(f"Before: the shell lists NetworkManager's managed ethernet devices {real} and no other, one row each "
                     f"({base_rows}), as nmcli says, and the IPC agrees with the words drawn")

        make_test_links()
        both = sorted(real + [CARD, PEER])
        wait_for(lambda: nm_says(CARD) == "Connected", "NetworkManager to connect the test links")
        up = shows("the test links added", both)
        card = next(d for d in up["wired"] if d["name"] == CARD)
        if not (card["connected"] and card["hasLink"]):
            raise RuntimeError(f"The shell does not hold {CARD} connected with a carrier: {card}")
        if rows(up)["Ethernet · " + CARD] != "Connected" or rows(up)["Ethernet · " + PEER] != "Not connected":
            raise RuntimeError(f"The rows for the test links are not Connected and Not connected: {rows(up)}")
        screenshot("wired-connected.png")
        steps.append(f"The test links added: rows {rows(up)}; the shell holds {CARD} as connected, with a carrier")

        sudo("ip", "link", "set", PEER, "down")
        wait_for(lambda: nm_says(CARD) == "Cable unplugged", "NetworkManager to see the carrier drop")
        down = shows("the carrier dropped", both)
        card = next(d for d in down["wired"] if d["name"] == CARD)
        if card["hasLink"] or rows(down)["Ethernet · " + CARD] != "Cable unplugged":
            raise RuntimeError(f"{CARD}'s carrier dropped but the shell says {card}")
        screenshot("wired-unplugged.png")
        steps.append(f"The carrier dropped (peer down): {CARD}'s row says 'Cable unplugged' (NetworkManager's state is still "
                     f"{card['state']}); the real link's row stays {rows(down)['Ethernet · ' + link]!r}")

        sudo("ip", "link", "set", PEER, "up")
        wait_for(lambda: nm_says(CARD) == "Connected", "NetworkManager to see the carrier return")
        shows("the carrier back", both)
        steps.append("The carrier returned: the row says Connected again")

        # A port NetworkManager is told to leave alone is not listed (the shell lists the devices it manages), and is again once managed.
        sudo("nmcli", "device", "set", PEER, "managed", "no")
        left = sorted(real + [CARD])
        wait_for(lambda: managed_ethernet() == left, f"NetworkManager to leave {PEER} alone")
        shows(f"{PEER} left alone", left)
        sudo("nmcli", "device", "set", PEER, "managed", "yes")
        wait_for(lambda: managed_ethernet() == both, f"NetworkManager to manage {PEER} again")
        shows(f"{PEER} managed again", both)
        steps.append(f"{PEER} set unmanaged ({PEER} gone from the rows, the others as they were) and managed again (its row back)")

        remove_test_links()
        wait_for(lambda: not Path("/sys/class/net", CARD).exists(), "the test links to go")
        gone = shows("the test links removed", real)
        if rows(gone) != base_rows:
            raise RuntimeError(f"After the test links the rows are {rows(gone)}, before {base_rows}")
        steps.append(f"The test links removed: the rows are what they were before ({base_rows})")

        after_net = addresses()
        if after_net != before_net:
            raise RuntimeError(f"The real addresses or default route changed: {before_net} -> {after_net}")
        steps.append(f"The real link {link}: addresses and default route unchanged")


def main():
    if "--cleanup" in sys.argv:
        remove_test_links(force=True)
        print(f"Removed {CARD}, {PEER} and their profiles if present")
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
        remove_test_links()
    if error:
        raise RuntimeError(f"{type(error).__name__}: {error}")
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Ethernet test failed: {exc}", file=sys.stderr)
        sys.exit(1)
