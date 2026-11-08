# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import sys

from gremlin import profile

sys.path.append(".")

import pathlib
import tempfile
import uuid
from xml.etree import ElementTree

import pytest

# Ensure config entries are generated
import gremlin.plugin_manager
from action_plugins.chain import ChainData
from action_plugins.condition import ConditionData
from action_plugins.condition.condition import CurrentInputCondition
from action_plugins.description import DescriptionData
from action_plugins.root import RootData
from gremlin import (
    device_initialization,
    shared_state,
)
from gremlin.config import Configuration
from gremlin.profile import Profile
from gremlin.types import (
    AxisMode,
    InputType,
)
from test.unit.conftest import get_fake_device_guid


def test_constructor_invalid(xml_dir: pathlib.Path) -> None:
    p = Profile()
    with pytest.raises(ValueError):
        p.from_xml(str(xml_dir / "profile_invalid.xml"))


def test_library_remove_unused_removes_child_held_twice_by_one_parent() -> None:
    library = profile.Library()
    shared = DescriptionData()
    top = RootData()
    top.insert_action(shared, "children")
    top.insert_action(shared, "children")
    for action in [shared, top]:
        library.add_action(action)

    library.remove_unused(top, recursive=True)

    assert not library.has_action(top.id)
    assert not library.has_action(shared.id)


def test_library_remove_unused_keeps_child_shared_with_other_root() -> None:
    library = profile.Library()
    private = DescriptionData()
    shared = DescriptionData()
    removed_root = RootData()
    removed_root.insert_action(private, "children")
    removed_root.insert_action(shared, "children")
    kept_root = RootData()
    kept_root.insert_action(shared, "children")
    for action in [private, shared, removed_root, kept_root]:
        library.add_action(action)

    library.remove_unused(removed_root, recursive=True)

    assert not library.has_action(removed_root.id)
    assert not library.has_action(private.id)
    assert library.has_action(shared.id)
    assert library.has_action(kept_root.id)


def test_library_parents_of_lists_every_container_holding_action() -> None:
    # Setup a library with a nested action hierarchy.
    library = profile.Library()
    child = DescriptionData()
    unrelated = DescriptionData()
    chain = ChainData()
    chain.chain_sequences.append([])
    chain.insert_action(child, "0")
    chain.insert_action(child, "1")
    root = RootData()
    root.insert_action(child, "children")
    root.insert_action(unrelated, "children")
    for action in [child, unrelated, chain, root]:
        library.add_action(action)

    parents = library.parents_of(child)

    assert sorted(parents, key=lambda pair: pair[1]) == [
        (chain, "0"),
        (chain, "1"),
        (root, "children"),
    ]


def test_library_would_create_cycle_true_only_for_subtree_targets() -> None:
    library = profile.Library()
    inner = ChainData()
    inner.insert_action(DescriptionData(), "0")
    outer = ChainData()
    outer.insert_action(inner, "0")
    unrelated = ChainData()
    for action in [inner, outer, unrelated]:
        library.add_action(action)

    assert library.would_create_cycle(outer, outer)
    assert library.would_create_cycle(outer, inner)
    assert not library.would_create_cycle(inner, outer)
    assert not library.would_create_cycle(outer, unrelated)


def test_library_clone_subtree_works() -> None:
    gremlin.plugin_manager.PluginManager()
    library = profile.Library()
    shared = DescriptionData()
    shared.description = "Shared"
    chain = ChainData()
    chain.insert_action(shared, "0")
    chain.insert_action(shared, "0")
    library.add_action(shared)
    library.add_action(chain)
    original_ids = (chain.id, shared.id)

    copied_chain = library.clone_subtree(chain)

    # Verify cloning created a full copy of new objects.
    copied_children = copied_chain.get_actions("0")[0]
    assert copied_children[0] is copied_children[1]
    assert isinstance(copied_children[0], DescriptionData)
    assert copied_children[0].description == "Shared"
    assert copied_chain.id not in original_ids
    assert copied_children[0].id not in original_ids
    assert library.has_action(copied_chain.id)
    assert library.has_action(copied_children[0].id)
    assert (chain.id, shared.id) == original_ids
    assert all(library.has_action(action_id) for action_id in original_ids)
    assert chain.get_actions("0")[0] == [shared, shared]
    assert len(library.actions_by_predicate(lambda a: True)) == 4


