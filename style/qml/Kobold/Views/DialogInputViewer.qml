// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

import Gremlin.Device
import Gremlin.UI
import Kobold.Foundation
import "helpers.js" as Helpers

Window {
    id: _inputViewer

    minimumWidth: Metrics.dp(900)
    minimumHeight: Metrics.dp(500)

    readonly property int deviceListMinWidth: Metrics.dp(250)
    readonly property int deviceListMaxWidth: Metrics.dp(400)
    readonly property DeviceListModel _deviceData:
        ModelFactory.deviceListModel(_inputViewer, "physical_virtual_logical")

    property var _geom: null
    // True until Component.onCompleted, suppresses saving geometry information before
    // restoring saved values.
    property bool _restoringGeometry: true

    color: Theme.bg

    title: "Input Viewer"

    Connections {
        target: _inputViewer

        function onClosing() {
            _stateDisplay.children.forEach((child) => {
                child.destroy()
            })
            backend.resumeInputHighlighting()
        }
    }

    Component.onCompleted: () => {
        backend.pauseInputHighlighting()
        _geom = ModelFactory.windowGeometry(
            _inputViewer, "input-viewer-geometry", Metrics.windowWidth, Metrics.dp(800),
            minimumWidth, minimumHeight
        )
        x = _geom.x
        y = _geom.y
        width = _geom.width
        height = _geom.height
        _restoringGeometry = false
    }

    // Saves window geometry after a short delay, to avoid saving geometry while it is
    // still actively being changed.
    Timer {
        id: _geometrySaveTimer
        interval: 500
        repeat: false
        onTriggered: {
            _geom.save(
                _inputViewer.x,
                _inputViewer.y,
                _inputViewer.width,
                _inputViewer.height
            )
        }
    }

    // Save window geometry upon changes.
    onXChanged: if (!_restoringGeometry) _geometrySaveTimer.restart()
    onYChanged: if (!_restoringGeometry) _geometrySaveTimer.restart()
    onWidthChanged: if (!_restoringGeometry) _geometrySaveTimer.restart()
    onHeightChanged: if (!_restoringGeometry) _geometrySaveTimer.restart()

    // Storage for information outlasting input widgets, such as selections.
    property var _widgets: ({})
    property var _unfoldedDevices: ({})
    property var _axisSelections: ({})

    Connections {
        target: _inputViewer._deviceData

        function onModelReset() {
            _inputViewer.destroyWidgetsOfMissingDevices()
        }
    }

    Component {
        id: _axisSelectionComponent

        AxisSelection {}
    }

    function axisSelection(typeName, guid) {
        const key = typeName + guid
        if (!(key in _axisSelections)) {
            _axisSelections[key] = _axisSelectionComponent.createObject(
                _inputViewer,
                { isLogicalDevice: guid === _deviceData.logicalDeviceGuid }
            )
        }
        return _axisSelections[key]
    }

    function widgetExists(typeName, guid) {
        return (typeName + guid) in _widgets
    }

    function createWidget(typeName, guid, name, properties) {
        let component = Qt.createComponent("Kobold.Views", typeName)
        if (component.status == Component.Error) {
            console.log(component.errorString())
            return
        }

        _widgets[typeName + guid] = component.createObject(
            _stateDisplay,
            Object.assign({
                deviceGuid: guid,
                title: name,
                "Layout.fillWidth": true
            }, properties)
        )
    }

    function destroyWidget(key) {
        _widgets[key].destroy()
        delete _widgets[key]
    }

    function destroyWidgetsOfMissingDevices() {
        const guids = []
        for (let i = 0; i < _deviceData.rowCount(); ++i) {
            // Ensure comparison works by turning all keys into uppercase.
            guids.push(_deviceData.uuidAtIndex(i).toUpperCase())
        }
        Object.keys(_widgets)
            .filter((key) => !guids.includes(_widgets[key].deviceGuid))
            .forEach((key) => destroyWidget(key))
    }

    RowLayout {
        id: _root
        objectName: "inputViewerContent"

        anchors.fill: parent

        spacing: 0

        ScrollView {
            Layout.alignment: Qt.AlignTop
            Layout.minimumWidth: _inputViewer.deviceListMinWidth
            Layout.maximumWidth: _inputViewer.deviceListMaxWidth
            Layout.fillHeight: true

            // Includes the room taken up by the scrollbar.
            padding: Metrics.gapL

            ColumnLayout {
                anchors.fill: parent

                Repeater {
                    model: _inputViewer._deviceData
                    delegate: _deviceDelegate
                }
            }
        }

        // Dynamic scrollview that contains dynamically generated widgets.
        ScrollView  {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Includes the room taken up by the scrollbar.
            padding: Metrics.gapL
            contentWidth: availableWidth

            ColumnLayout {
                id: _stateDisplay

                anchors.left: parent.left
                anchors.right: parent.right

                spacing: Metrics.gapL
            }
        }
    }

    // Display the collapsible visualization toggles for a single device.
    Component {
        id: _deviceDelegate

        ColumnLayout {
            id: _delegateContent
            objectName: "inputViewerDevice"

            required property int index
            required property string name
            required property string guid

            // Device header.
            RowLayout {
                ToolButton {
                    id: _foldButton
                    objectName: "foldButton"

                    checkable: true
                    checked: _delegateContent.guid in _inputViewer._unfoldedDevices
                    icon.name: "chevron-down"
                    rotation: checked ? 0 : -90

                    onClicked: () => {
                        if (checked) {
                            _inputViewer._unfoldedDevices[_delegateContent.guid] = true
                        } else {
                            delete _inputViewer._unfoldedDevices[_delegateContent.guid]
                        }
                    }
                }

                Label {
                    Layout.fillWidth: true

                    text: name
                }
            }

            // Per device visualization toggles.
            ColumnLayout {
                visible: _foldButton.checked

                Layout.leftMargin: _foldButton.width

                WidgetToggle {
                    text: "Axes - Temporal"
                    typeName: "AxesStateSeries"
                    guid: _delegateContent.guid
                    name: _delegateContent.name
                    hasAxisSelection: true
                }
                WidgetToggle {
                    text: "Axes - Current"
                    typeName: "AxesStateCurrent"
                    guid: _delegateContent.guid
                    name: _delegateContent.name
                    hasAxisSelection: true
                }
                WidgetToggle {
                    text: "Buttons & Hats"
                    typeName: "ButtonState"
                    guid: _delegateContent.guid
                    name: _delegateContent.name
                }
            }
        }
    }

    // Shows or hides one widget of a device.
    component WidgetToggle: CheckBox {
        required property string typeName
        required property string guid
        required property string name
        property bool hasAxisSelection: false

        Component.onCompleted: () => {
            checked = _inputViewer.widgetExists(typeName, guid)
        }

        onClicked: () => {
            if (checked) {
                const properties = hasAxisSelection
                    ? { selection: _inputViewer.axisSelection(typeName, guid) }
                    : {}
                _inputViewer.createWidget(typeName, guid, name, properties)
                checked = _inputViewer.widgetExists(typeName, guid)
            } else {
                _inputViewer.destroyWidget(typeName + guid)
            }
        }
    }
}
