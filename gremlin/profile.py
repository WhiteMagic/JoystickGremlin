# SPDX-License-Identifier: GPL-3.0-only

import dataclasses
import hashlib
import logging
import os
import uuid
from collections.abc import (
    Callable,
    Collection,
    Iterable,
    Sequence,
)
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Self,
    TypeIs,
)
from xml.dom import minidom
from xml.etree import ElementTree

import dill
from gremlin import (
    device_initialization,
    error,
    plugin_manager,
    profile_migration,
    signal,
)
from gremlin.logical_device import LogicalDevice
from gremlin.tree import TreeNode
from gremlin.types import (
    ActionInsertionMode,
    DataInsertionMode,
    InputType,
    ScanCode,
    are_input_types_compatible,
)
from gremlin.user_script import Script
from gremlin.util import (
    clamp,
    create_subelement_node,
    create_subelement_node_custom,
    read_action_ids,
    read_subelement,
    read_subelement_custom,
    read_subelements,
    safe_format,
    safe_read,
)

if TYPE_CHECKING:
    from action_plugins.root import RootData
    from gremlin.base_classes import AbstractActionData


def is_root_action(action: AbstractActionData) -> TypeIs[RootData]:
    """Returns whether the action is the root action of an action sequence."""
    return action.tag == "root"


class Settings:
    """Stores general profile specific settings."""

    def __init__(self, parent: Profile) -> None:
        """Creates a new instance.

        Args:
            parent the parent profile
        """
        self.parent = parent
        self.vjoy_as_input = {}
        self.vjoy_initial_values = {}
        self.startup_mode: str = "Use Heuristic"
        self.macro_default_delay: float = 0.05

    def from_xml(self, node: ElementTree.Element) -> None:
        """Populates the data storage with the XML node's contents.

        Args:
            node the node containing the settings data
        """
        settings_node = node.find("settings")
        if settings_node is None:
            raise error.ProfileError("Missing settings node in profile.")

        self.startup_mode = read_subelement_custom(
            settings_node, "startup-mode", lambda x: str(x.text)
        )

        self.macro_default_delay = read_subelement_custom(
            settings_node, "macro-default-delay", lambda x: float(x.text)
        )

        # vJoy as input settings
        self.vjoy_as_input = {}
        for vjoy_node in settings_node.findall("vjoy-input-id"):
            vid = int(vjoy_node.text)
            self.vjoy_as_input[vid] = True

        # vjoy initialization values
        self.vjoy_initial_values = {}
        for vjoy_node in settings_node.findall("vjoy-initial-value"):
            vid = read_subelement_custom(vjoy_node, "vjoy-id", lambda x: int(x.text))
            aid = read_subelement_custom(vjoy_node, "axis-id", lambda x: int(x.text))
            value = read_subelement_custom(vjoy_node, "value", lambda x: float(x.text))

            if vid not in self.vjoy_initial_values:
                self.vjoy_initial_values[vid] = {}
            self.vjoy_initial_values[vid][aid] = clamp(value, -1.0, 1.0)

    def to_xml(self) -> ElementTree.Element:
        """Returns an XML node containing the settings.

        Returns:
            XML node containing the settings
        """
        node = ElementTree.Element("settings")

        node.append(
            create_subelement_node_custom("startup-mode", self.startup_mode, str)
        )
        node.append(
            create_subelement_node_custom(
                "macro-default-delay", self.macro_default_delay, str
            )
        )

        # Process vJoy as input settings.
        for vid, value in self.vjoy_as_input.items():
            if value is True:
                node.append(create_subelement_node_custom("vjoy-input-id", vid, str))

        # Process vJoy axis initial values.
        for vid, data in self.vjoy_initial_values.items():
            for aid, value in data.items():
                e_node = ElementTree.Element("vjoy-initial-value")
                e_node.append(create_subelement_node_custom("vjoy-id", vid, str))
                e_node.append(create_subelement_node_custom("axis-id", aid, str))
                e_node.append(create_subelement_node_custom("value", value, str))
                node.append(e_node)

        return node

    def get_initial_vjoy_axis_value(self, vid: int, aid: int) -> float:
        """Returns the initial value a vJoy axis should use.

        Args:
            vid the id of the virtual joystick
            aid the id of the axis

        Returns:
            default value for the specified axis
        """
        value = 0.0
        if vid in self.vjoy_initial_values and aid in self.vjoy_initial_values[vid]:
            value = self.vjoy_initial_values[vid][aid]
        return value

    def set_initial_vjoy_axis_value(self, vid: int, aid: int, value: float) -> None:
        """Sets the default value for a particular vJoy axis.

        Args:
            vid the id of the virtual joystick
            aid the id of the axis
            value the default value to use with the specified axis
        """
        if vid not in self.vjoy_initial_values:
            self.vjoy_initial_values[vid] = {}
        self.vjoy_initial_values[vid][aid] = value


