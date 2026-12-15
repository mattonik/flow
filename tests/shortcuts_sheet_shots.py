#!/usr/bin/env python3
"""The keyboard shortcuts sheet on the installed system: checks it by keyboard and takes its screenshots.

Run in the guest under /tmp/floe-screen.lock, in the session's environment (NIRI_SOCKET, WAYLAND_DISPLAY), with the
branch's build installed and ``wtype`` and ``grim`` on PATH: ``python3 tests/shortcuts_sheet_shots.py OUT_DIR``.
Chords and keys go through a real keyboard (tests/uinput.py), so Super+Shift+/ is Niri's bind, not the IPC; text
goes through wtype. Checked, through the shell's ``shortcuts_view``
and ``surfaces`` calls:
- Super+Shift+/ opens the sheet with every shortcut listed and the filter holding the keys;
- Down and Page Down move the current row and scroll the list; Up back to the first row scrolls back to the top;
- typing filters ("resize": the two resizing rows; "shift+enter": the Search row, whose detail line names it), and a
  query that matches nothing says so;
- Tab goes to Close and back to the filter; Escape closes the sheet;
- typing makes the first match current again;
- Desk's Shortcuts way on, clicked, opens the sheet over Desk with the keys; Escape leaves Desk, which has the keys
  back (Escape again closes it); Overview's Shortcuts, clicked, opens the sheet in Overview's place;
- Super+K while the sheet is open closes it and opens Search; Super+Shift+/ again closes the sheet;
- Super+B's Island (it takes the keyboard) closes the sheet, and the sheet closes it.
With ``--no-shell``, the installed shell is stopped for a moment and Super+Shift+/ shows Niri's hotkey overlay instead
(a screenshot only: Niri says nothing of its overlay). Screenshots in both appearances; the user's appearance and accent are put back however the run ends.
"""

import itertools
import json
from pathlib import Path
import subprocess
import sys
import time

from pointer import Pointer
from uinput import Devices

SHELL = "/etc/flow/shell.qml"
primer = itertools.cycle(["Shift_L", "Control_L"])


