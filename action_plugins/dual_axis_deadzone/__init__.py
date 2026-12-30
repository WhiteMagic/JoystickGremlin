# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import collections
import copy
import logging
import math
import uuid
from typing import (
    TYPE_CHECKING,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
    types,
    util,
)
from gremlin.base_classes import (
    AbstractActionData,
    AbstractFunctor,
    UserFeedback,
    Value,
)
from gremlin.input_cache import Joystick
from gremlin.profile import Library
from gremlin.types import (
    ActionProperty,
    DataCreationMode,
    InputType,
    PropertyType,
)
from gremlin.ui.action_model import (
    ActionModel,
    SequenceIndex,
)
from gremlin.ui.device import InputIdentifier
from gremlin.ui.input_item_notifier import notify_input_items_using_action
from gremlin.ui.profile import (
    LabelValueSelectionModel,
    reuse_or_replace_selection_model,
)

if TYPE_CHECKING:
    from gremlin.ui.profile import ActionSequenceModel


Vector2 = collections.namedtuple("Vector2", ["x", "y"])


class DualAxisDeadzoneFunctor(AbstractFunctor):
    """Implements the function executed of the Description action at runtime."""

    def __init__(self, action: DualAxisDeadzoneData) -> None:
        super().__init__(action)

        self.joy = Joystick()

    @override
    def __call__(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        # Retrieve current joystick values
        x_value = (
            self.joy[self.data.axis1.device_guid].axis(self.data.axis1.input_id).value
        )
        y_value = (
            self.joy[self.data.axis2.device_guid].axis(self.data.axis2.input_id).value
        )

        # Apply the deadzones, a circular one around the center and a
        # rectangular around the outside.
        alpha = math.atan2(y_value, x_value)
        lower = Vector2(
            abs(math.cos(alpha) * self.data.inner_deadzone),
            abs(math.sin(alpha) * self.data.inner_deadzone),
        )
        upper = Vector2(self.data.outer_deadzone, self.data.outer_deadzone)

        try:
            px = max(0.0, min(1.0, (abs(x_value) - lower.x) / (upper.x - lower.x)))
            py = max(0.0, min(1.0, (abs(y_value) - lower.y) / (upper.y - lower.y)))

            # Create separate value instances and set their values before passing
            # everything on to the child functors. The event will not necessarily
            # corespond to the correct axis but that should be fine.
            value_x = copy.deepcopy(value)
            value_x.current = math.copysign(px, x_value)
            wants_next_x_event = self._process_event(
                self.functors["first"], event, value_x, properties
            )

            value_y = copy.deepcopy(value)
            value_y.current = math.copysign(py, y_value)
            wants_next_y_event = self._process_event(
                self.functors["second"], event, value_y, properties
            )
            return wants_next_x_event or wants_next_y_event
        except ZeroDivisionError:
            logging.getLogger("system").error(
                f"DualAxisDeadzone: ({self.data.label}) deadzone limits too "
                + "close to each other"
            )
            return False


class DualAxisDeadzoneModel(ActionModel):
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

        self._deadzone_action_list: LabelValueSelectionModel | None = None

    def _qml_path_impl(self) -> str:
        return (
            "file:///"
            + QtCore.QFile(
                "core_plugins:dual_axis_deadzone/DualAxisDeadzoneAction.qml"
            ).fileName()
        )

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    @QtCore.Slot()
    def newDeadzone(self) -> None:
        action = DualAxisDeadzoneData.create(
            DataCreationMode.Create, self._sequence_model.input_type
        )
        self.library.add_action(action)
        self.modelChanged.emit()

    @QtCore.Property(LabelValueSelectionModel, notify=modelChanged)
    def deadzoneActionList(self) -> LabelValueSelectionModel:
        parent = self._sequence_model.get_parent_action(self.sequence_index.index)
        deadzone_actions = sorted(
            (
                action
                for action in self.library.actions_by_type(DualAxisDeadzoneData)
                if not self.library.would_create_cycle(action, parent)
            ),
            key=lambda x: x.label,
        )

        self._deadzone_action_list = reuse_or_replace_selection_model(
            self._deadzone_action_list,
            [da.label for da in deadzone_actions],
            [str(da.id) for da in deadzone_actions],
            self,
        )
        self._deadzone_action_list.currentValue = str(self._data.id)
        return self._deadzone_action_list

    def _get_axis(self, idx: int) -> InputIdentifier:
        return self._data.axis1 if idx == 1 else self._data.axis2

    def _set_axis(self, idx: int, value: InputIdentifier) -> None:
        # Store a copy, the UI replaces the instance it handed over.
        identifier = InputIdentifier(
            value.device_guid, value.input_type, value.input_id
        )
        if idx == 1:
            if identifier != self._data.axis1:
                self._data.axis1 = identifier
                self.modelChanged.emit()
        else:
            if identifier != self._data.axis2:
                self._data.axis2 = identifier
                self.modelChanged.emit()

    def _get_deadzone(self) -> str:
        return str(self._data.id)

    def _set_deadzone(self, uuid_str: str) -> None:
        # Don't attempt to set the already set deadzone
        if util.parse_id_or_uuid(uuid_str) == self._data.id:
            return

        action = self.library.get_action(util.parse_id_or_uuid(uuid_str))
        parent = self._sequence_model.get_parent_action(self.sequence_index.index)
        if self.library.would_create_cycle(action, parent):
            # Puts the dropdown back to the current action.
            self.modelChanged.emit()
            return

        # Remove assignments of inputs that no longer use the deselected action
        unassigned_inputs = [
            InputIdentifier(item.device_id, item.input_type, item.input_id)
            for item in self._sequence_model.replace_action(self.sequence_index, action)
        ]
        if self._data.axis1 in unassigned_inputs:
            self._data.axis1 = InputIdentifier()
        if self._data.axis2 in unassigned_inputs:
            self._data.axis2 = InputIdentifier()

        self._sequence_model.sync_data()
        notify_input_items_using_action(parent)
        notify_input_items_using_action(self._data)

    @QtCore.Property(float, notify=modelChanged)
    def innerDeadzone(self) -> float:
        return self._data.inner_deadzone

    @innerDeadzone.setter
    def innerDeadzone(self, value: float) -> None:
        if value != self._data.inner_deadzone:
            if (self._data.outer_deadzone - value) > 0.01:
                self._data.inner_deadzone = value
            self.modelChanged.emit()

    @QtCore.Property(str, notify=modelChanged)
    def label(self) -> str:
        return self._data.label

    @label.setter
    def label(self, label: str) -> None:
        if label != self._data.label:
            self._data.label = label
            self.modelChanged.emit()

    @QtCore.Property(float, notify=modelChanged)
    def outerDeadzone(self) -> float:
        return self._data.outer_deadzone

    @outerDeadzone.setter
    def outerDeadzone(self, value: float) -> None:
        if value != self._data.outer_deadzone:
            if (value - self._data.inner_deadzone) > 0.01:
                self._data.outer_deadzone = value
            self.modelChanged.emit()

    axis1 = QtCore.Property(
        InputIdentifier,
        fget=lambda c: DualAxisDeadzoneModel._get_axis(c, 1),
        fset=lambda c, x: DualAxisDeadzoneModel._set_axis(c, 1, x),
        notify=modelChanged,
    )

    axis2 = QtCore.Property(
        InputIdentifier,
        fget=lambda c: DualAxisDeadzoneModel._get_axis(c, 2),
        fset=lambda c, x: DualAxisDeadzoneModel._set_axis(c, 2, x),
        notify=modelChanged,
    )

    deadzone = QtCore.Property(
        str, fget=_get_deadzone, fset=_set_deadzone, notify=modelChanged
    )


class DualAxisDeadzoneData(AbstractActionData):
    """Model of a description action."""

    version = 1
    name = "Dual Axis Deadzone"
    tag = "dual-axis-deadzone"
    icon = "\uf18c"

    functor = DualAxisDeadzoneFunctor
    model = DualAxisDeadzoneModel

    properties = (ActionProperty.ActivateDisabled,)
    input_types = (InputType.JoystickAxis,)

    def __init__(self, behavior_type: InputType = InputType.JoystickAxis) -> None:
        super().__init__(behavior_type)

        self.label = self.name
        self.inner_deadzone = 0.0
        self.outer_deadzone = 1.0
        self.axis1 = InputIdentifier()
        self.axis2 = InputIdentifier()

        self.output1_actions = []
        self.output2_actions = []

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)

        # Parse deadzone information
        self.label = util.read_property(node, "label", PropertyType.String)
        self.inner_deadzone = util.read_property(
            node, "inner-deadzone", PropertyType.Float
        )
        self.outer_deadzone = util.read_property(
            node, "outer-deadzone", PropertyType.Float
        )

        # Parse axes data
        for prefix, axis in [("axis1", self.axis1), ("axis2", self.axis2)]:
            if util.has_property(node, f"{prefix}-guid"):
                axis.input_type = InputType.JoystickAxis
                axis.device_guid = util.read_property(
                    node, f"{prefix}-guid", PropertyType.UUID
                )
                axis.input_id = util.read_property(
                    node, f"{prefix}-axis", [PropertyType.Int, PropertyType.UUID]
                )

        # Parse child actions
        output1_actions = util.read_action_ids(node.find("output1-actions"))
        self.output1_actions = [library.get_action(aid) for aid in output1_actions]
        output2_actions = util.read_action_ids(node.find("output2-actions"))
        self.output2_actions = [library.get_action(aid) for aid in output2_actions]

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(DualAxisDeadzoneData.tag, self._id)

        # Write axis and deadzone data
        entries = [
            ["label", self.label, PropertyType.String],
            ["inner-deadzone", self.inner_deadzone, PropertyType.Float],
            ["outer-deadzone", self.outer_deadzone, PropertyType.Float],
        ]
        for prefix, axis in [("axis1", self.axis1), ("axis2", self.axis2)]:
            if axis.isValid:
                entries.append([f"{prefix}-guid", axis.device_guid, PropertyType.UUID])
                entries.append(
                    [
                        f"{prefix}-axis",
                        axis.input_id,
                        [PropertyType.Int, PropertyType.UUID],
                    ]
                )
        util.append_property_nodes(node, entries)

        # Write action ids
        node.append(
            util.create_action_ids(
                "output1-actions", [action.id for action in self.output1_actions]
            )
        )
        node.append(
            util.create_action_ids(
                "output2-actions", [action.id for action in self.output2_actions]
            )
        )

        return node

    @override
    def user_feedback(self) -> list[UserFeedback]:
        messages = []
        if not (self.axis1.isValid and self.axis2.isValid):
            messages.append(
                UserFeedback(
                    UserFeedback.FeedbackType.Error, "Both axes must be assigned."
                )
            )
        if abs(self.outer_deadzone - self.inner_deadzone) < 0.01:
            messages.append(
                UserFeedback(
                    UserFeedback.FeedbackType.Error,
                    "Outer and inner deadzone are too close to each other.",
                )
            )
        return messages

    @override
    def _valid_selectors(self) -> list[str]:
        return ["first", "second"]

    @override
    def _get_container(self, selector: str) -> list[AbstractActionData]:
        if selector == "first":
            return self.output1_actions
        elif selector == "second":
            return self.output2_actions

    @override
    def swap_uuid(self, old_uuid: uuid.UUID, new_uuid: uuid.UUID) -> bool:
        performed_swap = False
        if self.axis1.device_guid == old_uuid:
            self.axis1.device_guid = new_uuid
            performed_swap = True
        if self.axis2.device_guid == old_uuid:
            self.axis2.device_guid = new_uuid
            performed_swap = True
        return performed_swap


create = DualAxisDeadzoneData
