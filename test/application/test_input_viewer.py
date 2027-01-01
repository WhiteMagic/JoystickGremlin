# SPDX-License-Identifier: GPL-3.0-only

import pytest
from PySide6 import (
    QtGui,
    QtQuick,
)

from gremlin.event_handler import EventListener
from gremlin.logical_device import LogicalDevice
from gremlin.types import (
    HatDirection,
    InputType,
)
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    click_and_validate,
    open_dialog,
)
from test.logical_injector import LogicalInjector

# Define a number of axes exceeding the maximum of eight that can be shown
# simultaneously in the input viewer UI.
_AXES_LABELS = [f"Axis {index}" for index in range(1, 11)]


@pytest.fixture
def logical_axes(reset_logical: None) -> None:
    """Creates a logical axis for each of _AXES_LABELS."""
    for label in _AXES_LABELS:
        LogicalDevice().create(InputType.JoystickAxis, label=label)


def _find_logical_device(
    ui: UiDriver, viewer: QtQuick.QQuickItem
) -> QtQuick.QQuickItem:
    return ui.find_one_where(
        lambda item: (
            item.objectName() == "inputViewerDevice"
            and item.property("name") == "Logical Device"
        ),
        "listing the logical device",
        viewer,
    )


def _find_widget_toggle(
    ui: UiDriver, viewer: QtQuick.QQuickItem, widget: str
) -> QtQuick.QQuickItem:
    return ui.find_one_where(
        lambda item: item.property("checkable") and item.property("text") == widget,
        f"showing '{widget}'",
        _find_logical_device(ui, viewer),
    )


def _show_logical_widget(ui: UiDriver, viewer: QtQuick.QQuickItem, widget: str) -> None:
    device = _find_logical_device(ui, viewer)
    click_and_validate(ui, ui.find_item("foldButton", device))
    click_and_validate(ui, _find_widget_toggle(ui, viewer, widget))


def _find_axis_entry(
    ui: UiDriver, viewer: QtQuick.QQuickItem, label: str
) -> QtQuick.QQuickItem:
    return ui.find_one_where(
        lambda item: (
            item.objectName() == "axisEntry" and item.property("text") == label
        ),
        f"selecting '{label}'",
        viewer,
    )


def _set_axis_selected(
    ui: UiDriver, viewer: QtQuick.QQuickItem, label: str, selected: bool
) -> None:
    click_and_validate(ui, _find_axis_entry(ui, viewer, label), selected)


def _wait_for_bars(ui: UiDriver, viewer: QtQuick.QQuickItem, labels: list[str]) -> None:
    """Waits until the bars of the given axes are shown from left to right."""
    ui.wait_for_value(
        lambda: [
            bar.property("label")
            for bar in sorted(
                ui.find_where(lambda item: item.objectName() == "axisBar", viewer),
                key=lambda bar: bar.x(),
            )
        ],
        labels,
    )


def _axis_color(ui: UiDriver, viewer: QtQuick.QQuickItem, label: str) -> QtGui.QColor:
    return _find_axis_entry(ui, viewer, label).property("markColor")


def test_axis_selection_limit(ui: UiDriver, logical_axes: None) -> None:
    with open_dialog(ui, "Input Viewer", "inputViewerContent") as viewer:
        _show_logical_widget(ui, viewer, "Axes - Current")
        _wait_for_bars(ui, viewer, _AXES_LABELS[:8])
        assert not _find_axis_entry(ui, viewer, _AXES_LABELS[8]).isEnabled()

        _set_axis_selected(ui, viewer, _AXES_LABELS[0], False)
        _set_axis_selected(ui, viewer, _AXES_LABELS[8], True)
        _wait_for_bars(ui, viewer, _AXES_LABELS[1:9])
        assert not _find_axis_entry(ui, viewer, _AXES_LABELS[0]).isEnabled()


def test_toggle_axes_button(ui: UiDriver, logical_axes: None) -> None:
    with open_dialog(ui, "Input Viewer", "inputViewerContent") as viewer:
        _show_logical_widget(ui, viewer, "Axes - Current")
        button = ui.find_item("toggleAxesButton", viewer)
        ui.click(button)
        _wait_for_bars(ui, viewer, [])

        # Selected in reverse, the bars have to follow the order of the list.
        _set_axis_selected(ui, viewer, _AXES_LABELS[9], True)
        _set_axis_selected(ui, viewer, _AXES_LABELS[2], True)
        _wait_for_bars(ui, viewer, [_AXES_LABELS[2], _AXES_LABELS[9]])
        ui.click(button)
        _wait_for_bars(ui, viewer, _AXES_LABELS[:7] + _AXES_LABELS[9:])


def test_axis_colors(ui: UiDriver, logical_axes: None) -> None:
    with open_dialog(ui, "Input Viewer", "inputViewerContent") as viewer:
        _show_logical_widget(ui, viewer, "Axes - Temporal")
        colors = [_axis_color(ui, viewer, label) for label in _AXES_LABELS[:8]]
        assert len({color.name() for color in colors}) == len(colors)

        _set_axis_selected(ui, viewer, _AXES_LABELS[2], False)
        _set_axis_selected(ui, viewer, _AXES_LABELS[8], True)

        assert _axis_color(ui, viewer, _AXES_LABELS[8]) == colors[2]
        remaining = [_axis_color(ui, viewer, label) for label in _AXES_LABELS[3:8]]
        assert remaining == colors[3:]


def test_hide_widget_after_device_change(ui: UiDriver, logical_axes: None) -> None:
    with open_dialog(ui, "Input Viewer", "inputViewerContent") as viewer:
        _show_logical_widget(ui, viewer, "Axes - Current")
        _wait_for_bars(ui, viewer, _AXES_LABELS[:8])

        EventListener().device_change_event.emit()
        # A wrongly closed widget only disappears once events are processed.
        ui.wait_for_frame(viewer)
        _wait_for_bars(ui, viewer, _AXES_LABELS[:8])

        # The change replaced the rows of the device list, including this toggle.
        toggle = _find_widget_toggle(ui, viewer, "Axes - Current")
        assert toggle.property("checked")
        click_and_validate(ui, toggle, checked=False)
        _wait_for_bars(ui, viewer, [])


def test_button_state(
    ui: UiDriver, reset_logical: None, inject_logical: LogicalInjector
) -> None:
    labels = [LogicalDevice().create(InputType.JoystickButton).label for _ in range(2)]
    with open_dialog(ui, "Input Viewer", "inputViewerContent") as viewer:
        _show_logical_widget(ui, viewer, "Buttons & Hats")

        def pressed_buttons() -> list[int]:
            return [
                button.property("identifier")
                for button in ui.find_all("buttonState", viewer)
                if button.property("showPressed")
            ]

        inject_logical.button(labels[1], True)
        ui.wait_for_value(pressed_buttons, [2])
        inject_logical.button(labels[1], False)
        ui.wait_for_value(pressed_buttons, [])


def test_hat_state(
    ui: UiDriver, reset_logical: None, inject_logical: LogicalInjector
) -> None:
    label = LogicalDevice().create(InputType.JoystickHat).label
    with open_dialog(ui, "Input Viewer", "inputViewerContent") as viewer:
        _show_logical_widget(ui, viewer, "Buttons & Hats")
        hat = ui.find_item("hatState", viewer)

        # Direction markers are numbered clockwise starting from north.
        inject_logical.hat(label, HatDirection.SouthEast)
        ui.wait_for_value(lambda: hat.property("currentIndex"), 3)
        inject_logical.hat(label, HatDirection.Center)
        ui.wait_for_value(lambda: hat.property("currentIndex"), -1)
