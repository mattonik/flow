Guest runs of `tests/run_focus_walk_smoke.sh`, the whole smoke (Desk included), in the UTM guest on main's build (`9hs84785…`, af4557d), the installed shell stopped. Each run is a copy of the branch in `/home/floe/work-switcherkeys-20261214/`; a neutralised copy changes one line of `session/shell.qml`.

| Log | Copy | Result |
|---|---|---|
| `branch-1`, `branch-2`, `branch-3` | the branch (its smoke copy also saves the switcher's screenshots) | pass, three times in a row (`runmany.sh`) |
| `no-scopekeys` | the switcher scope's arrow handler returns at once | fails: over a Layer, Right does not reach the cards (here it failed first at a ring, see below) |
| `no-restore` | the cards' `onItemAdded` restore removed | fails: "Timed out waiting for the rebuild to focus 'Switch to Space 7'" |
| `no-panel` | the side panel's `takeKeys(panelKeys)` removed | fails: "Quick settings opened with 'Close quick settings' focused" |
| `no-desksettings` | Desk Settings' keyboard focus move removed | fails: "desk: 'Settings' has no whole focus ring while focused" (as on main) |
| `no-overview` | `takeKeys(overviewKeys)` back to `overviewFocus.forceActiveFocus()` | fails: "Overview opened with 'Next space' focused" |
| `no-reveal-1`, `no-reveal-2` | the switcher's re-reveal when the Row places a card removed | pass twice: the race it covers is rare |

`no-scopekeys` failed at "'Space 7' has no whole focus ring while focused, ring at [1278, …]": the switcher opened on the last space with its card focused but off screen. That run had the re-reveal's predecessor (no re-reveal at all), and it is the one time the race showed in about ten runs; the re-reveal (`revealFocus`, on a card's x and the row's width changing) was added for it, and `no-reveal-*` show the smoke cannot force it.

Before these, two rounds of guest runs found the branch's own bugs: `takeKeys` cleared nothing while the window did not yet have the keyboard, and `forceLayout()` before focus changed the switcher window's height under the opening so it took no focus (both replaced; the commit messages say how).

`hold.sh` ran the neutralised copies; `runmany.sh` ran the branch and `no-reveal` alternately. The unit tests (`tests/test_overview_navigation.py`, `KeyboardEntryTest`) pin the source text only, and say so.
