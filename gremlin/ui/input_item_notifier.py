# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

from typing import (
    TYPE_CHECKING,
    cast,
)

from PySide6 import QtCore

from gremlin import (
    common,
    shared_state,
)
from gremlin.signal import signal

if TYPE_CHECKING:
    from gremlin.base_classes import AbstractActionData
    from gremlin.profile import (
        InputItem,
        Profile,
    )

# Delay after the last edit of a label or parameter before notifying.
DEBOUNCE_INTERVAL_MS = 150


@common.SingletonDecorator
class InputItemNotifier(QtCore.QObject):
    """Emits inputItemChanged signal once per changed input item after control
    returns."""

    def __init__(self) -> None:
        super().__init__()

        self._pending_updates: set[InputItem] = set()
        self._notify_timer = QtCore.QTimer(self)
        self._notify_timer.setSingleShot(True)
        self._notify_timer.timeout.connect(self.flush)

    def notify(self, input_item: InputItem, debounce: bool) -> None:
        """Schedules an inputItemChanged emit for the given input item.

        Args:
            input_item: input item whose actions changed
            debounce: True to wait for a pause in edits, False to emit once control
                returns to the event loop
        """
        self._pending_updates.add(input_item)
        if not debounce:
            # Emitting from inside a slot on a model a UI rebuild discarded crashes
            # shiboken. Thus emitting is delayed until the next event round.
            self._notify_timer.start(0)
        elif not self._notify_timer.isActive() or self._notify_timer.interval() > 0:
            self._notify_timer.start(DEBOUNCE_INTERVAL_MS)

    @QtCore.Slot()
    def flush(self) -> None:
        """Emits inputItemChanged for every pending input item right away."""
        self._notify_timer.stop()
        pending_updates = self._pending_updates
        self._pending_updates = set()
        for input_item in pending_updates:
            signal.inputItemChanged.emit(input_item)


def notify_input_item_changed(input_item: InputItem, debounce: bool = False) -> None:
    """Schedules an inputItemChanged emit for the given input item.

    Args:
        input_item: input item whose actions changed
        debounce: True for label and parameter edits, which arrive in bursts
    """
    InputItemNotifier().notify(input_item, debounce)


def notify_input_items_using_action(
    action: AbstractActionData, debounce: bool = False
) -> None:
    """Schedules an inputItemChanged emit for every input item using the action.

    Args:
        action: action whose containers, label, or parameters changed
        debounce: True for label and parameter edits, which arrive in bursts
    """
    profile = cast("Profile", shared_state.current_profile)
    for input_item in profile.input_items_using_action(action):
        notify_input_item_changed(input_item, debounce)
