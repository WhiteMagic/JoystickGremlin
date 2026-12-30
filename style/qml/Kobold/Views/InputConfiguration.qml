// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

import Gremlin.Device
import Gremlin.Profile
import Kobold.Composites
import Kobold.Controls
import Kobold.Foundation

// Shows all action sequences associated with a single input.
Item {
    id: _root

    property InputItemModel inputItemModel
    property int inputIndex
    property bool libraryOpen: false
    // Width of the library panel when visible or hidden.
    readonly property int libraryWidth: _libraryPanel.visible
        ? _libraryPanel.implicitWidth : 0

    // Distance from the top and bottom edge of the list in which a drag scrolls it.
    readonly property real _scrollZone: Metrics.rowAction * 1.5
    // Scroll speed at the edge of the list in pixels per second.
    readonly property real _maxScrollSpeed: Metrics.rowAction * 20

    // Scroll speed for a cursor position within the list, negative when scrolling up.
    function _scrollSpeedAt(position) {
        if (position.x < 0 || position.x > _listView.width) {
            return 0
        }
        const intoTop = _scrollZone - position.y
        const intoBottom = position.y - (_listView.height - _scrollZone)
        if (intoTop > 0) {
            return -Math.min(intoTop / _scrollZone, 1) * _maxScrollSpeed
        }
        if (intoBottom > 0) {
            return Math.min(intoBottom / _scrollZone, 1) * _maxScrollSpeed
        }
        return 0
    }

    // Scrolls the action sequences while an action is held near the list's edges.
    FrameAnimation {
        running: DragSession.active && _cursor.active

        onTriggered: () => {
            const speed = _root._scrollSpeedAt(
                _listView.mapFromItem(_root, _cursor.point.position))
            if (speed === 0) {
                return
            }
            const top = _listView.originY
            const bottom = Math.max(
                top, top + _listView.contentHeight - _listView.height)
            _listView.contentY = Math.max(
                top, Math.min(_listView.contentY + speed * frameTime, bottom))
        }
    }

    // Handles a drag onto a new sequence slot in between two existing sequences.
    function _proposeNewSequence(sequenceIndex, insertionMode) {
        DragSession.newSequenceTarget = inputItemModel
        DragSession.newSequenceIndex = sequenceIndex
        DragSession.insertionMode = insertionMode
        DragSession.acceptedInsertionModes = ["copy", "link"].filter(
            (candidateInsertionMode) => {
                return inputItemModel.isActionValidForInsertion(
                    DragSession.actionId, candidateInsertionMode)
            }
        )
    }

    // If a burst of input changes arrives, such as input highlighting, only
    // the most recent and thus visible update is executed, all others dropped.
    Timer {
        id: _debounceTimer
        objectName: "inputDebounceTimer"

        interval: 10
        onTriggered: () => {
            _root.inputItemModel = backend.getInputItem(uiState.currentInput)
        }
    }

    // Trigger a UI update when the input changes.
    Connections {
        target: uiState

        function onInputChanged() {
            _debounceTimer.restart()
        }
    }

    Connections {
        target: signal

        function onReloadCurrentInputItem() {
            // Sidestep the debounce timer when reloading an item.
            _debounceTimer.stop()
            _root.inputItemModel = backend.getInputItem(uiState.currentInput)
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        ColumnLayout {
            id: _content

            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: Metrics.gapM

            // Visualizes all action sequences associated with this input.
            ScrollList {
                id: _listView

                Layout.fillHeight: true
                Layout.fillWidth: true

                visible: count > 0
                scrollbarAlwaysVisible: true
                spacing: Metrics.gapS

                model: _root.inputItemModel
                delegate: _entryDelegate
                reuseItems: false
                // Edge scrolling stops at fractional positions, which blurs text.
                pixelAligned: true

                onContentYChanged: () => { DragSession.refreshDropAreas() }

                // Drop sequence above the first action sequence.
                header: Item {
                    id: _leadingWrapper

                    width: _listView.width
                    height: Metrics.gapL

                    Item {
                        id: _leadingAnchor
                        anchors.fill: parent
                    }

                    RowDropBand {
                        target: _leadingAnchor
                        edge: "top"

                        validationCallback: function(drop) {
                            return drop.getDataAsString("type") === "sequence"
                        }
                        dropCallback: function(drop) {
                            _root.inputItemModel.dropAction(drop.text, "", true)
                        }
                    }
                }
            }

            // Action sequence instance visualization.
            Component {
                id: _entryDelegate

                Item {
                    id: _delegate

                    height: _sequenceColumn.height
                    width: view.width

                    property ListView view: ListView.view

                    // Destroying the action sequence a dragged action belongs to when
                    // it is scrolled out of view would end the drag.
                    ListView.delayRemove: DragSession.active

                    ColumnLayout {
                        id: _sequenceColumn

                        width: parent.width
                        spacing: Metrics.gapS

                        ActionSequence {
                            id: _sequence

                            Layout.fillWidth: true

                            sequence: modelData
                            inputItemModel: _root.inputItemModel
                        }

                        // Button to add a new action sequence below this one. Changes
                        // its visual appearance on hover, to turn from a plan text
                        // visual to a clear button visual. When dragging an entry from
                        // the library over it, drop targets to copy or link actions
                        // are shown instead.
                        Item {
                            id: _divider
                            objectName: "newActionSequenceDivider"

                            Layout.fillWidth: true
                            Layout.leftMargin: Metrics.gapM
                            Layout.rightMargin: Metrics.gapM * 2
                            implicitHeight: Metrics.rowAction

                            Button {
                                id: _ghostRow

                                anchors.fill: parent
                                visible: !_dividerDropArea.containsDrag

                                text: "New Action Sequence"
                                icon.name: "plus"

                                background: Item {
                                    Rectangle {
                                        visible: !(_ghostRow.hovered || _ghostRow.down)
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: parent.width
                                        height: Metrics.hairline
                                        color: Theme.line
                                    }

                                    Rectangle {
                                        visible: !(_ghostRow.hovered || _ghostRow.down)
                                        anchors.verticalCenter: parent.verticalCenter
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        width: Metrics.labelColumn
                                        height: Metrics.hairline
                                        color: Theme.bg
                                    }

                                    Rectangle {
                                        visible: _ghostRow.hovered || _ghostRow.down
                                        anchors.fill: parent
                                        color: "transparent"
                                        radius: Metrics.radius
                                        border.width: Metrics.hairline
                                        border.color: Theme.line
                                    }
                                }

                                onClicked: () => {
                                    _root.inputItemModel.createActionSequenceAtIndex(
                                        index + 1)
                                }
                            }

                            LibraryDropBox {
                                anchors.fill: parent
                                visible: _dividerDropArea.containsDrag

                                acceptedInsertionModes: DragSession.acceptedInsertionModes
                                insertionMode: DragSession.insertionMode
                            }

                            DropArea {
                                id: _dividerDropArea

                                anchors.fill: parent
                                enabled: DragSession.dragSource === "library"
                                keys: ["action"]

                                onEntered: (drag) => { _propose(drag) }
                                onPositionChanged: (drag) => { _propose(drag) }
                                onExited: () => { DragSession.newSequenceTarget = null }

                                function _propose(drag) {
                                    _root._proposeNewSequence(
                                        index + 1, drag.x < width / 2 ? "copy" : "link")
                                }
                            }
                        }
                    }

                    // Drop location below the action sequence for reordering of entire
                    // action sequences via drag&drop.
                    RowDropBand {
                        target: _divider
                        coverTarget: true
                        enabled: DragSession.dragSource !== "library"

                        validationCallback: function(drop) {
                            return drop.getDataAsString("type") === "sequence"
                        }
                        dropCallback: function(drop) {
                            _root.inputItemModel.dropAction(
                                drop.text,
                                modelData.rootAction.id,
                                false
                            )
                        }
                    }
                }
            }

            // Shown when no actions are mapped to this input. A button to visually
            // indicate how to add an new sequence. When dragging an entry from the
            // library the copy and link actions are shown instead.
            Item {
                id: _emptyState

                visible: _listView.count === 0 && _root.inputItemModel !== null
                Layout.fillWidth: true
                Layout.preferredHeight: _emptyStateDropArea.containsDrag
                    ? Metrics.rowAction
                    : Metrics.rowInput
                Layout.margins: Metrics.gapM

                Button {
                    objectName: "newActionSequenceButton"

                    anchors.fill: parent
                    visible: !_emptyStateDropArea.containsDrag

                    text: "New Action Sequence"
                    icon.name: "plus"

                    onClicked: () => {
                        _root.inputItemModel.createActionSequenceAtIndex(0)
                    }

                    // Marks the button as a drop target during a library drag.
                    Rectangle {
                        anchors.fill: parent
                        visible: DragSession.dragSource === "library"

                        color: "transparent"
                        border.color: Theme.accent
                        border.width: Metrics.hairline
                        radius: Metrics.radius
                    }
                }

                LibraryDropBox {
                    anchors.fill: parent
                    visible: _emptyStateDropArea.containsDrag

                    acceptedInsertionModes: DragSession.acceptedInsertionModes
                    insertionMode: DragSession.insertionMode
                }
            }
        }

        // Library panel enabling dragging actions from it into the action editor.
        LibraryPanel {
            id: _libraryPanel

            Layout.fillHeight: true
            Layout.preferredWidth: implicitWidth

            visible: _root.libraryOpen
            inputItemModel: _root.inputItemModel

            onCloseRequested: () => { _root.libraryOpen = false }
        }
    }

    // Dropping an action from the library anywhere on the empty sequence pane creates a
    // new sequence holding it. The cursor's x positiond determines the insertion mode
    // being used.
    DropArea {
        id: _emptyStateDropArea

        // _content is only as tall as the button while there are no sequences, thus the
        // height has to come from _root. The RowLayout fills _root, so _content's
        // horizontal geometry is valid here.
        x: _content.x
        width: _content.width
        height: _root.height
        enabled: DragSession.dragSource === "library" && _emptyState.visible
        keys: ["action"]

        onEntered: (drag) => { _propose(drag) }
        onPositionChanged: (drag) => { _propose(drag) }
        onExited: () => { DragSession.newSequenceTarget = null }

        function _propose(drag) {
            const center = _emptyState.x + _emptyState.width / 2
            _root._proposeNewSequence(0, drag.x < center ? "copy" : "link")
        }
    }

    // Tracks the cursor while the MouseArea of the dragged action holds the mouse. Has
    // to be above everything else, as a PointHandler ignores presses that are already
    // held by another item. Covers the library panel as library drags start there.
    Item {
        anchors.fill: parent

        PointHandler {
            id: _cursor
        }
    }
}
