# SPDX-License-Identifier: GPL-3.0-only


from .conftest import (
    EventSpec,
    JoystickGremlinBot,
)

# Shorter than the 0.2 s threshold of the Tempo actions in tempo.xml.
SHORT_HOLD_S = 0.1
# Longer than the 0.2 s threshold of the Tempo actions in tempo.xml.
LONG_HOLD_S = 0.3


def test_on_press_short(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("tempo.xml")

    jgbot.press_button("Default: Tempo 0.2 on press - short: out_short, long: out_long")
    assert EventSpec("out_short", True) == jgbot.next_event()
    assert jgbot.button("out_short")
    jgbot.wait(SHORT_HOLD_S)
    jgbot.release_button(
        "Default: Tempo 0.2 on press - short: out_short, long: out_long"
    )
    assert EventSpec("out_short", False) == jgbot.next_event()
    assert not jgbot.button("out_short")

    jgbot.assert_no_more_events()


def test_on_press_long(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("tempo.xml")

    jgbot.press_button("Default: Tempo 0.2 on press - short: out_short, long: out_long")
    assert EventSpec("out_short", True) == jgbot.next_event()
    jgbot.wait(SHORT_HOLD_S)
    assert jgbot.button("out_short")
    assert not jgbot.button("out_long")
    assert EventSpec("out_long", True) == jgbot.next_event()

    jgbot.release_button(
        "Default: Tempo 0.2 on press - short: out_short, long: out_long"
    )
    assert EventSpec("out_long", False) == jgbot.next_event()
    assert EventSpec("out_short", False) == jgbot.next_event()

    jgbot.assert_no_more_events()


def test_on_release_short_tap(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("tempo.xml")

    assert not jgbot.button("out_short")
    jgbot.tap_button("Default: Tempo 0.2 on release - short: out_short, long: out_long")

    jgbot.assert_press_and_release("out_short")
    assert not jgbot.button("out_short")

    jgbot.assert_no_more_events()


def test_on_release_short_hold(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("tempo.xml")

    assert not jgbot.button("out_short")
    jgbot.press_button(
        "Default: Tempo 0.2 on release - short: out_short, long: out_long"
    )
    jgbot.wait(SHORT_HOLD_S)
    jgbot.release_button(
        "Default: Tempo 0.2 on release - short: out_short, long: out_long"
    )

    jgbot.assert_press_and_release("out_short")

    jgbot.assert_no_more_events()


def test_on_release_long(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("tempo.xml")

    jgbot.press_button(
        "Default: Tempo 0.2 on release - short: out_short, long: out_long"
    )
    assert EventSpec("out_long", True) == jgbot.next_event()
    assert jgbot.button("out_long")

    jgbot.release_button(
        "Default: Tempo 0.2 on release - short: out_short, long: out_long"
    )
    assert EventSpec("out_long", False) == jgbot.next_event()
    assert not jgbot.button("out_long")

    jgbot.assert_no_more_events()


def test_long_press_switches_mode_repeatedly(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("tempo.xml")

    assert jgbot.current_mode() == "Default"
    switch_mode = (
        "Default: [Tempo 0.2 on release - long: Switch to Second], "
        "Second: [Tempo 0.2 on release - long: Switch to Default]"
    )
    jgbot.press_button(switch_mode)
    jgbot.wait(LONG_HOLD_S)
    jgbot.release_button(switch_mode)
    assert jgbot.current_mode() == "Second"
    jgbot.press_button(switch_mode)
    jgbot.wait(LONG_HOLD_S)
    jgbot.release_button(switch_mode)
    assert jgbot.current_mode() == "Default"
