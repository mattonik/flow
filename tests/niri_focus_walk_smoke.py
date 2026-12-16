#!/usr/bin/env python3
r"""Keyboard focus and screen-reader semantics of a development shell's keyboard surfaces.

Desk, Overview, search, the Spaces switcher, Quick settings and Notifications are opened in turn. On each, Tab and
Shift+Tab walk every enabled control and the test checks that:
- every enabled control is reached, each Tab and Shift+Tab landing on the next control in reading order
  (a switcher card's controls as one block, and in it a Group card's app columns, each a block) that is enabled at
  that moment;
- the focus ring is drawn around the focused control in the ``focus`` token and around no other
  (screenshot pixels, sampled where the ring belongs: 3 px outside a button, 1 px inside an island
  capsule, 1 px outside a switch's indicator, 4 px around a slider's handle, at a text field's edge, and
  around a panel row as the shell reports it);
- Return and keypad Enter activate the focused control;
- Escape closes the surface and keystrokes reach the app again, and none reached it while the surface
  was open.

Over AT-SPI it checks, on every visible surface, that each button and switch has a name containing
the text it shows (WCAG 2.5.3), that selected controls are described as "Current" and buttons whose
panel is showing as "Open", and that activity chips are progress bars. Every other button it exposes
(Overview's cards, search results, the home indicator) must have a name. Accessibility is switched on
the way a screen reader does it (``org.a11y.Status.IsEnabled``), not forced in Qt.

The guest's windows: the test's own Foot window (it types into it), and six more Foot windows, two of
them stacked in one column, so the switcher has more cards than fit and one with several members.
Eight notifications overflow the Notifications panel.

Run it with ``tests/run_focus_walk_smoke.sh`` inside a Niri session where Flow is installed, with
``wtype``, ``grim`` and ``foot`` on PATH and the installed shell stopped (``systemctl --user stop
flow-shell``: its surfaces would cover these). The runner takes a Python with pyatspi and PyGObject from
the installed ``flow-appmenu`` wrapper, and puts ``flow-spaces`` and ``flow-search`` wrappers for this
checkout's ``session/`` first on PATH (an older installed ``flow-search`` opens fuzzel instead of
answering). The session bus must be able to start the AT-SPI bus (``org.a11y.Bus``), as the Flow module
provides.

It works on the focused output's empty workspace and focuses the original workspace again afterward.
The shell runs with its own ``XDG_RUNTIME_DIR``, state and configuration, so real settings, activities
and Flow state are never touched; real state files are checksummed, also when the test fails. Its
windows are closed. Screenshots are taken with grim, which leaves the clipboard alone; a ring check that
fails keeps its screenshot in a new temporary directory and names it.
"""

import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import uuid
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pointer import Pointer  # noqa: E402

CODE = Path(__file__).resolve().parents[1] / "session"
CONTROL_ROLES = ()  # AT-SPI roles of controls, set once pyatspi is imported
# Where each kind of control draws its 2 px ring, from its edge (or a switch's indicator's): the design,
# held here so a shell that moved its rings would fail rather than be sampled where it put them.
RING_INSET = {"button": -3, "glyph": -3, "capsule": 1, "switch": -1, "field": 0, "slider": -4,
              "row": 0}  # a system panel's row: the shell reports the ring's own rectangle (13 px out at the sides)
# Every enabled control Tab must reach, except these, by surface and text: Overview's half-off-screen rails,
# which are for a pointer or a finger (the tools hold the same ← →). They must stay out of the Tab order.
POINTER_ONLY = {("overview", "‹"), ("overview", "›")}
# Foot windows besides the test's own; two share a column, so the switcher shows this many cards.
SPACES = 6
NOTIFICATIONS = 8
# ADR-0025 rule 1's stacks, written out again here rather than read from the shell: the check below must not take
# the shell's word for which surface is covered.
STACKS = {"desk": ["search", "shortcuts", "quick", "notifications"], "island": ["quick", "notifications", "search", "appmenu"]}


def keyboard_owner(flags):
    """Which surface should have the keyboard, from the shell's own open flags (the ``surfaces`` IPC call) and STACKS:
    the one shown that nothing stacked on it covers. Overview waiting for its snapshot, and the app menu waiting for
    its answer, are not shown yet; the Island opened at the edge asks for no keys. Returns the names, so more than one
    is itself a fault."""
    shown = {"desk": flags["desk"], "overview": flags["overview"], "search": flags["search"], "switcher": flags["switcher"],
             "quick": flags["quick"], "notifications": flags["notifications"], "shortcuts": flags["shortcuts"],
             "appmenu": flags["appmenu"], "island": flags["island"] and flags.get("island_by") != "edge"}
    covered = lambda name: any(shown.get(over) for over in STACKS.get(name, []))
    return sorted(name for name, on in shown.items() if on and not covered(name))


def registry_problems(registry, layers, flags):
    """ADR-0025 rule 7: Niri's layer surfaces against what the shell's flags say. Every layer that asks for the
    keyboard is a FloeSurface's; exactly the surface keyboard_owner names has it (in the registry and in Niri), and no
    other; a surface that is not shown has no layer. Returns what is wrong."""
    problems, surfaces = [], registry["surfaces"]
    namespaces = {s["namespace"] for s in surfaces}
    for layer in layers:
        if layer["keyboard_interactivity"] != "None" and layer["namespace"] not in namespaces:
            problems.append(f"the layer {layer['namespace']!r} asks Niri for the keyboard "
                            f"({layer['keyboard_interactivity']}) and is not a FloeSurface")
    owner = keyboard_owner(flags)
    if len(owner) > 1:
        problems.append(f"{len(owner)} surfaces are open and uncovered at once: {owner}")
    holders = sorted(s["name"] for s in surfaces if s["keyboard"] != "none")
    if holders != owner:
        problems.append(f"the shell gives the keyboard to {holders or 'nothing'}, and its flags say {owner or 'nothing'}")
    by_niri = sorted(layer["namespace"] for layer in layers if layer["keyboard_interactivity"] != "None")
    wanted = sorted(s["namespace"] for s in surfaces if s["name"] in owner)
    if by_niri != wanted:
        problems.append(f"Niri gives the keyboard to {by_niri or 'nothing'}, not {wanted or 'nothing'}")
    for namespace in sorted(namespaces):
        if not any(s["visible"] for s in surfaces if s["namespace"] == namespace):
            mapped = [layer for layer in layers if layer["namespace"] == namespace]
            if mapped:
                problems.append(f"{namespace} is not shown but Niri still has its layer ({mapped[0]['keyboard_interactivity']})")
    return problems


def niri(*args):
    return subprocess.check_output(["niri", "msg", *map(str, args)], text=True, timeout=10)


