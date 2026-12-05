#!/usr/bin/env python3
r"""Settings' Lock screen section (the lock screen's PIN, docs/engineering/ADR-0017-lock-pin.md and ADR-0018-lock-pin-root-store.md),
in the test guest.

A development shell (``FLOW_SHELL``, by default this checkout's) runs with ``flow-lock-pin`` first on its PATH: a wrapper around
the lock_pin next to that shell.qml. It never types a real password: the test installs two PAM services of its own (``sudo -n``,
guest only), ``/etc/pam.d/flow-lock-test-settings``, whose ``pam_exec`` script accepts one token the test generates into its work
folder, and ``/etc/pam.d/flow-lock-test-settings-pin`` (the PIN's service: Settings offers a PIN only where it is installed), and
starts a PIN store of its own as root (tests/pin_store.py: the lock_pin_store next to that shell.qml, copied for root, on a socket
and store in the work folder, with the token's service as its password service). The shell gets FLOW_LOCK_TEST_PAM_SERVICE,
FLOW_LOCK_TEST_PIN_SERVICE, FLOW_LOCK_TEST_PIN_SOCKET and FLOW_LOCK_TEST_PIN_STATE (ADR-0017's old folder, in the work folder). The
services, the store, the script and the token are deleted at the end.

In the dark and the light appearance, driven with the pointer (tests/pointer.py) and the keyboard (wtype):

- ``open``: an old PIN's file (ADR-0017's lock-pin, planted in the old folder) is not imported: the shell's lock_pin_open shows
  Settings with the section in view, "No PIN: ... A PIN set before ... no longer works: set it up again.", and only "Set up PIN".
- ``password``: Set up PIN asks for the password first; a wrong token says "Wrong password" and stays at that step; the token
  moves on to the PIN.
- ``pin``: three digits say "A PIN has 4 to 12 digits"; letters typed into the PIN field are not taken; a confirmation that
  differs says "The two PINs differ..." and asks again; the same PIN twice saves it: "PIN set...", the summary says so, the
  buttons are Change PIN and Remove PIN; the store's hash is root's, mode 600, a scrypt hash, not the PIN; the old file is gone;
  the password was held from its step until the save and not after; the lock's checker (the same lock_pin, through ``check`` as
  pam_exec runs it) takes the PIN set and refuses another.
- ``store-refuses`` (dark): the token changed after the password step: the store refuses the save, Settings says "Wrong password",
  and the PIN is unchanged.
- ``cancel``: Change PIN, then the token, then Cancel at the PIN step: the form closes, the field is empty, the password is no
  longer held, the PIN is unchanged.
- ``remove``: Remove PIN asks for the password first; a wrong token says "Wrong password" and the PIN stays; the token removes it:
  the hash is gone, "PIN removed: ...", and Set up PIN again.
- ``held`` (dark): the password held for the store goes when Desk closes at the PIN step, and a minute after its step (the form
  goes back to the password: "More than a minute passed: ...").
- ``names`` (once): test services named ``login`` are ignored: Settings uses flow-lock and flow-lock-pin.

Screenshots (``--shots DIR``), in each appearance: the section with an old PIN's file, the password step, with a PIN set, Remove
PIN's password step, and after the removal.

Run it with ``tests/run_lock_pin_settings_smoke.sh WORK`` (it holds the screen lock and stops the installed shell for the run).
"""

import argparse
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

sys.path.insert(0, str(Path(__file__).parent))
from pointer import Pointer, center  # noqa: E402
import pin_store  # noqa: E402

SERVICE = "flow-lock-test-settings"
PIN_SERVICE = "flow-lock-test-settings-pin"
PAM_FILES = [Path("/etc/pam.d") / SERVICE, Path("/etc/pam.d") / PIN_SERVICE]
NO_PIN = "No PIN: the lock screen asks for your password."
LEGACY = ("No PIN: the lock screen asks for your password. A PIN set before Flow kept it safe from other programs no longer works: "
          "set it up again.")
PIN_SET = "PIN set: the lock screen asks for it first, with a number pad. Your password still works."


class Failed(RuntimeError):
    pass


def wait_for(test, label, timeout=15, pause=0.2):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise Failed(f"Timed out waiting for {label() if callable(label) else label}")


