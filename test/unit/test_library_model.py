# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

import pathlib

import pytest
import pytestqt.modeltest
import pytestqt.qtbot
from PySide6 import QtCore

from gremlin import (
    shared_state,
)
from gremlin.base_classes import AbstractActionData
from gremlin.profile import (
    InputItem,
    Profile,
)
from gremlin.signal import signal
from gremlin.types import InputType
from gremlin.ui.library import (
    LibraryFilterModel,
    LibraryModel,
)
from gremlin.ui.profile import InputItemModel
from test.unit.conftest import get_fake_device_guid

_ROLES = {name.data().decode(): role for role, name in LibraryModel.roles.items()}


def _pjoy_input(profile: Profile, input_type: InputType, input_id: int) -> InputItem:
    return profile.get_input_item(
        get_fake_device_guid(is_virtual=False).uuid, input_type, input_id, "Default"
    )


def _action_by_label(profile: Profile, label: str) -> AbstractActionData:
    (action,) = profile.library.actions_by_predicate(
        lambda action: action.action_label == label
    )
    return action


def _button_10_root(profile: Profile) -> AbstractActionData:
    return _pjoy_input(profile, InputType.JoystickButton, 10).action_sequences[0]


def _labels(view: LibraryFilterModel, parent: QtCore.QModelIndex) -> list[str]:
    return [
        view.data(view.index(row, 0, parent), _ROLES["label"])
        for row in range(view.rowCount(parent))
    ]


def _all_labels(
    view: QtCore.QAbstractItemModel, parent: QtCore.QModelIndex = QtCore.QModelIndex()
) -> list[str]:
    """Returns the labels of every row below parent, depth first."""
    labels = []
    for row in range(view.rowCount(parent)):
        index = view.index(row, 0, parent)
        labels.extend([view.data(index, _ROLES["label"]), *_all_labels(view, index)])
    return labels


