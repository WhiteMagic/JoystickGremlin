# SPDX-License-Identifier: GPL-3.0-only

import functools
import pathlib

import pytest

from gremlin import keyboard
from test.application.fakes import KeyboardInjector
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_child_action,
    add_logical_input_with_action,
    find_action_list,
    find_child_action,
    get_action_order,
    record_inputs,
    reload_action,
    set_spin_box_value,
)


def test_settings(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Axis Delta")
    set_spin_box_value(ui, ui.find_item("thresholdSpinBox", action), 0.25)
    action = add_child_action(ui, action, "Positive change", "Description")
    action = add_child_action(ui, action, "Negative change", "Description")

    action = reload_action(ui, empty_profile, label, "Axis Delta")
    assert ui.get_item_property("thresholdSpinBox", "value", action) == pytest.approx(
        0.25
    )
    find_child_action(ui, action, "positive", "Description")
    find_child_action(ui, action, "negative", "Description")


def test_child_actions(
    ui: UiDriver, empty_profile: pathlib.Path, inject_keyboard: KeyboardInjector
) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Axis Delta")
    keys = {"positive": "a", "negative": "b"}
    for container, key_name in keys.items():
        action = add_child_action(
            ui, action, f"{container.title()} change", "Map to Keyboard"
        )
        child = find_child_action(ui, action, container, "Map to Keyboard")
        record_inputs(
            ui,
            ui.find_item("keyCombinationButton", child),
            functools.partial(inject_keyboard.tap, key_name),
        )

    action = reload_action(ui, empty_profile, label, "Axis Delta")
    for container, key_name in keys.items():
        assert get_action_order(ui, find_action_list(ui, container, action)) == [
            "Map to Keyboard"
        ]
        child = find_child_action(ui, action, container, "Map to Keyboard")
        assert (
            ui.get_item_property("keyCombinationButton", "text", child)
            == keyboard.key_from_name(key_name).name
        )
