# SPDX-License-Identifier: GPL-3.0-only

import math
import time
import uuid
from array import array
from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass
from typing import ClassVar

from PySide6 import QtCore

import dill
import gremlin.ui.type_aliases as ta
from gremlin import (
    common,
    device_initialization,
    event_handler,
    keyboard,
    shared_state,
    util,
)
from gremlin.config import Configuration
from gremlin.error import GremlinError
from gremlin.input_cache import (
    DeviceDatabase,
    Joystick,
)
from gremlin.logical_device import LogicalDevice
from gremlin.profile import (
    InputItem,
    is_root_action,
)
from gremlin.signal import signal
from gremlin.types import (
    Event,
    InputType,
    ScanCode,
)
from gremlin.ui import backend
from gremlin.ui.input_item_notifier import notify_input_item_changed

QML_IMPORT_NAME = "Gremlin.Device"
QML_IMPORT_MAJOR_VERSION = 1


def _description_from_item(item: InputItem) -> str:
    if not item:
        return ""
    return " / ".join(
        root_action.description
        for root_action in item.action_sequences
        if root_action.description
    )


def _action_labels_from_item(item: InputItem) -> list[str]:
    """Returns the labels of every action across all of the item's sequences."""
    if not item:
        return []
    labels = []
    for root_action in item.action_sequences:
        # Children push order reversed so they pop in their original order.
        pending = list(reversed(root_action.get_actions()[0]))
        while pending:
            action = pending.pop()
            if not is_root_action(action):
                labels.append(action.chip_label or action.name)
            pending.extend(reversed(action.get_actions()[0]))
    return labels


def _retrieve_device_name_from_database(device_guid: uuid.UUID) -> str:
    """Returns the name the profile stored for a device in its database."""
    device_info = shared_state.get_current_profile().device_database.devices.get(
        device_guid
    )
    return device_info.name if device_info else "Unknown Joystick"


def device_and_input_names(
    device_guid: uuid.UUID, input_type: InputType, input_id: int | ScanCode
) -> tuple[str, str]:
    """Returns the UI names of the given device and input.

    Args:
        device_guid: device the input belongs to
        input_type: type of the input
        input_id: id of the input

    Returns:
        Tuple containing the device name and input name.
    """
    if device_guid == dill.UUID_LogicalDevice:
        identifier = LogicalDevice.Input.Identifier(input_type, input_id)
        # A profile can still reference a deleted logical input, which is named
        # like a new input's default label.
        if LogicalDevice().exists(identifier):
            input_name = LogicalDevice()[identifier].label
        else:
            input_name = f"{InputType.to_string(input_type).capitalize()} {input_id}"
        return "Logical Device", input_name

    input_name = common.input_to_ui_string(input_type, input_id)
    if device_guid == dill.UUID_Keyboard:
        device_name = "Keyboard"
    else:
        try:
            device = device_initialization.device_for_uuid(device_guid)
            device_name = device.name
            mapping = DeviceDatabase().get_mapping(device)
            if mapping is not None:
                input_name = mapping.input_name((input_type, input_id))
        except KeyError:
            device_name = _retrieve_device_name_from_database(device_guid)
    return device_name, input_name


def _logical_device_summary() -> dill.DeviceSummary:
    """Returns a summary describing the logical device like a DILL device."""
    logical = LogicalDevice()
    summary = dill.DeviceSummary(dill._DeviceSummary())
    summary.device_guid = dill.GUID_LogicalDevice
    summary.name = "Logical Device"
    summary.axis_count = logical.axis_count
    summary.button_count = logical.button_count
    summary.hat_count = logical.hat_count
    return summary


def _device_input_ids(device_uuid: uuid.UUID, input_type: InputType) -> list[int]:
    """Returns the ids of all inputs of the given type a device has.

    Args:
        device_uuid: identifier of a physical, vJoy, or the logical device
        input_type: type of the inputs to return

    Returns:
        Ids of the device's inputs in display order
    """
    if device_uuid == dill.UUID_LogicalDevice:
        return sorted(e.id for e in LogicalDevice().inputs_of_type([input_type]))

    device = dill.DILL.get_device_information_by_guid(dill.GUID.from_uuid(device_uuid))
    match input_type:
        case InputType.JoystickAxis:
            return [e.axis_index for e in device.axis_map[: device.axis_count]]
        case InputType.JoystickButton:
            return list(range(1, device.button_count + 1))
        case InputType.JoystickHat:
            return list(range(1, device.hat_count + 1))
        case _:
            raise GremlinError(f"Devices have no inputs of type {input_type}")


@ta.QmlElement
class InputIdentifier(QtCore.QObject):
    """Stores the identifier of a single input item."""

    changed = QtCore.Signal()

    def __init__(
        self,
        device_guid: uuid.UUID | None = None,
        input_type: InputType | None = None,
        input_id: int | ScanCode | None = None,
        parent: ta.OQO = None,
    ) -> None:
        super().__init__(parent)

        self.device_guid = device_guid
        self.input_type = input_type
        self.input_id = input_id

    @QtCore.Property(str, notify=changed)
    def label(self) -> str:
        if self.isValid:
            device_name, input_name = device_and_input_names(
                self.device_guid, self.input_type, self.input_id
            )
            return f"{device_name} - {input_name}"
        else:
            return "No input"

    @QtCore.Property(bool, notify=changed)
    def isValid(self) -> bool:
        return (
            self.device_guid is not None
            and self.input_type is not None
            and self.input_id is not None
        )

    @property
    def linear_index(self) -> int:
        """Returns the linear index of the input item.

        The linear index is computed based on the device information and
        the input type and id.

        Returns:
            The linear index of the input item
        """
        if self.device_guid is None or self.input_type is None or self.input_id is None:
            raise GremlinError("Cannot compute linear index of invalid input")
        # Only keyboard inputs, which have no linear index, use a different type.
        assert isinstance(self.input_id, int)

        device_info = dill.DILL.get_device_information_by_guid(
            dill.GUID.from_uuid(self.device_guid)
        )
        return input_row(device_info, self.input_type, self.input_id)

    def __eq__(self, other: InputIdentifier) -> bool:
        return (
            self.device_guid == other.device_guid
            and self.input_type == other.input_type
            and self.input_id == other.input_id
        )


def input_row(
    device_info: dill.DeviceSummary, input_type: InputType, input_id: int
) -> int:
    """Returns the row of an input in the listing of a device's inputs.

    Axes come first in axis_map order, then buttons, then hats.

    Args:
        device_info: device the input belongs to
        input_type: type of the input
        input_id: id of the input

    Returns:
        Row of the input
    """
    match input_type:
        case InputType.JoystickAxis:
            for i, axis in enumerate(device_info.axis_map):
                if axis.axis_index == input_id:
                    return i
            raise GremlinError("Invalid axis id for device")
        case InputType.JoystickButton:
            return device_info.axis_count + (input_id - 1)
        case InputType.JoystickHat:
            return device_info.axis_count + device_info.button_count + (input_id - 1)
        case _:
            raise GremlinError("Invalid input type for device")


def reuse_or_replace_identifier(
    current: InputIdentifier | None,
    device_guid: uuid.UUID | None,
    input_type: InputType | None,
    input_id: int | ScanCode | None,
    parent: QtCore.QObject,
) -> InputIdentifier:
    """Returns an identifier for the given input. Current one returned if they match.

    A replaced identifier is scheduled for deletion.

    Args:
        current: identifier currently being used, if any
        device_guid: guid of the input's device
        input_type: type of the input
        input_id: id of the input
        parent: owner of a newly created identifier

    Returns:
        Identifier referring to the given input.
    """
    if current is not None:
        if (
            current.device_guid == device_guid
            and current.input_type == input_type
            and current.input_id == input_id
        ):
            return current
        current.deleteLater()
    return InputIdentifier(device_guid, input_type, input_id, parent=parent)


