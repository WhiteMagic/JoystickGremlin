# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import logging
import uuid
from typing import (
    TYPE_CHECKING,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
    error,
    plugin_manager,
    types,
    util,
)
from gremlin.base_classes import (
    AbstractActionData,
    AbstractFunctor,
    UserFeedback,
    Value,
    reset_functor_tree,
)
from gremlin.profile import Library
from gremlin.signal import display_error
from gremlin.tree import TreeNode
from gremlin.types import (
    ActionProperty,
    ConditionType,
    HatDirection,
    InputType,
    LogicalOperator,
    ModeType,
    PropertyType,
)
from gremlin.ui.action_model import ActionModel

from . import condition as ca

if TYPE_CHECKING:
    from gremlin.ui.action_model import SequenceIndex
    from gremlin.ui.profile import ActionSequenceModel


QML_IMPORT_NAME = "Gremlin.ActionPlugins"
QML_IMPORT_MAJOR_VERSION = 1


class ConditionFunctor(AbstractFunctor):
    def __init__(self, action: ConditionModel) -> None:
        super().__init__(action)

        # Holds the functors executed by the last activation of this action and a flag.
        # This ensures a "release" event can be sent to the functors without knowing the
        # state of the condition at the activation time.
        self._functor_cache: tuple[list[AbstractFunctor], bool] = ([], False)

    @override
    def __call__(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        if value.mode_type == ModeType.Foreign:
            return self._process_foreign(event, value, properties)

        if not self._should_execute(value):
            return False

        match event.event_type:
            case InputType.JoystickAxis:
                return self._process_axis(event, value, properties)
            case (
                InputType.JoystickButton | InputType.Keyboard | InputType.VirtualButton
            ):
                return self._process_button(event, value, properties)
            case InputType.JoystickHat:
                return self._process_hat(event, value, properties)
        return False

    def _process_foreign(
        self, event: types.Event, value: Value, properties: list[ActionProperty]
    ) -> bool:
        """Lets go of what a native press started, without evaluating the condition.

        Args:
            event: the event to process
            value: the foreign value, a hat's is always centred
            properties: additional property information to pass to child functors

        Returns:
            True if any child still wants the next event of the input
        """
        # A foreign press only gets through to inverted outputs waiting for it.
        if value.current is True:
            self._process_event(self._all_children(), event, value, properties)
        else:
            self._process_event(self._functor_cache[0], event, value, properties)
            self._functor_cache = ([], False)
        return self.waiting_for_event()

    def _process_axis(
        self, event: types.Event, value: Value, properties: list[ActionProperty]
    ) -> bool:
        functors = self._select_functors(value)
        # When the condition state changed, reset the underlying functors to ensure
        # things can stop and reset properly.
        if functors != self._functor_cache[0]:
            for functor in self._functor_cache[0]:
                reset_functor_tree(functor)
        self._functor_cache = (functors, True)
        return self._process_event(
            self._select_functors(value), event, value, properties
        )

    def _process_button(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty],
    ) -> bool:
        # On press, remember the executed functors, the release has to clear them.
        if value.current:
            self._functor_cache = (self._select_functors(value), True)
            self._process_event(self._functor_cache[0], event, value, properties)
            return True

        # On release execute remembered functors, otherwise evaluate condition, then
        # clear the cache.
        self._process_event(
            self._functor_cache[0]
            if self._functor_cache[1]
            else self._select_functors(value),
            event,
            value,
            properties,
        )
        self._functor_cache = ([], False)
        return self.waiting_for_event()

    def _process_hat(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty],
    ) -> bool:
        # Hat center uses cached functors, if present, and resets the cache.
        if value.current == HatDirection.Center:
            self._process_event(
                self._functor_cache[0]
                if self._functor_cache[1]
                else self._select_functors(value),
                event,
                value,
                properties,
            )
            self._functor_cache = ([], False)
            return self.waiting_for_event()

        # If cached functors exist and differ from the ones the condition would
        # select now, send a center event to the cache functors first. Then run the
        # functors and cache them, the centre has to clear them.
        current_functors = self._select_functors(value)
        if self._functor_cache[0] != current_functors:
            center_event = event.clone()
            center_event.value = HatDirection.Center
            self._process_event(
                self._functor_cache[0],
                center_event,
                Value(HatDirection.Center, value.mode_type),
                properties,
            )

        self._functor_cache = (current_functors, True)
        self._process_event(self._functor_cache[0], event, value, properties)
        return True

    def _select_functors(self, value: Value) -> list[AbstractFunctor]:
        try:
            return (
                self.functors["true"]
                if self._condition_truth_state(value)
                else self.functors["false"]
            )
        except error.GremlinError as e:
            logging.getLogger("system").error(
                f"ConditionAction: Error executing condition - {e}"
            )
            return []

    def _condition_truth_state(self, value: Value) -> bool:
        """Returns the truth value of the condition.

        Args:
            value: value of the event being evaluated

        Returns:
            True if the condition evaluates to True, False otherwise
        """
        outcomes = [cond(value) for cond in self.data.conditions]
        match self.data.logical_operator:
            case LogicalOperator.All:
                return all(outcomes)
            case LogicalOperator.Any:
                return any(outcomes)
            case _:
                raise error.GremlinError(
                    "ConditionAction: Invalid logical operator present "
                    + f"{self.data.logical_operator}"
                )


