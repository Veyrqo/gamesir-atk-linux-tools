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
        // A drag breaks a control's binding, so re-apply the values whenever the
        // staged/read settings change (Discard, Read again, Save, reset).
        function sync() {
            if (d.midpoint_dead_zone === undefined) return
            cdz.value = d.midpoint_dead_zone
            edz.value = d.edge_dead_zone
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
                    title: qsTranslate("UI", "Centre dead zone")
                    headerValue: (side.d.midpoint_dead_zone ?? 0) + "%"
                    AccentSlider {
                        id: cdz
                        width: parent.width; from: 0; to: 40
                        onMoved: side.set("midpoint_dead_zone", value)
                    }
                }
                Card {
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Outer dead zone")
                    headerValue: (side.d.edge_dead_zone ?? 0) + "%"
                    AccentSlider {
                        id: edz
                        width: parent.width; from: 0; to: 40
                        onMoved: side.set("edge_dead_zone", value)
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
                                       onToggled: function (on) { side.set("exchange", on ? 1 : 0) } } }
                }
            }

            ColumnLayout {                          // graph + live
                Layout.fillWidth: true; Layout.preferredWidth: 230; Layout.alignment: Qt.AlignTop
                spacing: 12
                PillButton {
                    Layout.fillWidth: true
                    label: qsTranslate("UI", "Reset to defaults")
                    onClicked: {
                        for (var f in page.defaults) side.set(f, page.defaults[f])
                    }
                }
                Card {
                    id: graphCard
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Response Curve")
                    CurveEditor {
                        id: curve
                        width: Math.min(200, graphCard.width - 32); height: width
                        interactive: true
                        curveKind: 3
                        points: [[85, 85], [170, 170]]
                        onEdited: function (pts) {
                            side.set("x1", pts[0][0]); side.set("y1", pts[0][1])
                            side.set("x2", pts[1][0]); side.set("y2", pts[1][1])
                        }
                    }
                    Text {
                        text: qsTranslate("UI", "Drag the two points to shape the curve.")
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
                            Rectangle {                         // outer dead zone ring
                                anchors.centerIn: parent
                                width: parent.width * side.hi; height: width; radius: width / 2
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

    // Unsaved-changes / Save bar (same look as PendingBar, driven by `atk`)
    Rectangle {
        id: bar
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 20
        height: 46; radius: Theme.radius
        visible: atk.pendingCount > 0 || atk.applying || atk.applyStatus.length > 0
        color: atk.pendingCount > 0 ? "#241B0E" : Theme.card
        border.color: atk.pendingCount > 0 ? Theme.warn : Theme.cardBorder; border.width: 1
        Text {
            anchors.left: parent.left; anchors.leftMargin: 14
            anchors.right: buttons.left; anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            elide: Text.ElideRight
            text: atk.pendingCount > 0 ? qsTranslate("UI", "Unsaved changes: %1").arg(atk.pendingCount) : atk.applyStatus
            color: atk.pendingCount > 0 || atk.applyStatus.indexOf("✓") < 0 ? Theme.warn : Theme.ok
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontM; font.weight: Font.DemiBold
        }
        Row {
            id: buttons
            visible: atk.pendingCount > 0
            anchors.right: parent.right; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            Rectangle {
                width: dl.implicitWidth + 24; height: 30; radius: 7
                color: dh.hovered ? Theme.cardHover : "transparent"
                border.color: Theme.cardBorder; border.width: 1
                Text { id: dl; anchors.centerIn: parent; text: qsTranslate("UI", "Discard")
                       color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM }
                HoverHandler { id: dh }
                TapHandler { onTapped: atk.discardConfig() }
            }
            Rectangle {
                width: sl.implicitWidth + 24; height: 30; radius: 7
                color: atk.applying ? Theme.cardHover : Theme.accent
                Text { id: sl; anchors.centerIn: parent
                       text: atk.applying ? qsTranslate("UI", "Saving…") : qsTranslate("UI", "Save")
                       color: Theme.textOnAccent; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                       font.weight: Font.DemiBold }
                TapHandler { enabled: !atk.applying; onTapped: atk.applyConfig() }
            }
        }
    }
}
