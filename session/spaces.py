#!/usr/bin/env python3
"""Experimental Flow pinned spaces and Groups for Niri, scoped to the focused display."""
import fcntl
import functools
import json
import os
from pathlib import Path
import socket as unix_socket
import subprocess
import sys
import time
import uuid
import groups as group_store
import notify_sender
import pin_store
import orphan_io
import trial_log
import launching
from launching import app_command

MAX_MEMBERS = group_store.MAX_MEMBERS
RESIZE_STEP = 0.1  # share of the display's width (height, in a stack) moved per Narrower/Wider (Shorter/Taller) step
MIN_SHARE = 0.15  # no member is made narrower (shorter, in a stack) than this share of the display
LAYER_SIZE = ("45%", "60%")  # a desktop Layer is a compact floating window over the space
SHEET_HEIGHT = 0.5  # on a portrait output a Layer is a full-width bottom sheet of this height
valid_members = group_store.valid_members


def command(*args):
    if args and args[0] == "action":
        trial_log.flow_acted()  # the layout changes it makes are Flow's, not a rearrangement (trial_log.Rearrangements)
    return subprocess.check_output(["niri", "msg", *map(str, args)], text=True, stderr=subprocess.PIPE)


def query(*names):
    """Niri's answers to read-only requests ("Windows", "Workspaces", "Outputs"), over one connection to its socket.

    ``niri msg`` would cost a process per request (docs/performance.md).
    """
    path = os.environ.get("NIRI_SOCKET")
    if not path:
        raise ValueError("NIRI_SOCKET is not set")
    with unix_socket.socket(unix_socket.AF_UNIX, unix_socket.SOCK_STREAM) as connection:
        connection.settimeout(10)
        connection.connect(path)
        with connection.makefile("rwb") as stream:
            answers = []
            for name in names:
                stream.write(json.dumps(name).encode() + b"\n")
                stream.flush()
                reply = json.loads(stream.readline() or b"null")
                if not isinstance(reply, dict) or not isinstance(reply.get("Ok"), dict) or name not in reply["Ok"]:
                    raise ValueError(f"Niri did not answer {name}: {reply.get('Err') if isinstance(reply, dict) else reply}")
                answers.append(reply["Ok"][name])
    return answers


def focus_space(space, member):
    """Focus ``member`` of a space from ``display_spaces``, with the whole space in view.

    Niri scrolls the view only as far as the focused column needs, so focusing a side-by-side Group's middle app
    from a view that shows part of the Group would leave it cut. Its first and last apps are focused first: the
    Group fills the display, so once both edges have been brought in, all of it is in view, whichever came first.
    The member is focused last, and only once."""
    ends = []
    if space.get("group_layout") == "side-by-side" and len(space["members"]) > 1:
        ends = [m["id"] for m in (space["members"][0], space["members"][-1]) if m["id"] != member["id"]]
    for ident in [*ends, member["id"]]:
        command("action", "focus-window", "--id", ident)


def sender_window(arg, windows):
    """The window that sent a notification (``arg``: the sender as JSON, session/notify_sender.py), or None when no
    window matches or the evidence names more than one app."""
    try:
        sender = json.loads(arg or "")
    except ValueError:
        raise ValueError("This notification's sender could not be read") from None
    if not isinstance(sender, dict):
        raise ValueError("This notification's sender could not be read")
    return notify_sender.resolve(sender, windows, app_name)[0]


class WindowNotShown(ValueError):
    """focus-app found the app's window but focus went elsewhere on the way: flow-search must not start the app
    again (main says ``"found": true``). Any other error leaves it free to start the app."""


class GroupClosed(ValueError):
    """A pinned Group chosen (Super+number, its Desk card, Search) with an app of it closed: the shell opens them all
    (``flow-recovery open-group``, as a login reopens a pinned Group), then focuses the pin. main says which Group
    and pin (``"open_group"``, ``"pin"``)."""

    def __init__(self, group_id, pin_id):
        super().__init__("Opening the Group's apps")
        self.group_id, self.pin_id = group_id, pin_id


def installed(apps, dirs=None):
    """Whether every app has an installed desktop entry, so a pin or a Group of them can be opened."""
    dirs = dirs or data_dirs()
    return all(desktop_file(app, dirs) for app in apps)


def all_closed(group, windows):
    """No window of any app of ``group`` is open, anywhere: Open all (flow-recovery open-group) then opens every app
    and can take no window the user opened for something else."""
    return not any(w.get("app_id") in group["members"] for w in windows)


def error_answer(exc):
    """What flow-spaces prints when an action fails: its reason, and ``"found": true`` when focus-app found the app's
    window and could not show it (WindowNotShown), or the Group to open (GroupClosed)."""
    return {"error": str(exc), **({"found": True} if isinstance(exc, WindowNotShown) else {}),
            **({"open_group": exc.group_id, "pin": exc.pin_id} if isinstance(exc, GroupClosed) else {})}


def entry_window(arg, windows):
    """The window an app chosen from its desktop entry (``arg``: the entry's path, as flow-search names it) goes to
    instead of starting again, on any workspace or display: the one focused last (launching.app_window), or None
    when the app has no window open."""
    path = Path(arg or "")
    if path.suffix != ".desktop" or not path.is_file():
        raise ValueError("No matching installed application")
    return launching.app_window(launching.entry_app_ids(path), windows)


def focused(workspaces):
    workspace = next((w for w in workspaces if w["is_focused"]), None)
    if workspace is None:
        raise ValueError("No active workspace")
    return workspace


def snapshot():
    workspaces, windows = query("Workspaces", "Windows")
    return focused(workspaces), windows


def display_state():
    """Return Niri's outputs and every workspace, for display ownership."""
    return tuple(query("Outputs", "Workspaces"))


def full_state():
    """The focused workspace, the windows, the outputs and every workspace, as one consistent reading."""
    outputs, workspaces, windows = query("Outputs", "Workspaces", "Windows")
    return focused(workspaces), windows, outputs, workspaces


def physical_mode(output):
    """An output's current mode as [width, height] in physical pixels, or None."""
    modes, current = (output or {}).get("modes") or [], (output or {}).get("current_mode")
    mode = modes[current] if isinstance(current, int) and 0 <= current < len(modes) else None
    return [mode["width"], mode["height"]] if isinstance(mode, dict) and "width" in mode and "height" in mode else None


def session_id():
    socket_path = os.environ.get("NIRI_SOCKET", "")
    stat = os.stat(socket_path)
    return f"{Path('/proc/sys/kernel/random/boot_id').read_text().strip()}:{socket_path}:{stat.st_ino}:{stat.st_ctime_ns}"


def desktop_file(app_id, dirs):
    # Match only an exact desktop ID; never interpret window titles as commands.
    if not app_id or "/" in app_id or app_id in (".", ".."):
        return None
    filename = app_id if app_id.endswith(".desktop") else app_id + ".desktop"
    return next((p for d in dirs if (p := Path(d) / "applications" / filename).is_file()), None)


@functools.lru_cache(maxsize=None)
def app_name(app_id):
    """The installed app's display name from its exact desktop entry, or None."""
    path = desktop_file(app_id, data_dirs())
    try:
        lines = path.read_text(errors="replace").splitlines() if path else []
    except OSError:
        return None
    section = None
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Desktop Entry]" and line.startswith("Name="):
            return line[5:].strip()[:60] or None
    return None


def data_dirs():
    return (os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
            *os.environ.get("XDG_DATA_DIRS", "/run/current-system/sw/share:/usr/share").split(":"))


def resolve(pin, windows, socket):
    """Never guess which of several same-app windows is the saved space."""
    if pin.get("session") == socket:
        match = next((w for w in windows if w["id"] == pin.get("window_id") and w["app_id"] == pin["app_id"]), None)
        if match:
            return match
    matches = [w for w in windows if w["app_id"] == pin["app_id"]]
    return matches[0] if len(matches) == 1 else None


def position(window):
    return (window or {}).get("layout", {}).get("pos_in_scrolling_layout")


def column_windows(workspace, windows, column):
    """Tiled windows in one column of the workspace, top to bottom."""
    return sorted((w for w in windows if w.get("workspace_id") == workspace["id"] and not w.get("is_floating")
                   and (position(w) or [None])[0] == column), key=lambda w: position(w)[1])


def eligible(window, workspace, windows):
    if not window or not window.get("app_id") or window.get("is_floating"):
        return False
    pos = position(window)
    if not pos or window["workspace_id"] != workspace["id"]:
        return False
    return len(column_windows(workspace, windows, pos[0])) == 1


def split_of(ordered, workspace, windows):
    """Return k when the first k members fill one column in order and the rest follow it alone, in order.

    A stack is k == len(ordered) and side-by-side is k == 1; anything between is a layout change
    that was interrupted part-way. Return None for any other arrangement.
    """
    if not ordered or any(not w or w.get("workspace_id") != workspace["id"] or w.get("is_floating")
                          or not position(w) for w in ordered):
        return None
    column = position(ordered[0])[0]
    stacked = [w["id"] for w in column_windows(workspace, windows, column)]
    k = len(stacked)
    if k > len(ordered) or stacked != [w["id"] for w in ordered[:k]]:
        return None
    for offset, member in enumerate(ordered[k:], 1):
        if [w["id"] for w in column_windows(workspace, windows, column + offset)] != [member["id"]]:
            return None
    return k


SESSION = None  # this Niri session's identity, set by run_locked; Group bindings from other sessions are ignored
STATE = None  # Flow's state directory while run_locked runs; nothing else writes beside it


def member_candidates(group, app, windows):
    """(bound window, other candidates) for one Group member.

    In the Niri session that bound the Group, the member is its bound window while that window lives.
    If it closed, a window of that app stands in only when it shares a column with another of the
    Group's bound windows, i.e. the user stacked it back into the Group; otherwise the member is closed
    and opening it from the Group binds the new window. A member app the binding does not cover yet
    (after the user chose only some windows) takes the windows stacked with the bound ones, or else
    every window of the app. Without a binding from this session, every window of the app is a
    candidate, and several are a repair case, never a guess.
    """
    bound = group.get("bound")
    windows_of_app = [w for w in windows if w.get("app_id") == app]
    if not (SESSION and isinstance(bound, dict) and bound.get("session") == SESSION
            and isinstance(bound.get("windows"), dict)):
        return None, windows_of_app
    ident = bound["windows"].get(app)
    match = next((w for w in windows_of_app if w.get("id") == ident), None)
    if match:
        return match, []
    by_id = {w.get("id"): w for w in windows}
    columns = {(w.get("workspace_id"), position(w)[0]) for other, i in bound["windows"].items()
               if other != app and other in group["members"] and (w := by_id.get(i)) and w.get("app_id") == other
               and not w.get("is_floating") and position(w)}
    stacked = [w for w in windows_of_app if not w.get("is_floating") and position(w)
               and (w.get("workspace_id"), position(w)[0]) in columns]
    if app in bound["windows"]:
        return None, stacked  # its bound window closed: only a window stacked back in stands in
    return None, stacked or windows_of_app  # never bound here: the Group's own column narrows the choice


def group_members(group, windows):
    """One window per member in member order, or None where a member is missing or ambiguous."""
    found = []
    for app in group["members"]:
        match, others = member_candidates(group, app, windows)
        found.append(match or (others[0] if len(others) == 1 else None))
    return found


def group_of(window, groups, windows):
    """The saved Group this window may belong to, or None.

    A window is in the Group when it is the member's window, or one of the member's candidates while
    the member cannot be told apart: without a binding from this session that is every window of the
    app, so ambiguity stays conservative. A bound member that closed has no candidates.
    """
    for group in groups if window else ():
        if window.get("app_id") in group["members"]:
            match, others = member_candidates(group, window["app_id"], windows)
            # A bound member that closed has no candidates, so other windows of its app stay outside.
            if (match or {}).get("id") == window["id"] or (not match and any(w["id"] == window["id"] for w in others)):
                return group
    return None


def bind_group(group, found, windows):
    """Remember which windows are the Group in this session; False if nothing changed."""
    if not SESSION or not all(found):
        return False
    bound = {"session": SESSION, "windows": {w["app_id"]: w["id"] for w in found}}
    if group.get("bound") == bound:
        return False
    group["bound"] = bound
    return True


def group_windows(pin, workspace, windows, socket, groups=()):
    """Return the saved Group's member windows in saved order when it is intact on this workspace."""
    members = pin.get("members")
    if not valid_members(members):
        return None
    group_id = pin.get("group_id")
    saved = [g for g in groups if g.get("id") == group_id]
    matching_members = [g for g in groups if set(g.get("members", [])) == set(members)]
    if (not isinstance(group_id, str) or len(saved) != 1 or len(matching_members) != 1
            or matching_members[0].get("id") != group_id):
        return None
    group = saved[0]
    order = group["members"]
    ordered = []
    if pin.get("session") == socket:
        ids = pin.get("window_ids", [])
        if len(ids) != len(members):
            return None
        bound = dict(zip(members, ids))
        ordered = [next((w for w in windows if w["id"] == bound.get(app) and w.get("app_id") == app), None)
                   for app in order]
    if not ordered or any(w is None for w in ordered):
        ordered = group_members(group, windows)
    if any(not w or w.get("workspace_id") != workspace["id"] or w.get("is_floating")
           or not position(w) for w in ordered):
        return None
    if group.get("pending_layout"):
        return None
    if group.get("layout", "stack") == "side-by-side":
        if split_of(ordered, workspace, windows) != 1:
            return None
    else:
        column = position(ordered[0])[0]
        # A stack is recognized in any row order; layout changes require the saved order.
        if (any(position(w)[0] != column for w in ordered)
                or len(column_windows(workspace, windows, column)) != len(ordered)):
            return None
    return ordered


def pin_window(pin, workspace, windows, socket, groups=()):
    if "members" in pin:
        members = group_windows(pin, workspace, windows, socket, groups)
        return next((w for w in members if w["app_id"] == pin.get("last_focused_app")), members[0]) if members else None
    window = resolve(pin, windows, socket)
    return window if eligible(window, workspace, windows) else None


def live_pin_windows(pin, workspace, windows, socket, groups):
    """The live window IDs of a pinned space on this workspace, in member order; empty when unavailable."""
    if "members" in pin:
        return [w["id"] for w in group_windows(pin, workspace, windows, socket, groups) or []]
    window = pin_window(pin, workspace, windows, socket, groups)
    return [window["id"]] if window else []


def has_side_layout(workspace, windows, groups):
    here = [w for w in windows if w.get("workspace_id") == workspace["id"]]
    return any((g.get("pending_layout") or g.get("layout") == "side-by-side") and
               any(group_of(w, [g], windows) for w in here) for g in groups)


def pinned_apps(pins):
    return {app for pin in pins for app in pin.get("members", [pin.get("app_id")])}


def local_pins(pins, display):
    """Pins of one display, in its order; ``None`` keeps the single-list behavior."""
    return list(pins) if display is None else [p for p in pins if p.get("display") == display]


def reconcile(pins, workspace, windows, socket, groups=()):
    # shortcut: absent or ambiguous apps have no physical placeholder; use compositor-backed placeholders when available.
    resolved = [pin_window(pin, workspace, windows, socket, groups) for pin in pins]
    active = workspace.get("active_window_id")
    # One unavailable pin must not prevent the remaining live pins from keeping their order.
    desired = [w for w in resolved if w]
    if has_side_layout(workspace, windows, groups):
        return
    if all(position(w)[0] == i for i, w in enumerate(desired, 1)):
        return
    try:
        for index, window in enumerate(desired, 1):
            command("action", "focus-window", "--id", window["id"])
            command("action", "move-column-to-index", index)
    finally:
        if active:
            command("action", "focus-window", "--id", active)


def sync_group_pins(pins, groups):
    """Pins follow their Group's label and member order; a different membership is never adopted."""
    for pin in pins:
        matches = [g for g in groups if g.get("id") == pin.get("group_id")]
        members = pin.get("members")
        if (len(matches) != 1 or not isinstance(members, list)
                or not all(isinstance(app, str) for app in members) or set(matches[0]["members"]) != set(members)):
            continue
        group = matches[0]
        if members != group["members"]:
            bound = dict(zip(members, pin.get("window_ids") or []))
            pin["members"] = list(group["members"])
            pin["app_id"] = group["members"][0]
            if len(bound) == len(members):
                pin["window_ids"] = [bound[app] for app in group["members"]]
        pin["label"] = group["label"]


def pin_group(pins, group, workspace, windows, socket, groups, display=None):
    members = group.get("members", [])
    if not valid_members(members):
        raise ValueError("Select a saved Group")
    found = group_members(group, windows)
    candidate = {"group_id": group["id"], "members": members,
                 "window_ids": [w["id"] for w in found if w], "session": socket}
    if any(not w for w in found) or not group_windows(candidate, workspace, windows, socket, groups):
        raise ValueError("Saved Group is unavailable, ambiguous, or no longer one stack")
    if set(members) & pinned_apps(pins):
        raise ValueError("A Group member is already pinned")
    focused = next((w for w in found if w["id"] == workspace.get("active_window_id")), found[0])
    pins.append({"id": uuid.uuid4().hex, "label": group["label"], "app_id": members[0],
                 "window_id": focused["id"], "last_focused_app": focused["app_id"], "members": list(members),
                 "window_ids": [w["id"] for w in found], "group_id": group["id"], "session": socket,
                 "display": display})


