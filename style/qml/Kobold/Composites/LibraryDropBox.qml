// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Kobold.Foundation

// Drop slot of a library drag: a "Copy" and a "Link" half, or a single rejected box when
// the slot accepts neither insertion mode.
Item {
    id: root

    property var acceptedInsertionModes: []
    property string insertionMode: "link"

    RowLayout {
        anchors.fill: parent
        visible: root.acceptedInsertionModes.length > 0
        spacing: Metrics.gapL

        DropHalf {
            insertionMode: "copy"
            text: "Copy"
        }

        DropHalf {
            insertionMode: "link"
            text: "Link"
        }
    }

    Rectangle {
        objectName: "libraryDropRejected"

        anchors.fill: parent
        visible: root.acceptedInsertionModes.length === 0

        color: Theme.bgAlt
        border.color: Theme.error
        border.width: Metrics.hairline
        radius: Metrics.radius

        RejectedLabel {
            anchors.centerIn: parent
            text: "Actions incompatible"
        }
    }

    // One half of the slot, highlighted while under the cursor.
    component DropHalf: Rectangle {
        id: half
        objectName: "libraryDropHalf_" + half.insertionMode

        required property string insertionMode
        required property string text

        readonly property bool _isHovered: root.insertionMode === insertionMode
        readonly property bool _isAccepted:
            root.acceptedInsertionModes.includes(insertionMode)

        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 1

        color: _isHovered ? Theme.bgHover : Theme.bgAlt
        border.color: !_isAccepted ? Theme.error
            : _isHovered ? Theme.accent
            : Theme.line
        border.width: Metrics.hairline
        radius: Metrics.radius

        Label {
            anchors.centerIn: parent
            visible: half._isAccepted

            text: half.text
            color: half._isHovered ? Theme.fg : Theme.fgMuted
        }

        RejectedLabel {
            anchors.centerIn: parent
            visible: !half._isAccepted

            text: half.text
        }
    }

    // Text preceded by the not-allowed icon.
    component RejectedLabel: RowLayout {
        id: rejected

        property string text

        spacing: Metrics.gapS

        AppIcon {
            name: "not-allowed"
            role: "error"
        }

        Label {
            text: rejected.text
            color: Theme.error
        }
    }
}
