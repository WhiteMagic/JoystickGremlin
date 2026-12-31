# SPDX-License-Identifier: GPL-3.0-only

import sys

from gremlin import (
    event_handler,
    mode_manager,
)
from gremlin.logical_device import LogicalDevice
from gremlin.types import (
    Event,
    HatDirection,
    InputType,
)


class LogicalInjector:
    """Injects input through the logical device, as MapToLogicalDeviceFunctor does."""

    def axis(self, label: str, value: float) -> None:
        self.emit(self.update_input(label, value))

    def button(self, label: str, is_pressed: bool) -> None:
        self.emit(self.update_input(label, is_pressed))

    def hat(self, label: str, direction: HatDirection) -> None:
        self.emit(self.update_input(label, direction))

    def update_input(self, label: str, value: float | bool | HatDirection) -> Event:
        """Sets the logical input's value and returns the event announcing it."""
        logical_input = LogicalDevice()[label]
        logical_input.update(value)

        is_button = logical_input.type == InputType.JoystickButton
        return Event(
            event_type=logical_input.type,
            identifier=logical_input.id,
            device_guid=LogicalDevice.device_guid,
            mode=mode_manager.ModeManager().current.name,
            value=None if is_button else value,
            is_pressed=value if is_button else None,
            raw_value=value,
        )

    def emit(self, event: Event) -> None:
        """Emits the event and raises the first exception a connected slot raised."""
        # PySide6 routes slot exceptions to sys.excepthook instead of propagating them.
        captured: list[BaseException] = []
        original_hook = sys.excepthook
        sys.excepthook = lambda _type, exc_value, _traceback: captured.append(exc_value)
        try:
            event_handler.EventListener().joystick_event.emit(event)
        finally:
            sys.excepthook = original_hook
        if captured:
            raise captured[0]