def _load_profile(xml_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Profile:
    profile = Profile()
    profile.from_xml(xml_path)
    monkeypatch.setattr(shared_state, "current_profile", profile)
    return profile


def _open_library_model() -> LibraryModel:
    model = LibraryModel()
    model.viewOpen = True
    return model


@pytest.fixture
def filter_profile(xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Profile:
    return _load_profile(xml_dir / "library_filter.xml", monkeypatch)


@pytest.fixture
def filter_library_model(filter_profile: Profile) -> LibraryModel:
    return _open_library_model()


@pytest.fixture
def compatibility_profile(
    xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> Profile:
    return _load_profile(xml_dir / "library_compatibility.xml", monkeypatch)


@pytest.fixture
def compatibility_library_model(compatibility_profile: Profile) -> LibraryModel:
    return _open_library_model()


@pytest.fixture
def sort_profile(xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Profile:
    return _load_profile(xml_dir / "library_sort.xml", monkeypatch)


@pytest.fixture
def sort_library_model(sort_profile: Profile) -> LibraryModel:
    return _open_library_model()


def _labels_matching_current_input(
    model: QtCore.QAbstractItemModel, parent: QtCore.QModelIndex = QtCore.QModelIndex()
) -> list[str]:
    """Returns the labels of every row below parent matching the selected input."""
    labels = []
    for row in range(model.rowCount(parent)):
        index = model.index(row, 0, parent)
        if model.data(index, _ROLES["typeMatchesCurrentInput"]):
            labels.append(model.data(index, _ROLES["label"]))
        labels.extend(_labels_matching_current_input(model, index))
    return labels


@pytest.mark.parametrize(
    ("input_type", "labels"),
    [
        (InputType.JoystickButton, ["Afterburner · vJoy 1 B3", "Gear up", "Gear"]),
        (
            InputType.JoystickAxis,
            [
                "Throttle",
                "Throttle curve",
                "Throttle detent",
                "Afterburner · vJoy 1 B3",
                "Gear up",
                "Gear",
            ],
        ),
    ],
    ids=["button-input", "axis-input-with-virtual-button"],
)
def test_library_input_selection_marks_type_matching_rows(
    compatibility_profile: Profile,
    compatibility_library_model: LibraryModel,
    input_type: InputType,
    labels: list[str],
) -> None:
    assert _labels_matching_current_input(compatibility_library_model) == _all_labels(
        compatibility_library_model
    )

    compatibility_library_model.inputItem = InputItemModel(
        _pjoy_input(compatibility_profile, input_type, 1), enumeration_index=0
    )

    assert _labels_matching_current_input(compatibility_library_model) == labels


def test_library_input_selection_hides_incompatible_rows(
    compatibility_profile: Profile, compatibility_library_model: LibraryModel
) -> None:
    view = compatibility_library_model.filteredLibraryView
    assert "Throttle curve" in _all_labels(view)

    compatibility_library_model.inputItem = InputItemModel(
        _pjoy_input(compatibility_profile, InputType.JoystickButton, 1),
        enumeration_index=0,
    )

    assert _all_labels(view) == [
        "Gear up",
        "Gear",
        "Throttle",
        "Throttle detent",
        "Afterburner · vJoy 1 B3",
    ]


def test_library_disabling_hide_incompatible_shows_all_rows(
    compatibility_profile: Profile, compatibility_library_model: LibraryModel
) -> None:
    view = compatibility_library_model.filteredLibraryView
    compatibility_library_model.inputItem = InputItemModel(
        _pjoy_input(compatibility_profile, InputType.JoystickButton, 1),
        enumeration_index=0,
    )
    assert "Throttle curve" not in _all_labels(view)

    compatibility_library_model.hideIncompatible = False

    assert _all_labels(view) == [
        "Gear up",
        "Gear",
        "Throttle",
        "Throttle curve",
        "Throttle detent",
        "Afterburner · vJoy 1 B3",
    ]


def test_library_input_change_updates_vjoy_button_label(
    compatibility_profile: Profile,
    compatibility_library_model: LibraryModel,
    qtbot: pytestqt.qtbot.QtBot,
) -> None:
    afterburner = _action_by_label(compatibility_profile, "Afterburner")
    assert "Afterburner · vJoy 1 B3" in _all_labels(compatibility_library_model)

    afterburner.vjoy_input_id = 4
    with qtbot.waitSignal(compatibility_library_model.dataChanged):
        signal.inputItemChanged.emit(0)

    assert "Afterburner · vJoy 1 B4" in _all_labels(compatibility_library_model)


@pytest.mark.parametrize(
    ("filter_text", "labels"),
    [
        ("front", ["Shield control", "Shields", "Front"]),
        ("shields", ["Shield control", "Shields", "Front", "Fire"]),
        ("map to", ["Landing", "Lights · Keyboard"]),
        ("weapons", ["Shield control", "Shields", "Fire"]),
        (" GEAR ", ["Gear up", "Gear"]),
        ("button 2", ["Gear up", "Gear"]),
    ],
    ids=[
        "label-keeps-ancestors",
        "label-keeps-subtree",
        "action-type",
        "description-text",
        "case-and-whitespace",
        "input-path-of-described-sequence",
    ],
)
def test_library_filter_text_shows_matching_rows(
    filter_library_model: LibraryModel, filter_text: str, labels: list[str]
) -> None:
    view = filter_library_model.filteredLibraryView
    assert _all_labels(view) == [
        "Gear up",
        "Gear",
        "Landing",
        "Lights · Keyboard",
        "Shield control",
        "Shields",
        "Front",
        "Fire",
    ]

    filter_library_model.filterText = filter_text

    assert _all_labels(view) == labels


def test_library_input_change_inserts_row_without_reset(
    filter_profile: Profile,
    filter_library_model: LibraryModel,
    qtbot: pytestqt.qtbot.QtBot,
) -> None:
    resets = []
    filter_library_model.modelReset.connect(lambda: resets.append(True))
    assert _all_labels(filter_library_model)[-2:] == ["Landing", "Lights · Keyboard"]

    _action_by_label(filter_profile, "Landing").insert_action(
        _action_by_label(filter_profile, "Gear"), "children"
    )
    with qtbot.waitSignal(filter_library_model.rowsInserted):
        signal.inputItemChanged.emit(0)

    assert _all_labels(filter_library_model)[-3:] == [
        "Landing",
        "Lights · Keyboard",
        "Gear",
    ]
    assert resets == []


def test_library_input_change_removes_emptied_sequence(
    filter_profile: Profile,
    filter_library_model: LibraryModel,
    qtbot: pytestqt.qtbot.QtBot,
) -> None:
    assert _all_labels(filter_library_model)[-2:] == ["Landing", "Lights · Keyboard"]

    _action_by_label(filter_profile, "Landing").remove_action(0, "children")
    with qtbot.waitSignal(filter_library_model.rowsRemoved):
        signal.inputItemChanged.emit(0)

    assert _all_labels(filter_library_model) == [
        "Shield control",
        "Shields",
        "Front",
        "Fire",
        "Gear up",
        "Gear",
    ]


def test_library_input_change_keeps_untouched_row_index(
    filter_profile: Profile,
    filter_library_model: LibraryModel,
    qtbot: pytestqt.qtbot.QtBot,
) -> None:
    shield_control = QtCore.QPersistentModelIndex(filter_library_model.index(0, 0))
    gear_up = QtCore.QPersistentModelIndex(filter_library_model.index(1, 0))
    assert [
        filter_library_model.data(index, _ROLES["label"])
        for index in [shield_control, gear_up]
    ] == ["Shield control", "Gear up"]

    _action_by_label(filter_profile, "Landing").insert_action(
        _action_by_label(filter_profile, "Gear"), "children"
    )
    with qtbot.waitSignal(filter_library_model.rowsInserted):
        signal.inputItemChanged.emit(0)

    assert [
        filter_library_model.data(index, _ROLES["label"])
        for index in [shield_control, gear_up]
    ] == ["Shield control", "Gear up"]


def test_library_rename_reapplies_filter(
    filter_profile: Profile, filter_library_model: LibraryModel
) -> None:
    view = filter_library_model.filteredLibraryView
    filter_library_model.filterText = "flares"
    assert _all_labels(view) == []

    _action_by_label(filter_profile, "Lights").action_label = "Flares"
    signal.actionTextChanged.emit()

    assert _all_labels(view) == ["Landing", "Flares · Keyboard"]


def test_library_input_path_only_on_sequence_rows(
    filter_library_model: LibraryModel,
) -> None:
    shield_control = filter_library_model.index(0, 0)
    shields = filter_library_model.index(0, 0, shield_control)

    assert [
        filter_library_model.data(index, _ROLES["inputPath"])
        for index in [shield_control, shields]
    ] == ["pJoy Pro - Button 1 - Default", ""]


def test_library_cleared_description_falls_back_to_input_path(
    filter_profile: Profile, filter_library_model: LibraryModel
) -> None:
    shield_control = filter_library_model.index(0, 0)
    assert filter_library_model.data(shield_control, _ROLES["label"]) == (
        "Shield control"
    )

    _action_by_label(filter_profile, "Shield control").action_label = ""
    signal.actionTextChanged.emit()

    assert filter_library_model.data(shield_control, _ROLES["label"]) == (
        "pJoy Pro - Button 1 - Default"
    )


def test_library_view_open_shows_action_added_while_closed(
    filter_profile: Profile, filter_library_model: LibraryModel
) -> None:
    filter_library_model.viewOpen = False
    _action_by_label(filter_profile, "Landing").insert_action(
        _action_by_label(filter_profile, "Gear"), "children"
    )
    signal.inputItemChanged.emit(0)
    assert _all_labels(filter_library_model)[-2:] == ["Landing", "Lights · Keyboard"]

    filter_library_model.viewOpen = True

    assert _all_labels(filter_library_model)[-3:] == [
        "Landing",
        "Lights · Keyboard",
        "Gear",
    ]


def test_library_view_open_applies_rename_made_while_closed(
    filter_profile: Profile, filter_library_model: LibraryModel
) -> None:
    view = filter_library_model.filteredLibraryView
    filter_library_model.filterText = "rear"
    filter_library_model.viewOpen = False
    _action_by_label(filter_profile, "Front").action_label = "Rear"
    signal.actionTextChanged.emit()
    assert _all_labels(view) == []

    filter_library_model.viewOpen = True

    assert _all_labels(view) == ["Shield control", "Shields", "Rear"]


def test_library_reload_satisfies_item_model_contract(
    filter_profile: Profile,
    filter_library_model: LibraryModel,
    qtbot: pytestqt.qtbot.QtBot,
    qtmodeltester: pytestqt.modeltest.ModelTester,
) -> None:
    qtmodeltester.check(filter_library_model)
    assert _all_labels(filter_library_model)[-2:] == ["Landing", "Lights · Keyboard"]

    # Removing Lights empties the Landing sequence, inserting Lights changes Gear up.
    _action_by_label(filter_profile, "Landing").remove_action(0, "children")
    _action_by_label(filter_profile, "Gear up").insert_action(
        _action_by_label(filter_profile, "Lights"), "children"
    )
    with qtbot.waitSignal(filter_library_model.rowsInserted):
        signal.reloadUi.emit()

    assert _all_labels(filter_library_model) == [
        "Shield control",
        "Shields",
        "Front",
        "Fire",
        "Gear up",
        "Gear",
        "Lights · Keyboard",
    ]


def test_library_sequence_order_described_then_mode_device_input(
    sort_library_model: LibraryModel,
) -> None:
    assert _labels(sort_library_model.filteredLibraryView, QtCore.QModelIndex()) == [
        "Weapons",
        "pJoy Pro - Button 3 - Alpha",
        "pJoy Pro - Button 2 - Default",
        "pJoy Pro - Button 10 - Default",
        "vJoy Device - Button 1 - Default",
    ]


def test_library_description_change_resorts_sequence(
    sort_profile: Profile, sort_library_model: LibraryModel
) -> None:
    view = sort_library_model.filteredLibraryView
    assert "pJoy Pro - Button 10 - Default" in _labels(view, QtCore.QModelIndex())

    _button_10_root(sort_profile).action_label = "Afterburner"
    signal.actionTextChanged.emit()

    assert _labels(view, QtCore.QModelIndex()) == [
        "Afterburner",
        "Weapons",
        "pJoy Pro - Button 3 - Alpha",
        "pJoy Pro - Button 2 - Default",
        "vJoy Device - Button 1 - Default",
    ]
