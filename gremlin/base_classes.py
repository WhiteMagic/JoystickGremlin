# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import copy
import itertools
import time
import uuid
from abc import (
    ABC,
    abstractmethod,
)
from enum import Enum
from typing import (
    TYPE_CHECKING,
    Generic,
    Self,
    TypeVar,
)
from xml.etree import ElementTree

from gremlin import (
    types,
    util,
)
from gremlin.error import (
    GremlinError,
    MissingImplementationError,
)
from gremlin.profile import Library
from gremlin.types import (
    ActionActivationMode,
    ActionProperty,
    DataCreationMode,
    DataInsertionMode,
    HatDirection,
    InputType,
    ModeType,
    PropertyType,
    are_input_types_compatible,
)

if TYPE_CHECKING:
    from gremlin.types import Event


_virtual_identifiers = itertools.count(1)


def next_virtual_identifier() -> int:
    """Returns an identifier for virtual button events no other button uses."""
    return next(_virtual_identifiers)


class UserFeedback:
    class FeedbackType(Enum):
        Info = 1
        Warning = 2
        Error = 3

    def __init__(self, feedback_type: FeedbackType, message: str) -> None:
        self.feedback_type = feedback_type
        self.message = message

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, UserFeedback):
            return False
        return self.message == other.message

    def __hash__(self) -> int:
        return hash(self.message)


class Value:
    """Represents an input value, keeping track of raw and "seen" value."""

    def __init__(self, raw: bool | float | HatDirection, mode_type: ModeType) -> None:
        """Creates a new value and initializes it.

        Args:
            raw: the initial raw data
            mode_type: how the action sequence receiving the value was reached
        """
        self._raw = raw
        self._current = raw
        self._mode_type = mode_type

    def clone(self) -> Value:
        """Returns a copy of this value.

        Returns:
            Copy with the same raw value, current value, and mode type
        """
        value = Value(self._raw, self._mode_type)
        value.current = self._current
        return value

    @property
    def raw(self) -> bool | float | HatDirection:
        """Returns the raw unmodified value.

        Returns:
            raw unmodified value
        """
        return self._raw

    @property
    def mode_type(self) -> ModeType:
        """Returns how the action sequence receiving the value was reached.

        Returns:
            Mode type of the value
        """
        return self._mode_type

    @property
    def current(self) -> bool | float | HatDirection:
        """Returns the current, potentially, modified value.

        Returns:
            current and potentially modified value
        """
        return self._current

    @current.setter
    def current(self, current: bool | float | HatDirection) -> None:
        """Sets the current value which may differ from the raw one.

        Args:
            current: the new current value
        """
        self._current = current


