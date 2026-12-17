# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import pytest

from gremlin import error
from gremlin.types import (
    InputType,
    PropertyType,
    are_input_types_compatible,
)


@pytest.mark.parametrize("enum_value", list(PropertyType))
def test_property_classmethod_converters(enum_value: PropertyType) -> None:
    """Test that converting PropertyType to string and back returns the original."""
    str_value = PropertyType.to_string(enum_value)
    result_enum = PropertyType.to_enum(str_value)
    assert result_enum == enum_value, (
        f"{enum_value=} is not {result_enum=} (via {str_value=})"
    )


def test_property_type_invalid_string() -> None:
    """Test that an invalid string raises an error."""
    with pytest.raises(error.GremlinError):
        PropertyType.to_enum("invalid_string")


def test_are_types_compatible_works() -> None:
    assert (
        are_input_types_compatible(InputType.JoystickAxis, InputType.JoystickAxis)
        is True
    )
    assert (
        are_input_types_compatible(InputType.Keyboard, InputType.JoystickButton) is True
    )
    assert (
        are_input_types_compatible(InputType.JoystickHat, InputType.JoystickButton)
        is False
    )
