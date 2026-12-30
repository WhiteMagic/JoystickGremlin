# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

import pathlib
from collections.abc import (
    Callable,
    Iterator,
)
from itertools import pairwise
from typing import cast

import pytest
import pytestqt.qtbot

from action_plugins.condition import ConditionData
from action_plugins.description import DescriptionData
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.root import RootData
from action_plugins.tempo import TempoData
from action_plugins.virtual_button import VirtualButtonData
from gremlin import shared_state
from gremlin.base_classes import AbstractActionData
from gremlin.profile import (
    InputItem,
    Library,
    Profile,
)
from gremlin.types import (
    ActionInsertionMode,
    InputType,
)
from gremlin.ui.action_model import ActionModel
from gremlin.ui.input_item_notifier import InputItemNotifier
from gremlin.ui.profile import (
    ActionSequenceModel,
    InputItemModel,
)
from test.unit.conftest import get_fake_device_guid


def _get_action_by_label(profile: Profile, label: str) -> AbstractActionData:
    """Returns the action with the given label."""
    (action,) = profile.library.actions_by_predicate(
        lambda action: action.action_label == label
    )
    return action


def _get_root_actions(profile: Profile) -> list[AbstractActionData]:
    return profile.library.actions_by_predicate(lambda action: action.tag == "root")


def _get_action_model_by_label(profile: Profile, label: str) -> ActionModel:
    """Returns the editor model of the action with the given label."""
    action = _get_action_by_label(profile, label)
    for input_items in profile.inputs.values():
        for input_item in input_items:
            for root_action in input_item.action_sequences:
                sequence_model = ActionSequenceModel(input_item, root_action)
                pending = [cast("ActionModel", sequence_model.rootAction)]
                while pending:
                    model = pending.pop()
                    if model.action_data is action:
                        return model
                    for selector in set(model.action_data.get_actions()[1]):
                        pending.extend(model.getActions(selector))
    raise LookupError(label)


def _get_first_child_model(sequence_model: ActionSequenceModel) -> ActionModel:
    root_model = cast("ActionModel", sequence_model.rootAction)
    return root_model.getActions("children")[0]


@pytest.fixture
def profile(
    xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Profile]:
    profile = Profile()
    profile.from_xml(xml_dir / "library_filter.xml")
    monkeypatch.setattr(shared_state, "current_profile", profile)
    yield profile
    InputItemNotifier().flush()


@pytest.mark.parametrize(
    ("action_label", "target_label", "insertion_mode", "expected"),
    [
        ("Gear", "Throttle detent", "link", True),
        ("Throttle curve", "Shields", "link", False),
        ("Afterburner", "Shield control", "link", True),
        ("Shield control", "Shields", "link", False),
        ("Shield control", "Shields", "copy", True),
        ("Spare chain", "Shields", "link", True),
        ("Spare chain", "Root", "link", False),
    ],
    ids=[
        "matching-type",
        "mismatching-type",
        "button-below-virtual-button",
        "link-inside-own-subtree",
        "copy-inside-own-subtree",
        "not-assigned-matching-type",
        "not-assigned-mismatching-type",
    ],
)
def test_action_validity_for_insertion_follows_type_and_subtree(
    profile: Profile,
    action_label: str,
    target_label: str,
    insertion_mode: str,
    expected: bool,
) -> None:
    action = _get_action_by_label(profile, action_label)
    target = _get_action_model_by_label(profile, target_label)

    assert target.isActionValidForInsertion(str(action.id), insertion_mode) is expected


@pytest.mark.parametrize(
    ("source_label", "target_label", "insertion_mode", "inserted_labels", "keeps_ids"),
    [
        ("Front", "Gear up", "link", ["Front"], True),
        ("Front", "Gear up", "copy", ["Front"], False),
        ("Throttle", "Root", "link", ["Throttle curve", "Throttle detent"], True),
        ("Throttle", "Root", "copy", ["Throttle curve", "Throttle detent"], False),
    ],
    ids=["link", "copy", "link-sequence", "copy-sequence"],
)
def test_insert_action_links_or_copies_into_container(
    profile: Profile,
    source_label: str,
    target_label: str,
    insertion_mode: str,
    inserted_labels: list[str],
    keeps_ids: bool,
) -> None:
    source = _get_action_by_label(profile, source_label)
    original_ids = [
        _get_action_by_label(profile, label).id for label in inserted_labels
    ]
    target = _get_action_model_by_label(profile, target_label)
    root_count = len(_get_root_actions(profile))

    target.insertAction(
        action_id=str(source.id),
        container="children",
        position=0,
        insertion_mode=insertion_mode,
    )

    inserted = target.action_data.get_actions("children")[0][: len(inserted_labels)]
    assert [action.action_label for action in inserted] == inserted_labels
    assert [action.id in original_ids for action in inserted] == [keeps_ids] * len(
        inserted
    )
    assert len(_get_root_actions(profile)) == root_count


