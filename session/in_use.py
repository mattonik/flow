"""What is using the camera, the microphone or the screen, for the in-use capsule (ADR-0023).

The resident controller feeds it two sources, and pushes ``{"in_use": state(...)}`` to the shell when the result
changes:

- **PipeWire's graph**, from ``pw-dump --monitor`` (``Graph``, ``Monitor``):
  - The microphone is a ``Stream/Input/Audio`` node linked from an ``Audio/Source`` node.
  - The camera is a ``Stream/Input/Video`` node linked from a ``Video/Source`` node. Chromium reads the camera
    through PipeWire with its ``WebRtcPipeWireCamera`` feature (ADR-0023's camera option 2).
  - Either counts only when its client is an app's process, not PipeWire's or WirePlumber's own: those make loopbacks,
    such as a Bluetooth headset's. A stream linked from a sink (its monitor) records what is played, not a
    microphone, and Chromium's screen share is a video stream linked from Niri's, not from a camera.
  - The process is the client's (``client.id``): PipeWire's own tools (pw-record) name it only there, not on the node.
- **Niri's casts**, from its event stream (``Casts``): a screen or a window shared through the portal, or recorded
  with screencopy, while ``is_active``.

Each entry is named by the app whose window's process the stream's process is, or descends from (``name``).
"""
import codecs
import json
import os
from pathlib import Path

# PipeWire's own processes: their streams are loopbacks and filters, not apps using a device.
PIPEWIRE_OWN = frozenset({"pipewire", "pipewire-pulse", "wireplumber"})
# (stream's media class, the class of the node it must be linked from), by kind.
DEVICES = {"microphone": ("Stream/Input/Audio", "Audio/Source"), "camera": ("Stream/Input/Video", "Video/Source")}
MAX_ANCESTORS = 64  # a parent chain longer than this is a loop, or not worth walking


class Graph:
    """PipeWire's objects by id, as ``pw-dump`` prints them: its first array, then each change. An object printed
    with ``"info": null`` was removed."""

    def __init__(self, objects=()):
        self.objects = {}
        self.apply(objects)

    def apply(self, objects):
        for obj in objects:
            if not isinstance(obj, dict) or not isinstance(obj.get("id"), int):
                continue
            if obj.get("info") is None and "metadata" not in obj:
                self.objects.pop(obj["id"], None)
            elif "type" in obj:
                self.objects[obj["id"]] = obj

    def props(self, ident):
        obj = self.objects.get(ident) or {}
        return ((obj.get("info") or {}).get("props")) or {}

    def nodes(self):
        return {i: self.props(i) for i, o in self.objects.items() if o.get("type") == "PipeWire:Interface:Node"}

    def links(self):
        """(output node, input node) of each link."""
        return [((o.get("info") or {}).get("output-node-id"), (o.get("info") or {}).get("input-node-id"))
                for o in self.objects.values() if o.get("type") == "PipeWire:Interface:Link"]

    def process(self, node_props):
        """(binary, pid) of the process behind a node: its client's, else the node's own."""
        client = self.props(node_props.get("client.id")) if isinstance(node_props.get("client.id"), int) else {}
        binary = client.get("application.process.binary") or node_props.get("application.process.binary")
        pid = client.get("application.process.id") or node_props.get("application.process.id")
        try:
            pid = int(pid) if pid is not None else None
        except (TypeError, ValueError):
            pid = None
        return binary, pid


def streams(graph, kind):
    """The streams of ``kind`` ("microphone" or "camera") an app has open: [(binary, pid)], one per stream."""
    stream_class, source_class = DEVICES[kind]
    nodes = graph.nodes()
    fed = {target for source, target in graph.links() if nodes.get(source, {}).get("media.class") == source_class}
    found = []
    for ident, props in nodes.items():
        if props.get("media.class") != stream_class or ident not in fed:
            continue
        binary, pid = graph.process(props)
        if binary and binary not in PIPEWIRE_OWN:
            found.append((binary, pid))
    return found


class Casts:
    """Niri's casts, by stream id, from its ``CastsChanged``, ``CastStartedOrChanged`` and ``CastStopped`` events."""

    def __init__(self):
        self.casts = {}

    def apply(self, name, data):
        """Apply one event; True if it was a cast event."""
        data = data if isinstance(data, dict) else {}
        if name == "CastsChanged":
            self.casts = {c["stream_id"]: c for c in data.get("casts") or [] if isinstance(c, dict) and "stream_id" in c}
        elif name == "CastStartedOrChanged":
            cast = data.get("cast")
            if isinstance(cast, dict) and "stream_id" in cast:
                self.casts[cast["stream_id"]] = cast
        elif name == "CastStopped":
            self.casts.pop(data.get("stream_id"), None)
        else:
            return False
        return True

    def reset(self):
        self.casts = {}


