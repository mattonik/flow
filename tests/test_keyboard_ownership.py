"""ADR-0025, one keyboard rule for Floe's surfaces: what of it can be read from the source. The behaviour (one surface at
a time, click-away, focus back to the opener, Escape, the arrows, nothing keeping the keyboard while hidden) runs only in
QML, under Niri: tests/niri_focus_walk_smoke.py drives it in the guest and holds Niri's own list of layer surfaces to the
shell's registry (rule 7)."""

from pathlib import Path
import re
import unittest

CODE = Path(__file__).resolve().parents[1] / "session"
SHELL = (CODE / "shell.qml").read_text()
LOCK = (CODE / "lock.qml").read_text()
THEME = (CODE / "FloeTheme.qml").read_text()
NAMES = ["desk", "overview", "search", "switcher", "quick", "notifications", "shortcuts", "appmenu", "island"]


def component(name):
    start = SHELL.index(f"    component {name}: ")
    return SHELL[start:SHELL.index("\n    }\n", start) + 6]


def function(name):
    start = SHELL.index(f"    function {name}(")
    return SHELL[start:SHELL.index("\n    }\n", start) + 6]


class OneComponentTest(unittest.TestCase):
    def test_only_the_component_asks_niri_for_the_keyboard(self):
        # Every surface that takes the keyboard does so through FloeSurface's one binding; no surface has its own.
        surface = component("FloeSurface")
        self.assertIn("WlrLayershell.keyboardFocus: takesKeys ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None", surface)
        self.assertEqual(SHELL.count("WlrKeyboardFocus.Exclusive"), 1)
        # Niri gives an on-demand layer the keyboard as it maps: no surface asks for it that way.
        self.assertNotIn("WlrKeyboardFocus.OnDemand", SHELL)
        self.assertIn("readonly property bool takesKeys: visible && open && !covered && asksKeys", surface)

    def test_each_surface_is_a_floe_surface_with_its_registry_name(self):
        self.assertIn('readonly property var surfaceNames: ["' + '", "'.join(NAMES) + '"]', SHELL)
        declared = re.findall(r'surfaceName: "([a-z]+)"', SHELL)
        self.assertEqual(sorted(declared), sorted(NAMES))
        self.assertIn("component SystemPanel: FloeSurface {", SHELL)
        for name in NAMES:
            with self.subTest(name=name):
                self.assertIn(f'case "{name}": return', function("surfaceIsOpen"))
                self.assertIn(f'case "{name}": ', function("closeSurface"))

    def test_the_component_carries_the_rule(self):
        surface = component("FloeSurface")
        # Rule 1: opening calls the registry, whatever opened it; closing gives the keys and focus back.
        self.assertIn("if (floeSurface.open) root.surfaceOpened(floeSurface.surfaceName); "
                      "else root.surfaceClosed(floeSurface.surfaceName)", surface)
        # Fresh focus on whichever of open and visible changes second (Desk's change together).
        self.assertIn("if (floeSurface.open && floeSurface.visible) root.takeKeys(floeSurface.entry)", surface)
        self.assertIn("function onVisibleChanged() { if (floeSurface.visible && floeSurface.open) root.takeKeys(floeSurface.entry) }", surface)
        # Rule 3: fresh focus each time it shows.
        self.assertIn("function onVisibleChanged() { if (floeSurface.visible && floeSurface.open) root.takeKeys(floeSurface.entry) }", surface)
        self.assertIn("property Item entry: surfaceKeys", surface)
        # Rule 4: Escape whatever has focus, a page back first; the arrows by place.
        self.assertIn('sequence: "Escape"', surface)
        self.assertIn("onActivated: floeSurface.hasPage ? floeSurface.stepBackRequested() : root.closeSurface(floeSurface.surfaceName)", surface)
        self.assertIn("if (floeSurface.arrows) root.arrowFocus(event, surfaceScope)", surface)
        # Rule 2: a covered base catches clicks and closes what is over it.
        self.assertIn("enabled: floeSurface.covered && floeSurface.catchWhenCovered", surface)
        # Rule 7: its namespace is what the registry reports and the smoke holds Niri's layers to.
        self.assertIn('readonly property string layerNamespace: "flow-" + surfaceName', surface)
        self.assertIn("WlrLayershell.namespace: layerNamespace", surface)

    def test_no_surface_keeps_its_own_copy(self):
        # The per-surface code the component replaced: own Escape handlers on the surfaces' scopes, own sinks taken on
        # open, the Island's full-screen modal surface and its catchers, the sheet's own one-at-a-time.
        for gone in ("Keys.onEscapePressed: root.deskOpen = false", "Keys.onEscapePressed: root.closeSpacesOverview()",
                     "Keys.onEscapePressed: root.closeSearch()", "Keys.onEscapePressed: root.shortcutsOpen = false",
                     "Keys.onEscapePressed: root.switcherOpen = false", "Keys.onEscapePressed: root.appMenuOpen = false",
                     "Keys.onEscapePressed: root.closeIsland()", "Keys.onEscapePressed: systemPanel.closeRequested()",
                     "flow-island-catcher", "left: modal; right: modal", "surfaceOverShortcuts",
                     "onClicked: root.closeSearch() }", "onClicked: root.shortcutsOpen = false }"):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, SHELL)
        self.assertNotIn("root.takeKeys(", SHELL.replace("root.takeKeys(floeSurface.entry)", ""))
        # The toggles keep no lists of what to close: the registry does.
        for toggle in ("toggleNotifications", "toggleQuickSettings", "toggleSwitcher", "toggleShortcuts", "openSearchPanel"):
            with self.subTest(toggle=toggle):
                self.assertNotIn("Open = false", re.sub(r"\b\w+Open = false; return", "", function(toggle)))


