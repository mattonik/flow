#!/usr/bin/env python3
"""Each counting rule and hook of ADR-0020's daily log (session/trial_log.py, and where the controller, flow-spaces,
the lock and recovery append to it) must fail a unit test when its behaviour is neutralised in a copy of the tree,
with every name kept. Prints one line per mutant and exits 1 if any survived.

    python3 tests/trial_log_unit_mutants.py [NAME,NAME...]
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).parents[1]
T, C, S, L, R = "trial_log.py", "flow_controller.py", "spaces.py", "flow_lock.py", "restore.py"
TESTS = ["test_trial_log", "test_flow_controller.TrialLogTest", "test_flow_controller.MainTest",
         "test_flow_controller.UnitOfTest",
         "test_oom_notice.WatchTest.test_a_kill_is_a_crash_in_the_daily_log_with_its_place"]
M = [
    # Recording.
    (T, "records-without-the-flag", [('    return os.environ.get("FLOW_TRIAL_LOG") == "1"\n', "    return True\n")]),
    (T, "no-record", [("            os.write(fd, (json.dumps(", "            0 and os.write(fd, (json.dumps(")]),
    # Rearrangements: what counts.
    (T, "every-event-a-rearrangement", [("if i == 0 or t - found[i - 1][0] > GAP]", "if True]")]),
    (T, "one-rearrangement-a-day", [("if i == 0 or t - found[i - 1][0] > GAP]", "if i == 0]")]),
    (T, "rearranged-places-unnamed", [("cell(len(rearranged), tally(rearranged),", "cell(len(rearranged), [],")]),
    (T, "rearranged-places-not-tallied", [('[f"{name} ({n})" if n > 1 else name for', "[name for")]),
    (T, "any-window-counts", [('            if after.get("id") in self.places:\n                hand.append((after["id"], kind))\n',
                               '            hand.append((after["id"], kind))\n')]),
    (T, "close-after-a-change-ignored", [("        self.pending = [(t, names) for t, names in self.pending if now - t >= SETTLE]\n", "")]),
    (T, "judged-at-once", [("        while self.pending and now - self.pending[0][0] >= SETTLE:",
                            "        while self.pending:")]),
    (T, "never-due", [("        return self.pending[0][0] + SETTLE if self.pending else None", "        return None")]),
    (C, "controller-never-records-due", [("        if self.trial:\n            self.trial_due(now)\n", "")]),
    (T, "shell-back-before-the-end-folded", [("min(t, event[\"t\"]) < at < max(t, event[\"t\"])", "False")]),
    (T, "shell-at-a-clean-log-out-counts", [('    session_ends = [e["t"] for e in events + following if e["kind"] == "session-end"]',
                                             '    session_ends = [e["t"] for e in events + following if e["kind"] == "session-end"'
                                             ' and e.get("result") not in (None, "success")]')]),
    (T, "flow-made-counts", [(" or now - self.opened < SETTLE or flow_made():", " or now - self.opened < SETTLE:")]),
    (T, "reflow-counts", [(" or now - self.opened < SETTLE or flow_made():", " or flow_made():")]),
    (T, "display-change-counts", [("if not hand or len(sized_columns) > 1 or", "if not hand or")]),
    (T, "neighbour-column-counts", [(' and _column(before) is not None and after.get("is_focused"):',
                                     ' and _column(before) is not None:')]),
    (T, "workspace-move-ignored", [('            elif before.get("workspace_id") != after.get("workspace_id") and',
                                    '            elif False and before.get("workspace_id") != after.get("workspace_id") and')]),
    (T, "size-ignored", [("            if _size(before) and _size(after) and _size(before) != _size(after):",
                          "            if False:")]),
    (T, "never-again-after-the-first", [("            if t - self.last > GAP:\n",
                                         '            if self.last == float("-inf"):\n')]),
    (T, "flow-mark-never-recent", [(") - path.stat().st_mtime < FLOW_GRACE", ") - path.stat().st_mtime < 0")]),
    (T, "titles-name-places", [('    places = {}\n    for space in state.get("spaces") or []:',
                                '    apps = {w.get("id"): w.get("title") or "" for w in state.get("all_windows") or []}\n'
                                '    places = {}\n    for space in state.get("spaces") or []:')]),
    # Crashes.
    (T, "shell-never-back", [('            back = next((e["t"] for e in later if e["kind"] == "unit-start" and',
                              '            back = next((e["t"] for e in [] if e["kind"] == "unit-start" and')]),
    (T, "shell-crash-twice-with-the-session", [("                continue  # the shell ended with the session\n",
                                                "                pass  # the shell ended with the session\n")]),
    (T, "clean-session-end-is-a-crash", [('        if kind == "session-end" and event.get("result") not in (None, "success"):',
                                          '        if kind == "session-end":')]),
    (T, "session-lost-unlisted", [('            out.append("session (ended without stopping', '            0 and out.append("session (ended without stopping')]),
    (T, "place-back-before-the-crash", [('                           and e["t"] >= event["t"] for e in everything)',
                                         '                           for e in everything)')]),
    (T, "back-by-file-order", [('                           and e["t"] >= event["t"] for e in everything)',
                                '                           and e["t"] >= event["t"]'
                                ' for e in everything[everything.index(event) + 1:])')]),
    (T, "back-in-any-place", [(' and e.get("pin") == pin and e.get("app")', ' and e.get("app")')]),
    (T, "back-with-any-app", [(' and e.get("app") == event.get("app")\n', '\n')]),
    (T, "back-with-any-window-marker", [(' and e.get("app") == event.get("app")\n', ' and e.get("app") in (event.get("app"), "*")\n')]),
    (T, "unpinned-crash-judged-back", [("            if pin:\n", "            if True:\n")]),
    (T, "crash-once-per-window", [('            if first is not None and abs(event["t"] - first[0]["t"]) <= SAME_CRASH:',
                                   "            if False:")]),
    (T, "reused-pid-one-crash", [('            if first is not None and abs(event["t"] - first[0]["t"]) <= SAME_CRASH:',
                                  "            if first is not None:")]),
    (T, "crash-first-place-only", [('                    first[2].append((event.get("place"), event.get("pin")))\n',
                                    "                    pass\n")]),
    (T, "oomd-kills-of-an-app-merged", [('(None, event.get("app"), event.get("signal"), event["t"])',
                                         '(None, event.get("app"), event.get("signal"))')]),
    (T, "crash-by-app-id", [("{app_label(event['app'], name) if event.get('app')", "{event['app'] if event.get('app')")]),
    (T, "crash-pid-unrecorded", [("app=app, pid=pid, signal=signal_", "app=app, signal=signal_")]),
    (T, "journal-asked-every-second", [("        pause = min(pause * 2, 8.0, max(deadline - clock(), 0.1))\n",
                                        "        pause = 1.0\n")]),
    (T, "lost-day-scan-only-since-day", [("                if day >= day_of(since):", "                if day == day_of(since):")]),
    (T, "session-lost-on-the-next-sessions-day", [('        record("session-lost", t=last, since=since)',
                                                   '        record("session-lost", since=since)')]),
    (T, "shell-fold-one-sided", [('            if any(abs(event["t"] - t) <= SAME_CRASH', '            if any(t - event["t"] <= SAME_CRASH')]),
    (T, "place-back-today-only", [("    everything = events + following\n", "    everything = events\n")]),
    (T, "shell-back-today-only", [('        kind, later = event["kind"], events[i + 1:] + following\n',
                                   '        kind, later = event["kind"], events[i + 1:]\n')]),
    (T, "controller-never-back", [('            back = next((e["t"] for e in later if e["kind"] == "controller-start"',
                                   '            back = next((e["t"] for e in [] if e["kind"] == "controller-start"')]),
    (T, "clean-unit-stop-recorded", [('    if result in ("", "success"):\n        return None\n', "")]),
    (T, "lost-session-unseen", [("    if isinstance(open_, dict):\n        # The lost", "    if False:\n        # The lost")]),
    (T, "any-core-dump", [('        if str(entry.get("COREDUMP_PID")) == str(pid):', "        if True:")]),
    (T, "journal-asked-once", [("        if clock() >= deadline:\n            return None\n", "        return None\n")]),
    # Lost places.
    (T, "lost-unlisted", [('            out.extend(f"{name} (after', '            0 and out.extend(f"{name} (after')]),
    (T, "unlock-loses-every-place", [('lost=[places[i]["name"] for i in expected if not places[i]["open"]])',
                                      'lost=[places[i]["name"] for i in expected])')]),
    (T, "resume-never", [("    slept = asleep() - float(before.get(\"asleep\") or 0) > 2.0\n", "    slept = False\n")]),
    (T, "login-expects-every-pin", [('if p["apps"] and set(p["apps"]) <= saved]', 'if p["apps"]]')]),
    (T, "login-always-a-restart", [('("log out" if last == boot else "restart")', '"restart"')]),
    (T, "disconnected-pins-expected", [('if p.get("display_state") == "connected"]', ']')]),
    (T, "set-aside-unsaid", [('        note = "session set aside"', "        pass")]),
    (T, "group-pin-named-by-its-first-app", [('pin.get("members") or [pin.get("app_id") or ""])', '[pin.get("app_id") or ""])')]),
    (T, "available-place-lost", [('"open": bool(pin.get("window_ids") or pin.get("available"))', '"open": bool(pin.get("window_ids"))')]),
    (T, "lock-asleep-ignored", [('"asleep": asleep() if slept is None else slept}', '"asleep": asleep()}')]),
    (T, "lock-niri-error-raised", [("    except (OSError, ValueError, subprocess.SubprocessError) as exc:\n        print(f\"flow-trial-log: places at lock",
                                    "    except (OSError, ValueError) as exc:\n        print(f\"flow-trial-log: places at lock")]),
    (T, "unlock-niri-error-raised", [('    except (OSError, ValueError, subprocess.SubprocessError) as exc:\n        return record("places", moment="unlock"',
                                      '    except (OSError, ValueError) as exc:\n        return record("places", moment="unlock"')]),
    (T, "login-niri-error-raised", [('    except (OSError, ValueError, subprocess.SubprocessError) as exc:\n        return record("places", moment=moment',
                                     '    except (OSError, ValueError) as exc:\n        return record("places", moment=moment')]),
    (T, "workspace-move-to-nowhere-counts", [(' and after.get("workspace_id") is not None:', ":")]),
    (T, "lock-note-kept", [('    if path:\n        path.unlink(missing_ok=True)\n    if not isinstance(before, dict)',
                            '    if not isinstance(before, dict)')]),
    # The line.
    (T, "edits-ignored", [('            result.update({k: v for k, v in event.items() if k not in ("t", "kind")})',
                           "            pass")]),
    (T, "corrections-ignored", [("    if corrected is None or corrected == count:\n", "    if True:\n")]),
    (T, "pipes-unescaped", [('    return str(value).replace("|", "\\\\|")', "    return str(value).replace(\"|\", \"|\")")]),
    (T, "export-drops-other-systems", [("                    and (cells[1] != SYSTEM or cells[0] not in recorded):",
                                        "                    and False:")]),
    (T, "export-drops-floe-days-it-lacks", [("                    and (cells[1] != SYSTEM or cells[0] not in recorded):",
                                             "                    and cells[1] != SYSTEM:")]),
    (T, "dates-unchecked", [('    today.add_argument("--date", type=_date)', '    today.add_argument("--date")')]),
    (T, "add-needs-the-flag", [("record(\"edit\", t=t, force=True, **{", "record(\"edit\", t=t, **{")]),
    (T, "controller-exit-always-crashed", [('        how = f"exit status {args.code}" if args.status in ("0", "") else "crashed"',
                                            '        how = "crashed"')]),
    (T, "missed-unchecked", [("        if args.missed is not None and not re.match(", "        if False and not re.match(")]),
    (T, "newest-generation-not-chosen", [("            found = max(found or 0, int(number.group(1)))",
                                          "            found = min(found or 10**9, int(number.group(1)))")]),
    # The controller.
    (C, "controller-reads-no-events", [("            self.trial_event(name, event[name] or {}, now)\n",
                                        "            pass\n")]),
    (C, "controller-ignores-flows-mark", [("lambda: self.flow_busy() or trial_log.flow_acted_recently())",
                                          "lambda: self.flow_busy())")]),
    (C, "controller-ignores-flows-lock", [("lambda: self.flow_busy() or trial_log.flow_acted_recently())",
                                          "lambda: trial_log.flow_acted_recently())")]),
    (C, "closed-between-refreshes-unseen", [("                self.pins_missing[(pin, app)] = sum(", "                _ = sum(")]),
    (C, "count-of-every-app", [("if self.window_pins.get(i) == pin and (w.get(\"app_id\") or \"\") == app)",
                                "if self.window_pins.get(i) == pin)")]),
    (C, "count-of-every-place", [("if self.window_pins.get(i) == pin and (w.get(\"app_id\") or \"\") == app)",
                                  "if (w.get(\"app_id\") or \"\") == app)")]),
    (C, "unknown-window-waited-for", [("            if pin and window:\n", "            if pin:\n")]),
    (T, "unplaced-crash-given-a-pinned-place", [("        if signal_:\n            return record(",
                                                 "        if signal_:\n            if not place:\n"
                                                 "                pin, place = \"web\", \"Firefox\"\n            return record(")]),
    (C, "controller-no-core-check", [("                self.check_closed(window, pin)\n", "                pass\n")]),
    (C, "controller-checks-each-window", [("        if key in self.checkers and self.checkers[key].poll() is None:\n"
                                           "            return\n", "")]),
    (C, "controller-checks-each-process-once", [("        key = (pid, pin or place)\n", "        key = (pid, None)\n")]),
    (C, "controller-checker-without-pin", [('+ (["--pin", pin] if pin else [])', "+ []")]),
    (C, "controller-checkers-kept", [("            self.checkers = {key: checker for key, checker in self.checkers.items()"
                                      " if checker.poll() is None}", "            pass")]),
    (C, "controller-no-place-back", [('                    trial_log.record("place-back", pin=pin, app=app, place=places.get(windows[0]))\n',
                                      "                    pass\n")]),
    (C, "controller-place-back-unnamed", [("place=places.get(windows[0]))", "place=None)")]),
    (C, "controller-sibling-window-is-back", [("                if len(windows) >= had:\n", "                if windows:\n")]),
    (C, "controller-missing-forgotten", [("                    missing[(pin, app)] = had\n", "                    pass\n")]),
    (C, "controller-unpinned-kept-missing", [("                if pin not in present:\n                    continue  # unpinned meanwhile\n",
                                              "                if pin not in present:\n                    missing[(pin, app)] = had\n"
                                              "                    continue  # unpinned meanwhile\n")]),
    (C, "controller-never-due", [("                    self.rearrangements.next_due() if self.trial else None):",
                                  "                    None):")]),
    (C, "oomd-crash-unrecorded", [('                        trial_log.record("app-crash", t=killed_at,',
                                   '                        0 and trial_log.record("app-crash", t=killed_at,')]),
    (C, "oomd-crash-no-pin", [("self.pid_units.get(pids.get(i)), (place, self.window_pins.get(i))\n",
                               "self.pid_units.get(pids.get(i)), (place, None)\n")]),
    (C, "oomd-crash-first-place-only", [('for place, pin in self.unit_places.get(notice.get("unit")) or [(None, None)]:',
                                        'for place, pin in (self.unit_places.get(notice.get("unit")) or [(None, None)])[:1]:')]),
    (C, "unit-places-last-only", [("                    self.unit_places[unit].append(where)\n",
                                   "                    self.unit_places[unit] = [where]\n")]),
    (C, "unit-places-by-app", [("                unit, where = self.pid_units.get(pids.get(i)), (place, self.window_pins.get(i))\n",
                                "                unit, where = \"app-foot-a.scope\", (place, self.window_pins.get(i))\n")]),
    (C, "unit-of-outermost", [("for part in reversed(path.split(\"/\")) if part.endswith", "for part in path.split(\"/\") if part.endswith")]),
    (C, "unit-of-raises", [("    except (OSError, IndexError):\n        return None\n    return next(",
                            "    except IndexError:\n        return None\n    return next(")]),
    (C, "checker-per-pin-only", [("        key = (pid, pin or place)\n", "        key = (pid, pin)\n")]),
    (C, "present-unfiltered", [("[i for i in p.get(\"window_ids\") or [] if i in apps]", "list(p.get(\"window_ids\") or [])")]),
    (T, "back-just-before-the-crash", [('and e["t"] >= event["t"] for e in everything)', 'and e["t"] >= event["t"] - 0.5 for e in everything)')]),
    (C, "main-never-records-its-start", [('    trial_log.record("controller-start")\n', "")]),
    (C, "main-trial-always-on", [("trial=trial_log.enabled()).serve()", "trial=True).serve()")]),
    (C, "controller-records-when-off", [("        if self.trial:\n            self.trial_event(", "        if True:\n            self.trial_event(")]),
    # flow-spaces, the lock, recovery.
    (S, "spaces-never-marks", [("        trial_log.flow_acted()  # the layout", "        pass  # the layout")]),
    (S, "spaces-keys-not-recorded", [('            trial_log.record("rearranged", place=place, how="Flow\'s keys")',
                                      "            pass")]),
    (S, "spaces-keys-any-window", [("        if place:\n            trial_log.record(\"rearranged\"",
                                    "        if True:\n            trial_log.record(\"rearranged\"")]),
    (L, "lock-not-noted", [('    trial_log(env, "lock")\n', "")]),
    (L, "unlock-not-checked", [('            trial_log(env, "unlock")\n', "            pass\n")]),
    (L, "lock-asleep-not-read", [('    if what == "lock" and hasattr(time, "CLOCK_BOOTTIME"):', "    if False:")]),
    (L, "unlock-also-gets-asleep", [('    if what == "lock" and hasattr(time, "CLOCK_BOOTTIME"):', '    if hasattr(time, "CLOCK_BOOTTIME"):')]),
    (L, "lock-log-without-the-flag", [('    if env.get("FLOW_TRIAL_LOG") != "1":\n        return None\n', "")]),
    (R, "recovery-no-login-check", [("                trial_log.login_check(path.parent, saved, answer, op == \"auto-start\")",
                                     "                pass")]),
    (R, "recovery-check-not-claimed-once", [("os.close(os.open(checked, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))",
                                             "os.close(os.open(checked, os.O_CREAT | os.O_WRONLY, 0o600))")]),
    (R, "recovery-check-unmarked", [("                os.close(os.open(checked, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))", "                pass")]),
    (R, "recovery-checks-first-start-only", [("checked = trial_log.runtime_file(\"flow-trial-login-\"",
                                              "checked = None if recovery_marker().exists() else trial_log.runtime_file(\"flow-trial-login-\"")]),
    (R, "recovery-saved-apps-ignored", [("saved = trial_log.saved_apps(path) if checked is not None and not checked.exists() else set()",
                                         "saved = set()")]),
    (R, "recovery-log-error-fails-recovery", [("            except Exception as exc:  # noqa: BLE001 — the daily log never fails recovery\n",
                                               "            except ImportError as exc:  # noqa: BLE001 — the daily log never fails recovery\n")]),
]


def main():
    only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
    names = [name for _, name, _ in M]
    assert len(names) == len(set(names)), "mutant names repeat"
    survived = []
    for target, name, edits in M:
        if only and name not in only:
            continue
        work = Path(tempfile.mkdtemp(prefix="trial-log-mutants-"))
        try:
            shutil.copytree(repo / "session", work / "session", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(repo / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            path = work / "session" / target
            text = path.read_text()
            for old, new in edits:
                if text.count(old) != 1:
                    print(f"BROKEN   {name}: the text to change is found {text.count(old)} times")
                    survived.append(name)
                    break
                text = text.replace(old, new)
            else:
                path.write_text(text)
                done = subprocess.run([sys.executable, "-B", "-m", "unittest", *TESTS], cwd=work / "tests",
                                      capture_output=True, text=True, timeout=600)
                if done.returncode == 0:
                    print(f"SURVIVED {name}")
                    survived.append(name)
                else:
                    failed = [line.split("(")[0].split(" ", 1)[1].strip() for line in done.stderr.splitlines()
                              if line.startswith(("FAIL: ", "ERROR: "))]
                    print(f"killed   {name}: {', '.join(failed[:3])}{' …' if len(failed) > 3 else ''}")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    print(f"{len(survived)} survived" + (f": {', '.join(survived)}" if survived else ""))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