class Library:
    """Stores actions assigned to input items via action sequences.

    Each item is a self-contained entry with a UUID assigned to it which
    is used by the input items to reference the actual content.
    """

    def __init__(self) -> None:
        """Creates a new library instance.

        The library contains both the individual action configurations as well
        as the items composed of them.
        """
        self._actions: dict[uuid.UUID, AbstractActionData] = {}

    def count(self) -> int:
        """Returns the number of actions in the library.

        Returns:
            Number of actions in the library
        """
        return len(self._actions)

    @property
    def actions(self) -> dict[uuid.UUID, AbstractActionData]:
        return self._actions

    def add_action(self, action: AbstractActionData) -> None:
        if action.id in self._actions:
            logging.getLogger("system").warning(
                f"Action with id {action.id} already exists, skipping."
            )
        self._actions[action.id] = action

    def delete_action(self, key: uuid.UUID) -> None:
        """Deletes the action with the given key from the library.

        Args:
            key: the key of the action to delete
        """
        if key not in self._actions:
            logging.getLogger("system").warning(
                f"Attempting to remove non-existant action with id {key}."
            )
        if key in self._actions:
            del self._actions[key]

    def remove_unused(
        self,
        action: AbstractActionData,
        recursive: bool = True,
        assigned_ids: Collection[uuid.UUID] = (),
    ) -> None:
        """Removes the provided action and all its children if unsued.

        Args:
            action: the action to remove
            recursive: if true all children of the action will be subjected
                to the same removal check
            assigned_ids: ids of the Roots assigned to inputs, which are kept
        """
        # A child can exist multiple times on a parent and thus can be removed more than
        # once.
        if action.id not in self._actions or action.id in assigned_ids:
            return

        # If the action occurs in another action we can abort any further
        # processing
        for entry in self._actions.values():
            if action in entry.get_actions()[0]:
                return

        # Delete before recursing, else children see this as still referenced
        children = action.get_actions()[0] if recursive else []
        del self._actions[action.id]

        for child in children:
            self.remove_unused(child, True, assigned_ids)

    def remove_orphaned_invalid_actions(self) -> bool:
        """Removes invalid actions that no valid action holds, directly or indirectly.

        Returns:
            True if any action was removed
        """
        held_ids = {
            action.id
            for action in self.depth_first_traversal(
                [action for action in self._actions.values() if action.is_valid()]
            )
        }
        orphaned_ids = [
            action_id for action_id in self._actions if action_id not in held_ids
        ]
        for action_id in orphaned_ids:
            del self._actions[action_id]
        return len(orphaned_ids) > 0

    def parents_of(
        self, action: AbstractActionData
    ) -> list[tuple[AbstractActionData, str]]:
        """Returns every container entry in the library holding the action.

        Args:
            action: the action to find the parents of

        Returns:
            One (parent, selector) pair per occurrence of the action
        """
        parents = []
        for entry in self._actions.values():
            for child, selector in zip(*entry.get_actions()):
                if child is action:
                    parents.append((entry, selector))
        return parents

    def subtree_ids(self, action: AbstractActionData) -> set[uuid.UUID]:
        """Returns the ids of the action and all its descendants.

        Args:
            action: the top action of the subtree

        Returns:
            Ids of every action in the subtree
        """
        return {entry.id for entry in self.depth_first_traversal([action])}

    def would_create_cycle(
        self, action: AbstractActionData, target_owner: AbstractActionData
    ) -> bool:
        """Returns whether inserting the action into the target creates a cycle.

        Args:
            action: the action to insert
            target_owner: the action whose container receives the action

        Returns:
            True if the target is the action or one of its descendants
        """
        return target_owner.id in self.subtree_ids(action)

    def clone_subtree(self, action: AbstractActionData) -> AbstractActionData:
        """Create an independent copy of an action and its descendants.

        Args:
            action: the top action of the subtree to copy

        Returns:
            The copy of the given action with its descendants.
        """
        # Clone each action in post order to ensure children exist before parents.
        scratch = Library()
        for original in self.depth_first_traversal([action]):
            node = original.to_xml()
            clone = plugin_manager.PluginManager().tag_map[original.tag]()
            clone.from_xml(node, scratch)
            clone.expanded = original.expanded
            scratch.add_action(clone)

        # Get cloned root of the subtree before assigning new IDs to all actions.
        root = scratch.get_action(action.id)
        for clone in scratch.actions_by_predicate(lambda _: True):
            clone._id = uuid.uuid4()
            self.add_action(clone)
        return root

    def derive_action_behavior_type(
        self,
        action: AbstractActionData,
        moved_from: tuple[AbstractActionData, AbstractActionData] | None = None,
    ) -> InputType | None:
        """Returns the InputType representing the action's current behavior.

        An action always has only a single behavior, even if used in multiple places.
        The behavior is derived based on the actions holding the action.

        Args:
            action: the action for which to determine the InputType
            moved_from: an action that is being moved and the parent it is leaving

        Returns:
            The InputType the action runs as, None if nothing determines it.
        """
        # Root action is always linked to an input item, thus it's type is returned.
        if is_root_action(action):
            return action.input_type
        # Ensure a single valid type combination exists.
        valid_types = action.valid_subtree_behavior_types
        if len(valid_types) == 1 or set(valid_types) == {
            InputType.JoystickButton,
            InputType.Keyboard,
        }:
            return valid_types[0]

        # Determine the possibly multiple parents holding the action being moved. Only
        # remove the parent from which the action is being moved away from when
        # determining the behavior type.
        parents = [parent for parent, _ in self.parents_of(action)]
        if moved_from is not None and action is moved_from[0]:
            parents.remove(moved_from[1])
        for parent in parents:
            behavior_type = (
                parent.child_behavior_type
                or self.derive_action_behavior_type(parent, moved_from)
            )
            if behavior_type is not None:
                return behavior_type
        return None

    def is_action_valid_for_insertion(
        self,
        action: AbstractActionData,
        insertion_mode: ActionInsertionMode,
        container_type: InputType,
        container_owner: AbstractActionData | None,
        moved_from: AbstractActionData | None = None,
    ) -> bool:
        """Returns whether the action can be inserted into a specific container.

        Args:
            action: the action to insert
            insertion_mode: how the action is to be inserted
            container_type: behavior type of the receiving container
            container_owner: the action owning the container, None for a sequence
                that does not exist yet
            moved_from: the parent the action is leaving when it is moved

        Returns:
            True if the action is compatible with the container's behavior and, when
            linking, causes no cycles and behaves the same everywhere it is used.
        """
        # Check actions to insert are compatible with the container.
        if insertion_mode == ActionInsertionMode.Copy:
            actions = self._actions_to_insert_for(action)
        else:
            actions = [action]
        if len(actions) == 0 or not all(
            entry.is_compatible_with_behavior(container_type) for entry in actions
        ):
            return False

        if insertion_mode == ActionInsertionMode.Copy:
            return True

        # For action linking we need to ensure that no cycles are created and that
        # actions are only linked in places where incompatible action types could not
        # possible be inserted in the future.
        if container_owner is not None and self.would_create_cycle(
            action, container_owner
        ):
            return False

        current_behavior_types = [
            self.derive_action_behavior_type(
                entry, (action, moved_from) if moved_from is not None else None
            )
            for entry in self._descendant_actions_inheriting_action_behavior(action)
        ]
        return all(
            behavior_type is None
            or are_input_types_compatible(container_type, behavior_type)
            for behavior_type in current_behavior_types
        )

    def _descendant_actions_inheriting_action_behavior(
        self, action: AbstractActionData
    ) -> list[AbstractActionData]:
        """Returns the child actions holding additional actions without overriding the
        action's behavior type.

        Args:
            action: the top action of the subtree to search

        Returns:
            The action itself and its descendants, without actions that hold no child
            actions and actions below one that changes the behavior
        """
        if not action._valid_selectors():
            return []
        entries = [action]
        if action.child_behavior_type is None:
            for child in action.get_actions()[0]:
                entries.extend(
                    self._descendant_actions_inheriting_action_behavior(child)
                )
        return entries

    def insert_action_into_container(
        self,
        action: AbstractActionData,
        insertion_mode: ActionInsertionMode,
        container_owner: AbstractActionData,
        selector: str,
        position: int,
    ) -> list[AbstractActionData]:
        """Inserts an existing action into a container by linking or copying.

        Linking a Root action inserts the Root itself, copying it inserts copies of its
        contained actions.

        Args:
            action: the action to insert
            insertion_mode: how the action is to be inserted
            container_owner: the action owning the receiving container
            selector: name of the receiving container
            position: index at which to insert actions into the given container

        Returns:
            The actions placed into the container, copies in copy mode.
        """
        if insertion_mode == ActionInsertionMode.Copy:
            action_copy = self.clone_subtree(action)
            inserted_actions = self._actions_to_insert_for(action_copy)
            # Only the Root's children are inserted, the copied Root itself is unused.
            if is_root_action(action_copy):
                self.delete_action(action_copy.id)
        elif insertion_mode == ActionInsertionMode.Link:
            inserted_actions = [action]

        for offset, entry in enumerate(inserted_actions):
            container_owner.insert_action(
                entry, selector, DataInsertionMode.Prepend, position + offset
            )
        return inserted_actions

    def _actions_to_insert_for(
        self, action: AbstractActionData
    ) -> list[AbstractActionData]:
        """Returns the actions that need to be inserted for a copy of the given action.

        Handles both normal actions and the special Root action in a single function.
        Root action always returns the list of its contained children. All other actions
        return themselves.

        Args:
            action: the action to insert

        Returns:
            The top-level actions of a sequence's Root, otherwise the action itself.
        """
        if is_root_action(action):
            return list(action.get_actions("children")[0])
        return [action]

    def actions_by_type(
        self, action_type: type[AbstractActionData]
    ) -> list[AbstractActionData]:
        """Returns all actions in the library matching the given type.

        Args:
            action_type: type of the action to return

        Returns:
            All actions of the given type
        """
        return [a for a in self._actions.values() if isinstance(a, action_type)]

    def actions_by_predicate(
        self, predicate: Callable[[AbstractActionData], bool]
    ) -> list[AbstractActionData]:
        """Returns the list of actions fulfilling the given predicate.

        Args:
            predicate: the predicate to evaluate on each action

        Returns:
            List of all actions fulfilling the given predicate
        """
        actions = []
        for action in self._actions.values():
            if predicate(action):
                actions.append(action)
        return actions

    def get_action(self, key: uuid.UUID) -> AbstractActionData:
        """Returns the action specified by the key.

        If there is no action with the specified key an exception is throw.

        Args:
            key: the key to return an action for

        Returns:
            The  instance stored at the given key
        """
        if key not in self._actions:
            raise error.GremlinError(f"Invalid key for library action: {key}")
        return self._actions[key]

    def has_action(self, key: uuid.UUID) -> bool:
        """Checks if an action exists with the given key.

        Args:
            key: the key to check for

        Returns:
            True if an action exists for the specific key, False otherwise
        """
        return key in self._actions

    def from_xml(self, node: ElementTree.Element) -> None:
        """Parses a library node to populate this instance.

        Args:
            node: XML node containing the library information
        """
        parse_later = []

        def can_parse(entry: ElementTree.Element) -> bool:
            return all(aid in self._actions for aid in read_action_ids(entry))

        # Parse all actions
        for entry in node.findall("./library/action"):
            # Ensure all required attributes are present
            if not {"id", "type"}.issubset(entry.keys()):
                raise error.ProfileError("Incomplete library action specification")

            # Ensure the action type is known
            type_key = entry.get("type")
            if type_key not in plugin_manager.PluginManager().tag_map:
                action_id = safe_read(entry, "id", uuid.UUID)
                raise error.ProfileError(
                    f"Unknown type '{type_key}' in action with id '{action_id}'"
                )

            # Check if all actions referenced by this action have already
            # been parsed, if yes parse it otherwise attempt to process it
            # again at a later stage.
            if can_parse(entry):
                self._parse_xml_action(entry)
            else:
                parse_later.append(entry)

        # Parse all actions that have missing child actions and repeat this
        # until no action with missing child actions remains.
        while len(parse_later) > 0:
            unresolved = []
            for entry in parse_later:
                if can_parse(entry):
                    self._parse_xml_action(entry)
                else:
                    unresolved.append(entry)

            # A pass that parses nothing means the remaining actions contain each
            # other or refer to missing actions.
            if len(unresolved) == len(parse_later):
                logging.getLogger("system").error(
                    "Loading profile failed due to action resolution chain"
                )
                break
            parse_later = unresolved

        # Restore action sequence as it appears in the file to maintain serialization
        # consistency for change detection tests.
        file_ids = [
            safe_read(entry, "id", uuid.UUID)
            for entry in node.findall("./library/action")
        ]
        self._actions = {
            fid: self._actions[fid] for fid in file_ids if fid in self._actions
        }

    def to_xml(self) -> ElementTree.Element:
        """Returns an XML node encoding the content of this library.

        Returns:
            XML node holding the instance's content
        """
        node = ElementTree.Element("library")
        for action in self._actions.values():
            node.append(action.to_xml())
        return node

    def _parse_xml_action(self, action: ElementTree.Element) -> None:
        """Parses an action XML node and stores it within the library.

        Args:
            action: XML node to parse
        """
        type_key = action.get("type")
        action_obj = plugin_manager.PluginManager().tag_map[type_key]()
        action_obj.from_xml(action, self)
        if action_obj.id in self._actions:
            raise error.ProfileError(
                f"Duplicate library action entry with id '{action_obj.id}'"
            )
        self._actions[action_obj.id] = action_obj

    def depth_first_traversal(
        self, actions: Sequence[AbstractActionData]
    ) -> list[AbstractActionData]:
        """Returns the actions and all their descendants, children before parents.

        Args:
            actions: the top actions of the subtrees

        Returns:
            Every action in the subtrees in post-order, each listed once
        """
        ordered = []
        visited = set()
        pending = [(action, False) for action in actions]
        while pending:
            current, children_done = pending.pop()
            if children_done:
                ordered.append(current)
                continue
            if current.id in visited:
                continue
            visited.add(current.id)
            pending.append((current, True))
            pending.extend((child, False) for child in current.get_actions()[0])
        return ordered


