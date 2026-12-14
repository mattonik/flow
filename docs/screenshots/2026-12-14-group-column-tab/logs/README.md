Guest runs of `tests/run_focus_walk_smoke.sh`, the whole smoke, in the UTM guest with the installed shell stopped. Each
copy is `git archive` of commit 4a9d378 (the same tree as this branch's first commit). `mk.py` makes the `branch` and
`nocolumns` copies; `spacing4` is the branch copy with the old 4 px between the columns (and the card width that goes
with it), run only for its screenshots. The branch and spacing4 copies' smoke also keeps the Group walk's screenshots.

Round 2, `hold.sh` (`hold.log`), on main's build af4557d (system `9hs84785…`):

| Log | Changed in the copy | Result |
|---|---|---|
| `branch-1`, `branch-2`, `branch-3` | nothing | pass, three times |
| `spacing4-1` | 4 px between the app columns | pass (it gave `1-before-4px-*`) |
| `nocolumns-1`, `nocolumns-2` | `readingGroup` removed from `memberColumn` in `session/shell.qml` | fails: "switcher: 0 app columns in its cards, not the Group's three" (the smoke's column check) |

Round 3, `hold-r3.sh` (`hold-r3.log`), on main's build f9cb103 (system `xilrss6d…`, installed by another session as
the hold began; the smoke runs the copy's own `shell.qml`), so the walk itself meets the Group:

| Log | Changed in the copy | Result |
|---|---|---|
| `nocheck-1` | `readingGroup` removed from `memberColumn`, and the smoke's `check_columns()` call removed | fails: "switcher: Tab from Space 2 went to ↓, not Space 3" |
| `flat-1` | the branch's shell; the smoke's `blocks_of` keeps only the outermost reading group (the card), as before | fails: "switcher: Tab from Space 2 went to ↓, not Space 3" |

Round 1 (not kept) ran the first version, a Group of two with 4 px between its columns: the branch passed three
times, and with `readingGroup` removed it failed twice at "Tab from Space 2 went to ↓, not Space 3".
