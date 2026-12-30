# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import logging
import uuid
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    cast,
    override,
)

from PySide6 import QtCore

import dill
import gremlin.profile
import gremlin.ui.type_aliases as ta
from gremlin import (
    action_analysis,
    common,
    device_initialization,
    event_handler,
    shared_state,
    swap_devices,
    tree,
)
from gremlin.error import GremlinError
from gremlin.signal import signal
from gremlin.types import (
    ActionInsertionMode,
    DataInsertionMode,
    HatDirection,
    InputType,
)
from gremlin.ui.action_model import (
    ActionModel,
    SequenceIndex,
    get_action_by_id_if_insertable,
)
from gremlin.ui.input_item_notifier import notify_input_item_changed

if TYPE_CHECKING:
    from action_plugins.root import (
        RootData,
        RootModel,
    )
    from gremlin.base_classes import AbstractActionData


QML_IMPORT_NAME = "Gremlin.Profile"
QML_IMPORT_MAJOR_VERSION = 1


@ta.QmlElement
class HatDirectionModel(QtCore.QObject):
    """QML model representing the directions of a hat."""

    directionsChanged = QtCore.Signal()

    def __init__(self, directions: list[HatDirection], parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self.directions = directions

    def _get_hat_state(self, direction: HatDirection) -> bool:
        return direction in self.directions

    def _set_hat_state(self, direction: HatDirection, is_active: bool) -> None:
        if is_active:
            if direction not in self.directions:
                self.directions.append(direction)
                self.directionsChanged.emit()
        else:
            if direction in self.directions:
                index = self.directions.index(direction)
                del self.directions[index]
                self.directionsChanged.emit()

    hatNorth = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.North),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(
            cls, HatDirection.North, x
        ),
        notify=directionsChanged,
    )
    hatNorthEast = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.NorthEast),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(
            cls, HatDirection.NorthEast, x
        ),
        notify=directionsChanged,
    )
    hatEast = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.East),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(cls, HatDirection.East, x),
        notify=directionsChanged,
    )
    hatSouthEast = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.SouthEast),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(
            cls, HatDirection.SouthEast, x
        ),
        notify=directionsChanged,
    )
    hatSouth = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.South),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(
            cls, HatDirection.South, x
        ),
        notify=directionsChanged,
    )
    hatSouthWest = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.SouthWest),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(
            cls, HatDirection.SouthWest, x
        ),
        notify=directionsChanged,
    )
    hatWest = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.West),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(cls, HatDirection.West, x),
        notify=directionsChanged,
    )
    hatNorthWest = QtCore.Property(
        bool,
        fget=lambda cls: HatDirectionModel._get_hat_state(cls, HatDirection.NorthWest),
        fset=lambda cls, x: HatDirectionModel._set_hat_state(
            cls, HatDirection.NorthWest, x
        ),
        notify=directionsChanged,
    )


def _get_action_structure(action: AbstractActionData) -> tuple:
    """Returns the ids and containers of the action's subtree for change detection."""
    return (
        action.id,
        tuple(
            (
                selector,
                tuple(
                    _get_action_structure(child)
                    for child in action.get_actions(selector)[0]
                ),
            )
            for selector in action._valid_selectors()
        ),
    )