def rejoin_plan(group, workspace, windows, pins):
    """Members as single adjacent columns, in saved or exactly reversed order, ready to stack."""
    found = group_members(group, windows)
    if any(w is None for w in found):
        raise ValueError("Group apps are missing or ambiguous")
    if not all(eligible(w, workspace, windows) for w in found):
        raise ValueError("Every Group app must be a single tiled window on this workspace")
    columns = [position(w)[0] for w in found]
    if columns == list(range(columns[0], columns[0] + len(columns))):
        direction = "left"
    elif columns == list(range(columns[0], columns[0] - len(columns), -1)):
        direction = "right"
    else:
        raise ValueError("Place the Group apps in adjacent columns, in saved order, before rejoining")
    claims = [pin for pin in pins if set(group["members"]) & set(pin.get("members", [pin.get("app_id")]))]
    if len(claims) > 1 or any(pin.get("group_id") != group["id"] or
                              set(pin.get("members", [])) != set(group["members"]) for pin in claims):
        raise ValueError("Unpin conflicting apps before rejoining")
    # The user asks for a rejoin, so the columns after the Group may close up as its apps join one column: they
    # keep their order, and pinned ones go back in pin order at the next refresh, once no side-by-side Group or
    # unfinished layout change pauses that (and only this display's pins). Session recovery rebuilds a pinned
    # Group the same way.
    return found, direction


class ColumnsMoved(ValueError):
    """A step of stack_columns did not land: the windows are not where joining them needs them."""


def stack_columns(ids, direction, workspace_id, failure, act=None, look=None):
    """Stack the single-window columns ``ids`` (adjacent, in Group order, ``direction`` "left" or "right" towards
    the first) into one column, one at a time. Rejoin Group and session recovery both join a Group this way.
    After each step but the last, which the caller confirms, the column must hold exactly the windows joined
    so far and the rest must still be single windows, or ``failure`` is raised. Columns after them close up."""
    act, look = act or command, look or snapshot
    for count, ident in enumerate(ids[1:], 2):
        # shortcut: Niri's targeted action can consume a neighbor after a race; use consume-only by ID when available.
        act("action", "consume-or-expel-window-" + direction, "--id", ident)
        if count == len(ids):
            return
        ws, live = look()
        first = next((w for w in live if w.get("id") == ids[0]), None)
        rest = [next((w for w in live if w.get("id") == other), None) for other in ids[count:]]
        if (ws["id"] != workspace_id or not first
                or [w["id"] for w in column_windows(ws, live, position(first)[0])] != ids[:count]
                or not all(eligible(w, ws, live) for w in rest)):
            raise ColumnsMoved(failure)


def pin_ordered(workspace, windows, pins, socket, groups=()):
    """``windows`` as the next refresh's pin ordering (``reconcile``) will leave them: the columns of pinned spaces
    first, in pin order, then the others in their order. Unchanged while that ordering is paused. ``pins`` are the
    display's own, as reconcile gets them; Groups are told by their bindings in this Niri session (``socket``), as
    a refresh tells them."""
    global SESSION
    previous, SESSION = SESSION, socket
    try:
        return _pin_ordered(workspace, windows, pins, socket, groups)
    finally:
        SESSION = previous


def _pin_ordered(workspace, windows, pins, socket, groups):
    if has_side_layout(workspace, windows, groups):
        return windows
    tiled = sorted((w for w in windows if w.get("workspace_id") == workspace["id"] and position(w)),
                   key=lambda w: position(w))
    columns = []
    for w in tiled:
        if not columns or position(columns[-1][-1])[0] != position(w)[0]:
            columns.append([])
        columns[-1].append(w)
    pinned = [pin_window(pin, workspace, windows, socket, groups) for pin in pins]
    lead = [next(c for c in columns if w in c) for w in pinned if w]
    order = lead + [c for c in columns if c not in lead]
    moved = {w["id"]: [index, row] for index, column in enumerate(order, 1) for row, w in enumerate(column, 1)}
    return [{**w, "layout": {**w.get("layout", {}), "pos_in_scrolling_layout": moved[w["id"]]}} if w["id"] in moved
            else w for w in windows]


def find_group(groups, group_id):
    matches = [group for group in groups if group.get("id") == group_id]
    if len(matches) != 1:
        raise ValueError("Saved Group no longer exists or is ambiguous")
    return matches[0]


def live_group(groups, group_id, workspace, windows, socket):
    group = find_group(groups, group_id)
    if group.get("pending_layout"):
        raise ValueError("Finish the Group layout change first")
    candidate = {"group_id": group["id"], "members": group["members"], "session": None}
    found = group_windows(candidate, workspace, windows, socket, groups)
    if not found:
        raise ValueError("The Group is unavailable, ambiguous, or not on this workspace")
    return group, found


def group_of_window(groups, window_id, workspace, windows, socket):
    window = next((w for w in windows if str(w.get("id")) == str(window_id)), None)
    group = group_of(window, groups, windows)
    if not group:
        raise ValueError("This window is not a Group member")
    group, found = live_group(groups, group["id"], workspace, windows, socket)
    index = next((i for i, w in enumerate(found) if w["id"] == window["id"]), None)
    if index is None:
        raise ValueError("This window is not a Group member")
    return group, found, index


def update_group_pins(pins, group, found, socket):
    for pin in pins:
        if pin.get("group_id") == group["id"]:
            pin["members"] = list(group["members"])
            pin["app_id"] = group["members"][0]
            pin["session"], pin["window_ids"] = socket, [w["id"] for w in found]
            if pin.get("last_focused_app") not in group["members"]:
                pin["last_focused_app"] = group["members"][0]
            pin["window_id"] = next(w["id"] for w in found if w["app_id"] == pin["last_focused_app"])
    if group.get("last_focused_app") not in group["members"]:
        group.pop("last_focused_app", None)


def measured_ratios(found):
    widths = [w.get("layout", {}).get("tile_size", [0])[0] for w in found]
    return widths if all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in widths) else None


def next_app(index, count):
    """The app that gives or takes what app ``index`` of ``count`` gains or loses: the next one, or the previous one
    for the last."""
    return index + 1 if index + 1 < count else index - 1


def resized(shares, index, step, neighbor=None):
    """Shares of the display after app ``index`` takes ``step`` of it from ``neighbor``: by default the next app, or
    the previous one for the last. Returns the shares and the neighbor's index.

    The app moves by exactly ``step``; the neighbor also takes any gap or overflow, so the row fills the display
    when the neighbor can take it (see ``can_resize``).
    """
    if neighbor is None:
        neighbor = next_app(index, len(shares))
    new = list(shares)
    new[index] += step
    new[neighbor] += 1 - sum(new)
    return new, neighbor


def can_resize(shares, index, direction):
    """Whether one Narrower (-1) or Wider (+1) step leaves both apps at the minimum share or more.

    ``shares`` are exact fractions of the display, as the step measures them.
    """
    new, neighbor = resized(shares, index, direction * RESIZE_STEP)
    return min(new[index], new[neighbor]) >= MIN_SHARE - 1e-6


# The resize keys (session/niri.kdl, through the shell): Super+Minus and Super+Equal, with Shift for heights. Outside
# a Group they take Niri's own default steps.
NIRI_RESIZE = {"narrower": ("set-column-width", "-10%"), "wider": ("set-column-width", "+10%"),
               "shorter": ("set-window-height", "-10%"), "taller": ("set-window-height", "+10%")}


def resize_focused(direction, workspace, windows, groups):
    """What a resize key does to the focused window: for an app in a Group, the switcher's step, returned as
    ``("member-<direction>", window id)`` for ``run`` to take; for any other window (none in a Group, a Layer),
    Niri's own step, taken here, and None is returned."""
    if direction not in NIRI_RESIZE:
        raise ValueError("Choose wider, narrower, taller or shorter")
    window = next((w for w in windows if w["id"] == workspace.get("active_window_id")), None)
    if window and not window.get("is_floating") and group_of(window, groups, windows):
        return f"member-{direction}", str(window["id"])
    command("action", *NIRI_RESIZE[direction])
    return None


# How much narrower than it was asked an app that snaps to whole cells (Foot) may commit, in logical pixels: a row
# Flow made can fall short of the display by this much per app, and is not taken for a resize.
WIDTH_SNAP = 8
# How far a stacked app's height may be from its saved share and still count as where Flow left it, in logical
# pixels: a line of text, which an app that snaps to lines (Foot, 16 px) may keep of what it was given.
SETTLE_SLACK = 16


EDGES = ("top", "bottom", "left", "right")


def settle_arg(arg):
    """``settle-resize``'s argument: a window ID, or ``{"window": ID, "before": {ID: [width, height], ...}, "edges":
    {ID: {"top": bool, "bottom": bool, "left": bool, "right": bool}}, "own": bool}`` with the tile sizes the Group's
    apps had before the resize began, as the controller saw them, the edges a drag held, as Flow's Niri reports them
    (``interactive_resize_edges``, patches/niri-resize-edges.patch), and whether the app changed its own size, the
    late end of an action or recovery (the controller tells). Returns (ID, before or None, edges or None, own); sizes that are not two positive numbers
    are dropped, and then all of them; so are edges that are not four booleans."""
    try:
        value = json.loads(arg or "")
    except ValueError:
        return arg, None, None, False
    if not isinstance(value, dict):
        return str(value), None, None, False
    before = value.get("before")
    sizes = {str(k): v for k, v in before.items()} if isinstance(before, dict) else {}
    if not all(isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                            and x > 0 for x in v) for v in sizes.values()):
        sizes = {}
    edges = value.get("edges")
    edges = {str(k): v for k, v in edges.items()} if isinstance(edges, dict) else {}
    if not all(isinstance(v, dict) and all(isinstance(v.get(e), bool) for e in EDGES) for v in edges.values()):
        edges = {}
    return str(value.get("window")), sizes or None, edges or None, value.get("own") is True


def held_edge(found, edges, across):
    """The app a drag held by an edge across the row (``across`` "left"/"right") or the stack ("top"/"bottom"), and the
    app on that edge's side, which gives or takes: (index, neighbor), or None when ``edges`` (window ID: the edges Niri
    reported for its drag) has no such edge for an app of ``found``. An outer edge (the first app's left or top, the
    last app's right or bottom) has no app on its side: the next app gives, as without edges."""
    first, second = across
    for index, window in enumerate(found):
        held = (edges or {}).get(str(window["id"])) or {}
        if held.get(first) and index > 0:
            return index, index - 1
        if held.get(second) and index + 1 < len(found):
            return index, index + 1
        if held.get(first) or held.get(second):
            return index, next_app(index, len(found))
    return None


def dragged(found, shares, base, slack):
    """The index of the app a resize changed: the focused one when it moved more than ``slack`` (a share), as Niri
    focuses the window a drag resizes; else the app furthest from ``base``."""
    index = next((i for i, w in enumerate(found) if w.get("is_focused")), None)
    if index is not None and abs(shares[index] - base[index]) > slack:
        return index
    return max(range(len(found)), key=lambda i: abs(shares[i] - base[i]))


def settle_resize(window_id, workspace, windows, groups, socket, before=None, edges=None):
    """Settle a resize that Flow did not make (a drag with the mouse, as session/flow_controller.py sees it) in the
    Group of ``window_id``: the app that changed keeps its new size, its neighbour takes or gives the difference so
    the row or stack fills the display again, as a step would, and the sizes are saved, so a later move, recovery or
    layout change brings them back.

    ``edges`` (window ID: {"left": bool, ...}) are the edges the drag held, as Flow's Niri reports them: the app on
    the held edge's side is the neighbour, so the edge the user dragged stays where it was let go (``held_edge``).
    Without them (Niri as released says nothing of edges) the neighbour is the next app, or the previous one for the
    last: a drag of a middle app's left or top edge then moves its other edge.

    ``before`` (window ID: [width, height]) is what the apps' tiles were before the resize began; without it, or
    without a size for every app, their saved shares stand in. The app that changed is the focused one when its size
    did (Niri focuses the window a drag resizes, and in a stack shares what it gives or takes among the others by
    their weights), else the one furthest from where it was. A row that fills the display (less up to
    ``WIDTH_SNAP`` per app, as an app that snaps to cells leaves it), or a stack where no app moved more than a line
    (``SETTLE_SLACK``), is left alone: Flow made it, or nothing changed. So is a change no drag makes: a row or
    column whose total ``before`` was not the display's (another display size, tabs left for a stack), and an app
    full width (fullscreen or maximized).
    In a stack the others keep where they were, which Niri changed as it shared out what the dragged app left. A size
    that would leave either app below the minimum share, or that an app's size limits refuse, is put back: the apps
    return to where they were, and a ValueError says so. A window in no Group here, tabs, and a change across the
    layout (a height side by side, a width in a stack) are left alone; a stack with nothing to compare with saves the
    heights on screen. Returns True when it changed sizes or saved them."""
    try:
        group, found, _ = group_of_window(groups, window_id, workspace, windows, socket)
    except ValueError:
        return False  # it left the Group, or the Group is not whole here: nothing to settle
    known = before and all(str(w["id"]) in before for w in found)
    if group.get("layout", "stack") == "side-by-side":
        measured = measured_ratios(found)
        if not measured:
            return False
        display, n = display_width(workspace), len(measured)
        if -n <= display - sum(measured) <= WIDTH_SNAP * n:
            return False
        if any(w >= display - WIDTH_SNAP for w in measured):
            return False  # an app full width (fullscreen, or maximized): not a drag, and it gives the row back
        if known and abs(display - sum(before[str(w["id"])][0] for w in found)) > WIDTH_SNAP * n:
            return False  # the row did not fill the display before (a display of another width): a drag keeps it
        shares = [w / display for w in measured]
        base = [before[str(w["id"])][0] / display for w in found] if known else group_store.ratios(group)
        held = held_edge(found, edges, ("left", "right"))
        index = held[0] if held else dragged(found, shares, base, WIDTH_SNAP / display)
        values, neighbor = resized(shares, index, 0, held[1] if held else None)

        def put_back():
            for member in (found[index], found[neighbor]):
                command("action", "set-window-width", "--id", member["id"],
                        f"{round(base[found.index(member)] * 100, 2)}%")
        if min(values[index], values[neighbor]) < MIN_SHARE - 1e-6:
            put_back()
            raise ValueError(f"An app can't be narrower than {round(MIN_SHARE * 100)}% of the display; "
                             "the Group keeps its widths")
        for member in (found[index], found[neighbor]):
            command("action", "set-window-width", "--id", member["id"],
                    f"{round(values[found.index(member)] * 100, 2)}%")
        if not settled_ratios([w["id"] for w in found], values, workspace, display):
            put_back()
            raise ValueError("An app's size limits prevent that width; the Group keeps its widths")
        group_store.set_ratios(group, values)
        return True
    found = sorted(found, key=lambda w: position(w)[1])
    height, measured = usable_height(workspace), measured_heights(found)
    if not height or not measured or tabbed(measured, height):
        return False
    shares = [h / height for h in measured]
    saved = group_store.stack_ratios(group)
    if known and abs(height - sum(before[str(w["id"])][1] for w in found)) > SETTLE_SLACK * len(found):
        # The column was not this tall before: a display of another height (turned, rescaled, the band), whose
        # change Niri's weights follow, or tabs left for a stack, which brings back the saved heights itself. A drag
        # within a column keeps its total.
        return False
    if known:
        base = [before[str(w["id"])][1] / height for w in found]
    elif saved:
        base = [saved[w["app_id"]] for w in found]
    else:
        group_store.set_stack_ratios(group, {w["app_id"]: s for w, s in zip(found, shares)})
        return True
    held = held_edge(found, edges, ("top", "bottom"))
    index = held[0] if held else dragged(found, shares, base, SETTLE_SLACK / height)
    if abs(shares[index] - base[index]) * height <= SETTLE_SLACK:
        return False
    neighbor = held[1] if held else next_app(index, len(found))
    values = list(base)
    values[neighbor] += base[index] - shares[index]
    values[index] = shares[index]
    ids = [w["id"] for w in found]
    budget = [HEIGHT_READS]
    if min(values[index], values[neighbor]) < MIN_SHARE - 1e-6 or not apply_heights(ids, values, height,
                                                                                   budget=budget):
        try:
            apply_heights(ids, base, height, budget=budget)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        if min(values[index], values[neighbor]) < MIN_SHARE - 1e-6:
            raise ValueError(f"An app can't be shorter than {round(MIN_SHARE * 100)}% of the column; "
                             "the Group keeps its heights")
        raise ValueError("An app's size limits prevent that height; the Group keeps its heights")
    group_store.set_stack_ratios(group, {w["app_id"]: v for w, v in zip(found, values)})
    return True


