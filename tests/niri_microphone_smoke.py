#!/usr/bin/env python3
r"""Flow's Quick settings microphone row against a virtual PipeWire source, in the test guest.

Quick settings' *Microphone* row is the volume row on the default audio source (``Pipewire.defaultAudioSource``): its
status line (``NN%``, then ``· muted``), a Mute/Unmute button and a level slider. With no source, or before PipeWire is
ready, it says "No microphone" or "Checking audio…" and its two controls are disabled. The test, with a real pointer:

- loads a virtual source, ``pactl load-module module-null-sink media.class=Audio/Source sink_name=flow-test-mic``,
  makes it the default, and finds the row on it, enabled, at the source's own level;
- a click on Mute mutes it (``pactl get-source-mute``) and the row says "muted"; a second click unmutes it;
- a click on the slider sets the level (``pactl get-source-volume``), twice, and the row's percentage is the same;
- none of that touches the output: the default sink's volume and mute are what they were;
- unloading the module leaves no source: the row says "No microphone" and both controls are disabled.

The module is unloaded when the test ends, passed or failed, and when it is stopped by SIGTERM, SIGHUP or SIGINT; one
killed with SIGKILL leaves it, and ``niri_microphone_smoke.py --cleanup`` removes it. No real microphone is used, and
Bluetooth is not covered. The guest has no input device of its own; a machine with a real one has more than one source,
and the last step then reads the default falling back to it, so the test refuses to run there.

Run it with ``tests/run_microphone_smoke.sh`` in a Niri session where the installed shell is stopped
(``systemctl --user stop flow-shell``), with ``pactl``, ``flow-pointer`` and ``grim``. The development shell has its own
runtime directory, state and configuration, and reaches the session's PipeWire through PIPEWIRE_RUNTIME_DIR.
``FLOW_MIC_SHOTS`` may name a directory for screenshots; ``FLOW_SHELL`` names the shell.qml to run.
"""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from pointer import Pointer, window_origin

SOURCE = "flow-test-mic"
# Quickshell 0.3.2 gives a node an audio interface (volume, mute) only for the media classes it knows, and Audio/Source/Virtual,
# which the task first named, is not one: the node is there, as the default source, with no .audio (measured in the guest). A
# null sink of class Audio/Source is a source it binds.
MODULE_ARGS = ["module-null-sink", "media.class=Audio/Source", f"sink_name={SOURCE}"]
PERCENT = re.compile(r"(\d+)%")


def wait_for(test, label, timeout=15, pause=0.25):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(pause)
    raise RuntimeError(f"Timed out waiting for {label() if callable(label) else label}")


