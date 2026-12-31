# SPDX-License-Identifier: GPL-3.0-only

import uuid
from collections.abc import Callable

import pytest

from action_plugins.map_to_mouse import (
    MapToMouseData,
    MapToMouseFunctor,
    MapToMouseMode,
)
from gremlin.base_classes import AbstractActionData
from gremlin.profile import Library
from gremlin.sendinput import MouseMotionManager, Vector2
from gremlin.types import (
    HatDirection,
    InputType,
    MouseButton,
)
from test.unit.helpers import send_value

_MAP_TO_MOUSE_UUID = uuid.UUID("3f8c1d07-5b2a-4e61-9c84-06ad7e2b41f9")


def _create_axis_functor(direction: int) -> MapToMouseFunctor:
    """Returns a functor driving mouse motion from an axis."""
    action = MapToMouseData(InputType.JoystickAxis)
    action.direction = direction
    return MapToMouseFunctor(action)


def _create_hat_functor(speed: int = 100) -> MapToMouseFunctor:
    """Returns a functor driving hat motion at a constant speed."""
    action = MapToMouseData(InputType.JoystickHat)
    action.min_speed = speed
    action.max_speed = speed
    return MapToMouseFunctor(action)


def _ensure_single_source_and_get_velocity(manager: MouseMotionManager) -> Vector2:
    """Returns the velocity of the single registered contribution."""
    assert len(manager._sources) == 1
    return next(iter(manager._sources.values())).velocity(0.0)


def _sign(value: float) -> int:
    """Returns the sign of a value, treating tiny magnitudes as zero."""
    if abs(value) < 1e-6:
        return 0
    return 1 if value > 0 else -1


def test_reset_stops_axis_motion(mouse_motion_manager: MouseMotionManager) -> None:
    functor = _create_axis_functor(90)
    send_value(functor, InputType.JoystickAxis, 1.0)
    assert len(mouse_motion_manager._sources) == 1

    functor.reset()

    assert len(mouse_motion_manager._sources) == 0


def test_reset_keeps_hat_motion(mouse_motion_manager: MouseMotionManager) -> None:
    functor = _create_hat_functor()
    send_value(functor, InputType.JoystickHat, HatDirection.North)
    assert len(mouse_motion_manager._sources) == 1

    functor.reset()

    assert len(mouse_motion_manager._sources) == 1


@pytest.mark.parametrize(
    ("behavior", "mode"),
    [
        (InputType.JoystickButton, MapToMouseMode.Button),
        (InputType.JoystickAxis, MapToMouseMode.Motion),
        (InputType.JoystickHat, MapToMouseMode.Motion),
    ],
)
def test_ctor(behavior: InputType, mode: MapToMouseMode) -> None:
    action = MapToMouseData(behavior)

    assert action.mode == mode
    assert action.direction == 0
    assert action.min_speed == 50
    assert action.max_speed == 250
    assert action.time_to_max_speed == 1.0


def test_from_xml(load_action: Callable[[str, AbstractActionData], None]) -> None:
    action = MapToMouseData(InputType.JoystickAxis)
    load_action("action_map_to_mouse_simple.xml", action)

    assert action.id == _MAP_TO_MOUSE_UUID
    assert action.mode == MapToMouseMode.Motion
    assert action.direction == 90
    assert action.min_speed == 25
    assert action.max_speed == 175
    assert action.time_to_max_speed == 2.5


@pytest.mark.parametrize(
    ("mode", "settings"),
    [
        (MapToMouseMode.Button, {"button": MouseButton.Middle}),
        (
            MapToMouseMode.Motion,
            {
                "direction": 135,
                "min_speed": 25,
                "max_speed": 175,
                "time_to_max_speed": 2.5,
            },
        ),
    ],
    ids=["button", "motion"],
)
def test_roundtrip(mode: MapToMouseMode, settings: dict[str, object]) -> None:
    """Both modes serialize a different set of properties."""
    action = MapToMouseData(InputType.JoystickHat)
    action.mode = mode
    for name, value in settings.items():
        setattr(action, name, value)

    node = action.to_xml()
    assert node is not None
    restored = MapToMouseData(InputType.JoystickButton)
    restored.from_xml(node, Library())

    assert restored.behavior_type == InputType.JoystickHat
    assert restored.mode == mode
    assert {name: getattr(restored, name) for name in settings} == settings


@pytest.mark.parametrize(
    ("direction", "value", "expected_x", "expected_y"),
    [
        # 0 and 90 are legacy selectors for the screen axes, not headings
        (0, 0.5, 0, 1),
        (90, 0.5, 1, 0),
        (90, -0.5, -1, 0),
        # Anything else is treated as a compass heading
        (45, 0.5, 1, -1),
    ],
)
def test_axis_motion_direction(
    mouse_motion_manager: MouseMotionManager,
    direction: int,
    value: float,
    expected_x: int,
    expected_y: int,
) -> None:
    functor = _create_axis_functor(direction)

    send_value(functor, InputType.JoystickAxis, value)

    velocity = _ensure_single_source_and_get_velocity(mouse_motion_manager)
    assert _sign(velocity.x) == expected_x
    assert _sign(velocity.y) == expected_y


def test_axis_at_rest_removes_contribution(
    mouse_motion_manager: MouseMotionManager,
) -> None:
    """A centered axis must not keep moving the cursor at min_speed."""
    functor = _create_axis_functor(90)
    send_value(functor, InputType.JoystickAxis, 0.5)

    send_value(functor, InputType.JoystickAxis, 0.0)

    assert mouse_motion_manager._sources == {}


@pytest.mark.parametrize("residual", [5e-6, -5e-6, 5e-4, -5e-4])
def test_axis_values_below_threshold_remove_contribution(
    mouse_motion_manager: MouseMotionManager, residual: float
) -> None:
    functor = _create_axis_functor(90)
    send_value(functor, InputType.JoystickAxis, 0.5)

    send_value(functor, InputType.JoystickAxis, residual)

    assert mouse_motion_manager._sources == {}


def test_hat_north_east_is_unit_length(
    mouse_motion_manager: MouseMotionManager,
) -> None:
    """Hat coordinates are cartesian, screen coordinates grow downwards."""
    functor = _create_hat_functor()

    send_value(functor, InputType.JoystickHat, HatDirection.NorthEast)

    velocity = _ensure_single_source_and_get_velocity(mouse_motion_manager)
    assert velocity.magnitude() == pytest.approx(100.0)
    assert velocity.x == pytest.approx(70.7107, abs=1e-3)
    assert velocity.y == pytest.approx(-70.7107, abs=1e-3)


def test_hat_center_clears_contribution(
    mouse_motion_manager: MouseMotionManager,
) -> None:
    functor = _create_hat_functor()
    send_value(functor, InputType.JoystickHat, HatDirection.North)

    send_value(functor, InputType.JoystickHat, HatDirection.Center)

    assert mouse_motion_manager._sources == {}


def test_button_release_clears_contribution(
    mouse_motion_manager: MouseMotionManager,
) -> None:
    action = MapToMouseData(InputType.JoystickButton)
    action.mode = MapToMouseMode.Motion
    functor = MapToMouseFunctor(action)
    send_value(functor, InputType.JoystickButton, True)
    assert len(mouse_motion_manager._sources) == 1

    send_value(functor, InputType.JoystickButton, False)

    assert mouse_motion_manager._sources == {}


def test_distinct_actions_get_distinct_keys(
    mouse_motion_manager: MouseMotionManager,
) -> None:
    """Two actions on one input must not overwrite each other."""
    send_value(_create_axis_functor(90), InputType.JoystickAxis, 0.5)
    send_value(_create_axis_functor(0), InputType.JoystickAxis, 0.5)

    assert len(mouse_motion_manager._sources) == 2
