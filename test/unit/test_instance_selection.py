# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

import pathlib
from collections.abc import (
    Callable,
    Iterator,
)
from typing import cast
from xml.etree import ElementTree

import pytest
import pytestqt.qtbot

from action_plugins.dual_axis_deadzone import DualAxisDeadzoneModel
from action_plugins.merge_axis import MergeAxisModel
from gremlin import shared_state
from gremlin.base_classes import AbstractActionData
from gremlin.profile import (
    InputItem,
    Profile,
)
from gremlin.types import InputType
from gremlin.ui.action_model import ActionModel
from gremlin.ui.input_item_notifier import InputItemNotifier
from gremlin.ui.profile import (
    ActionSequenceModel,
    InputItemModel,
    LabelValueSelectionModel,
)
from test.unit.conftest import get_fake_device_guid


def _get_action_by_label(profile: Profile, label: str) -> AbstractActionData:
    """Returns the action with the given label."""
    (action,) = profile.library.actions_by_predicate(
        lambda action: action.action_label == label
    )
    return action


def _get_choices(model: LabelValueSelectionModel) -> list[str]:
    (label_role,) = [
        role for role, name in model.roleNames().items() if name == b"label"
    ]
    return [model.data(model.index(row), label_role) for row in range(model.rowCount())]


def _get_input_item(
    profile: Profile, input_id: int, mode: str = "Default"
) -> InputItem:
    """Returns the axis with the given id, created if missing."""
    return cast(
        "InputItem",
        profile.get_input_item(
            device_guid=get_fake_device_guid(is_virtual=False).uuid,
            input_type=InputType.JoystickAxis,
            input_id=input_id,
            mode=mode,
            create_if_missing=True,
        ),
    )


def _get_root_model(input_item_model: InputItemModel) -> ActionModel:
    (sequence_model,) = cast("list[ActionSequenceModel]", input_item_model.sequences)
    return cast("ActionModel", sequence_model.rootAction)


def _select_instance(
    profile: Profile,
    input_item_model: InputItemModel,
    instance_property: str,
    label: str,
) -> None:
    """Selects the labelled instance in the first action of the input's sequence."""
    (action_model,) = _get_root_model(input_item_model).getActions("children")
    setattr(
        action_model, instance_property, str(_get_action_by_label(profile, label).id)
    )


@pytest.fixture
def profile(
    xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Profile]:
    profile = Profile()
    profile.from_xml(xml_dir / "library_nested_instances.xml")
    monkeypatch.setattr(shared_state, "current_profile", profile)
    InputItemNotifier().flush()
    yield profile
    InputItemNotifier().flush()


@pytest.fixture
def create_input_item_model(
    profile: Profile,
) -> Iterator[Callable[[InputItem], InputItemModel]]:
    """Returns a factory for input item models, disposed when the test ends."""
    models = []

    def create(input_item: InputItem) -> InputItemModel:
        models.append(InputItemModel(input_item))
        return models[-1]

    yield create
    for model in models:
        model.dispose()


@pytest.mark.parametrize(
    (
        "input_id",
        "selector",
        "instance_property",
        "choices_property",
        "outer_label",
        "expected_choices",
    ),
    [
        (
            1,
            "children",
            "mergeAction",
            "mergeActionList",
            "Outer merge",
            ["Inner merge", "Other merge"],
        ),
        (
            2,
            "first",
            "deadzone",
            "deadzoneActionList",
            "Outer deadzone",
            ["Inner deadzone", "Other deadzone"],
        ),
    ],
    ids=["merge-axis", "dual-axis-deadzone"],
)
def test_instance_containing_the_current_one_cannot_be_selected(
    qtbot: pytestqt.qtbot.QtBot,
    profile: Profile,
    create_input_item_model: Callable[[InputItem], InputItemModel],
    input_id: int,
    selector: str,
    instance_property: str,
    choices_property: str,
    outer_label: str,
    expected_choices: list[str],
) -> None:
    input_item_model = create_input_item_model(_get_input_item(profile, input_id))
    root_model = _get_root_model(input_item_model)
    (outer_model,) = root_model.getActions("children")
    (inner_model,) = cast(
        "list[MergeAxisModel | DualAxisDeadzoneModel]",
        outer_model.getActions(selector),
    )
    before = ElementTree.tostring(profile.library.to_xml())

    assert _get_choices(getattr(inner_model, choices_property)) == expected_choices

    # An outdated dropdown can offer an instance that now contains the current one.
    outer_id = str(_get_action_by_label(profile, outer_label).id)
    # The signal puts the dropdown back to the current instance.
    with qtbot.waitSignal(inner_model.modelChanged):
        setattr(inner_model, instance_property, outer_id)

    assert ElementTree.tostring(profile.library.to_xml()) == before


