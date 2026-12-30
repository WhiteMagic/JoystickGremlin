# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

from collections.abc import Callable

import pytest

from action_plugins.condition import ConditionData
from action_plugins.condition.condition import CurrentInputCondition
from action_plugins.description import DescriptionData
from action_plugins.map_to_logical_device import MapToLogicalDeviceData
from action_plugins.map_to_mouse import MapToMouseData
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.root import (
    RootData,
    RootFunctor,
)
from action_plugins.run_command import (
    RunCommandData,
    RunCommandFunctor,
)
from action_plugins.tempo import TempoData
from action_plugins.virtual_button import VirtualButtonData
from gremlin.base_classes import (
    AbstractActionData,
    Value,
)
from gremlin.types import (
    ActionActivationMode,
    HatDirection,
    InputType,
    ModeType,
)


def _insert_children(
    parent: AbstractActionData, *children: AbstractActionData
) -> AbstractActionData:
    """Returns the parent after adding the children to its first container."""
    for child in children:
        parent.insert_action(child, parent._valid_selectors()[0])
    return parent


def _current_input_condition(behavior_type: InputType) -> ConditionData:
    """Returns a Condition comparing the current input as the given behavior."""
    current_input = CurrentInputCondition()
    current_input.set_input_type(behavior_type)
    action = ConditionData()
    action.conditions.append(current_input)
    return action


def _functor(activation_mode: ActionActivationMode) -> RunCommandFunctor:
    # Any leaf works, the checks only read the activation mode and the value.
    action = RunCommandData(InputType.JoystickButton)
    action.activation_mode = activation_mode
    return RunCommandFunctor(action)


@pytest.mark.parametrize(
    ("activation_mode", "inverted", "current", "mode_type", "runs"),
    [
        pytest.param(
            ActionActivationMode.Both,
            False,
            True,
            ModeType.Native,
            True,
            id="both_press",
        ),
        pytest.param(
            ActionActivationMode.Both,
            False,
            False,
            ModeType.Native,
            True,
            id="both_release",
        ),
        pytest.param(
            ActionActivationMode.Press,
            False,
            True,
            ModeType.Native,
            True,
            id="press_only",
        ),
        pytest.param(
            ActionActivationMode.Press,
            False,
            False,
            ModeType.Native,
            False,
            id="press_only_on_release",
        ),
        pytest.param(
            ActionActivationMode.Release,
            False,
            False,
            ModeType.Native,
            True,
            id="release_only",
        ),
        pytest.param(
            ActionActivationMode.Release,
            False,
            True,
            ModeType.Native,
            False,
            id="release_only_on_press",
        ),
        pytest.param(
            ActionActivationMode.Deactivated,
            False,
            True,
            ModeType.Native,
            False,
            id="deactivated",
        ),
        pytest.param(
            ActionActivationMode.Both,
            False,
            False,
            ModeType.Foreign,
            True,
            id="foreign_release",
        ),
        pytest.param(
            ActionActivationMode.Both,
            False,
            True,
            ModeType.Foreign,
            False,
            id="foreign_press",
        ),
        pytest.param(
            ActionActivationMode.Both,
            True,
            True,
            ModeType.Foreign,
            True,
            id="foreign_inverted_press",
        ),
        pytest.param(
            ActionActivationMode.Both,
            True,
            False,
            ModeType.Foreign,
            False,
            id="foreign_inverted_release",
        ),
        pytest.param(
            ActionActivationMode.Release,
            False,
            False,
            ModeType.Foreign,
            False,
            id="foreign_release_only",
        ),
        pytest.param(
            ActionActivationMode.Both,
            False,
            HatDirection.Center,
            ModeType.Foreign,
            True,
            id="foreign_hat_center",
        ),
        # 0.0 equals False, only the axis check keeps it from running.
        pytest.param(
            ActionActivationMode.Both,
            False,
            0.0,
            ModeType.Foreign,
            False,
            id="foreign_axis",
        ),
    ],
)
def test_should_execute(
    activation_mode: ActionActivationMode,
    inverted: bool,
    current: bool | float | HatDirection,
    mode_type: ModeType,
    runs: bool,
) -> None:
    functor = _functor(activation_mode)

    assert functor._should_execute(Value(current, mode_type), inverted) is runs


