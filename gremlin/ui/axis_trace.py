# SPDX-License-Identifier: GPL-3.0-only

import ctypes
from typing import (
    cast,
    override,
)

from PySide6 import (
    QtCore,
    QtGui,
    QtQuick,
)

import gremlin.ui.type_aliases as ta
from gremlin.ui.device import (
    AxisHistory,
    DeviceAxisSeries,
)

QML_IMPORT_NAME = "Gremlin.Device"
QML_IMPORT_MAJOR_VERSION = 1

# QSGGeometry only references its attributes, they have to outlive every geometry.
_POINT_ATTRIBUTES = QtQuick.QSGGeometry.defaultAttributes_Point2D()


@ta.QmlElement
class AxisTrace(QtQuick.QQuickItem):
    """Draws the history of a single axis as a line.

    The X-axis represents seconds while the Y-axis represents axis values. The
    placement is achieved through parent item transform. The line is drawn as a triangle
    strip.
    """

    def __init__(
        self,
        series: DeviceAxisSeries,
        index: int,
        color: QtGui.QColor,
        parent: QtQuick.QQuickItem,
    ) -> None:
        """Creates a new instance.

        Args:
            series: axis data of the device the axis belongs to
            index: index of the axis within the series
            color: color to draw the line with
            parent: item owning the trace
        """
        super().__init__(parent)

        self.setFlag(QtQuick.QQuickItem.Flag.ItemHasContents, True)
        self._history: AxisHistory = series.history(index)
        self._identifier = series.identifier(index)
        self._color = color

        series.axisUpdated.connect(self._axis_updated_cb)
        series.lineSizeChanged.connect(self._line_size_changed_cb)

    @QtCore.Slot(int)
    def _axis_updated_cb(self, identifier: int) -> None:
        if identifier == self._identifier:
            self.update()

    @QtCore.Slot()
    def _line_size_changed_cb(self) -> None:
        self.update()

    @override
    def updatePaintNode(
        self,
        node: QtQuick.QSGNode | None,
        data: QtQuick.QQuickItem.UpdatePaintNodeData,
    ) -> QtQuick.QSGNode:
        outline = self._history.outline()
        point_count = len(outline) // 2

        if node is None:
            node = self._create_node(point_count)

        # Extract and update geometry.
        geometry = cast(QtQuick.QSGGeometryNode, node).geometry()
        if geometry.vertexCount() != point_count:
            geometry.allocate(point_count)

        # Copy outline strip data into the rendering vertex buffer.
        address, _ = outline.buffer_info()
        ctypes.memmove(
            int(geometry.vertexData()), address, len(outline) * outline.itemsize
        )
        node.markDirty(QtQuick.QSGNode.DirtyStateBit.DirtyGeometry)
        return node

    def _create_node(self, point_count: int) -> QtQuick.QSGGeometryNode:
        """Creates the node drawing the line.

        Args:
            point_count: number of points to reserve space for

        Returns:
            Node to hand over to Qt
        """
        # Setup geometry and meterial to render the line as a triangle strip.
        geometry = QtQuick.QSGGeometry(_POINT_ATTRIBUTES, point_count)
        geometry.setDrawingMode(QtQuick.QSGGeometry.DrawingMode.DrawTriangleStrip)
        geometry.setVertexDataPattern(QtQuick.QSGGeometry.DataPattern.StreamPattern)
        material = QtQuick.QSGFlatColorMaterial()
        material.setColor(self._color)

        # Qt has to own everything and the node must not have children, as Python would
        # otherwise free objects the render thread still draws.
        node = QtQuick.QSGGeometryNode()
        node.setGeometry(geometry)
        node.setMaterial(material)
        node.setFlag(QtQuick.QSGNode.Flag.OwnsGeometry)
        node.setFlag(QtQuick.QSGNode.Flag.OwnsMaterial)
        return node