def ipc(*call):
    return subprocess.run(["quickshell", "ipc", "-p", SHELL, "call", "desk", *call], text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.strip()


def view():
    try:
        return json.loads(ipc("shortcuts_view") or "")
    except ValueError:
        return None


def text(*args):
    """A lone modifier first, Shift and Control in turn: Niri does not resend a virtual keymap equal to the last one
    (tests/niri_search_smoke.py)."""
    subprocess.run(["wtype", "-k", next(primer), *args], check=True, timeout=10)
    time.sleep(0.4)


def wait_for(test, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if (value := test()):
            return value
        time.sleep(0.2)
    return None


def main():
    out = Path([arg for arg in sys.argv[1:] if not arg.startswith("--")][0])
    out.mkdir(parents=True, exist_ok=True)
    output = json.loads(subprocess.check_output(["niri", "msg", "-j", "focused-output"], text=True, timeout=10))["name"]
    shot = lambda name: subprocess.run(["grim", "-o", output, str(out / f"{name}.png")], check=True, timeout=30)  # noqa: E731
    failures, steps = [], []

    def check(ok, said):
        (steps if ok else failures).append(said)

    devices = Devices()

    def keys(*names):
        devices.keys(*names)
        time.sleep(0.4)

    super_slash = ["super", "leftshift", "slash"]
    if not wait_for(view, timeout=30):
        raise SystemExit("The installed shell has no shortcuts_view: is the branch's build running?")
    appearance = json.loads(ipc("appearance"))
    try:
        for light in (False, True):
            mode = "light" if light else "dark"
            ipc("set_appearance", "true" if light else "false", appearance["accent"])
            time.sleep(1)
            keys(*super_slash)
            opened = wait_for(lambda: (v := view()) and v["open"] and v)
            check(bool(opened), f"{mode}: Super+Shift+/ opened the sheet")
            if not opened:
                continue
            time.sleep(0.6)   # the filter takes the keyboard when the sheet maps
            opened = view()
            check(opened["filter_focused"], f"{mode}: the filter has the keys on open")
            check(len(opened["rows"]) >= 20 and opened["rows"][0]["section"] == "Spaces and apps",
                  f"{mode}: every shortcut listed, Spaces and apps first ({len(opened['rows'])} rows)")
            shot(f"{mode}-open")
            if not light:
                keys("down")
                keys("down")
                check(view()["index"] == 2, f"Down twice made the third row current ({view()['index']})")
                keys("pagedown")
                moved = view()
                check(moved["index"] > 2 and moved["scroll"] > 0, f"Page Down moved on and scrolled ({moved['index']}, {moved['scroll']})")
                for _ in range(3):
                    keys("pagedown")
                shot(f"{mode}-scrolled")
                last = view()
                check(last["index"] == len(last["rows"]) - 1, f"Page Down stops at the last row ({last['index']})")
                for _ in range(len(last["rows"])):
                    devices.keys("up")
                time.sleep(0.4)
                top = view()
                check(top["index"] == 0 and top["scroll"] == 0, f"Up to the first row scrolled to the top ({top['index']}, {top['scroll']})")
            keys("down")
            keys("down")
            text("resize")
            filtered = view()
            check(filtered["index"] == 0, f"{mode}: typing made the first match current again ({filtered['index']})")
            check(filtered["query"] == "resize" and [r["title"] for r in filtered["rows"]] == ["Narrower or wider", "Shorter or taller"],
                  f"{mode}: typing resize left the two resizing rows ({[r['title'] for r in filtered['rows']]})")
            shot(f"{mode}-filtered")
            if not light:
                for _ in range(len("resize")):
                    devices.keys("backspace")
                # Search's own Shift+Enter is no bind of Niri's: the Search row's detail line names it.
                text("shift+enter")
                check([r["title"] for r in view()["rows"]] == ["Search"],
                      f"typing shift+enter left the Search row ({[r['title'] for r in view()['rows']]})")
                shot(f"{mode}-search-row")
                for _ in range(len("shift+enter")):
                    devices.keys("backspace")
                text("super+shift")
                chord = view()
                check([r["title"] for r in chord["rows"]] == ["Move the app left or right in the row", "On-screen keyboard",
                                                              "Keyboard shortcuts", "Shorter or taller", "Log out"],
                      f"typing super+shift left the Super+Shift shortcuts ({[r['title'] for r in chord['rows']]})")
                text("zzz")
                check(view()["rows"] == [], "a query that matches nothing lists nothing")
                shot(f"{mode}-nothing")
                keys("tab")
                check(view()["close_focused"], "Tab went to Close")
                shot(f"{mode}-tab-close")
                keys("tab")
                check(view()["filter_focused"], "Tab again went back to the filter")
            keys("esc")
            check(wait_for(lambda: not view()["open"]), f"{mode}: Escape closed the sheet")

        # Desk's Shortcuts way on, clicked: the sheet opens over Desk, with the keys; Escape closes it, and Desk has the
        # keys back, so Escape again closes Desk.
        ipc("set_appearance", "false", appearance["accent"])
        pointer = Pointer(allow_installed_shell=True)
        target = lambda name: json.loads(ipc("pointer_target", name) or "null")  # noqa: E731
        keys("super", "h")
        wait_for(lambda: ipc("desk_state") == "open")
        time.sleep(1)
        pointer.click(pointer.hover(lambda: target("desk_shortcuts"), "Desk's Shortcuts"))
        over = wait_for(lambda: (s := json.loads(ipc("surfaces"))) and s["shortcuts"] and s)
        check(bool(over) and over["desk"], "Desk's Shortcuts, clicked, opened the sheet over Desk, which stayed")
        time.sleep(0.8)
        check(view()["filter_focused"], "the sheet over Desk has the keys")
        pointer.park()
        shot("dark-over-desk")
        keys("esc")
        after = wait_for(lambda: (s := json.loads(ipc("surfaces"))) and not s["shortcuts"] and s)
        check(bool(after) and after["desk"], "Escape closed the sheet and left Desk")
        keys("esc")
        check(bool(wait_for(lambda: ipc("desk_state") == "closed")), "Escape again closed Desk: it had the keys back")

        # Overview's Shortcuts, clicked: the sheet, in Overview's place.
        keys("super", "o")
        wait_for(lambda: json.loads(ipc("surfaces"))["overview"])
        time.sleep(1)
        pointer.click(pointer.hover(lambda: target("overview_shortcuts"), "Overview's Shortcuts"))
        swapped = wait_for(lambda: (s := json.loads(ipc("surfaces"))) and s["shortcuts"] and s)
        check(bool(swapped) and not swapped["overview"], "Overview's Shortcuts, clicked, closed Overview and opened the sheet")
        pointer.park()
        keys("esc")
        wait_for(lambda: not view()["open"])

        # One surface at a time: Super+K while the sheet is open is Search; the chord again closes the sheet.
        keys(*super_slash)
        wait_for(lambda: view()["open"])
        keys("super", "k")
        swapped = wait_for(lambda: (s := json.loads(ipc("surfaces"))) and s["search"] and s)
        check(bool(swapped) and not swapped["shortcuts"], "Super+K closed the sheet and opened Search")
        keys("esc")
        wait_for(lambda: ipc("search_state") == "closed")
        keys(*super_slash)
        wait_for(lambda: view()["open"])
        keys(*super_slash)
        check(bool(wait_for(lambda: not view()["open"])), "Super+Shift+/ again closed the sheet")
        # Super+B's Island takes the keyboard: it closes the sheet, and the sheet opening closes it.
        keys(*super_slash)
        wait_for(lambda: view()["open"])
        keys("super", "b")
        island = wait_for(lambda: json.loads(ipc("island_state"))["open"] and not view()["open"])
        check(bool(island), "Super+B closed the sheet and opened the Island")
        keys(*super_slash)
        check(bool(wait_for(lambda: view()["open"] and not json.loads(ipc("island_state"))["asked_open"])),
              "Super+Shift+/ closed the Island and opened the sheet")
        keys("esc")
        wait_for(lambda: not view()["open"])

        # No shell: Super+Shift+/ still shows the keys, in Niri's hotkey overlay (flow-shortcuts-ask).
        if "--no-shell" in sys.argv:
            subprocess.run(["systemctl", "--user", "stop", "flow-shell"], check=True, timeout=30)
            try:
                time.sleep(1)
                keys(*super_slash)
                time.sleep(2.5)
                shot("no-shell-niri-overlay")
                keys("esc")
            finally:
                subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=True, timeout=30)
            check(bool(wait_for(view, timeout=30)), "the shell came back after the no-shell check")
    finally:
        ipc("set_appearance", "true" if appearance["light"] else "false", appearance["accent"])
        if view() and view()["open"]:
            ipc("shortcuts")
        devices.close()
    for step in steps:
        print("ok  ", step)
    for failure in failures:
        print("FAIL", failure)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
