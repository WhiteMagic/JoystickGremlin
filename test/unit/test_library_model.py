# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

sys.path.append(".")

import pathlib

import pytest
import pytestqt.modeltest

from gremlin import shared_state
from gremlin.profile import Profile
from gremlin.types import InputType
from gremlin.ui.library import LibraryModel
from gremlin.ui.profile import InputItemModel
from test.unit.conftest import get_fake_device_guid

_ROLES = {name.data().decode(): role for role, name in LibraryModel.roles.items()}


@pytest.fixture
def profile(xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Profile:
    profile = Profile()
    profile.from_xml(xml_dir / "library_model.xml")
    monkeypatch.setattr(shared_state, "current_profile", profile)
    return profile


@pytest.fixture
def library_model(profile: Profile) -> LibraryModel:
    model = LibraryModel()
    model.active = True
    return model


def test_library_tree(library_model: LibraryModel) -> None:
    view = library_model.view
    source = view.index(0, 0)
    not_assigned = view.index(3, 0, source)
    countermeasures = view.index(0, 0, not_assigned)

    # The hat's empty sequence gets no header.
    assert [
        view.data(view.index(row, 0, source), _ROLES["label"])
        for row in range(view.rowCount(source))
    ] == [
        "pJoy Pro · Button 2",
        "pJoy Pro · Button 10",
        "pJoy Pro · X Axis",
        "Not Assigned",
    ]
    # Chain child stays nested.
    assert view.rowCount(not_assigned) == 2
    assert view.data(countermeasures, _ROLES["label"]) == "Countermeasures"
    assert view.data(view.index(0, 0, countermeasures), _ROLES["label"]) == "Flares"
    assert view.data(view.index(1, 0, not_assigned), _ROLES["label"]) == "Lights"


def test_library_validity_follows_selected_input(
    profile: Profile, library_model: LibraryModel
) -> None:
    button_10 = profile.get_input_item(
        get_fake_device_guid(is_virtual=False).uuid,
        InputType.JoystickButton,
        10,
        "Default",
    )
    library_model.inputItem = InputItemModel(button_10, enumeration_index=0)

    view = library_model.view
    source = view.index(0, 0)
    fire = view.index(0, 0, view.index(1, 0, source))
    throttle = view.index(0, 0, view.index(2, 0, source))
    assert view.data(fire, _ROLES["isValid"])
    assert not view.data(throttle, _ROLES["isValid"])
    assert view.data(throttle, _ROLES["invalidReason"]) == "axis only"


def test_library_filter_keeps_ancestors_of_match(library_model: LibraryModel) -> None:
    library_model.filterText = "flares"

    view = library_model.view
    source = view.index(0, 0)
    not_assigned = view.index(0, 0, source)
    countermeasures = view.index(0, 0, not_assigned)
    assert view.rowCount(source) == 1
    assert view.rowCount(not_assigned) == 1
    assert view.data(view.index(0, 0, countermeasures), _ROLES["label"]) == "Flares"


def test_library_parent_count_counts_every_holding_action(
    library_model: LibraryModel,
) -> None:
    view = library_model.view
    fire = view.index(0, 0, view.index(1, 0, view.index(0, 0)))

    # Held by the Button 10 sequence and the Shields chain.
    assert view.data(fire, _ROLES["parentCount"]) == 2


def test_library_delete_nested_unassigned_action_removes_it_from_its_parent(
    library_model: LibraryModel,
) -> None:
    view = library_model.view
    not_assigned = view.index(3, 0, view.index(0, 0))
    flares = view.index(0, 0, view.index(0, 0, not_assigned))

    library_model.deleteAction(flares)

    countermeasures = view.index(0, 0, view.index(3, 0, view.index(0, 0)))
    assert view.data(countermeasures, _ROLES["label"]) == "Countermeasures"
    assert view.rowCount(countermeasures) == 0


def test_library_delete_top_level_unassigned_action_removes_it_from_library(
    profile: Profile, library_model: LibraryModel
) -> None:
    view = library_model.view
    lights = view.index(1, 0, view.index(3, 0, view.index(0, 0)))
    lights_id = profile.library.actions_by_predicate(
        lambda action: action.action_label == "Lights"
    )[0].id

    library_model.deleteAction(lights)

    assert not profile.library.has_action(lights_id)


def test_library_satisfies_item_model_contract(
    library_model: LibraryModel, qtmodeltester: pytestqt.modeltest.ModelTester
) -> None:
    qtmodeltester.check(library_model)
