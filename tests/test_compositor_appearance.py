"""Niri and the lock screen take Floe's colours from the tokens and follow the Desk's appearance switch.

- The generated Niri and swaylock files match the tokens, role by role, and meet the audit's contrast.
- niri.kdl holds no colour of its own: it includes Polar Night, then the per-user file the installed
  shell writes, at the same path the shell writes it.
- session/flow-niri-appearance.sh runs for real in a temporary home. flow-lock (Flow's lock, with swaylock as its
  fallback in these colours) is tested in test_flow_lock.py.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
TOKENS = json.loads((ROOT / "design/tokens/floe.tokens.json").read_text())
NIRI = (ROOT / "session/niri.kdl").read_text()
NIX = (ROOT / "modules/flow.nix").read_text()
SHELL = (ROOT / "session/shell.qml").read_text()

spec = importlib.util.spec_from_file_location("floe_generator", ROOT / "design/scripts/generate_theme.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


def rgb(value):
    value = value.lstrip("#")
    return [int(value[i:i + 2], 16) for i in (0, 2, 4)]


def contrast(a, b):
    def lum(c):
        c = [x / 255 for x in rgb(c)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    high, low = sorted((lum(a), lum(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def role(mode, name):
    return TOKENS["semantic"][mode][name]["$value"]


DEFAULT_ACCENT = TOKENS["accent"]["default"]
ACCENTS = list(generator.accents(TOKENS))


def suffix(mode, accent):
    """The generated files' name for a mode and accent: the default accent's are the mode's own (ADR-0024)."""
    return mode if accent == DEFAULT_ACCENT else f"{mode}-{accent}"


def niri_colours(mode, accent=DEFAULT_ACCENT):
    text = (ROOT / f"design/generated/niri-{suffix(mode, accent)}.kdl").read_text()
    found = dict(re.findall(r'(active-color|inactive-color|background-color|backdrop-color) "(#[0-9A-Fa-f]{6})"', text))
    return found


def swaylock(mode, accent=DEFAULT_ACCENT):
    lines = (ROOT / f"design/generated/swaylock-{suffix(mode, accent)}.conf").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


