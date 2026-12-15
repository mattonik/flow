#!/usr/bin/env python3
"""The demo film's takes, recorded live in the guest (docs/demo-film-v3.md).

Runs in the guest as the user, from the film's work folder, which also holds copies of tests/uinput.py,
tests/pointer.py, tests/niri_reboot_pins_smoke.py and tests/niri_trial_apps_smoke.py. ``record.sh`` on the host runs
the phases under the screen lock:

- ``prepare RUN``: as the trial apps smoke's prepare (it backs up the real Flow state and settings, and moves the apps'
  folders and the login keyring aside), then the film's places: the design stand-in (Firefox in a profile of its own),
  the browser (Firefox) on a made-up article, and the Chat, Assistant and Messages stand-ins (Chromium ``--app``
  windows) as a pinned side-by-side Group, all opened from desktop entries of the film's own, the pages served by the
  user unit floe-film-pages. A virtual microphone for the call. The output at the film's mode and scale.
- ``take NAME RUN``: one shot, recorded by wf-recorder into ``RUN/takes/NAME.mkv``, with ``NAME.json`` beside it: the
  keys and gestures, by their time from the recording's start, for the edit's keycaps.
- ``look RUN NAME``: a still of the screen now, for rehearsals.
- ``restart RUN``: shot 12's first half: Search's Restart, recorded until the guest goes down. A user unit records
  from the next login (``restart-login``), so the places' return is on film.
- ``after-restart RUN``: shot 12's second half, once the guest is back: waits for recovery, jumps to place 1, stops
  the login recording.
- ``put-back RUN``: the trial smoke's put-back (the real state, settings, folders and keyring back), and the film's
  own: its entries, units, the microphone, the appearance and the output's mode.

With ``FILM_APPS=real`` the places are the trial's own apps (Figma, Firefox, Teams, ChatGPT), and Google Chat in
place of Google Messages, which pairs only with an Android phone: the user sends shot 09's message from Google Chat on
their iPhone. The user has signed them in, on a guest whose network shows the real pages. ``add-chat RUN`` writes
Chat's entry, as the trial writes its web apps' (modules/flow.nix), before the user signs in; prepare moves nothing
aside and takes that entry into the run's record, so put-back removes it. Shots 09 and 10 wait for the user's message
and call (a ``CUE`` line on stderr), and put-back closes the apps and leaves their folders and the keyring as they are.

wf-recorder runs without damage tracking (``-D``): Niri reports a screencopy with damage as a cast, which Floe's
in-use sign shows (ADR-0023), and the film would show the sign in every shot. Without it the recorder copies whole
frames, which Niri does not report (``session/in_use.py`` counts the casts Niri reports).
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import niri_reboot_pins_smoke as base  # noqa: E402
import niri_trial_apps_smoke as trial  # noqa: E402
from niri_reboot_pins_smoke import Failed, check, wait_for, niri, read, ipc  # noqa: E402

PORT = 8040
HOSTS = {"design": "127.0.0.6", "article": "127.0.0.5", "chat": "127.0.0.2", "assistant": "127.0.0.3",
         "messages": "127.0.0.4"}
APPS = {"design": "floe-film-design", "browser": "firefox", "chat": "chrome-127.0.0.2__chat_-Default",
        "assistant": "chrome-127.0.0.3__assistant_-Default", "messages": "chrome-127.0.0.4__messages_-Default"}
TITLES = {"design": "Design", "chat": "Chat", "assistant": "Assistant", "messages": "Messages"}
GROUP = ["chat", "assistant", "messages"]
COLUMNS = [["design"], ["browser"], ["chat"], ["assistant"], ["messages"]]
GROUP_LABEL = "Talk"
OUTPUT = os.environ.get("FILM_OUTPUT", "Virtual-1")
MODE = os.environ.get("FILM_MODE", "2560x1440@60")
SCALE = os.environ.get("FILM_SCALE", "1.5")
RATE = os.environ.get("FILM_RATE", "60")
ARTICLE = ("Field notes", None)  # the browser's page: its title's start, and its address (None: the stand-in's)

# FILM_APPS=real: the trial's own apps (ADR-0022), which the user has signed in, on a guest whose network shows the
# real pages. Nothing is moved aside, nothing stands in; the message and the call are the user's, live, on cue.
REAL = os.environ.get("FILM_APPS") == "real"
if REAL:
    APPS = {"design": "flow-figma", "browser": "firefox", "chat": "chrome-teams.microsoft.com__-Default",
            "assistant": "chrome-chatgpt.com__-Default", "messages": "chrome-chat.google.com__-Default"}
    # In Reader View: the guest's Firefox draws Wikipedia's icons (CSS masks) as black squares.
    ARTICLE = ("Tiling window manager", "about:reader?url=https://en.wikipedia.org/wiki/Tiling_window_manager")
CHAT = ("Google Chat", "https://chat.google.com/")  # real: the messages place's app, the film's own entry
DESIGN_URL = os.environ.get("FILM_DESIGN_URL")  # real: the Figma file the design place opens on
WAIT = float(os.environ.get("FILM_WAIT", "180"))  # real: how long a take waits for the user's message or call
UNITS = Path.home() / ".config/systemd/user"
APPEARANCE = [Path.home() / ".config/floe-appearance.ini"]
TOOLS = HERE / "roots"

# The trial smoke's helpers, on the film's apps.
trial.APPS, trial.NAMES = APPS, {app: name for name, app in APPS.items()}
trial.GROUP, trial.COLUMNS = GROUP, COLUMNS


def url(app):
    return f"http://{HOSTS[app]}:{PORT}/{app}/"


def page(app, do, **params):
    with urlopen(f"http://{HOSTS[app]}:{PORT}/command?" + urlencode({"app": app, "do": do, **params}), timeout=10) as r:
        return json.load(r)


def said(app, event):
    with urlopen(f"http://{HOSTS[app]}:{PORT}/said?" + urlencode({"app": app, "event": event}), timeout=10) as r:
        return json.load(r)


def tool(name):
    found = sorted(TOOLS.glob(f"*/bin/{name}"))
    if not found:
        raise Failed(f"{name} is not under {TOOLS} (record.sh builds it)")
    return str(found[0])


def chromium():
    """The installed Chromium, with the trial's flags: the command of the installed Teams entry (ADR-0022)."""
    entry = trial.installed_entry("chrome-teams.microsoft.com__-Default")
    if not entry:
        raise Failed("No installed Teams entry: the trial's apps are off")
    return re.search(r"^Exec=(\S+)", entry.read_text(), re.M).group(1)


