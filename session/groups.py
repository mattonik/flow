#!/usr/bin/env python3
"""Persistent Group identities, separate from explicit session snapshots."""
import json
import os
import sys


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def mark_initialized(directory):
    fd = os.open(directory / "groups.initialized", os.O_CREAT | os.O_WRONLY, 0o600)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    sync_directory(directory)


# Side-by-side members share one output; four keeps each usable on a 1280-pixel-wide display.
MAX_MEMBERS = 4


def valid_members(members):
    return (isinstance(members, list) and 2 <= len(members) <= MAX_MEMBERS
            and all(isinstance(app, str) and app for app in members) and len(set(members)) == len(members))


def _fraction(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and 0 < value < 1


def valid_ratios(group):
    """Side proportions: ``side_ratio`` for two apps, ``side_ratios`` for larger Groups."""
    if "side_ratio" in group and (len(group["members"]) != 2 or not _fraction(group["side_ratio"])):
        return False
    ratios = group.get("side_ratios")
    return "side_ratios" not in group or (
        isinstance(ratios, list) and len(ratios) == len(group["members"]) and len(group["members"]) > 2
        and all(_fraction(r) for r in ratios) and abs(sum(ratios) - 1) <= 0.01)


def ratios(group):
    """Return one width fraction per member, in member order."""
    n = len(group["members"])
    if isinstance(group.get("side_ratios"), list) and len(group["side_ratios"]) == n:
        return list(group["side_ratios"])
    if n == 2 and "side_ratio" in group:
        return [group["side_ratio"], 1 - group["side_ratio"]]
    return [1 / n] * n


def set_ratios(group, values):
    total = sum(values)
    values = [v / total for v in values]
    group.pop("side_ratio", None)
    group.pop("side_ratios", None)
    if len(values) == 2:
        group["side_ratio"] = round(values[0], 4)
    else:
        group["side_ratios"] = [round(v, 4) for v in values]


def valid_stack_ratios(group):
    """Stack proportions: ``stack_ratios``, each app's share of the column's height, keyed by app.

    Keyed by app, not listed in member order, so a generation that does not know them can reorder or change
    the members and leave them behind without moving one app's height to another: shares that no longer name
    exactly the members are not used (``stack_ratios``), and the next change of members drops them.
    """
    shares = group.get("stack_ratios")
    return "stack_ratios" not in group or (
        isinstance(shares, dict) and 2 <= len(shares) <= MAX_MEMBERS and all(isinstance(app, str) and app for app in shares)
        and all(_fraction(s) for s in shares.values()) and abs(sum(shares.values()) - 1) <= 0.01)


def stack_ratios(group):
    """Each member's saved share of the stack's height, by app, or None when the stack keeps Niri's heights."""
    shares = group.get("stack_ratios")
    # A saved session's Groups (recovery) are not validated as groups.json's are.
    if not isinstance(shares, dict) or set(shares) != set(group["members"]) or not valid_stack_ratios(group):
        return None
    return dict(shares)


def remapped_stack(shares, members):
    """``shares`` carried to ``members``: each new app an even share (1/n of n apps), and the apps that stay the
    rest, in their proportions to each other."""
    kept = {app: shares[app] for app in members if app in shares}
    new = [app for app in members if app not in shares]
    rest, total = 1 - len(new) / len(members), sum(kept.values())
    return {app: kept[app] * rest / total if app in kept else 1 / len(members) for app in members}


def set_stack_ratios(group, shares):
    """Save ``shares`` (app: share of the column's height) for the Group's members, scaled to sum to 1."""
    total = sum(shares[app] for app in group["members"])
    group["stack_ratios"] = {app: round(shares[app] / total, 4) for app in group["members"]}


def remap_ratios(group, members):
    """Carry saved proportions to a changed membership; new members get an even share."""
    had = "side_ratio" in group or "side_ratios" in group
    old = dict(zip(group["members"], ratios(group)))
    stack = stack_ratios(group)
    group["members"] = list(members)
    if had:
        set_ratios(group, [old.get(app, 1 / len(members)) for app in members])
    else:
        group.pop("side_ratio", None)
        group.pop("side_ratios", None)
    if stack and any(app in stack for app in members):
        set_stack_ratios(group, remapped_stack(stack, members))
    else:
        group.pop("stack_ratios", None)


# Apps that changed their desktop ID, old to new. Saved Groups and pins keep the old ID until they are next written, so
# reading them swaps it: a pin for the app that was replaced would otherwise stay as a member nothing can open.
# Google Messages for web (an Android phone only) became Google Chat on 15 December 2026 (ADR-0022).
RENAMED_APPS = {"chrome-messages.google.com__web_-Default": "chrome-chat.google.com__-Default"}


def renamed(app_id):
    if not isinstance(app_id, str):
        return app_id
    stem, dot, suffix = app_id.partition(".desktop")
    if dot and not suffix and stem in RENAMED_APPS:  # an entry's file name, as a snapshot's apps list it
        return RENAMED_APPS[stem] + ".desktop"
    return RENAMED_APPS.get(app_id, app_id)


# Where saved JSON holds an app ID: as a string under these fields (a list under one holds IDs too), or as the keys of the
# dicts under these. Anything else, a window's title or a Group's name, stays as the user wrote it.
APP_FIELDS = {"app_id", "last_focused_app", "members", "apps"}
APP_KEYED_FIELDS = {"stack_ratios", "windows"}


def rename_deep(value, field=None):
    """``value`` (saved JSON) with the old app ID swapped where an app ID stands: a Group's ``members``,
    ``last_focused_app``, ``stack_ratios`` and ``bound.windows``, a pin's ``app_id``, a saved session's windows, a
    snapshot's ``apps``. Where an old and a new ID meet, the new one's entry stays and the old one's goes, and a list
    holds the new ID once."""
    if isinstance(value, dict):
        keyed = field in APP_KEYED_FIELDS
        return {(renamed(key) if keyed else key): rename_deep(item, key) for key, item in value.items()
                if not (keyed and renamed(key) != key and renamed(key) in value)}
    if isinstance(value, list):
        items = [rename_deep(item, field if isinstance(item, str) else None) for item in value]
        # Only a collision the rename makes is collapsed: a list that held an app twice stays for validate to refuse.
        if field in APP_FIELDS and all(isinstance(i, str) for i in items) and items != value:
            return list(dict.fromkeys(items))
        return items
    return renamed(value) if field in APP_FIELDS else value


def migrate(entries):
    """The saved Groups or pins with their app IDs swapped for the apps' current ones, in place. A Group that held
    both IDs keeps the new one once, with even proportions (the saved ones named an app more); one left with a single
    member is dropped (and named on stderr), as is an app pin of the old ID next to a pin of the new one (one pin per
    app); a Group that cannot be read stays for ``validate`` to refuse."""
    if isinstance(entries, list):
        current = {e.get("app_id") for e in entries if isinstance(e, dict) and "members" not in e}
        kept = []
        for entry in entries:
            before = entry.get("members") if isinstance(entry, dict) else None
            if (isinstance(entry, dict) and "members" not in entry and entry.get("app_id") in RENAMED_APPS
                    and RENAMED_APPS[entry["app_id"]] in current):
                continue
            entry = rename_deep(entry)
            if isinstance(before, list) and isinstance(entry.get("members"), list) and len(entry["members"]) < len(before):
                if len(entry["members"]) < 2:
                    print(f"flow: a saved Group or pin of {before} is dropped: one app is left", file=sys.stderr)
                    continue
                for key in ("side_ratio", "side_ratios", "stack_ratios"):
                    entry.pop(key, None)
            kept.append(entry)
        entries[:] = kept
    return entries


def validate(data):
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("groups"), list):
        raise ValueError("Invalid saved Groups; state was not changed")
    groups = data["groups"]
    if any(not isinstance(g, dict) or not isinstance(g.get("id"), str) or not g["id"]
           or not isinstance(g.get("label"), str) or not valid_members(g.get("members"))
           or any(key in g and g[key] not in ("stack", "side-by-side")
                  for key in ("layout", "pending_layout"))
           or ("auto_layout" in g and not isinstance(g["auto_layout"], bool))
           or ("named" in g and not isinstance(g["named"], bool))
           or not valid_ratios(g) or not valid_stack_ratios(g)
           or ("last_focused_app" in g and g["last_focused_app"] not in g["members"])
           or ("pending_layout" in g and g["pending_layout"] == g.get("layout", "stack")) for g in groups):
        raise ValueError("Invalid saved Groups; state was not changed")
    ids, members = set(), set()
    for group in groups:
        if group["id"] in ids or members.intersection(group["members"]):
            raise ValueError("Ambiguous saved Groups; state was not changed")
        ids.add(group["id"])
        members.update(group["members"])
    return groups


def write(path, groups):
    import state_files  # here, not above: flow-spaces runs after every burst of Niri events and mostly only reads
    data = {"version": 1, "groups": groups}
    validate(data)
    state_files.replace_durably(path, json.dumps(data, ensure_ascii=False).encode(), pause="groups.write")


def load(directory, create=True):
    """The registered Groups. Without ``create`` nothing is created or marked, as for a preview that must
    change nothing (ADR-0012)."""
    path = directory / "groups.json"
    marker = directory / "groups.initialized"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            migrate(data.get("groups"))
        result = validate(data)
        if create and not marker.exists():
            mark_initialized(directory)
        return result
    if marker.exists():
        raise ValueError("Group registry is missing; state was not changed")
    if not create:
        return []
    write(path, [])
    mark_initialized(directory)
    return []


def rename(groups, group_id, label):
    label = label.strip()
    if not label or len(label) > 80:
        raise ValueError("Group name must be between 1 and 80 characters")
    matches = [group for group in groups if group["id"] == group_id]
    if len(matches) != 1:
        raise ValueError("Saved Group no longer exists or is ambiguous")
    matches[0]["label"] = label
    # The name is the user's now, not one made of window titles: a workspace snapshot may carry it (ADR-0012).
    matches[0]["named"] = True