@dataclasses.dataclass
class DeviceInfo:
    """Captures information about a generic device."""

    device_uuid: uuid.UUID = dill.UUID_Invalid
    name: str = ""

    def from_xml(self, node: ElementTree.Element) -> None:
        """Sets attributes from an XML node.

        Args:
            node: XML node containing the device information
        """
        self.device_uuid = read_subelement(node, "device-id")
        self.name = read_subelement(node, "device-name")

    def to_xml(self) -> ElementTree.Element:
        """Returns an XML node representing this device information.

        Returns:
            XML node containing the device's information
        """
        node = ElementTree.Element("device")
        node.append(create_subelement_node("device-id", self.device_uuid))
        node.append(create_subelement_node("device-name", self.name))
        return node


class DeviceDatabase:
    """Database tracking devices used in a profile.

    This information can be useful when a device present in a profile is
    disconnected.
    """

    def __init__(self) -> None:
        self.devices: dict[uuid.UUID, DeviceInfo] = {}

    def update_for_uuids(self, uuids: Iterable[uuid.UUID]) -> None:
        """Update information for given UUIDs for any connected devices."""
        for device_uuid in uuids:
            try:
                dev = device_initialization.device_for_uuid(device_uuid)
                self.devices[device_uuid] = DeviceInfo(device_uuid, dev.name)
            except KeyError:
                # Device is not connected, we have no information to add.
                continue

    def from_xml(self, node: ElementTree.Element) -> None:
        """Populates the device database from an XML node.

        Args:
            node: XML node containing device information
        """
        self.devices.clear()
        for device_node in node.findall("./devices/device"):
            device_info = DeviceInfo()
            device_info.from_xml(device_node)
            self.devices[device_info.device_uuid] = device_info

    def to_xml(self) -> ElementTree.Element:
        """Returns an XML node representing all devices in the database.

        Returns:
            XML node containing all device information
        """
        node = ElementTree.Element("devices")
        for device_info in self.devices.values():
            node.append(device_info.to_xml())
        return node