def firefox():
    entry = trial.installed_entry("firefox")
    return re.search(r"^Exec=(\S+)", entry.read_text(), re.M).group(1)


# The output ------------------------------------------------------------------------------------------------------

def output():
    return read("outputs")[OUTPUT]


def film_output():
    niri("output", OUTPUT, "custom-mode", MODE)
    niri("output", OUTPUT, "scale", SCALE)
    want = [int(n) for n in MODE.split("@")[0].split("x")]
    wait_for(lambda: (lambda l: abs(l["width"] * l["scale"] - want[0]) <= 2
                      and abs(l["height"] * l["scale"] - want[1]) <= 2)(output()["logical"]), f"the output at {MODE}")
    time.sleep(1)


def usual_output():
    niri("output", OUTPUT, "scale", "1")
    preferred = next(m for m in output()["modes"] if m["is_preferred"])
    niri("output", OUTPUT, "mode", f"{preferred['width']}x{preferred['height']}@{preferred['refresh_rate'] / 1000:.3f}")


# Prepare ---------------------------------------------------------------------------------------------------------

def entry(app, name, command):
    path = base.applications() / f"{APPS[app]}.desktop"
    path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nComment={name}, a stand-in for the demo film\n"
                    f"Exec={command}\nIcon=applications-internet\nStartupWMClass={APPS[app]}\n")
    return str(path)


def unit(name, text):
    UNITS.mkdir(parents=True, exist_ok=True)
    path = UNITS / f"{name}.service"
    path.write_text(text)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, timeout=30)
    return str(path)


def chromium_profile():
    """Chromium's default profile, new (the trial smoke moved the real one aside), allowing the pages'
    notifications and microphone and asking nothing at first start."""
    profile = Path.home() / ".config/chromium"
    (profile / "Default").mkdir(parents=True)
    origins = {f"http://{HOSTS[a]}:{PORT},*": {"setting": 1} for a in GROUP}
    (profile / "Default" / "Preferences").write_text(json.dumps({
        "profile": {"content_settings": {"exceptions": {"notifications": origins, "media_stream_mic": origins}}},
        "browser": {"has_seen_welcome_page": True, "check_default_browser": False}}))
    (profile / "First Run").touch()


FIREFOX_PREFS = {"browser.startup.page": 3, "browser.aboutwelcome.enabled": False,
                 "trailhead.firstrun.didSeeAboutWelcome": True, "browser.startup.homepage_override.mstone": "ignore",
                 "browser.shell.checkDefaultBrowser": False, "datareporting.policy.firstRunURL": "",
                 "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
                 "toolkit.telemetry.reportingpolicy.firstRun": False, "browser.tabs.warnOnClose": False,
                 "browser.toolbars.bookmarks.visibility": "never", "sidebar.revamp": False,
                 "browser.newtabpage.activity-stream.feeds.topsites": False,
                 "signon.rememberSignons": False, "extensions.pocket.enabled": False}


def user_js(profile, home=None):
    """The film's preferences; ``home`` is what a first start opens (Firefox then reopens its tabs at each start)."""
    profile.mkdir(parents=True, exist_ok=True)
    prefs = dict(FIREFOX_PREFS, **({"browser.startup.homepage": home} if home else {}))
    (profile / "user.js").write_text("".join(f'user_pref("{k}", {json.dumps(v)});\n' for k, v in prefs.items()))


