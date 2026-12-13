"""The appearance and accent choice (ADR-0024) on the installed shell, in the guest: clicks, a check, screenshots.

Run inside the Niri session under the screen lock, from the checkout's root, with the installed shell running
(``/etc/flow/shell.qml``, the one that writes the user's settings and links Niri's colours):

- ``check``: prints, as JSON, the appearance and accent as the shell holds and draws them, what
  ``floe-appearance.ini`` says, where Niri's colour link points, GNOME's two keys and what the portal tells apps.
  ``check EXPECT_LIGHT EXPECT_ACCENT`` also fails unless all of them agree with it (for a shell restart and a reboot).
- ``click``: opens Desk's settings and clicks a swatch and the Light choice with the pointer, then Quick settings'
  Dark mode switch, checking each one reached the shell, the file, Niri's link and the portal.
- ``shots OUT_DIR``: every accent in Dark and Light on the Island, Quick settings, Desk, its settings, the Overview,
  Search and the in-use capsule (a recording from a virtual source of its own, pw-loopback's), at 1440x900, the
  MacBook Air's size.

``click`` and ``shots`` put back the user's appearance and accent, and ``shots`` the output's mode, however they end.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pointer import Pointer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SHELL = "/etc/flow/shell.qml"
OUTPUT = "Virtual-1"
ACCENTS = [line.split("\t")[0] for line in (ROOT / "design/generated/accents.tsv").read_text().splitlines()]
GNOME = dict(line.split("\t") for line in (ROOT / "design/generated/accents.tsv").read_text().splitlines())
SETTINGS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "floe-appearance.ini"
LINK = Path.home() / ".config/flow/niri-appearance.kdl"
MIC = "flow-accent-mic"
TOKENS = json.loads((ROOT / "design/tokens/floe.tokens.json").read_text())


def ipc(*args):
    return subprocess.run(["quickshell", "ipc", "-p", SHELL, "call", "desk", *map(str, args)], text=True,
                          capture_output=True, timeout=10).stdout.strip()


def dconf(key):
    return subprocess.run(["dconf", "read", f"/org/gnome/desktop/interface/{key}"], text=True, capture_output=True,
                          timeout=10).stdout.strip()


def portal():
    """org.freedesktop.appearance as the portal answers apps: color-scheme (1 dark, 2 light) and accent-color."""
    out = subprocess.run(["busctl", "--user", "--json=short", "call", "org.freedesktop.portal.Desktop",
                          "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings", "ReadAll", "as", "1",
                          "org.freedesktop.appearance"], text=True, capture_output=True, timeout=10).stdout
    try:
        found = json.loads(out)["data"][0]["org.freedesktop.appearance"]
    except (ValueError, KeyError, IndexError):
        return {}
    return {"color-scheme": found.get("color-scheme", {}).get("data"),
            "accent-color": [round(x, 3) for x in found.get("accent-color", {}).get("data", [])]}


def state():
    try:
        shell = json.loads(ipc("appearance"))
    except ValueError:
        shell = {}
    text = SETTINGS.read_text() if SETTINGS.exists() else ""
    return {"shell": shell,
            "file": {line.split("=", 1)[0]: line.split("=", 1)[1] for line in text.splitlines()
                     if line.startswith(("lightMode=", "accent="))},
            "niri_link": os.readlink(LINK) if LINK.is_symlink() else None,
            "dconf": {"color-scheme": dconf("color-scheme"), "accent-color": dconf("accent-color")},
            "portal": portal()}


def agrees(found, light, accent):
    """What is wrong with ``found`` (a state()) for this choice, or []."""
    wrong = []
    mode = "light" if light else "dark"
    if found["shell"].get("light") is not light or found["shell"].get("shown") != accent:
        wrong.append(f"the shell holds {found['shell']}")
    colour = TOKENS["accent"][accent][mode]["accent"]["$value"].lower()
    if (found["shell"].get("accent_color"), found["shell"].get("focus")) != (colour, colour):
        wrong.append(f"the shell draws accent {found['shell'].get('accent_color')} and focus {found['shell'].get('focus')}, not {colour}")
    if found["file"].get("lightMode") != ("true" if light else "false") or found["file"].get("accent", ACCENTS[0]) != accent:
        wrong.append(f"the file says {found['file']}")
    niri = f"/etc/flow/niri-{mode}.kdl" if accent == ACCENTS[0] else f"/etc/flow/niri-{mode}-{accent}.kdl"
    if found["niri_link"] != niri:
        wrong.append(f"Niri's link is {found['niri_link']}, not {niri}")
    if found["dconf"] != {"color-scheme": f"'prefer-{mode}'", "accent-color": f"'{GNOME[accent]}'"}:
        wrong.append(f"GNOME's keys are {found['dconf']}")
    if found["portal"].get("color-scheme") != (2 if light else 1):
        wrong.append(f"the portal tells apps {found['portal']}")
    return wrong


def settle(light, accent, timeout=5):
    """Waits until the shell, the file, Niri's link, GNOME's keys and the portal all say this choice."""
    end = time.monotonic() + timeout
    while True:
        found = state()
        wrong = agrees(found, light, accent)
        if not wrong or time.monotonic() > end:
            return wrong
        time.sleep(0.2)


class Restore:
    """Puts back the user's appearance and accent through the shell, however the run ends."""
    def __enter__(self):
        shell = json.loads(ipc("appearance"))
        self.light, self.accent = shell["light"], shell["accent"] if shell["accent"] in ACCENTS else ACCENTS[0]
        return self

    def __exit__(self, *exc):
        ipc("leave")
        ipc("set_appearance", "true" if self.light else "false", self.accent)


