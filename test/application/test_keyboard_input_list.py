# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import pathlib

from test.application.fakes import KeyboardInjector
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    add_keyboard_input,
    find_keyboard_input,
    select_keyboard_input,
)


def test_edited_key_row_updates_after_key_listed_before_it_is_added(
    ui: UiDriver, empty_profile: pathlib.Path, inject_keyboard: KeyboardInjector
) -> None:
    add_keyboard_input(ui, inject_keyboard, "b")
    # Listed before B, which moves to the second row.
    add_keyboard_input(ui, inject_keyboard, "a")
    select_keyboard_input(ui, "b")

    add_action(ui, "Description")

    ui.wait_until(
        lambda: find_keyboard_input(ui, "b").property("actionSequenceCount") == 1
    )
    assert find_keyboard_input(ui, "a").property("actionSequenceCount") == 0