def open_browser():
    """Firefox's own entry, as the browser place is (ADR-0022). Its first start makes its default profile with
    the welcome page; the film's preferences go into that profile, its session is cleared, and it opens the article.
    With the real apps the profile is the user's: Firefox reopens its tabs, and opens the article only if they
    do not show it already (a second prepare would add a second copy)."""
    title, address = ARTICLE
    shown = lambda: (lambda w: len(w) == 1 and w[0]["title"].startswith(title))(  # noqa: E731
        [w for w in read("windows") if w["app_id"] == "firefox"])
    if REAL:
        base.launch(base.desktop_file(APPS["browser"]))
        wait_for(lambda: any(w["app_id"] == "firefox" for w in read("windows")), "Firefox's window", timeout=60)
        try:
            wait_for(shown, "the article, restored", timeout=8)
        except Failed:
            launch_with(APPS["browser"], address)
            wait_for(shown, "the article, alone, in Firefox", timeout=60)
        return
    base.launch(base.desktop_file("firefox"))
    wait_for(lambda: any(w["app_id"] == "firefox" for w in read("windows")), "Firefox's first window", timeout=60)
    time.sleep(4)
    for w in read("windows"):
        if w["app_id"] == "firefox":
            niri("action", "close-window", "--id", w["id"])
    wait_for(lambda: not any(w["app_id"] == "firefox" for w in read("windows")) and not trial.app_processes(),
             "Firefox to quit", timeout=30)
    profiles = trial.browser_profiles()
    if len(profiles) != 1:
        raise Failed(f"Firefox made {len(profiles)} profiles: {profiles}")
    user_js(profiles[0])
    for name in ("sessionstore.jsonlz4", "sessionstore-backups"):
        path = profiles[0] / name
        shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
    launch_with("firefox", url("article"))
    wait_for(lambda: (lambda w: w and w[0]["title"].startswith(title))(
        [w for w in read("windows") if w["app_id"] == "firefox"]), "the article in Firefox", timeout=60)


def launch_with(app, address):
    """An app's desktop entry, opened on ``address`` (gio passes it to the entry's %u), or plainly without one."""
    if not address:
        return base.launch(base.desktop_file(app))
    subprocess.run(["systemd-run", "--user", "--scope", "--collect", "--quiet", "--", base.gio(), "launch",
                    str(base.desktop_file(app)), address], check=True, timeout=30,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def node_exists(name):
    nodes = subprocess.run(["pw-cli", "ls", "Node"], text=True, stdout=subprocess.PIPE, timeout=20).stdout
    return f'node.name = "{name}"' in nodes


def microphone():
    """A virtual microphone and speakers for the call: nothing else is plugged in, and Teams lists no device while
    the only sink is WirePlumber's Dummy Output. ``object.linger`` keeps them after pw-cli, which prints nothing on
    some versions: they are found by their names."""
    for name, description, media, position in (("floe-film-mic", "Film microphone", "Audio/Source/Virtual", "MONO"),
                                               ("floe-film-speakers", "Film speakers", "Audio/Sink", "FL FR")):
        if not node_exists(name):
            subprocess.run(["pw-cli", "create-node", "adapter",
                            f"{{ factory.name=support.null-audio-sink node.name={name} "
                            f"node.description=\"{description}\" media.class={media} "
                            f"audio.position=[ {position} ] object.linger=true }}"],
                           stdout=subprocess.DEVNULL, timeout=20, check=True)
            wait_for(lambda: node_exists(name), f"the film's {description.lower()}", timeout=10)
    return ["floe-film-mic", "floe-film-speakers"]


def add_chat():
    """Google Chat's entry, as modules/flow.nix's webApp writes the trial's, with the same Chromium: the user signs in
    through it, and the film's put-back removes it."""
    if not REAL:
        raise Failed("add-chat is for FILM_APPS=real")
    path = base.applications() / f"{APPS['messages']}.desktop"
    base.applications().mkdir(parents=True, exist_ok=True)
    name, address = CHAT
    path.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nComment={name} in Chromium, as an app, for the "
                    f"demo film\nExec={chromium()} --ozone-platform=wayland --app={address}\nIcon=internet-chat\n"
                    f"Categories=Network;Chat;\nStartupWMClass={APPS['messages']}\n")
    return {"result": "added", "entry": str(path)}


