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
    ("wrong-password-accepted", 'if (result === PamResult.Success) { root.lockPinSay("", false); root.lockPinStep = "pin" }',
     'if (true) { root.lockPinSay("", false); root.lockPinStep = "pin" }', "password.dark: 'Wrong password'"),
    ("no-clear-after-wrong", 'else { lockPinField.clear(); root.lockPinSay("Wrong password", true) }',
     'else { root.lockPinSay("Wrong password", true) }', "password.dark: after a wrong password"),
    ("short-pin-taken", "if (!/^[0-9]{4,12}$/.test(text))", "if (false)", "pin.dark: too short"),
    ("letters-taken", 'validator: root.lockPinStep === "password" ? null : lockPinDigits', "validator: null",
     "pin.dark: 'ab1x' typed after three digits"),
    ("no-confirm-check", "if (text !== lockPinFirst) {", "if (false) {", "pin.dark: PINs differ"),
    ("other-pin-written", 'onStarted: { write(root.lockPinFirst + "\\n"); root.lockPinFirst = "" }',
     'onStarted: { write(root.lockPinFirst + "0\\n"); root.lockPinFirst = "" }', "pin.dark: the checker answers"),
    ("field-outlives-step", "function onLockPinStepChanged() { lockPinField.clear(); if",
     "function onLockPinStepChanged() { if", "password.dark: the PIN step"),
    ("remove-does-nothing", "onClicked: lockPinClearProcess.running = true", "onClicked: {}", "remove.dark"),
    ("no-foot-reveal", "onTriggered: root.reveal(lockPinFoot) }", "onTriggered: {} }", "lockpin_continue on screen"),
    ("any-pin-name", "readonly property bool lockPinTest: /^flow-lock-test[a-z0-9-]*$/.test(lockPinTestService)",
     'readonly property bool lockPinTest: lockPinTestService !== ""', "names: FLOW_LOCK_TEST_PAM_SERVICE"),
    ("any-password-name", "/^flow-lock-test[a-z0-9-]*$/.test(lockPasswordTestService) ? lockPasswordTestService",
     'lockPasswordTestService !== "" ? lockPasswordTestService', "names: FLOW_LOCK_TEST_PAM_SERVICE"),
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
