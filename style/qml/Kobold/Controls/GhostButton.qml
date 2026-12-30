// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls

import Kobold.Foundation

// Button with an icon and text, drawn without fill and border until hovered.
ToolButton {
    id: control

    readonly property bool _isActive: control.hovered || control.down

    implicitHeight: Metrics.controlHeight
    implicitWidth: leftPadding + contentItem.implicitWidth + rightPadding
    verticalPadding: 0
    leftPadding: Metrics.gapS
    rightPadding: Metrics.gapS

    contentItem: IconLabel {
        iconName: control.icon.name
        role: control._isActive ? "fg" : "fgMuted"
        text: control.text
        font.pixelSize: Metrics.textDetail
    }

    background: Rectangle {
        color: control.down ? Theme.bgSelected
             : control.hovered ? Theme.bgHover
             :                   "transparent"
        border.width: Metrics.hairline
        border.color: control._isActive ? Theme.line : "transparent"

        Rectangle {
            visible: control.visualFocus
            anchors.fill: parent
            anchors.margins: -2
            color: "transparent"
            border.width: 2
            border.color: Theme.accent
        }
    }
}
