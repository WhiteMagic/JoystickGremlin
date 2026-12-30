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

import pytest
import pytestqt.modeltest
import pytestqt.qtbot
from PySide6 import QtCore

from action_plugins.chain import ChainModel
from gremlin import (
    shared_state,
)
from gremlin.base_classes import AbstractActionData
from gremlin.profile import (
    InputItem,
    Profile,
)
from gremlin.signal import signal
from gremlin.types import (
    DataInsertionMode,
    InputType,
)
from gremlin.ui.action_model import ActionModel
from gremlin.ui.input_item_notifier import (
    DEBOUNCE_INTERVAL_MS,
    InputItemNotifier,
    notify_input_items_using_action,
)
from gremlin.ui.library import (
    LibraryFilterModel,
    LibraryModel,
)
from gremlin.ui.profile import (
    ActionSequenceModel,
    InputItemModel,
)
from test.unit.conftest import get_fake_device_guid

_MODEL_ROLES = {name.data().decode(): role for role, name in LibraryModel.roles.items()}

# Pause between simulated keystrokes, shorter than DEBOUNCE_INTERVAL_MS.
_TYPING_PAUSE_MS = 15

# Rows of library_filter.xml while no input item is selected and no filter is set.
_FILTER_PROFILE_ROWS = [
    "Gear up",
    "  Gear",
    "Landing",
    "  Lights · Keyboard",
    "Shield control",
    "  Shields",
    "    Front",
    "    Fire",
    "Throttle",
    "  Throttle curve",
    "  Throttle detent",
    "    Afterburner · vJoy 1 B3",
    "pJoy Pro - Y Axis - Default",
    "Not Assigned",
    "  Spare axis · vJoy 1 A1",
    "  Spare chain",
    "    0",
    "      Nested",
    "    1",
    "      Decoy",
]

LoadLibrary = Callable[[str], tuple[Profile, LibraryModel, LibraryFilterModel]]
ProfileChange = Callable[[Profile], None]


def _get_physical_input(
    profile: Profile, input_type: InputType, input_id: int
) -> InputItem:
    return profile.get_input_item(
        get_fake_device_guid(is_virtual=False).uuid, input_type, input_id, "Default"
    )


def _get_action_with_label(profile: Profile, label: str) -> AbstractActionData:
    """Returns the action with the given label."""
    (action,) = profile.library.actions_by_predicate(
        lambda action: action.action_label == label
    )
    return action


def _get_role_data_for_index(
    index: QtCore.QModelIndex | QtCore.QPersistentModelIndex, name: str
) -> str | bool | int:
    """Returns the value of a given role for a model index."""
    return index.model().data(index, _MODEL_ROLES[name])


def _get_tree_representation(
    model: QtCore.QAbstractItemModel,
    parent: QtCore.QModelIndex = QtCore.QModelIndex(),
    *,
    depth: int | None = None,
    role: str | None = None,
) -> list[str]:
    """Returns the labels below parent depth first, indented two spaces per level.

    Args:
        model: item model whose rows are listed
        parent: row whose descendants are listed, the top level if invalid
        depth: number of levels listed, all if None
        role: if given, only rows for which this role is true are listed
    """
    labels = []
    for row in range(model.rowCount(parent)):
        index = model.index(row, 0, parent)
        if role is None or _get_role_data_for_index(index, role):
            labels.append(model.data(index, _MODEL_ROLES["label"]))
        if depth != 1:
            child_depth = None if depth is None else depth - 1
            labels.extend(
                f"  {label}"
                for label in _get_tree_representation(
                    model, index, depth=child_depth, role=role
                )
            )
    return labels


def _get_rows_at_path_end(
    model: QtCore.QAbstractItemModel, *path: str
) -> list[QtCore.QModelIndex]:
    """Returns the rows reached by following the labels down from the top level.

    Each label is searched at any depth below the row the previous label matched,
    which has to be unique. The last label may match several rows. Without labels
    the invalid index of the top level is returned.
    """
    rows = [QtCore.QModelIndex()]
    for label in path:
        (parent,) = rows
        rows = model.match(
            model.index(0, 0, parent),
            _MODEL_ROLES["label"],
            label,
            -1,
            QtCore.Qt.MatchFlag.MatchExactly | QtCore.Qt.MatchFlag.MatchRecursive,
        )
    return rows


def _link_gear_into_landing(profile: Profile) -> None:
    _get_action_with_label(profile, "Landing").insert_action(
        _get_action_with_label(profile, "Gear"), "children"
    )
    signal.inputItemChanged.emit(
        _get_physical_input(profile, InputType.JoystickButton, 3)
    )


