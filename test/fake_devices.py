# SPDX-License-Identifier: GPL-3.0-only

"""Fake input devices, and the patches making Gremlin see them."""

import contextlib
from collections.abc import Generator
from unittest import mock

import dill
from vjoy import vjoy


def get_fake_device_raw_guid(is_virtual: bool) -> dill._GUID:
    """Returns "raw" _GUID for a fake device. Rarely used directly."""
    return dill._GUID(
        Data1=501018480 + int(is_virtual),
        Data2=264,
        Data3=4592,
        Data4=(128, 4, 68, 69, 83, 84, 0, 0),
    )


def get_fake_device_guid(is_virtual: bool) -> dill.GUID:
    """Returns dill.GUID for a fake device. Typically .uuid is used."""
    return dill.GUID(get_fake_device_raw_guid(is_virtual))


def create_device_summary(
    guid: dill._GUID,
    vendor_id: int,
    product_id: int,
    joystick_id: int,
    name: str,
    axis_indices: list[int],
    axis_count: int,
    button_count: int,
    hat_count: int,
) -> dill.DeviceSummary:
    """Creates the DeviceSummary DILL would return for a device.

    Args:
        guid: "raw" GUID of the device
        vendor_id: USB vendor id
        product_id: USB product id
        joystick_id: id Windows assigns to the device
        name: name of the device
        axis_indices: axis index of each linear index, starting at linear index 1
        axis_count: number of axes the device reports
        button_count: number of buttons the device reports
        hat_count: number of hats the device reports
    """
    axis_map = (dill._AxisMap * 8)()
    for linear_index, axis_index in enumerate(axis_indices, start=1):
        axis_map[linear_index - 1] = dill._AxisMap(
            linear_index=linear_index, axis_index=axis_index
        )
    return dill.DeviceSummary(
        dill._DeviceSummary(
            device_guid=guid,
            vendor_id=vendor_id,
            product_id=product_id,
            joystick_id=joystick_id,
            name=name.encode(),
            axis_count=axis_count,
            button_count=button_count,
            hat_count=hat_count,
            axis_map=axis_map,
        )
    )


def make_fake_device(is_virtual: bool) -> dill.DeviceSummary:
    """Creates a repeatable, faked DeviceSummary."""
    # Data below was generated from a vJoy device.
    return create_device_summary(
        guid=get_fake_device_raw_guid(is_virtual),
        vendor_id=0x1234 if is_virtual else 0x5678,
        product_id=0xBEAD if is_virtual else 0xFACE,
        joystick_id=0 if is_virtual else 1,
        name="vJoy Device" if is_virtual else "pJoy Pro",
        axis_indices=[1, 2, 3, 6, 7, 8, 0, 0],
        axis_count=6,
        button_count=64,
        hat_count=2,
    )


@contextlib.contextmanager
def patch_devices(devices: list[dill.DeviceSummary]) -> Generator[None]:
    """Makes DILL and vJoy report the given devices as the only connected ones.

    Args:
        devices: devices to report, exactly one of which has to be virtual
    """
    (vjoy_device,) = [device for device in devices if device.is_virtual]
    devices_by_uuid = {device.device_guid.uuid: device for device in devices}
    with (
        mock.patch.object(
            dill.DILL, "get_device_count", autospec=True, return_value=len(devices)
        ),
        mock.patch.object(
            dill.DILL,
            "get_device_information_by_index",
            autospec=True,
            side_effect=lambda index: devices[index],
        ),
        mock.patch.object(
            dill.DILL,
            "device_exists",
            autospec=True,
            side_effect=lambda guid: guid.uuid in devices_by_uuid,
        ),
        mock.patch.object(
            dill.DILL,
            "get_device_information_by_guid",
            autospec=True,
            side_effect=lambda guid: devices_by_uuid.get(
                guid.uuid, dill.DeviceSummary(dill._DeviceSummary())
            ),
        ),
        mock.patch.object(
            vjoy,
            "device_exists",
            autospec=True,
            side_effect=lambda vjoy_id: vjoy_id == 1,
        ),
        mock.patch.object(
            vjoy, "axis_count", autospec=True, return_value=vjoy_device.axis_count
        ),
        mock.patch.object(
            vjoy, "button_count", autospec=True, return_value=vjoy_device.button_count
        ),
        mock.patch.object(
            vjoy, "hat_count", autospec=True, return_value=vjoy_device.hat_count
        ),
        mock.patch.object(
            vjoy, "hat_configuration_valid", autospec=True, return_value=True
        ),
    ):
        yield
