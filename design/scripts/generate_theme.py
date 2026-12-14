#!/usr/bin/env python3
"""Generate Floe semantic theme consumers from the editable JSON source.

Usage: python3 design/scripts/generate_theme.py [--check]
No third-party dependencies. --check returns nonzero if generated files are stale.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "design/tokens/floe.tokens.json"
QML_PATH = ROOT / "session/FloeTheme.qml"
CSS_PATH = ROOT / "design/generated/floe.css"
ACCENTS_PATH = ROOT / "design/generated/accents.tsv"
NIRI_PATHS = {mode: ROOT / f"design/generated/niri-{mode}.kdl" for mode in ("dark", "light")}
SWAYLOCK_PATHS = {mode: ROOT / f"design/generated/swaylock-{mode}.conf" for mode in ("dark", "light")}

def accent_paths(tokens):
    """The other swatches' Niri and swaylock files, {(path): (kind, mode, accent)}: niri-<mode>-<accent>.kdl and
    swaylock-<mode>-<accent>.conf. The default's are niri-<mode>.kdl and swaylock-<mode>.conf."""
    return {ROOT / f"design/generated/{kind}-{mode}-{accent}.{'kdl' if kind == 'niri' else 'conf'}": (kind, mode, accent)
            for accent in accents(tokens) if accent != tokens["accent"]["default"]
            for mode in ("dark", "light") for kind in ("niri", "swaylock")}

# The semantic roles a swatch replaces (ADR-0024), and the swatch's colour each takes.
ACCENT_ROLES = {"accent": "accent", "accent-strong": "accent-strong", "focus": "accent", "border-strong": "accent"}

def accents(tokens):
    """The swatches in their order, {id: swatch}. The default swatch must be the semantic roles' own values, so
    a user who never chose sees the tokens' palette to the byte."""
    group = tokens["accent"]
    found = {key: entry for key, entry in group.items() if not key.startswith("$") and isinstance(entry, dict)}
    default = found[group["default"]]
    for mode in ("dark", "light"):
        for role, source in ACCENT_ROLES.items():
            if tokens["semantic"][mode][role]["$value"] != default[mode][source]["$value"]:
                raise ValueError(f"semantic {mode}/{role} must be the default accent's {source}")
    if tokens["band"]["focus"]["$value"] != default["dark"]["accent"]["$value"]:
        raise ValueError("the band's focus must be the default accent's dark accent")
    return found

def swatch_palette(tokens, mode, name):
    """The semantic palette of one appearance with swatch `name` in place of the default accent."""
    swatch = accents(tokens)[name]
    palette = {role: entry["$value"] for role, entry in tokens["semantic"][mode].items()}
    palette.update({role: swatch[mode][source]["$value"] for role, source in ACCENT_ROLES.items()})
    return palette

def camel(name):
    parts = name.split("-")
    return parts[0] + "".join(p.capitalize() for p in parts[1:])

