# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

import pathlib

import pytest

from gremlin.profile import Profile
from gremlin.ui.device import _action_labels_from_item


@pytest.mark.parametrize(
    ("file_name", "input_id", "labels"),
    [
        # Tempo holds the same Description in both its short and long container.
        (
            "profile_hierarchy.xml",
            1,
            ["Description", "Tempo", "Description", "Description", "Description"],
        ),
        # The Tempo and the action sequence hold the same linked action sequence.
        ("library_linked_sequences.xml", 4, ["Tempo", *["Description"] * 7]),
    ],
    ids=["nested-actions", "linked-sequences"],
)
def test_action_labels_dfs_order(
    xml_dir: pathlib.Path, file_name: str, input_id: int, labels: list[str]
) -> None:
    profile = Profile()
    profile.from_xml(xml_dir / file_name)

    (input_item,) = [
        item
        for items in profile.inputs.values()
        for item in items
        if item.input_id == input_id
    ]

    assert _action_labels_from_item(input_item) == labels