@ta.QmlElement
class DeviceListModel(QtCore.QAbstractListModel):
    """Model containing basic information about all connected devices."""

    deviceTypeChanged = QtCore.Signal()
    selectedIndexChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"axes"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"buttons"),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(b"hats"),
        QtCore.Qt.ItemDataRole.UserRole + 5: QtCore.QByteArray(b"pid"),
        QtCore.Qt.ItemDataRole.UserRole + 6: QtCore.QByteArray(b"vid"),
        QtCore.Qt.ItemDataRole.UserRole + 7: QtCore.QByteArray(b"guid"),
        QtCore.Qt.ItemDataRole.UserRole + 8: QtCore.QByteArray(b"joy_id"),
        QtCore.Qt.ItemDataRole.UserRole + 9: QtCore.QByteArray(b"vjoy_id"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._selected_index = -1
        self._devices = device_initialization.input_devices()
        self._device_types = "physical_virtual"
        self._reload_devices()

        event_handler.EventListener().device_change_event.connect(self.update_model)
        signal.profileChanged.connect(self.update_model)

    @QtCore.Slot()
    def update_model(self) -> None:
        """Updates the model if the connected devices change."""
        self._reload_devices()

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._devices)

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int:
        if role not in self.roles:
            return "Unknown"

        device = self._devices[index.row()]
        match self.roles[role]:
            case "name":
                if device.is_virtual:
                    return f"{device.name} {device.vjoy_id}"
                return device.name
            case "axes":
                return device.axis_count
            case "buttons":
                return device.button_count
            case "hats":
                return device.hat_count
            case "pid":
                return f"{device.product_id:04X}"
            case "vid":
                return f"{device.vendor_id:04X}"
            case "guid":
                return str(device.device_guid)
            case "joy_id":
                return device.joystick_id
            case "vjoy_id":
                return device.vjoy_id
            case _:
                return "Unknown"

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    @QtCore.Slot(int, result=str)
    def uuidAtIndex(self, index: int) -> str:
        if len(self._devices) == 0:
            return str(dill.UUID_Invalid)
        if not (0 <= index < len(self._devices)):
            raise GremlinError("Provided index out of range")

        return str(self._devices[index].device_guid.uuid)

    def _reload_devices(self) -> None:
        self.beginResetModel()
        if self._device_types == "physical":
            self._devices = device_initialization.physical_devices()
        elif self._device_types == "virtual":
            self._devices = device_initialization.vjoy_devices()
        elif self._device_types == "input":
            self._devices = device_initialization.input_devices()
        elif self._device_types == "physical_virtual":
            self._devices = device_initialization.joystick_devices()
        elif self._device_types == "physical_virtual_logical":
            self._devices = [
                *device_initialization.joystick_devices(),
                _logical_device_summary(),
            ]
        self.endResetModel()

    def _set_device_type(self, types: str) -> None:
        """Sets which device types are going to be used.

        Valid options are:
        - physical
        - virtual
        - input (physical + input vJoy devices)
        - physical_virtual
        - physical_virtual_logical

        Args:
            types: the type of devices to list
        """
        self._device_types = types
        self._reload_devices()

    def _get_device_type(self) -> str:
        return self._device_types

    @QtCore.Property(str, constant=True)
    def logicalDeviceGuid(self) -> str:
        return str(dill.GUID_LogicalDevice)

    def _get_selected_index(self) -> int:
        return self._selected_index

    def _set_selected_index(self, index: int) -> None:
        if 0 <= index < len(self._devices) and index != self._selected_index:
            self._selected_index = index
            self.selectedIndexChanged.emit()

    deviceType = QtCore.Property(
        str,
        fget=_get_device_type,
        fset=_set_device_type,
        notify=deviceTypeChanged,
    )
    selectedIndex = QtCore.Property(
        int,
        fget=_get_selected_index,
        fset=_set_selected_index,
        notify=selectedIndexChanged,
    )