class GeneratedFilesTest(unittest.TestCase):
    def test_generated_files_are_in_sync(self):
        for mode in ("dark", "light"):
            self.assertEqual(generator.render_niri(TOKENS, mode), (ROOT / f"design/generated/niri-{mode}.kdl").read_text())
            self.assertEqual(generator.render_swaylock(TOKENS, mode),
                             (ROOT / f"design/generated/swaylock-{mode}.conf").read_text())
            for accent in ACCENTS:
                with self.subTest(mode=mode, accent=accent):
                    self.assertEqual(generator.render_niri(TOKENS, mode, accent),
                                     (ROOT / f"design/generated/niri-{suffix(mode, accent)}.kdl").read_text())
                    self.assertEqual(generator.render_swaylock(TOKENS, mode, accent),
                                     (ROOT / f"design/generated/swaylock-{suffix(mode, accent)}.conf").read_text())
        self.assertEqual(generator.render_accents(TOKENS), (ROOT / "design/generated/accents.tsv").read_text())

    def test_each_accent_reaches_niris_focus_ring_and_the_fallback_lock(self):
        for mode in ("dark", "light"):
            for accent in ACCENTS:
                with self.subTest(mode=mode, accent=accent):
                    value = TOKENS["accent"][accent][mode]["accent"]["$value"]
                    self.assertEqual(niri_colours(mode, accent)["active-color"], value)
                    self.assertGreaterEqual(contrast(value, role(mode, "canvas")), 3.0)
                    lock = swaylock(mode, accent)
                    self.assertEqual((lock["key-hl-color"], lock["ring-ver-color"]), (value.lstrip("#").lower(),) * 2)
                    for signal in ("key-hl-color", "ring-ver-color", "caps-lock-key-hl-color"):
                        self.assertGreaterEqual(contrast(lock[signal], lock["color"]), 3.0, signal)
                        self.assertGreaterEqual(contrast(lock[signal], lock["ring-color"]), 3.0, signal)
        # The installed shell has every other accent's Niri file, named from the tokens.
        self.assertIn('{ name = "niri-${mode}-${accent}.kdl"; path = ../design/generated + "/niri-${mode}-${accent}.kdl"; }', NIX)
        self.assertIn('{ name = "accents.tsv"; path = ../design/generated/accents.tsv; }', NIX)

    def test_niri_colours_follow_their_roles_and_stand_out(self):
        for mode in ("dark", "light"):
            with self.subTest(mode=mode):
                c = niri_colours(mode)
                self.assertEqual(c, {"active-color": role(mode, "focus"), "inactive-color": role(mode, "border"),
                                     "background-color": role(mode, "canvas"), "backdrop-color": role(mode, "surface-selected")})
                self.assertGreaterEqual(contrast(c["active-color"], c["background-color"]), 3.0)
                self.assertGreaterEqual(contrast(c["inactive-color"], c["background-color"]), 3.0)
                # A calm backdrop (design decision, 2026-11-21): distinct from the workspaces, never loud.
                # Workspaces are told apart by their windows and Niri's shadows.
                self.assertGreater(contrast(c["backdrop-color"], c["background-color"]), 1.05)
                self.assertLess(contrast(c["backdrop-color"], c["background-color"]), 2.0)
                # That leaves the workspace shadow to separate them: it is pinned, never Niri's default.
                text = (ROOT / f"design/generated/niri-{mode}.kdl").read_text()
                shadow = re.search(r"workspace-shadow \{([^}]*)\}", text)
                self.assertIsNotNone(shadow)
                self.assertNotRegex(shadow.group(1), r"(?m)^\s*off\s*$")
                self.assertRegex(shadow.group(1), r'color "#[0-9A-Fa-f]{8}"')

    def test_lock_feedback_is_legible(self):
        for mode in ("dark", "light"):
            with self.subTest(mode=mode):
                c = swaylock(mode)
                self.assertEqual(c["color"], role(mode, "canvas").lstrip("#").lower())
                for text, inside in (("text-color", "inside-color"), ("text-ver-color", "inside-ver-color"),
                                     ("text-wrong-color", "inside-wrong-color"), ("text-clear-color", "inside-clear-color"),
                                     ("text-caps-lock-color", "inside-caps-lock-color"), ("layout-text-color", "layout-bg-color")):
                    self.assertGreaterEqual(contrast(c[text], c[inside]), 4.5, text)
                # Typing, checking and a wrong password show on the ring; each must stand out from it and the canvas.
                for signal in ("key-hl-color", "ring-ver-color", "ring-wrong-color", "ring-caps-lock-color", "caps-lock-key-hl-color"):
                    self.assertGreaterEqual(contrast(c[signal], c["color"]), 3.0, signal)
                    self.assertGreaterEqual(contrast(c[signal], c["ring-color"]), 3.0, signal)


    def test_every_lock_option_exists_in_swaylock(self):
        # swaylock 1.8.6's long options (swaylock --help). It stops reading a configuration at the first
        # unknown line and still starts, so a typo would leave the lock half themed.
        known = set("""config color debug ignore-empty-password show-failed-attempts daemonize ready-fd help image
            show-keyboard-layout hide-keyboard-layout disable-caps-lock-text indicator-caps-lock scaling tiling
            no-unlock-indicator version bs-hl-color caps-lock-bs-hl-color caps-lock-key-hl-color font font-size
            indicator-idle-visible indicator-radius indicator-thickness indicator-x-position indicator-y-position
            inside-color inside-clear-color inside-caps-lock-color inside-ver-color inside-wrong-color key-hl-color
            layout-bg-color layout-border-color layout-text-color line-color line-clear-color line-caps-lock-color
            line-ver-color line-wrong-color line-uses-inside line-uses-ring ring-color ring-clear-color
            ring-caps-lock-color ring-ver-color ring-wrong-color separator-color text-color text-clear-color
            text-caps-lock-color text-ver-color text-wrong-color""".split())
        for mode in ("dark", "light"):
            lines = (ROOT / f"design/generated/swaylock-{mode}.conf").read_text().splitlines()
            options = [line.split("=", 1)[0] for line in lines if line and not line.startswith("#")]
            self.assertEqual([o for o in options if o not in known], [], mode)
            self.assertIn("font-size", options)