class Profile:
    """Stores the contents and an entire configuration profile."""

    current_version = 17

    def __init__(self) -> None:
        self.inputs: dict[uuid.UUID, list[InputItem]] = {}
        self.library = Library()
        self.device_database = DeviceDatabase()
        self.settings = Settings(self)
        self.modes = ModeHierarchy(self)
        self.scripts = ScriptManager(self)
        self.fpath: Path | None = None
        LogicalDevice().reset()

    def from_xml(self, fpath: Path) -> None:
        """Reads the content of an XML file and initializes the profile.

        Args:
            fpath: path to the XML file to parse
        """
        # Parse file into an XML document.
        tree = ElementTree.parse(str(fpath))
        root = tree.getroot()

        profile_migration.migrate_profile(root, fpath)
        version = int(root.get("version", "0"))
        if version != Profile.current_version:
            signal.display_error(
                f"Attempting to load an unsupported profile. Profile is of "
                f"version {version} but only version 14 and up is supported."
            )
            return

        # Create library entries and modes.
        self.fpath = fpath
        self.settings.from_xml(root)
        self._logical_devices_from_xml(root)
        self.library.from_xml(root)
        self.device_database.from_xml(root)
        self.modes.from_xml(root)
        self.scripts.from_xml(root)

        # Parse individual inputs.
        for node in root.findall("./inputs/input"):
            self._process_input(node)

    def to_xml(self, fpath: Path) -> None:
        """Writes the profile's content to an XML file.

        Args:
            fpath: path to the XML file in which to write the content
        """
        root = ElementTree.Element("profile")
        root.set("version", str(Profile.current_version))

        # Serialize inputs entries.
        inputs = ElementTree.Element("inputs")

        # Process physical inputs.
        for device_data in self.inputs.values():
            for input_data in device_data:
                if len(input_data.action_sequences) > 0:
                    inputs.append(input_data.to_xml())
        root.append(inputs)

        # Managed content.
        root.append(self.settings.to_xml())
        root.append(self._logical_devices_to_xml())
        root.append(self.library.to_xml())
        root.append(self.modes.to_xml())
        root.append(self.scripts.to_xml())
        self.device_database.update_for_uuids(self.inputs)
        root.append(self.device_database.to_xml())

        # Serialize XML document.
        ugly_xml = ElementTree.tostring(root, encoding="utf-8")
        dom_xml = minidom.parseString(ugly_xml)
        with open(str(fpath), "w", encoding="utf-8-sig") as out:
            out.write(dom_xml.toprettyxml(indent="    "))

    def get_input_count(
        self,
        device_guid: uuid.UUID,
        input_type: InputType,
        input_id: int | ScanCode,
        mode: str,
    ) -> int:
        """Returns the number of InputItem instances corresponding to the
        provided information.

        Args:
            device_guid: GUID of the device
            input_type: type of the input
            input_id: id of the input
            mode: name of the mode

        Returns:
            Number of InputItem instances linked with the given information
        """
        if device_guid not in self.inputs:
            return 0

        for item in self.inputs[device_guid]:
            if (
                item.input_type == input_type
                and item.input_id == input_id
                and item.mode == mode
            ):
                return len(item.action_sequences)

        return 0

    def get_input_item(
        self,
        device_guid: uuid.UUID,
        input_type: InputType,
        input_id: int | ScanCode,
        mode: str,
    ) -> InputItem | None:
        """Returns the InputItem corresponding to the provided information.

        Args:
            device_guid: GUID of the device
            input_type: type of the input
            input_id: id of the input
            mode: name of the mode of the input item

        Returns:
            InputItem corresponding to the given information, None if none exists
        """
        # Verify provided information has correct type information
        if not (
            isinstance(device_guid, uuid.UUID)
            and isinstance(input_type, InputType)
            and type(input_id) in [int, tuple]
            and isinstance(mode, str)
        ):
            raise error.ProfileError("Invalid input specification provided.")

        for item in self.inputs.get(device_guid, []):
            if (
                item.input_type == input_type
                and item.input_id == input_id
                and item.mode == mode
            ):
                return item
        return None

    def get_or_create_input_item(
        self,
        device_guid: uuid.UUID,
        input_type: InputType,
        input_id: int | ScanCode,
        mode: str,
    ) -> InputItem:
        """Returns the InputItem corresponding to the provided information, creating
        an empty one if none exists.

        Args:
            device_guid: GUID of the device
            input_type: type of the input
            input_id: id of the input
            mode: name of the mode of the input item

        Returns:
            InputItem corresponding to the given information
        """
        item = self.get_input_item(device_guid, input_type, input_id, mode)
        if item is None:
            item = InputItem(self.library, device_guid, input_type, input_id, mode)
            self.inputs.setdefault(device_guid, []).append(item)
        return item

    def assigned_roots(self) -> list[RootData]:
        """Returns the Root of every action sequence assigned to an input."""
        return [
            root_action
            for input_items in self.inputs.values()
            for input_item in input_items
            for root_action in input_item.action_sequences
        ]

    def assigned_actions_by_type[T: AbstractActionData](
        self, action_type: type[T]
    ) -> list[T]:
        """Returns all actions of the given type reachable from an action sequence.

        Args:
            action_type: type of the action to return

        Returns:
            All assigned actions of the given type, each listed once
        """
        return [
            action
            for action in self.library.depth_first_traversal(self.assigned_roots())
            if isinstance(action, action_type)
        ]

    def input_items_using_action(self, action: AbstractActionData) -> list[InputItem]:
        """Returns every input item whose action sequences contain the action.

        Args:
            action: action to look for

        Returns:
            Input items using the action
        """
        return [
            input_item
            for input_items in self.inputs.values()
            for input_item in input_items
            if any(
                entry is action
                for entry in self.library.depth_first_traversal(
                    input_item.action_sequences
                )
            )
        ]

    def action_occurrence_counts(self) -> dict[uuid.UUID, int]:
        """Returns the number of container slots and inputs holding each action.

        An action listed twice by one container counts twice.

        Returns:
            Number of occurrences per action id, absent for actions nothing holds
        """
        counts: dict[uuid.UUID, int] = {}
        for container in self.library.actions_by_predicate(lambda _: True):
            for child in container.get_actions()[0]:
                counts[child.id] = counts.get(child.id, 0) + 1
        for root_action in self.assigned_roots():
            counts[root_action.id] = counts.get(root_action.id, 0) + 1
        return counts

    def remove_unused(self, action: AbstractActionData) -> None:
        """Removes the action and its descendants from the library if unused.

        Actions held by a container and Roots assigned to an input are in use.

        Args:
            action: the action to remove
        """
        self.library.remove_unused(
            action,
            recursive=True,
            assigned_ids={root_action.id for root_action in self.assigned_roots()},
        )

    def remove_action(self, action: AbstractActionData, root_action: RootData) -> None:
        """Removes an action from the specified action sequence.

        Args:
            action: the action instance to remove
            root_action: root action of the sequence from which to remove the action
        """
        # Remove action from its parent
        all_actions = [(root_action, child) for child in root_action.get_actions()]
        while len(all_actions) > 0:
            entry = all_actions.pop(0)
            all_actions.extend([(entry[1], child) for child in entry[1].get_actions()])

            if entry[1] == action:
                entry[0].remove_action(action)
                break

        # Remove the action and its children from the library if they are
        # unused
        self.remove_unused(action)

    def has_unsaved_changes(self) -> bool:
        """Checks if the profile has unsaved changes.

        Returns:
            True if there are unsaved changes, False otherwise
        """
        if self.fpath is None:
            return True
        else:
            tmp_path = os.path.join(os.getenv("temp"), "gremlin.xml")
            self.to_xml(tmp_path)
            current_sha = hashlib.sha256(
                open(tmp_path, encoding="utf-8-sig").read().encode("utf-8")
            ).hexdigest()
            profile_sha = hashlib.sha256(
                open(self.fpath, encoding="utf-8-sig").read().encode("utf-8")
            ).hexdigest()

            return current_sha != profile_sha

    def _process_input(self, node: ElementTree.Element) -> None:
        """Processes an InputItem XML node and stores it.

        Args:
            node: XML node containing InputItem data
        """
        item = InputItem.from_xml(node, self.library)

        if item.device_id not in self.inputs:
            self.inputs[item.device_id] = []
        self.inputs[item.device_id].append(item)

    def _logical_devices_from_xml(self, root_node: ElementTree.Element) -> None:
        logical = LogicalDevice()
        for node in root_node.findall("./logical-device/input"):
            logical.create(
                read_subelement(node, "input-type"),
                read_subelement(node, "input-id"),
                read_subelement(node, "label"),
            )

    def _logical_devices_to_xml(self) -> ElementTree.Element:
        node = ElementTree.Element("logical-device")
        for input in LogicalDevice().inputs_of_type():
            input_node = ElementTree.Element("input")
            input_node.append(create_subelement_node("input-type", input.type))
            input_node.append(create_subelement_node("input-id", input.id))
            input_node.append(create_subelement_node("label", input.label))
            node.append(input_node)
        return node


