#!/usr/bin/env python3
r"""Flow's Wi-Fi path against a simulated WPA2 access point (mac80211_hwsim), in the test guest.

Quick settings' *Network* row shows NetworkManager's connectivity (``nmcli -t -f CONNECTIVITY general``) and opens
the Wi-Fi picker, Quick settings' Wi-Fi page, on Quickshell's NetworkManager client. The picker gives
NetworkManager a network's password itself; no secret agent runs. GNOME's Wi-Fi panel (``flow-wifi-settings``)
stays for what the picker does not do, with nm-applet, its password agent, running only while it is open. The
test, with real pointer clicks and typed keys:

- the Network row of a development shell shows the label for the connectivity NetworkManager reports,
  for every state: the guest's wired connection is always ``full``, so the shell's ``nmcli`` is a stub
  that answers the real NetworkManager first and then each other state, a malformed answer and a failure;
- a click on it opens the Wi-Fi page, which lists the two test networks once each, as WPA2, on the simulated radio;
- a wrong password is refused (the access point reports a passphrase mismatch), the row says so and asks
  again, no window opens, the profile the join made is not shown as saved, and Cancel removes it, but not a
  profile nmcli adds for the network meanwhile;
- a wrong password and then the right one in the same field connect on the first join's profile: the access
  point reports the station, a ping reaches it over the radio, the address comes from the access point's DHCP
  server (dnsmasq, no router), the default route stays, and the row shows Connected; Disconnect ends it on both
  sides and the row shows Saved; Forget asks first, then removes the profile;
- a profile whose password a secret agent keeps (psk-flags 1) offers Disconnect while connected, and GNOME's
  panel, not a join, once disconnected;
- one join at a time: while one is pending, the other network's row opens but offers no Join, and the first
  join's failure leaves that row alone and removes the failed join's profile;
- a wrong password with Quick settings closed before the answer: the join is given up and its profile goes;
- *Other Wi-Fi settings* opens GNOME's Settings at its Wi-Fi panel, which lists the network as WPA2 (read over
  AT-SPI). nm-applet runs while the panel or the connection editor is open, one for both: it stays when the editor
  closes first and when a second panel exits, and ends with the last;
- none of the passwords typed is in the shell's output or files.

The guest's real network is left alone. The test loads ``mac80211_hwsim`` with two radios (it refuses
when the module is already loaded, or when NetworkManager has any other Wi-Fi device, since a new
wireless interface makes NixOS restart wpa_supplicant), moves one radio into a network namespace of its
own and runs hostapd and dnsmasq there, so NetworkManager never sees the access point. Its subnet is a /24 the
guest does not use. Everything is removed afterwards, also when the test fails: the network's profiles,
hostapd, dnsmasq, the namespace and the module; the real profiles, devices and default route, and the
session's windows, are compared before and after. A run killed with SIGTERM, SIGHUP or SIGINT cleans up too;
one killed with SIGKILL leaves its radios, profiles and development shell, which
``niri_wifi_hwsim_smoke.py --cleanup`` removes (it needs no session). cfg80211, which hwsim pulls in, stays
loaded, and each run restarts wpa_supplicant twice.

Run it with ``tests/run_wifi_hwsim_smoke.sh`` inside a Niri session where Flow is installed and no nm-applet runs:
this checkout's Flow starts none at login; an earlier one did, from its autostart entry (``systemctl --user stop
'app-nm\x2dapplet@autostart.service'``), and it would answer the wrong password with a dialog. It needs
``iw``, ``hostapd``, ``flow-pointer``, ``wtype`` and passwordless ``sudo``, and the installed shell stopped
(``systemctl --user stop flow-shell``: its panels sit where the development shell's do). The shell, GNOME's
panel and the AT-SPI bus run on a private session bus; the shell has its own runtime, state and configuration.
``FLOW_WIFI_SHOTS`` may name a directory for screenshots.
"""

import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

from pointer import Pointer

# A /24 for the simulated network; the test refuses to run when the guest already uses any of it.
SUBNET = "10.213.77"
AP_ADDRESS, CLIENT_ADDRESS = f"{SUBNET}.1", f"{SUBNET}.2"
# The Network row's words for each of NetworkManager's connectivity states (session/shell.qml).
CONNECTIVITY = {"full": "Connected", "limited": "Limited", "portal": "Sign-in required", "none": "Offline",
                "unknown": "Unknown"}
# What the stub nmcli answers after the real state, and the row's words for each: every state, an answer the
# shell does not know, and nmcli failing. Each label differs from the one before (and the first from the real
# state's, Connected), so each is a change the row must show.
STUB_STATES = [("limited", "Limited"), ("portal", "Sign-in required"), ("@fail", "Network unavailable"),
               ("none", "Offline"), ("bogus", "Network unavailable"), ("unknown", "Unknown"), ("full", "Connected")]
# The picker names a profile after its network, so a killed run's profile carries the test network's name.
NAMESPACE_PREFIX, PROFILE_PREFIX, SSID_PREFIX = "flow-wifi-", "flow-wifi-test-", "flow-test-"
# The shell's nmcli: answers the connectivity query from a file (a state, "@real" for the real one, "@fail" to
# exit 1) and passes every other call to the real nmcli.
NMCLI_STUB = """#!/bin/sh
state=$(cat "$FLOW_NMCLI_STATE")
if [ "$*" = "-t -f CONNECTIVITY general" ] && [ "$state" != "@real" ]; then
    [ "$state" = "@fail" ] && exit 1
    printf '%s\\n' "$state"
    exit 0
fi
exec "$FLOW_NMCLI_REAL" "$@"
"""


def nm_fields(line):
    """The fields of one line of ``nmcli -t`` output: nmcli escapes a colon or backslash inside a field
    with a backslash."""
    fields, field, chars = [], "", iter(line)
    for char in chars:
        if char == "\\":
            field += next(chars, "")
        elif char == ":":
            fields.append(field)
            field = ""
        else:
            field += char
    return fields + [field]


