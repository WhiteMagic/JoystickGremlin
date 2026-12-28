# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import logging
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
from gremlin.common import natural_key
from gremlin.signal import signal
from gremlin.types import are_input_types_compatible
from gremlin.ui.action_model import action_icon_uri
from gremlin.ui.device import device_and_input_names
from gremlin.ui.input_item_notifier import notify_input_item_changed
from gremlin.ui.profile import InputItemModel

if TYPE_CHECKING:
    import uuid
    from collections.abc import Sequence

    from gremlin.profile import (
        InputItem,
        Profile,
    )
    from gremlin.types import InputType

QML_IMPORT_NAME = "Gremlin.Profile"
QML_IMPORT_MAJOR_VERSION = 1

NOT_ASSIGNED_IDENTITY = "not_assigned"


def _build_node_from_action(
    action: AbstractActionData,
    parent_node: LibraryNode | None,
    action_behavior_type: InputType | None,
    input_item: InputItem | None = None,
) -> ActionNode:
    """Returns the node of an action including its entire subtree.

    Action's can have a behavior that differs from the type of the input item they are
    assigned to. Therefore, each action is given its designed behavior type.

    Args:
        action: action represented by the node
        parent_node: node the new node is a child of, None for root nodes
        action_behavior_type: behavior type of the action, None if unknown
        input_item: input item the action is assigned to, only set for root nodes

    Returns:
        Node representing the action and all its descendants.
    """
    node = ActionNode(parent_node, [], action_behavior_type, action, input_item)
    node.children = _child_nodes(node)
    return node


def _child_nodes(node: ActionNode) -> list[LibraryNode]:
    """Returns the child nodes of an action node.

    Args:
        node: node whose action's children are built

    Returns:
        One container node per selector, or the child action nodes directly if the
        action has a single selector.
    """
    child_input_type = node.action.child_behavior_type or node.input_type
    selectors = node.action._valid_selectors()
    if len(selectors) > 1:
        return [
            _build_container_node(selector, node, child_input_type)
            for selector in selectors
        ]
    else:
        return [
            _build_node_from_action(child, node, child_input_type)
            for child in node.action.get_actions()[0]
        ]


def _build_container_node(
    selector: str, parent_node: ActionNode, input_type: InputType | None
) -> ContainerNode:
    node = ContainerNode(parent_node, [], input_type, selector)
    node.children = [
        _build_node_from_action(child, node, input_type)
        for child in parent_node.action.get_actions(selector)[0]
    ]
    return node


def _build_root_nodes(profile: Profile) -> list[LibraryNode]:
    """Returns a node per non-empty sequence assigned to an input, followed by the node
    holding all unassigned entries."""
    nodes: list[LibraryNode] = [
        _build_node_from_action(root_action, None, root_action.input_type, input_item)
        for input_items in profile.inputs.values()
        for input_item in input_items
        for root_action in input_item.action_sequences
        if root_action.children
    ]
    not_assigned = HeaderNode("Not Assigned", NOT_ASSIGNED_IDENTITY)
    not_assigned.children = [
        _build_node_from_action(
            action,
            not_assigned,
            action.input_type if isinstance(action, RootData) else None,
        )
        for action in _top_level_not_assigned_actions(profile)
    ]
    nodes.append(not_assigned)
    return nodes


def _top_level_not_assigned_actions(profile: Profile) -> list[AbstractActionData]:
    """Returns the sequences without an input and the actions nothing holds.

    Args:
        profile: profile whose library is searched

    Returns:
        Non-empty sequences sorted by description, the ones without a description last,
        followed by the actions sorted by label.
    """
    assigned_ids = {
        action.id for action in profile.assigned_actions_by_type(AbstractActionData)
    }
    orphaned_actions = profile.library.actions_by_predicate(
        lambda action: action.id not in assigned_ids
    )
    orphaned_child_ids = {
        child.id for action in orphaned_actions for child in action.get_actions()[0]
    }
    return sorted(
        (
            action
            for action in orphaned_actions
            if action.id not in orphaned_child_ids
            and not (isinstance(action, RootData) and not action.children)
        ),
        key=_not_assigned_sort_key,
    )


