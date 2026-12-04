#!/usr/bin/env python3
"""Makes the microphone row's neutralised copies that neutralised.log ran: one copy of a checkout per behaviour, with
that behaviour undone and its symbols kept. Each edit must match exactly once, or the script stops.

    python3 neutralise.py CHECKOUT OUT_DIR

CHECKOUT is a tree of this branch (session/ and tests/ are enough); OUT_DIR gets one folder per neutralisation. Each
folder is then run as tests/run_microphone_smoke.sh is, with FLOW_SHELL=OUT_DIR/NAME/session/shell.qml and the
smoke from CHECKOUT, and should fail at the step neutralised.log names."""

import os
import shutil
import sys

Q = "session/shell.qml"

NEUTRALISED = {
    # The mute call: the toggle writes the value it read, so the source never changes.
    "m1-no-mute": [(Q, "audioSource.audio.muted = !audioSource.audio.muted", "audioSource.audio.muted = audioSource.audio.muted")],
    # The mute call, on the wrong node: the output is muted instead.
    "m2-mutes-the-sink": [(Q, "audioSource.audio.muted = !audioSource.audio.muted", "audioSink.audio.muted = !audioSink.audio.muted")],
    # The volume write: the slider's value is written back unchanged.
    "m3-no-level": [(Q, "audioSource.audio.volume = Math.max(0, Math.min(1, level))", "audioSource.audio.volume = audioSource.audio.volume")],
    # The volume write, on the wrong node: the output's level is set instead.
    "m4-sets-the-sink": [(Q, "audioSource.audio.volume = Math.max(0, Math.min(1, level))", "audioSink.audio.volume = Math.max(0, Math.min(1, level))")],
    # The slider's value read from the output instead of the source (the smoke sets the sink to 50%).
    "m6-slider-reads-sink": [(Q, "value: volumeSlider.ready ? volumeSlider.node.audio.volume : 0", "value: volumeSlider.ready ? root.audioSink.audio.volume : 0")],
    # The tracker without the source: its audio is never bound.
    "m7-source-untracked": [(Q, "[root.audioSink, root.audioSource].filter(node => !!node)", "[root.audioSink].filter(node => !!node)")],
    # Each control's own disabled state, the other kept right.
    "m8-mute-always-enabled": [(Q, "width: 96; implicitHeight: 44; variant: \"quiet\"; enabled: root.micAvailable", "width: 96; implicitHeight: 44; variant: \"quiet\"; enabled: true")],
    "m9-slider-always-enabled": [(Q, "        enabled: ready\n", "        enabled: true\n")],
    # The no-source state: a microphone is "available" whenever the output is, so the row keeps its last words and controls.
    "m5-always-a-microphone": [(Q, "readonly property bool micAvailable: !!(audioSource && audioSource.audio)",
                                "readonly property bool micAvailable: !!(audioSource && audioSource.audio) || audioAvailable")],
}


def main(checkout, out):
    for name, edits in NEUTRALISED.items():
        target = os.path.join(out, name)
        shutil.copytree(checkout, target, ignore=shutil.ignore_patterns(".git"))
        for path, before, after in edits:
            file = os.path.join(target, path)
            text = open(file).read()
            if text.count(before) != 1:
                sys.exit(f"{name}: {before[:60]!r} matches {text.count(before)} times in {path}")
            open(file, "w").write(text.replace(before, after))
    print(f"{len(NEUTRALISED)} neutralised copies in {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