def _empty_landing(profile: Profile) -> None:
    _get_action_with_label(profile, "Landing").remove_action(0, "children")
    signal.reloadUi.emit()


def _fill_empty_axis_sequence(profile: Profile) -> None:
    _get_physical_input(profile, InputType.JoystickAxis, 2).action_sequences[
        0
    ].insert_action(_get_action_with_label(profile, "Throttle curve"), "children")
    signal.reloadUi.emit()


def _retarget_afterburner(profile: Profile) -> None:
    _get_action_with_label(profile, "Afterburner").vjoy_input_id = 4
    signal.reloadUi.emit()


def _clear_shield_control_description(profile: Profile) -> None:
    action = _get_action_with_label(profile, "Shield control")
    action.action_label = ""
    notify_input_items_using_action(action, debounce=True)


def _remove_shields_step(profile: Profile) -> None:
    input_item_model = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )
    (sequence_model,) = cast("list[ActionSequenceModel]", input_item_model.sequences)
    root_model = cast("ActionModel", sequence_model.rootAction)
    (chain_model,) = root_model.getActions("children")
    cast("ChainModel", chain_model).removeSequence(0)
    input_item_model.dispose()


def _rename_alpha_mode(profile: Profile) -> None:
    profile.modes.rename_mode("Alpha", "Zulu")
    signal.modeRenamed.emit("Alpha", "Zulu")


@pytest.fixture
def load_library(
    xml_dir: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    qtmodeltester: pytestqt.modeltest.ModelTester,
) -> LoadLibrary:
    """Loads a profile, returning it, its library model and the filtered view.

    The model tester checks the item model contract on every change of the model.
    """

    def load(file_name: str) -> tuple[Profile, LibraryModel, LibraryFilterModel]:
        profile = Profile()
        profile.from_xml(xml_dir / file_name)
        monkeypatch.setattr(shared_state, "current_profile", profile)
        model = LibraryModel()
        model.viewOpen = True
        qtmodeltester.check(model)
        return profile, model, cast("LibraryFilterModel", model.filteredLibraryView)

    return load


@pytest.fixture
def notified_input_items() -> Iterator[list[InputItem]]:
    """Collects the input items inputItemChanged is emitted for."""
    input_items: list[InputItem] = []
    signal.inputItemChanged.connect(input_items.append)
    yield input_items
    signal.inputItemChanged.disconnect(input_items.append)
    InputItemNotifier().flush()


@pytest.mark.parametrize(
    ("input_type", "input_id", "hidden_rows"),
    [
        (
            InputType.JoystickButton,
            1,
            [
                "  Throttle curve",
                "pJoy Pro - Y Axis - Default",
                "  Spare axis · vJoy 1 A1",
            ],
        ),
        (
            InputType.JoystickAxis,
            2,
            ["Landing", "  Lights · Keyboard", "    Afterburner · vJoy 1 B3"],
        ),
        (InputType.JoystickAxis, 1, []),
    ],
    ids=["button", "axis", "axis-with-virtual-button-accepts-button"],
)
def test_library_input_selection_hides_incompatible_rows(
    load_library: LoadLibrary,
    input_type: InputType,
    input_id: int,
    hidden_rows: list[str],
) -> None:
    profile, model, view = load_library("library_filter.xml")

    model.inputItem = InputItemModel(_get_physical_input(profile, input_type, input_id))

    assert _get_tree_representation(view) == [
        row for row in _FILTER_PROFILE_ROWS if row not in hidden_rows
    ]


def test_library_hide_incompatible_toggle_works(
    load_library: LoadLibrary,
) -> None:
    profile, model, view = load_library("library_filter.xml")
    model.hideIncompatible = False

    model.inputItem = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )

    assert _get_tree_representation(view) == _FILTER_PROFILE_ROWS
    # Throttle and its detent are only shown as the ancestors of Afterburner.
    assert _get_tree_representation(view, role="typeMatchesCurrentInput") == [
        row
        for row in _FILTER_PROFILE_ROWS
        if row
        not in [
            "Throttle",
            "  Throttle curve",
            "  Throttle detent",
            "pJoy Pro - Y Axis - Default",
            "  Spare axis · vJoy 1 A1",
        ]
    ]