@ta.QmlElement
class Device(QtCore.QAbstractListModel):
    """Model providing access to information about a single device."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"actionSequenceCount"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(
            b"actionSequenceDisplayMode"
        ),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(b"description"),
        QtCore.Qt.ItemDataRole.UserRole + 5: QtCore.QByteArray(b"actionLabels"),
    }

    deviceChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._device: dill.DeviceSummary | None = None
        self._device_mapping: dict[str, str] | None = None
        self._mode: str = "Default"
        self._action_sequence_display_mode = Configuration().value(
            "global", "appearance", "action-sequence-visualization"
        )

        signal.profileChanged.connect(self._profile_changed_cb)
        signal.inputItemChanged.connect(self._input_item_changed_cb)
        signal.configChanged.connect(self._config_changed_cb)

    @QtCore.Slot(object)
    def _input_item_changed_cb(self, input_item: InputItem) -> None:
        if (
            self._device is None
            or input_item.device_id != self._device.device_guid.uuid
            or input_item.mode != self._mode
        ):
            return
        # Only keyboard inputs have an id that is not an int.
        assert isinstance(input_item.input_id, int)
        try:
            row = input_row(self._device, input_item.input_type, input_item.input_id)
        except GremlinError:
            return
        self.dataChanged.emit(self.createIndex(row, 0), self.createIndex(row, 0))

    @QtCore.Slot(str)
    def setMode(self, mode: str) -> None:
        self._mode = mode
        self._refresh_all_rows()

    @QtCore.Slot()
    def _config_changed_cb(self) -> None:
        mode = Configuration().value(
            "global", "appearance", "action-sequence-visualization"
        )
        if mode == self._action_sequence_display_mode:
            return
        self._action_sequence_display_mode = mode
        self._refresh_all_rows()

    def _refresh_all_rows(self) -> None:
        if self.rowCount() == 0:
            return
        self.dataChanged.emit(
            self.createIndex(0, 0), self.createIndex(self.rowCount() - 1, 0)
        )

    def _get_guid(self) -> str:
        if self._device is None:
            return "Unknown"
        else:
            return str(self._device.device_guid)

    def _set_guid(self, guid: str) -> None:
        if self._device is not None and guid == str(self._device.device_guid):
            return

        self.beginResetModel()
        self._device = dill.DILL.get_device_information_by_guid(
            dill.GUID.from_str(guid)
        )
        self._device_mapping = DeviceDatabase().get_mapping(self._device)
        self.endResetModel()
        self.deviceChanged.emit()

    @QtCore.Slot()
    def _profile_changed_cb(self) -> None:
        self.beginResetModel()
        self.endResetModel()
        self.deviceChanged.emit()

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        if self._device is None:
            return 0

        return (
            self._device.axis_count + self._device.button_count + self._device.hat_count
        )

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | list[str]:
        if role not in self.roles:
            return "Unknown"

        input_info = self._convert_index(index.row())
        match self.roles[role]:
            case "name":
                return self._name(input_info)
            case "actionSequenceCount":
                input_item = self._get_input_item(input_info)
                return len(input_item.action_sequences) if input_item else 0
            case "actionSequenceDisplayMode":
                return Configuration().value(
                    "global", "appearance", "action-sequence-visualization"
                )
            case "description":
                input_item = self._get_input_item(input_info)
                return _description_from_item(input_item) if input_item else ""
            case "actionLabels":
                input_item = self._get_input_item(input_info)
                return _action_labels_from_item(input_item) if input_item else []
            case _:
                return ""

    @QtCore.Slot(int, result=InputIdentifier)
    def inputIdentifier(self, index: int) -> InputIdentifier:
        """Returns the InputIdentifier for input with the specified index.

        Args:
            index: the index of the input for which to generate the InpuIdentifier
            instance. Negative values indicate an invalid input.

        Returns:
            An InputIdentifier instance referring to the input item with
            the given index.
        """
        assert self._device is not None

        if index < 0:
            return InputIdentifier(self._device.device_guid.uuid, parent=self)

        input_info = self._convert_index(index)
        return InputIdentifier(
            self._device.device_guid.uuid, input_info[0], input_info[1], parent=self
        )

    def _name(self, identifier: tuple[InputType, int]) -> str:
        if self._device_mapping is not None:
            return self._device_mapping.input_name(identifier)
        else:
            return common.input_to_ui_string(*identifier)

    def _convert_index(self, index: int) -> tuple[InputType, int]:
        assert self._device is not None

        axis_count = self._device.axis_count
        button_count = self._device.button_count

        if index < axis_count:
            return (InputType.JoystickAxis, self._device.axis_map[index].axis_index)
        elif index < axis_count + button_count:
            return (InputType.JoystickButton, index + 1 - axis_count)
        else:
            return (InputType.JoystickHat, index + 1 - axis_count - button_count)

    def _get_input_item(self, input_info: tuple[InputType, int]) -> InputItem | None:
        return shared_state.get_current_profile().get_input_item(
            self._device.device_guid.uuid, input_info[0], input_info[1], self._mode
        )

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    guid = QtCore.Property(str, fget=_get_guid, fset=_set_guid, notify=deviceChanged)


@ta.QmlElement
class LogicalDeviceManagementModel(QtCore.QAbstractListModel):
    """Model providing information about the intermedia output device."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"actionSequenceCount"),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(
            b"actionSequenceDisplayMode"
        ),
        QtCore.Qt.ItemDataRole.UserRole + 5: QtCore.QByteArray(b"description"),
        QtCore.Qt.ItemDataRole.UserRole + 6: QtCore.QByteArray(b"actionLabels"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._logical = LogicalDevice()
        self._mode: str = "Default"
        self._action_sequence_display_mode = Configuration().value(
            "global", "appearance", "action-sequence-visualization"
        )

        signal.profileChanged.connect(self._profile_changed_cb)
        signal.inputItemChanged.connect(self._input_item_changed_cb)
        signal.logicalDeviceModified.connect(self._full_refresh)
        signal.configChanged.connect(self._config_changed_cb)

    @QtCore.Slot(str)
    def createInput(self, type_str: str) -> None:
        self.beginInsertRows(QtCore.QModelIndex(), self.rowCount(), self.rowCount())
        self._logical.create(InputType.to_enum(type_str))
        self.endInsertRows()
        self.dataChanged.emit(
            self.createIndex(0, 0), self.createIndex(self.rowCount(), 0)
        )
        signal.logicalDeviceModified.emit()

    @QtCore.Slot(str, str)
    def changeName(self, old_label: str, new_label: str) -> None:
        try:
            self._logical.set_label(old_label, new_label)
            self.dataChanged.emit(
                self.createIndex(0, 0), self.createIndex(self.rowCount(), 0)
            )
            signal.logicalDeviceModified.emit()
        except GremlinError:
            # FIXME: Somehow needs to reset the text field to the previous value
            pass

    @QtCore.Slot(str)
    def deleteInput(self, label: str) -> None:
        item_index = self._label_to_index(label)
        self.beginRemoveRows(QtCore.QModelIndex(), item_index, item_index)
        self._logical.delete(label)
        self.endRemoveRows()
        self.dataChanged.emit(
            self.createIndex(0, 0), self.createIndex(self.rowCount(), 0)
        )
        signal.logicalDeviceModified.emit()

    @QtCore.Slot(str)
    def setMode(self, mode: str) -> None:
        self._mode = mode
        self._refresh_all_rows()

    @QtCore.Slot(object)
    def _input_item_changed_cb(self, input_item: InputItem) -> None:
        if (
            input_item.device_id != self._logical.device_guid
            or input_item.mode != self._mode
        ):
            return
        # Only keyboard inputs have an id that is not an int.
        assert isinstance(input_item.input_id, int)
        row = self._input_to_index(input_item.input_type, input_item.input_id)
        if row is not None:
            self.dataChanged.emit(self.createIndex(row, 0), self.createIndex(row, 0))

    @QtCore.Slot()
    def _full_refresh(self) -> None:
        self.beginResetModel()
        self.endResetModel()

    @QtCore.Slot()
    def _config_changed_cb(self) -> None:
        mode = Configuration().value(
            "global", "appearance", "action-sequence-visualization"
        )
        if mode == self._action_sequence_display_mode:
            return
        self._action_sequence_display_mode = mode
        self._refresh_all_rows()

    def _refresh_all_rows(self) -> None:
        if self.rowCount() == 0:
            return
        self.dataChanged.emit(
            self.createIndex(0, 0), self.createIndex(self.rowCount() - 1, 0)
        )

    def _get_guid(self) -> str:
        return str(self._logical.device_guid)

    @QtCore.Slot()
    def _profile_changed_cb(self) -> None:
        self.beginResetModel()
        self.endResetModel()

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._logical.labels_of_type())

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | list[str]:
        if role not in self.roles:
            return "Unknown"

        input_info = self._index_to_input(index.row())
        input_item = shared_state.get_current_profile().get_input_item(
            self._logical.device_guid, input_info.type, input_info.id, self._mode
        )
        match self.roles[role]:
            case "name":
                return (
                    f"{InputType.to_string(input_info.type).capitalize()} "
                    f"{input_info.id} - {input_info.label}"
                )
            case "label":
                return input_info.label
            case "actionSequenceCount":
                return len(input_item.action_sequences) if input_item else 0
            case "actionSequenceDisplayMode":
                return Configuration().value(
                    "global", "appearance", "action-sequence-visualization"
                )
            case "description":
                return _description_from_item(input_item) if input_item else ""
            case "actionLabels":
                return _action_labels_from_item(input_item) if input_item else []
            case _:
                return ""

    @QtCore.Slot(str, result=list[str])
    def validLabels(self, type_str: str) -> list[str]:
        """Returns a list of valid labels for a given input."""
        type = InputType.to_enum(type_str)
        if len(self._logical.labels_of_type([type])) == 0:
            self._logical.create(type)
        return self._logical.labels_of_type([type])

    @QtCore.Slot(int, result=InputIdentifier)
    def inputIdentifier(self, index: int) -> InputIdentifier:
        """Returns the InputIdentifier for input with the specified index.

        Args:
            index: the index of the input for which to generate the
                InpuIdentifier instance

        Returns:
            An InputIdentifier instance referring to the input item with
            the given index.
        """
        # Keeps the device, so the selection stored for it is replaced.
        if index < 0:
            return InputIdentifier(self._logical.device_guid, parent=self)

        input = self._index_to_input(index)
        return InputIdentifier(
            self._logical.device_guid, input.type, input.id, parent=self
        )

    @QtCore.Slot(int, result=str)
    def labelAt(self, index: int) -> str:
        """Returns the label of the input at the given row index."""
        return self._index_to_input(index).label

    def _name(self, identifier: tuple[InputType, int]) -> str:
        return f"{InputType.to_string(identifier[0]).capitalize()} {identifier[1]:d}"

    def _index_to_input(self, index: int) -> LogicalDevice.Input:
        """Returns the label corresponding to the provided linear index.

        Args:
            index: the linear index into the list of inputs

        Returns:
            The input corresponding to the given index
        """
        return self._logical[self._logical.labels_of_type()[index]]

    def _input_to_index(self, input_type: InputType, input_id: int) -> int | None:
        """Returns the index of the input with the given type and id, if any.

        Args:
            input_type: type of the input
            input_id: id of the input

        Returns:
            Index of the input in the backend data storage, None if there is none
        """
        for index, label in enumerate(self._logical.labels_of_type()):
            logical_input = self._logical[label]
            if logical_input.type == input_type and logical_input.id == input_id:
                return index
        return None

    def _label_to_index(self, label: str) -> int:
        """Returns the index corresponding to the given label.

        Args:
            label: name of the input for which to determine the index

        Returns:
            Index of the given label in the backend data storage
        """
        all_labels = self._logical.labels_of_type()
        return all_labels.index(label)

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    guid = QtCore.Property(str, fget=_get_guid, constant=True)


