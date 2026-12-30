# SPDX-License-Identifier: GPL-3.0-only

import enum
from typing import (
    TYPE_CHECKING,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
    error,
    mode_manager,
    shared_state,
    types,
    util,
)
from gremlin.base_classes import (
    AbstractActionData,
    AbstractFunctor,
    UserFeedback,
    Value,
)
from gremlin.profile import Library
from gremlin.types import (
    ActionProperty,
    InputType,
    ModeType,
    PropertyType,
)
from gremlin.ui.action_model import (
    ActionModel,
    SequenceIndex,
)

if TYPE_CHECKING:
    from gremlin.ui.profile import ActionSequenceModel


class ChangeType(enum.Enum):
    Switch = 1
    Cycle = 2
    Previous = 3
    Unwind = 4
    Temporary = 5

    @staticmethod
    def lookup(value: str) -> ChangeType:
        match value:
            case "Switch":
                return ChangeType.Switch
            case "Cycle":
                return ChangeType.Cycle
            case "Previous":
                return ChangeType.Previous
            case "Unwind":
                return ChangeType.Unwind
            case "Temporary":
                return ChangeType.Temporary
            case _:
                return ChangeType.Switch


class ChangeModeFunctor(AbstractFunctor):
    """Executes a mode change action callback."""

    def __init__(self, action: ChangeModeData) -> None:
        super().__init__(action)

        self._mode_sequence = None
        if self.data.change_type == ChangeType.Cycle:
            self._mode_sequence = mode_manager.ModeSequence(self.data._target_modes)

    @override
    def __call__(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        if self.data.change_type == ChangeType.Temporary:
            return self._change_temporary(value)

        if not self._should_execute(value):
            return False

        mm = mode_manager.ModeManager()
        if self.data.change_type == ChangeType.Switch:
            mm.switch_to(mode_manager.Mode(self.data.target_modes[0], mm.current.name))
        elif self.data.change_type == ChangeType.Previous:
            mm.previous()
        elif self.data.change_type == ChangeType.Cycle:
            mm.cycle(self._mode_sequence)
        elif self.data.change_type == ChangeType.Unwind:
            mm.unwind()

        return self._requires_paired_event(value)

    def _change_temporary(self, value: Value) -> bool:
        """Enters the temporary mode on press and leaves it on release.

        A temporary change pairs press and release regardless of the checkboxes.

        Args:
            value: the input value to process

        Returns:
            True after entering the temporary mode, as the release has to leave it
        """
        mm = mode_manager.ModeManager()
        if value.current:
            # Entering is an activation, which only happens in the active mode.
            if value.mode_type != ModeType.Native:
                return False
            mm.switch_to(
                mode_manager.Mode(self.data.target_modes[0], mm.current.name, True)
            )
            return True

        # Only undo the transition this press made, not one made since.
        if mm.current.name == self.data._target_modes[0] and mm.current.is_temporary:
            mm.unwind()
        return False


class ChangeModeModel(ActionModel):
    _data: ChangeModeData

    modelChanged = QtCore.Signal()

    def __init__(
        self,
        data: AbstractActionData,
        sequence_model: ActionSequenceModel,
        action_index: SequenceIndex,
        parent_index: SequenceIndex,
        parent: QtCore.QObject,
    ) -> None:
        super().__init__(data, sequence_model, action_index, parent_index, parent)

    def _qml_path_impl(self) -> str:
        return (
            "file:///"
            + QtCore.QFile("core_plugins:change_mode/ChangeModeAction.qml").fileName()
        )

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    def _get_change_type(self) -> str:
        return self._data.change_type.name

    def _set_change_type(self, value: str) -> None:
        if value != self._data.change_type.name:
            self._data.change_type = ChangeType.lookup(value)
            self.modelChanged.emit()

    def _get_target_modes(self) -> list[str]:
        return self._data.target_modes

    def _set_target_modes(self, values: list[str]) -> None:
        if values != self._data.target_modes:
            self._data.target_modes = values
            self.modelChanged.emit()

    @QtCore.Slot()
    def addTargetMode(self) -> None:
        modes = self._data.target_modes
        modes.append(shared_state.get_current_profile().modes.first_mode)
        self._data.target_modes = modes
        self.modelChanged.emit()

    @QtCore.Slot(int)
    def deleteTargetMode(self, index: int) -> None:
        modes = self._data.target_modes
        if index >= len(modes):
            raise error.GremlinError(
                f"Attempting to remove mode at index {index} when only "
                f"{len(modes)} entries exist."
            )
        del modes[index]
        self._data.target_modes = modes
        self.modelChanged.emit()

    @QtCore.Slot(str, int)
    def setTargetMode(self, mode: str, index: int) -> None:
        modes = self._data.target_modes
        if index >= len(modes):
            raise error.GremlinError(
                f"Attempting to change the value of mode at index {index} "
                f"when only {len(modes)} entries exist."
            )
        if modes[index] != mode:
            modes[index] = mode
            self._data.target_modes = modes
            self.modelChanged.emit()

    changeType = QtCore.Property(
        str, fget=_get_change_type, fset=_set_change_type, notify=modelChanged
    )

    targetModes = QtCore.Property(
        list, fget=_get_target_modes, fset=_set_target_modes, notify=modelChanged
    )


class ChangeModeData(AbstractActionData):
    """Action permitting changing of modes."""

    version = 1
    name = "Change Mode"
    tag = "change-mode"
    icon = "\uf544"

    functor = ChangeModeFunctor
    model = ChangeModeModel

    properties = (ActionProperty.ActivateOnPress,)
    input_types = (
        InputType.JoystickButton,
        InputType.Keyboard,
    )

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        super().__init__(behavior_type)

        self._change_type = ChangeType.Switch
        self._target_modes = [shared_state.get_current_profile().modes.first_mode]

    @property
    def change_type(self) -> ChangeType:
        return self._change_type

    @change_type.setter
    def change_type(self, value: ChangeType) -> None:
        if value == self._change_type:
            return

        self._change_type = value
        match value:
            case ChangeType.Switch | ChangeType.Temporary:
                self._target_modes = [
                    shared_state.get_current_profile().modes.first_mode
                ]
            case ChangeType.Previous | ChangeType.Unwind | ChangeType.Cycle:
                self._target_modes = []

    @property
    def target_modes(self) -> list[str]:
        return self._target_modes

    @target_modes.setter
    def target_modes(self, value: list[str]) -> None:
        if len(value) > 0 and self._change_type in [
            ChangeType.Previous,
            ChangeType.Unwind,
        ]:
            raise error.GremlinError("Too many modes for change type")
        elif len(value) != 1 and self._change_type in [
            ChangeType.Switch,
            ChangeType.Temporary,
        ]:
            raise error.GremlinError("Incorrect number of modes for change type")

        self._target_modes = value

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)
        self._change_type = ChangeType.lookup(
            util.read_property(node, "change-type", PropertyType.String)
        )
        self._target_modes = []
        for entry in node.iter("target-mode"):
            self._target_modes.append(
                util.read_property(entry, "name", PropertyType.String)
            )

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(ChangeModeData.tag, self._id)
        node.append(
            util.create_property_node(
                "change-type", self._change_type.name, PropertyType.String
            )
        )
        for mode_name in self._target_modes:
            node.append(
                util.create_node_from_data(
                    "target-mode", [("name", mode_name, PropertyType.String)]
                )
            )
        return node

    @override
    def user_feedback(self) -> list[UserFeedback]:
        return []

    @override
    def _valid_selectors(self) -> list[str]:
        return []

    @override
    def _get_container(self, selector: str) -> list[AbstractActionData]:
        raise error.GremlinError(f"{self.name}: has no containers")


create = ChangeModeData
