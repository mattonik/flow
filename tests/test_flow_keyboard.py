"""session/flow-keyboard.sh, run for real with a stand-in wvkbd: one keyboard per Wayland display, whoever asks.

Niri's Super+Shift+K runs it with Niri's environment, and the shell's Quick settings row with flow-shell.service's.
The service's XDG_SESSION_ID is whatever was last imported into the user manager, so the two can differ. Both must
still find the one keyboard and toggle it.

The stand-in is a Python script named wvkbd-mobintl (Linux names a process after the script it runs, which is what
the toggle checks before signalling) that notes its start and each SIGRTMIN. The real ``flock`` is used where there is
one, so a keyboard that inherits the lock hangs the next toggle here too; elsewhere a no-op stands in. It runs under bash in POSIX mode, as the wrapper
in modules/flow.nix runs it (bash's sh). Linux only: SIGRTMIN and ``ps``.
"""

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "session/flow-keyboard.sh"

FAKE_WVKBD = f"""#!{sys.executable}
import os, signal, sys
def note(word):
    with open(os.environ["FAKE_WVKBD_LOG"], "a") as log:
        log.write(f"{{word}} {{os.getpid()}}\\n")
signal.signal(signal.SIGRTMIN, lambda *_: note("toggle"))
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
note("start")
while True:
    signal.pause()
"""


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("ps") and shutil.which("bash"),
                     "needs Linux's SIGRTMIN, ps and bash")
class KeyboardToggle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="flow-keyboard-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "wvkbd-mobintl").write_text(FAKE_WVKBD)
        if not shutil.which("flock"):
            (bin_dir / "flock").write_text("#!/bin/sh\nexit 0\n")
        for tool in bin_dir.iterdir():
            tool.chmod(0o755)
        runtime = self.tmp / "runtime"
        runtime.mkdir(mode=0o700)
        self.log = self.tmp / "wvkbd.log"
        self.log.touch()
        self.env = {"PATH": f"{bin_dir}:{os.environ['PATH']}", "XDG_RUNTIME_DIR": str(runtime),
                    "FAKE_WVKBD_LOG": str(self.log)}
        self.addCleanup(self.stop_keyboards)

    def events(self):
        return [line.split() for line in self.log.read_text().splitlines()]

    def stop_keyboards(self):
        for pid in {int(pid) for word, pid in self.events() if word == "start"}:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def toggle(self, **env):
        """Runs flow-keyboard with ``env`` on top of the test's, and waits for the stand-in to note what it did."""
        before = len(self.events())
        subprocess.run(["bash", "--posix", str(SCRIPT)], env=dict(self.env, **env), check=True, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 5
        while len(self.events()) == before:
            if time.monotonic() > end:
                self.fail(f"flow-keyboard with {env} neither started a keyboard nor toggled one: {self.events()}")
            time.sleep(0.02)
        return self.events()[-1]

    def test_the_stand_in_passes_for_wvkbd(self):
        word, pid = self.toggle(WAYLAND_DISPLAY="wayland-1")
        self.assertEqual(word, "start")
        name = subprocess.run(["ps", "-o", "comm=", "-p", pid], text=True, stdout=subprocess.PIPE).stdout.strip()
        self.assertEqual(name, "wvkbd-mobintl", "ps must name the stand-in as it names wvkbd, or nothing here is tested")

    def test_niri_and_the_shell_toggle_one_keyboard_whatever_their_session_ids(self):
        niri = {"WAYLAND_DISPLAY": "wayland-1", "XDG_SESSION_ID": "1"}
        shell = {"WAYLAND_DISPLAY": "wayland-1", "XDG_SESSION_ID": "607"}
        started = self.toggle(**niri)
        self.assertEqual(started[0], "start")
        self.assertEqual(self.toggle(**shell), ["toggle", started[1]], "the shell's row must hide the keyboard Niri's chord showed")
        self.assertEqual(self.toggle(**niri), ["toggle", started[1]])
        self.assertEqual(self.toggle(WAYLAND_DISPLAY="wayland-1"), ["toggle", started[1]], "no XDG_SESSION_ID at all")
        self.assertEqual([word for word, _ in self.events()].count("start"), 1, self.events())

    def test_another_display_gets_a_keyboard_of_its_own(self):
        first = self.toggle(WAYLAND_DISPLAY="wayland-1", XDG_SESSION_ID="1")
        second = self.toggle(WAYLAND_DISPLAY="wayland-2", XDG_SESSION_ID="1")
        self.assertEqual(second[0], "start", "a second Niri session's display shows its own keyboard")
        self.assertNotEqual(first[1], second[1])
        self.assertEqual(self.toggle(WAYLAND_DISPLAY="wayland-2"), ["toggle", second[1]])

    def test_the_pid_file_is_named_after_the_display(self):
        runtime = Path(self.env["XDG_RUNTIME_DIR"])
        self.toggle(WAYLAND_DISPLAY="/run/user/1000/wayland-1", XDG_SESSION_ID="1")
        self.toggle(XDG_SESSION_ID="1")
        names = sorted(p.name for p in runtime.glob("*.pid"))
        self.assertEqual(names, ["flow-keyboard-_run_user_1000_wayland-1.pid", "flow-keyboard-wayland-0.pid"],
                         "an absolute display path stays one file name; no WAYLAND_DISPLAY is libwayland's wayland-0")

    def test_a_pid_file_naming_another_process_starts_a_keyboard(self):
        sleeper = subprocess.Popen(["sleep", "30"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        (Path(self.env["XDG_RUNTIME_DIR"]) / "flow-keyboard-wayland-1.pid").write_text(f"{sleeper.pid}\n")
        self.assertEqual(self.toggle(WAYLAND_DISPLAY="wayland-1")[0], "start")
        self.assertIsNone(sleeper.poll(), "a process that is not the keyboard is never signalled")


if __name__ == "__main__":
    unittest.main()