class AbstractActionData(ABC):
    """Base class holding the data of all action related data classes."""

    # Fields expected to be present in every action plugin. These define
    # information required by the plugin manager as well as UI and behavior
    # logic.
    version: int
    name: str
    tag: str
    icon: str
    functor: type[AbstractFunctor]
    model = None
    properties: tuple[ActionProperty, ...] = ()
    input_types: tuple[InputType, ...] = ()
    # Behavior given to child actions, None passes on the action's own behavior.
    child_behavior_type: InputType | None = None

    def __init__(self, behavior_type: InputType = InputType.JoystickButton) -> None:
        """Creates a new action data instance.

        Args:
            behavior_type: type of behavior the action is created for
        """
        self._id = uuid.uuid4()
        self._action_label = ""
        self._expanded = True

        self._activation_mode = ActionActivationMode.Deactivated
        for prop in self.properties:
            match prop:
                case ActionProperty.ActivateOnPress:
                    self._activation_mode = ActionActivationMode.Press
                case ActionProperty.ActivateOnRelease:
                    self._activation_mode = ActionActivationMode.Release
                case ActionProperty.ActivateOnBoth:
                    self._activation_mode = ActionActivationMode.Both
                case ActionProperty.ActivateDisabled:
                    self._activation_mode = ActionActivationMode.Disallowed

    @classmethod
    def create(
        cls, mode: DataCreationMode, behavior_type: InputType = InputType.JoystickButton
    ) -> Self:
        """Creates a new instance with the given creation mode.

        Args:
            mode: defines how to create the new instance
            behavior_type: type of behavior of this action

        Returns:
            The newly created instance
        """
        if mode == DataCreationMode.Create:
            obj = cls(behavior_type)
            obj.action_label = cls.name
            return obj
        else:
            obj = cls._do_create(mode, behavior_type)
            obj.action_label = cls.name
            if obj is None:
                raise GremlinError("Unable to create an object")
            return obj

    @classmethod
    def can_create(cls) -> bool:
        """Returns if requirements to create his action are met.

        By default this always returns True, however, subclasses can override
        this method to implement logic that checks specific requirements.
        """
        return True

    @property
    def id(self) -> uuid.UUID:
        """Returns the identifier of this action.

        Returns:
            Unique identifier of this action
        """
        return self._id

    @property
    def action_label(self) -> str:
        return self._action_label

    @action_label.setter
    def action_label(self, value: str) -> None:
        self._action_label = value

    @property
    def expanded(self) -> bool:
        return self._expanded

    @expanded.setter
    def expanded(self, value: bool) -> None:
        self._expanded = value

    @property
    def chip_label(self) -> str | None:
        """Returns a customized label, or None if default should be used."""
        return None

    @property
    def valid_behavior_types(self) -> tuple[InputType, ...]:
        """Returns the behavior types the action's own configuration is valid for."""
        return tuple(self.input_types)

    @property
    def valid_subtree_behavior_types(self) -> tuple[InputType, ...]:
        """Returns the behavior types the action and all its descendants are
        valid for."""
        return tuple(
            behavior_type
            for behavior_type in self.input_types
            if self.is_compatible_with_behavior(behavior_type)
        )

    def is_compatible_with_behavior(self, behavior_type: InputType) -> bool:
        """Returns whether the action and all its descendants are compatible with
        a given behavior type.

        Args:
            behavior_type: type of behavior to check for compatibility with.

        Returns:
            True if the action's configuration and that of its descendants is valid
            for the given behavior.
        """
        if not any(
            are_input_types_compatible(behavior_type, entry)
            for entry in self.valid_behavior_types
        ):
            return False
        child_behavior_type = self.child_behavior_type or behavior_type
        return all(
            child.is_compatible_with_behavior(child_behavior_type)
            for child in self.get_actions()[0]
        )

    @property
    def activation_mode(self) -> ActionActivationMode:
        return self._activation_mode

    @activation_mode.setter
    def activation_mode(self, value: ActionActivationMode) -> None:
        self._activation_mode = value

    def from_xml(self, node: ElementTree.Element, library: Library) -> None:
        """Populates the instance's values with the content of the XML node.

        Calls the implementation specific serialization routine.

        Args:
            node: the XML node to parse for content
            library: Library instance containing all actions
        """
        self.action_label = util.read_property(
            node, "action-label", PropertyType.String
        )
        self.activation_mode = util.read_property(
            node, "activation-mode", PropertyType.ActionActivationMode
        )
        self._from_xml(node, library)

    def to_xml(self) -> ElementTree.Element:
        """Returns an XML node representing the instance's contents.

        Calls the implementation specific serialization routine.

        Returns:
            XML node containing the instance's contents
        """
        node = self._to_xml()
        node.append(
            util.create_property_node(
                "action-label", self.action_label, PropertyType.String
            )
        )
        node.append(
            util.create_property_node(
                "activation-mode",
                self.activation_mode,
                PropertyType.ActionActivationMode,
            )
        )
        return node

    def is_valid(self) -> bool:
        """Returns whether the instance is in a valid state.

        Returns:
            True if the instance is in a valid state, False otherwise
        """
        return not any(
            uf.feedback_type == UserFeedback.FeedbackType.Error
            for uf in self.user_feedback()
        )

    # Interface that all actions have to support, even if only an empty noop
    # implementation is provided.

    @abstractmethod
    def _from_xml(self, node: ElementTree.Element, library: Library) -> None:
        """Populates the instance's values with the content of the XML node.

        Args:
            node: the XML node to parse for content
            library: Library instance containing all actions
        """

    @abstractmethod
    def _to_xml(self) -> ElementTree.Element:
        """Returns an XML node representing the instance's contents.

        Returns:
            XML node containing the instance's contents
        """

    @abstractmethod
    def user_feedback(self) -> list[UserFeedback]:
        """Returns a list of user feedback instances.

        The user feedback provides information to the user about actual or
        potential issues with the configuration of an action.

        Returns:
            List of user feedback instances.
        """

    def get_actions(
        self, selector: str | None = None
    ) -> tuple[list[AbstractActionData], list[str]]:
        """Returns all actions matching the given selector.

        The selector indicates the container from which to return actions. If
        no selector, or None, is provided all child actions are returned.

        Args:
            selector: name of the container to return actions from
        Returns:
            Tuple containing a list of action instances and their
            corresponding selector.
        """
        self._validate_selector(selector)

        actions = []
        selectors = []
        if selector is None:
            for entry in self._valid_selectors():
                new_actions = self._get_container(entry)
                actions.extend(new_actions)
                selectors.extend([entry] * len(new_actions))
        else:
            actions = self._get_container(selector)
            selectors = [selector] * len(actions)
        return (actions, selectors)

    def insert_action(
        self,
        action: AbstractActionData,
        selector: str,
        mode: DataInsertionMode = DataInsertionMode.Append,
        anchor: int | None = None,
    ) -> None:
        """Inserts an action as a child of the current object.

        Inserts the given action into the container specified by the selector
        parameter. When no anchor is provided, appending inserts the action
        at the end of the container while prepending inserts it as the first
        element. If an anchor action is provided, appending inserts it after
        the anchor while prepending inserts it before.

        Args:
            action: the action to insert as a child
            selector: name of the container into which to insert the action
            mode: insertion mode to use when adding the action
            anchor: offset into the container that specifies where to perform
                the insertion
        """
        self._validate_selector(selector, False)

        container = self._get_container(selector)
        if anchor is None:
            anchor = 0 if mode == DataInsertionMode.Prepend else len(container)
        else:
            if not (0 <= anchor <= len(container)):
                raise GremlinError(
                    f"{self.name}: specified anchor index '{anchor}' is "
                    + f"not present in container '{selector}'"
                )
            if mode == DataInsertionMode.Append:
                anchor += 1

        container.insert(anchor, action)

    def remove_action(self, index: int, selector: str) -> None:
        """Removes the provided action from this action's children.

        Args:
            index: index of the action in the container to remove
            selector: the container in which the action is located
        """
        self._validate_selector(selector)

        container = self._get_container(selector)
        if 0 <= index < len(container):
            del container[index]
        else:
            raise GremlinError(
                f"{self.name}: attempting to remove action with invalid "
                + f"index ({index}) from container '{selector}'"
            )

    def clone(self) -> AbstractActionData:
        """Returns a copy of this action with a novel unique id.

        Returns:
            Copy of the action with a new unique id
        """
        clone = copy.deepcopy(self)
        clone._id = uuid.uuid4()
        return clone

    def swap_uuid(self, old_uuid: uuid.UUID, new_uuid: uuid.UUID) -> bool:
        """Swaps occurrences of the old UUID with the new one for this action.

        This enables actions to swap device UUIDs when desired. The swap is
        only concerned with the device UUID and not any possible change
        of input identifiers.

        Args:
            old_uuid: The old UUID to replace
            new_uuid: The new UUID to use as replacement.

        Returns:
            True if a replacement was made, False otherwise.
        """
        return False

    @classmethod
    def _do_create(cls, mode: DataCreationMode, behavior_type: InputType) -> Self:
        """Allows customization of instance creation in derived classes.

        Args:
            mode: mode to use when creating the new instance
            behavior_type: type of behavior of this action

        Returns:
            Newly created instance
        """
        raise MissingImplementationError(
            f"{cls._do_create.__name__} not implemented by derived class {cls.__name__}"
        )

    @abstractmethod
    def _valid_selectors(self) -> list[str]:
        """Returns the list of valid selectors.

        Returns:
            List of valid selectors
        """

    @abstractmethod
    def _get_container(self, selector: str) -> list[AbstractActionData]:
        """Returns the list corresponding to the selector.

        Args:
            selector: string representing the container to return

        Returns:
            List container with actions referenced by the selector
        """

    # General utility functions, supporting the implementation of actions.

    def _validate_selector(
        self, selector: str | None, none_is_valid: bool = True
    ) -> None:
        """Verifies that a provided selector is valid.

        If the provided selector is not supported by the action then an
        exception is raised. A selector of None is valid as it implies that
        all valid selectors should be used.

        Args:
            selector: string representing the selector
            none_is_valid: if True, None selector values are accepted
        """
        valid_selector = selector in self._valid_selectors()
        valid_none = selector is None if none_is_valid else False
        if not (valid_selector or valid_none):
            raise GremlinError(
                f"{self.name}: provided selector '{selector}' is invalid"
            )