class ConditionModel(ActionModel):
    logicalOperatorChanged = QtCore.Signal()
    conditionsChanged = QtCore.Signal()
    actionsChanged = QtCore.Signal()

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
            + QtCore.QFile("core_plugins:condition/ConditionAction.qml").fileName()
        )

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    @QtCore.Slot(int)
    def addCondition(self, condition: int) -> None:
        """Adds a new condition.

        Args:
            condition: Numerical value of the condition enum
        """
        condition_lookup = {
            ConditionType.CurrentInput: ca.CurrentInputCondition,
            ConditionType.Joystick: ca.JoystickCondition,
            ConditionType.Keyboard: ca.KeyboardCondition,
            ConditionType.LogicalDevice: ca.LogicalDeviceCondition,
            ConditionType.VJoy: ca.VJoyCondition,
        }

        condition_type = ConditionType(condition)
        if condition_type in condition_lookup:
            try:
                cond = condition_lookup[condition_type].create()
            except error.GremlinError as e:
                display_error(
                    "Unable to add the "
                    f"{ConditionType.to_display(condition_type)} condition.",
                    str(e),
                )
                return
            # If the condition is a CurrentInput one set the input type
            if condition_type == ConditionType.CurrentInput:
                cond.set_input_type(InputType.to_enum(self._action_behavior()))
            self._data.conditions.append(cond)
        self.conditionsChanged.emit()

    @QtCore.Slot(str, str)
    def addAction(self, action_name: str, branch: str) -> None:
        """Adds a new action to one of the two condition branches.

        Args:
            action_name: name of the action to add
            branch: which of the two branches to add the action two, valid
                options are [if, else]
        """
        action = plugin_manager.PluginManager().get_class(action_name)(
            self._action_tree
        )

        def predicate(node: TreeNode) -> bool:
            return bool(node.value and node.value.id == self.id)

        nodes = self._action_tree.root.nodes_matching(predicate)
        if len(nodes) != 1:
            raise error.GremlinError(f"Node with ID {self.id} has invalid state")
        nodes[0].add_child(TreeNode(action))
        if branch == "if":
            self._true_action_ids.append(action.id)
        elif branch == "else":
            self._false_action_ids.append(action.id)
        else:
            raise error.GremlinError(f"Invalid branch specification: {branch}")

        self.actionsChanged.emit()

    @QtCore.Slot(int)
    def removeCondition(self, index: int) -> None:
        if index >= len(self._data.conditions):
            raise error.GremlinError("Attempting to remove a non-existent condition.")

        del self._data.conditions[index]
        self.conditionsChanged.emit()

    @QtCore.Property(list, constant=True)
    def logicalOperators(self) -> list[dict[str, str]]:
        return [
            {"value": str(e.value), "text": LogicalOperator.to_display(e)}
            for e in LogicalOperator
        ]

    @QtCore.Property(list, constant=True)
    def conditionOperators(self) -> list[dict[str, str]]:
        return [
            {"value": str(e.value), "text": ConditionType.to_display(e)}
            for e in ConditionType
        ]

    @QtCore.Property(list, notify=conditionsChanged)
    def conditions(self) -> list[ca.AbstractCondition]:
        return self._data.conditions

    def _get_logical_operator(self) -> str:
        return str(self._data.logical_operator.value)

    def _set_logical_operator(self, value: str) -> None:
        try:
            operator = LogicalOperator(int(value))
            if operator == self._data.logical_operator:
                return
            self._data.logical_operator = operator
            self.logicalOperatorChanged.emit()
        except ValueError as e:
            logging.getLogger("system").error(
                f'Condition: Invalid logical operator value obtained: "{e}".'
            )

    logicalOperator = QtCore.Property(
        str,
        fget=_get_logical_operator,
        fset=_set_logical_operator,
        notify=logicalOperatorChanged,
    )


