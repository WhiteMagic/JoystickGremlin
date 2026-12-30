# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import inspect
import logging
import uuid
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    ClassVar,
    cast,
)

from PySide6 import QtCore

import gremlin.ui.type_aliases as ta
from gremlin.config import Configuration
from gremlin.error import (
    GremlinError,
    MissingImplementationError,
)
from gremlin.plugin_manager import PluginManager
from gremlin.profile import Library
from gremlin.signal import signal
from gremlin.types import (
    ActionActivationMode,
    ActionInsertionMode,
    DataCreationMode,
    InputType,
)
from gremlin.ui.input_item_notifier import notify_input_items_using_action
from gremlin.util import resource_path

if TYPE_CHECKING:
    from action_plugins.root import RootData
    from gremlin.base_classes import AbstractActionData
    from gremlin.ui.profile import ActionSequenceModel


QML_IMPORT_NAME = "Gremlin.Profile"
QML_IMPORT_MAJOR_VERSION = 1


def action_icon_uri(action_type: type[AbstractActionData]) -> str:
    """Returns the URI for the action's type icon.

    Args:
        action_type: class of the action whose icon to return

    Returns:
        URI of the plugin icon, or of the placeholder icon if the plugin has none
    """
    icon = Path(inspect.getfile(action_type)).parent / "icon.svg"
    if icon.exists():
        return icon.as_uri()
    return Path(resource_path("action_plugins/action-placeholder.svg")).as_uri()


def get_action_by_id_if_insertable(
    library: Library,
    action_id: str,
    insertion_mode: ActionInsertionMode,
    container_type: InputType,
    container_owner: AbstractActionData | None,
) -> AbstractActionData | None:
    """Returns the library action with the given id if it can be inserted into the
    described container.

    Args:
        library: library holding the action
        action_id: id of the library action to insert
        insertion_mode: how the action is to be inserted
        container_type: behavior type of the receiving container
        container_owner: the action owning the container, None for a sequence
            that does not exist yet

    Returns:
        The action, None if the id is unknown or the action does not fit
    """
    try:
        action = library.get_action(uuid.UUID(action_id))
    except (ValueError, GremlinError):
        return None
    if not library.is_action_valid_for_insertion(
        action, insertion_mode, container_type, container_owner
    ):
        return None
    return action


class SequenceIndex:
    def __init__(
        self,
        parent_index: int | None,
        container_name: str | None,
        index: int,
    ) -> None:
        """Creates a new action index instance.
        This models the QModelIndex class.
        Args:
            parent_index: index assigned to the parent action
            container_name: name of the parent's container
            index: index assigned to this action
        """
        self._parent_index = parent_index
        self._container_name = container_name
        self._index = index

    @property
    def index(self) -> int:
        return self._index

    @property
    def parent_index(self) -> int:
        return self._parent_index

    @property
    def container_name(self) -> str:
        return self._container_name

    def __str__(self) -> str:
        return f"SID: c={self.container_name}: p={self.parent_index} i={self.index}"


