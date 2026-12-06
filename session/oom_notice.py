"""Which app systemd-oomd closed, from its ``Killed`` signal (docs/engineering/ADR-0019-memory-pressure.md).

systemd-oomd sends ``org.freedesktop.oom1.Manager.Killed(cgroup, reason)`` on the system bus for every cgroup it
kills. The controller (session/flow_controller.py) watches it with ``gdbus monitor`` (MONITOR), which needs no
privilege, and hands the shell a notice for each kill in this user's app.slice, the only slice Flow lets it empty.
The app is named from its unit, as systemd's desktop convention names them:

- ``app[-<launcher>]-<desktop id>-<random>.scope``: Flow's own launches (session/launching.py), Niri's spawns
  (``app-niri-foot-1234.scope``) and Flatpak's;
- ``app[-<launcher>]-<desktop id>[@<random>].service``;
- ``dbus-:1.N-<bus name>@K.service``: an app D-Bus started (its bus name is its desktop id, as for Nautilus);
- any other service by its name. A ``run-*.scope`` (``systemd-run`` without a name) names nothing.
"""
import re

MONITOR = ["gdbus", "monitor", "--system", "--dest", "org.freedesktop.oom1", "--object-path", "/org/freedesktop/oom1"]
# GVariant's text form of two strings, either quote, backslash escapes.
_STRING = r"""'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)\""""
KILLED = re.compile(r"org\.freedesktop\.oom1\.Manager\.Killed \((?:" + _STRING + r"), (?:" + _STRING + r")\)")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v"}


def _gvariant_string(text):
    return re.sub(r"\\(u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|.)",
                  lambda m: chr(int(m[1][1:], 16)) if m[1][0] in "uU" and len(m[1]) > 1 else _ESCAPES.get(m[1], m[1]),
                  text)


def parse_killed(line):
    """``(cgroup, reason)`` from one line of MONITOR's output, or None for any other line."""
    match = KILLED.search(line)
    if not match:
        return None
    cgroup = match[1] if match[1] is not None else match[2]
    reason = match[3] if match[3] is not None else match[4]
    return _gvariant_string(cgroup), _gvariant_string(reason)


def unit_unescape(text):
    """The inverse of ``systemd-escape`` for one name part (``\\xNN`` sequences)."""
    raw = re.sub(rb"\\x([0-9a-fA-F]{2})", lambda m: bytes([int(m[1], 16)]), text.encode())
    return raw.decode(errors="replace")


def app_id_of(unit):
    """The desktop id one unit name says it runs, or None."""
    dbus = re.fullmatch(r"dbus-:[0-9.]+-(.+)@[0-9]+\.service", unit)
    if dbus:
        return unit_unescape(dbus[1]) or None
    for suffix in (".scope", ".service"):
        if unit.endswith(suffix):
            base = unit[:-len(suffix)]
            break
    else:
        return None
    if base.startswith("app-"):
        parts = base.split("@", 1)[0].split("-")
        if suffix == ".scope":
            # app-<id>-<random> or app-<launcher>-<id>-<random>
            ident = parts[1] if len(parts) == 3 else parts[2] if len(parts) == 4 else None
        else:
            # app-<id>[@<random>] or app-<launcher>-<id>[@<random>]
            ident = parts[1] if len(parts) == 2 else parts[2] if len(parts) == 3 else None
        return unit_unescape(ident) if ident else None
    if suffix == ".service" and "@" not in base:
        return unit_unescape(base) or None
    return None


def notice(cgroup, reason, uid, name_of=lambda app_id: None):
    """What the shell says about one kill: ``{"app", "app_id", "unit", "reason"}`` for a kill in user ``uid``'s
    app.slice, else None (another user's, the system's, or app.slice itself, which holds nothing then). ``app`` is
    the desktop entry's name (``name_of``), else None: the shell then says "An app". A unit with no desktop entry is
    not shown by its id (a background helper's id, such as org.a11y.atspi.Registry, means nothing to the user)."""
    prefix = f"/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/"
    if not cgroup.startswith(prefix):
        return None
    units = [u for u in cgroup[len(prefix):].split("/") if u]
    if not units:
        return None
    app_id = next((ident for unit in reversed(units) if (ident := app_id_of(unit))), None)
    return {"app": name_of(app_id) if app_id else None, "app_id": app_id, "unit": units[-1],
            "reason": reason}
