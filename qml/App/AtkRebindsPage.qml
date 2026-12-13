import QtQuick
import QtQuick.Layouts

// ATK Axe Pro Rebinds, laid out like ButtonsPage (master-detail): the 16 front
// buttons on the left (pressing one on the pad lights it up), the target for the
// selected one on the right, then its turbo flags and the shared turbo speed.
// Edits stage the whole "remap" / "turbo" group and land on Save.
// Turbo repeats a key while it is held; Auto turbo starts repeating on one press
// and stops on the next (both confirmed on the pad).
// The four back paddles follow the front keys: on the ATK they are macro slots,
// so assigning one stages a one-step "while held" macro holding that key.
Item {
    id: page
    property int sel: 0                          // 0..15 front key, 16..19 paddle
    readonly property var keys: atk.frontKeys
    readonly property bool paddleSel: sel >= keys.length
    readonly property int selCode: paddleSel ? 0 : (keys[sel] || 0)
    readonly property var remap: (atk.effective || {}).remap || []
    readonly property var turbo: (atk.effective || {}).turbo || ({})
    readonly property var macros: (atk.effective || {}).macros || ({})
    readonly property var macroKeys: (atk.effective || {}).macro_keys || []
    readonly property var paddleSlots: Object.keys(macros).sort(function (a, b) { return Number(a) - Number(b) })
    readonly property string selSlot: paddleSel ? (paddleSlots[sel - keys.length] || "") : ""
    // factory paddle mapping read from the pad: L3, R3, Up, Down
    readonly property var paddleDefaults: ({ "0": 11, "1": 12, "6": 14, "7": 13 })

    // what a paddle sends: its single held key (code), 0 = nothing, -1 = a real macro
    function paddleTarget(slot) {
        var m = macros[slot]
        if (!m || !m.steps || m.steps.length === 0) return 0
        if (m.steps.length > 1) return -1
        var held = []
        for (var i = 0; i < macroKeys.length; i++) {
            var v = m.steps[0].states[i] || 0
            if (!v) continue
            if (macroKeys[i] === 18 || macroKeys[i] === 19) return -1
            held.push(macroKeys[i])
        }
        return held.length === 1 ? held[0] : (held.length === 0 ? 0 : -1)
    }
    function paddleLabel(slot) {
        var t = paddleTarget(slot)
        return t > 0 ? keyName(t) : (t < 0 ? qsTranslate("UI", "macro") : qsTranslate("UI", "nothing"))
    }
    function assignPaddle(code) {
        var m = macros[selSlot]
        var idx = macroKeys.indexOf(code)
        if (!m || idx < 0) return
        var c = JSON.parse(JSON.stringify(m))
        var states = macroKeys.map(function () { return 0 })
        states[idx] = 1
        var time = (c.steps && c.steps.length === 1) ? c.steps[0].time : 200
        c.steps = [{ states: states, time: time }]
        c.burst_mode = 0
        atk.stageGroup("macro:" + selSlot, c)
    }

    function keyName(code) { return atk.keyNames[String(code)] || ("code " + code) }
    // names of the spots on the controller drawing (ControllerView), by ATK code;
    // the paddles in slot order 0, 1, 6, 7 are lower-left, lower-right, upper-left,
    // upper-right (measured 2026-12-12), i.e. the drawing's L4 / R4 / L5 / R5
    readonly property var viewNames: ({ 1: "A", 2: "B", 3: "X", 4: "Y", 5: "LB", 6: "RB", 7: "LT", 8: "RT",
                                        11: "LS", 12: "RS", 13: "Dpad Down", 14: "Dpad Up",
                                        15: "Dpad Right", 16: "Dpad Left", 93: "View", 94: "Menu" })
    readonly property var paddleSpots: ["L4", "R4", "L5", "R5"]
    readonly property string viewSource: paddleSel ? (paddleSpots[sel - keys.length] || "")
                                                   : (viewNames[selCode] || "")
    readonly property string viewTarget: {
        var t = paddleSel ? paddleTarget(selSlot) : targetCode(sel)
        return t > 0 ? (viewNames[t] || "") : ""
    }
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

    // Connection problems (what the Status tab used to say), shown only when
    // there is one: the battery and connection otherwise live in the top bar.
    // (a docked pad gets the shared dock note in Main instead)
    readonly property string problem: atk.permission === "docked" ? ""
        : !atk.present
        ? qsTranslate("UI", "Not connected. In the charging dock the receiver switches to its update mode and Deadband leaves it alone; take the pad out of the dock.")
        : atk.permission === "no-access"
        ? qsTranslate("UI", "The receiver is connected, but this user can't open it. Install the ATK udev rule from the Deadband folder (its header shows how), then replug the receiver.")
        : atk.battery < 0
        ? qsTranslate("UI", "Receiver connected, but the pad didn't answer. Turn the pad on. If it is on, unplug the receiver and plug it back in: after the computer starts or the pad leaves the dock, its settings channel can stay stuck until then.")
        // while the settings are read (a few seconds) the back paddles aren't
        // listed yet; a failed read says why
        : atk.settingsStatus
    Rectangle {
        id: banner
        visible: page.problem.length > 0
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 20
        height: visible ? bannerText.implicitHeight + 20 : 0
        radius: Theme.radius
        color: "#241B0E"; border.color: Theme.warn; border.width: 1
        Text {
            id: bannerText
            anchors.left: parent.left; anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.margins: 12
            wrapMode: Text.WordWrap
            text: page.problem
            color: Theme.warn; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
        }
    }

    Flickable {
        id: flick
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.top: banner.visible ? banner.bottom : parent.top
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
                Layout.minimumWidth: 240; Layout.preferredWidth: 280; Layout.maximumWidth: 340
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
                    // back paddles (macro slots), after the 16 front keys
                    Repeater {
                        model: page.paddleSlots
                        delegate: Rectangle {
                            id: pad
                            required property string modelData
                            required property int index
                            readonly property int selIndex: page.keys.length + index
                            // lit with its key: the pad never reports the paddle itself
                            readonly property bool down: !!(atk.feed.buttons || {})[(page.paddleSpots[index] || "").toLowerCase()]
                            width: (listCard.width - 2 * Theme.pad - 6) / 2; height: 30; radius: 6
                            color: down ? Theme.accentDim : page.sel === selIndex ? Theme.cardHover : Theme.button
                            border.color: down || page.sel === selIndex ? Theme.accent : Theme.cardBorder
                            border.width: 1
                            Text {
                                anchors.left: parent.left; anchors.leftMargin: 8
                                anchors.right: parent.right; anchors.rightMargin: 8
                                anchors.verticalCenter: parent.verticalCenter
                                elide: Text.ElideRight
                                text: (page.paddleSpots[pad.index] || "")
                                      + "  →  " + page.paddleLabel(pad.modelData)
                                color: Theme.text
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                            }
                            TapHandler { onTapped: page.sel = pad.selIndex }
                        }
                    }
                }
                Text {
                    width: listCard.width - 2 * Theme.pad; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "Press a button on the pad to find it in the list.")
                    color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
                // Measured: the Share button sends nothing to the PC (no evdev key, no
                // HID report) in PC / XInput mode, and the pad's remap list lacks it.
                Text {
                    width: listCard.width - 2 * Theme.pad; wrapMode: Text.WordWrap
                    text: qsTranslate("UI", "Share isn't listed: this pad sends nothing to the PC when it is pressed, so it can't be shown or remapped.")
                    color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
            }

            // -------- CENTRE: the controller, like the Buttons page --------
            Item {
                Layout.fillWidth: true; Layout.alignment: Qt.AlignTop
                Layout.minimumWidth: 300; Layout.preferredWidth: 520
                implicitHeight: view.height + 50
                ControllerView {
                    id: view
                    src: atk.feed
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 20
                    width: Math.min(implicitWidth, parent.width - 12)
                    height: width / aspect
                    highlightSource: page.viewSource
                    highlightTarget: page.viewTarget
                }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: view.bottom; anchors.topMargin: 10
                    width: tag.implicitWidth + 24; height: 30; radius: 8
                    color: Theme.card; border.color: Theme.cardBorder; border.width: 1
                    Text {
                        id: tag
                        anchors.centerIn: parent
                        text: (page.paddleSel ? (page.paddleSpots[page.sel - page.keys.length] || "")
                                              : page.keyName(page.selCode))
                              + "  →  " + (page.paddleSel ? page.paddleLabel(page.selSlot)
                                                          : (page.targetCode(page.sel) ? page.keyName(page.targetCode(page.sel))
                                                                                       : qsTranslate("UI", "default")))
                        color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                    }
                }
            }

            // -------- RIGHT: assign + turbo --------
            ColumnLayout {
                Layout.fillWidth: true; Layout.alignment: Qt.AlignTop
                Layout.minimumWidth: 240; Layout.preferredWidth: 300; Layout.maximumWidth: 360
                spacing: 14

                Card {
                    id: assignCard
                    title: qsTranslate("UI", "Assign — ")
                           + (page.paddleSel ? (page.paddleSpots[page.sel - page.keys.length] || "")
                                             : page.keyName(page.selCode))
                    Layout.fillWidth: true
                    Flow {
                        width: assignCard.width - 2 * Theme.pad; spacing: 6
                        PillButton {
                            label: qsTranslate("UI", "Default")
                            highlight: page.paddleSel
                                       ? page.paddleTarget(page.selSlot) === page.paddleDefaults[page.selSlot]
                                       : page.targetCode(page.sel) === 0
                            onClicked: page.paddleSel ? page.assignPaddle(page.paddleDefaults[page.selSlot])
                                                      : page.assign(0)
                        }
                        Repeater {
                            model: page.keys
                            delegate: PillButton {
                                required property int modelData
                                label: page.keyName(modelData)
                                highlight: page.paddleSel ? page.paddleTarget(page.selSlot) === modelData
                                                          : page.targetCode(page.sel) === modelData
                                onClicked: page.paddleSel ? page.assignPaddle(modelData) : page.assign(modelData)
                            }
                        }
                    }
                    Text {
                        visible: page.paddleSel
                        width: assignCard.width - 2 * Theme.pad; wrapMode: Text.WordWrap
                        text: page.paddleTarget(page.selSlot) < 0
                              ? qsTranslate("UI", "This paddle runs a macro; picking a key here replaces it. Edit macros in the Macros tab.")
                              : qsTranslate("UI", "Back paddles: L4 / R4 lower, L5 / R5 upper.")
                        color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                    }
                }

                Card {
                    id: turboCard
                    visible: !page.paddleSel
                    title: qsTranslate("UI", "Turbo — ") + page.keyName(page.selCode)
                    Layout.fillWidth: true
                    Repeater {
                        model: [{ field: "turbo", label: qsTranslate("UI", "Turbo"),
                                  hint: qsTranslate("UI", "Repeats the button while you hold it.") },
                                { field: "auto", label: qsTranslate("UI", "Auto turbo"),
                                  hint: qsTranslate("UI", "One press starts repeating, the next press stops it.") }]
                        delegate: RowLayout {
                            id: trow
                            required property var modelData
                            width: turboCard.width - 2 * Theme.pad
                            Column {
                                Layout.fillWidth: true
                                Text {
                                    text: trow.modelData.label
                                    color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                                }
                                Text {
                                    width: parent.width; wrapMode: Text.WordWrap
                                    text: trow.modelData.hint
                                    color: Theme.textFaint; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                                }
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
