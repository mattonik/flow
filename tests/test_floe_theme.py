"""Static consistency checks for Floe appearance (not a native QML test).

The QML is checked here only as text: that the shell and the lock bind FloeTheme's roles, pass the chosen accent and
hold no colour of their own. What the bindings do when a swatch or switch is clicked (the shell, the saved file, Niri's
link, GNOME's keys and the portal agreeing) is checked in the guest by tests/accent_shots.py, which CI doesn't run."""
import json
import importlib.util
from pathlib import Path
import re
import unittest
ROOT = Path(__file__).resolve().parents[1]
TOKENS = json.loads((ROOT / "design/tokens/floe.tokens.json").read_text())
THEME = (ROOT / "session/FloeTheme.qml").read_text()
SHELL = (ROOT / "session/shell.qml").read_text()
NIX = (ROOT / "modules/flow.nix").read_text()
LOCK = (ROOT / "session/lock.qml").read_text()
# Every QML file that draws: all of session/ but the generated theme.
SURFACES = {path.name: path.read_text() for path in sorted((ROOT / "session").glob("*.qml")) if path.name != "FloeTheme.qml"}
_spec = importlib.util.spec_from_file_location("floe_generator_accents", ROOT / "design/scripts/generate_theme.py")
GENERATOR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(GENERATOR)
ACCENTS = GENERATOR.accents(TOKENS)
# The colour names QML takes for a colour (SVG's, as QColor::fromString reads them), but transparent.
NAMED_COLOURS = set("""aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown
    burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod
    darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon
    darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey
    dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey
    honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral
    lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue
    lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine
    mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise
    mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered
    orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple red
    rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategray
    slategrey snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow
    yellowgreen""".split())

def luminance(h):
    c = [int(h[i:i+2],16)/255 for i in (1,3,5)]
    v = [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in c]
    return sum(a*b for a,b in zip(v,(.2126,.7152,.0722)))
def oklab_distance(a, b):
    def lab(h):
        r, g, bl = [x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4 for x in (int(h[i:i+2], 16)/255 for i in (1, 3, 5))]
        l, m, s = [v ** (1/3) for v in (.4122214708*r+.5363325363*g+.0514459929*bl, .2119034982*r+.6806995451*g+.1073969566*bl,
                                        .0883024619*r+.2817188376*g+.6299787005*bl)]
        return (.2104542553*l+.7936177850*m-.0040720468*s, 1.9779984951*l-2.4285922050*m+.4505937099*s,
                .0259040371*l+.7827717662*m-.8086757660*s)
    return sum((x - y) ** 2 for x, y in zip(lab(a), lab(b))) ** .5
def contrast(a,b):
    x,y = sorted((luminance(a),luminance(b)),reverse=True)
    return (x+.05)/(y+.05)

