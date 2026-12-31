# SPDX-License-Identifier: GPL-3.0-only


from .conftest import (
    JoystickGremlinBot,
)


def test_positive_trigger(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("axis_delta.xml")

    # Initialize last_value without accumulating.
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.0)

    # Move past the positive threshold (0.3).
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.35)

    jgbot.assert_press_and_release("out_positive")

    # out_negative must not have fired.
    jgbot.assert_no_more_events()


def test_negative_trigger(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("axis_delta.xml")

    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.0)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", -0.35)

    jgbot.assert_press_and_release("out_negative")

    jgbot.assert_no_more_events()


def test_no_trigger_below_threshold(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("axis_delta.xml")

    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.0)

    # Small movements in both directions — accumulator never reaches ±0.3.
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.1)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", -0.1)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.1)

    jgbot.assert_no_more_events()


def test_accumulation_positive(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("axis_delta.xml")

    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.0)

    # Three steps of +0.11 each: 0.11 + 0.11 + 0.11 = 0.33 > 0.3.
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.11)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.22)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.33)

    jgbot.assert_press_and_release("out_positive")

    jgbot.assert_no_more_events()


def test_accumulation_negative(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("axis_delta.xml")

    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.0)

    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", -0.11)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", -0.22)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", -0.33)

    jgbot.assert_press_and_release("out_negative")

    jgbot.assert_no_more_events()


def test_accumulator_resets_after_trigger(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("axis_delta.xml")

    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.0)
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.35)

    # Consume the first pulse.
    jgbot.next_event()
    jgbot.next_event()
    jgbot.clear_events()

    # After reset the accumulator is 0.0; a small move should not trigger.
    jgbot.set_axis_absolute("Delta 0.3: out_positive, out_negative", 0.45)

    jgbot.assert_no_more_events()
