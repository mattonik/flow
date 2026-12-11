"""Neutralised smoke runs for the Bluetooth page, on the guest: each case copies the synced checkout, disables one
behaviour with its symbols kept, clears __pycache__, runs runsmoke.sh, and logs the failure the smoke reports.

python3 neutralise.py CASE... (or "all")"""
import pathlib, shutil, subprocess, sys, datetime

WORK = pathlib.Path.home() / "work-bt-20261211"
TREE = WORK / "flow"
SHELL = "session/shell.qml"

CASES = {
    "pairable-for-pair": (SHELL,
        "            if (!btAdapter.pairable) {\n",
        "            if (false && !btAdapter.pairable) {\n"),
    "pairable-restore": (SHELL,
        "        adapter.pairable = false\n",
        "        adapter.pairable = adapter.pairable\n"),
    "trusted": (SHELL,
        "        device.trusted = true\n",
        "        device.trusted = device.trusted\n"),
    "profiles-connect": (SHELL,
        "        btProfiles.running = true\n",
        "        btProfiles.running = false\n"),
    "pairable-timeout": (SHELL,
        "                btAdapter.pairableTimeout = btPairableSeconds\n",
        "                btAdapter.pairableTimeout = btAdapter.pairableTimeout\n"),
    "cancel-pair": (SHELL,
        "        if (device.pairing) device.cancelPair()\n",
        "        if (false && device.pairing) device.cancelPair()\n"),
    "audio-name": (SHELL,
        'return bluetooth ? (node.description || node.nickname || node.name) : ""',
        'return false && bluetooth ? (node.description || node.nickname || node.name) : ""'),
    "settings-launch": (SHELL,
        '        launchApp(["flow-bluetooth-settings"], "gnome\\\\x2dbluetooth\\\\x2dpanel")',
        '        if (false) launchApp(["flow-bluetooth-settings"], "gnome\\\\x2dbluetooth\\\\x2dpanel")'),
    "forget-asks": (SHELL,
        '                        root.btAsk = "forget"\n',
        '                        root.btAsk = "forget"; { const d = deviceActions.device; root.btClose(); d.forget() }\n'),
    "keyboard-refocus": (SHELL,
        "function refocus(from) { if (from.activeFocus && from.focusReason !== Qt.MouseFocusReason) deviceRowButton.forceActiveFocus() }",
        "function refocus(from) { if (false && from.activeFocus && from.focusReason !== Qt.MouseFocusReason) deviceRowButton.forceActiveFocus() }"),
    "failed-message": (SHELL,
        "        if (!btShown) return   // nobody would see it\n",
        "        if (true || !btShown) return   // nobody would see it\n"),
    "scan-stops-for-pair": (SHELL,
        "        btScanStop()   // a scan slows paging and pairing down\n",
        "        if (false) btScanStop()   // a scan slows paging and pairing down\n"),
}


def run(name):
    path, old, new = CASES[name]
    dest = WORK / "neut" / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(TREE, dest, symlinks=True)
    target = dest / path
    text = target.read_text()
    if text.count(old) != 1:
        raise SystemExit(f"{name}: the text to neutralise occurs {text.count(old)} times")
    target.write_text(text.replace(old, new))
    for cache in dest.rglob("__pycache__"):
        shutil.rmtree(cache)
    out = WORK / "neut-runs" / name
    started = datetime.datetime.now(datetime.UTC).strftime("%H:%M:%SZ")
    result = subprocess.run(["timeout", "800", "bash", str(WORK / "runsmoke.sh"), str(dest), str(out)],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = (out / "smoke.log").read_text() if (out / "smoke.log").exists() else result.stdout
    failure = next((l for l in log.splitlines() if l.startswith("Bluetooth test failed")),
                   "PASSED" if '"result": "pass"' in log else f"NO RESULT (runsmoke exit {result.returncode})")
    passed = sum(1 for l in log.splitlines() if l.strip().startswith("passed:"))
    line = f"{started} {name}: {path}: {old.strip()!r} -> {new.strip()!r}\n    {failure} (after {passed} passed steps)\n"
    with open(WORK / "neutralised.log", "a") as f:
        f.write(line)
    print(line, end="", flush=True)


names = list(CASES) if sys.argv[1:] == ["all"] else sys.argv[1:]
for name in names:
    run(name)
