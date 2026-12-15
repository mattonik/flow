#!/usr/bin/env python3
"""ADR-0020's check 6 in the guest: a call in the trial's Chromium web app, with sound out, a microphone, a camera and
screen sharing, as far as the guest can show it without Teams (docs/engineering/ADR-0020-floe-or-omarchy-trial.md).

The call is a page that calls itself (tests/call/index.html), served from 127.0.0.1: it sends the camera and the
microphone (getUserMedia) and the screen (getDisplayMedia) through one RTCPeerConnection to another, shows and plays
what arrives, and reports it to this script. It opens as the trial opens Teams (ADR-0022): a Chromium ``--app``
window, from a desktop entry with the installed Teams entry's Chromium and flags, launched with gio in a systemd scope
of its own (as Flow's helpers launch apps, though Flow names its scopes), with the Niri session's environment, side by
side in a pinned Group with two more web apps of the same profile (two plain pages standing in for ChatGPT and
Google Chat, at Teams' 553 px and their 300 and 426).

The devices are fakes, made for the run and removed after it, never part of Floe's module:
- the camera: v4l2loopback (FLOW_V4L2LOOPBACK, the module built for the running kernel), fed GStreamer's SMPTE bars.
  When Chromium reads the camera through PipeWire (WebRtcPipeWireCamera: in the Teams entry's flags, as ADR-0023 has
  the trial's, or added by ``--pipewire-camera``), WirePlumber is restarted once the feeder writes, so that it offers
  the loopback as a camera; the camera portal's dialog is answered *Grant Access*, and the answer it stores is
  removed after the run (the run refuses to start with one stored);
- the microphone: a 440 Hz tone played into a null sink (``flow-call-tone``), whose monitor a remapped source
  (``flow-call-mic``) offers as a microphone;
- the speakers: a null sink (``flow-call-out``), made the default by its priority, whose monitor is recorded.

Checks, in order:
- ``in-use, before the apps``: the shell shows nothing in use, and no capsule (ADR-0023; the shell's ``in_use``).
- ``group``: the three web apps open from their entries, each with its own app ID, as a pinned side-by-side Group.
- ``prompt``: Chromium asks for the camera and the microphone in the call's window (no window of its own), and the
  page has nothing until *Allow this time* is clicked.
- ``camera``: Chromium holds the camera's device (PipeWire does, for a stream of Chromium's, through PipeWire), and
  frames arrive at 640×480 showing the bars in their order.
- ``in-use``: the camera and the microphone are in use, Chromium's, with the call's window among theirs, in one
  capsule 3 px from the top. A click at the capsule's centre focuses the window below it and opens nothing. The
  Island opened on the screen shows the glyphs and hides the capsule, which comes back when it closes; Desk's and
  Overview's top rows show the glyphs, and no capsule.
- ``in-use`` again, after ``stop-cast``: the clock pill set on carries the glyphs and the capsule goes; with the
  switcher open the pill hides and the capsule shows. A simulated notched screen's band carries the glyphs, and no
  capsule. A notification's banner hangs below the capsule. With a second display (Virtual-2, plugged in through
  sysfs) each display has the capsule, and Desk open on the call's display hides it there only.
- ``microphone``: Chromium's capture stream is in PipeWire, and the received audio has a level, which falls to next
  to nothing when the source is muted and comes back.
- ``sound``: the tone plays out: the speakers' monitor has it at 440 Hz and not at 1 kHz; with the source muted,
  not at 440 Hz either.
- ``screen``: *Share screen*, Chromium's picker, its *Entire Screen*, the portal's Share Screen dialog (Floe's
  picker, xdg-desktop-portal-gnome), Share in both. Niri casts the output, the page gets the screen at its size, a
  received frame shows what grim shows, and the Group keeps its windows, widths and pin. The page stops its track:
  the cast ends, Chromium's sharing bar goes, Niri's PipeWire stream goes. While the share runs, the call keeps the
  keyboard focus, which Chromium's sharing bar takes as it opens and Floe's controller hands back
  (flow_controller.focus_back_to): a word typed (wtype, random letters) reaches the page. The detail shows how many
  times the controller handed the focus back during the share.
- ``window``: the same through *Window*: the portal's window list, a row whose window is one of the other web apps,
  Niri casting that window, and a frame of that app's colour at about its size. The call keeps the keyboard focus here
  too. Chromium's own *Stop sharing* bar ends it: the page's track ends and the cast with it.
- ``stop-cast``: a share ended from outside the app, by Niri's ``stop-cast`` (what a Floe control would run): the
  page's track ends.
- ``camera-off``: the page stops its camera track: the microphone alone is in use. Shared again, the screen is in
  use and the camera isn't (Chromium's stream of the screen is a video stream too); stopped, the microphone alone.
- ``hang-up``: every track ends; nothing holds the camera's device, and Chromium's PipeWire capture stream is gone.
  Nothing is in use, and no capsule.
Each of ``screen``, ``window`` and ``stop-cast`` also checks the screen's glyph while it shares and its going after.
The in-use states must show within ``IN_USE_WITHIN`` (2 s). A measurement closes the run: the CPU seconds of the
smoke's controller and its ``pw-dump`` from *Allow* to hang-up.

Run it with tests/run_call_smoke.sh, which builds the tools, holds the screen lock, stops the installed shell, removes
whatever fake device a killed run left (FLOW_CALL_LEFTOVERS), and checks the user's Flow state and WirePlumber's
default devices are the same afterwards. SIGTERM and SIGHUP end the run through its clean-up. This script starts a
shell of its own, from the installed /etc/flow/shell.qml, on a state folder of its own, and opens its windows on an
empty workspace.
``--neutralise session-type`` launches the apps with XDG_SESSION_TYPE=tty (as from an ssh login): Chromium then shares
the empty X11 screen through XWayland, with no portal; ``screen`` must fail. ``--shell PATH`` runs another shell (a
changed copy of the installed one, with FloeTheme.qml beside it). ``--dumps DIR`` saves ``pw-dump`` at named moments and
Niri's casts as they change (the data of tests/test_in_use.py, trimmed by tests/in_use/trim.py).
"""

import argparse
import array
import hashlib
import http.server
import json
import math
import os
from pathlib import Path
import queue
import random
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import call_cost  # noqa: E402
from isolated_state import IsolatedState, shell_config  # noqa: E402
from pointer import Pointer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "tests" / "call" / "index.html"
SHELL = "/etc/flow/shell.qml"
PIPEWIRE_CAMERA = "WebRtcPipeWireCamera"
# The in-use sign's cost during a call (docs/performance.md): the window sampled while the camera, the microphone and a
# screen share run, and the starts and stops of a stream timed, with the limits on them.
COST_SECONDS = 30
COST_CYCLES = 8
COST_LIMITS = {"controller_cpu_percent": 1.0, "pw_dump_cpu_percent": 1.0, "arrays_per_second": 10.0,
               "pipewire_ms_per_second": 5.0, "rss_kib_max": 64 * 1024, "push_lag_ms_median": 100.0, "push_lag_ms_max": 250.0}
# A pw-dump that stands in for the real one in the run's own PATH. "off": prints nothing. "chatty": a graph that
# changes 200 times a second, each change an object with 2 KB of properties (the limits must fail for it).
STAND_INS = {"off": "#!/bin/sh\nexec sleep 100000\n",
             "chatty": """#!/usr/bin/env python3
import json, sys, time
n = 0
while True:
    n += 1
    obj = {"id": 90000 + n % 50, "type": "PipeWire:Interface:Node",
           "info": {"props": {"media.class": "Audio/Sink", "node.name": f"chatty-{n % 50}", "n": n,
                              "padding": "x" * 2000}}}
    sys.stdout.write(json.dumps([obj], indent=2) + "\\n")
    sys.stdout.flush()
    time.sleep(0.005)
"""}
TEAMS = "chrome-teams.microsoft.com__-Default"
APPS = {"call": "chrome-127.0.0.1__call_-Default", "notes": "chrome-127.0.0.1__notes_-Default",
        "chat": "chrome-127.0.0.1__chat_-Default"}
WIDTHS = {"call": 553, "notes": 300, "chat": 426}  # the trial's Group: Teams one step wider (ADR-0022)
SINK, TONE, SOURCE = "flow-call-out", "flow-call-tone", "flow-call-mic"
CAMERA_LABEL = "Floe-test-camera"
# The in-use capsule (ADR-0023): 3 px below the top edge, 18 px tall; it shows and goes within this many seconds.
CAPSULE_TOP, CAPSULE_HEIGHT, IN_USE_WITHIN = 3, 18, 2.0
# The guest's second virtual output, plugged in through sysfs (as tests/niri_desk_overview_smoke.py does).
SECOND_DISPLAY = "Virtual-2"
SECOND_DISPLAY_STATUS = f"/sys/class/drm/card1-{SECOND_DISPLAY}/status"
# videotestsrc's "smpte", its top two thirds, left to right: white, yellow, cyan, green, magenta, red, blue.
SMPTE = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0), (255, 0, 255), (255, 0, 0), (0, 0, 255)]
TONE_HZ, RATE = 440, 48000

# Where Chromium 157 draws its prompt and picker, from the call window's top left, at the Group's 553 px (measured in
# the guest, docs/screenshots/2026-12-12-check-6-call). Each click is checked by what follows it.
ALLOW_THIS_TIME = (201, 625)
SHARE_BUTTON = (40, 54)
PICKER_TABS = {"tab": (104, 125), "window": (266, 125), "screen": (422, 125)}
PICKER_ITEM = (115, 240)
PICKER_SHARE, PICKER_CANCEL = (468, 564), (378, 564)
# xdg-desktop-portal-gnome's Share Screen dialog: Share at the right of its header bar, the list's rows 55 px apart.
DIALOG_SHARE = (-45, 23)
DIALOG_FIRST_ROW, DIALOG_ROW_STEP = (330, 147), 55
# Chromium's "… is sharing …" bar: Stop sharing, from its right edge.
BAR_STOP = (-125, 33)
# The camera portal's "Allow Apps to Use the Camera?" (xdg-desktop-portal-gtk's Access dialog, with Chromium's
# WebRtcPipeWireCamera): Grant Access, from its bottom right.
PORTAL_GRANT = (-128, -23)
PERMISSIONS = ["busctl", "--user", "--json=short", "call", "org.freedesktop.impl.portal.PermissionStore",
               "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore"]
