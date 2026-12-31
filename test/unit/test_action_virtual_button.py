# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import Callable

import pytest

from action_plugins.virtual_button import (
    VirtualButtonData,
    VirtualButtonFunctor,
)
from gremlin.profile import Profile
from gremlin.types import (
    AxisButtonDirection,
    HatDirection,
    InputType,
    ModeType,
)
from test.unit.helpers import (
    FunctorRecorder,
    get_action_by_label,
    send_value,
)


def _create_functor(
    profile: Profile, action_label: str
) -> tuple[VirtualButtonFunctor, FunctorRecorder]:
    functor = VirtualButtonFunctor(get_action_by_label(profile, action_label))
    child = FunctorRecorder()
    functor.functors["children"] = [child]
    return functor, child


def test_from_xml(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("action_virtual_button.xml")

    axis_button = get_action_by_label(p, "Afterburner from below")
    hat_button = get_action_by_label(p, "Hat up")

    assert isinstance(axis_button, VirtualButtonData)
    assert axis_button.lower_limit == pytest.approx(0.5)
    assert axis_button.upper_limit == pytest.approx(0.9)
    assert axis_button.direction == AxisButtonDirection.Below
    assert [child.description for child in axis_button.children] == ["afterburner"]
    assert hat_button.hat_directions == [HatDirection.North, HatDirection.NorthEast]


@pytest.mark.parametrize(
    ("action_label", "settings"),
    [
        (
            "Afterburner from below",
            {
                "behavior_type": InputType.JoystickAxis,
                "lower_limit": 0.5,
                "upper_limit": 0.9,
                "direction": AxisButtonDirection.Below,
            },
        ),
        (
            "Hat up",
            {
                "behavior_type": InputType.JoystickHat,
                "hat_directions": [HatDirection.North, HatDirection.NorthEast],
            },
        ),
    ],
    ids=["axis", "hat"],
)
def test_to_xml_round_trips_settings(
    load_profile: Callable[[str], Profile],
    action_label: str,
    settings: dict[str, object],
) -> None:
    p = load_profile("action_virtual_button.xml")
    original = get_action_by_label(p, action_label)

    restored = VirtualButtonData()
    restored.from_xml(original.to_xml(), p.library)

    assert {name: getattr(restored, name) for name in settings} == settings
    assert [child.id for child in restored.children] == [
        child.id for child in original.children
    ]


def test_axis_button_presses_children_on_entering_range(
    load_profile: Callable[[str], Profile],
) -> None:
    profile = load_profile("action_virtual_button.xml")
    functor, child = _create_functor(profile, "Throttle detent")

    send_value(functor, InputType.JoystickAxis, 0.0)
    assert child.received == []

    assert send_value(functor, InputType.JoystickAxis, 0.75)
    assert not send_value(functor, InputType.JoystickAxis, 0.25)
    assert child.received == [
        (InputType.VirtualButton, True, ModeType.Native),
        (InputType.VirtualButton, False, ModeType.Native),
    ]


@pytest.mark.parametrize(
    ("action_label", "opposite_side", "inside", "configured_side"),
    [
        ("Afterburner from below", 1.0, 0.75, 0.0),
        ("Idle cutoff from above", -1.0, 0.0, 1.0),
    ],
    ids=["below", "above"],
)
def test_directional_button_presses_only_on_entry_from_its_direction(
    load_profile: Callable[[str], Profile],
    action_label: str,
    opposite_side: float,
    inside: float,
    configured_side: float,
) -> None:
    profile = load_profile("action_virtual_button.xml")
    functor, child = _create_functor(profile, action_label)

    send_value(functor, InputType.JoystickAxis, opposite_side)
    send_value(functor, InputType.JoystickAxis, inside)
    assert child.received == []

    send_value(functor, InputType.JoystickAxis, configured_side)
    send_value(functor, InputType.JoystickAxis, inside)
    assert child.received == [(InputType.VirtualButton, True, ModeType.Native)]


def test_hat_button_presses_children_on_selected_direction(
    load_profile: Callable[[str], Profile],
) -> None:
    profile = load_profile("action_virtual_button.xml")
    functor, child = _create_functor(profile, "Hat up")

    send_value(functor, InputType.JoystickHat, HatDirection.East)
    assert child.received == []

    send_value(functor, InputType.JoystickHat, HatDirection.NorthEast)
    send_value(functor, InputType.JoystickHat, HatDirection.North)
    send_value(functor, InputType.JoystickHat, HatDirection.Center)
    assert child.received == [
        (InputType.VirtualButton, True, ModeType.Native),
        (InputType.VirtualButton, False, ModeType.Native),
    ]


def test_axis_button_releases_children_as_foreign_on_foreign_event(
    load_profile: Callable[[str], Profile],
) -> None:
    profile = load_profile("action_virtual_button.xml")
    functor, child = _create_functor(profile, "Throttle detent")

    send_value(functor, InputType.JoystickAxis, 0.75)
    assert child.received == [(InputType.VirtualButton, True, ModeType.Native)]

    send_value(functor, InputType.JoystickAxis, 0.0, ModeType.Foreign)
    assert child.received[1:] == [(InputType.VirtualButton, False, ModeType.Foreign)]


def test_directional_button_forgets_movement_on_reset(
    load_profile: Callable[[str], Profile],
) -> None:
    profile = load_profile("action_virtual_button.xml")
    functor, child = _create_functor(profile, "Afterburner from below")

    send_value(functor, InputType.JoystickAxis, 0.0)
    functor.reset()
    send_value(functor, InputType.JoystickAxis, 0.75)

    assert child.received == []