def render_qml(tokens):
    dark = tokens["semantic"]["dark"]
    light = tokens["semantic"]["light"]
    if set(dark) != set(light):
        raise ValueError("Dark and light semantic roles must match")
    swatches = accents(tokens)
    return "\n".join([
        "// Generated from design/tokens/floe.tokens.json. Keep synchronized with semantic roles.",
        "import QtQuick", "",
        "QtObject {",
        "    property bool light: false",
        "    // The user's accent (ADR-0024): a swatch's id. Anything else is the default.",
        f'    property string accentName: "{tokens["accent"]["default"]}"',
        "    readonly property var accentNames: [" + ", ".join(f'"{key}"' for key in swatches) + "]",
        "    readonly property var accentSwatches: ({",
        *(f'        "{key}": {{ label: "{entry["label"]}", dark: "{entry["dark"]["accent"]["$value"]}", '
          f'darkStrong: "{entry["dark"]["accent-strong"]["$value"]}", light: "{entry["light"]["accent"]["$value"]}", '
          f'lightStrong: "{entry["light"]["accent-strong"]["$value"]}" }},' for key, entry in swatches.items()),
        "    })",
        f'    readonly property string accentShown: accentNames.indexOf(accentName) >= 0 ? accentName : "{tokens["accent"]["default"]}"',
        "    readonly property var swatch: accentSwatches[accentShown]",
        "    // For the accent choice only: a swatch's colour in the current appearance, and its name.",
        f'    function accentSwatchColor(name) {{ const s = accentSwatches[accentNames.indexOf(name) >= 0 ? name : "{tokens["accent"]["default"]}"]; return light ? s.light : s.dark }}',
        f'    function accentSwatchLabel(name) {{ return accentSwatches[accentNames.indexOf(name) >= 0 ? name : "{tokens["accent"]["default"]}"].label }}',
        f'    readonly property string interfaceFont: "{tokens["typography"]["family"]["interface"]["$value"][0]}"',
        f'    readonly property string technicalFont: "{tokens["typography"]["family"]["technical"]["$value"][0]}"',
        f'    readonly property string brandFont: "{tokens["typography"]["family"]["brand"]["$value"][0]}"',
        *(f'    readonly property color {camel(key)}: light ? swatch.{camel(ACCENT_ROLES[key]).replace("accent", "light")} : swatch.{camel(ACCENT_ROLES[key]).replace("accent", "dark")}'
          if key in ACCENT_ROLES else
          f'    readonly property color {camel(key)}: light ? "{light[key]["$value"]}" : "{dark[key]["$value"]}"' for key in dark),
        # The same in either appearance: a notched MacBook's band is as black as its camera's cutout. Its focus ring
        # is the accent's dark tone.
        *(f'    readonly property color band{camel(key)[0].upper() + camel(key)[1:]}: '
          + ("swatch.dark" if key == "focus" else f'"{entry["$value"]}"')
          for key, entry in tokens.get("band", {}).items() if not key.startswith("$")),
        "}", ""
    ])

def render_css(tokens):
    dark = tokens["semantic"]["dark"]
    light = tokens["semantic"]["light"]
    if set(dark) != set(light):
        raise ValueError("Dark and light semantic roles must match")
    return "\n".join([
        "/* Floe Arctic Minimalism — GENERATED from design/tokens/floe.tokens.json. Do not edit by hand. */",
        ":root, .theme-dark { color-scheme: dark;",
        *(f'  --floe-{k}: {v["$value"]};' for k, v in dark.items()),
        f'  --floe-font-ui: "{tokens["typography"]["family"]["interface"]["$value"][0]}", system-ui, sans-serif;',
        f'  --floe-font-brand: "{tokens["typography"]["family"]["brand"]["$value"][0]}", "{tokens["typography"]["family"]["interface"]["$value"][0]}", system-ui, sans-serif;',
        f'  --floe-font-mono: "{tokens["typography"]["family"]["technical"]["$value"][0]}", ui-monospace, monospace;',
        '  --floe-radius-card: 20px; --floe-radius-control: 14px; --floe-radius-pill: 999px;',
        '  --floe-space-unit: 4px; --floe-ease-spatial: cubic-bezier(.22, 1, .36, 1); --floe-time-spatial: 380ms;',
        "}",
        ".theme-light { color-scheme: light;",
        *(f'  --floe-{k}: {v["$value"]};' for k, v in light.items()),
        "}",
        "@media (prefers-color-scheme: light) { :root:not(.theme-dark):not(.theme-light) { color-scheme: light;",
        *(f'  --floe-{k}: {v["$value"]};' for k, v in light.items()),
        "}}",
        "@media (prefers-reduced-motion: reduce) { :root { --floe-time-spatial: 0ms; } }",
        ""
    ])

def render_accents(tokens):
    """One line per swatch, the default first: its id and the GNOME accent-color apps are given
    (flow-niri-appearance writes it with dconf)."""
    swatches = accents(tokens)
    default = tokens["accent"]["default"]
    order = [default] + [key for key in swatches if key != default]
    return "".join(f"{key}\t{swatches[key]['gnome']}\n" for key in order)

def px(token):
    return int(token["$value"].removesuffix("px"))

def render_niri(tokens, mode, accent=None):
    """Niri's colours in one appearance and accent; niri.kdl includes the default's, and the shell keeps a per-user
    link in step with the Desk's appearance and accent."""
    c = swatch_palette(tokens, mode, accent or tokens["accent"]["default"])
    return "\n".join([
        "// Generated from design/tokens/floe.tokens.json by design/scripts/generate_theme.py. Do not edit.",
        "layout {",
        # Niri draws the inactive colour on the focused window of an unfocused display: where focus returns.
        f'    focus-ring {{ active-color "{c["focus"]}"; inactive-color "{c["border"]}"; }}',
        f'    background-color "{c["canvas"]}"',
        "}",
        # Calm and distinct: the selected-surface tone keeps Overview dark and quiet. Workspaces are told
        # apart by their windows and the workspace shadow pinned here, not by 3:1 against the backdrop
        # (a design decision of 2026-11-21; see docs/IMPLEMENTATION_STATUS.md). The shadow is the ink of
        # the appearance: the canvas in Polar Night, primary text in Arctic Daylight.
        "overview {",
        f'    backdrop-color "{c["surface-selected"]}"',
        "    workspace-shadow {",
        "        softness 40",
        "        spread 10",
        "        offset x=0 y=10",
        f'        color "{c["canvas"] if mode == "dark" else c["text-primary"]}{"99" if mode == "dark" else "40"}"',
        "    }",
        "}",
        "",
    ])

def render_swaylock(tokens, mode, accent=None):
    """The lock screen: the canvas, and a quiet indicator whose feedback colours carry the meaning."""
    c = {role: value.lstrip("#").lower() for role, value in swatch_palette(tokens, mode, accent or tokens["accent"]["default"]).items()}
    family = tokens["typography"]["family"]["interface"]["$value"][0]
    clear = "00000000"
    return "\n".join([
        "# Generated from design/tokens/floe.tokens.json by design/scripts/generate_theme.py. Do not edit.",
        f"color={c['canvas']}",
        f"font={family}",
        f"font-size={px(tokens['typography']['size']['title-sm'])}",
        "indicator-radius=72",
        "indicator-thickness=6",
        "indicator-idle-visible",
        "show-failed-attempts",
        "ignore-empty-password",
        f"inside-color={c['surface']}", f"ring-color={c['surface-selected']}", f"line-color={clear}",
        f"separator-color={clear}", f"text-color={c['text-primary']}",
        f"key-hl-color={c['accent']}", f"bs-hl-color={c['text-muted']}",
        f"inside-clear-color={c['surface']}", f"ring-clear-color={c['text-muted']}", f"line-clear-color={clear}",
        f"text-clear-color={c['text-primary']}",
        f"inside-ver-color={c['surface']}", f"ring-ver-color={c['accent']}", f"line-ver-color={clear}",
        f"text-ver-color={c['text-primary']}",
        f"inside-wrong-color={c['surface']}", f"ring-wrong-color={c['danger']}", f"line-wrong-color={clear}",
        f"text-wrong-color={c['danger']}",
        # Caps Lock is a warning; the keyboard layout label sits on the panel tone.
        f"inside-caps-lock-color={c['surface']}", f"ring-caps-lock-color={c['warning']}",
        f"line-caps-lock-color={clear}", f"text-caps-lock-color={c['warning']}",
        f"caps-lock-key-hl-color={c['accent']}", f"caps-lock-bs-hl-color={c['text-muted']}",
        f"layout-bg-color={c['surface']}", f"layout-border-color={c['border']}", f"layout-text-color={c['text-primary']}",
        "",
    ])

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    tokens = json.loads(SOURCE.read_text(encoding="utf-8"))
    outdated = []
    outputs = [(QML_PATH, render_qml(tokens)), (CSS_PATH, render_css(tokens)), (ACCENTS_PATH, render_accents(tokens)),
               *((path, render_niri(tokens, mode)) for mode, path in NIRI_PATHS.items()),
               *((path, render_swaylock(tokens, mode)) for mode, path in SWAYLOCK_PATHS.items()),
               *((path, (render_niri if kind == "niri" else render_swaylock)(tokens, mode, accent))
                 for path, (kind, mode, accent) in accent_paths(tokens).items())]
    for path, content in outputs:
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                outdated.append(str(path.relative_to(ROOT)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print("generated", path.relative_to(ROOT))
    # A swatch taken out of the tokens leaves no files behind: flow-lock would still find its swaylock file.
    wanted = {path for path, _ in outputs}
    for path in sorted((ROOT / "design/generated").glob("*-*-*.*")):
        if path.name.startswith(("niri-", "swaylock-")) and path not in wanted:
            if args.check:
                outdated.append(str(path.relative_to(ROOT)) + " (no swatch)")
            else:
                path.unlink()
                print("removed", path.relative_to(ROOT))
    if outdated:
        print("Stale generated files: " + ", ".join(outdated), file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
