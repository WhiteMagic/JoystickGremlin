# SPDX-License-Identifier: GPL-3.0-only

import pathlib

import pytest

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_child_action,
    add_logical_input_with_action,
    find_child_action,
    get_checked_hat_directions,
    get_range_slider_values,
    reload_action,
    select_hat_directions,
    set_number_field_value,
)


def test_axis_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Virtual Button")
    slider = ui.find_item("virtualButtonRangeSlider", action)
    # The lower limit can't exceed the current upper limit.
    set_number_field_value(ui, ui.find_item("secondValueField", slider), 0.7)
    set_number_field_value(ui, ui.find_item("firstValueField", slider), 0.2)
    ui.select(ui.find_item("virtualButtonDirectionCombo", action), "Above")
    add_child_action(ui, action, "Actions", "Description")

    action = reload_action(ui, empty_profile, label, "Virtual Button")
    slider = ui.find_item("virtualButtonRangeSlider", action)
    assert get_range_slider_values(ui, slider) == pytest.approx([0.2, 0.7])
    direction = ui.get_item_property(
        "virtualButtonDirectionCombo", "currentText", action
    )
    assert direction == "Above"
    find_child_action(ui, action, "children", "Description")


def test_hat_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Hat", "Virtual Button")
    select_hat_directions(ui, action, {"north", "southWest"})

    action = reload_action(ui, empty_profile, label, "Virtual Button")
    assert get_checked_hat_directions(ui, action) == {"north", "southWest"}