def _not_assigned_sort_key(action: AbstractActionData) -> tuple:
    """Returns the display order key of a top-level Not Assigned action."""
    if not isinstance(action, RootData):
        return (2, natural_key(action.action_label))
    if action.description:
        return (0, natural_key(action.description))
    return (1, natural_key(""))


def _get_compatible_input_types_of_actions(input_item: InputItem) -> set[InputType]:
    """Returns the set of input types that match any of the actions assigned to the
    input item.

    Walks through all actions assigned with the input and keeps the set of valid types.
    """
    actions = input_item.library.depth_first_traversal(input_item.action_sequences)
    child_types = {
        action.child_behavior_type
        for action in actions
        if action.child_behavior_type is not None
    }
    return child_types | {cast("InputType", input_item.input_type)}


def _nodes_by_input_item(
    root_nodes: list[LibraryNode],
) -> dict[InputItem | None, list[LibraryNode]]:
    """Groups the root nodes by input item, using None for unknown types."""
    nodes_by_input_item: dict[InputItem | None, list[LibraryNode]] = {}
    for node in root_nodes:
        input_item = node.input_item if isinstance(node, ActionNode) else None
        nodes_by_input_item.setdefault(input_item, []).append(node)
    return nodes_by_input_item


def _input_item_label(input_item: InputItem) -> str:
    """Returns the input item's "<device> - <input> - <mode>" label.

    Args:
        input_item: input item to label

    Returns:
        Single string locating the input item, the mode included.
    """
    device_name, input_name = device_and_input_names(
        input_item.device_id,  # ty: ignore[invalid-argument-type]
        input_item.input_type,  # ty: ignore[invalid-argument-type]
        input_item.input_id,  # ty: ignore[invalid-argument-type]
    )
    return f"{device_name} - {input_name} - {input_item.mode}"


def _root_action_sort_key(node: LibraryNode) -> tuple:
    """Returns the display order key of a root node.

    Described sequences come first, then the others, then section headers.
    """
    if isinstance(node, HeaderNode):
        return (2, natural_key(node.label))
    assert isinstance(node, ActionNode)
    assert isinstance(node.action, RootData)
    assert node.input_item is not None
    if node.action.description:
        return (0, natural_key(node.action.description))
    device_name, input_name = device_and_input_names(
        node.input_item.device_id,  # ty: ignore[invalid-argument-type]
        node.input_item.input_type,  # ty: ignore[invalid-argument-type]
        node.input_item.input_id,  # ty: ignore[invalid-argument-type]
    )
    return (
        1,
        natural_key(node.input_item.mode),  # ty: ignore[invalid-argument-type]
        natural_key(device_name),
        natural_key(input_name),
        str(node.input_item.device_id),
    )


# Identity equality, list.index() has to find the exact node, not an equal one.
@dataclass(eq=False)
class LibraryNode(ABC):
    """Entry of the library tree, either an action or one container of an action."""

    parent_node: LibraryNode | None
    children: list[LibraryNode]
    # Behavior type of the node's action, or of a container's actions. None for orphaned
    # actions that have no way of knowing their type.
    input_type: InputType | None

    @property
    @abstractmethod
    def label(self) -> str: ...

    @property
    @abstractmethod
    def identity(self) -> uuid.UUID | str: ...

    @property
    def descendant_count(self) -> int:
        """Returns the number of action rows below the node, containers excluded."""
        return sum(
            isinstance(child, ActionNode) + child.descendant_count
            for child in self.children
        )

    @property
    def path_descriptor(self) -> str:
        """Returns the identities from the root down to this node, joined by "/".

        The panel's collapse key. Made of ids and selectors only, so it survives a
        rebuild of the tree.
        """
        identities = []
        node: LibraryNode | None = self
        while node is not None:
            identities.append(str(node.identity))
            node = node.parent_node
        return "/".join(reversed(identities))

    def matches_filter(self, text: str) -> bool:
        return False

    def structure(self) -> tuple:
        """Returns the identities of this node and its subtree for change detection."""
        return (self.identity, tuple(child.structure() for child in self.children))


