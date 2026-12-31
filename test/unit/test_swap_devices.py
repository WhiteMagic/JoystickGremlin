# SPDX-License-Identifier: GPL-3.0-only

import uuid
from collections.abc import Callable

from gremlin import swap_devices
from gremlin.profile import Profile

_PROFILE_DEVICE_UUID = uuid.UUID("97b77b40-07d8-11f0-8028-444553540000")


def test_swap_devices_from_data_xml(load_profile: Callable[[str], Profile]) -> None:
    profile = load_profile("profile_auto_mapper.xml")
    existing_uuid = _PROFILE_DEVICE_UUID
    new_uuid = uuid.uuid4()
    result = swap_devices.swap_devices(profile, existing_uuid, new_uuid)
    assert result.input_swaps == 9
    assert result.action_swaps == 2
