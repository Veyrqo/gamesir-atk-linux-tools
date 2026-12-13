import QtQuick
import QtQuick.Layouts

// ATK Axe Pro Sticks / Triggers, laid out like AxisConfigPage: mirrored halves,
// each with its controls, a response-curve graph and a LIVE view that shows the
// stick / trigger through the staged dead zones and curve. Edits stage through
// atk.setAxis and land on Save (verified write, see vendors/atk/device.py).
Item {
    id: page
    property bool isStick: true
    readonly property string group: isStick ? "sticks" : "triggers"
    // factory values read from the pad (2026-12-12)
    readonly property var defaults: isStick
        ? { midpoint_dead_zone: 5, edge_dead_zone: 15, x1: 85, y1: 85, x2: 170, y2: 170,
            x_reverse: 0, y_reverse: 0, exchange: 0 }
        : { midpoint_dead_zone: 20, edge_dead_zone: 20, x1: 85, y1: 85, x2: 170, y2: 170,
            exchange: 0 }

    // ATK HUB's curve presets (percent points x2.55): Default = linear, Immediate,
    // Delay; anything else is Custom. Rounded (100 x 2.55 is 254.999.. in JS) and
    // matched within 1, so points the HUB wrote truncated are recognised too.
    readonly property var curvePresets: [
        { name: qsTranslate("UI", "Linear"),    pts: [[33, 33], [66, 66]] },
        { name: qsTranslate("UI", "Immediate"), pts: [[50, 75], [100, 100]] },
        { name: qsTranslate("UI", "Delayed"),   pts: [[50, 25], [100, 100]] }
    ]
    // The HUB's swap ("Controller Function Switch") sets the bit on both sides
    // together; a swap on one side only is a state the HUB never writes.
    function setExchange(v) {
        atk.setAxis(group, "left", "exchange", v)
        atk.setAxis(group, "right", "exchange", v)
    }
    function presetBytes(i) {
        return curvePresets[i].pts.map(function (p) { return [Math.round(p[0] * 2.55), Math.round(p[1] * 2.55)] })
    }

    component Side: ColumnLayout {
        id: side
        property string key: "left"
        property bool mirror: false
        readonly property var d: ((atk.effective || {})[page.group] || {})[key] || ({})
        readonly property real lo: (d.midpoint_dead_zone || 0) / 100
        readonly property real hi: Math.max(lo + 0.01, 1 - (d.edge_dead_zone || 0) / 100)
        // raw magnitude 0..1 -> what the game gets after dead zones + curve
        function resp(im) {
            if (im <= lo) return 0
            return curve.sampleFrac(Math.min(1, (im - lo) / (hi - lo)))
        }
        function set(field, v) { atk.setAxis(page.group, key, field, Math.round(v)) }
        property bool customPicked: false        // Custom chosen, points may still match a preset
        // one page shows Sticks and Triggers: a Custom picked on one isn't the other's
        Connections { target: page; function onIsStickChanged() { side.customPicked = false } }
        // which preset the pad's points are (-1 = Custom)
        readonly property int presetIndex: {
            // both points on the diagonal = a straight line, whatever the exact
            // values (the pad ships 85/170, the HUB's Default writes 84/168)
            if (d.x1 !== undefined && Math.abs(d.x1 - d.y1) <= 1 && Math.abs(d.x2 - d.y2) <= 1) return 0
            for (var i = 0; i < page.curvePresets.length; i++) {
                var b = page.presetBytes(i)
                var near = function (a, c) { return a !== undefined && Math.abs(a - c) <= 1 }
                if (near(d.x1, b[0][0]) && near(d.y1, b[0][1]) && near(d.x2, b[1][0]) && near(d.y2, b[1][1])) return i
            }
            return -1
        }
        readonly property bool isCustom: customPicked || presetIndex < 0
        function applyPreset(i) {
            customPicked = false
            var b = page.presetBytes(i)
            set("x1", b[0][0]); set("y1", b[0][1]); set("x2", b[1][0]); set("y2", b[1][1])
        }
        // A drag breaks a control's binding, so re-apply the values whenever the
        // staged/read settings change (Discard, Read again, Save, reset).
        function sync() {
            if (d.midpoint_dead_zone === undefined) return
            dz.lo = d.midpoint_dead_zone
            dz.hi = 100 - d.edge_dead_zone
            curve.setPoints([[d.x1, d.y1], [d.x2, d.y2]])
            xr.checked = !!d.x_reverse; yr.checked = !!d.y_reverse; sw.checked = !!d.exchange
        }
        onDChanged: sync()
        Component.onCompleted: sync()
        spacing: 12
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignTop

        Text {
            Layout.alignment: side.mirror ? Qt.AlignRight : Qt.AlignLeft
            text: page.isStick ? (side.key === "left" ? qsTranslate("UI", "Left Stick") : qsTranslate("UI", "Right Stick"))
                               : (side.key === "left" ? qsTranslate("UI", "Left Trigger") : qsTranslate("UI", "Right Trigger"))
            color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontL; font.bold: true
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            LayoutMirroring.enabled: side.mirror
            LayoutMirroring.childrenInherit: false

            ColumnLayout {                          // controls
                Layout.fillWidth: true; Layout.preferredWidth: 240; Layout.alignment: Qt.AlignTop
                spacing: 12
                Card {
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Range")
                    headerValue: (side.d.midpoint_dead_zone ?? 0) + "–" + (100 - (side.d.edge_dead_zone ?? 0))
                    // Min = the pad's centre dead zone, Max = 100 - its outer dead zone
                    RangeSlider {
                        id: dz
                        width: parent.width; from: 0; to: 100; lo: 0; hi: 100
                        onMoved: function (lo, hi) {
                            side.set("midpoint_dead_zone", lo)
                            side.set("edge_dead_zone", 100 - hi)
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Curve Adjustment")
                    Flow {
                        width: parent.width; spacing: 8
                        Repeater {
                            model: page.curvePresets
                            delegate: PillButton {
                                required property var modelData
                                required property int index
                                label: modelData.name
                                highlight: !side.isCustom && side.presetIndex === index
                                onClicked: side.applyPreset(index)
                            }
                        }
                        PillButton {
                            label: qsTranslate("UI", "Custom")
                            highlight: side.isCustom
                            onClicked: side.customPicked = true
                        }
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: page.isStick ? qsTranslate("UI", "Direction") : qsTranslate("UI", "Options")
                    Row {
                        visible: page.isStick
                        spacing: 14
                        Row { spacing: 6
                            Text { text: qsTranslate("UI", "Invert X"); color: Theme.textDim; font.family: Theme.fontFamily }
                            ToggleSwitch { id: xr; onToggled: function (on) { side.set("x_reverse", on ? 1 : 0) } } }
                        Row { spacing: 6
                            Text { text: qsTranslate("UI", "Invert Y"); color: Theme.textDim; font.family: Theme.fontFamily }
                            ToggleSwitch { id: yr; onToggled: function (on) { side.set("y_reverse", on ? 1 : 0) } } }
                    }
                    Row { spacing: 6
                        Text { text: page.isStick ? qsTranslate("UI", "Swap sticks") : qsTranslate("UI", "Swap LT / RT")
                               color: Theme.textDim; font.family: Theme.fontFamily }
                        ToggleSwitch { id: sw
                                       onToggled: function (on) { page.setExchange(on ? 1 : 0) } } }
                }
            }

            ColumnLayout {                          // graph + live
                Layout.fillWidth: true; Layout.preferredWidth: 230; Layout.alignment: Qt.AlignTop
                spacing: 12
                PillButton {
                    Layout.fillWidth: true
                    label: qsTranslate("UI", "Reset to defaults")
                    onClicked: {
                        for (var f in page.defaults)
                            if (f !== "exchange") side.set(f, page.defaults[f])
                        page.setExchange(page.defaults.exchange)     // both sides, as the swap
                    }
                }
                Card {
                    id: graphCard
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Response Curve")
                    CurveEditor {
                        id: curve
                        width: Math.min(200, graphCard.width - 32); height: width
                        interactive: side.isCustom
                        curveKind: 3
                        points: [[85, 85], [170, 170]]
                        onEdited: function (pts) {
                            side.set("x1", pts[0][0]); side.set("y1", pts[0][1])
                            side.set("x2", pts[1][0]); side.set("y2", pts[1][1])
                        }
                    }
                    Text {
                        text: side.isCustom ? qsTranslate("UI", "Drag the two points to shape the curve.")
                                            : qsTranslate("UI", "Pick Custom to drag the points.")
                        color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Live")
                    Item {
                        visible: page.isStick
                        width: parent.width; height: visible ? 116 : 0
                        readonly property int base: side.key === "left" ? 0 : 2
                        property real ax: atk.sticks[base] || 0
                        property real ay: atk.sticks[base + 1] || 0
                        Rectangle {
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 8, 106); height: width; radius: width / 2
                            color: Theme.bg; border.color: Theme.cardBorder; border.width: 2
                            Rectangle {                         // centre dead zone ring
                                anchors.centerIn: parent
                                width: parent.width * side.lo; height: width; radius: width / 2
                                color: "transparent"; border.color: Theme.accentDim; border.width: 1
                            }
                            Rectangle {                         // shaped position
                                property real im: Math.min(1, Math.hypot(parent.parent.ax, parent.parent.ay))
                                property real sc: (curve.points, side.lo, side.hi,
                                                   im > 0.0001 ? side.resp(im) / im : 0)
                                width: 12; height: 12; radius: 6; color: Theme.accent
                                x: parent.width / 2 - 6 + parent.parent.ax * sc * (parent.width / 2 - 7)
                                y: parent.height / 2 - 6 + parent.parent.ay * sc * (parent.height / 2 - 7)
                            }
                        }
                    }
                    Rectangle {
                        visible: !page.isStick
                        width: parent.width; height: visible ? 26 : 0; radius: 13
                        color: Theme.bg; border.color: Theme.cardBorder; border.width: 2
                        property real v: atk.triggers[side.key === "left" ? 0 : 1] || 0
                        Rectangle {
                            anchors.left: parent.left; anchors.leftMargin: 2
                            anchors.verticalCenter: parent.verticalCenter
                            width: (parent.width - 4) * (curve.points, side.lo, side.hi, side.resp(parent.v))
                            height: parent.height - 4; radius: height / 2; color: Theme.accent
                        }
                    }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: page.isStick
                              ? "X " + Math.round((atk.sticks[side.key === "left" ? 0 : 2] || 0) * 100)
                                + "%   Y " + Math.round((atk.sticks[side.key === "left" ? 1 : 3] || 0) * 100) + "%"
                              : Math.round((atk.triggers[side.key === "left" ? 0 : 1] || 0) * 100) + "%"
                        color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                    }
                }
            }
        }
    }

    Flickable {
        anchors.fill: parent
        anchors.margins: 20
        anchors.bottomMargin: bar.height + 30
        contentHeight: halves.implicitHeight
        clip: true
        RowLayout {
            id: halves
            width: parent.width
            spacing: 20
            Side { key: "left" }
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.cardBorder }
            Side { key: "right"; mirror: true }
        }
    }

    AtkSaveBar {
        id: bar
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 20
    }
}
