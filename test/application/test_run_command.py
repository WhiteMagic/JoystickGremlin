# SPDX-License-Identifier: GPL-3.0-only

import pathlib

from test.application.fakes import (
    Outputs,
)
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_logical_input_with_action,
    gremlin_active,
    reload_action,
)
from test.logical_injector import LogicalInjector

EXECUTABLE = r"C:\Program Files\Tool\Run.exe"
ARGUMENTS = '--profile "My Profile.xml" -v'


def test_saved_settings_start_command(
    ui: UiDriver,
    empty_profile: pathlib.Path,
    inject_logical: LogicalInjector,
    outputs: Outputs,
) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Run Command")
    ui.type_text(ui.find_item("executableField", action), EXECUTABLE)
    ui.type_text(ui.find_item("argumentsField", action), ARGUMENTS)

    action = reload_action(ui, empty_profile, label, "Run Command")
    assert ui.get_item_property("executableField", "text", action) == EXECUTABLE
    assert ui.get_item_property("argumentsField", "text", action) == ARGUMENTS

    with gremlin_active(ui):
        inject_logical.button(label, True)
        outputs.start_detached.assert_called_once_with(
            EXECUTABLE, ["--profile", "My Profile.xml", "-v"]
        )
