# SPDX-License-Identifier: GPL-3.0-only

import uuid

import gremlin.profile
from action_plugins import merge_axis

from .conftest import JoystickGremlinBot


def set_merge_mode(
    profile: gremlin.profile.Profile, mode: merge_axis.MergeOperation
) -> None:
    k_merge_action_id = uuid.UUID("3c3ab772-a723-4ccb-a4ca-cf09061aa4d1")
    action = profile.library.get_action(k_merge_action_id)
    assert isinstance(action, merge_axis.MergeAxisData)
    action.operation = mode


def _set_inputs_and_get_merged_value(
    jgbot: JoystickGremlinBot, first: float, second: float
) -> float:
    jgbot.set_axis_absolute("Merge 1st input: out_merged", first)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", second)
    return jgbot.axis("out_merged")


def test_average(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.Average)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.25
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.0

    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == -0.25


def test_maximum(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.Maximum)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, -1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, 1.0) == -0.5


def test_minimum(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.Minimum)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, 1.0) == 0.5


def test_sum(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.Sum)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, -1.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, -0.25, 0.75) == -0.25


def test_bidirectional(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.Bidirectional)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == 0.25
    assert _set_inputs_and_get_merged_value(jgbot, -0.25, 0.75) == -0.25


def test_maximum_deflection(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.MaximumDeflection)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0

    # Equal magnitudes resolve to the 2nd axis
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, -0.25, 0.75) == -0.375


def test_closest_to_center(jgbot: JoystickGremlinBot) -> None:
    jgbot.load_profile("merge_axis.xml")
    set_merge_mode(jgbot.profile, merge_axis.MergeOperation.ClosestToCenter)

    assert _set_inputs_and_get_merged_value(jgbot, 0.0, 0.0) == 0.0

    # Equal magnitudes resolve to the 2nd axis
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, -1.0, -1.0) == 0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 1.0) == -0.5
    assert _set_inputs_and_get_merged_value(jgbot, 1.0, 0.0) == 0.0
    assert _set_inputs_and_get_merged_value(jgbot, -0.25, 0.75) == 0.125