@ta.QmlElement
class ActionSequenceModel(QtCore.QObject):
    """Model representing an action sequence of an input item."""

    rootActionChanged = QtCore.Signal()
    userFeedbackChanged = QtCore.Signal()
    expansionChanged = QtCore.Signal(object)

    def __init__(
        self,
        input_item: gremlin.profile.InputItem,
        root_action: RootData,
        parent: ta.OQO = None,
    ) -> None:
        super().__init__(parent)

        self._input_item = input_item
        self._root_action = root_action

        # Rate limits user feedback updates while still delivering the final state.
        self._user_feedback_timer = QtCore.QTimer(self)
        self._user_feedback_timer.setSingleShot(True)
        self._user_feedback_timer.setInterval(100)
        self._user_feedback_timer.timeout.connect(self.userFeedbackChanged)
        signal.inputItemChanged.connect(self._check_user_feedback)
        signal.inputItemChanged.connect(self._update_occurrence_counts)
        signal.inputItemChanged.connect(self._sync_changed_structure)

        self._structure: tuple = ()
        self._occurrence_counts: dict[uuid.UUID, int] = {}
        self._action_models = {}
        self._index_lookup = {}
        self._child_lookup = {}
        self._container_index_lookup = {}
        self._create_action_models()

    def dispose(self) -> None:
        """Disconnects from global signals and disposes all action models."""
        signal.inputItemChanged.disconnect(self._check_user_feedback)
        signal.inputItemChanged.disconnect(self._update_occurrence_counts)
        signal.inputItemChanged.disconnect(self._sync_changed_structure)
        self._user_feedback_timer.stop()
        for model in self._action_models.values():
            model.dispose()

    def _create_action_models(self) -> None:
        # Disconnect stale models so they stop reacting to expansionChanged
        for model in self._action_models.values():
            model.dispose()
            model.deleteLater()

        # Reset storage
        self._structure = _get_action_structure(self._root_action)
        self._occurrence_counts = cast(
            gremlin.profile.Profile, shared_state.current_profile
        ).action_occurrence_counts()
        self._action_models = {}
        self._index_lookup = {}
        self._child_lookup = {}
        self._container_index_lookup = {}

        # Initialize action queue
        actions = [
            (self.root_action, None),
        ]
        parent_indices = [
            SequenceIndex(None, None, None),
        ]
        container_indices = [
            0,
        ]
        count = 0

        while len(actions) > 0:
            # Grab first item from the queue
            action, container = actions.pop(0)
            parent_index = parent_indices.pop(0)
            container_index = container_indices.pop(0)

            # Create model for the action and store it
            index = SequenceIndex(parent_index.index, container, count)
            model = action.model(action, self, index, parent_index, self)
            self._action_models[index] = model
            self._index_lookup[index.index] = index
            self._container_index_lookup[index] = container_index
            key = (index.parent_index, index.container_name)
            if key not in self._child_lookup:
                self._child_lookup[key] = []
            self._child_lookup[key].append(model)

            # Add all children to the list of items to process.
            c_actions, c_containers = action.get_actions()
            c_index = 0
            for i in range(len(c_actions)):
                actions.append((c_actions[i], c_containers[i]))
                parent_indices.append(index)
                if i > 0 and c_containers[i] != c_containers[i - 1]:
                    c_index = 0
                container_indices.append(c_index)
                c_index += 1

            count += 1

    def get_child_actions(
        self, index: SequenceIndex | int, container: str
    ) -> list[ActionModel]:
        if isinstance(index, int):
            index = self._index_lookup[index]
        return self._child_lookup.get((index.index, container), [])

    def has_child_actions(self, index: SequenceIndex | int) -> bool:
        """Returns whether the given action has children in any of its containers.

        Args:
            index: SequenceIndex corresponding to an action

        Returns:
            True if the specified action has children in any of its containers,
        """
        if isinstance(index, int):
            index = self._index_lookup[index]
        return any(
            actions
            for (parent_index, _container), actions in self._child_lookup.items()
            if parent_index == index.index
        )

    def get_action_model_by_sidx(self, sidx: int) -> ActionModel:
        if sidx not in self._index_lookup:
            raise GremlinError(f"No action with sequence index {sidx} exists")
        return self._action_models[self._index_lookup[sidx]]

    def get_parent_action(self, sidx: int) -> AbstractActionData:
        """Returns the action whose container holds the given action.

        Args:
            sidx: sequence index of the contained action
        """
        parent_index = self.get_action_model_by_sidx(sidx).parent_sequence_index
        return self.get_action_model_by_sidx(parent_index.index).action_data

    def get_action_container_index(self, index: SequenceIndex) -> int:
        """Returns the linear index into the container storing the action.

        Args:
            index: sequence index of the action

        Returns:
            Linear index into the container holding the action
        """
        return self._container_index_lookup[index]

    def sync_data(self) -> None:
        self._create_action_models()
        self.rootActionChanged.emit()

    def action_information(self, index: int) -> ActionModel:
        """Returns the action model corresponding to the given index.

        Args:
            index: sequence index of the action to return

        Returns:
            ActionModel corresponding to the given index
        """
        if index not in self._index_lookup:
            raise GremlinError(f"No action with provided index: {index}")
        return self._action_models[self._index_lookup[index]]._data

    def is_action_valid_for_move(self, source_idx: int, parent_idx: int) -> bool:
        """Returns whether the source action can be moved into the parent action.

        Args:
            source_idx: sequence index of the action to move
            parent_idx: sequence index of the action owning the target container

        Returns:
            True if the parent action can hold the source action, disregarding the
            place the source action is moved away from
        """
        parent_model = self.get_action_model_by_sidx(parent_idx)
        # Leverage action linking helpers as a move is the same as linking an action
        # and removing an existing link.
        return self._input_item.library.is_action_valid_for_insertion(
            self.get_action_model_by_sidx(source_idx).action_data,
            ActionInsertionMode.Link,
            InputType.to_enum(parent_model.actionBehavior),
            parent_model.action_data,
            self.get_parent_action(source_idx),
        )

    def move_action(
        self, source_idx: int, parent_idx: int, container: str, position: int
    ) -> None:
        """Moves the source action to a boundary within the target container.

        Position specified the insertion index, with standard list semantics.

        Args:
            source_idx: sequence index of the action to move
            parent_idx: sequence index of the action owning the target container
            container: name of the container to move the action into
            position: index within the target container to insert at
        """
        source_model = self.get_action_model_by_sidx(source_idx)
        parent_model = self.get_action_model_by_sidx(parent_idx)

        if not self.is_action_valid_for_move(source_idx, parent_idx):
            logging.getLogger("system").warning(
                f"Action {source_idx} cannot be moved into {parent_idx}"
            )
            # Refresh the action to restore the UI to the pre-drag state.
            self.rootActionChanged.emit()
            return

        parent_data = parent_model.action_data
        container_size = len(parent_data.get_actions(container)[0])
        if not 0 <= position <= container_size:
            raise GremlinError(
                f"Boundary index '{position}' is outside container "
                + f"'{container}' of action {parent_idx}"
            )

        source_index = source_model.sequence_index
        insert_at = position
        # A linked container can be shown under several sequence indices.
        if (
            self.get_parent_action(source_idx) is parent_data
            and source_index.container_name == container
        ):
            source_position = self.get_action_container_index(source_index)
            # The two boundaries either side of the action are where it already is.
            if source_position in (position, position - 1):
                # Notify without rebuilding, QML models are retained by the view is
                # refreshed.
                self.rootActionChanged.emit()
                return
            # Removing the source first shifts every later boundary down by one.
            if source_position < position:
                insert_at -= 1

        # Indices have been fully derived at this stage.
        self.remove_action(source_index, False)
        parent_data.insert_action(
            source_model.action_data,
            container,
            DataInsertionMode.Prepend,
            insert_at,
        )

        self._create_action_models()
        self.rootActionChanged.emit()

    def remove_action(
        self, action_index: int | SequenceIndex, perform_sync: bool = True
    ) -> None:
        """Removes the specified action from its parent.

        The provided action_index can be either a SequenceIndex instance or an
        integer corresponding to the unique index of the action.

        Args:
            action_index: index identifying the action to remove
            perform_sync: if True data will be resynchronized and a change
                event emitted
        """
        if isinstance(action_index, int):
            action_index = self._index_lookup[action_index]

        parent_data = self.get_action_model_by_sidx(
            action_index.parent_index
        ).action_data
        parent_data.remove_action(
            self.get_action_container_index(action_index), action_index.container_name
        )

        if perform_sync:
            self._create_action_models()
            self.rootActionChanged.emit()

    def replace_action(
        self, action_index: SequenceIndex, action: AbstractActionData
    ) -> list[gremlin.profile.InputItem]:
        """Replaces the specified action with another one without updating the models.

        Args:
            action_index: sequence index of the action to replace
            action: the action to put in its place

        Returns:
            Input items of the inputs that no longer use the replaced action in any mode
        """
        profile = cast(gremlin.profile.Profile, shared_state.current_profile)
        replaced_action = self.get_action_model_by_sidx(action_index.index).action_data

        previous_items = profile.input_items_using_action(replaced_action)
        self.append_action(action, action_index)
        self.remove_action(action_index, perform_sync=False)
        remaining_inputs = {
            (item.device_id, item.input_type, item.input_id)
            for item in profile.input_items_using_action(replaced_action)
        }
        return [
            item
            for item in previous_items
            if (item.device_id, item.input_type, item.input_id) not in remaining_inputs
        ]

    def append_action(
        self,
        action_data: AbstractActionData,
        target_index: SequenceIndex,
        container: str | None = None,
    ) -> None:
        """Appends the provided action data after the specified action.

        Args:
            action_data: data of the action to append
            target_index: sequence index of the action after which to insert
                the new action's data
        """
        # If the parent index of the target is None the target is the single
        # RootAction and thus should be used to insert into directly.
        if target_index.parent_index is None:
            data = self.get_action_model_by_sidx(target_index.index).action_data
            data.insert_action(action_data, "children", DataInsertionMode.Prepend, 0)
        elif container is None:
            parent_data = self.get_action_model_by_sidx(
                target_index.parent_index
            ).action_data
            parent_data.insert_action(
                action_data,
                target_index.container_name,
                DataInsertionMode.Append,
                self.get_action_container_index(target_index),
            )
        else:
            target_data = self.get_action_model_by_sidx(target_index.index).action_data
            target_data.insert_action(
                action_data, container, DataInsertionMode.Prepend, 0
            )

    def is_last_action_in_container(self, index: SequenceIndex) -> bool:
        """Returns whether the specified action is the last one in a container.

        Args:
            index: SequenceIndex corresponding to an action

        Returns:
            True if the specified action is the last one in its container, False
            otherwise.
        """
        indices = sorted(
            [
                self._container_index_lookup[m.sequence_index]
                for m in self.get_child_actions(
                    index.parent_index, index.container_name
                )
            ]
        )
        return self._container_index_lookup[index] >= indices[-1]

    @QtCore.Property(type=str, constant=True)
    def inputType(self) -> str:
        return InputType.to_string(self.input_type)

    @QtCore.Property(type=ActionModel, notify=rootActionChanged)
    def rootAction(self) -> RootModel:
        return self._action_models[self._index_lookup[0]]

    @QtCore.Property(type=list, notify=userFeedbackChanged)
    def userFeedback(self) -> list[dict]:
        data = action_analysis.action_sequence_feedback(
            self._root_action, self.input_type
        )
        return [
            {"type": entry.feedback_type.value, "message": entry.message}
            for entry in data
        ]

    @QtCore.Slot(object)
    def _check_user_feedback(self, input_item: gremlin.profile.InputItem) -> None:
        if input_item is self._input_item and not self._user_feedback_timer.isActive():
            self._user_feedback_timer.start()

    @QtCore.Slot(object)
    def _update_occurrence_counts(self, _input_item: gremlin.profile.InputItem) -> None:
        old_counts = self._occurrence_counts
        self._occurrence_counts = cast(
            gremlin.profile.Profile, shared_state.current_profile
        ).action_occurrence_counts()
        for model in self._action_models.values():
            if old_counts.get(model.actionData.id) != self._occurrence_counts.get(
                model.actionData.id
            ):
                model.occurrenceCountChanged.emit()

    @QtCore.Slot(object)
    def _sync_changed_structure(self, input_item: gremlin.profile.InputItem) -> None:
        """Rebuilds the action models if the action tree differs from theirs."""
        if (
            input_item is self._input_item
            and _get_action_structure(self._root_action) != self._structure
        ):
            self.sync_data()

    def occurrence_count(self, action_id: uuid.UUID) -> int:
        """Returns the number of container slots in the profile holding the action."""
        return self._occurrence_counts.get(action_id, 0)

    @property
    def root_action(self) -> RootData:
        return self._root_action

    @property
    def input_item(self) -> gremlin.profile.InputItem:
        return self._input_item

    @property
    def input_type(self) -> InputType:
        return self._root_action.input_type