class RegistryTest(unittest.TestCase):
    def test_the_stacks(self):
        self.assertIn('readonly property var surfaceStacks: ({ desk: ["search", "shortcuts", "quick", "notifications"],\n'
                      '                                            island: ["quick", "notifications", "search", "appmenu"] })', SHELL)

    def test_opening_closes_all_but_the_base_and_what_stacks_on_the_island(self):
        opened = function("surfaceOpened")
        self.assertIn('const keep = base ? [base] : name === "island" ? surfaceStacks.island : []', opened)
        self.assertIn("if (other === name || keep.includes(other) || !surfaceIsOpen(other)) continue", opened)
        # Desk and Overview hand over without the work showing between them.
        self.assertIn('if (other === "overview" && name === "desk" && spacesOverviewOpen) holdOverview()', opened)
        self.assertIn('if (other === "desk" && name === "overview") holdDesk()', opened)
        closed = function("surfaceClosed")
        self.assertIn("for (const over of surfaceStacks[name] || []) if (surfaceIsOpen(over)) closeSurface(over)", closed)
        # Focus back to the opener: a base takes the keys again without moving focus off its control. The guest's focus
        # walk proves it (Escape in Quick settings opened from Desk gives focus back to Desk's Quick settings).
        self.assertIn("if (surfaceScope.Window.window.active && floeSurface.open && !floeSurface.focusedControl) "
                      "root.takeKeys(floeSurface.entry)", component("FloeSurface"))

    def test_waiting_surfaces_count_as_open(self):
        # Overview waits for its snapshot, the app menu for its answer: other surfaces close then, and cancel them.
        self.assertIn('overviewPending = true\n        surfaceOpened("overview")', function("openSpacesOverview"))
        self.assertIn('if (openMenuWhenReady) surfaceOpened("appmenu")', function("requestAppMenu"))
        self.assertIn('case "overview": return spacesOverviewOpen || overviewPending', function("surfaceIsOpen"))

    def test_one_catcher_per_screen_mapped_at_start(self):
        catchers = SHELL[SHELL.index("        id: surfaceCatchers"):]
        catchers = catchers[:catchers.index("\n    }\n")]
        self.assertIn("model: Quickshell.screens", catchers)
        self.assertNotIn("visible:", catchers)  # always mapped, so every surface maps above it
        self.assertIn("implicitWidth: root.surfaceCatching ? modelData.width : 1", catchers)
        self.assertIn("mask: Region { width: root.surfaceCatching ? surfaceCatcher.width : 0", catchers)
        self.assertIn("WlrLayershell.layer: WlrLayer.Overlay", catchers)
        self.assertIn("onPressed: root.closeAllSurfaces()", catchers)
        # The edge-opened Island takes no keys until clicked, so it needs no catcher.
        self.assertIn('islandOpen && islandOpenedBy !== "edge"', SHELL[SHELL.index("readonly property bool surfaceCatching"):][:200])

    def test_surfaces_with_a_shade_take_input_only_on_their_card(self):
        for window, card in (("searchPanel", "palette"), ("shortcutsPanel", "shortcutsCard"), ("appMenuSurface", "appMenuCard")):
            with self.subTest(window=window):
                block = SHELL[SHELL.index(f"        id: {window}"):][:1200]
                self.assertIn(f"mask: Region {{ item: {card} }}", block)


