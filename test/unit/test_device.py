# SPDX-License-Identifier: GPL-3.0-only

import uuid
from collections.abc import Callable

import pytest

from gremlin.logical_device import LogicalDevice
from gremlin.profile import Profile
from gremlin.types import InputType
from gremlin.ui.device import Device, device_and_input_names
from test.fake_devices import get_fake_device_guid

# Stored as "Stale Name" in device_names.xml, connected as "pJoy Pro".
_CONNECTED_UUID = get_fake_device_guid(is_virtual=False).uuid
# Stored as "Test Stick" in device_names.xml, not connected.
_STORED_UUID = uuid.UUID("31917F19-7839-4B75-A102-2E354921EC32")
_UNKNOWN_UUID = uuid.uuid4()


@pytest.mark.parametrize(
    ("device_uuid", "expected"),
    [
        pytest.param(_CONNECTED_UUID, "pJoy Pro", id="connected"),
        pytest.param(_STORED_UUID, "Test Stick", id="disconnected"),
        pytest.param(_UNKNOWN_UUID, "Unknown Joystick", id="unknown"),
    ],
)
def test_device_name(
    load_profile: Callable[[str], Profile], device_uuid: uuid.UUID, expected: str
) -> None:
    load_profile("device_names.xml")

    device_name, _ = device_and_input_names(
        device_guid=device_uuid, input_type=InputType.JoystickButton, input_id=2
    )
    assert device_name == expected


@pytest.mark.usefixtures("reset_logical")
def test_logical_axis_above_eight_is_named_by_label() -> None:
    LogicalDevice().create(InputType.JoystickAxis, input_id=9, label="Ninth")

    names = device_and_input_names(
        device_guid=LogicalDevice.device_guid,
        input_type=InputType.JoystickAxis,
        input_id=9,
    )

    assert names == ("Logical Device", "Ninth")


def test_no_selected_row_gives_invalid_identifier() -> None:
    model = Device()
    model._set_guid(str(_CONNECTED_UUID))

    identifier = model.inputIdentifier(-1)

    assert not identifier.isValid
    assert identifier.device_guid == _CONNECTED_UUID