def prepare(run):
    # A second prepare would back up the film's state over the user's real one: put the first run back instead.
    if (run / "record.json").exists():
        raise Failed(f"{run} holds an earlier run: put it back first (put-back {run})")
    for app in APPS.values():
        path = base.applications() / f"{app}.desktop"
        if REAL and app == APPS["messages"] and not path.exists():
            raise Failed(f"No entry {path}: run add-chat, and sign in to Google Chat")
        elif REAL and app not in ("firefox", APPS["messages"]) and not trial.installed_entry(app):
            raise Failed(f"No installed entry for {app}: the trial's apps are off")
        if not REAL and app != "firefox" and path.exists():
            raise Failed(f"{path} exists already")
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"]).returncode:
        raise Failed("The installed shell must be running")
    if read("windows"):
        raise Failed("No window may be open")
    state, settings = base.state_folder(), base.settings_file()
    run.mkdir(parents=True, exist_ok=True)
    (run / "takes").mkdir(exist_ok=True)
    start = next(w for w in read("workspaces") if w["is_focused"])
    record = {"phase": "backing up", "run": str(run), "created": time.time(), "boot": base.boot_id(),
              "session": base.niri_session(), "state": str(state), "state_existed": state.exists(),
              "settings": str(settings), "settings_existed": settings.exists(), "entries": [], "units": [],
              "markers": sorted(p.name for p in base.runtime().glob("flow-recovery-*")),
              "start": [start["output"], start["idx"]], "aside": {}, "film": True, "real": REAL,
              "apps": APPS}
    base.write_record(run, record)
    base.stop_shell()
    backup = run / "backup"
    shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir()
    if state.exists():
        shutil.copytree(state, backup / "flow", symlinks=True)
    if settings.exists():
        shutil.copy2(settings, backup / "flow-settings.ini")
    for path in APPEARANCE:
        if path.exists():
            shutil.copy2(path, backup / path.name)
    for name in record["markers"]:
        shutil.copy2(base.runtime() / name, backup / name)
    aside = run / "aside"
    aside.mkdir()
    record["keyrings_existed"] = trial.KEYRINGS.exists()
    # The real apps keep their folders and the keyring: they hold the user's sign-ins.
    for index, path in enumerate([] if REAL else trial.APP_DIRS + trial.KEYRING_FILES):
        if path.exists():
            target = aside / str(index)
            path.rename(target)
            record["aside"][str(path)] = [str(target), target.stat().st_ino]
            base.write_record(run, record)
    record["phase"] = "backed up"
    base.write_record(run, record)

    for name in record["markers"]:
        (base.runtime() / name).unlink(missing_ok=True)
    shutil.rmtree(state, ignore_errors=True)
    state.mkdir(mode=0o700, parents=True)
    text = settings.read_text() if settings.exists() else "[General]\n"
    text = re.sub(r"(?m)^(autoRecovery|sessionRecovery|islandClock)=.*\n?", "", text)
    lines = "[General]\nautoRecovery=false\nsessionRecovery=true\n"
    text = text.replace("[General]\n", lines, 1) if "[General]\n" in text else lines + text
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(text)
    if REAL:
        record["entries"].append(str(base.applications() / f"{APPS['messages']}.desktop"))  # add-chat's
        record["microphone"] = microphone()  # Teams' call needs a microphone, and the guest has none
        base.write_record(run, record)
        return open_places(run, record)
    trial.KEYRINGS.mkdir(mode=0o700, parents=True, exist_ok=True)
    (trial.KEYRINGS / "login.keyring").write_text(trial.KEYRING)
    (trial.KEYRINGS / "login.keyring").chmod(0o600)
    (trial.KEYRINGS / "default").write_text("login")
    base.applications().mkdir(parents=True, exist_ok=True)

    # The film's apps and pages.
    design_profile = run / "design-firefox"
    user_js(design_profile, home=url("design"))
    record["entries"] += [
        entry("design", "Design", f"{firefox()} --name {APPS['design']} --profile {design_profile}"),
        *[entry(a, TITLES[a], f"{chromium()} --ozone-platform=wayland --app={url(a)}") for a in GROUP]]
    record["units"].append(unit("floe-film-pages", f"[Unit]\nDescription=The demo film's stand-in pages\n\n"
                                f"[Service]\nExecStart={sys.executable} -I {HERE / 'serve.py'} {HERE / 'pages'}\n\n"
                                "[Install]\nWantedBy=default.target\n"))
    subprocess.run(["systemctl", "--user", "enable", "--now", "floe-film-pages"], check=True, timeout=30)
    wait_for(lambda: subprocess.run(["curl", "-sf", url("design")], stdout=subprocess.DEVNULL).returncode == 0,
             "the pages", timeout=15)
    chromium_profile()
    record["microphone"] = microphone()
    base.write_record(run, record)
    return open_places(run, record)


