#!/usr/bin/env python3
"""The sweep of temporary files a stopped writer left, by the installed build's own writers.

Run inside a Niri session (``NIRI_SOCKET`` set) with ``flow-recovery`` on PATH. It tests the installed
``flow-recovery``, or, given a ``flow-session-python`` tree as its argument (a switched-off copy, say), a copy of that
wrapper running that tree. It opens, moves and closes no window, and writes only in an isolated ``XDG_STATE_HOME``
under the system temporary folder; the real state folder (by ``XDG_STATE_HOME`` as Flow reads it) is checked to be
as it was. ``tests/test_state_writers.py`` covers the same rules in-process; this shows the installed build's own
entry points (``flow-recovery save``, the Nix-built ``state_files``) apply them.

Planted in the isolated state folder, five minutes over the hour old: a ``.flow-write-`` file (the current writers'
leftover), tempfile's own name ``tmpab12_cd3`` (every state writer's before 58ba118), and a set-aside file's
``<record>.<pid>.tmp`` (the reopen record's writer from ec61bc3 to before acf2e87). Beside them, kept: the same three
kinds five minutes under the hour old, names that only look like them (``tmpk3_x9qz0a``, ``tmpABCDEFGH``,
``x.json.reopened.12.tmp``, ``notes``) and a folder by tempfile's name, all over the hour old. In a folder that is
not the state folder, over the hour old: ``tmpabcdefgh`` and a ``.flow-write-`` file.

Checked: ``flow-recovery save`` saves into the isolated folder; the three old leftovers are gone, nothing else planted
is, and the save left no temporary file of its own; its stderr names each removed file, as the journal would; a write
through the installed ``state_files`` into the other folder removes the ``.flow-write-`` file there and keeps
``tmpabcdefgh`` (tempfile's names are swept only in the state folder); with ``XDG_STATE_HOME`` a link to the isolated
folder, a write by the folder's own path sweeps a tempfile name there (links resolved); the real state folder is as it
was.

Prints one JSON line per check and a final ``{"result": ...}``; exits 1 if any check failed or was not run.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

from isolated_state import IsolatedState

WRAPPER = shutil.which("flow-recovery")
HOUR = 3600  # s: how old a leftover must be to go (state_files.STALE), as documented
OLD, YOUNG = HOUR + 300, HOUR - 300
ASIDE = "session-before-automatic-recovery-20261127T101500Z-00.json"
SWEPT = [".flow-write-left", "tmpab12_cd3", ASIDE + ".reopened.4123.tmp"]
FRESH = [".flow-write-fresh", "tmpfresh0_1", ASIDE + ".reopened.4124.tmp"]
LOOK_ALIKE = ["tmpk3_x9qz0a", "tmpABCDEFGH", "x.json.reopened.12.tmp", "notes", ASIDE, ASIDE + ".reopened"]
FOLDER = "tmpafolder1"  # tempfile.mkdtemp's name
TEMPORARY = re.compile(r"\.flow-write-.*|tmp[a-z0-9_]{8}|.+\.reopened\.[0-9]+\.tmp")
results = []


def check(name, value, ok):
    results.append(ok)
    print(json.dumps({"check": name, "value": value, "ok": ok}), flush=True)


def installed():
    """The interpreter and Python tree the installed flow-recovery runs restore with."""
    wrapper = Path(WRAPPER).read_text()
    return (re.search(r"^exec (\S+) ", wrapper, re.M).group(1),
            re.search(r'^export PYTHONPATH="([^"]+)"', wrapper, re.M).group(1))


def real_state():
    """Each file in the real state folder, by its SHA-256."""
    folder = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
    if not folder.is_dir():
        return {}
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file()}


def plant(folder, names, age):
    for name in names:
        (folder / name).write_text("started\n" if "reopened" in name else "{}")
        when = time.time() - age
        os.utime(folder / name, (when, when))


def removed_lines(stderr):
    return sorted(re.findall(r"^flow: removed (\S+), a temporary file left by a writer that was stopped$", stderr,
                             re.M))


WRITE = r"""
import sys, state_files
from pathlib import Path
state_files.replace_durably(Path(sys.argv[1]), b"{}\n")
"""


def write(py, tree, env, path):
    """A write through the installed state_files; its stderr's removals, and the error if it failed."""
    done = subprocess.run([py, "-S", "-P", "-c", WRITE, str(path)], env=dict(env, PYTHONPATH=tree), text=True,
                          capture_output=True, timeout=60)
    return {"said": removed_lines(done.stderr), "code": done.returncode,
            **({"stderr": done.stderr[-400:]} if done.returncode else {})}