def put_back_sizes(window_id, workspace, windows, groups, socket):
    """Give the Group of ``window_id`` its saved sizes again after an app changed its own, the late end of an action
    or recovery (session/flow_controller.py tells): Chromium commits a size it was asked for late, at times after the
    action that asked let go, and Niri shares what it gave or took among the column's other apps. Nothing is saved,
    and an app that will not take its size keeps what it has, with no word: the user did nothing. Returns True when
    it asked for sizes."""
    try:
        group, found, _ = group_of_window(groups, window_id, workspace, windows, socket)
        if group.get("layout", "stack") == "side-by-side":
            measured, ratios = measured_ratios(found), group_store.ratios(group)
            display = display_width(workspace)
            if (not measured or len(ratios) != len(found) or widths_settled(measured, ratios, display)
                    or any(w >= display - WIDTH_SNAP for w in measured)):
                return False  # a row that has them, or an app full width (fullscreen, or maximized)
            for member, ratio in zip(found, ratios):
                command("action", "set-window-width", "--id", member["id"], f"{round(ratio * 100, 2)}%")
            settled_ratios([w["id"] for w in found], ratios, workspace, display)
            return True
        return restore_heights(group, found) is not None  # each app's saved share, whatever its place in the column
    except (OSError, subprocess.SubprocessError, ValueError):
        return False  # it left the Group, or the Group is not whole here, or changed meanwhile, or Niri failed


def display_width(workspace):
    """The logical width of the workspace's display, which side-by-side shares are of.

    Flow's Niri has no gaps or struts, and the shell's layer surfaces reserve no space, so columns share
    the whole width.
    """
    size = layer_output(workspace)
    if not size:
        raise ValueError("Niri did not report the display's size; check the windows")
    return size[0]


def widths_settled(widths, ratios, display):
    """Whether each tile is its share of the display, within 0.05, and the row fits the display.

    Shares of the tiles' own total are not enough: at 20/80 with the second app still full width,
    the first is 0.17 of the total and the second 0.83, so a row wider than the screen would pass.
    The row may exceed the display by a logical pixel per tile, for Niri's rounding.
    """
    return (all(abs(w / display - r) <= 0.05 for w, r in zip(widths, ratios))
            and sum(widths) <= display + len(widths))


def settled_ratios(ids, ratios, workspace, display=None):
    """Wait briefly for clients to commit requested widths; return the windows, or None if they refuse.

    ``display`` is the display's logical width, read from Niri when not given.
    """
    time.sleep(0.2)
    for attempt in range(11):
        ws, live = snapshot()
        found = [next((w for w in live if w.get("id") == ident), None) for ident in ids]
        if ws["id"] != workspace["id"] or not all(found):
            raise ValueError("Group changed while resizing; check the windows")
        widths = measured_ratios(found)
        if widths:
            display = display or display_width(ws)
        if not widths or widths_settled(widths, ratios, display):
            return found
        if attempt < 10:
            time.sleep(0.1)
    return None


def measured_heights(found):
    heights = [((w.get("layout", {}).get("tile_size") or [0, 0]) + [0, 0])[1] for w in found]
    return heights if all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in heights) else None


def reserved_height(output):
    """The logical pixels the shell keeps at the top of ``output`` for a notched MacBook's band (ADR-0014), an
    exclusive zone that Niri's columns do not get. The shell writes each screen's band to ``flow-bands.json`` in
    the runtime directory; with no file, or none for this output, the shell keeps nothing.
    """
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    try:
        bands = json.loads((Path(runtime) / "flow-bands.json").read_text(encoding="utf-8")) if runtime else {}
    except (OSError, ValueError):
        return 0
    band = bands.get(output) if isinstance(bands, dict) else None
    return band if isinstance(band, int) and not isinstance(band, bool) and band > 0 else 0


def usable_height(workspace, logical_height=None):
    """A column's usable height on the workspace's display, which stack shares are of: the output's logical
    height less the shell's band. Flow's Niri has no gaps or struts. None when Niri does not report the size."""
    if logical_height is None:
        size = layer_output(workspace)
        logical_height = size[1] if size else None
    if not logical_height:
        return None
    return logical_height - reserved_height(workspace.get("output"))


def display_height(workspace):
    height = usable_height(workspace)
    if not height:
        raise ValueError("Niri did not report the display's size; check the windows")
    return height


def tabbed(heights, height):
    """Whether a column's tiles are tabs: Niri shows a tabbed column's windows one at a time, each as tall as
    the column, so together they are taller than it. Tabs have no heights of their own, and Flow sets none.

    A tabbed column whose fixed-height window (from Niri's own resize keys) is a third of the display or less
    looks like an even stack and is not told apart.
    """
    return len(heights) > 1 and sum(heights) > height + len(heights)


def column_heights(ids, look, pause, expected=None, slack=0, fill=None, asked=None, budget=None):
    """The committed tile heights of the windows ``ids``, which share one column, once they stop changing.

    Niri takes the weights it shares a column by from the heights the apps last committed, so each height
    request waits for the previous one to be committed: two reads 50 ms apart that agree, and that are
    within ``slack`` of ``expected`` when given, or about a second at most. ``asked`` (index, height before,
    height asked for) is the window just given a height: a slow app's old height can be within ``slack`` of the
    new one, so its tile must also have moved closer to what it was asked for, unless it was asked to move less
    than half a line's slack, which an app that snaps to whole lines may not move at all. A column Flow has just made, joined
    or moved is read with ``fill``, its usable height: until a slow app commits, its tile keeps its old height,
    and a column of windows that were each full height overfills it, which looks like tabs. Such a read is not
    taken unless it lasts the whole second, as tabs do. (A column that does not fill it yet needs no wait: it is
    not taken for one already at its heights, and each request after it waits for its own commit.)
    ``budget`` (a one-item list) is the reads left to all the waits of one action's changes of heights (a step
    and its put-back): once it is spent, each wait takes one read, so an app that does not answer holds Flow's
    lock for about three seconds, not one per wait.
    """
    last = None
    for _ in range(22):
        if budget is not None:
            if budget[0] <= 0 and last is not None:
                return last
            budget[0] -= 1
        pause(0.05)
        _, live = look()
        found = [next((w for w in live if w.get("id") == ident), None) for ident in ids]
        if (not all(found) or any(not position(w) or w.get("is_floating") for w in found)
                or len({(position(w)[0], w.get("workspace_id")) for w in found}) != 1):
            raise ValueError("Group changed while resizing; check the windows")
        now = measured_heights(found)
        if not now:
            raise ValueError("Niri did not report the apps' heights; check the windows")
        if now == last and (expected is None or all(abs(a - b) <= slack for a, b in zip(now, expected))) and (
                fill is None or sum(now) <= fill + len(now)) and (
                asked is None or abs(asked[2] - asked[1]) < HEIGHT_SLACK / 2
                or abs(now[asked[0]] - asked[2]) < abs(now[asked[0]] - asked[1])):
            return now
        last = now
    return last


# How far an app's height may be from its share and count as taken, in logical pixels: two lines of text. An app
# that snaps to whole lines (Foot, 16 px) gives up less than a line of what it is given, and a line more when the
# window below it was asked for its height before it snapped. Lines are as tall on any display.
HEIGHT_SLACK = 32
# The reads (50 ms apart) one change of heights may wait for apps to commit: about three seconds.
HEIGHT_READS = 60
# The passes apply_heights may make while an app commits more than it was asked for (its minimum height). A
# column far from its shares, such as one put back after a drag below an app's minimum, can need three; the reads
# above still bound the time.
HEIGHT_PASSES = 3


def heights_settled(heights, ratios, height):
    """Whether each tile is its share of the column's ``height``, within ``HEIGHT_SLACK``, and the column fits."""
    return (all(abs(h - r * height) <= HEIGHT_SLACK for h, r in zip(heights, ratios))
            and sum(heights) <= height + len(heights))


