#!/usr/bin/env python3
"""Each judgement of flow-air-check (session/air_check.py) must fail a test of tests/test_air_check.py when it is neutralised
in a copy, with every name kept. Prints one line per mutant and exits 1 if any survived. The copy is in a temporary folder.

    python3 tests/air_check_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
work = Path(tempfile.mkdtemp(prefix="air-check-mutants-")) / "tree"
M = [
    # The machine.
    ("any-model", [('if model and model.startswith("MacBookAir"):', "if model:")]),
    ("any-gpu-driver", [('if any(driver == "i915" for driver, _ in cards):', "if cards:")]),
    ("any-pci-class-is-wifi", [('.startswith("0x0280"):', '.startswith("0x0"):')]),
    ("bcm4360-unnamed", [("{' (Broadcom BCM4360)' if ident == BCM4360 else ''}", "")]),
    ("threads-uncounted", [('threads = len(re.findall(r"^processor\\s*:", cpuinfo, re.M))', "threads = 1")]),
    # Check 1.
    ("generation-unmatched", [('if machine.link(f"{profiles}/system-{n}-link") == booted', "")]),
    ("switch-unnoticed", [('status = "the current one" if booted == current else', 'status = "the current one" if True else')]),
    ("no-booted-system-passes", [("if not booted:", "if False:")]),
    ("any-recorded-image", [('if loaded and re.fullmatch(r"\\\\EFI\\\\BOOT\\\\BOOT\\w+\\.EFI", loaded, re.I):', "if loaded:")]),
    ("any-fallback-name", [('if re.fullmatch(r"boot\\w+\\.efi", n, re.I)', "")]),
    ("any-loader", [("if is_systemd_boot:", "if True:")]),
    ("no-fallback-passes", [("    if not fallback:\n", "    if False:\n")]),
    # Check 5.
    ("wl-assumed", [('if module_loaded(machine, "wl"):', "if True:")]),
    ("wl-option-ignored", [('if flag(machine, "FLOW_AIR_BROADCOM_WIFI"):', "if True:")]),
    ("bcm4360-not-needed", [("elif has_bcm4360:", "elif False:")]),
    ("kernel-driver-unnamed", [('for m in ("b43", "bcma", "ssb", "brcmsmac") if', "for m in () if")]),
    ("ethernet-is-wifi", [('row[1] == "wifi"', 'row[1] != "loopback"')]),
    ("any-state-connected", [('if row[2] == "connected"', "if row[2]")]),
    ("nmcli-failure-passes", [("    if rc != 0:\n        reason = ", "    if False:\n        reason = ")]),
    ("no-power-supply-passes", [('fields.get("power supply") != "yes" or ', "")]),
    ("battery-disagreement-passes", [("PASS if abs(level - capacity) <= 3 else FAIL", "PASS")]),
    ("thresholds-unchecked", [("if (low, critical) == wanted:", "if True:")]),
    # Check 6.
    ("camera-option-ignored", [('if flag(machine, "FLOW_AIR_CAMERA"):', "if True:")]),
    ("any-video-device", [('if driver == "facetimehd":', "if True:")]),
    ("any-node-is-a-mic", [('if props.get("media.class") == "Audio/Source"', 'if props.get("media.class")')]),
    # Check 8.
    ("one-output-passes", [("if len(shown) >= 2:", "if len(shown) >= 1:")]),
    ("off-outputs-counted", [("        if logical:\n", "        if logical or True:\n            logical = logical or {'width': 0, 'height': 0, 'scale': 1.0}\n")]),
    # Check 4.
    ("lid-unchecked", [("if lid not in SUSPENDING:", "if False:")]),
    ("external-not-defaulted", [("external = external or lid", "external = external")]),
    ("external-unchecked", [("if external not in SUSPENDING:", "if False:")]),
    ("can-suspend-unchecked", [('if can[0] not in ("yes", "challenge"):', "if False:")]),
    ("lock-delay-unchecked", [("if delay < LOCK_DELAY_USEC:", "if False:")]),
    ("logind-silence-passes", [("if len(values) != 4 or len(can) != 1:", "if False:")]),
    # The command.
    ("failures-exit-0", [("return 1 if any(row[0] == FAIL for row in lines) else 0", "return 0")]),
    ("report-not-written", [("        Path(args.output).write_text(text)\n", "        pass\n")]),
]
only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
bad = []
for name, replacements in M:
    if only and name not in only:
        continue
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    f = work / "session" / "air_check.py"
    t = f.read_text()
    for old, new in replacements:
        assert t.count(old) == 1, (name, old, t.count(old))
        t = t.replace(old, new)
    f.write_text(t)
    r = subprocess.run([sys.executable, "-m", "unittest", "-v", "tests.test_air_check"], cwd=work, capture_output=True,
                       text=True, timeout=120)
    fails = [line for line in r.stderr.splitlines() if line.startswith(("FAIL:", "ERROR:"))]
    caught = r.returncode != 0
    print(f"{'caught' if caught else 'MISSED'}  {name}: {fails[0] if fails else r.stderr.strip().splitlines()[-1]}",
          flush=True)
    if not caught:
        bad.append(name)
shutil.rmtree(work.parent, ignore_errors=True)
print("missed:", bad or "none")
sys.exit(1 if bad else 0)
