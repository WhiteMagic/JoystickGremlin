# SPDX-License-Identifier: GPL-3.0-only

import pathlib

from PySide6 import QtQuick

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    add_child_action,
    add_logical_input,
    add_logical_input_with_action,
    find_action,
    find_child_action,
    find_rebuilt_action,
    format_assigned_input,
    reload_action,
    rename_instance,
    select_logical_input,
)


def test_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    first_label = add_logical_input(ui, "Axis")
    second_label = add_logical_input(ui, "Axis")

    select_logical_input(ui, first_label)
    action = add_action(ui, "Merge Axis")
    rename_instance(ui, action, "pedals")
    ui.select(ui.find_item("mergeOperationCombo", action), "Maximum")
    ui.click(ui.find_item("firstAxisButton", action))
    action = add_child_action(ui, action, "Actions", "Description")

    # The second input reuses the existing instance.
    select_logical_input(ui, second_label)
    action = add_action(ui, "Merge Axis")
    assert ui.get_item_property("instanceCombo", "currentText", action) == "pedals"
    ui.click(ui.find_item("secondAxisButton", action))

    action = reload_action(ui, empty_profile, first_label, "Merge Axis")
    assert ui.get_item_property("instanceCombo", "currentText", action) == "pedals"
    assert (
        ui.get_item_property("mergeOperationCombo", "currentText", action) == "Maximum"
    )
    assert ui.get_item_property(
        "firstAxisButton", "text", action
    ) == format_assigned_input(first_label)
    assert ui.get_item_property(
        "secondAxisButton", "text", action
    ) == format_assigned_input(second_label)
    find_child_action(ui, action, "children", "Description")

    select_logical_input(ui, second_label)
    action = find_action(ui, "Merge Axis")
    assert ui.get_item_property("instanceCombo", "currentText", action) == "pedals"


def test_new_instance(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Merge Axis")
    # Sorts after the new instance, so a reset index shows the wrong instance.
    rename_instance(ui, action, "pedals")
    ui.click(ui.find_item("newInstanceButton", action))
    # The new instance is offered but not selected.
    assert ui.get_item_property("instanceCombo", "currentText", action) == "pedals"
    ui.select(ui.find_item("instanceCombo", action), "New Merge Axis")
    action = find_rebuilt_action(ui, "Merge Axis", action)
    assert (
        ui.get_item_property("instanceCombo", "currentText", action) == "New Merge Axis"
    )
    # Saving drops instances without both axes assigned.
    ui.click(ui.find_item("firstAxisButton", action))
    ui.click(ui.find_item("secondAxisButton", action))

    action = reload_action(ui, empty_profile, label, "Merge Axis")
    assert (
        ui.get_item_property("instanceCombo", "currentText", action) == "New Merge Axis"
    )


def test_instance_removed_on_save_is_not_offered(
    ui: UiDriver, empty_profile: pathlib.Path
) -> None:
    _, action = add_logical_input_with_action(ui, "Axis", "Merge Axis")
    ui.click(ui.find_item("newInstanceButton", action))
    combo = ui.find_item("instanceCombo", action)
    ui.wait_for_value(lambda: combo.property("count"), 2)

    # Saving removes the unused instance, as it has no axes assigned.
    ui.click(ui.find_item("saveProfileButton"))

    def shown_combo() -> QtQuick.QQuickItem:
        return ui.find_item("instanceCombo", find_action(ui, "Merge Axis"))

    ui.wait_for_value(lambda: shown_combo().property("count"), 1)
    assert shown_combo().property("currentText") == "Merge Axis"
