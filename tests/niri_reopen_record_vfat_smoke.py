#!/usr/bin/env python3
"""The set-aside reopen record in a state folder without hard links, on real vfat and exfat loop mounts.

Run inside a Niri session (``NIRI_SOCKET``, ``WAYLAND_DISPLAY`` and ``DBUS_SESSION_BUS_ADDRESS`` set) with
``flow-recovery``, ``foot``, ``mkfs.vfat`` and passwordless ``sudo`` (to mount) available. The focused workspace
must hold a window and the focused display's last workspace must be empty: a reopen then uses that last one.
``mkfs.exfat`` on PATH, or named by ``FLOW_MKFS_EXFAT``, adds the exfat mount; without it the result line names
it skipped. It tests the installed ``flow-recovery``, or, given a ``flow-session-python`` tree as its argument
(a switched-off copy, say), a copy of that wrapper running that tree.

Each mount is a fresh state folder; other windows are left alone, and the user is put back on their workspace.
The installed shell, if running, sees the terminal this opens and may save it into the real ``session.json``
until its next save: the real state folder is checked to be as it was once the terminal is gone.

Checked, on each mount, with ``restore.write_record`` called directly: that link(2) refuses (the folder has no
hard links); the first record written whole; a second first record refused (link(2) answers EEXIST for a name
that exists, before any fallback) and the record kept; the fallback's own create (``state_files.create_whole``,
``O_EXCL``) refused there too, as for two first writes at once; a later record replacing it; no temporary file
left. On the vfat mount, a set-aside session of one terminal, saved there, is reopened with ``flow-recovery
restore <file>``: complete, on the display's empty workspace, with a ``complete`` record and no temporary file;
a second reopen is then refused as recorded. That record is written by rename: the reopen shows the fallback
wired in for the ``started`` record, the direct calls what it writes.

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
import tempfile
import time

from isolated_state import started_with

APP = "flow-vf-one"
WRAPPER = shutil.which("flow-recovery")
results = []


def check(name, value, ok):
    results.append(ok)
    print(json.dumps({"check": name, "value": value, "ok": ok}), flush=True)


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw).stdout


def niri(*args):
    return json.loads(run("niri", "msg", "-j", *args))


def wait_for(probe, what, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if (value := probe()):
            return value
        time.sleep(0.2)
    raise RuntimeError(f"Timed out waiting for {what}")


def installed():
    """The interpreter and Python tree the installed flow-recovery runs restore with."""
    wrapper = Path(WRAPPER).read_text()
    return (re.search(r"^exec (\S+) ", wrapper, re.M).group(1),
            re.search(r'^export PYTHONPATH="([^"]+)"', wrapper, re.M).group(1))


def real_state():
    """Each file in the real state folder, by its SHA-256."""
    folder = Path.home() / ".local/state/flow"
    if not folder.is_dir():
        return {}
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file()}


def windows_of(app):
    return [w for w in niri("windows") if w.get("app_id") == app]


def focused():
    return next(w for w in niri("workspaces") if w["is_focused"])


def last_workspace(output):
    """The display's last workspace, which must be empty."""
    last = max((w for w in niri("workspaces") if w["output"] == output), key=lambda w: w["idx"])
    if any(w["workspace_id"] == last["id"] for w in niri("windows")):
        raise RuntimeError("The focused display has no empty workspace")
    return last


def close_all(app):
    for w in windows_of(app):
        run("niri", "msg", "action", "close-window", "--id", str(w["id"]))
    wait_for(lambda: not windows_of(app) or None, f"{app} windows to close")