class InputItem:
    """Represents the configuration of a single input in a particular mode."""

    def __init__(
        self,
        library: Library,
        device_id: uuid.UUID,
        input_type: InputType,
        input_id: int | ScanCode,
        mode: str,
    ) -> None:
        """Creates a new instance.

        Args:
            library: library instance that contains all action definitions
            device_id: id of the device the input belongs to
            input_type: type of the input
            input_id: id of the input, an int for joysticks and a scan code for
                keyboards
            mode: name of the mode the configuration applies to
        """
        self.device_id = device_id
        self.input_type = input_type
        self.input_id = input_id
        self.mode = mode
        self.library = library
        self.action_sequences: list[RootData] = []
        self.is_active = True

    @classmethod
    def from_xml(cls, node: ElementTree.Element, library: Library) -> Self:
        """Creates an instance from the content of an XML node.

        Args:
            node: XML node containing the input item's data
            library: library instance that contains all action definitions

        Returns:
            Input item described by the node
        """
        device_id = read_subelement(node, "device-id")
        input_type = read_subelement(node, "input-type")
        input_id = read_subelement(node, "input-id")

        # If the input is from a keyboard convert the input id into
        # the scan code and extended input flag
        if input_type == InputType.Keyboard:
            input_id = (input_id & 0xFF, input_id >> 8 == 1)

        item = cls(
            library, device_id, input_type, input_id, read_subelement(node, "mode")
        )
        for root_id in read_subelements(node, "root-action"):
            if not library.has_action(root_id):
                raise error.ProfileError(
                    f"{item.descriptor()} links to an invalid library item {root_id}"
                )
            root_action = library.get_action(root_id)
            assert is_root_action(root_action)
            item.action_sequences.append(root_action)
        return item

    def to_xml(self) -> ElementTree.Element:
        node = ElementTree.Element("input")

        # Input item specification
        node.append(create_subelement_node("device-id", self.device_id))
        node.append(create_subelement_node("input-type", self.input_type))
        node.append(create_subelement_node("mode", self.mode))
        input_id = self.input_id

        # To convert keyboard input tuples (scan_code, extended_bit) to integer:
        # input_id = extended_bit << 8 | scan_code
        if self.input_type == InputType.Keyboard:
            assert isinstance(self.input_id, tuple) and len(self.input_id) == 2
            input_id = self.input_id[1] << 8 | self.input_id[0]
        node.append(create_subelement_node("input-id", input_id))

        for root_action in self.action_sequences:
            node.append(create_subelement_node("root-action", root_action.id))

        return node

    def descriptor(self) -> str:
        """Returns a string representation describing the input item.

        Returns:
            String identifying this input item in a textual manner
        """
        return (
            f"{self.device_id}: {InputType.to_string(self.input_type)} {self.input_id}"
        )

    def create_action_sequence_at_index(self, index: int) -> RootData:
        """Creates a new action sequence at the given index of this input item.

        Args:
            index: position of the new sequence among this input item's sequences

        Returns:
            Root action of the new sequence
        """
        root_action = plugin_manager.PluginManager().create_instance(
            "Root", self.input_type
        )
        assert root_action is not None and is_root_action(root_action)
        self.action_sequences.insert(index, root_action)
        return root_action

    def link_action_sequence_at_index(self, root_action: RootData, index: int) -> None:
        """Adds an existing action sequence at the given index of this input item.

        Args:
            root_action: root action of the sequence to link
            index: position of the sequence among this input item's sequences
        """
        self.action_sequences.insert(index, root_action)

    def remove_action_sequence(self, root_action: RootData) -> None:
        """Removes the action sequence with the given root action if present.

        Args:
            root_action: root action of the sequence to remove
        """
        if root_action in self.action_sequences:
            self.action_sequences.remove(root_action)


