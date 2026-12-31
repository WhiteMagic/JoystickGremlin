# SPDX-License-Identifier: GPL-3.0-only

import contextlib
import uuid
from collections.abc import Generator
from xml.etree import ElementTree

import pytest
from PySide6 import QtCore

from action_plugins.description import DescriptionData
from gremlin.base_classes import (
    AbstractActionData,
    AbstractFunctor,
    Value,
)
from gremlin.common import SingletonMetaclass
from gremlin.profile import (
    InputItem,
    Profile,
)
from gremlin.types import (
    Event,
    HatDirection,
    InputType,
    ModeType,
)
from gremlin.ui.action_model import ActionModel
from gremlin.ui.profile import (
    ActionSequenceModel,
    InputItemModel,
)
from test.fake_devices import get_fake_device_guid

# Fixed, as some functors identify an input by its device.
_SENDING_DEVICE_UUID = uuid.UUID("5e4d0000-0000-4000-8000-000000000001")


class FunctorRecorder:
    """Stands in for a child functor, recording what reaches it."""

    def __init__(self) -> None:
        self.received: list[
            tuple[InputType, bool | float | HatDirection, ModeType]
        ] = []
        self.reset_count = 0
        self.data = DescriptionData()
        self.functors: dict = {}

    def __call__(self, event: Event, value: Value, properties: list = []) -> bool:
        self.received.append((event.event_type, value.current, value.mode_type))
        return False

    @property
    def values(self) -> list[bool | float | HatDirection]:
        return [value for _, value, _ in self.received]

    def waiting_for_event(self) -> bool:
        return False

    def reset(self) -> None:
        self.reset_count += 1


def send_value(
    functor: AbstractFunctor,
    input_type: InputType,
    value: bool | float | HatDirection,
    mode_type: ModeType = ModeType.Native,
) -> bool:
    """Executes the functor with the value and the event of an input changing to it.

    Returns:
        The functor's return value
    """
    is_button = isinstance(value, bool)
    event = Event(
        input_type,
        1,
        _SENDING_DEVICE_UUID,
        "Default",
        value=None if is_button else value,
        is_pressed=value if is_button else None,
        raw_value=value,
    )
    return functor(event, Value(value, mode_type))


def get_action_by_label(profile: Profile, label: str) -> AbstractActionData:
    """Returns the only action with the given label."""
    (action,) = profile.library.actions_by_predicate(
        lambda action: action.action_label == label
    )
    return action


def get_physical_input_item(
    profile: Profile, input_type: InputType, input_id: int
) -> InputItem:
    """Returns the fake physical device's existing input item in the Default mode."""
    input_item = profile.get_input_item(
        get_fake_device_guid(is_virtual=False).uuid, input_type, input_id, "Default"
    )
    assert input_item is not None, f"No {input_type} with id {input_id} in the profile"
    return input_item


def get_sequence_models(input_item_model: InputItemModel) -> list[ActionSequenceModel]:
    return [
        input_item_model.data(input_item_model.index(row, 0))
        for row in range(input_item_model.rowCount())
    ]


def get_root_model(sequence_model: ActionSequenceModel) -> ActionModel:
    root_model = sequence_model.rootAction
    assert isinstance(root_model, ActionModel)
    return root_model


def get_property_text(
    node: ElementTree.Element, name: str, parent_path: str = "."
) -> str:
    """Returns the text of the property with the given name.

    Args:
        node: node to search from
        name: name of the property
        parent_path: path from the node to the one directly holding the property
    """
    # Independent of util.read_property, which would check saving with loading code.
    text = node.findtext(f"{parent_path}/property/name[.='{name}']/../value")
    assert text is not None, f"No property '{name}' at {parent_path} in <{node.tag}>"
    return text


def record_scheduled_deletions[T: QtCore.QObject](
    monkeypatch: pytest.MonkeyPatch, cls: type[T]
) -> list[T]:
    """Makes deleteLater of the class record the object instead of deleting it."""
    scheduled: list[T] = []

    def record(instance: T) -> None:
        scheduled.append(instance)

    monkeypatch.setattr(cls, "deleteLater", record)
    return scheduled


@contextlib.contextmanager
def isolated_singleton(cls: type) -> Generator[None]:
    """Hides the singleton's instance, so that the code inside creates its own."""
    original = SingletonMetaclass._instances.pop(cls, None)
    try:
        yield
    finally:
        SingletonMetaclass._instances.pop(cls, None)
        if original is not None:
            SingletonMetaclass._instances[cls] = original
