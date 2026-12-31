# SPDX-License-Identifier: GPL-3.0-only

import pathlib

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_child_action,
    add_logical_input_with_action,
    find_child_action,
    find_rebuilt_action,
    reload_action,
)


def test_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Hat", "Hat as Buttons")
    ui.click(ui.find_item("eightWayRadio", action))
    action = find_rebuilt_action(ui, "Hat as Buttons", action)
    # Only the 8 way mode has diagonal directions.
    action = add_child_action(ui, action, "North-East", "Description")

    action = reload_action(ui, empty_profile, label, "Hat as Buttons")
    assert ui.get_item_property("eightWayRadio", "checked", action)
    assert not ui.get_item_property("fourWayRadio", "checked", action)
    find_child_action(ui, action, "North-East", "Description")
