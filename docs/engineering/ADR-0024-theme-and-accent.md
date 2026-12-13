# ADR-0024: Appearance and accent colour, chosen by the user

**Status:** Accepted, 13 December 2026: the user chose Light · Dark (no Automatic), the seven swatches (no picker), a
Dark mode switch in Quick settings, and passing the choice on to apps. The user asked for "support for some basic theming and selecting accent color
by the user". This is **outside the trial's bar** (ADR-0020 freezes work off the MVP path, and no check of its bar needs
an accent). It goes ahead because the user asked for it, and it is kept small: one setting more in the appearance file,
one choice row in Settings, and the generator that already writes Floe's theme.

## Context

**What exists** (ADR-0008):
- `design/tokens/floe.tokens.json` holds Polar Night (dark) and Arctic Daylight (light). `design/scripts/generate_theme.py`
  writes `session/FloeTheme.qml`, `design/generated/floe.css`, Niri's colours (`niri-{dark,light}.kdl`) and swaylock's.
  CI's `--check` fails when a generated file is stale.
- The shell (`session/shell.qml`) and the lock (`session/lock.qml`) read every colour from `FloeTheme`. `tests/test_floe_theme.py`
  already fails on any `#rrggbb` in `shell.qml`, and checks AA contrast of every semantic role.
