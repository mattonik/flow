"""Makes round 4's guest copies: `git archive` of a commit, each with one change (see ../README.md).

    python3 copies.py OUT SHA

Run from the repository. Every copy's change must apply exactly once, or nothing is written for it.
"""
import io
import subprocess
import sys
import tarfile
from pathlib import Path

out, sha = Path(sys.argv[1]), sys.argv[2]

COLUMN = ("                                                readonly property bool readingGroup: grouped\n",
          "")
STACK = (COLUMN[0], "                                                readonly property bool readingGroup: true\n")
WIDTH = ("members.length > 1 ? spaceCard.modelData.members.length * 152 - 12 : 200",
         "members.length > 1 ? spaceCard.modelData.members.length * 144 - 4 : 200")
GAP = ("visible: modelData.members.length > 1; spacing: 12", "visible: modelData.members.length > 1; spacing: 4")
NO_CHECKS = [("            check_columns(controls(\"switcher\"), apps=0)  # a stacked card, its apps read along its row\n", ""),
             ("            check_columns(controls(\"switcher\"))\n", "")]
FLAT = ("[tuple(g) for g in groups]\n", "[tuple(g) for g in groups[:1]]\n")
# Diagnostic, not a change to what is tested: each "checked the names" step also prints the controls it checked.
IN_VIEW = ("            steps.append(f\"{where}: checked the names and states of {checked} controls in view\")\n",
           "            steps.append(f\"{where}: checked the names and states of {checked} controls in view\")\n"
           "            print(\"IN VIEW\", where, json.dumps([(c['surface'], c['text'], c['rect']) for s in\n"
           "                  sorted({c['surface'] for c in controls()}) for c in matched(s)[1] if c['node'] is not None]),\n"
           "                  file=sys.stderr, flush=True)\n")

SHELL, SMOKE = "session/shell.qml", "tests/niri_focus_walk_smoke.py"
COPIES = {
    "branch": {SMOKE: [IN_VIEW]},
    "nocolumns": {SHELL: [COLUMN]},
    "nocheck": {SHELL: [COLUMN], SMOKE: NO_CHECKS},
    "flat": {SMOKE: [FLAT]},
    "stack": {SHELL: [STACK]},
    "width": {SHELL: [WIDTH]},
    "spacing4": {SHELL: [GAP, WIDTH], SMOKE: [IN_VIEW]},
}

tar = subprocess.run(["git", "archive", sha, "session", "tests", "flake.nix"], capture_output=True, check=True).stdout
for name, changes in COPIES.items():
    files = {}
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        for path, edits in changes.items():
            text = t.extractfile(path).read().decode()
            for old, new in edits:
                assert text.count(old) == 1, (name, path, old)
                text = text.replace(old, new)
            files[path] = text
    d = out / name
    d.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(d, filter="data")
    for path, text in files.items():
        (d / path).write_text(text)
print("made", ", ".join(COPIES), "from", sha)
