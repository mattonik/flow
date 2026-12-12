"""Unit-test neutralisations: copy the checkout's session, modules and tests to a scratch folder, change one line
(symbols kept), run the unit tests there. The rfkill-wait cases change behaviour that a test runs; the shell cases change
lines the tests read as text, so they show the check is tied to that line, not that the behaviour is tested.

python3 neutralise_unit.py REPO SCRATCH"""
import pathlib, shutil, subprocess, sys
REPO = pathlib.Path(sys.argv[1]); SCRATCH = pathlib.Path(sys.argv[2])
CASES = {
    "watchdog-cancels": ("session/shell.qml",
        "            if (pending.device && pending.device.pairing) pending.device.cancelPair()\n",
        "            if (false && pending.device && pending.device.pairing) pending.device.cancelPair()\n"),
    "list-held-while-used": ("session/shell.qml",
        "        if (btTarget || btRowFocused) return\n",
        "        if (false && (btTarget || btRowFocused)) return\n"),
    "stale-row-dropped": ("session/shell.qml",
        '        if (btTarget && !live.includes(btTarget)) { btTarget = null; btAsk = "" }\n',
        '        if (false && btTarget && !live.includes(btTarget)) { btTarget = null; btAsk = "" }\n'),
    "scan-ends-after-a-minute": ("session/shell.qml",
        "Timer { id: btScanTimer; interval: 60000; onTriggered: root.btScanStop() }",
        "Timer { id: btScanTimer; interval: 60000; onTriggered: {} }"),
    "rfkill-wait-skipped": ("modules/flow.nix",
        "    for _ in $(seq 30); do\n",
        "    for _ in $(seq 0); do\n"),
    "rfkill-wait-no-retry": ("modules/flow.nix",
        "BluetoothHasAirplaneMode >/dev/null 2>&1 && break",
        "BluetoothHasAirplaneMode >/dev/null 2>&1 || true; break"),
    "forget-while-busy": ("session/shell.qml",
        "readonly property bool busy: !!device && !!root.btPending && root.btPending.device === device",
        "readonly property bool busy: false && !!device && !!root.btPending && root.btPending.device === device"),
    "rfkill-service": ("modules/flow.nix",
        "    Name=org.gnome.SettingsDaemon.Rfkill\n",
        "    Name=org.gnome.SettingsDaemon.Rfkill.Unused\n"),
}
for name, (path, old, new) in CASES.items():
    dest = SCRATCH / name
    shutil.rmtree(dest, ignore_errors=True)
    for d in ("session", "modules", "tests"):
        shutil.copytree(REPO / d, dest / d, ignore=shutil.ignore_patterns("__pycache__"))
    text = (dest / path).read_text()
    assert text.count(old) == 1, (name, text.count(old))
    (dest / path).write_text(text.replace(old, new))
    r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_system_panels"], cwd=dest, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    failed = [l for l in r.stdout.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
    print(f"{name}: {path}: {old.strip()!r} -> {new.strip()!r}\n    {r.stdout.strip().splitlines()[-1]}: {failed}")
