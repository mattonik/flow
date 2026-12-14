Guest runs of `tests/run_focus_walk_smoke.sh`, the whole smoke, in the UTM guest on main's build (`9hs84785…`, af4557d), the installed shell stopped. Every copy is `git archive` of commit 3e15e32; `r3mut.py` makes them, and each neutralised copy changes one line of `session/shell.qml` (the branch copy's smoke also saves the switcher's screenshots). `hold.sh` ran them in one hold of the screen lock, in this order.

| Log | Neutralised | Result |
|---|---|---|
| `branch-1`, `branch-2`, `branch-3` | nothing | pass, three times |
| `no-renamekeys-1` | the Group name row's arrow handler accepts nothing | fails: "Right in the Group's name field moved focus from 'Group name' to 'Switch to Space 4'" |
| `no-downfromcard-1` | Down into the apps from any control of the card, not only the card | fails: "Down from Rename (the apps are above it) moved focus from 'Rename Group ' to 'Focus Space 2 in group'" |
| `no-walkkey-1` | a focused item's own `switcherKey` only, not the card's, app's or Layer's it is in | fails: "Timed out waiting for the rebuild to focus 'Switch to Space 7'" (the card's key sits on the card, not its button) |
| `no-cardarrows-1` | `arrowKeys` returns at once | fails: "Timed out waiting for Right to focus 'Switch to Space 2 + Space 3'" |
| `no-scopekeys-1` | the switcher scope's arrow handler returns at once | fails: "Timed out waiting for Right from the Layer to the cards to focus 'Switch to '" |
| `no-restore-1` | the cards' `onItemAdded` restore removed | fails: "Timed out waiting for the rebuild to focus 'Switch to Space 7'" |
| `no-desk-1` | Desk's `takeKeys(deskKeys)` removed | fails: "desk opened again with 'Reduce motion: …' focused" |
| `no-island-1` | the Island's `takeKeys(islandKeys)` removed | fails: "island opened again with 'Open Floe Desk' focused" |
| `no-desksettings-1` | Desk Settings' `reveal(toolButton)` from the keyboard removed | fails: "desk: 'Settings' has no whole focus ring while focused" (as on main) |
| `no-panel-1` | the side panel's `takeKeys(panelKeys)` removed | fails: "Quick settings opened with 'Close quick settings' focused" |
| `no-overview-1` | `takeKeys(overviewKeys)` back to `overviewFocus.forceActiveFocus()` | fails: "Overview opened with 'Next space' focused" |

Not covered by a run: the re-reveal when the Row places a card (`revealFocus`; two earlier runs with it removed passed, the race it covers showed once in about ten), clearing the key when the row is scrolled by hand (the guest has no tool that sends wheel events), the ends of the row from an app of the last card (the smoke's last card has one app), the app menu's KeySink, and pressing Super+Space (the smoke's shell is not the one Niri's bind calls; `niri validate` passed on the config).
