// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Kobold.Foundation

// Header of the input viewer's axis widgets, used to select the axes to show.
ColumnLayout {
    id: root

    property string title
    // Model providing the axes of the device.
    required property var axisModel
    required property AxisSelection selection
    // Marks selected axes with their color instead of a check mark.
    property bool showColors: false
    property int entryIndent: 0

    readonly property int entryHeight: Metrics.textDetail + Metrics.gapM
    readonly property int entryMaximumWidth: Metrics.dp(200)
    readonly property int colorMarkSize: Metrics.dp(10)
    readonly property int buttonWidth: Metrics.dp(84)

    Connections {
        target: root.axisModel

        function onAxesChanged() {
            root.selection.updateAxes(root.axisModel.axes.map((e) => e.identifier))
        }
    }

    RowLayout {
        spacing: Metrics.gapM

        Label {
            text: root.title + " - Axes"
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter

            implicitHeight: 2 * Metrics.hairline
            color: Theme.line
        }

        Label {
            objectName: "axisCount"

            text: root.selection.count + " of " + root.axisModel.axes.length
            color: Theme.fgMuted
            font.pixelSize: Metrics.textDetail
        }

        Button {
            objectName: "toggleAxesButton"

            Layout.minimumWidth: root.buttonWidth

            enabled: root.selection.maximumCount > 0
            text: enabled && root.selection.isFull ? "Clear"
                : root.axisModel.axes.length > root.selection.colors.length
                    ? "Select " + root.selection.colors.length
                    : "Select all"

            onClicked: () => { root.selection.toggleAll() }
        }
    }

    Flow {
        Layout.fillWidth: true
        Layout.leftMargin: root.entryIndent

        Repeater {
            model: root.axisModel.axes

            CheckBox {
                id: _entry
                objectName: "axisEntry"

                required property var modelData

                readonly property color markColor:
                    root.selection.color(modelData.identifier) ?? "transparent"

                width: Math.min(implicitWidth, root.entryMaximumWidth)
                height: root.entryHeight
                // The spacing of a Flow would also separate its rows.
                rightPadding: Metrics.gapL
                spacing: Metrics.gapS

                text: modelData.label
                font.pixelSize: Metrics.textDetail
                hoverEnabled: true

                checked: root.selection.isSelected(modelData.identifier)
                enabled: checked || !root.selection.isFull
                onToggled: () => {
                    root.selection.setSelected(modelData.identifier, checked)
                }

                ToolTip.text: text
                ToolTip.visible: _entryLabel.truncated && hovered

                indicator: Rectangle {
                    y: (_entry.height - height) / 2
                    width: root.showColors ? root.colorMarkSize : Metrics.icon
                    height: width
                    radius: root.showColors ? 0 : Metrics.radius
                    color: root.showColors ? _entry.markColor : "transparent"
                    border.width: Metrics.hairline
                    border.color: !_entry.checked ? Theme.line
                                : root.showColors ? _entry.markColor
                                : Theme.accent

                    AppIcon {
                        anchors.centerIn: parent
                        visible: _entry.checked && !root.showColors
                        name: "check"
                        role: "accent"
                    }

                    Rectangle {
                        visible: _entry.visualFocus
                        anchors.fill: parent
                        anchors.margins: -2
                        radius: parent.radius
                        color: "transparent"
                        border.width: 2
                        border.color: Theme.accent
                    }
                }

                contentItem: Text {
                    id: _entryLabel

                    leftPadding: _entry.indicator.width + _entry.spacing
                    text: _entry.text
                    color: !_entry.enabled ? Theme.fgDisabled
                         : _entry.checked || _entry.hovered ? Theme.fg
                         : Theme.fgMuted
                    font: _entry.font
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
    }
}
