import QtQuick
import QtQuick.Layouts

// ATK Axe Pro vibration: strength of the pad's two motors, laid out like
// VibrationPage, with rumble tests (kernel force feedback, nothing written).
// Every edit stages the whole "motor" group (atk.stageGroup) and lands on Save;
// motor3/motor4 are kept as read. Auto power off lives on the Lights tab.
Item {
    id: page
    readonly property var motor: (atk.effective || {}).motor || ({})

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
                PillButton { label: qsTranslate("UI", "Test left motor"); onClicked: atk.rumbleTest(100, 0) }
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
                PillButton { label: qsTranslate("UI", "Test right motor"); onClicked: atk.rumbleTest(0, 100) }
                // motor1 = Left / motor2 = Right is a guess, not yet checked on the pad.
                Text {
                    width: parent.width; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "The pad has two motors. Which one is left and which is right is not verified yet. The tests use the strength saved on the pad: at 0% it does not rumble.")
                    color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
                PillButton { label: qsTranslate("UI", "Test both motors"); onClicked: atk.rumbleTest(100, 100) }
            }

        }
        Item { Layout.fillHeight: true }
    }

    AtkSaveBar {
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 20
    }
}