class ConditionData(AbstractActionData):
    version = 1
    name = "Condition"
    tag = "condition"
    icon = "\uf109"

    functor = ConditionFunctor
    model = ConditionModel

    properties = (ActionProperty.ActivateOnBoth,)
    input_types = (
        InputType.JoystickAxis,
        InputType.JoystickButton,
        InputType.JoystickHat,
        InputType.Keyboard,
    )

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        super().__init__(behavior_type)

        self.logical_operator = LogicalOperator.All
        self.true_actions = []
        self.false_actions = []
        self.conditions = []

    @property
    @override
    def valid_behavior_types(self) -> tuple[InputType, ...]:
        return tuple(
            behavior_type
            for behavior_type in self.input_types
            if all(
                condition.is_compatible_with_behavior(behavior_type)
                for condition in self.conditions
                if isinstance(condition, ca.CurrentInputCondition)
            )
        )

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)
        # Parse IF action ids
        true_ids = util.read_action_ids(node.find("true-actions"))
        self.true_actions = [library.get_action(aid) for aid in true_ids]
        # Parse ELSE action ids
        false_ids = util.read_action_ids(node.find("false-actions"))
        self.false_actions = [library.get_action(aid) for aid in false_ids]

        self.logical_operator = LogicalOperator.to_enum(
            util.read_property(node, "logical-operator", PropertyType.String)
        )

        self.conditions = []
        for entry in node.iter("condition"):
            condition_type = ConditionType.to_enum(
                util.read_property(entry, "condition-type", PropertyType.String)
            )
            cond_obj = None
            match condition_type:
                case ConditionType.CurrentInput:
                    cond_obj = ca.CurrentInputCondition()
                case ConditionType.Joystick:
                    cond_obj = ca.JoystickCondition()
                case ConditionType.Keyboard:
                    cond_obj = ca.KeyboardCondition()
                case ConditionType.LogicalDevice:
                    cond_obj = ca.LogicalDeviceCondition()
                case ConditionType.VJoy:
                    cond_obj = ca.VJoyCondition()
                case _:
                    logging.getLogger("system").error(
                        "ConditionAction: Unknown condition type "
                        f"{condition_type} encountered during XML parsing."
                    )
            if cond_obj is not None:
                cond_obj.from_xml(entry)
                self.conditions.append(cond_obj)

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(ConditionData.tag, self._id)
        node.append(
            util.create_property_node(
                "logical-operator",
                LogicalOperator.to_string(self.logical_operator),
                PropertyType.String,
            )
        )
        for condition in [cond for cond in self.conditions if cond.is_valid()]:
            node.append(condition.to_xml())
        node.append(
            util.create_action_ids(
                "true-actions", [action.id for action in self.true_actions]
            )
        )
        node.append(
            util.create_action_ids(
                "false-actions", [action.id for action in self.false_actions]
            )
        )

        return node

    @override
    def user_feedback(self) -> list[UserFeedback]:
        return []

    @override
    def _valid_selectors(self) -> list[str]:
        return ["true", "false"]

    @override
    def _get_container(self, selector: str) -> list[AbstractActionData]:
        match selector:
            case "true":
                return self.true_actions
            case "false":
                return self.false_actions
            case _:
                raise error.GremlinError(
                    f"{self.name}: has no container with name {selector}"
                )

    @override
    def swap_uuid(self, old_uuid: uuid.UUID, new_uuid: uuid.UUID) -> bool:
        performed_swap = False
        for condition in self.conditions:
            if condition.swap_uuid(old_uuid, new_uuid):
                performed_swap = True
        return performed_swap


create = ConditionData