@ta.QmlElement
class LogicalDeviceSelectorModel(QtCore.QAbstractListModel):
    inputsChanged = QtCore.Signal()
    selectionChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"label"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"id"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"type"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._logical = LogicalDevice()
        self._valid_types = []
        self._current_index = -1
        self._current_identifier = InputIdentifier(parent=self)

        signal.logicalDeviceModified.connect(self._refresh_model)

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._logical.labels_of_type(self._valid_types))

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | None:
        if role not in self.roleNames():
            raise GremlinError(f"Invalid role {role} in LogicalDeviceSelectorModel")

        input = self._logical.inputs_of_type(self._valid_types)[index.row()]
        match self.roles[role]:
            case "label":
                return input.label
            case "id":
                return input.id
            case "type":
                return InputType.to_string(input.type)
            case _:
                return None

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    def _get_valid_types(self) -> list[str]:
        return [InputType.to_string(entry) for entry in self._valid_types]

    def _set_valid_types(self, valid_types: list[str]) -> None:
        type_list = sorted(
            [InputType.to_enum(entry) for entry in valid_types], key=lambda x: x.value
        )
        if type_list != self._valid_types:
            is_initialized = len(self._valid_types) > 0
            self._valid_types = type_list
            self.inputsChanged.emit()
            if is_initialized:
                self._set_current_index(0)

    def _get_current_identifier(self) -> InputIdentifier:
        return self._current_identifier

    def _set_current_identifier(self, identifier: InputIdentifier) -> None:
        if identifier != self._current_identifier:
            # Find the index that would correspond to the given identifier.
            for i, input in enumerate(self._logical.inputs_of_type(self._valid_types)):
                if (
                    input.type == identifier.input_type
                    and input.id == identifier.input_id
                ):
                    self._set_current_index(i)

    def _get_current_index(self) -> int:
        return self._current_index

    def _set_current_index(self, index: int) -> None:
        if index != self._current_index:
            input = self._logical.inputs_of_type(self._valid_types)[index]
            self._current_identifier = reuse_or_replace_identifier(
                self._current_identifier,
                LogicalDevice.device_guid,
                input.type,
                input.id,
                self,
            )
            self._current_index = index
            self.selectionChanged.emit()

    @QtCore.Slot()
    def _refresh_model(self) -> None:
        # Reset the complete model as the number of entries can have changed.
        self.beginResetModel()
        self.endResetModel()

    validTypes = QtCore.Property(
        list, fget=_get_valid_types, fset=_set_valid_types, notify=inputsChanged
    )

    currentIdentifier = QtCore.Property(
        InputIdentifier,
        fget=_get_current_identifier,
        fset=_set_current_identifier,
        notify=selectionChanged,
    )

    currentIndex = QtCore.Property(
        int, fget=_get_current_index, fset=_set_current_index, notify=selectionChanged
    )


@ta.QmlElement
class KeyboardManagerModel(QtCore.QAbstractListModel):
    """Model providing information about and managing keyboard inputs."""

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"name"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"actionSequenceCount"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(
            b"actionSequenceDisplayMode"
        ),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(b"description"),
        QtCore.Qt.ItemDataRole.UserRole + 5: QtCore.QByteArray(b"actionLabels"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._profile = shared_state.get_current_profile()
        self._action_sequence_display_mode = Configuration().value(
            "global", "appearance", "action-sequence-visualization"
        )
        signal.profileChanged.connect(self._profile_changed_cb)
        signal.inputItemChanged.connect(self._input_item_changed_cb)
        signal.configChanged.connect(self._config_changed_cb)

    @QtCore.Slot()
    def _profile_changed_cb(self) -> None:
        self._profile = shared_state.get_current_profile()
        self.beginResetModel()
        self.endResetModel()

    @QtCore.Slot()
    def _config_changed_cb(self) -> None:
        mode = Configuration().value(
            "global", "appearance", "action-sequence-visualization"
        )
        if mode == self._action_sequence_display_mode:
            return
        self._action_sequence_display_mode = mode
        self._refresh_all_rows()

    def _refresh_all_rows(self) -> None:
        if self.rowCount() == 0:
            return
        self.dataChanged.emit(
            self.createIndex(0, 0), self.createIndex(self.rowCount() - 1, 0)
        )

    def _event_to_key(self, event: Event) -> keyboard.Key:
        return keyboard.key_from_code(*event.identifier)

    @QtCore.Slot(int, result=InputIdentifier)
    def inputIdentifier(self, index: int) -> InputIdentifier:
        # Keeps the device, so the selection stored for it is replaced.
        if index < 0:
            return InputIdentifier(dill.UUID_Keyboard, parent=self)

        return InputIdentifier(
            dill.UUID_Keyboard,
            InputType.Keyboard,
            self._all_keyboard_inputs()[index].input_id,
            parent=self,
        )

    @QtCore.Slot(int)
    def deleteInput(self, index: int) -> None:
        self.beginResetModel()
        item = self._all_keyboard_inputs()[index]
        self._profile.inputs[dill.UUID_Keyboard].remove(item)
        self.endResetModel()
        notify_input_item_changed(item)

    @QtCore.Slot(list)
    def addKey(self, data: list[Event]) -> None:
        if not data:
            return

        self.beginResetModel()
        self._profile.get_or_create_input_item(
            dill.UUID_Keyboard,
            InputType.Keyboard,
            data[0].identifier,
            backend.Backend().ui_state.currentMode,
        )
        self.endResetModel()

    @QtCore.Slot(object)
    def _input_item_changed_cb(self, input_item: InputItem) -> None:
        for row, keyboard_input in enumerate(self._all_keyboard_inputs()):
            if keyboard_input is input_item:
                self.dataChanged.emit(
                    self.createIndex(row, 0), self.createIndex(row, 0)
                )
                return

    def _all_keyboard_inputs(self) -> list[InputItem]:
        return sorted(
            self._profile.inputs.get(dill.UUID_Keyboard, []),
            key=lambda item: keyboard.key_from_code(*item.input_id).virtual_code,
        )

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._all_keyboard_inputs())

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | list[str]:
        if role not in self.roles:
            return "Unknown"

        input_item = self._all_keyboard_inputs()[index.row()]
        match self.roles[role]:
            case "name":
                return keyboard.key_from_code(*input_item.input_id).name
            case "actionSequenceCount":
                return len(input_item.action_sequences) if input_item else 0
            case "actionSequenceDisplayMode":
                return Configuration().value(
                    "global", "appearance", "action-sequence-visualization"
                )
            case "description":
                return _description_from_item(input_item) if input_item else ""
            case "actionLabels":
                return _action_labels_from_item(input_item) if input_item else []
            case _:
                return ""

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles


@ta.QmlElement
class VJoyDevices(QtCore.QObject):
    """vJoy model used together with the VJoySelector QML.

    The model provides setters and getters for UI selection index values while
    only providing getters for the equivalent id based values. Setting the
    state based on id values is supported via a slot method.

    This class does not handle the case of a vJoy device changing its
    configuration while Gremlin is running. If that happens, then the model
    is allowed to break.
    """

    @dataclass
    class InputOption:
        """Represents a selectable vJoy selection option."""

        vjoy_id: int
        input_type: InputType
        input_id: int

        def vjoy_str(self) -> str:
            return f"vJoy Device {self.vjoy_id}"

        def input_str(self) -> str:
            if self.input_type == InputType.Invalid or self.input_id == 0:
                return ""
            return common.input_to_ui_string(self.input_type, self.input_id)

    # Signals indicating a selection model changed.
    choicesChanged = QtCore.Signal()
    validTypesChanged = QtCore.Signal()
    currentSelectionChanged = QtCore.Signal(int, str, int)
    currentValuesChanged = QtCore.Signal(str, str)

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        # List of all output vJoy devices.
        self._devices: OrderedDict[int, dill.DeviceSummary] = OrderedDict()

        # Information used to determine what to show in the UI.
        self._valid_types: list[InputType] = []
        self._current_selection: VJoyDevices.InputOption = VJoyDevices.InputOption(
            0, InputType.Invalid, 0
        )
        self._choices: dict[int, list[VJoyDevices.InputOption]] = {}

        # Initialize model data.
        self._update_choices()

        # Connect event handlers to force refresh of the model.
        event_handler.EventListener().device_change_event.connect(self._update_choices)
        signal.profileChanged.connect(self._update_choices)

    @QtCore.Slot(str, str)
    def setState(self, vjoy_name: str, input_name: str) -> None:
        """Sets the state of the vJoy model based on UI selection.

        Args:
            vjoy_name: Name of the selected vJoy device.
            input_name: Name of the selected vJoy input.
        """
        new_selection = self._parse_state_string(vjoy_name, input_name)
        if (
            new_selection.input_type == InputType.Invalid
            or new_selection.input_id == 0
            or new_selection.vjoy_id == 0
        ):
            return

        self._transfer_current_selection_if_possible(new_selection)

    @QtCore.Slot(int, str, int)
    def setInitialState(self, vjoy_id: int, input_type_str: str, input_id: int) -> None:
        """Sets the internal index state based on the model id data as an
        initialization process.

        This is only called from the actual VJoySelector QML code to initialize
        the whole model.

        Args:
            vjoy_id: id of the vjoy device
            input_type_str: type of input being selected by the input_id
            input_id: id of the input item
        """
        # Attempt to find the vjoy_index corresponding to the provided vJoy id.
        self._transfer_current_selection_if_possible(
            VJoyDevices.InputOption(
                vjoy_id, InputType.to_enum(input_type_str), input_id
            ),
            False,
        )

    @QtCore.Slot()
    def _update_choices(self) -> None:
        """Updates the cached input item information."""
        # Input count lookup functions.
        input_count = {
            InputType.JoystickAxis: lambda x: x.axis_count,
            InputType.JoystickButton: lambda x: x.button_count,
            InputType.JoystickHat: lambda x: x.hat_count,
        }

        # Obtain the current list of available output vJoy devices.
        self._devices = OrderedDict(
            (device.vjoy_id, device)
            for device in sorted(
                device_initialization.output_vjoy_devices(), key=lambda x: x.vjoy_id
            )
        )

        # Process each vJoy device and get the list of valid choices for it.
        self._choices = {}
        for vjoy_id, device in self._devices.items():
            self._choices[vjoy_id] = []
            for input_type in self._valid_types:
                for i in range(input_count[input_type](device)):
                    input_id = i + 1
                    if input_type == InputType.JoystickAxis:
                        input_id = device.axis_map[i].axis_index

                    self._choices[vjoy_id].append(
                        VJoyDevices.InputOption(vjoy_id, input_type, input_id)
                    )
        if self._current_selection.input_type != InputType.Invalid:
            self._transfer_current_selection_if_possible(self._current_selection)
        else:
            self.choicesChanged.emit()

    def _transfer_current_selection_if_possible(
        self, selection: VJoyDevices.InputOption, allow_invalid: bool = True
    ) -> None:
        # As the choices may have changed we need to first check if the
        # current selection is still available. If it is not an attempt is
        # made to find another suitable selection based on the previous
        # selection. In either case an event with the selection is emitted
        # to force the UI to update its display.
        # The cases that can apply are:
        # 1. The exact same selection still exists.
        # 2. The same vJoy device still exists but the specific input doesn't.
        # 3. The vJoy device is not present but another vJoy device with
        #    the same input exists.
        # 4. No suitable selection exists and we have to default to the
        #    first valid entry.
        new_selection = VJoyDevices.InputOption(0, InputType.Invalid, 0)
        if selection.vjoy_id in self._choices:
            # The exact input still exists, retain selection.
            if selection in self._choices[selection.vjoy_id]:
                new_selection = selection
            # The vJoy device still exists but the input doesn't, find the
            # first valid selection on this vJoy device.
            else:
                choice = util.first_available_input(
                    [self._devices[selection.vjoy_id]],
                    [self._current_selection.input_type] + self._valid_types,
                )
                if choice is not None:
                    new_selection = VJoyDevices.InputOption(
                        choice[0].vjoy_id, choice[1], choice[2]
                    )
        # Attempt to find the same input on another vJoy device.
        else:
            for vjoy_id in self._devices:
                alt_choice = VJoyDevices.InputOption(
                    vjoy_id, selection.input_type, selection.input_id
                )
                if alt_choice in self._choices[vjoy_id]:
                    new_selection = alt_choice
                    break

        # We failed to find the original input or a valid substitute, attempt
        # to select the first valid selection. Failing that the selection will
        # remain invalid.
        if new_selection.input_type == InputType.Invalid:
            choice = util.first_available_input(
                list(self._devices.values()),
                [self._current_selection.input_type] + self._valid_types,
            )
            if choice is not None:
                new_selection = VJoyDevices.InputOption(
                    choice[0].vjoy_id, choice[1], choice[2]
                )

        if allow_invalid or new_selection.input_type != InputType.Invalid:
            self._update_and_emit_state(new_selection)

    def _update_and_emit_state(self, selection: VJoyDevices.InputOption) -> None:
        # Determine if the input selection needs to update itself.
        update_input_choices = selection.vjoy_id != self._current_selection.vjoy_id
        self._current_selection = selection
        if update_input_choices:
            self.choicesChanged.emit()
        self.currentSelectionChanged.emit(
            selection.vjoy_id,
            InputType.to_string(selection.input_type),
            selection.input_id,
        )
        self.currentValuesChanged.emit(
            self._current_selection.vjoy_str(), self._current_selection.input_str()
        )

    def _parse_state_string(
        self, vjoy_str: str, input_str: str
    ) -> VJoyDevices.InputOption:
        try:
            vjoy_id = int(vjoy_str.split(" ")[-1])
            input_data = common.parse_ui_string(input_str)
            return VJoyDevices.InputOption(vjoy_id, input_data[0], input_data[1])
        except ValueError, IndexError, GremlinError:
            return VJoyDevices.InputOption(0, InputType.Invalid, 0)

    def _get_device_model(self) -> list[str]:
        return [f"vJoy Device {vjoy_id:d}" for vjoy_id in self._devices]

    def _get_input_model(self) -> list[str]:
        input_choices = []
        for choice in self._choices.get(self._current_selection.vjoy_id, []):
            input_choices.append(
                common.input_to_ui_string(choice.input_type, choice.input_id)
            )
        return input_choices

    def _get_valid_types(self) -> list[str]:
        return [InputType.to_string(entry) for entry in self._valid_types]

    def _set_valid_types(self, valid_types: list[str]) -> None:
        # Replace keyboard inputs by joystick buttons. This happens when
        # keyboard inputs use actions with the vJoy selector.
        type_list = [InputType.to_enum(entry) for entry in sorted(valid_types)]
        if InputType.Keyboard in type_list:
            type_list.remove(InputType.Keyboard)
            type_list.append(InputType.JoystickButton)

        if type_list != self._valid_types:
            self._valid_types = type_list
            self._update_choices()
            self.validTypesChanged.emit()

    def _has_valid_vjoy_devices(self) -> bool:
        return len(self._devices) > 0

    inputChoices = QtCore.Property(
        "QVariantList", fget=_get_input_model, notify=choicesChanged
    )

    vjoyDevices = QtCore.Property(
        "QVariantList", fget=_get_device_model, notify=choicesChanged
    )

    validTypes = QtCore.Property(
        "QVariantList",
        fget=_get_valid_types,
        fset=_set_valid_types,
        notify=validTypesChanged,
    )

    hasValidVJoyDevices = QtCore.Property(
        bool, fget=_has_valid_vjoy_devices, notify=choicesChanged
    )


