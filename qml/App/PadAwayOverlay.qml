import QtQuick

// Covers a pad's settings pages while the pad can't be reached (unplugged, off,
// docked, not answering): nothing can be changed without it, and the bridge has
// already dropped the unsaved edits (Mehmet, 2026-12-13). Clicks stop here.
Rectangle {
    id: overlay
    property string message
    anchors.fill: parent; z: 100
    color: Qt.rgba(Theme.bg.r, Theme.bg.g, Theme.bg.b, 0.92)
    MouseArea { anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.AllButtons
                onWheel: (wheel) => wheel.accepted = true }
    Card {
        anchors.centerIn: parent; width: 460
        title: qsTranslate("UI", "Controller not reachable")
        Text {
            width: parent.width; wrapMode: Text.WordWrap
            text: overlay.message
            color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
        }
    }
}