def pactl(*args, check=True):
    done = subprocess.run(["pactl", *args], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    if check and done.returncode != 0:
        raise RuntimeError(f"pactl {' '.join(args)} exited {done.returncode}: {done.stderr.strip()}")
    return done.stdout.strip()


def test_modules():
    """The ids of loaded modules that make the test source."""
    found = []
    for line in pactl("list", "short", "modules", check=False).splitlines():
        fields = line.split("\t")
        if len(fields) >= 3 and fields[1] == "module-null-sink" and f"sink_name={SOURCE}" in fields[2]:
            found.append(fields[0])
    return found


def sources():
    """Every source but monitors (a sink's own): what a microphone would be among."""
    return [line.split("\t")[1] for line in pactl("list", "short", "sources", check=False).splitlines()
            if len(line.split("\t")) > 1 and not line.split("\t")[1].endswith(".monitor")]


def source_percent():
    """The test source's level, from the first channel of ``pactl get-source-volume``."""
    found = PERCENT.search(pactl("get-source-volume", SOURCE))
    return int(found[1]) if found else None


def source_muted():
    return pactl("get-source-mute", SOURCE) == "Mute: yes"


def sink_state():
    return pactl("get-sink-volume", "@DEFAULT_SINK@"), pactl("get-sink-mute", "@DEFAULT_SINK@")


def restore_sink(before):
    """Puts the default sink's volume and mute back as they were, whatever a failed run did to them."""
    volume, mute = before
    found = PERCENT.search(volume)
    if sink_state() != before:
        if found:
            pactl("set-sink-volume", "@DEFAULT_SINK@", f"{found[1]}%", check=False)
        pactl("set-sink-mute", "@DEFAULT_SINK@", "1" if mute == "Mute: yes" else "0", check=False)


def unload():
    for ident in test_modules():
        pactl("unload-module", ident, check=False)
    return test_modules()


def check(shell, shots, steps, sink_restore):
    real_runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-1")
    with tempfile.TemporaryDirectory(prefix="flow-mic-shell-") as tmp:
        runtime = Path(tmp) / "runtime"
        runtime.mkdir(mode=0o700)
        (Path(tmp) / "config").mkdir()
        # Automatic recovery is on by default; it is not this test's subject.
        (Path(tmp) / "config" / "flow-settings.ini").write_text("[General]\nsessionRecovery=false\n")
        env = dict(os.environ, XDG_STATE_HOME=tmp, XDG_CONFIG_HOME=str(Path(tmp) / "config"), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=wayland if wayland.startswith("/") else str(real_runtime / wayland),
                   PIPEWIRE_RUNTIME_DIR=str(real_runtime))

        def ipc(*call):
            try:
                return subprocess.run(["quickshell", "ipc", "-p", shell, "call", "desk", *call], env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()
            except subprocess.SubprocessError:
                return None

        def view():
            try:
                return json.loads(ipc("microphone_view") or "null")
            except ValueError:
                return None

        def target(name):
            try:
                return json.loads(ipc("pointer_target", name) or "null")
            except ValueError:
                return None

        def screenshot(name):
            if shots:
                subprocess.run(["grim", str(shots / name)], check=True, timeout=20)

        def slider_at(fraction):
            """Where a click sets the slider to ``fraction``: the handle's middle runs 11 px in from either end."""
            t = target("quick_mic_slider")
            if not t:
                raise RuntimeError("The microphone slider is not on screen")
            x, y = window_origin(t)
            sx, sy = t["screen"][:2]
            rx, ry, rw, rh = t["rect"]
            return round(sx + x + rx + 11 + fraction * (rw - 22)), round(sy + y + ry + rh / 2)

        pointer = Pointer()
        shell_process = None
        try:
            shell_log = open(Path(tmp) / "shell.log", "w")
            shell_process = subprocess.Popen(["quickshell", "-p", shell], env=env, stdin=subprocess.DEVNULL,
                                             stdout=shell_log, stderr=subprocess.STDOUT)
            wait_for(lambda: ipc("desk_state") == "closed", "the development shell", timeout=20)
            sink_restore.append(sink_state())

            # The row on a virtual source: enabled, at the source's own level.
            pactl("load-module", *MODULE_ARGS)
            wait_for(lambda: test_modules(), "the virtual source's module")
            wait_for(lambda: SOURCE in sources(), f"{SOURCE} among the sources")
            pactl("set-default-source", SOURCE)
            pactl("set-source-mute", SOURCE, "0")
            pactl("set-source-volume", SOURCE, "80%")
            pactl("set-sink-volume", "@DEFAULT_SINK@", "50%")  # unlike the source's, so a slider reading the wrong node shows
            sink_before = sink_state()
            ipc("quick_open")
            wait_for(lambda: target("quick_mic_mute"), "the microphone row")
            ready = wait_for(lambda: (v := view()) and v["available"] and v["source"] == SOURCE and v["status"] == "80%" and v,
                             lambda: f"the row on {SOURCE} at 80% ({view()})")
            if not (ready["mute_enabled"] and ready["slider_enabled"] and ready["mute_text"] == "Mute"):
                raise RuntimeError(f"The row's controls are not ready for a microphone: {ready}")
            steps.append(f"The Microphone row follows the default source {SOURCE}: {ready['status']}, Mute and the slider enabled")
            if abs(ready["slider_value"] - 0.8) > 0.03:
                raise RuntimeError(f"The slider shows {ready['slider_value']} for a source at 80%: {ready}")
            screenshot("1-microphone-on.png")

            # Mute, by a click on the button: the source mutes, the row says so; a second click unmutes.
            pointer.click(pointer.hover(lambda: target("quick_mic_mute"), "the microphone's Mute button"))
            wait_for(source_muted, lambda: f"{SOURCE} to be muted ({pactl('get-source-mute', SOURCE)!r}, {view()})", timeout=10)
            muted = wait_for(lambda: (v := view()) and v["status"] == "80% · muted" and v["mute_text"] == "Unmute" and v,
                             lambda: f"the row to say muted ({view()})")
            if sink_state() != sink_before:
                raise RuntimeError(f"Mute changed the output: before {sink_before}, after {sink_state()}")
            steps.append(f"A click on Mute muted the source (pactl: {pactl('get-source-mute', SOURCE)}); the row says {muted['status']!r} "
                         "and offers Unmute")
            screenshot("2-microphone-muted.png")
            pointer.click(pointer.hover(lambda: target("quick_mic_mute"), "the microphone's Unmute button"))
            wait_for(lambda: not source_muted(), lambda: f"{SOURCE} to be unmuted ({view()})", timeout=10)
            wait_for(lambda: (v := view()) and v["status"] == "80%" and v["mute_text"] == "Mute", lambda: f"the row to be unmuted ({view()})")
            steps.append("A second click unmuted it, and the row says 80% again")

            # The level, by a click on the slider track (it snaps to 5%), twice, so a write that happens once is not enough.
            for fraction in (0.35, 0.65):
                pointer.click(slider_at(fraction))
                level = wait_for(lambda: (p := source_percent()) is not None and p != 80 and p,
                                 lambda: f"the source's level to change after a click at {fraction:.0%} ({source_percent()}%, {view()})", timeout=10)
                if abs(level - fraction * 100) > 10:
                    raise RuntimeError(f"A click at {fraction:.0%} of the slider set {level}%")
                wait_for(lambda: (v := view()) and v["status"] == f"{level}%" and abs(v["slider_value"] - level / 100) < 0.03,
                         lambda: f"the row and its slider to say {level}% ({view()})")
                steps.append(f"A click at {fraction:.0%} of the slider set the source to {level}% (pactl get-source-volume); the row says the same")
                pactl("set-source-volume", SOURCE, "80%")
                wait_for(lambda: (v := view()) and v["status"] == "80%" and abs(v["slider_value"] - 0.8) < 0.03,
                         lambda: f"the row and its slider to follow pactl back to 80% ({view()})")

            # The output is not the input.
            if sink_state() != sink_before:
                raise RuntimeError(f"The microphone's controls changed the output: before {sink_before}, after {sink_state()}")
            steps.append("The default sink's volume and mute are unchanged")

            # No source: the row says so and both controls are disabled.
            if unload():
                raise RuntimeError("The virtual source's module did not unload")
            gone = wait_for(lambda: (v := view()) and v["status"] == "No microphone" and v,
                            lambda: f"the row to say No microphone ({view()}; sources {sources()})")
            if gone["available"] or gone["mute_enabled"] or gone["slider_enabled"] or gone["slider_value"] != 0:
                raise RuntimeError(f"The row says No microphone but is not disabled: {gone}")
            steps.append("With the module unloaded the row says 'No microphone', and Mute and the slider are disabled")
            screenshot("3-microphone-none.png")
        finally:
            if shell_process:
                shell_process.terminate()
                try:
                    shell_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    shell_process.kill()


def main():
    if sys.argv[1:] == ["--cleanup"]:
        print("Removed: " + (", ".join(f"module {m}" for m in unload()) or "nothing"))
        return
    shell = os.environ.get("FLOW_SHELL")
    if not shell:
        raise RuntimeError("Run with FLOW_SHELL set (tests/run_microphone_smoke.sh)")
    tools = [name for name in ("pactl", "flow-pointer", "grim", "quickshell", "niri") if not shutil.which(name)]
    if tools:
        raise RuntimeError(f"Not on PATH: {', '.join(tools)}")
    if test_modules():
        raise RuntimeError("The virtual source is already loaded: another run, or one that was killed. If none is running, "
                           "remove it with: python3 tests/niri_microphone_smoke.py --cleanup")
    if sources():
        raise RuntimeError(f"The session has an input already ({', '.join(sources())}): the last step expects none left")
    others = subprocess.run(["pgrep", "-a", "quickshell"], text=True, stdout=subprocess.PIPE).stdout.strip()
    if others:
        raise RuntimeError(f"Another shell is running; stop it (systemctl --user stop flow-shell) first: {others}")
    shots = Path(os.environ["FLOW_MIC_SHOTS"]) if os.environ.get("FLOW_MIC_SHOTS") else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, frame: sys.exit(f"Stopped by signal {number}"))
    steps, error, sink_restore = [], None, []
    try:
        check(shell, shots, steps, sink_restore)
    except Exception as exc:  # anything, so the clean-up below still runs
        error = exc
    finally:
        left = unload()
        for before in sink_restore:
            restore_sink(before)
    problems = [f"Clean-up: the virtual source's module stays loaded: {left}"] if left else []
    if error or problems:
        raise RuntimeError("\n".join(([f"{type(error).__name__}: {error}"] if error else []) + problems))
    print(json.dumps({"result": "pass", "steps": steps}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Microphone test failed: {exc}", file=sys.stderr)
        sys.exit(1)
