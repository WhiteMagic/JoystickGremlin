# SPDX-License-Identifier: GPL-3.0-only

import pathlib
import uuid
from collections.abc import Callable
from xml.etree import ElementTree

import pytest

from action_plugins.condition import ConditionData
from action_plugins.condition.condition import CurrentInputCondition
from action_plugins.description import DescriptionData
from action_plugins.map_to_keyboard import MapToKeyboardData
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.root import RootData
from action_plugins.run_command import RunCommandData
from gremlin import (
    device_initialization,
    profile,
)
from gremlin.error import ProfileError
from gremlin.profile import Profile
from gremlin.types import (
    AxisMode,
    InputType,
)
from test.fake_devices import get_fake_device_guid
from test.unit.helpers import (
    get_physical_input_item,
)


def test_constructor_invalid(xml_dir: pathlib.Path) -> None:
    p = Profile()
    with pytest.raises(ValueError):
        p.from_xml(str(xml_dir / "profile_invalid.xml"))


def test_library_remove_unused_removes_child_held_twice_by_one_parent(
    load_profile: Callable[[str], Profile],
) -> None:
    library = load_profile("profile_library.xml").library
    child_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000001")
    root_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000002")

    assert library.has_action(root_id)
    assert library.has_action(child_id)

    library.remove_unused(library.get_action(root_id), recursive=True)

    assert not library.has_action(root_id)
    assert not library.has_action(child_id)


def test_library_remove_unused_keeps_child_shared_with_other_root(
    load_profile: Callable[[str], Profile],
) -> None:
    library = load_profile("profile_library.xml").library
    private_child_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000011")
    shared_child_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000012")
    removed_root_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000013")
    kept_root_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000014")

    assert library.has_action(removed_root_id)
    assert library.has_action(private_child_id)

    library.remove_unused(library.get_action(removed_root_id), recursive=True)

    assert not library.has_action(removed_root_id)
    assert not library.has_action(private_child_id)
    assert library.has_action(shared_child_id)
    assert library.has_action(kept_root_id)


def test_remove_unused_keeps_linked_action_sequence_assigned_to_input(
    load_profile: Callable[[str], Profile],
    save_and_reload_profile: Callable[[Profile], Profile],
) -> None:
    library_profile = load_profile("profile_library.xml")
    child_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000081")
    linked_root_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000082")
    tempo_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000083")
    linking_root_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000084")
    linking_root = library_profile.library.get_action(linking_root_id)
    assert isinstance(linking_root, RootData)
    input_item = get_physical_input_item(library_profile, InputType.JoystickButton, 7)

    input_item.remove_action_sequence(linking_root)
    library_profile.remove_unused(linking_root)
    # Loading fails if an input refers to an action the library does not have.
    reloaded = save_and_reload_profile(library_profile)

    assert reloaded.library.has_action(linked_root_id)
    assert reloaded.library.has_action(child_id)
    assert not reloaded.library.has_action(tempo_id)
    assert not reloaded.library.has_action(linking_root_id)


def test_library_parents_of_lists_every_container_holding_action(
    load_profile: Callable[[str], Profile],
) -> None:
    library = load_profile("profile_library.xml").library
    child_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000021")
    chain_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000023")
    root_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000024")

    assert sorted(
        (parent.id, selector)
        for parent, selector in library.parents_of(library.get_action(child_id))
    ) == [
        (chain_id, "0"),
        (chain_id, "1"),
        (root_id, "children"),
    ]


def test_library_would_create_cycle_true_only_for_subtree_targets(
    load_profile: Callable[[str], Profile],
) -> None:
    library = load_profile("profile_library.xml").library
    inner = library.get_action(uuid.UUID("5a1c0000-0000-4000-8000-000000000032"))
    outer = library.get_action(uuid.UUID("5a1c0000-0000-4000-8000-000000000033"))
    unrelated = library.get_action(uuid.UUID("5a1c0000-0000-4000-8000-000000000034"))

    assert library.would_create_cycle(outer, outer)
    assert library.would_create_cycle(outer, inner)
    assert not library.would_create_cycle(inner, outer)
    assert not library.would_create_cycle(outer, unrelated)