def test_library_no_selected_input_shows_all_rows(
    load_library: LoadLibrary,
) -> None:
    profile, model, view = load_library("library_filter.xml")
    model.inputItem = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )
    assert _get_tree_representation(view) != _FILTER_PROFILE_ROWS

    model.inputItem = None
    assert _get_tree_representation(view) == _FILTER_PROFILE_ROWS


@pytest.mark.parametrize(
    ("filter_text", "labels"),
    [
        ("front", ["Shield control", "  Shields", "    Front", "Not Assigned"]),
        (
            "shields",
            ["Shield control", "  Shields", "    Front", "    Fire", "Not Assigned"],
        ),
        (
            "map to",
            [
                "Landing",
                "  Lights · Keyboard",
                "Throttle",
                "  Throttle detent",
                "    Afterburner · vJoy 1 B3",
                "Not Assigned",
            ],
        ),
        ("weapons", ["Shield control", "  Shields", "    Fire", "Not Assigned"]),
        (" GEAR ", ["Gear up", "  Gear", "Not Assigned"]),
        ("button 2", ["Gear up", "  Gear", "Not Assigned"]),
        ("0", ["Not Assigned"]),
        ("nested", ["Not Assigned", "  Spare chain", "    0", "      Nested"]),
        (
            "throttle",
            [
                "Throttle",
                "  Throttle detent",
                "    Afterburner · vJoy 1 B3",
                "Not Assigned",
            ],
        ),
    ],
    ids=[
        "label-keeps-ancestors",
        "label-keeps-subtree",
        "action-type",
        "description-text",
        "case-and-whitespace",
        "input-path-of-described-sequence",
        "container-selector-not-matched",
        "not-assigned-keeps-ancestors",
        "incompatible-match-hidden",
    ],
)
def test_library_filter_works(
    load_library: LoadLibrary, filter_text: str, labels: list[str]
) -> None:
    profile, model, view = load_library("library_filter.xml")
    model.inputItem = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )

    model.filterText = filter_text
    assert _get_tree_representation(view) == labels


@pytest.mark.parametrize("cleared_text", ["", "   "], ids=["empty", "whitespace-only"])
def test_library_empty_filter_shows_all_rows(
    load_library: LoadLibrary, cleared_text: str
) -> None:
    _, model, view = load_library("library_filter.xml")
    model.filterText = "front"
    assert _get_tree_representation(view) != _FILTER_PROFILE_ROWS

    model.filterText = cleared_text

    assert _get_tree_representation(view) == _FILTER_PROFILE_ROWS


def test_library_action_rename_reapplies_filter(
    load_library: LoadLibrary, qtbot: pytestqt.qtbot.QtBot
) -> None:
    profile, model, view = load_library("library_filter.xml")
    model.filterText = "flares"

    action = _get_action_with_label(profile, "Lights")
    action.action_label = "Flares"
    with qtbot.waitSignal(model.dataChanged):
        notify_input_items_using_action(action, debounce=True)

    assert _get_tree_representation(view) == [
        "Landing",
        "  Flares · Keyboard",
        "Not Assigned",
    ]


def test_library_updates_once_after_label_edits_pause(
    load_library: LoadLibrary, qtbot: pytestqt.qtbot.QtBot
) -> None:
    profile, model, _ = load_library("library_filter.xml")
    input_item_model = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )
    (sequence_model,) = cast("list[ActionSequenceModel]", input_item_model.sequences)
    root_model = cast("ActionModel", sequence_model.rootAction)
    (chain_model,) = root_model.getActions("children")
    is_top_level_change = []
    model.dataChanged.connect(
        lambda first, _last: is_top_level_change.append(not first.parent().isValid())
    )

    for label in ("S", "So", "Som", "Some"):
        chain_model.actionLabel = label
        qtbot.wait(_TYPING_PAUSE_MS)
    assert is_top_level_change == []

    qtbot.waitUntil(lambda: is_top_level_change != [])
    # Wait for a bit to ensure there is only a single event emitted.
    qtbot.wait(DEBOUNCE_INTERVAL_MS)
    assert is_top_level_change.count(True) == 1
    input_item_model.dispose()


