# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

import pathlib
import uuid
from unittest import mock
from types import SimpleNamespace
from xml.etree import ElementTree

import pytest

from action_plugins import map_to_vjoy
from action_plugins.description import DescriptionData
from action_plugins.map_to_vjoy import (
    MapToVjoyData,
    MapToVjoyFunctor,
)
from action_plugins.root import RootData
from gremlin import (
    device_initialization,
    plugin_manager,
    shared_state,
    types,
)
from gremlin.base_classes import Value
from gremlin.error import GremlinError
from gremlin.profile import (
    InputItem,
    Library,
    Profile,
)

_ACTION_MAP_BUTTON = "action_map_to_vjoy_button.xml"
_ACTION_MAP_AXIS = "action_map_to_vjoy_axis.xml"


def _profile_with_mappings(
    monkeypatch: pytest.MonkeyPatch,
    input_type: types.InputType,
    assigned_ids: list[int],
    unassigned_ids: list[int] | None = None,
) -> None:
    """Sets a current profile mapping vJoy 1 inputs by assigned or library actions."""
    profile = Profile()
    monkeypatch.setattr(shared_state, "current_profile", profile)
    input_item = InputItem(profile.library)
    root_action = RootData(input_type)
    input_item.action_sequences.append(root_action)
    profile.inputs[uuid.uuid4()] = [input_item]

    for input_id in assigned_ids + (unassigned_ids or []):
        action = MapToVjoyData(input_type)
        action.vjoy_input_id = input_id
        profile.library.add_action(action)
        if input_id in assigned_ids:
            root_action.insert_action(action, "children")


def test_ctor(joystick_init: None) -> None:
    r = MapToVjoyData(types.InputType.JoystickButton)

    assert r.vjoy_device_id == 1
    assert r.vjoy_input_id == 1
    assert r.vjoy_input_type == types.InputType.JoystickButton
    assert r.axis_mode == types.AxisMode.Absolute
    assert r.axis_scaling == 1.0


def test_ctor_without_vjoy_devices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(device_initialization, "output_vjoy_devices", list)

    for input_type in (types.InputType.JoystickButton, types.InputType.JoystickAxis):
        r = MapToVjoyData(input_type)
        assert r.vjoy_device_id == 1
        assert r.vjoy_input_id == 1


def test_ctor_skips_device_without_axes(monkeypatch: pytest.MonkeyPatch) -> None:
    def device(vjoy_id: int, axis_count: int) -> SimpleNamespace:
        return SimpleNamespace(
            vjoy_id=vjoy_id,
            axis_count=axis_count,
            button_count=8,
            hat_count=0,
            axis_map=[SimpleNamespace(axis_index=3)] if axis_count else [],
        )

    monkeypatch.setattr(
        device_initialization,
        "output_vjoy_devices",
        lambda: [device(1, axis_count=0), device(2, axis_count=1)],
    )

    r = MapToVjoyData(types.InputType.JoystickAxis)
    assert r.vjoy_device_id == 2
    assert r.vjoy_input_id == 3

    r = MapToVjoyData(types.InputType.JoystickButton)
    assert r.vjoy_device_id == 1
    assert r.vjoy_input_id == 1


def test_load_profile_without_vjoy_devices(
    monkeypatch: pytest.MonkeyPatch, xml_dir: pathlib.Path
) -> None:
    plugin_manager.PluginManager()
    monkeypatch.setattr(device_initialization, "output_vjoy_devices", list)

    p = Profile()
    p.from_xml(xml_dir / "profile_simple.xml")

    actions = p.library.actions_by_type(MapToVjoyData)
    assert len(actions) == 1
    assert actions[0].vjoy_device_id == 2
    assert actions[0].vjoy_input_id == 6


def test_actions(xml_dir: pathlib.Path) -> None:
    library = Library()
    a = MapToVjoyData(types.InputType.JoystickButton)
    a.from_xml(
        ElementTree.fromstring((xml_dir / _ACTION_MAP_BUTTON).read_text()),
        library,
    )

    assert len(a.get_actions()[0]) == 0
    with pytest.raises(GremlinError):
        d = DescriptionData()
        a.insert_action(d, "something")
    with pytest.raises(GremlinError):
        a.remove_action(0, "something")


