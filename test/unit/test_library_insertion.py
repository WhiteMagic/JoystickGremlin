# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import (
    Callable,
)
from itertools import pairwise

import pytest
import pytestqt.qtbot

from action_plugins.condition import ConditionData
from action_plugins.description import DescriptionData
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.root import RootData
from action_plugins.tempo import TempoData
from action_plugins.virtual_button import VirtualButtonData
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
from test.fake_devices import get_fake_device_guid
from test.unit.helpers import (
    get_action_by_label,
    get_physical_input_item,
    get_root_model,
    get_sequence_models,
)


def _get_root_actions(profile: Profile) -> list[AbstractActionData]:
    return profile.library.actions_by_predicate(lambda action: action.tag == "root")


def _get_action_model_by_label(profile: Profile, label: str) -> ActionModel:
    """Returns the editor model of the action with the given label."""
    action = get_action_by_label(profile, label)
    for input_items in profile.inputs.values():
        for input_item in input_items:
            for root_action in input_item.action_sequences:
                sequence_model = ActionSequenceModel(input_item, root_action)
                pending = [get_root_model(sequence_model)]
                while pending:
                    model = pending.pop()
                    if model.action_data is action:
                        return model
                    for selector in set(model.action_data.get_actions()[1]):
                        pending.extend(model.getActions(selector))
    raise LookupError(label)


def _get_child_model_by_label(
    sequence_model: ActionSequenceModel, label: str
) -> ActionModel:
    root_model = get_root_model(sequence_model)
    (child_model,) = [
        model
        for model in root_model.getActions("children")
        if model.action_data.action_label == label
    ]
    return child_model


def _get_labels(action: AbstractActionData, selector: str) -> list[str]:
    return [child.action_label for child in action.get_actions(selector)[0]]


def _get_linked_sequence_models(
    profile: Profile,
    create_input_item_model: Callable[[InputItem], InputItemModel],
) -> tuple[ActionSequenceModel, ActionModel, ActionModel, ActionModel]:
    """Returns the "Linked" action sequence, its Tempo, and both displays of "Weapons".

    The first display is inside the Tempo, the second next to it.
    """
    input_item_model = create_input_item_model(
        get_physical_input_item(profile, InputType.JoystickButton, 4)
    )
    (sequence_model,) = get_sequence_models(input_item_model)
    root_model = get_root_model(sequence_model)
    tempo_model, second_display, _ = root_model.getActions("children")
    (first_display,) = tempo_model.getActions("short")
    return sequence_model, tempo_model, first_display, second_display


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
    load_profile: Callable[[str], Profile],
    action_label: str,
    target_label: str,
    insertion_mode: str,
    expected: bool,
) -> None:
    profile = load_profile("library_filter.xml")
    action = get_action_by_label(profile, action_label)
    target = _get_action_model_by_label(profile, target_label)

    assert target.isActionValidForInsertion(str(action.id), insertion_mode) is expected


@pytest.mark.parametrize(
    ("source_label", "target_label", "insertion_mode", "inserted_labels", "keeps_ids"),
    [
        ("Front", "Gear up", "link", ["Front"], True),
        ("Front", "Gear up", "copy", ["Front"], False),
        ("Throttle", "Root", "link", ["Throttle"], True),
        ("Throttle", "Root", "copy", ["Throttle curve", "Throttle detent"], False),
    ],
    ids=["link", "copy", "link-sequence", "copy-sequence"],
)
def test_insert_action_links_or_copies_into_container(
    load_profile: Callable[[str], Profile],
    source_label: str,
    target_label: str,
    insertion_mode: str,
    inserted_labels: list[str],
    keeps_ids: bool,
) -> None:
    profile = load_profile("library_filter.xml")
    source = get_action_by_label(profile, source_label)
    original_ids = [get_action_by_label(profile, label).id for label in inserted_labels]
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
    (
        "source_label",
        "insertion_mode",
        "child_label",
        "description",
        "keeps_id",
        "keeps_root",
    ),
    [
        ("Fire", "link", "Fire", "", True, False),
        ("Fire", "copy", "Fire", "", False, False),
        ("Gear up", "link", "Gear", "Gear up", True, True),
        ("Gear up", "copy", "Gear", "Gear up", False, False),
    ],
    ids=["link", "copy", "link-sequence", "copy-sequence"],
)
def test_new_sequence_from_existing_action_works(
    load_profile: Callable[[str], Profile],
    source_label: str,
    insertion_mode: str,
    child_label: str,
    description: str,
    keeps_id: bool,
    keeps_root: bool,
) -> None:
    profile = load_profile("library_filter.xml")
    source = get_action_by_label(profile, source_label)
    original_child = get_action_by_label(profile, child_label)
    # Button 4 has no sequences in library_filter.xml.
    input_item = profile.get_or_create_input_item(
        device_guid=get_fake_device_guid(is_virtual=False).uuid,
        input_type=InputType.JoystickButton,
        input_id=4,
        mode="Default",
    )

    InputItemModel(input_item).createActionSequenceFromExistingActionAtIndex(
        action_id=str(source.id), insertion_mode=insertion_mode, index=0
    )

    (root_action,) = input_item.action_sequences
    (child,) = root_action.get_actions("children")[0]
    assert root_action.description == description
    assert child.action_label == child_label
    assert (child.id == original_child.id) is keeps_id
    assert (root_action is source) is keeps_root


