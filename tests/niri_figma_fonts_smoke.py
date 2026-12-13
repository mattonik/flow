#!/usr/bin/env python3
"""Figma's local fonts (ADR-0020's check 7, ADR-0022's *Figma's fonts*), on the installed system with
services.flow.figmaFonts.enable: Figma's font helper runs from the login on, answers with the machine's fonts, a font
added under ~/.local/share/fonts included, and Figma's Firefox profile lets www.figma.com's pages read it.

Phases, each run as the user of the guest's Niri session:

- ``relogin RUN``: logs out with Flow's Log out, checks that the helper stopped with Niri, and logs in again through SDDM
  (restarting the display manager), so the helper is started by a login and not by an earlier switch. If
  ~/.local/share/fonts is missing or empty, it is removed first, so the login has to make it.
- ``check RUN [--trust PEM --certutil PATH]``: the unit (active, started after this session's Niri, wanted by
  niri.service, in app.slice); its answer (``/figma/version``; CORS for https://www.figma.com and no
  other origin; every font file fontconfig lists; no file it doesn't list, a system file and one of the user's); a font added under ~/.local/share/fonts listed and served, and gone
  once removed; then Figma's launcher (`flow-figma`, as installed) makes a profile of its own in the run folder and runs
  Firefox headless with Marionette: its user.js skips the local network access check for www.figma.com, and a fetch
  from https://www.figma.com/login's page, to the URL figma.com uses, reaches the helper and gets the same font list. The guest's
  network inspects TLS: ``--trust`` imports that bundle (and ``--certutil`` is NSS's certutil) into the run's profile
  only, or figma.com doesn't load.
- ``put-back RUN``: removes the test font, the run's profile and the neutralisation, and ~/.local/share/fonts if this
  run removed it and it is empty.

``--neutralise`` (on relogin, check and put-back alike) switches one part off, each of which must fail a check:
``fonts-folder`` (the unit doesn't make ~/.local/share/fonts: a drop-in empties its ExecStartPre), ``lna`` (Figma's
launcher without the skip-domains preference). A build without the option fails at the unit's first check. Prints one JSON line per check; exits 1 at the first that fails.
``tests/run_figma_fonts_smoke.sh`` runs the phases from the host.
"""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import niri_reboot_pins_smoke as base  # noqa: E402
from niri_reboot_pins_smoke import Failed, check, wait_for  # noqa: E402

UNIT = "flow-figma-agent.service"
AGENT = "http://127.0.0.1:44950"
FIGMA = "https://www.figma.com"
FONTS = Path.home() / ".local/share/fonts"
TEST_FONT = FONTS / "flow-figma-fonts-smoke.ttf"
DROP_IN = Path.home() / ".config/systemd/user" / f"{UNIT}.d" / "zz-flow-figma-fonts-smoke.conf"
FONT_EXTENSIONS = (".ttf", ".ttc", ".otf", ".otc")
# The lines of the launcher each neutralisation takes out.
NEUTRALISE = {"lna": "network.lna.skip-domains"}
# What the installed launcher writes into Figma's profile with the option on.
SKIP_PREF = 'user_pref("network.lna.skip-domains", "www.figma.com");'
MARIONETTE_PORT = 2828


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=30)


def unit_properties(unit, *names):
    out = systemctl("show", unit, *[f"-p{n}" for n in names]).stdout
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


def get(path, origin=None, method="GET", headers=None):
    request = urllib.request.Request(AGENT + path, method=method, headers={**({"Origin": origin} if origin else {}),
                                                                           **(headers or {})})
    # Never through a proxy the environment names: the helper is on this machine.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, dict(error.headers), error.read()


def font_files():
    return json.loads(get("/figma/font-files")[2])["fontFiles"]


def record_path(run):
    return Path(run) / "record.json"


def read_record(run):
    path = record_path(run)
    return json.loads(path.read_text()) if path.exists() else {}


def write_record(run, record):
    Path(run).mkdir(parents=True, exist_ok=True)
    record_path(run).write_text(json.dumps(record, indent=1))


# Phases -----------------------------------------------------------------------------------------------------------

