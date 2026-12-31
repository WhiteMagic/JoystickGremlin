# SPDX-License-Identifier: GPL-3.0-only

import pathlib

import pytest
from PySide6 import QtQuick

from gremlin.logical_device import LogicalDevice
from gremlin.types import HatDirection
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    add_logical_input,
    gremlin_active,
    reload_action,
    select_logical_input,
    set_spin_box_value,
)
from test.logical_injector import LogicalInjector


def _add_mapping(
    ui: UiDriver, input_type_name: str
) -> tuple[str, str, QtQuick.QQuickItem]:
    """Maps a new logical input to another new one of the same input type."""
    source = add_logical_input(ui, input_type_name)
    target = add_logical_input(ui, input_type_name)
    select_logical_input(ui, source)
    action = add_action(ui, "Map to Logical Device")
    # The action starts out mapped to the first input of its type, the source.
    ui.select(ui.find_item("logicalDeviceCombo", action), target)
    return source, target, action


def _assert_target(ui: UiDriver, action: QtQuick.QQuickItem, target: str) -> None:
    assert ui.get_item_property("logicalDeviceCombo", "currentText", action) == target


def test_axis_absolute(
    ui: UiDriver, empty_profile: pathlib.Path, inject_logical: LogicalInjector
) -> None:
    source, target, _ = _add_mapping(ui, "Axis")

    action = reload_action(ui, empty_profile, source, "Map to Logical Device")
    _assert_target(ui, action, target)
    assert ui.get_item_property("absoluteModeRadio", "checked", action)

    with gremlin_active(ui):
        inject_logical.axis(source, 0.75)
        assert LogicalDevice()[target].value == pytest.approx(0.75)


def test_axis_relative(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    source, target, action = _add_mapping(ui, "Axis")
    ui.click(ui.find_item("relativeModeRadio", action))
    set_spin_box_value(ui, ui.find_item("axisScalingSpinBox", action), 2.5)

    action = reload_action(ui, empty_profile, source, "Map to Logical Device")
    _assert_target(ui, action, target)
    assert ui.get_item_property("relativeModeRadio", "checked", action)
    assert not ui.get_item_property("absoluteModeRadio", "checked", action)
    assert ui.get_item_property("axisScalingSpinBox", "value", action) == pytest.approx(
        2.5
    )


def test_button_remap(
    ui: UiDriver, empty_profile: pathlib.Path, inject_logical: LogicalInjector
) -> None:
    source, target, _ = _add_mapping(ui, "Button")

    action = reload_action(ui, empty_profile, source, "Map to Logical Device")
    _assert_target(ui, action, target)

    with gremlin_active(ui):
        inject_logical.button(source, True)
        assert LogicalDevice()[target].is_pressed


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
    source, _, action = _add_mapping(ui, "Button")
    ui.click(ui.find_item("invertActivationCheckBox", action))
    ui.click(ui.find_item(unchecked_activation, action))

    action = reload_action(ui, empty_profile, source, "Map to Logical Device")
    assert ui.get_item_property("invertActivationCheckBox", "checked", action)
    assert not ui.get_item_property(unchecked_activation, "checked", action)
    assert ui.get_item_property(checked_activation, "checked", action)


def test_hat_remap(
    ui: UiDriver, empty_profile: pathlib.Path, inject_logical: LogicalInjector
) -> None:
    source, target, _ = _add_mapping(ui, "Hat")

    action = reload_action(ui, empty_profile, source, "Map to Logical Device")
    _assert_target(ui, action, target)

    with gremlin_active(ui):
        inject_logical.hat(source, HatDirection.NorthEast)
        assert LogicalDevice()[target].direction == HatDirection.NorthEast
