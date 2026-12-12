import QtQuick
import QtQuick.Layouts

// ATK Axe Pro Macros, modelled on MacroPage (GameSir) but STAGED until Save like
// every other ATK tab. Pick a slot, set the mode and cycle time, then build the
// sequence: each step is the SET of keys held for `time` ms (sticks hold a
// direction 0..8). Every edit stages the whole macro via atk.stageGroup.
Item {
    id: page

    // slot keys ("0", "1", "6", "7") in numeric order
    readonly property var slots: Object.keys((atk.effective || {}).macros || {})
                                       .sort(function (a, b) { return Number(a) - Number(b) })
    property string slot: ""
    readonly property var m: (((atk.effective || {}).macros || {})[slot]) || null
    readonly property var keys: (atk.effective || {}).macro_keys || []
    readonly property var steps: m && m.steps ? m.steps : []
    readonly property int maxSteps: 63
    // states index lists: stick keys (18/19, direction 0..8) and on/off keys
    readonly property var stickIdx: keys.map(function (k, i) { return (k === 18 || k === 19) ? i : -1 })
                                        .filter(function (i) { return i >= 0 })
    readonly property var btnIdx: keys.map(function (k, i) { return (k === 18 || k === 19) ? -1 : i })
                                      .filter(function (i) { return i >= 0 })
    readonly property var arrows: ["·", "↑", "↗", "→", "↘", "↓", "↙", "←", "↖"]

    function keyName(code) { return atk.keyNames[String(code)] || String(code) }

    // copy the effective macro, apply fn to it, stage the whole thing
    function edit(fn) {
        if (!m) return
        var c = JSON.parse(JSON.stringify(m))
        fn(c)
        atk.stageGroup("macro:" + slot, c)
    }
    function setState(step, i, v) { edit(function (c) { c.steps[step].states[i] = v }) }
    function setTime(step, v) {
        v = Math.max(0, Math.min(327675, Math.round(v / 5) * 5))
        edit(function (c) { c.steps[step].time = v })
    }
    function addStep() {
        if (steps.length >= maxSteps) return
        edit(function (c) {
            c.steps.push({states: page.keys.map(function () { return 0 }), time: 100})
        })
    }
    function removeStep(i) { edit(function (c) { c.steps.splice(i, 1) }) }

    // A drag breaks the slider's binding, so re-apply from atk.effective on every
    // staged/read change (Discard, Save, re-read) and when the slot changes.
    // onMChanged, not onSlotChanged: that runs before the `m` binding updates.
    function sync() {
        if (slots.length && slots.indexOf(slot) < 0) slot = slots[0]
        if (m) cycleSlider.value = m.cycle_time
    }
    Component.onCompleted: sync()
    onMChanged: sync()
    Connections {
        target: atk
        function onPendingChanged() { page.sync() }
        function onSettingsChanged() { page.sync() }
    }

    // slot pill: "Paddle N" with the slot number shown small
    component SlotPill: Rectangle {
        id: sp
        property string text: ""
        property string sub: ""
        property bool highlight: false
        signal clicked()
        implicitWidth: spRow.implicitWidth + 22; implicitHeight: 30; radius: 7
        color: highlight ? Theme.accent : (spHover.hovered ? Theme.buttonHover : Theme.button)
        border.color: highlight ? Qt.lighter(Theme.accent, 1.2) : Theme.cardBorder
        border.width: 1
        Row {
            id: spRow
            anchors.centerIn: parent; spacing: 6
            Text { anchors.verticalCenter: parent.verticalCenter; text: sp.text
                   color: sp.highlight ? Theme.textOnAccent : Theme.text
                   font.family: Theme.fontFamily; font.pixelSize: Theme.fontM }
            Text { anchors.verticalCenter: parent.verticalCenter; text: sp.sub
                   color: sp.highlight ? Theme.textOnAccent : Theme.textDim; opacity: 0.8
                   font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
        }
        HoverHandler { id: spHover }
        TapHandler { onTapped: sp.clicked() }
    }

    // small on/off key chip
    component KeyChip: Rectangle {
        id: kc
        property string text: ""
        property bool held: false
        signal clicked()
        implicitWidth: kcText.implicitWidth + 12; implicitHeight: 22; radius: Theme.radiusSm
        color: held ? Theme.accent : (kcHover.hovered ? Theme.buttonHover : Theme.button)
        border.color: held ? Qt.lighter(Theme.accent, 1.2) : Theme.cardBorder; border.width: 1
        Text { id: kcText; anchors.centerIn: parent; text: kc.text
               color: kc.held ? Theme.textOnAccent : Theme.textDim
               font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
        HoverHandler { id: kcHover }
        TapHandler { onTapped: kc.clicked() }
    }

    // compact 3x3 stick direction picker; centre = neutral (0)
    component DirPicker: Row {
        id: dp
        property string text: ""
        property int value: 0
        signal picked(int v)
        readonly property var cells: [8, 1, 2, 7, 0, 3, 6, 5, 4]   // grid order
        spacing: 4
        Text { anchors.verticalCenter: parent.verticalCenter; width: 18
               text: dp.text; color: dp.value ? Theme.text : Theme.textDim
               font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
        Grid {
            anchors.verticalCenter: parent.verticalCenter
            columns: 3; spacing: 1
            Repeater {
                model: dp.cells
                delegate: Rectangle {
                    id: cell
                    required property int modelData
                    width: 13; height: 13; radius: 2
                    color: dp.value === cell.modelData ? Theme.accent
                         : (cellHover.hovered ? Theme.buttonHover : Theme.button)
                    border.color: Theme.cardBorder; border.width: 1
                    Text { anchors.centerIn: parent; text: page.arrows[cell.modelData]
                           color: dp.value === cell.modelData ? Theme.textOnAccent : Theme.textFaint
                           font.family: Theme.fontFamily; font.pixelSize: 9 }
                    HoverHandler { id: cellHover }
                    TapHandler { onTapped: dp.picked(cell.modelData) }
                }
            }
        }
    }

    // step time: − [ms field] +  (5 ms steps; the field accepts typed values)
    component TimeField: Row {
        id: tf
        property int value: 0
        signal edited(int v)
        spacing: 3
        Rectangle {
            width: 22; height: 22; radius: Theme.radiusSm
            anchors.verticalCenter: parent.verticalCenter
            color: minusHover.hovered ? Theme.buttonHover : Theme.button
            border.color: Theme.cardBorder; border.width: 1
            Text { anchors.centerIn: parent; text: "−"; color: Theme.text
                   font.family: Theme.fontFamily; font.pixelSize: Theme.fontM }
            HoverHandler { id: minusHover }
            TapHandler { onTapped: tf.edited(Math.max(0, tf.value - 5)) }
        }
        Rectangle {
            width: 60; height: 22; radius: Theme.radiusSm
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.bg; border.width: 1
            border.color: input.activeFocus ? Theme.accent : Theme.cardBorder
            TextInput {
                id: input
                anchors.fill: parent; anchors.leftMargin: 6; anchors.rightMargin: 22
                verticalAlignment: TextInput.AlignVCenter; horizontalAlignment: TextInput.AlignRight
                text: tf.value
                color: Theme.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                selectByMouse: true
                // digits only; clamped and rounded to 5 ms on commit (see MacroPage NumField)
                validator: RegularExpressionValidator { regularExpression: /[0-9]{0,6}/ }
                onEditingFinished: {
                    if (text !== "") tf.edited(parseInt(text) || 0)
                    text = Qt.binding(function () { return "" + tf.value })
                }
            }
            Text { anchors.right: parent.right; anchors.rightMargin: 5
                   anchors.verticalCenter: parent.verticalCenter
                   text: "ms"; color: Theme.textFaint
                   font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
        }
        Rectangle {
            width: 22; height: 22; radius: Theme.radiusSm
            anchors.verticalCenter: parent.verticalCenter
            color: plusHover.hovered ? Theme.buttonHover : Theme.button
            border.color: Theme.cardBorder; border.width: 1
            Text { anchors.centerIn: parent; text: "+"; color: Theme.text
                   font.family: Theme.fontFamily; font.pixelSize: Theme.fontM }
            HoverHandler { id: plusHover }
            TapHandler { onTapped: tf.edited(tf.value + 5) }
        }
    }

    FitScroll {
        id: scroller
        anchors.fill: parent
        anchors.margins: 20
        anchors.bottomMargin: bar.height + 30
        content: fitBox

        Column {
            id: fitBox
            width: scroller.availableWidth
            spacing: Math.max(6, Math.round(14 * Theme.vComp))

            // ---- slot selector ----
            Row {
                spacing: 8
                Repeater {
                    model: page.slots
                    delegate: SlotPill {
                        required property string modelData
                        required property int index
                        // slots 0, 1, 6, 7 = lower-left, lower-right, upper-left, upper-right
                        text: ["L4", "R4", "L5", "R5"][index] || qsTranslate("UI", "slot %1").arg(modelData)
                        sub: [qsTranslate("UI", "lower left"), qsTranslate("UI", "lower right"),
                              qsTranslate("UI", "upper left"), qsTranslate("UI", "upper right")][index] || ""
                        highlight: page.slot === modelData
                        onClicked: page.slot = modelData
                    }
                }
            }
            Text {
                width: parent.width; wrapMode: Text.WordWrap
                text: page.slots.length
                      ? qsTranslate("UI", "The back paddles. Edits are kept until you Save.")
                      : qsTranslate("UI", "The pad reported no macro slots.")
                color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
            }

            // ---- mode + cycle time ----
            Card {
                id: modeCard
                width: parent.width
                visible: page.m !== null
                title: qsTranslate("UI", "Mode")
                Row {
                    spacing: 8
                    PillButton { label: qsTranslate("UI", "While held")
                                 highlight: page.m !== null && page.m.burst_mode !== 1
                                 onClicked: page.edit(function (c) { c.burst_mode = 0 }) }
                    PillButton { label: qsTranslate("UI", "On press")
                                 highlight: page.m !== null && page.m.burst_mode === 1
                                 onClicked: page.edit(function (c) { c.burst_mode = 1 }) }
                }
                Row {
                    width: parent.width; spacing: 10; topPadding: 4
                    Text { text: qsTranslate("UI", "Cycle time"); color: Theme.textDim; width: 84
                           anchors.verticalCenter: parent.verticalCenter
                           font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                    AccentSlider {
                        id: cycleSlider
                        width: parent.width - 84 - 70 - 20
                        anchors.verticalCenter: parent.verticalCenter
                        from: 0; to: 1000; stepSize: 5
                        onMoved: page.edit(function (c) { c.cycle_time = Math.round(cycleSlider.value) })
                    }
                    Text { width: 70; horizontalAlignment: Text.AlignRight
                           anchors.verticalCenter: parent.verticalCenter
                           text: (page.m ? page.m.cycle_time : 0) + " ms"; color: Theme.text
                           font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                }
            }

            // ---- sequence ----
            Card {
                id: seqCard
                width: parent.width
                visible: page.m !== null
                title: qsTranslate("UI", "Sequence")
                headerValue: page.steps.length + " / " + page.maxSteps + qsTranslate("UI", " steps")

                Repeater {
                    model: page.steps.length
                    delegate: Rectangle {
                        id: stepRow
                        required property int index
                        readonly property var st: page.steps[index] || ({states: [], time: 0})
                        width: seqCard.width - 2 * Theme.pad
                        height: rowLayout.implicitHeight + 10
                        radius: Theme.radius; color: "transparent"
                        border.color: Theme.cardBorder; border.width: 1
                        RowLayout {
                            id: rowLayout
                            anchors.left: parent.left; anchors.right: parent.right
                            anchors.leftMargin: 10; anchors.rightMargin: 10
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 10
                            Text { Layout.preferredWidth: 18; text: stepRow.index + 1; color: Theme.textDim
                                   font.family: Theme.fontFamily; font.pixelSize: Theme.fontS }
                            Repeater {
                                model: page.stickIdx
                                delegate: DirPicker {
                                    required property int modelData
                                    text: page.keys[modelData] === 18 ? "LS" : "RS"
                                    value: stepRow.st.states[modelData] || 0
                                    onPicked: function (v) { page.setState(stepRow.index, modelData, v) }
                                }
                            }
                            Flow {
                                Layout.fillWidth: true; spacing: 4
                                Repeater {
                                    model: page.btnIdx
                                    delegate: KeyChip {
                                        required property int modelData
                                        text: page.keyName(page.keys[modelData])
                                        held: (stepRow.st.states[modelData] || 0) === 1
                                        onClicked: page.setState(stepRow.index, modelData, held ? 0 : 1)
                                    }
                                }
                            }
                            TimeField {
                                value: stepRow.st.time
                                onEdited: function (v) { page.setTime(stepRow.index, v) }
                            }
                            Text {
                                text: "✕"; color: Theme.textDim
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fontM
                                TapHandler { onTapped: page.removeStep(stepRow.index) }
                            }
                        }
                    }
                }
                Text {
                    visible: page.steps.length === 0
                    text: qsTranslate("UI", "No steps yet — add one to start the sequence.")
                    color: Theme.textDim; font.family: Theme.fontFamily; font.pixelSize: Theme.fontS
                }
                PillButton {
                    label: qsTranslate("UI", "+ Add step")
                    enabled: page.steps.length < page.maxSteps
                    opacity: enabled ? 1 : 0.45
                    onClicked: page.addStep()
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
