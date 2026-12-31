# SPDX-License-Identifier: GPL-3.0-only

import pathlib

import pytest

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    add_child_action,
    add_logical_input,
    find_action,
    find_child_action,
    find_rebuilt_action,
    format_assigned_input,
    reload_action,
    rename_instance,
    select_logical_input,
    set_spin_box_value,
)


def test_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    first_label = add_logical_input(ui, "Axis")
    second_label = add_logical_input(ui, "Axis")

    select_logical_input(ui, first_label)
    action = add_action(ui, "Dual Axis Deadzone")
    rename_instance(ui, action, "stick")
    set_spin_box_value(ui, ui.find_item("innerDeadzoneSpinBox", action), 0.2)
    set_spin_box_value(ui, ui.find_item("outerDeadzoneSpinBox", action), 0.8)
    ui.click(ui.find_item("firstAxisButton", action))
    action = add_child_action(ui, action, "First axis actions", "Description")
    action = add_child_action(ui, action, "Second axis actions", "Description")

    # Each input creates its own instance, so the second selects the first's.
    select_logical_input(ui, second_label)
    action = add_action(ui, "Dual Axis Deadzone")
    ui.select(ui.find_item("instanceCombo", action), "stick")
    action = find_rebuilt_action(ui, "Dual Axis Deadzone", action)
    assert ui.get_item_property("instanceCombo", "currentText", action) == "stick"
    ui.click(ui.find_item("secondAxisButton", action))

    action = reload_action(ui, empty_profile, first_label, "Dual Axis Deadzone")
    assert ui.get_item_property("instanceCombo", "currentText", action) == "stick"
    assert ui.get_item_property(
        "innerDeadzoneSpinBox", "value", action
    ) == pytest.approx(0.2)
    assert ui.get_item_property(
        "outerDeadzoneSpinBox", "value", action
    ) == pytest.approx(0.8)
    assert ui.get_item_property(
        "firstAxisButton", "text", action
    ) == format_assigned_input(first_label)
    assert ui.get_item_property(
        "secondAxisButton", "text", action
    ) == format_assigned_input(second_label)
    find_child_action(ui, action, "first", "Description")
    find_child_action(ui, action, "second", "Description")

    select_logical_input(ui, second_label)
    action = find_action(ui, "Dual Axis Deadzone")
    assert ui.get_item_property("instanceCombo", "currentText", action) == "stick"
