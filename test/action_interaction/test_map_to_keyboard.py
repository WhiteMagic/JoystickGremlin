# SPDX-License-Identifier: GPL-3.0-only


from gremlin.input_cache import Keyboard

from .conftest import JoystickGremlinBot


def test_single_key(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("map_to_keyboard.xml")
    Keyboard()._keyboard_state = {}

    assert not Keyboard().is_pressed("k")
    jgbot.press_button("Map to K")
    jgbot.wait(0.01)
    assert Keyboard().is_pressed("k")
    jgbot.release_button("Map to K")
    jgbot.wait(0.01)
    assert not Keyboard().is_pressed("k")


def test_key_combination(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("map_to_keyboard.xml")

    assert not Keyboard().is_pressed("right shift2")
    assert not Keyboard().is_pressed("m")

    jgbot.press_button("Map to RShift + M")
    jgbot.wait(0.01)
    assert Keyboard().is_pressed("right shift2")
    assert Keyboard().is_pressed("m")

    jgbot.release_button("Map to RShift + M")
    jgbot.wait(0.01)
    assert not Keyboard().is_pressed("right shift2")
    assert not Keyboard().is_pressed("m")


def test_sequential(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("map_to_keyboard.xml")
    Keyboard()._keyboard_state = {}

    assert not Keyboard().is_pressed("o")
    jgbot.tap_button("Chain 1: Press O 2: Release O")
    jgbot.wait(0.01)
    print(Keyboard()._keyboard_state)
    assert Keyboard().is_pressed("o")
    jgbot.tap_button("Chain 1: Press O 2: Release O")
    jgbot.wait(0.01)
    assert not Keyboard().is_pressed("o")
    jgbot.tap_button("Chain 1: Press O 2: Release O")
    jgbot.wait(0.01)
    assert Keyboard().is_pressed("o")
    jgbot.tap_button("Chain 1: Press O 2: Release O")
    jgbot.wait(0.01)
    assert not Keyboard().is_pressed("o")