class AbstractDeviceState(QtCore.QAbstractListModel):
    """Base class of models holding the state of a device's inputs of one type."""

    deviceChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"identifier"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"value"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"label"),
    }

    input_type: ClassVar[InputType]

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._device_uuid = dill.UUID_Invalid
        self._state: list[dict] = []
        self._identifier_map: dict[int, int] = {}

        el = event_handler.EventListener()
        el.joystick_event.connect(self._event_callback)
        signal.logicalDeviceModified.connect(self._logical_device_changed_cb)
        signal.profileChanged.connect(self._logical_device_changed_cb)

    @QtCore.Slot(Event)
    def _event_callback(self, event: Event) -> None:
        if event.device_guid != self._device_uuid:
            return
        if event.event_type != self.input_type:
            return

        # Logical inputs can be used before being announced.
        index = self._identifier_map.get(event.identifier)
        if index is None:
            return

        value = self._event_value(event)
        if value != self._state[index]["value"]:
            self._state[index]["value"] = value
            self.dataChanged.emit(self.index(index, 0), self.index(index, 0))

    @QtCore.Slot()
    def _logical_device_changed_cb(self) -> None:
        if self._device_uuid == dill.UUID_LogicalDevice:
            self._reload_inputs()

    def _event_value(self, event: Event) -> bool | float | QtCore.QPoint:
        raise GremlinError("AbstractDeviceState._event_value not implemented")

    def _last_value(self, identifier: int) -> bool | float | QtCore.QPoint:
        """Returns the most recent value received for an input."""
        raise GremlinError("AbstractDeviceState._last_value not implemented")

    def _label(self, identifier: int) -> str:
        return str(identifier)

    def _get_guid(self) -> str:
        return str(self._device_uuid)

    def _set_guid(self, guid: str) -> None:
        device_uuid = uuid.UUID(guid)
        if device_uuid == self._device_uuid:
            return

        self._device_uuid = device_uuid
        self._reload_inputs()
        self.deviceChanged.emit()

    def _reload_inputs(self) -> None:
        self.beginResetModel()
        self._state = [
            {
                "identifier": identifier,
                "value": self._last_value(identifier),
                "label": self._label(identifier),
            }
            for identifier in _device_input_ids(self._device_uuid, self.input_type)
        ]
        self._identifier_map = {e["identifier"]: i for i, e in enumerate(self._state)}
        self.endResetModel()

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        return len(self._state)

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> bool | float | QtCore.QPoint | str | None:
        if role not in AbstractDeviceState.roles:
            return None

        return self._state[index.row()][AbstractDeviceState.roles[role].data().decode()]

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return AbstractDeviceState.roles

    guid = QtCore.Property(str, fget=_get_guid, fset=_set_guid, notify=deviceChanged)


@ta.QmlElement
class DeviceAxisState(AbstractDeviceState):
    axesChanged = QtCore.Signal()

    input_type = InputType.JoystickAxis

    def _reload_inputs(self) -> None:
        super()._reload_inputs()
        self.axesChanged.emit()

    def _get_axes(self) -> list[dict]:
        return [
            {"identifier": e["identifier"], "label": e["label"]} for e in self._state
        ]

    def _event_value(self, event: Event) -> float:
        return event.value

    def _last_value(self, identifier: int) -> float:
        return Joystick()[self._device_uuid].axis(identifier).value

    def _label(self, identifier: int) -> str:
        return device_and_input_names(
            self._device_uuid, InputType.JoystickAxis, identifier
        )[1]

    axes = QtCore.Property(list, fget=_get_axes, notify=axesChanged)


@ta.QmlElement
class DeviceButtonState(AbstractDeviceState):
    input_type = InputType.JoystickButton

    def _event_value(self, event: Event) -> bool:
        return bool(event.is_pressed)

    def _last_value(self, identifier: int) -> bool:
        return Joystick()[self._device_uuid].button(identifier).is_pressed


@ta.QmlElement
class DeviceHatState(AbstractDeviceState):
    input_type = InputType.JoystickHat

    def _event_value(self, event: Event) -> QtCore.QPoint:
        return QtCore.QPoint(*event.value.value)

    def _last_value(self, identifier: int) -> QtCore.QPoint:
        direction = Joystick()[self._device_uuid].hat(identifier).direction
        return QtCore.QPoint(*direction.value)


class AxisHistory:
    """Recent events of a single axis, along with the outline of the line they form.

    The line holds the value of an event until the next one, and has to be given as a
    filled shape to be thicker than a pixel. This shape is a triangle strip, with the
    four points surrounding the step between two values being stored for each event.
    """

    # The rendering of Qt locks up when drawing more than 65535 points.
    MAX_EVENTS = 16_000

    # Seconds the line continues past the last event.
    _EXTENT = 1_000_000.0

    def __init__(self, window_size: float, time: float, value: float) -> None:
        """Creates a new instance which has the same initial value for the entire
        window.

        Args:
            window_size: duration in seconds for which to retain events
            time: current time in seconds
            value: initial value of the axis
        """
        self._window_size = window_size
        self._half_width = 0.0
        self._half_height = 0.0
        # The times of the events, with the oldest event at index 0.
        self._times = array("d", [time - window_size])
        # The values of the events, with the oldest event at index 0.
        self._values = array("f", [value])
        # Stores the interleaved x and y coordinates of the outline of the line.
        self._outline = array("f")
        self._append_step(0)

    def add(self, time: float, value: float) -> None:
        """Adds an event and discards the ones that are no longer needed.

        Args:
            time: time of the event in seconds
            value: value of the axis
        """
        self._times.append(time)
        self._values.append(value)
        self._append_step(len(self._times) - 1)

        # The newest event before the window provides the value at the window's start.
        expired = bisect_left(self._times, time - self._window_size) - 1
        self._discard_oldest(max(expired, len(self._times) - self.MAX_EVENTS))

    def set_window_size(self, window_size: float) -> None:
        self._window_size = window_size

    def set_line_size(self, width: float, height: float) -> None:
        """Sets the thickness of the line and recomputes the outline.

        Args:
            width: thickness of vertical parts in seconds
            height: thickness of horizontal parts in axis value units
        """
        # Widths account for the scaling required to properly represent the desired
        # pixel line width in the units of the axis.
        self._half_width = width / 2
        self._half_height = height / 2
        self._outline = array("f")
        for index in range(len(self._times)):
            self._append_step(index)

    def outline(self) -> array:
        """Returns the closed outline of the history."""
        end = self._times[-1] + self._EXTENT
        outline = self._outline[:]
        outline.extend(
            (
                end,
                self._values[-1] + self._half_height,
                end,
                self._values[-1] - self._half_height,
            )
        )
        return outline

    def _append_step(self, index: int) -> None:
        """Appends the points of the step leading to the event with the given index."""
        time = self._times[index]
        value = self._values[index]
        previous = self._values[max(index - 1, 0)]
        # Corners are mitered, thus the side they extend to depends on the direction.
        offset = -self._half_width if value >= previous else self._half_width
        self._outline.extend(
            (
                time + offset,
                previous + self._half_height,
                time - offset,
                previous - self._half_height,
                time + offset,
                value + self._half_height,
                time - offset,
                value - self._half_height,
            )
        )

    def _discard_oldest(self, count: int) -> None:
        if count > 0:
            del self._times[:count]
            del self._values[:count]
            del self._outline[: 8 * count]