@pytest.mark.parametrize(
    ("file_name", "change"),
    [
        ("library_filter.xml", _link_gear_into_landing),
        ("library_filter.xml", _empty_landing),
        ("library_filter.xml", _fill_empty_axis_sequence),
        ("library_filter.xml", _retarget_afterburner),
        ("library_filter.xml", _clear_shield_control_description),
        ("library_filter.xml", _remove_shields_step),
        ("library_sort.xml", _rename_alpha_mode),
    ],
    ids=[
        "action-linked-into-sequence",
        "sequence-emptied",
        "empty-sequence-filled",
        "vjoy-input-label",
        "description-cleared-to-input-path",
        "chain-step-removed",
        "mode-renamed",
    ],
)
def test_library_model_reset_updates_rows(
    load_library: LoadLibrary,
    qtbot: pytestqt.qtbot.QtBot,
    file_name: str,
    change: ProfileChange,
) -> None:
    profile, model, _ = load_library(file_name)
    rows_before = _get_tree_representation(model)
    resets = []
    model.modelReset.connect(lambda: resets.append(True))

    with qtbot.waitSignal(model.dataChanged):
        change(profile)

    assert rows_before != _get_tree_representation(LibraryModel())
    assert _get_tree_representation(model) == _get_tree_representation(LibraryModel())
    assert resets == []


def test_library_profile_change_updates_rows(load_library: LoadLibrary) -> None:
    _, _, view = load_library("library_filter.xml")

    load_library("library_not_assigned.xml")
    signal.profileChanged.emit()

    assert _get_tree_representation(view, depth=1) == [
        "Cockpit",
        "Throttle",
        "Weapons",
        "Not Assigned",
    ]


def test_library_rows_ordered_correctly(
    load_library: LoadLibrary,
) -> None:
    _, _, view = load_library("library_sort.xml")

    # The two Unknown Joystick inputs belong to different devices sharing a name.
    assert _get_tree_representation(view, depth=1) == [
        "Weapons",
        "Weapons",
        "pJoy Pro - Button 3 - Alpha",
        "pJoy Pro - Button 2 - Default",
        "pJoy Pro - Button 5 - Default",
        "pJoy Pro - Button 10 - Default",
        "Unknown Joystick - Button 1 - Default",
        "Unknown Joystick - Button 2 - Default",
        "vJoy Device - Button 1 - Default",
        "Not Assigned",
    ]


def test_library_not_assigned_lists_sequences_and_actions(
    load_library: LoadLibrary,
) -> None:
    _, _, view = load_library("library_not_assigned.xml")
    (not_assigned,) = _get_rows_at_path_end(view, "Not Assigned")

    assert _get_tree_representation(view, not_assigned, depth=2) == [
        "Empty",
        "Unbound",
        "  Alpha spare",
        "Action Sequence",
        "  Stray",
        "Spare chain",
        "  0",
        "  1",
    ]


def test_library_only_sequences_have_input_path(load_library: LoadLibrary) -> None:
    _, _, view = load_library("library_filter.xml")
    (shield_control,) = _get_rows_at_path_end(view, "Shield control")
    (shields,) = _get_rows_at_path_end(view, "Shield control", "Shields")

    assert [
        _get_role_data_for_index(index, "inputPath")
        for index in [shield_control, shields]
    ] == [
        "pJoy Pro - Button 1 - Default",
        "",
    ]


@pytest.mark.parametrize(
    ("path", "occurrence", "siblings", "not_assigned_rows"),
    [
        (
            ["Weapons", "Combo", "1", "Missile"],
            0,
            ["Laser"],
            ["Empty", "Unbound", "Action Sequence", "Missile", "Spare chain"],
        ),
        (
            ["Weapons", "Fire"],
            0,
            ["Combo", "Gear", "Gear", "Fire"],
            ["Empty", "Unbound", "Action Sequence", "Spare chain"],
        ),
        (
            ["Weapons", "Fire"],
            1,
            ["Combo", "Fire", "Gear", "Gear"],
            ["Empty", "Unbound", "Action Sequence", "Spare chain"],
        ),
    ],
    ids=["last-holder-moves-to-not-assigned", "first-duplicate", "second-duplicate"],
)
def test_library_remove_action_detaches_correct_rows(
    load_library: LoadLibrary,
    qtbot: pytestqt.qtbot.QtBot,
    path: list[str],
    occurrence: int,
    siblings: list[str],
    not_assigned_rows: list[str],
) -> None:
    _, model, view = load_library("library_not_assigned.xml")

    with qtbot.waitSignal(model.dataChanged):
        model.removeAction(_get_rows_at_path_end(view, *path)[occurrence])

    (parent,) = _get_rows_at_path_end(view, *path[:-1])
    assert _get_tree_representation(view, parent, depth=1) == siblings
    (not_assigned,) = _get_rows_at_path_end(view, "Not Assigned")
    assert _get_tree_representation(view, not_assigned, depth=1) == not_assigned_rows