T = TypeVar("T", bound="AbstractActionData")


class AbstractFunctor(ABC, Generic[T]):  # noqa: UP046
    """Abstract base class defining the interface for functor like classes."""

    def __init__(self, instance: T) -> None:
        """Creates a new instance, extracting needed information.

        Args:
            instance the object which contains the information needed to
            execute it later on
        """
        self.data: T = instance
        self.functors = {}

        # Recursively generate all functors
        for selector in instance._valid_selectors():
            self.functors[selector] = []
        for action, selector in zip(*instance.get_actions()):
            if action.is_valid():
                self.functors[selector].append(action.functor(action))

    @abstractmethod
    def __call__(
        self, event: Event, value: Value, properties: list[ActionProperty] = []
    ) -> bool:
        """Processes the functor using the provided event and value data.

        Args:
            event: the raw event that caused the functor to be executed
            value: the possibly modified value
            properties: additional property information to pass to child
                functors

        Returns:
            True if the functor wants the next event of the input
        """

    def waiting_for_event(self) -> bool:
        """Returns whether the functor still wants the next event of its input.

        Containers ask this for the children they didn't call on the last event.

        Returns:
            True if the functor or any of its children waits for the next event
        """
        return any(child.waiting_for_event() for child in self._all_children())

    def reset(self) -> None:
        """Stops outputs that persist without further input events.

        Called when a mode change routes the functor's input to another action
        sequence.
        """

    def teardown(self) -> None:
        """Stops work the functor runs on its own, such as timers and threads.

        Called once when the profile stops, must not produce outputs.
        """

    def _process_event(
        self,
        functors: list[AbstractFunctor],
        event: types.Event,
        value: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        """Processes the provided event data with every provided functor.

        Args:
            functors: List of functors to process the event with
            event: event to process
            value: value of the event
            properties: additional property information to pass to child
                functors

        Returns:
            True if any of the functors wants the next event of the input
        """
        # Run all functors beofre returning the truth value.
        return any([functor(event, value, properties) for functor in functors])  # noqa: C419

    def _all_children(self) -> list[AbstractFunctor]:
        """Returns every child functor.

        Returns:
            Children of all selectors, in tree order
        """
        return [functor for functors in self.functors.values() for functor in functors]

    def _pulse_event(
        self,
        functors: list[AbstractFunctor],
        event_press: types.Event,
        value_press: Value,
        properties: list[ActionProperty] = [],
    ) -> bool:
        """Processes the provided event as a pulse with every provided functor.

        This assumes that the provided event and value correspond to an input
        "press" event as the event data will then be modified to a release one
        in order to emit the pulse.

        Args:
            functors: List of functors to process the event with
            event: press event to use
            value: press value to use
            properties: additional property information to pass to child
                functors

        Returns:
            True if any of the functors wants the next event after the release
        """
        self._process_event(functors, event_press, value_press, properties)
        time.sleep(0.05)
        value_release = Value(False, value_press.mode_type)
        event_release = event_press.clone()
        event_release.is_pressed = False
        event_release.raw_value = None
        return self._process_event(functors, event_release, value_release, properties)

    @staticmethod
    def _sequence_value(value: Value, value_press: Value) -> Value:
        """Returns the value as part of the sequence the press started.

        A sequence belongs to the mode of its press, so a foreign event continuing it
        carries the press's mode type.

        Args:
            value: the value continuing the sequence
            value_press: the value of the press that started the sequence

        Returns:
            Copy of the value with the press's mode type
        """
        sequence_value = Value(value.raw, value_press.mode_type)
        sequence_value.current = value.current
        return sequence_value

    def _should_execute(self, value: Value, inverted: bool = False) -> bool:
        """Checks if the action should execute based on the value and
        internal activation behavior.

        An value derive from a foreign even is only executed to run the part of an
        action waiting for the second part of an activation.

        Args:
            value: the current input value to consider
            inverted: True if a release starts the pair and a press ends it

        Returns:
            True if the action should execute, False otherwise
        """
        if value.mode_type == ModeType.Foreign:
            # Foreign events are only used to complete actions that have already been
            # triggered by a native event.
            return (
                self.data.activation_mode == ActionActivationMode.Both
                and value.current in [inverted, HatDirection.Center]
                # Never execute foreign events for axes.
                and not isinstance(value.current, float)
            )

        match self.data.activation_mode:
            case ActionActivationMode.Both:
                return True
            case ActionActivationMode.Deactivated:
                return False
            case ActionActivationMode.Press:
                return value.current
            case ActionActivationMode.Release:
                return not value.current
            case _:
                raise GremlinError(
                    "Invalid activation mode encountered when executing "
                    + f"action '{self.data.id}'"
                )

    def _requires_paired_event(self, value: Value, inverted: bool = False) -> bool:
        """Returns whether the action requires the event ending the activation.

        Only meaningful after the action executed with the given value.

        Args:
            value: the value the action executed with
            inverted: True if a release starts the pair and a press ends it

        Returns:
            True if the value started a press and release pair
        """
        # A press, or release if inverted, and any hat direction start a paired
        # activation that requires a second event to complete.
        return (
            self.data.activation_mode == ActionActivationMode.Both
            and value.current not in [inverted, HatDirection.Center]
            # Axes never wait for a follow-up event.
            and not isinstance(value.current, float)
        )


def reset_functor_tree(functor: AbstractFunctor) -> None:
    """Calls the reset method on every functor in the functor's tree.

    Stops below containers giving their children button behavior, i.e. buttons run until
    released.

    Args:
        functor: root of the functor tree to reset
    """
    functor.reset()
    if functor.data.child_behavior_type == InputType.JoystickButton:
        return
    for children in functor.functors.values():
        for child in children:
            reset_functor_tree(child)


def teardown_functor_tree(functor: AbstractFunctor) -> None:
    """Calls the teardown method on every functor in the functor's tree.

    Args:
        functor: root of the functor tree to tear down
    """
    functor.teardown()
    for children in functor.functors.values():
        for child in children:
            teardown_functor_tree(child)
