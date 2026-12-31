# SPDX-License-Identifier: GPL-3.0-only


from .conftest import (
    JoystickGremlinBot,
)


def test_basic(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("condition.xml")

    jgbot.press_button("Condition condition_button pressed - true: out_a, false: out_b")
    assert not jgbot.button("out_a")
    assert jgbot.button("out_b")
    jgbot.release_button(
        "Condition condition_button pressed - true: out_a, false: out_b"
    )

    jgbot.press_button("condition_button")
    jgbot.press_button("Condition condition_button pressed - true: out_a, false: out_b")
    assert jgbot.button("out_a")
    assert not jgbot.button("out_b")
    jgbot.release_button(
        "Condition condition_button pressed - true: out_a, false: out_b"
    )


def test_release_during(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("condition.xml")

    jgbot.press_button("condition_button")
    jgbot.press_button("Condition condition_button pressed - true: out_a, false: out_b")
    assert jgbot.button("out_a")
    assert not jgbot.button("out_b")
    jgbot.release_button("condition_button")
    jgbot.release_button(
        "Condition condition_button pressed - true: out_a, false: out_b"
    )
    assert not jgbot.button("out_a")
    assert not jgbot.button("out_b")

    jgbot.press_button("Condition condition_button pressed - true: out_a, false: out_b")
    assert not jgbot.button("out_a")
    assert jgbot.button("out_b")
    jgbot.release_button(
        "Condition condition_button pressed - true: out_a, false: out_b"
    )
    assert not jgbot.button("out_a")
    assert not jgbot.button("out_b")


def test_current_input(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("condition.xml")

    jgbot.press_button(
        "Condition self pressed - true: Macro out_macro on, false: Macro out_macro off"
    )
    jgbot.wait(0.01)
    assert jgbot.button("out_macro")
    # Release follows the press into the true branch whose macro is press-only.
    jgbot.release_button(
        "Condition self pressed - true: Macro out_macro on, false: Macro out_macro off"
    )
    jgbot.wait(0.01)
    assert jgbot.button("out_macro")


def test_condition_with_tempo(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("condition.xml")

    jgbot.press_button("condition_button")
    jgbot.press_button("Condition condition_button pressed - Tempo 0.1 [out_a, out_b]")
    jgbot.release_button(
        "Condition condition_button pressed - Tempo 0.1 [out_a, out_b]"
    )

    jgbot.assert_press_and_release("out_a")

    # Long press path.
    jgbot.press_button("condition_button")
    jgbot.press_button("Condition condition_button pressed - Tempo 0.1 [out_a, out_b]")
    jgbot.wait(0.15)
    assert jgbot.button("out_b")

    jgbot.release_button("condition_button")
    jgbot.release_button(
        "Condition condition_button pressed - Tempo 0.1 [out_a, out_b]"
    )
    assert not jgbot.button("out_b")
