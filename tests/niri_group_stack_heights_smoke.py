#!/usr/bin/env python3
"""Make apps in a real stacked three-app Group taller and shorter, and check their heights wherever the stack
is made again: after tabs, side by side, an app added and removed, and automatic layout on a portrait output.

    python3 tests/niri_group_stack_heights_smoke.py [--shots DIR] [--light]

Run inside a Niri session from the Flow checkout; the focused output is rotated to portrait for one step and its
transform is restored. Flow state is isolated under a temporary XDG_STATE_HOME; real state files are checksummed
and disposable Foot windows are closed afterward. With ``--shots``, a development shell of this checkout (the
installed one stopped first) shows the switcher on the stacked Group, its controls are checked, and grim saves
``switcher-stack-heights-dark.png`` (``-light`` with ``--light``) in DIR; ``flow-spaces``, ``flow-controller`` and ``flow-recovery`` on the
shell's PATH run this checkout's code.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

CODE = Path(__file__).resolve().parents[1] / "session"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from isolated_state import shell_config  # noqa: E402


def niri(*args):
    return subprocess.check_output(["niri", "msg", *map(str, args)], text=True, timeout=10)


def read(kind):
    return json.loads(niri("-j", kind))


def focus():
    return next(w for w in read("workspaces") if w["is_focused"])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def wait_for(test, label, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(0.2)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def run_tool(env, *args, expect_error=None):
    process = subprocess.run([sys.executable, str(CODE / "spaces.py"), *args], env=env, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    value = json.loads(process.stdout)
    if expect_error:
        if expect_error not in value.get("error", ""):
            raise RuntimeError(f"{args} should fail with {expect_error!r}: {value}")
        return value
    if process.returncode or "error" in value:
        raise RuntimeError(f"{args}: {value.get('error') or process.stderr}")
    return value


def near(values, expected, within=3):
    return len(values) == len(expected) and all(abs(a - b) <= within for a, b in zip(values, expected))


def main(shots=None, light=False):
    workspace = focus()
    output = workspace["output"]
    original = read("outputs")[output]["logical"]["transform"].lower()
    real_state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
    real_files = [real_state / name for name in ("spaces.json", "groups.json", "session.json")]
    real_digests = [digest(path) for path in real_files]
    token = uuid.uuid4().hex[:8]
    apps = {s: f"flow-heights-{token}-{s}" for s in "abcd"}
    processes, steps, result, shell = [], [], None, None

    def windows(names="abc"):
        found = {w["app_id"][-1]: w for w in read("windows") if w.get("app_id") in apps.values()}
        if any(s not in found or found[s]["workspace_id"] != workspace["id"] for s in names):
            raise RuntimeError("A test window is missing or left the workspace")
        return found

    def height():
        return read("outputs")[output]["logical"]["height"]

    def shares(names="abc"):
        """Each app's tile as a whole percentage of the column's usable height (the output's logical height)."""
        found, h = windows(names), height()
        return [round(100 * found[s]["layout"]["tile_size"][1] / h) for s in names]

    def column(names="abc"):
        found = windows(names)
        return len({found[s]["layout"]["pos_in_scrolling_layout"][0] for s in names}) == 1

    def open_app(suffix):
        processes.append(subprocess.Popen(["foot", "--app-id", apps[suffix]], stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        wait_for(lambda: any(w.get("app_id") == apps[suffix] for w in read("windows")), suffix)

    try:
        for suffix in "abc":
            open_app(suffix)
        for index, suffix in enumerate("abc", 1):
            niri("action", "focus-window", "--id", windows()[suffix]["id"])
            niri("action", "move-column-to-index", index)
        with tempfile.TemporaryDirectory(prefix="flow-stack-heights-") as tmp:
            env = dict(os.environ, XDG_STATE_HOME=tmp)

            def spaces(*args, **kw):
                return run_tool(env, *args, **kw)

            def saved():
                return json.loads((Path(tmp) / "flow/groups.json").read_text())["groups"][0]

            def projection():
                return next(s for s in spaces("refresh")["spaces"] if s.get("group_id") == group)

            niri("action", "focus-window", "--id", windows()["a"]["id"])
            spaces("stack")
            spaces("stack")
            spaces("create-group")
            group = saved()["id"]
            wait_for(lambda: column() and near(shares(), [33, 33, 33]), lambda: f"an even stack (got {shares()})")
            ids = {s: str(w["id"]) for s, w in windows().items()}
            steps.append(f"stacked at {shares()} of {height()} px")

            # A step moves the app by 10% of the height from where it was on screen; Foot's whole lines can
            # leave it one line (2% of 800 px) short, and the app it traded with takes the rest.
            start = shares()
            spaces("member-taller", ids["a"])
            wait_for(lambda: near(shares()[::2], [start[0] + 10, start[2]]) and sum(shares()) <= 101,
                     lambda: f"a taller first app ({start} became {shares()})")
            after = shares()
            spaces("member-shorter", ids["c"])
            wait_for(lambda: near(shares()[::2], [after[0], after[2] - 10]) and sum(shares()) <= 101,
                     lambda: f"a shorter last app ({after} became {shares()})")
            ratios = saved().get("stack_ratios") or {}
            if not near([round(100 * ratios.get(apps[s], 0)) for s in "abc"], shares()):
                raise RuntimeError(f"Saved heights differ from the screen: {ratios} vs {shares()}")
            if saved().get("side_ratios") or saved().get("side_ratio"):
                raise RuntimeError("A height step saved widths")
            steps.append(f"taller and shorter steps gave {shares()}, saved as {ratios}")

            space = projection()
            if not near(space.get("shares") or [], shares(), 1) or space.get("tabbed"):
                raise RuntimeError(f"The switcher projection does not show the heights: {space}")
            if space["can_shorter"][2] or not space["can_taller"][0]:
                raise RuntimeError(f"The switcher's steps are wrong at {space['shares']}: {space}")
            spaces("member-shorter", ids["c"], expect_error="already as short")
            steps.append(f"the switcher showed {space['shares']}; a step below the minimum was not offered and was refused")

            if shots:
                shell = Shell(tmp, env, Path(shots), light)
                steps.append(shell.shoot(ids, space))
                shell.stop()
                shell = None

            # Flow leaves the column with weights only: tabs are full height, and the heights come back after them.
            before = shares()
            spaces("group-view", group)
            wait_for(lambda: all(s >= 97 for s in shares()), lambda: f"full-height tabs ({shares()})")
            tabs = projection()
            if not tabs.get("tabbed") or "shares" in tabs:
                raise RuntimeError(f"Tabs were shown with heights: {tabs}")
            spaces("member-taller", ids["a"], expect_error="Tabs have no heights")
            spaces("group-view", group)
            wait_for(lambda: near(shares(), before), lambda: f"heights back after tabs ({shares()})")
            steps.append(f"tabs were full height, had no steps, and {shares()} came back after them")

            spaces("group-layout", group)
            width = read("outputs")[output]["logical"]["width"]
            wait_for(lambda: not column() and all(abs(100 * windows()[s]["layout"]["tile_size"][0] / width - 33) <= 3
                                                  for s in "abc"), "three equal columns")
            spaces("group-layout", group)
            wait_for(lambda: column() and near(shares(), before), lambda: f"heights after side by side ({shares()})")
            steps.append(f"side by side and back to a stack restored {shares()}")

            open_app("d")
            niri("action", "focus-window", "--id", windows("abcd")["d"]["id"])
            niri("action", "move-column-to-index", 2)
            niri("action", "focus-window", "--id", windows()["a"]["id"])
            spaces("add-to-group", group)
            added = [round(s * 3 / 4) for s in before] + [25]
            wait_for(lambda: column("abcd") and near(shares("abcd"), added), lambda: f"an added app ({shares('abcd')})")
            ratios = saved().get("stack_ratios") or {}
            if not near([round(100 * ratios.get(apps[s], 0)) for s in "abcd"], shares("abcd")):
                raise RuntimeError(f"Saved heights differ from the screen after adding: {ratios} vs {shares('abcd')}")
            steps.append(f"an added app took a quarter: {shares('abcd')}")
            spaces("remove-from-group", str(windows("abcd")["d"]["id"]))
            wait_for(lambda: near(shares(), before), lambda: f"heights after the removal ({shares()})")
            steps.append(f"removing it gave back {shares()}")

            niri("action", "focus-window", "--id", windows()["a"]["id"])
            spaces("toggle-auto-layout", group)
            spaces("auto-layout")
            wait_for(lambda: not column(), "side by side in landscape")
            niri("output", output, "transform", "90" if original in ("normal", "180") else "normal")
            wait_for(lambda: height() > read("outputs")[output]["logical"]["width"], "a portrait output")
            spaces("auto-layout")
            wait_for(lambda: column() and near(shares(), before), lambda: f"heights in portrait ({shares()})")
            steps.append(f"automatic layout stacked the Group for a {height()} px portrait output at {shares()}")
            niri("output", output, "transform", original)
            wait_for(lambda: read("outputs")[output]["logical"]["transform"].lower() == original, "the transform back")
            spaces("auto-layout")
            wait_for(lambda: not column(), "side by side in landscape again")
            result = {"result": "pass", "niri": niri("version").strip(), "steps": steps}
    finally:
        if shell:
            shell.stop()
        try:
            if read("outputs")[output]["logical"]["transform"].lower() != original:
                niri("output", output, "transform", original)
        except (OSError, subprocess.SubprocessError):
            pass
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        try:
            for w in read("windows"):
                if w.get("app_id") in apps.values():
                    niri("action", "close-window", "--id", w["id"])
        except (OSError, subprocess.SubprocessError):
            pass
    if [digest(path) for path in real_files] != real_digests:
        raise RuntimeError("A real Flow Group, pin, or session file changed")
    if read("outputs")[output]["logical"]["transform"].lower() != original:
        raise RuntimeError("The output transform was not restored")
    print(json.dumps(result, indent=1))


class Shell:
    """A development shell of this checkout on the test's isolated state, for the switcher's look."""

    def __init__(self, tmp, env, out, light):
        self.file = str(CODE / "shell.qml")
        self.out, self.light = out, light
        out.mkdir(parents=True, exist_ok=True)
        config = Path(shell_config(tmp))
        appearance = config / "floe-appearance.ini"
        text = appearance.read_text() if appearance.exists() else "[General]\n"
        text = "".join(line for line in text.splitlines(True) if not line.startswith("lightMode="))
        appearance.write_text(text.replace("[General]\n", f"[General]\nlightMode={'true' if light else 'false'}\n", 1)
                              if "[General]\n" in text else f"[General]\nlightMode={'true' if light else 'false'}\n" + text)
        wrappers = Path(tmp) / "bin"
        wrappers.mkdir(exist_ok=True)
        # The shell's controller refreshes what the switcher shows, so it runs this checkout's code too.
        for name, module in (("flow-spaces", "spaces"), ("flow-controller", "flow_controller"), ("flow-recovery", "restore")):
            (wrappers / name).write_text(f'#!/bin/sh\nPYTHONPATH="{CODE}" exec "{sys.executable}" -P -m {module} "$@"\n')
            (wrappers / name).chmod(0o755)
        self.env = dict(env, XDG_CONFIG_HOME=str(config), PATH=f"{wrappers}:{env['PATH']}")
        self.process = subprocess.Popen(["quickshell", "-p", self.file], env=self.env, stdin=subprocess.DEVNULL,
                                        stdout=open(out / f"shell-{'light' if light else 'dark'}.log", "w"),
                                        stderr=subprocess.STDOUT)
        wait_for(lambda: self.process.poll() is None and self.json("spaces_view"), "the shell to start", timeout=30)
        time.sleep(3)  # its startup refreshes

    def ipc(self, *args):
        return subprocess.run(["quickshell", "ipc", "-p", self.file, "call", "desk", *map(str, args)], text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10).stdout.strip()

    def json(self, *args):
        try:
            return json.loads(self.ipc(*args) or "null")
        except ValueError:
            return None

    def shoot(self, ids, space):
        """Open the switcher, check its −/+ against the projection, and save a screenshot."""
        self.ipc("switcher")

        def steps():
            found = [c for c in self.json("controls") or [] if c["surface"] == "switcher" and c["text"] in ("−", "+")]
            return found if len(found) == 6 else None

        def seen():
            texts = [c["text"] for c in self.json("controls") or [] if c["surface"] == "switcher"]
            return f"the switcher's six height steps (surfaces {self.ipc('surfaces')}, switcher controls {texts})"

        found = wait_for(steps, seen)
        found.sort(key=lambda c: (c["rect"][0], c["rect"][1]))
        shown = [c["enabled"] for c in found]
        expected = [flag for i in range(3) for flag in (space["can_shorter"][i], space["can_taller"][i])]
        if shown != expected:
            raise RuntimeError(f"The switcher's steps are {shown}, the projection's {expected}")
        time.sleep(1)  # its opening motion
        name = f"switcher-stack-heights-{'light' if self.light else 'dark'}.png"
        output = focus()["output"]
        subprocess.run(["grim", "-o", output, str(self.out / name)], check=True, timeout=20)
        self.ipc("switcher")
        return f"the switcher showed six height steps, enabled as {expected}; saved {name}"

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots")
    parser.add_argument("--light", action="store_true")
    options = parser.parse_args()
    try:
        main(options.shots, options.light)
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Niri stacked Group heights test failed: {exc}", file=sys.stderr)
        sys.exit(1)