@ta.QmlElement
class InputItemModel(QtCore.QAbstractListModel):
    """QML model class representing an InputItem instance and acting as a
    model to display the individual ActionSequenceModel instances.
    """

    # This fake single role and the roleName function are needed to have the
    # modelData property available in the QML delegate
    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"fake"),
    }

    sequencesChanged = QtCore.Signal()

    def __init__(
        self,
        input_item: gremlin.profile.InputItem,
        parent: ta.OQO = None,
    ) -> None:
        """Exposes the list of all action sequences to the UI.

        Args:
            input_item: Profile InputItem instance to expose
            parent: Widget to which this model is parented to
        """
        super().__init__(parent)

        self._input_item = input_item
        self._sequence_cache: dict[RootData, ActionSequenceModel] = {}

    @property
    def input_item(self) -> gremlin.profile.InputItem:
        return self._input_item

    def dispose(self) -> None:
        """Disposes all cached sequence models before this model is discarded."""
        for model in self._sequence_cache.values():
            model.dispose()
        self._sequence_cache.clear()

    @QtCore.Slot(int)
    def createActionSequenceAtIndex(self, index: int) -> None:
        """Creates a new, empty sequence at the given index.

        Args:
            index: position of the new sequence among this input's sequences
        """
        self.beginInsertRows(QtCore.QModelIndex(), index, index)
        self._input_item.create_action_sequence_at_index(index)
        self.endInsertRows()
        self.sequencesChanged.emit()
        notify_input_item_changed(self._input_item)

    @QtCore.Slot(str, str, result=bool)
    def isActionValidForInsertion(self, action_id: str, insertion_mode: str) -> bool:
        """Returns whether an existing action can start a new sequence of this input.

        Args:
            action_id: id of the library action to insert
            insertion_mode: "link" to insert the action itself, "copy" to insert a copy

        Returns:
            True if the action fits this input's type and, when linking, is not a
            sequence the input already uses
        """
        return (
            self._get_action_by_id_if_insertable(
                action_id, ActionInsertionMode[insertion_mode.capitalize()]
            )
            is not None
        )

    @QtCore.Slot(str, str, int)
    def createActionSequenceFromExistingActionAtIndex(
        self, action_id: str, insertion_mode: str, index: int
    ) -> None:
        """Creates a new sequence holding an existing action or a copy of it.

        Linking an action sequence adds the sequence itself to the input.

        Args:
            action_id: id of the library action to insert
            insertion_mode: "link" to insert the action itself, "copy" to insert a copy
            index: position of the new sequence among this input's sequences
        """
        action_insertion_mode = ActionInsertionMode[insertion_mode.capitalize()]
        action = self._get_action_by_id_if_insertable(action_id, action_insertion_mode)
        if action is None:
            logging.getLogger("system").warning(
                f"Action {action_id} cannot start a sequence of {self._input_item}"
            )
            return

        self.beginInsertRows(QtCore.QModelIndex(), index, index)
        # Link to the root action itself to capture the entire action sequence.
        if action_insertion_mode == ActionInsertionMode.Link and action.tag == "root":
            self._input_item.link_action_sequence_at_index(
                cast("RootData", action), index
            )
        # Link or copy actions as they are into a new root action, copying the
        # description of the original data.
        else:
            root_action = self._input_item.create_action_sequence_at_index(index)
            if action.tag == "root" and (
                description := cast("RootData", action).description
            ):
                root_action.action_label = description
            self._input_item.library.insert_action_into_container(
                action,
                action_insertion_mode,
                root_action,
                "children",
                0,
            )
        self.endInsertRows()
        self.sequencesChanged.emit()
        notify_input_item_changed(self._input_item)

    def _get_action_by_id_if_insertable(
        self, action_id: str, insertion_mode: ActionInsertionMode
    ) -> AbstractActionData | None:
        action = get_action_by_id_if_insertable(
            self._input_item.library,
            action_id,
            insertion_mode,
            cast(InputType, self._input_item.input_type),
            None,
        )
        # The sequences of an input are identified by their Root, which only occurs once
        # per input item.
        if (
            insertion_mode == ActionInsertionMode.Link
            and action in self._input_item.action_sequences
        ):
            return None
        return action

    @QtCore.Slot(ActionSequenceModel)
    def deleteActionSequence(self, sequence: ActionSequenceModel) -> None:
        try:
            index = self._input_item.action_sequences.index(sequence.root_action)
            self.beginRemoveRows(QtCore.QModelIndex(), index, index)
            self._input_item.remove_action_sequence(sequence.root_action)
            self.endRemoveRows()
            cast(gremlin.profile.Profile, shared_state.current_profile).remove_unused(
                sequence.root_action
            )
            cached = self._sequence_cache.pop(sequence.root_action, None)
            if cached is not None:
                cached.dispose()
                cached.deleteLater()
            self.sequencesChanged.emit()
            notify_input_item_changed(self._input_item)
        except ValueError:
            pass

    @QtCore.Property(list, notify=sequencesChanged)
    def sequences(self) -> list[ActionSequenceModel]:
        return [self.data(self.index(row, 0)) for row in range(self.rowCount())]

    @QtCore.Slot(str, str, bool)
    def dropAction(self, source: str, target: str, prepend: bool) -> None:
        """Handles dropping a sequence block to reorder it relative to its siblings.

        Args:
            source: identifier (root action id) of the sequence being dropped
            target: identifier of the sequence to insert after; unused when prepend
                is True
            prepend: True to move source to the very start of the list instead of
                after target
        """
        # Force a UI refresh without performing any model changes if source and target
        # are identical, i.e. an invalid drag&drop.
        if not prepend and source == target:
            signal.reloadCurrentInputItem.emit()
            return

        sequences = self._input_item.action_sequences
        try:
            source_id = uuid.UUID(source)
            target_id = None if prepend else uuid.UUID(target)
        except ValueError:
            logging.getLogger("system").error(
                f"Received malformed drag&drop identifiers: '{source}', '{target}'"
            )
            signal.reloadCurrentInputItem.emit()
            return

        source_index = next(
            (
                index
                for index, root_action in enumerate(sequences)
                if root_action.id == source_id
            ),
            None,
        )
        if source_index is None:
            signal.reloadCurrentInputItem.emit()
            return

        if target_id is None:
            insertion_index = 0
        else:
            target_index = next(
                (
                    index
                    for index, root_action in enumerate(sequences)
                    if root_action.id == target_id
                ),
                None,
            )
            if target_index is None:
                signal.reloadCurrentInputItem.emit()
                return
            # Removing the source shifts a target that sits behind it down by one.
            insertion_index = (
                target_index + 1 if target_index < source_index else target_index
            )

        sequences.insert(insertion_index, sequences.pop(source_index))

        signal.reloadCurrentInputItem.emit()
        notify_input_item_changed(self._input_item)

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._input_item.action_sequences)

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> ActionSequenceModel:
        root_action = self._input_item.action_sequences[index.row()]
        if root_action not in self._sequence_cache:
            self._sequence_cache[root_action] = ActionSequenceModel(
                self._input_item, root_action, parent=self
            )
        return self._sequence_cache[root_action]

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return InputItemModel.roles


