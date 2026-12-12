import QtQuick
import QtQuick.Layouts

// ATK Axe Pro vibration: strength of the pad's two motors and the auto power off
// time, laid out like VibrationPage. Every edit stages the whole "motor" group
// (atk.stageGroup) and lands on Save. motor3/motor4 are kept as read.
Item {
    id: page
    readonly property var motor: (atk.effective || {}).motor || ({})
    readonly property var padMotor: (atk.settings || {}).motor || ({})
    readonly property var offOptions: [1, 3, 5, 10, 15]     // minutes, as in the official UI

    // official UI: percent on screen, round(pct * 2.55) stored (0..255)
    function pct(raw) { return Math.round((raw || 0) / 2.55) }

    function stage(field, value) {
        if (page.motor.motor1 === undefined) return
        var m = JSON.parse(JSON.stringify(page.motor))
        m[field] = value
        atk.stageGroup("motor", m)
    }

    // A drag breaks the sliders' value binding, so re-apply them whenever the
    // staged/read settings change (Discard, Save, re-read).
    function sync() {
        if (page.motor.motor1 === undefined) return
        leftSlider.value = pct(page.motor.motor1)
        rightSlider.value = pct(page.motor.motor2)
    }
    Component.onCompleted: sync()
    Connections {
        target: atk
        function onPendingChanged() { page.sync() }
        function onSettingsChanged() { page.sync() }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        anchors.bottomMargin: 46 + 30            // reserve the save bar's space
        spacing: 14

        ColumnLayout {
            visible: page.motor.motor1 !== undefined
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 10
            Layout.preferredWidth: 460
            Layout.fillWidth: false     // the Cards' fillWidth would otherwise stretch it
            spacing: 16

            Card {
                title: qsTranslate("UI", "Vibration strength"); Layout.fillWidth: true
                Row {
                    width: parent.width
                    Text { text: qsTranslate("UI", "Left"); color: Theme.textDim
                           font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                    Item { width: parent.width - 70; height: 1 }
                    Text { text: leftSlider.value + "%"; color: Theme.text
                           font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                }
                AccentSlider {
                    id: leftSlider; width: parent.width; from: 0; to: 100
                    onMoved: function(value) { page.stage("motor1", Math.round(value * 2.55)) }
                }
                Row {
                    width: parent.width
                    Text { text: qsTranslate("UI", "Right"); color: Theme.textDim
                           font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                    Item { width: parent.width - 70; height: 1 }
                    Text { text: rightSlider.value + "%"; color: Theme.text
                           font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                }
                AccentSlider {
                    id: rightSlider; width: parent.width; from: 0; to: 100
                    onMoved: function(value) { page.stage("motor2", Math.round(value * 2.55)) }
                }
                // motor1 = Left / motor2 = Right is a guess, not yet checked on the pad.
                Text {
                    width: parent.width; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "The pad has two motors. Which one is left and which is right is not verified yet.")
                    color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
            }

            Card {
                title: qsTranslate("UI", "Auto power off"); Layout.fillWidth: true
                Flow {
                    width: parent.width; spacing: 8
                    Repeater {
                        // the pad's own value gets an extra pill if it isn't one of the options
                        model: page.padMotor.autoShutdownTime !== undefined
                               && page.offOptions.indexOf(page.padMotor.autoShutdownTime) < 0
                               ? page.offOptions.concat([page.padMotor.autoShutdownTime])
                               : page.offOptions
                        PillButton {
                            required property var modelData
                            label: qsTranslate("UI", "%1 min").arg(modelData)
                            highlight: page.motor.autoShutdownTime === modelData
                            onClicked: page.stage("autoShutdownTime", modelData)
                        }
                    }
                }
            }
        }
        Item { Layout.fillHeight: true }
    }

    AtkSaveBar {
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 20
    }
}
