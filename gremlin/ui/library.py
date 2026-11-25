# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

from dataclasses import dataclass
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    cast,
)

from PySide6 import QtCore

import gremlin.shared_state
import gremlin.ui.type_aliases as ta
from action_plugins.root import RootData
from gremlin.base_classes import AbstractActionData
from gremlin.signal import signal
from gremlin.ui.device import device_and_input_names

if TYPE_CHECKING:
    import uuid

    from gremlin.profile import (
        InputItem,
        Profile,
    )
    from gremlin.types import (
        InputType,
        ScanCode,
    )

QML_IMPORT_NAME = "Gremlin.Profile"
QML_IMPORT_MAJOR_VERSION = 1


def _build_node_from_action(
    action: AbstractActionData,
    parent_node: LibraryNode | None,
    input_item: InputItem | None = None,
) -> LibraryNode:
    node = LibraryNode(action, parent_node, [], input_item)
    node.children = [
        _build_node_from_action(child, node) for child in action.get_actions()[0]
    ]
    return node


def _build_root_nodes(profile: Profile) -> list[LibraryNode]:
    return [
        _build_node_from_action(root_action, None, input_item)
        for input_items in profile.inputs.values()
        for input_item in input_items
        for root_action in input_item.action_sequences
    ]


def _input_item_label(input_item: InputItem) -> str:
    device_name, input_name = device_and_input_names(
        cast("uuid.UUID", input_item.device_id),
        cast("InputType", input_item.input_type),
        cast("int | ScanCode", input_item.input_id),
    )
    return f"{device_name} - {input_name} - {input_item.mode}"


@dataclass(eq=False)
class LibraryNode:
    action: AbstractActionData
    parent_node: LibraryNode | None
    children: list[LibraryNode]
    # Input the sequence is bound to, only set on Root nodes.
    input_item: InputItem | None = None

    @property
    def label(self) -> str:
        if isinstance(self.action, RootData) and not self.action.description:
            return _input_item_label(cast("InputItem", self.input_item))
        return self.action.action_label


@ta.QmlElement
class LibraryModel(QtCore.QAbstractItemModel):
    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label")
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        assert gremlin.shared_state.current_profile
        self._root_nodes = _build_root_nodes(gremlin.shared_state.current_profile)
        signal.profileChanged.connect(self._update_nodes)

    @QtCore.Slot()
    def _update_nodes(self) -> None:
        self.beginResetModel()
        self._root_nodes = _build_root_nodes(
            cast("Profile", gremlin.shared_state.current_profile)
        )
        self.endResetModel()

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid():
            return ""

        match cast(str, self.roles.get(role, "")):
            case "label":
                return index.internalPointer().label
            case _:
                return ""

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        if parent.column() > 0:
            return 0
        if not parent.isValid():
            return len(self._root_nodes)
        else:
            return len(parent.internalPointer().children)

    def columnCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return 1

    def index(
        self, row: int, column: int, parent: ta.ModelIndex = QtCore.QModelIndex()
    ) -> ta.MI:
        if not self.hasIndex(row, column, parent):
            return QtCore.QModelIndex()
        if parent.isValid():
            return self.createIndex(row, column, parent.internalPointer().children[row])
        else:
            return self.createIndex(row, column, self._root_nodes[row])

    def parent(self, index: ta.MI) -> ta.MI:
        if not index.isValid():
            return QtCore.QModelIndex()

        parent_ = index.internalPointer().parent_node
        grand_parent_ = parent_.parent_node if parent_ else None
        if grand_parent_:
            return self.createIndex(grand_parent_.children.index(parent_), 0, parent_)
        elif parent_:
            return self.createIndex(self._root_nodes.index(parent_), 0, parent_)
        else:
            return QtCore.QModelIndex()

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles
