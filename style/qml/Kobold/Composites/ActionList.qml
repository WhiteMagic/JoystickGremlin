// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

import Gremlin.ActionPlugins
import Gremlin.Profile
import Kobold.Controls
import Kobold.Foundation

// Renders individual actions and provides support for drag & drop.
Item {
    id: root
    objectName: "actionList_" + root.containerName

    required property ActionModel containerOwner
    required property string containerName

    // Insertion modes in which the action of a library drag can be inserted into this
    // list's container.
    readonly property var acceptedInsertionModes: DragSession.dragSource === "library"
        ? ["copy", "link"].filter((insertionMode) => {
            return containerOwner.isActionValidForInsertion(
                DragSession.actionId, insertionMode)
        })
        : []

    // Determines if valid drop slots exists for the different drag modes.
    readonly property bool _hasDropSlots: DragSession.active
        && (DragSession.dragSource === "library"
            || containerOwner.isActionValidForMove(DragSession.draggedAction))

    // Whether this list shows the actions of a linked group. The first action of an
    // action sequence is its own Root, which is not linked.
    readonly property bool _isLinkedGroup: containerOwner instanceof RootModel
        && containerOwner.sequenceIndex !== 0

    // Right inset keeping content clear of the bracket of a linked group.
    readonly property real bracketInset: _isLinkedGroup
        ? Metrics.controlHeight + Metrics.gapL
        : 0

    readonly property var _actions: containerOwner
        ? containerOwner.getActions(containerName)
        : []

    // Index of the shown drop indicator, or -1 if this list is not active.
    readonly property int _activeDropIndex: DragSession.activeList === root
        ? DragSession.activeIndex
        : -1

    // Drop indicator opening and closing animation durations in milliseconds.
    readonly property int _openDuration: 120
    readonly property int _closeDuration: 60

    implicitWidth: _content.implicitWidth
    implicitHeight: _content.implicitHeight

    // The left half of a drop slot copies, the right half links.
    function _insertionModeAt(x) {
        return x < (width - bracketInset) / 2 ? "copy" : "link"
    }

    // Main container that holds the actual content of the list.
    ColumnLayout {
        id: _content

        anchors.left: parent.left
        anchors.right: parent.right
        spacing: 0

        Repeater {
            id: _repeater

            model: root._actions

            delegate: Item {
                id: _entry

                required property var modelData
                required property int index

                Layout.fillWidth: true
                implicitWidth: _node.implicitWidth
                // Compute the height needed for this item. During a drag, the item
                // being dragged is hidden from the list view.
                implicitHeight: (DragSession.draggedEntry === _entry
                    ? 0
                    : _node.implicitHeight) + _dropIndicator.implicitHeight

                DropArea {
                    id: _dropArea

                    // Desired overhand of the drop area over the action header.
                    readonly property real _overhang: Metrics.rowAction / 2

                    anchors.left: parent.left
                    anchors.right: parent.right
                    // Position the area such that it is centered on the action's header
                    // and covers _overhand space above and below it.
                    y: Metrics.actionSpacing - _overhang
                    height: Metrics.rowAction + 2 * _overhang
                    enabled: root._hasDropSlots
                    keys: ["action"]

                    onEntered: (drag) => { _propose(drag) }
                    onPositionChanged: (drag) => { _propose(drag) }
                    onExited: { DragSession.removeDropAreaCandidate(root, _entry.index) }

                    // Sends this drop area to the DragSession to decide which indicator
                    // is selected.
                    function _propose(drag) {
                        DragSession.addDropAreaCandidate(
                            Math.abs(drag.y + y),
                            root,
                            _entry.index,
                            root._insertionModeAt(drag.x)
                        )
                    }
                }

                // Visualizes the action's drop area.
                DropIndicator {
                    id: _dropIndicator
                    objectName: "dropIndicator_" + _entry.index

                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.rightMargin: root.bracketInset

                    topSpacing: Metrics.actionSpacing
                    isOpen: root._activeDropIndex === _entry.index
                }

                // Visualize the action itself including the possible child actions
                // within.
                ActionNode {
                    id: _node

                    anchors.top: _dropIndicator.bottom
                    anchors.left: parent.left
                    anchors.right: parent.right

                    action: _entry.modelData
                    dragEntry: _entry
                    bracketInset: root.bracketInset
                }
            }
        }

        // Drop target at the bottom of a list, allowing insertion into an empty list or
        // at the end of one. This only becomes visible during an active drag event.
        Item {
            id: _defaultTarget

            Layout.fillWidth: true
            Layout.preferredHeight: _defaultIndicator.implicitHeight

            DropIndicator {
                id: _defaultIndicator
                objectName: "dropIndicator_" + root._actions.length

                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.rightMargin: root.bracketInset

                topSpacing: 0
                closedHeight: root._hasDropSlots ? Metrics.rowAction : 0
                isOpen: root._activeDropIndex === root._actions.length
            }

            DropArea {
                id: _defaultDropArea

                anchors.left: parent.left
                anchors.right: parent.right
                // Position the drop area such that it's centered on the visual
                // indicator and then overhangs symmetrically on top and bottom.
                anchors.verticalCenter: parent.top
                anchors.verticalCenterOffset: _defaultIndicator.closedHeight / 2
                height: Metrics.rowAction * 2
                enabled: root._hasDropSlots
                keys: ["action"]

                onEntered: (drag) => { _propose(drag) }
                onPositionChanged: (drag) => { _propose(drag) }
                onExited: {
                    DragSession.removeDropAreaCandidate(root, root._actions.length)
                }

                function _propose(drag) {
                    DragSession.addDropAreaCandidate(
                        Math.abs(drag.y - height / 2),
                        root,
                        root._actions.length,
                        root._insertionModeAt(drag.x)
                    )
                }
            }
        }
    }

    // Visualizes the area an action can be dropped into. Animates open and closed
    // based on if this "slot" is the one under consideration.
    component DropIndicator: Item {
        id: indicator

        // Indicates if the gap is open or closed.
        property bool isOpen: false
        // Empty space separating the box from the row above it, acting as a top margin.
        property real topSpacing: 0
        // Vertical space reserved for the indicator when closed.
        property real closedHeight: 0
        // Vertical space reserved for the indicator when fully open.
        property real openHeight: Metrics.rowAction + 2 * Metrics.gapS
        // Value of the animated height that the visual drop target has.
        property real _boxHeight: 0

        implicitHeight: topSpacing + Math.max(closedHeight, _boxHeight)

        // Animation of the visible indicator to open and close as it is triggered.
        states: State {
            name: "open"
            when: indicator.isOpen

            PropertyChanges {
                indicator._boxHeight: indicator.openHeight
            }
        }
        transitions: [
            Transition {
                to: "open"

                NumberAnimation {
                    target: indicator
                    property: "_boxHeight"
                    duration: root._openDuration
                    easing.type: Easing.OutCubic
                }
            },
            Transition {
                to: ""

                NumberAnimation {
                    target: indicator
                    property: "_boxHeight"
                    duration: root._closeDuration
                    easing.type: Easing.OutCubic
                }
            }
        ]

        // Visual indicator for a possible, but not active, drop slot with that has no
        // associated action header.
        Item {
            id: _emptyDropIndicator

            anchors.left: parent.left
            anchors.right: parent.right
            y: indicator.topSpacing + (indicator.closedHeight - height) / 2
            height: Metrics.gapM
            // The closedHeight of such a slot is non zero, while for an action linked
            // slot it is 0.
            visible: indicator.closedHeight > 0 && DragSession.active
                && indicator._boxHeight <= 0

            // Sequence of three boxes which draw the following visual: |---------|
            Rectangle {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: Metrics.hairline

                color: Theme.line
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: Metrics.hairline

                color: Theme.line
            }

            Rectangle {
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: Metrics.hairline

                color: Theme.line
            }
        }

        // Visual indicator for a drop slot.
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: indicator._boxHeight
            visible: indicator._boxHeight > 0 && DragSession.dragSource === "actionList"

            color: Theme.bgAlt
            border.color: Theme.accent
            border.width: Metrics.hairline
            radius: Metrics.radius
        }

        // Visual indicator for a drop slot of a library drag.
        Item {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: indicator._boxHeight
            visible: indicator._boxHeight > 0 && DragSession.dragSource === "library"
            clip: true

            LibraryDropBox {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                height: Metrics.rowAction

                acceptedInsertionModes: root.acceptedInsertionModes
                insertionMode: DragSession.insertionMode
            }
        }
    }
}