@pytest.mark.parametrize(
    ("source_label", "child_label", "description"),
    [("Fire", "Fire", ""), ("Gear up", "Gear", "Gear up")],
    ids=["action", "sequence"],
)
@pytest.mark.parametrize(
    ("insertion_mode", "keeps_id"),
    [("link", True), ("copy", False)],
    ids=["link", "copy"],
)
def test_new_sequence_from_existing_action_works(
    profile: Profile,
    source_label: str,
    child_label: str,
    description: str,
    insertion_mode: str,
    keeps_id: bool,
) -> None:
    source = _get_action_by_label(profile, source_label)
    original_child = _get_action_by_label(profile, child_label)
    input_item = cast(
        "InputItem",
        # Button 4 has no sequences in library_filter.xml.
        profile.get_input_item(
            device_guid=get_fake_device_guid(is_virtual=False).uuid,
            input_type=InputType.JoystickButton,
            input_id=4,
            mode="Default",
            create_if_missing=True,
        ),
    )

    InputItemModel(input_item).createActionSequenceFromExistingActionAtIndex(
        action_id=str(source.id), insertion_mode=insertion_mode, index=0
    )

    (root_action,) = input_item.action_sequences
    (child,) = root_action.get_actions("children")[0]
    assert root_action.description == description
    assert child.action_label == child_label
    assert (child.id == original_child.id) is keeps_id


@pytest.mark.parametrize(
    (
        "source_label",
        "target_label",
        "insertion_mode",
        "default_labelled",
        "inserted_labels",
    ),
    [
        ("Gear up", "Shield control", "copy", ["Gear"], ["Gear up"]),
        ("Gear up", "Shield control", "copy", [], ["Gear"]),
        ("Gear up", "Shield control", "link", ["Gear"], ["Description"]),
        ("Fire", "Shield control", "copy", ["Fire"], ["Description"]),
        ("Gear up", "Shield control", "copy", ["Gear up", "Gear"], ["Description"]),
        (
            "Throttle",
            "Root",
            "copy",
            ["Throttle curve"],
            ["Response Curve", "Throttle detent"],
        ),
    ],
    ids=[
        "copy-default-label",
        "copy-custom-label",
        "link",
        "non-root",
        "no-description",
        "multiple-children",
    ],
)
def test_copied_sequence_labels_its_single_default_labelled_action(
    profile: Profile,
    source_label: str,
    target_label: str,
    insertion_mode: str,
    default_labelled: list[str],
    inserted_labels: list[str],
) -> None:
    source = _get_action_by_label(profile, source_label)
    target = _get_action_model_by_label(profile, target_label)
    for label in default_labelled:
        action = _get_action_by_label(profile, label)
        action.action_label = type(action).name

    target.insertAction(
        action_id=str(source.id),
        container="children",
        position=0,
        insertion_mode=insertion_mode,
    )

    inserted = target.action_data.get_actions("children")[0][: len(inserted_labels)]
    assert [action.action_label for action in inserted] == inserted_labels


def test_occurence_count_increases_when_sharing_action(
    profile: Profile, qtbot: pytestqt.qtbot.QtBot
) -> None:
    front = _get_action_model_by_label(profile, "Front")
    target = _get_action_model_by_label(profile, "Gear up")
    count = front.occurrenceCount

    target.insertAction(
        action_id=front.id,
        container="children",
        position=0,
        insertion_mode="link",
    )
    with qtbot.waitSignal(front.occurrenceCountChanged):
        InputItemNotifier().flush()

    assert front.occurrenceCount == count + 1


def test_remove_action_in_shared_container_removes_clicked_action(
    profile: Profile,
) -> None:
    tempo = TempoData()
    profile.library.add_action(tempo)
    for label in ["X", "Y", "Z"]:
        action = DescriptionData()
        action.action_label = label
        profile.library.add_action(action)
        tempo.insert_action(action, "short")
    input_item = cast(
        "InputItem",
        # Button 4 has no sequences in library_filter.xml.
        profile.get_input_item(
            device_guid=get_fake_device_guid(is_virtual=False).uuid,
            input_type=InputType.JoystickButton,
            input_id=4,
            mode="Default",
            create_if_missing=True,
        ),
    )
    for index in range(2):
        input_item.create_action_sequence_at_index(index).insert_action(
            tempo, "children"
        )
    input_item_model = InputItemModel(input_item)
    sequence_models = cast("list[ActionSequenceModel]", input_item_model.sequences)

    for sequence_model, label in zip(sequence_models, ["X", "Y"], strict=True):
        tempo_model = _get_first_child_model(sequence_model)
        (clicked,) = [
            model
            for model in tempo_model.getActions("short")
            if model.action_data.action_label == label
        ]
        tempo_model.removeAction(clicked.sequence_index.index)
        InputItemNotifier().flush()

    shown_labels = [
        [
            model.action_data.action_label
            for model in _get_first_child_model(sequence_model).getActions("short")
        ]
        for sequence_model in sequence_models
    ]
    input_item_model.dispose()

    assert [action.action_label for action in tempo.get_actions("short")[0]] == ["Z"]
    assert shown_labels == [["Z"], ["Z"]]


