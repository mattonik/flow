#!/usr/bin/env python3
"""Neutralised copies of Flow's lock for tests/niri_flow_lock_smoke.py: each check must fail when the behaviour it covers is
switched off. Run in the guest by tests/run_flow_lock_mutants.sh (which holds the screen lock and sets up python-dbusmock).

Each mutant copies the lock a flow-lock wrapper runs (its PYTHONPATH, the session's Python, and its --qml folder; by default the
installed flow-lock's store paths), changes one line in flow_lock.py or lock.qml (exactly one match; symbols kept), writes a wrapper
like the original that runs the copies, and runs the smoke's group for it. A mutant passes this script when the smoke fails, at the
check named in its row. The copies' __pycache__ is deleted first: Nix compiles unchecked-hash bytecode that ignores edits.

    python3 tests/flow_lock_mutants.py WORK [--lock WRAPPER] [--only NAME,...]
"""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent

# name, file, old, new, smoke group, the failure the smoke must report (a fragment of its message)
MUTANTS = [
    ("no-restart", "flow_lock.py",
     '                if outcome == "failed":\n                    break',
     '                if outcome in ("failed", "died", "lost"):\n                    return 1',
     "main", "main.term: no new secure lock"),
    ("crash-handler-on", "flow_lock.py",
     'env = dict(self.env, FLOW_LOCK_READY=self.ready_file, QS_DISABLE_CRASH_HANDLER="1",',
     'env = dict(self.env, FLOW_LOCK_READY=self.ready_file,',
     # Quickshell's relaunch after the crash either holds (no new lock) or fails and exits 255 (seen both); the handler's own
     # trace is checked in either case.
     "crash", ("crash.segv: no new secure lock", "crash.handler: Quickshell's crash handler ran")),
    ("cores-on", "flow_lock.py",
     '    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))',
     '    pass',
     "crash", "crash."),  # the core delays the exit (crash.segv) or is kept (crash.cores)
    ("no-unlock-confirm", "flow_lock.py",
     'if wait_for(lambda: session_locked(self.env) is not True, UNLOCK_CONFIRM):',
     'if True:',
     "false-exit", "false-exit: a new lock"),
    ("no-pam-check", "flow_lock.py",
     'if not os.path.exists(os.path.join(PAM_DIR, service)):',
     'if False:',
     "pam-missing", "pam-missing: swaylock under the supervisor"),
    ("no-fallback", "flow_lock.py",
     '        if self.run_swaylock():\n            return 0\n',
     '        if False:\n            return 0\n',
     "fallback", "fallback.syntax: swaylock under the supervisor"),
    ("no-ready-wait", "flow_lock.py",
     '        while not os.path.exists(self.ready_file):',
     '        while False:',
     "fallback", "fallback.never: swaylock under the supervisor"),
    ("no-start-timeout", "flow_lock.py",
     '            if time.monotonic() > deadline:\n                log(f"the lock did not lock',
     '            if False:\n                log(f"the lock did not lock',
     "fallback", "fallback.never: swaylock under the supervisor"),
    ("no-restart-limit", "flow_lock.py",
     '                if len(exits) >= RESTARTS:',
     '                if False:',
     "storm", "storm: swaylock under the supervisor"),
    ("daemon-returns-at-once", "flow_lock.py",
     '            readable, _, _ = select.select([ready], [], [], DAEMON_TIMEOUT)\n'
     '            return 0 if readable and os.read(ready, 1) == b"L" else 1',
     '            return 0',
     "daemon", "daemon.returns"),
    ("no-single-supervisor", "flow_lock.py",
     '        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)',
     '        pass',
     "daemon", "daemon.second"),
    ("never-locks", "lock.qml",
     '        locked: true\n',
     '        locked: false\n',
     "main", "main: a secure Flow lock"),
    ("wrong-password-unlocks", "lock.qml",
     '            if (result === PamResult.Success) {',
     '            if (result === PamResult.Success || result === PamResult.Failed) {',
     "main", "main.wrong"),
    ("exit-without-unlock", "lock.qml",
     '        lock.locked = false\n',
     '        void 0\n',
     "main", "main.unlock"),
    ("second-output-blank", "lock.qml",
     '                id: view\n                anchors.fill: parent\n',
     '                id: view\n                anchors.fill: parent\n                visible: !surface.screen || surface.screen.name !== "Virtual-2"\n',
     "main", "main.hotplug"),
    ("no-network", "lock.qml",
     ': wiredUp ? "Ethernet" + networkReach',
     ': wiredUp ? ""',
     "main", "main.shows: network"),
    ("shows-notifications", "lock.qml",
     '    property date now: new Date()\n',
     '    property date now: new Date()\n'
     '    property string spied: ""\n'
     '    Process { running: true; command: ["dbus-monitor", "--session", "interface=\'org.freedesktop.Notifications\',member=\'Notify\'"]\n'
     '        stdout: SplitParser { onRead: line => { const m = line.match(/string "(FLOWLOCK[^"]*)"/); if (m) root.spied = m[1] } } }\n',
     "main", "main.notification"),
    ("no-battery", "lock.qml",
     'readonly property bool batteryShown: !!battery && battery.isLaptopBattery',
     'readonly property bool batteryShown: !!battery && battery.isLaptopBattery && false',
     "battery", "battery.dark: the lock to show 'Battery 15% · low'"),
    ("no-low-colour", "lock.qml",
     'root.batteryLevel === 1 ? theme.warning',
     'root.batteryLevel === 1 ? theme.textSecondary',
     "battery", "battery.dark: the lock to show 'Battery 15% · low' in warning"),
    ("no-critical-colour", "lock.qml",
     'root.batteryLevel === 2 ? theme.danger',
     'root.batteryLevel === 2 ? theme.warning',
     "battery", "battery.critical"),
    ("no-caps-hint", "lock.qml",
     'visible: root.capsLock\n                        textFormat: Text.PlainText\n                        text: "Caps Lock is on"',
     'visible: false\n                        textFormat: Text.PlainText\n                        text: "Caps Lock is on"',
     "main", "main.caps"),
    ("fixed-thresholds", "lock.qml",
     '        return { low: low, critical: critical }\n    }\n    readonly property var battery:',
     '        return defaults\n    }\n    readonly property var battery:',
     "battery", "battery.thresholds: the lock to show 'Battery 25% · low'"),
    ("invalid-thresholds-taken", "lock.qml",
     "isNaN(low) || isNaN(critical) || critical >= low) {",
     "false) {",
     "battery", "battery.invalid: the lock to show 'Battery 15% · low'"),
    ("any-test-pam-name", "lock.qml",
     '/^flow-lock-test[a-z0-9-]*$/.test(testService) ? testService',
     'testService !== "" ? testService',
     "pam-name", "pam-name: FLOW_LOCK_TEST_PAM_SERVICE=login made the lock use 'login'"),
    # The lock's PIN (ADR-0017), group pin.
    ("pin-never-asked", "lock.qml",
     "readonly property bool pinAvailable: !!pinStatus && pinStatus.set === true",
     "readonly property bool pinAvailable: false && !!pinStatus && pinStatus.set === true",
     "pin", "pin.dark: the lock to ask for the PIN"),
    ("no-keypad", "lock.qml",
     "                        visible: root.pinMode\n                        anchors.horizontalCenter: parent.horizontalCenter\n                        columns: 3",
     "                        visible: false\n                        anchors.horizontalCenter: parent.horizontalCenter\n                        columns: 3",
     "pin", "pin.dark.keypad: "),
    ("keys-type-nothing", "lock.qml",
     "else if (root.password.length < 12 && !root.checking) root.password += key.modelData",
     "else if (false) root.password += key.modelData",
     "pin", "pin.dark.wrong: 6 digits in the field"),
    ("no-delete-key", "lock.qml",
     'if (key.modelData === "⌫") root.password = root.password.slice(0, -1)',
     'if (key.modelData === "⌫") root.password = root.password',
     "pin", "pin.dark.right: 6 digits in the field"),
    ("no-tries-left", "lock.qml",
     'root.message = "Wrong PIN · " + left + (left === 1 ? " try left" : " tries left")',
     'root.message = "Wrong PIN"',
     "pin", "pin.dark.wrong: after a wrong PIN the lock says"),
    ("pin-to-password-service", "lock.qml",
     "config: root.attemptWasPin ? root.pinService : root.pamService",
     "config: root.pamService",
     "pin", "pin.dark.wrong: after a wrong PIN the lock says"),
    ("lockout-ignored", "lock.qml",
     "        && pinStatus.locked_out === false",
     "        && true",
     "pin", "pin.off-dark"),
    ("no-reset-after-password", "lock.qml",
     'if (!root.attemptWasPin && root.resetPassword !== "") {',
     "if (false) {",
     "pin", "pin.off-dark.password: the count is"),
    # ADR-0018: the store forgets wrong tries only for the password, which the lock hands on.
    ("reset-without-password", "lock.qml",
     'onStarted: { write(root.resetPassword + "\\n"); root.resetPassword = "" }',
     'onStarted: { write("\\n"); root.resetPassword = "" }',
     "pin", "pin.off-dark.password: the count is"),
    ("reset-password-not-kept", "lock.qml",
     'resetPassword = !pinMode && pinStatus && pinStatus.set && pinStatus.failures > 0 ? password : ""',
     'resetPassword = ""',
     "pin", "pin.off-dark.password: the count is"),
    # The store's own password check (session/lock_pin_store.py), with a real account (pin.real-password).
    ("no-account-check", "lock_pin_store.py",
     "        if result == PAM_SUCCESS:\n            result = pam.pam_acct_mgmt(handle, 0)",
     "        if False:\n            result = pam.pam_acct_mgmt(handle, 0)",
     "pin", "pin.real-password: "),
    ("pin-socket-without-test-name", "lock.qml",
     'readonly property string pinSocket: testPin ? (Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET") || "") : ""',
     'readonly property string pinSocket: Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET") || ""',
     "pin", "pin.name: "),
    ("no-password-instead", "lock.qml",
     "onClicked: { root.choosePassword(root.pinMode); field.forceActiveFocus() }",
     "onClicked: { field.forceActiveFocus() }",
     "pin", "pin.instead"),
    ("pin-without-service", "lock.qml",
     " && pinStatus.service === true\n",
     "\n",
     "pin", "pin.no-service"),
    ("any-test-pin-name", "lock.qml",
     "readonly property bool testPin: /^flow-lock-test[a-z0-9-]*$/.test(testPinService)",
     'readonly property bool testPin: testPinService !== ""',
     "pin", "pin.name: FLOW_LOCK_TEST_PIN_SERVICE=login"),
    ("short-pin-counts", "lock.qml",
     "if (pinMode && password.length < 4) {",
     "if (false) {",
     "pin", "pin.short"),
    ("habit-goes-to-pin", "lock.qml",
     "} else if (root.pinMode && event.text.length === 1 && event.text.charCodeAt(0) >= 32",
     "} else if (false && event.text.length === 1 && event.text.charCodeAt(0) >= 32",
     "pin", "pin.habit"),
    ("pin-state-without-test-name", "lock.qml",
     'readonly property string pinState: testPin ? (Quickshell.env("FLOW_LOCK_TEST_PIN_STATE") || "") : ""',
     'readonly property string pinState: Quickshell.env("FLOW_LOCK_TEST_PIN_STATE") || ""',
     "pin", "pin.name: "),
]
# shows-notifications also needs its text on screen: the spied summary goes into the view, beside the date.
SPY_TEXT = ('                        text: root.now.toLocaleDateString(Qt.locale(), "dddd d MMMM")\n',
            '                        text: root.now.toLocaleDateString(Qt.locale(), "dddd d MMMM") + root.spied\n')