@ta.QmlElement
class DeviceAxisSeries(QtCore.QObject):
    """Holds the recent history of all axes of a device."""

    windowSizeChanged = QtCore.Signal()
    deviceChanged = QtCore.Signal()
    axesChanged = QtCore.Signal()
    lineSizeChanged = QtCore.Signal()
    axisUpdated = QtCore.Signal(int)

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._device_uuid = dill.UUID_Invalid
        self._histories: dict[int, AxisHistory] = {}
        self._window_size = 20
        self._line_size = (0.0, 0.0)
        # Keeps time values near zero, as they are drawn with single precision.
        self._start_time = time.perf_counter()

        el = event_handler.EventListener()
        el.joystick_event.connect(self._event_callback)
        signal.logicalDeviceModified.connect(self._logical_device_changed_cb)
        signal.profileChanged.connect(self._logical_device_changed_cb)

    @QtCore.Slot(result=float)
    def currentTime(self) -> float:
        """Returns the current time on the time axis of the histories."""
        return time.perf_counter() - self._start_time

    @QtCore.Slot(float, float)
    def setLineSize(self, width: float, height: float) -> None:
        """Sets the thickness of the lines.

        The dimensions are given in the units of the axes such that they achieve the
        desired pixel thickness when drawn.

        Args:
            width: thickness of vertical parts in seconds
            height: thickness of horizontal parts in axis value units
        """
        if (width, height) == self._line_size:
            return

        self._line_size = (width, height)
        for history in self._histories.values():
            history.set_line_size(width, height)
        self.lineSizeChanged.emit()

    def history(self, index: int) -> AxisHistory:
        return self._histories[self.identifier(index)]

    def identifier(self, index: int) -> int:
        return list(self._histories)[index]

    def _get_guid(self) -> str:
        return str(self._device_uuid)

    def _set_guid(self, guid: str) -> None:
        device_uuid = uuid.UUID(guid)
        if device_uuid == self._device_uuid:
            return

        self._device_uuid = device_uuid
        self._histories = {}
        self._reload_axes()
        self.deviceChanged.emit()

    def _reload_axes(self) -> None:
        """Updates the axes, retaining values of existing ones."""
        self._histories = {
            identifier: self._histories.get(identifier)
            or self._create_history(identifier)
            for identifier in _device_input_ids(
                self._device_uuid, InputType.JoystickAxis
            )
        }
        self.axesChanged.emit()

    def _create_history(self, identifier: int) -> AxisHistory:
        history = AxisHistory(
            self._window_size,
            self.currentTime(),
            Joystick()[self._device_uuid].axis(identifier).value,
        )
        history.set_line_size(*self._line_size)
        return history

    def _get_window_size(self) -> int:
        return self._window_size

    def _set_window_size(self, value: int) -> None:
        if value != self._window_size:
            self._window_size = value
            for history in self._histories.values():
                history.set_window_size(value)
            self.windowSizeChanged.emit()

    @QtCore.Slot(Event)
    def _event_callback(self, event: Event) -> None:
        if event.device_guid != self._device_uuid:
            return

        if event.event_type == InputType.JoystickAxis:
            # Logical inputs can be used before being announced.
            history = self._histories.get(event.identifier)
            if history is not None:
                history.add(self.currentTime(), event.value)
                self.axisUpdated.emit(event.identifier)

    @QtCore.Slot()
    def _logical_device_changed_cb(self) -> None:
        if self._device_uuid == dill.UUID_LogicalDevice:
            self._reload_axes()

    def _get_axes(self) -> list[dict]:
        # Views are only rebuilt when this changes, which labels alone don't ensure.
        return [
            {
                "identifier": identifier,
                "label": device_and_input_names(
                    self._device_uuid, InputType.JoystickAxis, identifier
                )[1],
            }
            for identifier in self._histories
        ]

    guid = QtCore.Property(str, fget=_get_guid, fset=_set_guid, notify=deviceChanged)

    axes = QtCore.Property(list, fget=_get_axes, notify=axesChanged)

    windowSize = QtCore.Property(
        int, fset=_set_window_size, fget=_get_window_size, notify=windowSizeChanged
    )


