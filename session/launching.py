"""How Flow starts the apps it opens.

The installed shell runs as the flow-shell user unit and sets FLOW_APP_SCOPES=1. Apps it opens,
directly or through Flow's helpers, then each get their own transient systemd scope, so they are
not part of the shell's unit: restarting or stopping the shell never touches them, and a limit on
the shell never applies to them. Elsewhere (a development shell, tests) apps start directly.

The scope lands in the user manager's app.slice, the only slice systemd-oomd may empty when memory
runs out (docs/engineering/ADR-0019-memory-pressure.md). An app opened from its desktop entry gets a
scope named as systemd's desktop convention asks, ``app-flow-<desktop id>-<random>.scope``, so that
the shell can say which app was closed (session/oom_notice.py). gio itself makes no scope.
"""
import os
from pathlib import Path
import secrets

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
