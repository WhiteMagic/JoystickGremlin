# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING

from gremlin.common import natural_key
from gremlin.ui.device import device_and_input_names

if TYPE_CHECKING:
    from gremlin.profile import (
        InputItem,
        Profile,
    )


@dataclasses.dataclass(frozen=True)
class AnnotatedInputItem:
    """An input item together with its display names."""

    device_name: str
    input_name: str
    input_item: InputItem

    @property
    def mode(self) -> str:
        return self.input_item.mode


def annotated_input_items_in_display_order(
    profile: Profile,
) -> list[AnnotatedInputItem]:
    """Returns input items with action sequences in mode, device and input order.

    Args:
        profile: the profile whose input items to list

    Returns:
        Input items with at least one action sequence in display order
    """
    entries = []
    for device_guid, input_items in profile.inputs.items():
        for input_item in input_items:
            if not input_item.action_sequences:
                continue
            device_name, input_name = device_and_input_names(
                device_guid, input_item.input_type, input_item.input_id
            )
            entries.append(
                (
                    device_guid,
                    AnnotatedInputItem(device_name, input_name, input_item),
                )
            )
    entries.sort(
        key=lambda entry: (
            natural_key(entry[1].mode),
            natural_key(entry[1].device_name),
            str(entry[0]),
            natural_key(entry[1].input_name),
        )
    )
    return [annotated_input_item for _, annotated_input_item in entries]
