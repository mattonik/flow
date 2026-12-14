Guest runs of `tests/run_focus_walk_smoke.sh`, the whole smoke, in the UTM guest with the installed shell stopped.

Round 4, in `r4/`, is the final code. `r4/copies.py` makes every copy from commit d36d9c1 (this branch, with main's PR
162 merged in), and `r4/hold-r4.sh` ran them in one hold of the screen lock (`r4/hold-r4.log`), on main's build f9cb103
(system `xilrss6d…`). The smoke runs the copy's own `shell.qml`, so the branch's Overview step also walked
PR 162's "?  Shortcuts" button.

| Log | Changed in the copy | Result |
|---|---|---|
| `branch-1`, `branch-2`, `branch-3` | each "checked the names" step also prints the controls it checked (`IN VIEW`) | pass, three times |
| `nocolumns-1` | `readingGroup` removed from `memberColumn` | fails: "switcher: 0 app columns in its cards, not 3" (the column check) |
| `nocheck-1` | that, and both `check_columns` calls removed | fails at the walk: "switcher: Tab from Space 2 went to ↓, not Space 3" |
| `flat-1` | the smoke's `blocks_of` keeps only the outermost reading group (the card) | fails at the walk, the same way |
| `stack-1` | `memberColumn`'s `readingGroup` true on a stacked card too | fails: "switcher: 2 app columns in its cards, not 0" (the first switcher step) |
| `width-1` | the card's column sized for 4 px gaps (`n × 144 − 4`), with the columns 12 px apart | fails: "the column at (338, 248, 140, 90) is not inside its card [24, 180, 448, 364]" |
| `spacing4-1` | the old 4 px between the columns and the width that goes with it, plus `IN VIEW` | fails: "the Group's app columns are 4 px apart, not 3 times the 4 px between the buttons in one" |

Which controls the 12 px gap moves in or out of view, from the `IN VIEW` lines of `branch-1` and `spacing4-1` (the
same smoke, build and guest, only the gap and width changed): the stacked card is 8 px wider, so every card after it
starts 8 px further right.
- **First switcher step** (15 controls checked, 16 at 4 px): at 4 px Space 7's card starts at x = 1278, its first 2 px
  inside the 1280 px screen, so Qt reports it in view. At 12 px it starts at 1286, off the screen. Tab still reaches
  all 15 enabled controls in both.
- **Layer step** (18 checked and 17 enabled, 16 and 15 at 4 px): at 12 px the card row is wider than its view, so its
  ‹ and › scroll buttons show, and the walk also goes through them. At 4 px the row fits and they are hidden.
- **Group step**: the same 32 controls in view, Space 5, 6 and 7 placed 16 px further right.

The rounds below ran earlier versions of the branch. Rounds 2 and 3 ran commit 341bd67's tree (tree 57f93a6), where the column check was still inside `run()` and ran only in the Group step.
`mk.py` made round 2's `branch` and `nocolumns` copies, and its branch copy's smoke kept the Group walk's screenshots
(the screenshots in the folder above this one). `spacing4` was the branch copy with the old 4 px between the columns and the width that
goes with it, run only for its screenshots. Round 3's copies were made by hand; their changes are in the table.

Round 2, `hold.sh` (`hold.log`), on main's build af4557d (system `9hs84785…`):

| Log | Changed in the copy | Result |
|---|---|---|
| `branch-1`, `branch-2`, `branch-3` | the smoke keeps the Group walk's screenshots (`mk.py`) | pass, three times |
| `spacing4-1` | 4 px between the app columns | pass (it gave `1-before-4px-*`); round 4's column check fails it |
| `nocolumns-1`, `nocolumns-2` | `readingGroup` removed from `memberColumn` in `session/shell.qml` | fails: "switcher: 0 app columns in its cards, not the Group's three" (the smoke's column check) |

Round 3, `hold-r3.sh` (`hold-r3.log`), on main's build f9cb103 (system `xilrss6d…`, installed by another session as
the hold began; the smoke runs the copy's own `shell.qml`), so the walk itself meets the Group:

| Log | Changed in the copy | Result |
|---|---|---|
| `nocheck-1` | `readingGroup` removed from `memberColumn`, and the smoke's `check_columns()` call removed | fails: "switcher: Tab from Space 2 went to ↓, not Space 3" |
| `flat-1` | the branch's shell; the smoke's `blocks_of` keeps only the outermost reading group (the card), as before | fails: "switcher: Tab from Space 2 went to ↓, not Space 3" |

Round 1 (not kept) ran the first version, a Group of two with 4 px between its columns: the branch passed three
times, and with `readingGroup` removed it failed twice at "Tab from Space 2 went to ↓, not Space 3".
