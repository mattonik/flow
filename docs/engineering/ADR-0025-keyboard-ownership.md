# ADR-0025: One keyboard rule for Floe's surfaces

**Status:** Accepted, 15 December 2026. The user approved the usability audit's batch 3, *Keyboard ownership*. This ADR
is the audit's draft ([USABILITY_AUDIT_2026-12.md](USABILITY_AUDIT_2026-12.md), *Proposed: ADR-0025*), corrected
where the code showed the draft was wrong (*Where the draft was corrected*, below).

**Amends [ADR-0014](ADR-0014-resting-chrome-by-device.md)** in two places:
- the Island opened by a click;
- the Super+B Island's click-away. ADR-0014's own surface and its catchers become one catcher on every screen.

Banners still take no clicks, as ADR-0014 says. The audit's F11 proposed that a click on a banner open the notification.
That was the user's decision, since ADR-0014 decided that a click there is the app's, and they kept banners
click-through: see *Banner clicks* below. This ADR does F11's focus parts only.

## Context

Floe's surfaces are separate layer windows on Niri's overlay layer. Until now each took the keyboard, and gave it back,
in its own way. That produced the six bugs of the user's first use (PRs 162 to 165) and the audit's findings:
- **F2:** Quick settings kept the keyboard after a click in an app.
- **F7:** two surfaces were open at once, with typing going to the hidden one.
- **F8:** the Island behaved one way when opened by a click and another when opened by a key.
- **F11:** in Notifications, Clear all was the first Tab stop, and focus was lost after a dismiss.
- **F20:** most panels had no arrow keys.

The rules existed, but as comments across 7,000 lines (`takeKeys`, "one surface at a time", "Escape closes it"), and
every surface repeated its own part of them. The audit's *Focus inventory* tables how each surface did it.

## Decision

Every shell surface that takes the keyboard is a **`FloeSurface`** (`session/shell.qml`). It is a layer window that
carries the rules below. None of them is repeated in the surfaces themselves. The surfaces that are FloeSurfaces:
- the Desk (and Settings, a section of it);
- the Overview;
- Search and Apps;
- the shortcuts sheet;
- the Spaces switcher;
- the app menu;
- the Island on a plain screen;
- Quick settings (with its Wi-Fi and Bluetooth pages);
- Notifications.

### 1. One at a time

When a FloeSurface opens, its `open` turns true, and the component itself calls the registry (`surfaceOpened`). The
registry then closes every other surface. Every route therefore obeys the rule, with no list to keep: a key, a button,
Search, the IPC, or the shell's own code setting `deskOpen`.

The only exceptions are the declared **stacks**: what was opened from a surface may stay open over it.
- Over the **Desk**: Search, the sheet, Quick settings and Notifications. The Desk's own Island opens the two panels.
- Over the **Island**: Quick settings, Notifications, Search and the app menu. Its buttons open them, and it stays
  open under them.

The surface below a stack gives up the keyboard while something is over it, and takes it back when that closes.

### 2. It has the keys when asked, and always gives them back

- **Taking the keyboard.**
  - A surface opened by a key, a click or the IPC takes the keyboard (`Exclusive`).
  - The Island opened by the pointer resting at the top edge asks for no keyboard, so brushing the edge never takes
    typing away from the app. A press on it is a click: from then on it takes the keyboard and closes on a click
    away. Not Niri's `OnDemand`: Niri gives an on-demand layer the keyboard as soon as it maps, which the guest showed.
  - A press on the edge strip or the clock pill is a click. It opens the Island with the keyboard and with
    click-away. Unlike Super+B's Island, it closes when the pointer leaves, as ADR-0014 has it: over that Island
    alone the edge strip of its screen stays up, so the pointer resting where it pressed keeps it open.
  - While any other surface is open, Super+B's or the pill's Island included, and on every other screen while the
    press's Island is open, the edge strip is hidden, so the catcher has the edge. A press at the edge then closes the
    surface and opens nothing: the strip, mapped again under the pointer, starts no rest until the pointer has left
    the edge. So does a strip hidden under the pointer by a surface opening. If the pointer left while the strip was
    hidden, the strip sees no leave, so a second after it is back the disarm lapses.
- **Closing.** A surface closes on:
  - Escape;
  - its close button;
  - choosing something;
  - a click outside it;
  - another surface opening.
