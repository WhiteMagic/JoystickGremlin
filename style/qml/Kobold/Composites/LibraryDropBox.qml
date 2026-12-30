// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

import Kobold.Controls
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
            iconName: "duplicate"
            text: "Copy"
        }

        DropHalf {
            insertionMode: "link"
            iconName: "link"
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

        IconLabel {
            anchors.centerIn: parent

            iconName: "not-allowed"
            role: "error"
            text: "Actions incompatible"
        }
    }

    // One half of the slot, highlighted while under the cursor.
    component DropHalf: Rectangle {
        id: half
        objectName: "libraryDropHalf_" + half.insertionMode

        required property string insertionMode
        required property string iconName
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

        IconLabel {
            anchors.centerIn: parent

            iconName: half._isAccepted ? half.iconName : "not-allowed"
            role: !half._isAccepted ? "error"
                : half._isHovered ? "fg"
                : "fgMuted"
            text: half.text
        }
    }
}
