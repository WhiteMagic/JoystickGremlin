# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import time
from typing import (
    TYPE_CHECKING,
    override,
)
from xml.etree import ElementTree

from PySide6 import QtCore

from gremlin import (
    types,
    util,
)
from gremlin.base_classes import (
    AbstractActionData,
    AbstractFunctor,
    UserFeedback,
    Value,
)
from gremlin.error import GremlinError
from gremlin.profile import Library
from gremlin.types import (
    ActionProperty,
    InputType,
    ModeType,
    PropertyType,
)
from gremlin.ui.action_model import (
    ActionModel,
    SequenceIndex,
)
from gremlin.ui.input_item_notifier import notify_input_items_using_action

if TYPE_CHECKING:
    from gremlin.ui.profile import ActionSequenceModel


class ChainFunctor(AbstractFunctor["ChainData"]):
    """Implements the function executed of the Description action at runtime."""

    def __init__(self, action: ChainData) -> None:
        super().__init__(action)

        self.current_index = 0
        self.last_execution = 0.0
        self._is_pressed = False

    @override
    def __call__(
        self,
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        ends_press = self._is_pressed and not value.current
        if value.mode_type == ModeType.Foreign and not ends_press:
            # The step stays, only inverted outputs waiting for it act on the event.
            self._process_event(self._all_children(), event, value, properties)
            return self.waiting_for_event()

        if self.data.timeout > 0.0:
            # Timeout is only checked on the press portion to ensure a release goes to
            # the correct chain.
            if value.current and self.last_execution + self.data.timeout < time.time():
                self.current_index = 0
            self.last_execution = time.time()

        self._process_event(
            self.functors[str(self.current_index)], event, value, properties
        )
        self._is_pressed = bool(value.current)

        if value.current:
            # The release has to advance the chain.
            return True
        self.current_index = (self.current_index + 1) % len(self.data.chain_sequences)
        return self.waiting_for_event()


class ChainModel(ActionModel):
    # Signal emitted when the description variable's content changes
    changed = QtCore.Signal()

    def __init__(
        self,
        data: AbstractActionData,
        sequence_model: ActionSequenceModel,
        action_index: SequenceIndex,
        parent_index: SequenceIndex,
        parent: QtCore.QObject,
    ) -> None:
        super().__init__(data, sequence_model, action_index, parent_index, parent)

    def _qml_path_impl(self) -> str:
        return (
            "file:///" + QtCore.QFile("core_plugins:chain/ChainAction.qml").fileName()
        )

    @QtCore.Property(int, notify=changed)
    def chainCount(self) -> int:
        return len(self._data.chain_sequences)

    @QtCore.Slot()
    def addSequence(self) -> None:
        self._data.chain_sequences.append([])
        self.changed.emit()
        self._sequence_model.sync_data()
        notify_input_items_using_action(self._data)

    @QtCore.Slot(int)
    def removeSequence(self, index: int) -> None:
        if index < 0 or index >= len(self._data.chain_sequences):
            raise GremlinError(f"Index {index} invalid as chain container")

        del self._data.chain_sequences[index]
        self.changed.emit()
        self._sequence_model.sync_data()
        notify_input_items_using_action(self._data)

    def _action_behavior(self) -> str:
        return self._sequence_model.get_action_model_by_sidx(
            self._parent_sequence_index.index
        ).actionBehavior

    def _get_timeout(self) -> float:
        return self._data.timeout

    def _set_timeout(self, value: float) -> None:
        if value != self._data.timeout:
            self._data.timeout = value
            self.changed.emit()

    timeout = QtCore.Property(
        type=float, fget=_get_timeout, fset=_set_timeout, notify=changed
    )


class ChainData(AbstractActionData):
    """Model of a description action."""

    version = 1
    name = "Chain"
    tag = "chain"
    icon = "\uf813"

    functor = ChainFunctor
    model = ChainModel

    properties = (ActionProperty.ActivateDisabled,)
    input_types = (InputType.JoystickButton, InputType.Keyboard)

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        super().__init__(behavior_type)

        self.chain_sequences = [
            [],
        ]
        self.timeout = 0.0

    @override
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        self._id = util.read_action_id(node)
        self.timeout = util.read_property(node, "timeout", PropertyType.Float)
        chain_dict = {}
        # Extract action ids for each chain
        for elem in node.findall(".//action-id/.."):
            key = int(elem.tag.split("-")[1])
            action_ids = util.read_action_ids(elem)
            chain_dict[key] = [library.get_action(aid) for aid in action_ids]
        self.chain_sequences = []
        for idx in sorted(chain_dict.keys()):
            self.chain_sequences.append(chain_dict[idx])

    @override
    def _to_xml(self) -> ElementTree.Element:
        node = util.create_action_node(ChainData.tag, self._id)
        for i, chain in enumerate(self.chain_sequences):
            node.append(
                util.create_action_ids(f"chain-{i}", [action.id for action in chain])
            )
        node.append(
            util.create_property_node("timeout", self.timeout, PropertyType.Float)
        )
        return node

    @override
    def user_feedback(self) -> list[UserFeedback]:
        return []

    @override
    def _valid_selectors(self) -> list[str]:
        return [str(i) for i in range(len(self.chain_sequences))]

    @override
    def _get_container(self, selector: str) -> list[AbstractActionData]:
        index = int(selector)
        if index < 0 or index >= len(self.chain_sequences):
            raise GremlinError(f"Index {index} invalid as chain container")
        return self.chain_sequences[index]


create = ChainData