# Typed in the call while it shares the screen: letters only (Space or Enter in the bar would press Stop sharing).
# A word of its own each run, after a lone Shift: Niri does not resend a virtual keymap equal to the last one, and a
# client then reads wtype's keycodes with an older keymap ("floe" arrived as "1234" once).
FOCUS_LETTERS, FOCUS_LENGTH = "abcdefghijklmnopqrstuvwxyz", 8


class Failed(AssertionError):
    pass


def check(name, ok, detail=""):
    print(json.dumps({"check": name, "ok": bool(ok), **({"detail": detail} if detail else {})}), flush=True)
    if not ok:
        raise Failed(f"{name}: {detail}")


def wait_for(test, label, timeout=15, step=0.2):
    end = time.monotonic() + timeout
    while True:
        value = test()
        if value:
            return value
        if time.monotonic() >= end:
            raise Failed(f"Timed out waiting for {label() if callable(label) else label}")
        time.sleep(step)


def run(*argv, timeout=60, check_rc=True, **kw):
    done = subprocess.run(argv, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, **kw)
    if check_rc and done.returncode:
        raise Failed(f"{shlex.join(map(str, argv))} failed ({done.returncode}): {done.stderr.strip()[-400:]}")
    return done.stdout


def niri(*args):
    return run("niri", "msg", *args)


def read(kind):
    return json.loads(niri("-j", kind))


# --- Pure helpers (tests/test_call_smoke.py) ------------------------------------------------------------------------

def tone_amplitude(samples, frequency, rate=RATE):
    """The amplitude of one frequency in signed 16-bit samples (Goertzel), in sample units: a pure tone of amplitude
    A gives about A at its frequency and about 0 elsewhere."""
    if not samples:
        return 0.0
    k = 2 * math.cos(2 * math.pi * frequency / rate)
    s1 = s2 = 0.0
    for x in samples:
        s1, s2 = x + k * s1 - s2, s1
    power = s1 * s1 + s2 * s2 - k * s1 * s2
    return 2 * math.sqrt(max(power, 0.0)) / len(samples)


def bars_match(found, expected=SMPTE, tolerance=60):
    """Whether the camera's sampled bars are the test pattern's, in order (a codec moves colours a little)."""
    return len(found) == len(expected) and all(
        all(abs(a - b) <= tolerance for a, b in zip(f, e)) for f, e in zip(found, expected))


def block_means(image, columns, rows):
    """The mean colour of each block of a columns × rows grid over an Image, sampled every 4th pixel."""
    means = []
    for r in range(rows):
        for c in range(columns):
            x0, x1 = c * image.width // columns, (c + 1) * image.width // columns
            y0, y1 = r * image.height // rows, (r + 1) * image.height // rows
            points = [image.pixel(x, y) for y in range(y0, y1, 4) for x in range(x0, x1, 4)]
            means.append(tuple(sum(p[i] for p in points) / len(points) for i in range(3)))
    return means


def matching_blocks(a, b, tolerance=24):
    return sum(all(abs(p - q) <= tolerance for p, q in zip(x, y)) for x, y in zip(a, b))


def energy_rms(before, after, seconds):
    """The RMS audio level between two readings of WebRTC's totalAudioEnergy (the sum of level² × duration), over the
    audio's own ``seconds`` (the change in its totalSamplesDuration)."""
    return math.sqrt(max(after - before, 0.0) / seconds) if seconds > 0 else 0.0


def window_frame_fits(frame_width, window_width):
    """A shared window's frame is the window and a little of Niri's border around it, never narrower."""
    return window_width <= frame_width <= window_width + 32


def call_exec(teams_exec, url, profile, extra=()):
    """The test page's Exec, from the installed Teams entry's: its Chromium and flags, a profile of the run's own (a
    plain-text password store, as the guest's automatic login unlocks no keyring), and the page instead of Teams.
    ``extra`` flags go after the entry's (``--chromium-flag``)."""
    argv = shlex.split(teams_exec)
    apps = [a for a in argv if a.startswith("--app=")]
    if len(apps) != 1 or not argv[0].endswith("/chromium"):
        raise ValueError(f"The Teams entry's Exec is not a Chromium --app: {teams_exec}")
    flags = [a for a in argv[1:] if not a.startswith("--app=")]
    return shlex.join([argv[0], *flags, *extra, f"--user-data-dir={profile}", "--password-store=basic", f"--app={url}"])


# --- The page's server ----------------------------------------------------------------------------------------------

class Pages:
    """Serves the call page and two plain pages, takes the page's reports and frames, and hands it commands."""

    def __init__(self, folder, colours):
        self.folder, self.colours = folder, colours
        self.reports, self.commands = queue.Queue(), queue.Queue()
        self.latest = {}  # kind → its last report
        pages = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, body, kind="text/plain"):
                body = body.encode() if isinstance(body, str) else body
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/command":
                    try:
                        return self.reply(pages.commands.get_nowait())
                    except queue.Empty:
                        return self.reply("")
                if path == "/call/":
                    return self.reply(PAGE.read_bytes(), "text/html")
                name = path.strip("/")
                if name in pages.colours:
                    colour = "%02x%02x%02x" % pages.colours[name]
                    return self.reply(f"<!doctype html><title>{name.title()} {colour}</title>"
                                      f"<body style='margin:0;background:#{colour}'></body>", "text/html")
                self.send_error(404)

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if self.path.startswith("/frame?name="):
                    name = re.sub(r"[^a-z-]", "", self.path.split("=", 1)[1])
                    (pages.folder / f"frame-{name}.png").write_bytes(body)
                else:
                    report = json.loads(body)
                    pages.latest[report["kind"]] = report
                    if report["kind"] != "stats":
                        pages.reports.put(report)
                        with open(pages.folder / "reports.jsonl", "a") as log:
                            log.write(json.dumps(report) + "\n")
                self.reply("")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, name):
        return f"http://127.0.0.1:{self.port}/{name}/"

    def wait(self, kinds, timeout=30):
        """The next report of one of ``kinds``; reports of other kinds are left behind."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                report = self.reports.get(timeout=max(0.1, end - time.monotonic()))
            except queue.Empty:
                break
            if report["kind"] in kinds:
                return report
        raise Failed(f"The page reported none of {kinds} in {timeout} s")

    def drain(self):
        while not self.reports.empty():
            self.reports.get_nowait()

    def stats(self, after=None):
        """The page's latest stats, waiting for one newer than ``after`` (a time in ms)."""
        return wait_for(lambda: (s := self.latest.get("stats")) and (after is None or s["at"] > after) and s,
                        "the page's stats", timeout=10)

    def close(self):
        self.server.shutdown()


# --- The fake devices -----------------------------------------------------------------------------------------------