class FloeThemeTest(unittest.TestCase):
    def test_text_contrast(self):
        for mode in ("dark","light"):
            p = TOKENS["semantic"][mode]
            for surface in ("canvas","surface","surface-raised"):
                for fg in ("text-primary","text-secondary","text-muted"):
                    with self.subTest(mode=mode,surface=surface,text=fg):
                        self.assertGreaterEqual(contrast(p[surface]["$value"],p[fg]["$value"]),4.5)
    def test_text_on_all_surfaces_meets_aa(self):
        for mode in ("dark", "light"):
            p = TOKENS["semantic"][mode]
            for surface in ("canvas", "surface", "surface-raised", "surface-selected"):
                for role in ("text-primary", "text-secondary", "text-muted",
                             "danger", "warning", "success"):
                    with self.subTest(mode=mode, surface=surface, role=role):
                        self.assertGreaterEqual(contrast(p[surface]["$value"], p[role]["$value"]), 4.5)

    def test_essential_nontext_states_meet_aa(self):
        for mode in ("dark", "light"):
            p = TOKENS["semantic"][mode]
            for surface in ("canvas", "surface", "surface-raised", "surface-selected"):
                for role in ("border", "border-strong", "focus", "accent"):
                    with self.subTest(mode=mode, surface=surface, role=role):
                        self.assertGreaterEqual(contrast(p[surface]["$value"], p[role]["$value"]), 3.0)

    def test_filled_accent_button_text(self):
        for mode in ("dark", "light"):
            p = TOKENS["semantic"][mode]
            self.assertGreaterEqual(contrast(p["accent"]["$value"], p["on-accent"]["$value"]), 4.5)

    def test_switch_handle_contrasts_with_active_track(self):
        for mode in ("dark", "light"):
            p = TOKENS["semantic"][mode]
            with self.subTest(mode=mode):
                self.assertGreaterEqual(contrast(p["accent"]["$value"], p["surface-raised"]["$value"]), 3.0)

    def test_international_font_policy(self):
        families = TOKENS["typography"]["family"]
        self.assertEqual(families["interface"]["$value"][0], "Noto Sans")
        self.assertEqual(families["technical"]["$value"][0], "Noto Sans Mono")
        self.assertIn("noto-fonts", NIX)
        self.assertIn("noto-fonts-cjk-sans", NIX)
        self.assertIn("noto-fonts-color-emoji", NIX)

    def test_qml_palette_matches_tokens(self):
        self.assertIn("import QtQuick", THEME)
        for mode in ("dark","light"):
            for role,entry in TOKENS["semantic"][mode].items():
                self.assertIn(entry["$value"],THEME,mode + "/" + role)

    def test_generated_files_are_in_sync_with_tokens(self):
        script = ROOT / "design/scripts/generate_theme.py"
        spec = importlib.util.spec_from_file_location("floe_generator",script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.render_qml(TOKENS),THEME)
        self.assertEqual(module.render_css(TOKENS),(ROOT / "design/generated/floe.css").read_text())

    def test_shell_integrates_theme(self):
        self.assertIn("FloeTheme { id: floeTheme;",SHELL)
        self.assertIn('"/floe-appearance.ini"',SHELL)
        self.assertIn('root.saveAppearance(appearancePreferences, "lightMode", on)',SHELL)
        self.assertIn("FloeTheme.qml",NIX)
        self.assertNotRegex(SHELL,r"#[0-9a-fA-F]{6}")
        self.assertIn("floeTheme.canvas",SHELL)
        self.assertIn("floeTheme.textPrimary",SHELL)

    def test_every_accent_swatch_is_as_legible_as_the_default(self):
        # ADR-0024: a swatch is drawn as text (status lines, the Overview's dot), focus rings, borders and the filled
        # button under on-accent; its strong tone is the pressed button and the slider's handle.
        surfaces = ("canvas", "surface", "surface-raised", "surface-selected")
        for name in ACCENTS:
            for mode in ("dark", "light"):
                p = GENERATOR.swatch_palette(TOKENS, mode, name)
                with self.subTest(accent=name, mode=mode):
                    for surface in surfaces:
                        self.assertGreaterEqual(contrast(p[surface], p["accent"]), 4.5, surface)
                        self.assertGreaterEqual(contrast(p[surface], p["focus"]), 3.0, surface)
                        self.assertGreaterEqual(contrast(p[surface], p["border-strong"]), 3.0, surface)
                    self.assertGreaterEqual(contrast(p["accent"], p["on-accent"]), 4.5)
                    self.assertGreaterEqual(contrast(p["accent-strong"], p["on-accent"]), 4.5)
                    self.assertGreaterEqual(contrast(p["accent"], p["surface-raised"]), 3.0)  # a switch's handle
            # Kept apart from the colours that mean something (danger, warning, success: the in-use glyphs, errors): at
            # least the default's own distance from success, in OKLab. Cloudberry is the nearest to warning.
            for mode in ("dark", "light"):
                p = GENERATOR.swatch_palette(TOKENS, mode, name)
                for meaning in ("danger", "warning", "success"):
                    with self.subTest(accent=name, mode=mode, apart_from=meaning):
                        self.assertGreaterEqual(oklab_distance(p["accent"], p[meaning]), 0.035)
            # The band of a notched MacBook is black in both appearances; its focus ring is the dark accent.
            with self.subTest(accent=name, band=True):
                self.assertGreaterEqual(contrast(TOKENS["band"]["fill"]["$value"], ACCENTS[name]["dark"]["accent"]["$value"]), 3.0)

    def test_the_default_accent_is_the_palette(self):
        # A user who never chose sees the tokens' own palette; the generator refuses tokens where they differ.
        default = ACCENTS[TOKENS["accent"]["default"]]
        for mode in ("dark", "light"):
            for role, source in GENERATOR.ACCENT_ROLES.items():
                self.assertEqual(TOKENS["semantic"][mode][role]["$value"], default[mode][source]["$value"], role)
        broken = json.loads(json.dumps(TOKENS))
        broken["semantic"]["dark"]["focus"]["$value"] = "#FFFFFF"
        with self.assertRaises(ValueError):
            GENERATOR.accents(broken)

    def test_the_theme_holds_every_swatch_and_binds_the_accent_roles_to_it(self):
        for name, swatch in ACCENTS.items():
            self.assertIn(f'"{name}": {{ label: "{swatch["label"]}", dark: "{swatch["dark"]["accent"]["$value"]}"', THEME)
        for role in ("accent", "accentStrong", "focus", "borderStrong"):
            self.assertRegex(THEME, rf"readonly property color {role}: light \? swatch\.light\w* : swatch\.dark\w*\n")
        self.assertIn("readonly property color bandFocus: swatch.dark\n", THEME)

    def test_the_shell_and_the_lock_pass_the_chosen_accent(self):
        self.assertIn("FloeTheme { id: floeTheme; light: appearancePreferences.lightMode; accentName: accentPreferences.accent }", SHELL)
        self.assertRegex(SHELL, r'Core\.Settings \{\s*id: accentPreferences\s*location: root\.appearanceFile\s*property string accent: "sea-glass"\s*\}')
        self.assertIn('accentName: Quickshell.env("FLOW_LOCK_ACCENT")', LOCK)
        self.assertIn('root.saveAppearance(accentPreferences, "accent", name)', SHELL)

    def test_no_surface_hard_codes_a_colour(self):
        # Every colour comes from FloeTheme's roles, so a mode or an accent reaches it. A literal, a computed colour,
        # a colour's name or a swatch read past the roles would keep one look under every choice.
        for name, text in SURFACES.items():
            code = re.sub(r"(?m)(^|\s)//[^\n]*", r"\1", text)
            with self.subTest(file=name):
                self.assertNotRegex(code, r"#[0-9A-Fa-f]{3,8}\b")
                self.assertNotRegex(code, r"\bQt\.(rgba|hsla|hsva|lighter|darker|tint|color)\s*\(")
                # QColor reads a name in any case, wherever the string is bound; the surfaces hold none, so any is one.
                self.assertEqual({w.lower() for w in re.findall(r'"([A-Za-z]+)"', code)} & NAMED_COLOURS, set())
                # textSecondary is Sea glass's value in both appearances: as a border or ring it would look like the
                # accent by default and never follow another. It is for text only.
                self.assertNotRegex(code, r"(border\.color|selectionColor)\s*:[^\n]*textSecondary")
                self.assertNotIn("accentSwatches", code)
                self.assertNotRegex(code, r"\bswatch\.")
        # Only the accent choice draws a swatch other than the current one.
        self.assertEqual(SHELL.count("floeTheme.accentSwatchColor("), 1)
        self.assertNotIn("accentSwatchColor(", LOCK)

if __name__ == "__main__":
    unittest.main()