def run(*args, input=None, env=None, check=True):
    done = subprocess.run(args, text=True, input=input, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    if check and done.returncode:
        raise Failed(f"{' '.join(map(str, args))} exited {done.returncode}: {done.stderr.strip()[-300:]}")
    return done


class Smoke:
    def __init__(self, args):
        self.work = Path(args.work).resolve()
        self.shots = Path(args.shots).resolve() if args.shots else None
        self.shell = os.environ.get("FLOW_SHELL") or str(Path(__file__).resolve().parents[1] / "session" / "shell.qml")
        self.session = Path(self.shell).resolve().parent
        self.token = secrets.token_hex(12)
        self.pin = "".join(secrets.choice("0123456789") for _ in range(6))
        self.other = str((int(self.pin) + 1 + secrets.randbelow(999998)) % 1000000).zfill(6)
        self.state = self.work / "pin-state"
        self.store = None
        self.installed = []
        self.process = None
        self.steps = []
        self.env = None
        self.pointer = None
        self.runtime = None

    def step(self, name, detail):
        self.steps.append(f"{name}: {detail}")
        print(f"ok {name}: {detail}", flush=True)

    def fail(self, name, detail):
        raise Failed(f"{name}: {detail}")

    # ---- the test's PAM services ----------------------------------------------------------------------------------------
    def install_pam(self):
        for path in PAM_FILES:
            if path.exists():
                raise Failed(f"{path} exists already: another run's? Not touching it")
        modules = re.search(r"(/nix/store/[^ ]+/lib/security)/pam_unix\.so", Path("/etc/pam.d/login").read_text())
        if not modules:
            raise Failed("cannot find Linux-PAM's modules in /etc/pam.d/login")
        lib = modules.group(1)
        pam = self.work / "pam"
        pam.mkdir(mode=0o700, parents=True, exist_ok=True)
        token = pam / "token"
        token.write_text(self.token)
        token.chmod(0o600)
        tools = {name: shutil.which(name) for name in ("cat", "head", "tr")}
        script = pam / "check-token"
        script.write_text(f"""#!/bin/sh
# Test-only (tests/niri_lock_pin_settings_smoke.py): accepts exactly the token in {token}, nothing else.
expected=$({tools['cat']} {token}) || exit 1
[ -n "$expected" ] || exit 1
typed=$({tools['head']} -c 512 | {tools['tr']} -d '\\000\\n')
[ "$typed" = "$expected" ]
""")
        script.chmod(0o700)
        # The store first: the PIN checker below names its socket (pam_exec reads the service's file only when it runs).
        self.store = pin_store.TestStore(self.work, self.session, SERVICE)
        self.store.start()
        self.step("store", f"the test store on {self.store.socket} (root, pid {self.store.pid}), its password service {SERVICE}")
        checker = pam / "check-pin"
        checker.write_text(f"""#!/bin/sh
# Test-only: the PIN checker next to the shell under test, on the test's state folder.
export PYTHONPATH="{self.session}"
exec {shutil.which('python3')} -S -P -m lock_pin --socket {self.store.socket} check
""")
        checker.chmod(0o700)
        head = f"# Test-only, from tests/niri_lock_pin_settings_smoke.py in {self.work}; deleted when it ends.\n"
        for path, program in zip(PAM_FILES, (script, checker)):
            run("sudo", "-n", "tee", str(path), input=head
                + f"auth [success=done default=ignore] {lib}/pam_exec.so expose_authtok quiet {program}\n"
                + f"auth required {lib}/pam_deny.so\naccount required {lib}/pam_permit.so\n")
            self.installed.append(path)
        self.step("pam", f"{', '.join(map(str, PAM_FILES))} installed; token in {token}")

    def remove_pam(self):
        if self.store is not None:
            self.store.stop()
            self.store = None
        for path in self.installed:
            run("sudo", "-n", "rm", "-f", str(path), check=False)
        self.installed = []
        shutil.rmtree(self.work / "pam", ignore_errors=True)

    # ---- the shell ------------------------------------------------------------------------------------------------------
    def start_shell(self, light, names=None):
        real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        tag = "light" if light else "dark"
        home = self.work / f"shell-{tag}"
        shutil.rmtree(home, ignore_errors=True)
        (home / "config").mkdir(parents=True)
        # The runtime folder holds Quickshell's IPC socket, whose path must fit a socket address (108 bytes): a short one.
        self.runtime = Path(tempfile.mkdtemp(prefix="flow-pin-"))
        (home / "bin").mkdir()
        (home / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        (home / "config" / "floe-appearance.ini").write_text(f"[General]\nlightMode={'true' if light else 'false'}\n")
        wrapper = home / "bin" / "flow-lock-pin"
        wrapper.write_text(f"#!/bin/sh\nexport PYTHONPATH={self.session}\nexec {shutil.which('python3')} -S -P -m lock_pin \"$@\"\n")
        wrapper.chmod(0o755)
        wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
        self.env = dict(os.environ, XDG_STATE_HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                        XDG_RUNTIME_DIR=str(self.runtime),
                        WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                        DBUS_SESSION_BUS_ADDRESS=os.environ.get("DBUS_SESSION_BUS_ADDRESS", f"unix:path={real_runtime}/bus"),
                        PATH=f"{home / 'bin'}:{os.environ['PATH']}", FLOW_LOCK_TEST_PAM_SERVICE=SERVICE,
                        FLOW_LOCK_TEST_PIN_SERVICE=PIN_SERVICE, FLOW_LOCK_TEST_PIN_STATE=str(self.state),
                        FLOW_LOCK_TEST_PIN_SOCKET=str(self.store.socket))
        if names:
            self.env.update(FLOW_LOCK_TEST_PAM_SERVICE=names, FLOW_LOCK_TEST_PIN_SERVICE=names)
        self.process = subprocess.Popen(["quickshell", "-p", self.shell], env=self.env, stdin=subprocess.DEVNULL,
                                        stdout=open(self.work / f"shell-{tag}.log", "a"), stderr=subprocess.STDOUT)
        wait_for(lambda: self.ipc("desk_state") == "closed", "the development shell", timeout=30)
        if self.pointer is None:
            self.pointer = Pointer(env=self.env)

    def stop_shell(self):
        process, self.process = self.process, None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        if self.runtime:
            shutil.rmtree(self.runtime, ignore_errors=True)
            self.runtime = None

    def ipc(self, *call):
        try:
            return subprocess.run(["quickshell", "ipc", "-p", self.shell, "call", "desk", *call], env=self.env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
        except subprocess.SubprocessError:
            return None

    def view(self):
        try:
            return json.loads(self.ipc("lock_pin_view") or "null")
        except ValueError:
            return None

    def says(self, test, label, timeout=15):
        last = {}
        def check():
            last["view"] = self.view()
            return last["view"] and test(last["view"]) and last["view"]
        return wait_for(check, lambda: f"{label} ({last.get('view')})", timeout=timeout)

    def click(self, name, label):
        """Clicks a pointer_target once it is wholly on screen (each step scrolls the section's buttons into view, 50 ms after)."""
        def read():
            try:
                found = json.loads(self.ipc("pointer_target", name) or "null")
            except ValueError:
                return None
            if not found:
                return None
            x, y = center(found)
            p = self.pointer
            return found if p.left <= x < p.left + p.width and p.top <= y < p.top + p.height else None
        wait_for(read, f"{label}: {name} on screen", timeout=5)
        self.pointer.click(self.pointer.hover(read, f"{label}: {name}"))

    def type(self, text):
        run("wtype", text)
        time.sleep(0.2)
        run("wtype", "-k", "Return")

    def shot(self, name):
        if self.shots:
            self.shots.mkdir(parents=True, exist_ok=True)
            self.pointer.park()
            time.sleep(0.4)
            run("grim", str(self.shots / name))

    def checker(self, pin):
        """The lock's checker, as pam_exec runs it (the PIN on stdin, ending in a NUL): its exit code."""
        return run(shutil.which("python3"), "-S", "-P", "-m", "lock_pin", "--socket", str(self.store.socket), "check", input=pin + "\0",
                   env=dict(os.environ, PYTHONPATH=str(self.session), PAM_TYPE="auth"), check=False).returncode

    def hash(self):
        """(owner, mode, sha256) of the store's hash for this user, or None."""
        path = self.store.hash_file()
        return pin_store.root_file(path) if pin_store.root_exists(path) else None

    # ---- one appearance -------------------------------------------------------------------------------------------------
    def appearance(self, light):
        tag = "light" if light else "dark"
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "lock-pin").write_text("scrypt:15:8:1:planted:by-the-test\n")
        self.start_shell(light)
        try:
            self.ipc("lock_pin_open")
            view = self.says(lambda v: v["in_view"] and v["status"] is not None and v["status"].get("service"),
                             f"open.{tag}: the section in view, with the PIN's service")
            if view["summary"] != LEGACY or view["buttons"] != ["Set up PIN"] or view["status"]["set"] or not view["status"]["legacy"]:
                self.fail(f"open.{tag}", f"with no PIN and an old PIN's file: {view}")
            if view["service"] != PIN_SERVICE or view["password_service"] != SERVICE:
                self.fail(f"open.{tag}", f"the services are {view['service']!r} and {view['password_service']!r}")
            self.step(f"open.{tag}", f"an old PIN's file is not imported; Settings' Lock screen in view: {view['summary']!r}, "
                                     f"buttons {view['buttons']}")
            self.shot(f"settings-old-pin-{tag}.png")

            self.click("lockpin_setup", f"password.{tag}")
            self.says(lambda v: v["step"] == "password" and v["field_focused"], f"password.{tag}: the password step, focused")
            self.shot(f"settings-password-{tag}.png")
            self.type(f"wrong-{self.token[:6]}")
            view = self.says(lambda v: v["message"] == "Wrong password", f"password.{tag}: 'Wrong password'")
            if view["step"] != "password" or view["typed"] != 0:
                self.fail(f"password.{tag}", f"after a wrong password: {view}")
            self.click("lockpin_field", f"password.{tag}")
            self.type(self.token)
            view = self.says(lambda v: v["step"] == "pin" and v["typed"] == 0, f"password.{tag}: the PIN step")
            if not view["password_held"]:
                self.fail(f"password.{tag}", "the password is not held for the store after its step")
            self.step(f"password.{tag}", "Set up PIN asks for the password: a wrong token says 'Wrong password', the token "
                                         "moves on to the PIN")

            self.type(self.pin[:3])
            self.says(lambda v: v["message"] == "A PIN has 4 to 12 digits" and v["step"] == "pin" and v["typed"] == 3,
                      f"pin.{tag}: too short, the three digits kept")
            run("wtype", "ab1x")
            view = self.says(lambda v: v["typed"] > 3, f"pin.{tag}: the digit typed")
            time.sleep(0.3)
            view = self.view()
            if view["typed"] != 4:
                self.fail(f"pin.{tag}", f"'ab1x' typed after three digits: the field holds {view['typed']} characters, not 4")
            for _ in range(4):
                run("wtype", "-k", "BackSpace")
            self.says(lambda v: v["typed"] == 0, f"pin.{tag}: the field empty again")
            self.type(self.pin)
            self.says(lambda v: v["step"] == "confirm", f"pin.{tag}: the confirmation")
            self.type(self.other)
            self.says(lambda v: v["step"] == "pin" and v["message"].startswith("The two PINs differ"), f"pin.{tag}: PINs differ")
            if self.hash() is not None:
                self.fail(f"pin.{tag}", "a PIN was saved before it was confirmed")
            self.type(self.pin)
            view = self.says(lambda v: v["step"] == "confirm", f"pin.{tag}: the confirmation again")
            if view["buttons"] != ["Cancel", "Save PIN"]:
                self.fail(f"pin.{tag}", f"the confirmation's buttons are {view['buttons']}")
            run("wtype", self.pin)
            self.says(lambda v: v["typed"] == len(self.pin), f"pin.{tag}: the PIN typed again")
            self.click("lockpin_continue", f"pin.{tag}")  # Save PIN, with the pointer
            view = self.says(lambda v: v["step"] == "" and v["message"].startswith("PIN set.") and v["status"] and v["status"]["set"],
                             f"pin.{tag}: the PIN saved")
            if view["summary"] != PIN_SET or view["buttons"] != ["Change PIN", "Remove PIN"] or view["password_held"]:
                self.fail(f"pin.{tag}", f"with a PIN: {view}")
            owner, mode, _ = self.hash()
            stored = run("sudo", "-n", "cat", str(self.store.hash_file())).stdout
            if (owner, mode) != ("root", "600") or not stored.startswith("scrypt:15:8:1:") or self.pin in stored:
                self.fail(f"pin.{tag}", f"the hash is {owner}'s, mode {mode}, and starts {stored[:16]!r}")
            if (self.state / "lock-pin").exists():
                self.fail(f"pin.{tag}", "the old PIN's file is still there after a PIN was set")
            wrong, right = self.checker(self.other), self.checker(self.pin)
            if (wrong, right) != (1, 0):
                self.fail(f"pin.{tag}", f"the checker answers {wrong} to another PIN and {right} to the PIN set (not 1 and 0)")
            self.step(f"pin.{tag}", "3 digits: 'A PIN has 4 to 12 digits'; letters are not taken; a confirmation that differs asks "
                                    f"again; the same PIN twice: {view['message']!r}, {view['buttons']}; the hash root's, mode 600, "
                                    "scrypt:15:8:1, not the PIN; the old file gone; the password held from its step to the save "
                                    "only; the checker takes the PIN set (0) and refuses another (1)")
            self.shot(f"settings-pin-set-{tag}.png")

            before = self.hash()
            if not light:
                # The store checks the password itself: a token changed after Settings' own check is refused at the save.
                self.click("lockpin_setup", "store-refuses")
                self.says(lambda v: v["step"] == "password" and v["field_focused"], "store-refuses: the password step")
                self.type(self.token)
                self.says(lambda v: v["step"] == "pin", "store-refuses: the PIN step")
                token = self.work / "pam" / "token"
                token.write_text(secrets.token_hex(12))
                try:
                    self.type(self.other)
                    self.says(lambda v: v["step"] == "confirm", "store-refuses: the confirmation")
                    self.type(self.other)
                    view = self.says(lambda v: v["step"] == "" and v["message"] == "Wrong password", "store-refuses: 'Wrong password'",
                                     timeout=20)
                finally:
                    token.write_text(self.token)
                if self.hash() != before or self.checker(self.pin) != 0 or view["password_held"]:
                    self.fail("store-refuses", f"after the store refused: hash changed {self.hash() != before}, {view}")
                self.step("store-refuses", "the token changed after the password step: the store refuses the save, Settings says "
                                           "'Wrong password', the PIN is unchanged and the password is dropped")

            self.click("lockpin_setup", f"cancel.{tag}")
            self.says(lambda v: v["step"] == "password", f"cancel.{tag}: the password step")
            self.type(self.token)
            view = self.says(lambda v: v["step"] == "pin" and v["password_held"], f"cancel.{tag}: the PIN step, the password held")
            run("wtype", "123")
            self.says(lambda v: v["typed"] == 3, f"cancel.{tag}: three digits typed")
            view = self.view()
            if "Cancel" not in view["buttons"]:
                self.fail(f"cancel.{tag}", f"no Cancel: {view['buttons']}")
            self.click("lockpin_cancel", f"cancel.{tag}")
            view = self.says(lambda v: v["step"] == "", f"cancel.{tag}: the form closed")
            if view["typed"] != 0 or view["password_held"] or self.hash() != before:
                self.fail(f"cancel.{tag}", f"after Cancel: {view}, PIN changed {self.hash() != before}")
            self.step(f"cancel.{tag}", "Change PIN, the token, then Cancel at the PIN step: the form closes, the field is empty, "
                                       "the password is dropped, the PIN unchanged")

            self.click("lockpin_remove", f"remove.{tag}")
            view = self.says(lambda v: v["step"] == "password" and v["action"] == "remove" and v["field_focused"],
                             f"remove.{tag}: Remove PIN asks for the password")
            if self.hash() != before or view["buttons"] != ["Cancel", "Remove PIN"]:
                self.fail(f"remove.{tag}", f"Remove PIN's password step: {view['buttons']}, PIN changed {self.hash() != before}")
            self.shot(f"settings-remove-password-{tag}.png")
            self.type(f"wrong-{self.token[:6]}")
            view = self.says(lambda v: v["message"] == "Wrong password", f"remove.{tag}: 'Wrong password'")
            if view["step"] != "password" or self.hash() != before or self.checker(self.pin) != 0:
                self.fail(f"remove.{tag}", f"after a wrong password: {view}, PIN changed {self.hash() != before}")
            self.click("lockpin_field", f"remove.{tag}")
            self.type(self.token)
            view = self.says(lambda v: v["status"] and not v["status"]["set"] and v["message"].startswith("PIN removed"),
                             f"remove.{tag}: the PIN removed")
            if self.hash() is not None or view["buttons"] != ["Set up PIN"] or view["summary"] != NO_PIN or view["password_held"]:
                self.fail(f"remove.{tag}", f"after Remove PIN: {view}, hash {self.hash()}")
            self.step(f"remove.{tag}", f"Remove PIN asks for the password; a wrong token: 'Wrong password', the PIN stays; the "
                                       f"token: the hash is gone, {view['message']!r}, {view['buttons']}")
            self.shot(f"settings-removed-{tag}.png")

            if not light:
                self.held()
        finally:
            self.stop_shell()

    def held(self):
        """The password Settings holds for the store goes when the page closes, and a minute after its step at most."""
        self.click("lockpin_setup", "held.close")
        self.says(lambda v: v["step"] == "password" and v["field_focused"], "held.close: the password step")
        self.type(self.token)
        self.says(lambda v: v["step"] == "pin" and v["password_held"], "held.close: the PIN step, the password held")
        self.ipc("toggle")  # Desk closes, and the page with it
        wait_for(lambda: self.ipc("desk_state") == "closed", "held.close: Desk closed")
        self.ipc("lock_pin_open")
        view = self.says(lambda v: v["in_view"], "held.close: the page again")
        if view["step"] != "" or view["password_held"]:
            self.fail("held.close", f"after the page closed: {view}")
        self.step("held.close", "Desk closed at the PIN step: the form is gone and the password is no longer held")
        self.click("lockpin_setup", "held.minute")
        self.says(lambda v: v["step"] == "password" and v["field_focused"], "held.minute: the password step")
        self.type(self.token)
        self.says(lambda v: v["step"] == "pin" and v["password_held"], "held.minute: the PIN step, the password held")
        started = time.monotonic()
        view = self.says(lambda v: v["step"] == "password", "held.minute: back at the password step", timeout=75)
        took = time.monotonic() - started
        if view["password_held"] or not view["message"].startswith("More than a minute passed") or took < 55:
            self.fail("held.minute", f"after {took:.0f} s at the PIN step: {view}")
        self.step("held.minute", f"left at the PIN step: after {took:.0f} s the password is dropped and asked again: "
                                 f"{view['message']!r}")
        self.click("lockpin_cancel", "held.minute")

    def names(self):
        """Test names that do not start with flow-lock-test are ignored: Settings uses Flow's own services."""
        self.start_shell(False, names="login")
        try:
            self.ipc("lock_pin_open")
            view = self.says(lambda v: v["status"] is not None, "names: the section read")
            if (view["service"], view["password_service"]) != ("flow-lock-pin", "flow-lock"):
                self.fail("names", f"FLOW_LOCK_TEST_PAM_SERVICE and FLOW_LOCK_TEST_PIN_SERVICE=login made Settings use "
                                   f"{view['password_service']!r} and {view['service']!r}")
            if view["socket"] != "" or view["state"] != "":
                self.fail("names", f"a test socket or state folder was taken with services named login: {view}")
            self.step("names", "test services named login are ignored: Settings uses flow-lock for the password, flow-lock-pin, and "
                               "the shipped store")
        finally:
            self.stop_shell()

    def run(self):
        self.work.mkdir(parents=True, exist_ok=True)
        if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode == 0:
            raise Failed("stop the installed shell first: systemctl --user stop flow-shell")
        self.step("preflight", f"system {os.readlink('/run/current-system')}; shell {self.shell}")
        self.install_pam()
        try:
            for light in (False, True):
                self.appearance(light)
            self.names()
        finally:
            self.stop_shell()
            self.remove_pam()
            shutil.rmtree(self.state, ignore_errors=True)
        print(json.dumps({"result": "pass", "steps": self.steps}, indent=1, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True)
    parser.add_argument("--shots")
    args = parser.parse_args()
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    Smoke(args).run()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Lock PIN settings test failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
