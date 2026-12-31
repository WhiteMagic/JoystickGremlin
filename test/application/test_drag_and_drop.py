# SPDX-License-Identifier: GPL-3.0-only

import pathlib
from collections.abc import Callable

from PySide6 import QtCore, QtQuick

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    add_and_select_logical_input,
    add_description,
    add_logical_input_with_action,
    drag_action,
    drag_to_position_without_release,
    find_action,
    find_action_list,
    find_description,
    find_new_sequence_divider,
    get_action_order,
    move_held_action_to_top_of_list,
    save_and_reload,
    select_logical_input,
)


def reload_sequence(ui: UiDriver, path: pathlib.Path, label: str) -> QtQuick.QQuickItem:
    """Saves and loads the profile and returns the reloaded top-level list."""
    previous_list = find_action_list(ui, "children")
    save_and_reload(ui, path)
    select_logical_input(ui, label)
    return find_action_list(ui, "children", previous=previous_list)


def test_reorder(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label = add_and_select_logical_input(ui, "Button")
    for text in ["a", "b", "c"]:
        add_description(ui, text)
    drag_action(
        ui, find_description(ui, "c"), find_action_list(ui, "children"), position=0
    )
    drag_action(
        ui, find_description(ui, "a"), find_action_list(ui, "children"), position=3
    )

    top_level = reload_sequence(ui, empty_profile, label)
    assert get_action_order(ui, top_level) == ["c", "b", "a"]


def test_move_between_slots(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label, container = add_logical_input_with_action(ui, "Button", "Tempo")
    add_description(ui, "a", container, "Short press")
    add_description(ui, "b", find_action(ui, "Tempo"), "Short press")
    drag_action(
        ui,
        find_description(ui, "b"),
        find_action_list(ui, "long", find_action(ui, "Tempo")),
        position=0,
    )
    drag_action(
        ui,
        find_description(ui, "a"),
        find_action_list(ui, "long", find_action(ui, "Tempo")),
        position=1,
    )

    top_level = reload_sequence(ui, empty_profile, label)
    container = find_action(ui, "Tempo", top_level)
    assert get_action_order(ui, find_action_list(ui, "short", container)) == []
    assert get_action_order(ui, find_action_list(ui, "long", container)) == ["b", "a"]


def test_move_into_and_out_of_nested(ui: UiDriver, empty_profile: pathlib.Path) -> None:
    label = add_and_select_logical_input(ui, "Button")
    add_description(ui, "a")
    container = add_action(ui, "Tempo")
    add_description(ui, "b", container, "Short press")
    add_description(ui, "c")
    drag_action(
        ui,
        find_description(ui, "a"),
        find_action_list(ui, "short", find_action(ui, "Tempo")),
        position=1,
    )
    drag_action(
        ui, find_description(ui, "b"), find_action_list(ui, "children"), position=2
    )

    top_level = reload_sequence(ui, empty_profile, label)
    assert get_action_order(ui, top_level) == ["Tempo", "c", "b"]
    container = find_action(ui, "Tempo", top_level)
    assert get_action_order(ui, find_action_list(ui, "short", container)) == ["a"]


def test_list_the_action_does_not_fit_offers_no_slot(
    ui: UiDriver, empty_profile: pathlib.Path
) -> None:
    add_and_select_logical_input(ui, "Axis")
    virtual_button = add_action(ui, "Virtual Button")
    # Keeps the slots of the Virtual Button and the action sequence apart.
    add_description(ui, "a", virtual_button, "Actions")
    response_curve = add_action(ui, "Response Curve")
    virtual_button_list = find_action_list(
        ui, "children", find_action(ui, "Virtual Button")
    )
    height_before_drag = virtual_button_list.height()

    handle = drag_to_position_without_release(
        ui, response_curve, find_action_list(ui, "children"), position=2
    )
    # The end-of-list marker would make the list higher.
    assert virtual_button_list.height() == height_before_drag

    move_held_action_to_top_of_list(ui, handle, virtual_button_list)
    assert not ui.find_where(
        lambda item: (
            item.objectName().startswith("dropIndicator_")
            and bool(item.property("isOpen"))
        )
    )
    ui.release()


def test_holding_action_at_list_edge_scrolls_to_hidden_slot(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("long_sequence.xml")
    select_logical_input(ui, "Trigger")
    top_level = find_action_list(ui, "children")
    initial_order = get_action_order(ui, top_level)
    sequence_list = ui.find_one_where(
        lambda item: item.inherits("QQuickListView") and item.isAncestorOf(top_level),
        "listing the action sequences",
    )

    handle = drag_to_position_without_release(
        ui, find_description(ui, "1"), top_level, position=2
    )
    end_slot = ui.find_item(f"dropIndicator_{len(initial_order)}", top_level)
    assert (
        end_slot.mapToItem(sequence_list, QtCore.QPointF()).y() > sequence_list.height()
    )

    # Has to be within _scrollZone of InputConfiguration.qml. Once scrolled to the end,
    # the last slot is above the new sequence divider.
    divider = find_new_sequence_divider(ui, 0)
    ui.drag_to(
        sequence_list,
        QtCore.QPointF(
            handle.mapToItem(sequence_list, QtCore.QPointF()).x(),
            sequence_list.height() - divider.height(),
        ),
    )
    ui.wait_until(lambda: bool(end_slot.property("isOpen")))
    ui.release()

    ui.wait_for_value(
        lambda: get_action_order(ui, find_action_list(ui, "children")),
        [*initial_order[1:], "1"],
    )
