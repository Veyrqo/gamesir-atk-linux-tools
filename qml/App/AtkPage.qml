import QtQuick
import QtQuick.Layouts

// ATK Axe / Axe Pro status page (AtkBridge, read-only for now): connection,
// battery and charging from the pad's heartbeat reply.
Item {
    id: page

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 14

        ColumnLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 10
            Layout.preferredWidth: 460
            spacing: 16

            Card {
                Layout.fillWidth: true
                title: qsTranslate("UI", "ATK Axe Pro")
                Text {
                    width: parent.width; wrapMode: Text.WordWrap
                    text: !atk.present
                          ? qsTranslate("UI", "Not connected. In the charging dock the receiver switches to its update mode and Deadband leaves it alone; take the pad out of the dock.")
                          : atk.permission === "no-access"
                          ? qsTranslate("UI", "The receiver is connected, but this user can't open it. Install the ATK udev rule from the Deadband folder (its header shows how), then replug the receiver.")
                          : atk.battery < 0
                          ? qsTranslate("UI", "Receiver connected, but the pad didn't answer. Turn the pad on. If it is on, unplug the receiver and plug it back in: after the computer starts, its settings channel can stay stuck until then.")
                          : qsTranslate("UI", "Connected over the 2.4 GHz receiver.")
                    color: atk.present && atk.permission === "ok" && atk.battery >= 0 ? Theme.textDim : Theme.warn
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                }
            }

            Card {
                Layout.fillWidth: true
                visible: atk.present && atk.battery >= 0
                title: qsTranslate("UI", "Battery")
                headerValue: atk.battery + "%" + (atk.charging ? " · " + qsTranslate("UI", "charging") : "")
                Rectangle {
                    width: parent.width; height: 10; radius: 5
                    color: Theme.cardHover
                    Rectangle {
                        width: parent.width * Math.max(0.03, atk.battery / 100); height: parent.height
                        radius: 5
                        color: atk.battery <= 33 ? Theme.warn : Theme.accent
                    }
                }
                Text {
                    width: parent.width; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "The pad reports its battery in four steps only: 0, 33, 67 or 100 %.")
                    color: Theme.textDim
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
            }

            // Live input tester: read from the pad's evdev node, nothing grabbed.
            Card {
                Layout.fillWidth: true
                visible: atk.present
                title: qsTranslate("UI", "Live input")
                Row {
                    spacing: 18
                    anchors.horizontalCenter: parent.horizontalCenter
                    Repeater {
                        model: [0, 2]                       // left stick, right stick
                        delegate: Rectangle {
                            required property int modelData
                            width: 110; height: 110; radius: 55
                            color: Theme.cardHover
                            border.color: Theme.cardBorder; border.width: 1
                            Rectangle {
                                width: 14; height: 14; radius: 7
                                color: Theme.accent
                                x: parent.width / 2 - 7 + atk.sticks[parent.modelData] * (parent.width / 2 - 7)
                                y: parent.height / 2 - 7 + atk.sticks[parent.modelData + 1] * (parent.height / 2 - 7)
                            }
                        }
                    }
                    Column {
                        spacing: 8
                        anchors.verticalCenter: parent.verticalCenter
                        Repeater {
                            model: ["LT", "RT"]
                            delegate: Row {
                                required property int index
                                required property string modelData
                                spacing: 6
                                Text {
                                    width: 22; text: modelData; color: Theme.textDim
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                                }
                                Rectangle {
                                    width: 90; height: 10; radius: 5
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: Theme.cardHover
                                    Rectangle {
                                        width: parent.width * atk.triggers[index]; height: parent.height
                                        radius: 5; color: Theme.accent
                                    }
                                }
                            }
                        }
                    }
                }
                Flow {
                    width: parent.width
                    spacing: 6
                    Repeater {
                        model: ["A", "B", "X", "Y", "LB", "RB", "View", "Menu", "Home", "LS", "RS",
                                "Up", "Down", "Left", "Right"]
                        delegate: Rectangle {
                            required property string modelData
                            readonly property bool on: modelData === "Up" ? atk.dpad[1] < 0
                                                     : modelData === "Down" ? atk.dpad[1] > 0
                                                     : modelData === "Left" ? atk.dpad[0] < 0
                                                     : modelData === "Right" ? atk.dpad[0] > 0
                                                     : atk.buttons[modelData] === true
                            width: lbl.implicitWidth + 18; height: 26; radius: 6
                            color: on ? Theme.accent : Theme.cardHover
                            Text {
                                id: lbl
                                anchors.centerIn: parent
                                text: parent.modelData
                                color: parent.on ? Theme.textOnAccent : Theme.textDim
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                            }
                        }
                    }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }
}
