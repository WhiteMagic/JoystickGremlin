# SPDX-License-Identifier: GPL-3.0-only

import pathlib

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_logical_input_with_action,
    reload_action,
    set_description,
)


def test_description(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Description")
    set_description(ui, action, "left engine 2")

    action = reload_action(ui, empty_profile, label, "Description")
    assert ui.get_item_property("descriptionField", "text", action) == "left engine 2"
