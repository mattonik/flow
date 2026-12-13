#!/usr/bin/env python3
"""Each of these judgements of flow-air-check (session/air_check.py) must fail a test of tests/test_air_check.py when it is
neutralised in a copy, with every name kept. Prints one line per mutant and exits 1 if any survived. The copy is in a temporary folder.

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
    ("kernel-unreadable-passes", [('line(PASS, "machine", "kernel", kernel) if kernel', 'line(PASS, "machine", "kernel", kernel) if True')]),
    ("memory-unreadable-passes", [("    if meminfo:\n", "    if True:\n        meminfo = meminfo or re.match('(0)', '0')\n")]),
    ("threads-uncounted", [('threads = len(re.findall(r"^processor\\s*:", cpuinfo, re.M))', "threads = 1")]),
    # Check 1.
    ("generation-unmatched", [('if machine.link(f"{profiles}/system-{n}-link") == booted', "")]),
    ("switch-unnoticed", [('status = "the current one" if booted == current else', 'status = "the current one" if True else')]),
    ("no-booted-system-passes", [("if not booted:", "if False:")]),
    ("no-fallback-generation-passes", [("        if earlier:\n", "        if True:\n            earlier = earlier or [0]\n")]),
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
    ("running-shell-unread", [("    elif shell != (str(low), str(critical)):\n", "    elif False:\n")]),
    ("no-shell-passes", [("    if shell is None:\n", "    if False:\n")]),
    ("any-quickshell", [(' or b"/etc/flow/shell.qml" not in argv', "")]),
    ("policy-unchecked", [('    if conf.get("UsePercentageForPolicy") != "true":\n', "    if False:\n")]),
    ("order-unchecked", [("not action < critical < low", "False")]),
    # Check 6.
    ("camera-option-ignored", [('if flag(machine, "FLOW_AIR_CAMERA"):', "if True:")]),
    ("any-video-device", [('if driver == "facetimehd":', "if True:")]),
    ("any-node-is-a-mic", [('if props.get("media.class") == "Audio/Source"', 'if props.get("media.class")')]),
    ("pw-dump-garbage-is-empty", [("    except json.JSONDecodeError:\n        objects = None\n", "    except json.JSONDecodeError:\n        objects = []\n")]),
    # Check 7.
    ("figma-option-ignored", [('if not flag(machine, "FLOW_AIR_FIGMA_FONTS"):', "if False:")]),
    ("figma-option-assumed-off", [('if not flag(machine, "FLOW_AIR_FIGMA_FONTS"):', "if True:")]),
    ("figma-status-ignored", [('.get("fontFiles") if status == 200 else None', '.get("fontFiles")')]),
    ("figma-no-fonts-passes", [("            if not fonts:\n", "            if False:\n")]),
    ("figma-any-value-is-a-font", [("sum(len(fonts) for fonts in files.values() if isinstance(fonts, list))",
                                    "sum(1 for fonts in files.values())")]),
    ("figma-garbage-is-no-fonts", [("        except (json.JSONDecodeError, AttributeError):\n            files = None\n",
                                    "        except (json.JSONDecodeError, AttributeError):\n            files = {}\n")]),
    ("figma-files-counted-as-fonts", [("fonts = sum(len(fonts) for fonts in files.values() if isinstance(fonts, list))",
                                       "fonts = len(files)")]),
    ("figma-fontconfig-ignored", [("missing = sorted(wanted - set(files))", "missing = []")]),
    ("figma-fontconfig-unread-passes", [("            elif rc != 0:\n", "            elif False:\n")]),
    ("figma-bitmaps-wanted", [("if f.lower().endswith(FONT_EXTENSIONS)}", "}")]),
    ("figma-extension-case", [("if f.lower().endswith(FONT_EXTENSIONS)}", "if f.endswith(FONT_EXTENSIONS)}")]),
    ("figma-plural-always", [("{'' if n == 1 else 's'}", "s")]),
    ("figma-state-unread", [('state = out.strip() if rc == 0 and out.strip() else "unknown"', 'state = "unknown"')]),
    ("figma-real-file-unasked", [('    lines.append(line(MANUAL, "check 7", "a real file",', '    0 and lines.append(line(MANUAL, "check 7", "a real file",')]),
    ("figma-connect-unsaid", [("Permissions and helpers, Apps on device, choose Connect", "")]),
    ("http-error-is-nothing", [("        error.close()\n        return error.code,", "        error.close()\n        return 0,")]),
    ("http-nothing-raises", [("    except (OSError, http.client.HTTPException):\n        return 0,", "    except ValueError:\n        return 0,")]),
    ("http-not-http-raises", [("    except (OSError, http.client.HTTPException):\n", "    except OSError:\n")]),
    ("http-through-proxy", [("urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url,", "urllib.request.urlopen(url,")]),
    # Check 8.
    ("one-output-passes", [("if len(shown) >= 2:", "if len(shown) >= 1:")]),
    ("no-output-is-manual", [('return [line(FAIL, "check 8", "outputs", "Niri has no output on")]', 'return [line(MANUAL, "check 8", "outputs", "Niri has no output on")]')]),
    ("off-outputs-counted", [("        if logical:\n", "        if logical or True:\n            logical = logical or {'width': 0, 'height': 0, 'scale': 1.0}\n")]),
    # Check 4.
    ("lid-unchecked", [("if lid not in SUSPENDING:", "if False:")]),
    ("external-not-defaulted", [("external = external or lid", "external = external")]),
    ("external-unchecked", [("if external not in SUSPENDING:", "if False:")]),
    ("can-suspend-unchecked", [('if can[0] not in ("yes", "challenge"):', "if False:")]),
    ("lock-delay-unchecked", [("if delay < LOCK_DELAY_USEC:", "if False:")]),
    ("lock-delay-off-by-one", [("if delay < LOCK_DELAY_USEC:", "if delay < LOCK_DELAY_USEC - 1:")]),
    ("only-suspend-suspends", [('SUSPENDING = ("suspend", "suspend-then-hibernate", "hybrid-sleep")', 'SUSPENDING = ("suspend",)')]),
    ("any-inhibitor-locks", [('"sleep" in row[0].split(":") and row[1] == "swayidle" and row[3] == "delay"', "True")]),
    ("block-is-a-delay", [('and row[3] == "delay"', "")]),
    ("anyone-locks", [('and row[1] == "swayidle"', "")]),
    ("inhibitors-unread-pass", [("        inhibitors = None\n    if inhibitors is None:", "        inhibitors = [['sleep', 'swayidle', '', 'delay']]\n    if inhibitors is None:")]),
    ("logind-silence-passes", [("if len(values) != 4 or len(can) != 1:", "if False:")]),
    ("busctl-failure-unsaid", [("    if rc != 0 or can_rc != 0:\n", "    if False:\n")]),
    # The commands.
    ("missing-is-1", [("    except FileNotFoundError:\n        return 127,", "    except FileNotFoundError:\n        return 1,")]),
    ("hang-is-0", [("    except subprocess.TimeoutExpired:\n        return 124,", "    except subprocess.TimeoutExpired:\n        return 0,")]),
    ("no-timeout", [("capture_output=True, text=True, timeout=timeout)", "capture_output=True, text=True)")]),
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