def read(kind):
    return json.loads(niri("-j", kind))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def wait_for(test, label, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def png_pixels(path):
    """RGB(A) rows of an 8-bit, non-interlaced PNG, as grim writes them; no imaging library needed."""
    data = path.read_bytes()
    pos, idat = 8, []
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
    if depth != 8 or color not in (2, 6) or interlace:
        raise RuntimeError(f"Unexpected screenshot format: depth {depth}, colour type {color}")
    bpp = 4 if color == 6 else 3
    stride = width * bpp
    raw = zlib.decompress(b"".join(idat))
    rows, prev = [], bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind, line = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if kind == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif kind == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, prev))
        elif kind == 3:
            for i in range(stride):
                line[i] = (line[i] + ((line[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif kind == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b, c = prev[i], prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    return width, height, bpp, rows


def ring_drawn(shot, control, at, screen_width, focus):
    """Whether the 2 px ring is in the focus colour on all four sides, where the design puts it. Returns True,
    or the sides found when only some are."""
    width, height, bpp, rows = shot
    scale = width / screen_width
    x, y, w, h, _ = control["ring"]
    inset = RING_INSET[control["kind"]]
    x, y = x + at[0], y + at[1]

    def matches(px, py):
        if not (0 <= px < width and 0 <= py < height):
            return False
        pixel = rows[py][px * bpp:px * bpp + 3]
        return max(abs(a - b) for a, b in zip(pixel, focus)) <= 28

    def across(lo, hi):
        """The pixels whose centres fall inside the ring's 2 px, from lo to hi + 1 (logical px). At a
        half-pixel position the ring spans three antialiased pixels, and only the middle one has the focus
        colour itself."""
        start, end = lo * scale, (hi + 1) * scale
        return [p for p in range(int(start) - 1, int(end) + 2) if start < p + 0.5 < end]

    def hit_row(px, lo, hi):
        return any(matches(int(px * scale), py) for py in across(lo, hi))

    def hit_column(py, lo, hi):
        return any(matches(px, int(py * scale)) for px in across(lo, hi))

    along = range(-3, 4)
    per_side = [
        [hit_row(x + w / 2 + d, y + inset, y + inset + 1) for d in along],                    # top
        [hit_row(x + w / 2 + d, y + h - inset - 2, y + h - inset - 1) for d in along],        # bottom
        [hit_column(y + h / 2 + d, x + inset, x + inset + 1) for d in along],                 # left
        [hit_column(y + h / 2 + d, x + w - inset - 2, x + w - inset - 1) for d in along],     # right
    ]
    found = [sum(side) >= len(side) / 2 for side in per_side]
    return all(found) or (any(found) and dict(zip(("top", "bottom", "left", "right"), found)))


def other_shells(own=None):
    """Flow shells running besides the test's own: their surfaces would cover the ones under test."""
    lines = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.splitlines()
    return "; ".join(line for line in lines if "shell.qml" in line and line.split()[0] != str(own))


def focus_token():
    """The dark appearance's focus colour, from the generated theme the shell itself uses. Since ADR-0024 it is the
    accent's: the default swatch's dark colour, as the test's own state chooses no accent."""
    theme = (CODE / "FloeTheme.qml").read_text()
    if "readonly property color focus: light ? swatch.light : swatch.dark" not in theme:
        raise RuntimeError("FloeTheme.qml's focus is no longer the accent swatch's: read it the new way")
    default = re.search(r'property string accentName: "([a-z-]+)"', theme).group(1)
    match = re.search(r'"' + re.escape(default) + r'": \{ label: "[^"]+", dark: "#([0-9A-Fa-f]{6})"', theme)
    if not match:
        raise RuntimeError(f"No dark colour for the default accent {default!r} in FloeTheme.qml")
    return tuple(int(match.group(1)[i:i + 2], 16) for i in (0, 2, 4))


def rows_of(items, box):
    """Rows from top to bottom, each left to right: an item joins a row its vertical centre falls in."""
    rows = []
    for item in sorted(items, key=lambda i: (box(i)[1], box(i)[0])):
        x, y, w, h = box(item)
        for row in rows:
            if row["top"] <= y + h / 2 <= row["bottom"]:
                row["items"].append(item)
                break
        else:
            rows.append({"top": y, "bottom": y + h, "items": [item]})
    return [i for row in rows for i in sorted(row["items"], key=lambda i: box(i)[0])]


def blocks_of(control):
    """The nested blocks a control is read in, outermost first: its scrolling views (``views``), then its reading
    groups (``groups``: a switcher card, then an app's column in a Group card). Without ``groups``, its ``card``."""
    groups = control.get("groups")
    if groups is None:
        groups = [control["card"]] if control.get("card") else []
    return [tuple(v) for v in control.get("views") or []] + [tuple(g) for g in groups]


def reading_order(controls, depth=0):
    """Controls in reading order. A block's controls are read together, in the block's place: a card's, an app's
    column's in a Group card (its ↑ ↓ × below it), and a scrolling view's (``blocks_of``, outermost first). A view is
    read where it is, its controls where they are in it. Their positions all move together as it scrolls, so the order
    does not depend on the scroll, as Qt's Tab order does not. A control's whole rectangle, read with the window's, put
    a Desk button scrolled up behind the Island's row into that row. Not handled: a card that holds a scrolling view
    (none does today) would be read as two blocks, its view's and the rest of its own."""
    blocks = {}
    for c in controls:
        path = blocks_of(c)
        key = ("block",) + path[depth] if len(path) > depth else ("alone", id(c))
        blocks.setdefault(key, []).append(c)
    units = []
    for key, members in blocks.items():
        if key[0] == "block":
            units.append((key[1:], reading_order(members, depth + 1)))
        else:
            units.append((tuple(members[0]["start"]), members))
    return [c for _, members in rows_of(units, lambda u: u[0]) for c in members]


def check_columns(listed, apps=3):
    """The blocks the shell declares inside the switcher's cards (``groups`` past the card) are a Group card's app
    columns, so the walk's order is not the shell's say. Each holds one app button, then only its move and remove
    buttons, under it and no wider. The Group's ``apps`` apps have one each, side by side, inside their card, further
    apart than the buttons inside one column (by 3 times), so each app's buttons read as its own. With ``apps=0`` (a
    stacked card's apps, read along its row) there are none. Raises RuntimeError."""
    columns = {}
    for c in listed:
        if len(c["groups"]) > 2:
            raise RuntimeError(f"switcher: {c['text']!r} is in a block that is not an app's column in a card: {c['groups']}")
        if len(c["groups"]) == 2:
            columns.setdefault(tuple(c["groups"][1]), []).append(c)
    if len(columns) != apps:
        raise RuntimeError(f"switcher: {len(columns)} app columns in its cards, not {apps}")
    if not columns:
        return

    def inside(inner, outer):
        x, y, w, h = inner
        ox, oy, ow, oh = outer
        return ox - 0.5 <= x and oy - 0.5 <= y and x + w <= ox + ow + 0.5 and y + h <= oy + oh + 0.5

    inner_gap = 0
    for box, members in columns.items():
        app, *below = rows_of(members, lambda c: c["rect"])
        x, y, w, h = app["rect"]
        under = lambda c: c["rect"][1] >= y + h and x <= c["rect"][0] and c["rect"][0] + c["rect"][2] <= x + w
        if (app["kind"] != "button" or not app["text"] or not below
                or any(c["kind"] != "glyph" or c["text"] not in ("↑", "↓", "‹", "›", "×") or not under(c) for c in below)):
            raise RuntimeError(f"switcher: the column at {box} is not an app with its move buttons under it: "
                               f"{[(c['kind'], c['text'], c['rect']) for c in members]}")
        card = members[0]["groups"][0]
        if not inside(box, card) or any(not inside(c["rect"], box) for c in members):
            raise RuntimeError(f"switcher: the column at {box} is not inside its card {card}: "
                               f"{[(c['text'], c['rect']) for c in members]}")
        buttons = sorted((c["rect"] for c in below), key=lambda r: r[0])
        inner_gap = max([inner_gap] + [b[0] - (a[0] + a[2]) for a, b in zip(buttons, buttons[1:])])
    if len({box[1] for box in columns}) != 1:
        raise RuntimeError(f"switcher: the Group's app columns are not side by side: {list(columns)}")
    boxes = sorted(columns, key=lambda b: b[0])
    gaps = [b[0] - (a[0] + a[2]) for a, b in zip(boxes, boxes[1:])]
    if min(gaps) + 0.5 < 3 * inner_gap:
        raise RuntimeError(f"switcher: the Group's app columns are {min(gaps)} px apart, not 3 times the {inner_gap} px "
                           f"between the buttons in one, so their buttons do not read as each app's own: {boxes}")


def cycle_of(listed):
    """The walk's expected order: indices into the shell's controls (``controls()``), in reading order. A panel's
    title bar is read last (``tail``, ADR-0025 rule 4): its rows first, then its tools and Close."""
    marked = [dict(c, start=c["rect"], at=i) for i, c in enumerate(listed)]
    return [c["at"] for part in (False, True) for c in reading_order([c for c in marked if bool(c.get("tail")) == part])]


def normal(text):
    return " ".join(re.findall(r"[\w%]+", text.casefold()))


def contains(name, label):
    """WCAG 2.5.3: the visible text is in the name (case, spacing and punctuation aside), starting at a word,
    so "Pin" is not found in "Unpin". A label the shell cuts short ("Move to Built-in Displa") still matches."""
    return bool(normal(label)) and re.search(r"(?:^| )" + re.escape(normal(label)), normal(name)) is not None


def run(shell, bus, steps, problems):
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Gio, GLib
    import pyatspi
    global CONTROL_ROLES
    CONTROL_ROLES = (pyatspi.ROLE_PUSH_BUTTON, pyatspi.ROLE_CHECK_BOX, pyatspi.ROLE_TOGGLE_BUTTON, pyatspi.ROLE_SWITCH,
                     pyatspi.ROLE_TEXT, pyatspi.ROLE_ENTRY, pyatspi.ROLE_SLIDER)

    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    original_workspace = next(w for w in read("workspaces") if w["is_focused"])
    output = next(o for o in read("outputs").values() if o.get("logical") and o["name"] == original_workspace["output"])
    screen = output["logical"]
    focus = focus_token()
    token = uuid.uuid4().hex[:8]
    app_id = f"flow-focus-{token}"
    session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    processes, primer, shot_number, last_shot = [], itertools.cycle(["Shift_L", "Control_L"]), itertools.count(1), [None]

    with tempfile.TemporaryDirectory(prefix="flow-focus-walk-") as tmp:
        tmp = Path(tmp)
        runtime, state, config, shots = (tmp / name for name in ("runtime", "state", "config", "shots"))
        runtime.mkdir(mode=0o700)
        for path in (state, config, shots):
            path.mkdir()
        # Reduced motion: every surface is drawn at rest when it is captured.
        (config / "floe-appearance.ini").write_text("[General]\nreduceMotion=true\n")
        (config / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")  # automatic recovery is on by default; not this smoke's subject
        (runtime / "flow-activities.json").write_text(json.dumps({"version": 1, "activities": [
            {"id": "a1", "owner": "Photos", "title": "Copy photos", "progress": 0.4, "detail": ""}]}))
        sink = tmp / "sink"
        sink.write_text("")
        env = dict(os.environ, XDG_STATE_HOME=str(state), XDG_CONFIG_HOME=str(config), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   PIPEWIRE_RUNTIME_DIR=str(real_runtime))
        env.pop("QT_LINUX_ACCESSIBILITY_ALWAYS_ON", None)

        def ipc(*args):
            return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *args], env=env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()

        def controls(surface=None):
            found = json.loads(ipc("controls") or "[]")
            return [c for c in found if surface is None or c["surface"] == surface]

        def key(*args):
            """Type with wtype. Niri does not resend a virtual keymap equal to the last one, so a client that
            got focus since would read the keys with the physical keymap (Tab as Escape). A lone modifier,
            Shift and Control in turn, makes each call's keymap differ from the one before."""
            subprocess.run(["wtype", "-k", next(primer), *args], check=True, timeout=10)
            time.sleep(0.12)

        def typed():
            return sink.read_text(errors="replace")

        def windows_of(prefix):
            return [w for w in read("windows") if (w.get("app_id") or "").startswith(prefix)]

        def shell_app():
            desktop = pyatspi.Registry.getDesktop(0)
            for i in range(desktop.childCount):
                app = desktop.getChildAtIndex(i)
                if app is not None and app.get_process_id() == shell_process.pid:
                    return app
            return None

        def frame_of(size):
            """The AT-SPI window of a surface, by its size (or a function giving it, read again at each try: a panel that
            grows as NetworkManager's devices load reports its size twice); it can show a moment after the shell reports it.
            A window with no control in it is not a surface's: the screen's catcher (ADR-0025 rule 2) is as big as Desk."""
            def find():
                want = size() if callable(size) else size
                app = shell_app()
                if app is None:
                    raise RuntimeError("The development shell left the AT-SPI bus")
                app.clear_cache()
                for i in range(app.childCount):
                    frame = app.getChildAtIndex(i)
                    extents = frame.queryComponent().getExtents(pyatspi.WINDOW_COORDS)
                    if (frame.getState().contains(pyatspi.STATE_SHOWING) and [extents.width, extents.height] == [round(v) for v in want]
                            and any(n.getRole() in CONTROL_ROLES for n in nodes(frame))):
                        return frame
                return None
            def seen():
                app = shell_app()
                return [(app.getChildAtIndex(i).queryComponent().getExtents(pyatspi.WINDOW_COORDS).width,
                         app.getChildAtIndex(i).queryComponent().getExtents(pyatspi.WINDOW_COORDS).height,
                         app.getChildAtIndex(i).getState().contains(pyatspi.STATE_SHOWING)) for i in range(app.childCount)] if app else []
            return wait_for(find, lambda: f"a showing AT-SPI window of size {size} (windows: {seen()})", timeout=5)

        def nodes(node):
            """Visible descendants. Qt exposes only controls in view: one scrolled away has no object."""
            for i in range(node.childCount):
                child = node.getChildAtIndex(i)
                if child is not None and child.getState().contains(pyatspi.STATE_VISIBLE):
                    yield child
                    yield from nodes(child)

        def rect(node):
            e = node.queryComponent().getExtents(pyatspi.WINDOW_COORDS)
            return [e.x, e.y, e.width, e.height]

        def matched(surface):
            """The surface's controls in the shell's order, each with the AT-SPI object at its place (None for
            a control scrolled out of view, which the walk checks when it takes focus)."""
            listed = controls(surface)
            if not listed:
                return None, []
            frame = frame_of(listed[0]["window"])
            objects = [n for n in nodes(frame) if n.getRole() in CONTROL_ROLES]
            width, height = listed[0]["window"]
            for control in listed:
                x, y, w, h = control["rect"]
                if (surface, control["text"]) in POINTER_ONLY:
                    # Hidden from screen readers too, who have the tools' ← →: nothing may sit at its place.
                    if any(all(abs(a - b) <= 1 for a, b in zip(rect(o), control["rect"])) for o in objects):
                        note(f"{surface}: the pointer-only {control['text']!r} is exposed to screen readers")
                    control["node"] = None
                    continue
                near = [o for o in objects if all(abs(a - b) <= 1 for a, b in zip(rect(o), control["rect"]))]
                in_view = x >= 0 and y >= 0 and x + w <= width and y + h <= height
                if len(near) > 1 or (in_view and not near):
                    raise RuntimeError(f"{surface}: {len(near)} AT-SPI objects at {control['rect']} for {control['text']!r}; "
                                       f"AT-SPI has {[(o.name, rect(o)) for o in objects]}")
                control["node"] = near[0] if near else None
            # Buttons that are not shell controls (Overview's cards, search results) still need a name.
            paired = [c["node"].path for c in listed if c["node"] is not None]
            for extra in (o for o in objects if o.path not in paired):
                if not (extra.name or "").strip():
                    note(f"{surface}: an unnamed {extra.getRoleName()} at {rect(extra)}")
            return frame, listed

        def focused(frame):
            frame.clear_cache()
            hits = [n for n in nodes(frame) if n.getState().contains(pyatspi.STATE_FOCUSED)]
            if len(hits) > 1:
                raise RuntimeError(f"{len(hits)} objects report focus at once: {[(n.name, rect(n)) for n in hits]}")
            return hits[0] if hits else None

        def focused_index(surface, frame):
            """Which of the surface's controls (by place in the shell's list) AT-SPI reports as focused."""
            node = focused(frame)
            listed = controls(surface)
            if node is None:
                return None, None, listed
            here = [i for i, c in enumerate(listed) if all(abs(a - b) <= 1 for a, b in zip(rect(node), c["rect"]))]
            if len(here) != 1:
                raise RuntimeError(f"{surface}: focus is on {node.name!r} at {rect(node)}, not on one of its controls")
            return here[0], node, listed

        def origin(control):
            """Where a control's surface sits on screen, from the layer's anchors and margins as the shell reports
            them: anchored to an edge it keeps its margin there, anchored to neither side it is centred."""
            (top, bottom, left, right), (mt, mb, ml, mr) = control["place"]["anchors"], control["place"]["margins"]
            w, h = control["window"]
            x = ml if left else screen["width"] - w - mr if right else (screen["width"] - w) // 2
            y = mt if top else screen["height"] - h - mb if bottom else (screen["height"] - h) // 2
            return x, y

        def screenshot():
            path = shots / f"{next(shot_number):03}.png"
            last_shot[0] = path
            subprocess.run(["grim", "-o", output["name"], str(path)], check=True, timeout=20)
            return png_pixels(path)


        def check_rings(surface, index, listed, shot):
            """The focused control, and only it, has its ring drawn (where the shell has it now, scrolled or not)."""
            at = origin(listed[0])
            for i in range(len(listed)):
                if listed[i]["ring"][4] != RING_INSET[listed[i]["kind"]]:
                    raise RuntimeError(f"{surface}: {listed[i]['text']!r} draws its ring at {listed[i]['ring'][4]} px, "
                                       f"not {RING_INSET[listed[i]['kind']]}")
                drawn = ring_drawn(shot, listed[i], at, screen["width"], focus)
                if (drawn is True) != (i == index):
                    kept = Path(tempfile.mkdtemp(prefix="flow-focus-walk-failure-")) / "screenshot.png"
                    shutil.copy(last_shot[0], kept)
                    partly = f" (sides found: {drawn})" if isinstance(drawn, dict) else ""
                    others = other_shells(shell_process.pid)
                    partly += f"; another shell started meanwhile and may cover it: {others}" if others else ""
                    raise RuntimeError(f"{surface}: {listed[i]['text']!r} {'has a' if drawn is True else 'has no whole'} "
                                       f"focus ring while {'focused' if i == index else 'not focused'}{partly}, "
                                       f"ring at {listed[i]['ring']} in a {listed[i]['window']} window; see {kept}")

        def note(problem):
            if problem not in problems:
                problems.append(problem)

        def check_control(surface, c, node):
            """WCAG 2.5.3 and state: a name that holds the visible text, "Current" or "Open" when it applies.
            Failures are collected, so one run names them all."""
            name, description = node.name or "", node.description or ""
            problem = None
            if not name.strip():
                problem = f"a {c['kind']} at {c['rect']} has no accessible name"
            elif c["kind"] == "field":
                problem = None
            # A control that shows no text (an accent swatch, a colour) has no label for its name to hold: it is named above.
            elif not c["icon"] and c["text"] and not any(c["text"] in shown for shown in c["words"]):
                problem = f"{name!r} does not show its text {c['text']!r} ({c['words']})"
            elif not c["icon"] and c["text"] and not contains(name, c["text"]):
                problem = f"accessible name {name!r} does not contain the label {c['text']!r}"
            else:
                # A card's meta line ("Current  ·  Group  ·  2 apps") marks the current choice in words.
                shows_current = any(part.strip() == "Current" for w in c["words"] for part in w.split("·"))
                want = "Current" if c["selected"] or shows_current else "Open" if c["open"] else None
                # The state is the whole description when it applies; otherwise a hint may stand there
                # ("Choose a Wi-Fi network"), but never a state the control is not in.
                if want and description != want or not want and description in ("Current", "Open"):
                    problem = f"{name!r} is described as {description!r}, not {want or 'a hint or nothing'!r}"
            if problem:
                note(f"{surface}: {problem}")

        def walk(surface):
            """Tab round the surface and Shift+Tab back. Each step must land on the next control in reading
            order that is enabled at that moment: a scrolled row of cards enables its "‹" button on the way."""
            frame, listed = matched(surface)
            cycle = cycle_of(listed)
            # The test's own rule, not the shell's focus policy: every enabled control is reached but the
            # pointer-only ones, which must not be.
            reachable = lambda c: c["enabled"] and (surface, c["text"]) not in POINTER_ONLY
            for c in listed:
                if (surface, c["text"]) in POINTER_ONLY and c["tabbable"]:
                    raise RuntimeError(f"{surface}: the pointer-only {c['text']!r} is in the Tab order")
            enabled_at_start = {i for i, c in enumerate(listed) if reachable(c)}
            shape = [(c["text"], c["kind"], c["card"] is not None) for c in listed]
            if len(enabled_at_start) < 2:
                raise RuntimeError(f"{surface}: only {len(enabled_at_start)} enabled controls")
            label = lambda i: "nothing" if i is None else listed[i]["text"] or (listed[i]["node"].name if listed[i]["node"] else f"#{i}")

            def successor(current, now, step):
                at = cycle.index(current) if current is not None else (-1 if step > 0 else 0)
                for k in range(1, len(cycle) + 1):
                    candidate = cycle[(at + step * k) % len(cycle)]
                    if reachable(now[candidate]):
                        return candidate
                raise RuntimeError(f"{surface}: no enabled control")

            def go(keys, step, current, now, name):
                expect = successor(current, now, step)
                key(*keys)
                wait_for(lambda: focused_index(surface, frame)[0] not in (None, current), f"{name} to move focus on {surface}", timeout=3)
                index, node, now = focused_index(surface, frame)
                if [(c["text"], c["kind"], c["card"] is not None) for c in now] != shape:
                    raise RuntimeError(f"{surface}: its controls changed during the walk, so the expected order no longer holds")
                if index != expect:
                    raise RuntimeError(f"{surface}: {name} from {label(current) if current is not None else 'nothing'} "
                                       f"went to {label(index)}, not {label(expect)}, in reading order {[label(i) for i in cycle]}")
                check_control(surface, now[index], node)
                check_rings(surface, index, now, screenshot())
                return index, now

            current, _, now = focused_index(surface, frame)
            check_rings(surface, current, now, screenshot())
            forward = []
            while not forward or forward[-1] != forward[0] or len(forward) == 1:
                if len(forward) > len(cycle) + 1:
                    raise RuntimeError(f"{surface}: Tab never came back to {label(forward[0])}")
                current, now = go(["-k", "Tab"], 1, current, now, "Tab")
                forward.append(current)
            missed = enabled_at_start - set(forward)
            if missed:
                raise RuntimeError(f"{surface}: Tab never reached {[label(i) for i in missed]}")
            back = []
            while not back or back[-1] != forward[-1]:
                if len(back) > len(cycle) + 1:
                    raise RuntimeError(f"{surface}: Shift+Tab never came back to {label(forward[-1])}")
                current, now = go(["-M", "shift", "-k", "Tab", "-m", "shift"], -1, current, now, "Shift+Tab")
                back.append(current)
            steps.append(f"{surface}: Tab and Shift+Tab went round all {len(set(forward))} enabled controls in reading "
                         "order, each with its focus ring and no other")
            return frame

        def switcher_lands(frame, keys, want, name):
            """Press ``keys`` in the switcher; focus must reach a control named ``want…``, with its ring drawn whole (the
            card scrolled into view, where the row has placed it)."""
            if keys:
                key(*keys)
            def where():
                node = focused(frame)
                return node.name if node is not None and node.name.startswith(want) else None
            got = wait_for(where, lambda: f"{name} to focus {want!r} in the switcher (focus is on "
                           f"{getattr(focused(frame), 'name', None)!r})", timeout=3)
            time.sleep(0.3)  # a scroll into view, at Reduce motion off
            index, _, listed = focused_index("switcher", frame)
            check_rings("switcher", index, listed, screenshot())
            return got

        def retitle(window, title):
            """A refresh with a change in it, which rebuilds the switcher's cards: the title of a filler's Foot window,
            set by writing the escape sequence to its terminal."""
            child = subprocess.run(["pgrep", "-P", str(window["pid"])], text=True, stdout=subprocess.PIPE).stdout.split()
            if not child:
                raise RuntimeError(f"No process in the Foot window {window['id']}")
            with open(f"/proc/{child[0]}/fd/1", "w") as tty:
                tty.write(f"\033]2;{title}\007")

        def switcher_arrows(frame):
            """The switcher opens on the current space's card; the arrows, Home and End move between cards, Down into a
            card's apps, Left and Right between them and on to the cards beside, Up back to the card. A refresh that
            rebuilds the cards gives focus back to the one that had it."""
            blocks = {}
            for c in controls("switcher"):
                if c["card"]:
                    blocks.setdefault(tuple(c["card"]), []).append(c)
            cards = [block[0] for block in blocks.values()]
            stacked = [i for i, card in enumerate(cards) if any(re.search(r"\b\d+ apps\b", w) for w in card["words"])]
            if len(cards) < 4 or not stacked or not 0 < stacked[0] < len(cards) - 1:
                raise RuntimeError(f"The switcher needs four cards and a stacked one between others: {[c['words'] for c in cards]}")
            lands = lambda keys, want, name: switcher_lands(frame, keys, want, name)
            card = lambda i: "Switch to " + cards[i]["text"]

            current = [c for c in cards if "Current" in " ".join(c["words"])]
            lands(None, "Switch to " + current[0]["text"], "opening the switcher")
            lands(["-k", "Home"], card(0), "Home")
            lands(["-k", "Right"], card(1), "Right")
            lands(["-k", "Left"], card(0), "Left")
            lands(["-k", "End"], card(-1), "End")
            k = stacked[0]
            lands(["-k", "Home"], card(0), "Home")
            for i in range(1, k + 1):
                lands(["-k", "Right"], card(i), "Right")
            first = lands(["-k", "Down"], "Focus ", "Down into the stacked card")
            second = lands(["-k", "Right"], "Focus ", "Right to its second app")
            if first == second:
                raise RuntimeError(f"Right stayed on {first!r} in the stacked card")
            lands(["-k", "Right"], card(k + 1), "Right from its last app on to the next card")
            lands(["-k", "Left"], card(k), "Left back to the stacked card")
            lands(["-k", "Down"], first, "Down into it again")
            lands(["-k", "Left"], card(k - 1), "Left from its first app on to the card before")
            lands(["-k", "Right"], card(k), "Right")
            lands(["-k", "Down"], first, "Down")
            lands(["-k", "Up"], card(k), "Up back to the card")
            # A refresh with a change rebuilds every card: the far card that had focus gets it back, in view.
            lands(["-k", "End"], card(-1), "End")
            other = next(w for w in fillers if cards[-1]["text"] != w["title"] and w["title"] in [c["text"] for c in cards])
            retitle(other, other["title"] + " renamed")
            wait_for(lambda: any(c["text"] == other["title"] + " renamed" for c in controls("switcher")),
                     lambda: f"the switcher to show {other['title']!r} renamed (a refresh that rebuilds its cards)", timeout=10)
            lands(None, card(-1), "the rebuild")
            retitle(other, other["title"])
            wait_for(lambda: any(c["text"] == other["title"] for c in controls("switcher")), "the title back", timeout=10)
            lands(None, card(-1), "the rebuild back")
            steps.append(f"Spaces switcher: opened on the current card; Home, End, Left and Right moved between {len(cards)} cards, "
                         "Down into a stacked card's apps, Right and Left between them and on to the cards beside, Up back to "
                         "the card, each focus ring whole; a title change rebuilt the cards and the far card kept focus")

        def click_named(surface, frame, name, mouse):
            """Click, with the pointer, the first of the surface's controls whose accessible name starts with ``name``."""
            frame.clear_cache()
            listed = controls(surface)
            for node in nodes(frame):
                if not (node.name or "").startswith(name):
                    continue
                at = rect(node)
                control = next((c for c in listed if all(abs(a - b) <= 1 for a, b in zip(at, c["rect"]))), None)
                if control is not None:
                    x, y = origin(control)
                    mouse.click((screen["x"] + x + at[0] + at[2] // 2, screen["y"] + y + at[1] + at[3] // 2))
                    return node.name
            raise RuntimeError(f"{surface} has no control named {name!r}…")

        def stays(frame, keys, want, name):
            """Press ``keys``; focus stays on a control named ``want…`` (half a second after, nothing moved it)."""
            key(*keys)
            time.sleep(0.5)
            node = focused(frame)
            if node is None or not node.name.startswith(want):
                raise RuntimeError(f"{name} moved focus from {want!r} to {getattr(node, 'name', None)!r}")

        def reopened(surface, ipc_call, marker, expected):
            """Opened again after a close with a control focused, the surface has the keys itself, not that control."""
            ipc(*ipc_call)
            frame = keyboard_on(surface)
            time.sleep(0.3)
            held = focused(frame)
            if held is not None:
                raise RuntimeError(f"{surface} opened again with {held.name!r} focused, which Enter would activate")
            return close_and_type(surface, lambda: key("-k", "Escape"), marker, expected)

        def focus_on(frame, name):
            for _ in range(60):
                node = focused(frame)
                if node is not None and node.name == name:
                    return node
                key("-k", "Tab")
            raise RuntimeError(f"Tab never reached {name!r}")

        def close_and_type(surface, closing, marker, expected):
            """``closing`` shuts the surface; keys then reach the app, and none reached it before."""
            closing()
            wait_for(lambda: not controls(surface), f"{surface} to close")
            time.sleep(0.3)
            key(marker)
            wait_for(lambda: typed().endswith(marker), lambda: f"{marker!r} to reach the app after {surface} closed "
                     f"(it has {typed()!r})", timeout=5)
            if typed() != expected + marker:
                raise RuntimeError(f"Keys leaked to the app while {surface} was open: {typed()!r}")
            if (read("focused-window") or {}).get("app_id") != app_id:
                raise RuntimeError(f"Closing {surface} did not return focus to the app")
            return expected + marker

        def check_semantics(where):
            """Every control in view on every visible surface (the walk checks the scrolled-away ones)."""
            checked = 0
            for surface in sorted({c["surface"] for c in controls()}):
                for c in matched(surface)[1]:
                    if c["node"] is not None:
                        check_control(surface, c, c["node"])
                        checked += 1
            app = shell_app()
            for i in range(app.childCount):
                window = app.getChildAtIndex(i)
                if window is not None and window.getState().contains(pyatspi.STATE_SHOWING):
                    for n in nodes(window):
                        if n.getRole() in CONTROL_ROLES + (pyatspi.ROLE_PROGRESS_BAR,) and not (n.name or "").strip():
                            note(f"an unnamed {n.getRoleName()} at {rect(n)} in a {rect(window)[2:]} window")
            steps.append(f"{where}: checked the names and states of {checked} controls in view")

        def keyboard_on(surface):
            """Wait until the surface's window has keyboard focus: a key sent sooner goes to the app."""
            wait_for(lambda: controls(surface), surface)
            frame = frame_of(lambda: (controls(surface) or [{"window": [0, 0]}])[0]["window"])
            wait_for(lambda: (frame.clear_cache(), frame.getState().contains(pyatspi.STATE_ACTIVE))[1],
                     f"{surface} to take keyboard focus", timeout=5)
            time.sleep(0.3)
            return frame

        def progress_bars(size):
            return [n for n in nodes(frame_of(size)) if n.getRole() == pyatspi.ROLE_PROGRESS_BAR]

        def registry():
            return json.loads(ipc("surface_registry") or "{}")

        def owned(where, want=None):
            """ADR-0025 rule 7 at this moment (registry_problems), once the change has reached Niri; with ``want``, the
            surfaces open are exactly those."""
            flags = lambda: json.loads(ipc("surfaces") or "{}")

            def fine():
                now = registry()
                if want is not None and sorted(now["open"]) != sorted(want):
                    return None
                return now if not registry_problems(now, read("layers"), flags()) else None
            try:
                return wait_for(fine, where, timeout=4)
            except RuntimeError:
                now = registry()
                raise RuntimeError(f"{where}: open {now['open']}" + (f", not {sorted(want)}" if want is not None else "") + "; "
                                   + "; ".join(registry_problems(now, read("layers"), flags())) + f" (layers: {read('layers')})") from None

        def close_all():
            """Escape until nothing is open: a surface stacked on Desk or the Island closes first, then its base."""
            for _ in range(4):
                if not registry()["open"]:
                    return
                key("-k", "Escape")
                time.sleep(0.4)
            raise RuntimeError(f"Escape left {registry()['open']} open")

        def focused_name(frame):
            node = focused(frame)
            return node.name if node is not None else None

        def focus_where(frame, test, label):
            for _ in range(60):
                name = focused_name(frame)
                if name is not None and test(name):
                    return name
                key("-k", "Tab")
            raise RuntimeError(f"Tab never reached {label}")

        def keyboard_ownership(expected):
            """ADR-0025's rule, surface by surface: one open at a time (or a declared stack on Desk or the Island), a
            click away closes it and gives the keys back, Escape closes each (or steps back a page), focus goes back to
            the control that opened a surface on Desk, the arrows move by place, and Niri's layers agree with the
            registry at every step (rule 7)."""
            close_all()
            owned("at rest", [])
            # Rule 1: opening a second surface closes the first, unless it stacks on a base.
            for first, second, want in (("quick", "notifications", ["notifications"]), ("notifications", "search", ["search"]),
                                        ("search", "switcher", ["switcher"]), ("switcher", "shortcuts", ["shortcuts"]),
                                        ("shortcuts", "quick", ["quick"]), ("quick", "overview", ["overview"]),
                                        ("overview", "desk", ["desk"]), ("desk", "search", ["desk", "search"]),
                                        ("desk", "quick", ["desk", "quick"]), ("desk", "shortcuts", ["desk", "shortcuts"]),
                                        ("island", "quick", ["island", "quick"]), ("island", "search", ["island", "search"]),
                                        ("desk", "overview", ["overview"]), ("island", "switcher", ["switcher"]),
                                        ("quick", "island", ["island"])):
                ipc("surface_open", first)
                owned(f"{first} open", [first])
                ipc("surface_open", second)
                owned(f"{second} opened over {first}", want)
                close_all()
                owned(f"after {first} then {second}, Escape", [])
            steps.append("One at a time: 15 pairs, each leaving the second surface open alone or on its base (Desk or the "
                         "Island), the registry and Niri's layers agreeing at each step (rule 7)")

            # Rule 2: a click away, on the work, closes the surface, goes no further, and the app has the keys again.
            pointer = Pointer(env)
            away = (screen["x"] + 40, screen["y"] + 160)  # left of every panel and card, above the switcher's sheet
            for n, surface in enumerate(("quick", "notifications", "search", "switcher", "shortcuts", "island")):
                ipc("surface_open", surface)
                keyboard_on(surface)
                owned(f"{surface} open for a click away", [surface])
                expected = close_and_type(surface, lambda: pointer.click(away), "klmnop"[n], expected)
                owned(f"{surface} closed by a click away", [])
            pointer.park()
            steps.append("Click away: Quick settings, Notifications, Search, the switcher, the sheet and the Island each closed "
                         "on a click on the test's window; the click did not reach it (it reports clicks) and it had the keys again")
            # The top edge while a surface is open: a rest there opens no Island over it, and a press is a click away.
            # Super+B's Island (opened here by the IPC, as its key does) is tried at the edge far to one side: the top
            # middle is its own surface.
            top = (screen["x"] + screen["width"] // 2, screen["y"])
            side = (screen["x"] + 20, screen["y"])
            for n, surface in enumerate(("quick", "shortcuts", "island")):
                at = side if surface == "island" else top
                ipc("surface_open", surface)
                keyboard_on(surface)
                pointer.move(at)
                time.sleep(0.6)
                owned(f"the pointer resting at the top edge with {surface} open", [surface])
                if surface == "island":
                    # The edge is not the Island: Super+B's waits for the pointer to come to the Island itself.
                    pointer.move(away)
                    time.sleep(2.5)
                    owned("Super+B's Island 2.5 s after the pointer touched the top edge and left", ["island"])
                expected = close_and_type(surface, lambda: pointer.click(at), "uvw"[n], expected)
                # The pointer still rests there, on the strip mapped again under it: that is no new rest.
                time.sleep(0.6)
                owned(f"the pointer still at the top edge after a press closed {surface}", [])
                pointer.park()
            steps.append("Top edge: with Quick settings, the sheet and Super+B's Island open, a rest there opened no Island "
                         "(and Super+B's stayed open after the pointer left the edge), and a press closed the surface, went "
                         "no further, and opened no Island while the pointer stayed")
            # A press at the edge far to one side opens the Island with the keys; it stays open while the pointer rests
            # there (the strip stays up over the Island its press opened, and only over that one).
            pointer.click(side)
            wait_for(lambda: "island" in registry()["open"], "a press at the top edge to open the Island")
            time.sleep(2.5)
            owned("the pointer resting at the top edge after its press opened the Island", ["island"])
            by = json.loads(ipc("surfaces") or "{}").get("island_by")
            if by != "press":
                raise RuntimeError(f"The Island a press at the top edge opened closed while the pointer rested there "
                                   f"(the Island open now was opened by {by!r})")
            # A surface opening hides the strip under the pointer: it comes back disarmed once the surface closes.
            ipc("surface_open", "shortcuts")
            keyboard_on("shortcuts")
            owned("the sheet opened over the Island a press opened", ["shortcuts"])
            key("-k", "Escape")
            time.sleep(1.5)
            owned("the pointer still at the top edge 1.5 s after the sheet that hid the strip closed", [])
            pointer.park()
            steps.append("Top edge: a press far to one side opened the Island with the keys, and it stayed open 2.5 s while "
                         "the pointer rested there; the sheet opened over it, and once Escape closed the sheet, the pointer "
                         "still resting there opened no Island")
            # The pointer leaving while the strip is hidden: the strip's disarm lapses, so the next rest opens the Island.
            pointer.click(side)
            wait_for(lambda: "island" in registry()["open"], "a press at the top edge to open the Island")
            ipc("surface_open", "shortcuts")
            keyboard_on("shortcuts")
            pointer.move(away)
            key("-k", "Escape")
            owned("the sheet closed by Escape, the pointer away from the edge", [])
            time.sleep(1.5)
            pointer.move(side)
            wait_for(lambda: "island" in registry()["open"], "a rest at the top edge, after the pointer left it while the "
                     "strip was hidden, to open the Island", timeout=3)
            by = json.loads(ipc("surfaces") or "{}").get("island_by")
            if by != "edge":
                raise RuntimeError(f"A rest at the top edge opened an Island by {by!r}, not by the edge")
            pointer.park()
            wait_for(lambda: not registry()["open"], "the edge's Island to close once the pointer left", timeout=5)
            steps.append("Top edge: with the strip hidden by the sheet, the pointer left the edge; after the sheet closed, "
                         "a rest there opened the Island again")
            # A click on Desk with a panel over it closes the panel only; Desk keeps the keys.
            ipc("toggle")
            desk = keyboard_on("desk")
            ipc("surface_open", "quick")
            keyboard_on("quick")
            pointer.click(away)
            owned("a click on Desk under Quick settings", ["desk"])
            wait_for(lambda: (desk.clear_cache(), desk.getState().contains(pyatspi.STATE_ACTIVE))[1], "Desk to have the keys again", timeout=5)
            steps.append("A click on Desk under Quick settings closed Quick settings only, and Desk had the keys again")
            ipc("surface_open", "notifications")
            keyboard_on("notifications")
            ipc("toggle")
            owned("Desk closed with Notifications over it", [])
            steps.append("Closing Desk closed Notifications stacked over it")

            # Rule 3: focus back to the control on Desk that opened a panel.
            close_all()
            ipc("toggle")
            desk = keyboard_on("desk")
            focus_on(desk, "Quick settings")
            key("-k", "Return")
            owned("Quick settings opened from Desk", ["desk", "quick"])
            keyboard_on("quick")
            key("-k", "Escape")
            owned("Quick settings closed over Desk", ["desk"])
            wait_for(lambda: focused_name(desk) == "Quick settings",
                     lambda: f"focus to go back to Desk's Quick settings (it is on {focused_name(desk)!r})", timeout=4)
            steps.append("Focus return: Escape in Quick settings opened from Desk gave focus back to Desk's Quick settings")
            close_all()

            # Rule 4: Escape steps back a page, then closes; the arrows move by place.
            ipc("quick_open")
            quick = keyboard_on("quick")
            key("-k", "Down")
            first = wait_for(lambda: focused_name(quick), "Down to focus Quick settings' first control", timeout=3)
            index, _, listed = focused_index("quick", quick)
            if listed[index].get("tail"):
                raise RuntimeError(f"Down from nothing went to the title bar's {first!r}, not the first row")
            key("-k", "Down")
            wait_for(lambda: focused_name(quick) not in (None, first), "Down to move focus on", timeout=3)
            below, _, now = focused_index("quick", quick)
            if now[below]["rect"][1] <= listed[index]["rect"][1]:
                raise RuntimeError(f"Down went from {first!r} to {focused_name(quick)!r}, which is not below it")
            key("-k", "Up")
            wait_for(lambda: focused_name(quick) == first, f"Up to go back to {first!r}", timeout=3)
            focus_where(quick, lambda name: name.startswith("Network"), "the Network row")
            key("-k", "Return")
            wait_for(lambda: not any(c["text"] == "Network" for c in controls("quick")), "Return on Network to open its page")
            key("-P", "Escape", "-s", "1200", "-p", "Escape")  # held past the keyboard's repeat delay
            wait_for(lambda: any(c["text"] == "Network" for c in controls("quick")), "Escape to step back from the Network page")
            time.sleep(0.4)
            owned("Escape held on the Network page", ["quick"])
            expected = close_and_type("quick", lambda: key("-k", "Escape"), "r", expected)
            steps.append("Arrows: Down went to Quick settings' first row, Down again to one below it, Up back; Escape held "
                         "1.2 s on the Network page stepped back once and left the panel open, and again closed it")

            # The Island opened at the edge asks for no keys, so typing stays with the app; a click on it gives it the
            # keys, Left and Right move along its row, and Escape closes it.
            pointer.move((screen["x"] + screen["width"] // 2, screen["y"]))
            wait_for(lambda: "island" in registry()["open"], "the pointer at the top edge to open the Island")
            edge = owned("the Island opened at the edge", ["island"])
            if [s["keyboard"] for s in edge["surfaces"] if s["name"] == "island"] != ["none"]:
                raise RuntimeError(f"The Island opened at the edge asks for the keyboard: {edge['surfaces']}")
            key("e")
            wait_for(lambda: typed().endswith("e"), lambda: f"typing to stay with the app under the Island at the edge (it has {typed()!r})", timeout=5)
            expected += "e"
            card = wait_for(lambda: controls("island"), "the Island's controls")[0]
            at = origin(card)
            pointer.click((screen["x"] + at[0] + 3, screen["y"] + at[1] + 6 + (card["window"][1] - 6) // 2))  # its card's margin
            island = keyboard_on("island")
            key("-k", "Right")
            start = wait_for(lambda: focused_name(island), "Right to focus the Island's first control", timeout=3)
            key("-k", "Right")
            wait_for(lambda: focused_name(island) not in (None, start), lambda: f"Right to move along the Island's row from {start!r}", timeout=3)
            key("-k", "Left")
            wait_for(lambda: focused_name(island) == start, f"Left to go back to {start!r}", timeout=3)
            expected = close_and_type("island", lambda: key("-k", "Escape"), "t", expected)
            pointer.park()
            steps.append("Island at the edge: asked for no keys and typing stayed with the app; a click on it gave "
                         "it the keys, Right and Left moved along its row, and Escape closed it")

            # The sheet: Tab round it, and Escape.
            ipc("shortcuts")
            keyboard_on("shortcuts")
            walk("shortcuts")
            expected = close_and_type("shortcuts", lambda: key("-k", "Escape"), "s", expected)
            steps.append("Shortcuts sheet: Escape closed it and keys reached the app again")
            owned("at the end", [])
            return expected

        def foot(app, *command, title=None):
            processes.append(subprocess.Popen(["foot", "--app-id", app, *(["--title", title] if title else []), *command],
                                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            return wait_for(lambda: next((w for w in windows_of(app) if w["app_id"] == app), None), app)

        try:
            # The output's empty workspace, so no other window is in the way; the original is focused again after.
            niri("action", "focus-workspace", max((w for w in read("workspaces") if w["output"] == output["name"]
                                                    and w["active_window_id"] is None), key=lambda w: w["idx"])["idx"])
            # Mouse reporting on (DECSET 1000): a click that reaches the test's window is written to the sink as well,
            # so a click-away that let the click through is caught.
            sink_window = foot(app_id, "sh", "-c", 'printf "\\033[?1000h"; stty -icanon -echo min 1; exec cat > "$1"', "sh", str(sink))
            fillers = [foot(f"{app_id}-{n}", "sleep", "600", title=f"Space {n}") for n in range(2, 2 + SPACES)]
            niri("action", "focus-window", "--id", fillers[1]["id"])
            niri("action", "consume-or-expel-window-left")  # "Space 3" joins "Space 2": a card with two members
            niri("action", "focus-window", "--id", sink_window["id"])
            wait_for(lambda: (read("focused-window") or {}).get("app_id") == app_id, "the test's Foot window to take focus")

            # The first keys may arrive before the shell in Foot has set up its terminal: type until one lands.
            def landed():
                key("0")
                time.sleep(0.3)
                return typed().endswith("0")
            wait_for(landed, lambda: f"keys to reach the test's Foot window (it has {typed()!r})")
            expected = typed()

            # What a screen reader does when it starts: accessibility on, for every app on the bus.
            session_bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                                  GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", True))),
                                  None, Gio.DBusCallFlags.NONE, 5000, None)
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(shell_process)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            # A keymap key() never sends, so its first call's keymap differs from the last one Niri sent, even
            # when an earlier run stopped right after that same first call.
            subprocess.run(["wtype", "-k", "Hyper_L"], check=True, timeout=10)
            wait_for(shell_app, "the shell on the AT-SPI bus")
            ipc("island")  # nothing rests over apps (ADR-0014): open the Island, as Super+B does

            def settled_island():
                # Its size once laid out: its row grows as its parts appear (the position, an activity).
                first = controls("island")
                time.sleep(0.4)
                second = controls("island")
                return second if second and first and second[0]["window"] == first[0]["window"] else None
            island = wait_for(settled_island, "the island, laid out")
            chips = progress_bars(island[0]["window"])
            if len(chips) != 1 or not chips[0].name.startswith("Activity from Photos: Copy photos") or chips[0].description != "40 percent":
                raise RuntimeError(f"The island's activity chip is not one progress bar: {[(c.name, c.description) for c in chips]}")
            check_semantics("work view")

            # Desk: walk, Return opens Settings, walk again with its switches, Return and keypad Enter toggle one.
            ipc("toggle")
            keyboard_on("desk")
            cards = progress_bars(controls("desk")[0]["window"])
            if len(cards) != 2 or any(c.description != "40 percent" for c in cards):
                raise RuntimeError(f"Desk does not show the activity as progress bars: {[(c.name, c.description) for c in cards]}")
            frame = walk("desk")
            focus_on(frame, "Settings")
            key("-k", "Return")
            wait_for(lambda: any(c["kind"] == "switch" for c in controls("desk")), "Return to open Desk settings")
            # Focus stays on Settings, in view, so Return again closes them.
            stays(frame, [], "Settings", "Opening Desk settings")
            index, _, listed = focused_index("desk", frame)
            check_rings("desk", index, listed, screenshot())
            frame = walk("desk")
            check_semantics("Desk with settings")
            motion = focus_on(frame, "Reduce motion: buttons and progress change instantly")
            for name, press, want in (("Return", "Return", False), ("keypad Enter", "KP_Enter", True)):
                key("-k", press)
                wait_for(lambda: (frame.clear_cache(), motion.getState().contains(pyatspi.STATE_CHECKED))[1] == want,
                         f"{name} to toggle Reduce motion")
            steps.append("Desk: Return opened Settings; Return and keypad Enter toggled Reduce motion off and on")
            expected = close_and_type("desk", lambda: key("-k", "Escape"), "1", expected)
            steps.append("Desk: Escape closed it and keys reached the app again; none leaked while it was open")
            expected = reopened("desk", ["toggle"], "d", expected)
            steps.append("Desk, opened again after closing with Reduce motion focused: no control had focus")

            # Overview: Tab goes through the island and the tools; Return on Next space moves the selection.
            ipc("overview")
            wait_for(lambda: ipc("overview_state") == "open" and controls("overview"), "Overview")
            keyboard_on("overview")
            check_semantics("Overview")
            frame = walk("overview")
            before = ipc("overview_selected")
            focus_on(frame, "Next space")
            key("-k", "Return")
            wait_for(lambda: ipc("overview_selected") not in ("", before), "Return on Next space to move the selection")
            expected = close_and_type("overview", lambda: key("-k", "Escape"), "a", expected)
            steps.append("Overview: Return on Next space moved the selection; Escape closed it and keys reached the app")
            # Opened again, Overview has the keys itself, not the control that had focus when it closed (Next space here; the
            # Island's Quick settings after a click): Return chooses the selected space and opens nothing else.
            ipc("overview")
            wait_for(lambda: ipc("overview_state") == "open" and controls("overview"), "Overview, again")
            frame = keyboard_on("overview")
            held = focused(frame)
            if held is not None:
                raise RuntimeError(f"Overview opened with {held.name!r} focused, which Return would activate")
            expected = close_and_type("overview", lambda: key("-k", "Return"), "o", expected)
            if controls("quick") or controls("notifications"):
                raise RuntimeError("Return in Overview opened a panel as well")
            steps.append("Overview, opened again: no control had focus, and Return chose the current space and nothing else")

            # Search: focus starts in its field, which shows a ring; Tab reaches Close.
            ipc("search")
            wait_for(lambda: ipc("search_state") == "open" and controls("search"), "search")
            keyboard_on("search")
            check_semantics("Search")
            walk("search")
            expected = close_and_type("search", lambda: key("-k", "Escape"), "b", expected)
            ipc("search")
            frame = keyboard_on("search")
            focus_on(frame, "Close search")
            expected = close_and_type("search", lambda: key("-k", "Return"), "c", expected)
            steps.append("Search: Escape, and Return on Close, each closed it and returned keys to the app")

            # The switcher with the test's window as the current space ("Current" on its card), then as a Layer
            # (a selected Layer button, and the Layer row's controls). More cards than fit: its row scrolls.
            ipc("switcher")
            wait_for(lambda: any("Current" in " ".join(c["words"]) for c in controls("switcher"))
                     and len({tuple(c["card"]) for c in controls("switcher") if c["card"]}) == SPACES,
                     lambda: f"the switcher with {SPACES} space cards")
            frame = keyboard_on("switcher")
            check_semantics("Spaces switcher")
            check_columns(controls("switcher"), apps=0)  # a stacked card, its apps read along its row
            switcher_arrows(frame)
            walk("switcher")
            expected = close_and_type("switcher", lambda: key("-k", "Escape"), "2", expected)
            # Opened with the last space current, past the first screen of cards: its card has focus, in view.
            niri("action", "focus-window", "--id", fillers[-1]["id"])
            wait_for(lambda: (read("focused-window") or {}).get("id") == fillers[-1]["id"], "the last space to take focus")
            ipc("switcher")
            frame = keyboard_on("switcher")
            switcher_lands(frame, None, "Switch to " + fillers[-1]["title"], "opening the switcher on the last space")
            key("-k", "Escape")
            wait_for(lambda: not controls("switcher"), "the switcher to close")
            niri("action", "focus-window", "--id", sink_window["id"])
            wait_for(lambda: (read("focused-window") or {}).get("app_id") == app_id, "the test's Foot window to take focus again")
            steps.append("Spaces switcher: opened with the last space current, its card focused and in view")
            spaces = subprocess.run(["flow-spaces", "make-layer"], env=env, text=True, stdout=subprocess.PIPE, timeout=60)
            if spaces.returncode or "error" in json.loads(spaces.stdout or "{}"):
                raise RuntimeError(f"flow-spaces make-layer: {spaces.stdout}")
            ipc("switcher")
            wait_for(lambda: any(c["selected"] and not c["card"] for c in controls("switcher")),
                     "the switcher with the Layer selected")
            frame = keyboard_on("switcher")
            switcher_lands(frame, None, "Focus Layer ", "opening the switcher over a Layer")
            switcher_lands(frame, ["-k", "Right"], "Switch to ", "Right from the Layer to the cards")
            switcher_lands(frame, ["-k", "Home"], "Switch to ", "Home")
            steps.append("Spaces switcher with a Layer: opened on the Layer; Right and Home went to the cards")
            check_semantics("Spaces switcher with a Layer")
            frame = walk("switcher")
            focus_on(frame, "Close Spaces switcher")
            expected = close_and_type("switcher", lambda: key("-k", "Return"), "3", expected)
            steps.append("Spaces switcher: Escape, and Return on Close, each closed it and returned keys to the app")
            # A Group card: Tab goes down each app's column (the app, then its own ↑ ↓ ×), then on to the next app's. Its
            # name field keeps the arrows, and Save gives focus back to its rebuilt card.
            # Three apps, so the middle one has both ↑ and ↓, and each has × (a Group of two keeps both its apps).
            niri("action", "focus-window", "--id", fillers[2]["id"])
            niri("action", "consume-or-expel-window-left")  # "Space 4" joins "Space 2" and "Space 3"
            niri("action", "focus-window", "--id", fillers[0]["id"])
            wait_for(lambda: (read("focused-window") or {}).get("id") == fillers[0]["id"], "the stacked space to take focus")
            spaces = subprocess.run(["flow-spaces", "create-group"], env=env, text=True, stdout=subprocess.PIPE, timeout=60)
            if spaces.returncode or "error" in json.loads(spaces.stdout or "{}"):
                raise RuntimeError(f"flow-spaces create-group: {spaces.stdout}")
            ipc("switcher")
            wait_for(lambda: any(c["text"] == "Rename" for c in controls("switcher"))
                     and any(c["text"] in ("↑", "↓") and c["enabled"] for c in controls("switcher")),
                     "the switcher with a Group card, its move buttons enabled")
            keyboard_on("switcher")
            check_semantics("Spaces switcher with a Group")
            check_columns(controls("switcher"))
            frame = walk("switcher")
            for _ in range(80):
                node = focused(frame)
                if node is not None and node.name.startswith("Rename Group "):
                    break
                key("-k", "Tab")
            else:
                raise RuntimeError("Tab never reached the Group's Rename")
            stays(frame, ["-k", "Down"], "Rename Group ", "Down from Rename (the apps are above it)")
            key("-k", "Return")
            wait_for(lambda: getattr(focused(frame), "name", None) == "Group name", "Return on Rename to focus the name field")
            for press in ("Right", "End", "Down", "Up", "Home", "Left"):
                stays(frame, ["-k", press], "Group name", f"{press} in the Group's name field")
            # Escape in the field cancels the rename, before the switcher's own Escape.
            stays(frame, ["-k", "Escape"], "Rename Group ", "Escape in the Group's name field")
            if not controls("switcher"):
                raise RuntimeError("Escape in the Group's name field closed the switcher")
            key("-k", "Return")
            wait_for(lambda: getattr(focused(frame), "name", None) == "Group name", "Return on Rename to focus the name field again")
            key("-M", "ctrl", "a", "-m", "ctrl")
            key("Trio")
            key("-k", "Return")
            wait_for(lambda: any(c["text"] == "Trio" and c["card"] for c in controls("switcher")), "the Group renamed Trio")
            switcher_lands(frame, None, "Switch to Trio", "Save, its card rebuilt")
            key("-k", "Escape")
            wait_for(lambda: not controls("switcher"), "the switcher to close")
            niri("action", "focus-window", "--id", sink_window["id"])
            wait_for(lambda: (read("focused-window") or {}).get("app_id") == app_id, "the test's Foot window to take focus again")
            steps.append("Spaces switcher with a Group of three: Tab went down each app's column, its enabled ↑ ↓ and its × "
                         "after the app; Down stayed on Rename; in the name field the arrows, Home and End "
                         "stayed in it, and Escape cancelled the rename with the switcher open; Return saved the name and focus went to the rebuilt card")

            ipc("quick_open")
            keyboard_on("quick")
            check_semantics("Quick settings")
            walk("quick")
            expected = close_and_type("quick", lambda: key("-k", "Escape"), "4", expected)
            ipc("quick_open")
            frame = keyboard_on("quick")
            focus_on(frame, "Close quick settings")
            expected = close_and_type("quick", lambda: key("-k", "KP_Enter"), "5", expected)
            steps.append("Quick settings: Escape, and keypad Enter on Close, each closed it and returned keys to the app")
            # Opened again, Quick settings has the keys itself, not Close (or Clear all in Notifications) from last time.
            ipc("quick_open")
            frame = keyboard_on("quick")
            time.sleep(0.3)
            held = focused(frame)
            if held is not None:
                raise RuntimeError(f"Quick settings opened with {held.name!r} focused, which Enter would activate")
            expected = close_and_type("quick", lambda: key("-k", "Escape"), "q", expected)
            steps.append("Quick settings, opened again: no control had focus")
            ipc("island")
            frame = keyboard_on("island")
            key("-k", "Tab")
            wait_for(lambda: focused(frame), "Tab to focus a control in the Island")
            expected = close_and_type("island", lambda: key("-k", "Escape"), "i", expected)
            expected = reopened("island", ["island"], "j", expected)
            steps.append("Island, opened again after closing with a control focused: no control had focus")

            for n in range(NOTIFICATIONS):
                notify = session_bus.call_sync(
                    "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                    "Notify", GLib.Variant("(susssasa{sv}i)", ("Focus test", 0, "", f"Backup {n + 1} finished",
                                                               "All files are safe.", ["open", "Open folder"], {}, 0)),
                    GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
                if not notify.unpack()[0]:
                    raise RuntimeError("The development shell did not take a notification")
            ipc("notifications")
            wait_for(lambda: sum(c["text"] == "Open folder" for c in controls("notifications")) == NOTIFICATIONS,
                     "Notifications")
            keyboard_on("notifications")
            check_semantics("Notifications")
            frame = walk("notifications")

            def notifications_again(frame):
                """Closed and opened again: no control has focus, so the next Tab is the first."""
                key("-k", "Escape")
                wait_for(lambda: not controls("notifications"), "Notifications to close")
                ipc("notifications")
                frame = keyboard_on("notifications")
                if focused(frame) is not None:
                    raise RuntimeError(f"Notifications opened again with {focused_name(frame)!r} focused")
                return frame
            # Tab starts on the newest notification (the title bar's Clear all and Close come last); a dismiss hands focus
            # on to the next one, not back to the top of the panel.
            frame = notifications_again(frame)
            key("-k", "Tab")
            newest = f"Backup {NOTIFICATIONS} finished"
            wait_for(lambda: newest in (focused_name(frame) or ""), lambda: f"Tab to start on {newest!r} (it is on "
                     f"{focused_name(frame)!r})", timeout=3)
            focus_on(frame, "Dismiss notification")
            key("-k", "Return")
            wait_for(lambda: sum(c["text"] == "Open folder" for c in controls("notifications")) == NOTIFICATIONS - 1,
                     "Return to dismiss the focused notification")
            following = f"Backup {NOTIFICATIONS - 1} finished"
            wait_for(lambda: following in (focused_name(frame) or ""), lambda: f"focus to go on to {following!r} after the "
                     f"dismiss (it is on {focused_name(frame)!r})", timeout=3)
            steps.append("Notifications: Tab started on the newest; Return dismissed it and focus went on to the next")
            mouse = Pointer(env)
            click_named("notifications", frame, "Dismiss notification", mouse)
            wait_for(lambda: sum(c["text"] == "Open folder" for c in controls("notifications")) == NOTIFICATIONS - 2,
                     "a click to dismiss a notification")
            time.sleep(0.5)
            if focused(frame) is not None:
                raise RuntimeError(f"A dismiss by mouse left the focus ring on {focused_name(frame)!r}")
            mouse.park()
            steps.append("Notifications: a click on a dismiss left no control focused (no focus ring)")
            expected = close_and_type("notifications", lambda: key("-k", "Escape"), "6", expected)
            steps.append("Notifications: Escape closed it and keys reached the app again")
            expected = keyboard_ownership(expected)
            if problems:
                raise RuntimeError("Screen-reader semantics:\n  " + "\n  ".join(problems))
            return {"result": "pass", "niri": niri("version").strip(), "steps": steps}
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
            try:
                for w in windows_of(app_id):
                    niri("action", "close-window", "--id", w["id"])
                niri("action", "focus-workspace", original_workspace["idx"])
            except (OSError, subprocess.SubprocessError):
                pass


def main():
    shell = os.environ.get("FLOW_SHELL")
    bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if not shell or "unix:" not in bus:
        raise RuntimeError("Run under dbus-run-session with FLOW_SHELL set")
    activatable = subprocess.run(["busctl", f"--address={bus}", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                  "org.freedesktop.DBus", "ListActivatableNames"], text=True, stdout=subprocess.PIPE).stdout
    if '"org.a11y.Bus"' not in activatable:
        raise RuntimeError("The session bus cannot start the AT-SPI bus: at-spi2-core is not installed")
    others = other_shells()
    if others:
        raise RuntimeError(f"Another Flow shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    real_state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
    real_files = [real_state / name for name in ("spaces.json", "groups.json", "session.json")]
    real_digests = [digest(path) for path in real_files]
    steps, problems = [], []
    changed = lambda: [digest(path) for path in real_files] != real_digests
    try:
        try:
            result = run(shell, bus, steps, problems)
        except RuntimeError as exc:
            if problems and "Screen-reader semantics" not in str(exc):
                raise RuntimeError(f"{exc}\nScreen-reader semantics found before that:\n  " + "\n  ".join(problems)) from exc
            raise
    except BaseException:
        # Checked on failure too: a failing run that touched real state must say so.
        if changed():
            print("A real Flow Group, pin, or session file changed", file=sys.stderr)
        raise
    if changed():
        raise RuntimeError("A real Flow Group, pin, or session file changed")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Focus walk test failed: {exc}", file=sys.stderr)
        sys.exit(1)
