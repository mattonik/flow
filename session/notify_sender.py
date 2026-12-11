"""Which window sent a notification, and which windows have notifications not yet seen.

The shell's notification server knows a notification's app name, its ``desktop-entry`` hint, its ``sender-pid`` hint
when the app sends one, and its body. Niri knows each window's app ID and process. ``resolve`` joins the two, for
any app, so a click on a notification can take the user to the window that sent it, and ``Unread`` keeps the
notifications the user has not seen, by window, for the switcher's, Overview's and Desk's dots.

A sender is a dict: ``app_name``, ``desktop_entry``, ``pid`` (or None) and ``body``, as the shell sends them.
"""
import re

# Chromium names an ``--app=URL`` window after the URL: ``chrome-teams.microsoft.com__-Default`` for
# https://teams.microsoft.com/, and ``chrome-messages.google.com__web_-Default`` for .../web/ (ADR-0022). Browsers
# built on Chromium do the same with their own prefix.
WEB_APP_PREFIXES = ("chrome", "chromium", "brave", "msedge", "vivaldi")
# A notification from a web page carries the page's origin as the first line of its body, then a blank line
# (Chromium's context message, as a server without body markup gets it): "teams.microsoft.com\n\nAda: hi", or the
# origin alone when the page sent no body.
ORIGIN = re.compile(r"(?:https?://)?((?:[a-z0-9-]+\.)+[a-z0-9-]+)(?::\d+)?/?", re.IGNORECASE)
MAX_UNREAD = 100  # the shell keeps 20; this bounds a client that sends more


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def origin(sender):
    """The host of the web page a notification came from, from the first line of its body, or ""."""
    first, newline, rest = _text(sender.get("body")).partition("\n")
    if newline and not rest.startswith("\n"):
        return ""
    match = ORIGIN.fullmatch(first.strip())
    return match.group(1).lower() if match else ""


def _entry(sender):
    entry = _text(sender.get("desktop_entry"))
    return entry[:-len(".desktop")] if entry.endswith(".desktop") else entry


def _pid(sender):
    pid = sender.get("pid")
    return pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else None


def _web_app(app_id, host):
    return any(app_id.startswith(f"{prefix}-{host}_") for prefix in WEB_APP_PREFIXES)


def tiers(sender, windows, name_of=None):
    """The candidate windows, best evidence first: each tier is a list of windows (it may be empty)."""
    windows = [w for w in windows if isinstance(w, dict) and w.get("app_id")]
    host = origin(sender)
    entry = _entry(sender).lower()
    pid = _pid(sender)
    name = _text(sender.get("app_name")).lower()
    by_entry = [w for w in windows if entry and w["app_id"].lower() == entry]
    by_pid = [w for w in windows if pid is not None and w.get("pid") == pid]
    return [
        # A web app's own window, by the page's origin: Chromium's three web apps share one process and one entry.
        [w for w in windows if host and _web_app(w["app_id"], host)],
        # The entry's windows of the process that sent it: two windows of one app in two processes.
        [w for w in by_entry if w in by_pid],
        # The process alone: a Firefox profile with an app ID of its own (flow-figma) is a process of its own,
        # whatever entry it names.
        by_pid,
        by_entry,
        # The app name, as an app ID or as the installed entry's name ("Files" for org.gnome.Nautilus).
        [w for w in windows if name and (w["app_id"].lower() == name
                                          or (name_of and _text(name_of(w["app_id"])).lower() == name))],
    ]


def _recency(window):
    stamp = window.get("focus_timestamp") or {}
    return (window.get("is_focused") is True, stamp.get("secs", 0), stamp.get("nanos", 0), -window["id"])


def resolve(sender, windows, name_of=None):
    """The window that sent a notification, and how it was found: ``(window, "found")``; ``(window, "chosen")``
    when its app has several windows (the one focused last); ``(None, "ambiguous")`` when the evidence names
    windows of more than one app and nothing narrows it; ``(None, "none")`` when no window matches.

    The first tier whose windows are all one app decides. A tier that names several apps (a pid shared by
    Chromium's web apps and its browser window) is passed over for the next."""
    ambiguous = False
    for found in tiers(sender, windows, name_of):
        apps = {w["app_id"] for w in found}
        if len(apps) == 1:
            return max(found, key=_recency), "found" if len(found) == 1 else "chosen"
        ambiguous = ambiguous or len(apps) > 1
    return None, "ambiguous" if ambiguous else "none"


class Unread:
    """The notifications the user has not seen, by id, with their senders.

    A notification is seen once a window of the app it resolves to has Niri's keyboard focus: at once, if that app
    is focused when it arrives, or later, when the user goes there. It goes when the shell no longer tracks it
    (dismissed, closed by the app). A notification replaced with new text is unseen again."""

    def __init__(self):
        self.senders = {}  # id -> sender, unseen only
        self.known = set()  # every id the shell tracks, seen or not

    def sync(self, notifications, renewed=(), windows=(), name_of=None):
        """The shell's tracked notifications, all of them. New ids, and the ``renewed`` ones, are unseen; ids
        missing are gone. Returns whether the counts may have changed."""
        rows = {n["id"]: n for n in notifications if isinstance(n, dict) and isinstance(n.get("id"), int)}
        before = dict(self.senders)
        for ident in list(self.senders):
            if ident not in rows:
                del self.senders[ident]
        for ident, row in rows.items():
            if ident not in self.known or ident in renewed:
                self.senders[ident] = row
            elif ident in self.senders:
                self.senders[ident] = row  # the same notification, its text maybe changed: still unseen
        while len(self.senders) > MAX_UNREAD:
            del self.senders[min(self.senders)]
        self.known = set(rows)
        self.seen(windows, name_of)
        return before != self.senders

    def seen(self, windows, name_of=None):
        """Drop every unseen notification whose app has the keyboard focus now. Returns whether any went."""
        windows = list(windows)
        focused = next((w for w in windows if w.get("is_focused") is True and w.get("app_id")), None)
        if focused is None:
            return False
        gone = [ident for ident, sender in self.senders.items()
                if (resolve(sender, windows, name_of)[0] or {}).get("app_id") == focused["app_id"]]
        for ident in gone:
            del self.senders[ident]
        return bool(gone)

    def counts(self, windows, name_of=None):
        """Unseen notifications by window id, as strings (JSON object keys): only those that resolve to a window."""
        windows = list(windows)
        result = {}
        for sender in self.senders.values():
            window, _ = resolve(sender, windows, name_of)
            if window is not None:
                result[str(window["id"])] = result.get(str(window["id"]), 0) + 1
        return result
