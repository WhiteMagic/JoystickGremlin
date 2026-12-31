# SPDX-License-Identifier: GPL-3.0-only

from unittest import mock

from action_plugins.chain import ChainData, ChainFunctor
from gremlin.types import InputType
from test.unit.helpers import send_value


def test_release_after_timeout_reaches_pressed_sequence() -> None:
    action = ChainData()
    action.chain_sequences = [[], [], []]
    action.timeout = 1.0
    functor = ChainFunctor(action)

    with mock.patch("action_plugins.chain.time.time", return_value=1.0):
        for is_pressed in [True, False, True]:
            send_value(functor, InputType.JoystickButton, is_pressed)
    assert functor.current_index == 1

    # Hold longer than the timeout before releasing.
    with mock.patch("action_plugins.chain.time.time", return_value=2.0):
        send_value(functor, InputType.JoystickButton, False)

    assert functor.current_index == 2