@ta.QmlElement
class ModeListModel(QtCore.QAbstractListModel):
    """List containing model instances for each mode."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"parentName"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"depth"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._lookup: dict[str, tree.TreeNode] = {}
        self._names: list[str] = []
        self._reset()

        signal.profileChanged.connect(self._reset)
        signal.modesChanged.connect(self._reset)

    @QtCore.Slot()
    def _reset(self) -> None:
        self.beginResetModel()
        self._lookup = {}
        self._names = []
        for mode in shared_state.current_profile.modes.mode_list():
            self._names.append(mode.value)
            self._lookup[mode.value] = mode
        self._names = sorted(self._names)
        self.endResetModel()

    def rowCount(self, parent: ta.MI = QtCore.QModelIndex()) -> int:
        return len(self._lookup)

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | None:
        if role not in self.roleNames():
            raise GremlinError(f"Invalid role {role} in ModeListModel")

        node = self._lookup[self._names[index.row()]]
        match cast(str, self.roles.get(role, "")):
            case "name":
                return node.value
            case "parentName":
                return "" if node.parent is None else node.parent.value
            case "depth":
                return node.depth
            case _:
                return None

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles


@ta.QmlElement
class ModeHierarchyModel(QtCore.QObject):
    """Model exposing the mode hierarchy and allows managing it."""

    modesChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        signal.profileChanged.connect(self.modesChanged)

    @property
    def current_modes(self) -> gremlin.profile.ModeHierarchy:
        return shared_state.current_profile.modes

    @QtCore.Slot(str)
    def newMode(self, name: str) -> None:
        if not self.current_modes.mode_exists(name):
            self.current_modes.add_mode(name)
            self.modesChanged.emit()
            signal.modesChanged.emit()

    @QtCore.Slot(str, str)
    def renameMode(self, old_name: str, new_name: str) -> None:
        if old_name != new_name and new_name not in self.modeStringList():
            self.current_modes.rename_mode(old_name, new_name)
            signal.modeRenamed.emit(old_name, new_name)
            self.modesChanged.emit()
            signal.modesChanged.emit()

    @QtCore.Slot(str)
    def deleteMode(self, name: str) -> None:
        self.current_modes.delete_mode(name)
        self.modesChanged.emit()
        signal.modesChanged.emit()

    @QtCore.Slot(str, str)
    def setParent(self, mode_name: str, parent_name: str) -> None:
        node = self.current_modes.find_mode(mode_name)
        if parent_name != node.parent.value:
            self.current_modes.set_parent(mode_name, parent_name)
            self.modesChanged.emit()
            signal.modesChanged.emit()

    @QtCore.Slot(str, result=list)
    def validParents(self, name: str) -> list[dict[str, str]]:
        options = [{"value": ""}]
        for entry in self.current_modes.valid_parents(name):
            options.append({"value": entry})
        return options

    @QtCore.Slot(result=list)
    def modeStringList(self) -> list[str]:
        return self.current_modes.mode_names()


@ta.QmlElement
class LabelValueSelectionModel(QtCore.QAbstractListModel):
    """Generic class presenting an interface for use with Comboboxes."""

    selectionChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"value"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"bootstrap"),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(b"imageIcon"),
    }

    def __init__(
        self,
        labels: list[Any],
        values: list[str],
        bootstrap: list[str] = [],
        icons: list[str] = [],
        parent: ta.OQO = None,
    ) -> None:
        super().__init__(parent)

        assert len(values) == len(labels)

        self._labels = labels
        self._values = values
        self._bootstrap = bootstrap
        self._icons = icons
        self._current_index = 0

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._labels)

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str:
        if role not in self.roleNames():
            raise GremlinError(f"Invalid role {role} in LabelValueSelectionModel")

        row = index.row()
        match cast(str, self.roles.get(role, "")):
            case "label":
                return self._labels[row]
            case "value":
                return str(self._values[row])
            case "bootstrap":
                return "" if row >= len(self._bootstrap) else self._bootstrap[row]
            case "imageIcon":
                return "" if row >= len(self._icons) else self._icons[row]
            case _:
                return ""

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return LabelValueSelectionModel.roles

    def _get_current_value(self) -> str:
        return str(self._values[self._current_index])

    def _set_current_value(self, value_str: str) -> None:
        value = value_str
        try:
            index = self._values.index(value)
            if index != self._current_index:
                self._current_index = index
                self.selectionChanged.emit()
        except ValueError:
            logging.getLogger("system").error(
                f"LabelValueSelectionModel: Attempting to set invalid value {value_str}"
            )

    def _get_current_selection_index(self) -> int:
        return self._current_index

    currentValue = QtCore.Property(
        str, fget=_get_current_value, fset=_set_current_value, notify=selectionChanged
    )

    currentSelectionIndex = QtCore.Property(
        int, fget=_get_current_selection_index, notify=selectionChanged
    )


def reuse_or_replace_selection_model(
    current: LabelValueSelectionModel | None,
    labels: list[Any],
    values: list[str],
    parent: QtCore.QObject,
    bootstrap: list[str] = [],
) -> LabelValueSelectionModel:
    """Returns a selection model with the given entries, reusing current if it matches.

    Args:
        current: model handed out previously, if any
        labels: labels of the entries
        values: values of the entries
        parent: owner of a newly created model
        bootstrap: bootstrap icons of the entries

    Returns:
        Selection model holding the given entries.
    """
    # Reuse an existing matching model if possible, and if not ensure it's deleted.
    if current is not None:
        if (
            current._labels == labels
            and current._values == values
            and current._bootstrap == bootstrap
        ):
            return current
        current.deleteLater()

    # Keep the selection across a content change.
    model = LabelValueSelectionModel(labels, values, bootstrap=bootstrap, parent=parent)
    if current is not None and current._current_index < len(current._values):
        selected = current._values[current._current_index]
        if selected in values:
            model._current_index = values.index(selected)
    return model


@ta.QmlElement
class StartupModeModel(QtCore.QAbstractListModel):
    """Model representing the startup mode setting of the current profile."""

    selectionChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"value"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._profile = cast(gremlin.profile.Profile, shared_state.current_profile)
        self._valid_names = [
            "Use Heuristic",
            "Last Active",
        ] + self._profile.modes.mode_names()
        signal.profileChanged.connect(self._reset)
        signal.modesChanged.connect(self._reset)

    @QtCore.Slot()
    def _reset(self) -> None:
        self.beginResetModel()
        self._profile = cast(gremlin.profile.Profile, shared_state.current_profile)
        self._valid_names = [
            "Use Heuristic",
            "Last Active",
        ] + self._profile.modes.mode_names()
        self.endResetModel()
        self.selectionChanged.emit()

    @override
    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._valid_names)

    @override
    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid() or index.row() >= len(self._valid_names):
            return None

        match cast(str, self.roles[role]):
            case "label":
                return self._valid_names[index.row()]
            case "value":
                return index.row()

    @override
    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    def _get_current_selection_index(self) -> int:
        return self._valid_names.index(self._profile.settings.startup_mode)

    def _set_current_selection_index(self, index: int) -> None:
        if index != self._get_current_selection_index():
            self._profile.settings.startup_mode = self._valid_names[index]
            self.selectionChanged.emit()

    currentSelectionIndex = QtCore.Property(
        int,
        fget=_get_current_selection_index,
        fset=_set_current_selection_index,
        notify=selectionChanged,
    )


@ta.QmlElement
class VJoyInputOrOutputModel(QtCore.QAbstractListModel):
    """Model representign if a vJoy device is treated as input or output
    device."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"vid"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"isInput"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._profile = shared_state.current_profile
        self._vjoy_devices = device_initialization.vjoy_devices()
        signal.profileChanged.connect(self._reset)

    @QtCore.Slot()
    def _reset(self) -> None:
        self.beginResetModel()
        self._profile = shared_state.current_profile
        self._vjoy_devices = device_initialization.vjoy_devices()
        self.endResetModel()

    @override
    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._vjoy_devices)

    @override
    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid() or index.row() >= len(self._vjoy_devices):
            return None

        match cast(str, self.roles[role]):
            case "vid":
                return self._vjoy_devices[index.row()].vjoy_id
            case "isInput":
                vid = self._vjoy_devices[index.row()].vjoy_id
                return self._profile.settings.vjoy_as_input.get(vid, False)
            case _:
                return None

    @override
    def setData(
        self,
        index: ta.ModelIndex,
        value: Any,
        role: int = QtCore.Qt.ItemDataRole.EditRole,
    ) -> bool:
        match cast(str, self.roles[role]):
            case "isInput":
                vid = self._vjoy_devices[index.row()].vjoy_id
                self._profile.settings.vjoy_as_input[vid] = bool(value)
                signal.profileChanged.emit()
                event_handler.EventListener().device_change_event.emit()
                return True
            case _:
                return False

    @override
    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles


