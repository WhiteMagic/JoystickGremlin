# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import pathlib
from typing import cast

from gremlin.profile import InputItem
from gremlin.types import InputType
from gremlin.ui.backend import Backend
from test.application.fakes import STICK
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    find_new_sequence_divider,
    select_physical_input,
)


def test_new_sequence_is_created_below_pressed_button(
    ui: UiDriver, empty_profile: pathlib.Path
) -> None:
    select_physical_input(ui, STICK, InputType.JoystickButton, 1)
    ui.click(ui.find_item("newActionSequenceButton"))
    input_item = cast(
        "InputItem",
        Backend().profile.get_input_item(
            device_guid=STICK.device_guid.uuid,
            input_type=InputType.JoystickButton,
            input_id=1,
            mode="Default",
        ),
    )
    ui.wait_for_value(lambda: len(input_item.action_sequences), 1)
    (first,) = input_item.action_sequences
    ui.click(find_new_sequence_divider(ui, 0))
    ui.wait_for_value(lambda: len(input_item.action_sequences), 2)
    _, second = input_item.action_sequences

    ui.click(find_new_sequence_divider(ui, 0))
    ui.wait_for_value(lambda: len(input_item.action_sequences), 3)

    assert input_item.action_sequences[0] is first
    assert input_item.action_sequences[2] is second
