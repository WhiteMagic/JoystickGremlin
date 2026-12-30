# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import pathlib

import pytest

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    HAT_DIRECTIONS,
    add_child_action,
    add_logical_input_with_action,
    click_and_validate,
    find_child_action,
    number_field_value,
    reload_action,
    set_number_field,
)

ACTION = "Virtual Button"


def test_axis_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", ACTION)
    slider = ui.find_item("virtualButtonRangeSlider", action)
    # The lower limit can't exceed the current upper limit.
    set_number_field(ui, ui.find_item("secondValueField", slider), 0.7)
    set_number_field(ui, ui.find_item("firstValueField", slider), 0.2)
    ui.select(ui.find_item("virtualButtonDirectionCombo", action), "Above")
    add_child_action(ui, action, "Actions", "Description")

    action = reload_action(ui, empty_profile, label, ACTION)
    slider = ui.find_item("virtualButtonRangeSlider", action)
    limits = [
        number_field_value(ui.find_item(field, slider))
        for field in ["firstValueField", "secondValueField"]
    ]
    assert limits == pytest.approx([0.2, 0.7])
    direction_combo = ui.find_item("virtualButtonDirectionCombo", action)
    assert direction_combo.property("currentText") == "Above"
    find_child_action(ui, action, "children", "Description")


def test_hat_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Hat", ACTION)
    for direction in ["north", "southWest"]:
        click_and_validate(ui, ui.find_item(f"hatDirectionButton_{direction}", action))

    action = reload_action(ui, empty_profile, label, ACTION)
    checked_directions = {
        direction
        for direction in HAT_DIRECTIONS
        if ui.find_item(f"hatDirectionButton_{direction}", action).property("checked")
    }
    assert checked_directions == {"north", "southWest"}
