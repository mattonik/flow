Guest runs of `tests/run_focus_walk_smoke.sh` (branch `claude/switcher-keys`, main's build `9hs84785…` installed, the installed shell stopped), each from a copy of the branch in `/home/floe/work-switcherkeys-20261214/`. The copies cut the smoke's Desk section, which fails on main at the Settings button's ring (`desk-settings-ring-main.png`), so the runs reach Overview and the switcher.

| Copy | Changed | Result |
|---|---|---|
| branch | nothing (the smoke saves the screenshots) | passes, `branch.log` |
| no-overview | `if (held && held !== overviewFocus) held.focus = false` removed | fails: "Overview opened with 'Next space' focused, which Return would activate" |
| no-arrows | the card's `Keys.onPressed` and `switcherFocusKey = "current"` removed | fails: "Timed out waiting for opening the switcher to focus 'Switch to foot' (focus is on None)" |
| no-cardkeys | the card's `Keys.onPressed` removed | fails: "Timed out waiting for Right to focus 'Switch to Space 2 + Space 3' (focus is on 'Switch to foot')", `neutralised-card-arrows.log` |

The unit tests (`tests.test_overview_navigation.KeyboardEntryTest`) each failed against six neutralised changes on the host: no Super+Space, no focus on open, the card's and the app's keys removed, no Down, Overview keeping old focus.