@ta.QmlElement
class AxisCalibration(QtCore.QAbstractListModel):
    deviceChanged = QtCore.Signal()

    roles: ClassVar[dict] = {
        QtCore.Qt.ItemDataRole.UserRole + 1: QtCore.QByteArray(b"identifier"),
        QtCore.Qt.ItemDataRole.UserRole + 2: QtCore.QByteArray(b"calibratedValue"),
        QtCore.Qt.ItemDataRole.UserRole + 3: QtCore.QByteArray(b"rawValue"),
        QtCore.Qt.ItemDataRole.UserRole + 4: QtCore.QByteArray(b"low"),
        QtCore.Qt.ItemDataRole.UserRole + 5: QtCore.QByteArray(b"centerLow"),
        QtCore.Qt.ItemDataRole.UserRole + 6: QtCore.QByteArray(b"centerHigh"),
        QtCore.Qt.ItemDataRole.UserRole + 7: QtCore.QByteArray(b"high"),
        QtCore.Qt.ItemDataRole.UserRole + 8: QtCore.QByteArray(b"withCenter"),
        QtCore.Qt.ItemDataRole.UserRole + 9: QtCore.QByteArray(b"unsavedChanges"),
    }

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._event_listener = event_handler.EventListener()
        self._event_listener.joystick_event.connect(self._event_callback)

        self._device = None
        self._device_uuid = None
        self._state = []
        self._calibration_fn = []
        self._active_calibrations = []

        self._config = Configuration()
        self._device_db = DeviceDatabase()
        self._device_mapping = None

    def data(
        self, index: ta.ModelIndex, role: int = QtCore.Qt.ItemDataRole.DisplayRole
    ) -> str | int | bool | None:
        if role not in self.roles:
            return None

        state = self._state[index.row()]
        match self.roles.get(role, ""):
            case "identifier":
                return state["identifier"]
            case "calibratedValue":
                return state["calibratedValue"]
            case "rawValue":
                return state["rawValue"]
            case "low":
                return state["low"]
            case "centerLow":
                return state["centerLow"]
            case "centerHigh":
                return state["centerHigh"]
            case "high":
                return state["high"]
            case "withCenter":
                return state["withCenter"]
            case "unsavedChanges":
                return state["unsavedChanges"]
            case _:
                return None

    def setData(
        self,
        index: ta.ModelIndex,
        value: str | int | bool | None,
        role: int = QtCore.Qt.ItemDataRole.EditRole,
    ) -> bool:
        if role not in self.roles:
            return False

        # Update internal representation
        state = self._state[index.row()]
        match self.roles.get(role, ""):
            case "identifier":
                state["identifier"] = value
            case "calibratedValue":
                state["calibratedValue"] = value
            case "rawValue":
                state["rawValue"] = value
            case "low":
                state["low"] = value
            case "centerLow":
                state["centerLow"] = value
            case "centerHigh":
                state["centerHigh"] = value
            case "high":
                state["high"] = value
            case "withCenter":
                state["withCenter"] = value
            case "unsavedChanges":
                state["unsavedChanges"] = value
            case _:
                return False

        state["unsavedChanges"] = True
        self._update_calibration(index.row())

        # Signal that the model has changed for a UI update
        self.emit_update(index.row())
        return True

    def rowCount(self, parent: ta.ModelIndex = QtCore.QModelIndex()) -> int:
        if self._device is None:
            return 0

        return len(self._state)

    def roleNames(self) -> dict[int, QtCore.QByteArray]:
        return self.roles

    def emit_update(self, index: int) -> None:
        """Emits the data update signal for the given index."""
        self.dataChanged.emit(self.index(index, 0), self.index(index, 0))

    @QtCore.Slot(int)
    def reset(self, index: int) -> None:
        """Resets the calibration data of the specified axis.

        Args:
            index: index of the axis to reset
        """
        if not (0 <= index < len(self._state)):
            return

        # Reset values to defaults
        self._state[index]["low"] = -32768
        self._state[index]["centerLow"] = 0
        self._state[index]["centerHigh"] = 0
        self._state[index]["high"] = 32767
        self._state[index]["unsavedChanges"] = True

        # Reset calibration tracking data to continue calibration after a
        # reset.
        self._active_calibrations[index]["cvalues"] = [0, 0]
        self._active_calibrations[index]["evalues"] = [0, 0]

        # Update models
        self._update_calibration(index)
        self.emit_update(index)

    @QtCore.Slot(int, bool)
    def calibrateCenter(self, index: int, is_active: bool) -> None:
        self._active_calibrations[index]["center"] = is_active
        self._active_calibrations[index]["extrema"] = False
        self._active_calibrations[index]["cvalues"] = [0, 0]
        if is_active:
            self._state[index]["centerLow"] = 0
            self._state[index]["centerHigh"] = 0
            self.emit_update(index)

    @QtCore.Slot(int, bool)
    def calibrateExtrema(self, index: int, is_active: bool) -> None:
        self._active_calibrations[index]["extrema"] = is_active
        self._active_calibrations[index]["center"] = False
        self._active_calibrations[index]["evalues"] = [0, 0]
        if is_active:
            self._state[index]["low"] = 0
            self._state[index]["high"] = 0
            self.emit_update(index)

    @QtCore.Slot(int)
    def save(self, index: int) -> None:
        """Saves the current calibration data to the configuration system.

        Args:
            index: index of the axis whose data to save
        """
        if self._device_uuid is None or self._device is None:
            return

        self._config.set_calibration(
            self._device_uuid,
            self._device.axis_map[index].axis_index,
            (
                self._state[index]["low"],
                self._state[index]["centerLow"],
                self._state[index]["centerHigh"],
                self._state[index]["high"],
                self._state[index]["withCenter"],
            ),
        )
        self._state[index]["unsavedChanges"] = False
        self._event_listener.reload_calibration(
            self._device.device_guid,
            self._device.axis_map[index].axis_index,
        )
        self.emit_update(index)

    def _update_calibration(self, index: int) -> None:
        """Creates the calibration function based on the stored values.

        Args:
            index: index of the axis to update the calibration function of
        """
        self._calibration_fn[index] = util.create_calibration_function(
            self._state[index]["low"],
            self._state[index]["centerLow"],
            self._state[index]["centerHigh"],
            self._state[index]["high"],
            self._state[index]["withCenter"],
        )

    def _get_guid(self) -> str:
        if self._device is None:
            return ""
        return str(self._device.device_guid)

    def _set_guid(self, guid: str) -> None:
        if self._device is not None and guid == str(self._device.device_guid):
            return

        self.beginResetModel()
        self._device = dill.DILL.get_device_information_by_guid(
            dill.GUID.from_str(guid)
        )
        self._device_uuid = uuid.UUID(guid)
        self._device_mapping = self._device_db.get_mapping(self._device)
        self._state = []
        self._calibration_fn = []
        self._active_calibrations = []
        self._initialize_state()
        self.deviceChanged.emit()
        self.endResetModel()

    def _initialize_state(self) -> None:
        if self._device_uuid is None or self._device is None:
            return

        for i in range(self._device.axis_count):
            # Register the device in the configuration system, does not
            # change the calibration values if the device has previously been
            # calibrated.
            key = (self._device_uuid, self._device.axis_map[i].axis_index)
            self._config.init_calibration(*key)

            calibration_data = self._config.get_calibration(*key)
            self._state.append(
                {
                    "identifier": common.input_to_ui_string(
                        InputType.JoystickAxis, key[1]
                    ),
                    "rawValue": 0,
                    "calibratedValue": 0,
                    "low": calibration_data[0],
                    "centerLow": calibration_data[1],
                    "centerHigh": calibration_data[2],
                    "high": calibration_data[3],
                    "withCenter": calibration_data[4],
                    "unsavedChanges": False,
                }
            )

            self._calibration_fn.append(None)
            self._active_calibrations.append({"center": False, "extrema": False})
            self._update_calibration(i)

    @QtCore.Slot(Event)
    def _event_callback(self, event: Event) -> None:
        if event.device_guid != self._device_uuid:
            return

        if self._device is None:
            return

        if event.event_type == InputType.JoystickAxis:
            if event.raw_value is None:
                return

            index = self._device.axis_lookup[event.identifier] - 1
            state = self._state[index]

            # Update axis value information
            state["rawValue"] = event.raw_value
            state["calibratedValue"] = math.floor(
                self._calibration_fn[index](event.raw_value) * 65535 / 2
            )

            # Check if we're calibrating the axis and if so record possible
            # new calibration values
            calibration_changed = False
            if self._active_calibrations[index]["center"]:
                data = self._active_calibrations[index]["cvalues"]
                if data[0] > event.raw_value:
                    data[0] = event.raw_value
                    state["centerLow"] = event.raw_value
                    calibration_changed = True
                if data[1] < event.raw_value:
                    data[1] = event.raw_value
                    state["centerHigh"] = event.raw_value
                    calibration_changed = True
            elif self._active_calibrations[index]["extrema"]:
                data = self._active_calibrations[index]["evalues"]
                if data[0] > event.raw_value:
                    data[0] = event.raw_value
                    state["low"] = event.raw_value
                    calibration_changed = True
                if data[1] < event.raw_value:
                    data[1] = event.raw_value
                    state["high"] = event.raw_value
                    calibration_changed = True

            # Recompute the calibration function if we're actively calibrating
            if (
                self._active_calibrations[index]["center"]
                or self._active_calibrations[index]["extrema"]
            ):
                self._update_calibration(index)
                if calibration_changed:
                    self._state[index]["unsavedChanges"] = True

            # Signal that the model has changed for a UI update
            self.emit_update(index)

    guid = QtCore.Property(str, fget=_get_guid, fset=_set_guid, notify=deviceChanged)