def click():
    failures = []
    pointer = Pointer(allow_installed_shell=True)
    with Restore():
        ipc("set_appearance", "false", ACCENTS[0])
        failures += [f"start: {w}" for w in settle(False, ACCENTS[0])]
        ipc("settings")
        time.sleep(1)
        for name in ("accent_swatch:aurora", "appearance:light"):
            # Desk opens its settings scrolled to their end on a short screen, where the home area covers the last
            # rows: a few wheel notches over the middle bring the choice up, as a user would.
            for _ in range(8):
                target = json.loads(ipc("pointer_target", name) or "null")
                if not target or target["rect"][1] + target["rect"][3] < target["screen"][3] - 120:
                    break
                pointer.scroll((target["screen"][2] // 2, target["screen"][3] // 2), 2)
                time.sleep(0.4)
            try:
                at = pointer.hover(lambda: json.loads(ipc("pointer_target", name) or "null"), name)
            except RuntimeError as error:
                failures.append(str(error))
                continue
            pointer.click(at)
            time.sleep(0.5)
        failures += [f"after the clicks in Settings: {w}" for w in settle(True, "aurora")]
        ipc("leave")
        ipc("quick_open")
        time.sleep(1)
        try:
            pointer.click(pointer.hover(lambda: json.loads(ipc("pointer_target", "quick_dark") or "null"), "quick_dark"))
            failures += [f"after Quick settings' switch: {w}" for w in settle(False, "aurora")]
        except RuntimeError as error:
            failures.append(str(error))
        ipc("quick")
        pointer.park()
    print(json.dumps({"click": "passed" if not failures else "failed", "failures": failures}, indent=1))
    return 1 if failures else 0


def in_use():
    try:
        return json.loads(ipc("in_use"))
    except ValueError:
        return {}


def wait_for(test, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.2)
    return False


def niri(*args):
    subprocess.run(["niri", "msg", *args], check=True, timeout=10, stdout=subprocess.DEVNULL)


def shots(out):
    out.mkdir(parents=True, exist_ok=True)
    outputs = json.loads(subprocess.check_output(["niri", "msg", "-j", "outputs"], text=True, timeout=10))
    current = outputs[OUTPUT]["modes"][outputs[OUTPUT]["current_mode"]]
    mode0 = f"{current['width']}x{current['height']}@{current['refresh_rate'] / 1000:.3f}"
    failures = []
    shot = lambda name: subprocess.run(["grim", "-o", OUTPUT, str(out / f"{name}.png")], check=True, timeout=30)  # noqa: E731
    key = lambda *keys: subprocess.run(["wtype", *[p for k in keys for p in ("-k", k)]], check=True, timeout=10)  # noqa: E731
    # A microphone of the run's own: the capsule shows while something records from it.
    source = subprocess.Popen(["pw-loopback", "--capture-props", f"media.class=Audio/Sink node.name={MIC}-in",
                               "--playback-props", f"media.class=Audio/Source node.name={MIC}"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        niri("output", OUTPUT, "custom-mode", "1440x900@60")
        time.sleep(1.5)
        with Restore():
            for accent in ACCENTS:
                for light in (False, True):
                    mode = "light" if light else "dark"
                    ipc("set_appearance", "true" if light else "false", accent)
                    failures += [f"{accent}/{mode}: {w}" for w in settle(light, accent)]
                    time.sleep(0.4)
                    name = f"{accent}-{mode}"

                    def surface(opens, label, closes, wait=0.8):
                        for call in opens:
                            call() if callable(call) else ipc(call)
                            time.sleep(wait)
                        shot(f"{name}-{label}")
                        for call in closes:
                            call() if callable(call) else ipc(call)
                            time.sleep(0.4)

                    surface(["island"], "island", ["island"])
                    surface(["quick_open"], "quick", ["quick"])
                    surface(["toggle"], "desk", [], wait=1)
                    surface(["settings"], "settings", ["leave"], wait=1)
                    surface(["overview"], "overview", ["overview_close"], wait=1)
                    # Search with a query, so a row is chosen: its focus ring is the accent.
                    surface(["search", lambda: subprocess.run(["wtype", "fi"], check=True, timeout=10)], "search",
                            [lambda: key("Escape"), lambda: key("Escape")])
                    record = subprocess.Popen(["pw-record", "--target", MIC, "/dev/null"], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL)
                    try:
                        if not wait_for(lambda: in_use().get("capsules")):
                            failures.append(f"{name}: no capsule while recording ({in_use()})")
                        time.sleep(0.5)
                        shot(f"{name}-capsule")
                    finally:
                        record.terminate()
                        record.wait(timeout=5)
                    wait_for(lambda: not in_use().get("kinds"))
    finally:
        niri("output", OUTPUT, "mode", mode0)
        source.terminate()
        source.wait(timeout=5)
    print(json.dumps({"shots": len(list(out.glob("*.png"))), "failures": failures}, indent=1))
    return 1 if failures else 0


def main(argv):
    if argv[:1] == ["check"]:
        found = state()
        print(json.dumps(found, indent=1))
        if len(argv) == 3:
            wrong = agrees(found, argv[1] == "true", argv[2])
            print(json.dumps({"check": "passed" if not wrong else "failed", "wrong": wrong}, indent=1))
            return 1 if wrong else 0
        return 0
    if argv[:1] == ["click"]:
        return click()
    if argv[:1] == ["shots"] and len(argv) == 2:
        return shots(Path(argv[1]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
