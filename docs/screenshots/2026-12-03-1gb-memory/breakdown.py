import re, sys
def cat(path):
    if not path: return "anon (heap, JS, Qt objects)"
    if path.startswith("[heap]"): return "anon (heap, JS, Qt objects)"
    if path.startswith("[stack"): return "stack"
    if "/dev/dri" in path or "drm" in path: return "GPU buffers (/dev/dri)"
    if path.startswith("/memfd:") or "wayland" in path or "shm" in path: return "shared buffers (memfd/shm)"
    if re.search(r"\.(ttf|otf|ttc|pcf)", path) or "font" in path.lower(): return "fonts"
    if ".so" in path: return "libraries"
    if "cache" in path: return "caches (qmlc, fontconfig)"
    return "other files: " + path.split("/")[-1][:30]
for pid in sys.argv[1:]:
    tot = {}; cur = None
    for line in open(f"/proc/{pid}/smaps"):
        if re.match(r"^[0-9a-f]+-[0-9a-f]+ ", line):
            parts = line.split(None, 5); cur = cat(parts[5].strip() if len(parts) > 5 else "")
        elif line.startswith("Pss:"):
            tot[cur] = tot.get(cur, 0) + int(line.split()[1])
        elif line.startswith("SwapPss:"):
            tot["(in zram) " + cur] = tot.get("(in zram) " + cur, 0) + int(line.split()[1])
    name = open(f"/proc/{pid}/comm").read().strip()
    print(f"== {name} {pid}: PSS {sum(v for k, v in tot.items() if not k.startswith('(in')) / 1024:.1f} MiB, SwapPss {sum(v for k, v in tot.items() if k.startswith('(in')) / 1024:.1f} MiB")
    for k, v in sorted(tot.items(), key=lambda kv: -kv[1])[:9]:
        print(f"   {v/1024:7.1f} MiB  {k}")
