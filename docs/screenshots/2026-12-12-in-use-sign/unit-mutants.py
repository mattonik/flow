"""ADR-0023's reader and controller, changed one way at a time: each change must fail tests/test_in_use.py.

    python3 unit-mutants.py REPO [LABEL ...]

Copies REPO's session/ and tests/ to a temporary folder for each change, runs the tests there, and prints KILLED with
the tests that failed, or SURVIVED. REPO itself is never written."""
import shutil, subprocess, sys, tempfile
from pathlib import Path
REPO = Path(sys.argv[1])
MUTANTS = [
    ("link rule off", "session/in_use.py", "if props.get(\"media.class\") != stream_class or ident not in fed:", "if props.get(\"media.class\") != stream_class:"),
    ("PipeWire's own counted", "session/in_use.py", "if binary and binary not in PIPEWIRE_OWN:", "if binary:"),
    ("process from node only", "session/in_use.py", "binary = client.get(\"application.process.binary\") or node_props.get(\"application.process.binary\")", "binary = node_props.get(\"application.process.binary\")"),
    ("inactive casts count", "session/in_use.py", "        if not cast.get(\"is_active\"):\n            continue\n", ""),
    ("one row per cast", "session/in_use.py", "json.dumps(target, sort_keys=True)", "str(cast.get(\"stream_id\"))"),
    ("removal ignored", "session/in_use.py", "            if obj.get(\"info\") is None and \"metadata\" not in obj:\n                self.objects.pop(obj[\"id\"], None)\n            elif", "            if"),
    ("bytes decoded per read", "session/in_use.py", "(self.partial + self.text.decode(data))", "(self.partial + data.decode(\"utf-8\", \"replace\"))"),
    ("a line outside a frame read", "session/in_use.py", "            elif self.frame is not None:\n                self.frame.append(line)", "            elif True:\n                self.frame = self.frame or []\n                self.frame.append(line)"),
    ("a cut frame kept", "session/in_use.py", "                if self.frame is not None:\n                    self.dropped += 1  # the last one never ended\n                self.frame, self.size = [line], len(line)", "                if self.frame is not None:\n                    self.frame.append(line)\n                    continue\n                self.frame, self.size = [line], len(line)"),
    ("no frame limit", "session/in_use.py", "                elif self.size > self.MAX_FRAME:", "                elif False:"),
    ("no line limit", "session/in_use.py", "        if len(self.partial) > self.MAX_FRAME:", "        if False:"),
    ("a bad frame not counted", "session/in_use.py", "        else:\n            self.dropped += 1\n", "        else:\n            pass\n"),
    ("source subclasses not sources", "session/in_use.py", "any(media_class == s or media_class.startswith(s + \"/\") for s in sources)", "any(media_class == s for s in sources)"),
    ("any prefix a source", "session/in_use.py", "media_class.startswith(s + \"/\")", "media_class.startswith(s)"),
    ("no Audio/Duplex", "session/in_use.py", "(\"Audio/Source\", \"Audio/Duplex\")", "(\"Audio/Source\",)"),
    ("no target not a screen", "session/in_use.py", "else {\"Nothing\": {}}", "else None\n        if target is None:\n            continue"),
    ("screencopy not named", "session/in_use.py", "own = next((w for w in (windows_of(pid, windows, parent) for pid in row[\"pids\"]) if w), [])", "own = []"),
    ("first session's windows only", "session/in_use.py", "own = next((w for w in (windows_of(pid, windows, parent) for pid in row[\"pids\"]) if w), [])", "own = next((windows_of(pid, windows, parent) for pid in row[\"pids\"]), [])"),
    ("stream class off", "session/in_use.py", "if props.get(\"media.class\") != stream_class or ident not in fed:", "if ident not in fed:"),
    ("pid fallback off", "session/in_use.py", "pid = client.get(\"application.process.id\") or node_props.get(\"application.process.id\")", "pid = client.get(\"application.process.id\")"),
    ("no ancestry", "session/in_use.py", "        pid = parent(pid)\n    return []", "        break\n    return []"),
    ("one entry per stream", "session/in_use.py", "key = tuple(w.get(\"id\") for w in own) or (binary, pid)", "key = (binary, pid)"),
    ("cast events not pushed", "session/flow_controller.py", "        if self.casts.apply(name, event[name]):\n            self.push_in_use()\n        elif", "        self.casts.apply(name, event[name])\n        if False:\n            pass\n        elif"),
    ("window change not pushed", "session/flow_controller.py", "name in (\"WindowOpenedOrChanged\", \"WindowsChanged\", \"WindowClosed\"):", "name in ():"),
    ("window closing not pushed", "session/flow_controller.py", "name in (\"WindowOpenedOrChanged\", \"WindowsChanged\", \"WindowClosed\"):", "name in (\"WindowOpenedOrChanged\", \"WindowsChanged\"):"),
    ("backoff never reset", "session/flow_controller.py", "            if now - self.pipewire_started >= OOM_HEALTHY:\n                self.pipewire_ends = 0\n", ""),
    ("ending not logged", "session/flow_controller.py", "            print(f\"flow-controller: pw-dump ended ({code}); nothing is known to be in use until it is read again\",\n                  file=sys.stderr, flush=True)\n", ""),
    ("no dropped count in stats", "session/flow_controller.py", "\"pipewire_dropped\": self.pipewire_dropped,", ""),
    ("a drop not read again", "session/flow_controller.py", "            self.pipewire_ended(now)\n            return\n        for objects in arrays:", "        for objects in arrays:"),
    ("a drop not logged", "session/flow_controller.py", "            print(f\"flow-controller: {self.pipewire_reader.dropped} of pw-dump's arrays did not parse; reading the \"\n                  \"whole graph again\", file=sys.stderr, flush=True)\n", ""),
    ("window change pushed always", "session/flow_controller.py", "elif self.in_use_any() and name in", "elif name in"),
    ("pushed though unchanged", "session/flow_controller.py", "        if line != self.in_use_line:\n", "        if True:\n"),
    ("not sent on watch", "session/flow_controller.py", "                self.send(client, self.in_use_line)\n", ""),
    ("graph kept when pw-dump ends", "session/flow_controller.py", "            self.graph = in_use.Graph()  # nothing known is in use until it is read again\n            self.push_in_use()\n", ""),
    ("casts kept when Niri's stream ends", "session/flow_controller.py", "        self.casts.reset()  # the next stream's CastsChanged says what casts\n        self.push_in_use()\n", ""),
    ("pw-dump never restarted", "session/flow_controller.py", "        if self.pipewire_command and self.pipewire is None and now >= self.pipewire_retry:", "        if self.pipewire_command and self.pipewire is None and now >= self.pipewire_retry and not self.pipewire_ends:"),
    ("no stats", "session/flow_controller.py", "\"pipewire_watching\": self.pipewire is not None,", ""),
    ("failure not caught", "session/flow_controller.py", "        except Exception:  # noqa: BLE001 — a shape PipeWire or Niri changed must not stop the loop\n            self.fail(\"Reading what is in use\")\n            return\n", "        except ZeroDivisionError:\n            return\n"),
    ("main gives no command", "session/flow_controller.py", "pipewire_command=in_use.MONITOR).serve()", "pipewire_command=None).serve()"),
    ("read not wired", "session/flow_controller.py", "            elif key.data == \"pipewire\":\n                self.read_pipewire(now)\n", ""),
]
only = sys.argv[2:]
for label, path, old, new in MUTANTS:
    if only and label not in only:
        continue
    with tempfile.TemporaryDirectory() as tmp:
        for d in ("session", "tests"):
            shutil.copytree(REPO / d, Path(tmp) / d, ignore=shutil.ignore_patterns("__pycache__"))
        f = Path(tmp) / path
        text = f.read_text()
        if text.count(old) != 1:
            print(f"UNAPPLIED {label}: found {text.count(old)}"); continue
        f.write_text(text.replace(old, new))
        r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_in_use"], cwd=tmp, capture_output=True, text=True, timeout=600)
        failed = [l.split(" ")[1] for l in r.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
        print(("KILLED  " if r.returncode else "SURVIVED") + f" {label}: {', '.join(failed)}", flush=True)
