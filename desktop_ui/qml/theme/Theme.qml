pragma Singleton
import QtQuick

QtObject {
    // Core surfaces
    readonly property color window: "#0d1017"
    readonly property color surface: "#111620"
    readonly property color panel: "#161b26"
    readonly property color cardBg: "#1a202e"
    readonly property color panelRaised: "#202737"
    readonly property color panelHover: "#293246"

    // Borders & dividers
    readonly property color borderSubtle: "#232b3c"
    readonly property color border: "#2f3a50"
    readonly property color borderStrong: "#41506e"

    // Typography
    readonly property color text: "#ebeef5"
    readonly property color textSecondary: "#c3ccd9"
    readonly property color muted: "#8c98ae"

    // Primary & semantic accents
    readonly property color accent: "#4c8dff"
    readonly property color accentHover: "#649dff"
    readonly property color accentPressed: "#3573e3"
    readonly property color accentSoft: "#1f345c"
    readonly property color accentBorder: "#3b68b8"

    readonly property color success: "#3bc688"
    readonly property color successSoft: "#16372a"
    readonly property color warning: "#e6ad4c"
    readonly property color warningSoft: "#3a2d16"
    readonly property color danger: "#eb5769"
    readonly property color dangerHover: "#f26d7d"
    readonly property color dangerSoft: "#3b1b23"

    // Geometry tokens
    readonly property int radiusSm: 6
    readonly property int radius: 8
    readonly property int radiusLg: 12
    readonly property int controlHeight: 34
}