@pytest.mark.parametrize(
    ("activation_mode", "inverted", "current", "wants_next"),
    [
        pytest.param(ActionActivationMode.Both, False, True, True, id="press"),
        pytest.param(ActionActivationMode.Both, False, False, False, id="release"),
        pytest.param(ActionActivationMode.Press, False, True, False, id="not_both"),
        pytest.param(
            ActionActivationMode.Both, True, False, True, id="inverted_release"
        ),
        pytest.param(ActionActivationMode.Both, True, True, False, id="inverted_press"),
        pytest.param(
            ActionActivationMode.Both,
            False,
            HatDirection.North,
            True,
            id="hat_direction",
        ),
        pytest.param(
            ActionActivationMode.Both,
            False,
            HatDirection.Center,
            False,
            id="hat_center",
        ),
        pytest.param(ActionActivationMode.Both, False, 0.5, False, id="axis"),
    ],
)
def test_requires_paired_event(
    activation_mode: ActionActivationMode,
    inverted: bool,
    current: bool | float | HatDirection,
    wants_next: bool,
) -> None:
    functor = _functor(activation_mode)

    assert (
        functor._requires_paired_event(Value(current, ModeType.Native), inverted)
        is wants_next
    )


def test_functor_skips_invalid_child_on_build() -> None:
    unconfigured = RunCommandData(InputType.JoystickButton)
    configured = RunCommandData(InputType.JoystickButton)
    configured.executable = "cmd"
    root = RootData()
    root.insert_action(unconfigured, "children")
    root.insert_action(configured, "children")

    functor = RootFunctor(root)

    assert [child.data for child in functor.functors["children"]] == [configured]


# The actions are created by the test, as Map to vJoy needs the faked devices.
@pytest.mark.parametrize(
    ("create_action", "behavior_types"),
    [
        (lambda: MapToVjoyData(InputType.JoystickAxis), (InputType.JoystickAxis,)),
        (
            lambda: MapToLogicalDeviceData(InputType.JoystickAxis),
            (InputType.JoystickAxis,),
        ),
        (lambda: MapToMouseData(InputType.JoystickHat), (InputType.JoystickHat,)),
        (lambda: RootData(InputType.JoystickAxis), (InputType.JoystickAxis,)),
        (
            lambda: _current_input_condition(InputType.JoystickAxis),
            (InputType.JoystickAxis,),
        ),
        (
            lambda: _insert_children(
                ConditionData(),
                DescriptionData(),
                MapToVjoyData(InputType.JoystickAxis),
            ),
            (InputType.JoystickAxis,),
        ),
        (
            lambda: _insert_children(
                VirtualButtonData(InputType.JoystickAxis),
                MapToVjoyData(InputType.JoystickButton),
            ),
            (InputType.JoystickAxis,),
        ),
        (
            lambda: _insert_children(
                TempoData(),
                MapToVjoyData(InputType.JoystickButton),
                RootData(InputType.Keyboard),
            ),
            (InputType.JoystickButton, InputType.Keyboard),
        ),
    ],
    ids=[
        "vjoy-axis",
        "logical-axis",
        "mouse-hat",
        "root-axis",
        "condition-comparing-axis",
        "condition-holding-vjoy-axis",
        "virtual-button-holding-vjoy-button",
        "tempo-holding-button-and-keyboard",
    ],
)
def test_valid_subtree_behavior_types_follow_configuration_and_children(
    create_action: Callable[[], AbstractActionData],
    behavior_types: tuple[InputType, ...],
) -> None:
    assert create_action().valid_subtree_behavior_types == behavior_types
