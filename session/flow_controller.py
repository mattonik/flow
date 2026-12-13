#!/usr/bin/env python3
"""Flow's resident controller (docs/engineering/ADR-0011-resident-controller.md).

One process per session reads Niri's event stream, and runs Flow's refresh in-process, with the code and locks
of ``flow-spaces refresh``, when the events ask for one. The shell, and the Platform API while the shell runs,
read Flow's state from it over a Unix socket instead of starting ``flow-spaces`` per event. Actions still run as
``flow-spaces <action>``: they wait on apps and on Niri, which a resident loop must never do. For the same
reason, Layers to reshape after a display turned are left to a ``flow-spaces refresh`` process of its own, and a
Group app resized by something other than Flow (a drag with the mouse) to a ``flow-spaces settle-resize`` process,
once its size has stopped changing for ``RESIZE_QUIET`` and the shell says the user's input has too.

Protocol, one JSON object per line on ``socket_path()``:

- ``{"watch": true}``: from now on the client gets ``{"state": ...}`` whenever Flow's state changes (and the
  current one at once), and ``{"event": ...}`` for the Niri events in ``FORWARDED``.
- ``{"refresh": N}``: refresh as soon as the locks allow, e.g. when Desk opens or an action finished. The client
  gets ``{"state": ..., "refreshed": N}`` once it has run, even if nothing changed.
- ``{"get": "observe"}``: answered with ``{"reply": <observe state>}``, read fresh, never written.
- ``{"get": "stats"}``: answered with ``{"reply": {...counters}}``, for tests/niri_performance_smoke.py.
- ``{"input_idle": bool}``: from the shell, whether the user's input has been still for ``RESIZE_QUIET``. While a
  client says it has not, no resize is settled: Niri as released says nothing when a drag ends. Flow's Niri
  (patches/niri-resize-edges.patch) does, in each window's ``interactive_resize_edges``: with it, a resize is
  settled once the drag has ended and sizes have been still, whatever the input, and the settle knows the edge held.
  A resize that comes while recovery runs, or just after a Flow action let go of the locks (``AFTERGLOW``), is the
  app's own, not a drag: the Group's saved sizes are put back, after recovery.
- ``{"notifications": [...], "renewed": [ids]}``: from the shell, every notification it tracks, each
  ``{"id", "app_name", "desktop_entry", "pid", "body"}``, whenever that list changes; ``renewed`` names those replaced
  with new text. Watching clients get ``{"unread": {window id: count}}`` whenever the notifications not yet seen
  change, by the window each came from (session/notify_sender.py), and the current one when they start watching.
  A notification is seen once the focus has rested on its app for ``SEEN_REST`` with no Flow action running.

With the seat's touchpads (session/swipe.py, ADR-0021), a sideways three-finger swipe lands on a place: when the
fingers lift, the controller starts ``flow-spaces navigate <direction>@<window>,…`` with each display's active window
when the swipe began. A swipe that begins while the previous one's landing still runs starts from where that one landed.
Refreshes wait from a swipe's first finger to its landing, for up to ``SWIPE_HOLD``.
``{"get": "stats"}`` lists the last landings in ``swipes``.

Watching clients get ``{"in_use": {"camera": [...], "microphone": [...], "screen": [...]}}`` whenever what uses the
camera, the microphone or the screen changes, and the current one when they start watching (session/in_use.py;
ADR-0023): the screen from Niri's cast events, the camera and the microphone from PipeWire's graph, which the installed
controller reads from ``pw-dump --monitor``, started again if it ends.

Watching clients also get ``{"resize_refused": "..."}`` when such a resize was put back (spaces.settle_resize), and
``{"oom_killed": {"app", "app_id", "unit", "reason"}}`` each time systemd-oomd closes an
app of this user's (session/oom_notice.py; ADR-0019), for the shell to say so. The installed controller watches
oomd's signal through ``gdbus monitor``, started again if it ends.

When a Chromium web app's process opens a floating window of no app ID while that web app has the focus (Chromium's
"… is sharing your screen" bar, when Teams starts a screen share), the controller hands the focus back to the web app
once Niri has given it to the new one (``focus_back_to``; IMPLEMENTATION_STATUS, ADR-0020's check 6).

A state that cannot be read is ``{"state": {"error": "..."}}``, as ``flow-spaces`` prints it.

For ADR-0020's daily log (session/trial_log.py), while ``FLOW_TRIAL_LOG=1``, the controller records the rearrangements
Niri's events show (``trial_log.Rearrangements`` says what counts), an app that systemd-oomd closed, a place that has
windows again, and, for each window that closes, starts ``trial_log app-closed`` to look for its process's core dump.
"""
import collections
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import selectors
import signal
import socket as unix_socket
import subprocess
import sys
import tempfile
import time
import traceback

import in_use
from niri_state import NiriState
import notify_sender
import oom_notice
import spaces
import swipe
import trial_log


def unit_of(pid):
    """The systemd unit (a scope or service) process ``pid`` runs in, from its cgroup, or None."""
    try:
        path = Path(f"/proc/{pid}/cgroup").read_text().splitlines()[-1].split(":", 2)[2]  # cgroup v2: "0::/…"
    except (OSError, IndexError):
        return None
    return next((part for part in reversed(path.split("/")) if part.endswith((".scope", ".service"))), None)


QUIET = 0.15  # a refresh this long after the last structural event,
MAX_WAIT = 1.0  # but never later than this after the first one it answers,
MIN_INTERVAL = 0.5  # and never sooner than this after the previous refresh began.
TITLE_INTERVAL = 1.0  # A title-only change refreshes at once, then at most this often.
SAFETY = 30.0  # A refresh at least this often, in case an event was missed;
STREAM_DOWN = 3.0  # this often while Niri's event stream is down;
RECONNECT = 5.0  # which is reconnected this long after it ends.
OOM_RETRY = 5.0  # The oomd watcher, should it end, is started again this long after,
OOM_RETRY_MAX = 60.0  # twice as long each time it ends again within OOM_HEALTHY, up to this.
OOM_HEALTHY = 60.0
# pw-dump --monitor, should it end (PipeWire restarted), is started again on the same schedule.
# Automatic session saving (restore.py), while a client asks for it (the shell, while the setting is on and
# recovery is not paused): this long after the first refresh that events or a client asked for since the last save,
AUTO_SAVE_WAIT = 2.0
AUTO_SAVE_EVERY = 30.0  # and never sooner than this after the previous save began (a changed one syncs a file);
AUTO_SAVE_RETRY = 1.0  # while recovery or an action holds its locks, tried again this often.
BUSY_RETRY = 0.1  # An action holding Flow's locks is waited for by trying again this often.
# A Group app's size that changed while no Flow action held its locks (a drag with the mouse) is settled once no
# size has changed for this long, and the user's input has been still for as long (the shell's input-idle monitor,
# ``{"input_idle": ...}``): Niri sends no event when a drag ends, and a slow one can go longer than this between sizes
# (a terminal's height moves a line at a time). Then the other apps follow so the row or stack fills the screen.
# Flow's Niri says when a drag begins and ends, and which edges it holds (``interactive_resize_edges`` in a window's
# layout, patches/niri-resize-edges.patch): with it no resize is settled while a drag goes on, and the input is not
# waited for.
RESIZE_QUIET = 0.3
# A Group app's size that changes while recovery runs, or whose changes stop within this long after a Flow action
# (or recovery) seen changing sizes let go of its locks, or after a settle ended, is the app's own, the late end of
# that action, unless Flow's Niri says a drag made it. Chromium commits a size it was asked for late: about half a
# second after the request when its page has loaded, over three seconds while it loads (an action may wait that long
# for it, and let go after). Niri shares the difference among the column's other apps. Such a change is not saved:
# the Group's saved sizes are put back, at most OWN_PUT_BACKS times in OWN_WINDOW per Group, so an app that keeps
# changing its own size isn't fought for ever. After an action or recovery the user's input says nothing: a key may
# have started the action, and the user may move the pointer while recovery runs. After a settle it does: a settle
# follows a drag, and a change with the input busy (the shell's word, RESIZE_QUIET) is the next drag, not the
# settle's late end. So on Niri as released a drag that ends this soon after an action, or while recovery runs, is
# put back, once recovery is done. Each gap is in the counters (``own_gaps_ms``), to size this on the Air.
AFTERGLOW = 1.0
OWN_PUT_BACKS = 2
OWN_WINDOW = 10.0
LANDING_POLL = 0.02  # A swipe's landing is looked at this often while it runs: the next swipe may wait on it.
# Refreshes wait for a swipe and its landing no longer than this, should its end never come; and a swipe that waited
# on a landing this long is dropped rather than landed late.
SWIPE_HOLD = 5.0
# A notification's app is seen once the focus has rested on it this long, and no Flow action holds the locks: a Flow
# action focuses a Group's ends before its app, and Super+Left/Right held passes over apps the user doesn't stop at.
SEEN_REST = 0.5
# A window an app opens unasked, that the focus is handed back from (focus_back_to), takes the focus only within this
# long of opening: Niri focuses a window as it opens, and a click on it later is the user's.
UNASKED_FOCUS = 1.0
FOCUS_ACTION_TIMEOUT = 0.25  # s for each step of that one request to Niri (connect, send, reply): Niri answers at once
INBOX_LIMIT = 1 << 20  # no request is this long
OUTBOX_LIMIT = 16 << 20  # a client this far behind has stopped reading
# The events the shell reacts to itself: the app menu follows focus, and Niri's own overview hides the shell.
FORWARDED = ("WindowsChanged", "WindowFocusChanged", "WorkspaceActiveWindowChanged", "WindowClosed",
             "OverviewOpenedOrClosed")