@ta.QmlElement
class OutputVJoyListModel(QtCore.QAbstractListModel):
    """Model representing the initial vJoy values of the current profile."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"vjoyId"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"initialValuesModel"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._profile = shared_state.current_profile
        self._vjoy_devices = self._output_devices()
        self._initial_values_models = self._create_initial_values_models()
        signal.profileChanged.connect(self._reset)

    @QtCore.Slot()
    def _reset(self) -> None:
        self.beginResetModel()
        self._profile = shared_state.current_profile
        self._vjoy_devices = self._output_devices()
        for model in self._initial_values_models:
            model.deleteLater()
        self._initial_values_models = self._create_initial_values_models()
        self.endResetModel()

    @override
    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._vjoy_devices)

    @override
    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid() or index.row() >= len(self._vjoy_devices):
            return None

        match cast(str, self.roles[role]):
            case "vjoyId":
                return self._vjoy_devices[index.row()].vjoy_id
            case "initialValuesModel":
                return self._initial_values_models[index.row()]

    @override
    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    def _output_devices(self) -> list[dill.DeviceSummary]:
        return [
            d
            for d in device_initialization.vjoy_devices()
            if self._profile.settings.vjoy_as_input.get(d.vjoy_id, False) is False
        ]

    def _create_initial_values_models(self) -> list[OutputVJoyInitialValuesModel]:
        return [
            OutputVJoyInitialValuesModel(device, self) for device in self._vjoy_devices
        ]


@ta.QmlElement
class OutputVJoyInitialValuesModel(QtCore.QAbstractListModel):
    """Model representing the initial vJoy values for a specific vJoy device."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"value"),
    }

    def __init__(self, device: dill.DeviceSummary, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._device = device
        self._profile = shared_state.current_profile

    @override
    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return self._device.axis_count

    @override
    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid() or index.row() >= self._device.axis_count:
            return None

        match cast(str, self.roles[role]):
            case "label":
                return common.input_to_ui_string(
                    InputType.JoystickAxis,
                    self._device.axis_map[index.row()].axis_index,
                )
            case "value":
                return self._profile.settings.get_initial_vjoy_axis_value(
                    self._device.vjoy_id, self._device.axis_map[index.row()].axis_index
                )

    @override
    def setData(
        self,
        index: ta.ModelIndex,
        value: Any,
        role: int = QtCore.Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid() or index.row() >= self._device.axis_count:
            return False

        match cast(str, self.roles[role]):
            case "value":
                self._profile.settings.set_initial_vjoy_axis_value(
                    self._device.vjoy_id,
                    self._device.axis_map[index.row()].axis_index,
                    value,
                )
                return True
            case _:
                return False

    @override
    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles


@ta.QmlElement
class ProfileSettingsModel(QtCore.QObject):
    """QML model exposing profile settings to the UI."""

    settingsChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._profile = shared_state.current_profile
        signal.profileChanged.connect(self._reset)

    @QtCore.Slot()
    def _reset(self) -> None:
        self._profile = shared_state.current_profile
        self.settingsChanged.emit()

    def _set_macro_default_delay(self, delay: float) -> None:
        if delay >= 0.0 and delay != self._profile.settings.macro_default_delay:
            self._profile.settings.macro_default_delay = delay
            self.settingsChanged.emit()

    macroDefaultDelay = QtCore.Property(
        float,
        fget=lambda self: self._profile.settings.macro_default_delay,
        fset=_set_macro_default_delay,
        notify=settingsChanged,
    )


@ta.QmlElement
class ProfileDeviceListModel(QtCore.QAbstractListModel):
    """Model listing devices with mapped inputs in the profile."""

    selectedIndexChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"nameAndActions"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"uuid"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._devices: list[swap_devices.ProfileDeviceInfo] = []
        self.update_model()
        event_handler.EventListener().device_change_event.connect(self.update_model)

    @QtCore.Slot()
    def update_model(self) -> None:
        """Updates the model if the connected devices change."""
        self.beginResetModel()
        self._devices = swap_devices.get_profile_devices(shared_state.current_profile)
        self.endResetModel()

    def rowCount(self, parent: ta.MI = QtCore.QModelIndex()) -> int:
        return len(self._devices)

    def data(
        self, index: ta.MI, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | None:
        if not index.isValid() or not (0 <= index.row() < len(self._devices)):
            return None

        device = self._devices[index.row()]
        match cast(str, self.roles[role]):
            case "name":
                return device.name
            case "nameAndActions":
                if device.name:
                    return f"{device.name} - {device.num_mapped_inputs} actions"
                else:
                    return f"{device.device_uuid} - {device.num_mapped_inputs} actions"
            case "uuid":
                return str(device.device_uuid)

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles
