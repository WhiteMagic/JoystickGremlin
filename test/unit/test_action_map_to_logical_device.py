# SPDX-License-Identifier: GPL-3.0-only

import uuid

import pytest

from action_plugins.map_to_logical_device import (
    MapToLogicalDeviceData,
    MapToLogicalDeviceFunctor,
)
from gremlin.base_classes import Value
from gremlin.logical_device import LogicalDevice
from gremlin.types import (
    Event,
    InputType,
    ModeType,
)

pytestmark = pytest.mark.usefixtures("reset_logical")


def test_foreign_press_turns_inverted_logical_button_off() -> None:
    action = MapToLogicalDeviceData(InputType.JoystickButton)
    action.button_inverted = True
    functor = MapToLogicalDeviceFunctor(action)
    button = LogicalDevice()[
        LogicalDevice.Input.Identifier(
            InputType.JoystickButton, action.logical_input_id
        )
    ]
    release = Event(
        event_type=InputType.JoystickButton,
        identifier=1,
        device_guid=uuid.uuid4(),
        mode="Default",
        is_pressed=False,
    )
    press = release.clone()
    press.is_pressed = True

    assert functor(release, Value(False, ModeType.Native))
    assert button.is_pressed
    assert not functor(press, Value(True, ModeType.Foreign))
    assert not button.is_pressed