LANDING = object()  # a swipe began while the last one's landing ran: it starts from where that lands


def state_home():
    """``$XDG_STATE_HOME``, as Flow's helpers and the shell read it (an empty one is unset)."""
    return os.environ.get("XDG_STATE_HOME") or os.environ.get("HOME", "") + "/.local/state"


def socket_path(runtime=None):
    """The controller's socket for this runtime folder and this Flow state: a development shell with state of its
    own gets a controller of its own beside the installed one. shell.qml builds the same name."""
    runtime = runtime or os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise FileNotFoundError("XDG_RUNTIME_DIR is not set")
    return Path(runtime) / f"flow-controller-{hashlib.md5(state_home().encode()).hexdigest()[:12]}.sock"


class Coalescer:
    """When the next refresh is due, from the events since the last one. Times are ``time.monotonic()``."""

    def __init__(self):
        self.first = self.last = self.title = None
        self.urgent = False
        self.previous = float("-inf")

    def event(self, now, title_only=False):
        if title_only:
            self.title = self.title if self.title is not None else now
        else:
            self.first = self.first if self.first is not None else now
            self.last = now

    def now(self):
        """Ask for a refresh at once: someone is waiting for it (Desk opening, an action that finished)."""
        self.urgent = True

    def due(self):
        """When to refresh, or None if nothing waits."""
        if self.urgent:
            return float("-inf")
        times = []
        if self.first is not None:
            times.append(max(min(self.last + QUIET, self.first + MAX_WAIT), self.previous + MIN_INTERVAL))
        if self.title is not None:
            times.append(max(self.title, self.previous + TITLE_INTERVAL))
        return min(times) if times else None

    def ran(self, when):
        """A refresh began: it answers every event before it."""
        self.first = self.last = self.title = None
        self.urgent = False
        self.previous = when


def title_only(before, after):
    """Whether a window's new record differs from the known one only in its title."""
    if not isinstance(before, dict) or not isinstance(after, dict) or before.get("title") == after.get("title"):
        return False
    return {k: v for k, v in before.items() if k != "title"} == {k: v for k, v in after.items() if k != "title"}


def focus_back_to(window, focused):
    """The window to hand the keyboard focus back to when ``window`` opens with ``focused`` focused, or None.

    Chromium's "… is sharing your screen" bar (Stop sharing, Hide) opens as a floating window of no app ID when a web
    app starts a screen share, and Niri focuses it, as it does every new window: typing in the call (Teams' chat) then
    goes to the bar. Its title is localised, so it is told by what it is: a floating window of no app ID that the
    process of the focused Chromium web app (``chrome-…``, ADR-0022) opened. That web app gets the focus back.

    Only a web app hands it back: every X11 window has xwayland-satellite's process ID, so "the same process" alone
    would take the focus from an X11 app's dialog. A window with an app ID, a tiled one, one of another process, or
    one opened over anything but a web app keeps the focus Niri gave it."""
    if not isinstance(window, dict) or not isinstance(focused, dict):
        return None
    if window.get("app_id") or not window.get("is_floating") or not window.get("pid"):
        return None
    if focused.get("id") == window.get("id") or focused.get("pid") != window["pid"]:
        return None
    app = focused.get("app_id") or ""
    if not any(app.startswith(prefix + "-") for prefix in notify_sender.WEB_APP_PREFIXES):
        return None
    return focused.get("id")


def niri_action(path, action):
    """Send ``{"Action": action}`` to Niri over its socket; Niri's reply. An action that moves the focus is answered
    at once, so the loop does not wait on an app."""
    with unix_socket.socket(unix_socket.AF_UNIX, unix_socket.SOCK_STREAM) as connection:
        connection.settimeout(FOCUS_ACTION_TIMEOUT)
        connection.connect(path)
        connection.sendall(json.dumps({"Action": action}).encode() + b"\n")
        with connection.makefile("rb") as stream:
            return json.loads(stream.readline() or b"null")


class Client:
    def __init__(self, connection):
        self.connection = connection
        self.inbox = b""
        self.outbox = bytearray()
        self.watching = False
        self.asked = None  # the id of the latest refresh it asked for and waits on, which the answer names
        self.waiting = []  # [id, when the controller read it (time.monotonic())] for each ask the answer answers
        self.auto_save = False  # it asks for automatic session saving
        self.input_busy = False  # it says the user's input has not been still for RESIZE_QUIET (the shell)


