import sys, subprocess, io, tarfile
from pathlib import Path
out = Path(sys.argv[1]); sha = sys.argv[2]
W = "/home/floe/work-groupcolumns-20261214"
marker = ("                                                readonly property bool readingGroup: true\n                                                spacing: 2",
          "                                                spacing: 2")
shot_old = ("            frame = walk(\"switcher\")\n            for _ in range(80):",
            "            keep[0] = True\n            frame = walk(\"switcher\")\n            keep[0] = False\n            for _ in range(80):")
shot_fn = ("            subprocess.run([\"grim\", \"-o\", output[\"name\"], str(path)], check=True, timeout=20)\n",
           "            subprocess.run([\"grim\", \"-o\", output[\"name\"], str(path)], check=True, timeout=20)\n"
           f"            if keep[0]:\n                shutil.copy(path, f\"{W}/shots/{{path.name}}\")\n")
shot_def = ("        def screenshot():\n", "        keep = [False]\n\n        def screenshot():\n")
for name in ("branch", "nocolumns"):
    tar = subprocess.run(["git", "archive", sha, "session", "tests", "flake.nix"], capture_output=True, check=True).stdout
    d = out / name; d.mkdir(parents=True)
    tarfile.open(fileobj=io.BytesIO(tar)).extractall(d)
    if name == "nocolumns":
        p = d / "session/shell.qml"; s = p.read_text(); assert s.count(marker[0]) == 1; p.write_text(s.replace(marker[0], marker[1]))
    if name == "branch":
        p = d / "tests/niri_focus_walk_smoke.py"; t = p.read_text()
        for old, new in (shot_old, shot_fn, shot_def):
            assert t.count(old) == 1, old; t = t.replace(old, new)
        p.write_text(t)
print("ok")
