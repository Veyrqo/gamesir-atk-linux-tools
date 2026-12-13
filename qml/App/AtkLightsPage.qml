import QtQuick
import QtQuick.Layouts
import App 1.0

// ATK Axe Pro Lights. The pad has ONE light zone: like the official UI this page
// edits only lights[0] (colour, brightness in 4 steps + off, breathing on/off) and
// keeps lights[1..3] and breathSpeed as read. Every edit stages the whole list via
// atk.stageGroup("lights", ...) and lands on Save.
Item {
    id: page

    readonly property var light: (((atk.effective || {}).lights) || [])[0] || ({})
    readonly property bool ready: light.r !== undefined
    // official UI: level*25*2.55 -> 64,128,191,255; 0 = off
    readonly property var levels: [0, 64, 128, 191, 255]
    readonly property var levelNames: [qsTranslate("UI", "Off"), "25%", "50%", "75%", "100%"]
    readonly property int bri: light.brightness ?? 0
    readonly property color baseColor: Qt.rgba((light.r ?? 0) / 255, (light.g ?? 0) / 255, (light.b ?? 0) / 255, 1)
    // what the pad shows: the colour scaled by brightness
    readonly property color litColor: Qt.rgba(baseColor.r * bri / 255, baseColor.g * bri / 255, baseColor.b * bri / 255, 1)

    // Stage the whole list: a deep copy of the effective one with lights[0] changed.
    function stage(fields) {
        var src = (atk.effective || {}).lights
        if (!src || !src.length) return
        var l = JSON.parse(JSON.stringify(src))
        for (var k in fields) l[0][k] = fields[k]
        atk.stageGroup("lights", l)
    }
    // A tap/drag breaks the controls' bindings, so re-apply from atk.effective after
    // Discard / Save / re-read. The picker is only reseeded when the colour really
    // differs, so a drag is not fought by its own rounded echo.
    function sync() {
        if (!ready) return
        breathSw.checked = !!light.breathSwitch
        var c = picker.color
        if (Math.round(c.r * 255) !== light.r || Math.round(c.g * 255) !== light.g
                || Math.round(c.b * 255) !== light.b)
            picker.setColor(baseColor)
    }
    Connections {
        target: atk
        function onPendingChanged() { page.sync() }
        function onSettingsChanged() { page.sync() }
    }
    Component.onCompleted: sync()

    FitScroll {
        id: scroller
        anchors.fill: parent
        anchors.margins: 20
        anchors.bottomMargin: 46 + 30      // AtkSaveBar + its gap
        content: fitBox

        Column {
            id: fitBox
            width: scroller.availableWidth
            spacing: 12

            Text {
                width: parent.width; wrapMode: Text.WordWrap
                text: page.ready ? qsTranslate("UI", "The ATK Axe Pro has one light zone. Changes are staged until you Save.")
                                 : qsTranslate("UI", "Light settings have not been read from the controller yet.")
                color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
            }

            RowLayout {
                width: parent.width; spacing: 20
                enabled: page.ready

                // ================= left: colour =================
                Card {
                    id: colourCard
                    Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop
                    title: qsTranslate("UI", "Colour")
                    headerValue: (page.light.r ?? 0) + ", " + (page.light.g ?? 0) + ", " + (page.light.b ?? 0)
                    ColorPicker {
                        id: picker
                        width: Math.min(320, colourCard.width - 2 * Theme.pad)
                        onEdited: (c) => page.stage({ r: Math.round(c.r * 255),
                                                      g: Math.round(c.g * 255),
                                                      b: Math.round(c.b * 255) })
                    }
                }

                // ================= right: result, brightness, breathing =================
                ColumnLayout {
                    Layout.fillWidth: true; Layout.preferredWidth: 1; Layout.alignment: Qt.AlignTop
                    spacing: 12

                    Card {
                        id: resultCard
                        Layout.fillWidth: true
                        title: qsTranslate("UI", "Result")
                        Rectangle {
                            width: resultCard.width - 2 * Theme.pad; height: 120
                            radius: Theme.radius
                            color: page.litColor
                            border.color: Theme.cardBorder; border.width: 1
                            Text {
                                anchors.centerIn: parent
                                text: page.bri === 0 ? qsTranslate("UI", "Light off")
                                                     : (page.light.breathSwitch ? qsTranslate("UI", "Breathing") : "")
                                color: page.bri === 0 ? Theme.textDim : (page.litColor.hslLightness > 0.55 ? "#1A1D24" : "#FFFFFF")
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fontM; font.weight: Font.DemiBold
                            }
                        }
                    }

                    Card {
                        Layout.fillWidth: true
                        title: qsTranslate("UI", "Brightness")
                        headerValue: Math.round(page.bri / 2.55) + "%"
                        Flow {
                            width: parent.width; spacing: 8
                            Repeater {
                                model: page.levels.length
                                delegate: PillButton {
                                    required property int index
                                    label: page.levelNames[index]
                                    highlight: page.bri === page.levels[index]
                                    onClicked: page.stage({ brightness: page.levels[index] })
                                }
                            }
                        }
                    }

                    Card {
                        id: breathCard
                        Layout.fillWidth: true
                        title: qsTranslate("UI", "Breathing")
                        Item {
                            width: breathCard.width - 2 * Theme.pad; height: breathSw.height
                            Text {
                                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                                text: qsTranslate("UI", "Breathing effect")
                                color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                            }
                            ToggleSwitch {
                                id: breathSw
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                onToggled: (on) => page.stage({ breathSwitch: on ? 1 : 0 })
                            }
                        }
                    }

                    // Auto power off, as on the controller's Lights page "Power" card.
                    // The pad keeps it in its motor group, so this stages "motor".
                    Card {
                        id: powerCard
                        Layout.fillWidth: true
                        title: qsTranslate("UI", "Power")
                        readonly property var motor: (atk.effective || {}).motor || ({})
                        readonly property var padValue: ((atk.settings || {}).motor || {}).autoShutdownTime
                        // minutes: ATK HUB's 1..15, plus 30 / 60 (measured 2026-12-13: with 60
                        // written the pad still answered after 21 idle minutes). No "off":
                        // what 0 does is unknown and it could switch the pad off at once.
                        // "Off" writes 24 h instead: the battery runs out first. Even if the
                        // pad cut the tick count to 24 bits it would be ~42 min, never at once.
                        readonly property int offMinutes: 1440
                        readonly property var options: [1, 3, 5, 10, 15, 30, 60, offMinutes]
                        Text {
                            text: qsTranslate("UI", "Auto power off")
                            color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                        }
                        Flow {
                            width: powerCard.width - 2 * Theme.pad; spacing: 8
                            Repeater {
                                // the pad's own value gets a pill too if it isn't an option
                                model: powerCard.padValue !== undefined && powerCard.options.indexOf(powerCard.padValue) < 0
                                       ? powerCard.options.concat([powerCard.padValue]) : powerCard.options
                                PillButton {
                                    required property var modelData
                                    label: modelData === powerCard.offMinutes ? qsTranslate("UI", "Off (24 h)")
                                                                              : qsTranslate("UI", "%1 min").arg(modelData)
                                    highlight: powerCard.motor.autoShutdownTime === modelData
                                    onClicked: {
                                        if (powerCard.motor.motor1 === undefined) return
                                        var m = JSON.parse(JSON.stringify(powerCard.motor))
                                        m.autoShutdownTime = modelData
                                        atk.stageGroup("motor", m)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    AtkSaveBar { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 20 }
}