def open_places(run, record):
    """The output at the film's mode, the shell, the five apps, and the places they make: design and the browser
    pinned, the three talking apps a pinned side-by-side Group."""
    film_output()
    subprocess.run(["systemctl", "--user", "start", "flow-shell"], check=True, timeout=60)
    base.wait_for_session(timeout=60)
    wait_for(lambda: (lambda r: r["setting"] and not r["paused"] and not r["working"])(base.recovery()),
             lambda: f"automatic recovery ready: {base.recovery()}", timeout=30)

    launch_with(APPS["design"], DESIGN_URL if REAL else None)
    wait_for(lambda: any(w["app_id"] == APPS["design"] for w in read("windows")), "the design window", timeout=60)
    if not REAL:
        wait_for(lambda: trial.window("design")["title"].startswith("Design"), "the design page", timeout=30)
    open_browser()
    for app in GROUP:
        base.launch(base.desktop_file(APPS[app]))
        wait_for(lambda: any(w["app_id"] == APPS[app] for w in read("windows")), f"the {app} window", timeout=60)
    if REAL:
        time.sleep(10)  # the signed-in pages load; a rehearsal's stills show whether they have
    else:
        for app in ("chat", "messages"):
            wait_for(lambda: said(app, "loaded"), f"the {app} page", timeout=30)
        check("prepare: the messages page may notify", said("messages", "loaded")[-1]["extra"] == "granted",
              json.dumps(said("messages", "loaded")))
    wait_for(lambda: trial.columns() == [[n] for n in APPS], lambda: f"the five apps in a row, have {trial.columns()}")
    check("prepare: no floating window (no keyring prompt)", not trial.floating(), str(trial.floating()))

    trial.focus("chat")
    base.spaces("stack")
    base.spaces("stack")
    wait_for(lambda: trial.columns() == [["design"], ["browser"], GROUP], lambda: f"stacked: {trial.columns()}")
    group_id = next(s["group_id"] for s in base.spaces("create-group")["spaces"] if s.get("group_id"))
    subprocess.run(["flow-recovery", "rename-group", group_id, GROUP_LABEL], check=True, timeout=60,
                   stdout=subprocess.DEVNULL)
    trial.focus("design")
    base.spaces("pin")
    trial.focus("browser")
    base.spaces("pin")
    base.spaces("pin-group", group_id)
    trial.focus("chat")
    base.spaces("group-layout", group_id)
    wait_for(lambda: trial.columns() == COLUMNS, lambda: f"the Group side by side: {trial.columns()}")
    base.spaces("member-wider", str(trial.window("chat")["id"]))
    trial.focus("design")
    base.spaces("refresh")
    wait_for(lambda: (base.state_folder() / "session.json").exists(), "the automatic save", timeout=90)
    record["group"] = group_id
    record["phase"] = "prepared"
    base.write_record(run, record)
    return {"result": "prepared", "columns": trial.columns(), "widths": trial.widths()}


# Takes -----------------------------------------------------------------------------------------------------------

