// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Gremlin.Profile
import Gremlin.UI
import Kobold.Controls
import Kobold.Foundation

// Lists the profile's sequences with their action trees.
Item {
    id: _root
    objectName: "libraryPanel"

    property InputItemModel inputItemModel

    readonly property int _panelWidth: Metrics.dp(400)
    // // Deeper rows keep this indent and show their depth instead.
    // readonly property int _maxIndentDepth: 4
    readonly property real _wheelStep: Metrics.inputRowPitch * 3
    readonly property LibraryModel _libraryModel: ModelFactory.libraryModel(_root)

    signal closeRequested()

    implicitWidth: _panelWidth

    Binding {
        target: _root._libraryModel
        property: "inputItem"
        value: _root.inputItemModel
    }

    Binding {
        target: _root._libraryModel
        property: "viewOpen"
        value: _root.visible
    }

    function _clearFilter() {
        _filterField.clear()
        _filterDelay.stop()
        _libraryModel.filterText = ""
    }

    // // Expands every row, then collapses the rows the model holds as collapsed.
    // function _syncExpansion() {
    //     _treeView.expandRecursively()
    //     if (_libraryModel.filterText === "") {
    //         // Reverse, so collapsing never shifts the rows still to be visited.
    //         for (const index of _collapsedIndices().reverse()) {
    //             _treeView.collapse(_treeView.rowAtIndex(index))
    //         }
    //     }
    // }

    // // Walks the model, as the view's row count lags behind a reset until its next layout.
    // function _collapsedIndices() {
    //     const view = _libraryModel.view
    //     const pending = []
    //     for (let row = view.rowCount() - 1; row >= 0; --row) {
    //         pending.push(view.index(row, 0))
    //     }
    //     const collapsed = []
    //     while (pending.length > 0) {
    //         const index = pending.pop()
    //         if (_libraryModel.isCollapsed(index)) {
    //             collapsed.push(index)
    //         }
    //         for (let row = view.rowCount(index) - 1; row >= 0; --row) {
    //             pending.push(view.index(row, 0, index))
    //         }
    //     }
    //     return collapsed
    // }

    // Connections {
    //     target: _root._libraryModel.view

    //     function onModelReset() {
    //         // The TreeView has to process the reset first.
    //         Qt.callLater(_root._syncExpansion)
    //     }

    //     // The TreeView adds rows that reappear after a filter change collapsed.
    //     function onRowsInserted() {
    //         Qt.callLater(_root._syncExpansion)
    //     }
    // }

    Connections {
        target: _root._libraryModel.filteredLibraryView

        function onModelReset() {
            // The TreeView has to process the reset first.
            Qt.callLater(_treeView.expandRecursively)
        }

        // Rows a filter change brings back arrive collapsed.
        function onRowsInserted() {
            Qt.callLater(_treeView.expandRecursively)
        }

        function onLayoutChanged() {
            Qt.callLater(_treeView.expandRecursively)
        }
    }

    // Filters once typing pauses instead of on every keystroke.
    Timer {
        id: _filterDelay

        interval: 150

        onTriggered: () => { _root._libraryModel.filterText = _filterField.text }
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.bgAlt
    }

    Rectangle {
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        width: Metrics.hairline
        color: Theme.line
    }

    // Keeps mouse events from reaching the action sequences below the panel.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        hoverEnabled: true

        onWheel: (wheel) => { wheel.accepted = true }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Metrics.gapM
        spacing: Metrics.gapS

        RowLayout {
            Layout.fillWidth: true

            Label {
                text: "Library"
                font.weight: FontType.semiBold
            }

            Spacer {}

            ToolButton {
                objectName: "libraryCloseButton"

                icon.name: "close"
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: qsTr("Close library")

                onClicked: () => { _root.closeRequested() }
            }
        }

        // Label {
        //     Layout.fillWidth: true

        //     text: "Valid for " + _root._libraryModel.inputLabel
        //     color: Theme.fgMuted
        //     font.pixelSize: Metrics.textDetail
        //     elide: Text.ElideRight
        // }

        // ComboBox {
        //     objectName: "librarySourceCombo"

        //     Layout.fillWidth: true

        //     model: _root._libraryModel.sources
        //     currentIndex: _root._libraryModel.sourceIndex

        //     onActivated: (index) => { _root._libraryModel.sourceIndex = index }
        // }

        // TextField {
        //     objectName: "libraryFilterField"

        //     Layout.fillWidth: true

        //     placeholderText: "Filter"

        //     onTextChanged: () => {
        //         _root._libraryModel.filterText = text
        //         Qt.callLater(_root._syncExpansion)
        //     }
        // }

        TextField {
            id: _filterField
            objectName: "libraryFilterField"

            Layout.fillWidth: true

            leftPadding: Metrics.gapS + Metrics.icon + Metrics.gapS
            rightPadding: _clearFilterButton.visible
                ? _clearFilterButton.width + 2 * Metrics.gapS : Metrics.gapM
            placeholderText: "Filter by name, type or description"

            onTextChanged: () => { _filterDelay.restart() }
            Keys.onEscapePressed: (event) => { _root._clearFilter() }

            AppIcon {
                anchors.left: parent.left
                anchors.leftMargin: Metrics.gapS
                anchors.verticalCenter: parent.verticalCenter

                name: "search"
                role: "fgMuted"
            }

            ToolButton {
                id: _clearFilterButton
                objectName: "libraryClearFilterButton"

                anchors.right: parent.right
                anchors.rightMargin: Metrics.gapS
                anchors.verticalCenter: parent.verticalCenter

                visible: _filterField.text !== ""
                controlSize: _filterField.height - 2 * Metrics.gapS
                icon.name: "clear"
                iconRole: "fgMuted"
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: qsTr("Clear filter")

                onClicked: () => { _root._clearFilter() }
            }
        }

        CheckBox {
            objectName: "libraryHideIncompatibleCheckBox"

            text: "Hide incompatible"
            checked: _root._libraryModel.hideIncompatible

            onToggled: () => { _root._libraryModel.hideIncompatible = checked }
        }

        // Displays the actual library with the nested action sub-trees.
        TreeView {
            id: _treeView
            objectName: "libraryTree"

            Layout.fillWidth: true
            Layout.fillHeight: true

            clip: true
            // The delegate binds its roles as required properties.
            reuseItems: false
            model: _root._libraryModel.filteredLibraryView
            columnWidthProvider: () => _treeView.width - _scrollBar.width

            onWidthChanged: () => { forceLayout() }
            Component.onCompleted: () => { expandRecursively() }

            ScrollBar.vertical: ScrollBar {
                id: _scrollBar
                policy: ScrollBar.AlwaysOn
            }
            // Disable mobile device scrolling behaviors.
            flickableDirection: Flickable.VerticalFlick
            boundsBehavior: Flickable.StopAtBounds

            // Pixel-based wheel scrolling, as in ScrollList.
            WheelHandler {
                onWheel: (event) => {
                    const delta = -(event.angleDelta.y / 120) * _root._wheelStep
                    _treeView.contentY = Math.max(
                        0,
                        Math.min(
                            _treeView.contentY + delta,
                            Math.max(0, _treeView.contentHeight - _treeView.height)
                        )
                    )
                    event.accepted = true
                }
            }

            // delegate: TreeViewDelegate {
            //     contentItem: Text {
            //         text: "Some stupid test"
            //     }
            // }

            delegate: Item {
                id: _row
                objectName: "libraryRow"

                required property TreeView treeView
                required property int row
                required property int depth
                required property bool hasChildren
                required property bool expanded

            //     // required property string entryType
                required property string label
                required property bool isContainer
                required property string iconPath
                required property bool typeMatchesCurrentInput
                required property string inputPath

                // Undescribed sequences already show the input path as their label.
                readonly property bool _showsInputPath: inputPath !== "" && inputPath !== label
                // Numeric selectors (Chain) are zero-based indices.
                readonly property string _displayLabel: !isContainer
                    ? label
                    : /^\d+$/.test(label)
                        ? "#" + (Number(label) + 1)
                        : label.charAt(0).toUpperCase() + label.slice(1)
            //     // required property string entryPathDescriptor
            //     // required property int actionDepth
            //     // required property string actionId
            //     // required property string slotPrefix
            //     // required property int descendantCount
            //     // required property int parentCount
            //     // required property bool isValid
            //     // required property string invalidReason
            //     // required property bool collapsed
            //     // required property bool canDelete

            //     // readonly property bool _isSequence: entryType === "sequence"
            //     // readonly property bool _isAction: entryType === "action"
            //     // readonly property bool _isNotAssigned: entryType === "notAssigned"
            //     // readonly property bool _hasPathDescriptor: entryPathDescriptor !== ""
            //     // readonly property int _indentDepth:
            //     //     Math.min(actionDepth, _root._maxIndentDepth)
            //     // readonly property color _actionColor: isValid ? Theme.fg : Theme.fgDisabled

                implicitHeight: Metrics.rowAction

                TapHandler {
                    enabled: _row.hasChildren

                    onTapped: () => { _row.treeView.toggleExpanded(_row.row) }
                }

            //     HoverHandler {
            //         id: _hover
            //     }

            //     Rectangle {
            //         anchors.fill: parent
            //         radius: Metrics.radius
            //         color: _hover.hovered ? Theme.bgHover : "transparent"
            //         border.width: Metrics.hairline
            //         border.color: _hover.hovered ? Theme.line : "transparent"
            //     }

            //     // Rule above the Not Assigned row, unless it is the only row.
            //     Rectangle {
            //         anchors.top: parent.top
            //         anchors.left: parent.left
            //         anchors.right: parent.right
            //         height: Metrics.hairline
            //         visible: _row._isNotAssigned && _row.row > 0
            //         color: Theme.line
            //     }

            //     // Indent guides, aligned with the icons of the row's ancestors.
            //     Repeater {
            //         model: _row._indentDepth

            //         delegate: Rectangle {
            //             required property int index

            //             x: Metrics.gapS + index * Metrics.indent + Metrics.icon / 2
            //             width: Metrics.hairline
            //             height: _row.height
            //             color: Theme.line
            //         }
            //     }

            //     MouseArea {
            //         anchors.fill: parent

            //         onClicked: () => {
            //             if (_row.hasChildren && _root._libraryModel.filterText === "") {
            //                 _root._libraryModel.toggleCollapsed(
            //                     _row.treeView.index(_row.row, 0)
            //                 )
            //                 _row.treeView.toggleExpanded(_row.row)
            //             }
            //         }
            //     }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Metrics.gapS + _row.depth * Metrics.gapL
                    // anchors.rightMargin: Metrics.gapS
                    spacing: Metrics.gapS

            //         Label {
            //             visible: _row._isAction && _row.slotPrefix !== ""
            //             text: _row.slotPrefix + " ›"
            //             color: Theme.fgMuted
            //             font.pixelSize: Metrics.textDetail
            //         }

                    // Blank on leaves, so labels line up with their siblings.
                    Label {
                        text: _row.hasChildren ? (_row.expanded ? "▾" : "▸") : " "
                        color: Theme.fgMuted
                    }

                    ActionIcon {
                        path: _row.iconPath
                        color: _row.typeMatchesCurrentInput ? Theme.fg : Theme.fgDisabled
                    }

                    Label {
                        // The input path elides first, keeping the description readable.
                        Layout.fillWidth: !_row._showsInputPath
                        Layout.minimumWidth: _row._showsInputPath
                            ? Math.min(implicitWidth, _row.width / 2) : 0

                        text: _row._displayLabel
                        elide: Text.ElideRight
                        color: !_row.typeMatchesCurrentInput ? Theme.fgDisabled
                            : _row.isContainer ? Theme.fgMuted
                            : Theme.fg
                        font.pixelSize: Metrics.textBody
                        // color: _row._isNotAssigned ? Theme.fg : _row._actionColor
                        // font.pixelSize: _row._isNotAssigned
                        //     ? Metrics.textDetail : Metrics.textBody
                        // font.weight: _row._isNotAssigned
                        //     ? FontType.semiBold : FontType.regular
                        // font.capitalization: _row._isNotAssigned
                        //     ? Font.AllUppercase : Font.MixedCase
                    }

                    Label {
                        Layout.fillWidth: true

                        visible: _row._showsInputPath
                        text: _row.inputPath
                        elide: Text.ElideRight
                        color: Theme.fgMuted
                        font.pixelSize: Metrics.textDetail
                    }

            //         // Depth of rows deeper than the indentation shows.
            //         Label {
            //             visible: _row.actionDepth > _root._maxIndentDepth
            //             text: _row.actionDepth
            //             color: Theme.fgMuted
            //             font.family: FontType.mono
            //             font.pixelSize: Metrics.textDetail
            //         }

            //         Label {
            //             visible: _row.collapsed
            //             text: "+" + _row.descendantCount
            //             color: Theme.fgMuted
            //             font.pixelSize: Metrics.textDetail
            //         }

            //         Label {
            //             visible: _row._isAction && _row.parentCount > 1
            //             text: "shared · " + _row.parentCount
            //             color: Theme.fgMuted
            //             font.pixelSize: Metrics.textDetail
            //         }

            //         Label {
            //             visible: !_row._isNotAssigned && !_row.isValid
            //                 && _row.invalidReason !== ""
            //             text: _row.invalidReason
            //             color: Theme.fgDisabled
            //             font.pixelSize: Metrics.textDetail
            //         }

            //         // Always present on deletable rows, so hovering never moves the layout.
            //         Item {
            //             Layout.preferredWidth: Metrics.controlHeight
            //             Layout.preferredHeight: Metrics.controlHeight

            //             visible: _row.canDelete

            //             ToolButton {
            //                 objectName: "libraryDeleteButton"

            //                 anchors.fill: parent
            //                 visible: _hover.hovered
            //                 icon.name: "delete"

            //                 onClicked: () => {
            //                     _root._libraryModel.deleteAction(
            //                         _row.treeView.index(_row.row, 0)
            //                     )
            //                 }
            //             }
            //         }
                }
            }
        }
    }
}
