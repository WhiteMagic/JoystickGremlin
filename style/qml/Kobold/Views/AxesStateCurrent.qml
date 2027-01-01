// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

import Gremlin.Device
import Gremlin.UI
import Kobold.Controls
import Kobold.Foundation

// Visualizes the current state of a device's axes through a set of bars that indicate
// the current value of each axis. This is used in the input viewer tool.
Item {
    id: _root

    property string deviceGuid
    property string title
    required property AxisSelection selection

    readonly property int axisColumnWidth: Metrics.dp(72)
    readonly property int axisBarSize:     Metrics.dp(20)

    readonly property DeviceAxisState _axisState: ModelFactory.deviceAxisState(_root)

    implicitHeight: _content.implicitHeight

    Component.onCompleted: () => { _axisState.guid = deviceGuid }

    function formatPercentage(value)
    {
        return Math.round(value * 100)
    }

    ColumnLayout {
        id: _content

        anchors.left: parent.left
        anchors.right: parent.right

        AxisSelector {
            Layout.fillWidth: true

            title: _root.title
            axisModel: _root._axisState
            selection: _root.selection
        }

        // Hidden bars take up no space in a row, unlike in a ListView.
        Flickable {
            Layout.fillWidth: true
            Layout.preferredHeight: Metrics.dp(150)

            contentWidth: _bars.width
            contentHeight: height
            clip: true
            boundsMovement: Flickable.StopAtBounds
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentWidth > width

            Row {
                id: _bars

                height: parent.height
                spacing: Metrics.gapM

                Repeater {
                    model: _root._axisState

                    ColumnLayout {
                        id: _bar
                        objectName: "axisBar"

                        required property int identifier
                        required property string label
                        required property double value

                        visible: _root.selection.isSelected(identifier)
                        height: _bars.height
                        width: _root.axisColumnWidth

                        Label {
                            Layout.fillWidth: true

                            text: _bar.label
                            horizontalAlignment: Text.AlignHCenter
                            elide: Text.ElideRight

                            ToolTip.text: text
                            ToolTip.visible: truncated && _labelHover.hovered

                            HoverHandler {
                                id: _labelHover
                            }
                        }
                        ProgressBar {
                            Layout.fillHeight: true
                            Layout.alignment: Qt.AlignHCenter

                            orientation: Qt.Vertical
                            barSize: _root.axisBarSize

                            from: -1
                            to: 1
                            value: _bar.value
                        }
                        Label {
                            Layout.alignment: Qt.AlignHCenter

                            text: _root.formatPercentage(_bar.value) + " %"
                        }
                    }
                }
            }
        }
    }

}
