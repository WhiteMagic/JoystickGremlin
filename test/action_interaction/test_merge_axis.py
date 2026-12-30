# SPDX-License-Identifier: GPL-3.0-only

import uuid
from pathlib import Path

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


def test_average(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.Average)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.25
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == -0.25


def test_maximum(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.Maximum)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5


def test_minimum(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.Minimum)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == 0.5


def test_sum(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.Sum)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -0.25)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.75)
    assert jgbot.axis("out_merged") == -0.25


def test_bidirectional(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.Bidirectional)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.25

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -0.25)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.75)
    assert jgbot.axis("out_merged") == -0.25


def test_maximum_deflection(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.MaximumDeflection)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    # Equal magnitudes resolve to the 2nd axis
    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -0.25)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.75)
    assert jgbot.axis("out_merged") == -0.375


def test_closest_to_center(jgbot: JoystickGremlinBot, profile_dir: Path) -> None:
    jgbot.load_profile(profile_dir / "merge_axis.xml")
    set_merge_mode(jgbot._profile, merge_axis.MergeOperation.ClosestToCenter)

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 0.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    # Equal magnitudes resolve to the 2nd axis
    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", -1.0)
    assert jgbot.axis("out_merged") == 0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 1.0)
    assert jgbot.axis("out_merged") == -0.5

    jgbot.set_axis_absolute("Merge 1st input: out_merged", 1.0)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.0)
    assert jgbot.axis("out_merged") == 0.0

    jgbot.set_axis_absolute("Merge 1st input: out_merged", -0.25)
    jgbot.set_axis_absolute("Merge 2nd input: out_merged", 0.75)
    assert jgbot.axis("out_merged") == 0.125