def test_library_clone_subtree_works(load_profile: Callable[[str], Profile]) -> None:
    library = load_profile("profile_library.xml").library
    description_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000041")
    chain_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000042")
    chain = library.get_action(chain_id)

    copied_chain = library.clone_subtree(chain)

    copied_children = copied_chain.get_actions("0")[0]
    assert copied_children[0] is copied_children[1]
    assert isinstance(copied_children[0], DescriptionData)
    assert copied_children[0].description == "Shared"
    assert copied_chain.id != chain_id
    assert copied_children[0].id != description_id
    assert library.has_action(copied_chain.id)
    assert library.has_action(copied_children[0].id)
    assert library.has_action(chain_id)
    assert chain.get_actions("0")[0] == [library.get_action(description_id)] * 2


def test_library_clone_subtree_copies_condition_action(
    load_profile: Callable[[str], Profile],
) -> None:
    library = load_profile("profile_library.xml").library
    condition_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000051")
    condition_action = library.get_action(condition_id)

    copied_condition_action = library.clone_subtree(condition_action)

    assert copied_condition_action.id != condition_id
    assert library.has_action(copied_condition_action.id)
    assert isinstance(copied_condition_action, ConditionData)
    assert len(copied_condition_action.conditions) == 1
    assert type(copied_condition_action.conditions[0]) is CurrentInputCondition
    assert copied_condition_action.conditions[0] is not condition_action.conditions[0]


def test_library_remove_orphaned_invalid_actions_keeps_held_actions(
    load_profile: Callable[[str], Profile],
) -> None:
    library = load_profile("profile_library.xml").library
    invalid_held_by_valid_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000061")
    valid_held_by_invalid_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000063")
    invalid_held_by_invalid_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000064")
    invalid_parent_id = uuid.UUID("5a1c0000-0000-4000-8000-000000000065")

    assert library.has_action(invalid_held_by_invalid_id)
    assert library.has_action(invalid_parent_id)

    assert library.remove_orphaned_invalid_actions()

    assert library.has_action(invalid_held_by_valid_id)
    assert library.has_action(valid_held_by_invalid_id)
    assert not library.has_action(invalid_held_by_invalid_id)
    assert not library.has_action(invalid_parent_id)


def test_assigned_actions_by_type(load_profile: Callable[[str], Profile]) -> None:
    library_profile = load_profile("profile_library.xml")
    assert sorted(
        action.id for action in library_profile.assigned_actions_by_type(MapToVjoyData)
    ) == [
        uuid.UUID("5a1c0000-0000-4000-8000-000000000071"),  # direct
        uuid.UUID("5a1c0000-0000-4000-8000-000000000072"),  # nested in a chain
        uuid.UUID("5a1c0000-0000-4000-8000-000000000073"),  # shared by two sequences
    ]


