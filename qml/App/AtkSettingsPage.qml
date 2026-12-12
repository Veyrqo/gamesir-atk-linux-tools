import QtQuick
import QtQuick.Layouts

// ATK Axe Pro settings, READ-ONLY for now: what the pad holds, read through
// AtkBridge (vendors/atk/device.py). `section` picks the tab's cards.
Item {
    id: page
    property string section: "Sticks"
    readonly property var cfg: atk.settings
    readonly property var view: cfg.view || ({})

    function pct(v) { return Math.round(v / 2.55) + "%" }

    component Row2: RowLayout {
        property string label: ""
        property string value: ""
        width: parent ? parent.width : 0
        Text {
            text: parent.label; color: Theme.textDim; Layout.fillWidth: true
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
        }
        Text {
            text: parent.value; color: Theme.text
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontM; font.weight: Font.DemiBold
        }
    }

    // left/right block of the sticks or the triggers group
    component AxisCard: Card {
        property string side: ""
        property var d: ({})
        property bool stick: true
        Layout.fillWidth: true
        Row2 { label: qsTranslate("UI", "Centre dead zone"); value: (d.midpoint_dead_zone ?? "–") + "" }
        Row2 { label: qsTranslate("UI", "Outer dead zone"); value: (d.edge_dead_zone ?? "–") + "" }
        Row2 {
            label: qsTranslate("UI", "Curve points")
            value: d.x1 === undefined ? "–"
                   : "(" + page.pct(d.x1) + ", " + page.pct(d.y1) + ")  (" + page.pct(d.x2) + ", " + page.pct(d.y2) + ")"
        }
        Row2 { visible: stick; label: qsTranslate("UI", "Invert X / Y"); value: (d.x_reverse ? "on" : "off") + " / " + (d.y_reverse ? "on" : "off") }
        Row2 { label: qsTranslate("UI", "Swapped"); value: d.exchange ? "yes" : "no" }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: atk.settingsStatus.length ? atk.settingsStatus
                      : qsTranslate("UI", "Read from the pad. Editing is not available yet.")
                color: atk.settingsStatus.indexOf("Could not") === 0 ? Theme.warn : Theme.textDim
                font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
            }
            Rectangle {
                width: rl.implicitWidth + 24; height: 28; radius: 8
                color: rh.hovered ? Theme.cardHover : Theme.card
                border.color: Theme.cardBorder; border.width: 1
                Text {
                    id: rl; anchors.centerIn: parent
                    text: qsTranslate("UI", "Read again"); color: Theme.text
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
                HoverHandler { id: rh }
                TapHandler { onTapped: atk.reloadSettings() }
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentHeight: col.implicitHeight
            clip: true

            ColumnLayout {
                id: col
                width: parent.width
                spacing: 12

                // ---- Sticks / Triggers
                RowLayout {
                    visible: page.section === "Sticks" || page.section === "Triggers"
                    Layout.fillWidth: true
                    spacing: 12
                    readonly property var grp: page.section === "Sticks" ? page.cfg.sticks : page.cfg.triggers
                    AxisCard {
                        title: page.section === "Sticks" ? qsTranslate("UI", "Left stick") : "LT"
                        d: parent.grp ? parent.grp.left : ({})
                        stick: page.section === "Sticks"
                    }
                    AxisCard {
                        title: page.section === "Sticks" ? qsTranslate("UI", "Right stick") : "RT"
                        d: parent.grp ? parent.grp.right : ({})
                        stick: page.section === "Sticks"
                    }
                }

                // ---- Vibration
                Card {
                    id: vib
                    visible: page.section === "Vibration"
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Vibration")
                    readonly property var m: page.cfg.motor || ({})
                    Row2 { label: qsTranslate("UI", "Left motor"); value: vib.m.motor1 === undefined ? "–" : page.pct(vib.m.motor1) }
                    Row2 { label: qsTranslate("UI", "Right motor"); value: vib.m.motor2 === undefined ? "–" : page.pct(vib.m.motor2) }
                    Row2 { label: qsTranslate("UI", "Auto power off"); value: vib.m.autoShutdownTime === undefined ? "–" : vib.m.autoShutdownTime + " min" }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: qsTranslate("UI", "Which motor is left and which is right is not verified yet.")
                        color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                    }
                }

                // ---- Lights
                Card {
                    visible: page.section === "Lights"
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Light")
                    Repeater {
                        model: page.cfg.lights || []
                        delegate: RowLayout {
                            required property var modelData
                            required property int index
                            width: parent.width
                            spacing: 10
                            Rectangle {
                                width: 22; height: 22; radius: 11
                                color: Qt.rgba(modelData.r / 255, modelData.g / 255, modelData.b / 255, 1)
                                border.color: Theme.cardBorder; border.width: 1
                            }
                            Text {
                                Layout.fillWidth: true
                                text: qsTranslate("UI", "Colour") + " " + (index + 1)
                                      + (modelData.breathSwitch ? " · " + qsTranslate("UI", "breathing") : "")
                                color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                            }
                            Text {
                                text: page.pct(modelData.brightness)
                                color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                            }
                        }
                    }
                }

                // ---- Rebinds + turbo
                Card {
                    visible: page.section === "Rebinds"
                    Layout.fillWidth: true
                    title: qsTranslate("UI", "Button mapping")
                    headerValue: qsTranslate("UI", "Turbo speed") + ": " + (page.view.turboSpeed || "–") + " ms"
                    GridLayout {
                        width: parent.width
                        columns: 2
                        columnSpacing: 24; rowSpacing: 4
                        Repeater {
                            model: page.view.remapRows || []
                            delegate: RowLayout {
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                readonly property var tr: (page.view.turboRows || [])[index] || ({})
                                Text {
                                    Layout.preferredWidth: 60
                                    text: modelData.key; color: Theme.text
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontM; font.weight: Font.DemiBold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.to.length ? "→ " + modelData.to : qsTranslate("UI", "default")
                                    color: modelData.to.length ? Theme.accent : Theme.textDim
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                                }
                                Text {
                                    text: parent.tr.turbo ? "TURBO" : (parent.tr.auto ? "AUTO" : "")
                                    color: Theme.accent
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                                }
                            }
                        }
                    }
                }

                // ---- Macros (back paddles)
                Repeater {
                    model: page.section === "Macros" ? (page.view.macros || []) : []
                    delegate: Card {
                        required property var modelData
                        Layout.fillWidth: true
                        title: qsTranslate("UI", "Macro slot") + " " + modelData.slot
                        headerValue: (modelData.press ? qsTranslate("UI", "on press") : qsTranslate("UI", "while held"))
                                     + " · " + modelData.cycle + " ms"
                        Repeater {
                            model: modelData.steps
                            delegate: Row2 {
                                required property var modelData
                                required property int index
                                label: (index + 1) + ". " + modelData.keys
                                value: modelData.time + " ms"
                            }
                        }
                    }
                }
                Text {
                    visible: page.section === "Macros"
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "The pad has four macro slots, most likely its back paddles. Which slot is which paddle is not verified yet.")
                    color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
            }
        }
    }
}