class NiriConfigTest(unittest.TestCase):
    def test_niri_kdl_holds_no_colour_of_its_own(self):
        self.assertNotRegex(NIRI, r"#[0-9A-Fa-f]{3,8}\b|\brgba?\(|-c\s+\"?[0-9A-Fa-f]{6}")

    def test_niri_includes_polar_night_then_the_users_appearance(self):
        base = NIRI.index('include "@niriAppearance@"')
        user = NIRI.index('include optional=true "~/.config/flow/niri-appearance.kdl"')
        self.assertLess(base, user)  # later includes override earlier ones
        self.assertIn("niriAppearance = ../design/generated/niri-dark.kdl;", NIX)

    def test_the_sync_writes_the_file_niri_includes(self):
        included = re.search(r'include optional=true "~/([^"]+)"', NIRI).group(1)
        script = (ROOT / "session/flow-niri-appearance.sh").read_text()
        self.assertIn(f'link="$HOME/{included}"', script)
        for mode in ("dark", "light"):
            self.assertIn(f'{{ name = "niri-{mode}.kdl"; path = ../design/generated/niri-{mode}.kdl; }}', NIX)

    def test_reduce_motion_reaches_niri_through_a_later_include(self):
        appearance = NIRI.index('include optional=true "~/.config/flow/niri-appearance.kdl"')
        motion = NIRI.index('include optional=true "~/.config/flow/niri-motion.kdl"')
        self.assertLess(appearance, motion)
        self.assertNotRegex(re.sub(r"//.*", "", NIRI), r"\banimations\b")  # nothing in Niri's own file turns them back on
        still = (ROOT / "session/niri-still.kdl").read_text()
        self.assertRegex(re.sub(r"//.*", "", still), r"animations\s*\{\s*off\s*\}")
        self.assertEqual(re.sub(r"//.*", "", (ROOT / "session/niri-moving.kdl").read_text()).strip(), "")
        for name in ("still", "moving"):
            self.assertIn(f'{{ name = "niri-{name}.kdl"; path = ../session/niri-{name}.kdl; }}', NIX)
        self.assertIn('onToggled: root.saveAppearance(motionPreferences, "reduceMotion", checked)', SHELL)

    def test_the_installed_shell_syncs_at_startup_and_on_the_switch(self):
        self.assertIn('if (Quickshell.shellDir === "/etc/flow") Quickshell.execDetached(["flow-niri-appearance"])', SHELL)
        startup = SHELL[SHELL.index("    Component.onCompleted: {"):SHELL.index("    function syncCompositorAppearance()")]
        self.assertIn("root.syncCompositorAppearance()", startup)
        self.assertLess(startup.index('if (Quickshell.shellDir !== "/etc/flow") return'),
                        startup.index("root.syncCompositorAppearance()"))
        self.assertIn('root.saveAppearance(appearancePreferences, "lightMode", on)', SHELL)
        # The value is in the file before the script that reads it starts (Qt's Settings delays a property's write).
        save = SHELL[SHELL.index("    function saveAppearance(settings, key, value) {"):]
        save = save[:save.index("\n    }\n")]
        self.assertLess(save.index("settings.setValue(key, value)"), save.index("settings.sync()"))
        self.assertLess(save.index("settings.sync()"), save.index("root.syncCompositorAppearance()"))
        self.assertIn("niriAppearanceSync", NIX.split("environment.systemPackages")[1].split("]")[0])

    def test_locking_goes_through_the_themed_wrapper_without_colour_arguments(self):
        self.assertIn('"lock" "@lock@ -f" "before-sleep" "@lock@ -f"', NIRI)
        self.assertIn('{ spawn "@lock@"; }', NIRI)
        self.assertIn("lock = lib.getExe flowLock;", NIX)
        self.assertIn("--swaylock ${lib.getExe pkgs.swaylock} --themes ${../design/generated} -- \"$@\"", NIX)
        self.assertTrue((ROOT / "design/generated/swaylock-dark.conf").exists())


