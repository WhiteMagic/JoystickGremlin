# SPDX-License-Identifier: GPL-3.0-only


from .conftest import (
    EventSpec,
    JoystickGremlinBot,
)


def test_short_press(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("smart_toggle.xml")

    # Check that tapping the button toggles the output on and off.
    assert not jgbot.button("out_button")
    jgbot.press_button("Smart Toggle 0.2: out_button")
    assert jgbot.button("out_button")
    jgbot.release_button("Smart Toggle 0.2: out_button")
    assert jgbot.button("out_button")
    jgbot.press_button("Smart Toggle 0.2: out_button")
    assert jgbot.button("out_button")
    jgbot.release_button("Smart Toggle 0.2: out_button")
    assert not jgbot.button("out_button")

    # Ensure a short hold doesn't trigger the held behavior.
    jgbot.clear_events()
    jgbot.hold_button("Smart Toggle 0.2: out_button", 0.1)
    assert EventSpec("out_button", True) == jgbot.next_event()

    jgbot.assert_no_more_events()


def test_long_press(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("smart_toggle.xml")

    # Ensure holding and releasing the button after the threshold time
    # results in hold instead of toggle behavior.
    assert not jgbot.button("out_button")
    jgbot.hold_button("Smart Toggle 0.2: out_button", 0.25)
    jgbot.assert_press_and_release("out_button")

    jgbot.assert_no_more_events()
