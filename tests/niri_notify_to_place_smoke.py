#!/usr/bin/env python3
"""A notification takes the user to its app's place, and the place shows notifications not yet seen
(docs/IMPLEMENTATION_STATUS.md, *Notifications to their place*).

Run inside the Niri session as the user, with the installed shell stopped, under ``dbus-run-session`` (the development
shell owns the private bus's notification name, and the apps the smoke opens send theirs there), from a copy of the
checkout, with ``flow-pointer`` on PATH. ``tests/run_notify_to_place_smoke.sh`` does all that.

The apps are the trial's (ADR-0022), opened as the trial opens them, on local pages the smoke serves (the guest's network
breaks the real ones): three Chromium ``--app`` windows (``--ozone-platform=wayland``, one process, one profile), stand-ins
for Teams, ChatGPT and Google Chat, made a side-by-side Group and pinned; a Firefox page (its own profile and ``--name``, as
Figma's Firefox), the browser place; and a Foot window, the Figma place, in the first column, all on a workspace of
their own. Each page has a colour of its own, so a screenshot's middle row tells which apps the view shows.

Checked, from the Figma place: a notification from ChatGPT's page shows a dot on the Group's space, its ChatGPT member
and its pin (``unread_view``), and a click on it in the notifications panel runs the page's click handler, focuses
ChatGPT and shows the whole Group (all three colours on screen, nothing else), and the dot goes; one from Firefox's page
goes to the browser place; one from Google Chat loses its dot when Google Chat is focused another way, and stays in the panel;
one from Teams, dismissed with x, takes its dot with it; one from ChatGPT while ChatGPT has the focus shows no dot, and its click leaves the focus there. Screenshots: the banner, the dot in Overview, the
switcher and Desk, and each place after its click.

``--neutralise`` runs it with one part of the fix taken out, in a copy of the shell or of the session's Python; each must
fail it: ``route`` (the click runs the app's own default action only: what activation alone does, the measurement),
``in-view`` (the Group's ends are not focused first), ``unread`` (a new notification is never unread), ``seen`` (focusing
the app does not clear its dot). ``--measure`` records what happens instead of failing, for the measurement.
"""

import argparse
import ctypes
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlparse
import uuid

from isolated_state import shell_config
from pointer import Pointer, center

HERE = Path(__file__).resolve().parent
SESSION = HERE.parent / "session"
APPS = {"teams": ("Teams", (200, 60, 60)), "chat": ("ChatGPT", (60, 170, 90)), "gchat": ("Google Chat", (60, 90, 210)),
        "firefox": ("Browser", (230, 190, 40))}