- **Click-away.** One **catcher** on each screen closes every open surface, and the click goes no further, as a menu's
  does (ADR-0014). Above the bases, a click on the Desk while a panel is over it closes the panel and goes no further.
  The Island is the exception: its buttons switch between the panels directly. (A panel over the Desk covers the
  Desk's own Island.)
- **After closing,** the keyboard goes back to the surface below, or to the window that had it (Niri).

### 3. Fresh focus on open, and focus back to the opener

- **On open,** a surface puts focus on its `KeySink` (`takeKeys`), or on its text field. Never on a control remembered
  from last time.
- **On close,** the control that opened it gets focus back, if it is on a surface that stays open. This is the Desk's
  or the Island's button under a panel. Nothing records it: each surface is a window of its own, and a window keeps its
  focused control while another has the keyboard. The surface under a panel only must not move focus to its sink when
  the keys come back, so it takes them fresh only when no control has focus. A registry that recorded the opener and
  focused it again was built first and removed: with it neutralised, the guest's focus walk still passed.

### 4. The same keys everywhere

- **Escape** closes the surface, or steps back one page. Quick settings' Wi-Fi and Bluetooth pages go back to its rows,
  and the app menu's submenus go back to their parent. It works whatever control has focus: the component holds one
  window shortcut. A text field that uses Escape itself claims it first (the Group's name field cancels the rename).
- **Enter** activates the focused item, or the selected one.
- **Tab** and **Shift+Tab** reach every control.
  - In a panel, Tab starts on its first row. The title bar's tools (*Clear all*) and its *Close* come last.
- **Up and Down** move between rows; **Left and Right** move within a row or a choice.
  - The component does this by where the controls are drawn, so a surface's layout needs no list.
  - A control that uses the arrows itself keeps them: a slider, a text field, Power mode and the Appearance choices.
  - Surfaces with their own arrow model keep it and leave the component's off: the Overview, the switcher, Search and
    the sheet.
- **Home and End** go to the first and last card in the Overview and the switcher; **Page Up and Page Down** move a
  page in the shortcuts sheet. Other lists are short enough to need neither.
- **Typing** on a surface with a filter filters.
- **A held Escape acts once,** so holding it closes one surface, not the stack under it. The arrows repeat.

### 5. Focus survives a rebuild

- Every list that is rebuilt keeps a **focus key** and gives focus back after a rebuild. The switcher does this with
  `switcherFocusKey`, and Notifications with `notificationFocusKey`.
- A **dismissed row** hands focus to the next row, or to the one before when it was the last.
- A control **never disables itself** while it has focus.

### 6. Selected is not focused

- **Selected** is a filled tint in the accent. A button also shows its leading dot and a heavier label; an Overview card
  shows a filled plate behind it.
- **The ring,** 2 px in the focus colour, means keyboard focus and nothing else.
- **A list's current row is focus.** In Search and the shortcuts sheet the text field keeps focus while the arrows move
  the current row; Enter acts on that row. So that row draws the focus border, not the selected tint.
- **Open** is shown like selected: a button whose panel is open has the tint and a 1 px edge in `borderStrong`, so it
  does not rely on colour alone.

### 7. Checked at runtime

- **The registry over IPC.** `desk surface_registry` lists:
  - every FloeSurface, with its name, layer namespace, whether it is open and the keyboard it asks for;
  - the open surfaces;
  - the surface on top.
- **What Niri sees.** The focus-walk smoke reads Niri's own list of layer surfaces (`niri msg -j layers`). It fails on
  any layer surface that takes the keyboard but isn't a FloeSurface, and on any FloeSurface that asks for the keyboard
  while it is closed or covered. The check sees what runs, rather than scanning the QML source.
- **What the smoke covers.**
  - It opens 15 pairs of surfaces by name, each surface in at least one pair and every declared stack once, and
    expects one surface at a time, or the stack. Closing the Desk with Notifications over it closes both. After each step it checks the registry against Niri's list. The app
    menu is in no pair: it needs an app's menu, and the IPC can't open it.
  - It clicks outside six surfaces (Quick settings, Notifications, Search, the switcher, the sheet and the Island) into
    an app window. It expects the surface closed, the keys back with the app, and the click not reaching the app. It
    clicks the Desk under Quick settings, and expects Quick settings closed and the Desk still open.
  - It expects focus back on the Desk's button when Quick settings over the Desk closes with Escape.
  - It presses Escape on each surface but the app menu, holds it 1.2 s on Quick settings' Network page (one step
    back, the panel open), and presses it in the Group's name field (the rename cancelled, the switcher open).
  - It rests the pointer at the top edge while Quick settings, the sheet or Super+B's Island is open and expects
    nothing to open (and Super+B's Island still open 2.5 s after the pointer left the edge), presses there and expects
    only the surface closed, and presses far along the edge and expects the Island to stay open while the pointer
    rests there. With the sheet opened over that Island, it expects no Island once Escape closes the sheet with the
    pointer still at the edge, and one from the next rest if the pointer left the edge while the sheet was open.
  - It dismisses a notification by key (focus goes on to the next) and by mouse (no control left focused).
  - Not covered: the app menu's click-away and Escape; the lock's field (the lock is not a FloeSurface); a text field
    keeping the arrows in a surface that has them (the Wi-Fi password and the PIN field; the guest has no Wi-Fi), and
    rows told apart by overlap rather than by centre (no row in the guest differs between the two); a second screen's
    edge while an Island is open (the walk drives one screen).

## Where the draft was corrected

1. **The stacks.**
   - *The draft:* only Search and the sheet stack, over the Desk.
   - *The code:* Quick settings and Notifications also open over the Desk, from its own Island. The Desk gave them its
     keyboard (`deskWindow`'s `keyboardFocus`). The Island is the base of the panels, Search and the app menu: it stayed
     open while they were (`islandHeld`).
   - *Now:* closing those would have changed working behaviour, so both stacks are declared.
2. **The catcher.**
   - *The draft:* one catcher under each surface.
   - *The problem:* Niri draws layer surfaces in the order they were mapped, and a catcher mapped after its surface
     would cover it. So the catcher is mapped once, when the shell starts, on every screen. It is 1 × 1 px with no input
     at rest, so it costs nothing, and grows to the screen while a surface is open. Every surface maps later, so every
     surface is above it. Other chrome on the same layer that maps later is above it too and takes its own clicks; the
     edge strip, which maps after the catcher, is hidden while the catcher catches (but over the Island its own press
     opened), so a pointer at the edge opens nothing over a surface.
   - *Not the top layer:* Niri draws a fullscreen window over the top layer, so a catcher there would let a click reach
     a fullscreen app.
   - A base under a stacked surface is above the catcher, so the base catches clicks itself (rule 2).
3. **"A surface opened by a click takes the keyboard."**
   - *The code:* the click-opened Island took none (ADR-0014). Only an edge rest is a hover.
   - *Now:* a press on the edge strip, on the clock pill or on the edge-opened Island counts as a click. The edge rest
     itself asks for no keys (`OnDemand` was tried: Niri gives such a layer the keyboard when it maps).
4. **Rule 7's IPC.**
   - *The draft:* the shell's IPC lists every open layer surface that has the keyboard.
   - *The problem:* the shell can't see what Niri gives the keyboard to, nor another process's surfaces.
   - *Now:* the shell lists its FloeSurfaces and their namespaces, and the smoke compares them with Niri's list.
5. **Escape steps back one page.**
   - *The code:* Escape closed Quick settings even on its Wi-Fi page.
   - *Now:* Escape steps back one page there, and in the app menu's submenus.
   - *Not a page:* Settings is a section of the Desk (it shares the Desk's surface and the Desk's Escape), so Escape
     still closes the Desk from Settings.

## Consequences

- **The per-surface keyboard code is gone:**
  - each surface's `keyboardFocus` binding;
  - its `takeKeys` call and `KeySink`;
  - its Escape handler;
  - the Island's full-screen modal surface and its catchers;
  - the toggles' hand-kept lists of what to close.
- **Clicks.** A click outside any surface closes it, also on another screen (the Desk and the Overview didn't before),
  and the click is not passed to the app. Passing it on would need every surface to take the keyboard on demand and
  close on losing it; Niri's behaviour for that is unchecked.
- **The Island by click.** It now takes the keyboard like Super+B, and a click outside closes it.
- **The pointer over a panel.** While a surface is open, the pointer at the top edge no longer opens the Island: the
  edge strip is hidden while the catcher catches. A click there closes the surface, and the Island stays shut until
  the pointer has left the edge and come back.
- **Arrows.** They work on every surface that has none of its own.
- **Notifications.** Tab starts at the newest one, and a dismiss keeps focus in the list.
- **Selection.** It looks different from focus everywhere.
- **The smoke.** The focus-walk smoke grows a step for each bug class (`tests/niri_focus_walk_smoke.py`).
- **New surfaces.** A new surface that takes the keyboard must be a FloeSurface, or the smoke fails on it.

## Banner clicks

- **Decided: a banner takes no clicks, as ADR-0014 says.** The user decided this on 15 December 2026, when asked whether a
  banner should take a click and open its notification. A click on a banner reaches the app beneath; `Super+N` opens
  the panel, where a click on a notification opens it.
