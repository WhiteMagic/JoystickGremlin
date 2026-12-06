# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import logging
import threading
import time
from typing import (
    TYPE_CHECKING,
    Self,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
    device_initialization,
    error,
    shared_state,
    signal,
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
    AxisMode,
    DataCreationMode,
    InputType,
    PropertyType,
)
from gremlin.ui.action_model import (
    ActionModel,
    SequenceIndex,
)
from vjoy.vjoy import VJoyProxy

if TYPE_CHECKING:
    import dill
    from gremlin.profile import Profile
    from gremlin.ui.profile import ActionSequenceModel


class MapToVjoyFunctor(AbstractFunctor):
    """Executes a map to vjoy action when called."""

    SCALING_MULTIPLIER = 1 / 1000.0
    THREAD_SLEEP_DURATION_S = 0.01

    def __init__(self, action: MapToVjoyData) -> None:
        super().__init__(action)

        self.thread_running = False
        self.should_stop_thread = False
        self.thread_last_update = time.time()
        self.thread = None
        self.axis_delta_value = 0.0
        self.axis_value = 0.0

    @override
    def __call__(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        is_inverted = self._is_inverted_button()
        if not self._should_execute(value, is_inverted):
            return False

        try:
            if self.data.vjoy_input_type == InputType.JoystickAxis:
                if self.data.axis_mode == AxisMode.Absolute:
                    VJoyProxy()[self.data.vjoy_device_id].axis(
                        self.data.vjoy_input_id
                    ).value = value.current
                else:
                    self.should_stop_thread = abs(event.value) < 0.05
                    self.axis_delta_value = value.current * (
                        self.data.axis_scaling * self.SCALING_MULTIPLIER
                    )
                    self.thread_last_update = time.time()
                    if self.thread_running is False:
                        if isinstance(self.thread, threading.Thread):
                            self.thread.join()
                        # Set before start so a teardown in between can't be undone.
                        self.thread_running = True
                        self.thread = threading.Thread(target=self.relative_axis_thread)
                        self.thread.start()

            elif self.data.vjoy_input_type in [
                InputType.JoystickButton,
                InputType.Keyboard,
            ]:
                is_pressed = value.current
                if is_inverted:
                    is_pressed = not is_pressed
                VJoyProxy()[self.data.vjoy_device_id].button(
                    self.data.vjoy_input_id
                ).is_pressed = is_pressed

            elif self.data.vjoy_input_type == InputType.JoystickHat:
                VJoyProxy()[self.data.vjoy_device_id].hat(
                    self.data.vjoy_input_id
                ).direction = value.current
        except error.VJoyError as e:
            logging.getLogger("event").error(
                f"Failed to execute {self.data.name} action due to vJoy error: {e}."
            )
            return False
        return self._requires_paired_event(value, is_inverted)

    @override
    def waiting_for_event(self) -> bool:
        # An inverted output left on by a release waits for the next press.
        if not self._is_inverted_button():
            return False
        try:
            return (
                VJoyProxy()[self.data.vjoy_device_id]
                .button(self.data.vjoy_input_id)
                .is_pressed
            )
        except error.VJoyError:
            return False

    def _is_inverted_button(self) -> bool:
        """Returns whether the action drives a button with inverted activation.

        Returns:
            True if the vJoy output is a button and inverted
        """
        return self.data.button_inverted and self.data.vjoy_input_type in [
            InputType.JoystickButton,
            InputType.Keyboard,
        ]

    @override
    def reset(self) -> None:
        # Stop relative axis motion on reset.
        self.thread_running = False

    @override
    def teardown(self) -> None:
        self.thread_running = False
        util.join_thread(self.thread)

    def relative_axis_thread(self) -> None:
        vjoy_dev = VJoyProxy()[self.data.vjoy_device_id]
        self.axis_value = vjoy_dev.axis(self.data.vjoy_input_id).value
        while self.thread_running:
            # Abort if the vJoy device is no longer valid
            if not vjoy_dev.is_owned():
                self.thread_running = False
                return

            try:
                # If the vjoy value has was changed from what we set it to
                # in the last iteration, terminate the thread
                change = vjoy_dev.axis(self.data.vjoy_input_id).value - self.axis_value
                if abs(change) > 0.0001:
                    self.thread_running = False
                    self.should_stop_thread = True
                    return

                self.axis_value = util.clamp(
                    self.axis_value + self.axis_delta_value, -1.0, 1.0
                )
                vjoy_dev.axis(self.data.vjoy_input_id).value = self.axis_value

                if (
                    self.should_stop_thread
                    and self.thread_last_update + 1.0 < time.time()
                ):
                    self.thread_running = False
                time.sleep(self.THREAD_SLEEP_DURATION_S)
            except error.VJoyError:
                self.thread_running = False


class MapToVjoyModel(ActionModel):
    # Signals emitted when properties change
    vjoyDeviceIdChanged = QtCore.Signal()
    vjoyInputIdChanged = QtCore.Signal()
    inputTypeChanged = QtCore.Signal()
    axisModeChanged = QtCore.Signal()
    axisScalingChanged = QtCore.Signal()
    buttonInvertedChanged = QtCore.Signal()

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
            + QtCore.QFile("core_plugins:map_to_vjoy/MapToVjoyAction.qml").fileName()
        )

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    def _get_vjoy_device_id(self) -> int:
        return self._data.vjoy_device_id

    def _set_vjoy_device_id(self, vjoy_device_id: int) -> None:
        if vjoy_device_id == self._data.vjoy_device_id:
            return
        self._data.vjoy_device_id = vjoy_device_id
        self.vjoyDeviceIdChanged.emit()
        signal.signal.inputItemChanged.emit(
            self._sequence_model.parent().enumeration_index
        )

    def _get_vjoy_input_id(self) -> int:
        return self._data.vjoy_input_id

    def _set_vjoy_input_id(self, vjoy_input_id: int) -> None:
        if vjoy_input_id == self._data.vjoy_input_id:
            return
        self._data.vjoy_input_id = vjoy_input_id
        self.vjoyInputIdChanged.emit()
        signal.signal.inputItemChanged.emit(
            self._sequence_model.parent().enumeration_index
        )

    def _get_vjoy_input_type(self) -> str:
        return InputType.to_string(self._data.vjoy_input_type)

    def _set_vjoy_input_type(self, input_type: str) -> None:
        input_type_tmp = InputType.to_enum(input_type)
        if input_type_tmp == self._data.vjoy_input_type:
            return
        self._data.vjoy_input_type = input_type_tmp
        self.inputTypeChanged.emit()
        signal.signal.inputItemChanged.emit(
            self._sequence_model.parent().enumeration_index
        )

    def _get_axis_mode(self) -> str:
        return AxisMode.to_string(self._data.axis_mode)

    def _set_axis_mode(self, axis_mode: str) -> None:
        axis_mode_tmp = AxisMode.to_enum(axis_mode)
        if axis_mode_tmp == self._data.axis_mode:
            return
        self._data.axis_mode = axis_mode_tmp
        self.axisModeChanged.emit()

    def _get_axis_scaling(self) -> float:
        return self._data.axis_scaling

    def _set_axis_scaling(self, axis_scaling: float) -> None:
        if axis_scaling == self._data.axis_scaling:
            return
        self._data.axis_scaling = axis_scaling
        self.axisScalingChanged.emit()

    def _get_button_inverted(self) -> bool:
        return self._data.button_inverted

    def _set_button_inverted(self, button_inverted: bool) -> None:
        if button_inverted == self._data.button_inverted:
            return
        self._data.button_inverted = button_inverted
        self.buttonInvertedChanged.emit()

    # Define properties
    vjoyDeviceId = QtCore.Property(
        int,
        fget=_get_vjoy_device_id,
        fset=_set_vjoy_device_id,
        notify=vjoyDeviceIdChanged,
    )
    vjoyInputId = QtCore.Property(
        int, fget=_get_vjoy_input_id, fset=_set_vjoy_input_id, notify=vjoyInputIdChanged
    )
    vjoyInputType = QtCore.Property(
        str,
        fget=_get_vjoy_input_type,
        fset=_set_vjoy_input_type,
        notify=inputTypeChanged,
    )
    axisMode = QtCore.Property(
        str, fget=_get_axis_mode, fset=_set_axis_mode, notify=axisModeChanged
    )
    axisScaling = QtCore.Property(
        float, fget=_get_axis_scaling, fset=_set_axis_scaling, notify=axisScalingChanged
    )
    buttonInverted = QtCore.Property(
        bool,
        fget=_get_button_inverted,
        fset=_set_button_inverted,
        notify=buttonInvertedChanged,
    )