class Take:
    """One recorded shot: wf-recorder on the output, and the keys and gestures by their time from its start."""

    def __init__(self, run, name):
        self.path = run / "takes" / f"{name}.mkv"
        self.events, self.process, self.start, self.shift = [], None, None, 0.0
        from uinput import Devices
        from pointer import Pointer
        self.devices = Devices()
        self.pointer = Pointer(allow_installed_shell=True)

    def __enter__(self):
        self.path.unlink(missing_ok=True)
        self.process = subprocess.Popen(
            [tool("wf-recorder"), "-o", OUTPUT, "-D", "-r", RATE, "-c", "libx264", "-p", "preset=ultrafast",
             "-p", "crf=14", "-x", "yuv420p", "-f", str(self.path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=open(self.path.with_suffix(".log"), "w"))
        self.start = time.monotonic()
        time.sleep(1.5)  # lead-in, for the edit's cut
        return self

    def __exit__(self, *exc):
        time.sleep(1.0)
        self.process.send_signal(signal.SIGINT)
        self.process.wait(timeout=60)
        self.devices.close()
        self.path.with_suffix(".json").write_text(json.dumps(
            {"events": self.events, "shift": round(self.shift, 3), "real": REAL}, indent=1))
        return False

    def now(self):
        return time.monotonic() - self.start

    def mark(self, label, length=1.0):
        self.events.append({"t": round(self.now(), 3), "label": label, "length": length})

    def live(self, what, ready, scripted_at):
        """Waits for the user's live event (``ready()`` true); the edit's cut moves by how much later it came
        than the stand-in's scripted one, at ``scripted_at`` seconds into the take."""
        print(f"CUE: {what} now (waiting up to {WAIT:.0f} s)", file=sys.stderr, flush=True)
        wait_for(ready, what, timeout=WAIT)
        self.shift = self.now() - scripted_at

    def keys(self, *names, label=None):
        self.mark(label or "+".join(n.title() for n in names))
        self.devices.keys(*names)

    def type(self, text, pause=0.12):
        for c in text:
            self.devices.keys(c)
            time.sleep(pause)

    def swipe(self, direction, label=None):
        """A three-finger swipe of 30 mm, eased over about 0.5 s. ``direction`` -1 or 1, as the fingers go."""
        self.mark(label or ("Swipe ←" if direction < 0 else "Swipe →"), 1.2)
        self.devices.swipe(3, direction * 1200, 0, steps=40, pause_ms=12)

    def glide(self, to, ms=700):
        """The pointer from where it is to ``to``, eased (cubic in and out), a frame every 16 ms."""
        x0, y0 = getattr(self, "at", to)
        steps = max(2, ms // 16)
        path = []
        for i in range(1, steps + 1):
            p = i / steps
            e = 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2
            path += [("wait", 16), ("move", round(x0 + (to[0] - x0) * e), round(y0 + (to[1] - y0) * e))]
        self.pointer.run(*path)
        self.at = to

    def drag(self, to, ms=900):
        self.pointer.run("down")
        self.glide(to, ms)
        self.pointer.run(("wait", 60), "up")

    def click(self):
        self.pointer.run(("wait", 60), ("click", "left"))


def find_colour(rgb, tolerance=8):
    """The centre of the pixels of colour ``rgb`` on the output now, in Niri's logical layout (grim's PPM)."""
    ppm = subprocess.run(["grim", "-t", "ppm", "-o", OUTPUT, "-"], stdout=subprocess.PIPE, check=True, timeout=30).stdout
    header, rest = [], ppm
    while len(header) < 4:
        token, rest = rest.split(maxsplit=1)
        header.append(token)
    width, height = int(header[1]), int(header[2])
    xs = ys = n = 0
    for y in range(0, height, 4):
        row = rest[y * width * 3:(y + 1) * width * 3]
        for x in range(0, width, 4):
            if all(abs(row[x * 3 + i] - rgb[i]) <= tolerance for i in range(3)):
                xs, ys, n = xs + x, ys + y, n + 1
    if not n:
        raise Failed(f"No pixel of {rgb} on screen")
    scale = output()["logical"]["scale"]
    return round(xs / n / scale), round(ys / n / scale)


def logical():
    o = output()["logical"]
    return o["width"], o["height"]


def place(digit):
    base.key(digit)
    time.sleep(1.2)


def shot(run, name):
    """The shots of docs/demo-film-v3.md, each from where the one before it leaves the screen."""
    w, h = logical()
    if name == "02-one-app" and REAL:
        place(1)
        with Take(run, name) as t:  # the user's Figma file: the pointer looks around it, and touches nothing
            t.at = (w // 2, h // 2 + 120)
            t.pointer.move(t.at)
            time.sleep(0.8)
            t.glide((w // 3, h // 3), 1200)
            time.sleep(1.2)
            t.glide((w // 2 + w // 5, h // 2 + h // 4), 1200)
            time.sleep(4.0)
    elif name == "02-one-app":
        place(1)
        moon = find_colour((0xF2, 0xE6, 0xC9))
        with Take(run, name) as t:
            t.at = (w // 2, h // 2 + 120)
            t.pointer.move(t.at)
            time.sleep(0.8)
            t.glide(moon, 900)
            time.sleep(0.3)
            t.drag((moon[0] - w // 14, moon[1] + h // 22), 1100)
            time.sleep(0.6)
            t.glide((w // 2 + w // 5, h // 2 + h // 4), 900)
            time.sleep(3.5)
    elif name == "03-island":
        with Take(run, name) as t:
            t.at = (w // 2 + w // 5, h // 2 + h // 4)
            t.pointer.move(t.at)
            time.sleep(1.2)
            t.mark("Pointer to the top edge", 1.6)
            t.glide((w // 2, 0), 900)
            time.sleep(2.6)
            t.glide((w // 2 + 60, 28), 500)
            time.sleep(1.6)
            t.glide((w // 2 + w // 6, h // 2), 800)
            time.sleep(2.0)
    elif name == "04-swipe":
        with Take(run, name) as t:
            time.sleep(1.0)
            t.swipe(-1)
            time.sleep(2.8)
            t.swipe(-1)
            time.sleep(3.0)
    elif name == "05-group":
        with Take(run, name) as t:
            t.at = (w // 2, h // 2)
            t.pointer.move(t.at)
            time.sleep(1.0)
            t.glide((w - w // 8, h // 2), 800)
            t.click()
            time.sleep(1.6)
            t.swipe(1)
            time.sleep(2.4)
            t.swipe(-1)
            time.sleep(3.0)
    elif name == "06-numbers":
        with Take(run, name) as t:
            time.sleep(1.0)
            for digit in (1, 3, 2):
                t.keys("super", str(digit))
                time.sleep(2.4)
    elif name == "07-overview":
        with Take(run, name) as t:
            time.sleep(0.8)
            t.keys("super", "o")
            time.sleep(2.6)
            t.keys("right", label="→")
            time.sleep(1.6)
            t.keys("enter", label="Enter")
            time.sleep(2.6)
    elif name == "08-desk":
        if os.environ.get("FILM_FROM"):
            place(int(os.environ["FILM_FROM"]))
        with Take(run, name) as t:
            time.sleep(0.8)
            t.keys("super", "o")
            time.sleep(1.4)
            t.keys("super", "o")
            time.sleep(2.6)
            # The Desk's search is a button: Super K opens Search over it. The design place is found by its
            # title: the stand-in's "Design", the user's Figma file's "Weekend - travel app - demo".
            t.keys("super", "k")
            time.sleep(1.0)
            word = "weekend" if REAL else "des"
            t.mark(f"Type “{word}”", 1.4)
            t.type(word)
            time.sleep(1.6)
            t.keys("enter", label="Enter")
            time.sleep(3.0)
    elif name == "09-message":
        place(1)
        with Take(run, name) as t:
            time.sleep(1.2)
            if REAL:  # the user's message, from their phone to the signed-in Messages
                before = len(json.loads(ipc("inbox")))
                t.live("Send the message", lambda: len(json.loads(ipc("inbox"))) > before, 2.7)
                sender = json.loads(ipc("inbox"))[-1]
            else:
                page("messages", "notify", title="Mira", body="Running ten minutes late, save me a seat!")
                sender = "Mira"
            time.sleep(6.0)
            t.keys("super", "n")
            time.sleep(1.2)
            target = t.pointer.hover(lambda: json.loads(ipc("pointer_target", f"notification_row:{sender}") or "null"),
                                     "the message's row")
            t.at = target
            t.click()
            time.sleep(3.5)
    elif name == "10-in-use":
        with Take(run, name) as t:
            time.sleep(1.0)
            in_use = lambda: json.loads(ipc("in_use"))["kinds"]  # noqa: E731
            if REAL:  # the user's call: Teams' Meet now, with the film's microphone
                t.live("Start Meet now in Teams, then leave it after about 10 s", lambda: "microphone" in in_use(), 2.5)
            else:
                page("chat", "call")
                wait_for(lambda: said("chat", "call"), "the call", timeout=15)
            time.sleep(3.0)
            t.at = (w // 2 + w // 5, h // 2)
            t.pointer.move(t.at)
            t.glide((w // 2, 0), 800)
            time.sleep(3.2)
            t.glide((w // 2 + w // 5, h // 2), 800)
            time.sleep(1.6)
            if REAL:
                try:
                    wait_for(lambda: not in_use(), "the user to leave the call", timeout=60)
                except Failed as missed:
                    print(f"CUE: {missed}; the take ends with the call on", file=sys.stderr, flush=True)
            else:
                page("chat", "hang-up")
            time.sleep(2.6)
    elif name == "11-look":
        with Take(run, name) as t:
            time.sleep(0.8)
            t.keys("super", "h")
            time.sleep(1.8)
            # Settings, and its Light and Dark buttons: where the rehearsal's stills put them (FILM_SETTINGS,
            # FILM_LIGHT, FILM_DARK, in logical pixels).
            settings, light, dark = ([int(v) for v in os.environ[name].split(",")]
                                     for name in ("FILM_SETTINGS", "FILM_LIGHT", "FILM_DARK"))
            t.at = (w // 2, h - 80)
            t.pointer.move(t.at)
            t.glide(settings, 700)
            t.click()
            time.sleep(1.4)
            t.glide(light, 700)
            t.click()
            time.sleep(3.0)
            t.glide(dark, 600)
            t.click()
            time.sleep(1.8)
            t.keys("esc", label="Esc")
            time.sleep(1.5)
    else:
        raise Failed(f"No shot {name}")
    return {"result": "taken", "take": name}


def look(run, name):
    subprocess.run(["grim", "-o", OUTPUT, str(run / f"{name}.png")], check=True, timeout=30)
    return {"result": "still", "path": str(run / f"{name}.png")}


# Shot 12: the restart --------------------------------------------------------------------------------------------

def restart(run):
    """Search's Restart, typed. A user unit records from the next login."""
    record = base.read_record(run)
    # 30 fps: at the login every app starts at once, and the encoder falls seconds behind at 60 (the frames it
    # still holds when the unit stops are lost; after_restart also waits for it to catch up).
    rec = f"{tool('wf-recorder')} -o {OUTPUT} -D -r 30 -c libx264 -p preset=ultrafast -p crf=14 -x yuv420p " \
          f"-f {run / 'takes' / '12-restart-b.mkv'}"
    record["units"].append(unit("floe-film-login", (
        "[Unit]\nDescription=The demo film: record from the login\nAfter=niri.service\nBefore=flow-shell.service\n\n"
        "[Service]\n"
        f"ExecStartPre=/bin/sh -c 'until niri msg outputs >/dev/null 2>&1; do sleep 0.2; done; "
        f"niri msg output {OUTPUT} custom-mode {MODE}; niri msg output {OUTPUT} scale {SCALE}'\n"
        f"ExecStart=/bin/sh -c 'rm -f {run}/takes/12-restart-b.mkv; date +%%s.%%N > {run}/takes/12-restart-b.start; "
        f"exec {rec}'\nKillSignal=SIGINT\n"
        # Should after-restart never run, a later login's recorder still stops (the login take needs about 50 s).
        "RuntimeMaxSec=300\n\n[Install]\nWantedBy=niri.service\n")))
    subprocess.run(["systemctl", "--user", "enable", "floe-film-login"], check=True, timeout=30)
    record["phase"] = "restarting"
    base.write_record(run, record)
    t = Take(run, "12-restart-a")
    with t:
        time.sleep(0.8)
        t.keys("super", "k")
        time.sleep(1.0)
        t.mark("Type “restart”", 1.6)
        t.type("restart")
        time.sleep(1.2)
        t.keys("enter", label="Enter")
        time.sleep(1.2)
        (run / "takes" / "12-restart.at").write_text(f"{time.time()}\n")
        t.path.with_suffix(".json").write_text(json.dumps({"events": t.events}, indent=1))
        t.keys("enter", label="Enter")
        time.sleep(60)  # the guest goes down meanwhile
    return {"result": "did not restart"}


def after_restart(run):
    record = base.read_record(run)
    base.wait_for_session(timeout=240)
    started = float((run / "takes" / "12-restart-b.start").read_text())
    wait_for(lambda: trial.columns() == COLUMNS, lambda: f"the places back: {trial.columns()}", timeout=180, step=0.5)
    wait_for(lambda: not base.recovery()["working"], "recovery to finish", timeout=120)
    back = time.time()
    time.sleep(2.0)
    from uinput import Devices
    try:
        devices = Devices()
        pressed = time.time()
        devices.keys("super", "1")
        time.sleep(12.0)  # a still screen, while the recorder's encoder catches up
        devices.close()
    finally:
        subprocess.run(["systemctl", "--user", "stop", "floe-film-login"], check=True, timeout=60)
    restarted = float((run / "takes" / "12-restart.at").read_text())
    (run / "takes" / "12-restart-b.json").write_text(json.dumps({
        "events": [{"t": round(pressed - started, 3), "label": "Super+1", "length": 1.0}],
        "back_at": round(back - started, 3), "restart_to_back": round(back - restarted, 1)}, indent=1))
    record["phase"] = "restarted"
    base.write_record(run, record)
    return {"result": "back", "restart_to_back_s": round(back - restarted, 1), "columns": trial.columns()}


# Put back --------------------------------------------------------------------------------------------------------

def put_back(run):
    record = base.read_record(run)
    if record["phase"] == "put back":
        return {"result": "already put back"}
    # The apps the run recorded, whatever FILM_APPS says now: trial.ours() closes only these.
    trial.APPS = record.get("apps", APPS)
    trial.NAMES = {app: name for name, app in trial.APPS.items()}
    for name in ("floe-film-login", "floe-film-pages"):
        subprocess.run(["systemctl", "--user", "disable", "--now", name], check=False, timeout=60)
    for path in record.get("units", []):
        Path(path).unlink(missing_ok=True)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=30)
    for name in (["floe-film-mic", "floe-film-speakers"] if record.get("microphone") else []):
        subprocess.run(["pw-cli", "destroy", name], check=False, timeout=20, stdout=subprocess.DEVNULL)
        if node_exists(name):  # a reboot removes them anyway; say so rather than stop half put back
            print(f"PipeWire still has {name}: remove it with pw-cli destroy", file=sys.stderr, flush=True)
    backup = run / "backup"
    for path in APPEARANCE:
        if (backup / path.name).exists():
            shutil.copy2(backup / path.name, path)
    usual_output()
    if not record.get("real"):
        return trial.put_back(run)
    # The real apps: closed, as a user closes them, their folders and keyring untouched. Not the trial smoke's
    # put-back: it removes every app folder it did not move aside, and here that is the user's sign-ins.
    for w in trial.ours():
        niri("action", "close-window", "--id", w["id"])
    try:
        wait_for(lambda: not trial.ours(), "the apps to close", timeout=30)
    except Failed:
        print("The apps still open after their close; put back without them", file=sys.stderr, flush=True)
    base.test_windows = lambda run: []
    return base.put_back(run)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("phase", choices=("add-chat", "prepare", "take", "look", "restart", "after-restart",
                                          "put-back"))
    parser.add_argument("run", type=Path)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args()
    if args.phase == "after-restart":
        base.wait_for_session(timeout=240)
    else:
        base.session_environment()
    run = args.run.expanduser().resolve()
    result = {"prepare": lambda: prepare(run), "take": lambda: shot(run, args.name), "look": lambda: look(run, args.name),
              "restart": lambda: restart(run), "after-restart": lambda: after_restart(run),
              "put-back": lambda: put_back(run), "add-chat": add_chat}[args.phase]()
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, StopIteration, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"Film failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
