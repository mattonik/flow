import subprocess, sys
from pathlib import Path
R = Path.cwd()
def sub(path, old, new):
    p = R / path; s = p.read_text(); assert old in s, (path, old[:50]); p.write_text(s.replace(old, new, 1))
A = "color: floeTheme.accent; border.width: 1.5; border.color: floeTheme.canvas"
CASES = [
 ("property color with a name", lambda: sub("session/shell.qml", "    property real busyLast: 0", '    property real busyLast: 0\n    readonly property color ringTint: "teal"'), "tests.test_floe_theme"),
 ("a capitalised name", lambda: sub("session/shell.qml", A, 'color: "Teal"; border.width: 1.5; border.color: floeTheme.canvas'), "tests.test_floe_theme"),
 ("a name on the next line", lambda: sub("session/shell.qml", "border.color: spaceCard.selected ? floeTheme.borderStrong :", 'border.color: spaceCard.selected\n                            ? "teal" :'), "tests.test_floe_theme"),
 ("textSecondary as a focus ring", lambda: sub("session/shell.qml", "border.color: searchField.activeFocus ? 2 : 0; border.color: floeTheme.focus" if False else "border.width: searchField.activeFocus ? 2 : 0; border.color: floeTheme.focus", "border.width: searchField.activeFocus ? 2 : 0; border.color: floeTheme.textSecondary"), "tests.test_floe_theme"),
 ("a hex after file://", lambda: sub("session/shell.qml", '"/floe-appearance.ini"', '"/floe-appearance.ini"; property color z: "#B3D8FE"'), "tests.test_floe_theme"),
 ("the script's id filter removed", lambda: sub("session/flow-niri-appearance.sh", "    *[!a-z-]* | '') accent=$default ;;", "    '') accent=$default ;;"), "tests.test_compositor_appearance"),
 ("no-runtime swaylock ignores the accent", lambda: sub("session/flow_lock.py", "        config = swaylock_config(programs[\"themes\"], light, accent(env))", "        config = swaylock_config(programs[\"themes\"], light, \"\")"), "tests.test_flow_lock"),
 ("Cloudberry light at warning", lambda: (sub("design/tokens/floe.tokens.json", '"$value": "#784204"', '"$value": "#805015"'), subprocess.run([sys.executable, "design/scripts/generate_theme.py"], capture_output=True)), "tests.test_floe_theme"),
]
for name, apply, module in CASES:
    apply()
    out = subprocess.run([sys.executable, "-m", "unittest", module], capture_output=True, text=True)
    failed = [l for l in out.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
    print(f"{'CAUGHT' if out.returncode else 'MISSED'}  {name}: {failed[0] if failed else '-'}")
    subprocess.run(["git", "checkout", "--", "session", "design", "tests"], check=True)
print("clean:", subprocess.run(["git", "status", "--porcelain", "session", "design"], capture_output=True, text=True).stdout or "yes")