class Controller:
    def __init__(self, state_dir, niri_path, server, listened=None, oom_command=None, touchpads=None, trial=False,
                 pipewire_command=None):
        self.state_dir = state_dir
        self.niri_path = niri_path
        self.server = server
        self.selector = selectors.DefaultSelector()
        self.selector.register(server, selectors.EVENT_READ, "accept")
        self.niri = NiriState()  # what Niri's events said, to tell a title-only change; refreshes ask Niri afresh
        self.stream = None
        self.stream_buffer = b""
        self.stream_retry = time.monotonic()
        self.coalescer = Coalescer()
        self.clients = []
        self.observers = []  # clients waiting for a fresh observe
        self.reshaper = None  # the flow-spaces refresh reshaping Layers, while it runs
        self.resized = set()  # the windows whose size changed with no Flow action running, since the last settle
        self.resized_at = None  # when the last of those changes came
        self.resize_origin = {}  # each of those windows' tile size before its first change: where it was
        self.niri_edges = False  # Niri reports interactive_resize_edges (Flow's patch): it says when drags end
        self.dragging = set()  # the windows Niri says a drag is resizing now
        self.drag = None  # (window, edges, when it ended or None) of the last drag Niri reported
        self.held = None  # (window, edges): the edges of the drag that made the resizes waiting to be settled
        self.flow_seen = None  # when the last action or recovery seen changing sizes let go of its locks, or a settle
        # ended (or, until it lets go, its last change)
        self.own = None  # the last resize waiting to be settled came this long after flow_seen (AFTERGLOW): an app's own
        self.touched = False  # the shell said the input was busy at a change of the resize waiting to be settled
        self.after_settle = False  # flow_seen is a settle's end, which a hand's drag led to
        self.recovery_lock = None  # the lock automatic recovery holds while it runs, once looked up
        self.letgo_due = None  # when to look again whether the locks a size change was seen under are free
        self.put_backs = {}  # Group ID: when its saved sizes were put back after an app's own change, the latest last
        self.own_gaps = collections.deque(maxlen=50)  # those gaps, in ms, for the counters
        self.settler = None  # the flow-spaces settle-resize and the file it prints to, while it runs
        self.last_state = None  # the last state a refresh read
        self.state_line = None  # the last state pushed, as sent
        self.last_refresh = float("-inf")  # so the safety refresh, the first state, is due at once
        self.recent = collections.deque(maxlen=1000)  # when the last refreshes finished (wall clock), for the smoke
        # [id, ms] for the last asks answered: from when the loop read the ask to its answer, each ask its own
        # (one asked again before the answer keeps its wait), for the smoke (Desk's ask).
        self.answered = collections.deque(maxlen=1000)
        self.unsaved_since = None  # when the first refresh since the last automatic save ran
        self.last_save = float("-inf")
        self.save_retry = float("-inf")
        self.refused = False  # the last save refused what was there; the next refusal pauses recovery
        self.saves = collections.deque(maxlen=1000)  # [wall clock, written] of the last automatic saves
        self.stats = {"refreshes": 0, "observes": 0, "events": 0, "title_only": 0, "pushes": 0, "busy": 0,
                      "reshapes": 0, "failures": 0, "refresh_ms": 0.0, "first_watcher_ms": None,
                      "auto_saves": 0, "auto_save_writes": 0, "auto_save_ms": 0.0, "settles": 0,
                      "settles_refused": 0, "own_put_backs": 0, "own_resizes_kept": 0, "own_gaps_ms": [], "swipes": 0,
                      "swipe_failures": 0, "swipes_dropped": 0, "focus_handed_back": 0,
                      # pw-dump's output the controller has read (ADR-0023): its arrays, their bytes, the time spent
                      # reading them (parsing, applying, working out what is in use), and the pushes that followed.
                      "pipewire_arrays": 0, "pipewire_bytes": 0, "pipewire_ms": 0.0, "in_use_pushes": 0}
        # When it began listening: how soon the first watcher came, for the smoke.
        self.started = time.monotonic() if listened is None else listened
        # systemd-oomd's kills (oom_notice.MONITOR's output), while oom_command is given: main() gives it.
        self.oom_command = oom_command
        self.oom = None  # the watcher, while it runs
        self.oom_buffer = b""
        self.oom_retry = time.monotonic()
        self.oom_started = 0.0
        self.oom_ends = 0  # in a row, each within OOM_HEALTHY of its start
        # The touchpads' swipes (swipe.Touchpads), when main() could open them, and where they land.
        self.touchpads = touchpads
        self.swipe = swipe.Swipe()
        self.swipe_from = None  # the window the swipe in progress began on, LANDING while the last landing runs
        self.swipe_waiting = []  # (time, direction, kept) of swipes that ended while a landing ran, in order
        self.swipe_kept = {}  # each display's start when the swipe under way began while a landing ran (began_on)
        self.swipe_in_landing = False  # the swipe under way began while a landing ran
        self.swipe_travel = 0  # how far the last swipe's fingers went, for the log
        # The flow-spaces navigate landing a swipe, the file it prints to and its entry in ``swipes``, while it runs.
        # One runs at a time: each lands from where the one before it did.
        self.lander = None
        self.tiled_active = {}  # workspace ID: its last active tiled window, the space beneath a Layer
        self.swipe_since = float("-inf")  # when the swipe in progress began, or its landing started
        self.overview_open = False  # Niri's overview, where a sideways swipe is Niri's own
        # [wall clock, direction, each display's active window when it began, exit status, travel in libinput's units]
        self.swipes = collections.deque(maxlen=1000)
        if touchpads is not None:
            self.selector.register(touchpads, selectors.EVENT_READ, "touchpad")
        self.oom_notices = collections.deque(maxlen=100)  # [wall clock, notice] sent, for the smoke
        # What uses the camera, the microphone or the screen (ADR-0023): PipeWire's graph from pipewire_command's
        # output (in_use.MONITOR: main() gives it), Niri's casts from its events, and the last {"in_use": ...} pushed.
        self.pipewire_command = pipewire_command
        self.pipewire = None  # the monitor, while it runs
        self.pipewire_reader = in_use.Monitor()
        self.pipewire_retry = time.monotonic()
        self.pipewire_started = 0.0
        self.pipewire_ends = 0
        self.pipewire_dropped = 0  # pw-dump's arrays that did not parse, over every run of it
        self.graph = in_use.Graph()
        self.casts = in_use.Casts()
        self.in_use = in_use.state(self.graph, [], [], spaces.app_name)
        self.in_use_line = json.dumps({"in_use": self.in_use}).encode() + b"\n"
        # The shell's notifications not yet seen, and the last {"unread": ...} line pushed.
        self.unread = notify_sender.Unread()
        self.unread_line = json.dumps({"unread": {}}).encode() + b"\n"
        self.seen_due = None  # when to look at which app the focus rested on
        # Window ID: (the window to hand the focus back to, until when), for each window an app opened unasked
        # (focus_back_to) that has not yet taken the focus.
        self.focus_back = {}
        # ADR-0020's daily log (session/trial_log.py), while ``trial`` (main() gives it when FLOW_TRIAL_LOG=1).
        self.trial = trial
        self.rearrangements = trial_log.Rearrangements()
        # (pin id, app ID): how many of the app's windows the pinned place had just before one of them closed, for
        # each app whose window closed and that has not had as many there since.
        self.pins_missing = {}
        self.window_pins = {}  # window id: the pinned place it is in, from the last state
        # systemd unit (an app's scope): each (place, its pin id or None) a window of its processes is in, from the
        # last state, for a kill systemd-oomd names by its unit
        self.unit_places = {}
        self.pid_units = {}  # a window's process ID: its unit, read once
        # (pid, the closed window's pin or place): the ``trial_log app-closed`` process looking for that process's
        # core dump, with that place
        self.checkers = {}

    # Niri's event stream -------------------------------------------------------------------------------------

    def connect_stream(self, now):
        try:
            stream = unix_socket.socket(unix_socket.AF_UNIX, unix_socket.SOCK_STREAM)
            stream.connect(self.niri_path)
            stream.sendall(b'"EventStream"\n')
            stream.setblocking(False)
        except OSError:
            self.stream_retry = now + RECONNECT
            return
        self.stream, self.stream_buffer = stream, b""
        self.niri.reset()
        self.niri_edges, self.dragging, self.drag, self.held = False, set(), None, None  # another Niri may answer
        self.selector.register(stream, selectors.EVENT_READ, "niri")

    def stream_ended(self, now):
        self.selector.unregister(self.stream)
        self.stream.close()
        self.stream = None
        self.niri.reset()
        self.casts.reset()  # the next stream's CastsChanged says what casts
        self.push_in_use()
        self.stream_retry = now + RECONNECT
        self.coalescer.now()

    def read_stream(self, now):
        try:
            data = self.stream.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.stream_ended(now)
            return
        self.stream_buffer += data
        *lines, self.stream_buffer = self.stream_buffer.split(b"\n")
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or "Ok" in event or "Err" in event:
                continue  # the stream's own reply
            try:
                self.niri_event(event, now)
            except Exception:  # noqa: BLE001 — an event Niri changed the shape of must not stop the loop
                self.fail("A Niri event")
                self.coalescer.event(now)

    def niri_event(self, event, now):
        self.stats["events"] += 1
        name = next(iter(event), None)
        if self.trial:
            self.trial_event(name, event[name] or {}, now)
        if name == "WindowOpenedOrChanged":
            window = (event[name] or {}).get("window") or {}
            # Niri sends a window's layout here, not in WindowLayoutsChanged, when its title or workspace changed too.
            self.drags([(window.get("id"), window.get("layout"))], now)
            only_title = title_only(self.niri.windows.get(window.get("id")), window)
            if window.get("id") not in self.niri.windows:
                back = focus_back_to(window, self.niri.windows.get(self.niri.focused_window_id))
                if back is not None:
                    self.focus_back[window["id"]] = (back, now + UNASKED_FOCUS)
            self.niri.apply(event)
            self.stats["title_only"] += only_title
            self.coalescer.event(now, title_only=only_title)
        elif name == "WindowFocusTimestampChanged":
            self.niri.apply(event)
        elif name == "WindowLayoutsChanged":
            changes = (event[name] or {}).get("changes") or []
            sizes = [(ident, (self.niri.windows.get(ident) or {}).get("layout", {}).get("tile_size"),
                      (layout or {}).get("tile_size")) for ident, layout in changes]
            self.drags(changes, now)
            grouped = {m.get("id") for space in (self.last_state or {}).get("spaces") or [] if space.get("group_id")
                       for m in space.get("members") or []}
            sized = [ident for ident, before, after in sizes if before and after and before != after]
            changed = [ident for ident in sized if ident in grouped]
            self.niri.apply(event)
            self.coalescer.event(now)
            # Any window's size counts for flow_seen: an action's apps may not be in the last state's Groups yet, as a
            # refresh waits for its locks. Recovery takes Flow's locks only for its checks, not while Niri resizes
            # its apps: every size that changes while it runs is its apps' own.
            busy = bool(sized) and self.flow_busy()
            if busy or (sized and self.recovering()):
                self.flow_seen, self.after_settle = now, False
                if self.settler is None:  # its let-go is watched for (a settle's end is settled())
                    self.letgo_due = now + BUSY_RETRY
            elif sized and self.letgo_due is not None:
                self.let_go(now)  # the locks went since the last look: the action let go just now
            if changed and busy:
                # A Flow action changing sizes supersedes a resize waiting to be settled: it saves what it makes.
                self.resized, self.resize_origin, self.held, self.own = set(), {}, None, None
            elif changed:
                for ident, before, _ in sizes:
                    if ident in changed:
                        self.resize_origin.setdefault(ident, before)
                drag = self.drag
                if drag and drag[0] in changed and (drag[2] is None or now - drag[2] <= RESIZE_QUIET):
                    # A size the drag made, while it went on or the app's last commits after it ended.
                    self.held = drag[:2]
                # Each change decides anew (a resize that goes on past AFTERGLOW is a hand's); after a settle, one with
                # the input busy makes the whole resize a hand's.
                self.touched = (self.touched if self.resized else False) or any(c.input_busy for c in self.clients)
                gap = now - self.flow_seen if self.flow_seen is not None else None
                self.own = (gap if gap is not None and gap <= AFTERGLOW and not (self.after_settle and self.touched)
                            else None)
                self.resized.update(changed)
                self.resized_at = now
        elif name in ("WorkspacesChanged", "WorkspaceActivated", "WorkspaceActiveWindowChanged", "WindowsChanged",
                      "WindowClosed", "WindowFocusChanged"):
            if name == "WindowClosed":
                self.dragging.discard((event[name] or {}).get("id"))
            elif name == "WindowsChanged":  # every window, with its layout: a drag that ends in it ends
                windows = (event[name] or {}).get("windows") or []
                self.drags([(w.get("id"), w.get("layout")) for w in windows if isinstance(w, dict)], now)
            self.niri.apply(event)
            self.track_tiled(name, event)
            self.coalescer.event(now)
        if self.focus_back and name in ("WindowOpenedOrChanged", "WindowFocusChanged"):
            self.hand_focus_back(now)
        if name == "OverviewOpenedOrClosed":
            self.overview_open = bool((event[name] or {}).get("is_open"))
        if name in ("WindowOpenedOrChanged", "WindowsChanged", "WindowClosed", "WindowFocusChanged") \
                and self.unread.senders:
            # A window opened or closed may change where one goes; the focus, once it rests, says which app was seen.
            self.push_unread()
            if name == "WindowFocusChanged" or self.seen_due is None:  # a title changing doesn't put it off
                self.seen_due = now + SEEN_REST
        if self.casts.apply(name, event[name]):
            self.push_in_use()
        elif self.in_use_any() and name in ("WindowOpenedOrChanged", "WindowsChanged", "WindowClosed"):
            self.push_in_use()  # an app in use is named by its windows
        if name in FORWARDED:
            self.broadcast({"event": event})

    def hand_focus_back(self, now):
        """Give the focus back to the window an app's window opened unasked took it from (focus_back_to), once,
        if Niri focused that window within UNASKED_FOCUS of its opening."""
        self.focus_back = {ident: entry for ident, entry in self.focus_back.items() if now <= entry[1]}
        back, _ = self.focus_back.pop(self.niri.focused_window_id, (None, None))
        if back is None or back not in self.niri.windows:
            return
        try:
            reply = niri_action(self.niri_path, {"FocusWindow": {"id": back}})
        except (OSError, ValueError):
            self.fail("Handing the focus back")
            return
        if isinstance(reply, dict) and "Ok" in reply:
            self.stats["focus_handed_back"] += 1
        else:
            print(f"flow-controller: Niri refused to focus window {back}: {reply}", file=sys.stderr, flush=True)

    # ADR-0020's daily log ------------------------------------------------------------------------------------

    def trial_event(self, name, data, now):
        """What one Niri event means for the daily log, read before the event is applied: ``self.niri`` still knows
        each window as it was."""
        if name == "WindowOpenedOrChanged":
            window = data.get("window") or {}
            before = self.niri.windows.get(window.get("id"))
            if before is None:
                self.rearrangements.opened_or_closed(now)
            else:
                self.trial_changes([(before, window)], now)
        elif name == "WindowLayoutsChanged":
            changes = [(before, {**before, "layout": layout}) for ident, layout in data.get("changes") or []
                       if isinstance(before := self.niri.windows.get(ident), dict) and isinstance(layout, dict)]
            self.trial_changes(changes, now)
        elif name == "WindowClosed":
            self.rearrangements.opened_or_closed(now)
            window = self.niri.windows.get(data.get("id")) or {}
            pin = self.window_pins.get(data.get("id"))
            if pin and window:
                # Its app is missing from its place now, even if it opens again before the next refresh, until the
                # place has as many of its windows as it had just before this one closed (the last to close, when
                # several do): a window of it left there is not its return. (A window Niri never told of has no app
                # to wait for.)
                app = window.get("app_id") or ""
                self.pins_missing[(pin, app)] = sum(1 for i, w in self.niri.windows.items()
                                                    if self.window_pins.get(i) == pin and (w.get("app_id") or "") == app)
            if window.get("pid"):
                self.check_closed(window, pin)

    def trial_changes(self, changes, now):
        try:
            self.rearrangements.changes(changes, now, lambda: self.flow_busy() or trial_log.flow_acted_recently())
        except Exception:  # noqa: BLE001 — the log must never stop the loop
            self.fail("Counting a rearrangement")

    def trial_due(self, now):
        """Record the rearrangements whose changes have settled (Rearrangements.due)."""
        for places in self.rearrangements.due(now):
            trial_log.record("rearranged", place=" & ".join(places), how="by hand")

    def check_closed(self, window, pin=None):
        """Look for a core dump of a closed window's process, in a process of its own: the journal has it only once
        systemd-coredump has written the core, which this loop never waits for. One look per process and place: a
        process that crashes closes all its windows at once, and the log names each place it had windows in."""
        pid = window["pid"]
        place = self.rearrangements.places.get(window.get("id"))
        key = (pid, pin or place)
        if key in self.checkers and self.checkers[key].poll() is None:
            return
        command = [sys.executable, "-S", "-P", "-m", "trial_log", "app-closed", "--pid", str(pid),
                   "--app", window.get("app_id") or "", "--at", str(time.time())]
        try:
            self.checkers[key] = subprocess.Popen(command + (["--place", place] if place else [])
                                                  + (["--pin", pin] if pin else []),
                                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        except OSError:
            self.fail("Looking for an app's core dump")

    def trial_state(self, result):
        """A refresh's state: which windows are places', and the pinned places that have windows again."""
        if not isinstance(result, dict) or result.get("error"):
            return
        try:
            self.rearrangements.state(result, spaces.app_name)
            places = self.rearrangements.places
            apps = {w.get("id"): w.get("app_id") or "" for w in result.get("all_windows") or [] if isinstance(w, dict)}
            pins = [p for p in (result.get("pins") or []) + (result.get("other_pins") or []) if isinstance(p, dict)]
            self.window_pins = {i: p.get("id") for p in pins for i in p.get("window_ids") or []}
            pids = {i: w.get("pid") for i, w in self.niri.windows.items() if w.get("pid")}
            self.pid_units = {pid: self.pid_units[pid] if pid in self.pid_units else unit_of(pid)
                              for pid in pids.values()}
            self.unit_places = {}
            for i, place in places.items():
                unit, where = self.pid_units.get(pids.get(i)), (place, self.window_pins.get(i))
                if unit and where not in self.unit_places.setdefault(unit, []):
                    self.unit_places[unit].append(where)
            present = {p.get("id"): [i for i in p.get("window_ids") or [] if i in apps] for p in pins}
            missing = {}
            for (pin, app), had in sorted(self.pins_missing.items()):
                if pin not in present:
                    continue  # unpinned meanwhile
                windows = [i for i in present[pin] if apps[i] == app]
                if len(windows) >= had:
                    trial_log.record("place-back", pin=pin, app=app, place=places.get(windows[0]))
                else:
                    missing[(pin, app)] = had
            self.pins_missing = missing
        except Exception:  # noqa: BLE001 — the log must never stop the loop
            self.fail("Reading the places for the daily log")

    # Notifications not yet seen -------------------------------------------------------------------------------

    def push_unread(self):
        line = json.dumps({"unread": self.unread.counts(self.niri.windows.values(), spaces.app_name)}).encode() + b"\n"
        if line != self.unread_line:
            self.unread_line = line
            for client in list(self.clients):
                if client.watching:
                    self.send(client, line)

    # Resizes Flow did not make ------------------------------------------------------------------------------

    def drags(self, changes, now):
        """Follow the drags Flow's Niri reports in the windows' layouts (``interactive_resize_edges``): set while a drag
        resizes the window, by the edges it holds, and unset when it ends. Niri as released has no such field.
        ``changes`` are (window ID, layout)."""
        for ident, layout in changes:
            if not isinstance(layout, dict) or "interactive_resize_edges" not in layout:
                continue
            self.niri_edges = True
            edges = layout["interactive_resize_edges"]
            if isinstance(edges, dict):
                self.dragging.add(ident)
                self.drag = (ident, edges, None)
            else:
                self.dragging.discard(ident)
                if self.drag and self.drag[0] == ident and self.drag[2] is None:
                    self.drag = (ident, self.drag[1], now)

    def flow_busy(self):
        """Whether a Flow action (or recovery, or a settle) holds Flow's locks: the sizes it changes are its own."""
        return self.settler is not None or self.session_locked()

    def session_locked(self):
        with (self.state_dir / "session.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
        return False

    def let_go(self, now):
        """The action or recovery that changed sizes has let go of its locks: AFTERGLOW counts from now."""
        self.flow_seen, self.after_settle, self.letgo_due = now, False, None

    def recovering(self):
        """Whether automatic recovery's lock is held (restore.automatic): recovery holds it throughout, and its other
        steps (an automatic save, a pause, marking it seen) for as long as they take."""
        try:
            if self.recovery_lock is None:
                import restore  # only once a size changes: the controller starts without it
                self.recovery_lock = restore.recovery_marker().with_suffix(".lock")
            with self.recovery_lock.open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
        except (KeyError, OSError):  # no runtime folder or Niri socket: no recovery here
            return False
        return False

    def settle_due(self):
        """When to settle the resizes seen, or None. A size still changing, or input that is not still (a drag in
        progress), puts it off; the shell's word that input is still again wakes the loop."""
        if not self.resized or self.settler is not None or self.dragging:
            return None
        if not self.niri_edges and any(c.input_busy for c in self.clients):
            return None  # only the input says whether a drag goes on
        refresh = self.coalescer.due()  # it waits for the refresh the resize asked for (step), and so does its time
        # And for the app's last commits after a drag Flow's Niri says has ended, however long its sizes were still.
        ended = self.drag[2] if self.drag and self.drag[2] is not None else 0.0
        return max(self.resized_at + RESIZE_QUIET, ended + RESIZE_QUIET, refresh if refresh is not None else 0.0)

    def settle(self, now):
        """Settle the resizes seen, in a ``flow-spaces settle-resize`` of its own for the first Group they touch: it
        waits for the apps, which this loop never does. Windows in no Group of the last state are let go. While
        recovery runs it waits: its checks would take a put-back for a change of the user's, and stop."""
        if self.recovering():
            self.resized_at = now  # asked again in RESIZE_QUIET
            return
        resized, self.resized = self.resized, set()
        origin, self.resize_origin = self.resize_origin, {}
        held, self.held = self.held, None
        own, self.own = self.own, None
        spaces_now = (self.last_state or {}).get("spaces") or []
        group = next((space for space in spaces_now if space.get("group_id")
                      and any(m.get("id") in resized for m in space.get("members") or [])), None)
        if group is None:
            return
        ident = next(m["id"] for m in group["members"] if m.get("id") in resized)
        # Where each app was before the resize: the apps it did not change are where they are.
        before = {str(m["id"]): origin.get(m["id"])
                  or (self.niri.windows.get(m["id"]) or {}).get("layout", {}).get("tile_size")
                  for m in group["members"]}
        settle = {"window": ident, "before": before}
        if held:
            settle["edges"] = {str(held[0]): held[1]}  # the edges the drag held, for the app on their side to give
        elif own is not None:
            # The late end of a Flow action: the app changed its own size. Its saved sizes go back, nothing is saved.
            self.put_backs = {g: kept for g, times in self.put_backs.items()
                              if (kept := [t for t in times if now - t < OWN_WINDOW])}
            times = self.put_backs.setdefault(group["group_id"], [])
            self.own_gaps.append(round(own * 1000))
            self.stats["own_gaps_ms"] = list(self.own_gaps)
            if len(times) >= OWN_PUT_BACKS:
                self.stats["own_resizes_kept"] += 1
                return
            times.append(now)
            settle["own"] = True
        argument = json.dumps(settle)
        output = tempfile.TemporaryFile()  # the state it prints can outgrow a pipe this loop does not read meanwhile
        try:
            process = subprocess.Popen(["flow-spaces", "settle-resize", argument], stdin=subprocess.DEVNULL,
                                       stdout=output)
        except OSError:
            output.close()
            self.fail("Settling a resize")
            return
        self.settler = (process, output)
        self.stats["own_put_backs" if settle.get("own") else "settles"] += 1

    def settled(self):
        """The settle has finished: say a refusal to the clients, and refresh."""
        process, output = self.settler
        self.settler = None
        # Its apps' late commits are its own, as an action's are, unless the input is busy: the next drag.
        self.flow_seen, self.after_settle = time.monotonic(), True
        output.seek(0)
        try:
            result = json.loads(output.read() or b"{}")
        except ValueError:
            result = {}
        finally:
            output.close()
        if isinstance(result, dict) and result.get("error"):
            self.stats["settles_refused"] += 1
            self.broadcast({"resize_refused": result["error"]})
        self.coalescer.now()

    # The camera, the microphone and the screen in use (ADR-0023) -------------------------------------------------

    def in_use_any(self):
        return any(self.in_use.values())

    def push_in_use(self):
        try:
            found = in_use.state(self.graph, self.casts.casts.values(), self.niri.windows.values(), spaces.app_name)
        except Exception:  # noqa: BLE001 — a shape PipeWire or Niri changed must not stop the loop
            self.fail("Reading what is in use")
            return
        line = json.dumps({"in_use": found}).encode() + b"\n"
        if line != self.in_use_line:
            self.in_use, self.in_use_line = found, line
            self.stats["in_use_pushes"] += 1
            for client in list(self.clients):
                if client.watching:
                    self.send(client, line)

    def start_pipewire(self, now):
        try:
            self.pipewire = subprocess.Popen(self.pipewire_command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, env=in_use.environment(),
                                             preexec_fn=die_with_parent)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"flow-controller: cannot watch PipeWire: {exc}", file=sys.stderr, flush=True)
            self.pipewire_ended(now)
            return
        os.set_blocking(self.pipewire.stdout.fileno(), False)
        self.pipewire_started, self.pipewire_reader = now, in_use.Monitor()  # its first array is the whole graph
        self.selector.register(self.pipewire.stdout, selectors.EVENT_READ, "pipewire")

    def pipewire_ended(self, now):
        if self.pipewire is not None:
            self.selector.unregister(self.pipewire.stdout)
            self.pipewire.stdout.close()
            if self.pipewire.poll() is None:
                self.pipewire.kill()
            code = self.pipewire.wait()
            print(f"flow-controller: pw-dump ended ({code}); nothing is known to be in use until it is read again",
                  file=sys.stderr, flush=True)
            self.pipewire = None
            if now - self.pipewire_started >= OOM_HEALTHY:
                self.pipewire_ends = 0
            self.graph = in_use.Graph()  # nothing known is in use until it is read again
            self.push_in_use()
        self.pipewire_retry = now + min(OOM_RETRY * 2 ** self.pipewire_ends, OOM_RETRY_MAX)
        self.pipewire_ends += 1

    def read_pipewire(self, now):
        try:
            data = os.read(self.pipewire.stdout.fileno(), 1 << 20)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.pipewire_ended(now)
            return
        started = time.perf_counter()
        self.stats["pipewire_bytes"] += len(data)
        arrays = self.pipewire_reader.feed(data)
        if self.pipewire_reader.dropped:
            # Each array after the first is a change, so the graph is wrong from a lost one on: start pw-dump again,
            # and its first array is the whole graph.
            self.pipewire_dropped += self.pipewire_reader.dropped
            print(f"flow-controller: {self.pipewire_reader.dropped} of pw-dump's arrays did not parse; reading the "
                  "whole graph again", file=sys.stderr, flush=True)
            self.pipewire_ended(now)
            return
        for objects in arrays:
            self.graph.apply(objects)
        self.stats["pipewire_arrays"] += len(arrays)
        if arrays:
            self.push_in_use()
        self.stats["pipewire_ms"] += (time.perf_counter() - started) * 1000

    # systemd-oomd's kills -----------------------------------------------------------------------------------

    def start_oom(self, now):
        try:
            self.oom = subprocess.Popen(self.oom_command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        preexec_fn=die_with_parent)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"flow-controller: cannot watch systemd-oomd: {exc}", file=sys.stderr, flush=True)
            self.oom_ended(now)
            return
        os.set_blocking(self.oom.stdout.fileno(), False)
        self.oom_started, self.oom_buffer = now, b""
        self.selector.register(self.oom.stdout, selectors.EVENT_READ, "oom")

    def oom_ended(self, now):
        if self.oom is not None:
            self.selector.unregister(self.oom.stdout)
            self.oom.stdout.close()
            if self.oom.poll() is None:
                self.oom.kill()
            self.oom.wait()
            self.oom = None
            if now - self.oom_started >= OOM_HEALTHY:
                self.oom_ends = 0
        self.oom_retry = now + min(OOM_RETRY * 2 ** self.oom_ends, OOM_RETRY_MAX)
        self.oom_ends += 1

    def read_oom(self, now):
        try:
            data = os.read(self.oom.stdout.fileno(), 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.oom_ended(now)
            return
        self.oom_buffer += data
        *lines, self.oom_buffer = self.oom_buffer.split(b"\n")
        for line in lines:
            killed = oom_notice.parse_killed(line.decode(errors="replace"))
            if killed is None:
                continue
            try:
                notice = oom_notice.notice(*killed, os.getuid(), spaces.app_name)
            except Exception:  # noqa: BLE001 — a kill the controller cannot name must not stop the loop
                self.fail("Naming an app systemd-oomd closed")
                notice = {"app": None, "app_id": None, "unit": killed[0].rsplit("/", 1)[-1], "reason": killed[1]}
            if notice is not None:
                self.oom_notices.append([time.time(), notice])
                self.broadcast({"oom_killed": notice})
                if self.trial:
                    killed_at = time.time()  # one kill: an event for each place its app had windows in, at one time
                    for place, pin in self.unit_places.get(notice.get("unit")) or [(None, None)]:
                        trial_log.record("app-crash", t=killed_at, app=notice.get("app_id") or notice.get("unit"),
                                         signal="systemd-oomd", place=place, pin=pin)

    # Touchpad swipes (ADR-0021) ------------------------------------------------------------------------------

    def track_tiled(self, name, event):
        """Each workspace's last active tiled window, from Niri's events: the space beneath a Layer. Niri's own
        record of focus (``focus_timestamp``) waits for a window to hold focus for a while."""
        if name == "WorkspaceActiveWindowChanged":
            data = event[name] or {}
            window = self.niri.windows.get(data.get("active_window_id"))
            if window and not window.get("is_floating"):
                self.tiled_active[data.get("workspace_id")] = window["id"]
        elif name in ("WorkspacesChanged", "WindowsChanged"):
            for gone in set(self.tiled_active) - set(self.niri.workspaces):
                del self.tiled_active[gone]
            for workspace in self.niri.workspaces.values():
                window = self.niri.windows.get(workspace.get("active_window_id"))
                if window and not window.get("is_floating"):
                    self.tiled_active[workspace["id"]] = window["id"]

    def began_on(self, ask=False, landed=None, kept=None):
        """Each display's active window, the focused display's first, as ``navigate`` takes them: where a swipe
        beginning now begins. Niri moves the display under the pointer, which Niri's IPC doesn't name, so ``navigate``
        finds it from these. A Layer is given with the tiled window beneath it ("<Layer>:<window>").

        From what Niri's events have said. When the loop reads the swipe late, those events may already include
        Niri's snap: the order in which the loop reads Niri and the touchpad isn't guaranteed (ADR-0021, Not shown).
        Niri is asked when ``ask`` is given or its events haven't said yet. ``landed``, the window a landing that has
        just finished focused, stands for the focused display: Niri's snap of a swipe that ended meanwhile may have
        moved its focus since. ``kept``, the starts by display (``display_starts``) of a swipe that began while that
        landing ran, stands for the other displays: Niri may since have moved the one the swipe was on, which
        ``navigate`` then finds. None when no display has a window."""
        starts = [kept[ident] if kept and not focused and ident in kept else start
                  for ident, focused, start in self.display_starts(ask, landed)]
        return starts or None

    def display_starts(self, ask=False, landed=None):
        """(workspace id, focused, start) of each display, the focused display's first (began_on)."""
        try:
            workspaces = list(self.niri.workspaces.values()) if self.niri.ready and not ask else \
                spaces.query("Workspaces")[0]
        except (OSError, ValueError):
            return []
        active = sorted((w for w in workspaces if w.get("is_active") and w.get("active_window_id") is not None),
                        key=lambda w: not w.get("is_focused"))
        starts = []
        for workspace in active:
            ident = workspace["active_window_id"]
            if landed is not None and workspace.get("is_focused"):
                ident = landed
            beneath = self.tiled_active.get(workspace["id"])
            floating = (self.niri.windows.get(ident) or {}).get("is_floating")
            start = f"{ident}:{beneath}" if floating and beneath is not None else str(ident)
            starts.append((workspace["id"], bool(workspace.get("is_focused")), start))
        return starts

    def read_touchpads(self, now):
        try:
            events = self.touchpads.read()
        except Exception:  # noqa: BLE001 — a touchpad that went wrong must not stop the loop
            self.fail("Reading the touchpads")
            return
        for event in events:
            if event[0] == "begin":
                if self.swipe.begin(event[1]) and not self.overview_open and self.touchpads.session_active():
                    self.swipe_from = LANDING if self.lander is not None else self.began_on()
                    self.swipe_in_landing = self.lander is not None
                    self.swipe_kept = {ident: start for ident, _, start in self.display_starts()} \
                        if self.swipe_in_landing else {}
                    self.swipe_since = now
                else:
                    self.swipe_from = None
            elif event[0] == "update":
                self.swipe.update(event[1], event[2])
            else:
                direction, start, self.swipe_from = self.swipe.end(), self.swipe_from, None
                self.swipe_travel = round(self.swipe.travel)
                if direction is None or start is None or self.overview_open:
                    continue
                if start is LANDING:
                    # lands from where the running landing does, once it has
                    self.swipe_waiting.append((now, direction, self.swipe_kept))
                else:
                    self.land(direction, start, from_landing=self.swipe_in_landing)

    def swiping(self):
        """A swipe is under way, from its first finger to its landing. Refreshes wait: one run between Niri's snap and
        the landing would take the app Niri's snap focused for a Group's chosen app."""
        return (self.swipe_from is not None or self.lander is not None) and \
            time.monotonic() - self.swipe_since < SWIPE_HOLD

    def land(self, direction, start, from_landing, queued=False):
        """Focus the place the swipe lands on, in a ``flow-spaces navigate`` of its own: it waits on Niri. It prints
        Flow's state, with the window it focused (``landed``), to a file read once it has finished. ``from_landing``:
        the swipe began while another landing ran, and starts from where that one landed; ``queued``: it also ended
        while that one ran (``spaces.swipe_start``)."""
        self.stats["swipes"] += 1
        self.swipe_since = time.monotonic()  # the hold on refreshes runs from the landing's start
        entry = [time.time(), direction, start, None, self.swipe_travel, from_landing, queued]
        self.swipes.append(entry)
        output = tempfile.TemporaryFile()
        try:
            process = subprocess.Popen(["flow-spaces", "navigate",
                                        f"{direction}@{spaces.QUEUED if queued else ''}{','.join(start)}"],
                                       stdin=subprocess.DEVNULL, stdout=output)
        except OSError:
            output.close()
            self.stats["swipe_failures"] += 1
            entry[3] = "not started"
            self.fail("Landing a swipe")
            return
        self.lander = (process, output, entry)

    def landed(self, now):
        """The running landing has finished. The next swipe that ended meanwhile lands from where it landed, and one
        under way begins there once no landing runs."""
        (process, output, entry), self.lander = self.lander, None
        entry[3] = process.returncode
        if process.returncode:
            self.stats["swipe_failures"] += 1
        output.seek(0)
        try:
            result = json.loads(output.read() or b"{}")
        except ValueError:
            result = {}
        finally:
            output.close()
        landed = result.get("landed") if isinstance(result, dict) else None
        self.coalescer.now()
        # A landing held up (navigate waits on Flow's lock) doesn't replay swipes made long before.
        if self.swipe_waiting or self.swipe_from is LANDING:
            # Where this landing went stands for its display in the starts kept by swipes that began meanwhile: it may
            # have moved that display and then focus may move away from it, and the move isn't Niri's.
            went = next(((ident, start) for ident, focused, start in self.display_starts(ask=True, landed=landed)
                         if focused), None)
            if went is not None:
                for kept in [w[2] for w in self.swipe_waiting] + [self.swipe_kept]:
                    kept[went[0]] = went[1]
        waiting = len(self.swipe_waiting)
        self.swipe_waiting = [w for w in self.swipe_waiting if now - w[0] < SWIPE_HOLD]
        self.drop_swipes(waiting - len(self.swipe_waiting), "held up")
        if self.swipe_waiting:
            _, direction, kept = self.swipe_waiting.pop(0)
            start = self.began_on(ask=True, landed=landed, kept=kept)
            if start is not None:
                self.land(direction, start, from_landing=True, queued=True)
            else:
                self.drop_swipes(len(self.swipe_waiting) + 1, "no display has a window")
                self.swipe_waiting.clear()
        if self.swipe_from is LANDING and self.lander is None:
            self.swipe_from = self.began_on(ask=True, landed=landed)

    def drop_swipes(self, count, why):
        """Swipes that waited on a landing and won't land."""
        if count > 0:
            self.stats["swipes_dropped"] += count
            print(f"flow-controller: {count} waiting swipe(s) dropped: {why}", file=sys.stderr, flush=True)

    # Flow's state --------------------------------------------------------------------------------------------

    def fail(self, what):
        """Log an unexpected failure; the loop goes on."""
        self.stats["failures"] += 1
        print(f"flow-controller: {what} failed:\n{traceback.format_exc()}", file=sys.stderr, flush=True)

    def run(self, op):
        """Flow's state after ``op`` ("refresh" or "observe"), or None while an action holds Flow's locks.

        Every holder of spaces.lock takes session.lock first, so failing to take session.lock is all the waiting
        there is: what follows never waits on another process.
        """
        self.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        spaces.app_name.cache_clear()  # desktop entries can change while the controller runs
        with (self.state_dir / "session.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self.stats["busy"] += 1
                return None
            try:
                return spaces.run_locked(self.state_dir, op, None, emit=False, reshape=False)
            except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
                return {"error": str(exc)}  # as flow-spaces says it
            except Exception as exc:  # noqa: BLE001 — a bug in a refresh must not stop the loop
                self.fail(f"A {op}")
                return {"error": f"Flow state could not be read ({type(exc).__name__})"}

    def refresh(self, now):
        started = time.perf_counter()
        result = self.run("refresh")
        if result is None:
            return False
        self.stats["refreshes"] += 1
        self.stats["refresh_ms"] += (time.perf_counter() - started) * 1000
        self.recent.append(time.time())
        self.last_state = result
        if self.trial:
            self.trial_state(result)
        self.coalescer.ran(now)
        self.last_refresh = now
        if result.get("reshape_due") and self.reshaper is None:
            # Reshaping runs Niri actions and waits for them: never in this loop. It holds the locks meanwhile,
            # and the events it causes ask for the next refresh.
            # Its errors go to the controller's stderr, which the shell logs.
            self.reshaper = subprocess.Popen(["flow-spaces", "refresh"], stdin=subprocess.DEVNULL,
                                             stdout=subprocess.DEVNULL)
            self.stats["reshapes"] += 1
        line = json.dumps({"state": result}).encode() + b"\n"
        changed = line != self.state_line
        self.state_line = line
        self.stats["pushes"] += changed
        for client in list(self.clients):
            if client.asked is not None:
                answered = time.monotonic()
                self.answered.extend([asked, round((answered - read) * 1000, 1)] for asked, read in client.waiting)
                client.waiting = []
                self.send(client, json.dumps({"state": result, "refreshed": client.asked}).encode() + b"\n")
                client.asked = None
            elif changed and client.watching:
                self.send(client, line)
        return True

    def answer_observers(self):
        if not self.observers:
            return True
        result = self.run("observe")
        if result is None:
            return False
        self.stats["observes"] += 1
        line = json.dumps({"reply": result}).encode() + b"\n"
        observers, self.observers = self.observers, []
        for client in observers:
            self.send(client, line)
        return True

    # Automatic session saving -------------------------------------------------------------------------------

    def save_due(self):
        """When the next automatic save is due, or None."""
        if self.unsaved_since is None or not any(client.auto_save for client in self.clients):
            return None
        return max(self.unsaved_since + AUTO_SAVE_WAIT, self.last_save + AUTO_SAVE_EVERY, self.save_retry)

    def not_current(self):
        """An error raised before restore could pause, which the shell pauses on (its autoSaved): session.json is no
        longer what is open, as at restore's own pauses (restore.CURRENT_BESIDE)."""
        try:
            import restore
            restore.not_current(self.state_dir / "session.json")
        except Exception:  # noqa: BLE001 — a restore that cannot be imported; the error is told already
            self.fail("Unmarking the saved session")

    def auto_save(self, now):
        """Save the session as restore.py's automatic save does, in this process, and tell the clients that asked
        for it. While recovery or an action holds its locks, it is tried again a second later.

        The save reads Niri afresh. Should that catch a state on its way to another (focus overshooting and
        coming back), the events that follow it refresh, and the next save records where it came to rest. A
        state it refuses (a window of an app with no desktop entry) may not last either: the first refusal is kept from the
        clients and leaves the change unsaved, and only a refusal at the next save, an interval later, pauses.
        """
        started = time.perf_counter()
        try:
            import restore  # only once saving is asked for: the controller starts without it
            result = restore.automatic("auto-save", self.state_dir / "session.json", wait=False, pause=self.refused)
        except BlockingIOError:
            self.stats["busy"] += 1
            self.save_retry = now + AUTO_SAVE_RETRY
            return
        except (ValueError, OSError, subprocess.SubprocessError) as exc:  # Niri's, as flow-recovery said them
            result = {"error": str(exc), "lifts": True}  # the shell keeps asking: the next save that works lifts it
            self.not_current()
        except Exception:  # noqa: BLE001 — a bug in saving must not stop the loop
            self.fail("An automatic save")
            result = {"error": "Automatic saving failed; the saved session was preserved."}
            self.not_current()
        self.last_save = now
        self.stats["auto_saves"] += 1
        self.stats["auto_save_ms"] += (time.perf_counter() - started) * 1000
        if result.get("refused") and not self.refused:
            self.refused = True
            self.saves.append([time.time(), False])
            return
        self.refused = False
        self.unsaved_since = None
        written = bool(result.get("written"))
        self.stats["auto_save_writes"] += written
        self.saves.append([time.time(), written])
        line = json.dumps({"auto_saved": result}).encode() + b"\n"
        for client in list(self.clients):
            if client.auto_save:
                self.send(client, line)

    # Clients -------------------------------------------------------------------------------------------------

    def accept(self):
        try:
            connection, _ = self.server.accept()
        except OSError:
            return
        connection.setblocking(False)
        client = Client(connection)
        self.clients.append(client)
        self.selector.register(connection, selectors.EVENT_READ, client)

    def drop(self, client):
        if client not in self.clients:
            return
        self.selector.unregister(client.connection)
        client.connection.close()
        self.clients.remove(client)
        if client in self.observers:
            self.observers.remove(client)

    def read_client(self, client, now):
        try:
            data = client.connection.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.drop(client)
            return
        client.inbox += data
        if len(client.inbox) > INBOX_LIMIT:
            self.drop(client)
            return
        *lines, client.inbox = client.inbox.split(b"\n")
        for line in lines:
            try:
                request = json.loads(line)
            except ValueError:
                continue
            if not isinstance(request, dict):
                continue
            if request.get("watch"):
                client.watching = True
                if self.stats["first_watcher_ms"] is None:  # the shell, normally
                    self.stats["first_watcher_ms"] = round((time.monotonic() - self.started) * 1000)
                if self.state_line:
                    self.send(client, self.state_line)
                self.send(client, self.unread_line)
                self.send(client, self.in_use_line)
            if request.get("refresh"):
                client.asked = request["refresh"]
                client.waiting.append([client.asked, time.monotonic()])
                self.coalescer.now()
            if "auto_save" in request:
                # What is unsaved stays so while no client asks (from the first refresh on): asking saves it.
                if request["auto_save"] and not client.auto_save:
                    self.refused = False  # a refusal from before the pause or the toggle is no longer the last
                client.auto_save = bool(request["auto_save"])
            if "input_idle" in request:
                client.input_busy = not request["input_idle"]
            if isinstance(request.get("notifications"), list):
                renewed = request.get("renewed") if isinstance(request.get("renewed"), list) else []
                self.unread.sync(request["notifications"], renewed, self.niri.windows.values(), spaces.app_name)
                self.push_unread()
            if request.get("get") == "observe":
                self.observers.append(client)
            elif request.get("get") == "stats":
                self.send(client, json.dumps({"reply": {**self.stats, "stream": self.stream is not None,
                                                        "ready": self.niri.ready, "recent": list(self.recent), "answered": list(self.answered),
                                                        "saves": list(self.saves),
                                                        "oom_watching": self.oom is not None,
                                                        "settling": self.settler is not None,
                                                        "swipe_log": list(self.swipes),
                                                        "touchpads": self.touchpads is not None,
                                                        "session": self.touchpads and self.touchpads.session(),
                                                        "oom_notices": list(self.oom_notices),
                                                        "pipewire_watching": self.pipewire is not None,
                                                        "pipewire_dropped": self.pipewire_dropped,
                                                        "in_use": self.in_use,
                                                        "pid": os.getpid()}}).encode() + b"\n")

    def send(self, client, line):
        if client not in self.clients:
            return
        client.outbox += line
        if len(client.outbox) > OUTBOX_LIMIT:
            self.drop(client)
            return
        self.flush(client)

    def flush(self, client):
        if client not in self.clients:
            return
        try:
            sent = client.connection.send(client.outbox)
        except BlockingIOError:
            sent = 0
        except OSError:
            self.drop(client)
            return
        del client.outbox[:sent]
        self.selector.modify(client.connection, selectors.EVENT_READ | (selectors.EVENT_WRITE if client.outbox else 0),
                             client)

    def broadcast(self, message):
        line = json.dumps(message).encode() + b"\n"
        for client in list(self.clients):
            if client.watching:
                self.send(client, line)

    # The loop ------------------------------------------------------------------------------------------------

    def next_deadline(self):
        swiping = self.swiping()
        deadlines = [] if swiping else [self.last_refresh + (SAFETY if self.stream else STREAM_DOWN)]
        if swiping:
            deadlines.append(self.swipe_since + SWIPE_HOLD)
        for due in (None if swiping else self.coalescer.due(), self.save_due(), self.settle_due(), self.seen_due,
                    self.letgo_due,
                    self.rearrangements.next_due() if self.trial else None):
            if due is not None:
                deadlines.append(due)
        if self.stream is None:
            deadlines.append(self.stream_retry)
        if self.oom_command and self.oom is None:
            deadlines.append(self.oom_retry)
        if self.pipewire_command and self.pipewire is None:
            deadlines.append(self.pipewire_retry)
        if self.lander is not None:
            deadlines.append(time.monotonic() + LANDING_POLL)
        return min(deadlines)

    def step(self, now):
        """Do what is due at ``now``; return how long the loop may sleep."""
        if self.stream is None and now >= self.stream_retry:
            self.connect_stream(now)
        if self.oom_command and self.oom is None and now >= self.oom_retry:
            self.start_oom(now)
        if self.pipewire_command and self.pipewire is None and now >= self.pipewire_retry:
            self.start_pipewire(now)
        if self.reshaper is not None and self.reshaper.poll() is not None:
            self.reshaper = None
        if self.settler is not None and self.settler[0].poll() is not None:
            self.settled()
        if self.lander is not None and self.lander[0].poll() is not None:
            self.landed(now)
        if self.checkers:
            self.checkers = {key: checker for key, checker in self.checkers.items() if checker.poll() is None}
        if self.trial:
            self.trial_due(now)
        due = self.coalescer.due()
        safety = self.last_refresh + (SAFETY if self.stream else STREAM_DOWN)
        busy = False
        if ((due is not None and now >= due) or now >= safety) and not self.swiping():
            busy = not self.refresh(now)
            # What a save records changes only with what Niri's events say or a client's action: a refresh that
            # answered them (even the safety one, when it came first) calls for a save, the safety one alone not,
            # unless the event stream is down and refreshes are all there is.
            if not busy and (due is not None or self.stream is None) and self.unsaved_since is None:
                self.unsaved_since = now
        if not self.answer_observers():
            busy = True
        settling = self.settle_due()
        # Once the refresh the resize asked for has run, so the last state knows the Group it touched.
        if not busy and settling is not None and now >= settling and self.coalescer.due() is None:
            self.settle(now)
        if self.letgo_due is not None and now >= self.letgo_due:
            if self.session_locked() or self.recovering():
                self.letgo_due = now + BUSY_RETRY
            else:
                self.let_go(now)
        if self.seen_due is not None and now >= self.seen_due:
            if self.flow_busy():
                self.seen_due = now + SEEN_REST  # the action's last focus is the one that counts
            else:
                self.seen_due = None
                self.unread.seen(self.niri.windows.values(), spaces.app_name)
                self.push_unread()
        saving = self.save_due()
        if not busy and saving is not None and now >= saving:  # while busy, saving would only meet the same lock
            self.auto_save(now)
        if busy:
            return BUSY_RETRY  # an action holds the locks: try again shortly, never spin
        return max(0.0, self.next_deadline() - now)

    def turn(self, timeout):
        """One turn of the loop: wait up to ``timeout`` for sockets, handle them, do what is due. Returns the
        next timeout."""
        for key, events in self.selector.select(timeout):
            now = time.monotonic()
            if key.data == "accept":
                self.accept()
            elif key.data == "niri":
                self.read_stream(now)
            elif key.data == "oom":
                self.read_oom(now)
            elif key.data == "pipewire":
                self.read_pipewire(now)
            elif key.data == "touchpad":
                self.read_touchpads(now)
            else:
                if events & selectors.EVENT_WRITE:
                    self.flush(key.data)
                if events & selectors.EVENT_READ and key.data in self.clients:
                    self.read_client(key.data, now)
        return self.step(time.monotonic())

    def serve(self):
        timeout = 0.0
        while True:
            timeout = self.turn(timeout)

    def close(self):
        """Close what the loop opened: the clients' connections, Niri's event stream, the oomd watcher's pipe and a
        running settle's or landing's output (the processes are left to end, as a controller that exits leaves them). The
        server socket is the caller's. The tests close it after each test; the controller's own exit closes all
        of it."""
        for client in list(self.clients):
            self.drop(client)
        if self.stream is not None:
            self.selector.unregister(self.stream)
            self.stream.close()
            self.stream = None
        if self.oom is not None:
            self.selector.unregister(self.oom.stdout)
            self.oom.stdout.close()
        if self.pipewire is not None:
            self.selector.unregister(self.pipewire.stdout)
            self.pipewire.stdout.close()
        if self.settler is not None:
            self.settler[1].close()
            self.settler = None
        if self.lander is not None:
            self.lander[1].close()
            self.lander = None
        if self.touchpads is not None:
            self.selector.unregister(self.touchpads)
            self.touchpads = None  # main() closes them
        self.selector.close()


def ask(request, timeout=5.0):
    """The controller's reply to one ``{"get": ...}`` request.

    FileNotFoundError or ConnectionRefusedError: no controller serves this session. TimeoutError: one does but
    is busy (an action holds Flow's locks).
    """
    with unix_socket.socket(unix_socket.AF_UNIX, unix_socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        connection.connect(str(socket_path()))
        connection.sendall(json.dumps(request).encode() + b"\n")
        with connection.makefile("rb") as answers:
            for line in answers:
                message = json.loads(line)
                if isinstance(message, dict) and "reply" in message:
                    return message["reply"]
    raise ConnectionResetError("The controller closed the connection without answering")


def listen(runtime, wait=True):
    """The controller's socket and its lock. One controller serves a runtime folder and Flow state: with
    ``wait`` a second one waits until the first has gone, then takes over; without, it gets (None, None)."""
    path = socket_path(runtime)
    lock = path.with_suffix(".lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if not wait:
            lock.close()
            return None, None
        print(f"flow-controller: another controller serves {path}; waiting for it to stop", file=sys.stderr,
              flush=True)
        fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        path.unlink()  # left by a controller that was killed: the lock says none runs
    except FileNotFoundError:
        pass
    server = unix_socket.socket(unix_socket.AF_UNIX, unix_socket.SOCK_STREAM)
    old = os.umask(0o077)
    try:
        server.bind(str(path))
    finally:
        os.umask(old)
    server.listen(16)
    server.setblocking(False)
    return server, lock


PR_SET_PDEATHSIG = 1


def die_with_parent():
    """In a child of the controller, before it runs: SIGTERM when the controller dies, even by SIGKILL, so a
    restarted controller never leaves its oomd watcher behind (it would sit idle until oomd next kills)."""
    prctl = getattr(ctypes.CDLL(None, use_errno=True), "prctl", None)  # Linux's; elsewhere (a test on a Mac) none
    if prctl is not None:
        prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


EXIT_DEADLINE = 5  # s for an exit to finish once SIGTERM came; then SIGALRM's default action ends the controller


def exit_on_sigterm():
    """SIGTERM (the shell's death, through pdeathsig) exits through ``finally``: a write in flight removes its
    temporary file, and main() closes its socket before it releases its lock.

    Only the first: prctl(2) has the parent-death signal sent when the thread that started the controller exits,
    and again when each thread it is then reparented to exits, so a multithreaded shell that dies thread by thread
    can send it more than once. A second SIGTERM raising again inside a ``finally`` would cut it short and leave a
    temporary file in the state folder. An exit that never finishes (its SystemExit swallowed in a finalizer, or a
    cleanup that hangs) can then no longer be ended by another SIGTERM, and would keep the lock a new controller
    waits on: SIGALRM ends it after EXIT_DEADLINE."""
    def exit_once(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.alarm(EXIT_DEADLINE)
        sys.exit(0)
    signal.signal(signal.SIGTERM, exit_once)


def main():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    niri_path = os.environ.get("NIRI_SOCKET")
    if not runtime or not niri_path:
        print("flow-controller: XDG_RUNTIME_DIR and NIRI_SOCKET must be set", file=sys.stderr)
        return 2
    exit_on_sigterm()
    server, lock = listen(Path(runtime))  # waits while another controller serves this session
    listened = time.monotonic()
    print("listening", flush=True)  # the shell connects on this line rather than waiting for its next try
    touchpads = swipe.open_touchpads()
    trial_log.record("controller-start")
    try:
        Controller(Path(state_home()) / "flow", niri_path, server, listened, oom_notice.MONITOR, touchpads,
                   trial=trial_log.enabled(), pipewire_command=in_use.MONITOR).serve()
    except KeyboardInterrupt:
        pass
    finally:
        if touchpads is not None:
            touchpads.close()
        # Before the lock is released, the socket is closed and its name removed: a waiting controller takes the
        # lock, then binds the name, and is never listening beside this one while the interpreter exits.
        server.close()
        socket_path(runtime).unlink(missing_ok=True)
        lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