@pytest.mark.parametrize(
    ("input_id", "instance_property", "outer_label", "other_label"),
    [
        (1, "mergeAction", "Outer merge", "Other merge"),
        (2, "deadzone", "Outer deadzone", "Other deadzone"),
    ],
    ids=["merge-axis", "dual-axis-deadzone"],
)
def test_deselected_instance_keeps_axis_used_in_another_mode(
    profile: Profile,
    create_input_item_model: Callable[[InputItem], InputItemModel],
    input_id: int,
    instance_property: str,
    outer_label: str,
    other_label: str,
) -> None:
    outer_action = _get_action_by_label(profile, outer_label)
    profile.modes.add_mode("Combat")
    _get_input_item(profile, input_id, "Combat").create_action_sequence_at_index(
        0
    ).insert_action(outer_action, "children")
    input_item_model = create_input_item_model(_get_input_item(profile, input_id))

    _select_instance(profile, input_item_model, instance_property, other_label)

    (selected_action,) = input_item_model.input_item.action_sequences[0].get_actions()[
        0
    ]
    assert selected_action is _get_action_by_label(profile, other_label)
    assert outer_action.is_valid()


@pytest.mark.parametrize(
    ("input_id", "instance_property", "outer_label", "other_label", "axes"),
    [
        (1, "mergeAction", "Outer merge", "Other merge", ("axis_in1", "axis_in2")),
        (2, "deadzone", "Outer deadzone", "Other deadzone", ("axis1", "axis2")),
    ],
    ids=["merge-axis", "dual-axis-deadzone"],
)
def test_deselecting_instance_in_shared_action_sequence_clears_both_axes(
    profile: Profile,
    create_input_item_model: Callable[[InputItem], InputItemModel],
    input_id: int,
    instance_property: str,
    outer_label: str,
    other_label: str,
    axes: tuple[str, str],
) -> None:
    outer_action = _get_action_by_label(profile, outer_label)
    input_item = _get_input_item(profile, input_id)
    # Input 3 is the second axis of both instances.
    _get_input_item(profile, 3).link_action_sequence_at_index(
        input_item.action_sequences[0], 0
    )
    input_item_model = create_input_item_model(input_item)

    _select_instance(profile, input_item_model, instance_property, other_label)

    assert [getattr(outer_action, axis).isValid for axis in axes] == [False, False]


def test_adding_merge_axis_to_itself_creates_new_instance(
    profile: Profile, create_input_item_model: Callable[[InputItem], InputItemModel]
) -> None:
    input_item_model = create_input_item_model(_get_input_item(profile, 1))
    (outer_model,) = _get_root_model(input_item_model).getActions("children")
    (inner_model,) = outer_model.getActions("children")

    previous_ids = set(profile.library.actions)

    # Inner merge is the library's first Merge Axis and thus the one to be reused.
    inner_model.appendAction("Merge Axis", "children")

    inner_action = _get_action_by_label(profile, "Inner merge")
    (new_action,) = inner_action.get_actions()[0]
    assert new_action.tag == "merge-axis"
    assert new_action.id not in previous_ids
    assert profile.library.has_action(new_action.id)


def test_reused_merge_axis_keeps_its_action_label(
    profile: Profile, create_input_item_model: Callable[[InputItem], InputItemModel]
) -> None:
    input_item_model = create_input_item_model(_get_input_item(profile, 1))

    _get_root_model(input_item_model).appendAction("Merge Axis", "children")

    _, reused_action = input_item_model.input_item.action_sequences[0].get_actions()[0]
    assert reused_action.action_label == "Inner merge"
