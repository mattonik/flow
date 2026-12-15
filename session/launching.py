"""How Flow starts the apps it opens.

The installed shell runs as the flow-shell user unit and sets FLOW_APP_SCOPES=1. Apps it opens,
directly or through Flow's helpers, then each get their own transient systemd scope, so they are
not part of the shell's unit: restarting or stopping the shell never touches them, and a limit on
the shell never applies to them. Elsewhere (a development shell, tests) apps start directly.

The scope lands in the user manager's app.slice, the only slice systemd-oomd may empty when memory
runs out (docs/engineering/ADR-0019-memory-pressure.md). An app opened from its desktop entry gets a
scope named as systemd's desktop convention asks, ``app-flow-<desktop id>-<random>.scope``, so that
the shell can say which app was closed (session/oom_notice.py). gio itself makes no scope.

Choosing an app that already has a window goes to that window instead of starting it again (``flow-spaces
focus-app``, through ``flow-search --open app``): ``app_window`` says which window that is.
"""
import os
from pathlib import Path
import secrets

from notify_sender import recency

SCOPE = ["systemd-run", "--user", "--scope", "--collect", "--quiet"]


def unit_escape(text):
    """``systemd-escape`` for one name part: every byte but ASCII letters, digits, ``:``, ``_`` and a ``.`` that does
    not lead becomes ``\\xNN``; ``-`` too, since it separates the parts of an app's unit name."""
    out = []
    for i, byte in enumerate(text.encode()):
        char = chr(byte)
        if (char.isascii() and char.isalnum()) or char in ":_" or (char == "." and i > 0):
            out.append(char)
        else:
            out.append(f"\\x{byte:02x}")
    return "".join(out)


UNIT_NAME_MAX = 255  # systemd's longest unit name


def scope_name(app_id):
    """The scope of one launch of ``app_id`` (a desktop file id without ``.desktop``)."""
    return f"app-flow-{unit_escape(app_id)}-{secrets.token_hex(4)}.scope"


def desktop_id(args):
    """The desktop id of ``gio launch PATH.desktop``, else None."""
    if len(args) == 3 and args[:2] == ["gio", "launch"] and args[2].endswith(".desktop"):
        return Path(args[2]).name[:-len(".desktop")] or None
    return None


def app_command(args):
    """``args`` run in an app scope of their own when the installed shell asks for it."""
    if os.environ.get("FLOW_APP_SCOPES") != "1":
        return list(args)
    app_id = desktop_id(args)
    unit = scope_name(app_id) if app_id else None
    if unit and len(unit) > UNIT_NAME_MAX:
        unit = None  # systemd would refuse the name, and the app would not open: an unnamed scope, as before
    return [*SCOPE, *([f"--unit={unit}"] if unit else []), "--", *args]


def window_app_ids(desktop_id, startup_wm_class=None):
    """The app IDs an app's windows may have, case folded: its desktop id (``chrome-<host>_-Default`` for a
    Chromium web app, which names its window so on Wayland; ``flow-figma`` for Figma's Firefox profile) and the
    entry's ``StartupWMClass`` (an app whose window is named otherwise, as an XWayland window is by its class).
    A browser's own entry names the browser's windows, never its web apps' (their IDs differ)."""
    stem = desktop_id[:-len(".desktop")] if desktop_id.endswith(".desktop") else desktop_id
    return {name.strip().casefold() for name in (stem, startup_wm_class or "") if name and name.strip()}


def entry_app_ids(path):
    """``window_app_ids`` of the desktop entry at ``path``, with the ``StartupWMClass`` of its [Desktop Entry]."""
    path = Path(path)
    wm_class = None
    section = None
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Desktop Entry]" and "=" in line:
            key, value = (part.strip() for part in line.split("=", 1))
            if key == "StartupWMClass":  # spaces around "=" count, as GLib's key files allow
                wm_class = value
    return window_app_ids(path.name, wm_class)


def is_app_window(window, ids):
    """Whether a Niri window is one of the app's (``ids`` from ``window_app_ids``)."""
    app_id = window.get("app_id")
    return isinstance(app_id, str) and app_id.casefold() in ids


def app_window(ids, windows):
    """The app's window to go to, on any workspace or display: the one focused last, or None when it has none.
    A window on no workspace (not yet placed) is never chosen."""
    found = [w for w in windows if is_app_window(w, ids) and w.get("workspace_id") is not None]
    return max(found, key=recency) if found else None
