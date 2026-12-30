// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Kobold.Controls
import Kobold.Foundation

// Header of an action sequence linked into a container. Its rule turns down at the
// right end into a bracket that runs along the linked actions below the header. The
// link icon acts as the drag handle for the entire group.
Item {
    id: root
    objectName: "linkedGroupHeader"

    property string description: ""
    property var actionNames: []
    property bool hasActions: false
    // Height of the header and the linked actions below it.
    property real groupHeight: 0

    // Reference to the action the header controls. Required for the drag & drop system.
    property Item dragTarget: null
    readonly property alias dragActive: _dragArea.drag.active

    readonly property string _name: description || "Sequence"

    signal actionRequested(string name)
    signal unlinkRequested()
    signal dropRequested()

    implicitHeight: Metrics.rowAction
    implicitWidth: _row.implicitWidth

    RowLayout {
        id: _row

        anchors.left: parent.left
        anchors.right: parent.right
        // Aligns the link icon with the expand icons of the actions.
        anchors.leftMargin: Metrics.gapS
        // Places the bracket between the name fields and delete icons of the actions.
        anchors.rightMargin: Metrics.controlHeight + Metrics.gapS
        anchors.verticalCenter: parent.verticalCenter
        spacing: Metrics.gapM

        AppIcon {
            name: "link"

            MouseArea {
                id: _dragArea
                objectName: "dragHandle"

                anchors.fill: parent
                cursorShape: Qt.OpenHandCursor
                drag.target: root.dragTarget
                drag.axis: Drag.YAxis

                // Handle dropping of the group, resolving the drag & drop interaction.
                onReleased: () => {
                    if (_dragArea.drag.active) {
                        root.dropRequested()
                    }
                }
            }
        }

        Label {
            objectName: "linkedGroupName"

            Layout.fillWidth: true
            Layout.maximumWidth: Math.ceil(implicitWidth)

            text: root._name
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.pixelSize: Metrics.textDetail
            font.weight: FontType.semiBold
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.minimumWidth: Metrics.gapL
            implicitHeight: Metrics.hairline
            color: Theme.line
        }

        GhostButton {
            objectName: "unlinkButton"

            icon.name: "unlink"
            text: "Unlink"

            ToolTip.visible: hovered
            ToolTip.delay: 500
            ToolTip.text: `Unlink "${root._name}"`

            onClicked: () => { root.unlinkRequested() }
        }

        AddActionMenuButton {
            objectName: "linkedGroupAddActionButton"

            variant: "ghost"
            model: root.actionNames

            onActionRequested: (name) => { root.actionRequested(name) }
        }

        // End of the rule, keeps its space in an empty group.
        Rectangle {
            id: _corner

            implicitWidth: Metrics.gapM
            implicitHeight: Metrics.hairline
            color: root.hasActions ? Theme.line : "transparent"
        }
    }

    Rectangle {
        objectName: "linkedGroupBracket"

        anchors.right: _row.right
        y: _row.y + _corner.y
        width: Metrics.hairline
        height: root.groupHeight - Metrics.actionRowInset - y
        visible: root.hasActions
        color: Theme.line
    }
}
