# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

from collections.abc import Iterator

import pytest
import pytestqt.qtbot

from gremlin.profile import (
    InputItem,
    Profile,
)
from gremlin.signal import signal
from gremlin.types import InputType
from gremlin.ui.input_item_notifier import (
    DEBOUNCE_INTERVAL_MS,
    InputItemNotifier,
    notify_input_item_changed,
)
from test.unit.conftest import get_fake_device_guid

# Ensure that the test waits long enough for the immediate emit to arrive.
IMMEDIATE_EMIT_TIMEOUT_MS = 50
# Two pauses outlast DEBOUNCE_INTERVAL_MS, one does not.
TYPING_PAUSE_MS = 100


def _create_button(profile: Profile, input_id: int) -> InputItem:
    """Creates a button input item for the given profile and input ID."""
    input_item = profile.get_input_item(
        get_fake_device_guid(is_virtual=False).uuid,
        InputType.JoystickButton,
        input_id,
        mode="Default",
        create_if_missing=True,
    )
    assert input_item is not None
    return input_item


@pytest.fixture
def received_events() -> Iterator[list[InputItem]]:
    """Collects the input items inputItemChanged is emitted for.

    Resets the notifier singleton to avoid tests interacting with each other.
    """
    InputItemNotifier().flush()
    input_items: list[InputItem] = []
    signal.inputItemChanged.connect(input_items.append)
    yield input_items
    signal.inputItemChanged.disconnect(input_items.append)
    InputItemNotifier().flush()


def test_notify_input_item_changed_emits_only_after_caller_returns(
    received_events: list[InputItem], qtbot: pytestqt.qtbot.QtBot
) -> None:
    input_item = _create_button(Profile(), 1)

    notify_input_item_changed(input_item)

    assert received_events == []
    qtbot.waitUntil(
        lambda: received_events == [input_item], timeout=IMMEDIATE_EMIT_TIMEOUT_MS
    )


def test_notify_input_item_changed_debounced_emits_after_edits_pause(
    received_events: list[InputItem], qtbot: pytestqt.qtbot.QtBot
) -> None:
    input_item = _create_button(Profile(), 1)

    notify_input_item_changed(input_item, debounce=True)
    qtbot.wait(TYPING_PAUSE_MS)
    notify_input_item_changed(input_item, debounce=True)
    qtbot.wait(TYPING_PAUSE_MS)

    assert received_events == []
    qtbot.waitUntil(
        lambda: received_events == [input_item], timeout=DEBOUNCE_INTERVAL_MS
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
    received_events: list[InputItem],
    qtbot: pytestqt.qtbot.QtBot,
    debounce_flags: list[bool],
) -> None:
    profile = Profile()
    input_items = [_create_button(profile, 1), _create_button(profile, 2)]

    for input_item, debounce in zip(input_items, debounce_flags, strict=True):
        notify_input_item_changed(input_item, debounce=debounce)

    qtbot.waitUntil(
        lambda: set(received_events) == set(input_items),
        timeout=IMMEDIATE_EMIT_TIMEOUT_MS,
    )
    assert len(received_events) == 2
