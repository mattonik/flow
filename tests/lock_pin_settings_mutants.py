#!/usr/bin/env python3
"""Neutralised copies of Settings' Lock screen (session/shell.qml) for tests/niri_lock_pin_settings_smoke.py: each check must fail
when the behaviour it covers is switched off. Run in the guest, with the screen lock held and the installed shell stopped (as
tests/run_lock_pin_settings_smoke.sh does for one run):

    FLOW_SCREEN_LOCK_HELD=1 python3 tests/lock_pin_settings_mutants.py WORK [--only NAME,...]

Each mutant copies this checkout's session folder, changes one line of shell.qml (exactly one match; symbols kept), and runs the
smoke against the copy (FLOW_SHELL). It passes when the smoke fails with the message in its row.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent

# name, old, new, the failure the smoke must report (a fragment of its message)
MUTANTS = [
    ("no-password-step", '        lockPinStep = "password"\n', '        lockPinStep = "pin"\n',
     "password.dark: the password step"),
    ("wrong-password-accepted", 'if (result !== PamResult.Success) { root.lockPinPassword = ""; lockPinField.clear();',
     'if (false) { root.lockPinPassword = ""; lockPinField.clear();', "password.dark: 'Wrong password'"),
    ("no-clear-after-wrong", '{ root.lockPinPassword = ""; lockPinField.clear(); root.lockPinSay("Wrong password", true) }',
     '{ root.lockPinPassword = ""; root.lockPinSay("Wrong password", true) }', "password.dark: after a wrong password"),
    ("short-pin-taken", "if (!/^[0-9]{4,12}$/.test(text))", "if (false)", "pin.dark: too short"),
    ("letters-taken", 'validator: root.lockPinStep === "password" ? null : lockPinDigits', "validator: null",
     "pin.dark: 'ab1x' typed after three digits"),
    ("no-confirm-check", "if (text !== lockPinFirst) {", "if (false) {", "pin.dark: PINs differ"),
    ("other-pin-written", 'write(root.lockPinPassword + "\\n" + root.lockPinFirst + "\\n")',
     'write(root.lockPinPassword + "\\n" + root.lockPinFirst + "0\\n")', "pin.dark: the checker answers"),
    ("field-outlives-step", "function onLockPinStepChanged() { lockPinField.clear(); if",
     "function onLockPinStepChanged() { if", "password.dark: the PIN step"),
    ("remove-does-nothing", 'onClicked: root.lockPinBegin("remove")', "onClicked: {}", "remove.dark"),
    ("no-foot-reveal", "onTriggered: root.reveal(lockPinFoot) }", "onTriggered: {} }", "lockpin_continue on screen"),
    ("any-pin-name", "readonly property bool lockPinTest: /^flow-lock-test[a-z0-9-]*$/.test(lockPinTestService)",
     'readonly property bool lockPinTest: lockPinTestService !== ""', "names: FLOW_LOCK_TEST_PAM_SERVICE"),
    ("any-password-name", "/^flow-lock-test[a-z0-9-]*$/.test(lockPasswordTestService) ? lockPasswordTestService",
     'lockPasswordTestService !== "" ? lockPasswordTestService', "names: FLOW_LOCK_TEST_PAM_SERVICE"),
    # ADR-0018: the store needs the password, so Settings asks for it to remove the PIN, sends it with each change, and drops it.
    ("remove-without-password", 'onClicked: root.lockPinBegin("remove")', "onClicked: lockPinClearProcess.running = true",
     "remove.dark: Remove PIN asks for the password"),
    ("password-not-sent-on-set", 'write(root.lockPinPassword + "\\n" + root.lockPinFirst + "\\n")',
     'write("\\n" + root.lockPinFirst + "\\n")', "pin.dark: the PIN saved"),
    ("password-not-sent-on-remove", 'onStarted: { write(root.lockPinPassword + "\\n"); root.lockPinPassword = "" }',
     'onStarted: { write("\\n"); root.lockPinPassword = "" }', "remove.dark: the PIN removed"),
    ("password-not-held", "            lockPinPassword = text\n            lockPinPam.pending = text\n",
     "            lockPinPam.pending = text\n", "password.dark: the password is not held"),
    ("password-kept-after-cancel", '        lockPinPassword = ""\n        if (lockPinStep !== "saving") lockPinStep = ""\n',
     '        if (lockPinStep !== "saving") lockPinStep = ""\n', "cancel.dark: after Cancel"),
    ("old-pin-not-said", "        : !lockPinStatus.set && lockPinStatus.legacy ?", "        : false ?", "open.dark"),
    ("store-refusal-unsaid", 'lockPinSay(code === 3 ? "Wrong password"', 'lockPinSay(code === 99 ? "Wrong password"',
     "store-refuses"),
    ("pin-socket-any-name", 'readonly property string lockPinSocket: lockPinTest ? (Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET") || "") : ""',
     'readonly property string lockPinSocket: Quickshell.env("FLOW_LOCK_TEST_PIN_SOCKET") || ""', "names: "),
    ("password-lives-forever", "        interval: 60000\n        onTriggered: {\n            if (root.lockPinPassword",
     "        interval: 6000000\n        onTriggered: {\n            if (root.lockPinPassword", "held.minute"),
    ("page-close-keeps-password", "onLockPinPageShownChanged: if (lockPinPageShown) readLockPin(); else lockPinCancel()",
     "onLockPinPageShownChanged: if (lockPinPageShown) readLockPin()", "held.close"),
    ("pin-state-any-name", 'readonly property string lockPinState: lockPinTest ? (Quickshell.env("FLOW_LOCK_TEST_PIN_STATE") || "") : ""',
     'readonly property string lockPinState: Quickshell.env("FLOW_LOCK_TEST_PIN_STATE") || ""', "names: "),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work")
    parser.add_argument("--only")
    args = parser.parse_args()
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    source = (HERE.parent / "session" / "shell.qml").read_text()
    chosen = args.only.split(",") if args.only else [m[0] for m in MUTANTS]
    for name, old, *_ in MUTANTS:
        if name in chosen and source.count(old) != 1:
            raise SystemExit(f"{name}: {source.count(old)} matches for {old!r}")
    results = []
    for name, old, new, expected in MUTANTS:
        if name not in chosen:
            continue
        folder = work / name
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(HERE.parent / "session", folder / "session", ignore=shutil.ignore_patterns("__pycache__"))
        (folder / "session" / "shell.qml").write_text(source.replace(old, new))
        print(f"==== {name}: {old.strip()!r} -> {new.strip()!r}", flush=True)
        done = subprocess.run([sys.executable, str(HERE / "niri_lock_pin_settings_smoke.py"), "--work", str(folder / "run")],
                              env={**os.environ, "FLOW_SHELL": str(folder / "session" / "shell.qml")}, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
        print(done.stdout, flush=True)
        failure = next((line for line in done.stdout.splitlines() if line.startswith("Lock PIN settings test failed:")), "")
        ok = done.returncode != 0 and expected in failure
        results.append((name, ok, failure))
        print(f"==== {name}: {'FAILED THE SMOKE AS EXPECTED' if ok else 'NOT CAUGHT AS EXPECTED'} (exit {done.returncode}): "
              f"{failure or 'no failure line'}", flush=True)
        if ok:
            shutil.rmtree(folder, ignore_errors=True)  # a missed mutant's copy and logs stay, to be read
    print("\n==== summary")
    for name, ok, failure in results:
        print(f"{'caught' if ok else 'MISSED'}  {name}: {failure}")
    missed = [name for name, ok, _ in results if not ok]
    if missed:
        print(f"\n{len(missed)} mutant(s) not caught as expected: {', '.join(missed)}")
        sys.exit(1)
    print(f"\nall {len(results)} mutants caught")


if __name__ == "__main__":
    main()