class ModeHierarchy:
    """Contains all the modes and their hierarchical information."""

    def __init__(self, parent_profile: Profile) -> None:
        """Creates a new mode hierarchy.

        Args:
            parent_profile: the profile this mode hierarchy is associated with
        """
        self._profile = parent_profile
        self._hierarchy = TreeNode("")
        self._hierarchy.add_child(TreeNode("Default"))

    @property
    def first_mode(self) -> str:
        """Returns the alphabetically first mode without a parent.

        Returns:
            Name of the first mode
        """
        return min(child.value for child in self._hierarchy.children)

    def mode_names(self) -> list[str]:
        """Returns a list containing the names of all modes.

        Returns:
            List of all mode names
        """
        return sorted([node.value for node in self.mode_list()])

    def mode_list(self) -> list[TreeNode]:
        """Returns a list of all mode nodes.

        Returns:
            List containing TreeNodes of all modes
        """
        modes = self._hierarchy.nodes_matching(lambda x: True)
        modes.remove(self._hierarchy)
        return modes

    def valid_parents(self, mode_name: str) -> list[str]:
        """Returns the list of parents that are valid for the given mode.

        Args:
            mode_name: name of the mode for which to return valid parents

        Returns:
            List of valid parents for the specified mode
        """
        parent_candidates = []
        mode_node = self.find_mode(mode_name)
        for node in self.mode_list():
            if not mode_node.is_descendant(node) and node != mode_node:
                parent_candidates.append(node.value)
        return sorted(parent_candidates)

    def find_mode(self, mode_name: str) -> TreeNode:
        """Returns the node corresponding to the name with the given name.

        Args:
            mode_name: name of the mode to find and return

        Returns:
            Node corresponding to the node with the provided name
        """
        nodes = self._hierarchy.nodes_matching(lambda x: mode_name == x.value)
        if len(nodes) > 1:
            raise error.GremlinError(f"More than one mode named '{mode_name}' exists")
        elif len(nodes) == 0:
            raise error.GremlinError(f"No node with the name '{mode_name}' exists")
        return nodes[0]

    def add_mode(self, mode_name: str) -> None:
        """Adds a new mode to the hierarchy.

        Args:
            mode_name: name of the new mode to add
        """
        if self.mode_exists(mode_name):
            raise error.GremlinError(
                f"Attempting to add an already existing mode '{mode_name}'."
            )
        self._hierarchy.add_child(TreeNode(mode_name))

    def delete_mode(self, mode_name: str) -> None:
        """Deletes the mode with the given name from the hierarchy.

        Args:
            mode_name: name of the mode to delete
        """
        if not self.mode_exists(mode_name):
            raise error.GremlinError(
                f"Attempting to delete a non-existant mode '{mode_name}'."
            )

        # Find node and remove it from the hierarchy tree but reconnect its
        # children to their grandparent.
        node = self.find_mode(mode_name)
        parent_node = node.parent
        node.detach()
        for child in node.children[:]:
            child.set_parent(parent_node)

        # Find all InputItem actions using the mode being deleted and remove
        # them as well.
        for device_id, input_items in self._profile.inputs.items():
            self._profile.inputs[device_id] = [
                x for x in input_items if x.mode != mode_name
            ]

        if self._profile.settings.startup_mode == mode_name:
            self._profile.settings.startup_mode = "Use Heuristic"

    def rename_mode(self, old_name: str, new_name: str) -> None:
        """Changes the name of an existing mode.

        Args:
            old_name: name of the mode to rename
            new_name: new name for the mode
        """
        # Don't do anything if the names are the same
        if old_name == new_name:
            return

        # Handle missing mode to rename
        if not self.mode_exists(old_name):
            raise error.GremlinError(
                f"Attempting to rename non-existant mode '{old_name}'"
            )
        # Raise an error if renaming to an existing name
        elif self.mode_exists(new_name):
            raise error.GremlinError(
                f"Unable to rename '{old_name}' to '{new_name}' as a mode "
                f"with that name already exists"
            )

        # Perform renaming of the mode
        node = self.find_mode(old_name)
        node.value = new_name

        # Find all actions associated to the old mode name
        for action in self._actions_with_mode(old_name):
            action.mode = new_name

        if self._profile.settings.startup_mode == old_name:
            self._profile.settings.startup_mode = new_name

    def set_parent(self, mode_name: str, parent_name: str | None) -> None:
        """Sets the parent of the specified mode.

        Args:
            mode_name: name of the mode to set the parent of
            parent_name: name of the new parent mode
        """
        mode_node = self.find_mode(mode_name)
        parent_node = self.find_mode(parent_name)
        # Detach node before setting new parent to avoid cycle detection
        mode_node.detach()
        mode_node.set_parent(parent_node)

    def mode_exists(self, name: str) -> bool:
        """Checks if a mode with a given name already exists.

        Args:
            name: name of the mode to check for existence

        Returns:
            True if the mode exists, False otherwise
        """
        return len(self._hierarchy.nodes_matching(lambda x: name == x.value)) > 0

    def from_xml(self, root: ElementTree.Element) -> None:
        # Parse individual nodes
        nodes = {}
        node_parents = {}
        for node in root.findall("./modes/mode"):
            if "parent" in node.attrib:
                node_parents[node.text] = node.get("parent")
            nodes[node.text] = TreeNode(node.text)

        # Reconstruct tree structure
        for child, parent in node_parents.items():
            nodes[child].set_parent(nodes[parent])

        self._hierarchy = TreeNode("")
        for node in nodes.values():
            if node.parent is None:
                node.set_parent(self._hierarchy)

    def to_xml(self) -> ElementTree.Element:
        node = ElementTree.Element("modes")
        for mode in self._hierarchy.nodes_matching(lambda x: True):
            if mode.parent is None:
                continue

            n_mode = ElementTree.Element("mode")
            n_mode.text = mode.value
            if mode.parent != self._hierarchy:
                n_mode.set("parent", safe_format(mode.parent.value, str))
            node.append(n_mode)
        return node

    def _actions_with_mode(self, mode: str) -> list[AbstractActionData]:
        """Returns all actions belonging to the given mode.

        Args:
            mode: name of the mode for which to return all actions
        """
        actions = []
        for action_list in self._profile.inputs.values():
            actions.extend([x for x in action_list if x.mode == mode])
        return actions