class IslandTest(unittest.TestCase):
    def test_a_click_opens_it_with_the_keys_and_a_press_gives_the_edges_the_keys(self):
        island = SHELL[SHELL.index("        id: workIsland"):][:900]
        self.assertIn('asksKeys: root.islandOpenedBy !== "edge"', island)
        surface = SHELL[SHELL.index("        id: workIsland"):SHELL.index("id: islandCard")]
        self.assertIn('PointHandler { onActiveChanged: if (active && root.islandOpenedBy === "edge") root.islandOpenedBy = "press" }', surface)
        self.assertIn("catchWhenCovered: false", island)
        self.assertIn('else if (root.islandOpenedBy === "edge") root.islandOpenedBy = "press"', SHELL)


class ArrowsTest(unittest.TestCase):
    def test_a_scroll_view_in_a_surface_hands_the_arrows_on(self):
        # A ScrollView scrolls on the arrows itself, so they never reach the surface's scope: each one in a surface that
        # moves by place takes them first (found in the guest: Down did nothing in Quick settings).
        scrollers = [m.start() for m in re.finditer(r"\bScrollView \{", SHELL)]
        self.assertEqual(len(scrollers), 1)
        self.assertIn("Keys.onPressed: event => root.arrowFocus(event, panelScroller)", SHELL[scrollers[0]:][:900])


class NotificationsTest(unittest.TestCase):
    def test_rows_before_the_title_bar_in_tab_order(self):
        panel = component("SystemPanel")
        self.assertLess(panel.index("id: panelScroller"), panel.index("id: panelHeader"))
        self.assertIn("readonly property bool readingTail: true", panel)

    def test_focus_survives_a_rebuild_and_a_dismiss(self):
        self.assertIn("onItemAdded: Qt.callLater(notificationPanel.restoreNotificationFocus)", SHELL)
        self.assertIn('root.notificationFocusKey = next ? "open:" + next.id : ""', SHELL)
        self.assertIn("const next = list[index + 1] || list[index - 1]", SHELL)


def luminance(hex_colour):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tint(base, over, alpha):
    """``over`` drawn at ``alpha`` on ``base``: the selected fill, Qt.alpha(accent, selectedTint), on what it sits on."""
    mixed = [round(int(base[i:i + 2], 16) * (1 - alpha) + int(over[i:i + 2], 16) * alpha) for i in (1, 3, 5)]
    return "#" + "".join(f"{c:02X}" for c in mixed)


class SelectedIsNotFocusedTest(unittest.TestCase):
    def test_selected_is_a_fill_not_a_ring(self):
        button = component("FlowButton")
        self.assertIn(": control.selected || control.open ? root.selectedFill", button)
        self.assertIn("border.width: control.selected || control.open ? 0 :", button)
        self.assertIn("readonly property color selectedFill: Qt.alpha(floeTheme.accent, selectedTint)", SHELL)
        self.assertNotIn("The selection ring", SHELL)

    def test_text_on_the_selected_fill_keeps_aa_in_every_accent_and_mode(self):
        tint_alpha = float(re.search(r"readonly property real selectedTint: ([0-9.]+)", SHELL).group(1))
        role = lambda name, light: re.search(r"readonly property color " + name + r': light \? "(#\w+)" : "(#\w+)"', THEME).group(1 if light else 2)
        swatches = re.findall(r'"([a-z-]+)": \{ label: "[^"]+", dark: "(#\w+)", darkStrong: "#\w+", light: "(#\w+)"', THEME)
        self.assertEqual(len(swatches), 7)
        for name, dark, light in swatches:
            for is_light, accent in ((True, light), (False, dark)):
                for base in ("surface", "surfaceRaised", "canvas"):
                    fill = tint(role(base, is_light), accent, tint_alpha)
                    with self.subTest(accent=name, light=is_light, base=base):
                        self.assertGreaterEqual(contrast(role("textPrimary", is_light), fill), 4.5)


class LockTest(unittest.TestCase):
    def test_tab_comes_back_to_the_field(self):
        field = LOCK[LOCK.index("id: field\n"):][:600]
        self.assertIn("activeFocusOnTab: true", field)


if __name__ == "__main__":
    unittest.main()