@dataclass(eq=False)
class ActionNode(LibraryNode):
    """One occurrence of an action, an action linked in several places has one each."""

    action: AbstractActionData
    # Only set on sequences assigned to an input.
    input_item: InputItem | None = None

    @property
    def label(self) -> str:
        if isinstance(self.action, RootData):
            return self.action.description or self.input_path or "Action Sequence"
        chip_label = self.action.chip_label
        if chip_label is not None:
            return f"{self.action.action_label} · {chip_label}"
        return self.action.action_label

    @property
    def is_label_placeholder(self) -> bool:
        """Returns whether the label stands in for a missing description and input."""
        return (
            isinstance(self.action, RootData)
            and not self.action.description
            and self.input_item is None
        )

    @property
    def input_path(self) -> str:
        """Returns "<device> - <input> - <mode>" of a root node's input item.

        Locates the sequence among the inputs, not the node within the action tree.
        Empty for nodes without an input item. Computed on access, a renamed mode only
        refreshes the role values.
        """
        if self.input_item is None:
            return ""
        return _input_item_label(self.input_item)

    @property
    def identity(self) -> uuid.UUID:
        return self.action.id

    def matches_filter(self, text: str) -> bool:
        if isinstance(self.action, DescriptionData) and (
            text in self.action.description.casefold()
        ):
            return True
        return (
            text in self.label.casefold()
            or text in self.action.name.casefold()
            or text in self.input_path.casefold()
        )


@dataclass(eq=False)
class ContainerNode(LibraryNode):
    """Container of an action with several selectors, holding one selector's actions."""

    selector: str

    @property
    def label(self) -> str:
        return self.selector

    @property
    def identity(self) -> str:
        return self.selector


class HeaderNode(LibraryNode):
    """Section header, grouping the nodes below it."""

    def __init__(self, label: str, identity: str) -> None:
        super().__init__(None, [], None)
        self._label = label
        self._identity = identity

    @property
    def label(self) -> str:
        return self._label

    @property
    def identity(self) -> str:
        return self._identity


def _is_node_orphaned(node: LibraryNode) -> bool:
    """Returns whether the node sits below the Not Assigned node."""
    ancestor = node.parent_node
    while ancestor is not None:
        if (
            isinstance(ancestor, HeaderNode)
            and ancestor.identity == NOT_ASSIGNED_IDENTITY
        ):
            return True
        ancestor = ancestor.parent_node
    return False


def _get_node_behavior_types(node: LibraryNode) -> tuple[InputType, ...]:
    """Returns the behavior types the node's actions can run as.

    Without a known behavior type the types for which the action can be created for
    is returned.

    Args:
        node: node whose behavior types are returned

    Returns:
        The node's behavior type, or every valid type if no type is specified unknown.
    """
    if node.input_type is not None:
        return (node.input_type,)
    match node:
        case ActionNode():
            return type(node.action).input_types
        case ContainerNode(parent_node=ActionNode() as parent):
            return _get_node_behavior_types(parent)
        case _:
            return ()


def _get_node_container(node: ActionNode) -> tuple[AbstractActionData, str, int] | None:
    """Returns the action holding the node's occurrence and where it holds it.

    Args:
        node: node for which to return the action and container

    Returns:
        Action that contains the node and the container selector and index. None for
        root nodes and top-level Not Assigned nodes.
    """
    parent = node.parent_node
    # Children are constructed sequentially in container order such that index()
    # refers to the correct occurence index.
    match parent:
        case ContainerNode(parent_node=ActionNode() as owner):
            return owner.action, parent.selector, parent.children.index(node)
        case ActionNode():
            return (
                parent.action,
                parent.action._valid_selectors()[0],
                parent.children.index(node),
            )
        case _:
            return None


def _get_input_items_using_action(
    profile: Profile, action: AbstractActionData
) -> list[InputItem]:
    """Returns every input item whose action sequences contain the action.

    Args:
        profile: profile whose input items are searched
        action: action to look for

    Returns:
        Input items using the action
    """
    return [
        input_item
        for input_items in profile.inputs.values()
        for input_item in input_items
        if any(
            entry is action
            for entry in profile.library.depth_first_traversal(
                input_item.action_sequences
            )
        )
    ]