DCONF = r"""#!/bin/sh
store=@store@
key=$(printf %s "$2" | tr / _)
case $1 in
    read) [ -f "$store/$key" ] && cat "$store/$key" ;;
    write) printf %s "$3" > "$store/$key"; echo "$2 $3" >> "$store/writes" ;;
    *) exit 1 ;;
esac
"""


class NiriAppearanceSyncTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="flow-niri-"))
        self.addCleanup(shutil.rmtree, self.root)
        self.home = self.root / "home"
        (self.home / ".config").mkdir(parents=True)
        self.installed = self.root / "etc-flow"
        self.installed.mkdir()
        for mode in ("dark", "light", "still", "moving"):
            (self.installed / f"niri-{mode}.kdl").write_text(f"// {mode}\n")
        self.link = self.home / ".config/flow/niri-appearance.kdl"
        # A stand-in dconf, first on PATH, so no test reads or writes a real user's settings: it keeps keys in
        # a folder and logs each write.
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.dconf = self.root / "dconf"
        self.dconf.mkdir()
        (self.bin / "dconf").write_text(DCONF.replace("@store@", str(self.dconf)))
        (self.bin / "dconf").chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.home), FLOW_SHELL_DIR=str(self.installed), XDG_RUNTIME_DIR=str(self.root),
                        PATH=f"{self.bin}:{os.environ['PATH']}")
        self.env.pop("XDG_CONFIG_HOME", None)

    def sync(self):
        subprocess.run(["sh", str(ROOT / "session/flow-niri-appearance.sh")], env=self.env, check=True, timeout=10)
        return os.readlink(self.link)

    def appearance(self, light):
        (self.home / ".config/floe-appearance.ini").write_text(f"[General]\nlightMode={'true' if light else 'false'}\n")

    def test_the_link_follows_the_setting_it_reads_when_it_runs(self):
        self.assertEqual(self.sync(), str(self.installed / "niri-dark.kdl"))
        self.appearance(True)
        self.assertEqual(self.sync(), str(self.installed / "niri-light.kdl"))
        self.assertEqual(self.link.read_text(), "// light\n")
        self.appearance(False)
        self.assertEqual(self.sync(), str(self.installed / "niri-dark.kdl"))

    def test_the_motion_link_follows_reduce_motion(self):
        motion = self.link.with_name("niri-motion.kdl")
        self.sync()
        self.assertEqual(os.readlink(motion), str(self.installed / "niri-moving.kdl"))
        (self.home / ".config/floe-appearance.ini").write_text("[General]\nlightMode=true\nreduceMotion=true\n")
        self.assertEqual(self.sync(), str(self.installed / "niri-light.kdl"))
        self.assertEqual(os.readlink(motion), str(self.installed / "niri-still.kdl"))
        before = os.lstat(motion).st_ino
        self.sync()
        self.assertEqual(os.lstat(motion).st_ino, before)
        self.appearance(True)  # reduceMotion gone: the default, off
        self.sync()
        self.assertEqual(os.readlink(motion), str(self.installed / "niri-moving.kdl"))

    def test_an_unchanged_setting_leaves_the_link_alone(self):
        self.sync()
        before = os.lstat(self.link).st_ino
        self.sync()
        self.assertEqual(os.lstat(self.link).st_ino, before)  # Niri is not made to reload for nothing

    def install_accents(self):
        shutil.copy(ROOT / "design/generated/accents.tsv", self.installed / "accents.tsv")
        for accent in ACCENTS:
            for mode in ("dark", "light"):
                if accent != DEFAULT_ACCENT:
                    (self.installed / f"niri-{mode}-{accent}.kdl").write_text(f"// {mode} {accent}\n")

    def settings(self, text):
        (self.home / ".config/floe-appearance.ini").write_text("[General]\n" + text)

    def writes(self):
        path = self.dconf / "writes"
        return path.read_text().splitlines() if path.exists() else []

    def test_the_link_follows_the_accent(self):
        self.install_accents()
        self.settings("lightMode=false\naccent=fjord\n")
        self.assertEqual(self.sync(), str(self.installed / "niri-dark-fjord.kdl"))
        self.settings("lightMode=true\naccent=fjord\n")
        self.assertEqual(self.sync(), str(self.installed / "niri-light-fjord.kdl"))
        self.settings(f"lightMode=true\naccent={DEFAULT_ACCENT}\n")
        self.assertEqual(self.sync(), str(self.installed / "niri-light.kdl"))

    def test_an_accent_that_is_not_one_is_the_default(self):
        self.install_accents()
        for value in ("nonesuch", "../../etc", "Fjord", "fjord x", "", "fjor.", ".*", "fj[o]rd"):
            with self.subTest(value=value):
                self.settings(f"accent={value}\n")
                self.assertEqual(self.sync(), str(self.installed / "niri-dark.kdl"))
                self.assertEqual((self.dconf / "_org_gnome_desktop_interface_accent-color").read_text(), "'teal'")

    def test_an_older_shell_without_accents_still_links_the_mode(self):
        self.settings("lightMode=true\naccent=fjord\n")
        self.assertEqual(self.sync(), str(self.installed / "niri-light.kdl"))
        self.assertEqual(self.writes(), ["/org/gnome/desktop/interface/color-scheme 'prefer-light'"])

    def test_apps_are_told_the_mode_and_accent_once(self):
        # ADR-0024: the portal reads GNOME's color-scheme and accent-color and passes them on to apps.
        self.install_accents()
        self.settings("lightMode=false\naccent=aurora\n")
        self.sync()
        self.assertEqual(self.writes(), ["/org/gnome/desktop/interface/color-scheme 'prefer-dark'",
                                         "/org/gnome/desktop/interface/accent-color 'purple'"])
        self.sync()  # nothing changed: nothing is written, so running apps are told nothing
        self.assertEqual(len(self.writes()), 2)
        self.settings("lightMode=true\naccent=aurora\n")
        self.sync()
        self.assertEqual(self.writes()[2:], ["/org/gnome/desktop/interface/color-scheme 'prefer-light'"])
        for accent in ACCENTS:
            with self.subTest(accent=accent):
                self.settings(f"lightMode=true\naccent={accent}\n")
                self.sync()
                self.assertEqual((self.dconf / "_org_gnome_desktop_interface_accent-color").read_text(),
                                 f"'{TOKENS['accent'][accent]['gnome']}'")

    def test_every_gnome_name_is_one_gnome_knows(self):
        # org.gnome.desktop.interface's accent-color enum (gsettings-desktop-schemas 47); dconf would take any string.
        known = {"blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "slate"}
        self.assertEqual({TOKENS["accent"][a]["gnome"] for a in ACCENTS} - known, set())

    def test_leftovers_and_an_old_copy_never_block_it(self):
        self.link.parent.mkdir(parents=True)
        self.link.write_text("// a copy from an older Flow\n")
        self.link.with_name("niri-appearance.kdl.new").write_text("left behind")
        os.chmod(self.link.with_name("niri-appearance.kdl.new"), 0o444)
        self.appearance(True)
        self.assertEqual(self.sync(), str(self.installed / "niri-light.kdl"))
        self.assertFalse(self.link.with_name("niri-appearance.kdl.new").exists())


if __name__ == "__main__":
    unittest.main()
