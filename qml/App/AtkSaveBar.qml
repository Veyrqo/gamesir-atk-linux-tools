import QtQuick

// ATK Unsaved-changes / Discard / Save bar (same look as PendingBar, driven by
// `atk`). Shows the last Save result when nothing is pending. Anchor it at the
// bottom of a page and reserve its height (46) plus margins.
Rectangle {
        id: bar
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
