import sys, subprocess, io, tarfile
from pathlib import Path
out = Path(sys.argv[1]); sha = sys.argv[2]
W = "/home/floe/work-switcherkeys-20261214/r3"
mutants = {
 "branch": [],
 "no-scopekeys": [("            Keys.onPressed: event => {\n                if (![Qt.Key_Left", "            Keys.onPressed: event => { return\n                if (![Qt.Key_Left")],
 "no-cardarrows": [("                                    if ((event.modifiers & ~Qt.KeypadModifier) !== Qt.NoModifier) return\n                                    if (event.key === Qt.Key_Left) {",
                    "                                    return\n                                    if (event.key === Qt.Key_Left) {")],
 "no-renamekeys": [("                                            if ([Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End].includes(event.key))\n                                                event.accepted = true",
                    "                                            if (false)\n                                                event.accepted = true")],
 "no-downfromcard": [("if (app === -1 && apps) focusApp(0", "if (app < 0 && apps) focusApp(0")],
 "no-walkkey": [("for (let at = item; at && at !== switcherScope; at = at.parent)", "for (let at = item; at === item; at = null)")],
 "no-restore": [("                            onItemAdded: Qt.callLater(switcherScope.restoreFocus)\n                            Rectangle {", "                            Rectangle {")],
 "no-panel": [("onShownChanged: if (shown) root.takeKeys(panelKeys)", "onShownChanged: if (shown) {}")],
 "no-overview": [("            root.takeKeys(overviewKeys)", "            overviewFocus.forceActiveFocus()")],
 "no-desk": [("            root.takeKeys(deskKeys)\n", "            \n")],
 "no-island": [("if (visible && modal) root.takeKeys(islandKeys)", "if (visible && modal) {}")],
 "no-desksettings": [("                                                    if (keyboard) root.reveal(toolButton)", "                                                    if (keyboard) {}")],
}
shot_hack = ("            check_rings(\"switcher\", index, listed, screenshot())\n            return got",
 "            check_rings(\"switcher\", index, listed, screenshot())\n"
 f"            n = len(list(Path('{W}/shots').iterdir()))\n"
 f"            shutil.copy(last_shot[0], f\"{W}/shots/{{n:02}}-{{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40]}}.png\")\n            return got")
tar = subprocess.run(["git", "archive", sha, "session", "tests", "flake.nix"], capture_output=True, check=True).stdout
for name, subs in mutants.items():
    d = out / name; d.mkdir(parents=True)
    tarfile.open(fileobj=io.BytesIO(tar)).extractall(d)
    shell = d / "session/shell.qml"; s = shell.read_text()
    for old, new in subs:
        assert s.count(old) == 1, (name, old[:60], s.count(old)); s = s.replace(old, new)
    shell.write_text(s)
    if name == "branch":
        smoke = d / "tests/niri_focus_walk_smoke.py"; t = smoke.read_text()
        assert t.count(shot_hack[0]) == 1 and "import shutil" in t or "shutil" in t
        t = t.replace(shot_hack[0], shot_hack[1]); smoke.write_text(t)
print("ok", len(mutants))