@pytest.mark.parametrize(
    ("path", "occurrence", "deleted", "kept"),
    [
        (["Cockpit", "Combo"], 0, {"Combo", "Laser", "Missile"}, {"Shared"}),
        (["Weapons", "Gear"], 1, {"Gear"}, set()),
        (
            ["Not Assigned", "Spare chain"],
            0,
            {"Spare chain", "Nested", "Lights"},
            set(),
        ),
        (["Not Assigned", "Unbound"], 0, {"Unbound", "Alpha spare"}, set()),
    ],
    ids=[
        "shared-child-kept",
        "adjacent-duplicate",
        "not-assigned-subtree",
        "sequence-without-input",
    ],
)
def test_library_delete_action_removes_correct_rows(
    load_library: LoadLibrary,
    qtbot: pytestqt.qtbot.QtBot,
    path: list[str],
    occurrence: int,
    deleted: set[str],
    kept: set[str],
) -> None:
    profile, model, view = load_library("library_not_assigned.xml")

    with qtbot.waitSignal(model.dataChanged):
        model.deleteAction(_get_rows_at_path_end(view, *path)[occurrence])

    assert {
        action.action_label
        for action in profile.library.actions_by_predicate(
            lambda action: action.action_label in deleted | kept
        )
    } == kept
    assert _get_tree_representation(model) == _get_tree_representation(LibraryModel())


@pytest.mark.parametrize(
    ("slot", "path"),
    [
        ("deleteAction", ["Cockpit", "Combo"]),
        ("removeAction", ["Weapons", "Combo", "Laser"]),
    ],
    ids=["delete-linked-action", "remove-from-linked-holder"],
)
def test_library_action_change_notifies_every_affected_input_item(
    load_library: LoadLibrary,
    notified_input_items: list[InputItem],
    slot: str,
    path: list[str],
) -> None:
    profile, model, view = load_library("library_not_assigned.xml")
    (index,) = _get_rows_at_path_end(view, *path)

    getattr(model, slot)(index)
    InputItemNotifier().flush()

    # Combo is linked into the Cockpit and Weapons sequences, not the axis one.
    assert set(notified_input_items) == {
        _get_physical_input(profile, InputType.JoystickButton, 1),
        _get_physical_input(profile, InputType.JoystickButton, 2),
    }


@pytest.mark.parametrize(
    ("slot", "path"),
    [
        (slot, path)
        for slot in ["removeAction", "deleteAction"]
        for path in [
            [],
            ["Not Assigned"],
            ["Weapons", "Combo", "0"],
            ["Cockpit"],
        ]
    ]
    + [
        ("removeAction", ["Not Assigned", "Spare chain"]),
        ("removeAction", ["Not Assigned", "Spare chain", "0", "Nested"]),
    ],
    ids=[
        f"{slot}-{row}"
        for slot in ["remove", "delete"]
        for row in ["invalid-index", "not-assigned-header", "container", "sequence"]
    ]
    + ["remove-not-assigned", "remove-nested-not-assigned"],
)
def test_library_remove_and_delete_reject_invalid_actions(
    load_library: LoadLibrary, slot: str, path: list[str]
) -> None:
    _, model, view = load_library("library_not_assigned.xml")
    labels = _get_tree_representation(model)
    (index,) = _get_rows_at_path_end(view, *path)

    getattr(model, slot)(index)

    # A newly built model shows the profile as it is now.
    assert _get_tree_representation(LibraryModel()) == labels


@pytest.mark.parametrize(
    ("file_name", "path", "can_remove", "can_delete"),
    [
        ("library_not_assigned.xml", ["Cockpit"], False, False),
        ("library_not_assigned.xml", ["Shared"], True, True),
        ("library_not_assigned.xml", ["Spare chain"], False, True),
        ("library_not_assigned.xml", ["Nested"], False, True),
        ("library_not_assigned.xml", ["Unbound"], False, True),
        ("library_not_assigned.xml", ["Not Assigned"], False, False),
        ("library_not_assigned.xml", ["0"], False, False),
        ("library_linked_sequences.xml", ["Linked", "Weapons"], True, False),
        ("library_linked_sequences.xml", ["Linked", "Action Sequence"], True, True),
    ],
    ids=[
        "sequence",
        "bound-action",
        "not-assigned",
        "nested-not-assigned",
        "sequence-without-input",
        "header",
        "container",
        "linked-sequence-with-input",
        "linked-sequence-without-input",
    ],
)
def test_library_remove_and_delete_shown_on_valid_rows_only(
    load_library: LoadLibrary,
    file_name: str,
    path: list[str],
    can_remove: bool,
    can_delete: bool,
) -> None:
    _, _, view = load_library(file_name)
    # Shared, Weapons and the containers are shown in several places, each must agree.
    occurrences = _get_rows_at_path_end(view, *path)
    assert occurrences

    assert [
        (
            _get_role_data_for_index(index, "canRemoveAction"),
            _get_role_data_for_index(index, "canDeleteAction"),
        )
        for index in occurrences
    ] == [(can_remove, can_delete)] * len(occurrences)


