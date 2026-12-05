// Test-only: the way out of a lock whose client died, with no password (docs/engineering/ADR-0015-flow-lock.md). Niri lets a
// new client take over a session lock whose client died ("replacing existing dead lock"); this one does, then unlocks at once.
// tests/niri_flow_lock_smoke.py runs it after stopping its own supervisor and lock by their PIDs:
//     QS_DISABLE_CRASH_HANDLER=1 quickshell -p tests/flow_lock_escape.qml
// Exit 0: it locked and unlocked. Exit 2: no lock within 8 s (a live client holds it: stop that one first).
import QtQuick
import Quickshell
import Quickshell.Wayland

ShellRoot {
    WlSessionLock {
        locked: true
        onSecureChanged: if (secure) { locked = false; done.start() }
        WlSessionLockSurface { color: "black" }
    }
    // Let the unlock request reach the compositor before the process ends.
    Timer { id: done; interval: 400; onTriggered: Qt.exit(0) }
    Timer { interval: 8000; running: true; onTriggered: Qt.exit(2) }
}
