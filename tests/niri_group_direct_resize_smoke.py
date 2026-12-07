#!/usr/bin/env python3
"""Resize the apps of a real three-app Group directly, with the resize keys and with the mouse, side by side and
stacked, and check that the other apps follow, the sizes are saved, a drag is not settled while it moves, and tabs
are left alone.

    python3 tests/niri_group_direct_resize_smoke.py [--installed] [--edges] [--shots DIR [--light]]

Run inside a Niri session from the Flow checkout. Flow state is isolated under a temporary XDG_STATE_HOME; real state
files are checksummed and disposable Foot windows are closed afterward.

The mouse is real input as far as Niri can tell: Super held on a uinput keyboard (tests/uinput.py, ``sudo -n``) and
the right button dragged with ``flow-pointer`` (Niri's virtual pointer), which Niri turns into an interactive resize
of the window's nearest edge (the edge of the third the pointer starts in). A fast drag moves 120 px in 10 steps;
a slow one moves 2 px every 50 ms. Niri as released says nothing when a drag ends, so the controller settles once
sizes and the user's input (the shell's input-idle monitor) have both been still for 0.3 s; Flow's Niri
(patches/niri-resize-edges.patch) says when it ends and which edge it held, and a drag of the middle app's left or
top edge must move the app on that side, the dragged edge staying put. Without the patch the next app gives, and
that is what is checked (the result says which Niri ran). Side by side Foot commits a size per
cell (6 to 8 px, every 200 ms or so); stacked, a size per line (16 px, every 400 ms), longer apart than 0.3 s: the
neighbour must not move until the drag ends either way. One stacked slow drag runs while another client holds idle
off (a Wayland idle inhibitor, as a video player does): input still counts, so the drag is settled when it ends.

By default a development shell of this checkout (the installed one stopped, and started again afterwards) runs on
the isolated state with its own controller, and the resize keys are the shell IPC call Niri's bindings make
(``resize narrower`` and so on). With ``--installed`` the installed shell is restarted on the isolated state
(``systemctl --user set-environment XDG_STATE_HOME``, unset afterwards) and the keys are pressed on the uinput
keyboard, through the installed Niri bindings: run it on a build of this checkout, in a session started after the
switch. ``--edges`` requires Flow's Niri (``services.flow.niriResizeEdges.enable``, off by default): it fails on a
Niri that reports no edges, so a build with the option shows it runs its Niri. With ``--shots`` grim saves the
resized Group, the Group after a drag of the middle app's left edge, and the switcher on it in DIR (``-light`` with
``--light``), from the development shell.
"""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

CODE = Path(__file__).resolve().parents[1] / "session"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(CODE))
from niri_group_stack_heights_smoke import Shell, digest, focus, near, niri, read, run_tool, wait_for  # noqa: E402
import pointer  # noqa: E402
import uinput  # noqa: E402

KEYS = {"narrower": ("super", "minus"), "wider": ("super", "equal"),
        "shorter": ("super", "leftshift", "minus"), "taller": ("super", "leftshift", "equal")}
QUIET = 0.3  # session/flow_controller.py, RESIZE_QUIET
HEIGHT_SLACK = 32  # session/spaces.py
LINE = 17  # a line of Foot's text, in logical pixels


def niri_reports_edges():
    """Whether the running Niri reports ``interactive_resize_edges`` (Flow's patch), asked on its own socket as the
    controller asks it: ``niri msg`` is the installed CLI, and a patched CLI fills the field in for a Niri that never
    sent it (a build switched to before the session was started again)."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as niri_socket:
        niri_socket.connect(os.environ["NIRI_SOCKET"])
        niri_socket.sendall(b'"Windows"\n')
        with niri_socket.makefile("rb") as replies:
            found = json.loads(replies.readline())["Ok"]["Windows"]
    if not found:
        raise RuntimeError("Open a window first: the Niri running is told by a window's layout")
    return "interactive_resize_edges" in found[0]["layout"]


def main(installed=False, shots=None, light=False, require_edges=False):
    workspace = focus()
    output = workspace["output"]
    real_state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
    real_files = [real_state / name for name in ("spaces.json", "groups.json", "session.json")]
    real_digests = [digest(path) for path in real_files]
    token = uuid.uuid4().hex[:8]
    apps = {s: f"flow-resize-{token}-{s}" for s in "abcd"}
    processes, steps, result, shell, restarted = [], [], None, None, False
    logical = read("outputs")[output]["logical"]
    edges = None  # whether the running Niri reports interactive_resize_edges (Flow's patch), once windows are open
    display_w, display_h = logical["width"], logical["height"]

    def windows(names="abc"):
        nonlocal edges
        found = {w["app_id"][-1]: w for w in read("windows") if w.get("app_id") in apps.values()}
        if any(s not in found or found[s]["workspace_id"] != workspace["id"] for s in names):
            raise RuntimeError("A test window is missing or left the workspace")
        if edges is None:
            edges = niri_reports_edges()
        return found

    def widths(names="abc"):
        found = windows(names)
        return [found[s]["layout"]["tile_size"][0] for s in names]

    def heights(names="abc"):
        found = windows(names)
        return [found[s]["layout"]["tile_size"][1] for s in names]

    def wshares():
        return [round(100 * w / display_w, 1) for w in widths()]

    def hshares():
        return [round(100 * h / display_h, 1) for h in heights()]

    def fills():
        """The row fills the display: Foot commits up to a cell (8 px) less than each width it is given."""
        return -3 <= display_w - sum(widths()) <= 8 * 3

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
        with tempfile.TemporaryDirectory(prefix="flow-direct-resize-") as tmp:
            env = dict(os.environ, XDG_STATE_HOME=tmp)

            def spaces(*args, **kw):
                return run_tool(env, *args, **kw)

            def saved():
                return json.loads((Path(tmp) / "flow/groups.json").read_text())["groups"][0]

            def saved_widths():
                group = saved()
                values = group.get("side_ratios") or ([group["side_ratio"], 1 - group["side_ratio"]]
                                                      if "side_ratio" in group else [])
                return [round(100 * v, 1) for v in values]

            def saved_heights():
                ratios = saved().get("stack_ratios") or {}
                return [round(100 * ratios.get(apps[s], 0), 1) for s in "abc"]

            def stats():
                old = os.environ.get("XDG_STATE_HOME")
                os.environ["XDG_STATE_HOME"] = tmp
                try:
                    import flow_controller
                    return flow_controller.ask({"get": "stats"})
                except (FileNotFoundError, ConnectionRefusedError, TimeoutError):
                    return None  # no controller serves the test's state (yet), or it is busy
                finally:
                    os.environ["XDG_STATE_HOME"] = old if old is not None else ""
                    if old is None:
                        del os.environ["XDG_STATE_HOME"]

            if installed:
                subprocess.run(["systemctl", "--user", "set-environment", f"XDG_STATE_HOME={tmp}"], check=True)
                restarted = True
                subprocess.run(["systemctl", "--user", "restart", "flow-shell"], check=True)
                wait_for(stats, "the installed shell's controller on the test's state", timeout=30)
            else:
                subprocess.run(["systemctl", "--user", "stop", "flow-shell"], check=True)
                restarted = True
                shell = ShotShell(tmp, env, Path(shots or tmp), light)
            devices = uinput.Devices()
            mouse = pointer.Pointer(os.environ, allow_installed_shell=True)

            def shell_says(*args):
                """A read-only call of the shell under test (the development shell, or the installed one)."""
                if shell:
                    return shell.ipc(*args)
                return subprocess.run(["quickshell", "ipc", "-p", "/etc/flow/shell.qml", "call", "desk", *args],
                                      text=True, capture_output=True, timeout=10).stdout.strip()

            def told(text):
                """The shell's toast says ``text`` (a toast lasts 1.8 s), and Desk and the switcher keep no error."""
                wait_for(lambda: text in shell_says("toast"), lambda: f"the toast {text!r} ({shell_says('toast')!r})")
                if shell_says("spaces_error"):
                    raise RuntimeError(f"A refusal left an error for Desk: {shell_says('spaces_error')!r}")

            def resizing():
                """A ``flow-spaces resize`` still runs: the shell drops a resize key pressed meanwhile, as a held key's
                repeats are dropped, and a step's sizes show before it has saved them and ended."""
                for entry in Path("/proc").iterdir():
                    try:
                        argv = (entry / "cmdline").read_bytes().split(b"\0") if entry.name.isdigit() else []
                    except OSError:
                        continue
                    if b"resize" in argv and any(b"spaces" in part for part in argv):
                        return True
                return False

            def key(direction):
                wait_for(lambda: not resizing(), "the last resize step to end")
                if installed:
                    devices.keys(*KEYS[direction])
                else:
                    shell.ipc("resize", direction)

            def drag(start, delta, slow=False):
                """Super held and the right button dragged from ``start`` by ``delta`` (x, y): one gesture."""
                if slow:
                    n, pause = int(max(abs(delta[0]), abs(delta[1])) / 2), 50
                else:
                    n, pause = 10, 16
                path = [("move", round(start[0] + delta[0] * i / n), round(start[1] + delta[1] * i / n))
                        for i in range(1, n + 1)]
                devices.press("super")
                try:
                    mouse.run(("move", *start), ("wait", 80), ("down", "right"),
                              *[part for move in path for part in (("wait", pause), move)], ("wait", 60), ("up", "right"))
                finally:
                    devices.release()

            def settled(test, label):
                """Wait for ``test`` after a drag: the settle comes RESIZE_QUIET after the last size, and its own run."""
                return wait_for(test, label, timeout=10)

            def slow_drag(start, delta, still, measure, slack=1):
                """A slow drag in a thread, while the app ``still`` is read: it must not move (more than ``slack`` px)
                until the drag ends, and no settle may start before then. How many times it was read."""
                before, seen, error = measure()[still], [], []
                settles = (stats() or {}).get("settles", 0)

                def run():
                    try:
                        drag(start, delta, slow=True)
                    except Exception as exc:  # noqa: BLE001 — reported below
                        error.append(exc)
                gesture = threading.Thread(target=run)
                gesture.start()
                while gesture.is_alive():
                    seen.append(measure()[still])
                    time.sleep(0.05)
                gesture.join()
                started = (stats() or {}).get("settles", 0) - settles
                if error:
                    raise error[0]
                if started:
                    raise RuntimeError(f"{started} settles started during a slow drag")
                if any(abs(v - before) > slack for v in seen):
                    raise RuntimeError(f"An app moved during a slow drag: {before} became {sorted(set(seen))}")
                return len(seen)

            niri("action", "focus-window", "--id", windows()["a"]["id"])
            spaces("stack")
            spaces("stack")
            spaces("create-group")
            group = saved()["id"]
            spaces("group-layout", group)
            wait_for(lambda: near(wshares(), [33, 33, 33], 2), lambda: f"three equal columns (got {wshares()})")
            # The Group fills the display: its columns start at the display's left edge.
            niri("action", "focus-window", "--id", windows()["c"]["id"])
            niri("action", "focus-window", "--id", windows()["a"]["id"])
            steps.append(f"side by side at {wshares()} of {display_w} px")
            if require_edges and not edges:
                raise RuntimeError("Niri reports no interactive_resize_edges: a build with "
                                   "services.flow.niriResizeEdges.enable runs Flow's patched Niri once the session has "
                                   "started again")

            # The keys: Super+Equal on the first app, Super+Minus on the last; the next (previous) app follows.
            start = wshares()
            key("wider")
            wait_for(lambda: near(wshares(), [start[0] + 10, start[1] - 10, start[2]], 1.5) and fills(),
                     lambda: f"a wider first app ({start} became {wshares()})")
            niri("action", "focus-window", "--id", windows()["c"]["id"])
            after = wshares()
            key("narrower")
            wait_for(lambda: near(wshares(), [after[0], after[1] + 10, after[2] - 10], 1.5) and fills(),
                     lambda: f"a narrower last app ({after} became {wshares()})")
            wait_for(lambda: near(saved_widths(), wshares(), 1), lambda: f"saved {saved_widths()} as {wshares()}")
            steps.append(f"Super+Equal and Super+Minus gave {wshares()}, saved as {saved_widths()}")
            key("taller")
            told("Only apps in a stack can be made taller or shorter")
            time.sleep(1.5)
            if not near(wshares(), saved_widths(), 1) or not all(h >= display_h - 16 for h in heights()):
                raise RuntimeError(f"Super+Shift+Equal changed a side-by-side Group: {wshares()} {heights()}")
            spaces("resize", "taller", expect_error="Only apps in a stack")
            steps.append("Super+Shift+Equal side by side was refused with a toast, left no error, and changed nothing")

            # A fast drag of the first app's right edge.
            niri("action", "focus-window", "--id", windows()["a"]["id"])
            before = wshares()
            w = widths()
            drag((round(w[0]) - 30, display_h // 2), (120, 0))
            settled(lambda: abs(wshares()[0] - before[0] - 100 * 120 / display_w) <= 1.5 and fills()
                    and abs(wshares()[2] - before[2]) <= 0.2 and near(saved_widths(), wshares(), 1),
                    lambda: f"a fast drag settled ({before} became {wshares()}, saved {saved_widths()})")
            steps.append(f"a fast drag of the first app's edge: {before} became {wshares()}, saved {saved_widths()}")

            # A slow drag of the middle app's right edge, back: the last app must not move until it ends.
            before = wshares()
            w = widths()
            reads = slow_drag((round(w[0] + w[1]) - 30, display_h // 2), (-80, 0), 2, widths)
            settled(lambda: abs(wshares()[1] - before[1] + 100 * 80 / display_w) <= 1.5 and fills()
                    and abs(wshares()[0] - before[0]) <= 0.2 and near(saved_widths(), wshares(), 1),
                    lambda: f"a slow drag settled ({before} became {wshares()}, saved {saved_widths()})")
            steps.append(f"a slow drag of the middle app (the last app read {reads} times, unmoved, and no settle until "
                         f"it ended): {before} became {wshares()}")

            # A fast drag of the middle app's left edge, left: with Flow's Niri the first app gives and the last keeps
            # its width, so the edge stays where it was let go; without it the last app gives.
            before = wshares()
            w = widths()
            drag((round(w[0]) + 30, display_h // 2), (-80, 0))
            moved = 100 * 80 / display_w
            gives, keeps = (0, 2) if edges else (2, 0)
            settled(lambda: abs(wshares()[1] - before[1] - moved) <= 1.5
                    and abs(wshares()[gives] - before[gives] + moved) <= 1.5
                    and abs(wshares()[keeps] - before[keeps]) <= 0.2 and fills() and near(saved_widths(), wshares(), 1),
                    lambda: f"a left-edge drag settled, app {gives + 1} giving ({before} became {wshares()}, saved "
                            f"{saved_widths()})")
            steps.append(f"a fast drag of the middle app's left edge ({'the first' if edges else 'the last'} app gave): "
                         f"{before} became {wshares()}, saved {saved_widths()}")
            if shots:
                steps.append(shell.shoot_work(f"left-edge-{'light' if light else 'dark'}.png", output))

            # A drag that would leave the next app under 15% is put back.
            before, refused = wshares(), (stats() or {}).get("settles_refused", 0)
            w = widths()
            drag((round(w[0]) - 30, display_h // 2), (round((before[1] - 10) * display_w / 100), 0))
            told("An app can't be narrower than 15% of the display; the Group keeps its widths")
            settled(lambda: (stats() or {}).get("settles_refused", 0) > refused and near(wshares(), before, 1),
                    lambda: f"a drag below the minimum put back ({before} is {wshares()})")
            if not near(saved_widths(), before, 1):
                raise RuntimeError(f"A refused drag was saved: {saved_widths()}")
            steps.append(f"a drag that would leave the next app under 15% was put back to {wshares()}, with a toast")
            if shots:
                steps.append(shell.shoot_work(f"resized-side-by-side-{'light' if light else 'dark'}.png", output))
                steps.append(shell.shoot_switcher(f"switcher-{'light' if light else 'dark'}.png", output))

            # Stacked: heights.
            side_widths = wshares()
            spaces("group-layout", group)
            wait_for(lambda: len({windows()[s]["layout"]["pos_in_scrolling_layout"][0] for s in "abc"}) == 1,
                     "a stack")
            niri("action", "focus-window", "--id", windows()["b"]["id"])
            wait_for(lambda: near(hshares(), [33, 33, 33], 3), lambda: f"an even stack (got {hshares()})")
            start = hshares()
            key("taller")
            wait_for(lambda: near(hshares(), [start[0], start[1] + 10, start[2] - 10], 3),
                     lambda: f"a taller middle app ({start} became {hshares()})")
            wait_for(lambda: near(saved_heights(), hshares(), 2), lambda: f"saved {saved_heights()} as {hshares()}")
            key("wider")
            time.sleep(1.5)
            if not all(w >= display_w - 2 for w in widths()):
                raise RuntimeError(f"Super+Equal changed a stacked Group's width: {widths()}")
            steps.append(f"Super+Shift+Equal gave {hshares()}, saved; Super+Equal on a stack was refused")

            # A fast drag of the first app's bottom edge: the middle app gives the difference, the last keeps its height.
            before = hshares()
            h = heights()
            drag((display_w // 2, round(h[0]) - 25), (0, 100))
            settled(lambda: abs(hshares()[0] - before[0] - 100 * 100 / display_h) <= 3
                    and abs(hshares()[1] - before[1] + 100 * 100 / display_h) <= 3
                    and abs(hshares()[2] - before[2]) <= 1.5 and near(saved_heights(), hshares(), 2.5),
                    lambda: f"a fast drag in the stack settled ({before} became {hshares()}, saved {saved_heights()})")
            steps.append(f"a fast drag of the first app's bottom edge: {before} became {hshares()}")

            # A slow drag of the middle app's bottom edge, down: the last app gives. While it moves Niri trades the
            # height with the last app itself, so the first moves no more than the line Foot rounds it by, and no
            # settle may start until it ends (sizes come a line, about 0.4 s, apart: only input says it goes on).
            before = hshares()
            h = heights()
            reads = slow_drag((display_w // 2, round(h[0] + h[1]) - 25), (0, 40), 0, heights, slack=LINE)
            settled(lambda: abs(hshares()[1] - before[1] - 100 * 40 / display_h) <= 2.5
                    and abs(hshares()[2] - before[2] + 100 * 40 / display_h) <= 2.5
                    and abs(hshares()[0] - before[0]) <= 1.5 and near(saved_heights(), hshares(), 2.5),
                    lambda: f"a slow drag in the stack settled ({before} became {hshares()}, saved {saved_heights()})")
            steps.append(f"a slow drag of the middle app's bottom edge (the first app read {reads} times, unmoved, and no "
                         f"settle until it ended): {before} became {hshares()}")

            # The same drag back while an app holds idle off: input idle still counts, so it is settled when it ends.
            # Shrinking the middle app, Niri shares what it leaves between the other two by their weights, so the first
            # moves while the drag goes on: only the settles counter says Flow left it alone until the end.
            inhibitor = Inhibitor(tmp)
            try:
                inhibitor.check()
                before = hshares()
                h = heights()
                reads = slow_drag((display_w // 2, round(h[0] + h[1]) - 25), (0, -40), 0, heights, slack=display_h)
                settled(lambda: abs(hshares()[1] - before[1] + 100 * 40 / display_h) <= 2.5
                        and abs(hshares()[2] - before[2] - 100 * 40 / display_h) <= 2.5
                        and abs(hshares()[0] - before[0]) <= 1.5 and near(saved_heights(), hshares(), 2.5),
                        lambda: f"a slow drag settled while idle was inhibited ({before} became {hshares()}, saved "
                                f"{saved_heights()})")
            finally:
                inhibitor.stop()
            steps.append(f"the same drag back while an idle inhibitor was held (no settle in {reads} reads until it "
                         f"ended): {before} became {hshares()}")
            # A fast drag of the middle app's top edge, up: Niri shares what the middle app takes among the others by
            # their weights; with Flow's Niri the first app gives it all and the last goes back to where it was; without
            # it the last app gives.
            before = hshares()
            h = heights()
            drag((display_w // 2, round(h[0]) + 25), (0, -40))
            moved = 100 * 40 / display_h
            gives, keeps = (0, 2) if edges else (2, 0)
            settled(lambda: abs(hshares()[1] - before[1] - moved) <= 2.5
                    and abs(hshares()[gives] - before[gives] + moved) <= 2.5
                    and abs(hshares()[keeps] - before[keeps]) <= 1.5 and near(saved_heights(), hshares(), 2.5),
                    lambda: f"a top-edge drag settled, app {gives + 1} giving ({before} became {hshares()}, saved "
                            f"{saved_heights()})")
            steps.append(f"a fast drag of the middle app's top edge ({'the first' if edges else 'the last'} app gave): "
                         f"{before} became {hshares()}")
            stack_heights = hshares()

            # Tabs are left alone, by the keys and by a drag.
            spaces("group-view", group)
            wait_for(lambda: all(v >= 97 for v in hshares()), lambda: f"full-height tabs ({hshares()})")
            settles = (stats() or {}).get("settles", 0)
            key("taller")
            spaces("resize", "taller", expect_error="Tabs have no heights")
            drag((display_w // 2, display_h - 120), (0, -60))
            time.sleep(QUIET + 1.5)
            if saved_heights() != stack_heights and not near(saved_heights(), stack_heights, 2.5):
                raise RuntimeError(f"Tabs changed the saved heights: {saved_heights()} from {stack_heights}")
            steps.append(f"tabs: a key was refused and a drag ({(stats() or {}).get('settles', 0) - settles} settles "
                         f"started) left the saved heights at {saved_heights()}")
            spaces("group-view", group)
            wait_for(lambda: near(hshares(), stack_heights, 3),
                     lambda: f"the stack's heights back after tabs ({hshares()} against {stack_heights}, saved "
                             f"{saved_heights()}; {(stats() or {}).get('settles', 0) - settles} settles started)")
            steps.append(f"leaving tabs brought back {hshares()}, though the drag had resized the tabs")

            # The sizes the user set come back after a change of layout.
            spaces("group-layout", group)
            wait_for(lambda: near(wshares(), side_widths, 1.5) and fills(),
                     lambda: f"the dragged widths back side by side ({wshares()} against {side_widths})")
            spaces("group-layout", group)
            wait_for(lambda: near(hshares(), stack_heights, 3),
                     lambda: f"the dragged heights back in a stack ({hshares()} against {stack_heights})")
            steps.append(f"side by side and stacked again brought back {side_widths} and {stack_heights}")

            # Outside a Group, the keys take Niri's own steps.
            open_app("d")
            alone = windows("abcd")["d"]
            niri("action", "focus-window", "--id", alone["id"])
            width = alone["layout"]["tile_size"][0]
            key("narrower")
            wait_for(lambda: abs(windows("abcd")["d"]["layout"]["tile_size"][0] - (width - 0.1 * display_w)) <= 16,
                     lambda: f"Niri's own step on an app in no Group ({windows('abcd')['d']['layout']['tile_size']})")
            steps.append("Super+Minus on an app in no Group took Niri's own step (-10%)")
            result = {"result": "pass", "niri": niri("version").strip(), "niri_edges": edges,
                      "mode": "installed" if installed else "checkout", "steps": steps}
    except Exception:
        print(json.dumps({"result": "fail", "steps": steps}, indent=1), file=sys.stderr)
        raise
    finally:
        if shell:
            shell.stop()
        if restarted:
            if installed:
                subprocess.run(["systemctl", "--user", "unset-environment", "XDG_STATE_HOME"])
            subprocess.run(["systemctl", "--user", "restart", "flow-shell"])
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
    print(json.dumps(result, indent=1))


class Inhibitor:
    """A client holding idle off, as a video player does: a small surface with a Wayland idle inhibitor. Its own two
    idle monitors, one that respects inhibitors and one that does not (as the shell's), say what Niri reports."""

    QML = """import QtQuick
import Quickshell
import Quickshell.Wayland
ShellRoot {
    PanelWindow {
        id: panel
        anchors { bottom: true; right: true }
        implicitWidth: 4; implicitHeight: 4
        exclusionMode: ExclusionMode.Ignore
        color: "#01000000"
        IdleInhibitor { enabled: true; window: panel }
    }
    IdleMonitor { timeout: 0.3; onIsIdleChanged: console.info("FLOWIDLE held " + isIdle) }
    IdleMonitor { timeout: 0.3; respectInhibitors: false; onIsIdleChanged: console.info("FLOWIDLE input " + isIdle) }
}
"""

    def __init__(self, tmp):
        folder = Path(tmp) / "inhibitor"
        folder.mkdir()
        (folder / "shell.qml").write_text(self.QML)
        self.log = open(folder / "log", "w+")
        self.process = subprocess.Popen(["quickshell", "-p", str(folder / "shell.qml")], stdin=subprocess.DEVNULL,
                                        stdout=self.log, stderr=subprocess.STDOUT)

    def lines(self):
        self.log.seek(0)
        return [line.split("FLOWIDLE ", 1)[1].strip() for line in self.log if "FLOWIDLE " in line]

    def check(self):
        """With no input for a while: the monitor that respects the inhibitor never went idle (it holds), and the one
        that does not did."""
        wait_for(lambda: "input true" in self.lines(), lambda: f"input idle while inhibited ({self.lines()})", timeout=15)
        time.sleep(1.0)
        if "held true" in self.lines():
            raise RuntimeError(f"The idle inhibitor did not hold: {self.lines()}")

    def stop(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.log.close()


class ShotShell(Shell):
    def shoot_work(self, name, output):
        time.sleep(1)
        subprocess.run(["grim", "-o", output, str(self.out / name)], check=True, timeout=20)
        return f"saved {name}"

    def shoot_switcher(self, name, output):
        self.ipc("switcher")
        wait_for(lambda: any(c["surface"] == "switcher" for c in self.json("controls") or []), "the switcher")
        steps = [c["text"] for c in self.json("controls") or [] if c["surface"] == "switcher" and c["text"] in ("−", "+")]
        if steps:
            raise RuntimeError(f"The switcher still shows size steps: {steps}")
        time.sleep(1)  # its opening motion
        subprocess.run(["grim", "-o", output, str(self.out / name)], check=True, timeout=20)
        self.ipc("switcher")
        return f"the switcher showed no size steps; saved {name}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--shots")
    parser.add_argument("--light", action="store_true")
    parser.add_argument("--edges", action="store_true", help="require Flow's patched Niri")
    options = parser.parse_args()
    if options.shots and options.installed:
        parser.error("--shots uses a development shell; leave out --installed")
    main(options.installed, options.shots, options.light, options.edges)