GROUP = ["teams", "chat", "gchat"]
# A host of its own for each page, as the real apps have (teams.microsoft.com, chatgpt.com, chat.google.com): a
# notification names its page's origin, not its path, so two web apps on one host cannot be told apart.
HOSTS = {"teams": "127.0.0.2", "chat": "127.0.0.3", "gchat": "127.0.0.4", "firefox": "127.0.0.5"}
NEUTRALISE = {
    "route": ("shell.qml", '        spaceAction("focus-sender", sender)\n', "        // neutralised: no focus-sender\n"),
    "in-view": ("spaces.py", '    for ident in [*ends, member["id"]]:\n', '    for ident in [member["id"]]:\n'),
    "unread": ("notify_sender.py", "            if ident not in self.known or ident in renewed:\n                self.senders[ident] = row\n",
               "            if ident not in self.known or ident in renewed:\n                pass\n"),
    "seen": ("notify_sender.py", "        for ident in gone:\n            del self.senders[ident]\n        return bool(gone)\n",
             "        return False\n"),
    # Seen on every focus Niri reports, the passing ones of a Flow action too, not once the focus rests.
    "rest": ("flow_controller.py", "            self.push_unread()\n            if name == \"WindowFocusChanged\" or self.seen_due is None:",
             "            self.unread.seen(self.niri.windows.values(), spaces.app_name)\n"
             "            self.push_unread()\n            if name == \"WindowFocusChanged\" or self.seen_due is None:"),
}

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>html,body{{margin:0;height:100%;background:rgb{color};font:24px sans-serif;color:#fff}}</style></head>
<body><p style="padding:24px">{title} (notification test page)</p><script>
const app = "{app}"; let seq = 0;
function log(event, extra) {{ fetch(`/log?app=${{app}}&event=${{event}}&extra=${{encodeURIComponent(extra || "")}}`).catch(() => {{}}) }}
log("loaded", Notification.permission)
// A long poll, not a timer: Chromium throttles a hidden page's timers, and a web app in another column is hidden.
async function poll() {{
  for (;;) {{
    try {{
      const c = await (await fetch(`/control?app=${{app}}&after=${{seq}}`)).json()
      if (c.seq > seq) {{
        seq = c.seq
        const n = new Notification(c.title, {{ body: c.body, tag: app + seq }})
        n.onshow = () => log("shown", c.title)
        n.onerror = () => log("error", Notification.permission)
        // What chat apps do: open the conversation, and ask for their window.
        n.onclick = () => {{ log("clicked", c.title); window.focus() }}
      }}
    }} catch (e) {{ log("exception", String(e)); await new Promise(r => setTimeout(r, 500)) }}
  }}
}}
poll()
</script></body></html>
"""


class Failed(RuntimeError):
    pass


def niri(*args):
    return subprocess.check_output(["niri", "msg", *map(str, args)], text=True, timeout=10)


def read(kind):
    return json.loads(niri("-j", kind))


def wait_for(test, label, timeout=15, step=0.1):
    end = time.monotonic() + timeout
    while True:
        value = test()
        if value:
            return value
        if time.monotonic() >= end:
            raise Failed(f"Timed out waiting for {label() if callable(label) else label}")
        time.sleep(step)


class Pages:
    """The test pages, and what each was told to send and has said (loaded, shown, clicked)."""

    def __init__(self):
        self.lock = threading.Condition()
        self.commands = {app: {"seq": 0, "title": "", "body": ""} for app in APPS}
        self.events = []
        pages = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, body, kind="application/json"):
                data = body.encode()
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                url = urlparse(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                app = query.get("app") or url.path.strip("/").split("/")[0]
                if HOSTS.get(app) != self.server.server_address[0]:
                    app = None
                if url.path == "/control" and app in APPS:
                    after = int(query.get("after", "0"))
                    with pages.lock:
                        pages.lock.wait_for(lambda: pages.commands[app]["seq"] > after, timeout=15)
                        self.reply(json.dumps(pages.commands[app]))
                elif url.path == "/log" and app in APPS:
                    with pages.lock:
                        pages.events.append((time.monotonic(), app, query.get("event"), query.get("extra", "")))
                        pages.lock.notify_all()
                    self.reply("{}")
                elif app in APPS:
                    title, color = APPS[app]
                    self.reply(PAGE.format(title=title, color=color, app=app), "text/html; charset=utf-8")
                else:
                    self.send_error(404)

        self.servers, self.port = [], 0
        for host in HOSTS.values():
            server = http.server.ThreadingHTTPServer((host, self.port), Handler)
            server.daemon_threads = True
            self.port = server.server_address[1]
            self.servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def url(self, app):
        return f"http://{HOSTS[app]}:{self.port}/{app}/"

    def send(self, app, title, body):
        with self.lock:
            command = self.commands[app]
            command.update(seq=command["seq"] + 1, title=title, body=body)
            self.lock.notify_all()

    def said(self, app, event, extra=None, since=0.0):
        with self.lock:
            return [e for e in self.events if e[1] == app and e[2] == event and e[0] >= since
                    and (extra is None or e[3] == extra)]

    def close(self):
        for server in self.servers:
            server.shutdown()


def screenshot_row(output, path=None):
    """The middle row of ``output``'s screenshot, as RGB tuples (grim's PPM), and the PNG kept at ``path``."""
    ppm = subprocess.run(["grim", "-t", "ppm", "-o", output, "-"], stdout=subprocess.PIPE, check=True, timeout=30).stdout
    if path:
        subprocess.run(["grim", "-o", output, str(path)], check=False, timeout=30)
    header, rest = [], ppm
    while len(header) < 4:
        token, rest = rest.split(maxsplit=1) if not rest.startswith(b"#") else (None, rest.split(b"\n", 1)[1])
        if token is not None:
            header.append(token)
    width, height = int(header[1]), int(header[2])
    pixels = rest[:width * height * 3]
    y = height // 2
    row = pixels[y * width * 3:(y + 1) * width * 3]
    return [tuple(row[i:i + 3]) for i in range(0, len(row), 3)]


def shares(row):
    """Each test page's share of the row, by its colour (within a small tolerance for scaling)."""
    found = {}
    for app, (_, color) in APPS.items():
        found[app] = round(sum(all(abs(a - b) <= 6 for a, b in zip(px, color)) for px in row) / len(row), 3)
    return found


class Smoke:
    def __init__(self, tmp, out, neutralise=None, measure=False):
        self.tmp, self.out, self.neutralise, self.measure = Path(tmp), Path(out), neutralise, measure
        self.out.mkdir(parents=True, exist_ok=True)
        self.token = uuid.uuid4().hex[:6]
        self.steps, self.findings, self.processes = [], {}, []
        self.figma_app = f"flow-notify-figma-{self.token}"
        self.firefox_app = f"flow-notify-firefox-{self.token}"
        # The session's code as the branch has it, or with one part taken out; run without bytecode, from a copy.
        self.code = self.tmp / "session"
        shutil.copytree(SESSION, self.code, ignore=shutil.ignore_patterns("__pycache__"))
        if neutralise:
            name, old, new = NEUTRALISE[neutralise]
            text = (self.code / name).read_text()
            if text.count(old) != 1:
                raise Failed(f"neutralise {neutralise}: {name} does not have the text to take out exactly once")
            (self.code / name).write_text(text.replace(old, new))
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        python = shutil.which("python3")
        for name, run in (("flow-spaces", f'"{self.code}/spaces.py"'), ("flow-controller", "-m flow_controller")):
            (bin_dir / name).write_text(f'#!/bin/sh\nPYTHONPATH="{self.code}" PYTHONDONTWRITEBYTECODE=1 exec "{python}" -B {run} "$@"\n')
            (bin_dir / name).chmod(0o755)
        self.config = Path(shell_config(self.tmp))
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.tmp / "state"), PATH=f"{bin_dir}:{os.environ['PATH']}")
        (self.tmp / "state").mkdir()
        self.shell_file = str(self.code / "shell.qml")
        self.shell = None
        self.pages = Pages()
        self.pointer = None
        self.ids = {}
        self.workspace = None
        self.home = None

    # --- recording --------------------------------------------------------------------------------------------------
    def check(self, label, ok, detail=""):
        line = f"{'ok' if ok else 'FAIL'}: {label}" + (f" ({detail})" if detail else "")
        print(line, flush=True)
        self.steps.append(line)
        if not ok and not self.measure:
            raise Failed(f"{label}: {detail}")

    # --- the shell --------------------------------------------------------------------------------------------------
    def ipc(self, *args):
        process = subprocess.run(["quickshell", "ipc", "-p", self.shell_file, "call", "desk", *map(str, args)], text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, env=self.env)
        return process.stdout.strip()

    def json(self, *args):
        try:
            return json.loads(self.ipc(*args) or "null")
        except ValueError:
            return None

    def start_shell(self):
        self.shell = subprocess.Popen(["quickshell", "-p", self.shell_file], env=dict(self.env, XDG_CONFIG_HOME=str(self.config)),
                                      stdin=subprocess.DEVNULL, stdout=open(self.out / "shell.log", "a"), stderr=subprocess.STDOUT)
        wait_for(lambda: self.shell.poll() is None and self.json("spaces_view") and self.json("unread_view") is not None,
                 "the shell to start", timeout=40, step=0.3)
        time.sleep(3)

    def spaces(self, *args):
        process = subprocess.run(["flow-spaces", *map(str, args)], env=self.env, text=True, stdout=subprocess.PIPE, timeout=60)
        value = json.loads(process.stdout or "{}")
        if process.returncode or "error" in value:
            raise Failed(f"flow-spaces {args}: {value}")
        return value

    # --- the apps ---------------------------------------------------------------------------------------------------
    def spawn(self, args, env=None):
        process = subprocess.Popen(args, env=env or os.environ, stdin=subprocess.DEVNULL, stdout=open(self.out / "apps.log", "a"),
                                   stderr=subprocess.STDOUT, start_new_session=True)
        self.processes.append(process)
        return process

    def chromium_profile(self):
        """A Chromium profile of the run's own (the trial's flags otherwise, ADR-0022) that allows the pages'
        notifications and asks nothing at first start."""
        profile = self.tmp / "chromium"
        (profile / "Default").mkdir(parents=True)
        origins = {f"http://{HOSTS[app]}:{self.pages.port},*": {"setting": 1} for app in GROUP}
        (profile / "Default" / "Preferences").write_text(json.dumps({
            "profile": {"content_settings": {"exceptions": {"notifications": origins}}},
            "browser": {"has_seen_welcome_page": True, "check_default_browser": False}}))
        (profile / "First Run").touch()
        return profile

    def firefox_profile(self):
        profile = self.tmp / "firefox"
        profile.mkdir()
        (profile / "user.js").write_text("".join(f'user_pref("{k}", {json.dumps(v)});\n' for k, v in {
            "permissions.default.desktop-notification": 1, "browser.shell.checkDefaultBrowser": False,
            "browser.aboutwelcome.enabled": False, "trailhead.firstrun.didSeeAboutWelcome": True,
            "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
            "toolkit.telemetry.reportingpolicy.firstRun": False, "browser.startup.homepage_override.mstone": "ignore",
            "browser.tabs.warnOnClose": False, "alerts.useSystemBackend": True}.items()))
        return profile

    def app_id_of(self, app):
        """The window of ``app`` once it has come, found by its title (Chromium names a web app after its URL)."""
        title = APPS[app][0]
        def found():
            windows = [w for w in read("windows") if w["workspace_id"] == self.workspace and (w.get("title") or "").startswith(title)
                       and w.get("app_id") not in (self.figma_app,)]
            return windows[0] if len(windows) == 1 else None
        window = wait_for(found, f"the {title} page's window", timeout=45, step=0.3)
        self.ids[app] = window["id"]
        return window

    def window(self, ident):
        return next((w for w in read("windows") if w["id"] == ident), None)

    def focused(self):
        return next((w for w in read("windows") if w.get("is_focused")), None)

    def focus(self, ident):
        niri("action", "focus-window", "--id", ident)
        wait_for(lambda: (self.focused() or {}).get("id") == ident, f"focus on window {ident}")
        time.sleep(0.5)

    def columns(self):
        placed = sorted((w["layout"]["pos_in_scrolling_layout"], w["id"]) for w in read("windows")
                        if w["workspace_id"] == self.workspace and not w["is_floating"])
        found = {}
        for (column, _), ident in placed:
            found.setdefault(column, []).append(ident)
        return [found[c] for c in sorted(found)]

    def output(self):
        return next(w["output"] for w in read("workspaces") if w["id"] == self.workspace)

    def prepare(self):
        start = next(w for w in read("workspaces") if w["is_focused"])
        self.home = (start["id"], start.get("active_window_id"))
        # A workspace of the run's own: Niri keeps an empty one last on each output.
        output = start["output"]
        last = max((w for w in read("workspaces") if w["output"] == output), key=lambda w: w["idx"])
        niri("action", "focus-workspace", last["idx"])
        self.workspace = wait_for(lambda: next((w["id"] for w in read("workspaces") if w["is_focused"]
                                                and not any(x["workspace_id"] == w["id"] for x in read("windows"))), None),
                                  "an empty workspace")
        self.spawn(["foot", "--app-id", self.figma_app, "--title", "Figma stand-in", "sh", "-c", "echo Figma place; exec sleep 3600"])
        figma = wait_for(lambda: next((w for w in read("windows") if w.get("app_id") == self.figma_app), None), "the Figma stand-in")
        self.ids["figma"] = figma["id"]
        apps_env = dict(os.environ)  # the private bus and runtime folder (the runner's), and Wayland
        self.spawn(["firefox", "--new-instance", "--name", self.firefox_app, "--profile", str(self.firefox_profile()),
                    self.pages.url("firefox")], env=apps_env)
        self.app_id_of("firefox")
        profile = self.chromium_profile()
        for app in GROUP:
            # ADR-0022's command: chromium --ozone-platform=wayland --app=URL, here in a profile of the run's own.
            self.spawn(["chromium", "--ozone-platform=wayland", f"--user-data-dir={profile}", "--no-first-run",
                        "--no-default-browser-check", "--password-store=basic", f"--app={self.pages.url(app)}"], env=apps_env)
            self.app_id_of(app)
        for app in APPS:
            wait_for(lambda: self.pages.said(app, "loaded"), f"the {app} page to load", timeout=45)
        self.findings["permission"] = {app: self.pages.said(app, "loaded")[-1][3] for app in APPS}
        self.findings["app_ids"] = {app: self.window(self.ids[app])["app_id"] for app in APPS}
        self.findings["pids"] = {app: self.window(self.ids[app])["pid"] for app in APPS}
        self.check("the pages may notify", all(v == "granted" for v in self.findings["permission"].values()),
                   str(self.findings["permission"]))
        self.check("Chromium's three web apps are one process with an app ID each",
                   len({self.findings["pids"][a] for a in GROUP}) == 1 and len({self.findings["app_ids"][a] for a in GROUP}) == 3,
                   json.dumps(self.findings["app_ids"]))
        expected = [[self.ids[a]] for a in ("figma", "firefox", *GROUP)]
        wait_for(lambda: self.columns() == expected, lambda: f"one column each, have {self.columns()}")
        self.start_shell()
        # Pinned in the trial's order, so the pins keep the columns where they are (pinned spaces go first).
        for app in ("figma", "firefox"):
            self.focus(self.ids[app])
            self.spaces("pin")
        self.focus(self.ids["teams"])
        self.spaces("stack")
        self.spaces("stack")
        group_id = next(s["group_id"] for s in self.spaces("create-group")["spaces"] if s.get("group_id"))
        self.spaces("pin-group", group_id)
        self.focus(self.ids["teams"])
        self.spaces("group-layout", group_id)
        wait_for(lambda: self.columns() == [[self.ids["figma"]], [self.ids["firefox"]], *[[self.ids[a]] for a in GROUP]],
                 lambda: f"the Group side by side, have {self.columns()}")
        self.check("prepare: Figma's place, the browser's, then the web apps' side-by-side Group, pinned", True)

    # --- a notification ---------------------------------------------------------------------------------------------
    def notify(self, app, title):
        since = time.monotonic()
        self.pages.send(app, title, f"{APPS[app][0]}: a message for the test")
        wait_for(lambda: title in (self.json("inbox") or []), f"the shell to get {title!r} (page said: "
                 f"{self.pages.said(app, 'error') or self.pages.said(app, 'exception')})", timeout=20)
        return since

    def sent(self, title):
        """What the shell got from the app for ``title``: the sender it passes on, and the actions and hints."""
        view = self.unread()
        index = [d["summary"] for d in view["details"]].index(title)
        notification = view["notifications"][index]
        return {k: notification[k] for k in ("app_name", "desktop_entry", "pid", "body")}, view["details"][index]

    def wait_dot(self, app):
        if self.measure:
            time.sleep(1)
            return
        wait_for(lambda: self.unread().get("windows") == {str(self.ids[app]): 1},
                 lambda: f"{app}'s dot ({self.unread().get('windows')})", timeout=5)

    def unread(self):
        return self.json("unread_view") or {}

    def group_space(self, view):
        return next((s for s in view.get("spaces", []) if len(s["members"]) == 3), None)

    def click(self, title):
        self.ipc("notifications")
        wait_for(lambda: (self.json("surfaces") or {}).get("notifications"), "the notifications panel")
        target = wait_for(lambda: json.loads(self.ipc("pointer_target", f"notification_row:{title}") or "null"),
                          f"{title!r} in the panel")
        clicked = time.monotonic()
        self.pointer.click(center(target))
        return clicked

    def after_click(self, app, title, clicked, shot):
        """What the click did, 3 s on: the page's click handler, the focused window, the apps on screen."""
        time.sleep(3)
        handled = bool(self.pages.said(app, "clicked", title, clicked))
        focused = self.focused() or {}
        row = shares(screenshot_row(self.output(), self.out / shot))
        return handled, focused.get("id"), row

    def run(self):
        self.pointer = Pointer(env=self.env)
        self.prepare()

        # 1. From Figma's place, a notification from ChatGPT's page.
        self.focus(self.ids["figma"])
        self.notify("chat", "Chat one")
        self.findings["chromium_sender"], self.findings["chromium_details"] = self.sent("Chat one")
        time.sleep(0.3)
        subprocess.run(["grim", "-o", self.output(), str(self.out / "banner.png")], check=False, timeout=30)
        self.check("the banner shows ChatGPT's notification", self.ipc("banner") == "Chat one", self.ipc("banner"))
        view = wait_for(lambda: (lambda v: v if v.get("windows") else None)(self.unread()), "an unread window", timeout=5) \
            if not self.measure else self.unread()
        space = self.group_space(view) or {}
        pin = next((p for p in view.get("pins", []) if p["unread"]), {})
        member = next((m for m in space.get("members", []) if m["app_id"] == self.findings["app_ids"]["chat"]), {})
        self.check("a dot on the Group's space, on ChatGPT in it, and on the Group's pin",
                   view.get("windows") == {str(self.ids["chat"]): 1} and space.get("unread") == 1 and member.get("unread") == 1
                   and pin.get("unread") == 1, json.dumps(view.get("windows")) + f", space {space.get('unread')}, pin {pin}")
        self.check("the space's name says it", space.get("name") == "Return to Teams + ChatGPT + Google Chat, ChatGPT 1 unread",
                   space.get("name", ""))
        for surface, toggle, close in (("overview", "overview", "overview_close"), ("switcher", "switcher", "switcher"),
                                       ("desk", "toggle", "leave")):
            self.ipc(toggle)
            time.sleep(1.5)
            if surface == "overview":
                self.ipc("overview_move", 2)  # the Group's card, third
                time.sleep(1)
            subprocess.run(["grim", "-o", self.output(), str(self.out / f"dot-{surface}.png")], check=False, timeout=30)
            self.ipc(close)
            time.sleep(1)
        self.focus(self.ids["figma"])
        clicked = self.click("Chat one")
        handled, focused, row = self.after_click("chat", "Chat one", clicked, "after-chat-click.png")
        self.findings["chat_click"] = {"page_handled": handled, "focused": focused, "on_screen": row}
        self.check("the click reached ChatGPT's page (its default action)", handled)
        self.check("the click focused ChatGPT", focused == self.ids["chat"], f"focused {focused}, ChatGPT {self.ids['chat']}")
        # The browser may show at the very edge: the Group's widths can fall a pixel or two short of the screen.
        whole = all(row[a] >= 0.15 for a in GROUP) and row["firefox"] <= 0.01
        self.check("the whole Group is on screen", whole, json.dumps(row))
        view = self.unread()
        self.check("ChatGPT's dot went (the click dismissed it)", not view.get("windows"), json.dumps(view.get("windows")))
        space = self.group_space(view) or {}
        self.check("and the space's name no longer says it", space.get("name") == "Return to Teams + ChatGPT + Google Chat",
                   space.get("name", ""))

        # 2. From Figma's place, a notification from the browser's page.
        self.focus(self.ids["figma"])
        self.notify("firefox", "Browser one")
        self.findings["firefox_sender"], self.findings["firefox_details"] = self.sent("Browser one")
        clicked = self.click("Browser one")
        handled, focused, row = self.after_click("firefox", "Browser one", clicked, "after-browser-click.png")
        self.findings["firefox_click"] = {"page_handled": handled, "focused": focused, "on_screen": row}
        self.check("the click reached the browser's page", handled)
        self.check("the click focused the browser place", focused == self.ids["firefox"],
                   f"focused {focused}, browser {self.ids['firefox']}")
        self.check("the browser fills the screen", row["firefox"] >= 0.9, json.dumps(row))

        # 3. One from Google Chat, then Google Chat focused another way (as Super+number or the switcher do): its dot goes,
        # though the notification stays in the panel.
        self.focus(self.ids["figma"])
        self.notify("gchat", "Google Chat one")
        self.wait_dot("gchat")
        self.focus(self.ids["gchat"])
        time.sleep(1)
        self.check("Google Chat's dot went when it took the focus, the notification still waiting",
                   not self.unread().get("windows") and "Google Chat one" in (self.json("inbox") or []),
                   json.dumps(self.unread().get("windows")))

        # One from Teams, dismissed with x: its dot goes, and nothing moves.
        self.focus(self.ids["figma"])
        self.notify("teams", "Teams one")
        self.wait_dot("teams")
        self.ipc("notifications")
        wait_for(lambda: (self.json("surfaces") or {}).get("notifications"), "the notifications panel")
        target = wait_for(lambda: json.loads(self.ipc("pointer_target", "notification_dismiss:Teams one") or "null"),
                          "Teams' dismiss button")
        self.pointer.click(center(target))
        wait_for(lambda: "Teams one" not in (self.json("inbox") or []), "the notification to go")
        time.sleep(1)
        self.check("dismissed, Teams' dot went", not self.unread().get("windows"), json.dumps(self.unread().get("windows")))
        self.ipc("notifications")
        time.sleep(0.5)
        self.check("dismissing moved nothing", (self.focused() or {}).get("id") == self.ids["figma"])

        # 4. ChatGPT focused: its notification is seen at once, and the click leaves the focus there.
        self.focus(self.ids["chat"])
        self.notify("chat", "Chat two")
        time.sleep(1)
        self.check("one arriving while its app is focused shows no dot", not self.unread().get("windows"),
                   json.dumps(self.unread().get("windows")))
        clicked = self.click("Chat two")
        handled, focused, row = self.after_click("chat", "Chat two", clicked, "after-focused-click.png")
        self.findings["focused_click"] = {"page_handled": handled, "focused": focused, "on_screen": row}
        self.check("its click leaves ChatGPT focused and the Group in view",
                   focused == self.ids["chat"] and all(row[a] >= 0.15 for a in GROUP) and row["firefox"] <= 0.01, json.dumps(row))

        # 5. One each from Teams and Google Chat, then ChatGPT's clicked from Figma's place: the way to ChatGPT focuses the
        # Group's ends, and their dots stay, as the user never stopped at them.
        self.focus(self.ids["figma"])
        for app, title in (("teams", "Teams two"), ("gchat", "Google Chat two"), ("chat", "Chat three")):
            self.notify(app, title)
        three = {str(self.ids[app]): 1 for app in ("teams", "gchat", "chat")}
        if not self.measure:
            wait_for(lambda: self.unread().get("windows") == three, lambda: f"three dots ({self.unread().get('windows')})",
                     timeout=5)
        clicked = self.click("Chat three")
        handled, focused, row = self.after_click("chat", "Chat three", clicked, "after-third-click.png")
        windows = self.unread().get("windows")
        self.check("going to ChatGPT through the Group's ends left Teams' and Google Chat's dots",
                   focused == self.ids["chat"] and windows == {str(self.ids["teams"]): 1, str(self.ids["gchat"]): 1},
                   f"focused {focused}, dots {json.dumps(windows)}")

    def finish(self):
        if self.shell and self.shell.poll() is None:
            self.shell.terminate()
            try:
                self.shell.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.shell.kill()
        # Close the apps' windows as their close buttons do (Firefox and Chromium quit cleanly), then end what remains.
        for ident in list(self.ids.values()):
            if self.window(ident):
                subprocess.run(["niri", "msg", "action", "close-window", "--id", str(ident)], check=False, timeout=10)
        end = time.monotonic() + 10
        while time.monotonic() < end and any(p.poll() is None for p in self.processes):
            time.sleep(0.2)
        for process in self.processes:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, 15)
                except ProcessLookupError:
                    pass
        self.pages.close()
        if self.home:
            try:
                niri("action", "focus-workspace", next(w["idx"] for w in read("workspaces") if w["id"] == self.home[0]))
                if self.home[1]:
                    niri("action", "focus-window", "--id", self.home[1])
            except (StopIteration, subprocess.SubprocessError):
                pass
        if self.pointer:
            self.pointer.park()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--neutralise", choices=sorted(NEUTRALISE))
    parser.add_argument("--measure", action="store_true", help="record what happens instead of failing")
    args = parser.parse_args()
    if "unix:" not in os.environ.get("DBUS_SESSION_BUS_ADDRESS", "") or not os.environ.get("NIRI_SOCKET"):
        raise Failed("Run inside the Niri session, under dbus-run-session")
    # The runner gives this a runtime folder of its own; the user's systemd is in the real one.
    real = dict(os.environ, XDG_RUNTIME_DIR=os.environ.get("PIPEWIRE_RUNTIME_DIR") or os.environ["XDG_RUNTIME_DIR"])
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "flow-shell"], env=real).returncode == 0:
        raise Failed("Stop the installed shell first")
    ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER: a leaked controller or browser is ours to end
    work = Path(args.out)
    with tempfile.TemporaryDirectory(prefix="flow-notify-", dir=work.parent) as tmp:
        smoke = Smoke(tmp, work, args.neutralise, args.measure)
        failure = None
        try:
            smoke.run()
        except Failed as exc:
            failure = str(exc)
        finally:
            smoke.finish()
        record = {"neutralise": args.neutralise, "measure": args.measure, "result": "fail" if failure else "pass",
                  "failure": failure, "steps": smoke.steps, "findings": smoke.findings}
        (work / "record.json").write_text(json.dumps(record, indent=1))
        print(json.dumps(record, indent=1))
    return 1 if failure else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Failed, OSError, subprocess.SubprocessError) as exc:
        print(f"Notify-to-place smoke failed: {exc}", file=sys.stderr)
        sys.exit(1)
