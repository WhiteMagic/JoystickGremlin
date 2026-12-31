# SPDX-License-Identifier: GPL-3.0-only


import pytest
import pytestqt.qtbot

from gremlin.profile import (
    InputItem,
    Profile,
)
from gremlin.types import InputType
from gremlin.ui.input_item_notifier import (
    DEBOUNCE_INTERVAL_MS,
    notify_input_item_changed,
)
from test.fake_devices import get_fake_device_guid

# Shorter than DEBOUNCE_INTERVAL_MS, so a debounced emit does not arrive in time.
IMMEDIATE_EMIT_TIMEOUT_MS = 50
# Two pauses outlast DEBOUNCE_INTERVAL_MS, one does not.
TYPING_PAUSE_MS = 100


def _create_button(profile: Profile, input_id: int) -> InputItem:
    """Creates a button input item for the given profile and input ID."""
    input_item = profile.get_or_create_input_item(
        get_fake_device_guid(is_virtual=False).uuid,
        InputType.JoystickButton,
        input_id,
        mode="Default",
    )
    return input_item


def test_notify_input_item_changed_emits_only_after_caller_returns(
    notified_input_items: list[InputItem], qtbot: pytestqt.qtbot.QtBot
) -> None:
    input_item = _create_button(Profile(), 1)

    notify_input_item_changed(input_item)

    assert notified_input_items == []
    qtbot.waitUntil(
        lambda: notified_input_items == [input_item], timeout=IMMEDIATE_EMIT_TIMEOUT_MS
    )


def test_notify_input_item_changed_debounced_emits_after_edits_pause(
    notified_input_items: list[InputItem], qtbot: pytestqt.qtbot.QtBot
) -> None:
    input_item = _create_button(Profile(), 1)

    notify_input_item_changed(input_item, debounce=True)
    qtbot.wait(TYPING_PAUSE_MS)
    notify_input_item_changed(input_item, debounce=True)
    qtbot.wait(TYPING_PAUSE_MS)

    assert notified_input_items == []
    qtbot.waitUntil(
        lambda: notified_input_items == [input_item], timeout=DEBOUNCE_INTERVAL_MS
    )


@pytest.mark.parametrize(
    "debounce_flags",
    [[True, False], [False, True]],
    ids=[
        "immediate_emit_processes_debounced_as_well",
        "debounced_does_not_delay_pending_immediate",
    ],
)
def test_notify_input_item_changed_mixed_debounce_emits_both_immediately(
    notified_input_items: list[InputItem],
    qtbot: pytestqt.qtbot.QtBot,
    debounce_flags: list[bool],
) -> None:
    profile = Profile()
    input_items = [_create_button(profile, 1), _create_button(profile, 2)]

    for input_item, debounce in zip(input_items, debounce_flags, strict=True):
        notify_input_item_changed(input_item, debounce=debounce)

    qtbot.waitUntil(
        lambda: set(notified_input_items) == set(input_items),
        timeout=IMMEDIATE_EMIT_TIMEOUT_MS,
    )
    assert len(notified_input_items) == 2
