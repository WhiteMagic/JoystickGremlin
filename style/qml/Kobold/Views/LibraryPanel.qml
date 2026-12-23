// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Gremlin.Profile
import Gremlin.UI
import Kobold.Composites
import Kobold.Controls
import Kobold.Foundation

// Lists the profile's sequences with their action trees.
Item {
    id: _root
    objectName: "libraryPanel"

    property InputItemModel inputItemModel

    readonly property int _panelWidth: Metrics.dp(400)
    // Height of rows showing the input path below the label.
    readonly property int _twoLineRowHeight: Metrics.dp(40)
    // // Deeper rows keep this indent and show their depth instead.
    // readonly property int _maxIndentDepth: 4
    readonly property real _wheelStep: Metrics.inputRowPitch * 3
    readonly property LibraryModel _libraryModel: ModelFactory.libraryModel(_root)
    // Rows the user expanded, applied by each row's _restoreExpansion().
    property var _expandedPathDescriptors: new Set()

    signal closeRequested()
    signal _restoreExpansionRequested()

    implicitWidth: _panelWidth

    // The panel takes focus when a drag starts.
    Keys.onEscapePressed: (event) => { _dragProxy.cancelled = true }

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

    Connections {
        target: _root._libraryModel.filteredLibraryView

        // Only a profile change resets the model, collapsing every row.
        function onModelReset() {
            _root._expandedPathDescriptors.clear()
        }
    }

    Connections {
        target: _root._libraryModel

        function onFilterTextChanged() {
            if (_root._libraryModel.filterText === "") {
                _treeView.collapseRecursively()
            }
            // Filter model is updated after this signal.
            Qt.callLater(() => { _root._restoreExpansionRequested() })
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

            // Compute the correct content height taking into account the number of
            // rows each entry takes.
            function _updateContentHeight() {
                contentHeight = rows * Metrics.rowAction
                    + _root._libraryModel.filteredLibraryView.sequencesWithDescriptionCount
                        * (_root._twoLineRowHeight - Metrics.rowAction)
                forceLayout()
            }

            onWidthChanged: () => { forceLayout() }
            // Changing the content height while the view lays out rows duplicates them.
            onRowsChanged: () => { Qt.callLater(_updateContentHeight) }

            Connections {
                target: _root._libraryModel.filteredLibraryView

                function onSequencesWithDescriptionCountChanged() {
                    Qt.callLater(_treeView._updateContentHeight)
                }
            }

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
                    // The view estimates the height of unloaded rows, which moves the
                    // origin as rows differ in height.
                    const top = _treeView.originY
                    _treeView.contentY = Math.max(
                        top,
                        Math.min(
                            _treeView.contentY + delta,
                            top + _treeView.contentHeight - _treeView.height
                        )
                    )
                    event.accepted = true
                }
            }

            delegate: Item {
                id: _row
                objectName: "libraryRow"

                required property TreeView treeView
                required property int row
                required property int depth
                required property bool hasChildren
                required property bool expanded

                required property string label
                required property bool isContainer
                required property string iconPath
                required property bool typeMatchesCurrentInput
                required property string inputPath
                required property bool isHeader
                required property bool canRemoveAction
                required property bool canDeleteAction
                required property int descendantCount
                required property int occurrenceCount
                required property string pathDescriptor
                required property string actionId
                required property bool isLabelPlaceholder

                // Undescribed sequences already show the input path as their label.
                readonly property bool _showsInputPath: inputPath !== "" && inputPath !== label
                // Numeric selectors (Chain) are zero-based indices.
                readonly property string _displayLabel: !isContainer
                    ? label
                    : /^\d+$/.test(label)
                        ? "#" + (Number(label) + 1)
                        : label.charAt(0).toUpperCase() + label.slice(1)

                // Container and header rows hold no action.
                readonly property bool _canDrag: actionId !== "" && typeMatchesCurrentInput

                implicitHeight: _showsInputPath
                    ? _root._twoLineRowHeight : Metrics.rowAction

                // The view doesn't resize loaded rows by itself.
                onImplicitHeightChanged: () => {
                    Qt.callLater(() => {
                        if (_row && _row.height !== _row.implicitHeight) {
                            _row.treeView.forceLayout()
                        }
                    })
                }

                // The view stores the expansion state of each row based on the path
                // descriptor.
                // TODO: There is a slight visual quirk when scrolling as only visible
                // rows exist and are expanded, thus entries may visually jump slightly.
                function _restoreExpansion() {
                    const shouldExpand = _root._libraryModel.filterText !== ""
                        ? _row.hasChildren
                        : _root._expandedPathDescriptors.has(_row.pathDescriptor)
                    if (shouldExpand && !_row.expanded) {
                        _row.treeView.expand(_row.row)
                    }
                }

                // Expanding while the view lays out its rows is not allowed.
                Component.onCompleted: () => {
                    Qt.callLater(() => { if (_row) { _row._restoreExpansion() } })
                }

                Connections {
                    target: _root

                    function on_RestoreExpansionRequested() {
                        _row._restoreExpansion()
                    }
                }

                // Drags the row's action onto the action sequences, a click expands or
                // collapses the row.
                MouseArea {
                    id: _dragArea
                    objectName: "libraryRowDragArea"

                    readonly property bool dragActive: drag.active

                    anchors.fill: parent
                    drag.target: _row._canDrag ? _dragProxy : null
                    cursorShape: !_row.typeMatchesCurrentInput ? Qt.ForbiddenCursor
                        : !_row._canDrag ? Qt.ArrowCursor
                        : !dragActive ? Qt.OpenHandCursor
                        : DragSession.isInsertionModeAccepted ? Qt.ClosedHandCursor
                        : Qt.ForbiddenCursor

                    onPressed: (mouse) => {
                        _dragProxy.actionId = _row.actionId
                        _dragProxy.iconPath = _row.iconPath
                        _dragProxy.label = _row._displayLabel
                        _dragProxy.cancelled = false
                        const position = mapToItem(_dragProxy.parent, mouse.x, mouse.y)
                        _dragProxy.x = position.x - _dragProxy.width / 2
                        _dragProxy.y = position.y - _dragProxy.height / 2
                    }
                    // Runs while drag.active still holds, before the drag ends.
                    onReleased: () => {
                        if (dragActive && !_dragProxy.cancelled) {
                            DragSession.drop()
                        }
                    }
                    onDragActiveChanged: () => {
                        _dragProxy.dragging = dragActive
                        if (dragActive) {
                            _root.forceActiveFocus()
                        }
                    }
                    // Not emitted after a drag.
                    onClicked: () => {
                        if (!_row.hasChildren) {
                            return
                        }
                        // Expanding or collapsing rows while filtering entries are not persisted.
                        if (_root._libraryModel.filterText === "") {
                            if (_row.expanded) {
                                _root._expandedPathDescriptors.delete(_row.pathDescriptor)
                            } else {
                                _root._expandedPathDescriptors.add(_row.pathDescriptor)
                            }
                        }
                        _row.treeView.toggleExpanded(_row.row)
                    }
                }

                HoverHandler {
                    id: _hover
                }

                // Highlight row being hovered over.
                Rectangle {
                    anchors.fill: parent
                    radius: Metrics.radius
                    color: _hover.hovered ? Theme.bgHover : "transparent"
                    border.width: Metrics.hairline
                    border.color: _hover.hovered ? Theme.line : "transparent"
                }

                // Rule above header rows to set them apart.
                Rectangle {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: Metrics.hairline
                    visible: _row.isHeader && _row.row > 0
                    color: Theme.line
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Metrics.gapS + _row.depth * Metrics.gapL
                    anchors.rightMargin: Metrics.gapS
                    spacing: Metrics.gapS

                    // Transparent on leaves, so labels line up with their siblings.
                    AppIcon {
                        // Center the icon on the top row.
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: Math.round(
                            _text.y + (_label.height - height) / 2
                        )

                        name: "chevron-down"
                        role: "fgMuted"
                        rotation: _row.expanded ? 0 : -90
                        opacity: _row.hasChildren ? 1 : 0
                    }

                    ActionIcon {
                        path: _row.iconPath
                        color: _row.typeMatchesCurrentInput ? Theme.fg : Theme.fgDisabled
                    }

                    ColumnLayout {
                        id: _text

                        Layout.fillWidth: true
                        Layout.fillHeight: false
                        spacing: 0

                        Label {
                            id: _label

                            Layout.fillWidth: true

                            text: _row._displayLabel
                            elide: Text.ElideRight
                            color: !_row.typeMatchesCurrentInput ? Theme.fgDisabled
                                : _row.isContainer || _row.isLabelPlaceholder ? Theme.fgMuted
                                : Theme.fg
                            font.pixelSize: _row.isHeader
                                ? Metrics.textDetail : Metrics.textBody
                            font.weight: _row.isHeader ? FontType.semiBold : FontType.regular
                            font.capitalization: _row.isHeader
                                ? Font.AllUppercase : Font.MixedCase
                        }

                        Label {
                            Layout.fillWidth: true

                            visible: _row._showsInputPath
                            text: _row.inputPath
                            elide: Text.ElideRight
                            color: _row.typeMatchesCurrentInput
                                ? Theme.fgMuted : Theme.fgDisabled
                            font.pixelSize: Metrics.textDetail
                        }
                    }

            //         // Depth of rows deeper than the indentation shows.
            //         Label {
            //             visible: _row.actionDepth > _root._maxIndentDepth
            //             text: _row.actionDepth
            //             color: Theme.fgMuted
            //             font.family: FontType.mono
            //             font.pixelSize: Metrics.textDetail
            //         }

                    // Number of actions hidden by collapsing the row.
                    Label {
                        visible: _row.hasChildren && !_row.expanded
                        text: "+" + _row.descendantCount
                        color: Theme.fgMuted
                        font.pixelSize: Metrics.textDetail
                    }

                    // Number of actions that reference this action.
                    Label {
                        visible: _row.occurrenceCount > 1
                        text: "shared · " + _row.occurrenceCount
                        color: Theme.fgMuted
                        font.pixelSize: Metrics.textDetail
                    }

                    // Button to remove an action.
                    Item {
                        Layout.preferredWidth: Metrics.controlHeight
                        Layout.preferredHeight: Metrics.controlHeight

                        visible: _row.canRemoveAction

                        ToolButton {
                            objectName: "libraryRemoveButton"

                            anchors.fill: parent
                            visible: _hover.hovered
                            icon.name: "minus"
                            ToolTip.visible: hovered
                            ToolTip.delay: 500
                            ToolTip.text: qsTr("Remove from its parent, keeping it in the library")

                            onClicked: () => {
                                _root._libraryModel.removeAction(
                                    _row.treeView.index(_row.row, 0)
                                )
                            }
                        }
                    }

                    // Button to delete an action.
                    Item {
                        Layout.preferredWidth: Metrics.controlHeight
                        Layout.preferredHeight: Metrics.controlHeight

                        visible: _row.canDeleteAction

                        ToolButton {
                            objectName: "libraryDeleteButton"

                            anchors.fill: parent
                            visible: _hover.hovered
                            icon.name: "delete"
                            ToolTip.visible: hovered
                            ToolTip.delay: 500
                            ToolTip.text: qsTr("Delete everywhere it is used")

                            onClicked: () => {
                                _root._libraryModel.deleteAction(
                                    _row.treeView.index(_row.row, 0)
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    // Visual representation of the dragged entry. Rendered above the underlying panels.
    Item {
        id: _dragProxy
        objectName: "libraryDragProxy"

        property string actionId: ""
        property string iconPath: ""
        property string label: ""
        property bool dragging: false
        property bool cancelled: false

        parent: Overlay.overlay
        visible: Drag.active
        width: Math.min(_proxyContent.implicitWidth + 2 * Metrics.gapS, _root._panelWidth)
        height: Metrics.rowAction

        Drag.active: dragging && !cancelled
        Drag.dragType: Drag.Internal
        Drag.keys: ["action"]
        Drag.hotSpot.x: width / 2
        Drag.hotSpot.y: height / 2

        // Drag.Internal has no automatic begin and end of the drag.
        Drag.onActiveChanged: () => {
            if (Drag.active) {
                DragSession.begin(_dragProxy, "library", actionId)
            } else {
                DragSession.end()
            }
        }

        Rectangle {
            anchors.fill: parent
            color: Theme.bg
            border.color: Theme.line
            border.width: Metrics.hairline
            radius: Metrics.radius
        }

        RowLayout {
            id: _proxyContent

            anchors.fill: parent
            anchors.leftMargin: Metrics.gapS
            anchors.rightMargin: Metrics.gapS
            spacing: Metrics.gapS

            ActionIcon {
                path: _dragProxy.iconPath
            }

            Label {
                Layout.fillWidth: true

                text: _dragProxy.label
                elide: Text.ElideRight
            }
        }
    }
}
