"""session/in_use.py (ADR-0023): what uses the camera, the microphone or the screen.

The PipeWire graphs are ``pw-dump`` output saved in the guest, trimmed by tests/in_use/trim.py:

- pwcam-*: the call smoke with Chromium's PipeWire camera (tests/niri_call_smoke.py --pipewire-camera --dumps),
  before the call, in it, while parec records the speakers' monitor, while sharing the screen, after hanging up;
- v4l2-*: the same call with Chromium reading the camera's device itself (no --pipewire-camera);
- headset-recording: the Bluetooth smoke's emulated headset while pw-record records from it (FLOW_BT_PWDUMP).

casts.jsonl is Niri 26.04's casts during the pwcam run, polled every 0.25 s, with seconds since the run began.
"""
import io
import json
from pathlib import Path
import sys
import tempfile
import textwrap
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "session"))
# After session/: tests/pin_store.py must not stand in for session/pin_store.py.
sys.path.append(str(Path(__file__).resolve().parent))
import flow_controller as fc  # noqa: E402
import in_use  # noqa: E402
from test_flow_controller import ControllerCase  # noqa: E402

DATA = Path(__file__).resolve().parent / "in_use"


def graph(name):
    return in_use.Graph(json.loads((DATA / f"{name}.json").read_text()))


def casts_at(t):
    """Niri's casts at ``t`` seconds into the pwcam call run, from its log."""
    found = []
    for line in (DATA / "casts.jsonl").read_text().splitlines():
        entry = json.loads(line)
        if entry["t"] <= t:
            found = entry["casts"]
    return found


