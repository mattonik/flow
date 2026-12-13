"""Shows that the unit tests of direct resizing (the resize keys, and Group apps resized with the mouse) fail when
what they cover is switched off: each mutant is a copy of the tree (in a temporary folder) with one exact line or
value replaced, its symbols kept, and the named tests must fail.

    python3 tests/direct_resize_unit_mutants.py CHECKOUT [MUTANT...]

The guest smoke (``niri_group_direct_resize_smoke.py``) shows the same with Niri, Foot and a simulated pointer.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

src = Path(sys.argv[1])
T = "tests.test_direct_resize"
C = "tests.test_flow_controller.ResizeSettleTest"
S = "session/spaces.py"
F = "session/flow_controller.py"
M = [
 # The keys
 ("keys-never-group", S, '    if window and not window.get("is_floating") and group_of(window, groups, windows):',
  "    if False:", T),
 ("keys-layer-as-group", S, '    if window and not window.get("is_floating") and group_of(window, groups, windows):',
  "    if window and group_of(window, groups, windows):", T),
 ("keys-no-niri-step", S, '    command("action", *NIRI_RESIZE[direction])\n    return None', "    return None", T),
 ("keys-niri-step-size", S, '"narrower": ("set-column-width", "-10%")', '"narrower": ("set-column-width", "-5%")', T),
 ("keys-any-direction", S, "    if direction not in NIRI_RESIZE:\n        raise", "    if False:\n        raise", T),
 # Side by side
 ("row-fills-no-snap", S, "        if -n <= display - sum(measured) <= WIDTH_SNAP * n:",
  "        if -n <= display - sum(measured) <= n:", T),
 ("row-fills-never", S, "        if -n <= display - sum(measured) <= WIDTH_SNAP * n:", "        if False:", T),
 ("side-before-ignored", S, "for w in found] if known else group_store.ratios(group)",
  "for w in found] if False else group_store.ratios(group)", T),
 ("first-app-dragged", S, "    return max(range(len(found)), key=lambda i: abs(shares[i] - base[i]))",
  "    return 0", T),
 ("side-no-minimum", S, "        if min(values[index], values[neighbor]) < MIN_SHARE - 1e-6:\n            put_back()",
  "        if False:\n            put_back()", T),
 ("side-limits-not-put-back", S, "            put_back()\n            raise ValueError(\"An app's size limits prevent that width",
  "            raise ValueError(\"An app's size limits prevent that width", T),
 ("side-not-saved", S, "        group_store.set_ratios(group, values)\n        return True\n    found = sorted",
  "        return True\n    found = sorted", T),
 # Stacked
 ("focus-not-dragged", S, '    index = next((i for i, w in enumerate(found) if w.get("is_focused")), None)', "    index = None", T),
 ("focus-always-dragged", S, "    if index is not None and abs(shares[index] - base[index]) > slack:", "    if index is not None:", T),
 ("stack-before-ignored", S, "    if known:\n        base = [before[str(w[\"id\"])][1]", "    if False:\n        base = [before[str(w[\"id\"])][1]", T),
 ("partial-before-used", S, '    known = before and all(str(w["id"]) in before for w in found)',
  '    known = before and any(str(w["id"]) in before for w in found)', T),
 ("stack-no-slack", S, "    if abs(shares[index] - base[index]) * height <= SETTLE_SLACK:", "    if False:", T),
 ("stack-previous-neighbor", S, "    neighbor = held[1] if held else next_app(index, len(found))",
  "    neighbor = held[1] if held else (index - 1 if index > 0 else index + 1)", T),
 ("stack-no-minimum", S, "    if min(values[index], values[neighbor]) < MIN_SHARE - 1e-6 or not apply_heights(",
  "    if not apply_heights(", T),
 ("stack-not-put-back", S, "            apply_heights(ids, base, height, budget=budget)\n        except",
  "            pass\n        except", T),
 ("stack-not-saved", S, '    group_store.set_stack_ratios(group, {w["app_id"]: v for w, v in zip(found, values)})\n    return True\n\n\ndef put_back_sizes',
  "    return True\n\n\ndef put_back_sizes", T),
 ("stack-screen-not-saved", S, '        group_store.set_stack_ratios(group, {w["app_id"]: s for w, s in zip(found, shares)})\n        return True',
  "        return True", T),
 ("tabs-settled", S, "    if not height or not measured or tabbed(measured, height):\n        return False\n    shares",
  "    if not height or not measured:\n        return False\n    shares", T),
 ("tabs-left-without-heights", S, "            try:\n                restore_heights(group, found)\n            except",
  "            try:\n                pass\n            except", T),
 ("column-total-ignored", S, '    if known and abs(height - sum(before[str(w["id"])][1] for w in found)) > SETTLE_SLACK * len(found):',
  "    if False:", T),
 ("row-total-ignored", S, '        if known and abs(display - sum(before[str(w["id"])][0] for w in found)) > WIDTH_SNAP * n:',
  "        if False:", T),
 ("full-width-settled", S, "        if any(w >= display - WIDTH_SNAP for w in measured):", "        if False:", T),
 ("settle-arg-any-size", S, "                                                            and x > 0 for x in v)",
  "                                                            for x in v)", T),
 # The edge a drag held (Flow's Niri, patches/niri-resize-edges.patch)
 ("edges-ignored-side", S, '        held = held_edge(found, edges, ("left", "right"))', "        held = None", T),
 ("side-held-index-unused", S, "        index = held[0] if held else dragged(found, shares, base, WIDTH_SNAP / display)",
  "        index = dragged(found, shares, base, WIDTH_SNAP / display)", T),
 ("stack-held-before-sort", S, "    found = sorted(found, key=lambda w: position(w)[1])\n    height, measured",
  "    height, measured", T),
 ("edges-ignored-stack", S, '    held = held_edge(found, edges, ("top", "bottom"))', "    held = None", T),
 ("edges-not-parsed", S, "    return str(value.get(\"window\")), sizes or None, edges or None",
  "    return str(value.get(\"window\")), sizes or None, None", T),
 ("edges-any-shape", S, "    if not all(isinstance(v, dict) and all(isinstance(v.get(e), bool) for e in EDGES) for v in edges.values()):",
  "    if False:", T),
 ("held-side-is-next", S, "        if held.get(first) and index > 0:\n            return index, index - 1",
  "        if held.get(first) and index > 0:\n            return index, next_app(index, len(found))", T),
 ("far-side-is-previous", S, "        if held.get(second) and index + 1 < len(found):\n            return index, index + 1",
  "        if held.get(second) and index + 1 < len(found):\n            return index, index - 1", T),
 ("outer-edge-unheld", S, "        if held.get(first) or held.get(second):\n            return index, next_app(index, len(found))",
  "        if False:\n            return index, next_app(index, len(found))", T),
 ("edges-of-any-window", S, '        held = (edges or {}).get(str(window["id"])) or {}',
  "        held = next(iter((edges or {}).values()), {})", T),
 ("edges-across-taken", S, '    held = held_edge(found, edges, ("top", "bottom"))', '    held = held_edge(found, edges, ("left", "right"))', T),
 ("two-height-passes", S, "HEIGHT_PASSES = 3", "HEIGHT_PASSES = 2", T),
 ("passes-without-progress", S, "        if error > nearest - 1:\n            break", "        if False:\n            break", "tests.test_stack_heights"),
 # The controller
 ("lock-not-seen", F, "            except BlockingIOError:\n                return True\n        return False",
  "            except BlockingIOError:\n                return False\n        return False", C),
 ("no-quiet-timer", F, "        return max(self.resized_at + RESIZE_QUIET, ended", "        return max(self.resized_at, ended", C),
 ("input-idle-ignored", F, "        if not self.niri_edges and any(c.input_busy for c in self.clients):", "        if False:", C),
 ("input-idle-not-read", F, '                client.input_busy = not request["input_idle"]', "                pass", C),
 ("origin-last-size", F, "                        self.resize_origin.setdefault(ident, before)",
  "                        self.resize_origin[ident] = before", C),
 ("action-keeps-pending", F, "                self.resized, self.resize_origin, self.held, self.own = set(), {}, None, None\n",
  "                pass\n", C),
 ("missing-size-counted", F, "sized = [ident for ident, before, after in sizes if before and after and before != after]",
  "sized = [ident for ident, before, after in sizes if after and before != after]", C),
 ("settle-before-its-refresh", F, "        return max(self.resized_at + RESIZE_QUIET, ended + RESIZE_QUIET, refresh if refresh is not None else 0.0)",
  "        return max(self.resized_at + RESIZE_QUIET, ended + RESIZE_QUIET)", C),
 ("any-window-watched", F, "changed = [ident for ident in sized if ident in grouped]", "changed = sized", C),
 ("refusal-not-told", F, '            self.broadcast({"resize_refused": result["error"]})', "            pass", C),
 ("drag-not-held", F, "        if not self.resized or self.settler is not None or self.dragging:",
  "        if not self.resized or self.settler is not None:", C),
 ("flow-niri-waits-for-input", F, "        if not self.niri_edges and any(c.input_busy for c in self.clients):",
  "        if any(c.input_busy for c in self.clients):", C),
 ("edges-not-passed", F, '            settle["edges"] = {str(held[0]): held[1]}', "            pass", C),
 ("edges-not-held", F, "                    self.held = drag[:2]", "                    pass", C),
 ("edges-of-any-drag", F, "                if drag and drag[0] in changed and (drag[2] is None or now - drag[2] <= RESIZE_QUIET):",
  "                if drag:", C),
 ("edges-after-the-drag", F, "and (drag[2] is None or now - drag[2] <= RESIZE_QUIET):", ":", C),
 ("no-commits-after-the-end", F, "and (drag[2] is None or now - drag[2] <= RESIZE_QUIET):", "and drag[2] is None:", C),
 ("edges-kept-after-settle", F, "        held, self.held = self.held, None", "        held = self.held", C),
 ("drag-end-not-seen", F, "            else:\n                self.dragging.discard(ident)", "            else:\n                pass", C),
 ("closed-still-dragging", F, '                self.dragging.discard((event[name] or {}).get("id"))', "                pass", C),
 ("window-changed-not-read", F, '            self.drags([(window.get("id"), window.get("layout"))], now)', "            pass", C),
 ("windows-not-read", F, "                self.drags([(w.get(\"id\"), w.get(\"layout\")) for w in windows if isinstance(w, dict)], now)",
  "                pass", C),
 ("reconnect-keeps-drags", F, "        self.niri_edges, self.dragging, self.drag, self.held = False, set(), None, None  # another Niri may answer",
  "        pass", C),
 ("reconnect-keeps-edge-niri", F, "        self.niri_edges, self.dragging, self.drag, self.held = False, set(), None, None  # another Niri may answer",
  "        self.dragging, self.drag, self.held = set(), None, None", C),
 ("settle-before-the-end-quiet", F, "        ended = self.drag[2] if self.drag and self.drag[2] is not None else 0.0",
  "        ended = 0.0", C),
 ("action-keeps-held", F, "                self.resized, self.resize_origin, self.held, self.own = set(), {}, None, None",
  "                self.resized, self.resize_origin, self.own = set(), {}, None", C),
 ("settle-not-counted-busy", F, "        if self.settler is not None:\n            return True\n        with",
  "        if False:\n            return True\n        with", C),
 # An app's own size, the late end of a Flow action: the saved sizes put back
 ("own-never", F, "                self.own = (gap if", "                self.own = None and (gap if", C),
 ("recovery-never-seen-running", F, "                except BlockingIOError:\n                    return True\n        except (KeyError",
  "                except BlockingIOError:\n                    return False\n        except (KeyError", C),
 ("recovery-sizes-not-seen", F, "if busy or (sized and self.recovering()):", "if busy:", C),
 ("recovery-settled-at-once", F, "        if self.recovering():\n            self.resized_at = now", "        if False:\n            self.resized_at = now", C),
 ("recovery-settle-asked-at-once", F, "            self.resized_at = now  # asked again in RESIZE_QUIET", "            pass", C),
 ("letgo-never-watched", F, "its let-go is watched for (a settle's end is settled())\n                    self.letgo_due = now + BUSY_RETRY",
  "its let-go is watched for (a settle's end is settled())\n                    pass", C),
 ("letgo-look-lifts-nothing", F, "            else:\n                self.let_go(now)\n", "            else:\n                self.letgo_due = None\n", C),
 ("letgo-commit-before-look", F, "                self.let_go(now)  # the locks went", "                pass  # the locks went", C),
 ("letgo-recovery-not-waited", F, "            if self.session_locked() or self.recovering():", "            if self.session_locked():", C),
 ("own-limit-for-all-groups", F, 'times = self.put_backs.setdefault(group["group_id"], [])',
  'times = self.put_backs.setdefault("all", [])', C),
 ("recovery-held-with-no-runtime-folder", F, "no runtime folder or Niri socket: no recovery here\n            return False",
  "no runtime folder or Niri socket: no recovery here\n            return True", C),
 ("own-only-group-sizes-seen", F, "busy = bool(sized) and self.flow_busy()", "busy = bool(changed) and self.flow_busy()", C),
 ("own-no-afterglow", F, "gap if gap is not None and gap <= AFTERGLOW and", "gap if gap is not None and", C),
 ("own-first-change-only", F, "                self.own = (gap if", "                self.own = self.own if self.resized else (gap if", C),
 ("own-action-not-seen", F, "self.flow_seen, self.after_settle = now, False", "self.after_settle = False", C),
 ("own-action-as-settle", F, "self.flow_seen, self.after_settle = now, False", "self.flow_seen = now", C),
 ("own-settle-end-not-seen", F, "self.flow_seen, self.after_settle = time.monotonic(), True", "self.after_settle = True", C),
 ("own-settle-end-as-action", F, "self.flow_seen, self.after_settle = time.monotonic(), True",
  "self.flow_seen, self.after_settle = time.monotonic(), False", C),
 ("own-input-after-actions-too", F, "not (self.after_settle and self.touched)", "not self.touched", C),
 ("own-input-never", F, "not (self.after_settle and self.touched)", "not False", C),
 ("own-touch-not-kept", F, "(self.touched if self.resized else False) or", "False or", C),
 ("own-touch-never-reset", F, "(self.touched if self.resized else False) or", "self.touched or", C),
 ("own-before-edges", F, '        if held:\n            settle["edges"]', '        if held and own is None:\n            settle["edges"]', C),
 ("own-no-limit", F, "            if len(times) >= OWN_PUT_BACKS:", "            if False:", C),
 ("own-never-forgotten", F,
  "            self.put_backs = {g: kept for g, times in self.put_backs.items()\n                              if (kept := [t for t in times if now - t < OWN_WINDOW])}",
  "            pass", C),
 ("own-counted-as-settle", F, 'self.stats["own_put_backs" if settle.get("own") else "settles"] += 1',
  'self.stats["settles"] += 1', C),
 ("own-gap-not-kept", F, "            self.own_gaps.append(round(own * 1000))", "            pass", C),
 ("own-arg-truthy", S, 'value.get("own") is True', 'bool(value.get("own"))', T),
 ("own-settles", S, "        if own:\n            put_back_sizes(", "        if False:\n            put_back_sizes(", T),
 ("put-back-stack-nothing", S, "        return restore_heights(group, found) is not None", "        return False", T),
 ("put-back-row-no-widths", S, '            for member, ratio in zip(found, ratios):\n                command("action", "set-window-width"',
  '            for member, ratio in []:\n                command("action", "set-window-width"', T),
 ("put-back-row-asked-again", S, "or widths_settled(measured, ratios, display)", "or False", T),
 ("put-back-full-width", S, "or any(w >= display - WIDTH_SNAP for w in measured)):", "or False):", T),
 ("put-back-other-members", S, "if (not measured or len(ratios) != len(found) or widths_settled",
  "if (not measured or widths_settled", T),
 ("put-back-no-wait", S, "            settled_ratios([w[\"id\"] for w in found], ratios, workspace, display)\n            return True",
  "            return True", T),
 ("put-back-raises", S, "    except (OSError, subprocess.SubprocessError, ValueError):\n        return False  # it left",
  "    except ZeroDivisionError:\n        return False  # it left", T),
]
only = sys.argv[2:]
bad = 0
# First the tree as it is: each module the mutants name must pass, or a failure below proves nothing.
for module in sorted({tests for *_, tests in M if not only or _[0] in only}):
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "t"
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs", "*.png"))
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", module], cwd=dst, capture_output=True, text=True,
                           timeout=300)
        tail = (r.stderr.strip().splitlines() or [""])[-1]
        print(f"{'ok  ' if r.returncode == 0 else 'BROKEN'} unchanged: {module} {'passes' if r.returncode == 0 else 'fails'} ({tail})")
        bad += r.returncode != 0
for name, path, old, new, tests in M:
    if only and name not in only:
        continue
    with tempfile.TemporaryDirectory() as tmp:
        dst = Path(tmp) / "t"
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "docs", "*.png"))
        f = dst / path
        text = f.read_text()
        if text.count(old) != 1:
            print(f"BROKEN {name}: old text found {text.count(old)} times"); bad += 1; continue
        f.write_text(text.replace(old, new))
        r = subprocess.run([sys.executable, "-B", "-m", "unittest", tests], cwd=dst, capture_output=True, text=True,
                           timeout=300)
        tail = (r.stderr.strip().splitlines() or [""])[-1]
        failures = int(m.group(1)) if (m := re.search(r"failures=(\d+)", tail)) else 0
        errors = int(m.group(1)) if (m := re.search(r"errors=(\d+)", tail)) else 0
        if r.returncode != 0 and failures and not errors:
            print(f"ok   {name}: {tests} fails ({tail})")
        elif r.returncode != 0:
            # An error (a test that could not run) is not the mutation caught.
            print(f"?    {name}: {tests} fails without a clean failure ({tail})"); bad += 1
        else:
            print(f"MISS {name}: {tests} still passes ({tail})"); bad += 1
print(f"{bad} missed or broken")