def screens(casts):
    """The active casts, one entry per target: {"target", "sessions", "kinds", "pids"}. A target not yet set
    (``Nothing``) is still a screen in use."""
    rows = {}
    for cast in sorted(casts, key=lambda c: c.get("stream_id", 0)):
        if not cast.get("is_active"):
            continue
        target = cast.get("target") if isinstance(cast.get("target"), dict) else {"Nothing": {}}
        row = rows.setdefault(json.dumps(target, sort_keys=True), {"target": target, "sessions": [], "kinds": [],
                                                                   "pids": []})
        for key, value in (("sessions", cast.get("session_id")), ("kinds", cast.get("kind")), ("pids", cast.get("pid"))):
            if value is not None and value not in row[key]:
                row[key].append(value)
    return list(rows.values())


def parent(pid, proc=Path("/proc")):
    """The parent of process ``pid``, or None (from /proc/PID/stat, whose second field may hold spaces)."""
    try:
        stat = (proc / str(pid) / "stat").read_text()
        return int(stat[stat.rindex(")") + 2:].split()[1])
    except (OSError, ValueError, IndexError):
        return None


def windows_of(pid, windows, parent=parent):
    """The windows of the nearest process, ``pid`` or an ancestor, that Niri knows as a window's: [window], or []."""
    by_pid = {}
    for window in windows:
        if isinstance(window, dict) and isinstance(window.get("pid"), int):
            by_pid.setdefault(window["pid"], []).append(window)
    seen = set()
    while isinstance(pid, int) and pid > 1 and pid not in seen and len(seen) < MAX_ANCESTORS:
        if pid in by_pid:
            return sorted(by_pid[pid], key=lambda w: w.get("id", 0))
        seen.add(pid)
        pid = parent(pid)
    return []


def name(binary, windows, app_name):
    """What to call an app: its windows' app names (each once, in window order), else its binary."""
    names = []
    for window in windows:
        found = app_name(window.get("app_id") or "") if window.get("app_id") else None
        found = found or window.get("app_id")
        if found and found not in names:
            names.append(found)
    return " · ".join(names) if names else (binary or "An app")


def state(graph, casts, windows, app_name, parent=parent):
    """{"camera": [...], "microphone": [...], "screen": [...]}: one entry per app (or per shared target), each
    {"app", "binary", "pid", "windows"}, and a screen's also {"target", "sessions", "kinds"}."""
    windows = list(windows)
    result = {}
    for kind in ("camera", "microphone"):
        entries = {}
        for binary, pid in streams(graph, kind):
            own = windows_of(pid, windows, parent)
            key = tuple(w.get("id") for w in own) or (binary, pid)
            entries.setdefault(key, {"app": name(binary, own, app_name), "binary": binary, "pid": pid,
                                     "windows": [w.get("id") for w in own]})
        result[kind] = list(entries.values())
    result["screen"] = []
    for row in screens(casts):
        own = next((windows_of(pid, windows, parent) for pid in row["pids"]), [])
        shared = (row["target"].get("Window") or {}).get("id")
        result["screen"].append({"target": row["target"], "sessions": row["sessions"], "kinds": row["kinds"],
                                 "app": name(None, own, app_name) if own else None, "pid": (row["pids"] or [None])[0],
                                 "windows": [w.get("id") for w in own], "shared_window": shared})
    return result


class Monitor:
    """``pw-dump --monitor``'s output, fed in pieces as bytes: its JSON arrays, decoded as each one is complete."""

    def __init__(self):
        self.buffer = ""
        self.text = codecs.getincrementaldecoder("utf-8")(errors="replace")  # a character may span two reads
        self.decoder = json.JSONDecoder()

    def feed(self, data):
        """The arrays complete in what has come so far."""
        self.buffer += self.text.decode(data)
        arrays = []
        while True:
            start = len(self.buffer) - len(self.buffer.lstrip())
            if start == len(self.buffer):
                self.buffer = ""
                break
            try:
                value, end = self.decoder.raw_decode(self.buffer, start)
            except ValueError:
                if self.buffer[start] not in "[{":
                    # Not JSON (a warning pw-dump printed): skip the line.
                    newline = self.buffer.find("\n", start)
                    if newline < 0:
                        break
                    self.buffer = self.buffer[newline + 1:]
                    continue
                self.buffer = self.buffer[start:]
                break
            self.buffer = self.buffer[end:]
            if isinstance(value, list):
                arrays.append(value)
        return arrays


MONITOR = ("pw-dump", "--monitor", "--no-colors")


def environment():
    """pw-dump's environment: the session's, with colours off."""
    return dict(os.environ, NO_COLOR="1")
