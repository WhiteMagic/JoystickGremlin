# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

from abc import (
    ABC,
    abstractmethod,
)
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
from action_plugins.description import DescriptionData
from action_plugins.root import RootData
from gremlin.base_classes import AbstractActionData
from gremlin.signal import signal
from gremlin.ui.action_model import action_icon_uri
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
) -> ActionNode:
    node = ActionNode(parent_node, [], action, input_item)
    node.children = _child_nodes(node)
    return node


def _child_nodes(node: ActionNode) -> list[LibraryNode]:
    selectors = node.action._valid_selectors()
    if len(selectors) > 1:
        return [_build_container_node(selector, node) for selector in selectors]
    return [
        _build_node_from_action(child, node) for child in node.action.get_actions()[0]
    ]


def _build_container_node(selector: str, parent_node: ActionNode) -> ContainerNode:
    node = ContainerNode(parent_node, [], selector)
    node.children = [
        _build_node_from_action(child, node)
        for child in parent_node.action.get_actions(selector)[0]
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
class LibraryNode(ABC):
    parent_node: LibraryNode | None
    children: list[LibraryNode]

    @property
    @abstractmethod
    def label(self) -> str: ...

    def matches(self, text: str) -> bool:
        return False


@dataclass(eq=False)
class ActionNode(LibraryNode):
    action: AbstractActionData
    input_item: InputItem | None = None

    @property
    def label(self) -> str:
        if isinstance(self.action, RootData) and not self.action.description:
            return _input_item_label(cast("InputItem", self.input_item))
        return self.action.action_label

    def matches(self, text: str) -> bool:
        if isinstance(self.action, DescriptionData) and (
            text in self.action.description.casefold()
        ):
            return True
        return text in self.label.casefold() or text in self.action.name.casefold()


@dataclass(eq=False)
class ContainerNode(LibraryNode):
    selector: str

    @property
    def label(self) -> str:
        return self.selector


@ta.QmlElement
class LibraryFilterModel(QtCore.QSortFilterProxyModel):
    """Shows the rows matching the filter text, their ancestors and their subtrees."""

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._filter_text = ""
        self.setRecursiveFilteringEnabled(True)

    def set_filter_text(self, text: str) -> None:
        self.beginFilterChange()
        self._filter_text = text
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: ta.ModelIndex) -> bool:
        if self._filter_text == "":
            return True

        node: LibraryNode | None = (
            self.sourceModel().index(source_row, 0, source_parent).internalPointer()
        )
        while node is not None:
            if node.matches(self._filter_text):
                return True
            node = node.parent_node
        return False


@ta.QmlElement
class LibraryModel(QtCore.QAbstractItemModel):
    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"isContainer"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"iconPath"),
    }

    filterTextChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        assert gremlin.shared_state.current_profile
        self._root_nodes = _build_root_nodes(gremlin.shared_state.current_profile)
        signal.profileChanged.connect(self._update_nodes)

        self._filter_text = ""
        # Don't set a Qt parent to avoid a cycle that crashes during garbage colleciton.
        self._filtered_library_view = LibraryFilterModel()
        self._filtered_library_view.setSourceModel(self)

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

        node = index.internalPointer()
        match cast(str, self.roles.get(role, "")):
            case "label":
                return node.label
            case "isContainer":
                return isinstance(node, ContainerNode)
            case "iconPath":
                return (
                    action_icon_uri(type(node.action))
                    if isinstance(node, ActionNode)
                    and not isinstance(node.action, RootData)
                    else ""
                )
            case _:
                return None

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

    def _get_filtered_library_view(self) -> LibraryFilterModel:
        return self._filtered_library_view

    def _get_filter_text(self) -> str:
        return self._filter_text

    def _set_filter_text(self, text: str) -> None:
        normalized_text = text.strip().casefold()
        if normalized_text != self._filter_text:
            self._filter_text = normalized_text
            self.filterTextChanged.emit()
            self._filtered_library_view.set_filter_text(normalized_text)

    filteredLibraryView = QtCore.Property(
        LibraryFilterModel, fget=_get_filtered_library_view, constant=True
    )
    filterText = QtCore.Property(
        str, fget=_get_filter_text, fset=_set_filter_text, notify=filterTextChanged
    )
