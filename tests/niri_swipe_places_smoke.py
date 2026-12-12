#!/usr/bin/env python3
"""ADR-0020's bar check 3 in the guest (ADR-0021): one touchpad swipe lands on the next place, a side-by-side Group is
never stopped in the middle of, and Super+N goes straight to place N.

Run by tests/run_swipe_places_smoke.sh, which holds the screen lock and stops the installed shell. This starts the
installed shell (/etc/flow/shell.qml) on an isolated Flow state with a uinput keyboard and touchpad (tests/uinput.py),
which reach Niri, and the shell's controller, through libinput as a laptop's own do. ``--session DIR`` runs the
controller and flow-spaces from that copy of session/ instead of the installed ones (the runner's neutralised run).

Four places, pinned in this order on an empty workspace of the focused display:
1. "figma", full screen; 2. "talk", a side-by-side Group of three apps; 3. "browser", full screen;
4. "notes", a stacked Group of two.

Then a Layer over Figma, swiped from (``--layer``), and a second display (``--displays``): Virtual-2 switched on
through sysfs, with three apps, the pointer on it and focus on the first display. Niri moves the display under the
pointer, so the swipe must land there, and the first display must not move. A swipe there that Niri snaps back, or
that has nowhere to go, moves nothing: no display's active window changes and Niri's IPC doesn't say where the pointer
is. That has a cost on the focused display too, reported as a known limit: a half swipe there that Niri snaps back
stays where it was, where with one display it lands on the next place.

A landing is on target when the focused window is one of the target place's and the place fills the display, once the
view has stopped moving. Niri 26.04 gives tiled windows no position in the view, so each window gets a background
colour of its own, and a row of the screen (grim) is read: every pixel of a test colour in it must be the target
place's, they must cover nearly the whole row, and each app of a side-by-side Group must show. The smoke fails on any landing off
target, and prints each one, with the time from the fingers lifting to the landing.
"""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

from isolated_state import IsolatedState, shell_config
from pointer import Pointer
from uinput import Devices

SHELL = "/etc/flow/shell.qml"
SETTLED = 0.4  # s the focus and the screen's row must hold still
COLOURS = {"figma": (255, 0, 0), "talk-a": (0, 200, 0), "talk-b": (0, 0, 255), "talk-c": (255, 255, 0),
           "browser": (255, 0, 255), "notes-a": (0, 255, 255), "notes-b": (255, 128, 0), "layer": (128, 128, 128),
           "ext-a": (0, 0, 128), "ext-b": (128, 0, 0), "ext-c": (0, 128, 0), "layer-b": (64, 64, 64)}
SECOND = "Virtual-2"
ROW = 0.6  # the row read, as a share of the display's height: below Foot's prompt, inside notes-b's half
# Pixels of the row another place may show: a third of the display is not a whole number of pixels, so a side-by-side
# Group's columns can leave one or two of its neighbour's at an edge. A place stopped in the middle shows hundreds.
SLIVER = 4
ROW_UNDER_LAYER = 0.85  # in --layer: below the Layer (its middle two thirds), above the display's indicators
SETTLE_LIMIT = 5.0
# Pad units are about libinput's (40 to the millimetre, against about 39). Fingers moving left (negative) go right with
# natural scrolling, as Niri's view does.
SWIPES = {
    "normal": dict(dx=1600, steps=24, pause_ms=10),   # 40 mm in a quarter second
    "flick": dict(dx=2600, steps=6, pause_ms=8),      # 65 mm, fast: Niri alone passes places
    "slow": dict(dx=900, steps=45, pause_ms=15),      # 22 mm over 0.7 s
    "short": dict(dx=260, steps=12, pause_ms=10),     # 6.5 mm, a slip: under swipe.DISTANCE once libinput decides
    "half": dict(dx=500, steps=24, pause_ms=10),      # 12 mm: Niri alone stops inside the Group
}


class Failure(RuntimeError):
    pass


def niri(*args):
    return subprocess.check_output(["niri", "msg", *map(str, args)], text=True, timeout=10)


def read(kind):
    return json.loads(niri("-j", kind))


def wait_for(test, label, timeout=12, step=0.05):
    end = time.monotonic() + timeout
    while True:
        value = test()
        if value:
            return value
        if time.monotonic() >= end:
            raise Failure(f"Timed out waiting for {label}")
        time.sleep(step)


