# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import uuid
from enum import Enum
from typing import (
    TYPE_CHECKING,
    ClassVar,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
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
from gremlin.error import GremlinError
from gremlin.input_cache import Joystick
from gremlin.plugin_manager import PluginManager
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


class MergeOperation(Enum):
    """Represents the available merge operations."""

    Average = 0
    Minimum = 1
    Maximum = 2
    Sum = 3
    Bidirectional = 4
    MaximumDeflection = 5
    ClosestToCenter = 6

    @classmethod
    def to_string(cls, value: MergeOperation) -> str:
        lookup = {
            MergeOperation.Average: "average",
            MergeOperation.Minimum: "minimum",
            MergeOperation.Maximum: "maximum",
            MergeOperation.Sum: "sum",
            MergeOperation.Bidirectional: "bidirectional",
            MergeOperation.MaximumDeflection: "maximum-deflection",
            MergeOperation.ClosestToCenter: "closest-to-center",
        }

        res = lookup.get(value, None)
        if res is None:
            raise GremlinError(f"MergeOperation: invalid value in lookup '{value}'")
        return res

    @classmethod
    def to_enum(cls, value: str) -> MergeOperation:
        lookup = {
            "average": MergeOperation.Average,
            "minimum": MergeOperation.Minimum,
            "maximum": MergeOperation.Maximum,
            "sum": MergeOperation.Sum,
            "bidirectional": MergeOperation.Bidirectional,
            "maximum-deflection": MergeOperation.MaximumDeflection,
            "closest-to-center": MergeOperation.ClosestToCenter,
        }
        res = lookup.get(value.lower(), None)
        if res is None:
            raise GremlinError(
                f"MergeOperation: invalid value in lookup '{value.lower()}'"
            )
        return res

    @classmethod
    def to_display(cls, value: MergeOperation) -> str:
        lookup = {
            MergeOperation.Average: "Average",
            MergeOperation.Minimum: "Minimum",
            MergeOperation.Maximum: "Maximum",
            MergeOperation.Sum: "Sum",
            MergeOperation.Bidirectional: "Bidirectional",
            MergeOperation.MaximumDeflection: "Maximum Deflection",
            MergeOperation.ClosestToCenter: "Closest to Center",
        }

        res = lookup.get(value, None)
        if res is None:
            raise GremlinError(f"MergeOperation: invalid value in lookup '{value}'")
        return res

    @classmethod
    def from_display(cls, value: str) -> MergeOperation:
        for operation in cls:
            if cls.to_display(operation) == value:
                return operation
        raise GremlinError(f"MergeOperation: invalid display name '{value}'")


class MergeAxisFunctor(AbstractFunctor):
    def __init__(self, action: MergeAxisData) -> None:
        super().__init__(action)

    @override
    def __call__(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        joy = Joystick()
        axis1 = (
            joy[self.data.axis_in1.device_guid].axis(self.data.axis_in1.input_id).value
        )
        axis2 = (
            joy[self.data.axis_in2.device_guid].axis(self.data.axis_in2.input_id).value
        )

        value.current = MergeAxisFunctor.actions[self.data.operation](axis1, axis2)

        return self._process_event(self.functors["children"], event, value, properties)

    @staticmethod
    def _average(value1: float, value2: float) -> float:
        return (value2 + value1) / 2.0

    @staticmethod
    def _minimum(value1: float, value2: float) -> float:
        return min(value1, value2)

    @staticmethod
    def _maximum(value1: float, value2: float) -> float:
        return max(value1, value2)

    @staticmethod
    def _sum(value1: float, value2: float) -> float:
        return util.clamp(value1 + value2, -1.0, 1.0)

    @staticmethod
    def _bidirectional(value1: float, value2: float) -> float:
        """Merges two axes into one:
            - the 1st axis controls the lower half of the value range
            - the 2nd axis controls the upper half

        Allows full deflection either way if only one axis is used.
        Performs differential mixing if both are used.

        Use case example: merging two pedal axes into a single left/right axis.
        """
        return (value2 - value1) / 2.0

    @staticmethod
    def _maximum_deflection(value1: float, value2: float) -> float:
        """Uses the axis furthest from center (0.0); ties go to the 2nd axis."""
        return value1 if abs(value1) > abs(value2) else value2

    @staticmethod
    def _closest_to_center(value1: float, value2: float) -> float:
        """Uses the axis closest to center (0.0); ties go to the 2nd axis."""
        return value1 if abs(value1) < abs(value2) else value2

    actions: ClassVar[dict] = {
        MergeOperation.Average: _average,
        MergeOperation.Minimum: _minimum,
        MergeOperation.Maximum: _maximum,
        MergeOperation.Sum: _sum,
        MergeOperation.Bidirectional: _bidirectional,
        MergeOperation.MaximumDeflection: _maximum_deflection,
        MergeOperation.ClosestToCenter: _closest_to_center,
    }


class MergeAxisModel(ActionModel):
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

        self._operation_list: LabelValueSelectionModel | None = None
        self._merge_action_list: LabelValueSelectionModel | None = None

    def _qml_path_impl(self) -> str:
        return (
            "file:///"
            + QtCore.QFile("core_plugins:merge_axis/MergeAxisAction.qml").fileName()
        )

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    @QtCore.Property(LabelValueSelectionModel, notify=modelChanged)
    def operationList(self) -> LabelValueSelectionModel:
        """Returns the list of all valid operation names.

        Returns:
            List of valid operation names
        """
        operations = sorted(MergeOperation.to_display(e) for e in MergeOperation)
        self._operation_list = reuse_or_replace_selection_model(
            self._operation_list, operations, operations, self
        )
        return self._operation_list

    @QtCore.Property(LabelValueSelectionModel, notify=modelChanged)
    def mergeActionList(self) -> LabelValueSelectionModel:
        parent = self._sequence_model.get_parent_action(self.sequence_index.index)
        merge_actions = sorted(
            (
                action
                for action in self.library.actions_by_type(MergeAxisData)
                if not self.library.would_create_cycle(action, parent)
            ),
            key=lambda x: x.label,
        )

        self._merge_action_list = reuse_or_replace_selection_model(
            self._merge_action_list,
            [ma.label for ma in merge_actions],
            [str(ma.id) for ma in merge_actions],
            self,
        )
        self._merge_action_list.currentValue = str(self._data.id)
        return self._merge_action_list

    def _get_label(self) -> str:
        return self._data.label

    def _set_label(self, label: str) -> None:
        if label != self._data.label:
            self._data.label = label
            self.modelChanged.emit()

    def _get_merge_action(self) -> str:
        """Returns the UUID of the merge action being configured.

        Returns:
            string representation of an action UUID
        """
        return str(self._data.id)

    def _set_merge_action(self, uuid_str: str) -> None:
        """Sets the merge action to be configured..

        Args:
            uuid_str: string representation of an action UUID
        """
        # Do not process selecting the already active action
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
        if self._data.axis_in1 in unassigned_inputs:
            self._data.axis_in1 = InputIdentifier()
        if self._data.axis_in2 in unassigned_inputs:
            self._data.axis_in2 = InputIdentifier()

        self._sequence_model.sync_data()
        notify_input_items_using_action(parent)
        notify_input_items_using_action(self._data)

    def _get_axis(self, idx: int) -> InputIdentifier:
        return self._data.axis_in1 if idx == 1 else self._data.axis_in2

    def _set_axis(self, idx: int, value: InputIdentifier) -> None:
        # Store a copy, the UI replaces the instance it handed over.
        identifier = InputIdentifier(
            value.device_guid, value.input_type, value.input_id
        )
        if idx == 1:
            if identifier != self._data.axis_in1:
                self._data.axis_in1 = identifier
                self.modelChanged.emit()
        else:
            if identifier != self._data.axis_in2:
                self._data.axis_in2 = identifier
                self.modelChanged.emit()

    def _get_operation(self) -> str:
        return MergeOperation.to_display(self._data.operation)

    def _set_operation(self, value: str) -> None:
        operation = MergeOperation.from_display(value)
        if operation != self._data.operation:
            self._data.operation = operation
            self.modelChanged.emit()

    @QtCore.Slot()
    def newMergeAxis(self) -> None:
        action = MergeAxisData.create(
            DataCreationMode.Create, self._sequence_model.input_type
        )
        action.label = "New Merge Axis"

        self.library.add_action(action)
        self.modelChanged.emit()

    label = QtCore.Property(str, fget=_get_label, fset=_set_label, notify=modelChanged)

    mergeAction = QtCore.Property(
        str, fget=_get_merge_action, fset=_set_merge_action, notify=modelChanged
    )

    firstAxis = QtCore.Property(
        InputIdentifier,
        fget=lambda c: MergeAxisModel._get_axis(c, 1),
        fset=lambda c, x: MergeAxisModel._set_axis(c, 1, x),
        notify=modelChanged,
    )

    secondAxis = QtCore.Property(
        InputIdentifier,
        fget=lambda c: MergeAxisModel._get_axis(c, 2),
        fset=lambda c, x: MergeAxisModel._set_axis(c, 2, x),
        notify=modelChanged,
    )

    operation = QtCore.Property(
        str, fget=_get_operation, fset=_set_operation, notify=modelChanged
    )


class MergeAxisData(AbstractActionData):
    version = 1
    name = "Merge Axis"
    tag = "merge-axis"
    icon = "\uf85c"

    functor = MergeAxisFunctor
    model = MergeAxisModel

    properties = (
        ActionProperty.ReuseByDefault,
        ActionProperty.ActivateDisabled,
    )
    input_types = (InputType.JoystickAxis,)

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        super().__init__(behavior_type)

        self.label = self.name
        self.axis_in1 = InputIdentifier()
        self.axis_in2 = InputIdentifier()
        self.operation = MergeOperation.Average

        self.children = []

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)
        self.label = util.read_property(node, "label", PropertyType.String)
        for prefix, axis in [("axis1", self.axis_in1), ("axis2", self.axis_in2)]:
            if util.has_property(node, f"{prefix}-guid"):
                axis.input_type = InputType.JoystickAxis
                axis.device_guid = util.read_property(
                    node, f"{prefix}-guid", PropertyType.UUID
                )
                axis.input_id = util.read_property(
                    node, f"{prefix}-axis", [PropertyType.Int, PropertyType.UUID]
                )
        self.operation = MergeOperation.to_enum(
            util.read_property(node, "operation", PropertyType.String)
        )
        child_ids = util.read_action_ids(node.find("actions"))
        self.children = [library.get_action(aid) for aid in child_ids]

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(MergeAxisData.tag, self._id)
        entries = [["label", self.label, PropertyType.String]]
        for prefix, axis in [("axis1", self.axis_in1), ("axis2", self.axis_in2)]:
            if axis.isValid:
                entries.append([f"{prefix}-guid", axis.device_guid, PropertyType.UUID])
                entries.append(
                    [
                        f"{prefix}-axis",
                        axis.input_id,
                        [PropertyType.Int, PropertyType.UUID],
                    ]
                )
        entries.append(
            [
                "operation",
                MergeOperation.to_string(self.operation),
                PropertyType.String,
            ]
        )
        util.append_property_nodes(node, entries)
        node.append(
            util.create_action_ids("actions", [child.id for child in self.children])
        )
        return node

    @override
    def user_feedback(self) -> list[UserFeedback]:
        messages = []
        if not (self.axis_in1.isValid and self.axis_in2.isValid):
            messages.append(
                UserFeedback(
                    UserFeedback.FeedbackType.Error, "Both axes have to be assigned."
                )
            )
        return messages

    @override
    def swap_uuid(self, old_uuid: uuid.UUID, new_uuid: uuid.UUID) -> bool:
        performed_swap = False
        if self.axis_in1.device_guid == old_uuid:
            self.axis_in1.device_guid = new_uuid
            performed_swap = True
        if self.axis_in2.device_guid == old_uuid:
            self.axis_in2.device_guid = new_uuid
            performed_swap = True
        return performed_swap

    @classmethod
    @override
    def _do_create(
        cls, mode: DataCreationMode, behavior_type: InputType
    ) -> AbstractActionData:
        if mode == DataCreationMode.Reuse:
            all_actions = shared_state.current_profile.library.actions_by_type(
                PluginManager().get_class(MergeAxisData.name)
            )
            if len(all_actions) == 0:
                return cls.create(DataCreationMode.Create, behavior_type)
            else:
                return all_actions[0]

    @override
    def _valid_selectors(self) -> list[str]:
        return ["children"]

    @override
    def _get_container(self, selector: str) -> list[AbstractActionData]:
        if selector == "children":
            return self.children


create = MergeAxisData