def test_input_rejects_linking_action_sequence_it_already_uses(
    load_profile: Callable[[str], Profile],
) -> None:
    profile = load_profile("library_filter.xml")
    gear_up = get_action_by_label(profile, "Gear up")
    (input_item,) = profile.input_items_using_action(gear_up)
    input_item_model = InputItemModel(input_item)

    assert not input_item_model.isActionValidForInsertion(str(gear_up.id), "link")
    assert input_item_model.isActionValidForInsertion(str(gear_up.id), "copy")


@pytest.mark.parametrize(
    (
        "source_label",
        "target_label",
        "default_labelled",
        "inserted_labels",
    ),
    [
        ("Gear up", "Shield control", ["Gear"], ["Gear up"]),
        ("Gear up", "Shield control", [], ["Gear"]),
        ("Fire", "Shield control", ["Fire"], ["Description"]),
        ("Gear up", "Shield control", ["Gear up", "Gear"], ["Description"]),
        (
            "Throttle",
            "Root",
            ["Throttle curve"],
            ["Response Curve", "Throttle detent"],
        ),
    ],
    ids=[
        "copy-default-label",
        "copy-custom-label",
        "non-root",
        "no-description",
        "multiple-children",
    ],
)
def test_copied_sequence_labels_its_single_default_labelled_action(
    load_profile: Callable[[str], Profile],
    source_label: str,
    target_label: str,
    default_labelled: list[str],
    inserted_labels: list[str],
) -> None:
    profile = load_profile("library_filter.xml")
    source = get_action_by_label(profile, source_label)
    target = _get_action_model_by_label(profile, target_label)
    for label in default_labelled:
        action = get_action_by_label(profile, label)
        action.action_label = type(action).name

    target.insertAction(
        action_id=str(source.id),
        container="children",
        position=0,
        insertion_mode="copy",
    )

    inserted = target.action_data.get_actions("children")[0][: len(inserted_labels)]
    assert [action.action_label for action in inserted] == inserted_labels


def test_occurence_count_increases_when_sharing_action(
    load_profile: Callable[[str], Profile],
    qtbot: pytestqt.qtbot.QtBot,
) -> None:
    profile = load_profile("library_filter.xml")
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


@pytest.mark.parametrize(
    ("container_label", "selector", "removed_labels", "remaining_labels"),
    [
        ("Shared tempo", "short", ["x", "y"], ["z"]),
        ("Weapons", "children", ["a", "b"], ["c"]),
    ],
    ids=["tempo", "linked-action-sequence"],
)
def test_remove_action_in_shared_container_removes_it_everywhere(
    load_profile: Callable[[str], Profile],
    create_input_item_model: Callable[[InputItem], InputItemModel],
    container_label: str,
    selector: str,
    removed_labels: list[str],
    remaining_labels: list[str],
) -> None:
    profile = load_profile("library_linked_sequences.xml")
    container = get_action_by_label(profile, container_label)
    # Both action sequences of button 6 hold both shared containers.
    input_item = get_physical_input_item(profile, InputType.JoystickButton, 6)
    input_item_model = create_input_item_model(input_item)
    sequence_models = get_sequence_models(input_item_model)

    for sequence_model, label in zip(sequence_models, removed_labels, strict=True):
        container_model = _get_child_model_by_label(sequence_model, container_label)
        (clicked,) = [
            model
            for model in container_model.getActions(selector)
            if model.action_data.action_label == label
        ]
        container_model.removeAction(clicked.sequence_index.index)
        InputItemNotifier().flush()

    shown_labels = [
        [
            model.action_data.action_label
            for model in _get_child_model_by_label(
                sequence_model, container_label
            ).getActions(selector)
        ]
        for sequence_model in sequence_models
    ]

    assert _get_labels(container, selector) == remaining_labels
    assert shown_labels == [remaining_labels] * 2


def test_move_action_into_linked_action_sequence_it_holds_is_rejected(
    load_profile: Callable[[str], Profile],
    create_input_item_model: Callable[[InputItem], InputItemModel],
) -> None:
    profile = load_profile("library_linked_sequences.xml")
    sequence_model, tempo_model, _, second_display = _get_linked_sequence_models(
        profile, create_input_item_model
    )

    second_display.dropAction(tempo_model.sequence_index.index, "children", 0)

    assert _get_labels(second_display.action_data, "children") == ["a", "b", "c"]
    assert _get_labels(sequence_model.root_action, "children") == [
        "Tempo 3",
        "Weapons",
        "Root",
    ]


def test_move_between_displays_of_linked_action_sequence_uses_drop_position(
    load_profile: Callable[[str], Profile],
    create_input_item_model: Callable[[InputItem], InputItemModel],
) -> None:
    profile = load_profile("library_linked_sequences.xml")
    _, _, first_display, second_display = _get_linked_sequence_models(
        profile, create_input_item_model
    )
    moved = first_display.getActions("children")[0]

    second_display.dropAction(moved.sequence_index.index, "children", 3)

    assert _get_labels(second_display.action_data, "children") == ["b", "c", "a"]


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
    load_profile: Callable[[str], Profile],
    create_action: Callable[[], AbstractActionData],
    use_count: int,
    uses_in_virtual_button: int,
    uses_in_action_sequence: int,
) -> None:
    profile = load_profile("library_filter.xml")
    action = create_action()
    virtual_button = VirtualButtonData(InputType.JoystickAxis)
    # Axis 2 has an empty action sequence in library_filter.xml.
    input_item = get_physical_input_item(profile, InputType.JoystickAxis, 2)
    (root_action,) = input_item.action_sequences
    for entry in [action, virtual_button]:
        profile.library.add_action(entry)
    for child in [virtual_button] + [action] * use_count:
        root_action.insert_action(child, "children")
    sequence_model = ActionSequenceModel(input_item, root_action)
    root_model = get_root_model(sequence_model)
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