class ScriptManager:
    def __init__(self, profile: Profile) -> None:
        """Creates a new instance.

        Each script is uniquely identified by the path to the script as well
        as its assigned name.

        Args:
            profile: the profile whose scripts to manage
        """
        self._profile = profile
        self._scripts: list[Script] = []

    @property
    def scripts(self) -> list[Script]:
        """Returns all managed scripts.

        Returns:
            List of all managed scripts
        """
        return self._scripts

    def add_script(self, path: Path) -> None:
        """Adds a new script to the manager.

        Args:
            path: path to the script's location
        """
        self._scripts.append(Script(path, self._default_name(path)))
        self._scripts.sort(key=lambda s: (s.path, s.name))

    def remove_script(self, path: Path, name: str) -> None:
        """Removes the specified script.

        Args:
            path: path to the script
            name: name of the script
        """
        script = self._find_instance(path, name)
        if script:
            self._scripts.remove(script)

    def rename_script(self, path: Path, old_name: str, new_name: str) -> None:
        """Renames the specified script.

        Args:
            path: path to the script
            old_name: current name of the script
            new_name: new name to use for the script
        """
        names = [s.name for s in self.scripts if s.path == path]
        if new_name not in names:
            script = self._find_instance(path, old_name)
            script.name = new_name
            self._scripts.sort(key=lambda s: (s.path, s.name))

    def index_of(self, path: Path, name: str) -> int:
        """Returns the index of the specified script.

        Args:
            path: path to the script
            name: name of the script

        Returns:
            Index of the script in the list of scripts
        """
        instance = self._find_instance(path, name)
        if not instance:
            raise error.GremlinError(f"Unable to find script {path} with name '{name}'")
        return self._scripts.index(instance)

    def _default_name(self, path: Path) -> str:
        """Generates a valid default name for the given script path.

        Args:
            path: path to the script

        Returns:
            Valid name to use for the script that doesn't clash with other
            existing scripts.
        """
        names = [s.name for s in self.scripts if s.path == path]
        for i in range(len(names) + 1):
            candidate = f"Instance {i + 1}"
            if candidate not in names:
                return candidate
        raise error.GremlinError(f"Unablle to find a valid default name for {path}")

    def from_xml(self, root: ElementTree.Element) -> None:
        for node in root.findall("./scripts/script"):
            try:
                script_instance = Script()
                script_instance.from_xml(node)
                self._scripts.append(script_instance)
            except error.GremlinError as e:
                logging.getLogger("system").error(f"Failure to load a user script: {e}")
        self._scripts.sort(key=lambda s: (s.path, s.name))

    def to_xml(self) -> ElementTree.Element:
        script_node = ElementTree.Element("scripts")
        for script in self._scripts:
            node = script.to_xml()
            if node is not None:
                script_node.append(node)
        return script_node

    def _find_instance(self, path: Path, name: str) -> Script | None:
        """Attempts to find the specified script.

        Args:
            path: path to the script
            name: name of the script

        Returns:
            The script instance if one is found, else None
        """
        for script in self._scripts:
            if script.path == path and script.name == name:
                return script
        return None