def hwsim_radios(sysfs=Path("/sys")):
    """Simulated radios, as {phy: [network interfaces]}, in phy order: mac80211_hwsim's phys sit under
    /sys/devices/virtual/mac80211_hwsim."""
    radios = {}
    root = sysfs / "class/ieee80211"
    for phy in sorted(root.iterdir() if root.is_dir() else [], key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
        device = (phy / "device").resolve()
        if "mac80211_hwsim" in device.parts:
            net = phy / "device/net"
            radios[phy.name] = sorted(p.name for p in net.iterdir()) if net.is_dir() else []
    return radios


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def agents():
    """This user's nm-applet processes (the wrapped binary's name, cut to 15 characters, is .nm-applet-wrap)."""
    found = []
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid == os.getuid() and "nm-applet" in (proc / "comm").read_text():
                found.append(int(proc.name))
        except (OSError, ValueError):
            pass
    return found


def wait_for(test, label, timeout=15, pause=0.25):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def run(*command, check=True, timeout=30):
    done = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if check and done.returncode != 0:
        raise RuntimeError(f"{' '.join(command)} exited {done.returncode}: {done.stderr.strip() or done.stdout.strip()}")
    return done


def sudo(*command, check=True, timeout=30):
    return run("sudo", "-n", *command, check=check, timeout=timeout)


def nmcli(*args, check=True, timeout=30):
    return run("nmcli", *args, check=check, timeout=timeout)


def niri(*args):
    return subprocess.check_output(["niri", "msg", *map(str, args)], text=True, timeout=10)


def read(kind):
    return json.loads(niri("-j", kind))


def real_network():
    """What the test must not change: every profile, every device's state and connection, and the default
    routes. Taken before the radios exist and after they are gone."""
    profiles = sorted(tuple(nm_fields(line)[:3]) for line in nmcli("-t", "-f", "UUID,NAME,TYPE", "connection", "show").stdout.splitlines())
    devices = sorted(tuple(nm_fields(line)) for line in nmcli("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device").stdout.splitlines())
    routes = run("ip", "-j", "route", "show", "default").stdout
    return {"profiles": profiles, "devices": devices, "default_routes": json.loads(routes or "[]")}


class Lab:
    """The simulated network: two hwsim radios, an access point in its own namespace, test profiles.
    ``close`` removes whatever was made, in reverse, and reports what it could not remove."""

    def __init__(self, tmp, token, iw, hostapd, dnsmasq):
        self.tmp, self.token, self.iw, self.hostapd_bin, self.dnsmasq_bin = tmp, token, iw, hostapd, dnsmasq
        self.namespace = f"{NAMESPACE_PREFIX}{token}"
        self.ssid = f"{SSID_PREFIX}{token}"
        self.passphrase = secrets.token_urlsafe(12)
        # A second network on the same radio (a second BSS), for what happens with two rows.
        self.other = f"{SSID_PREFIX}{token}-b"
        self.other_passphrase = secrets.token_urlsafe(12)
        self.log = tmp / "hostapd.log"
        self.loaded = self.namespaced = False
        self.hostapd = self.dnsmasq = None
        self.client = self.ap = None

    def start(self):
        sudo("modprobe", "mac80211_hwsim", "radios=2")
        self.loaded = True
        radios = wait_for(lambda: (r := hwsim_radios()) and len(r) == 2 and all(r.values()) and r,
                          "two simulated radios with interfaces")
        (client_phy, client_ifs), (ap_phy, ap_ifs) = radios.items()
        self.client, self.ap = client_ifs[0], ap_ifs[0]
        sudo("ip", "netns", "add", self.namespace)
        self.namespaced = True
        sudo(self.iw, "phy", ap_phy, "set", "netns", "name", self.namespace)
        inside = ("ip", "netns", "exec", self.namespace)
        wait_for(lambda: sudo(*inside, "ip", "link", "show", self.ap, check=False).returncode == 0,
                 "the access point's radio in its namespace")
        sudo(*inside, "ip", "link", "set", self.ap, "up")
        sudo(*inside, "ip", "addr", "add", f"{AP_ADDRESS}/24", "dev", self.ap)
        conf = self.tmp / "hostapd.conf"
        conf.write_text("\n".join([
            f"interface={self.ap}", "driver=nl80211", f"ssid={self.ssid}", "hw_mode=g", "channel=6",
            "wpa=2", "wpa_key_mgmt=WPA-PSK", "rsn_pairwise=CCMP", f"wpa_passphrase={self.passphrase}",
            f"bss={self.ap}b", f"ssid={self.other}",
            "wpa=2", "wpa_key_mgmt=WPA-PSK", "rsn_pairwise=CCMP", f"wpa_passphrase={self.other_passphrase}", ""]))
        # nixpkgs' hostapd has no log file option (-f is ignored): its events go to stdout, line by line
        # through stdbuf, as a pipe would otherwise hold them back.
        with open(self.log, "w") as log:
            self.hostapd = subprocess.Popen(["sudo", "-n", *inside, shutil.which("stdbuf"), "-oL", self.hostapd_bin, "-t",
                                             str(conf)], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        wait_for(lambda: "AP-ENABLED" in self.events() or self.hostapd.poll() is not None, "hostapd to start")
        if self.hostapd.poll() is not None:
            raise RuntimeError(f"hostapd exited {self.hostapd.returncode}: {self.events()[-800:]}")
        # The picker's profiles take an address by DHCP, as any network's would: dnsmasq hands one out on the access
        # point's side, with no router (so no default route) and no DNS.
        self.dnsmasq = subprocess.Popen(["sudo", "-n", *inside, self.dnsmasq_bin, "--keep-in-foreground", "--port=0",
                                         "--no-resolv", "--no-hosts", "--bind-interfaces", f"--interface={self.ap}",
                                         f"--dhcp-range={SUBNET}.10,{SUBNET}.20,255.255.255.0,5m", "--dhcp-option=3",
                                         "--dhcp-option=6", f"--dhcp-leasefile={self.tmp / 'leases'}", "--user=root",
                                         f"--pid-file={self.tmp / 'dnsmasq.pid'}"],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        if self.dnsmasq.poll() is not None:
            raise RuntimeError(f"dnsmasq exited {self.dnsmasq.returncode}")

    def events(self):
        try:
            return self.log.read_text(errors="replace")
        except OSError:
            return ""

    def network_profiles(self, ssid=None):
        """Every profile for a test network, the first unless named (the picker names one after it, the network's own
        name)."""
        out = nmcli("-t", "-f", "UUID,TYPE", "connection", "show", check=False).stdout
        return [nm_fields(line)[0] for line in out.splitlines() if nm_fields(line)[1] == "802-11-wireless"
                and nmcli("-g", "802-11-wireless.ssid", "connection", "show", "uuid", nm_fields(line)[0],
                          check=False).stdout.strip() == (ssid or self.ssid)]

    def close(self):
        problems = []

        def attempt(label, action):
            try:
                action()
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                problems.append(f"{label}: {exc}")

        for ident in self.network_profiles() + self.network_profiles(self.other):
            attempt(f"delete profile {ident}", lambda: nmcli("connection", "delete", "uuid", ident, check=False))
        if self.dnsmasq and self.dnsmasq.poll() is None:
            self.dnsmasq.terminate()
            try:
                self.dnsmasq.wait(timeout=10)
            except subprocess.TimeoutExpired:
                problems.append("dnsmasq did not stop on SIGTERM")
        if self.hostapd and self.hostapd.poll() is None:
            self.hostapd.terminate()
            try:
                self.hostapd.wait(timeout=10)
            except subprocess.TimeoutExpired:
                problems.append("hostapd did not stop on SIGTERM")
        if self.namespaced:
            # Anything still inside (a hostapd sudo failed to stop) would keep the namespace, and the radio, alive.
            def empty_namespace():
                pids = sudo("ip", "netns", "pids", self.namespace, check=False).stdout.split()
                if pids:
                    sudo("kill", *pids, check=False)
                sudo("ip", "netns", "delete", self.namespace)
            attempt("delete the namespace", empty_namespace)
        if self.loaded:
            def unload():
                # The radio leaves the deleted namespace a moment later; the module is busy until then.
                wait_for(lambda: sudo("modprobe", "-r", "mac80211_hwsim", check=False).returncode == 0,
                         "mac80211_hwsim to unload", timeout=20, pause=0.5)
            attempt("unload mac80211_hwsim", unload)
        leftover = [p for p in nmcli("-t", "-f", "NAME", "connection", "show", check=False).stdout.splitlines()
                    if self.token in p]
        if leftover:
            problems.append(f"test profiles remain: {leftover}")
        return problems


def sweep():
    """Removes what a killed run left: its development shell and the apps that shell started (they carry
    the stub's FLOW_NMCLI_STATE in their environment), test profiles, namespaces with whatever runs in them,
    and the module."""
    removed = []
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid == os.getuid() and b"\0FLOW_NMCLI_STATE=" in b"\0" + (proc / "environ").read_bytes():
                name = (proc / "comm").read_text().strip()
                os.kill(int(proc.name), signal.SIGTERM)
                removed.append(f"process {proc.name} ({name})")
        except (OSError, ValueError):
            pass
    for line in nmcli("-t", "-f", "UUID,NAME", "connection", "show").stdout.splitlines():
        ident, name = nm_fields(line)[:2]
        if name.startswith((PROFILE_PREFIX, SSID_PREFIX)):
            nmcli("connection", "delete", "uuid", ident, check=False)
            removed.append(f"profile {name}")
    for name in run("ip", "netns", "list").stdout.split():
        if name.startswith(NAMESPACE_PREFIX):
            pids = sudo("ip", "netns", "pids", name, check=False).stdout.split()
            if pids:
                sudo("kill", *pids, check=False)
            sudo("ip", "netns", "delete", name, check=False)
            removed.append(f"namespace {name}")
    if Path("/sys/module/mac80211_hwsim").exists():
        wait_for(lambda: sudo("modprobe", "-r", "mac80211_hwsim", check=False).returncode == 0,
                 "mac80211_hwsim to unload", timeout=20, pause=0.5)
        removed.append("mac80211_hwsim")
    return removed


def check(shell, bus, lab, steps, shots, problems):
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Gio, GLib
    import pyatspi

    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")

    def device_state():
        return nmcli("-g", "GENERAL.STATE", "device", "show", lab.client, check=False).stdout.strip()

    def scan():
        out = nmcli("-t", "-f", "SSID,SECURITY,SIGNAL", "device", "wifi", "list", "ifname", lab.client, "--rescan", "yes",
                    check=False).stdout
        return next((nm_fields(line) for line in out.splitlines() if nm_fields(line)[0] == lab.ssid), None)

    default_routes = json.loads(run("ip", "-j", "route", "show", "default").stdout or "[]")
    # NetworkManager: the radio, and the network in a scan.
    wait_for(lambda: device_state().startswith("30"), lambda: f"NetworkManager to offer {lab.client} ({device_state()!r})",
             timeout=40, pause=1)
    found = wait_for(scan, f"{lab.ssid} in a scan of {lab.client}", timeout=60, pause=2)
    if "WPA2" not in found[1]:
        raise RuntimeError(f"The scan does not show {lab.ssid} as WPA2: {found}")
    steps.append(f"NetworkManager found {lab.ssid} ({found[1]}, signal {found[2]}) on the simulated radio {lab.client}")

    with tempfile.TemporaryDirectory(prefix="flow-wifi-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        stub_bin, state_file = Path(tmp) / "bin", Path(tmp) / "nmcli-state"
        stub_bin.mkdir()
        (stub_bin / "nmcli").write_text(NMCLI_STUB)
        (stub_bin / "nmcli").chmod(0o755)
        state_file.write_text("@real")
        (Path(tmp) / "config").mkdir()
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")  # automatic recovery is on by default; not this smoke's subject
        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   PATH=f"{stub_bin}:{os.environ['PATH']}", FLOW_NMCLI_STATE=str(state_file),
                   FLOW_NMCLI_REAL=shutil.which("nmcli"))

        def ipc(*call):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def surfaces():
            try:
                return json.loads(ipc("surfaces") or "{}")
            except ValueError:
                return {}

        def quick_row(text):
            try:
                found = json.loads(ipc("controls") or "[]")
            except ValueError:
                return None
            return next((c for c in found if c["surface"] == "quick" and c["kind"] == "row" and c["text"] == text), None)

        def network_row():
            return quick_row("Network")

        def view():
            try:
                return json.loads(ipc("wifi_view") or "null")
            except ValueError:
                return None

        primer = itertools.cycle(["Shift_L", "Control_L"])

        def key(*args):
            """Type with wtype. Niri does not resend a virtual keymap equal to the last one, so a lone modifier,
            Shift and Control in turn, makes each call's keymap differ from the one before (tests/niri_focus_walk_smoke.py)."""
            subprocess.run(["wtype", "-k", next(primer), *args], check=True, timeout=10)
            time.sleep(0.12)

        def typing(text):
            key(text)

        def wifi_profiles(ssid=None):
            return lab.network_profiles(ssid)

        typed = []  # every password typed into the shell, looked for in its logs at the end

        def password(text):
            typed.append(text)
            typing(text)

        def target(name):
            try:
                return json.loads(ipc("pointer_target", name) or "null")
            except ValueError:
                return None

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        session_bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                              GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", True))),
                              None, Gio.DBusCallFlags.NONE, 5000, None)
        pointer = Pointer()
        original = next(w for w in read("workspaces") if w["is_focused"])
        windows_at_start = {w["id"] for w in read("windows")}
        shell_process = settings_window = None
        try:
            # The focused output's empty workspace, so GNOME's window opens where nothing else is.
            niri("action", "focus-workspace", max((w for w in read("workspaces") if w["output"] == original["output"]
                                                   and w["active_window_id"] is None), key=lambda w: w["idx"])["idx"])
            shell_log = open(Path(tmp) / "shell.log", "w")
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=shell_log, stderr=subprocess.STDOUT)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)

            # The shell: the Network row's words follow NetworkManager's connectivity.
            ipc("quick_open")
            wait_for(lambda: surfaces().get("quick"), "Quick settings to open")
            connectivity = nmcli("-t", "-f", "CONNECTIVITY", "general").stdout.strip()
            label = CONNECTIVITY.get(connectivity, "Network unavailable")
            wait_for(lambda: (r := network_row()) and label in r["words"],
                     lambda: f"the Network row to show {label!r} for connectivity {connectivity!r} ({network_row()})")
            steps.append(f"Quick settings' Network row shows {label!r} for NetworkManager's real connectivity {connectivity!r}")
            # The shell polls every 4 s while the panel is open; each state is a new answer, so a row stuck on
            # one label fails.
            for state, label in STUB_STATES:
                state_file.write_text(state)
                wait_for(lambda: (r := network_row()) and label in r["words"],
                         lambda: f"the Network row to show {label!r} when nmcli answers {state!r} ({network_row()})",
                         timeout=12)
            state_file.write_text("@real")
            steps.append("The row follows nmcli's answer through " + ", ".join(f"{s} → {l!r}" for s, l in STUB_STATES))

            # The picker: a click on the row opens Quick settings' Wi-Fi page, which lists the network as secure.
            pointer.click(pointer.hover(lambda: target("quick_network"), "Quick settings' Network row"))
            wait_for(lambda: (v := view()) and v["page"] == "wifi" and v["title"] == "Wi-Fi", lambda: f"the Wi-Fi page ({view()})")
            if lab.client not in view()["devices"]:
                raise RuntimeError(f"The picker does not use {lab.client}: {view()}")
            listed = wait_for(lambda: next((n for n in view()["networks"] if n["name"] == lab.ssid), None),
                              f"the picker to list {lab.ssid}", timeout=45)
            shown = wait_for(lambda: quick_row(lab.ssid), f"{lab.ssid}'s row")
            if listed["security"] != "WPA2" or listed["known"] or shown["words"] != [lab.ssid]:
                raise RuntimeError(f"The picker lists {lab.ssid} as {listed}, its row {shown}")
            wait_for(lambda: quick_row(lab.other), f"{lab.other}'s row", timeout=45)
            names = [n["name"] for n in view()["networks"]]
            if len(names) != len(set(names)):
                raise RuntimeError(f"The picker lists a network twice: {names}")
            steps.append(f"A click on the Network row opened the Wi-Fi page, which lists {lab.ssid} ({listed['security']}) "
                         f"and {lab.other}, once each, on {lab.client}")
            screenshot("1-picker.png")

            # A wrong password: the row asks again and says so; nothing else asks (no secret agent runs), and the
            # profile the join made goes when the join is given up.
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            wait_for(lambda: (v := view()) and v["open"] == lab.ssid and v["ask"] == "password", lambda: f"a password field ({view()})")
            others = {w["id"] for w in read("windows")}
            mismatches = lab.events().count("AP-STA-POSSIBLE-PSK-MISMATCH")
            password(lab.passphrase[::-1] + "x")
            key("-k", "Return")
            wait_for(lambda: (v := view()) and v["message"] == "Wrong password. Try again." and v["ask"] == "password"
                     and v["open"] == lab.ssid, lambda: f"the row to say the password was wrong ({view()})", timeout=60)
            if lab.events().count("AP-STA-POSSIBLE-PSK-MISMATCH") == mismatches:
                raise RuntimeError(f"The access point never saw the wrong password: {lab.events()[-800:]}")
            if "AP-STA-CONNECTED" in lab.events():
                raise RuntimeError("The access point accepted the station with a wrong password")
            prompts = [w for w in read("windows") if w["id"] not in others]
            if prompts:
                raise RuntimeError(f"A wrong password opened windows: {[(w['app_id'], w['title']) for w in prompts]}")
            if not wifi_profiles():
                raise RuntimeError("The failed join left no profile to forget: the check below would prove nothing")
            if "Saved" in quick_row(lab.ssid)["words"]:
                raise RuntimeError(f"The failed join's profile shows as saved: {quick_row(lab.ssid)}")
            screenshot("2-picker-wrong-password.png")
            # A profile another program adds while the row asks again is not the join's, and stays.
            joined = wifi_profiles()
            nmcli("connection", "add", "type", "wifi", "con-name", f"{lab.ssid}-other", "ifname", lab.client, "ssid", lab.ssid,
                  "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", lab.other_passphrase, "connection.autoconnect", "no")
            other = wait_for(lambda: [u for u in wifi_profiles() if u not in joined], "the other program's profile")
            pointer.click(pointer.hover(lambda: target("quick_button:Cancel"), "Cancel"))
            wait_for(lambda: wifi_profiles() == other, lambda: f"only the failed join's profile to go ({wifi_profiles()}, "
                     f"the join's {joined}, the other {other})")
            nmcli("connection", "delete", "uuid", other[0])
            wait_for(lambda: not wifi_profiles(), lambda: f"the other program's profile to go ({wifi_profiles()})")
            steps.append("A wrong password was refused (the access point saw the mismatch); the row said so and asked "
                         "again, no other window opened, and Cancel removed the profile the join had made (never shown as saved) and not "
                         "one another program added meanwhile")

            # A wrong password, then the right one in the same field (the profile the first join made is updated, not
            # given up): it connects, over the radio, with an address from the access point's DHCP server and no
            # default route.
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            wait_for(lambda: (v := view()) and v["ask"] == "password", lambda: f"a password field ({view()})")
            password(lab.passphrase[::-1] + "z")
            key("-k", "Return")
            wait_for(lambda: (v := view()) and v["message"] == "Wrong password. Try again." and v["open"] == lab.ssid,
                     lambda: f"the row to say the password was wrong ({view()})", timeout=60)
            made = wifi_profiles()
            if len(made) != 1:
                raise RuntimeError(f"The failed join made {len(made)} profiles")
            password(lab.passphrase)
            key("-k", "Return")
            wait_for(lambda: (r := quick_row(lab.ssid)) and "Connected" in r["words"], lambda: f"the row to show Connected ({quick_row(lab.ssid)})",
                     timeout=60)
            if not device_state().startswith("100"):
                raise RuntimeError(f"{lab.client} is {device_state()!r} after connecting")
            # Read once connected: NetworkManager gives the radio a random address while it scans.
            mac = Path(f"/sys/class/net/{lab.client}/address").read_text().strip()
            wait_for(lambda: f"AP-STA-CONNECTED {mac}" in lab.events(), f"the access point to report {mac}")
            ping = run("ping", "-c", "3", "-W", "2", "-I", lab.client, AP_ADDRESS, check=False)
            if ping.returncode != 0:
                raise RuntimeError(f"No ping reached the access point over {lab.client}: {ping.stdout[-300:]}")
            if json.loads(run("ip", "-j", "route", "show", "default").stdout or "[]") != default_routes:
                raise RuntimeError("Connecting the simulated radio changed the default route")
            profiles = wifi_profiles()
            if profiles != made:
                raise RuntimeError(f"Joining after a wrong password left {profiles}, not the first join's profile {made}")
            # The password is kept for the whole system, in a file only root reads.
            flags = nmcli("-g", "802-11-wireless-security.psk-flags", "connection", "show", "uuid", made[0]).stdout.strip()
            stored = next((nm_fields(line)[1] for line in nmcli("-t", "-f", "UUID,FILENAME", "connection", "show").stdout.splitlines()
                           if nm_fields(line)[0] == made[0]), "")
            mode = sudo("stat", "-c", "%a %U", stored).stdout.strip()
            if not flags.startswith("0") or not stored.startswith("/etc/NetworkManager/system-connections/") or mode != "600 root":
                raise RuntimeError(f"The joined profile keeps its password as psk-flags {flags!r} in {stored} ({mode})")
            if view()["pending"] or view()["message"]:
                raise RuntimeError(f"The picker still shows the join: {view()}")
            steps.append(f"A wrong password, then the right one in the same field, connected {lab.client} ({mac}) on the "
                         f"first join's profile: the access point reported it, a ping reached {AP_ADDRESS} over the radio, "
                         f"the default route stayed, and the row shows Connected. The profile keeps the password for the "
                         f"system (psk-flags {flags}) in {stored} ({mode})")
            screenshot("3-picker-connected.png")

            # Disconnect, then Forget, from the row.
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            pointer.click(pointer.hover(lambda: target("quick_button:Disconnect"), "Disconnect"))
            wait_for(lambda: f"AP-STA-DISCONNECTED {mac}" in lab.events(), "the access point to see the station leave")
            wait_for(lambda: (r := quick_row(lab.ssid)) and "Saved" in r["words"], lambda: f"the row to show Saved ({quick_row(lab.ssid)})")
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            pointer.click(pointer.hover(lambda: target("quick_button:Forget…"), "Forget…"))
            wait_for(lambda: view()["ask"] == "forget", lambda: f"Forget to ask first ({view()})")
            if not wifi_profiles():
                raise RuntimeError("Forget… removed the profile before it was confirmed")
            pointer.click(pointer.hover(lambda: target("quick_button:Forget"), "Forget"))
            wait_for(lambda: not wifi_profiles(), lambda: f"Forget to remove the profile ({wifi_profiles()})")
            steps.append("Disconnect ended the connection on both sides (the row shows Saved, so the join's profile is the "
                         "user's now); Forget asked first, then removed the network's profile")

            # A profile whose password a secret agent keeps for one user (psk-flags 1, as nm-applet saves one when
            # "only for this user" is chosen): the picker can't give NetworkManager that password, so it offers
            # GNOME's panel instead of a join that would fail. Connected (nmcli answering as the agent, from a file
            # outside the shell's), its row offers Disconnect instead.
            nmcli("connection", "add", "type", "wifi", "con-name", f"{lab.ssid}-agent", "ifname", lab.client, "ssid", lab.ssid,
                  "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk-flags", "1", "connection.autoconnect", "no")
            agent_owned = wait_for(wifi_profiles, "the agent-owned profile")
            secret = lab.tmp / "agent-psk"
            secret.write_text(f"802-11-wireless-security.psk:{lab.passphrase}\n")
            nmcli("connection", "up", "uuid", agent_owned[0], "passwd-file", str(secret), timeout=60)
            wait_for(lambda: (r := quick_row(lab.ssid)) and "Connected" in r["words"], lambda: f"the agent-owned profile connected ({quick_row(lab.ssid)})")
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            wait_for(lambda: view()["open"] == lab.ssid, lambda: f"the row to open ({view()})")
            disconnect = wait_for(lambda: target("quick_button:Disconnect"), "the connected row to offer Disconnect")
            if target("quick_button:Wi-Fi settings") or target("quick_button:Join"):
                raise RuntimeError(f"The connected agent-owned row offers Wi-Fi settings or Join beside Disconnect: {view()}")
            x, _, width, _ = disconnect["rect"]
            if x < 0 or x + width > disconnect["window"][0]:
                raise RuntimeError(f"Disconnect sits outside Quick settings: {disconnect}")
            pointer.click(pointer.hover(lambda: target("quick_button:Disconnect"), "Disconnect"))
            wait_for(lambda: (r := quick_row(lab.ssid)) and "Saved" in r["words"], lambda: f"the agent-owned profile's row ({quick_row(lab.ssid)})")
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            wait_for(lambda: view()["open"] == lab.ssid, lambda: f"the row to open ({view()})")
            wait_for(lambda: target("quick_button:Wi-Fi settings"), "the row to offer Wi-Fi settings")
            if target("quick_button:Join") or view()["ask"]:
                raise RuntimeError(f"The picker offers to join an agent-owned profile: {view()}")
            pointer.click(pointer.hover(lambda: target("quick_button:Forget…"), "Forget…"))
            pointer.click(pointer.hover(lambda: target("quick_button:Forget"), "Forget"))
            wait_for(lambda: not wifi_profiles(), lambda: f"Forget to remove the agent-owned profile ({wifi_profiles()})")
            steps.append("A profile whose password an agent keeps (psk-flags 1): connected, its row offered Disconnect and "
                         "nothing in its place; disconnected, Wi-Fi settings and no Join; Forget removed it")

            # One join at a time, and a failure does not take another open row: while a wrong password is tried on
            # one network, the other's row opens but cannot join; the failure, with that row open, is given up quietly
            # (its profile goes) and the row stays as it was.
            mismatches = lab.events().count("AP-STA-POSSIBLE-PSK-MISMATCH")
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            wait_for(lambda: (v := view()) and v["ask"] == "password", lambda: f"a password field ({view()})")
            password(lab.passphrase[::-1] + "w")
            key("-k", "Return")
            wait_for(lambda: view()["pending"] == lab.ssid, lambda: f"the join to start ({view()})")
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.other}"), f"{lab.other}'s row"))
            wait_for(lambda: (v := view()) and v["open"] == lab.other and v["ask"] == "password", lambda: f"{lab.other}'s password field ({view()})")
            password(lab.other_passphrase)
            blocked = target("quick_button:Join") is None
            if view()["pending"] != lab.ssid:
                raise RuntimeError(f"The first join ended before the second row was checked; nothing was shown: {view()}")
            if not blocked:
                raise RuntimeError(f"A second join could start while one was pending: {view()}")
            wait_for(lambda: not view()["pending"], lambda: f"the first join to fail ({view()})", timeout=60)
            if lab.events().count("AP-STA-POSSIBLE-PSK-MISMATCH") == mismatches:
                raise RuntimeError("The access point never saw the first join's wrong password")
            v = view()
            if v["open"] != lab.other or v["ask"] != "password" or v["message"]:
                raise RuntimeError(f"The first join's failure changed the open row: {v}")
            wait_for(lambda: not wifi_profiles(), lambda: f"the quietly failed join's profile to go ({wifi_profiles()})")
            wait_for(lambda: target("quick_button:Join"), "Join to be offered once the first join ended")
            if wifi_profiles(lab.other):
                raise RuntimeError("The second network has a profile it was never joined with")
            pointer.click(pointer.hover(lambda: target("quick_button:Cancel"), "Cancel"))
            wait_for(lambda: not view()["open"], lambda: f"Cancel to close the row ({view()})")
            steps.append(f"While a wrong password was tried on {lab.ssid}, {lab.other}'s row opened but offered no Join; "
                         "the failure left that row as it was, removed its own profile, and Join came back")

            # A wrong password, and Quick settings closed before the answer: nobody sees the question, so the join is
            # given up and its profile goes (NetworkManager would otherwise keep trying it on its own).
            mismatches = lab.events().count("AP-STA-POSSIBLE-PSK-MISMATCH")
            pointer.click(pointer.hover(lambda: target(f"quick_row:{lab.ssid}"), f"{lab.ssid}'s row"))
            wait_for(lambda: (v := view()) and v["ask"] == "password", lambda: f"a password field ({view()})")
            password(lab.passphrase[::-1] + "y")
            key("-k", "Return")
            wait_for(lambda: view()["pending"] == lab.ssid and wifi_profiles() and "Connecting…" in quick_row(lab.ssid)["words"],
                     lambda: f"the join to start and the row to say so ({view()}, {quick_row(lab.ssid)})")
            key("-k", "Escape")
            wait_for(lambda: not surfaces().get("quick"), "Escape to close Quick settings")
            wait_for(lambda: lab.events().count("AP-STA-POSSIBLE-PSK-MISMATCH") > mismatches, "the access point to see the mismatch",
                     timeout=60)
            wait_for(lambda: not wifi_profiles() and not view()["pending"], lambda: f"the unseen failed join's profile to go "
                     f"({wifi_profiles()}, {view()})", timeout=30)
            steps.append("A wrong password with Quick settings closed before the answer: the join was given up and its "
                         "profile removed")
            ipc("quick_open")
            wait_for(lambda: surfaces().get("quick"), "Quick settings to open again")
            pointer.click(pointer.hover(lambda: target("quick_network"), "Quick settings' Network row"))
            wait_for(lambda: view()["page"] == "wifi", lambda: f"the Wi-Fi page ({view()})")

            # GNOME's panel, for what the picker does not do: it lists the network, and nm-applet, its password agent,
            # runs while it or the connection editor does and only then, one agent for both: the editor opens first
            # and closes first, and a second panel hands its request to the first and exits.
            if agents():
                raise RuntimeError(f"A secret agent runs before GNOME's panel opened: {agents()}")
            before = {w["id"] for w in read("windows")}
            editor = subprocess.Popen(["flow-connection-editor"], env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            editor_window = wait_for(lambda: next((w for w in read("windows") if w["id"] not in before
                                                   and "connection-editor" in (w.get("app_id") or "").lower()), None),
                                     "the connection editor's window", timeout=30)
            agent = wait_for(lambda: len(a := agents()) == 1 and a, lambda: f"one nm-applet with the editor ({agents()})")
            before = {w["id"] for w in read("windows")}
            pointer.click(pointer.hover(lambda: target("quick_row:Other Wi-Fi settings"), "Other Wi-Fi settings"))
            wait_for(lambda: not surfaces().get("quick"), "the click to close Quick settings")
            settings_window = wait_for(lambda: next((w for w in read("windows") if w["id"] not in before
                                                     and w.get("app_id") == "org.gnome.Settings"), None),
                                       "Other Wi-Fi settings to open GNOME's Settings", timeout=30)
            pointer.park()

            def settings_app():
                desktop = pyatspi.Registry.getDesktop(0)
                for i in range(desktop.childCount):
                    app = desktop.getChildAtIndex(i)
                    if app is not None and app.get_process_id() == settings_window["pid"]:
                        return app
                return None

            def listed():
                # GNOME rebuilds its rows as scans come in; an object that went away mid-walk is no answer yet.
                try:
                    return walk_panel()
                except GLib.Error:
                    return None

            def find(node, test, depth=0):
                if node is None or depth > 40:
                    return None
                if test(node):
                    return node
                for i in range(node.childCount):
                    hit = find(node.getChildAtIndex(i), test, depth + 1)
                    if hit is not None:
                        return hit
                return None

            def walk_panel():
                """The test network's row in GNOME's Wi-Fi panel, under the simulated radio, as
                (row, secure, connected), or None while the panel does not show it."""
                app = settings_app()
                if app is None:
                    return None
                app.clear_cache()
                wifi = find(app, lambda n: n.getRole() == pyatspi.ROLE_GROUPING and n.name == "Wi-Fi"
                            and n.getState().contains(pyatspi.STATE_SHOWING))
                radio = find(wifi, lambda n: n.getRole() == pyatspi.ROLE_PANEL and n.name == lab.client)
                row = find(radio, lambda n: n.getRole() == pyatspi.ROLE_LIST_ITEM
                           and (n.name == lab.ssid or n.name.endswith(f"(SSID: {lab.ssid})")))
                if row is None:
                    return None
                secure = find(row, lambda n: n.getRole() == pyatspi.ROLE_IMAGE and "WPA2" in n.name)
                connected = find(row, lambda n: n.getRole() == pyatspi.ROLE_LABEL and n.name == "Connected")
                return row, secure is not None, connected is not None

            row, secure, connected = wait_for(listed, f"GNOME's Wi-Fi panel to list {lab.ssid} under {lab.client}", timeout=45)
            if not secure or connected:
                raise RuntimeError(f"GNOME's Wi-Fi panel shows {lab.ssid} as secure={secure}, connected={connected}")
            if agents() != agent:
                raise RuntimeError(f"GNOME's panel did not share the editor's nm-applet: {agent} then {agents()}")
            screenshot("4-gnome-wifi-panel.png")
            niri("action", "close-window", "--id", editor_window["id"])
            editor.wait(timeout=20)
            second = subprocess.run(["flow-wifi-settings"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=30)
            time.sleep(1)
            if agents() != agent:
                raise RuntimeError(f"Closing the editor, then a second panel exiting ({second.returncode}), left {agents()} "
                                   f"with the panel still open, not {agent}")
            niri("action", "close-window", "--id", settings_window["id"])
            wait_for(lambda: not agents(), lambda: f"nm-applet to end with GNOME's panel ({agents()})")
            settings_window = None
            steps.append(f"Other Wi-Fi settings closed Quick settings and opened GNOME's Wi-Fi panel, which lists {lab.ssid} "
                         f"under {lab.client} as a WPA2 network ({row.description}). One nm-applet ran from the connection "
                         "editor's start, stayed when the editor closed and when a second panel exited, and ended with the "
                         "panel")

            # No password typed here reached the shell's output or files (its logs, state and runtime directory).
            shell_process.terminate()
            shell_process.wait(timeout=10)
            shell_log.close()
            leaks = []
            for path in Path(tmp).rglob("*"):
                if path.is_file() and not path.is_symlink():
                    data = path.read_bytes()
                    leaks += [path.name for text in typed if text.encode() in data]
            if not (Path(tmp) / "shell.log").stat().st_size or not typed:
                raise RuntimeError("The shell logged nothing, or nothing was typed: the search below would prove nothing")
            if leaks:
                raise RuntimeError(f"A typed password is in the shell's files: {sorted(set(leaks))}")
            steps.append(f"None of the {len(typed)} passwords typed is in the shell's output or its files")

        finally:
            if settings_window:
                subprocess.run(["niri", "msg", "action", "close-window", "--id", str(settings_window["id"])],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            if shell_process and shell_process.poll() is None:
                shell_process.terminate()
                try:
                    shell_process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    shell_process.kill()
            try:
                niri("action", "focus-workspace", original["idx"])
                # Apps the shell started end with the private bus at the latest; until then, none may be left open.
                wait_for(lambda: {w["id"] for w in read("windows")} <= windows_at_start, "", timeout=10)
            except RuntimeError:
                problems.append("windows the test opened are still open: " + str(
                    [(w["app_id"], w["title"]) for w in read("windows") if w["id"] not in windows_at_start]))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass


def main():
    if sys.argv[1:] == ["--cleanup"]:
        print("Removed: " + (", ".join(sweep()) or "nothing"))
        return
    shell = os.environ.get("FLOW_SHELL")
    bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if not shell or "unix:" not in bus:
        raise RuntimeError("Run under dbus-run-session with FLOW_SHELL set (tests/run_wifi_hwsim_smoke.sh)")
    if os.geteuid() == 0:
        raise RuntimeError("Run as the session's user; the test uses sudo -n where it needs root")
    if run("sudo", "-n", "true", check=False).returncode != 0:
        raise RuntimeError("The test needs passwordless sudo (modprobe, ip netns, hostapd)")
    tools = {name: shutil.which(name) for name in ("iw", "hostapd", "stdbuf", "nmcli", "flow-wifi-settings", "flow-connection-editor",
                                                   "flow-pointer", "grim", "wtype", "dnsmasq")}
    missing = [name for name, path in tools.items() if not path]
    if missing:
        raise RuntimeError(f"Not on PATH: {', '.join(missing)}")
    if Path("/sys/module/mac80211_hwsim").exists():
        raise RuntimeError("mac80211_hwsim is already loaded: another run, or one that was killed. If none is running, "
                           "remove what it left with: python3 tests/niri_wifi_hwsim_smoke.py --cleanup")
    wifi = [nm_fields(line)[0] for line in nmcli("-t", "-f", "DEVICE,TYPE", "device").stdout.splitlines()
            if nm_fields(line)[1] == "wifi"]
    if wifi:
        raise RuntimeError(f"NetworkManager has a Wi-Fi device ({', '.join(wifi)}). A new wireless interface makes "
                           "NixOS restart wpa_supplicant, which would drop its connection: run without it")
    if f"{SUBNET}." in run("ip", "-4", "addr").stdout + run("ip", "-4", "route").stdout:
        raise RuntimeError(f"The guest already uses {SUBNET}.0/24, the test's simulated network")
    if agents():
        raise RuntimeError("nm-applet is running: it would answer the picker's wrong password with a dialog. Stop it "
                           "(systemctl --user stop 'app-nm\\x2dapplet@autostart.service'), or install this checkout's Flow, "
                           "which runs it only beside GNOME's panels, and log in again")
    others = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.strip()
    if others:
        raise RuntimeError(f"Another shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    shots = Path(os.environ["FLOW_WIFI_SHOTS"]) if os.environ.get("FLOW_WIFI_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    # A run that is stopped still cleans up: these end it through the finally blocks.
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    real_state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
    real_files = [real_state / name for name in ("spaces.json", "groups.json", "session.json")]
    real_digests = [digest(path) for path in real_files]
    steps, problems, error = [], [], None
    with tempfile.TemporaryDirectory(prefix="flow-wifi-") as tmp:
        lab = Lab(Path(tmp), uuid.uuid4().hex[:6], tools["iw"], tools["hostapd"], tools["dnsmasq"])
        network = real_network()
        try:
            lab.start()
            check(shell, bus, lab, steps, shots, problems)
        except Exception as exc:  # anything, so the comparisons below still run
            error = exc
        finally:
            problems += lab.close()
            if error and lab.events():
                print("hostapd's log:\n" + lab.events()[-2000:], file=sys.stderr)
        # NetworkManager drops the radio's devices a moment after the module goes.
        try:
            wait_for(lambda: real_network() == network, "NetworkManager's devices to match the start", timeout=20)
        except RuntimeError:
            problems.append(f"The real network changed: before {network}, after {real_network()}")
    if [digest(path) for path in real_files] != real_digests:
        problems.append("A real Flow Group, pin, or session file changed")
    if error or problems:
        raise RuntimeError("\n".join(([f"{type(error).__name__}: {error}"] if error else [])
                                     + [f"Clean-up: {p}" for p in problems]))
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Wi-Fi test failed: {exc}", file=sys.stderr)
        sys.exit(1)