def _can_delete_action(node: ActionNode) -> bool:
    # Sequences assigned to an input are deleted in the input editor, not here.
    return not isinstance(node.action, RootData) or _is_node_orphaned(node)


def _can_remove_action(node: ActionNode) -> bool:
    # Not Assigned rows can only be deleted.
    return _can_delete_action(node) and not _is_node_orphaned(node)


@ta.QmlElement
class LibraryFilterModel(QtCore.QSortFilterProxyModel):
    """Shows the rows matching the filter text, their ancestors and their subtrees."""

    sequencesWithDescriptionCountChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._filter_text = ""
        self._hide_incompatible = True
        self._library_model: LibraryModel | None = None
        # Keeps ancestors of accepted rows visible, incompatible ones included.
        self.setRecursiveFilteringEnabled(True)

        self.rowsInserted.connect(self.sequencesWithDescriptionCountChanged)
        self.rowsRemoved.connect(self.sequencesWithDescriptionCountChanged)
        self.dataChanged.connect(self.sequencesWithDescriptionCountChanged)
        self.modelReset.connect(self.sequencesWithDescriptionCountChanged)

    def set_library_model(self, library_model: LibraryModel) -> None:
        """Sets the model whose rows are filtered and sorted."""
        self._library_model = library_model
        self.setSourceModel(library_model)

    def set_filter_text(self, text: str) -> None:
        self.beginFilterChange()
        self._filter_text = text
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    def set_hide_incompatible(self, hide_incompatible: bool) -> None:
        self.beginFilterChange()
        self._hide_incompatible = hide_incompatible
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    def refilter(self) -> None:
        self.beginFilterChange()
        self.endFilterChange(QtCore.QSortFilterProxyModel.Direction.Rows)

    def _get_sequences_with_description_count(self) -> int:
        nodes = [
            self.mapToSource(self.index(row, 0)).internalPointer()
            for row in range(self.rowCount())
        ]
        return sum(
            isinstance(node, ActionNode) and node.input_path not in ("", node.label)
            for node in nodes
        )

    def filterAcceptsRow(self, source_row: int, source_parent: ta.ModelIndex) -> bool:
        # Calling sourceModel() here gets the library model deleted.
        library_model = self._library_model
        assert library_model is not None
        node: LibraryNode = library_model.index(
            source_row, 0, source_parent
        ).internalPointer()
        # Always shown the section for unassigned actions.
        if isinstance(node, HeaderNode) and node.identity == NOT_ASSIGNED_IDENTITY:
            return True
        if self._hide_incompatible and not library_model.type_matches_current_input(
            node
        ):
            return False
        if self._filter_text == "":
            return True

        # A match on any ancestor shows the row as part of that ancestor's subtree.
        ancestor_or_self: LibraryNode | None = node
        while ancestor_or_self is not None:
            if ancestor_or_self.matches_filter(self._filter_text):
                return True
            ancestor_or_self = ancestor_or_self.parent_node
        return False

    def lessThan(self, source_left: ta.ModelIndex, source_right: ta.ModelIndex) -> bool:
        # Only root rows are sorted, deeper rows keep the order of their actions.
        if source_left.parent().isValid():
            return source_left.row() < source_right.row()
        return _root_action_sort_key(
            source_left.internalPointer()
        ) < _root_action_sort_key(source_right.internalPointer())

    # Number of shown sequences with both a description and an input path.
    sequencesWithDescriptionCount = QtCore.Property(
        int,
        fget=_get_sequences_with_description_count,
        notify=sequencesWithDescriptionCountChanged,
    )


