# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import Callable

import pytest

import dill
from gremlin import (
    auto_mapper,
    device_initialization,
    types,
)
from gremlin.profile import Profile
from test.fake_devices import create_device_summary

_PROFILE_DEVICE_AXIS_COUNT = 4
_PROFILE_DEVICE_BUTTON_COUNT = 6
_PROFILE_DEVICE_HAT_COUNT = 1


def _list_physical_inputs(
    mapper: auto_mapper.AutoMapper,
    device: dill.DeviceSummary,
    options: auto_mapper.AutoMapperOptions,
) -> list[tuple[types.InputType, int | tuple[int, bool]]]:
    """Returns type and id of the device's inputs the mapper would map."""
    return [
        (physical_input.input_type, physical_input.input_id)
        for iter_inputs in (
            mapper._iter_physical_axes,
            mapper._iter_physical_buttons,
            mapper._iter_physical_hats,
        )
        for physical_input in iter_inputs([device], options)
    ]


@pytest.fixture
def register_profile_device() -> dill.DeviceSummary:
    """Registers the device in the test profile, and returns its DeviceSummary."""
    dev = create_device_summary(
        guid=dill.GUID.from_str("97b77b40-07d8-11f0-8028-444553540000").ctypes,
        vendor_id=0x5678,
        product_id=0xFACE,
        joystick_id=1,
        name="pJoy Pro",
        axis_indices=[1, 2, 3, 4, 5, 6, 7, 8],
        axis_count=_PROFILE_DEVICE_AXIS_COUNT,
        button_count=_PROFILE_DEVICE_BUTTON_COUNT,
        hat_count=_PROFILE_DEVICE_HAT_COUNT,
    )

    for mocked_dev in device_initialization._joystick_devices.values():
        if mocked_dev.device_guid == dev.device_guid:
            yield dev
    device_initialization._joystick_devices[dev.device_guid.uuid] = dev
    yield dev
    for mocked_dev in list(device_initialization._joystick_devices.values()):
        if mocked_dev.device_guid == dev.device_guid:
            device_initialization._joystick_devices.pop(mocked_dev.device_guid.uuid)
            break


