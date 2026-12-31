# SPDX-License-Identifier: GPL-3.0-only

import uuid
from collections.abc import Callable

import pytest

import action_plugins.condition.condition
from action_plugins import condition
from action_plugins.condition import (
    ConditionData,
    ConditionFunctor,
)
from action_plugins.description import DescriptionData
from gremlin.base_classes import Value
from gremlin.error import GremlinError
from gremlin.profile import Profile
from gremlin.types import (
    DataInsertionMode,
    HatDirection,
    InputType,
    ModeType,
)
from test.unit.helpers import FunctorRecorder, get_property_text, send_value

_CONDITION_ACTION_UUID = uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133609")
_INPUT_1_DEVICE_UUID = uuid.UUID("4DCB3090-97EC-11EB-8003-444553540000")
_INPUT_2_DEVICE_UUID = uuid.UUID("4DCB3090-97EC-11EB-8003-444553540024")


def _create_functor(
    behavior_type: InputType, truth: list[bool]
) -> tuple[ConditionFunctor, FunctorRecorder, FunctorRecorder]:
    functor = ConditionFunctor(ConditionData(behavior_type))
    true_branch = FunctorRecorder()
    false_branch = FunctorRecorder()
    functor.functors["true"] = [true_branch]
    functor.functors["false"] = [false_branch]
    functor._condition_truth_state = lambda value: truth[0]
    return functor, true_branch, false_branch