def main():
    for number in (signal.SIGTERM, signal.SIGHUP):  # so the isolated folder is removed
        signal.signal(number, lambda *_: sys.exit(1))
    if not WRAPPER:
        sys.exit("flow-recovery is not on PATH")
    py, tree = installed()
    before = real_state()
    with IsolatedState("flow-sweep-") as tmp:
        tmp = Path(tmp)
        wrapper = Path(WRAPPER)
        if len(sys.argv) > 1:  # the same wrapper, running the tree given
            wrapper = tmp / "flow-recovery"
            wrapper.write_text(Path(WRAPPER).read_text().replace(f'PYTHONPATH="{tree}"',
                                                                  f'PYTHONPATH="{sys.argv[1]}"', 1))
            wrapper.chmod(0o755)
            tree = sys.argv[1]
        print(json.dumps({"python": py, "tree": tree, "wrapper": str(wrapper)}), flush=True)
        state, elsewhere = tmp / "flow", tmp / "elsewhere"
        state.mkdir(mode=0o700)
        elsewhere.mkdir()
        plant(state, SWEPT, OLD)
        plant(state, FRESH, YOUNG)
        plant(state, LOOK_ALIKE, OLD)
        (state / FOLDER).mkdir()
        os.utime(state / FOLDER, (time.time() - OLD,) * 2)
        plant(elsewhere, ["tmpabcdefgh", ".flow-write-x"], OLD)
        env = dict(os.environ, XDG_STATE_HOME=str(tmp))

        saved = subprocess.run([str(wrapper), "save"], env=env, text=True, capture_output=True, timeout=90)
        try:
            answer = json.loads(saved.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            answer = {"stdout": saved.stdout[-300:], "code": saved.returncode}
        check("flow-recovery save into the isolated state folder", answer.get("message") or answer,
              saved.returncode == 0 and (state / "session.json").is_file())
        left = {p.name for p in state.iterdir()}
        planted = set(SWEPT + FRESH + LOOK_ALIKE + [FOLDER])
        written = sorted(left - planted)
        check("the three old leftovers gone, nothing else planted, no temporary file of the save's",
              {"gone": sorted(planted - left), "saved": written},
              planted - left == set(SWEPT) and not any(TEMPORARY.fullmatch(name) for name in written))
        check("each removal said on stderr", removed_lines(saved.stderr),
              removed_lines(saved.stderr) == sorted(str(state / name) for name in SWEPT))

        other = write(py, tree, env, elsewhere / "x.json")
        left = sorted(p.name for p in elsewhere.iterdir())
        check("another folder: its .flow-write- file swept, tempfile's name kept", {"left": left, **other},
              other["code"] == 0 and left == ["tmpabcdefgh", "x.json"]
              and other["said"] == [str(elsewhere / ".flow-write-x")])

        link = tmp / "via-link"
        link.symlink_to(tmp)
        plant(state, ["tmpbylink01"], OLD)
        linked = write(py, tree, dict(env, XDG_STATE_HOME=str(link)), state / "x.json")
        check("XDG_STATE_HOME a link: a write by the folder's own path sweeps a tempfile name",
              {"left": (state / "tmpbylink01").exists(), **linked},
              linked["code"] == 0 and linked["said"] == [str(state / "tmpbylink01")])
    check("the real state folder as it was", sorted(before), real_state() == before)
    ok = all(results) and len(results) == 6
    print(json.dumps({"result": "pass" if ok else "fail", "checks": len(results)}))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