def relogin(run, neutralise):
    record = read_record(run)
    record.setdefault("fonts_folder_existed", FONTS.is_dir() and any(FONTS.iterdir()))
    write_record(run, record)
    if FONTS.is_dir() and not any(FONTS.iterdir()):
        FONTS.rmdir()
    check("relogin: no ~/.local/share/fonts before the login, or one with fonts in it",
          not FONTS.exists() or record["fonts_folder_existed"])
    if neutralise == "fonts-folder":
        DROP_IN.parent.mkdir(parents=True, exist_ok=True)
        DROP_IN.write_text("[Service]\nExecStartPre=\n")
        systemctl("daemon-reload")
        check(f"relogin: neutralised (fonts-folder): {DROP_IN} empties ExecStartPre", True)
    base.session_environment()
    before = base.niri_session()
    # Flow's own Log out ends Niri; SDDM's restart alone would leave it running, paused, and start no session.
    subprocess.run(["flow-search", "--open", "command", "logout"], check=True, timeout=30, stdout=subprocess.DEVNULL)
    wait_for(lambda: systemctl("is-active", "--quiet", "niri").returncode != 0, "the Niri session to end", timeout=60)
    def stopped():
        state = unit_properties(UNIT, "ActiveState").get("ActiveState")
        return state if state not in ("active", "activating", "deactivating", "reloading") else None
    try:
        state = wait_for(stopped, "the agent to stop", timeout=15)
    except Failed:
        state = unit_properties(UNIT, "ActiveState").get("ActiveState")
    check("relogin: the log out stopped the agent", state in ("inactive", "failed"), str(state))
    subprocess.run(["sudo", "-n", "systemctl", "restart", "display-manager"], check=True, timeout=60)

    def new_session():
        try:
            base.session_environment()
            return base.niri_session() != before
        except (Failed, OSError, subprocess.SubprocessError):
            return False
    wait_for(new_session, "a new Niri session", timeout=120, step=1)
    base.wait_for_session()
    check("relogin: logged in again, a new Niri session", True, os.readlink("/run/current-system"))


def check_unit():
    props = unit_properties(UNIT, "LoadState", "ActiveState", "SubState", "ActiveEnterTimestampMonotonic", "Slice",
                            "WantedBy", "ExecStart")
    check("unit: flow-figma-agent is installed", props.get("LoadState") == "loaded", str(props.get("LoadState")))
    niri_started = int(unit_properties("niri.service", "ActiveEnterTimestampMonotonic")["ActiveEnterTimestampMonotonic"])
    started = int(props.get("ActiveEnterTimestampMonotonic") or 0)
    check("unit: running", props.get("ActiveState") == "active" and props.get("SubState") == "running",
          f"{props.get('ActiveState')}/{props.get('SubState')}")
    check("unit: started by this login (after this session's Niri)", started >= niri_started > 0,
          f"started at {started}, Niri at {niri_started} (monotonic µs)")
    check("unit: wanted by niri.service", "niri.service" in props.get("WantedBy", "").split(), props.get("WantedBy", ""))
    check("unit: in app.slice, not the desktop's", props.get("Slice") == "app.slice", props.get("Slice", ""))
    check("unit: runs nixpkgs' figma-agent", "-figma-agent-" in props.get("ExecStart", ""), props.get("ExecStart", ""))


def check_answer():
    def answers():
        try:
            return get("/figma/version")
        except (OSError, urllib.error.URLError):
            return None
    status, _, body = wait_for(answers, f"an answer on {AGENT}", timeout=30, step=0.5)
    version = json.loads(body)
    check("agent: answers /figma/version", status == 200 and "version" in version, body.decode())
    headers = get("/figma/version", origin=FIGMA)[1]
    check("agent: CORS allows https://www.figma.com", headers.get("access-control-allow-origin") == FIGMA,
          str(headers.get("access-control-allow-origin")))
    # It names https://www.figma.com whatever the origin, which a browser on any other origin refuses.
    other = get("/figma/version", origin="https://example.com")[1].get("access-control-allow-origin")
    check("agent: CORS allows no other origin", other not in ("https://example.com", "*"), str(other))
    status, headers, _ = get("/figma/font-files", origin=FIGMA, method="OPTIONS", headers={
        "Access-Control-Request-Method": "GET", "Access-Control-Request-Private-Network": "true"})
    check("agent: a private network preflight from figma.com is allowed",
          status == 200 and headers.get("access-control-allow-private-network") == "true", str(headers))
    listed = subprocess.run(["fc-list", "--format", "%{file}\n"], text=True, stdout=subprocess.PIPE, check=True,
                            timeout=30).stdout.split("\n")
    installed = {os.path.realpath(f) for f in listed if f.lower().endswith(FONT_EXTENSIONS)}
    files = font_files()
    served = {os.path.realpath(f) for f in files}
    missing = sorted(installed - served)
    check("agent: lists every font file fontconfig lists", installed and not missing,
          f"{len(files)} files, {sum(len(v) for v in files.values())} fonts; fontconfig {len(installed)}; "
          f"missing {missing[:5]}")
    return files


