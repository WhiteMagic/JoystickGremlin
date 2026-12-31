# SPDX-License-Identifier: GPL-3.0-only

import pathlib

import pytest

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_child_action,
    add_logical_input_with_action,
    find_child_action,
    reload_action,
    set_spin_box_value,
)


def test_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Double Tap")
    set_spin_box_value(ui, ui.find_item("thresholdSpinBox", action), 0.75)
    ui.click(ui.find_item("combinedRadio", action))
    action = add_child_action(ui, action, "Single tap", "Description")
    action = add_child_action(ui, action, "Double tap", "Description")

    action = reload_action(ui, empty_profile, label, "Double Tap")
    assert ui.get_item_property("thresholdSpinBox", "value", action) == pytest.approx(
        0.75
    )
    assert ui.get_item_property("combinedRadio", "checked", action)
    assert not ui.get_item_property("exclusiveRadio", "checked", action)
    find_child_action(ui, action, "single", "Description")
    find_child_action(ui, action, "double", "Description")