- Desk → Settings has one switch, "Arctic Daylight · Light". It writes `lightMode` into `~/.config/floe-appearance.ini`
  (Qt's `Settings`, one key per object). `flow-niri-appearance` reads it and points Niri's included colour file at the
  mode's; `flow_lock.py` reads it and starts the lock in that mode (`FLOW_LOCK_APPEARANCE`).
- There is no accent choice. The accent is Sea glass: `#BDDAD1` dark, `#28584C` light. The roles that carry it are
  `accent`, `accent-strong` (pressed or hovered filled button, the slider's handle), `on-accent` (text on a filled
  accent), `focus` (every focus ring, and Niri's focus ring) and `border-strong` (the selected card or button).
  `text-secondary` happens to share Sea glass's value but is a text role, not the accent.
- Apps see no preference at all. In the guest, the portal (`xdg-desktop-portal-gnome`, Niri's default) answers
  `org.freedesktop.appearance` with `color-scheme` 0 (no preference) and GNOME's default blue `accent-color`, so a
  libadwaita app is light while the Desk is in Polar Night. `gsettings` isn't installed; `dconf` is.

**What must not follow the accent.** The in-use capsule's glyphs (ADR-0023) are `success`, `warning` and `danger` (camera,
microphone, screen): they mean something, so they keep their colours under every accent. The same holds for danger
buttons, the battery warning and errors. The band of a notched MacBook (ADR-0014) is black in both modes; only its focus
ring (`bandFocus`, Sea glass today) is an accent, and it follows. The capsule, the banner and the Island draw their
surfaces and borders from the same tokens as everything else (ADR-0014), so they follow the mode and accent with no
work of their own.

## Decision

### 1. Appearance: Light or Dark, and apps follow Floe

A two-way choice, **Dark · Polar Night** and **Light · Arctic Daylight**, replaces the switch. On Floe "follow the
system" has nothing to follow, because Floe *is* the system: no other program sets a preference it would read. So
Floe's choice is written where apps read it (§4), and "follow the system" is what apps do.
- *Not chosen:* Automatic by time of day (light from 07:00, dark from 19:00). It would need a timer and a third state
  for the lock and Niri's colour link, and sunrise and sunset would need a location Floe doesn't have.
- `lightMode` stays the key, so the lock, Niri's link and every smoke read it as before.

### 2. Accent: seven curated swatches, each with a dark and a light variant

| Swatch | Dark accent | Dark strong | Light accent | Light strong | Apps get (GNOME name) |
|---|---|---|---|---|---|
| Sea glass (default, today's) | `#BDDAD1` | `#EBF1EB` | `#28584C` | `#153139` | teal |
| Fjord | `#B3D8FE` | `#E4F1FF` | `#24527F` | `#0A2E4F` | blue |
| Lichen | `#AEE2A3` | `#DDF7D7` | `#315928` | `#15340E` | green |
| Aurora | `#DCCCFF` | `#F2EDFE` | `#5B4481` | `#362451` | purple |
| Heather | `#FEC4DE` | `#FFEAF3` | `#7B395B` | `#4C1C36` | pink |
| Cloudberry | `#FECA9F` | `#FEEDDF` | `#784204` | `#472401` | orange |
| Slate | `#C8D6DF` | `#EAF1F6` | `#43515C` | `#242E36` | slate |

- *How they are made:* each hue is a fixed OKLCH hue and chroma, and its lightness is solved so that the swatch has
  the same contrast against the hardest surface (`surface-selected`) as Sea glass has today: 7.8:1 in Polar Night,
  6.0:1 in Arctic Daylight. So every swatch is at least as legible as the default, as text (4.5:1), as a focus ring
  and border (3:1) and under its own `on-accent` label (dark ink on the pastel, frost on the deep tone: 12.7:1 and
  7.4:1). The test checks each pair, so a swatch edited by hand that drops below fails CI.
- *No red, no yellow:* red reads as `danger` and the screen-share glyph, and a dark-enough yellow for Arctic Daylight is
  brown. Cloudberry is the warm choice, and it is kept a shade away from `warning`.
- *The roles that follow:* `accent`, `accent-strong`, `focus`, `border-strong` and `bandFocus`. `on-accent` stays the
  mode's (ink or frost); every swatch passes with it.
- *A free colour picker* is not proposed. It is cheap to draw but not to keep safe: any colour would need its two
  variants solved at run time in QML, its Niri and lock colours written at run time instead of generated, and a test
  can only check the solver, not the colour the user ends up with. It can come later on the same solver.

### 3. Where the choice shows up

- **Desk → Settings**, at the top of SETTINGS: the mode as a row of two choices, like the clock pill's, and the
  accent as a row of seven round swatches, 44 px targets, each with its name as its accessible name and "Current" on the
  chosen one (the same selected look the clock pill's buttons have, and a dot in the swatch). Arrow keys move between
  them. The swatch's name is written under the row.
- **Quick settings**: a Dark mode switch among its rows (Quick settings has rows, not tiles). Accents stay in
  Settings: seven swatches don't fit a row.

### 4. Apps: Floe's choice where GTK, Qt and Chromium read it

The portal Niri already uses reads `org.gnome.desktop.interface`'s `color-scheme` and `accent-color`, and announces a
change to running apps. Floe writes both with `dconf write` whenever its choice changes and once at the shell's start:
`color-scheme` `'prefer-dark'` or `'prefer-light'`, `accent-color` the swatch's GNOME name from the table.
- *Who follows:* GTK 4 and libadwaita apps (mode and accent), Chromium and Electron apps through the portal (mode; the
  accent where the version reads it), Qt 6 apps (mode, through the portal). GTK 3 apps take neither.
- *What apps see is GNOME's tone* of the nearest name (`#2190a4` for teal), not Floe's own. A portal of Floe's own could
  pass the exact colour; it is not worth a new service now.
- *Cost:* one `dconf` call, `dconf` already installed. A preference set in GNOME's own Settings app (if a user opens
  its Appearance page) is overwritten at the next shell start.

### 5. Saving

Both keys live in `~/.config/floe-appearance.ini`, each in its own `Core.Settings` object (Qt 6.12 writes the defaults
of a file's missing keys over what it held otherwise, as `shell.qml` explains at `flow-settings.ini`):
- `lightMode=true|false` (as today) and `accent=<swatch id>` (new; missing, unknown or not an id is Sea glass).
- The file is in the user's home, so it outlives a shell restart and a reboot. `flow-niri-appearance` links Niri's
  colours for the mode and accent (`niri-<mode>.kdl` for Sea glass as before, `niri-<mode>-<accent>.kdl` for the six
  others, generated; the module names them from the tokens, so there is no list to keep). `flow_lock.py` passes
  `FLOW_LOCK_ACCENT` beside `FLOW_LOCK_APPEARANCE`, so the lock's focus ring and keypad show the chosen accent, and its
  swaylock fallback takes `swaylock-<mode>-<accent>.conf`. `accents.tsv` (generated: id and GNOME name, the default
  first) is what the shell script reads.

### 6. Tests

- `tests/test_floe_theme.py`: every swatch passes the contrast pairs above in both modes, and keeps at least Sea
  glass's own OKLab distance (0.035) from danger, warning and success; Sea glass equals the semantic roles; the
  generated QML holds every swatch and binds the accent roles to it. In every `session/*.qml` but the theme: no hex
  colour, no `Qt.rgba`/`hsla`/`lighter`-style computed colour, no string that is a colour name in any case, no swatch
  read past the roles, and no `textSecondary` (Sea glass's twin) as a border or selection colour. So a hard-coded
  accent fails, as a literal or as the one role that looks like it by default.
- *Its limit:* the QML is checked as text. What a click does (the shell, the file, Niri's link, GNOME's keys and the
  portal agreeing) is checked only in the guest, by `tests/accent_shots.py`, which CI doesn't run.
- `generate_theme.py --check` also fails on a removed swatch's leftover Niri or swaylock file.
- A unit test of `flow-niri-appearance` per accent (and for ids that are not one), and of `flow_lock.py`'s accent.
- In the guest: screenshots of each accent in Light and Dark on the Island, Quick settings, Desk, Overview, Search
  and the in-use capsule; the choice kept through a shell restart and a reboot; the tests failing with the wiring
  neutralised.

## Consequences

- Seven swatches × two modes are generated, not typed: a new swatch is one entry in the tokens file.
- The default user sees nothing change: Sea glass is today's accent to the byte.
- Not done: a free picker, Automatic, a high-contrast mode, wallpaper-derived colours, exact accent for apps, Niri's own
  colours beyond its focus ring and backdrop, GTK 3 and Qt 5 themes, and accent classes in `design/generated/floe.css`
  (the design preview's stylesheet, not a Floe surface).
