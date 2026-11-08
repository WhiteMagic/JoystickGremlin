# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import collections
import dataclasses
import functools
import logging
import uuid
from typing import (
    TYPE_CHECKING,
    ClassVar,
    cast,
)

from PySide6 import QtCore

import gremlin.ui.type_aliases as ta
from gremlin import shared_state
from gremlin.base_classes import AbstractActionData
from gremlin.common import natural_key
from gremlin.signal import signal
from gremlin.types import (
    BUTTON_TYPES,
    InputType,
    are_types_compatible,
)
from gremlin.ui.action_model import action_icon_uri
from gremlin.ui.device import device_and_input_names
from gremlin.ui.profile import InputItemModel

if TYPE_CHECKING:
    from collections.abc import Callable

    from gremlin.profile import (
        InputItem,
        Profile,
    )


QML_IMPORT_NAME = "Gremlin.Profile"
QML_IMPORT_MAJOR_VERSION = 1

SOURCE_LABEL = "This profile"
NOT_ASSIGNED_LABEL = "Not Assigned"
NOT_ASSIGNED_KEY = "not_assigned"

_INVALID_REASONS = {
    InputType.JoystickAxis: "axis only",
    InputType.JoystickHat: "hat only",
    InputType.JoystickButton: "button only",
    InputType.Keyboard: "button only",
}


def _add_action_subtree(
    parent_node: LibraryNode,
    action: AbstractActionData,
    parent_action: AbstractActionData | None,
    selector: str,
) -> None:
    """Adds the nodes of the action and all its descendants below parent_node."""
    node = parent_node.add_child(
        LibraryNode(
            kind="action",
            label=action.action_label,
            path=(*parent_node.path, action.id),
            action=action,
            parent_action=parent_action,
            selector=selector,
        )
    )
    for child, child_selector in zip(*action.get_actions()):
        _add_action_subtree(node, child, action, child_selector)


def annotated_input_items_in_display_order(
    profile: Profile,
) -> list[AnnotatedInputItem]:
    """Returns input items with action sequences in mode, device and input order.

    Args:
        profile: the profile whose input items to list

    Returns:
        Input items with at least one action sequence in display order
    """
    entries = []
    for device_guid, input_items in profile.inputs.items():
        for input_item in input_items:
            if not input_item.action_sequences:
                continue
            device_name, input_name = device_and_input_names(
                device_guid, input_item.input_type, input_item.input_id
            )
            entries.append(
                (
                    device_guid,
                    AnnotatedInputItem(device_name, input_name, input_item),
                )
            )
    entries.sort(
        key=lambda entry: (
            natural_key(entry[1].mode),
            natural_key(entry[1].device_name),
            str(entry[0]),
            natural_key(entry[1].input_name),
        )
    )
    return [annotated_input_item for _, annotated_input_item in entries]


@dataclasses.dataclass(frozen=True)
class AnnotatedInputItem:
    """An input item together with its display names."""

    device_name: str
    input_name: str
    input_item: InputItem

    @property
    def mode(self) -> str:
        return self.input_item.mode


@dataclasses.dataclass(eq=False)
class LibraryNode:
    """The source, a header or an action row of the library panel."""

    kind: str
    label: str
    # Header key (sequence root id or NOT_ASSIGNED_KEY), then action ids down to here.
    path: tuple[uuid.UUID | str, ...] = ()
    mode: str = ""
    action: AbstractActionData | None = None
    # Container holding the action, None for top-level Not Assigned rows.
    parent_action: AbstractActionData | None = None
    selector: str = ""
    parent_node: LibraryNode | None = None
    row: int = 0
    children: list[LibraryNode] = dataclasses.field(default_factory=list)

    ROLE_GETTERS: ClassVar[dict[str, Callable[[LibraryNode], str | int | bool]]] = {
        "kind": lambda node: node.kind,
        "label": lambda node: node.label,
        "mode": lambda node: node.mode,
        "actionId": lambda node: node.action_id,
        "iconPath": lambda node: node.icon_path,
        "typeName": lambda node: node.type_name,
        "slotPrefix": lambda node: node.slot_prefix,
        "descendantCount": lambda node: node.descendant_count,
        "canDelete": lambda node: node.can_delete,
    }

    def add_child(self, node: LibraryNode) -> LibraryNode:
        node.parent_node = self
        node.row = len(self.children)
        self.children.append(node)
        return node

    @functools.cached_property
    def descendant_count(self) -> int:
        return sum(1 + child.descendant_count for child in self.children)

    @property
    def action_id(self) -> str:
        return "" if self.action is None else str(self.action.id)

    @property
    def icon_path(self) -> str:
        return "" if self.action is None else action_icon_uri(type(self.action))

    @property
    def type_name(self) -> str:
        return "" if self.action is None else self.action.name

    @property
    def slot_prefix(self) -> str:
        if self.parent_action is None or len(self.parent_action._valid_selectors()) < 2:
            return ""
        if self.selector.isdigit():
            return f"#{int(self.selector) + 1}"
        return self.selector[:1].upper() + self.selector[1:]

    @property
    def can_delete(self) -> bool:
        return self.action is not None and self.path[0] == NOT_ASSIGNED_KEY

    def matches(self, filter_text: str) -> bool:
        return self.action is not None and (
            filter_text in self.action.action_label.casefold()
            or filter_text in self.action.name.casefold()
        )


