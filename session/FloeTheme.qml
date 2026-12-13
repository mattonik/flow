// Generated from design/tokens/floe.tokens.json. Keep synchronized with semantic roles.
import QtQuick

QtObject {
    property bool light: false
    // The user's accent (ADR-0024): a swatch's id. Anything else is the default.
    property string accentName: "sea-glass"
    readonly property var accentNames: ["sea-glass", "fjord", "lichen", "aurora", "heather", "cloudberry", "slate"]
    readonly property var accentSwatches: ({
        "sea-glass": { label: "Sea glass", dark: "#BDDAD1", darkStrong: "#EBF1EB", light: "#28584C", lightStrong: "#153139" },
        "fjord": { label: "Fjord", dark: "#B3D8FE", darkStrong: "#E4F1FF", light: "#24527F", lightStrong: "#0A2E4F" },
        "lichen": { label: "Lichen", dark: "#AEE2A3", darkStrong: "#DDF7D7", light: "#315928", lightStrong: "#15340E" },
        "aurora": { label: "Aurora", dark: "#DCCCFF", darkStrong: "#F2EDFE", light: "#5B4481", lightStrong: "#362451" },
        "heather": { label: "Heather", dark: "#FEC4DE", darkStrong: "#FFEAF3", light: "#7B395B", lightStrong: "#4C1C36" },
        "cloudberry": { label: "Cloudberry", dark: "#FECA9F", darkStrong: "#FEEDDF", light: "#784204", lightStrong: "#472401" },
        "slate": { label: "Slate", dark: "#C8D6DF", darkStrong: "#EAF1F6", light: "#43515C", lightStrong: "#242E36" },
    })
    readonly property string accentShown: accentNames.indexOf(accentName) >= 0 ? accentName : "sea-glass"
    readonly property var swatch: accentSwatches[accentShown]
    // For the accent choice only: a swatch's colour in the current appearance, and its name.
    function accentSwatchColor(name) { const s = accentSwatches[accentNames.indexOf(name) >= 0 ? name : "sea-glass"]; return light ? s.light : s.dark }
    function accentSwatchLabel(name) { return accentSwatches[accentNames.indexOf(name) >= 0 ? name : "sea-glass"].label }
    readonly property string interfaceFont: "Noto Sans"
    readonly property string technicalFont: "Noto Sans Mono"
    readonly property string brandFont: "Manrope"
    readonly property color canvas: light ? "#DFE9E6" : "#0B1218"
    readonly property color surface: light ? "#EAF0EC" : "#1C2D36"
    readonly property color surfaceRaised: light ? "#F2F5F0" : "#13232C"
    readonly property color surfaceSelected: light ? "#D1E1DA" : "#263C46"
    readonly property color textPrimary: light ? "#153139" : "#EBF1EB"
    readonly property color textSecondary: light ? "#28584C" : "#BDDAD1"
    readonly property color textMuted: light ? "#405A5F" : "#9DB2B4"
    readonly property color accent: light ? swatch.light : swatch.dark
    readonly property color accentStrong: light ? swatch.lightStrong : swatch.darkStrong
    readonly property color onAccent: light ? "#F2F5F0" : "#0B1218"
    readonly property color border: light ? "#667F86" : "#78969A"
    readonly property color borderStrong: light ? swatch.light : swatch.dark
    readonly property color focus: light ? swatch.light : swatch.dark
    readonly property color danger: light ? "#8F2D23" : "#FFB4A8"
    readonly property color warning: light ? "#805015" : "#F1BAAA"
    readonly property color success: light ? "#25634D" : "#A4D4C4"
    readonly property color bandFill: "#000000"
    readonly property color bandText: "#E8ECEA"
    readonly property color bandMuted: "#C9D1D0"
    readonly property color bandHover: "#1B2226"
    readonly property color bandPressed: "#2A3236"
    readonly property color bandFocus: swatch.dark
    readonly property color bandCutoutEdge: "#2A2F33"
    readonly property color bandLens: "#0E1418"
    readonly property color bandLensEdge: "#1F2A30"
}