def test_from_xml(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("action_condition_simple.xml")

    a = p.library.get_action(_CONDITION_ACTION_UUID)

    assert len(a.conditions) == 1
    assert a.logical_operator == condition.LogicalOperator.All
    assert a.is_valid()

    assert len(a.conditions[0]._states) == 1

    cond = a.conditions[0]
    assert isinstance(cond, action_plugins.condition.condition.JoystickCondition)
    assert isinstance(cond._comparator, condition.comparator.PressedComparator)
    assert cond._states[0].input_type == InputType.JoystickButton
    assert not cond._comparator.is_pressed
    assert cond.is_valid()


def test_from_xml_complex(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("action_condition_complex.xml")

    a = p.library.get_action(_CONDITION_ACTION_UUID)

    # General information
    assert len(a.conditions) == 4
    assert a.logical_operator == condition.LogicalOperator.Any
    assert a.is_valid()

    # Input item data
    assert len(a.conditions[0]._states) == 2
    in1 = a.conditions[0]._states[0]
    assert in1.input_type == InputType.JoystickButton
    assert in1.input_id == 2
    assert in1.device_uuid == _INPUT_1_DEVICE_UUID
    in2 = a.conditions[0]._states[1]
    assert in2.input_type == InputType.JoystickButton
    assert in2.input_id == 42
    assert in2.device_uuid == _INPUT_2_DEVICE_UUID
    in3 = a.conditions[2]._states[0]
    assert in3.input_type == InputType.JoystickHat
    assert in3.input_id == 1
    assert in3.device_uuid == _INPUT_1_DEVICE_UUID
    in4 = a.conditions[3]._states[0]
    in4.scan_code = 42
    in4.is_extended = True

    # Condition data
    assert len(a.conditions[0]._states) == 2
    c1 = a.conditions[0]
    assert isinstance(c1, action_plugins.condition.condition.JoystickCondition)
    assert isinstance(c1._comparator, condition.comparator.PressedComparator)
    assert c1._states[0].input_type == InputType.JoystickButton
    assert not c1._comparator.is_pressed
    assert c1.is_valid()

    c2 = a.conditions[1]
    assert isinstance(c2, action_plugins.condition.condition.JoystickCondition)
    assert isinstance(c2._comparator, condition.comparator.RangeComparator)
    assert c2._states[0].input_type == InputType.JoystickAxis
    assert c2._comparator.lower == 0.2
    assert c2._comparator.upper == 0.9
    assert c2.is_valid()

    c3 = a.conditions[2]
    assert isinstance(c3, action_plugins.condition.condition.JoystickCondition)
    assert isinstance(c3._comparator, condition.comparator.DirectionComparator)
    assert c3._states[0].input_type == InputType.JoystickHat
    assert len(c3._comparator.directions) == 3
    assert c3._comparator.directions[0] == HatDirection.North
    assert c3._comparator.directions[1] == HatDirection.East
    assert c3._comparator.directions[2] == HatDirection.NorthEast

    c4 = a.conditions[3]
    assert isinstance(c4, action_plugins.condition.condition.KeyboardCondition)
    assert isinstance(c4._comparator, condition.comparator.PressedComparator)
    assert not c4._comparator.is_pressed


def test_to_xml() -> None:
    a = condition.ConditionData(InputType.JoystickButton)

    cond = action_plugins.condition.condition.JoystickCondition()
    state = action_plugins.condition.condition.JoystickCondition.State(
        _INPUT_1_DEVICE_UUID, InputType.JoystickButton, 37
    )
    cond._states = [state]
    cond._comparator = condition.comparator.PressedComparator(True)
    a.conditions.append(cond)

    node = a.to_xml()
    assert get_property_text(node, "logical-operator") == "all"
    assert get_property_text(node, "condition-type", "./condition") == "joystick"
    assert get_property_text(node, "input-type", "./condition/input") == "button"
    assert get_property_text(node, "is-pressed", "./condition/comparator") == "True"


def test_action_methods(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("action_condition_simple.xml")

    a = p.library.get_action(_CONDITION_ACTION_UUID)

    assert len(a.get_actions()[0]) == 3
    assert len(a.get_actions("true")[0]) == 2
    assert len(a.get_actions("false")[0]) == 1
    with pytest.raises(GremlinError):
        a.get_actions("invalid options")

    d1 = DescriptionData()
    d2 = DescriptionData()
    a.insert_action(d1, "false", DataInsertionMode.Prepend)
    a.insert_action(d2, "false", DataInsertionMode.Append, 0)
    assert len(a.get_actions("false")[0]) == 3
    assert a.get_actions("false")[0][0] == d1
    assert a.get_actions("false")[0][1] == d2

    a.remove_action(0, "false")
    assert len(a.get_actions("false")[0]) == 2
    assert a.get_actions("false")[0][0] == d2


def test_ctor() -> None:
    a = ConditionData(InputType.JoystickButton)

    assert len(a.conditions) == 0
    assert a.logical_operator == condition.LogicalOperator.All
    assert a.is_valid()


def test_pressed_comparator_default() -> None:
    assert condition.comparator.PressedComparator().is_pressed is True


def test_direction_comparator_default_not_shared() -> None:
    first = condition.comparator.DirectionComparator()
    second = condition.comparator.DirectionComparator()
    first.directions.append(HatDirection.North)
    assert second.directions == []


def test_swap_uuid(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("action_condition_complex.xml")

    a = p.library.get_action(_CONDITION_ACTION_UUID)
    new_device_uuid = uuid.uuid4()
    a.swap_uuid(_INPUT_1_DEVICE_UUID, new_device_uuid)
    assert a.conditions[0]._states[0].device_uuid == new_device_uuid
    assert a.conditions[0]._states[1].device_uuid == _INPUT_2_DEVICE_UUID
    assert a.conditions[1]._states[0].device_uuid == new_device_uuid
    assert a.conditions[2]._states[0].device_uuid == new_device_uuid


def test_condition_false_for_disconnected_device(
    load_profile: Callable[[str], Profile],
) -> None:
    p = load_profile("action_condition_simple.xml")
    cond = p.library.get_action(_CONDITION_ACTION_UUID).conditions[0]

    # Checks for a released button which for a missing device is always False.
    assert cond(Value(True, ModeType.Native)) is False


def test_functor_button_release_follows_press() -> None:
    truth = [True]
    functor, true_branch, false_branch = _create_functor(
        InputType.JoystickButton, truth
    )

    send_value(functor, InputType.JoystickButton, True)
    truth[0] = False
    send_value(functor, InputType.JoystickButton, False)
    assert true_branch.values == [True, False]
    assert false_branch.values == []

    send_value(functor, InputType.JoystickButton, True)
    truth[0] = True
    send_value(functor, InputType.JoystickButton, False)
    assert true_branch.values == [True, False]
    assert false_branch.values == [True, False]


def test_functor_virtual_button_release_follows_press() -> None:
    truth = [True]
    functor, true_branch, false_branch = _create_functor(
        InputType.JoystickButton, truth
    )

    send_value(functor, InputType.VirtualButton, True)
    truth[0] = False
    send_value(functor, InputType.VirtualButton, False)
    assert true_branch.values == [True, False]
    assert false_branch.values == []


def test_functor_button_release_without_press_evaluates() -> None:
    truth = [False]
    functor, true_branch, false_branch = _create_functor(
        InputType.JoystickButton, truth
    )

    send_value(functor, InputType.JoystickButton, False)
    assert true_branch.values == []
    assert false_branch.values == [False]


def test_functor_hat_branch_change_centres_old_branch() -> None:
    truth = [True]
    functor, true_branch, false_branch = _create_functor(InputType.JoystickHat, truth)

    send_value(functor, InputType.JoystickHat, HatDirection.North)
    truth[0] = False
    send_value(functor, InputType.JoystickHat, HatDirection.NorthEast)
    truth[0] = True
    send_value(functor, InputType.JoystickHat, HatDirection.Center)
    assert true_branch.values == [HatDirection.North, HatDirection.Center]
    assert false_branch.values == [HatDirection.NorthEast, HatDirection.Center]


def test_functor_axis_evaluates_every_event() -> None:
    truth = [True]
    functor, true_branch, false_branch = _create_functor(InputType.JoystickAxis, truth)

    send_value(functor, InputType.JoystickAxis, 0.5)
    truth[0] = False
    send_value(functor, InputType.JoystickAxis, 0.25)
    assert true_branch.values == [0.5]
    assert false_branch.values == [0.25]
    assert true_branch.reset_count == 1
    assert false_branch.reset_count == 0
