import QtQuick
import QtQuick.Layouts

// ATK Axe Pro Rebinds, laid out like ButtonsPage (master-detail): the 16 front
// buttons on the left (pressing one on the pad lights it up), the target for the
// selected one on the right, then its turbo flags and the shared turbo speed.
// Edits stage the whole "remap" / "turbo" group and land on Save.
// UNVERIFIED (see vendors/atk): which turbo list is "turbo" and which "auto".
Item {
    id: page
    property int sel: 0                          // index into atk.frontKeys
    readonly property var keys: atk.frontKeys
    readonly property int selCode: keys[sel] || 0
    readonly property var remap: (atk.effective || {}).remap || []
    readonly property var turbo: (atk.effective || {}).turbo || ({})

    function keyName(code) { return atk.keyNames[String(code)] || ("code " + code) }
    // 0 = default; a key mapped to itself is shown as default too
    function targetCode(i) {
        var c = remap[i] || 0
        return c === keys[i] ? 0 : c
    }
    function assign(code) {
        var m = JSON.parse(JSON.stringify(remap))
        if (m.length === 0) return
        m[sel] = code === selCode ? 0 : code
        atk.stageGroup("remap", m)
    }
    function turboBit(list, i) { return !!((turbo[list] || [])[i]) }
    function setTurbo(field, value) {
        if (turbo.speed_ms === undefined) return
        var t = JSON.parse(JSON.stringify(turbo))
        if (field === "speed_ms") t.speed_ms = value
        else t[field][sel] = value ? 1 : 0
        atk.stageGroup("turbo", t)
    }
    // live input: is the pad's button with this code held right now?
    function pressed(code) {
        var b = atk.buttons || {}, d = atk.dpad || [0, 0], t = atk.triggers || [0, 0]
        switch (code) {
        case 7: return (t[0] || 0) > 0.5
        case 8: return (t[1] || 0) > 0.5
        case 13: return d[1] > 0
        case 14: return d[1] < 0
        case 15: return d[0] > 0
        case 16: return d[0] < 0
        }
        var live = { 1: "A", 2: "B", 3: "X", 4: "Y", 5: "LB", 6: "RB",
                     11: "LS", 12: "RS", 93: "View", 94: "Menu" }[code]
        return live !== undefined && !!b[live]
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: 20
        anchors.bottomMargin: bar.height + 30
        contentHeight: row.implicitHeight
        clip: true

        RowLayout {
            id: row
            width: flick.width
            spacing: 16

            // -------- LEFT: source list --------
            Card {
                id: listCard
                title: qsTranslate("UI", "Button Mapping")
                Layout.fillWidth: true; Layout.alignment: Qt.AlignTop
                Layout.minimumWidth: 260; Layout.preferredWidth: 340; Layout.maximumWidth: 420
                Grid {
                    width: listCard.width - 2 * Theme.pad; columns: 2; spacing: 6
                    Repeater {
                        model: page.keys
                        delegate: Rectangle {
                            id: src
                            required property int modelData
                            required property int index
                            readonly property bool down: page.pressed(modelData)
                            readonly property int target: page.targetCode(index)
                            width: (listCard.width - 2 * Theme.pad - 6) / 2; height: 30; radius: 6
                            color: down ? Theme.accentDim : page.sel === index ? Theme.cardHover : Theme.button
                            border.color: down || page.sel === index ? Theme.accent : Theme.cardBorder
                            border.width: 1
                            Text {
                                anchors.left: parent.left; anchors.leftMargin: 8
                                anchors.right: parent.right; anchors.rightMargin: 8
                                anchors.verticalCenter: parent.verticalCenter
                                elide: Text.ElideRight
                                text: page.keyName(src.modelData)
                                      + (src.target ? "  →  " + page.keyName(src.target) : "")
                                color: src.target || src.down ? Theme.text : Theme.textDim
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                            }
                            TapHandler { onTapped: page.sel = src.index }
                        }
                    }
                }
                Text {
                    width: listCard.width - 2 * Theme.pad; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "Press a button on the pad to find it in the list.")
                    color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
            }

            // -------- RIGHT: assign + turbo --------
            ColumnLayout {
                Layout.fillWidth: true; Layout.alignment: Qt.AlignTop
                Layout.minimumWidth: 260; Layout.preferredWidth: 420
                spacing: 14

                Card {
                    id: assignCard
                    title: qsTranslate("UI", "Assign — ") + page.keyName(page.selCode)
                    Layout.fillWidth: true
                    Flow {
                        width: assignCard.width - 2 * Theme.pad; spacing: 6
                        PillButton {
                            label: qsTranslate("UI", "Default")
                            highlight: page.targetCode(page.sel) === 0
                            onClicked: page.assign(0)
                        }
                        Repeater {
                            model: page.keys
                            delegate: PillButton {
                                required property int modelData
                                label: page.keyName(modelData)
                                highlight: page.targetCode(page.sel) === modelData
                                onClicked: page.assign(modelData)
                            }
                        }
                    }
                }

                Card {
                    id: turboCard
                    title: qsTranslate("UI", "Turbo — ") + page.keyName(page.selCode)
                    Layout.fillWidth: true
                    Repeater {
                        model: [{ field: "turbo", label: qsTranslate("UI", "Turbo") },
                                { field: "auto", label: qsTranslate("UI", "Auto turbo") }]
                        delegate: RowLayout {
                            id: trow
                            required property var modelData
                            width: turboCard.width - 2 * Theme.pad
                            Text {
                                text: trow.modelData.label; Layout.fillWidth: true
                                color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                            }
                            ToggleSwitch {
                                checked: page.turboBit(trow.modelData.field, page.sel)
                                onToggled: function (on) {
                                    page.setTurbo(trow.modelData.field, on)
                                    // the tap broke the binding: re-bind to the staged value
                                    checked = Qt.binding(function () { return page.turboBit(trow.modelData.field, page.sel) })
                                }
                            }
                        }
                    }
                }

                Card {
                    id: speedCard
                    title: qsTranslate("UI", "Turbo speed")
                    Layout.fillWidth: true
                    Flow {
                        width: speedCard.width - 2 * Theme.pad; spacing: 6
                        Repeater {
                            model: [{ ms: 50, label: qsTranslate("UI", "Fast") },
                                    { ms: 80, label: qsTranslate("UI", "Medium") },
                                    { ms: 200, label: qsTranslate("UI", "Slow") }]
                            delegate: PillButton {
                                required property var modelData
                                label: modelData.label + "  " + modelData.ms + " ms"
                                highlight: page.turbo.speed_ms === modelData.ms
                                onClicked: page.setTurbo("speed_ms", modelData.ms)
                            }
                        }
                    }
                    Text {
                        width: speedCard.width - 2 * Theme.pad; wrapMode: Text.WordWrap
                        text: qsTranslate("UI", "One speed for every turbo button.")
                        color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                    }
                }
            }
        }
    }

    AtkSaveBar {
        id: bar
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: 20
    }
}