DIRECT = r"""
import errno, json, os, sys, restore, state_files
from pathlib import Path
d, out = Path(sys.argv[1]), {}
(d / "a").write_text("a")
try:
    os.link(d / "a", d / "b")
    out["link"] = "linked"
except OSError as e:
    out["link"] = errno.errorcode[e.errno]
(d / "a").unlink()
r = d / ("x.json" + restore.REOPENED)
text = lambda: r.read_text() if r.exists() else None
out["first"] = [restore.write_record(r, "started", "a reopen started", first=True), text()]
try:
    restore.write_record(r, "started", "again", first=True)
    out["second"] = "written"
except FileExistsError:
    out["second"] = "FileExistsError"
out["after_second"] = text()
try:
    state_files.create_whole(r, b"again")
    out["create"] = "written"
except FileExistsError:
    out["create"] = "FileExistsError"
out["after_create"] = text()
out["replace"] = [restore.write_record(r, "complete", "reopened 1 of 1 windows"), text()]
out["left"] = sorted(p.name for p in d.iterdir())
print(json.dumps(out))
"""
STARTED = "started\na reopen started\n"


def direct(fs, mnt, py, tree):
    done = subprocess.run([py, "-S", "-P", "-c", DIRECT, str(mnt)], env=dict(os.environ, PYTHONPATH=tree),
                          text=True, capture_output=True, timeout=60)
    out = json.loads(done.stdout or "{}") or {"stderr": done.stderr[-400:]}
    check(f"{fs}: write_record straight on the mount", out,
          out.get("link") in ("EPERM", "ENOTSUP", "EOPNOTSUPP", "EMLINK") and out.get("first") == [True, STARTED]
          and out.get("second") == "FileExistsError" and out.get("after_second") == STARTED
          and out.get("create") == "FileExistsError" and out.get("after_create") == STARTED
          and out.get("replace") == [True, "complete\nreopened 1 of 1 windows\n"]
          and out.get("left") == ["x.json.reopened"])