def made(source_class, binary="zoom"):
    """A graph of one source of ``source_class`` and one app's capture stream from it."""
    return in_use.Graph([
        {"id": 1, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": source_class}}},
        {"id": 2, "type": "PipeWire:Interface:Client", "info": {"props": {"application.process.binary": binary,
                                                                          "application.process.id": 4242}}},
        {"id": 3, "type": "PipeWire:Interface:Node", "info": {"props": {"media.class": "Stream/Input/Audio",
                                                                        "client.id": 2}}},
        {"id": 4, "type": "PipeWire:Interface:Link", "info": {"output-node-id": 1, "input-node-id": 3}}])


class Microphone(unittest.TestCase):
    def test_a_filters_source_and_a_pro_audio_interface_are_microphones(self):
        for source in ("Audio/Source/Virtual", "Audio/Duplex", "Audio/Source"):
            self.assertEqual(in_use.streams(made(source), "microphone"), [("zoom", 4242)], source)
        for other in ("Audio/Sink", "Audio/SourceX", "Video/Source"):
            self.assertEqual(in_use.streams(made(other), "microphone"), [], other)

    def test_an_apps_sink_fed_from_the_microphone_is_not_a_stream(self):
        # Only a capture stream counts: an app's own sink or filter node linked from the microphone does not.
        for node_class in ("Audio/Sink", "Stream/Output/Audio", "Audio/Source"):
            objects = made("Audio/Source")
            objects.objects[3]["info"]["props"]["media.class"] = node_class
            self.assertEqual(in_use.streams(objects, "microphone"), [], node_class)

    def test_a_client_without_a_process_id_is_named_by_the_nodes(self):
        objects = made("Audio/Source")
        del objects.objects[2]["info"]["props"]["application.process.id"]
        objects.objects[3]["info"]["props"]["application.process.id"] = "5151"
        self.assertEqual(in_use.streams(objects, "microphone"), [("zoom", 5151)])

    def test_chromium_in_a_call(self):
        self.assertEqual(in_use.streams(graph("pwcam-in-call"), "microphone"), [("chromium", 135454)])

    def test_nothing_before_the_call(self):
        self.assertEqual(in_use.streams(graph("pwcam-before-call"), "microphone"), [])

    def test_chromium_while_it_asks(self):
        # Chromium opens the microphone for its prompt's level meter, before the answer.
        self.assertEqual(in_use.streams(graph("v4l2-before-call"), "microphone"), [("chromium", 128963)])

    def test_the_remapped_test_microphone_is_not_an_app(self):
        # Its own capture stream is pipewire-pulse's, fed from the tone's sink.
        objects = graph("pwcam-in-call")
        remap = [i for i, p in objects.nodes().items() if p.get("node.name") == "input.flow-call-mic"]
        self.assertEqual(len(remap), 1)
        self.assertEqual(objects.process(objects.nodes()[remap[0]])[0], "pipewire")

    def test_recording_a_sinks_monitor_is_not_the_microphone(self):
        # parec of the speakers' monitor names an app (pacat): only the link rule leaves it out.
        objects = graph("pwcam-recording-monitor")
        parec = next(p for p in objects.nodes().values() if p.get("node.name") == "parec")
        self.assertEqual(objects.process(parec)[0], "pacat")
        self.assertEqual([b for b, _ in in_use.streams(objects, "microphone")], ["chromium"])

    def test_a_headsets_loopback_is_not_an_app(self):
        # WirePlumber's loopback for the emulated headset's peer records from its source: only the process rule
        # leaves it out. pw-record, an app, does count, named on its client only.
        objects = graph("headset-recording")
        loopback = next(p for p in objects.nodes().values() if p.get("node.name") == "bluez_output.00_AA_01_00_00_00.1")
        self.assertEqual(loopback.get("media.class"), "Stream/Input/Audio")
        self.assertEqual(objects.process(loopback)[0], "wireplumber")
        self.assertEqual([b for b, _ in in_use.streams(objects, "microphone")], ["pw-cat"])

    def test_nothing_after_hang_up(self):
        self.assertEqual(in_use.streams(graph("pwcam-after-hang-up"), "microphone"), [])


class Camera(unittest.TestCase):
    def test_chromium_through_pipewire(self):
        # Named on its client only, from another of Chromium's processes than the microphone's.
        objects = graph("pwcam-in-call")
        node = next(p for p in objects.nodes().values() if p.get("media.class") == "Stream/Input/Video")
        self.assertNotIn("application.process.binary", node)
        self.assertEqual(in_use.streams(objects, "camera"), [("chromium", 135485)])

    def test_nothing_before_the_call_or_after_it(self):
        self.assertEqual(in_use.streams(graph("pwcam-before-call"), "camera"), [])
        self.assertEqual(in_use.streams(graph("pwcam-after-hang-up"), "camera"), [])

    def test_chromium_reading_the_device_itself_is_not_seen(self):
        # Without WebRtcPipeWireCamera, Chromium opens /dev/video* and PipeWire has no stream of it.
        self.assertEqual(in_use.streams(graph("v4l2-in-call"), "camera"), [])

    def test_a_screen_share_is_not_the_camera(self):
        # Chromium's stream of Niri's cast is a Stream/Input/Video of chromium's too, linked from Niri's node.
        objects = graph("pwcam-sharing")
        shared = [p for p in objects.nodes().values() if p.get("media.class") == "Stream/Input/Video"]
        self.assertEqual([objects.process(p)[0] for p in shared], ["chromium", "chromium"])
        self.assertEqual(in_use.streams(objects, "camera"), [("chromium", 135485)])


class Screen(unittest.TestCase):
    def test_a_whole_screen(self):
        # Session 206 is the portal's preview while it asks: Niri casts it before the answer.
        rows = in_use.screens(casts_at(37))
        self.assertEqual(rows, [{"target": {"Output": {"name": "Virtual-1"}}, "sessions": [206], "kinds": ["PipeWire"],
                                 "pids": []}])

    def test_a_window(self):
        self.assertEqual([r["target"] for r in in_use.screens(casts_at(47))], [{"Window": {"id": 360}}])

    def test_none_after_the_share(self):
        self.assertEqual(in_use.screens(casts_at(44)), [])
        self.assertEqual(in_use.screens(casts_at(60)), [])

    def test_an_inactive_cast_is_not_in_use(self):
        # Niri announces a cast before its stream runs.
        casts = casts_at(50.4)
        self.assertFalse(casts[0]["is_active"])
        self.assertEqual(in_use.screens(casts), [])
        self.assertEqual(len(in_use.screens(casts_at(50.6))), 1)

    def test_two_sessions_of_one_target_are_one_row(self):
        first = casts_at(37)[0]
        second = casts_at(39)[0]
        rows = in_use.screens([first, second])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sessions"], [206, 207])

    def test_a_cast_with_no_target_yet_is_still_in_use(self):
        cast = dict(casts_at(47)[0])
        del cast["target"]
        self.assertEqual(in_use.screens([cast])[0]["target"], {"Nothing": {}})
        self.assertEqual(in_use.screens([dict(cast, target={"Nothing": {}})])[0]["target"], {"Nothing": {}})

    def test_a_screencopy_is_named_by_its_process(self):
        cast = {"stream_id": 9, "session_id": 9, "kind": "WlrScreencopy", "target": {"Output": {"name": "eDP-1"}},
                "is_active": True, "pid": 77}
        windows = [{"id": 5, "pid": 70, "app_id": "obs"}]
        found = in_use.state(in_use.Graph(), [cast], windows, {"obs": "OBS"}.get, {77: 70}.get)["screen"]
        self.assertEqual([(e["app"], e["pid"], e["windows"], e["kinds"]) for e in found], [("OBS", 77, [5], ["WlrScreencopy"])])

    def test_a_shared_target_is_named_by_the_first_session_whose_process_has_windows(self):
        casts = [{"stream_id": 9, "session_id": 9, "kind": "PipeWire", "target": {"Output": {"name": "eDP-1"}},
                  "is_active": True, "pid": 77},
                 {"stream_id": 10, "session_id": 10, "kind": "PipeWire", "target": {"Output": {"name": "eDP-1"}},
                  "is_active": True, "pid": 88}]
        windows = [{"id": 5, "pid": 88, "app_id": "obs"}]
        [row] = in_use.state(in_use.Graph(), casts, windows, {"obs": "OBS"}.get, {}.get)["screen"]
        self.assertEqual((row["app"], row["windows"]), ("OBS", [5]))

    def test_niris_events(self):
        casts = in_use.Casts()
        self.assertTrue(casts.apply("CastsChanged", {"casts": casts_at(37)}))
        self.assertTrue(casts.apply("CastStartedOrChanged", {"cast": casts_at(39)[0]}))
        self.assertEqual(sorted(casts.casts), [206, 207])
        self.assertTrue(casts.apply("CastStopped", {"stream_id": 206}))
        self.assertEqual(sorted(casts.casts), [207])
        self.assertFalse(casts.apply("WindowClosed", {"id": 1}))
        self.assertEqual(sorted(casts.casts), [207])
        casts.reset()
        self.assertEqual(casts.casts, {})


class Naming(unittest.TestCase):
    WINDOWS = [{"id": 7, "pid": 100, "app_id": "chrome-teams.microsoft.com__-Default"},
               {"id": 8, "pid": 100, "app_id": "chrome-chatgpt.com__-Default"},
               {"id": 9, "pid": 300, "app_id": "foot"}]
    PARENTS = {150: 120, 120: 100, 100: 1, 400: 1}
    NAMES = {"chrome-teams.microsoft.com__-Default": "Teams", "chrome-chatgpt.com__-Default": "ChatGPT"}

    def parent(self, pid):
        return self.PARENTS.get(pid)

    def test_a_child_process_is_named_by_its_ancestors_windows(self):
        own = in_use.windows_of(150, self.WINDOWS, self.parent)
        self.assertEqual([w["id"] for w in own], [7, 8])
        self.assertEqual(in_use.name("chromium", own, self.NAMES.get), "Teams · ChatGPT")

    def test_a_process_without_windows_is_named_by_its_binary(self):
        self.assertEqual(in_use.windows_of(400, self.WINDOWS, self.parent), [])
        self.assertEqual(in_use.name("arecord", [], self.NAMES.get), "arecord")

    def test_an_unknown_app_id_is_named_by_itself(self):
        self.assertEqual(in_use.name("foot", [self.WINDOWS[2]], self.NAMES.get), "foot")

    def test_a_parent_loop_ends(self):
        self.assertEqual(in_use.windows_of(5, self.WINDOWS, {5: 6, 6: 5}.get), [])

    def test_parent_from_proc(self):
        # The second field is the command in parentheses, which may itself hold spaces and ")".
        with tempfile.TemporaryDirectory() as proc:
            (Path(proc) / "4242").mkdir()
            (Path(proc) / "4242" / "stat").write_text("4242 (Web Content (x) y) S 4100 4242 4242 0 -1\n")
            self.assertEqual(in_use.parent(4242, Path(proc)), 4100)
            self.assertIsNone(in_use.parent(4243, Path(proc)))

    def test_state(self):
        # Chromium's camera and microphone streams come from two of its processes, under the one with the window.
        parents = {135485: 135400, 135454: 135400, 135400: 1}
        windows = [{"id": 360, "pid": 135400, "app_id": "chrome-127.0.0.1__call_-Default"}]
        found = in_use.state(graph("pwcam-sharing"), casts_at(47), windows, {"chrome-127.0.0.1__call_-Default": "Call"}.get,
                             parents.get)
        self.assertEqual(found["camera"], [{"app": "Call", "binary": "chromium", "pid": 135485, "windows": [360]}])
        self.assertEqual(found["microphone"], [{"app": "Call", "binary": "chromium", "pid": 135454, "windows": [360]}])
        self.assertEqual(found["screen"], [{"target": {"Window": {"id": 360}}, "sessions": [208], "kinds": ["PipeWire"],
                                            "app": None, "pid": None, "windows": [], "shared_window": 360}])

    def test_state_with_nothing_in_use(self):
        self.assertEqual(in_use.state(graph("pwcam-after-hang-up"), casts_at(60), [], lambda a: None),
                         {"camera": [], "microphone": [], "screen": []})

    def test_one_entry_per_app(self):
        # Two capture streams from two of a browser's processes, both under its window's process: one row.
        objects = graph("pwcam-in-call")
        nodes = objects.nodes()
        chromium = next(i for i, p in nodes.items() if p.get("node.name") == "Chromium input")
        client = json.loads(json.dumps(objects.objects[nodes[chromium]["client.id"]]))
        client["id"], client["info"]["props"]["application.process.id"] = 99997, 135499
        node = json.loads(json.dumps(objects.objects[chromium]))
        node["id"], node["info"]["props"]["client.id"] = 99999, 99997
        link = json.loads(json.dumps(next(o for o in objects.objects.values() if o.get("type") == "PipeWire:Interface:Link"
                                          and o["info"]["input-node-id"] == chromium)))
        link["id"], link["info"]["input-node-id"] = 99998, 99999
        objects.apply([client, node, link])
        self.assertEqual(in_use.streams(objects, "microphone"), [("chromium", 135454), ("chromium", 135499)])
        windows = [{"id": 4, "pid": 135400, "app_id": "x"}]
        parents = {135454: 135400, 135499: 135400}.get
        self.assertEqual(in_use.state(objects, [], windows, lambda a: "X", parents)["microphone"],
                         [{"app": "X", "binary": "chromium", "pid": 135454, "windows": [4]}])
        # Without a window, each process is its own row.
        self.assertEqual(len(in_use.state(objects, [], [], lambda a: "X", parents)["microphone"]), 2)


class Graph(unittest.TestCase):
    def test_a_removed_object_goes(self):
        objects = graph("pwcam-in-call")
        chromium = next(i for i, p in objects.nodes().items() if p.get("node.name") == "Chromium input")
        objects.apply([{"id": chromium, "info": None}])
        self.assertEqual(in_use.streams(objects, "microphone"), [])

    def test_monitor_output_in_pieces(self):
        text = (json.dumps([{"id": 1, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": "é"}}}], indent=2,
                           ensure_ascii=False)  # as pw-dump prints it
                + "\n" + json.dumps([{"id": 1, "info": None}], indent=2) + "\n").encode()
        monitor = in_use.Monitor()
        middle = text.index("é".encode()) + 1  # between é's two bytes
        arrays = []
        for start, stop in ((0, middle), (middle, middle + 9), (middle + 9, len(text))):
            arrays += monitor.feed(text[start:stop])
        self.assertEqual(len(arrays), 2)
        self.assertEqual(arrays[0][0]["info"]["props"]["node.name"], "é")
        objects = in_use.Graph()
        for array in arrays:
            objects.apply(array)
        self.assertEqual(objects.objects, {})

    def test_monitor_skips_a_line_that_is_not_json(self):
        monitor = in_use.Monitor()
        self.assertEqual(monitor.feed(b"warning: something\n[ ]\n"), [[]])
        self.assertEqual(monitor.dropped, 0)

    VALID = b'[\n  {\n    "id": 5,\n    "info": null\n  }\n]\n'

    def test_monitor_drops_an_array_cut_off_and_reads_the_next(self):
        monitor = in_use.Monitor()
        self.assertEqual(monitor.feed(b'[\n  {\n    "id": 4,\n    "info": {'), [])
        self.assertEqual(monitor.feed(b"\n" + self.VALID), [[{"id": 5, "info": None}]])
        self.assertEqual(monitor.dropped, 1)

    def test_monitor_drops_an_array_that_does_not_parse_and_reads_the_next(self):
        monitor = in_use.Monitor()
        self.assertEqual(monitor.feed(b'[\n  {\n    "id": nan\n  }\n]\n' + self.VALID), [[{"id": 5, "info": None}]])
        self.assertEqual(monitor.dropped, 1)

    def test_monitor_drops_an_array_that_never_ends(self):
        with patch.object(in_use.Monitor, "MAX_FRAME", 100):
            monitor = in_use.Monitor()
            self.assertEqual(monitor.feed(b"[\n" + b'  "x",\n' * 40), [])
            self.assertEqual(monitor.dropped, 1)
            self.assertEqual(monitor.feed(b'  "y"\n]\n' + self.VALID), [[{"id": 5, "info": None}]])
            self.assertEqual(monitor.feed(b"x" * 200), [])  # a line that never ends
            self.assertEqual(monitor.dropped, 2)
            self.assertEqual(monitor.feed(b"\n" + self.VALID), [[{"id": 5, "info": None}]])


def change(before, after):
    """What pw-dump --monitor prints going from one saved graph to the other: the objects gone, as
    ``{"id", "info": null}``, then the objects now."""
    now = json.loads((DATA / f"{after}.json").read_text())
    kept = {o["id"] for o in now}
    return [{"id": o["id"], "info": None} for o in json.loads((DATA / f"{before}.json").read_text())
            if o["id"] not in kept] + now


# pw-dump --monitor's stand-in: prints each file's array as pw-dump does (indented, one after another), waiting
# for the file named after it (FILE.go) to appear before the next, then lingers.
FAKE_PW_DUMP = textwrap.dedent("""\
    import json, os, sys, time
    files, linger = sys.argv[2:], float(sys.argv[1])
    for i, name in enumerate(files):
        while i and not os.path.exists(name + ".go"):
            time.sleep(0.02)
        raw = open(name, "rb").read()
        try:
            text = json.dumps(json.loads(raw), indent=2) + "\\n"
        except ValueError:
            text = raw.decode()
        half = len(text) // 2
        sys.stdout.write(text[:half]); sys.stdout.flush()  # an array may come in two reads
        time.sleep(0.05)
        sys.stdout.write(text[half:]); sys.stdout.flush()
    time.sleep(linger)
    """)


class ControllerTest(ControllerCase):
    """The controller reads PipeWire's graph and Niri's casts, and pushes {"in_use": ...} to watchers."""

    def pw_dump(self, *arrays, linger=30.0):
        """Run the fake pw-dump on these arrays (names of fixtures, or lists of objects); the paths to touch, with
        .go, to let each after the first be printed."""
        script = self.tmp / "fake_pw_dump.py"
        script.write_text(FAKE_PW_DUMP)
        paths = []
        for i, array in enumerate(arrays):
            path = self.tmp / f"pw-{i}.json"
            if isinstance(array, bytes):  # printed as it is
                path.write_bytes(array)
            else:
                path.write_text(json.dumps(array) if isinstance(array, list) else (DATA / f"{array}.json").read_text())
            paths.append(path)
        self.controller.pipewire_command = [sys.executable, str(script), str(linger), *map(str, paths)]
        self.addCleanup(lambda: self.controller.pipewire is not None and self.controller.pipewire_ended(time.monotonic()))
        return paths

    def go(self, path):
        Path(str(path) + ".go").touch()

    def in_use(self, seen):
        return [m["in_use"] for m in seen if "in_use" in m]

    def watch(self):
        """Watch, as ControllerCase.watching; the {"in_use": ...} received then is the latest known."""
        seen = self.watching()
        self.latest = self.in_use(seen)[-1]
        return seen

    def until_in_use(self, test):
        """The {"in_use": ...} received until the latest passes ``test``, which may be the one already received."""
        if test(self.latest):
            return [self.latest]
        found = self.in_use(self.wait_until(lambda seen: any(test(u) for u in self.in_use(seen))))
        self.latest = found[-1]
        return found

    def kinds(self, found):
        return {kind: [e["app"] for e in entries] for kind, entries in found.items()}

    def test_a_watcher_gets_nothing_in_use_then_each_change(self):
        for window in self.niri.windows:
            window["pid"] = 135454  # Chromium's process with the microphone has the window; the camera's is unknown
        paths = self.pw_dump("pwcam-before-call", "pwcam-in-call", change("pwcam-in-call", "pwcam-after-hang-up"))
        seen = self.watch()
        self.assertEqual(self.in_use(seen)[0], {"camera": [], "microphone": [], "screen": []})
        self.wait_until(lambda _: self.controller.graph.objects)
        self.go(paths[1])
        found = self.until_in_use(lambda u: u["camera"])
        self.assertEqual(self.kinds(found[-1]), {"camera": ["chromium"], "microphone": ["foot"], "screen": []})
        self.assertEqual(found[-1]["microphone"][0]["windows"], [7, 8])
        self.go(paths[2])
        self.until_in_use(lambda u: u == {"camera": [], "microphone": [], "screen": []})

    def test_the_stats_count_pw_dump_s_arrays_bytes_and_pushes(self):
        """The cost phase of tests/niri_call_smoke.py reads these (docs/performance.md, the in-use sign's cost)."""
        paths = self.pw_dump("pwcam-before-call", "pwcam-in-call")
        self.watch()
        self.wait_until(lambda _: self.controller.graph.objects)
        self.go(paths[1])
        self.until_in_use(lambda u: u["camera"])
        stats = self.controller.stats
        self.assertEqual(stats["pipewire_arrays"], 2)
        printed = sum(len((json.dumps(json.loads(p.read_bytes()), indent=2) + "\n").encode()) for p in paths)
        self.assertEqual(stats["pipewire_bytes"], printed)  # what the fake pw-dump wrote, to the byte
        self.assertGreater(stats["pipewire_ms"], 0)
        self.assertEqual(stats["in_use_pushes"], 1)  # the camera and the microphone, from nothing

    def test_an_unchanged_result_is_not_pushed_again(self):
        changed = [o for o in json.loads((DATA / "pwcam-in-call.json").read_text())
                   if o["info"]["props"].get("node.name") == "pw-cat"]
        paths = self.pw_dump("pwcam-in-call", changed)
        self.watch()
        self.until_in_use(lambda u: u["camera"])
        graph = self.controller.graph
        reads = []
        apply = graph.apply
        graph.apply = lambda objects: (reads.append(len(objects)), apply(objects))
        self.go(paths[1])
        seen = self.wait_until(lambda _: reads)
        self.assertEqual(reads, [len(changed)])
        self.assertEqual(self.in_use(seen + self.messages(0.3)), [])

    def test_a_late_watcher_gets_what_is_in_use(self):
        self.pw_dump("pwcam-in-call")
        self.watch()
        self.until_in_use(lambda u: u["camera"])
        other = self.client
        self.client = __import__("socket").socket(__import__("socket").AF_UNIX, __import__("socket").SOCK_STREAM)
        self.client.connect(str(fc.socket_path()))
        self.client.settimeout(0)
        self.addCleanup(self.client.close)
        self.received = b""
        found = self.in_use(self.watching())
        self.assertEqual(self.kinds(found[0])["camera"], ["chromium"])
        other.close()

    def test_casts_from_niri(self):
        self.watch()
        self.niri.send({"CastsChanged": {"casts": casts_at(37)}})
        found = self.until_in_use(lambda u: u["screen"])
        self.assertEqual(found[-1]["screen"][0]["target"], {"Output": {"name": "Virtual-1"}})
        self.niri.send({"CastStartedOrChanged": {"cast": casts_at(50.4)[0]}})  # not yet active
        self.niri.send({"CastStopped": {"stream_id": 206}})
        self.until_in_use(lambda u: not u["screen"])
        self.niri.send({"CastStartedOrChanged": {"cast": casts_at(50.6)[0]}})
        found = self.until_in_use(lambda u: u["screen"])
        self.assertEqual(found[-1]["screen"][0]["shared_window"], 362)

    def test_niris_stream_ending_forgets_its_casts(self):
        self.watch()
        self.niri.send({"CastsChanged": {"casts": casts_at(37)}})
        self.until_in_use(lambda u: u["screen"])
        with patch.object(fc, "RECONNECT", 60.0):  # at once, not when the next stream says
            self.niri.end_streams()
            self.until_in_use(lambda u: not u["screen"])
            self.assertIsNone(self.controller.stream)

    def test_an_app_in_use_is_named_again_when_its_windows_change(self):
        for window in self.niri.windows:
            window["pid"] = 135454
        self.pw_dump("pwcam-in-call")
        self.watch()
        self.until_in_use(lambda u: u["microphone"])
        renamed = dict(self.niri.windows[0], app_id="chrome-127.0.0.1__call_-Default")
        self.niri.send({"WindowOpenedOrChanged": {"window": renamed}})
        found = self.until_in_use(lambda u: u["microphone"] and u["microphone"][0]["app"] != "foot")
        self.assertEqual(found[-1]["microphone"][0]["app"], "chrome-127.0.0.1__call_-Default · foot")

    def test_a_window_change_with_nothing_in_use_pushes_nothing(self):
        self.watch()
        with patch.object(in_use, "state", side_effect=AssertionError("not asked")) as state:
            self.niri.send({"WindowOpenedOrChanged": {"window": dict(self.niri.windows[0], title="x")}})
            self.messages(0.5)
        self.assertEqual(state.call_count, 0)

    def test_pw_dump_ending_forgets_the_graph_and_is_started_again(self):
        self.pw_dump("pwcam-in-call", linger=0.5)
        with patch.object(fc, "OOM_RETRY", 0.3):
            self.watch()
            self.until_in_use(lambda u: u["camera"])
            self.until_in_use(lambda u: not u["camera"])  # it ended
            self.assertGreaterEqual(self.controller.pipewire_ends, 1)
            self.until_in_use(lambda u: u["camera"])  # started again, it prints the graph again

    def test_an_array_that_does_not_parse_starts_pw_dump_again_for_the_whole_graph(self):
        # Each array after the first is a change: one lost (here the camera's going) leaves the graph wrong, so the
        # controller starts pw-dump again, which prints the whole graph first.
        whole = json.dumps(json.loads((DATA / "pwcam-in-call.json").read_bytes()), indent=2).encode()
        cut = whole[:whole.index(b"\n", 3000) + 1]  # pw-dump writes whole lines
        paths = self.pw_dump("pwcam-in-call", cut + whole)
        errors = io.StringIO()
        with patch.object(fc, "OOM_RETRY", 0.3), patch.object(sys, "stderr", errors):
            self.watch()
            self.until_in_use(lambda u: u["camera"])
            first = self.controller.pipewire
            self.pw_dump("pwcam-after-hang-up")  # what pw-dump prints when started again
            self.go(paths[1])
            self.until_in_use(lambda u: u == {"camera": [], "microphone": [], "screen": []})
            self.wait_until(lambda _: self.controller.pipewire not in (None, first) and self.controller.graph.objects)
        self.assertEqual(set(self.controller.graph.objects), {o["id"] for o in json.loads(
            (DATA / "pwcam-after-hang-up.json").read_text())})
        self.assertIn("flow-controller: 1 of pw-dump's arrays did not parse; reading the whole graph again",
                      errors.getvalue())
        self.ask({"get": "stats"})
        [reply] = [m["reply"] for m in self.wait_until(lambda seen: any("reply" in m for m in seen)) if "reply" in m]
        self.assertEqual(reply["pipewire_dropped"], 1)

    def test_pw_dump_ending_mid_array_is_read_afresh_when_started_again(self):
        cut = json.dumps(json.loads((DATA / "pwcam-in-call.json").read_bytes()), indent=2).encode()[:3000]
        self.pw_dump(cut, linger=0.3)
        errors = io.StringIO()
        with patch.object(fc, "OOM_RETRY", 0.3), patch.object(sys, "stderr", errors):
            self.watch()
            self.wait_until(lambda _: self.controller.pipewire_ends >= 1)
            self.pw_dump("pwcam-in-call")
            self.until_in_use(lambda u: u["camera"])
        self.assertIn("flow-controller: pw-dump ended (0)", errors.getvalue())

    def test_the_wait_doubles_and_starts_again_after_a_healthy_run(self):
        controller, now = self.controller, 1000.0
        waits = []
        for _ in range(6):
            controller.pipewire_ended(now)
            waits.append(controller.pipewire_retry - now)
        self.assertEqual(waits, [5.0, 10.0, 20.0, 40.0, 60.0, 60.0])
        controller.pipewire_command = [sys.executable, "-c", "import time; time.sleep(30)"]
        controller.start_pipewire(now)
        controller.pipewire_ended(now + fc.OOM_HEALTHY)
        self.assertEqual(controller.pipewire_retry - (now + fc.OOM_HEALTHY), 5.0)
        controller.start_pipewire(now)
        controller.pipewire_ended(now + 1)
        self.assertEqual(controller.pipewire_retry - (now + 1), 10.0)

    def test_an_app_in_use_is_named_again_when_a_window_closes(self):
        for window in self.niri.windows:
            window["pid"] = 135454
        self.pw_dump("pwcam-in-call")
        self.watch()
        self.until_in_use(lambda u: u["microphone"] and u["microphone"][0]["windows"] == [7, 8])
        self.niri.send({"WindowClosed": {"id": 8}})
        found = self.until_in_use(lambda u: u["microphone"] and u["microphone"][0]["windows"] == [7])
        self.assertEqual(found[-1]["microphone"][0]["windows"], [7])

    def test_pw_dump_missing_is_tried_again_and_the_controller_serves_on(self):
        self.controller.pipewire_command = [str(self.tmp / "no-such-pw-dump")]
        with patch.object(fc, "OOM_RETRY", 0.2):
            self.watch()
            self.wait_until(lambda _: self.controller.pipewire_ends >= 2)
        self.assertIsNone(self.controller.pipewire)

    def test_a_failure_reading_it_is_counted_and_the_loop_goes_on(self):
        paths = self.pw_dump("pwcam-before-call", "pwcam-in-call")
        self.watch()
        self.wait_until(lambda _: self.controller.graph.objects)
        failures = self.controller.stats["failures"]
        with patch.object(in_use, "state", side_effect=KeyError("a shape PipeWire changed")):
            self.go(paths[1])
            self.wait_until(lambda _: self.controller.stats["failures"] > failures)
        self.niri.send({"CastsChanged": {"casts": casts_at(39)}})
        found = self.until_in_use(lambda u: u["screen"])
        self.assertEqual(self.kinds(found[-1])["camera"], ["chromium"])
        self.assertIsNotNone(self.controller.pipewire)

    def test_stats_say_whether_pipewire_is_watched_and_what_is_in_use(self):
        self.pw_dump("pwcam-in-call")
        self.watch()
        self.until_in_use(lambda u: u["camera"])
        self.ask({"get": "stats"})
        [reply] = [m["reply"] for m in self.wait_until(lambda seen: any("reply" in m for m in seen)) if "reply" in m]
        self.assertTrue(reply["pipewire_watching"])
        self.assertEqual(self.kinds(reply["in_use"])["camera"], ["chromium"])

    def test_no_command_watches_nothing(self):
        self.watch()
        self.assertIsNone(self.controller.pipewire)

    def test_the_installed_controller_watches_pipewire(self):
        self.assertEqual(in_use.MONITOR, ("pw-dump", "--monitor", "--no-colors"))
        self.assertIn("pipewire_command=in_use.MONITOR", Path(fc.__file__).read_text())


if __name__ == "__main__":
    unittest.main()
