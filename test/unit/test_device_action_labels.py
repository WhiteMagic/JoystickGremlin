# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import Callable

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
    load_profile: Callable[[str], Profile],
    file_name: str,
    input_id: int,
    labels: list[str],
) -> None:
    profile = load_profile(file_name)

    (input_item,) = [
        item
        for items in profile.inputs.values()
        for item in items
        if item.input_id == input_id
    ]

    assert _action_labels_from_item(input_item) == labels