@pytest.mark.parametrize(
    ("path", "descendant_count"),
    [
        (["Weapons"], 8),
        (["Weapons", "Combo"], 3),
        (["Weapons", "Combo", "1", "Laser"], 0),
        (["Not Assigned"], 8),
    ],
    ids=["sequence", "container-holder", "leaf", "not-assigned"],
)
def test_library_descendant_count_works(
    load_library: LoadLibrary, path: list[str], descendant_count: int
) -> None:
    _, _, view = load_library("library_not_assigned.xml")
    (index,) = _get_rows_at_path_end(view, *path)

    assert _get_role_data_for_index(index, "descendantCount") == descendant_count


@pytest.mark.parametrize(
    ("path", "occurrence_count"),
    [
        # Held by the Cockpit sequence and by Combo, shown in three rows.
        (["Weapons", "Combo", "0", "Shared"], 2),
        # Only Combo holds it, though Combo is shown under two sequences.
        (["Weapons", "Combo", "1", "Laser"], 1),
        # Held by Cockpit once and by Weapons twice.
        (["Cockpit", "Gear"], 3),
        # Only a sequence without an input holds it.
        (["Not Assigned", "Alpha spare"], 1),
        # Assigned to an input, no action holds it.
        (["Cockpit"], 1),
    ],
    ids=[
        "sequence-and-chain",
        "single-holder",
        "duplicates-in-one-holder",
        "sequence-without-input",
        "sequence-with-input",
    ],
)
def test_library_occurrence_count_works(
    load_library: LoadLibrary, path: list[str], occurrence_count: int
) -> None:
    _, _, view = load_library("library_not_assigned.xml")
    (index,) = _get_rows_at_path_end(view, *path)

    assert _get_role_data_for_index(index, "occurrenceCount") == occurrence_count


def test_library_occurence_count_updates_for_new_references(
    load_library: LoadLibrary, qtbot: pytestqt.qtbot.QtBot
) -> None:
    profile, model, view = load_library("library_not_assigned.xml")

    _get_action_with_label(profile, "Weapons").insert_action(
        _get_action_with_label(profile, "Gear"), "children"
    )
    with qtbot.waitSignal(model.dataChanged):
        signal.reloadUi.emit()

    (gear,) = _get_rows_at_path_end(view, "Cockpit", "Gear")
    assert _get_role_data_for_index(gear, "occurrenceCount") == 4


@pytest.mark.parametrize(
    ("file_name", "label"),
    [
        # Shown in Cockpit and in Combo under both sequences.
        ("library_not_assigned.xml", "Shared"),
        # Assigned to two inputs, one of them in two modes.
        ("library_linked_sequences.xml", "First"),
    ],
    ids=["action", "sequence"],
)
def test_library_shared_action_occurrences_have_distinct_path_descriptors(
    load_library: LoadLibrary, file_name: str, label: str
) -> None:
    _, model, _ = load_library(file_name)

    occurrences = _get_rows_at_path_end(model, label)
    assert (
        len(
            {_get_role_data_for_index(index, "pathDescriptor") for index in occurrences}
        )
        == len(occurrences)
        == 3
    )


def test_library_path_descriptor_identical_after_sequence_insertion(
    load_library: LoadLibrary, qtbot: pytestqt.qtbot.QtBot
) -> None:
    profile, model, _ = load_library("library_filter.xml")
    (gear,) = _get_rows_at_path_end(model, "Gear")
    descriptor = _get_role_data_for_index(gear, "pathDescriptor")

    # Prepending moves Gear to another row, its descriptor must not depend on that.
    _get_action_with_label(profile, "Gear up").insert_action(
        _get_action_with_label(profile, "Shields"),
        "children",
        DataInsertionMode.Prepend,
    )
    with qtbot.waitSignal(model.dataChanged):
        signal.reloadUi.emit()

    (gear,) = _get_rows_at_path_end(model, "Gear")
    assert _get_role_data_for_index(gear, "pathDescriptor") == descriptor