def test_from_xml(xml_dir: pathlib.Path) -> None:
    library = Library()
    r = MapToVjoyData(types.InputType.JoystickButton)
    r.from_xml(
        ElementTree.fromstring((xml_dir / _ACTION_MAP_BUTTON).read_text()),
        library,
    )
    assert r.vjoy_device_id == 1
    assert r.vjoy_input_id == 12
    assert r.vjoy_input_type == types.InputType.JoystickButton
    assert r.axis_mode == types.AxisMode.Absolute
    assert r.axis_scaling == 1.0

    r = MapToVjoyData(types.InputType.JoystickButton)
    r.from_xml(
        ElementTree.fromstring((xml_dir / _ACTION_MAP_AXIS).read_text()), library
    )
    assert r.vjoy_device_id == 2
    assert r.vjoy_input_id == 6
    assert r.vjoy_input_type == types.InputType.JoystickAxis
    assert r.axis_mode == types.AxisMode.Relative
    assert r.axis_scaling == 1.5


def test_to_xml() -> None:
    r = MapToVjoyData(types.InputType.JoystickButton)

    r._id = uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133609")
    r.vjoy_device_id = 2
    r.vjoy_input_id = 14
    r.vjoy_input_type = types.InputType.JoystickButton

    node = r._to_xml()
    assert node.find("./property/name[.='vjoy-device-id']/../value").text == "2"
    assert node.find("./property/name[.='vjoy-input-id']/../value").text == "14"
    assert node.find("./property/name[.='vjoy-input-type']/../value").text == "button"
    assert node.find("./property/name[.='axis-mode']") is None
    assert node.find("./property/name[.='axis-scaling']") is None

    r.vjoy_input_type = types.InputType.JoystickAxis
    r.axis_mode = types.AxisMode.Absolute
    r.axis_scaling = 0.75

    node = r._to_xml()
    assert node.find("./property/name[.='vjoy-device-id']/../value").text == "2"
    assert node.find("./property/name[.='vjoy-input-id']/../value").text == "14"
    assert node.find("./property/name[.='vjoy-input-type']/../value").text == "axis"
    assert node.find("./property/name[.='axis-mode']/../value").text == "absolute"
    assert node.find("./property/name[.='axis-scaling']/../value").text == "0.75"


@pytest.mark.parametrize(
    ("input_type", "assigned_ids", "unassigned_ids", "expected_id"),
    [
        (types.InputType.JoystickButton, [1, 2, 3, 5], [], 4),
        (types.InputType.JoystickButton, [1], [2], 2),
        (types.InputType.JoystickButton, list(range(1, 65)), [], 1),
        (types.InputType.JoystickAxis, [1, 2, 3], [], 6),
        (types.InputType.JoystickHat, [1], [], 2),
    ],
    ids=["gap", "unassigned ignored", "all used", "axis gap", "hat"],
)
def test_create_selects_first_unused_input(
    monkeypatch: pytest.MonkeyPatch,
    input_type: types.InputType,
    assigned_ids: list[int],
    unassigned_ids: list[int],
    expected_id: int,
) -> None:
    _profile_with_mappings(monkeypatch, input_type, assigned_ids, unassigned_ids)

    action = MapToVjoyData.create(types.DataCreationMode.Create, input_type)

    assert isinstance(action, MapToVjoyData)
    assert action.vjoy_device_id == 1
    assert action.vjoy_input_type == input_type
    assert action.vjoy_input_id == expected_id


@pytest.mark.parametrize(
    ("is_inverted", "expected_pressed"),
    [
        pytest.param(True, False, id="inverted"),
        pytest.param(False, True, id="not_inverted"),
    ],
)
def test_foreign_press_releases_only_inverted_button(
    joystick_init: None,
    monkeypatch: pytest.MonkeyPatch,
    is_inverted: bool,
    expected_pressed: bool,
) -> None:
    vjoy_proxy = mock.MagicMock()
    monkeypatch.setattr(map_to_vjoy, "VJoyProxy", lambda: vjoy_proxy)
    action = MapToVjoyData(types.InputType.JoystickButton)
    action.button_inverted = is_inverted
    button = vjoy_proxy[action.vjoy_device_id].button.return_value
    button.is_pressed = True

    MapToVjoyFunctor(action)(mock.MagicMock(), Value(True, types.ModeType.Foreign))

    assert button.is_pressed is expected_pressed