@pytest.mark.parametrize(
    (
        "create_action",
        "use_count",
        "uses_in_virtual_button",
        "uses_in_action_sequence",
    ),
    [
        (lambda: MapToVjoyData(InputType.JoystickAxis), 1, 0, 1),
        (ConditionData, 1, 1, 0),
        (ConditionData, 2, 0, 2),
    ],
    ids=["vjoy-axis", "condition-used-once", "condition-used-twice"],
)
def test_action_moves_into_virtual_button_only_if_it_fits(
    profile: Profile,
    create_action: Callable[[], AbstractActionData],
    use_count: int,
    uses_in_virtual_button: int,
    uses_in_action_sequence: int,
) -> None:
    action = create_action()
    virtual_button = VirtualButtonData(InputType.JoystickAxis)
    # Axis 2 has an empty action sequence in library_filter.xml.
    input_item = cast(
        "InputItem",
        profile.get_input_item(
            device_guid=get_fake_device_guid(is_virtual=False).uuid,
            input_type=InputType.JoystickAxis,
            input_id=2,
            mode="Default",
        ),
    )
    (root_action,) = input_item.action_sequences
    for entry in [action, virtual_button]:
        profile.library.add_action(entry)
    for child in [virtual_button] + [action] * use_count:
        root_action.insert_action(child, "children")
    sequence_model = ActionSequenceModel(input_item, root_action)
    root_model = cast("ActionModel", sequence_model.rootAction)
    virtual_button_model, action_model, *_ = root_model.getActions("children")

    virtual_button_model.dropAction(action_model.sequence_index.index, "children", 0)

    assert virtual_button.children.count(action) == uses_in_virtual_button
    assert root_action.children.count(action) == uses_in_action_sequence


@pytest.mark.parametrize(
    (
        "create_holder",
        "create_child",
        "condition_count",
        "insertion_mode",
        "container_type",
        "expected",
    ),
    [
        (
            lambda: RootData(InputType.JoystickAxis),
            DescriptionData,
            1,
            ActionInsertionMode.Link,
            InputType.JoystickAxis,
            True,
        ),
        (
            lambda: RootData(InputType.JoystickAxis),
            DescriptionData,
            1,
            ActionInsertionMode.Link,
            InputType.JoystickButton,
            False,
        ),
        (
            lambda: RootData(InputType.JoystickAxis),
            DescriptionData,
            2,
            ActionInsertionMode.Link,
            InputType.JoystickButton,
            False,
        ),
        (
            TempoData,
            DescriptionData,
            1,
            ActionInsertionMode.Link,
            InputType.JoystickAxis,
            False,
        ),
        (
            ConditionData,
            DescriptionData,
            1,
            ActionInsertionMode.Link,
            InputType.JoystickAxis,
            True,
        ),
        (
            lambda: RootData(InputType.JoystickAxis),
            DescriptionData,
            1,
            ActionInsertionMode.Copy,
            InputType.JoystickButton,
            True,
        ),
        (
            lambda: RootData(InputType.JoystickAxis),
            lambda: MapToVjoyData(InputType.JoystickAxis),
            1,
            ActionInsertionMode.Copy,
            InputType.JoystickButton,
            False,
        ),
    ],
    ids=[
        "link-to-same-behavior",
        "link-to-other-behavior",
        "link-inside-another-condition",
        "link-used-in-unassigned-tempo",
        "link-used-in-unassigned-condition",
        "copy-to-other-behavior",
        "copy-holding-vjoy-axis",
    ],
)
def test_used_condition_is_linked_under_one_behavior_and_copied_where_it_fits(
    create_holder: Callable[[], AbstractActionData],
    create_child: Callable[[], AbstractActionData],
    condition_count: int,
    insertion_mode: ActionInsertionMode,
    container_type: InputType,
    expected: bool,
) -> None:
    library = Library()
    child = create_child()
    conditions = [ConditionData() for _ in range(condition_count)]
    for held_action, condition in pairwise([child, *conditions]):
        condition.insert_action(held_action, "true")
    # Only the innermost Condition is used, the outermost one is inserted.
    holder = create_holder()
    holder.insert_action(conditions[0], holder._valid_selectors()[0])
    for action in [child, *conditions, holder]:
        library.add_action(action)

    assert (
        library.is_action_valid_for_insertion(
            action=conditions[-1],
            insertion_mode=insertion_mode,
            container_type=container_type,
            container_owner=None,
        )
        is expected
    )