class LibraryFilterModel(QtCore.QSortFilterProxyModel):
    """Shows the library rows matching the filter text, with their ancestors."""

    def __init__(self, source: LibraryModel) -> None:
        # No Qt parent: with setSourceModel's reference, a parent link forms a cycle
        # whose garbage collection crashes.
        super().__init__()
        self._filter_text = ""
        self.setRecursiveFilteringEnabled(True)
        self.setSourceModel(source)

    def set_filter_text(self, text: str) -> None:
        self.beginFilterChange()
        self._filter_text = text
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: ta.ModelIndex) -> bool:
        # Headers never match, recursive filtering keeps them above accepted rows only.
        node = cast(
            "LibraryNode",
            self.sourceModel().index(source_row, 0, source_parent).internalPointer(),
        )
        return node.matches(self._filter_text)


@ta.QmlElement
class LibraryModel(QtCore.QAbstractItemModel):
    """Shows every action of the profile below the sequence holding it."""

    _MODEL_ROLE_GETTERS: ClassVar[
        dict[str, Callable[[LibraryModel, LibraryNode], str | int | bool]]
    ] = {
        "parentCount": lambda model, node: model._parent_count(node),
        "isValid": lambda model, node: model._is_valid(node),
        "invalidReason": lambda model, node: model._invalid_reason(node),
        "collapsed": lambda model, node: model._is_collapsed(node),
    }
    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + offset: QtCore.QByteArray(name.encode())
        for offset, name in enumerate(
            [*LibraryNode.ROLE_GETTERS, *_MODEL_ROLE_GETTERS], start=1
        )
    }

    inputItemChanged = QtCore.Signal()
    acceptedTypesChanged = QtCore.Signal()
    filterTextChanged = QtCore.Signal()
    activeChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._input_item: InputItem | None = None
        self._accepted_types: set[InputType] = set()
        self._filter_text = ""
        self._active = False

        # Holding the nodes at the top of action sequences allows accessing and storing
        # all nodes in the profile.
        self._top_level_nodes: list[LibraryNode] = []
        self._collapsed: set[tuple[uuid.UUID | str, ...]] = set()
        self._parent_counts: collections.Counter[uuid.UUID] = collections.Counter()
        self._filter_model = LibraryFilterModel(self)

        # Coalesces bursts of change signals, inputItemChanged fires per label edit.
        self._rebuild_timer = QtCore.QTimer(self)
        self._rebuild_timer.setSingleShot(True)
        self._rebuild_timer.setInterval(0)
        self._rebuild_timer.timeout.connect(self._refresh_if_active)

        signal.profileChanged.connect(self._profile_changed)
        signal.reloadUi.connect(self._schedule_rebuild)
        signal.inputItemChanged.connect(self._schedule_rebuild)
        # Only signal emitted when a sequence behavior switch wipes its actions.
        signal.reloadCurrentInputItem.connect(self._schedule_rebuild)

    def index(
        self, row: int, column: int, parent: ta.ModelIndex = QtCore.QModelIndex()
    ) -> QtCore.QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QtCore.QModelIndex()
        return self.createIndex(row, column, self._children_of(parent)[row])

    def parent(self, index: ta.ModelIndex = QtCore.QModelIndex()) -> QtCore.QModelIndex:
        if not index.isValid():
            return QtCore.QModelIndex()
        parent_node = self._node(index).parent_node
        if parent_node is None:
            return QtCore.QModelIndex()
        return self._node_index(parent_node)

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        if parent.column() > 0:
            return 0
        return len(self._children_of(parent))

    def columnCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return 1

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | bool | None:
        if not index.isValid():
            return None
        node = self._node(index)
        name = self.roles.get(role, QtCore.QByteArray()).data().decode()
        if name in LibraryNode.ROLE_GETTERS:
            return LibraryNode.ROLE_GETTERS[name](node)
        if name in self._MODEL_ROLE_GETTERS:
            return self._MODEL_ROLE_GETTERS[name](self, node)
        return None

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    @QtCore.Slot()
    def refresh(self) -> None:
        self._update_accepted_input_types()
        self.beginResetModel()
        self._rebuild_tree()
        self.endResetModel()

    @QtCore.Slot(QtCore.QModelIndex)
    def toggleCollapsed(self, index: ta.ModelIndex) -> None:
        source_index = self._filter_model.mapToSource(index)
        if source_index.isValid() and self._can_collapse(self._node(source_index)):
            self._collapsed ^= {self._node(source_index).path}
            self.dataChanged.emit(
                source_index, source_index, self._role_ids(["collapsed"])
            )

    @QtCore.Slot(QtCore.QModelIndex)
    def deleteAction(self, index: ta.ModelIndex) -> None:
        source_index = self._filter_model.mapToSource(index)
        if source_index.isValid() and self._node(source_index).can_delete:
            self._delete_not_assigned_action(self._node(source_index))
            self.refresh()
        else:
            logging.getLogger("system").warning(
                f"Library: row {index.row()} does not hold a deletable action"
            )

    @QtCore.Slot()
    def _schedule_rebuild(self) -> None:
        self._rebuild_timer.start()

    @QtCore.Slot()
    def _profile_changed(self) -> None:
        self._collapsed.clear()
        self._schedule_rebuild()

    @QtCore.Slot()
    def _refresh_if_active(self) -> None:
        if self._active:
            self.refresh()

    def _rebuild_tree(self) -> None:
        """Regenerates the nodes shown in the library panel.

        Each action sequence gets a header holding its actions. Actions not assigned to
        any input are held by a final header.
        """
        profile = cast("Profile", shared_state.current_profile)
        source = LibraryNode("source", SOURCE_LABEL)

        for entry in annotated_input_items_in_display_order(profile):
            for root in entry.input_item.action_sequences:
                header = source.add_child(
                    LibraryNode(
                        kind="header",
                        label=f"{entry.device_name} · {entry.input_name}",
                        path=(root.id,),
                        mode=entry.mode,
                    )
                )
                for child, selector in zip(*root.get_actions()):
                    _add_action_subtree(header, child, root, selector)

        assigned_actions = profile.assigned_actions_by_type(AbstractActionData)
        assigned_ids = {action.id for action in assigned_actions}
        not_assigned_actions = profile.library.actions_by_predicate(
            lambda action: action.id not in assigned_ids
        )
        # Top-level unless another not-assigned action holds it.
        nested_ids = {
            child.id
            for action in not_assigned_actions
            for child in action.get_actions()[0]
        }
        not_assigned = source.add_child(
            LibraryNode(
                kind="header", label=NOT_ASSIGNED_LABEL, path=(NOT_ASSIGNED_KEY,)
            )
        )
        for action in sorted(
            (action for action in not_assigned_actions if action.id not in nested_ids),
            key=lambda action: natural_key(action.action_label),
        ):
            _add_action_subtree(not_assigned, action, None, "")

        self._top_level_nodes = [source]
        self._parent_counts = collections.Counter(
            child.id
            for action in profile.library.actions_by_predicate(lambda _: True)
            for child in action.get_actions()[0]
        )

    def _update_accepted_input_types(self) -> None:
        """Update the set of InputType's shown."""
        accepted_types: set[InputType] = set()
        if self._input_item is not None:
            accepted_types = cast(
                "set[InputType]",
                {self._input_item.input_type}
                | {root.input_type for root in self._input_item.action_sequences},
            )
            accepted_types |= {
                action.child_behavior_type
                for action in self._input_item.library.depth_first_traversal(
                    self._input_item.action_sequences
                )
                if action.child_behavior_type is not None
            }
        accepted_types = {
            InputType.JoystickButton if input_type in BUTTON_TYPES else input_type
            for input_type in accepted_types
        }
        if accepted_types != self._accepted_types:
            self._accepted_types = accepted_types
            self.acceptedTypesChanged.emit()

    def _delete_not_assigned_action(self, node: LibraryNode) -> None:
        library = shared_state.current_profile.library
        action = cast("AbstractActionData", node.action)

        parent = node.parent_action
        if parent is not None:
            parent.remove_action(
                parent.get_actions(node.selector)[0].index(action), node.selector
            )
        library.remove_unused(action, recursive=True)

    def _node(self, index: ta.ModelIndex) -> LibraryNode:
        return cast("LibraryNode", index.internalPointer())

    def _node_index(self, node: LibraryNode) -> QtCore.QModelIndex:
        return self.createIndex(node.row, 0, node)

    def _children_of(self, parent: ta.ModelIndex) -> list[LibraryNode]:
        if not parent.isValid():
            return self._top_level_nodes
        return self._node(parent).children

    def _role_ids(self, role_names: list[str]) -> list[int]:
        return [
            role
            for role, name in self.roles.items()
            if name.data().decode() in role_names
        ]

    def _emit_data_changed(self, role_names: list[str]) -> None:
        """Emits dataChanged for the roles of every node, one range per parent."""
        roles = self._role_ids(role_names)
        pending = [(QtCore.QModelIndex(), self._top_level_nodes)]
        while pending:
            parent_index, children = pending.pop()
            if children:
                self.dataChanged.emit(
                    self.index(0, 0, parent_index),
                    self.index(len(children) - 1, 0, parent_index),
                    roles,
                )
                pending.extend(
                    (self._node_index(child), child.children) for child in children
                )

    def _normalized_filter_text(self) -> str:
        return self._filter_text.strip().casefold()

    def _can_collapse(self, node: LibraryNode) -> bool:
        return (
            node.kind != "source"
            and bool(node.children)
            and not self._normalized_filter_text()
        )

    def _parent_count(self, node: LibraryNode) -> int:
        return 0 if node.action is None else self._parent_counts[node.action.id]

    def _is_valid(self, node: LibraryNode) -> bool:
        return (
            node.action is not None
            and node.action.tag != "reference"
            and any(
                are_types_compatible(accepted_type, node.action.behavior_type)
                for accepted_type in self._accepted_types
            )
        )

    def _invalid_reason(self, node: LibraryNode) -> str:
        if node.action is None or self._is_valid(node):
            return ""
        if node.action.tag == "reference":
            return "placeholder"
        return _INVALID_REASONS.get(node.action.behavior_type, "")

    def _is_collapsed(self, node: LibraryNode) -> bool:
        return not self._normalized_filter_text() and node.path in self._collapsed

    def _get_input_item(self) -> InputItemModel | None:
        # Write-only, getter exists only because QML requires one.
        return None

    def _set_input_item(self, model: InputItemModel | None) -> None:
        input_item = None if model is None else model.input_item
        if input_item is not self._input_item:
            self._input_item = input_item
            self._update_accepted_input_types()
            self.inputItemChanged.emit()
            self._emit_data_changed(["isValid", "invalidReason"])

    @QtCore.Property(list, notify=acceptedTypesChanged)
    def acceptedTypes(self) -> list[str]:
        return sorted(
            InputType.to_string(input_type) for input_type in self._accepted_types
        )

    @QtCore.Property(str, notify=inputItemChanged)
    def inputLabel(self) -> str:
        if self._input_item is not None:
            device_name, input_name = device_and_input_names(
                self._input_item.device_id,
                self._input_item.input_type,
                self._input_item.input_id,
            )
            return f"{device_name} · {input_name}"
        return ""

    @QtCore.Property(QtCore.QObject, constant=True)
    def view(self) -> LibraryFilterModel:
        return self._filter_model

    def _get_filter_text(self) -> str:
        return self._filter_text

    def _set_filter_text(self, text: str) -> None:
        if text != self._filter_text:
            self._filter_text = text
            self.filterTextChanged.emit()
            self._filter_model.set_filter_text(self._normalized_filter_text())
            self._emit_data_changed(["collapsed"])

    def _get_active(self) -> bool:
        return self._active

    def _set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.activeChanged.emit()
            if active:
                self.refresh()

    inputItem = QtCore.Property(
        InputItemModel,
        fget=_get_input_item,
        fset=_set_input_item,
        notify=inputItemChanged,
    )
    filterText = QtCore.Property(
        str, fget=_get_filter_text, fset=_set_filter_text, notify=filterTextChanged
    )
    active = QtCore.Property(
        bool, fget=_get_active, fset=_set_active, notify=activeChanged
    )