class Devices:
    """The camera, microphone and speakers of the run, and their removal."""

    def __init__(self, run_dir, pipewire_camera=False):
        self.dir, self.modules, self.processes, self.video, self.logs = run_dir, [], [], None, []
        self.pipewire_camera = pipewire_camera
        # What a run killed outright leaves, for tests/run_call_smoke.sh to remove: "window ID", "folder PATH",
        # "pgid N" and "module N" lines, cleared once the clean-up has removed them.
        self.leftovers = Path(os.environ["FLOW_CALL_LEFTOVERS"]) if os.environ.get("FLOW_CALL_LEFTOVERS") else None

    def note(self, line):
        if self.leftovers:
            with open(self.leftovers, "a") as notes:
                notes.write(line + "\n")

    def start(self):
        loopback = os.environ.get("FLOW_V4L2LOOPBACK")
        if not loopback:
            raise Failed("FLOW_V4L2LOOPBACK names no v4l2loopback module (tests/run_call_smoke.sh builds it)")
        module = next((m for m in Path(loopback).rglob("v4l2loopback.ko*")
                       if re.fullmatch(r"v4l2loopback\.ko(\.(xz|zst|gz))?", m.name)), None)
        if module is None:
            raise Failed(f"No v4l2loopback module under {loopback}")
        if Path("/sys/module/v4l2loopback").exists():
            raise Failed("v4l2loopback is loaded already: another test's camera; unload it first")
        number = next(n for n in range(9, 64) if not Path(f"/dev/video{n}").exists())
        run("sudo", "-n", "modprobe", "videodev")
        run("sudo", "-n", "insmod", str(module), f"video_nr={number}", f"card_label={CAMERA_LABEL}", "exclusive_caps=1")
        self.video = f"/dev/video{number}"
        wait_for(lambda: os.access(self.video, os.R_OK | os.W_OK), f"{self.video} to be the user's (uaccess)")
        self.spawn("camera", ["gst-launch-1.0", "-q", "videotestsrc", "is-live=true", "pattern=smpte", "!",
                              "video/x-raw,width=640,height=480,framerate=30/1", "!", "videoconvert", "!",
                              "video/x-raw,format=YUY2", "!", "v4l2sink", f"device={self.video}"])
        if self.pipewire_camera:
            # With exclusive_caps, v4l2loopback offers capture only once the feeder writes, and WirePlumber, which
            # looked at the device as it appeared, made no source of it. Restarted, it looks again (the runner puts
            # WirePlumber's state back after the run). A real camera captures from the start.
            time.sleep(2)
            run("systemctl", "--user", "restart", "wireplumber")
            node = wait_for(lambda: camera_node(pipewire(), self.video), f"a PipeWire source for {self.video}",
                            timeout=20, step=0.5)
            check("devices: PipeWire offers the camera (for Chromium's PipeWire camera)", True,
                  json.dumps({k: v for k, v in node.items() if k.startswith(("media.", "node.name", "object.path"))}))
        # The speakers first, and the most wanted: WirePlumber makes the default the sink of highest priority, so the
        # user's default choice (default-nodes) is never written.
        self.load("module-null-sink", f"sink_name={SINK}", "sink_properties=device.description=Flow-call-out "
                                                           "priority.session=3000")
        self.load("module-null-sink", f"sink_name={TONE}", "sink_properties=device.description=Flow-call-tone "
                                                           "priority.session=1")
        self.load("module-remap-source", f"source_name={SOURCE}", f"master={TONE}.monitor",
                  "source_properties=device.description=Flow-call-microphone priority.session=3000")
        # GStreamer's pipewiresink stopped every PipeWire node from running in the guest (until PipeWire restarted), so
        # the tone goes through pw-cat.
        self.spawn("tone", ["sh", "-c", f"exec python3 -c {shlex.quote(TONE_SCRIPT)} | exec pw-cat --playback --raw "
                                        f"--format s16 --rate {RATE} --channels 1 --target {TONE} -"])
        # WirePlumber picks the new defaults after a moment (longer just after it restarts, as after another run).
        def defaults():
            return run("pactl", "get-default-sink").strip(), run("pactl", "get-default-source").strip()
        try:
            wait_for(lambda: defaults() == (SINK, SOURCE), "WirePlumber to make the run's devices the defaults",
                     timeout=10, step=0.5)
        except Failed:
            pass  # the check says what they are
        check("devices: the run's speakers and microphone are the defaults", defaults() == (SINK, SOURCE),
              str(defaults()))
        level = wait_for(lambda: (lambda s: tone_amplitude(s, TONE_HZ) > 1000 and s)(self.record(SOURCE, 0.5)),
                         "the tone on the microphone (PipeWire processes no audio: restart the user's PipeWire)",
                         timeout=15, step=0.5)
        check("devices: a camera, the microphone's tone and the speakers", True,
              f"{self.video} ({CAMERA_LABEL}), {SOURCE} at {tone_amplitude(level, TONE_HZ):.0f} at {TONE_HZ} Hz, {SINK}")

    def spawn(self, name, argv):
        self.logs.append(open(self.dir / f"{name}.log", "w"))
        self.processes.append(subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=self.logs[-1],
                                               stderr=subprocess.STDOUT, start_new_session=True))
        self.note(f"pgid {self.processes[-1].pid}")

    def load(self, *args):
        self.modules.append(run("pactl", "load-module", *args).strip())
        self.note(f"module {self.modules[-1]}")

    def record(self, device, seconds):
        """``seconds`` of ``device`` (a source, or a sink's monitor), mono s16 at RATE, as samples."""
        size = int(RATE * seconds) * 2
        process = subprocess.Popen(["parec", "-d", device, "--format=s16le", f"--rate={RATE}", "--channels=1", "--raw"],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        data = b""
        end = time.monotonic() + seconds + 5
        try:
            while len(data) < size and time.monotonic() < end:
                chunk = process.stdout.read1(size - len(data))
                if not chunk:
                    break
                data += chunk
        finally:
            process.kill()
            process.wait()
        return array.array("h", data[:len(data) // 2 * 2]).tolist()

    def mute(self, on):
        run("pactl", "set-source-mute", SOURCE, "1" if on else "0")

    def holders(self, feeders=False):
        """The processes that have the camera's device open, as "PID NAME": without the test pattern's feeder (a
        process group of the run's own) unless ``feeders``."""
        ours = {p.pid for p in self.processes}
        found = []
        for proc in Path("/proc").iterdir():
            if not proc.name.isdigit():
                continue
            try:
                if not feeders and os.getpgid(int(proc.name)) in ours:
                    continue
                if any(os.readlink(fd) == self.video for fd in (proc / "fd").iterdir()):
                    found.append(f"{proc.name} {(proc / 'comm').read_text().strip()}")
            except OSError:
                pass
        return found

    def stop(self):
        for process in self.processes:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
        for log in self.logs:
            log.close()
        for module in reversed(self.modules):
            run("pactl", "unload-module", module, check_rc=False)
        if self.leftovers:
            self.leftovers.write_text("")  # the windows, feeders and modules are gone: nothing for the runner
        if self.video:
            wait_for(lambda: not self.holders(feeders=True), lambda: f"{self.video} to be closed: "
                     f"{self.holders(feeders=True)}", timeout=15)
            run("sudo", "-n", "rmmod", "v4l2loopback")


TONE_SCRIPT = f"""
import math, struct, sys
period = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * {TONE_HZ} * i / {RATE}))) for i in range({RATE} // 10))
while True:
    sys.stdout.buffer.write(period)
"""


# --- The smoke ------------------------------------------------------------------------------------------------------

def pipewire():
    return json.loads(run("pw-dump"))


def streams(objects, media_class):
    return [o for o in objects if o.get("type") == "PipeWire:Interface:Node"
            and ((o.get("info") or {}).get("props") or {}).get("media.class") == media_class]


def chromium_capture():
    """Chromium's microphone streams in PipeWire."""
    return [o for o in streams(pipewire(), "Stream/Input/Audio")
            if o["info"]["props"].get("application.process.binary") == "chromium"]


def chromium_cameras(objects):
    """Chromium's video streams in PipeWire that are linked from a camera (a ``Video/Source`` node): its camera when
    it reads it through PipeWire (``WebRtcPipeWireCamera``), not its screen shares, which Niri's node feeds."""
    props = {o["id"]: ((o.get("info") or {}).get("props") or {}) for o in objects}
    nodes = {o["id"]: props[o["id"]] for o in objects if o.get("type") == "PipeWire:Interface:Node"}
    sources = {i for i, node in nodes.items() if node.get("media.class") == "Video/Source"}
    linked = {(o.get("info") or {}).get("input-node-id") for o in objects if o.get("type") == "PipeWire:Interface:Link"
              and (o.get("info") or {}).get("output-node-id") in sources}
    # Through the portal's PipeWire connection, the process is named on the stream's client, not on the node.
    return [i for i, node in nodes.items() if node.get("media.class") == "Stream/Input/Video" and i in linked
            and props.get(node.get("client.id"), {}).get("application.process.binary") == "chromium"]


def camera_node(objects, video):
    """The props of PipeWire's ``Video/Source`` node for the V4L2 device ``video``, or None."""
    props = {o["id"]: ((o.get("info") or {}).get("props") or {}) for o in objects}
    for ident, node in props.items():
        device = props.get(node.get("device.id"), {})
        if node.get("media.class") == "Video/Source" and (device.get("api.v4l2.path") == video
                                                          or node.get("api.v4l2.path") == video):
            return node
    return None


def camera_permission():
    """The portal's stored camera answers (the permission store's devices/camera entry), or None."""
    done = subprocess.run([*PERMISSIONS, "Lookup", "ss", "devices", "camera"], text=True, capture_output=True,
                          timeout=10)
    if done.returncode:
        if "No entry" in done.stderr or "not found" in done.stderr.lower():
            return None
        raise Failed(f"The permission store: {done.stderr.strip()}")
    return json.loads(done.stdout)["data"][0]


class Observer:
    """For ``--dumps DIR``: ``pw-dump`` saved at named moments (DIR/NAME.json), and every change to Niri's casts, read
    four times a second, in DIR/casts.jsonl with the seconds since the start."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.start = time.monotonic()
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()

    def watch(self):
        last = None
        with open(self.folder / "casts.jsonl", "a") as log:
            while not self.done.wait(0.25):
                try:
                    casts = read("casts")
                except Exception as exc:  # noqa: BLE001  logged, and the watch goes on
                    casts = {"error": str(exc)}
                if casts != last:
                    log.write(json.dumps({"t": round(time.monotonic() - self.start, 2), "casts": casts}) + "\n")
                    log.flush()
                    last = casts

    def dump(self, name):
        (self.folder / f"{name}.json").write_text(run("pw-dump"))
        print(json.dumps({"dump": name, "t": round(time.monotonic() - self.start, 2)}), flush=True)

    def dump_during(self, name, step, delay=0.4):
        """``step()``, with a dump taken ``delay`` seconds after it starts."""
        thread = threading.Thread(target=lambda: (time.sleep(delay), self.dump(name)))
        thread.start()
        try:
            return step()
        finally:
            thread.join()

    def close(self):
        self.done.set()
        self.thread.join(2)


def gio():
    """The gio Flow's installed helpers open apps with (tests/niri_reboot_pins_smoke.py's way)."""
    found = re.search(r"/nix/store/[^/:\"]*-glib-[^/:\"]*/bin", Path(shutil.which("flow-recovery")).read_text())
    if not found:
        raise Failed("flow-recovery names no glib: its shape has changed")
    return found.group(0) + "/gio"


def installed_entry(app):
    for folder in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        path = Path(folder) / "applications" / f"{app}.desktop"
        if path.is_file():
            return path
    return None


class Smoke:
    def __init__(self, tmp, out, neutralise=None, pipewire_camera=False, dumps=None, shell=SHELL, reader="on"):
        self.tmp, self.out, self.neutralise = Path(tmp), Path(out), neutralise
        self.reader = reader  # "off" or "chatty": a pw-dump that prints nothing, or too much, stands in (STAND_INS)
        self.shell_path = shell
        self.pipewire_camera = pipewire_camera  # or the Teams entry's flags ask for it (set_up)
        self.chromium_flags = []
        self.observer = Observer(dumps) if dumps else None
        self.out.mkdir(parents=True, exist_ok=True)
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.tmp))
        if reader != "on":
            silent = self.tmp / "silent-bin"
            silent.mkdir()
            (silent / "pw-dump").write_text(STAND_INS[reader])
            (silent / "pw-dump").chmod(0o755)
            self.env["PATH"] = f"{silent}:{os.environ['PATH']}"
        self.config = Path(shell_config(tmp))
        self.devices = Devices(self.out, pipewire_camera)
        self.pages = None
        self.shell = None
        self.shell_log = None
        self.pointer = Pointer()
        self.ids = {}
        self.workspace = None
        # Not in the state folder: Chromium's crash handler can outlive its windows.
        self.profile = Path(tempfile.mkdtemp(prefix="flow-call-chromium-"))
        self.devices.note(f"folder {self.tmp}")  # the state folder, which IsolatedState removes on a normal exit
        self.devices.note(f"folder {self.profile}")
        self.colours = {}
        self.shots = 0

    # --- set up ----------------------------------------------------------------------------------------------------
    def spaces(self, *args):
        done = subprocess.run(["flow-spaces", *map(str, args)], env=self.env, text=True, stdout=subprocess.PIPE,
                              timeout=60)
        value = json.loads(done.stdout or "{}")
        if done.returncode or "error" in value:
            raise Failed(f"flow-spaces {args}: {value}")
        return value

    def ipc(self, *args):
        return subprocess.run(["quickshell", "ipc", "-p", self.shell_path, "call", "desk", *map(str, args)], text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10).stdout.strip()

    def start_shell(self):
        self.shell_log = open(self.out / "shell.log", "a")
        self.shell = subprocess.Popen(["quickshell", "-p", self.shell_path], env=dict(self.env, XDG_CONFIG_HOME=str(self.config)),
                                      start_new_session=True, stdin=subprocess.DEVNULL, stdout=self.shell_log,
                                      stderr=subprocess.STDOUT)
        wait_for(lambda: self.shell.poll() is None and self.ipc("toast") == "", "the shell to start", timeout=30,
                 step=0.3)
        time.sleep(2)

    def shot(self, name):
        self.shots += 1
        path = self.out / f"{self.shots:02d}-{name}.png"
        run("grim", str(path), timeout=30)
        return path

    def window(self, name):
        found = [w for w in read("windows") if w.get("app_id") == APPS[name]]
        if len(found) != 1:
            raise Failed(f"{len(found)} windows of {APPS[name]}: {[(w['app_id'], w['title']) for w in read('windows')]}")
        return found[0]

    def floating(self, test):
        return [w for w in read("windows") if w.get("is_floating") and test(w)]

    def origin(self, name):
        """The screen position of a Group member's top left: the Group's columns from the left edge, in order."""
        x = 0
        for other in sorted(self.ids, key=lambda n: self.window(n)["layout"]["pos_in_scrolling_layout"][0]):
            if other == name:
                return x, 0
            x += round(self.window(other)["layout"]["tile_size"][0])
        raise Failed(f"{name} is not in the Group")

    def at(self, name, offset):
        x, y = self.origin(name)
        return x + offset[0], y + offset[1]

    def floating_at(self, window, offset):
        (x, y), (w, h) = window["layout"]["tile_pos_in_workspace_view"], window["layout"]["tile_size"]
        return (round(x + (offset[0] if offset[0] >= 0 else w + offset[0])),
                round(y + (offset[1] if offset[1] >= 0 else h + offset[1])))

    def columns(self):
        return sorted((w["layout"]["pos_in_scrolling_layout"], w["app_id"]) for w in read("windows")
                      if w["app_id"] in APPS.values() and not w["is_floating"])

    def widths(self):
        return {name: round(self.window(name)["layout"]["tile_size"][0]) for name in APPS}

    def casts(self):
        return [c for c in read("casts") if c.get("kind") == "PipeWire"]

    def group_intact(self, how):
        widths = self.widths()
        pins = json.loads(self.ipc("spaces_view"))["pins"]
        check(f"{how}: the Group keeps its windows, widths and pin", widths == self.group_widths
              and [p["window_ids"] for p in pins] == [[self.ids[n] for n in ("call", "notes", "chat")]],
              f"widths {widths} (before {self.group_widths}), pins {[p['window_ids'] for p in pins]}")

    def set_up(self):
        if self.casts():
            raise Failed(f"Niri casts already: {self.casts()}")
        # The camera portal stores its answer for every unsandboxed app: the run's is removed after it, so none may be
        # there before.
        if camera_permission() is not None:
            raise Failed(f"The camera portal has an answer stored already: {camera_permission()}; remove it first "
                         "(busctl --user call … PermissionStore Delete ss devices camera)")
        self.permission_asked = False
        session_type = "tty" if self.neutralise == "session-type" else os.environ.get("XDG_SESSION_TYPE")
        check("set-up: the apps get the Niri session's environment", os.environ.get("XDG_SESSION_TYPE") == "wayland"
              and os.environ.get("XDG_CURRENT_DESKTOP"), f"XDG_SESSION_TYPE={os.environ.get('XDG_SESSION_TYPE')}, "
              f"XDG_CURRENT_DESKTOP={os.environ.get('XDG_CURRENT_DESKTOP')} (tests/run_call_smoke.sh exports the "
              "user manager's)")
        teams = installed_entry(TEAMS)
        if not teams:
            raise Failed(f"No installed {TEAMS}.desktop: services.flow.trialApps is off")
        teams_exec = re.search(r"^Exec=(.*)$", teams.read_text(), re.M).group(1)
        # The trial's Chromium reads the camera through PipeWire (ADR-0023: its wrapper's flags, on every launch, the
        # browser's own entry's too); --pipewire-camera adds it to an older one.
        wrapper = Path(shlex.split(teams_exec)[0])
        flagged = PIPEWIRE_CAMERA in wrapper.read_text(errors="replace") if wrapper.stat().st_size < 1 << 20 else False
        browser = installed_entry("chromium-browser")
        browser_exec = re.search(r"^Exec=(\S+)", browser.read_text(), re.M).group(1) if browser else None
        browser_binary = shutil.which(browser_exec) if browser_exec else None  # the entry names "chromium" on PATH
        if flagged:
            check("set-up: the installed Chromium reads the camera through PipeWire on every launch: its wrapper has "
                  "the flag, and the browser's own entry runs the same wrapper",
                  bool(browser_binary) and os.path.realpath(browser_binary) == os.path.realpath(wrapper),
                  f"{wrapper}; chromium-browser.desktop runs {browser_exec} ({browser_binary})")
            self.pipewire_camera = True
        elif self.pipewire_camera:
            self.chromium_flags = [f"--enable-features={PIPEWIRE_CAMERA}"]
        self.devices.pipewire_camera = self.pipewire_camera
        self.devices.start()
        rng = random.Random(uuid.uuid4().int)
        self.colours = {name: tuple(rng.randrange(40, 200) for _ in range(3)) for name in ("notes", "chat")}
        self.pages = Pages(self.out, self.colours)
        entries = self.tmp / "applications"
        entries.mkdir()
        launch_env = dict(os.environ, XDG_SESSION_TYPE=session_type)
        self.start_shell()
        # Before the apps start: Chromium opens the microphone for its prompt's level meter, before the answer.
        self.expect_in_use("in-use, before the apps: nothing in use, no capsule", [])
        # An empty workspace of the run's own: the last, which Niri always keeps empty.
        self.workspace = next(w for w in read("workspaces") if w["is_focused"])
        last = max((w for w in read("workspaces") if w["output"] == self.workspace["output"]), key=lambda w: w["idx"])
        niri("action", "focus-workspace", str(last["idx"]))
        here = wait_for(lambda: next((w for w in read("workspaces") if w["is_focused"] and w["id"] == last["id"]), None),
                        "the empty workspace")
        if any(w["workspace_id"] == here["id"] for w in read("windows")):
            raise Failed("The last workspace has windows")
        for name in ("call", "notes", "chat"):
            entry = entries / f"{APPS[name]}.desktop"
            entry.write_text("[Desktop Entry]\nType=Application\n"
                             f"Name=Call test {name}\nExec={call_exec(teams_exec, self.pages.url(name), self.profile, self.chromium_flags)}\n"
                             f"StartupWMClass={APPS[name]}\n")
            with open(self.out / "chromium.log", "a") as log:
                subprocess.run(["systemd-run", "--user", "--scope", "--collect", "--quiet", "--", gio(), "launch",
                                str(entry)], env=launch_env, check=True, timeout=30, stdin=subprocess.DEVNULL,
                               stdout=log, stderr=log)
            window = wait_for(lambda: next((w for w in read("windows") if w.get("app_id") == APPS[name]), None),
                              f"a window of {APPS[name]}", timeout=30)
            self.ids[name] = window["id"]
            self.devices.note(f"window {window['id']}")
            # With Chromium's PipeWire camera, the camera portal's dialog may open, and take the focus, first.
            wait_for(lambda: next(w for w in read("workspaces") if w["is_focused"])["active_window_id"] == window["id"]
                     or (name == "call" and self.floating(lambda w: w["app_id"] == "xdg-desktop-portal-gtk")),
                     f"{name} to take focus")
        check("group: the three web apps open from their entries, each with its own app ID",
              [a for _, a in self.columns()] == [APPS["call"], APPS["notes"], APPS["chat"]],
              f"columns {self.columns()}; {teams.name}'s Chromium and flags: {call_exec(teams_exec, 'URL', 'PROFILE')}")
        niri("action", "focus-window", "--id", str(self.ids["call"]))
        self.spaces("stack")
        self.spaces("stack")
        group = next(s["group_id"] for s in self.spaces("create-group")["spaces"] if s.get("group_id"))
        self.spaces("pin-group", group)
        niri("action", "focus-window", "--id", str(self.ids["call"]))
        self.spaces("group-layout", group)
        wait_for(lambda: len({c[0][0] for c in self.columns()}) == 3, "the Group side by side")
        self.spaces("member-wider", self.ids["call"])
        wait_for(lambda: self.widths() == WIDTHS, lambda: f"the trial's widths {WIDTHS}, have {self.widths()}")
        self.group_widths = self.widths()
        pins = json.loads(self.ipc("spaces_view"))["pins"]
        check("group: a pinned side-by-side Group, the call one step wider (553, 300 and 426 px, as the trial's)",
              [p["window_ids"] for p in pins] == [[self.ids[n] for n in ("call", "notes", "chat")]],
              f"widths {self.group_widths}, pins {[p['window_ids'] for p in pins]}")
        self.dump("before-call")

    def dump(self, name):
        if self.observer:
            self.observer.dump(name)

    # --- the in-use sign (ADR-0023) --------------------------------------------------------------------------------
    def in_use(self):
        return json.loads(self.ipc("in_use") or "null") or {}

    def expect_in_use(self, name, kinds, within=IN_USE_WITHIN, capsule=None):
        """Wait up to ``within`` s for the shell to show ``kinds``; check it, and a capsule on the screen exactly when
        something is in use (or as ``capsule`` says). The shell's in_use."""
        start = time.monotonic()
        try:
            found = wait_for(lambda: (lambda u: u.get("kinds") == kinds and u)(self.in_use()), name, timeout=within,
                             step=0.1)
        except Failed:
            found = self.in_use()
        took = time.monotonic() - start
        capsule = bool(kinds) if capsule is None else capsule
        output = self.workspace["output"] if self.workspace else None
        capsules = found.get("capsules") or []
        shown = [c for c in capsules if c["screen"] == output] if output else capsules
        check(name, found.get("kinds") == kinds and bool(shown) == capsule
              and all((c["top"], c["height"]) == (CAPSULE_TOP, CAPSULE_HEIGHT) for c in shown),
              f"{took:.1f} s; kinds {found.get('kinds')}, text {found.get('text')}, capsules {capsules}")
        return found

    def capsule_centre(self):
        width, _ = self.screen_size()
        return width // 2, CAPSULE_TOP + CAPSULE_HEIGHT // 2

    def under(self, x):
        """The Group member whose column covers ``x``."""
        for name in self.ids:
            left, _ = self.origin(name)
            if left <= x < left + WIDTHS[name]:
                return name
        raise Failed(f"No Group member at x={x}")

    def check_in_use_in_call(self):
        found = self.expect_in_use("in-use, in the call: the camera and the microphone, in a capsule at the top",
                                   ["camera", "microphone"])
        own = {kind: [e for e in found["state"][kind] if self.ids["call"] in e["windows"]] for kind in ("camera", "microphone")}
        check("in-use: each is Chromium's, named by its windows: the call's among them", all(own.values()),
              json.dumps({k: [(e["app"], e["binary"], e["windows"]) for e in found["state"][k]] for k in own}))
        self.shot("in-use-capsule")
        # A click on the capsule is the app's below it: the capsule takes no clicks.
        x, y = self.capsule_centre()
        below = self.under(x)
        other = "call" if below != "call" else "chat"
        niri("action", "focus-window", "--id", str(self.ids[other]))
        wait_for(lambda: (json.loads(niri("-j", "focused-window") or "null") or {}).get("id") == self.ids[other],
                 f"{other} to take focus")
        self.pointer.click((x, y))
        time.sleep(0.5)
        focused = (json.loads(niri("-j", "focused-window") or "null") or {}).get("id")
        island = json.loads(self.ipc("island_state") or "{}")
        check("in-use: a click on the capsule is the app's below it (it focuses that window), and opens nothing",
              focused == self.ids[below] and not island.get("open"),
              f"clicked {x},{y}: focused {focused}, {below} is {self.ids[below]}; island {island.get('open')}")
        niri("action", "focus-window", "--id", str(self.ids["call"]))
        # The Island, opened on this screen, says it instead; Desk and Overview say it in their top row.
        self.ipc("island")
        found = wait_for(lambda: (lambda u: u.get("island_glyphs") and u)(self.in_use()), "the Island's glyphs",
                         timeout=5)
        check("in-use: the Island open on the screen shows the glyphs and hides the capsule",
              found["island_glyphs"] and not found["capsules"], json.dumps({k: found[k] for k in ("capsules", "island_glyphs")}))
        self.shot("in-use-island")
        self.ipc("island")
        self.expect_in_use("in-use: the capsule comes back when the Island closes", ["camera", "microphone"], within=5)
        for surface, opener, closer in (("desk", "desk_open", "leave"), ("overview", "overview_open", "overview_close")):
            self.ipc(opener)
            try:
                found = wait_for(lambda: (lambda u: u.get(f"{surface}_glyphs") and u)(self.in_use()),
                                 f"{surface}'s glyphs", timeout=5)
            except Failed:
                found = self.in_use()
            check(f"in-use: {surface.capitalize()} shows the glyphs in its top row, and no capsule",
                  bool(found.get(f"{surface}_glyphs")) and found.get("capsules") == [],
                  json.dumps({k: found.get(k) for k in ("capsules", f"{surface}_glyphs")}))
            self.shot(f"in-use-{surface}")
            self.ipc(closer)
            time.sleep(1)

    def check_in_use_elsewhere(self):
        """The clock pill, a notched screen's band and a banner, with the camera and the microphone in use."""
        output = self.workspace["output"]
        kinds = ["camera", "microphone"]
        try:
            # The clock pill carries the glyphs where it shows; where it doesn't (the switcher open), the capsule does.
            self.ipc("clock_pill", "main")
            found = wait_for(lambda: (lambda u: u.get("pill_glyphs") and u)(self.in_use()), "the pill's glyphs", timeout=5)
            check("in-use: the clock pill on shows the glyphs, and no capsule",
                  found["pill_glyphs"] == [output] and found["capsules"] == [],
                  json.dumps({k: found[k] for k in ("pill_glyphs", "capsules")}))
            self.shot("in-use-pill")
            self.ipc("switcher")
            try:
                self.expect_in_use("in-use: the switcher open hides the pill, and the capsule shows instead", kinds, within=5)
            finally:
                self.ipc("switcher")
            self.ipc("clock_pill", "off")
            self.expect_in_use("in-use: the clock pill off, the capsule again", kinds, within=5)
            # A notched MacBook's band (simulated) carries them instead of the capsule.
            self.ipc("notch_panel", "air-13")
            found = wait_for(lambda: (lambda u: u.get("band_glyphs") and u)(self.in_use()), "the band's glyphs", timeout=5)
            check("in-use: a notched screen's band shows the glyphs, and no capsule",
                  found["band_glyphs"] == [output] and found["capsules"] == [],
                  json.dumps({k: found[k] for k in ("band_glyphs", "capsules")}))
            self.shot("in-use-band")
        finally:
            self.ipc("clock_pill", "off")
            self.ipc("notch_panel", "")
        self.expect_in_use("in-use: the band gone, the capsule again", kinds, within=5)
        # A banner hangs below the capsule.
        subprocess.run(["busctl", "--user", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                        "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", "Call test", "0", "", "In a call",
                        "A banner during the call", "0", "0", "4000"], check=True, timeout=10, stdout=subprocess.DEVNULL)
        found = wait_for(lambda: (lambda u: u.get("banner_top") is not None and u)(self.in_use()), "the banner", timeout=5)
        below = CAPSULE_TOP + CAPSULE_HEIGHT + 6
        check(f"in-use: a banner hangs below the capsule ({below} px from the top)",
              found["banner_top"] == below and found["capsules"], json.dumps({k: found[k] for k in ("banner_top", "capsules")}))
        self.shot("in-use-banner")
        wait_for(lambda: self.in_use().get("banner_top") is None, "the banner to go", timeout=15)
        self.check_in_use_second_display(output, kinds)

    def check_in_use_second_display(self, output, kinds):
        """With a second display, each has the capsule, and Desk on the call's display hides it there only."""
        def plug(on):
            subprocess.run(["sudo", "-n", "tee", SECOND_DISPLAY_STATUS], input=("on" if on else "off") + "\n", text=True,
                           check=True, timeout=10, stdout=subprocess.DEVNULL)
            subprocess.run(["sudo", "-n", "udevadm", "trigger", "--action=change", "/sys/class/drm/card1"], check=True,
                           timeout=10)
            wait_for(lambda: bool((json.loads(niri("-j", "outputs")).get(SECOND_DISPLAY) or {}).get("logical")) == on,
                     f"{SECOND_DISPLAY} to turn {'on' if on else 'off'}", timeout=15)

        def screens():
            return sorted(c["screen"] for c in self.in_use().get("capsules") or [])

        try:
            plug(True)
            niri("action", "focus-window", "--id", str(self.ids["call"]))
            both = sorted([output, SECOND_DISPLAY])
            try:
                wait_for(lambda: screens() == both, "a capsule on each display", timeout=5)
            except Failed:
                pass
            check(f"in-use: with {SECOND_DISPLAY} plugged in, each display has the capsule", screens() == both,
                  json.dumps(self.in_use().get("capsules")))
            self.ipc("desk_open")
            try:
                wait_for(lambda: self.in_use().get("desk_glyphs"), "Desk's glyphs", timeout=5)
                time.sleep(0.3)
            except Failed:
                pass
            shown = screens()
            check(f"in-use: Desk open on {output} hides the capsule there only, not on {SECOND_DISPLAY}",
                  bool(self.in_use().get("desk_glyphs")) and shown == [SECOND_DISPLAY],
                  json.dumps({"capsules": shown, "desk_glyphs": self.in_use().get("desk_glyphs")}))
            self.ipc("leave")
            time.sleep(1)
        finally:
            plug(False)
        self.expect_in_use(f"in-use: {SECOND_DISPLAY} unplugged, the capsule on {output} alone", kinds, within=5)

    def check_cost(self):
        """The in-use sign's cost with the camera, the microphone and a screen share running (the camera and the
        microphone are the call's: Chromium's streams): the controller's and pw-dump's CPU over COST_SECONDS, the arrays
        and bytes the controller reads a second, its RSS, then the time from a microphone stream starting or stopping
        (a ``pw-cat`` recording the call's microphone, COST_CYCLES times) to the controller's push."""
        self.open_picker("screen")
        self.pointer.click(self.floating_at(self.portal_dialog(), DIALOG_SHARE))
        wait_for(lambda: self.casts(), "Niri to cast", timeout=10)
        check("cost: the share runs", self.finish_picker()["kind"] == "shared")
        node = wait_for(lambda: (lambda c: len(c) == 1 and c[0]["is_active"] and c[0])(self.casts()),
                        "the share's cast")["pw_node_id"]
        time.sleep(3)
        pid = self.controller_stats()["pid"]
        measured = call_cost.window(pid, COST_SECONDS, self.controller_stats)
        measured["reader"] = self.reader
        lag, start_total, stop_total = [], [], []
        counted = self.controller_stats()
        graph = pushes = recorder = None
        try:
            graph = call_cost.GraphWatch()
            pushes = call_cost.PushWatch(Path(self.env["XDG_RUNTIME_DIR"]) / (
                f"flow-controller-{hashlib.md5(self.env['XDG_STATE_HOME'].encode()).hexdigest()[:12]}.sock"))
            time.sleep(1)
            for cycle in range(COST_CYCLES):
                for starting in (True, False):
                    began = time.monotonic()
                    if starting:
                        recorder = subprocess.Popen(["pw-cat", "--record", "--target", SOURCE, "--raw", "-"],
                                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL)
                    else:
                        recorder.terminate()
                    seen = wait_for(lambda: graph.first(recorder.pid, starting, began), "the stream in the graph",
                                    timeout=10, step=0.005)
                    if self.reader == "on":
                        pushed = wait_for(lambda: pushes.first(recorder.pid, starting, began), "the push",
                                          timeout=10, step=0.005)
                        # Signed: negative when the controller's push came before the smoke's own reader had parsed it.
                        lag.append(round((pushed - seen) * 1000, 1))
                        (start_total if starting else stop_total).append(round((pushed - began) * 1000, 1))
                    if not starting:
                        recorder.wait()
                        recorder = None
                    time.sleep(0.5)
        finally:
            if recorder is not None:  # a failed wait leaves the recording, which holds the microphone
                recorder.kill()
                recorder.wait()
            pushes and pushes.close()
            graph and graph.stop()
        after = self.controller_stats()
        for key in ("pipewire_arrays", "pipewire_bytes", "in_use_pushes"):
            measured[f"cycles_{key}"] = after[key] - counted[key]
        measured["cycles_pipewire_ms"] = round(after["pipewire_ms"] - counted["pipewire_ms"], 1)
        measured["whole_run_pipewire"] = {k: after[k] for k in ("pipewire_arrays", "pipewire_bytes", "pipewire_ms")}
        measured["push_lag_ms"] = {"min": min(lag, default=None), "median": call_cost.median(lag),
                                   "max": max(lag, default=None), "samples": lag}
        measured["push_lag_ms_max"] = measured["push_lag_ms"]["max"]
        measured["push_lag_ms_median"] = measured["push_lag_ms"]["median"]
        measured["start_to_push_ms_median"] = call_cost.median(start_total)
        measured["stop_to_push_ms_median"] = call_cost.median(stop_total)
        print(json.dumps({"cost": measured}), flush=True)
        self.pages.commands.put("stop")
        self.pages.wait(["share-stopped"])
        self.stopped("cost, stopped by the page", node)
        if self.reader == "off":
            check("cost: the stand-in pw-dump was the one the controller ran: nothing was read",
                  measured["cycles_pipewire_arrays"] == 0 and measured["whole_run_pipewire"]["pipewire_arrays"] == 0,
                  json.dumps(measured))
        elif self.reader == "chatty":
            check("cost: the stand-in pw-dump was the one the controller ran: it read a stream of arrays",
                  measured["arrays_per_second"] > 100, json.dumps(measured))
        if self.reader != "off":
            if self.reader == "on":  # the reader saw the starts and stops, so a quiet window means a quiet call
                check("cost: the controller read the graph's changes and pushed each start and stop",
                      measured["cycles_pipewire_arrays"] >= 2 * COST_CYCLES and measured["cycles_in_use_pushes"]
                      >= 2 * COST_CYCLES, json.dumps(measured))
            figures = [key for key in COST_LIMITS if self.reader == "on" or not key.startswith("push_")
                       and key != "pw_dump_cpu_percent"]  # a chatty stand-in is not named pw-dump
            check("cost: every limit has a figure, and pw-dump was found to count its CPU",
                  all(isinstance(measured.get(key), (int, float)) for key in figures)
                  and (self.reader != "on" or bool(measured["pw_dump_pids"])), json.dumps(measured))
            for key, limit in COST_LIMITS.items():
                if key in measured and measured[key] is not None:
                    check(f"cost: {key} < {limit}", measured[key] < limit, f"{measured[key]} (limit {limit})")
        return measured

    def check_camera_off(self):
        self.pages.commands.put("camera-off")
        off = self.pages.wait(["camera-off"])
        check("camera-off: the page stops its camera track", off["readyState"] == "ended", json.dumps(off))
        self.expect_in_use("in-use, camera off: the microphone alone", ["microphone"])
        # Shared again: Chromium's stream of the screen is a video stream too, and not the camera.
        self.open_picker("screen")
        self.pointer.click(self.floating_at(self.portal_dialog(), DIALOG_SHARE))
        wait_for(lambda: self.casts(), "Niri to cast", timeout=10)
        check("camera-off: shared again", self.finish_picker()["kind"] == "shared")
        cast = wait_for(lambda: (lambda c: len(c) == 1 and c[0]["is_active"] and c[0])(self.casts()), "the share's cast")
        self.expect_in_use("in-use, camera off and sharing: the screen, not the camera", ["microphone", "screen"])
        self.pages.commands.put("stop")
        self.pages.wait(["share-stopped"])
        self.stopped("camera-off, stopped by the page", cast["pw_node_id"])
        self.expect_in_use("in-use, camera off, the share stopped: the microphone alone", ["microphone"])

    def cpu_seconds(self):
        """User and system CPU seconds of the smoke's controller and its pw-dump, so far."""
        pid = self.controller_stats()["pid"]
        children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
        found = {}
        for process, label in [(pid, "controller")] + [(int(c), None) for c in children]:
            try:
                comm = Path(f"/proc/{process}/comm").read_text().strip()
                fields = Path(f"/proc/{process}/stat").read_text().rsplit(")", 1)[1].split()
            except OSError:
                continue
            if label or comm == "pw-dump":
                found[label or comm] = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
        return found

    # --- the checks ------------------------------------------------------------------------------------------------
    def check_prompt(self):
        time.sleep(3)
        portal = self.floating(lambda w: w["app_id"] == "xdg-desktop-portal-gtk")
        if portal:
            # With Chromium's PipeWire camera the camera portal asks first, in a dialog of its own.
            self.permission_asked = True
            self.shot("camera-portal")
            self.pointer.click(self.floating_at(portal[0], PORTAL_GRANT))
            wait_for(lambda: not self.floating(lambda w: w["app_id"] == "xdg-desktop-portal-gtk"),
                     "the camera portal's dialog to close")
            print(json.dumps({"camera_portal": "asked, granted", "stored": camera_permission()}), flush=True)
            time.sleep(3)
        shot = self.shot("permission-prompt")
        check("prompt: Chromium asks in the call's window, which opens no window of its own",
              len([w for w in read("windows") if w["workspace_id"] == self.window("call")["workspace_id"]]) == 3,
              str([(w["app_id"], w["title"]) for w in read("windows")]))
        check("prompt: the page has no camera or microphone before the answer",
              "media" not in self.pages.latest and "media-refused" not in self.pages.latest, str(shot))
        self.pointer.click(self.at("call", ALLOW_THIS_TIME))
        media = self.pages.wait(["media", "media-refused"])
        # Through PipeWire, Chromium adds the node's API to the name: "Floe-test-camera (V4L2)".
        check("prompt: Allow this time gives the page the camera and the microphone", media["kind"] == "media"
              and media["camera"] in (CAMERA_LABEL, f"{CAMERA_LABEL} (V4L2)"), json.dumps(media)[:400])
        self.pages.wait(["connected", "call-failed"])

    def check_camera(self):
        first = self.pages.stats()
        time.sleep(2)
        later = self.pages.stats(first["at"])
        camera = later["inbound"].get("camera") or {}
        frames = later["frames"]["camera"] - first["frames"]["camera"]
        holders = self.devices.holders()
        # Chromium reads the camera itself (V4L2), or, with WebRtcPipeWireCamera, through PipeWire, which then holds
        # the device and feeds a stream of Chromium's.
        through_pipewire = bool(chromium_cameras(pipewire()))
        browser = self.window("call").get("pid")
        try:  # Chromium sets its process title, so its arguments may be one string with spaces rather than NULs
            argv = Path(f"/proc/{browser}/cmdline").read_bytes().decode(errors="replace").replace("\0", " ")
        except OSError:
            argv = ""
        features = re.findall(r"--enable-features=(\S+)", argv)
        held = all(("pipewire" if through_pipewire else "chromium") in h for h in holders) \
            and through_pipewire == self.pipewire_camera
        self.dump("in-call")
        check("camera: Chromium holds the camera's device, or PipeWire does for a stream of Chromium's, and frames "
              "arrive at 640×480 showing the test pattern's bars in order", bool(holders) and held and frames >= 40
              and (camera.get("frameWidth"), camera.get("frameHeight")) == (640, 480) and bars_match(later["cameraBars"]),
              f"{self.devices.video} held by {holders}{' (through PipeWire)' if through_pipewire else ''}, Chromium's "
              f"--enable-features {features}; "
              f"{frames} frames in 2 s, {camera.get('frameWidth')}×"
              f"{camera.get('frameHeight')}, bars {later['cameraBars']}")
        self.shot("in-call")

    def level(self, seconds=2):
        """The received audio's RMS level over ``seconds``, from the inbound stream's total audio energy (the sum of
        level² × duration): steadier than its momentary audioLevel, which swings tenfold within a second."""
        first = self.pages.stats()
        time.sleep(seconds)
        last = self.pages.stats(first["at"])
        audio = [s["inbound"].get("microphone") or {} for s in (first, last)]
        energy = [a.get("totalAudioEnergy") or 0 for a in audio]
        duration = [a.get("totalSamplesDuration") or 0 for a in audio]
        return energy_rms(energy[0], energy[1], duration[1] - duration[0])

    def check_microphone_and_sound(self):
        capture = chromium_capture()
        on = self.level()
        record = lambda: self.devices.record(f"{SINK}.monitor", 1)  # noqa: E731
        heard = self.observer.dump_during("recording-monitor", record) if self.observer else record()
        tone, other = tone_amplitude(heard, TONE_HZ), tone_amplitude(heard, 1000)
        self.devices.mute(True)
        try:
            time.sleep(1.5)
            off = self.level()
            quiet = tone_amplitude(self.devices.record(f"{SINK}.monitor", 1), TONE_HZ)
        finally:
            self.devices.mute(False)
        time.sleep(1.5)
        again = self.level()
        # Muted, WebRTC's audio processing still sends a little (comfort noise, its gain raised in the silence).
        check("microphone: Chromium's capture stream is in PipeWire, and the received audio has a level, next to nothing "
              "with the source muted, and a level again", len(capture) == 1 and on >= 0.02 and off < min(0.02, on / 5)
              and again >= 0.02, f"Chromium's capture stream {[o['id'] for o in capture]}; RMS level {on:.3f}, muted "
              f"{off:.4f}, unmuted {again:.3f}")
        check("sound: the call's audio plays out on the speakers, at 440 Hz and not at 1 kHz, and stops when muted",
              tone >= 300 and other < tone / 10 and quiet < tone / 10,
              f"{tone:.0f} at {TONE_HZ} Hz, {other:.0f} at 1 kHz; muted {quiet:.0f} at {TONE_HZ} Hz")

    def bar(self):
        found = self.floating(lambda w: "is sharing" in (w.get("title") or ""))
        return found[0] if len(found) == 1 else None

    def portal_dialog(self):
        return wait_for(lambda: next(iter(self.floating(lambda w: w["app_id"] == "xdg-desktop-portal-gnome")), None),
                        "the portal's Share Screen dialog (xdg-desktop-portal-gnome)", timeout=15)

    def open_picker(self, tab):
        self.pages.drain()
        self.pointer.click(self.at("call", SHARE_BUTTON))
        time.sleep(2)
        self.pointer.click(self.at("call", PICKER_TABS[tab]))

    def finish_picker(self):
        """Chromium's picker, with the portal's choice as its one item: the item, then Share."""
        time.sleep(1.5)
        self.pointer.click(self.at("call", PICKER_ITEM))
        time.sleep(0.5)
        self.pointer.click(self.at("call", PICKER_SHARE))
        return self.pages.wait(["shared", "share-refused"])

    def stopped(self, how, node):
        wait_for(lambda: not self.casts(), f"{how}: the cast to end", timeout=10)
        wait_for(lambda: not self.bar(), f"{how}: Chromium's sharing bar to close", timeout=10)
        wait_for(lambda: not any(o["id"] == node for o in streams(pipewire(), "Stream/Output/Video")),
                 f"{how}: Niri's PipeWire stream {node} to go", timeout=10)

    def check_screen(self):
        handed = self.handed_back()
        self.open_picker("screen")
        dialog = self.portal_dialog()
        self.shot("portal-share-screen")
        self.pointer.click(self.floating_at(dialog, DIALOG_SHARE))
        cast = wait_for(lambda: self.casts(), "Niri to cast", timeout=10)
        check("screen: the portal's dialog shared the output", len(cast) == 1 and cast[0]["target"].get("Output"),
              json.dumps(cast))
        shared = self.finish_picker()
        check("screen: the page gets the screen at its size", shared["kind"] == "shared"
              and shared["settings"].get("displaySurface") == "monitor"
              and (shared["settings"].get("width"), shared["settings"].get("height")) == self.screen_size(),
              json.dumps(shared)[:400])
        wait_for(lambda: (self.pages.latest["stats"]["inbound"].get("screen") or {}).get("framesDecoded", 0) > 10,
                 "screen frames to arrive", timeout=15)
        node = wait_for(lambda: (lambda c: len(c) == 1 and c[0]["is_active"] and c[0])(self.casts()),
                        "the share's cast")["pw_node_id"]
        self.dump("sharing")
        check("screen: Niri's PipeWire stream reaches Chromium", any(o["id"] == node for o in streams(
            pipewire(), "Stream/Output/Video")) and streams(pipewire(), "Stream/Input/Video"), f"node {node}")
        bar = wait_for(self.bar, "Chromium's sharing bar")
        check("screen: Chromium's sharing bar is a floating window, outside the Group, of no app ID",
              bar.get("app_id") in ("", None), json.dumps({k: bar.get(k) for k in ("app_id", "title", "is_floating")}))
        self.group_intact("screen")
        found = self.expect_in_use("in-use, sharing the screen: the screen too", ["camera", "microphone", "screen"])
        check("in-use: the screen's text says the whole screen", "Screen shared: the whole screen" in found["text"],
              json.dumps(found["text"]))
        self.keeps_focus("screen", bar, handed)
        from niri_portals_smoke import Image
        report = self.frame("screen")
        screen = Image(self.shot("sharing-screen").read_bytes())
        frame = Image((self.out / "frame-screen.png").read_bytes())
        same = matching_blocks(block_means(frame, 16, 10), block_means(screen, 16, 10))
        panes = [n for n in ("notes", "chat")
                 if all(abs(a - b) <= 24 for a, b in zip(frame.pixel(*self.pane_point(n)), self.colours[n]))]
        check("screen: a received frame shows the screen: 120 of its 160 blocks as grim shows them, both web apps' "
              "colours where they are", report.get("width") == frame.width and same >= 120 and len(panes) == 2,
              f"{frame.width}×{frame.height}, {same}/160 blocks, panes {panes}")
        # What Floe itself shows during the call and the share (IMPLEMENTATION_STATUS, *Camera, microphone and screen in
        # use*): the Island and Quick settings, opened as Super+B and the Island's button open them. Shots only.
        self.ipc("island")
        time.sleep(1)
        self.shot("island-while-sharing")
        self.ipc("island")
        self.ipc("quick_open")
        time.sleep(1)
        self.shot("quick-settings-while-sharing")
        self.ipc("quick")
        time.sleep(0.5)
        self.pages.commands.put("stop")
        self.pages.wait(["share-stopped"])
        self.stopped("screen, stopped by the page", node)
        self.expect_in_use("in-use, the page stopped the share: no screen", ["camera", "microphone"])
        self.group_intact("screen, after")
        check("screen: stopping the share ends the cast, Chromium's bar and Niri's stream", True)

    def handed_back(self):
        """How many times the smoke's own controller has handed the focus back (``{"get": "stats"}``)."""
        return self.controller_stats().get("focus_handed_back")

    def controller_stats(self):
        """The smoke's own controller's ``{"get": "stats"}`` reply."""
        name = hashlib.md5(self.env["XDG_STATE_HOME"].encode()).hexdigest()[:12]
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(10)
            connection.connect(str(Path(self.env["XDG_RUNTIME_DIR"]) / f"flow-controller-{name}.sock"))
            connection.sendall(b'{"get": "stats"}\n')
            for line in connection.makefile("rb"):
                message = json.loads(line)
                if isinstance(message, dict) and "reply" in message:
                    return message["reply"]
        raise Failed("The smoke's controller did not answer for its stats")

    def keeps_focus(self, how, bar, handed):
        """Niri focuses Chromium's sharing bar as it opens, as it does every new window; Floe's controller hands the
        focus back to the call (flow_controller.focus_back_to). Then a word typed goes to the call, not to the bar.
        ``handed``: the controller's count of hand-backs before the share."""
        call = self.window("call")
        focused = lambda: json.loads(niri("-j", "focused-window") or "null") or {}
        try:
            wait_for(lambda: focused().get("id") == call["id"], "the call to have the focus", timeout=3)
        except Failed:
            pass  # the check below says which window has it
        now = focused()
        self.pages.drain()
        word = "".join(random.choice(FOCUS_LETTERS) for _ in range(FOCUS_LENGTH))
        run("wtype", "-k", "Shift_L", word)
        typed, end = "", time.monotonic() + 5
        while not typed.endswith(word) and time.monotonic() < end:
            try:
                typed = self.pages.wait(["typed"], timeout=max(0.1, end - time.monotonic()))["text"]
            except Failed:
                break
        self.shot(f"typed-while-sharing-{how}")
        # Shown, not checked: a Chromium that opened the bar unfocused would pass with no hand-back.
        check(f"{how}: the call keeps the keyboard focus while Chromium's sharing bar shows, and a word typed reaches "
              "the call", now.get("id") == call["id"] and typed.endswith(word), json.dumps({
                  "focused": {k: now.get(k) for k in ("id", "app_id", "title", "is_floating", "pid")},
                  "call": {k: call.get(k) for k in ("id", "pid")}, "bar": {k: bar.get(k) for k in ("id", "pid")},
                  "handed_back": self.handed_back() - handed,
                  "word": word, "typed": typed}))

    def frame(self, name):
        """The page's received screen video, saved as frame-NAME.png; its report."""
        self.pages.commands.put(f"frame:{name}")
        report = self.pages.wait(["frame"])
        if "error" in report:
            raise Failed(f"The page saved no frame: {report['error']}")
        return report

    def screen_size(self):
        output = read("outputs")[self.workspace["output"]]
        return output["logical"]["width"], output["logical"]["height"]

    def pane_point(self, name):
        x, _ = self.origin(name)
        return x + WIDTHS[name] // 2, 600  # below Chromium's sharing bar, which sits across the middle

    def check_window(self):
        handed = self.handed_back()
        target = None
        for row in range(4):
            self.open_picker("window")
            dialog = self.portal_dialog()
            if row == 0:
                self.shot("portal-window-list")
            self.pointer.click(self.floating_at(dialog, (DIALOG_FIRST_ROW[0], DIALOG_FIRST_ROW[1] + row * DIALOG_ROW_STEP)))
            time.sleep(0.5)
            self.pointer.click(self.floating_at(dialog, DIALOG_SHARE))
            cast = wait_for(lambda: self.casts(), "Niri to cast", timeout=10)
            target = (cast[0]["target"].get("Window") or {}).get("id")
            if target in (self.ids["notes"], self.ids["chat"]):
                break
            # A row of another window (the call's own, Niri's dynamic target): Cancel in Chromium's picker, next row.
            self.pointer.click(self.at("call", PICKER_CANCEL))
            wait_for(lambda: not self.casts(), "the cancelled cast to end", timeout=10)
            target = None
        check("window: one of the portal's rows shares another web app's window", target is not None)
        name = next(n for n in ("notes", "chat") if self.ids[n] == target)
        shared = self.finish_picker()
        check("window: the page gets a window", shared["kind"] == "shared"
              and shared["settings"].get("displaySurface") == "window", json.dumps(shared)[:400])
        from niri_portals_smoke import Image
        width = self.window(name)["layout"]["window_size"][0]
        # The received video shows the screen share's last frame until the window's first one arrives.
        try:
            wait_for(lambda: window_frame_fits(self.pages.stats()["received"]["width"], width),
                     "a frame of the window's size", timeout=15)
        except Failed:
            pass  # the check below says what arrived
        self.frame("window")
        self.shot("sharing-window")
        frame = Image((self.out / "frame-window.png").read_bytes())
        middle = frame.pixel(frame.width // 2, frame.height // 2)
        check(f"window: the frame is the {name} app's window: about its {width} px and its colour",
              window_frame_fits(frame.width, width) and all(abs(a - b) <= 24 for a, b in zip(middle, self.colours[name])),
              f"{frame.width}×{frame.height}, middle {middle}, the window's colour {self.colours[name]}")
        self.group_intact("window")
        found = self.expect_in_use("in-use, sharing a window: the screen too", ["camera", "microphone", "screen"])
        check("in-use: the screen's text says a window", "Screen shared: a window" in found["text"]
              and found["state"]["screen"][0]["shared_window"] == target, json.dumps(found["state"]["screen"]))
        node = wait_for(lambda: (lambda c: len(c) == 1 and c[0]["is_active"] and c[0])(self.casts()),
                        "the share's cast")["pw_node_id"]
        bar = wait_for(self.bar, "Chromium's sharing bar")
        self.keeps_focus("window", bar, handed)
        self.pointer.click(self.floating_at(bar, BAR_STOP))
        ended = self.pages.wait(["share-ended"])
        self.stopped("window, stopped by Chromium's bar", node)
        self.expect_in_use("in-use, Chromium's bar stopped the share: no screen", ["camera", "microphone"])
        check("window: Chromium's own Stop sharing ends the page's track and the cast", ended["readyState"] == "ended")

    def check_stop_cast(self):
        self.open_picker("screen")
        self.pointer.click(self.floating_at(self.portal_dialog(), DIALOG_SHARE))
        wait_for(lambda: self.casts(), "Niri to cast", timeout=10)
        check("stop-cast: shared again", self.finish_picker()["kind"] == "shared")
        # Chromium's Share starts a portal session of its own after the picker's (the thumbnail's): wait for it.
        cast = wait_for(lambda: (lambda c: len(c) == 1 and c[0]["is_active"] and c[0])(self.casts()), "the share's cast")
        niri("action", "stop-cast", "--session-id", str(cast["session_id"]))
        ended = self.pages.wait(["share-ended"])
        self.stopped("stop-cast", cast["pw_node_id"])
        self.expect_in_use("in-use, stop-cast ended the share: no screen", ["camera", "microphone"])
        check("stop-cast: Niri's stop-cast ends the page's track, the cast and Chromium's bar",
              ended["readyState"] == "ended")

    def check_hang_up(self):
        self.pages.commands.put("hangup")
        hung = self.pages.wait(["hung-up"])
        wait_for(lambda: not self.devices.holders(), lambda: f"nothing but the test pattern to hold "
                 f"{self.devices.video}: {self.devices.holders()}", timeout=10)
        wait_for(lambda: not chromium_capture(), "Chromium's capture stream to go", timeout=10)
        self.expect_in_use("in-use, hung up: nothing in use, no capsule", [])
        self.shot("hung-up")
        time.sleep(1)
        self.dump("after-hang-up")
        check("hang-up: every track ends, the camera's device is closed, Chromium's capture stream is gone",
              set(hung["tracks"]) == {"ended"}, json.dumps(hung))

    # --- clean up --------------------------------------------------------------------------------------------------
    def close(self):
        errors = []
        try:
            for ident in self.ids.values():
                niri("action", "close-window", "--id", str(ident))
            wait_for(lambda: not [w for w in read("windows") if w["app_id"] in APPS.values()], "the apps to close",
                     timeout=20)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"windows: {exc}")
        # The run's Chromium, by its profile: ended when its windows close; stopped if it didn't.
        def ours():
            found = []
            for proc in Path("/proc").iterdir():
                try:
                    if proc.name.isdigit() and str(self.profile).encode() in (proc / "cmdline").read_bytes():
                        found.append(int(proc.name))
                except OSError:
                    pass
            return found
        try:
            wait_for(lambda: not ours(), "the run's Chromium to quit", timeout=15)
        except Failed:
            for pid in ours():
                os.kill(pid, signal.SIGTERM)
            errors.append("Chromium did not quit with its windows")
        shutil.rmtree(self.profile, ignore_errors=True)
        try:  # the camera portal's answer, stored for every unsandboxed app
            if camera_permission() is not None:
                subprocess.run([*PERMISSIONS, "Delete", "ss", "devices", "camera"], check=True, timeout=10)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"the camera portal's stored answer: {exc}")
        if self.observer:
            self.observer.close()
        # Each step on its own: the fake devices go even when the shell or Niri fails.
        for label, step in (("pages", self.pages and self.pages.close), ("shell", self.shell and self.stop_shell),
                            ("devices", self.devices.stop),
                            ("workspace", self.workspace and (lambda: niri("action", "focus-workspace",
                                                                           str(self.workspace["idx"]))))):
            try:
                step and step()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{label}: {type(exc).__name__}: {exc}")
        return errors

    def stop_shell(self):
        try:
            os.killpg(self.shell.pid, signal.SIGTERM)
            self.shell.wait(20)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            os.killpg(self.shell.pid, signal.SIGKILL)
            self.shell.wait(5)
        finally:
            self.shell_log.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="the folder for screenshots, frames and logs")
    parser.add_argument("--neutralise", choices=["session-type"])
    parser.add_argument("--pipewire-camera", action="store_true",
                        help="Chromium reads the camera through the camera portal and PipeWire (WebRtcPipeWireCamera)")
    parser.add_argument("--reader", choices=["on", "off", "chatty"], default="on",
                        help="off: a pw-dump that prints nothing stands in for the controller's, so that the cost phase "
                             "measures the call alone; chatty: one that prints 200 changes a second, which the limits "
                             "must refuse (both imply --cost-only)")
    parser.add_argument("--cost-only", action="store_true",
                        help="run the call's set-up, the camera and the cost phase only (no capsule checks)")
    parser.add_argument("--dumps", metavar="DIR", help="save pw-dump at named moments, and Niri's casts as they change")
    parser.add_argument("--shell", default=SHELL, help="the shell to run (a neutralised copy of the installed one)")
    args = parser.parse_args()
    # The runner's trap passes SIGTERM on (an ssh drop gives SIGHUP): either ends the run through its clean-up.
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: sys.exit(143))
    failed = None
    with IsolatedState("flow-call-") as tmp:
        smoke = Smoke(tmp, args.out, args.neutralise, args.pipewire_camera, args.dumps, args.shell, args.reader)
        try:
            smoke.set_up()
            smoke.check_prompt()
            cpu = smoke.cpu_seconds()
            started = time.monotonic()
            smoke.check_camera()
            if args.cost_only or args.reader != "on":
                smoke.check_cost()
            else:
                smoke.check_in_use_in_call()
                smoke.check_microphone_and_sound()
                smoke.check_screen()
                smoke.check_window()
                smoke.check_stop_cast()
                smoke.check_in_use_elsewhere()
                smoke.check_cost()
                smoke.check_camera_off()
            smoke.check_hang_up()
            later = smoke.cpu_seconds()
            print(json.dumps({"measured": "CPU seconds of the smoke's controller and its pw-dump, from Allow to hang-up",
                              "seconds": round(time.monotonic() - started, 1),
                              "cpu": {k: round(later.get(k, 0) - cpu.get(k, 0), 2) for k in later}}), flush=True)
        except Exception as exc:  # noqa: BLE001  a smoke's own error fails it too, with the clean-up done
            failed = str(exc) if isinstance(exc, Failed) else f"{type(exc).__name__}: {exc}"
            try:
                smoke.shot("failed")
            except Exception:  # noqa: BLE001
                pass
        finally:
            errors = smoke.close()
    for error in errors:
        print(json.dumps({"check": "clean-up", "ok": False, "detail": error}), flush=True)
    print(json.dumps({"result": "fail" if failed or errors else "pass", **({"failed": failed} if failed else {})}),
          flush=True)
    return 1 if failed or errors else 0


if __name__ == "__main__":
    sys.exit(main())