def test_library_clone_subtree_copies_condition_action() -> None:
    gremlin.plugin_manager.PluginManager()
    library = profile.Library()
    condition_action = ConditionData()
    condition = CurrentInputCondition()
    condition.set_input_type(InputType.JoystickButton)
    condition_action.conditions.append(condition)
    library.add_action(condition_action)

    copied_condition_action = library.clone_subtree(condition_action)

    assert copied_condition_action.id != condition_action.id
    assert library.has_action(copied_condition_action.id)
    assert isinstance(copied_condition_action, ConditionData)
    assert len(copied_condition_action.conditions) == 1
    assert type(copied_condition_action.conditions[0]) is CurrentInputCondition
    assert copied_condition_action.conditions[0] is not condition


def test_assigned_actions_by_type() -> None:
    from action_plugins.chain import ChainData
    from action_plugins.description import DescriptionData
    from action_plugins.map_to_vjoy import MapToVjoyData
    from action_plugins.root import RootData

    p = Profile()
    input_item = profile.InputItem(p.library)
    p.inputs[uuid.uuid4()] = [input_item]

    direct = MapToVjoyData()
    nested = MapToVjoyData()
    shared = MapToVjoyData()
    orphan = MapToVjoyData()
    chain = ChainData()
    chain.insert_action(nested, "0")
    chain.insert_action(shared, "0")
    for action in [direct, nested, shared, orphan, chain]:
        p.library.add_action(action)

    for children in [[direct, chain, DescriptionData()], [shared]]:
        root_action = RootData()
        for child in children:
            root_action.insert_action(child, "children")
        input_item.action_sequences.append(root_action)

    assigned_ids = [action.id for action in p.assigned_actions_by_type(MapToVjoyData)]

    assert sorted(assigned_ids) == sorted([direct.id, nested.id, shared.id])


def test_simple_action(xml_dir: pathlib.Path) -> None:
    gremlin.plugin_manager.PluginManager()

    p = Profile()
    p.from_xml(str(xml_dir / "profile_simple.xml"))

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
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    gremlin.plugin_manager.PluginManager()

    p = Profile()
    p.from_xml(xml_dir / "profile_simple.xml")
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


def test_hierarchy(xml_dir: pathlib.Path) -> None:
    gremlin.plugin_manager.PluginManager()

    # Ensure the configuration is initialized properly.
    Configuration()
    p = Profile()
    p.from_xml(str(xml_dir / "profile_hierarchy.xml"))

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


def test_mode_hierarchy(xml_dir: pathlib.Path) -> None:
    p = Profile()
    p.from_xml(str(xml_dir / "profile_mode_hierarchy.xml"))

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


def test_script_manager(test_root_dir: pathlib.Path, subtests: pytest.Subtests) -> None:
    # Mode is retrieved from shared state when loading user plugins.
    shared_state.current_profile = p = Profile()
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


def test_library_preserves_action_order(xml_dir: pathlib.Path) -> None:
    gremlin.plugin_manager.PluginManager()

    p = Profile()
    p.from_xml(xml_dir / "profile_parent_before_child.xml")

    root_id = uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133609")
    child_id = uuid.UUID("ac905a47-9ad3-4b65-b702-fbae1d133608")
    action_ids = list(p.library._actions.keys())

    assert action_ids.index(root_id) < action_ids.index(child_id)


def test_device_database(xml_dir: pathlib.Path, subtests: pytest.Subtests) -> None:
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
        p = Profile()
        p.from_xml(str(xml_dir / "profile_hierarchy.xml"))
        p.device_database.update_for_uuids(uuids)
        assert database.devices == p.device_database.devices

    with subtests.test("profile_xml"):
        new_profile = Profile()
        with tempfile.NamedTemporaryFile(delete_on_close=False) as tmp:
            tmp.close()
            p.to_xml(tmp.name)
            new_profile.from_xml(tmp.name)
        assert new_profile.device_database.devices == database.devices