def check_unlisted(run):
    """The helper serves only the files it lists: CORS doesn't stop a page that reaches it as its own origin."""
    own = Path(run) / "not-a-font.ttf"
    own.write_text("the user's own file\n")
    try:
        for path in ("/etc/passwd", str(own), f"{FONTS}/../../../../etc/passwd"):
            status, _, data = get(f"/figma/font-file?file={urllib.request.quote(path)}", origin=FIGMA)
            check(f"agent: serves no file it doesn't list ({path})", status != 200 and not data,
                  f"{status}, {len(data)} bytes")
    finally:
        own.unlink()


def test_font_source():
    """Firefox's own emoji font: in its package, outside fontconfig's folders, so its family is new to the agent."""
    firefox = Path(os.path.realpath(shutil.which("firefox")))
    source = firefox.parent.parent / "lib/firefox/fonts/TwemojiMozilla.ttf"
    if not source.exists():
        raise Failed(f"No test font at {source}")
    return source


def check_added_font(before):
    source = test_font_source()
    families = subprocess.run(["fc-list", ":", "family"], text=True, stdout=subprocess.PIPE, timeout=30).stdout
    check("font: Twemoji Mozilla isn't installed already", "Twemoji Mozilla" not in families)
    # As a user installs a font: into the folder, made if it isn't there (the login should have made it already).
    made_by_login = FONTS.is_dir()
    FONTS.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, TEST_FONT)
    files = font_files()
    entry = files.get(str(TEST_FONT))
    check("font: a font added under ~/.local/share/fonts is listed at the next request",
          entry is not None and any(f["family"] == "Twemoji Mozilla" for f in entry),
          json.dumps(entry) if entry else f"not listed; the login made the folder: {made_by_login}")
    status, _, data = get(f"/figma/font-file?file={urllib.request.quote(str(TEST_FONT))}", origin=FIGMA)
    check("font: the agent serves its file", status == 200 and data == TEST_FONT.read_bytes(), f"{len(data)} bytes")
    check("font: the others are still listed", set(before) <= set(files), f"{len(files)} files")
    return files


def launcher(run, neutralise):
    installed = Path(shutil.which("flow-figma"))
    text = installed.read_text()
    check("firefox: the installed launcher skips the local network check for www.figma.com", SKIP_PREF in text)
    if neutralise not in NEUTRALISE:
        return installed
    copy = Path(run) / "flow-figma"
    copy.write_text(re.sub(r"'user_pref\(\"" + re.escape(NEUTRALISE[neutralise]) + r"\"[^']*\);' ", "", text))
    copy.chmod(0o755)
    check(f"firefox: neutralised ({neutralise}): a copy of the launcher without {NEUTRALISE[neutralise]}",
          NEUTRALISE[neutralise] not in copy.read_text())
    return copy


