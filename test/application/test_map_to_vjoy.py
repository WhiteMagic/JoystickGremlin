# SPDX-License-Identifier: GPL-3.0-only

import pathlib

import pytest
from PySide6 import QtQuick

from gremlin import common
from gremlin.types import (
    HatDirection,
    InputType,
)
from test.application.fakes import (
    Outputs,
)
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_logical_input_with_action,
    gremlin_active,
    reload_action,
    select_vjoy_input,
    set_spin_box_value,
)
from test.logical_injector import LogicalInjector


def _assert_vjoy_input(
    ui: UiDriver, action: QtQuick.QQuickItem, input_type: InputType, input_id: int
) -> None:
    assert (
        ui.get_item_property("vjoyDeviceCombo", "currentText", action)
        == "vJoy Device 1"
    )
    assert ui.get_item_property(
        "vjoyInputCombo", "currentText", action
    ) == common.input_to_ui_string(input_type, input_id)


def test_axis_absolute(
    ui: UiDriver,
    empty_profile: pathlib.Path,
    inject_logical: LogicalInjector,
    outputs: Outputs,
) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Map to vJoy")
    select_vjoy_input(ui, action, InputType.JoystickAxis, 2)

    action = reload_action(ui, empty_profile, label, "Map to vJoy")
    _assert_vjoy_input(ui, action, InputType.JoystickAxis, 2)
    assert ui.get_item_property("absoluteModeRadio", "checked", action)

    with gremlin_active(ui):
        inject_logical.axis(label, 0.75)
        assert outputs.vjoy[1].axis(2).value == pytest.approx(0.75)


def test_axis_relative(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Map to vJoy")
    ui.click(ui.find_item("relativeModeRadio", action))
    set_spin_box_value(ui, ui.find_item("axisScalingSpinBox", action), 2.5)

    action = reload_action(ui, empty_profile, label, "Map to vJoy")
    assert ui.get_item_property("relativeModeRadio", "checked", action)
    assert not ui.get_item_property("absoluteModeRadio", "checked", action)
    assert ui.get_item_property("axisScalingSpinBox", "value", action) == pytest.approx(
        2.5
    )


def test_button_remap(
    ui: UiDriver,
    empty_profile: pathlib.Path,
    inject_logical: LogicalInjector,
    outputs: Outputs,
) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Map to vJoy")
    select_vjoy_input(ui, action, InputType.JoystickButton, 5)

    action = reload_action(ui, empty_profile, label, "Map to vJoy")
    _assert_vjoy_input(ui, action, InputType.JoystickButton, 5)

    with gremlin_active(ui):
        inject_logical.button(label, True)
        assert outputs.vjoy[1].button(5).is_pressed


@pytest.mark.parametrize(
    ("unchecked_activation", "checked_activation"),
    [
        ("activationPress", "activationRelease"),
        ("activationRelease", "activationPress"),
    ],
)
def test_button_settings(
    ui: UiDriver,
    empty_profile: pathlib.Path,
    unchecked_activation: str,
    checked_activation: str,
) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Map to vJoy")
    ui.click(ui.find_item("invertActivationCheckBox", action))
    ui.click(ui.find_item(unchecked_activation, action))

    action = reload_action(ui, empty_profile, label, "Map to vJoy")
    assert ui.get_item_property("invertActivationCheckBox", "checked", action)
    assert not ui.get_item_property(unchecked_activation, "checked", action)
    assert ui.get_item_property(checked_activation, "checked", action)


def test_hat_remap(
    ui: UiDriver,
    empty_profile: pathlib.Path,
    inject_logical: LogicalInjector,
    outputs: Outputs,
) -> None:
    label, action = add_logical_input_with_action(ui, "Hat", "Map to vJoy")
    select_vjoy_input(ui, action, InputType.JoystickHat, 2)

    action = reload_action(ui, empty_profile, label, "Map to vJoy")
    _assert_vjoy_input(ui, action, InputType.JoystickHat, 2)

    with gremlin_active(ui):
        inject_logical.hat(label, HatDirection.NorthEast)
        assert outputs.vjoy[1].hat(2).direction == HatDirection.NorthEast