def apply_heights(ids, ratios, height, act=None, look=None, pause=None, budget=None):
    """Ask the windows ``ids``, which share one column, for ``ratios`` of its usable ``height``; return their
    committed heights, or None when they are not those shares (an app refused, or the column is tabbed).

    Niri keeps at most one window of a column at a fixed height and shares the rest by weights, taken from the
    heights the apps committed whenever a window that has none is given a height. So the windows are given
    heights from the second-to-last to the first, each the height that puts it in proportion to the window
    after it; the windows after it keep their proportions to each other, as Niri shares out the rest. The first
    window ends fixed. Then the median window is given its own height and reset: Niri recomputes every weight
    from the committed heights with the median's as 1, which is the weight a reset gives. The column is left
    with weights only, so tabs are full height and the shares hold on a display of another height.

    On the way, a window can be asked for less than its share, and less than its app's minimum height; the app
    then commits more than it was given and the shares are missed. When that happens, another pass starts from
    shares nearer the target, up to ``HEIGHT_PASSES``, and its requests are nearly the shares themselves; a pass
    that comes no nearer ends them. An app that snaps to whole lines of text (Foot) commits less than it is given,
    which a second pass would not improve, so it gets none.
    Each height must be within about a line of its share (``heights_settled``).
    """
    act, look, pause = act or command, look or snapshot, pause or time.sleep
    budget = budget if budget is not None else [HEIGHT_READS]

    def column_heights(*args, **kwargs):
        return globals()["column_heights"](*args, budget=budget, **kwargs)

    n, total = len(ids), sum(ratios)
    ratios = [r / total for r in ratios]
    slack = 0.05 * height

    def ask(index, px):
        act("action", "set-window-height", "--id", ids[index], f"{round(100 * px / height, 2)}%")

    heights = column_heights(ids, look, pause, fill=height)
    if tabbed(heights, height):
        return None
    nearest = float("inf")  # the furthest any app was from its share after the last pass
    for _ in range(HEIGHT_PASSES):
        clamped = False
        for k in range(n - 2, -1, -1):
            rest = sum(heights) - heights[k]
            q = ratios[k] / ratios[k + 1]
            x = q * height * heights[k + 1] / (rest + q * heights[k + 1])
            ask(k, x)
            expected = [x if i == k else h * (height - x) / rest for i, h in enumerate(heights)]
            heights = column_heights(ids, look, pause, expected, slack, asked=(k, heights[k], x))
            # Niri rounds to whole pixels; more than that is an app's minimum.
            clamped = clamped or any(h > e + 1 for h, e in zip(heights, expected))
        fixed = 0
        median = sorted(range(n), key=lambda i: heights[i])[n // 2]
        if median == fixed:
            # Giving the fixed window a height recomputes no weights, so another one takes the fixed height first.
            fixed = 1
            ask(fixed, heights[fixed])
            heights = column_heights(ids, look, pause)
            median = sorted(range(n), key=lambda i: heights[i])[n // 2]
        ask(median, heights[median])
        act("action", "reset-window-height", "--id", ids[median])
        heights = column_heights(ids, look, pause)
        error = max(abs(h - r * height) for h, r in zip(heights, ratios))
        if error > nearest - 1:
            break  # a pass that came no nearer (shares an app refuses, or an app that does not answer): no other
        nearest = error
        if not clamped:
            break
    return heights if heights_settled(heights, ratios, height) else None


def restore_heights(group, found, look=None, act=None, pause=None):
    """Give a stacked Group's column ``found`` its saved heights. Returns True when the apps have them (a
    column that already shows them is not asked again), False when they refused, and None when there is nothing
    to do: no saved heights, tabs, or no display size."""
    shares = group_store.stack_ratios(group)
    look = look or snapshot
    if not shares:
        return None
    current, _ = look()
    height = usable_height(current)
    if not height:
        return None
    ids, ratios = [w["id"] for w in found], [shares[w["app_id"]] for w in found]
    budget = [HEIGHT_READS]
    heights = column_heights(ids, look, pause or time.sleep, fill=height, budget=budget)
    if tabbed(heights, height):
        return None
    if heights_settled(heights, ratios, height):
        return True
    return bool(apply_heights(ids, ratios, height, act, look, pause, budget))


def neighbor_to_add(group, found, workspace, windows, groups, pins):
    """The single standalone window right after the Group, if it may safely join."""
    if len(group["members"]) >= MAX_MEMBERS:
        return None, f"Groups can have up to {MAX_MEMBERS} apps"
    last = max(position(w)[0] for w in found)
    column = column_windows(workspace, windows, last + 1)
    if len(column) != 1 or not eligible(column[0], workspace, windows):
        return None, "Place one standalone app window directly after the Group first"
    window = column[0]
    app = window.get("app_id")
    if sum(w.get("app_id") == app for w in windows) != 1 and not SESSION:
        return None, "That app has several windows; resolve duplicates before adding it"
    if any(app in g["members"] for g in groups) or app in pinned_apps(pins):
        return None, "That app belongs to another Group or pin"
    return window, ""


LANDED = [None]  # the window navigate focused last, for the controller's next swipe (its output's "landed")


def focus_time(window):
    """Niri's ``focus_timestamp`` of ``window``, as a sort key; never stamped sorts first. Niri stamps a window once it
    has held focus for its window switcher's debounce (750 ms by default), so a window focused briefly isn't."""
    stamp = window.get("focus_timestamp") or {}
    return stamp.get("secs", -1), stamp.get("nanos", -1)


QUEUED = "~"  # marks a swipe's starts when it ended while another swipe's landing ran (swipe_start)


def swipe_start(arg, workspace, workspaces, windows):
    """``navigate``'s direction, the workspace it moves on, and the swipe it lands, if any.

    ``arg`` is "left" or "right" from a key, or "<direction>@<start>,<start>…" from a touchpad swipe (session/swipe.py),
    with "stay" as a direction too. A swipe names each display's active window when it began, the focused display's
    first; one that was a Layer (a floating window) is "<Layer>:<tiled window>", with the tiled window last active on
    that workspace, the space beneath it. A window that has since gone or left its display's active workspace is
    passed over; with none left, there is nothing to land from and the swipe is refused.

    Niri moves the display under the pointer, whichever has focus, and its IPC doesn't say which. The swipe lands on
    the display whose active window Niri changed, from the window it had. With one display, if nothing changed, it
    lands on that display. With more, nothing changed can mean a swipe on another display that Niri snapped back or
    that had nowhere to go, so nothing moves: the focused display's place is only made whole again (direction "stay").
    A swipe that ended while another landed is marked "<direction>@~<start>…", its start being where that one landed:
    the landing may have undone Niri's snap of this swipe on the focused display, so with nothing changed it lands on
    the focused display.
    Niri's gesture leaves a Layer focused and moves the columns beneath it, which its IPC shows only once a tiled
    window has focus (``layer_to_probe``); a Layer's display has moved if its active window is neither the Layer nor
    the tiled window beneath it. A Layer on a display without focus never looks moved.

    From a Layer it moves from the space beneath it, as Niri's gesture moves the columns under a Layer and leaves the
    Layer focused. The swipe is returned as ``{"layer": window or None}``; for a key it is None."""
    direction, at, starts = (arg or "").partition("@")
    if not at:
        return arg, workspace, None
    if direction not in ("left", "right", "stay"):
        raise ValueError("Choose left, right or stay")
    queued = starts.startswith(QUEUED)
    starts = starts.removeprefix(QUEUED)
    by_id = {str(w["id"]): w for w in windows}
    active = {ws["id"]: ws for ws in workspaces if ws.get("is_active")}
    began = []
    for start in starts.split(","):
        start, _, beneath = start.partition(":")
        window = by_id.get(start)
        if window is not None and window.get("workspace_id") in active:
            began.append((window, active[window["workspace_id"]], by_id.get(beneath)))
    if not began:
        raise ValueError("The window the swipe began on is no longer on its display")
    moved = next((b for b in began if b[1].get("active_window_id") not in
                  (b[0]["id"], b[2]["id"] if b[2] else None)), None)
    if moved is None and len(active) > 1 and not queued:
        if began[0][1]["id"] != workspace["id"]:
            return "stay", {**workspace, "active_window_id": None}, {"layer": None}  # nothing here to make whole
        direction = "stay"
    window, gesture, beneath = moved or began[0]
    layer = None
    if window.get("is_floating"):
        layer = window
        tiled = [w for w in windows if w.get("workspace_id") == gesture["id"] and not w.get("is_floating")]
        # The controller's record of the last tiled window active there; else Niri's own record of when windows had
        # focus, which it only updates once a window has held focus a while (its window switcher's debounce).
        window = beneath if beneath in tiled else max(tiled, key=focus_time, default=None)
    return direction, {**gesture, "active_window_id": window and window["id"]}, {"layer": layer}


def layer_to_probe(arg, workspace, workspaces, windows):
    """The Layer a swipe began on, if it is the focused display's active window and there is more than one display:
    Niri's IPC then shows whether its gesture moved that display only after ``focus-tiling`` (``swipe_start``). With
    one display, the swipe lands there whatever Niri did, and the Layer is left focused. None otherwise."""
    direction, at, starts = (arg or "").partition("@")
    if not at or sum(1 for ws in workspaces if ws.get("is_active")) < 2:
        return None
    first = starts.removeprefix(QUEUED).split(",")[0].partition(":")[0]
    window = next((w for w in windows if str(w["id"]) == first), None)
    return window if window and window.get("is_floating") and window["id"] == workspace.get("active_window_id") \
        else None


def run(pins, op, arg, workspace, windows, socket, groups=(), display=None, swipe=None):
    """``swipe`` is a touchpad swipe's, from ``swipe_start``: ``workspace`` is then the one it lands on."""
    sync_group_pins(pins, groups)
    here = local_pins(pins, display)

    def closed(p):
        """A Group pin whose apps have no window anywhere: focusing it opens all its apps (GroupClosed)."""
        group = next((g for g in groups if g.get("id") == p.get("group_id")), None)
        return bool(group) and all_closed(group, windows)

    def describe(p):
        live = bool(pin_window(p, workspace, windows, socket, groups))
        # Not installed: an app of it has no desktop entry, so it cannot be opened (the Desk offers Unpin).
        return {"id": p["id"], "label": p.get("label", ""), "kind": "group" if "members" in p else "app",
                "group_id": p.get("group_id"), "display": p.get("display"), "size": len(p.get("members") or [1]),
                "available": live, "installed": live or installed(p.get("members") or [p.get("app_id")]),
                "closed": not live and "members" in p and closed(p),
                "window_ids": live_pin_windows(p, workspace, windows, socket, groups)}

    if op == "repair-side-group":
        repair_side_group(arg, workspace, windows, groups, pins)
        return [describe(p) for p in here]
    if op in ("pin", "pin-group", "left", "right", "move-pin-here", "create-group", "stack", "unstack") and \
            has_side_layout(workspace, windows, groups):
        raise ValueError("Return side-by-side Groups to a stack before changing pins or Groups")
    for group in groups:
        candidate = {"group_id": group["id"], "members": group["members"], "session": None}
        found = group_windows(candidate, workspace, windows, socket, groups)
        focused = next((w for w in found or [] if w["id"] == workspace.get("active_window_id")), None)
        if focused and group.get("last_focused_app") != focused["app_id"]:
            group["last_focused_app"] = focused["app_id"]
    for pin in pins:
        if "group_id" in pin:
            found = group_windows(pin, workspace, windows, socket, groups)
            focused = next((w for w in found or [] if w["id"] == workspace.get("active_window_id")), None)
            if focused:
                pin["last_focused_app"] = focused["app_id"]

    def focus_in_view(window_id, workspace, windows):
        """Focus a window with the whole of its space in view (focus_space)."""
        space = next((s for s in display_spaces(workspace, windows, groups, pins)
                      if any(m["id"] == window_id for m in s["members"])), None)
        if space is None:
            command("action", "focus-window", "--id", window_id)
        else:
            focus_space(space, next(m for m in space["members"] if m["id"] == window_id))

    def remember_focus(space, member):
        if not space.get("group_id"):
            return
        for group in groups:
            if group["id"] == space["group_id"]:
                group["last_focused_app"] = member["app_id"]
        for pin in pins:
            if pin.get("group_id") == space["group_id"]:
                pin["last_focused_app"] = member["app_id"]

    if op == "rejoin-group":
        group = find_group(groups, arg)
        if group.get("pending_layout") or group.get("layout", "stack") != "stack":
            raise ValueError("Finish the Group layout change before rejoining")
        found, _ = rejoin_plan(group, workspace, windows, pins)
        current_workspace, current_windows = snapshot()
        current, direction = rejoin_plan(group, current_workspace, current_windows, pins)
        if (current_workspace["id"] != workspace["id"]
                or current_workspace.get("active_window_id") != workspace.get("active_window_id")
                or [(w["id"], position(w)) for w in current] != [(w["id"], position(w)) for w in found]):
            raise ValueError("Group or focus changed; try again")
        ids = [w["id"] for w in current]
        stack_columns(ids, direction, workspace["id"],
                      "Could not confirm Group rejoin; saved Group remains. Check the windows before retrying")
        workspace, windows = snapshot()
        check = {"group_id": group["id"], "members": group["members"], "session": ""}
        joined = group_windows(check, workspace, windows, socket, groups)
        if not joined or [w["id"] for w in joined] != ids or split_of(joined, workspace, windows) != len(ids):
            raise ValueError("Could not confirm Group rejoin; saved Group remains. Check the windows before retrying")
        update_group_pins(pins, group, joined, socket)
        # The joined column shares its height evenly; the Group's saved heights come back, as far as its apps
        # take them. The Group is together either way, so a refusal is not an error.
        try:
            restore_heights(group, joined)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    elif op == "open-group-member":
        group = find_group(groups, arg)
        members = group["members"]
        current_workspace, current_windows = snapshot()
        if current_workspace["id"] != workspace["id"]:
            raise ValueError("Workspace changed; Group was not opened")
        candidates = [[match] if match else others
                      for match, others in (member_candidates(group, app, current_windows) for app in members)]
        known = {w["id"] for w in current_windows}
        if any(len(found) > 1 for found in candidates):
            raise ValueError("Group has multiple windows for an app; resolve duplicates before retrying")
        if any(found and found[0].get("workspace_id") != workspace["id"] for found in candidates):
            raise ValueError("A Group app is on another workspace; move it back before retrying")
        missing = [app for app, found in zip(members, candidates) if not found]
        if not missing:
            raise ValueError("All Group apps are open; stack them to rejoin the Group")
        app = missing[0]
        desktop = desktop_file(app, data_dirs())
        if not desktop:
            raise ValueError("No matching installed application for the missing Group app")
        try:
            subprocess.run(app_command(["gio", "launch", str(desktop)]), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Could not open the missing Group app") from exc
        for _ in range(30):
            time.sleep(0.5)
            current_workspace, current_windows = snapshot()
            if current_workspace["id"] != workspace["id"]:
                raise ValueError("Workspace changed while opening the Group app; check before retrying")
            found = [w for w in current_windows if w.get("app_id") == app and w["id"] not in known]
            if len(found) > 1:
                raise ValueError("Multiple windows opened; resolve duplicates before retrying")
            if found:
                if found[0].get("workspace_id") != workspace["id"]:
                    raise ValueError("The Group app opened on another workspace; move it back before retrying")
                if isinstance(group.get("bound"), dict) and group["bound"].get("session") == SESSION:
                    group["bound"]["windows"][app] = found[0]["id"]
                break
        else:
            raise ValueError("The Group app did not appear; it may still open later, so check before retrying")
    elif op == "forget-group":
        # A Group whose apps are all closed: it and its pin go, and nothing opens (Dissolve needs its apps open).
        group = find_group(groups, arg)
        if any(any(member_candidates(group, app, windows)) for app in group["members"]):
            raise ValueError("An app of this Group is open; dissolve it instead")
        groups.remove(group)
        pins[:] = [p for p in pins if p.get("group_id") != arg]
    elif op in ("create-group", "dissolve-group"):
        active = next((space for space in display_spaces(workspace, windows, groups) if space["active"]), None)
        if not active or not 2 <= len(active["members"]) <= MAX_MEMBERS:
            raise ValueError(f"Select a stack of 2 to {MAX_MEMBERS} apps first")
        apps = [w["app_id"] for w in active["members"]]
        if not all(apps) or len(set(apps)) != len(apps):
            raise ValueError("Group members must be distinct apps")
        if not SESSION and any(sum(w.get("app_id") == app for w in windows) != 1 for app in apps):
            raise ValueError("Group members must be distinct, unambiguous apps")
        if set(apps) & pinned_apps(pins):
            raise ValueError("Unpin these apps before changing their Group")
        if op == "create-group":
            if any(set(apps) & set(g["members"]) for g in groups):
                raise ValueError("An app already belongs to a saved Group; stack its members to recover it")
        elif not arg or active["group_id"] != arg or sum(g["id"] == arg for g in groups) != 1:
            raise ValueError("Select the active saved Group first")
        current_workspace, current_windows = snapshot()
        current = next((space for space in display_spaces(current_workspace, current_windows, groups) if space["active"]), None)
        if (current_workspace["id"] != workspace["id"]
                or current_workspace.get("active_window_id") != workspace.get("active_window_id")
                or not current or current["group_id"] != active["group_id"]
                or {w["id"] for w in current["members"]} != {w["id"] for w in active["members"]}):
            raise ValueError("Group or focus changed; try again")
        if op == "create-group":
            created = {"id": uuid.uuid4().hex, "label": " + ".join(w["label"] for w in active["members"]), "members": apps}
            bind_group(created, [next(w for w in windows if w["id"] == m["id"]) for m in active["members"]], windows)
            groups.append(created)
        elif active.get("group_layout") == "side-by-side":
            groups.remove(next(g for g in groups if g["id"] == arg))
        else:
            if has_side_layout(current_workspace, current_windows, groups):
                raise ValueError("Return side-by-side Groups to a stack before changing Groups")
            stacked = [next(w for w in current_windows if w["id"] == member["id"]) for member in current["members"]]
            # The columns after the Group move right as its apps get columns of their own, in the same order, and
            # this display's pinned spaces go back in pin order at the next refresh, as for Rejoin Group.
            stacked.sort(key=lambda w: position(w)[1])
            # Expel from the bottom so the separated windows keep the stack's top-to-bottom order.
            for member in reversed(stacked[1:]):
                # Only a window that shares a column is expelled: alone, the same action would join it to the next
                # column, which may be a pinned space. Checked right before each step, as Rejoin Group checks.
                # shortcut: Niri's targeted action can consume a neighbor after a race; use expel-only by ID when available.
                ws, live = snapshot()
                first = next((w for w in live if w.get("id") == stacked[0]["id"]), None)
                me = next((w for w in live if w.get("id") == member["id"]), None)
                if (ws["id"] != workspace["id"] or not first or not me or not position(first) or not position(me)
                        or position(me)[0] != position(first)[0]):
                    raise ValueError("Could not confirm separation; Group remains saved. Check its apps and retry")
                command("action", "consume-or-expel-window-right", "--id", member["id"])
            changed_workspace, changed_windows = snapshot()
            separated = [next((w for w in changed_windows if w.get("id") == member["id"]), None) for member in stacked]
            if (changed_workspace["id"] != workspace["id"]
                    or not all(eligible(w, changed_workspace, changed_windows) for w in separated)
                    or {w.get("app_id") for w in separated} != set(apps)
                    or [position(w)[0] for w in separated]
                    != list(range(position(separated[0])[0], position(separated[0])[0] + len(separated)))):
                raise ValueError("Could not confirm separation; Group remains saved. Stack its apps and retry")
            groups.remove(next(g for g in groups if g["id"] == arg))
    elif op == "add-to-group":
        group, found = live_group(groups, arg, workspace, windows, socket)
        neighbor, problem = neighbor_to_add(group, found, workspace, windows, groups, pins)
        if not neighbor:
            raise ValueError(problem)
        ws, live = snapshot()
        _, fresh = live_group(groups, arg, ws, live, socket)
        again, _ = neighbor_to_add(group, fresh, ws, live, groups, pins)
        if (ws["id"] != workspace["id"] or ws.get("active_window_id") != workspace.get("active_window_id")
                or [w["id"] for w in fresh] != [w["id"] for w in found] or not again or again["id"] != neighbor["id"]):
            raise ValueError("Group or focus changed; try again")
        if group.get("layout") == "side-by-side":
            joined = fresh + [again]
            # The new app takes an equal share; the others keep their proportions to each other.
            shares = group_store.ratios(group)
            n = len(shares) + 1
            ratios = [r * (n - 1) / n for r in shares] + [1 / n]
            measured = measured_ratios(fresh)
            display = display_width(ws) if measured else None
            before = [w / display for w in measured] if measured else shares
            for member, ratio in zip(joined, ratios):
                command("action", "set-window-width", "--id", member["id"], f"{round(ratio * 100, 2)}%")
            if not settled_ratios([w["id"] for w in joined], ratios, workspace, display):
                # The Group's apps go back to where they were, and the app to a full-width space, as spaces are.
                for member, ratio in zip(fresh, before):
                    command("action", "set-window-width", "--id", member["id"], f"{round(ratio * 100, 2)}%")
                command("action", "set-window-width", "--id", again["id"], "100%")
                raise ValueError("An app's size limits prevent an equal share; the app was not added")
            group_store.remap_ratios(group, group["members"] + [again["app_id"]])
            group_store.set_ratios(group, ratios)
        else:
            # The standalone window joins the bottom of the Group's column.
            command("action", "consume-or-expel-window-left", "--id", neighbor["id"])
            ws, live = snapshot()
            joined = [next((w for w in live if w.get("id") == w0["id"]), None) for w0 in found + [neighbor]]
            if ws["id"] != workspace["id"] or not all(joined) or split_of(joined, ws, live) != len(joined):
                raise ValueError("Could not confirm the new Group member; the Group was not changed. Check the windows")
            saved = group_store.stack_ratios(group)
            height = usable_height(ws) if saved else None
            measured = measured_heights(fresh) if height else None  # the Group's heights before the app joined
            if measured and not tabbed(measured, height):
                # Niri gives the new app the weight of a median app; with saved heights it takes an equal share
                # instead, and the others keep their proportions to each other, as side by side.
                members = group["members"] + [neighbor["app_id"]]
                shares = group_store.remapped_stack(saved, members)
                ids = [w["id"] for w in joined]
                budget = [HEIGHT_READS]  # the add's and its put-back's
                if not apply_heights(ids, [shares[w["app_id"]] for w in joined], height, budget=budget):
                    # The app leaves the column again, a space of its own after the Group, and the Group's
                    # apps go back to their heights.
                    try:
                        command("action", "consume-or-expel-window-right", "--id", neighbor["id"])
                        command("action", "set-window-width", "--id", neighbor["id"], "100%")
                        apply_heights(ids[:-1], measured, height, budget=budget)
                    except (OSError, subprocess.SubprocessError, ValueError):
                        pass
                    raise ValueError("An app's size limits prevent an equal share; the app was not added")
                group_store.remap_ratios(group, group["members"] + [neighbor["app_id"]])
                group_store.set_stack_ratios(group, shares)
            else:
                group_store.remap_ratios(group, group["members"] + [neighbor["app_id"]])
        bind_group(group, joined, windows)
        update_group_pins(pins, group, joined, socket)
    elif op == "remove-from-group":
        group, found, index = group_of_window(groups, arg, workspace, windows, socket)
        if len(found) <= 2:
            raise ValueError("A Group needs at least two apps; dissolve it instead")
        removed = found[index]
        remaining = found[:index] + found[index + 1:]
        side = group.get("layout") == "side-by-side"
        pinned = any(pin.get("group_id") == group["id"] for pin in pins)
        if side and pinned:
            raise ValueError("Stack the pinned Group before removing an app")
        ws, live = snapshot()
        _, fresh = live_group(groups, group["id"], ws, live, socket)
        if ws["id"] != workspace["id"] or [(w["id"], position(w)) for w in fresh] != [(w["id"], position(w)) for w in found]:
            raise ValueError("Group changed; try again")
        if not side:
            command("action", "consume-or-expel-window-right", "--id", removed["id"])
        elif index < len(found) - 1:
            command("action", "focus-window", "--id", removed["id"])
            ws, live = snapshot()
            _, fresh = live_group(groups, group["id"], ws, live, socket)
            if (ws["id"] != workspace["id"] or ws.get("active_window_id") != removed["id"]
                    or [(w["id"], position(w)) for w in fresh] != [(w["id"], position(w)) for w in found]):
                raise ValueError("Group or focus changed; try again")
            command("action", "move-column-to-index", position(found[-1])[0])
        ws, live = snapshot()
        kept = [next((w for w in live if w.get("id") == w0["id"]), None) for w0 in remaining]
        out = next((w for w in live if w.get("id") == removed["id"]), None)
        expected = len(kept) if not side else 1
        if (ws["id"] != workspace["id"] or not all(kept) or split_of(kept, ws, live) != expected
                or not eligible(out, ws, live)
                or (side and position(out)[0] != position(kept[-1])[0] + 1)):
            raise ValueError("Could not confirm the app left the Group; the Group was not changed. Check the windows")
        group_store.remap_ratios(group, [w["app_id"] for w in remaining])
        if side:
            # The remaining apps keep their proportions to each other and fill the row the app left. The app has
            # left already, so this is best effort: a failed request must not stop the Group being saved without it.
            try:
                for member, ratio in zip(kept, group_store.ratios(group)):
                    command("action", "set-window-width", "--id", member["id"], f"{round(ratio * 100, 2)}%")
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            # Likewise in a stack, for the column's height. The app is a space of its own already, so a refused
            # height is not reported: the switcher shows the column as it is.
            try:
                restore_heights(group, kept)
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
        update_group_pins(pins, group, kept, socket)
    elif op in ("member-left", "member-right"):
        group, found, index = group_of_window(groups, arg, workspace, windows, socket)
        target = index + (-1 if op == "member-left" else 1)
        if not 0 <= target < len(found):
            raise ValueError("This app is already at that end of the Group")
        side = group.get("layout") == "side-by-side"
        if not side and split_of(found, workspace, windows) != len(found):
            raise ValueError("Keep or restore the Group order before moving apps")
        moved = found[:]
        moved[index], moved[target] = moved[target], moved[index]
        member = found[index]
        command("action", "focus-window", "--id", member["id"])
        ws, live = snapshot()
        _, fresh = live_group(groups, group["id"], ws, live, socket)
        if (ws["id"] != workspace["id"] or ws.get("active_window_id") != member["id"]
                or [(w["id"], position(w)) for w in fresh] != [(w["id"], position(w)) for w in found]):
            raise ValueError("Group or focus changed; try again")
        if side:
            command("action", "move-column-" + ("left" if target < index else "right"))
        else:
            command("action", "move-window-" + ("up" if target < index else "down"))
        ws, live = snapshot()
        live_moved = [next((w for w in live if w.get("id") == w0["id"]), None) for w0 in moved]
        if ws["id"] != workspace["id"] or not all(live_moved) or split_of(live_moved, ws, live) != (1 if side else len(moved)):
            raise ValueError("Member move interrupted; check the Group and keep its current order if needed")
        group_store.remap_ratios(group, [w["app_id"] for w in moved])
        update_group_pins(pins, group, live_moved, socket)
        remember_focus({"group_id": group["id"]}, member)
    elif op == "resize":
        step = resize_focused(arg, workspace, windows, groups)
        if step:
            return run(pins, *step, workspace, windows, socket, groups, display)
    elif op == "settle-resize":
        ident, before, edges, own = settle_arg(arg)
        if own:
            put_back_sizes(ident, workspace, windows, groups, socket)
        else:
            settle_resize(ident, workspace, windows, groups, socket, before, edges)
    elif op in ("member-wider", "member-narrower"):
        group, found, index = group_of_window(groups, arg, workspace, windows, socket)
        if group.get("layout") != "side-by-side":
            raise ValueError("Only apps side by side can be made wider or narrower")
        measured = measured_ratios(found)
        display = display_width(workspace) if measured else None
        # Shares of the display, as the switcher shows them.
        before = [w / display for w in measured] if measured else group_store.ratios(group)
        direction = 1 if op == "member-wider" else -1
        values, neighbor = resized(before, index, direction * RESIZE_STEP)
        if not can_resize(before, index, direction):
            raise ValueError("That app is already as wide as it can be" if direction > 0
                             else "That app is already as narrow as it can be")
        for member in (found[index], found[neighbor]):
            command("action", "set-window-width", "--id", member["id"],
                    f"{round(values[found.index(member)] * 100, 2)}%")
        settled = settled_ratios([w["id"] for w in found], values, workspace, display)
        if not settled:
            # Both apps go back to where they were, rather than where the refusing app left them.
            for member in (found[index], found[neighbor]):
                command("action", "set-window-width", "--id", member["id"],
                        f"{round(before[found.index(member)] * 100, 2)}%")
            raise ValueError("An app's size limits prevent that width; the Group keeps its widths")
        group_store.set_ratios(group, values)
        remember_focus({"group_id": group["id"]}, found[index])
    elif op in ("member-taller", "member-shorter"):
        group, found, _ = group_of_window(groups, arg, workspace, windows, socket)
        if group.get("layout", "stack") != "stack":
            raise ValueError("Only apps in a stack can be made taller or shorter")
        # Top to bottom, as the switcher shows them: a stack is recognized in any order of its apps.
        found = sorted(found, key=lambda w: position(w)[1])
        index = next(i for i, w in enumerate(found) if str(w["id"]) == str(arg))
        height = display_height(workspace)
        measured = measured_heights(found)
        if not measured:
            raise ValueError("Niri did not report the apps' heights; check the windows")
        if tabbed(measured, height):
            raise ValueError("Tabs have no heights; show the Group as a stack first")
        # Shares of the column's usable height, as the switcher shows them.
        before = [h / height for h in measured]
        direction = 1 if op == "member-taller" else -1
        if not can_resize(before, index, direction):
            raise ValueError("That app is already as tall as it can be" if direction > 0
                             else "That app is already as short as it can be")
        values, _ = resized(before, index, direction * RESIZE_STEP)
        ids = [w["id"] for w in found]
        budget = [HEIGHT_READS]  # the step's and its put-back's
        if not apply_heights(ids, values, height, budget=budget):
            # Both apps go back to their heights, rather than where the refusing app left them; the others
            # keep theirs. Best effort, as for widths: the step has failed either way. A column that is still
            # as it was (an app that did not answer) is not asked again.
            try:
                _, live = snapshot()
                now = measured_heights([next((w for w in live if w.get("id") == i), {}) for i in ids])
                if not now or not heights_settled(now, before, height):
                    apply_heights(ids, before, height, budget=budget)
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
            raise ValueError("An app's size limits prevent that height; the Group keeps its heights")
        group_store.set_stack_ratios(group, {w["app_id"]: v for w, v in zip(found, values)})
        remember_focus({"group_id": group["id"]}, found[index])
    elif op == "make-layer":
        window = next((w for w in windows if w["id"] == workspace.get("active_window_id")), None)
        if not window or window.get("workspace_id") != workspace["id"]:
            raise ValueError("Select an app window first")
        if window.get("is_floating"):
            raise ValueError("This app is already a Layer")
        if group_of(window, groups, windows):
            raise ValueError("Remove this app from its Group before making it a Layer")
        if window.get("app_id") in pinned_apps(pins):
            raise ValueError("Unpin this app before making it a Layer")
        if not eligible(window, workspace, windows):
            raise ValueError("Separate this app from its stack before making it a Layer")
        float_as_layer(window["id"], layer_output(workspace))
    elif op == "open-layer":
        desktop = desktop_file(arg, data_dirs())
        if not desktop:
            raise ValueError("No matching installed application")
        expected = launching.entry_app_ids(desktop)
        known = {w["id"] for w in windows}
        try:
            subprocess.run(app_command(["gio", "launch", str(desktop)]), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Could not open the application") from exc
        for _ in range(30):
            time.sleep(0.5)
            current, live = snapshot()
            if current["id"] != workspace["id"]:
                raise ValueError("Workspace changed while opening the Layer")
            new = [w for w in live if w["id"] not in known and launching.is_app_window(w, expected)]
            if new:
                break
        else:
            raise ValueError("The app did not open a new window here; it may already be running elsewhere")
        if len(new) != 1 or new[0].get("workspace_id") != workspace["id"]:
            raise ValueError("The app opened more than one window or opened elsewhere; it was left as it is")
        if not new[0].get("is_floating"):
            # Niri reactivates the column the window was opened from, so closing the Layer returns there.
            float_as_layer(new[0]["id"], layer_output(workspace))
    elif op == "layer-to-space":
        window = layer_window(arg, workspace, windows)
        command("action", "move-window-to-tiling", "--id", window["id"])
        # A space is a full-width column, as Flow opens apps; the Layer's compact size does not carry over.
        command("action", "set-window-width", "--id", window["id"], "100%")
        command("action", "reset-window-height", "--id", window["id"])
        command("action", "focus-window", "--id", window["id"])
    elif op == "layer-to-group":
        layer = layer_window(arg, workspace, windows)
        command("action", "focus-tiling")
        ws, live = snapshot()
        beneath = next((space for space in display_spaces(ws, live, groups, pins) if space["active"]), None)
        if not beneath or not beneath.get("group_id"):
            command("action", "focus-window", "--id", layer["id"])
            raise ValueError("The space beneath this Layer is not a Group")
        try:
            group, found = live_group(groups, beneath["group_id"], ws, live, socket)
        except ValueError:
            command("action", "focus-window", "--id", layer["id"])
            raise
        app = layer.get("app_id")
        problem = (f"Groups can have up to {MAX_MEMBERS} apps" if len(group["members"]) >= MAX_MEMBERS
                   else "That app is already in this Group; a Group holds one window of each app"
                   if app in group["members"]
                   else "That app belongs to another Group or pin" if not app or app in pinned_apps(pins)
                   or any(app in g["members"] for g in groups) else "")
        if problem:
            command("action", "focus-window", "--id", layer["id"])
            raise ValueError(problem)
        # Tiled after the Group's last column, the Layer is the neighbor that add-to-group takes in;
        # side by side, add-to-group gives it an equal share.
        command("action", "focus-window", "--id", found[-1]["id"])
        command("action", "focus-window", "--id", layer["id"])
        command("action", "move-window-to-tiling", "--id", layer["id"])
        command("action", "set-window-width", "--id", layer["id"], "100%")
        command("action", "reset-window-height", "--id", layer["id"])
        ws, live = snapshot()
        try:
            run(pins, "add-to-group", group["id"], ws, live, socket, groups, display)
        except ValueError as exc:
            raise ValueError(f"The Layer is now a space after the Group but did not join it: {exc}") from exc
        command("action", "focus-window", "--id", layer["id"])
    elif op == "close-layer":
        window = layer_window(arg, workspace, windows)
        command("action", "close-window", "--id", window["id"])
    elif op == "choose-member":
        group_id, _, ident = (arg or "").partition(":")
        group = find_group(groups, group_id)
        window = next((w for w in windows if str(w.get("id")) == ident), None)
        if not window or window.get("app_id") not in group["members"]:
            raise ValueError("That window is not one of this Group's apps")
        match, others = member_candidates(group, window["app_id"], windows)
        if match or len(others) < 2 or window not in others:
            raise ValueError("This Group app is not ambiguous; nothing to choose")
        if window.get("workspace_id") != workspace["id"]:
            raise ValueError("Choose a window on this workspace")
        if window.get("is_floating") or not position(window):
            raise ValueError("Make this Layer a space before choosing it for the Group")
        if not SESSION:
            raise ValueError("Cannot identify this Niri session; the window was not chosen")
        known = group_members(group, windows)  # members that are already unambiguous stay as they are
        bound = {w["app_id"]: w["id"] for w in known if w}
        bound[window["app_id"]] = window["id"]
        group["bound"] = {"session": SESSION, "windows": bound, "chosen": True}
    elif op == "forget-choice":
        # Undo a wrong choice: this session's windows for the Group are forgotten and can be chosen again.
        group = find_group(groups, arg)
        if any(space.get("group_id") == group["id"] for space in display_spaces(workspace, windows, groups, pins)):
            raise ValueError("The Group is working; nothing to choose again")
        bound = group.get("bound")
        if not (SESSION and isinstance(bound, dict) and bound.get("session") == SESSION and bound.get("chosen")):
            raise ValueError("No window was chosen for this Group in this session")
        group.pop("bound")
    elif op == "adopt-group-order":
        group = find_group(groups, arg)
        if group.get("pending_layout"):
            raise ValueError("Finish the Group layout change first")
        found = live_order(group, workspace, windows, pins, groups)
        if [w["app_id"] for w in found] == group["members"]:
            raise ValueError("The Group already has this order")
        group_store.remap_ratios(group, [w["app_id"] for w in found])
        update_group_pins(pins, group, found, socket)
    elif op == "pin":
        # With a window ID (the Platform API), that window is pinned without moving focus.
        if arg is not None and not str(arg).isdigit():
            raise ValueError("Choose a window to pin by its number")
        target = int(arg) if arg is not None else workspace.get("active_window_id")
        window = next((w for w in windows if w["id"] == target), None)  # eligible() below keeps it to this workspace
        if not window:
            raise ValueError("Select one non-floating app window to pin")
        if window.get("is_floating"):
            raise ValueError("Select one non-floating app window to pin")
        pos = position(window)
        stack = column_windows(workspace, windows, pos[0]) if pos and window.get("workspace_id") == workspace["id"] else []
        if len(stack) > 1:
            apps = [w.get("app_id") for w in stack]
            matches = [g for g in groups if set(g.get("members", [])) == set(apps)]
            if len(matches) != 1:
                raise ValueError("Create a Group from this stack before pinning it")
            pin_group(pins, matches[0], workspace, windows, socket, groups, display)
            window = None
        if window:
            if not eligible(window, workspace, windows):
                raise ValueError("Select one non-floating app window to pin")
            if window["app_id"] in pinned_apps(pins):
                raise ValueError("This app is already pinned")
            pins.append({"id": uuid.uuid4().hex, "label": window.get("title") or window["app_id"],
                         "app_id": window["app_id"], "window_id": window["id"], "session": socket,
                         "display": display})
    elif op == "pin-group":
        matches = [g for g in groups if g.get("id") == arg]
        if len(matches) != 1:
            raise ValueError("Select a saved Group")
        pin_group(pins, matches[0], workspace, windows, socket, groups, display)
    elif op == "group-view":
        active = next((space for space in display_spaces(workspace, windows, groups) if space["active"]), None)
        if not arg or not active or active["group_id"] != arg:
            raise ValueError("Select the active saved Group first")
        current_workspace, current_windows = snapshot()
        current = next((space for space in display_spaces(current_workspace, current_windows, groups) if space["active"]), None)
        if (current_workspace["id"] != workspace["id"]
                or current_workspace.get("active_window_id") != workspace.get("active_window_id")
                or not current or current["group_id"] != arg
                or {w["id"] for w in current["members"]} != {w["id"] for w in active["members"]}):
            raise ValueError("Group or focus changed; try again")
        group = next(g for g in groups if g["id"] == arg)
        found = group_members(group, current_windows)
        found = sorted(found, key=lambda w: position(w)[1]) if None not in found else []
        heights, height = measured_heights(found), usable_height(current_workspace)
        # shortcut: Niri toggles only the focused column; use a targeted action if it becomes available.
        command("action", "toggle-column-tabbed-display")
        if group.get("layout", "stack") == "stack" and heights and height and tabbed(heights, height):
            # Leaving tabs: Niri keeps the stack's weights through them, but a drag while they showed resizes the tabs
            # as one and leaves a height fixed. The saved heights come back, and the apps are waited for, so the
            # sizes they commit are Flow's (session/flow_controller.py settles only those made outside its locks).
            try:
                restore_heights(group, found)
            except (OSError, subprocess.SubprocessError, ValueError):
                pass  # best effort, as after a move: the stack is whole, and the heights are only its look
    elif op == "move-pin-here":
        if display is None:
            raise ValueError("This display cannot be identified; pins were not moved")
        pin_store.move_here(pins, arg, display)
    elif op in ("unpin", "focus", "left", "right"):
        index = next((i for i, p in enumerate(pins) if p["id"] == arg), None)
        if index is None:
            raise ValueError("Pinned space no longer exists")
        if op == "unpin":
            pins.pop(index)
        elif op == "focus":
            pin = pins[index]
            window = pin_window(pin, workspace, windows, socket, groups)
            if "members" in pin:
                group = next((g for g in groups if g.get("id") == pin.get("group_id")), None)
                closed_apps = [app for app in group["members"] if not any(member_candidates(group, app, windows))] \
                    if not window and group else []
                if closed_apps and not installed(closed_apps):
                    raise ValueError("An app of this pinned Group is not installed; unpin it from the Desk")
                if closed_apps and all_closed(group, windows):
                    raise GroupClosed(group["id"], pin["id"])  # every app of it is closed: all are opened
                if closed_apps:  # some of it open: Open all would take those windows in, so one at a time
                    raise ValueError("An app of this pinned Group is closed; open it from Spaces (Open missing app)")
                if not window:
                    raise ValueError("This pinned Group is unavailable or no longer one stack")
                found = group_windows(pin, workspace, windows, socket, groups)
                pin["session"], pin["window_id"], pin["window_ids"] = socket, window["id"], [w["id"] for w in found]
                focus_in_view(window["id"], workspace, windows)
                command("action", "close-overview")
            elif not window and not any(w.get("app_id") == pin["app_id"] for w in windows):
                desktop = desktop_file(pin["app_id"], data_dirs())
                if not desktop:
                    raise ValueError("This pinned app is not installed; unpin it from the Desk")
                try:
                    subprocess.run(app_command(["gio", "launch", str(desktop)]), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError) as exc:
                    raise ValueError("Could not open the pinned application") from exc
                workspace_id = workspace["id"]
                for _ in range(30):
                    time.sleep(0.5)
                    workspace, windows = snapshot()
                    if workspace["id"] != workspace_id:
                        raise ValueError("Workspace changed while opening pinned app")
                    if any(w.get("app_id") == pin["app_id"] for w in windows):
                        break
                window = resolve(pin, windows, socket)
            if "members" not in pin and not eligible(window, workspace, windows):
                raise ValueError("This pinned app is unavailable or ambiguous")
            if "members" not in pin:
                pin["session"], pin["window_id"] = socket, window["id"]
                command("action", "focus-window", "--id", window["id"])
                command("action", "close-overview")
        else:
            if display is not None and pins[index].get("display") != display:
                raise ValueError("Move this pin to this display before reordering it")
            pin_store.swap(pins, arg, op, display)
    elif op in ("stack", "unstack"):
        active = next((w for w in windows if w["id"] == workspace.get("active_window_id")), None)
        pos = active and position(active)
        if not pos or active.get("is_floating") or active.get("workspace_id") != workspace["id"]:
            raise ValueError("Select a tiled window first")
        current = column_windows(workspace, windows, pos[0])
        stack = current + column_windows(workspace, windows, pos[0] + 1) if op == "stack" else current
        if op == "stack" and (len(current) >= MAX_MEMBERS or len(stack) != len(current) + 1):
            raise ValueError(f"Select a column of up to {MAX_MEMBERS - 1} windows with one single window to its right")
        if op == "unstack" and len(stack) < 2:
            raise ValueError("Select a stack of windows")
        if any(group_of(w, groups, windows) for w in stack):
            raise ValueError("Use Dissolve Group or the Group's member controls to change a saved Group")
        if any(w.get("app_id") in pinned_apps(pins) for w in stack):
            raise ValueError("Unpin these windows before stacking or separating")
        command("action", "consume-window-into-column" if op == "stack" else "expel-window-from-column")
    elif op == "navigate":
        if arg not in ("left", "right", "stay") or (arg == "stay" and swipe is None):
            raise ValueError("Choose left or right")
        if swipe is not None:
            layer = swipe["layer"]  # swipe_start found the space beneath it
        else:
            focused = next((w for w in windows if w["id"] == workspace.get("active_window_id")), None)
            layer = focused if focused and focused.get("is_floating") else None
            if layer:
                # From a Layer, move from the space beneath it: Niri remembers that column.
                command("action", "focus-tiling")
                workspace, windows = snapshot()
        destinations = display_spaces(workspace, windows, groups, pins)
        index = next((i for i, space in enumerate(destinations) if space["active"]), None)
        target = index + {"left": -1, "right": 1}.get(arg, 0) if index is not None else None
        if swipe is not None and target is not None and not 0 <= target < len(destinations):
            target = index  # a swipe past the first or last space lands back where it began
        if layer and (target is None or not 0 <= target < len(destinations)):
            command("action", "focus-window", "--id", layer["id"])  # nowhere to go: keep the Layer
        if index is not None:
            if 0 <= target < len(destinations):
                selected = destinations[target]
                pin = next((p for p in pins if p.get("group_id") and p["group_id"] == selected.get("group_id")), None)
                member = next((w for w in selected["members"] if pin and w["app_id"] == pin.get("last_focused_app")), None)
                member = member or next(w for w in selected["members"] if w["id"] == selected["id"])
                focus_space(selected, member)
                LANDED[0] = member["id"]
                if layer and target == index:
                    # A swipe from a Layer that moved no place: the space beneath is whole again, the Layer keeps focus.
                    command("action", "focus-window", "--id", layer["id"])
                    LANDED[0] = layer["id"]
                else:
                    remember_focus(selected, member)
    elif op == "focus-member":
        if arg not in ("up", "down"):
            raise ValueError("Choose up or down")
        current = next((space for space in display_spaces(workspace, windows, groups, pins) if space["active"]), None)
        if current and current.get("group_layout") == "side-by-side":
            index = next(i for i, member in enumerate(current["members"]) if member["active"])
            target = index + (-1 if arg == "up" else 1)
            if 0 <= target < len(current["members"]):
                member = current["members"][target]
                command("action", "focus-window", "--id", member["id"])
                remember_focus(current, member)
        else:
            command("action", "focus-window-" + arg)
    elif op == "focus-window":
        window = next((w for w in windows if str(w["id"]) == arg and w["workspace_id"] == workspace["id"]), None)
        if not window:
            raise ValueError("This window is no longer available")
        command("action", "focus-window", "--id", window["id"])
        space = next((s for s in display_spaces(workspace, windows, groups, pins)
                      if s.get("group_id") and any(w["id"] == window["id"] for w in s["members"])), None)
        if space:
            member = next(w for w in space["members"] if w["id"] == window["id"])
            remember_focus(space, member)
    elif op == "focus-in-view":
        # A notification's window (focus-sender, in _run_locked), with its whole space in view: the Group's ends
        # first, then the window (focus_space).
        window = next((w for w in windows if str(w["id"]) == arg and w["workspace_id"] == workspace["id"]), None)
        if not window:
            raise ValueError("This window is no longer available")
        space = next((s for s in display_spaces(workspace, windows, groups, pins)
                      if any(w["id"] == window["id"] for w in s["members"])), None)
        if space:
            member = next(w for w in space["members"] if w["id"] == window["id"])
            focus_space(space, member)
            remember_focus(space, member)
        else:
            command("action", "focus-window", "--id", window["id"])  # a Layer
        command("action", "close-overview")
    elif op not in ("refresh", "observe"):
        raise ValueError("Unknown action")
    here = local_pins(pins, display)
    if op not in ("focus", "focus-window", "focus-in-view", "focus-member", "navigate", "stack", "unstack", "group-view", "create-group",
                  "dissolve-group", "open-group-member", "rejoin-group", "add-to-group", "remove-from-group",
                  "member-left", "member-right", "adopt-group-order", "member-wider", "member-narrower",
                  "member-taller", "member-shorter", "resize", "settle-resize", "make-layer", "open-layer", "layer-to-space",
                  "close-layer", "choose-member", "layer-to-group", "observe", "forget-choice"):
        reconcile(here, workspace, windows, socket, groups)
    return [describe(p) for p in here]


def live_order(group, workspace, windows, pins, groups):
    """Members in their current on-screen order, when the layout is otherwise intact."""
    found = group_members(group, windows)
    if any(w is None or w.get("workspace_id") != workspace["id"] or w.get("is_floating") or not position(w)
           for w in found):
        raise ValueError("Group apps are missing, ambiguous, or on another workspace")
    if group.get("layout", "stack") == "side-by-side":
        ordered = sorted(found, key=lambda w: position(w)[0])
        if split_of(ordered, workspace, windows) != 1:
            raise ValueError("Group apps must be single windows in adjacent columns")
    else:
        ordered = sorted(found, key=lambda w: position(w)[1])
        if split_of(ordered, workspace, windows) != len(ordered):
            raise ValueError("Group apps must be the only windows in one stack")
    return ordered


def saved_groups(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        groups = group_store.migrate(data.get("groups", [])) if isinstance(data, dict) else []
        if not isinstance(groups, list):
            return []
        return [g for g in groups if isinstance(g, dict) and isinstance(g.get("id"), str)
                and isinstance(g.get("label"), str) and valid_members(g.get("members"))]
    except (OSError, ValueError):
        return []


def layers(workspace, windows, shaped=()):
    """Floating windows on the workspace: Layers over its spaces, never spaces themselves.

    ``shaped`` marks the ones Flow shaped, which follow rotation; other floating windows keep their size.
    """
    return [{"id": w["id"], "label": w.get("title") or w.get("app_id") or "Application",
             "app_id": w.get("app_id") or "", "app_name": app_name(w.get("app_id")),
             "active": w["id"] == workspace.get("active_window_id"), "shaped": str(w["id"]) in shaped}
            for w in windows if w.get("workspace_id") == workspace["id"] and w.get("is_floating")]


def layer_output(workspace):
    """The logical size of the workspace's output, or None when Niri does not report it."""
    try:
        logical = (display_state()[0].get(workspace.get("output")) or {}).get("logical") or {}
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        return None
    size = logical.get("width"), logical.get("height")
    return size if all(isinstance(v, int) and v > 0 for v in size) else None


def orientation_of(size):
    return "portrait" if size[1] > size[0] else "landscape"


def layer_memory():
    """The Layers Flow shaped in this Niri session and the orientation each was shaped for.

    Only run_locked sets STATE, so nothing outside a locked action, tests included, touches the file.
    """
    path = STATE / "layer-shapes.json" if STATE else None
    try:
        data = json.loads(path.read_text()) if path and path.exists() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict) or data.get("session") != SESSION or not isinstance(data.get("layers"), dict):
        data = {"session": SESSION, "layers": {}}
    return path, data


def save_layer_memory(path, data, before):
    if path and json.dumps(data, sort_keys=True) != before:
        try:
            path.write_text(json.dumps(data))
        except OSError:
            pass


def remember_layer(window_id, size):
    path, data = layer_memory()
    if path and size:
        before = json.dumps(data, sort_keys=True)
        data["layers"][str(window_id)] = orientation_of(size)
        save_layer_memory(path, data, before)


def follow_rotation(outputs, workspaces, windows):
    """Give each Layer Flow shaped the shape of its output's current orientation; True if any changed.

    Floating windows Flow did not shape, such as app dialogs, are never touched.
    """
    path, data = layer_memory()
    if not path:
        return False
    before = json.dumps(data, sort_keys=True)
    floating = {str(w["id"]): w for w in windows if w.get("is_floating")}
    data["layers"] = {key: shape for key, shape in data["layers"].items() if key in floating}
    if not data["layers"]:
        save_layer_memory(path, data, before)
        return False
    changed = False
    for key, size in layers_to_reshape(data["layers"], outputs, workspaces, windows):
        shape_layer(int(key), size)
        data["layers"][key] = orientation_of(size)
        changed = True
    save_layer_memory(path, data, before)
    return changed


def layers_to_reshape(shaped, outputs, workspaces, windows):
    """The Layers Flow shaped (``shaped``: window ID → orientation) whose output now has another orientation,
    with that output's logical size. Only reads."""
    floating = {str(w["id"]): w for w in windows if w.get("is_floating")}
    where = {ws["id"]: ws.get("output") for ws in workspaces}
    found = []
    for key, orientation in shaped.items():
        if key not in floating:
            continue
        logical = ((outputs or {}).get(where.get(floating[key].get("workspace_id"))) or {}).get("logical") or {}
        if logical.get("width") and logical.get("height"):
            size = (logical["width"], logical["height"])
            if orientation_of(size) != orientation:
                found.append((key, size))
    return found


def float_as_layer(window_id, size=None):
    """Lift one window out of the strip; the columns around it close up and keep their sizes."""
    command("action", "move-window-to-floating", "--id", window_id)
    shape_layer(window_id, size)
    remember_layer(window_id, size)
    command("action", "focus-window", "--id", window_id)


def shape_layer(window_id, size):
    """In landscape a Layer is a compact centered window; in portrait a bottom sheet across the output,
    leaving the top of the space in view."""
    if size and size[1] > size[0]:
        command("action", "set-window-width", "--id", window_id, "100%")
        command("action", "set-window-height", "--id", window_id, f"{round(SHEET_HEIGHT * 100)}%")
        command("action", "move-floating-window", "--id", window_id, "-x", "0",
                "-y", str(size[1] - round(size[1] * SHEET_HEIGHT)))
    else:
        command("action", "set-window-width", "--id", window_id, LAYER_SIZE[0])
        command("action", "set-window-height", "--id", window_id, LAYER_SIZE[1])
        # Niri centers by the window's current size, so wait for the client to commit the new one.
        # Floating sizes are relative to the working area, so any change of height counts as committed.
        def height():
            return next((w.get("layout", {}).get("tile_size", [0, 0])[1] for w in snapshot()[1]
                         if w.get("id") == window_id), None)

        expected = size[1] * float(LAYER_SIZE[1].rstrip("%")) / 100 if size else None
        initial = height() if size else None
        for _ in range(10):
            time.sleep(0.1)
            if expected is None:
                break
            current = height()
            if current is None or current != initial or abs(current - expected) <= 16:
                break
        command("action", "center-window", "--id", window_id)


def layer_window(arg, workspace, windows):
    window = next((w for w in windows if str(w.get("id")) == str(arg) and w.get("workspace_id") == workspace["id"]
                   and w.get("is_floating")), None)
    if not window:
        raise ValueError("This Layer is no longer open here")
    return window


def display_spaces(workspace, windows, groups=(), pins=(), display=None, height=None):
    """Represent each tiled column once; floating windows are Layers, not spaces.

    ``display`` and ``height`` are the display's logical width and height, which a Group's shares are of.
    """
    current = [w for w in windows if w.get("workspace_id") == workspace["id"]
               and not w.get("is_floating") and position(w)]
    current.sort(key=lambda w: position(w) or [99999, 0])
    columns = []
    for w in current:
        pos = position(w)
        key = ("column", pos[0])
        if not columns or columns[-1][0] != key:
            columns.append((key, []))
        columns[-1][1].append({"id": w["id"], "label": w.get("title") or w.get("app_id") or "Application",
                              "app_id": w.get("app_id") or "", "app_name": app_name(w.get("app_id")),
                              "active": w["id"] == workspace.get("active_window_id")})
    result = []
    skip = set()
    for index, (_, members) in enumerate(columns):
        if index in skip:
            continue
        for group in groups:
            if group.get("layout") != "side-by-side" or group.get("pending_layout"):
                continue
            candidate = {"group_id": group["id"], "members": group["members"], "session": None}
            found = group_windows(candidate, workspace, windows, "", groups)
            n = len(found or [])
            if (found and members[0]["id"] == found[0]["id"] and index + n <= len(columns)
                    and all(columns[index + i][1][0]["id"] == found[i]["id"] for i in range(1, n))):
                joined = [m for i in range(n) for m in columns[index + i][1]]
                pin = next((p for p in pins if p.get("group_id") == group["id"]), {})
                last = pin.get("last_focused_app") or group.get("last_focused_app")
                selected = next((w for w in joined if w["active"]),
                                next((w for w in joined if w["app_id"] == last), joined[0]))
                widths = measured_ratios(found)
                # Shares of the display's width (``display``), so a row that does not fit shows as such.
                exact = [w / (display or sum(widths)) for w in widths] if widths else group_store.ratios(group)
                shares = [round(100 * f) for f in exact]
                result.append({"id": selected["id"], "label": group["label"], "group_id": group["id"],
                               "group_layout": "side-by-side", "auto_layout": group.get("auto_layout", False),
                               "active": any(w["active"] for w in joined), "members": joined,
                               "shares": shares})
                skip.update(range(index + 1, index + n))
                break
        else:
            group = None
        if group:
            continue
        selected = next((w for w in members if w["active"]), members[0])
        app_ids = [w["app_id"] for w in members]
        matches = [g for g in groups if g.get("layout", "stack") == "stack" and not g.get("pending_layout")
                   and valid_members(app_ids) and set(g["members"]) == set(app_ids)
                   and {w["id"] for w in group_members(g, windows) if w} == {m["id"] for m in members}]
        group = matches[0] if len(matches) == 1 and sum(g["id"] == matches[0]["id"] for g in groups) == 1 else None
        if group and not any(w["active"] for w in members):
            pin = next((p for p in pins if p.get("group_id") == group["id"]), {})
            last = pin.get("last_focused_app") or group.get("last_focused_app")
            selected = next((w for w in members if w["app_id"] == last), selected)
        space = {"id": selected["id"], "label": group["label"] if group else " + ".join(w["label"] for w in members),
                 "group_id": group["id"] if group else None, "group_layout": "stack" if group else None,
                 "auto_layout": group.get("auto_layout", False) if group else False,
                 "active": any(w["active"] for w in members), "members": members}
        if group:
            space["order_changed"] = [w["app_id"] for w in members] != group["members"]
            heights = measured_heights([next(w for w in windows if w["id"] == m["id"]) for m in members])
            space["tabbed"] = bool(heights) and tabbed(heights, height or sum(heights))
            if heights and not space["tabbed"]:
                # Shares of the column's usable height, top to bottom; with no display size, shares of the
                # column's total, as for widths.
                space["shares"] = [round(100 * h / (height or sum(heights))) for h in heights]
        result.append(space)
    for space in result:
        if space.get("group_id"):
            group = next(g for g in groups if g["id"] == space["group_id"])
            found = [next(w for w in windows if w["id"] == m["id"]) for m in space["members"]]
            neighbor, _ = neighbor_to_add(group, found, workspace, windows, groups, pins)
            space["can_add"] = bool(neighbor)
            space["add_label"] = (neighbor.get("title") or neighbor.get("app_id")) if neighbor else ""
            space["can_remove"] = len(space["members"]) > 2 and not (
                space["group_layout"] == "side-by-side" and any(p.get("group_id") == group["id"] for p in pins))
    return result


def incomplete_groups(workspace, windows, groups, pins):
    """Describe retained Groups without guessing missing window identities."""
    workspace_ids = {w.get("workspace_id") for w in windows if w.get("workspace_id") is not None}
    visible = {space["group_id"] for ident in workspace_ids
               for space in display_spaces({"id": ident}, windows, groups)}
    result = []
    for group in groups:
        if group["id"] in visible:
            continue
        candidates = [[match] if match else others
                      for match, others in (member_candidates(group, app, windows) for app in group["members"])]
        missing = [app for app, found in zip(group["members"], candidates) if not found]
        can_rejoin = can_repair = can_adopt = False
        can_resume = bool(group.get("pending_layout")) and all(
            len(found) == 1 and found[0].get("workspace_id") == workspace["id"] for found in candidates)
        if group.get("pending_layout"):
            status = "Layout change interrupted; finish it when every Group app is available."
        elif any(len(found) > 1 for found in candidates):
            status = ("Several windows match a Group app; choose the ones that belong to it."
                      if any(len(found) > 1 and any(w.get("workspace_id") == workspace["id"] for w in found)
                             for found in candidates)
                      else "Several windows of a Group app are on another workspace; choose them there.")
        elif any(found and found[0].get("workspace_id") != workspace["id"] for found in candidates):
            status = "A Group app is on another workspace."
        elif missing and not installed(missing):
            status = "Not installed: " + ", ".join(app_name(app) or app for app in missing if not installed([app])) + "."
        elif missing:
            # Every member closed, yet a window of one is open (opened apart since its bound window closed): Open
            # all would take it in, so the apps open one at a time.
            status = (("Every Group app is closed." if all_closed(group, windows) else
                       "A window of a Group app is open outside the Group; open the others one at a time.")
                      if len(missing) == len(group["members"])
                      else "A Group app is closed." if len(missing) == 1
                      else f"{len(missing)} Group apps are closed.")
        elif group.get("layout") == "side-by-side":
            try:
                _, columns = side_group_repair_plan(group, workspace, windows, groups, pins)
                if columns == list(range(columns[0], columns[0] + len(columns))):
                    raise ValueError("Group members are already adjacent")
                can_repair = True
                status = "Group members are separated by a safe standalone window; repair their order."
            except ValueError as exc:
                status = str(exc) + "."
                try:
                    live_order(group, workspace, windows, pins, groups)
                    can_adopt = True
                    status = "Group apps were moved into a new order; keep it or move them back."
                except ValueError:
                    pass
        else:
            try:
                rejoin_plan(group, workspace, windows, pins)
                can_rejoin = True
                status = "Every Group app is open; rejoin them as a Group."
            except ValueError as exc:
                status = str(exc) + "."
        can_open = bool(missing) and installed(missing) and not any(len(found) > 1 or
                       (found and found[0].get("workspace_id") != workspace["id"]) for found in candidates)
        # Every app closed: Open all opens them at once (flow-recovery open-group), and Forget Group removes the
        # Group and its pin without opening anything.
        every_closed = len(missing) == len(group["members"]) and all_closed(group, windows)
        # Several windows of a member app: the user says which one, never Flow.
        choices = [{"app": app, "app_name": app_name(app) or app,
                    "windows": [{"id": w["id"], "label": w.get("title") or app} for w in found
                                if w.get("workspace_id") == workspace["id"] and not w.get("is_floating")
                                and position(w)]}
                   for app, found in zip(group["members"], candidates) if len(found) > 1]
        choices = [choice for choice in choices if len(choice["windows"]) > 0]
        bound = group.get("bound")
        can_forget = bool(SESSION and isinstance(bound, dict) and bound.get("session") == SESSION and bound.get("chosen"))
        result.append({"id": group["id"], "label": group["label"], "status": status,
                       "can_open": can_open, "can_rejoin": can_rejoin, "can_resume_layout": can_resume,
                       "can_repair": can_repair, "can_adopt_order": can_adopt, "choices": choices,
                       "can_forget_choice": can_forget,
                       "can_open_all": can_open and every_closed, "can_forget_group": every_closed,
                       "missing_app": missing[0] if can_open else ""})
    return result


def side_group_repair_plan(group, workspace, windows, groups, pins):
    """Return the saved-order members and their columns, without guessing identities."""
    matches = [g for g in groups if g.get("id") == group.get("id")]
    if (len(matches) != 1 or matches[0] is not group or group.get("layout") != "side-by-side"
            or group.get("pending_layout")):
        raise ValueError("Saved side-by-side Group is missing or transitioning")
    found = group_members(group, windows)
    if any(w is None for w in found):
        raise ValueError("Group members are missing or ambiguous")
    if any(w.get("workspace_id") != workspace["id"] for w in found):
        raise ValueError("A Group member is on another workspace")
    if any(w.get("is_floating") or not position(w) for w in found):
        raise ValueError("Group members must be standalone tiled windows")
    columns = [position(w)[0] for w in found]
    if any(b <= a for a, b in zip(columns, columns[1:])):
        raise ValueError("Restore the saved Group member order before repair")
    claimed_apps = {app for other in groups if other.get("id") != group["id"]
                    for app in other.get("members", [])}
    pinned = pinned_apps(pins)
    for member, column in zip(found, columns):
        if [w["id"] for w in column_windows(workspace, windows, column)] != [member["id"]]:
            raise ValueError("Group members must be the only windows in their columns")
    for col in range(columns[0] + 1, columns[-1]):
        if col in columns:
            continue
        neighbors = column_windows(workspace, windows, col)
        if len(neighbors) != 1:
            raise ValueError("An intervening column is missing or stacked; resolve it manually")
        neighbor = neighbors[0]
        if (not neighbor.get("app_id") or neighbor.get("app_id") in claimed_apps
                or neighbor.get("app_id") in pinned):
            raise ValueError("An intervening window belongs to another Group or pin")
    return found, columns


def repair_side_group(group_id, workspace, windows, groups, pins):
    group = find_group(groups, group_id)
    found, columns = side_group_repair_plan(group, workspace, windows, groups, pins)
    first = columns[0]
    goal = list(range(first, first + len(columns)))
    if columns == goal:
        raise ValueError("Group members are already adjacent")
    active = workspace.get("active_window_id")
    ids = [w["id"] for w in found]

    def checked(expected_columns, expected_focus):
        ws, live = snapshot()
        plan, live_columns = side_group_repair_plan(group, ws, live, groups, pins)
        if (ws["id"] != workspace["id"] or ws.get("active_window_id") != expected_focus
                or [w["id"] for w in plan] != ids or live_columns != expected_columns):
            raise ValueError("Group, workspace, or focus changed during repair")
        return ws, live

    checked(columns, active)
    try:
        current = list(columns)
        focus = active
        for index in range(1, len(ids)):
            if current[index] == first + index:
                continue
            # shortcut: Niri IPC calls are not atomic; revalidation narrows but cannot close the compositor race.
            command("action", "focus-window", "--id", ids[index])
            focus = ids[index]
            checked(current, focus)
            command("action", "move-column-to-index", first + index)
            # Columns between the target and the old place shift right; later members keep theirs.
            current = current[:index] + [first + index] + current[index + 1:]
            checked(current, focus)
        if active in {w["id"] for w in snapshot()[1]} and active != focus:
            ws, live = checked(goal, focus)
            if not any(w.get("id") == active and w.get("workspace_id") == workspace["id"] for w in live):
                raise ValueError("Focus or Group changed; previous focus was not restored")
            command("action", "focus-window", "--id", active)
            checked(goal, active)
        return
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Side-by-side repair interrupted; inspect the windows and retry") from exc


def change_group_layout(state, groups, pins, group_id, workspace, windows, socket, resume=False, allow_unfocused=False):
    group = find_group(groups, group_id)
    source = group.get("layout", "stack")
    target = group.get("pending_layout") if resume else ("side-by-side" if source == "stack" else "stack")
    if (resume and not target) or (not resume and group.get("pending_layout")):
        raise ValueError("Finish the interrupted Group layout change first")
    claims = [pin for pin in pins if set(group["members"]) & set(pin.get("members", [pin.get("app_id")]))]
    if len(claims) > 1 or any(pin.get("group_id") != group_id or
                              set(pin.get("members", [])) != set(group["members"]) for pin in claims):
        raise ValueError("Unpin conflicting apps before changing the Group layout")
    n = len(group["members"])
    goal = 1 if target == "side-by-side" else n

    def layout_windows(layout, ws, live):
        clean = {k: v for k, v in group.items() if k != "pending_layout"}
        clean["layout"] = layout
        current_groups = [clean if g["id"] == group_id else g for g in groups]
        candidate = {"group_id": group_id, "members": group["members"], "session": None}
        return group_windows(candidate, ws, live, socket, current_groups)

    if resume:
        ordered = group_members(group, windows)
        split = split_of(ordered, workspace, windows) if all(ordered) else None
        if split is None:
            raise ValueError("Group layout is unavailable or ambiguous; check every Group app")
    else:
        ordered = layout_windows(source, workspace, windows)
        if not ordered:
            raise ValueError("Group layout is unavailable or ambiguous; check every Group app")
        split = split_of(ordered, workspace, windows)
        if split != (n if source == "stack" else 1):
            raise ValueError("Restore the saved Group member order before changing layout")
        if not allow_unfocused and workspace.get("active_window_id") not in {w["id"] for w in ordered}:
            raise ValueError("Select the Group before changing its layout")
    ids = [w["id"] for w in ordered]
    active = workspace.get("active_window_id")
    workspace_id = workspace["id"]

    def checked(expected):
        ws, live = snapshot()
        found = [next((w for w in live if w.get("id") == ident), None) for ident in ids]
        if (ws["id"] != workspace_id or ws.get("active_window_id") != active or not all(found)
                or [w.get("app_id") for w in found] != group["members"]
                or split_of(found, ws, live) != expected):
            raise ValueError("Group or focus changed; check the windows and finish the layout change")
        return found

    checked(split)
    if not resume:
        if source == "side-by-side" and measured_ratios(ordered):
            group_store.set_ratios(group, measured_ratios(ordered))
        if source == "stack":
            # The heights on screen are kept, as widths are, those the user changed with Niri's own keys too;
            # not those of tabs.
            heights, height = measured_heights(ordered), usable_height(workspace)
            if heights and height and not tabbed(heights, height):
                group_store.set_stack_ratios(group, {w["app_id"]: h for w, h in zip(ordered, heights)})
        group["pending_layout"] = target
        group_store.write(state / "groups.json", groups)
    try:
        while split != goal:
            # shortcut: Niri's targeted action can consume a neighbor after a race; use expel-only/consume-only by ID when available.
            if split > goal:
                command("action", "consume-or-expel-window-right", "--id", ids[split - 1])
                split -= 1
            else:
                command("action", "consume-or-expel-window-left", "--id", ids[split])
                split += 1
            checked(split)
        ratios = group_store.ratios(group)
        for index, ident in enumerate(ids if target == "side-by-side" else ids[:1]):
            checked(goal)
            command("action", "set-window-width", "--id", ident,
                    f"{round(ratios[index] * 100, 2)}%" if target == "side-by-side" else "100%")
            checked(goal)
        if target == "side-by-side":
            # Allow clients to commit the sizes requested by Niri.
            time.sleep(0.2)
            display = None
            for attempt in range(11):
                widths = measured_ratios(checked(goal))
                if widths:
                    display = display or display_width(workspace)
                if not widths or widths_settled(widths, ratios, display):
                    break
                if attempt == 10:
                    raise ValueError("Application size constraints prevent the saved proportions")
                time.sleep(0.1)
        else:
            # The stack shares its height evenly as its apps join it; its saved heights come back, as far as the
            # apps take them. A stack is where a Group goes when it does not fit side by side, so a refused
            # height does not stop the change: the saved heights are kept for next time.
            restore_heights(group, checked(goal))
            checked(goal)
        group["layout"] = target
        group.pop("pending_layout", None)
        group_store.write(state / "groups.json", groups)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError(f"Group layout change interrupted: {exc}. Check the windows and choose Finish layout change") from exc


def move_plan(groups, workspace, destination, windows):
    """What moving the active space takes: (group, windows to move by column, windows already moved).

    A Group moves whole, in its saved order. A side-by-side Group whose first apps already reached the
    destination (an interrupted move) continues after them; any other split Group must be repaired first.
    """
    active = next((w for w in windows if w["id"] == workspace.get("active_window_id")), None)
    if not active or active.get("workspace_id") != workspace["id"]:
        raise ValueError("Select the space to move first")
    group = group_of(active, groups, windows)
    if active.get("is_floating") or not position(active):
        raise ValueError("Make this Layer a space before moving it to another display")
    if not group:
        return None, [column_windows(workspace, windows, position(active)[0])[0]], []
    if group.get("pending_layout"):
        raise ValueError("Finish the Group layout change first")
    found = group_members(group, windows)
    if not all(found) or any(w.get("is_floating") or not position(w) for w in found):
        raise ValueError("Group apps are missing or ambiguous; repair the Group before moving it")
    here = [w for w in found if w.get("workspace_id") == workspace["id"]]
    there = [w for w in found if w.get("workspace_id") == destination["id"]]
    side = group.get("layout", "stack") == "side-by-side"
    if len(here) == len(found):
        split = split_of(found, workspace, windows)
        if split != (1 if side else len(found)):
            raise ValueError("Repair the Group before moving it to another display")
        return group, found if side else found[:1], []
    if (side and here and len(here) + len(there) == len(found) and found[:len(there)] == there
            and split_of(there, destination, windows) == 1 and split_of(here, workspace, windows) == 1):
        return group, here, there
    raise ValueError("Group apps are on different workspaces; repair the Group before moving it")


def move_to_display(pins, groups, target_key, connected, workspaces, workspace, windows, socket,
                    outputs=None, state=None):
    """Move the active app, stack or Group to another connected display as one destination.

    Niri inserts a moved column after the destination's active column, so each column is moved
    with the previously moved one active there; the space keeps its order and focus. A pinned
    space joins the end of the destination's pinned spaces. Niri calls are separate requests:
    an interrupted Group move leaves its first apps on the destination, and moving again finishes it.
    A side-by-side Group that no longer fits there is stacked rather than cut off: when its apps refuse
    their saved proportions, or when it follows orientation and the destination is portrait. Returns
    the new focused workspace, its windows, and a notice for the user, or "".
    """
    target = next((name for name, record in connected.items() if record["key"] == target_key), None)
    if target is None:
        raise ValueError("That display is not connected")
    if target == workspace.get("output"):
        raise ValueError("This space is already on that display")
    destination = next((ws for ws in workspaces if ws.get("output") == target and ws.get("is_active")), None)
    if destination is None:
        raise ValueError("That display has no active workspace")
    group, columns, moved = move_plan(groups, workspace, destination, windows)
    active = workspace.get("active_window_id")
    ids = {w["id"] for w in moved}
    for column in columns:
        ids.update(w["id"] for w in column_windows(workspace, windows, position(column)[0]))
    if group:
        claims = [p for p in pins if p.get("group_id") == group["id"]]
    else:
        claims = [p for p in pins if "members" not in p and (resolve(p, windows, socket) or {}).get("id") in ids]
    anchor = moved[-1]["id"] if moved else None
    if anchor is None:
        # Never insert inside a side-by-side Group that is active on the destination.
        there = next((space for space in display_spaces(destination, windows, groups, pins) if space["active"]), None)
        if there and there.get("group_layout") == "side-by-side":
            anchor = there["members"][-1]["id"]
    try:
        for column in columns:
            if anchor:
                command("action", "focus-window", "--id", anchor)
            command("action", "focus-window", "--id", column["id"])
            command("action", "move-column-to-monitor", target)
            anchor = column["id"]
        command("action", "focus-window", "--id", active)
    except (OSError, subprocess.SubprocessError) as exc:
        if not group or anchor is None:
            raise
        raise ValueError(f"Moving the Group stopped part-way: {exc}. Select one of its apps still on this "
                         "display and move it again") from exc
    workspace, windows = snapshot()
    if (workspace.get("output") != target or workspace["id"] != destination["id"]
            or any(w.get("workspace_id") != destination["id"] for w in windows if w["id"] in ids)
            or len([w for w in windows if w["id"] in ids]) != len(ids)):
        raise ValueError("The space did not arrive on that display; check its windows and move it again")
    # Every window is there, so its pin is too, even if a later step needs the user's attention.
    for pin in claims:
        if pin.get("display") != target_key:
            pin_store.move_here(pins, pin["id"], target_key)
    ordered = group_members(group, windows) if group else []
    side = bool(group) and group.get("layout", "stack") == "side-by-side"
    if group and split_of(ordered, workspace, windows) != (1 if side else len(ordered)):
        raise ValueError("The Group arrived out of order; repair it on that display")
    notice = ""
    if group and not side:
        # Niri keeps a column's weights on another display, but a height fixed in pixels would not be a share.
        # The stack has arrived whole, so this is best effort.
        try:
            restore_heights(group, ordered)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    if side:
        saved = group_store.ratios(group)
        for ident, ratio in zip([w["id"] for w in ordered], saved):
            command("action", "set-window-width", "--id", ident, f"{round(ratio * 100, 2)}%")
        logical = ((outputs or {}).get(target) or {}).get("logical") or {}
        portrait = logical.get("height", 0) > logical.get("width", 0)
        # Unknown width: stack it rather than leave a row that may not fit.
        fits = bool(logical.get("width")) and settled_ratios([w["id"] for w in ordered], saved, workspace,
                                                             logical["width"])
        if not fits or (group.get("auto_layout") and portrait):
            workspace, windows = snapshot()
            change_group_layout(state, groups, pins, group["id"], workspace, windows, socket, allow_unfocused=True)
            group_store.set_ratios(group, saved)  # keep the proportions for when it fits side by side again
            group_store.write(state / "groups.json", groups)
            side = False
            label = connected[target]["label"]
            notice = (f"{group['label']} was stacked to fit {label}" if not fits
                      else f"{group['label']} was stacked for the portrait {label}")
    if claims:
        # Pin reconciliation is paused beside side-by-side Groups, so place the moved pin explicitly:
        # it joins the end of this display's pinned spaces, its columns in order.
        workspace, windows = snapshot()
        live = {w["id"]: w for w in windows}
        if group:
            placed = group_members(group, windows)
            placed = placed if side else placed[:1]
        else:
            placed = [live[columns[-1]["id"]]]

        def width_of(pin):
            found = group_windows(pin, workspace, windows, socket, groups) if pin.get("group_id") else None
            return len(found) if found and split_of(found, workspace, windows) == 1 else 1

        width = sum(width_of(p) for p in local_pins(pins, target_key)
                    if p["id"] != claims[0]["id"] and pin_window(p, workspace, windows, socket, groups))
        start = position(placed[0])[0]
        if start != width + 1:
            sequence = list(enumerate(placed))
            for index, member in (sequence if width + 1 < start else reversed(sequence)):
                command("action", "focus-window", "--id", member["id"])
                command("action", "move-column-to-index", width + 1 + index)
            command("action", "focus-window", "--id", active)
    workspace, windows = snapshot()
    return workspace, windows, notice


def output_order(outputs, name):
    logical = (outputs.get(name) or {}).get("logical") or {}
    return logical.get("x", 0), logical.get("y", 0), name


def other_pins(pins, display, displays, connected, ambiguous, workspaces, windows, socket, groups):
    """Pins owned by other, disconnected or unidentified displays, with where they stand."""
    labels = {}
    result = []
    for pin in pins:
        if display is not None and pin.get("display") == display:
            continue
        key = pin.get("display")
        state = pin_store.status(key, connected, ambiguous)
        if key not in labels:
            labels[key] = next((r["label"] for r in connected.values() if r["key"] == key), None) or \
                          (displays.get(key, {}).get("label") if key else None) or "No display"
        live_ids = next((ids for ws in workspaces if (ids := live_pin_windows(pin, ws, windows, socket, groups))), [])
        live = bool(live_ids)
        result.append({"window_ids": live_ids, "id": pin["id"], "label": pin["label"], "kind": "group" if "members" in pin else "app",
                       "size": len(pin.get("members") or [1]), "group_id": pin.get("group_id"), "display": key, "display_label": labels[key],
                       "display_name": pin_store.display_name(displays.get(key)) if key else "",
                       "display_state": state, "available": live})
    return result


def run_locked(state, op=None, arg=None, emit=True, reshape=True):
    """Run one action and return Flow's state after it; Group bindings apply only while it runs, in this Niri
    session. The action and its argument default to the command line's, and the state is printed unless
    ``emit`` is false. Without ``reshape``, Layers whose display turned are not reshaped (that runs Niri
    actions and waits for them); the state then says ``"reshape_due": true`` when one is
    (session/flow_controller.py leaves it to a ``flow-spaces refresh`` of its own)."""
    global SESSION, STATE
    if op is None:
        op = sys.argv[1] if len(sys.argv) > 1 else "refresh"
        arg = sys.argv[2] if len(sys.argv) > 2 else None
    LANDED[0] = None
    try:
        result = _run_locked(state, op, arg, reshape)
    finally:
        SESSION = STATE = None
    if op == "navigate" and isinstance(result, dict):
        result["landed"] = LANDED[0]  # the window it focused last: where the controller's next swipe begins
    if op == "focus-app" and isinstance(result, dict):
        result["focused"] = LANDED[0]  # the app's window it went to; null: none is open (flow-search starts the app)
    if op == "resize" and isinstance(result, dict) and trial_log.enabled():
        # Super+Minus and Super+Equal (Shift for heights) on a place's window: a rearrangement, by Flow's keys.
        focused = next((w["id"] for w in result.get("all_windows") or [] if w.get("focused")), None)
        place = trial_log.place_windows(result, app_name).get(focused)
        if place:
            trial_log.record("rearranged", place=place, how="Flow's keys")
    if emit:
        print(json.dumps(result))
    return result


def _run_locked(state, op, arg, reshape=True):
    requested = op
    reshape_due = False
    path = state / "spaces.json"
    with (state / "spaces.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pins, displays = pin_store.read(path)
        before = json.dumps([pins, displays], sort_keys=True)
        workspace, windows, outputs, workspaces = full_state()
        connected, ambiguous = pin_store.identities(outputs, pin_store.shared_serials(displays), displays)
        socket = session_id()
        global SESSION, STATE
        SESSION, STATE = socket, state
        groups = group_store.load(state)
        before_groups = json.dumps(groups, sort_keys=True)
        sync_group_pins(pins, groups)

        def locate(pin):
            places = [ws.get("output") for ws in workspaces if ws.get("is_active") and ws.get("output") in connected
                      and pin_window(pin, ws, windows, socket, groups)]
            return places[0] if len(places) == 1 else None

        pin_store.migrate(pins, displays, connected, locate)
        screen_order = [connected[name]["key"] for name in sorted(connected, key=lambda n: output_order(outputs, n))]
        pin_store.assign_numbers(displays, screen_order)

        def here(ws):
            record = connected.get(ws.get("output"))
            return record["key"] if record else None

        display = here(workspace)
        if op != "observe" and not reshape:
            reshape_due = bool(layers_to_reshape(layer_memory()[1]["layers"], outputs, workspaces, windows))
        elif op != "observe" and follow_rotation(outputs, workspaces, windows):
            # A Layer took its rotated output's shape; focus stays where it was.
            if workspace.get("active_window_id"):
                command("action", "focus-window", "--id", workspace["active_window_id"])
            workspace, windows = snapshot()
        swipe = None
        if op == "navigate":
            # A swipe lands on the display Niri moved, which need not have focus (swipe_start).
            probed = layer_to_probe(arg, workspace, workspaces, windows)
            if probed:
                command("action", "focus-tiling")
                workspaces = display_state()[1]  # focus-tiling changes only which window has focus
            arg, workspace, swipe = swipe_start(arg, workspace, workspaces, windows)
            if probed and probed["workspace_id"] != workspace["id"]:
                # The swipe was on another display: the Layer the probe took focus from gets it back there.
                command("action", "focus-window", "--id", probed["id"])
            display = here(workspace)
        notice = ""
        if op == "focus-number":
            # "D:S" — pinned space S of display number D (0 is Main), as typed with Super or Super+Alt.
            try:
                number, index = (int(part) for part in (arg or "").split(":"))
            except ValueError:
                raise ValueError("Choose a display and pinned space number") from None
            key = pin_store.by_number(displays, number)
            name = "The main display" if number == 0 else f"External {number}"
            live = {record["key"] for record in connected.values()}
            if number == 0 and key not in live and live:
                # With Main away (a closed laptop on a dock), Super+number uses the lowest-numbered display.
                key = min(live, key=lambda k: displays.get(k, {}).get("number", 99))
                name = pin_store.display_name(displays.get(key))
                notice = f"The main display is not connected; using {name}"
            if key is None:
                raise ValueError(f"{name} has not been connected" if number else "No main display is set")
            if pin_store.status(key, connected, ambiguous) != "connected":
                raise ValueError(f"{name} is not connected")
            owned = local_pins(pins, key)
            if not 1 <= index <= len(owned):
                raise ValueError(f"{name} has no pinned space {index}")
            op, arg = "focus", owned[index - 1]["id"]
        elif op == "make-main":
            pin_store.make_main(displays, arg)
            op, arg = "refresh", None
        elif op in ("focus-sender", "focus-app"):
            # A click on a notification: the window that sent it, on whichever display and workspace it is. Niri's
            # focus-window goes to its workspace (and display); the in-view focus then shows its whole space. No window,
            # or windows of several apps that nothing tells apart: nothing moves (the app's own default action ran).
            # An app chosen in Search or Apps (focus-app, by its desktop entry) goes the same way to its window, the
            # one focused last; with none, nothing moves, the result's "focused" is null, and flow-search starts it.
            window = sender_window(arg, windows) if op == "focus-sender" else entry_window(arg, windows)
            if window is None:
                # focus-app runs for flow-search, which only observes Flow's state: with no window it moves nothing
                # and writes nothing, as search's listing does.
                op, arg = ("refresh" if op == "focus-sender" else "observe"), None
            else:
                if window.get("workspace_id") != workspace["id"]:
                    command("action", "focus-window", "--id", window["id"])
                    workspace, windows = snapshot()
                    if workspace["id"] != window.get("workspace_id"):
                        if op == "focus-app":
                            raise WindowNotShown("Focus changed; the app's window was not shown")
                        raise ValueError("Focus changed; the notification's app was not shown")
                    display = here(workspace)
                LANDED[0] = window["id"]
                op, arg = "focus-in-view", str(window["id"])
        if op == "focus":
            pin = next((p for p in pins if p["id"] == arg), None)
            owner = pin and pin.get("display")
            if pin and display is not None and owner != display:
                if pin_store.status(owner, connected, ambiguous) == "connected":
                    connector = next(name for name, record in connected.items() if record["key"] == owner)
                    command("action", "focus-monitor", connector)
                    workspace, windows = snapshot()
                    if workspace.get("output") != connector:
                        raise ValueError("Display focus changed; the pinned space was not opened")
                    display = owner
                else:
                    # A pin whose display is gone is focused where its window is; it is never launched here.
                    places = [(ws, pin_window(pin, ws, windows, socket, groups)) for ws in workspaces]
                    places = [(ws, w) for ws, w in places if w]
                    if len(places) != 1:
                        raise ValueError("This space is pinned on a display that is not connected; "
                                         "move it to this display to open it here")
                    command("action", "focus-window", "--id", places[0][1]["id"])
                    command("action", "close-overview")
                    workspace, windows = snapshot()
                    display = here(workspace)
                    op = "refresh"
        for pin in pins:
            if "members" in pin:
                found = group_windows(pin, workspace, windows, socket, groups)
                if found and (pin.get("session") != socket or pin.get("window_ids") != [w["id"] for w in found]):
                    pin["session"], pin["window_id"], pin["window_ids"] = socket, found[0]["id"], [w["id"] for w in found]
                continue
            window = resolve(pin, windows, socket)
            if window and (pin.get("session") != socket or pin.get("window_id") != window["id"]):
                pin["session"], pin["window_id"] = socket, window["id"]
        if op == "move-to-display":
            try:
                workspace, windows, notice = move_to_display(pins, groups, arg, connected, workspaces, workspace,
                                                             windows, socket, outputs, state)
            except (ValueError, OSError, subprocess.SubprocessError):
                if before != json.dumps([pins, displays], sort_keys=True):
                    pin_store.write(path, pins, displays)
                raise
            before_groups = json.dumps(groups, sort_keys=True) if notice else before_groups
            outputs, workspaces = display_state()
            display = here(workspace)
            result = run(pins, "refresh", None, workspace, windows, socket, groups, display)
        elif op == "repair-side-group":
            run(pins, op, arg, workspace, windows, socket, groups, display)
            workspace, windows = snapshot()
            result = run(pins, "refresh", None, workspace, windows, socket, groups, display)
        elif op == "toggle-auto-layout":
            active = next((space for space in display_spaces(workspace, windows, groups, pins)
                           if space["active"] and space.get("group_id") == arg), None)
            matches = [group for group in groups if group["id"] == arg]
            if not active or len(matches) != 1:
                raise ValueError("Select the active saved Group first")
            matches[0]["auto_layout"] = not matches[0].get("auto_layout", False)
            result = run(pins, "refresh", None, workspace, windows, socket, groups, display)
        elif op == "auto-layout":
            automatic = [space for space in display_spaces(workspace, windows, groups, pins)
                         if space.get("auto_layout")]
            if automatic:
                logical = outputs.get(workspace.get("output"), {}).get("logical")
                if not logical or not logical.get("width") or not logical.get("height"):
                    raise ValueError("Cannot determine output size for automatic Group layout")
                target = "stack" if logical["height"] > logical["width"] else "side-by-side"
                changed = next((space for space in automatic if space["group_layout"] != target), None)
                if changed:
                    change_group_layout(state, groups, pins, changed["group_id"], workspace, windows, socket,
                                        allow_unfocused=True)
                    workspace, windows = snapshot()
                    before_groups = json.dumps(groups, sort_keys=True)
            result = run(pins, "refresh", None, workspace, windows, socket, groups, display)
        elif op in ("group-layout", "resume-group-layout"):
            if op == "group-layout":
                for group in groups:
                    if group["id"] == arg and group.get("auto_layout"):
                        group["auto_layout"] = False
                        group_store.write(state / "groups.json", groups)
            change_group_layout(state, groups, pins, arg, workspace, windows, socket, op == "resume-group-layout")
            workspace, windows = snapshot()
            before_groups = json.dumps(groups, sort_keys=True)
            result = run(pins, "refresh", None, workspace, windows, socket, groups, display)
        else:
            result = run(pins, op, arg, workspace, windows, socket, groups, display, swipe)
        if op in ("dissolve-group", "open-group-member", "rejoin-group", "add-to-group", "remove-from-group",
                  "member-left", "member-right", "member-wider", "member-narrower", "member-taller",
                  "member-shorter", "resize", "settle-resize", "make-layer", "open-layer", "layer-to-space", "close-layer", "layer-to-group"):
            workspace, windows = snapshot()
        # Groups recognized here are bound to their windows, so other windows of their apps stay apart.
        for space in display_spaces(workspace, windows, groups, pins):
            if space.get("group_id"):
                group = find_group(groups, space["group_id"])
                bind_group(group, [next(w for w in windows if w["id"] == m["id"]) for m in space["members"]], windows)
        if op == "observe":
            before_groups = json.dumps(groups, sort_keys=True)  # observing never writes state
        if before_groups != json.dumps(groups, sort_keys=True):
            try:
                group_store.write(state / "groups.json", groups)
            except OSError as exc:
                if op == "dissolve-group":
                    raise ValueError("Could not confirm Group update; if it remains saved, stack its apps and retry") from exc
                raise ValueError("Could not confirm Group update; check the Group state before retrying") from exc
        if op != "observe" and before != json.dumps([pins, displays], sort_keys=True):
            pin_store.write(path, pins, displays)
        ordered = sorted((w for w in windows if w.get("workspace_id") == workspace["id"]),
                         key=lambda w: (position(w) or [99999, 0]))
        visible = [{"id": w["id"], "label": w.get("title") or w.get("app_id") or "Application",
                    "app_id": w.get("app_id") or "", "active": w["id"] == workspace.get("active_window_id")}
                   for w in ordered]
        record = connected.get(workspace.get("output"))
        logical = (outputs.get(workspace.get("output")) or {}).get("logical") or {}
        return {"pins": result, "windows": visible,
                "spaces": display_spaces(workspace, windows, groups, pins, logical.get("width"),
                                         usable_height(workspace, logical.get("height"))),
               "layers": layers(workspace, windows, layer_memory()[1]["layers"]),
               "incomplete_groups": incomplete_groups(workspace, windows, groups, pins),
               "other_pins": other_pins(pins, display, displays, connected, ambiguous, workspaces, windows, socket, groups),
               "display": {"key": display, "label": record["label"] if record else workspace.get("output") or "",
                           "name": pin_store.display_name(displays.get(display)),
                           "number": (displays.get(display) or {}).get("number"),
                           # The connector the shell puts the work view's Island and indicators, Desk and Overview on.
                           "output": workspace.get("output") or ""},
               "display_count": len(connected),
               # The shell runs automatic Group layout when a Group does not suit this.
               "orientation": orientation_of((logical["width"], logical["height"]))
                              if logical.get("width") and logical.get("height") else "",
               # output: the connector, for the shell's surfaces that follow a display (the clock pill on Main); mode:
               # its current mode in physical pixels, which tells a notched MacBook's panel (ADR-0014) at any scale.
               "displays": [{"key": key, "label": displays[key].get("label", ""),
                             "name": pin_store.display_name(displays[key]),
                             "number": displays[key].get("number"), "current": key == display,
                             "output": (connector := next((name for name, record in connected.items() if record["key"] == key), "")),
                             "mode": physical_mode(outputs.get(connector))}
                            for key in screen_order],
               "notice": notice,
               "all_windows": [{"id": w["id"], "app_id": w.get("app_id") or "", "pid": w.get("pid"),
                                "title": w.get("title") or "", "workspace_id": w.get("workspace_id"),
                                # Niri's keyboard focus: false while Desk, a launcher or the overview
                                # holds the keyboard, though the window stays the workspace's active one.
                                "focused": w.get("is_focused") is True}
                               for w in windows],
               "action": requested, **({"reshape_due": True} if reshape_due else {})}


def main():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "flow"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / "session.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run_locked(state)


if __name__ == "__main__":
    # A shell restart does not end this action, but it closes the pipes it prints to (session/orphan_io.py).
    kept = orphan_io.guard()
    code = 0
    try:
        main()
    except (ValueError, KeyError, OSError, json.JSONDecodeError, subprocess.CalledProcessError) as exc:
        print(json.dumps(error_answer(exc)))
        code = 1
    finally:
        orphan_io.finish(kept)
    sys.exit(code)