def test_get_used_vjoy_inputs_from_profile(
    subtests: pytest.Subtests,
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    used_vjoy_inputs = mapper._get_used_vjoy_inputs("Default")

    assert len(used_vjoy_inputs) == 14

    with subtests.test("axis single mapping"):
        assert types.VjoyInput(1, types.InputType.JoystickAxis, 1) in used_vjoy_inputs

    with subtests.test("axis double mapping"):
        assert types.VjoyInput(2, types.InputType.JoystickAxis, 4) in used_vjoy_inputs
        assert types.VjoyInput(2, types.InputType.JoystickAxis, 5) in used_vjoy_inputs
        assert types.VjoyInput(1, types.InputType.JoystickAxis, 4) in used_vjoy_inputs
        assert types.VjoyInput(1, types.InputType.JoystickAxis, 5) in used_vjoy_inputs

    with subtests.test("button single mapping"):
        assert types.VjoyInput(1, types.InputType.JoystickButton, 1) in used_vjoy_inputs

    with subtests.test("button double mapping"):
        assert types.VjoyInput(2, types.InputType.JoystickButton, 5) in used_vjoy_inputs
        assert types.VjoyInput(2, types.InputType.JoystickButton, 6) in used_vjoy_inputs
        assert types.VjoyInput(1, types.InputType.JoystickButton, 5) in used_vjoy_inputs
        assert types.VjoyInput(1, types.InputType.JoystickButton, 6) in used_vjoy_inputs

    with subtests.test("hat mappings"):
        assert types.VjoyInput(1, types.InputType.JoystickHat, 1) in used_vjoy_inputs
        assert types.VjoyInput(1, types.InputType.JoystickHat, 2) in used_vjoy_inputs
        assert types.VjoyInput(2, types.InputType.JoystickHat, 1) in used_vjoy_inputs
        assert types.VjoyInput(2, types.InputType.JoystickHat, 2) in used_vjoy_inputs


def test_get_used_vjoy_inputs_from_empty_mode(
    register_profile_device: dill.DeviceSummary, load_profile: Callable[[str], Profile]
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    used_vjoy_inputs = mapper._get_used_vjoy_inputs("EmptyMode")

    assert len(used_vjoy_inputs) == 0


def test_get_unused_vjoy_inputs(
    subtests: pytest.Subtests,
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    used_vjoy_inputs = mapper._get_used_vjoy_inputs("Default")
    unused_vjoy_axes = list(mapper._iter_unused_vjoy_axes([1], used_vjoy_inputs))
    unused_vjoy_buttons = list(mapper._iter_unused_vjoy_buttons([1], used_vjoy_inputs))
    unused_vjoy_hats = list(mapper._iter_unused_vjoy_hats([1], used_vjoy_inputs))

    # See fake_devices.py for fake device details.
    # 8 vJoy outputs are used by the profile for vJoy ID 1.
    # The device in the profile doesn't exactly match the unit test stub device but we
    # can still verify the logic below.
    with subtests.test("vJoy 1 unused axes"):
        assert len(unused_vjoy_axes) == 5
        assert types.VjoyInput(1, types.InputType.JoystickAxis, 2) in unused_vjoy_axes
        assert types.VjoyInput(1, types.InputType.JoystickAxis, 3) in unused_vjoy_axes
        assert types.VjoyInput(1, types.InputType.JoystickAxis, 6) in unused_vjoy_axes

    with subtests.test("vJoy 1 some unused buttons"):
        assert len(unused_vjoy_buttons) == 61
        assert (
            types.VjoyInput(1, types.InputType.JoystickButton, 2) in unused_vjoy_buttons
        )
        assert (
            types.VjoyInput(1, types.InputType.JoystickButton, 3) in unused_vjoy_buttons
        )
        assert (
            types.VjoyInput(1, types.InputType.JoystickButton, 4) in unused_vjoy_buttons
        )
        assert (
            types.VjoyInput(1, types.InputType.JoystickButton, 7) in unused_vjoy_buttons
        )
        assert (
            types.VjoyInput(1, types.InputType.JoystickButton, 63)
            in unused_vjoy_buttons
        )

    with subtests.test("vJoy 1 unavailable hats"):
        assert len(unused_vjoy_hats) == 0
        assert (
            types.VjoyInput(1, types.InputType.JoystickHat, 1) not in unused_vjoy_hats
        )
        assert (
            types.VjoyInput(1, types.InputType.JoystickHat, 2) not in unused_vjoy_hats
        )


# Intentionally not using the register_profile_device fixture in this test.
def test_get_used_vjoy_inputs_for_disconnected_device_in_profile(
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    used_vjoy_inputs = mapper._get_used_vjoy_inputs("Default")

    assert not len(used_vjoy_inputs)


def test_iter_physical_inputs_exclude_used(
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    options = auto_mapper.AutoMapperOptions()
    mapper._prepare_profile([register_profile_device], options)

    assert _list_physical_inputs(mapper, register_profile_device, options) == [
        (types.InputType.JoystickAxis, 4),
        (types.InputType.JoystickButton, 6),
    ]


def test_iter_physical_inputs_overwrite_used(
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    options = auto_mapper.AutoMapperOptions(overwrite_used_inputs=True)
    mapper._prepare_profile([register_profile_device], options)

    assert _list_physical_inputs(mapper, register_profile_device, options) == [
        *(
            (types.InputType.JoystickAxis, axis_id)
            for axis_id in range(1, _PROFILE_DEVICE_AXIS_COUNT + 1)
        ),
        *(
            (types.InputType.JoystickButton, button_id)
            for button_id in range(1, _PROFILE_DEVICE_BUTTON_COUNT + 1)
        ),
        *(
            (types.InputType.JoystickHat, hat_id)
            for hat_id in range(1, _PROFILE_DEVICE_HAT_COUNT + 1)
        ),
    ]


def test_iter_physical_inputs_for_new_device(
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    # See fake_devices.py for fake device details.
    assert _list_physical_inputs(
        mapper,
        device_initialization.physical_devices()[0],
        auto_mapper.AutoMapperOptions(),
    ) == [
        *((types.InputType.JoystickAxis, axis_id) for axis_id in [1, 2, 3, 6, 7, 8]),
        *((types.InputType.JoystickButton, button_id) for button_id in range(1, 65)),
        (types.InputType.JoystickHat, 1),
        (types.InputType.JoystickHat, 2),
    ]


def test_iter_physical_inputs_for_empty_mode(
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    mapper._prepare_profile([register_profile_device], auto_mapper.AutoMapperOptions())

    assert _list_physical_inputs(
        mapper,
        register_profile_device,
        auto_mapper.AutoMapperOptions(mode="EmptyMode"),
    ) == [
        *(
            (types.InputType.JoystickAxis, axis_id)
            for axis_id in range(1, _PROFILE_DEVICE_AXIS_COUNT + 1)
        ),
        *(
            (types.InputType.JoystickButton, button_id)
            for button_id in range(1, _PROFILE_DEVICE_BUTTON_COUNT + 1)
        ),
        *(
            (types.InputType.JoystickHat, hat_id)
            for hat_id in range(1, _PROFILE_DEVICE_HAT_COUNT + 1)
        ),
    ]


def test_auto_map(
    subtests: pytest.Subtests,
    register_profile_device: dill.DeviceSummary,
    load_profile: Callable[[str], Profile],
) -> None:
    mapper = auto_mapper.AutoMapper(load_profile("profile_auto_mapper.xml"))
    with subtests.test("default profile"):
        assert (
            mapper.generate_mappings(
                [register_profile_device.device_guid],
                [1],
                auto_mapper.AutoMapperOptions(),
            )
            == "Created 2 mappings, retained 9 previous mappings."
        )
    with subtests.test("EmptyMode"):
        assert (
            mapper.generate_mappings(
                [register_profile_device.device_guid],
                [1],
                auto_mapper.AutoMapperOptions(mode="EmptyMode"),
            )
            == "Created 13 mappings, retained 0 previous mappings."
        )
