# SPDX-License-Identifier: GPL-3.0-only


from .conftest import (
    JoystickGremlinBot,
)

DOUBLE_TAP_TEMPOS = (
    "Double Tap 0.1 exclusive - "
    "single: Tempo 0.1 [out_single_short, out_single_long], "
    "double: Tempo 0.1 [out_double_short, out_double_long]"
)


def test_single_tap_short(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("double_tap_tempo.xml")

    jgbot.tap_button(DOUBLE_TAP_TEMPOS)
    jgbot.assert_press_and_release("out_single_short")

    jgbot.assert_no_more_events()


def test_single_tap_long(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("double_tap_tempo.xml")

    jgbot.hold_button(DOUBLE_TAP_TEMPOS, 0.3)
    jgbot.assert_press_and_release("out_single_long")

    jgbot.assert_no_more_events()


def test_double_tap_short(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("double_tap_tempo.xml")

    jgbot.tap_button(DOUBLE_TAP_TEMPOS)
    jgbot.tap_button(DOUBLE_TAP_TEMPOS)
    jgbot.assert_press_and_release("out_double_short")

    jgbot.assert_no_more_events()


def test_double_tap_long(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("double_tap_tempo.xml")

    jgbot.tap_button(DOUBLE_TAP_TEMPOS)
    jgbot.hold_button(DOUBLE_TAP_TEMPOS, 0.3)
    jgbot.assert_press_and_release("out_double_long")

    jgbot.assert_no_more_events()