def replace_once(text, old, new, what):
    if text.count(old) != 1:
        raise SystemExit(f"{what}: {text.count(old)} matches for {old!r}")
    return text.replace(old, new)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work")
    parser.add_argument("--lock", default=shutil.which("flow-lock"))
    parser.add_argument("--only")
    args = parser.parse_args()
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    wrapper = Path(args.lock).read_text()
    python = re.search(r'export PYTHONPATH="([^"]+)"', wrapper).group(1)
    qml = re.search(r"--qml (\S+)", wrapper).group(1)
    chosen = args.only.split(",") if args.only else [m[0] for m in MUTANTS]
    # Every chosen mutant's line must be there once before any runs, so a stale one stops the run at its start.
    for name, file, old, *_ in MUTANTS:
        if name in chosen:
            source = Path(python if file.endswith(".py") else Path(qml).parent) / file
            replace_once(source.read_text(), old, old, name)
    results, survived = [], []
    for name, file, old, new, group, expected in MUTANTS:
        if name not in chosen:
            continue
        folder = work / name
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(python, folder / "python", symlinks=False)
        shutil.copytree(Path(qml).parent, folder / "lock", symlinks=False)
        for path in (folder / "python", folder / "lock"):
            subprocess.run(["chmod", "-R", "u+w", str(path)], check=True)
        shutil.rmtree(folder / "python" / "__pycache__", ignore_errors=True)
        target = folder / ("python" if file.endswith(".py") else "lock") / file
        text = replace_once(target.read_text(), old, new, name)
        if name == "shows-notifications":
            text = replace_once(text, *SPY_TEXT, name)
        target.write_text(text)
        mutant = folder / "flow-lock"
        mutant.write_text(wrapper.replace(f'export PYTHONPATH="{python}"', f'export PYTHONPATH="{folder / "python"}"')
                          .replace(f"--qml {qml}", f"--qml {folder / 'lock' / 'lock.qml'}"))
        mutant.chmod(0o755)
        print(f"==== {name}: {file}: {old.strip()!r} -> {new.strip()[:120]!r}; group {group}", flush=True)
        # A smoke past its time gets SIGTERM, which it turns into an exit through its cleanup (unlocked, the test PAM service
        # removed); SIGKILL only if that hangs too.
        smoke = subprocess.Popen([sys.executable, str(HERE / "niri_flow_lock_smoke.py"), "--work", str(folder / "run"),
                                  "--lock", str(mutant), "--only", group], text=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        try:
            output, _ = smoke.communicate(timeout=900)
        except subprocess.TimeoutExpired:
            smoke.terminate()
            try:
                output, _ = smoke.communicate(timeout=120)
            except subprocess.TimeoutExpired:
                smoke.kill()
                output, _ = smoke.communicate()
            output += "\n(the smoke ran past 900 s and was stopped)"
        done = subprocess.CompletedProcess(smoke.args, smoke.returncode, output)
        print(done.stdout, flush=True)
        failure = next((line for line in done.stdout.splitlines() if line.startswith("Flow lock test failed:")), "")
        ok = done.returncode != 0 and any(e in failure for e in ((expected,) if isinstance(expected, str) else expected))
        results.append((name, ok, failure))
        if not ok:
            survived.append(name)
        print(f"==== {name}: {'FAILED THE SMOKE AS EXPECTED' if ok else 'NOT CAUGHT AS EXPECTED'} (exit {done.returncode}): "
              f"{failure or 'no failure line'}", flush=True)
        if "THE GUEST IS STILL LOCKED" in done.stdout:
            raise SystemExit(f"stopped after {name}: the guest is still locked")
    print("\n==== summary")
    for name, ok, failure in results:
        print(f"{'caught' if ok else 'MISSED'}  {name}: {failure}")
    if survived:
        print(f"\n{len(survived)} mutant(s) not caught as expected: {', '.join(survived)}")
        sys.exit(1)
    print(f"\nall {len(results)} mutants caught")


if __name__ == "__main__":
    main()