def reopen(mnt, work, wrapper):
    data = work / "data"
    (data / "applications").mkdir(parents=True)
    (data / "applications" / f"{APP}.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=vfat one\nExec=foot --app-id {APP}\n")
    env = dict(os.environ, XDG_STATE_HOME=str(mnt), XDG_DATA_HOME=str(data))
    state = f"XDG_STATE_HOME={mnt}"

    def recovery(*args):
        done = subprocess.run([str(wrapper), *args], env=env, text=True, capture_output=True, timeout=90)
        try:
            return json.loads(done.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"stdout": done.stdout, "stderr": done.stderr[-400:], "code": done.returncode}

    start, term = focused(), None
    try:
        run("niri", "msg", "action", "focus-workspace", str(last_workspace(start["output"])["idx"]))
        term = subprocess.Popen(["foot", "--app-id", APP], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        wait_for(lambda: windows_of(APP), "the terminal")
        saved = recovery("save")
        session = mnt / "flow" / "session.json"
        snapshot = json.loads(session.read_text())
        snapshot["windows"] = [w for w in snapshot["windows"] if w.get("app_id") == APP]
        snapshot["groups"] = []
        aside = mnt / "flow" / "session-before-automatic-recovery-20261201T000000Z-00.json"
        aside.write_text(json.dumps(snapshot))
        session.unlink()
        check("saved one terminal, set aside on vfat", [saved.get("message"), len(snapshot["windows"])],
              len(snapshot["windows"]) == 1)
        term.terminate()
        term.wait(timeout=10)
        term = None
        wait_for(lambda: not windows_of(APP) or None, "the saved terminal to close")
        run("niri", "msg", "action", "focus-workspace", str(start["idx"]))
        empty = last_workspace(start["output"])  # Niri's empty one now: the one the reopen must use
        record = aside.with_name(aside.name + ".reopened")

        first = recovery("restore", str(aside))
        try:
            opened = [w["workspace_id"] for w in wait_for(lambda: windows_of(APP), "the reopened terminal", 20)]
        except RuntimeError:
            opened = []
        check("reopen on vfat: complete, one launched",
              {k: first.get(k) for k in ("message", "complete", "launched", "error")},
              first.get("complete") is True and first.get("launched") == 1)
        check("reopened on the empty workspace", [opened, empty["id"]], opened == [empty["id"]])
        check("its record", record.read_text() if record.exists() else None,
              record.exists() and record.read_text().startswith("complete\n"))
        left = sorted(p.name for p in (mnt / "flow").iterdir()
                      if p.name.startswith(".flow-write-") or p.name.endswith(".tmp"))
        check("no temporary file left", left, left == [])
        close_all(APP)
        second = recovery("restore", str(aside))
        time.sleep(3)  # a launch it should not have made would show by now
        check("a second reopen is refused as recorded", {k: second.get(k) for k in ("error", "recorded", "launched")},
              second.get("recorded") is True and not windows_of(APP))
        try:
            gone = wait_for(lambda: not started_with(state) or None, "the reopened app to exit", 10)
        except RuntimeError:
            gone = False
        check("nothing started with the mounted state outlives it", started_with(state), gone is True)
    finally:
        if focused()["id"] != start["id"]:
            run("niri", "msg", "action", "focus-workspace", str(start["idx"]))
        if term is not None:
            term.terminate()
            try:
                term.wait(timeout=5)
            except subprocess.TimeoutExpired:
                term.kill()
        try:
            close_all(APP)
        except RuntimeError as exc:
            print(json.dumps({"leftover": str(exc)}), flush=True)
        for pid in started_with(state):
            os.kill(pid, signal.SIGKILL)


def main():
    for number in (signal.SIGTERM, signal.SIGHUP):  # so every cleanup below runs, the mounts' too
        signal.signal(number, lambda *_: sys.exit(1))
    if not WRAPPER:
        sys.exit("flow-recovery is not on PATH")
    start = focused()
    if not any(w["workspace_id"] == start["id"] for w in niri("windows")):
        sys.exit("Focus a workspace with a window: a reopen from an empty one would use that one")
    last_workspace(start["output"])
    py, tree = installed()
    work = Path(tempfile.mkdtemp(prefix="flow-vfat-"))
    wrapper = Path(WRAPPER)
    if len(sys.argv) > 1:  # the same wrapper, running the tree given
        text = wrapper.read_text()
        wrapper = work / "flow-recovery"
        wrapper.write_text(text.replace(f'PYTHONPATH="{tree}"', f'PYTHONPATH="{sys.argv[1]}"', 1))
        wrapper.chmod(0o755)
        tree = sys.argv[1]
    print(json.dumps({"python": py, "tree": tree, "wrapper": str(wrapper)}), flush=True)
    exfat = os.environ.get("FLOW_MKFS_EXFAT") or shutil.which("mkfs.exfat")
    mkfs = {"vfat": ["mkfs.vfat"], **({"exfat": [exfat]} if exfat else {})}
    before, mounted = real_state(), []
    try:
        for fs, command in mkfs.items():
            image, mnt = work / f"{fs}.img", work / f"mnt-{fs}"
            mnt.mkdir()
            run("truncate", "-s", "32M", str(image))
            run(*command, str(image))
            run("sudo", "-n", "mount", "-t", fs, "-o", f"loop,uid={os.getuid()},gid={os.getgid()}", str(image),
                str(mnt))
            mounted.append(mnt)
            direct(fs, mnt, py, tree)
            if fs == "vfat":
                reopen(mnt, work, wrapper)
            run("sudo", "-n", "umount", str(mnt))
            mounted.remove(mnt)
        try:
            same = wait_for(lambda: real_state() == before, "the real state folder as it was", 40)
        except RuntimeError:
            same = False
        check("the real state folder as it was", sorted(before), same)
    finally:
        for mnt in mounted:
            subprocess.run(["sudo", "-n", "umount", str(mnt)])
        if any(os.path.ismount(m) for m in work.glob("mnt-*")):
            print(json.dumps({"leftover": f"still mounted under {work}"}), flush=True)
        else:
            shutil.rmtree(work, ignore_errors=True)
    expected = len(mkfs) + 7 + 1  # each mount's direct check, the reopen's seven, the real state
    skipped = [fs for fs in ("vfat", "exfat") if fs not in mkfs]
    ok = all(results) and len(results) == expected
    print(json.dumps({"result": "pass" if ok else "fail", "checks": len(results), "skipped": skipped}))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
