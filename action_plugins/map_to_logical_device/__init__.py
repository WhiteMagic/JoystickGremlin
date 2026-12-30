# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import threading
import time
from typing import (
    TYPE_CHECKING,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
    event_handler,
    mode_manager,
    util,
)
from gremlin.base_classes import (
    AbstractActionData,
    AbstractFunctor,
    UserFeedback,
    Value,
)
from gremlin.error import GremlinError
from gremlin.logical_device import LogicalDevice
from gremlin.profile import Library
from gremlin.signal import signal
from gremlin.types import (
    ActionProperty,
    AxisMode,
    Event,
    InputType,
    PropertyType,
)
from gremlin.ui.action_model import (
    ActionModel,
    SequenceIndex,
)
from gremlin.ui.device import (
    InputIdentifier,
    reuse_or_replace_identifier,
)

if TYPE_CHECKING:
    from gremlin.ui.profile import ActionSequenceModel


class MapToLogicalDeviceFunctor(AbstractFunctor):
    SCALING_MULTIPLIER = 1 / 1000.0
    THREAD_SLEEP_DURATION_S = 0.01

    def __init__(self, instance: MapToLogicalDeviceData) -> None:
        super().__init__(instance)
        self._logical = LogicalDevice()
        self._event_listener = event_handler.EventListener()

        self.thread_running = False
        self.should_stop_thread = False
        self.thread_last_update = time.time()
        self.thread = None
        self.axis_delta_value = 0.0
        self.axis_value = 0.0

    @override
    def __call__(
        self,
        event: Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        inverted = self._is_inverted_button()
        if not self._should_execute(value, inverted):
            return False
        input = self._logical[
            LogicalDevice.Input.Identifier(
                self.data.logical_input_type, self.data.logical_input_id
            )
        ]

        # Determine correct event values and update the logical device's
        # internal state.
        is_pressed = None
        input_value = None
        raw_value = value.raw
        if input.type == InputType.JoystickAxis:
            if self.data.axis_mode == AxisMode.Absolute:
                input_value = value.current
                input.update(input_value)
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
                # Don't emit an event in relative mode.
                return False

        elif input.type == InputType.JoystickButton:
            is_pressed = value.current
            if inverted:
                is_pressed = not is_pressed
            # A release can reach an output that is already off, nothing changes then.
            if input.is_pressed == is_pressed:
                return self._requires_paired_event(value, inverted)
            input.update(is_pressed)
        elif input.type == InputType.JoystickHat:
            input_value = value.current
            # A centre can reach a hat that is already centred, nothing changes then.
            if input.direction == input_value:
                return self._requires_paired_event(value)
            input.update(input_value)
            # A foreign hat's raw value keeps the physical direction, not the output's.
            raw_value = input_value

        # Emit an event with the LogicalDevice guid and the rest of the
        # system will then take care of executing it.
        self._event_listener.joystick_event.emit(
            Event(
                event_type=input.type,
                identifier=input.id,
                device_guid=self._logical.device_guid,
                mode=mode_manager.ModeManager().current.name,
                value=input_value,
                is_pressed=is_pressed,
                raw_value=raw_value,
            )
        )
        return self._requires_paired_event(value, inverted)

    @override
    def waiting_for_event(self) -> bool:
        # An inverted output left on by a release waits for the next press.
        if not self._is_inverted_button():
            return False
        identifier = LogicalDevice.Input.Identifier(
            self.data.logical_input_type, self.data.logical_input_id
        )
        return self._logical.exists(identifier) and self._logical[identifier].is_pressed

    def _is_inverted_button(self) -> bool:
        """Returns whether the action drives a button with inverted activation.

        Returns:
            True if the logical output is a button and inverted
        """
        return (
            self.data.button_inverted
            and self.data.logical_input_type == InputType.JoystickButton
        )

    @override
    def reset(self) -> None:
        # Stop relative axis motion on reset.
        self.thread_running = False

    @override
    def teardown(self) -> None:
        self.thread_running = False
        util.join_thread(self.thread)

    def relative_axis_thread(self) -> None:
        input = self._logical[
            LogicalDevice.Input.Identifier(
                self.data.logical_input_type, self.data.logical_input_id
            )
        ]
        self.axis_value = input.value
        while self.thread_running:
            # If the value was changed from what we set it to in the last
            # iteration, terminate the thread
            change = input.value - self.axis_value
            if abs(change) > 0.0001:
                self.thread_running = False
                self.should_stop_thread = True
                return

            self.axis_value = util.clamp(
                self.axis_value + self.axis_delta_value, -1.0, 1.0
            )
            input.update(self.axis_value)
            self._event_listener.joystick_event.emit(
                Event(
                    event_type=input.type,
                    identifier=input.id,
                    device_guid=self._logical.device_guid,
                    mode=mode_manager.ModeManager().current.name,
                    value=self.axis_value,
                    raw_value=self.axis_value,
                )
            )

            if self.should_stop_thread and self.thread_last_update + 1.0 < time.time():
                self.thread_running = False
            time.sleep(self.THREAD_SLEEP_DURATION_S)


class MapToLogicalDeviceModel(ActionModel):
    logicalInputIdentifierChanged = QtCore.Signal()
    logicalInputTypeChanged = QtCore.Signal()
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
        self._logical_input_identifier: InputIdentifier | None = None
        signal.logicalDeviceModified.emit()

    def _qml_path_impl(self) -> str:
        return (
            "file:///"
            + QtCore.QFile(
                "core_plugins:map_to_logical_device/MapToLogicalDeviceAction.qml"
            ).fileName()
        )

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    def _get_logical_input_identifier(self) -> InputIdentifier:
        self._logical_input_identifier = reuse_or_replace_identifier(
            self._logical_input_identifier,
            LogicalDevice.device_guid,
            self._data.logical_input_type,
            self._data.logical_input_id,
            self,
        )
        return self._logical_input_identifier

    def _set_logical_input_identifier(self, identifier: InputIdentifier) -> None:
        if (
            identifier.device_guid != LogicalDevice.device_guid
            or identifier.input_type != self._data.logical_input_type
            or identifier.input_id != self._data.logical_input_id
        ):
            self._data.logical_input_id = identifier.input_id
            self._data.logical_input_type = identifier.input_type
            self.logicalInputIdentifierChanged.emit()
            self._notify_input_item_changed()

    def _get_logical_input_type(self) -> str:
        return InputType.to_string(self._data.logical_input_type)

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

    logicalInputIdentifier = QtCore.Property(
        InputIdentifier,
        fget=_get_logical_input_identifier,
        fset=_set_logical_input_identifier,
        notify=logicalInputIdentifierChanged,
    )
    logicalInputType = QtCore.Property(
        str, fget=_get_logical_input_type, notify=logicalInputIdentifierChanged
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


class MapToLogicalDeviceData(AbstractActionData):
    """Action propagating data to the logical device inputs."""

    version = 1
    name = "Map to Logical Device"
    tag = "map-to-logical-device"
    icon = "\uf6e7"

    functor = MapToLogicalDeviceFunctor
    model = MapToLogicalDeviceModel

    properties = (ActionProperty.ActivateOnBoth,)
    input_types = (
        InputType.JoystickAxis,
        InputType.JoystickButton,
        InputType.JoystickHat,
        InputType.Keyboard,
    )

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        super().__init__(behavior_type)

        # Select an initially valid logical input
        logical = LogicalDevice()
        input_type = (
            behavior_type
            if behavior_type != InputType.Keyboard
            else InputType.JoystickButton
        )
        try:
            logical_input = logical.inputs_of_type([input_type])[0]
        except (GremlinError, IndexError):
            logical.create(input_type)
            logical_input = logical.inputs_of_type([input_type])[0]

        # Model variables
        self.logical_input_id = logical_input.id
        self.logical_input_type = input_type
        self.axis_mode = AxisMode.Absolute
        self.axis_scaling = 1.0
        self.button_inverted = False

    @property
    @override
    def chip_label(self) -> str:
        return (
            f"Logical {InputType.to_letter(self.logical_input_type)}"
            f"{self.logical_input_id}"
        )

    @property
    @override
    def valid_behavior_types(self) -> tuple[InputType, ...]:
        return (self.logical_input_type,)

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)
        self.logical_input_id = util.read_property(
            node, "logical-input-id", PropertyType.Int
        )
        self.logical_input_type = util.read_property(
            node, "logical-input-type", PropertyType.InputType
        )
        if self.logical_input_type == InputType.JoystickAxis:
            self.axis_mode = util.read_property(
                node, "axis-mode", PropertyType.AxisMode
            )
            self.axis_scaling = util.read_property(
                node, "axis-scaling", PropertyType.Float
            )
        if self.logical_input_type == InputType.JoystickButton:
            self.button_inverted = util.read_property(
                node, "button-inverted", PropertyType.Bool
            )

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(MapToLogicalDeviceData.tag, self._id)
        node.append(
            util.create_property_node(
                "logical-input-id", self.logical_input_id, PropertyType.Int
            )
        )
        node.append(
            util.create_property_node(
                "logical-input-type", self.logical_input_type, PropertyType.InputType
            )
        )
        if self.logical_input_type == InputType.JoystickAxis:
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
        if self.logical_input_type == InputType.JoystickButton:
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
        raise GremlinError(f"{self.name}: has no containers")


create = MapToLogicalDeviceData