@ta.QmlElement
class ActionModel(QtCore.QObject):
    """QML model representing a single action instance."""

    actionChanged = QtCore.Signal()
    actionLabelChanged = QtCore.Signal()
    feedbackChanged = QtCore.Signal()
    occurrenceCountChanged = QtCore.Signal()

    def __init__(
        self,
        data: AbstractActionData,
        sequence_model: ActionSequenceModel,
        action_index: SequenceIndex,
        parent_index: SequenceIndex,
        parent: QtCore.QObject,
    ) -> None:
        super().__init__(parent)

        self._data = data
        self._sequence_model = sequence_model
        self._sequence_index = action_index
        self._parent_sequence_index = parent_index

        # Bound-method slot corrupts memory when the model is freed by C++ parent.
        self._expansion_changed_connection = (
            self._sequence_model.expansionChanged.connect(
                lambda data: self._handle_expansion_changed(data)
            )
        )

        # Connect the actionChanged signal as well as all other signals of derived
        # classes to the feedbackChanged signal to ensure the user feedback system
        # is updated on any change.
        self.actionChanged.connect(self.feedbackChanged)
        meta = self.metaObject()
        for index in range(
            ActionModel.staticMetaObject.methodCount(), meta.methodCount()
        ):
            method = meta.method(index)
            if method.methodType() == QtCore.QMetaMethod.MethodType.Signal:
                getattr(self, bytes(method.name()).decode()).connect(
                    self.feedbackChanged
                )

    def dispose(self) -> None:
        """Disconnects from the sequence model before being discarded."""
        self._sequence_model.expansionChanged.disconnect(
            self._expansion_changed_connection
        )

    def _notify_input_item_changed(self) -> None:
        """Notifies listeners that a label or parameter of this action was edited."""
        notify_input_items_using_action(self._data, debounce=True)

    def _qml_path_impl(self) -> str:
        raise MissingImplementationError(
            "ActionModel._qml_path_impl not implemented in subclass"
        )

    def _icon_path_impl(self) -> str:
        """Resolves the plugin's type icon for this action, tinted to `fg`."""
        return action_icon_uri(type(self._data))

    @property
    def input_type(self) -> InputType:
        return self._sequence_model.input_type

    @property
    def library(self) -> Library:
        return self._sequence_model.input_item.library

    @QtCore.Property(type=InputType, notify=actionChanged)
    def inputType(self) -> InputType:
        return self._sequence_model.input_type

    @QtCore.Property(type="QVariant", notify=actionChanged)
    def actionData(self) -> AbstractActionData:
        return self._data

    @QtCore.Property(type=str, notify=actionChanged)
    def name(self) -> str:
        return self._data.name

    @QtCore.Property(type=str, notify=actionChanged)
    def qmlPath(self) -> str:
        return self._qml_path_impl()

    @QtCore.Property(type=str, notify=actionChanged)
    def iconPath(self) -> str:
        return self._icon_path_impl()

    @QtCore.Property(type=bool, notify=actionChanged)
    def hasChildren(self) -> bool:
        return self._sequence_model.has_child_actions(self._sequence_index)

    @QtCore.Property(type=str, constant=True)
    def icon(self) -> str:
        return self._data.icon

    @QtCore.Property(type=list, notify=feedbackChanged)
    def userFeedback(self) -> list[dict]:
        return [
            {"type": entry.feedback_type.value, "message": entry.message}
            for entry in self._data.user_feedback()
        ]

    @QtCore.Property(type=bool, notify=feedbackChanged)
    def isValid(self) -> bool:
        return self._data.is_valid()

    @QtCore.Property(type=str, notify=actionChanged)
    def id(self) -> str:
        return str(self._data.id)

    @QtCore.Property(type=int, notify=occurrenceCountChanged)
    def occurrenceCount(self) -> int:
        return self._sequence_model.occurrence_count(self._data.id)

    @QtCore.Property(type=int, notify=actionChanged)
    def sequenceIndex(self) -> int:
        return self._sequence_index.index

    @QtCore.Property(type=str, notify=actionChanged)
    def rootActionId(self) -> str:
        return str(self._sequence_model.root_action.id)

    @QtCore.Property(type=bool, notify=actionChanged)
    def lastInContainer(self) -> bool:
        return self._sequence_model.is_last_action_in_container(self._sequence_index)

    @QtCore.Property(type=bool, constant=True)
    def canChangeActivation(self) -> bool:
        return self._data.activation_mode != ActionActivationMode.Disallowed

    @QtCore.Property(type=str, notify=actionChanged)
    def actionBehavior(self) -> str:
        return self._action_behavior()

    @QtCore.Property(type=list, notify=actionChanged)
    def compatibleActions(self) -> list[str]:
        """Returns the names of actions that are compatible within the current context.

        The list of action names are filtered and sorted based on user preferences.

        Returns:
            List of currently valid actions.
        """
        key = ["action", "action-priorities", "action-priorities"]
        priority_list = Configuration().value(*key)

        action_list = PluginManager().type_action_map[
            InputType.to_enum(self._action_behavior())
        ]
        all_valid_action_names = [
            entry.name for entry in action_list if entry.tag != "root"
        ]

        # Sort actions according to the priority list but hide those we don't
        # intend to show.
        sort_names = [name for name, vis in priority_list if vis]
        remove_names = [name for name, vis in priority_list if not vis]

        filtered_names = [
            name for name in all_valid_action_names if name not in remove_names
        ]
        return sorted(filtered_names, key=lambda x: sort_names.index(x))

    @QtCore.Slot(str, result=list)
    def getActions(self, selector: str) -> list[ActionModel]:
        """Returns the collection of actions corresponding to the selector.

        Args:
            selector: name of the container to return

        Returns:
            List of actions corresponding to the given container
        """
        return self._sequence_model.get_child_actions(self._sequence_index, selector)

    @QtCore.Slot(str, str)
    def appendAction(self, action_name: str, selector: str) -> None:
        """Adds a new action to the end of the specified container.

        Args:
            action_name: name of the action to add
            selector: name of the container into which to add the action
        """
        behavior_type = InputType.to_enum(self._action_behavior())
        action = PluginManager().create_instance(action_name, behavior_type)
        # Avoid creating cycles when inserting an existing action.
        if action and self.library.would_create_cycle(action, self._data):
            action = type(action).create(DataCreationMode.Create, behavior_type)
            self.library.add_action(action)
        if action:
            self._data.insert_action(action, selector)
            self._sequence_model.sync_data()
            notify_input_items_using_action(self._data)
        else:
            logging.getLogger("system").error(
                f"Failed to create action of type {action_name}"
            )

    @QtCore.Slot(str, str, result=bool)
    def isActionValidForInsertion(self, action_id: str, insertion_mode: str) -> bool:
        """Returns whether an existing action can be inserted into this action.

        Args:
            action_id: id of the library action to insert
            insertion_mode: "link" to insert the action itself, "copy" to insert a copy

        Returns:
            True if the action fits this action's containers
        """
        return (
            self._get_action_by_id_if_insertable(
                action_id, ActionInsertionMode[insertion_mode.capitalize()]
            )
            is not None
        )

    @QtCore.Slot(str, str, int, str)
    def insertAction(
        self, action_id: str, container: str, position: int, insertion_mode: str
    ) -> None:
        """Links or copies an existing action into one of this action's containers.

        Args:
            action_id: id of the library action to insert
            container: name of this action's container to insert it into
            position: boundary index within that container
            insertion_mode: "link" to insert the action itself, "copy" to insert a copy
        """
        logger = logging.getLogger("system")
        action_insertion_mode = ActionInsertionMode[insertion_mode.capitalize()]
        action = self._get_action_by_id_if_insertable(action_id, action_insertion_mode)
        if action is None:
            logger.warning(f"Action {action_id} cannot be inserted into {self.name}")
            return
        if not 0 <= position <= len(self._data.get_actions(container)[0]):
            logger.warning(
                f"Position {position} is outside container '{container}' of {self.name}"
            )
            return

        inserted_actions = self.library.insert_action_into_container(
            action,
            action_insertion_mode,
            self._data,
            container,
            position,
        )
        # When copying a complete action sequence copy the description of the
        # sequence's root action to the first action of the copied sequence. This means
        # for a sequence the root action has the same description and otherwise if it's
        # a simple single chain sequence the top action carries the description.
        if (
            action_insertion_mode == ActionInsertionMode.Copy
            and action.tag == "root"
            and (description := cast("RootData", action).description)
            and len(inserted_actions) == 1
            and inserted_actions[0].action_label == type(inserted_actions[0]).name
        ):
            inserted_actions[0].action_label = description
        self._sequence_model.sync_data()
        notify_input_items_using_action(self._data)

    def _get_action_by_id_if_insertable(
        self, action_id: str, insertion_mode: ActionInsertionMode
    ) -> AbstractActionData | None:
        return get_action_by_id_if_insertable(
            self.library,
            action_id,
            insertion_mode,
            InputType.to_enum(self._action_behavior()),
            self._data,
        )

    @QtCore.Slot(QtCore.QObject, result=bool)
    def isActionValidForMove(self, action_model: ActionModel) -> bool:
        """Returns whether an action shown in the editor can be moved into this action.

        Args:
            action_model: model of the action to move

        Returns:
            True if the action is part of the same action sequence and fits this
            action's containers
        """
        return (
            action_model._sequence_model is self._sequence_model
            and self._sequence_model.is_action_valid_for_move(
                action_model.sequence_index.index, self._sequence_index.index
            )
        )

    @QtCore.Slot(int, str, int)
    def dropAction(self, source: int, container: str, position: int) -> None:
        """Moves the dragged action into one of this action's containers.

        Args:
            source: sequence index of the action being dragged
            container: name of this action's container to move it into
            position: boundary index within that container
        """
        try:
            old_parent = self._sequence_model.get_parent_action(source)
            self._sequence_model.move_action(
                source, self._sequence_index.index, container, position
            )
        except GremlinError:
            logging.getLogger("system").exception(
                f"Failed to move action {source} into container '{container}'"
            )
            signal.reloadUi.emit()
            return

        notify_input_items_using_action(old_parent)
        notify_input_items_using_action(self._data)

    @QtCore.Slot(int)
    def removeAction(self, index: int) -> None:
        """Removes the given action from the specified container.

        Args:
            index: sequence index corresponding to the action to remove
        """
        # The removal reassigns all sequence indices.
        parent = self._sequence_model.get_parent_action(index)
        self._sequence_model.remove_action(index)
        notify_input_items_using_action(parent)

    @property
    def action_data(self) -> AbstractActionData:
        return self._data

    @property
    def sequence_index(self) -> SequenceIndex:
        return self._sequence_index

    @property
    def parent_sequence_index(self) -> SequenceIndex:
        return self._parent_sequence_index

    def _action_behavior(self) -> str:
        if self._data.child_behavior_type is not None:
            return InputType.to_string(self._data.child_behavior_type)
        raise MissingImplementationError(
            "ActionModel._action_behavior not implemented in subclass"
        )

    def _get_action_label(self) -> str:
        return self._data.action_label

    def _set_action_label(self, value: str) -> None:
        if value != self._data.action_label:
            self._data.action_label = value
            self.actionChanged.emit()
            self._notify_input_item_changed()

    def _get_activate_on_press(self) -> bool:
        return self._activation_to_tuple()[0]

    def _set_activate_on_press(self, value: bool) -> None:
        state = self._activation_to_tuple()
        if state[0] != value:
            self._tuple_to_activation((value, state[1]))

    def _get_expanded(self) -> bool:
        return self._data.expanded

    def _set_expanded(self, value: bool) -> None:
        if self._data.expanded != value:
            self._data.expanded = value
            self._sequence_model.expansionChanged.emit(self._data)

    def _handle_expansion_changed(self, data: AbstractActionData) -> None:
        if data is self._data:
            self.actionChanged.emit()

    def _get_activate_on_release(self) -> bool:
        return self._activation_to_tuple()[1]

    def _set_activate_on_release(self, value: bool) -> None:
        state = self._activation_to_tuple()
        if state[1] != value:
            self._tuple_to_activation((state[0], value))

    def _activation_to_tuple(self) -> tuple[bool, bool]:
        """Returns a tuple representing the activation behavior state.

        Returns:
            Tuple indicating which activation behaviors are enabled
        """
        on_press = self._data.activation_mode in [
            ActionActivationMode.Both,
            ActionActivationMode.Press,
        ]
        on_release = self._data.activation_mode in [
            ActionActivationMode.Both,
            ActionActivationMode.Release,
        ]
        return (on_press, on_release)

    def _tuple_to_activation(self, state: tuple[bool, bool]) -> None:
        """Sets the activation state based on the state tuple.

        Args:
            Tuple containing the state of the press and releaes activations
        """
        match state:
            case (False, False):
                self._data.activation_mode = ActionActivationMode.Deactivated
            case (True, False):
                self._data.activation_mode = ActionActivationMode.Press
            case (False, True):
                self._data.activation_mode = ActionActivationMode.Release
            case (True, True):
                self._data.activation_mode = ActionActivationMode.Both

    actionLabel = QtCore.Property(
        str, fget=_get_action_label, fset=_set_action_label, notify=actionChanged
    )

    activateOnPress = QtCore.Property(
        bool,
        fget=_get_activate_on_press,
        fset=_set_activate_on_press,
        notify=actionChanged,
    )

    activateOnRelease = QtCore.Property(
        bool,
        fget=_get_activate_on_release,
        fset=_set_activate_on_release,
        notify=actionChanged,
    )

    expanded = QtCore.Property(
        bool, fget=_get_expanded, fset=_set_expanded, notify=actionChanged
    )


class ActionPriorityListModel(QtCore.QAbstractListModel):
    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"visible"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)
        self._config = Configuration()
        self._cfg_key = ["action", "action-priorities", "action-priorities"]

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._config.value(*self._cfg_key))

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> int:
        if role not in self.roles:
            raise GremlinError("Invalid role encountered")

        data = self._config.value(*self._cfg_key)[index.row()]
        match cast(str, self.roles.get(role, "")):
            case "name":
                return data[0]
            case "visible":
                return data[1]
            case _:
                raise GremlinError(f"Unknown role name {role}")

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return ActionPriorityListModel.roles
