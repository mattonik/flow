"""Trim a saved ``pw-dump`` to what tests/test_in_use.py reads: nodes, links and clients, with a few props.

    python3 tests/in_use/trim.py DUMP.json > tests/in_use/NAME.json

The dumps come from the guest: tests/niri_call_smoke.py --dumps DIR (with --pipewire-camera or without), and
tests/niri_bluetooth_smoke.py with FLOW_BT_PWDUMP=DIR.
"""
import json
import sys

KEEP = {
    "PipeWire:Interface:Node": ("media.class", "node.name", "client.id", "device.id", "object.path",
                                "application.process.binary", "application.process.id"),
    "PipeWire:Interface:Client": ("application.name", "application.process.binary", "application.process.id"),
    "PipeWire:Interface:Link": (),
}


def trim(objects):
    kept = []
    for obj in objects:
        keys = KEEP.get(obj.get("type"))
        if keys is None:
            continue
        info = obj.get("info") or {}
        props = info.get("props") or {}
        out = {"id": obj["id"], "type": obj["type"], "info": {"props": {k: props[k] for k in keys if k in props}}}
        if obj["type"] == "PipeWire:Interface:Link":
            out["info"].update({k: info.get(k) for k in ("output-node-id", "input-node-id", "state")})
        kept.append(out)
    return kept


if __name__ == "__main__":
    json.dump(trim(json.load(open(sys.argv[1]))), sys.stdout, indent=1)
    sys.stdout.write("\n")
