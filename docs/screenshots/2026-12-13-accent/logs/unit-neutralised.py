import subprocess, sys
from pathlib import Path
R = Path.cwd()
def sub(path, old, new):
    p = R / path; s = p.read_text(); assert s.count(old) >= 1, (path, old[:50]); p.write_text(s.replace(old, new, 1))
CASES = [
 ("shell drops the accent binding", lambda: sub("session/shell.qml", "; accentName: accentPreferences.accent }", " }"), "tests.test_floe_theme"),
 ("FloeTheme's accent role is a constant", lambda: sub("session/FloeTheme.qml", "readonly property color accent: light ? swatch.light : swatch.dark", 'readonly property color accent: light ? "#28584C" : "#BDDAD1"'), "tests.test_floe_theme"),
 ("generator binds focus to a constant", lambda: sub("design/scripts/generate_theme.py", "if key in ACCENT_ROLES else", "if key in ACCENT_ROLES and key != 'focus' else"), "tests.test_floe_theme"),
 ("a hex accent in the shell", lambda: sub("session/shell.qml", "color: floeTheme.accent; border.width: 1.5; border.color: floeTheme.canvas", 'color: "#B3D8FE"; border.width: 1.5; border.color: floeTheme.canvas'), "tests.test_floe_theme"),
 ("Qt.rgba accent in the shell", lambda: sub("session/shell.qml", "color: floeTheme.accent; border.width: 1.5; border.color: floeTheme.canvas", "color: Qt.rgba(0.7, 0.85, 1, 1); border.width: 1.5; border.color: floeTheme.canvas"), "tests.test_floe_theme"),
 ("a named colour in a ternary", lambda: sub("session/shell.qml", "border.color: spaceCard.selected ? floeTheme.borderStrong :", 'border.color: spaceCard.selected ? "steelblue" :'), "tests.test_floe_theme"),
 ("a swatch read past the roles", lambda: sub("session/shell.qml", "color: floeTheme.accent; border.width: 1.5; border.color: floeTheme.canvas", 'color: floeTheme.accentSwatches["fjord"].dark; border.width: 1.5; border.color: floeTheme.canvas'), "tests.test_floe_theme"),
 ("a hex accent in the lock", lambda: sub("session/lock.qml", 'border.color: modelData === "OK" ? theme.focus : theme.border', 'border.color: modelData === "OK" ? "#B3D8FE" : theme.border'), "tests.test_floe_theme"),
 ("a swatch below Sea glass's contrast", lambda: (sub("design/tokens/floe.tokens.json", '"$value": "#24527F"', '"$value": "#6A9FD8"'), subprocess.run([sys.executable, "design/scripts/generate_theme.py"], capture_output=True)), "tests.test_floe_theme"),
 ("the Niri link ignores the accent", lambda: sub("session/flow-niri-appearance.sh", "    colours=niri-$mode-$accent.kdl", "    colours=niri-$mode.kdl"), "tests.test_compositor_appearance"),
 ("apps are not told the accent", lambda: sub("session/flow-niri-appearance.sh", '[ -z "$gnome" ] || tell', '[ -z "$gnome" ] || true'), "tests.test_compositor_appearance"),
 ("the lock is not given the accent", lambda: sub("session/flow_lock.py", "FLOW_LOCK_ACCENT=self.accent,", ""), "tests.test_flow_lock"),
 ("swaylock ignores the accent", lambda: sub("session/flow_lock.py", "    if chosen:\n", "    if False:\n"), "tests.test_flow_lock"),
]
for name, apply, module in CASES:
    apply()
    out = subprocess.run([sys.executable, "-m", "unittest", module], capture_output=True, text=True)
    failed = [l for l in out.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
    print(f"{'CAUGHT' if out.returncode else 'MISSED'}  {name}: {len(failed)} failing, e.g. {failed[0] if failed else '-'}")
    subprocess.run(["git", "checkout", "--", "session", "design", "tests"], check=True)
print("clean:", subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout or "yes")
