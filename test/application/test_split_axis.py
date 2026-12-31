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
    label, action = add_logical_input_with_action(ui, "Axis", "Split Axis")
    set_spin_box_value(ui, ui.find_item("splitValueSpinBox", action), 0.3)
    action = add_child_action(ui, action, "Lower / left", "Description")
    action = add_child_action(ui, action, "Upper / right", "Description")

    action = reload_action(ui, empty_profile, label, "Split Axis")
    assert ui.get_item_property("splitValueSpinBox", "value", action) == pytest.approx(
        0.3
    )
    find_child_action(ui, action, "lower", "Description")
    find_child_action(ui, action, "upper", "Description")