class Marionette:
    """Firefox's remote protocol: frames of length:json."""

    def __init__(self, timeout=90):
        end = time.monotonic() + timeout
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", MARIONETTE_PORT), timeout=timeout)
                break
            except OSError:
                if time.monotonic() > end:
                    raise Failed("Firefox's Marionette never answered")
                time.sleep(0.5)
        self.buf, self.id = b"", 0
        self.read()
        self.command("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"acceptInsecureCerts": False}}})

    def read(self):
        while b":" not in self.buf:
            self.buf += self.sock.recv(65536)
        size, rest = self.buf.split(b":", 1)
        while len(rest) < int(size):
            rest += self.sock.recv(65536)
        self.buf = rest[int(size):]
        return json.loads(rest[:int(size)])

    def command(self, name, params=None):
        self.id += 1
        data = json.dumps([0, self.id, name, params or {}]).encode()
        self.sock.sendall(str(len(data)).encode() + b":" + data)
        while True:
            message = self.read()
            if message[0] == 1 and message[1] == self.id:
                if message[2]:
                    raise Failed(f"{name}: {message[2].get('error')}: {message[2].get('message')}")
                return (message[3] or {}).get("value")


FETCH = """const done = arguments[arguments.length - 1];
const timer = setTimeout(() => done({error: "no answer in 20 s"}), 20000);
fetch(arguments[0]).then(r => r.json()).then(d => { clearTimeout(timer); done({files: d.fontFiles}); })
  .catch(e => { clearTimeout(timer); done({error: String(e)}); });"""


def check_firefox(run, neutralise, trust, certutil, files):
    xdg = Path(run) / "xdg"
    profile = xdg / "flow/figma-firefox"
    shutil.rmtree(xdg, ignore_errors=True)
    if trust:
        profile.mkdir(parents=True)
        subprocess.run([certutil, "-N", "--empty-password", "-d", f"sql:{profile}"], check=True, timeout=30)
        text = Path(trust).read_text()
        for n, part in enumerate(text.split("-----END CERTIFICATE-----")[:-1]):
            pem = Path(run) / "trust.pem"
            pem.write_text(part.strip() + "\n-----END CERTIFICATE-----\n")
            subprocess.run([certutil, "-A", "-n", f"trust-{n}", "-t", "C,,", "-i", str(pem), "-d", f"sql:{profile}"],
                           check=True, timeout=30)
        check("firefox: the guest's TLS trust imported into the run's profile only", True, f"{n + 1} certificates")
    env = {**os.environ, "XDG_DATA_HOME": str(xdg), "MOZ_HEADLESS": "1"}
    firefox = subprocess.Popen([str(launcher(run, neutralise)), "--marionette"], env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        browser = Marionette()
        prefs = (profile / "user.js").read_text() if (profile / "user.js").exists() else ""
        browser.command("WebDriver:Navigate", {"url": f"{FIGMA}/login"})
        page = browser.command("WebDriver:ExecuteScript", {
            "script": "return [location.href, document.title, navigator.userAgent]", "args": []})
        check("firefox: figma.com loads in Figma's profile", page[0].startswith(f"{FIGMA}/login")
              and "Security Risk" not in page[1], f"{page[0]} {page[1]!r} {page[2]}")
        # What figma.com's page meets first, then the profile's setting that makes it so.
        answer = browser.command("WebDriver:ExecuteAsyncScript", {
            "script": FETCH, "args": [f"{AGENT}/figma/font-files"], "scriptTimeout": 30000})
        got = answer.get("files") or {}
        check("firefox: a fetch from https://www.figma.com/login reaches the agent",
              "error" not in answer, answer.get("error", f"{len(got)} files"))
        check("firefox: and gets the agent's font list, the added font included",
              set(got) == set(files) and str(TEST_FONT) in got, f"{len(got)} files, agent {len(files)}")
        check("firefox: the profile's user.js skips the local network check for www.figma.com",
              SKIP_PREF in prefs,
              next((l for l in prefs.splitlines() if "lna" in l), "none"))
    finally:
        os.killpg(firefox.pid, 15)
        try:
            firefox.wait(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(firefox.pid, 9)
            firefox.wait(timeout=10)


def check_phase(run, neutralise, trust, certutil):
    base.session_environment()
    check_unit()
    files = check_answer()
    check_unlisted(run)
    files = check_added_font(files)
    check_firefox(run, neutralise, trust, certutil, files)
    TEST_FONT.unlink()
    check("font: gone from the list once removed", str(TEST_FONT) not in font_files())


def put_back(run):
    record = read_record(run)
    TEST_FONT.unlink(missing_ok=True)
    if DROP_IN.exists():
        DROP_IN.unlink()
        try:
            DROP_IN.parent.rmdir()
        except OSError:
            pass
        systemctl("daemon-reload")
    shutil.rmtree(Path(run) / "xdg", ignore_errors=True)
    if not record.get("fonts_folder_existed") and FONTS.is_dir() and not any(FONTS.iterdir()):
        FONTS.rmdir()
    record["phase"] = "put back"
    write_record(run, record)
    check("put-back: the test font, the run's profile and the neutralisation removed", True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("phase", choices=("relogin", "check", "put-back"))
    parser.add_argument("run")
    parser.add_argument("--neutralise", choices=("fonts-folder", *NEUTRALISE))
    parser.add_argument("--trust")
    parser.add_argument("--certutil", default="certutil")
    args = parser.parse_args()
    try:
        if args.phase == "relogin":
            relogin(args.run, args.neutralise)
        elif args.phase == "check":
            check_phase(args.run, args.neutralise, args.trust, args.certutil)
        else:
            put_back(args.run)
    except Failed as error:
        print(json.dumps({"failed": str(error)}), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