def test_simple_action(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("profile_simple.xml")

    guid = get_fake_device_guid(is_virtual=False).uuid

    action_sequences = p.inputs[guid][0].action_sequences
    assert len(action_sequences) == 1
    assert isinstance(action_sequences[0], RootData)

    actions = action_sequences[0].get_actions()[0]
    assert len(actions) == 3
    assert actions[0].tag == "description"
    assert actions[0].description == "This is a test"
    assert actions[0].id == uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133608")

    assert actions[1].tag == "description"
    assert actions[1].description == "Different test"
    assert actions[1].id == uuid.UUID("f6d6a7af-baef-4b42-ab93-44608dedc859")

    assert actions[2].tag == "map-to-vjoy"
    assert actions[2].vjoy_device_id == 2
    assert actions[2].vjoy_input_id == 6
    assert actions[2].vjoy_input_type == InputType.JoystickAxis
    assert actions[2].axis_mode == AxisMode.Relative
    assert actions[2].axis_scaling == 1.5
    assert actions[2].id == uuid.UUID("d67cbad2-da3f-4b59-b434-2d493e7e6185")


def test_unsaved_changes_non_ascii(
    load_profile: Callable[[str], Profile], tmp_path: pathlib.Path
) -> None:
    p = load_profile("profile_simple.xml")
    guid = get_fake_device_guid(is_virtual=False).uuid
    action = p.inputs[guid][0].action_sequences[0].get_actions()[0][0]
    # UTF-8 encoding of "Ł" contains 0x81 which cp1252 cannot decode.
    action.description = "Łódź 中文"

    profile_path = tmp_path / "profile.xml"
    p.to_xml(profile_path)
    p.fpath = profile_path
    assert not p.has_unsaved_changes()

    action.description = "Changed"
    assert p.has_unsaved_changes()


def test_invalid_actions_survive_save_and_load(
    load_profile: Callable[[str], Profile],
    save_and_reload_profile: Callable[[Profile], Profile],
) -> None:
    p = load_profile("profile_simple.xml")
    guid = get_fake_device_guid(is_virtual=False).uuid
    unconfigured = [RunCommandData(), MapToKeyboardData()]
    for action in unconfigured:
        p.inputs[guid][0].action_sequences[0].insert_action(action, "children")
        p.library.add_action(action)

    reloaded = save_and_reload_profile(p)

    children = {
        child.id: child
        for child in reloaded.inputs[guid][0].action_sequences[0].get_actions()[0]
    }
    for action in unconfigured:
        assert type(children[action.id]) is type(action)
        assert not children[action.id].is_valid()
    assert children[unconfigured[0].id].executable == ""


def test_hierarchy(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("profile_hierarchy.xml")

    root = p.library.get_action(uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133609"))
    assert len(root.get_actions()[0]) == 3

    n1 = root.get_actions()[0][0]
    n2 = root.get_actions()[0][1]
    n3 = root.get_actions()[0][2]

    assert n1.tag == "description"
    assert n1.description == "Node 1"
    assert n2.tag == "tempo"
    assert n3.tag == "description"
    assert n3.description == "Node 3"

    n4 = n2.get_actions()[0][0]
    assert len(n2.get_actions()) == 2
    assert n4.tag == "description"
    assert n4.description == "Node 4"


def test_mode_hierarchy(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("profile_mode_hierarchy.xml")

    assert p.modes.mode_names() == [
        "Child",
        "Deep",
        "Default",
        "Levels",
        "Separate",
        "Three",
    ]
    assert p.modes.first_mode == "Default"

    assert p.modes.find_mode("Levels").value == "Levels"
    assert p.modes.find_mode("Levels").parent.value == "Three"

    assert p.modes.find_mode("Default").parent.value == ""
    assert p.modes.find_mode("Default").parent == p.modes._hierarchy


def test_script_manager(
    test_root_dir: pathlib.Path, current_profile: Profile, subtests: pytest.Subtests
) -> None:
    # The script reads its mode from the current profile.
    p = current_profile
    script_path = test_root_dir / "data" / "testing_script.py"
    p.scripts.add_script(script_path)

    with subtests.test("script added"):
        assert len(p.scripts.scripts) == 1

    with subtests.test("script rename"):
        p.scripts.rename_script(script_path, "Instance 1", "New Name")
        assert p.scripts.scripts[0].name == "New Name"

    with subtests.test("index of"):
        assert p.scripts.index_of(script_path, "New Name") == 0

    with subtests.test("script remove"):
        p.scripts.remove_script(script_path, "New Name")
        assert not p.scripts.scripts


def test_library_preserves_action_order(load_profile: Callable[[str], Profile]) -> None:
    p = load_profile("profile_parent_before_child.xml")

    root_id = uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133609")
    child_id = uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133608")
    action_ids = list(p.library._actions.keys())

    assert action_ids.index(root_id) < action_ids.index(child_id)


def test_device_database(
    save_and_reload_profile: Callable[[Profile], Profile],
    load_profile: Callable[[str], Profile],
    subtests: pytest.Subtests,
) -> None:
    database = profile.DeviceDatabase()
    with subtests.test("create database"):
        uuids = [
            dev.device_guid.uuid for dev in device_initialization.physical_devices()
        ]
        database.update_for_uuids(uuids)
        assert len(database.devices) == len(uuids)

    with subtests.test("xml_conversion"):
        new_database = profile.DeviceDatabase()
        xml_root = ElementTree.Element("profile")
        xml_root.append(database.to_xml())
        new_database.from_xml(xml_root)
        assert new_database.devices == database.devices

    with subtests.test("in_profile"):
        p = load_profile("profile_hierarchy.xml")
        p.device_database.update_for_uuids(uuids)
        assert database.devices == p.device_database.devices

    with subtests.test("profile_xml"):
        new_profile = save_and_reload_profile(p)
        assert new_profile.device_database.devices == database.devices


def test_loading_profile_with_action_cycle_fails(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    tree = ElementTree.parse(xml_dir / "library_nested_instances.xml")
    # Outer merge already contains Inner merge.
    outer_id = "5a1f0000-0000-4000-8000-000000000012"
    inner_id = "5a1f0000-0000-4000-8000-000000000011"
    container = tree.find(f"./library/action[@id='{inner_id}']/actions")
    assert container is not None
    ElementTree.SubElement(container, "action-id").text = outer_id
    path = tmp_path / "cycle.xml"
    tree.write(path)

    with pytest.raises(ProfileError, match="links to an invalid library item"):
        Profile().from_xml(path)
