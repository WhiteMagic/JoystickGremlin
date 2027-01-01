// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

import Gremlin.Device
import Gremlin.UI
import Kobold.Foundation

// Visualizes a chart showing the temporal evolution of a device's axes. This is used
// in the input viewer tool.
Item {
    id: _root

    property string deviceGuid
    property string title
    required property AxisSelection selection

    // Number of sections the grid lines divide the value and time axis into.
    readonly property int valueSections: 8
    readonly property int timeSections: 5
    readonly property int valueLabelWidth: Metrics.dp(40)

    readonly property DeviceAxisSeries _axisSeries: ModelFactory.deviceAxisSeries(_root)

    implicitHeight: _content.implicitHeight

    Component.onCompleted: () => { _axisSeries.guid = deviceGuid }

    ColumnLayout {
        id: _content

        anchors.left: parent.left
        anchors.right: parent.right

        AxisSelector {
            Layout.fillWidth: true

            title: _root.title
            axisModel: _root._axisSeries
            selection: _root.selection
            showColors: true
            entryIndent: _root.valueLabelWidth
        }

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: Metrics.dp(300)

            // Vertical grid lines and axis value labels.
            Repeater {
                model: _root.valueSections + 1

                Item {
                    id: _valueLine

                    required property int index

                    x: _plot.x
                    y: _plot.y + Math.round(index / _root.valueSections * _plot.height)
                    width: _plot.width

                    Rectangle {
                        width: parent.width
                        height: Metrics.hairline
                        color: Theme.line
                    }

                    Label {
                        anchors.right: parent.left
                        anchors.rightMargin: Metrics.gapS
                        anchors.verticalCenter: parent.top

                        text: (1 - 2 * _valueLine.index / _root.valueSections).toFixed(2)
                        color: Theme.fgMuted
                        font.family: FontType.mono
                        font.pixelSize: Metrics.textDetail
                    }
                }
            }

            // Horizontal grid lines and time labels.
            Repeater {
                model: _root.timeSections + 1

                Item {
                    id: _timeLine

                    required property int index

                    x: _plot.x + Math.round(index / _root.timeSections * _plot.width)
                    y: _plot.y
                    height: _plot.height

                    Rectangle {
                        width: Metrics.hairline
                        height: parent.height
                        color: Theme.line
                    }

                    Label {
                        anchors.top: parent.bottom
                        anchors.topMargin: Metrics.gapS
                        anchors.horizontalCenter: parent.left

                        text: ((_timeLine.index / _root.timeSections - 1)
                            * _root._axisSeries.windowSize).toFixed(1)
                        color: Theme.fgMuted
                        font.family: FontType.mono
                        font.pixelSize: Metrics.textDetail
                    }
                }
            }

            // Visualize the axis plots.
            Item {
                id: _plot

                readonly property real pixelsPerSecond:
                    width / _root._axisSeries.windowSize
                readonly property real pixelsPerUnit: height / 2
                readonly property real lineWidth: Metrics.accentMark

                property real currentTime: 0

                anchors.fill: parent
                anchors.leftMargin: _root.valueLabelWidth
                // Keeps the outermost labels within the item.
                anchors.rightMargin: Metrics.gapL
                anchors.topMargin: Metrics.gapM
                anchors.bottomMargin: 2 * Metrics.gapL

                clip: true

                function updateLineSize() {
                    if (width > 0 && height > 0) {
                        _root._axisSeries.setLineSize(
                            lineWidth / pixelsPerSecond,
                            lineWidth / pixelsPerUnit
                        )
                    }
                }

                onPixelsPerSecondChanged: () => { _lineSizeTimer.restart() }
                onPixelsPerUnitChanged: () => { _lineSizeTimer.restart() }
                onLineWidthChanged: () => { _lineSizeTimer.restart() }

                // Delay performing the line updates until resizing is done.
                Timer {
                    id: _lineSizeTimer

                    interval: 100
                    onTriggered: () => { _plot.updateLineSize() }
                }

                FrameAnimation {
                    running: _plot.visible
                    onTriggered: () => {
                        _plot.currentTime = _root._axisSeries.currentTime()
                    }
                }

                // Places the traces, which are in seconds and axis values, such that
                // the current time is at the right edge.
                Item {
                    // Transformation shifting the rendered lines across the window.
                    transform: Matrix4x4 {
                        matrix: Qt.matrix4x4(
                            _plot.pixelsPerSecond, 0, 0,
                            _plot.width - _plot.currentTime * _plot.pixelsPerSecond,
                            0, -_plot.pixelsPerUnit, 0, _plot.height / 2,
                            0, 0, 1, 0,
                            0, 0, 0, 1
                        )
                    }

                    Repeater {
                        model: _root._axisSeries.axes

                        Loader {
                            id: _axis

                            required property int index
                            required property var modelData

                            active: _root.selection.isSelected(modelData.identifier)
                            sourceComponent: Item {
                                id: _traceOwner

                                Component.onCompleted: () => {
                                    ModelFactory.axisTrace(
                                        _traceOwner,
                                        _root._axisSeries,
                                        _axis.index,
                                        _root.selection.color(_axis.modelData.identifier)
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }

}