class Smoke:
    def __init__(self, tmp, out, session):
        self.tmp, self.out = Path(tmp), Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.token = uuid.uuid4().hex[:6]
        self.swipes_dropped = None  # the controller's count of swipes that waited on a landing and didn't land
        self.config = Path(shell_config(tmp))
        # The graphical session, which the controller must watch (the test runs over ssh, in a session of its own,
        # which logind calls active whatever the seat shows).
        self.session = subprocess.run(["loginctl", "show-user", os.environ.get("USER", "floe"), "-p", "Display",
                                       "--value"], text=True, stdout=subprocess.PIPE, timeout=10).stdout.strip()
        if not self.session:
            raise Failure("The user has no graphical logind session")
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.tmp))
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        if session:
            installed = Path(subprocess.check_output(["sh", "-c", "command -v flow-controller"], text=True).strip())
            exports = [line for line in installed.read_text().splitlines() if line.startswith("export ")]
            for name, module in (("flow-controller", "flow_controller"), ("flow-spaces", "spaces")):
                (bin_dir / name).write_text("#!/bin/sh\n" + "\n".join(exports) + f'\nexport PYTHONPATH="{session}"\n'
                                            f'exec python3 -S -P -m {module} "$@"\n')
                (bin_dir / name).chmod(0o755)
        self.path = f"{bin_dir}:{os.environ['PATH']}"
        self.env["PATH"] = self.path
        self.shell = None
        self.processes = []
        self.devices = None
        self.workspace = None
        self.places = []  # [name, [window IDs]] in pin order
        self.landings = []
        self.width = None
        self.layer = None  # the Layer's window ID, in --layer
        self.row_at = ROW
        self.second_on = False

    # --- setting up ---------------------------------------------------------------------------------------------
    def spaces(self, *args):
        process = subprocess.run(["flow-spaces", *map(str, args)], env=self.env, text=True, stdout=subprocess.PIPE,
                                 timeout=60)
        value = json.loads(process.stdout or "{}")
        if process.returncode or "error" in value:
            raise Failure(f"flow-spaces {args}: {value}")
        return value

    def ipc(self, *args):
        return subprocess.run(["quickshell", "ipc", "-p", SHELL, "call", "desk", *map(str, args)], text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10).stdout.strip()

    def start_shell(self):
        # A session of its own: stopping it stops its helpers too (its udevadm monitor outlives a plain SIGTERM).
        self.shell = subprocess.Popen(["quickshell", "-p", SHELL], env=dict(self.env, XDG_CONFIG_HOME=str(self.config)),
                                      start_new_session=True,
                                      stdin=subprocess.DEVNULL, stdout=open(self.out / "shell.log", "a"),
                                      stderr=subprocess.STDOUT)
        wait_for(lambda: self.shell.poll() is None and self.ipc("toast") == "", "the shell to start", timeout=30, step=0.3)
        time.sleep(3)

    def controller_stats(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "session"))
        import flow_controller  # noqa: E402  the socket's name, as the shell builds it
        os.environ["XDG_STATE_HOME"] = str(self.tmp)
        try:
            return flow_controller.ask({"get": "stats"})
        finally:
            os.environ.pop("XDG_STATE_HOME")

    def open(self, name, workspace=None):
        app = f"flow-swipe-{self.token}-{name}"
        colour = "%02x%02x%02x" % COLOURS[name]
        self.processes.append(subprocess.Popen(["foot", "--app-id", app, "-o", f"colors-dark.background={colour}",
                                                "-o", f"colors-light.background={colour}"], stdin=subprocess.DEVNULL,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        window = wait_for(lambda: next((w for w in read("windows") if w.get("app_id") == app), None), app)
        if window.get("workspace_id") != (workspace or self.workspace):
            raise Failure(f"{app} opened on another workspace")
        return window["id"]

    def column(self, ident):
        return next(w for w in read("windows") if w["id"] == ident)["layout"]["pos_in_scrolling_layout"][0]

    def set_up(self):
        workspaces = read("workspaces")
        focused = next(w for w in workspaces if w["is_focused"])
        windows = read("windows")
        empty = [w for w in workspaces if w.get("output") == focused.get("output")
                 and not any(x.get("workspace_id") == w["id"] for x in windows)]
        if not empty:
            raise Failure("An empty workspace on the focused display is needed")
        niri("action", "focus-workspace", empty[-1]["idx"])
        self.workspace = empty[-1]["id"]
        output = read("outputs")[focused["output"]]
        self.width = output["logical"]["width"]
        self.output = focused["output"]
        ids = {name: self.open(name) for name in ("figma", "talk-a", "talk-b", "talk-c", "browser", "notes-a", "notes-b")}
        for index, name in enumerate(ids, 1):
            niri("action", "focus-window", "--id", ids[name])
            niri("action", "move-column-to-index", index)
        niri("action", "focus-window", "--id", ids["figma"])
        self.spaces("pin")
        niri("action", "focus-window", "--id", ids["talk-a"])
        self.spaces("stack")
        self.spaces("stack")
        self.spaces("create-group")
        talk = self.group_of(ids["talk-a"])
        self.spaces("pin-group", talk)
        niri("action", "focus-window", "--id", ids["browser"])
        self.spaces("pin")
        niri("action", "focus-window", "--id", ids["notes-a"])
        self.spaces("stack")
        self.spaces("create-group")
        self.spaces("pin-group", self.group_of(ids["notes-a"]))
        niri("action", "focus-window", "--id", ids["talk-a"])
        self.spaces("group-layout", talk)
        wait_for(lambda: [self.column(ids[n]) for n in ("talk-a", "talk-b", "talk-c")] == [2, 3, 4],
                 "the talk Group side by side")
        time.sleep(1)
        state = self.spaces("refresh")
        found = [[m["id"] for m in s["members"]] for s in state["spaces"]]
        self.places = [["figma", [ids["figma"]]], ["talk", [ids["talk-a"], ids["talk-b"], ids["talk-c"]]],
                       ["browser", [ids["browser"]]], ["notes", [ids["notes-a"], ids["notes-b"]]]]
        self.names = [["figma"], ["talk-a", "talk-b", "talk-c"], ["browser"], ["notes-a", "notes-b"]]
        if [sorted(p[1]) for p in self.places] != [sorted(f) for f in found]:
            raise Failure(f"The places are not as set up: {found}")
        pins = [p["label"] for p in state["pins"]]
        if len(pins) != 4:
            raise Failure(f"Four pins were expected: {pins}")
        talk_space = next(s for s in state["spaces"] if s.get("group_id") == talk)
        if talk_space.get("group_layout") != "side-by-side":
            raise Failure("The talk Group is not side by side")

    def group_of(self, ident):
        groups = json.loads((self.tmp / "flow/groups.json").read_text())["groups"]
        windows = {w["id"]: w for w in read("windows")}
        app = windows[ident]["app_id"]
        return next(g["id"] for g in groups if app in g["members"])

    # --- landings -----------------------------------------------------------------------------------------------
    def row(self, output=None):
        """The screen's row at ROW, as one test colour name (or None) per physical pixel."""
        data = subprocess.run(["grim", "-t", "ppm", "-o", output or self.output, "-"], stdout=subprocess.PIPE, check=True,
                              timeout=10).stdout
        header, rest = data.split(b"\n", 1)
        size, rest = rest.split(b"\n", 1)
        _, rest = rest.split(b"\n", 1)
        width, height = map(int, size.split())
        y = int(height * self.row_at)
        line = rest[3 * width * y:3 * width * (y + 1)]
        names = {colour: name for name, colour in COLOURS.items()}
        return tuple(names.get(tuple(line[i:i + 3])) for i in range(0, len(line), 3))

    def focused(self):
        return next((w["id"] for w in read("windows") if w.get("is_focused")), None)

    def settle(self):
        """(focused window, row) once neither has changed for SETTLED s, and when they first looked like that."""
        start = time.monotonic()
        last, since = None, start
        while True:
            now = time.monotonic()
            current = (self.focused(), self.row())
            if current != last:
                last, since = current, now
            elif now - since >= SETTLED or now - start > SETTLE_LIMIT:
                return last, since

    def where(self, view, beneath=None):
        """The place with focus, and whether it fills the display: (index, whole, what the row showed). A Layer's
        pixels are left out of the row; with ``beneath`` (the place a focused Layer is over), the Layer's focus
        counts as that place's."""
        focused, row = view
        index = next((i for i, (_, ids) in enumerate(self.places) if focused in ids), None)
        if index is None and beneath is not None and focused == self.layer:
            index = beneath
        shown = {}
        for name in row:
            if name:
                shown[name] = shown.get(name, 0) + 1
        seen = dict(shown)
        if index is None:
            return None, False, seen
        width = len(row) - shown.pop("layer", 0)
        place, members = self.places[index][0], self.names[index]
        mine = sum(count for name, count in shown.items() if name in members)
        whole = (sum(shown.values()) - mine <= SLIVER and mine >= 0.95 * width
                 and (place != "talk" or all(shown.get(m, 0) >= 0.25 * width for m in members)))
        return index, whole, seen

    def check(self, how, expected, act, lifted=None, keep_layer=False):
        before = self.where((self.focused(), self.row()), 0 if keep_layer else None)[0]
        started = time.monotonic()
        act()
        lifted = time.monotonic() if lifted is None else lifted
        view, since = self.settle()
        index, whole, seen = self.where(view, expected if keep_layer else None)
        ok = index == expected and whole and (view[0] == self.layer) == keep_layer
        landing = {"how": how, "from": self.places[before][0] if before is not None else None,
                   "expected": self.places[expected][0], "landed": self.places[index][0] if index is not None else None,
                   "whole": whole, "on_target": ok, "ms": round(1000 * (since - lifted)),
                   "act_ms": round(1000 * (lifted - started))}
        landing["row"] = seen
        self.landings.append(landing)
        print(("ok      " if ok else "OFF     ") + json.dumps(landing), flush=True)
        if not ok and not any(p.name.startswith("off-") for p in self.out.iterdir()):
            self.shot(f"off-{len(self.landings):02d}")
        return ok

    def shot(self, name):
        output = next(w for w in read("workspaces") if w["id"] == self.workspace)["output"]
        subprocess.run(["grim", "-o", output, str(self.out / f"{name}.png")], check=True, timeout=10)

    def key(self, n):
        return self.check(f"Super+{n}", n - 1, lambda: self.devices.keys("super", str(n)))

    def swipe(self, direction, kind, current):
        spec = SWIPES[kind]
        dx = -spec["dx"] if direction == "right" else spec["dx"]
        if kind == "short":
            expected = current
        else:
            expected = min(max(current + (1 if direction == "right" else -1), 0), len(self.places) - 1)
        self.check(f"swipe {direction} {kind}", expected,
                   lambda: self.devices.swipe(3, dx, 0, steps=spec["steps"], pause_ms=spec["pause_ms"]))
        return expected

    def run(self):
        self.devices = Devices()
        time.sleep(1.5)  # udev gives the seat's user the touchpad, and the controller's libinput adds it
        stats = self.controller_stats()
        print(json.dumps({"controller": {"touchpads": stats.get("touchpads"), "pid": stats.get("pid")}}), flush=True)
        # The controller ignores swipes while logind says its session isn't the seat's active one: it must watch the
        # graphical session for that check to mean anything, though this smoke's environment is the ssh session's.
        session = stats.get("session")
        installed = os.environ.get("FLOW_INSTALLED_CONTROLLER_SESSION")
        state = subprocess.run(["loginctl", "show-session", self.session, "-p", "Type", "-p", "Seat", "-p", "Active"],
                               text=True, stdout=subprocess.PIPE, timeout=10).stdout.split()
        print(json.dumps({"controller": {"session": session, "installed": installed,
                                         "ssh": os.environ.get("XDG_SESSION_ID"), "graphical": self.session,
                                         "logind": state}}), flush=True)
        if session != self.session or installed != self.session:
            raise Failure(f"The controllers watch sessions {session} (installed: {installed}), not the graphical one "
                          f"({self.session}): the logind session check would look at the wrong session")
        if "Active=yes" not in state or "Seat=" in state:
            raise Failure(f"The graphical session isn't the seat's active one: {state}")
        # Super+N from each side of the Group and from inside it.
        for n in (1, 2, 3, 4, 2, 1, 3, 4, 1):
            self.key(n)
        self.shot("key-talk") if self.key(2) else None
        self.key(1)
        # Ten swipes or more each way, of each kind, past both ends, and short ones that stay.
        current = 0
        plan = []
        for cycle in ("normal", "flick", "slow", "half"):
            plan += [("right", cycle)] * 4 + [("left", cycle)] * 4
        plan += [("right", "short"), ("right", "normal"), ("left", "short"), ("right", "short"), ("left", "normal")]
        for direction, kind in plan:
            current = self.swipe(direction, kind, current)
            if current == 1 and kind == "normal" and not (self.out / "swipe-talk.png").exists():
                self.shot("swipe-talk")
        # Two swipes in quick succession: the second starts from where the first lands.
        self.key(1)
        self.check("two quick swipes right", 2, lambda: (self.devices.swipe(3, -1600, 0), time.sleep(0.15),
                                                         self.devices.swipe(3, -1600, 0)))
        # Three flicks back to back: the later ones begin while a landing runs.
        self.key(1)
        flick = SWIPES["flick"]
        self.check("three flicks right back to back", 3,
                   lambda: [self.devices.swipe(3, -flick["dx"], 0, steps=flick["steps"], pause_ms=flick["pause_ms"])
                            for _ in range(3)])

    # --- from a Layer ---------------------------------------------------------------------------------------------
    def run_layer(self):
        """A Layer over Figma, focused: a swipe moves from the place beneath it, and a short one keeps it."""
        self.key(1)
        self.layer = self.open("layer")
        self.spaces("make-layer")
        wait_for(lambda: next(w for w in read("windows") if w["id"] == self.layer).get("is_floating"), "the Layer")
        time.sleep(1)
        self.row_at = ROW_UNDER_LAYER
        # The last: the Layer raised as soon as Super+3 has focused the browser, from Figma. Niri records a window's
        # focus for its window switcher only once the window has held it for 750 ms, so its record still says Figma.
        for how, kind, start, expected, keep in (("flick", "flick", 0, 1, False), ("half", "half", 0, 1, False),
                                                 ("short", "short", 0, 0, True),
                                                 ("flick, raised at once", "flick", 2, 3, False)):
            if how.endswith("at once"):
                self.key(1)
                time.sleep(1)  # Figma holds focus long enough for Niri to record it: Niri's record now says Figma
                target = self.places[start][1][0]
                self.devices.keys("super", str(start + 1))
                wait_for(lambda: self.focused() == target, "Super+3's focus", step=0.005)
                niri("action", "focus-window", "--id", self.layer)
            else:
                self.key(start + 1)
                niri("action", "focus-window", "--id", self.layer)
                time.sleep(0.5)
            spec = SWIPES[kind]
            self.check(f"swipe right {how} from a Layer", expected, keep_layer=keep,
                       act=lambda: self.devices.swipe(3, -spec["dx"], 0, steps=spec["steps"], pause_ms=spec["pause_ms"]))
            if how == "flick" and not (self.out / "layer-talk.png").exists():
                self.shot("layer-talk")
        niri("action", "close-window", "--id", self.layer)
        self.layer = None
        self.row_at = ROW
        time.sleep(1)

    # --- two displays -------------------------------------------------------------------------------------------
    def second_display(self, on):
        subprocess.run(["sudo", "-n", "tee", f"/sys/class/drm/card1-{SECOND}/status"], input=("on" if on else "off") + "\n",
                       text=True, stdout=subprocess.DEVNULL, check=True, timeout=10)
        subprocess.run(["sudo", "-n", "udevadm", "trigger", "--action=change", "/sys/class/drm/card1"], check=True, timeout=10)
        wait_for(lambda: (SECOND in read("outputs") and bool(read("outputs")[SECOND].get("logical"))) == on,
                 f"{SECOND} to turn {'on' if on else 'off'}", timeout=15)
        self.second_on = on

    def swipe_on(self, pointer, at, kind):
        """A swipe right with the pointer in the middle of the display ``at`` (its logical rectangle), once the focus
        and both displays' rows are still: (focused window, the first display's row, the second's colour counts, the
        second's width, ms from the fingers lifting, ms the swipe took)."""
        pointer.move((at["x"] + at["width"] // 2, at["y"] + at["height"] // 2))
        time.sleep(0.5)
        spec = SWIPES[kind]
        lifted = time.monotonic()
        self.devices.swipe(3, -spec["dx"], 0, steps=spec["steps"], pause_ms=spec["pause_ms"])
        act_ms = round(1000 * (time.monotonic() - lifted))
        lifted = time.monotonic()
        begun, last, since = time.monotonic(), None, time.monotonic()
        while True:
            now = time.monotonic()
            current = (self.focused(), self.row(), self.row(SECOND))
            if current != last:
                last, since = current, now
            elif now - since >= SETTLED or now - begun > SETTLE_LIMIT:
                break
        focused, main_row, second_row = last
        shown = {}
        for colour in second_row:
            if colour:
                shown[colour] = shown.get(colour, 0) + 1
        return focused, main_row, shown, len(second_row), round(1000 * (since - lifted)), act_ms

    def make_layer(self, name, workspace=None):
        ident = self.open(name, workspace)
        self.spaces("make-layer")
        wait_for(lambda: next(w for w in read("windows") if w["id"] == ident).get("is_floating"), name)
        time.sleep(1)
        return ident

    def display_landing(self, landing, ok, known_limit=False):
        landing.update(on_target=ok, whole=ok)
        if known_limit:
            landing["known_limit"] = True
        self.landings.append(landing)
        print(("ok      " if ok else "OFF     ") + ("(known limit) " if known_limit else "") + json.dumps(landing),
              flush=True)
        if not ok and not any(p.name.startswith("off-") for p in self.out.iterdir()):
            subprocess.run(["grim", "-o", SECOND, str(self.out / f"off-{len(self.landings):02d}-second.png")],
                           check=True, timeout=10)
            self.shot(f"off-{len(self.landings):02d}-first")

    def run_layers_on_two_displays(self, pointer, ext, first, second):
        """A Layer with Virtual-2 on. On the focused display, Niri's move beneath it is found (``focus-tiling``): a
        flick lands on the next place, and a half swipe Niri snaps back keeps the Layer; a swipe on Virtual-2 lands
        there and leaves the Layer its display's active window. On the other display, a
        Layer's display never looks moved, so nothing moves there but Niri's own snap (the known limit)."""
        self.row_at = ROW_UNDER_LAYER
        self.key(1)
        self.layer = self.make_layer("layer")
        figma = self.places[0][1][0]
        for how, start, kind, expected, keep in (("flick", 0, "flick", 1, False),
                                                 ("half, snapped back", 2, "half", 2, True)):
            self.key(start + 1)
            niri("action", "focus-window", "--id", self.layer)
            time.sleep(0.5)
            focused, main_row, shown, width, ms, act_ms = self.swipe_on(pointer, first, kind)
            index, whole, seen = self.where((focused, main_row), expected if keep else None)
            ok = index == expected and whole and (focused == self.layer) == keep and shown.get("ext-c", 0) >= 0.95 * width
            self.display_landing({"how": f"swipe right {how} from a Layer on {self.output}, {SECOND} on",
                                  "from": self.places[start][0], "expected": self.places[expected][0],
                                  "landed": self.places[index][0] if index is not None else focused, "ms": ms,
                                  "act_ms": act_ms, "row": shown, "first_display_row": seen}, ok, known_limit=keep)
            if not keep and not (self.out / "layer-two-displays.png").exists():
                self.shot("layer-two-displays")
        # The Layer focused on the first display, the swipe on Virtual-2: Virtual-2 lands on its next app, and the
        # Layer is still its display's active window, over Figma (the probe's focus-tiling took that from it).
        niri("action", "focus-window", "--id", ext["ext-a"])
        self.key(1)
        niri("action", "focus-window", "--id", self.layer)
        time.sleep(0.5)
        focused, main_row, shown, width, ms, act_ms = self.swipe_on(pointer, second, "normal")
        kept = next(w for w in read("workspaces") if w.get("output") == self.output and w.get("is_active"))
        index, whole, seen = self.where((kept.get("active_window_id"), main_row), 0)
        ok = (focused == ext["ext-b"] and shown.get("ext-b", 0) >= 0.95 * width
              and kept.get("active_window_id") == self.layer and index == 0 and whole)
        self.display_landing({"how": f"swipe right normal on {SECOND}, a Layer focused on {self.output}",
                              "from": "ext-a", "expected": "ext-b; the Layer still active over figma",
                              "landed": focused, "first_display_active": kept.get("active_window_id"), "ms": ms,
                              "act_ms": act_ms, "row": shown, "first_display_row": seen}, ok)
        subprocess.run(["grim", "-o", SECOND, str(self.out / "layer-kept-second.png")], check=True, timeout=10)
        self.shot("layer-kept-first")
        niri("action", "close-window", "--id", self.layer)
        self.layer = None
        time.sleep(1)
        # A Layer on Virtual-2, over ext-b, focus back on the first display.
        niri("action", "focus-window", "--id", ext["ext-b"])
        layer_b = self.make_layer("layer-b", self.ext_workspace)
        self.key(1)
        focused, main_row, shown, width, ms, act_ms = self.swipe_on(pointer, second, "normal")
        index, whole, seen = self.where((focused, main_row))
        ok = focused == figma and index == 0 and whole
        self.display_landing({"how": f"swipe right normal on {SECOND} under its Layer", "from": "ext-b",
                              "expected": f"figma kept; {SECOND} left to Niri", "landed": index, "ms": ms,
                              "act_ms": act_ms, "row": shown, "first_display_row": seen}, ok, known_limit=True)
        subprocess.run(["grim", "-o", SECOND, str(self.out / "known-limit-layer-second.png")], check=True, timeout=10)
        niri("action", "close-window", "--id", layer_b)
        self.row_at = ROW
        time.sleep(1)

    def run_displays(self):
        """Focus on the first display, the pointer on the second: the swipe lands on the second, from where it was."""
        self.second_display(True)
        time.sleep(2)
        niri("action", "focus-monitor", SECOND)
        workspaces, windows = read("workspaces"), read("windows")
        empty = [w for w in workspaces if w.get("output") == SECOND
                 and not any(x.get("workspace_id") == w["id"] for x in windows)]
        niri("action", "focus-workspace", empty[-1]["idx"])
        self.ext_workspace = empty[-1]["id"]
        ext = {name: self.open(name, empty[-1]["id"]) for name in ("ext-a", "ext-b", "ext-c")}
        for index, name in enumerate(ext, 1):
            niri("action", "focus-window", "--id", ext[name])
            niri("action", "move-column-to-index", index)
        self.key(1)  # focus back on the first display, Figma
        logical = read("outputs")[SECOND]["logical"]
        first = read("outputs")[self.output]["logical"]
        pointer = Pointer(self.env)
        figma = self.places[0][1][0]
        # (where the pointer is, the place or app it starts from, what it should land on, the swipe, a known limit).
        # On the second display, a swipe Niri moved lands there; one it snapped back, or had no column to move to,
        # moves nothing. On the first, with the second display on, a swipe Niri snapped back stays.
        for on, start, expected, kind, known_limit in (
                (SECOND, "ext-b", "ext-c", "normal", False), (SECOND, "ext-a", "ext-b", "flick", False),
                (SECOND, "ext-a", None, "half", False), (SECOND, "ext-c", None, "normal", False),
                (self.output, 2, 2, "half", True)):
            if on == SECOND:
                niri("action", "focus-window", "--id", ext[start])
                self.key(1)
                at = logical
            else:
                self.key(start + 1)
                at = first
            focused, main_row, shown, second_width, ms, act_ms = self.swipe_on(pointer, at, kind)
            if on == SECOND:
                # The second display shows the app it should, whole; the first still shows Figma, whole.
                showing = expected or start
                index, main_whole, main_seen = self.where((figma, main_row))
                ok = (focused == (ext[expected] if expected else figma)
                      and shown.get(showing, 0) >= 0.95 * second_width
                      and sum(shown.values()) - shown.get(showing, 0) <= SLIVER and index == 0 and main_whole)
                how, landed = f"swipe right {kind} on {SECOND}", next((n for n, i in ext.items() if i == focused), None)
                expected_name = expected or f"{start}, nothing moved"
            else:
                # The first display stays on its place, whole; the second still shows what it did.
                index, main_whole, main_seen = self.where((focused, main_row))
                ok = index == expected and main_whole and shown.get("ext-c", 0) >= 0.95 * second_width
                how, expected_name = f"swipe right {kind} on {self.output}, {SECOND} on", self.places[expected][0]
                landed = self.places[index][0] if index is not None else None
            landing = {"how": how, "from": start if on == SECOND else self.places[start][0], "expected": expected_name,
                       "landed": landed or focused, "whole": ok, "on_target": ok, "ms": ms,
                       "act_ms": act_ms, "row": shown, "first_display_row": main_seen}
            if known_limit:
                landing["known_limit"] = True
            self.landings.append(landing)
            print(("ok      " if ok else "OFF     ") + ("(known limit) " if known_limit else "") + json.dumps(landing),
                  flush=True)
            if known_limit:
                subprocess.run(["grim", "-o", SECOND, str(self.out / "known-limit-second.png")], check=True, timeout=10)
                self.shot("known-limit-first")
            if not (self.out / "second-display.png").exists():
                subprocess.run(["grim", "-o", SECOND, str(self.out / "second-display.png")], check=True, timeout=10)
            if not ok and not any(p.name.startswith("off-") for p in self.out.iterdir()):
                subprocess.run(["grim", "-o", SECOND, str(self.out / f"off-{len(self.landings):02d}-second.png")],
                               check=True, timeout=10)
                self.shot(f"off-{len(self.landings):02d}-first")
        self.run_layers_on_two_displays(pointer, ext, first, logical)
        pointer.park()

    def write_swipe_log(self):
        """The controller's own record of every swipe: direction, start, exit status, travel, and whether it landed
        from where a running landing did."""
        stats = self.controller_stats()
        self.swipes_dropped = stats.get("swipes_dropped")
        print(json.dumps({"controller": {k: stats.get(k) for k in ("swipes", "swipe_failures", "swipes_dropped",
                                                                     "touchpads")},
                          "from_landing": sum(1 for e in stats.get("swipe_log") or [] if e[5:6] == [True]),
                          "queued": sum(1 for e in stats.get("swipe_log") or [] if e[6:7] == [True])}),
              flush=True)
        (self.out / "swipe_log.json").write_text(json.dumps(stats.get("swipe_log"), indent=1))

    def close(self):
        if self.second_on:
            try:
                self.second_display(False)
            except (Failure, subprocess.SubprocessError, OSError) as error:
                print(f"{SECOND} not switched off: {error}", flush=True)
        if self.devices:
            self.devices.close()
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
        for process in self.processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
        if self.shell:
            try:
                os.killpg(self.shell.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.shell.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(self.shell.pid, signal.SIGKILL)
                self.shell.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="swipe-out")
    parser.add_argument("--session", help="run the controller and flow-spaces from this copy of session/")
    parser.add_argument("--layer", action="store_true", help="also swipe from a Layer")
    parser.add_argument("--displays", action="store_true", help=f"also swipe on {SECOND}, with focus on the first")
    args = parser.parse_args()
    original = next(w for w in read("workspaces") if w["is_focused"])
    with IsolatedState("flow-swipe-") as tmp:
        smoke = Smoke(tmp, args.out, args.session)
        try:
            smoke.start_shell()
            smoke.set_up()
            smoke.run()
            if args.layer:
                smoke.run_layer()
            if args.displays:
                smoke.run_displays()
            smoke.write_swipe_log()
        finally:
            smoke.close()
            try:
                niri("action", "focus-workspace", original["idx"])
            except subprocess.CalledProcessError:
                pass
    (Path(args.out) / "landings.json").write_text(json.dumps(smoke.landings, indent=1))
    known = [l for l in smoke.landings if l.get("known_limit")]
    off = [l for l in smoke.landings if not l["on_target"]]
    keys = [l for l in smoke.landings if l["how"].startswith("Super")]
    swipes = [l for l in smoke.landings if not l["how"].startswith("Super")]
    times = sorted(l["ms"] for l in swipes)
    print(json.dumps({"keys": len(keys), "keys_off": sum(not l["on_target"] for l in keys),
                      "swipes_right": sum(" right" in l["how"] for l in swipes),
                      "swipes_left": sum(" left" in l["how"] for l in swipes),
                      "swipes_off": len([l for l in off if l in swipes]),
                      "known_limit_as_described": [l["on_target"] for l in known],
                      "landing_ms_median": times[len(times) // 2] if times else None,
                      "landing_ms_max": times[-1] if times else None}), flush=True)
    if off:
        print(f"FAIL: {len(off)} landings off target", flush=True)
        return 1
    if smoke.swipes_dropped:
        print(f"FAIL: the controller dropped {smoke.swipes_dropped} swipes that waited on a landing", flush=True)
        return 1
    print("PASS: every landing on target", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