class MapToVjoyData(AbstractActionData):
    """Action feeding a vJoy device."""

    DEFAULT_SCALING = 1.0

    version = 1
    name = "Map to vJoy"
    tag = "map-to-vjoy"
    icon = "\uf448"

    functor = MapToVjoyFunctor
    model = MapToVjoyModel

    properties = (ActionProperty.ActivateOnBoth,)
    input_types = (
        InputType.JoystickAxis,
        InputType.JoystickButton,
        InputType.JoystickHat,
        InputType.Keyboard,
    )

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        super().__init__(behavior_type)

        # Select an initially valid vJoy input
        devices = device_initialization.output_vjoy_devices()
        choice = util.first_available_input(devices, [behavior_type])
        if choice is not None:
            device, _, input_id = choice
            vjoy_id = device.vjoy_id
        else:
            # No suitable output, e.g. while loading a profile without vJoy
            # installed; the actual values come from the profile.
            vjoy_id = devices[0].vjoy_id if devices else 1
            input_id = 1

        # Model variables
        self.vjoy_device_id = vjoy_id
        self.vjoy_input_id = input_id
        self.vjoy_input_type = behavior_type
        self.axis_mode = AxisMode.Absolute
        self.axis_scaling = self.DEFAULT_SCALING
        self.button_inverted = False

    @property
    @override
    def chip_label(self) -> str:
        return (
            f"vJoy {self.vjoy_device_id} "
            f"{InputType.to_letter(self.vjoy_input_type)}{self.vjoy_input_id}"
        )

    @classmethod
    @override
    def create(
        cls, mode: DataCreationMode, behavior_type: InputType = InputType.JoystickButton
    ) -> Self:
        action = super().create(mode, behavior_type)
        profile = shared_state.current_profile
        if mode == DataCreationMode.Create and profile is not None:
            action._select_unused_vjoy_input(profile)
        return action

    @classmethod
    @override
    def can_create(cls) -> bool:
        return len(device_initialization.output_vjoy_devices()) > 0

    def _select_unused_vjoy_input(self, profile: Profile) -> None:
        """Selects the first vJoy input of this action's type not bound in the profile.

        Args:
            profile: profile whose bound actions determine used inputs
        """
        used_inputs = {
            (action.vjoy_device_id, action.vjoy_input_type, action.vjoy_input_id)
            for action in profile.assigned_actions_by_type(MapToVjoyData)
        }
        for device in device_initialization.output_vjoy_devices():
            for input_id in self._input_ids(device, self.vjoy_input_type):
                if (device.vjoy_id, self.vjoy_input_type, input_id) not in used_inputs:
                    self.vjoy_device_id = device.vjoy_id
                    self.vjoy_input_id = input_id
                    return

    @staticmethod
    def _input_ids(device: dill.DeviceSummary, input_type: InputType) -> list[int]:
        """Returns the ids of all inputs of the given type on the device.

        Args:
            device: vJoy device whose inputs to list
            input_type: type of the inputs to list

        Returns:
            Input ids in ascending order
        """
        match input_type:
            case InputType.JoystickAxis:
                return [device.axis_map[i].axis_index for i in range(device.axis_count)]
            case InputType.JoystickHat:
                return list(range(1, device.hat_count + 1))
            case _:
                return list(range(1, device.button_count + 1))

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)
        self.vjoy_device_id = util.read_property(
            node, "vjoy-device-id", PropertyType.Int
        )
        self.vjoy_input_id = util.read_property(node, "vjoy-input-id", PropertyType.Int)
        self.vjoy_input_type = util.read_property(
            node, "vjoy-input-type", PropertyType.InputType
        )
        if self.vjoy_input_type == InputType.JoystickAxis:
            self.axis_mode = util.read_property(
                node, "axis-mode", PropertyType.AxisMode
            )
            self.axis_scaling = util.read_property(
                node, "axis-scaling", PropertyType.Float
            )
        if self.vjoy_input_type == InputType.JoystickButton:
            self.button_inverted = util.read_property(
                node, "button-inverted", PropertyType.Bool
            )

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(MapToVjoyData.tag, self._id)
        node.append(
            util.create_property_node(
                "vjoy-device-id", self.vjoy_device_id, PropertyType.Int
            )
        )
        node.append(
            util.create_property_node(
                "vjoy-input-id", self.vjoy_input_id, PropertyType.Int
            )
        )
        node.append(
            util.create_property_node(
                "vjoy-input-type", self.vjoy_input_type, PropertyType.InputType
            )
        )
        if self.vjoy_input_type == InputType.JoystickAxis:
            node.append(
                util.create_property_node(
                    "axis-mode", self.axis_mode, PropertyType.AxisMode
                )
            )
            node.append(
                util.create_property_node(
                    "axis-scaling", self.axis_scaling, PropertyType.Float
                )
            )
        if self.vjoy_input_type == InputType.JoystickButton:
            node.append(
                util.create_property_node(
                    "button-inverted", self.button_inverted, PropertyType.Bool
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


create = MapToVjoyData
