# SPDX-License-Identifier: GPL-3.0-only

import uuid

import pytest
from PySide6 import QtCore

from gremlin.logical_device import LogicalDevice
from gremlin.types import InputType, ScanCode
from gremlin.ui.backend import UIState
from gremlin.ui.device import (
    InputIdentifier,
    LogicalDeviceManagementModel,
    reuse_or_replace_identifier,
)
from test.unit.helpers import record_scheduled_deletions

_DEVICE_A = uuid.UUID("11111111-1111-1111-1111-111111111111")
_DEVICE_B = uuid.UUID("22222222-2222-2222-2222-222222222222")

pytestmark = pytest.mark.usefixtures("reset_logical")


def _get_identifier_fields(
    identifier: InputIdentifier,
) -> tuple[uuid.UUID | None, InputType | None, int | ScanCode | None]:
    # InputIdentifier has no __repr__, compare fields for readable failures.
    return (identifier.device_guid, identifier.input_type, identifier.input_id)


def test_model_identifier_matches_input() -> None:
    logical = LogicalDevice()
    logical.create(InputType.JoystickButton, label="First")
    logical.create(InputType.JoystickButton, label="Second")
    model = LogicalDeviceManagementModel()

    first = model.inputIdentifier(0)
    second = model.inputIdentifier(1)

    assert _get_identifier_fields(first) == (
        LogicalDevice.device_guid,
        InputType.JoystickButton,
        1,
    )
    assert _get_identifier_fields(second) == (
        LogicalDevice.device_guid,
        InputType.JoystickButton,
        2,
    )
    assert first.parent() is model
    assert not model.inputIdentifier(-1).isValid


def test_ui_state_remembers_selection_per_device() -> None:
    ui_state = UIState()
    ui_state.setCurrentInput(InputIdentifier(_DEVICE_A, InputType.JoystickButton, 3), 5)
    ui_state.setCurrentInput(InputIdentifier(_DEVICE_B, InputType.JoystickAxis, 2), 1)

    ui_state.setCurrentDevice(str(_DEVICE_A))
    assert _get_identifier_fields(ui_state.currentInput) == (
        _DEVICE_A,
        InputType.JoystickButton,
        3,
    )
    assert ui_state.currentInputIndex == 5

    ui_state.setCurrentDevice(str(_DEVICE_B))
    assert _get_identifier_fields(ui_state.currentInput) == (
        _DEVICE_B,
        InputType.JoystickAxis,
        2,
    )
    assert ui_state.currentInputIndex == 1

    # Ensure that setting input doesn't change device selection.
    ui_state.setCurrentInput(InputIdentifier(_DEVICE_A, InputType.JoystickButton, 4), 6)
    assert _get_identifier_fields(ui_state.currentInput) == (
        _DEVICE_B,
        InputType.JoystickAxis,
        2,
    )
    assert ui_state.currentInputIndex == 1

    ui_state.setCurrentDevice(str(_DEVICE_A))
    assert _get_identifier_fields(ui_state.currentInput) == (
        _DEVICE_A,
        InputType.JoystickButton,
        4,
    )
    assert ui_state.currentInputIndex == 6


def test_ui_state_repeated_selection_keeps_stored_identifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduled_deletions = record_scheduled_deletions(monkeypatch, InputIdentifier)
    ui_state = UIState()
    ui_state.setCurrentDevice(str(_DEVICE_A))
    stored = InputIdentifier(_DEVICE_A, InputType.JoystickButton, 3)
    duplicate = InputIdentifier(_DEVICE_A, InputType.JoystickButton, 3)
    ui_state.setCurrentInput(stored, 5)

    ui_state.setCurrentInput(duplicate, 5)

    assert ui_state.currentInput is stored
    assert scheduled_deletions[0] is duplicate


@pytest.mark.parametrize(("input_id", "index"), [(3, 6), (4, 5)])
def test_ui_state_changed_selection_replaces_previous(
    monkeypatch: pytest.MonkeyPatch, input_id: int, index: int
) -> None:
    scheduled_deletions = record_scheduled_deletions(monkeypatch, InputIdentifier)
    ui_state = UIState()
    ui_state.setCurrentDevice(str(_DEVICE_A))
    previous = InputIdentifier(_DEVICE_A, InputType.JoystickButton, 3)
    replacement = InputIdentifier(_DEVICE_A, InputType.JoystickButton, input_id)
    ui_state.setCurrentInput(previous, 5)
    emissions: list[bool] = []
    ui_state.inputChanged.connect(lambda: emissions.append(True))

    ui_state.setCurrentInput(replacement, index)

    assert ui_state.currentInput is replacement
    assert ui_state.currentInputIndex == index
    assert replacement.parent() is ui_state
    assert scheduled_deletions[0] is previous
    assert emissions == [True]


def test_reuse_returns_matching_identifier() -> None:
    owner = QtCore.QObject()
    current = InputIdentifier(_DEVICE_A, InputType.JoystickButton, 3, parent=owner)

    result = reuse_or_replace_identifier(
        current, _DEVICE_A, InputType.JoystickButton, 3, owner
    )

    assert result is current


@pytest.mark.parametrize(
    ("device_guid", "input_type", "input_id"),
    [
        (_DEVICE_B, InputType.JoystickButton, 3),
        (_DEVICE_A, InputType.JoystickAxis, 3),
        (_DEVICE_A, InputType.JoystickButton, 4),
    ],
)
def test_replace_creates_owned_identifier_and_deletes_current(
    monkeypatch: pytest.MonkeyPatch,
    device_guid: uuid.UUID,
    input_type: InputType,
    input_id: int,
) -> None:
    scheduled_deletions = record_scheduled_deletions(monkeypatch, InputIdentifier)
    owner = QtCore.QObject()
    current = InputIdentifier(_DEVICE_A, InputType.JoystickButton, 3, parent=owner)

    result = reuse_or_replace_identifier(
        current, device_guid, input_type, input_id, owner
    )

    assert _get_identifier_fields(result) == (device_guid, input_type, input_id)
    assert result.parent() is owner
    assert scheduled_deletions[0] is current


def test_replace_without_current_creates_owned_identifier() -> None:
    owner = QtCore.QObject()

    result = reuse_or_replace_identifier(
        None, _DEVICE_A, InputType.JoystickButton, 3, owner
    )

    assert _get_identifier_fields(result) == (_DEVICE_A, InputType.JoystickButton, 3)
    assert result.parent() is owner
