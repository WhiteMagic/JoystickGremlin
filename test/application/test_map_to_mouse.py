# SPDX-License-Identifier: GPL-3.0-only

import pathlib

import pytest
from PySide6 import QtQuick

from gremlin import sendinput
from gremlin.types import MouseButton
from test.application.fakes import (
    MouseInjector,
    Outputs,
)
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_logical_input_with_action,
    gremlin_active,
    record_inputs,
    reload_action,
    set_spin_box_value,
)
from test.logical_injector import LogicalInjector


def _set_speeds(ui: UiDriver, action: QtQuick.QQuickItem) -> None:
    # The minimum value has to be less or equal to the maximum.
    set_spin_box_value(ui, ui.find_item("maxSpeedSpinBox", action), 400)
    set_spin_box_value(ui, ui.find_item("minSpeedSpinBox", action), 100)


def _assert_speeds(ui: UiDriver, action: QtQuick.QQuickItem) -> None:
    assert ui.get_item_property("minSpeedSpinBox", "value", action) == 100
    assert ui.get_item_property("maxSpeedSpinBox", "value", action) == 400


def test_button_mode(
    ui: UiDriver,
    empty_profile: pathlib.Path,
    inject_logical: LogicalInjector,
    inject_mouse: MouseInjector,
    outputs: Outputs,
) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Map to Mouse")
    record_inputs(
        ui,
        ui.find_item("mouseButtonCaptureButton", action),
        lambda: inject_mouse.tap(MouseButton.Middle),
    )

    action = reload_action(ui, empty_profile, label, "Map to Mouse")
    assert ui.get_item_property("buttonModeRadio", "checked", action)
    assert ui.get_item_property(
        "mouseButtonCaptureButton", "text", action
    ) == MouseButton.to_string(MouseButton.Middle)

    with gremlin_active(ui):
        inject_logical.button(label, True)
        assert outputs.send_input.call_count == 1
        (sent_input,) = outputs.send_input.call_args.args
        assert sent_input.union.mi.dwFlags == sendinput.MOUSEEVENTF_MIDDLEDOWN


def test_button_motion(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Button", "Map to Mouse")
    ui.click(ui.find_item("motionModeRadio", action))
    _set_speeds(ui, action)
    set_spin_box_value(ui, ui.find_item("timeToMaxSpeedSpinBox", action), 2.5)
    set_spin_box_value(ui, ui.find_item("directionSpinBox", action), 45)

    action = reload_action(ui, empty_profile, label, "Map to Mouse")
    assert ui.get_item_property("motionModeRadio", "checked", action)
    _assert_speeds(ui, action)
    assert ui.get_item_property(
        "timeToMaxSpeedSpinBox", "value", action
    ) == pytest.approx(2.5)
    assert ui.get_item_property("directionSpinBox", "value", action) == 45


def test_axis_motion(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Axis", "Map to Mouse")
    ui.click(ui.find_item("xAxisRadio", action))
    _set_speeds(ui, action)

    action = reload_action(ui, empty_profile, label, "Map to Mouse")
    assert ui.get_item_property("xAxisRadio", "checked", action)
    assert not ui.get_item_property("yAxisRadio", "checked", action)
    _assert_speeds(ui, action)


def test_hat_motion(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, action = add_logical_input_with_action(ui, "Hat", "Map to Mouse")
    _set_speeds(ui, action)
    set_spin_box_value(ui, ui.find_item("timeToMaxSpeedSpinBox", action), 2.5)

    action = reload_action(ui, empty_profile, label, "Map to Mouse")
    _assert_speeds(ui, action)
    assert ui.get_item_property(
        "timeToMaxSpeedSpinBox", "value", action
    ) == pytest.approx(2.5)