@ta.QmlElement
class LibraryModel(QtCore.QAbstractItemModel):
    """Tree of all action sequences in the profile, shown by the library panel.

    Changes received while the view is closed are applied once it opens. Rows are
    checked for type compatibility against the input item set via inputItem.
    """

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"isContainer"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"iconPath"),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(
            b"typeMatchesCurrentInput"
        ),
        QtCore.Qt.ItemDataRole.UserRole + 5: QtCore.QByteArray(b"inputPath"),
        QtCore.Qt.ItemDataRole.UserRole + 6: QtCore.QByteArray(b"isHeader"),
        QtCore.Qt.ItemDataRole.UserRole + 7: QtCore.QByteArray(b"canRemoveAction"),
        QtCore.Qt.ItemDataRole.UserRole + 8: QtCore.QByteArray(b"canDeleteAction"),
        QtCore.Qt.ItemDataRole.UserRole + 9: QtCore.QByteArray(b"descendantCount"),
        QtCore.Qt.ItemDataRole.UserRole + 10: QtCore.QByteArray(b"occurrenceCount"),
        QtCore.Qt.ItemDataRole.UserRole + 11: QtCore.QByteArray(b"pathDescriptor"),
        QtCore.Qt.ItemDataRole.UserRole + 12: QtCore.QByteArray(b"actionId"),
        QtCore.Qt.ItemDataRole.UserRole + 13: QtCore.QByteArray(b"isLabelPlaceholder"),
    }

    filterTextChanged = QtCore.Signal()
    viewOpenChanged = QtCore.Signal()
    currentInputItemChanged = QtCore.Signal()
    hideIncompatibleChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        assert gremlin.shared_state.current_profile
        self._root_nodes = _build_root_nodes(gremlin.shared_state.current_profile)
        self._occurrence_counts = (
            gremlin.shared_state.current_profile.action_occurrence_counts()
        )

        # Track state of the panel to avoid performing updates when not visible.
        self._view_open = False
        self._needs_update = False

        # Coalesces bursts of change signals into one update.
        self._update_timer = QtCore.QTimer(self)
        self._update_timer.setSingleShot(True)
        self._update_timer.setInterval(0)
        self._update_timer.timeout.connect(self._update_changed_input_items)

        # Connect to all the signals indicating actions have changed in some way.
        signal.profileChanged.connect(self._update_nodes)
        signal.inputItemChanged.connect(self._schedule_structure_update)
        signal.reloadCurrentInputItem.connect(self._schedule_structure_update)
        signal.reloadUi.connect(self._schedule_structure_update)
        signal.modesChanged.connect(self._schedule_structure_update)
        signal.modeRenamed.connect(self._update_labels)

        self._filter_text = ""
        self._hide_incompatible = True
        self._input_item_model: InputItemModel | None = None
        self._accepted_input_types: set[InputType] = set()
        # Don't set a Qt parent to avoid a cycle that crashes during garbage collection.
        self._filtered_library_view = LibraryFilterModel()
        self._filtered_library_view.set_library_model(self)
        self._filtered_library_view.sort(0)

    @QtCore.Slot()
    def _update_nodes(self) -> None:
        profile = cast("Profile", gremlin.shared_state.current_profile)
        self.beginResetModel()
        self._root_nodes = _build_root_nodes(profile)
        self._occurrence_counts = profile.action_occurrence_counts()
        self._needs_update = False
        self.endResetModel()

    @QtCore.Slot()
    def _schedule_structure_update(self) -> None:
        if self._view_open:
            self._update_timer.start()
        else:
            self._needs_update = True

    @QtCore.Slot()
    def _update_labels(self) -> None:
        if self._view_open:
            self._refresh_all_rows()
        else:
            self._needs_update = True

    @QtCore.Slot()
    def _update_changed_input_items(self) -> None:
        """Replaces the rows of every input item whose action tree changed."""
        profile = cast("Profile", gremlin.shared_state.current_profile)
        old_nodes = _nodes_by_input_item(self._root_nodes)
        new_nodes = _nodes_by_input_item(_build_root_nodes(profile))
        unmodified_nodes = {
            input_item
            for input_item, nodes in old_nodes.items()
            if [node.structure() for node in nodes]
            == [node.structure() for node in new_nodes.get(input_item, [])]
        }

        # Remove all entries belonging to action sequences that changed in some way.
        # An input item's nodes occupy consecutive rows.
        for input_item, nodes in old_nodes.items():
            if input_item not in unmodified_nodes:
                first = self._root_nodes.index(nodes[0])
                self.beginRemoveRows(
                    QtCore.QModelIndex(), first, first + len(nodes) - 1
                )
                del self._root_nodes[first : first + len(nodes)]
                self.endRemoveRows()

        # Unchanged input items keep their relative order, so the rows before each
        # replaced input item are already in place.
        row = 0
        for input_item, nodes in new_nodes.items():
            if input_item not in unmodified_nodes:
                self.beginInsertRows(QtCore.QModelIndex(), row, row + len(nodes) - 1)
                self._root_nodes[row:row] = nodes
                self.endInsertRows()
            row += len(nodes)

        # Configuration changes alter labels and accepted types without altering rows,
        # and linking changes the counts on rows of unchanged input items.
        self._occurrence_counts = profile.action_occurrence_counts()
        self._update_accepted_input_types()
        self._refresh_all_rows()

    def _update_accepted_input_types(self) -> None:
        self._accepted_input_types = (
            _get_compatible_input_types_of_actions(self._input_item_model.input_item)
            if self._input_item_model is not None
            else set()
        )

    def type_matches_current_input(self, node: LibraryNode) -> bool:
        """Returns whether the node's behavior type matches the current input item.

        Args:
            node: node whose behavior type is checked

        Returns:
            True if the node's behavior type is compatible or no input item is set,
            False otherwise
        """
        if self._input_item_model is None:
            return True
        return any(
            are_input_types_compatible(accepted_type, behavior_type)
            for accepted_type in self._accepted_input_types
            for behavior_type in _get_node_behavior_types(node)
        )

    @QtCore.Slot(QtCore.QModelIndex)
    def removeAction(self, index: ta.ModelIndex) -> None:
        """Detaches the action occurrence shown by the row from actions containing it.

        The action stays in the library, under Not Assigned if nothing else holds it.

        Args:
            index: row of the filtered library view
        """
        node = self._get_action_node_from_filtered_view(index)
        action_containers = (
            None
            if node is None or not _can_remove_action(node)
            else _get_node_container(node)
        )
        if action_containers is None:
            logging.getLogger("system").warning(
                f"Library: row {index.row()} holds no removable action"
            )
            return
        action, selector, container_index = action_containers
        # The container can be linked into several sequences, all of which change.
        input_items = _get_input_items_using_action(
            cast("Profile", gremlin.shared_state.current_profile), action
        )
        action.remove_action(container_index, selector)
        signal.reloadCurrentInputItem.emit()
        for input_item in input_items:
            notify_input_item_changed(input_item)

    @QtCore.Slot(QtCore.QModelIndex)
    def deleteAction(self, index: ta.ModelIndex) -> None:
        """Removes the row's action from every action referring to it and from the
        library.

        Descendants are deleted with it unless something else still uses them.

        Args:
            index: row of the filtered library view
        """
        node = self._get_action_node_from_filtered_view(index)
        if node is None or not _can_delete_action(node):
            logging.getLogger("system").warning(
                f"Library: row {index.row()} holds no deletable action"
            )
            return
        profile = cast("Profile", gremlin.shared_state.current_profile)
        library = profile.library
        action = node.action
        # Cache input items that use the action being removed to notify them.
        input_items = _get_input_items_using_action(profile, action)
        # parents_of lists a container once per occurrence, visit each once.
        containers = {
            (parent_action.id, selector): (parent_action, selector)
            for parent_action, selector in library.parents_of(action)
        }
        for parent_action, selector in containers.values():
            container = parent_action.get_actions(selector)[0]
            # Remove in reverse order to avoid invalidating indices.
            for container_index in reversed(range(len(container))):
                if container[container_index] is action:
                    parent_action.remove_action(container_index, selector)
        library.remove_unused(action, recursive=True)
        signal.reloadCurrentInputItem.emit()
        for input_item in input_items:
            notify_input_item_changed(input_item)

    def _get_action_node_from_filtered_view(
        self, index: ta.ModelIndex
    ) -> ActionNode | None:
        """Returns the action node behind a row of the filtered view, if any."""
        source_index = self._filtered_library_view.mapToSource(index)
        if not source_index.isValid():
            return None
        node = source_index.internalPointer()
        return node if isinstance(node, ActionNode) else None

    def _refresh_all_rows(self) -> None:
        """Refreshes the data of every row, then sorts and filters the view once."""
        # Disable dynamic filtering to avoid triggering filtering and sorting each time
        # an entry changes.
        self._filtered_library_view.setDynamicSortFilter(False)
        self._emit_data_changed(self._root_nodes, QtCore.QModelIndex())
        self._filtered_library_view.setDynamicSortFilter(True)
        self._filtered_library_view.refilter()

    def _emit_data_changed(
        self, nodes: Sequence[LibraryNode], parent: ta.ModelIndex
    ) -> None:
        # A dataChanged range cannot span parents, hence one emit per sibling list.
        if nodes:
            self.dataChanged.emit(
                self.index(0, 0, parent), self.index(len(nodes) - 1, 0, parent)
            )
        for row, node in enumerate(nodes):
            self._emit_data_changed(node.children, self.index(row, 0, parent))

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
            case "typeMatchesCurrentInput":
                return isinstance(node, HeaderNode) or self.type_matches_current_input(
                    node
                )
            case "inputPath":
                return node.input_path if isinstance(node, ActionNode) else ""
            case "isHeader":
                return isinstance(node, HeaderNode)
            case "canRemoveAction":
                return isinstance(node, ActionNode) and _can_remove_action(node)
            case "canDeleteAction":
                return isinstance(node, ActionNode) and _can_delete_action(node)
            case "descendantCount":
                return node.descendant_count
            case "occurrenceCount":
                return (
                    self._occurrence_counts.get(node.action.id, 0)
                    if isinstance(node, ActionNode)
                    else 0
                )
            case "pathDescriptor":
                return node.path_descriptor
            case "actionId":
                return str(node.action.id) if isinstance(node, ActionNode) else ""
            case "isLabelPlaceholder":
                return isinstance(node, ActionNode) and node.is_label_placeholder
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

    def _get_view_open(self) -> bool:
        return self._view_open

    def _set_view_open(self, view_open: bool) -> None:
        if view_open != self._view_open:
            self._view_open = view_open
            self.viewOpenChanged.emit()
            if view_open and self._needs_update:
                self._needs_update = False
                self._update_changed_input_items()

    def _get_filter_text(self) -> str:
        return self._filter_text

    def _set_filter_text(self, text: str) -> None:
        normalized_text = text.strip().casefold()
        if normalized_text != self._filter_text:
            self._filter_text = normalized_text
            self.filterTextChanged.emit()
            self._filtered_library_view.set_filter_text(normalized_text)

    def _get_input_item(self) -> InputItemModel | None:
        return self._input_item_model

    def _set_input_item(self, input_item_model: InputItemModel | None) -> None:
        if input_item_model != self._input_item_model:
            self._input_item_model = input_item_model
            self.currentInputItemChanged.emit()
            self._update_accepted_input_types()
            self._refresh_all_rows()

    def _get_hide_incompatible(self) -> bool:
        return self._hide_incompatible

    def _set_hide_incompatible(self, hide_incompatible: bool) -> None:
        if hide_incompatible != self._hide_incompatible:
            self._hide_incompatible = hide_incompatible
            self.hideIncompatibleChanged.emit()
            self._filtered_library_view.set_hide_incompatible(hide_incompatible)

    filteredLibraryView = QtCore.Property(
        LibraryFilterModel, fget=_get_filtered_library_view, constant=True
    )
    viewOpen = QtCore.Property(
        bool, fget=_get_view_open, fset=_set_view_open, notify=viewOpenChanged
    )
    filterText = QtCore.Property(
        str, fget=_get_filter_text, fset=_set_filter_text, notify=filterTextChanged
    )
    inputItem = QtCore.Property(
        InputItemModel,
        fget=_get_input_item,
        fset=_set_input_item,
        notify=currentInputItemChanged,
    )
    hideIncompatible = QtCore.Property(
        bool,
        fget=_get_hide_incompatible,
        fset=_set_hide_incompatible,
        notify=hideIncompatibleChanged,
    )
