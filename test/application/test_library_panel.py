# SPDX-License-Identifier: GPL-3.0-only

import pathlib
from collections.abc import Callable

from PySide6 import QtQuick

from gremlin.base_classes import AbstractActionData
from gremlin.logical_device import LogicalDevice
from gremlin.ui.backend import Backend
from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    add_and_select_logical_input,
    add_logical_input_with_action,
    drag_library_entry,
    drag_library_entry_to_empty_input,
    drag_library_entry_to_new_sequence_divider,
    expand_library_row,
    find_action,
    find_action_list,
    find_library_row,
    find_new_sequence_divider,
    find_rebuilt_action,
    get_action_order,
    open_library_panel,
    release_library_entry,
    save_and_reload,
    select_logical_input,
)

# Rows of library_panel.xml with only Not Assigned expanded.
_NOT_ASSIGNED_EXPANDED = {
    "Logical Device - Trigger - Default": False,
    "Not Assigned": True,
    "Boost · Keyboard": False,
    "Landing gear": False,
    "Lights": False,
}


def _get_expanded_states(ui: UiDriver, panel: QtQuick.QQuickItem) -> dict[str, bool]:
    return {
        row.property("label"): row.property("expanded")
        for row in ui.find_where(lambda item: item.objectName() == "libraryRow", panel)
    }


def _get_sequences(label: str) -> list[list[AbstractActionData]]:
    """Returns the top-level actions of each sequence of the logical input."""
    logical_input = LogicalDevice()[label]
    input_item = Backend().profile.get_input_item(
        device_guid=LogicalDevice.device_guid,
        input_type=logical_input.type,
        input_id=logical_input.id,
        mode="Default",
    )
    assert input_item is not None
    return [
        root_action.get_actions("children")[0]
        for root_action in input_item.action_sequences
    ]


def _is_shown_as_rejected(ui: UiDriver, insertion_mode: str) -> bool:
    """Returns whether the open drop slot shows the mode's half as rejected."""
    return bool(
        ui.find_where(
            lambda item: item.property("name") == "not-allowed",
            ui.find_item(f"libraryDropHalf_{insertion_mode}"),
        )
    )


def test_delete_not_assigned_action_keeps_collapse_state(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with open_library_panel(ui) as panel:
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel),
            {"Logical Device - Trigger - Default": False, "Not Assigned": False},
        )
        expand_library_row(ui, panel, "Not Assigned")
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel), _NOT_ASSIGNED_EXPANDED
        )
        row = find_library_row(ui, panel, "Lights")
        ui.hover(row)
        ui.click(ui.find_item("libraryDeleteButton", row))

        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel),
            {
                "Logical Device - Trigger - Default": False,
                "Not Assigned": True,
                "Landing gear": False,
                "Boost · Keyboard": False,
            },
        )


def test_library_filter_hides_unmatched_rows_on_typing(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_filter.xml")

    with open_library_panel(ui) as panel:
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel).keys(),
            {"Weapons", "Utility", "Not Assigned"},
        )

        ui.type_text(ui.find_item("libraryFilterField", panel), "fire")

        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel).keys(),
            {"Weapons", "Fire", "Not Assigned"},
        )


def test_library_panel_drops_unconfigured_action_on_save(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, "Not Assigned")
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel), _NOT_ASSIGNED_EXPANDED
        )

        ui.click(ui.find_item("saveProfileButton"))

        # Waiting for the remaining rows rules out the gap while the tree rebuilds.
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel).keys(),
            {
                "Logical Device - Trigger - Default",
                "Not Assigned",
                "Landing gear",
                "Lights",
            },
        )


def test_expanded_sequence_stays_expanded_after_edit(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with open_library_panel(ui) as panel:
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel),
            {"Logical Device - Trigger - Default": False, "Not Assigned": False},
        )
        expand_library_row(ui, panel, "Logical Device - Trigger - Default")

    # Adding while the panel is closed, reopening re-inserts the changed rows.
    add_action(ui, "Map to Keyboard")

    with open_library_panel(ui) as panel:
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel),
            {
                "Logical Device - Trigger - Default": True,
                "Fire": False,
                "Map to Keyboard · Keyboard": False,
                "Not Assigned": False,
            },
        )


def test_clearing_library_filter_restores_collapse_state(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, "Not Assigned")
        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel), _NOT_ASSIGNED_EXPANDED
        )

        # Hides Boost, so clearing the filter re-creates its row.
        ui.type_text(ui.find_item("libraryFilterField", panel), "i")
        # A filter expands every row, so this shows the filter has applied.
        ui.wait_until(
            lambda: _get_expanded_states(ui, panel).get(
                "Logical Device - Trigger - Default", False
            )
        )
        ui.click(ui.find_item("libraryClearFilterButton", panel))

        ui.wait_for_value(
            lambda: _get_expanded_states(ui, panel), _NOT_ASSIGNED_EXPANDED
        )


def test_dropping_on_link_slot_links_action(
    ui: UiDriver, load_profile: Callable[[str], None], tmp_path: pathlib.Path
) -> None:
    load_profile("library_filter.xml")
    select_logical_input(ui, "Pinky")

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, "Weapons")
        drag_library_entry(
            ui,
            find_library_row(ui, panel, "Fire"),
            find_action_list(ui, "children"),
            position=0,
            insertion_mode="link",
        )
        release_library_entry(ui)
    save_and_reload(ui, tmp_path / "library_filter.xml")

    ((fire,),) = _get_sequences("Trigger")
    ((linked, lights),) = _get_sequences("Pinky")
    assert linked.id == fire.id
    assert lights.action_label == "Lights"


def test_dropping_on_copy_slot_copies_action(
    ui: UiDriver, load_profile: Callable[[str], None], tmp_path: pathlib.Path
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, "Not Assigned")
        drag_library_entry(
            ui,
            find_library_row(ui, panel, "Landing gear"),
            find_action_list(ui, "children"),
            position=0,
            insertion_mode="copy",
        )
        release_library_entry(ui)
    save_and_reload(ui, tmp_path / "library_panel.xml")

    ((copied, _fire),) = _get_sequences("Trigger")
    (copied_child,) = copied.get_actions()[0]
    (original,) = Backend().profile.library.actions_by_predicate(
        lambda action: action.action_label == "Landing gear" and action is not copied
    )
    (original_child,) = original.get_actions()[0]
    assert copied.action_label == "Landing gear"
    assert copied_child.action_label == "Gear"
    assert copied.id != original.id
    assert copied_child.id != original_child.id


def test_slot_rejects_action_of_incompatible_type(
    ui: UiDriver, empty_profile: pathlib.Path
) -> None:
    label, _ = add_logical_input_with_action(ui, "Axis", "Response Curve")
    virtual_button = add_action(ui, "Virtual Button")

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, f"Logical Device - {label} - Default")
        drag_library_entry(
            ui,
            find_library_row(ui, panel, "Response Curve"),
            find_action_list(ui, "children", virtual_button),
            position=0,
            insertion_mode="link",
        )
        ui.find_item("libraryDropRejected", virtual_button)
        release_library_entry(ui)

    assert get_action_order(ui, find_action_list(ui, "children")) == [
        "Response Curve",
        "Virtual Button",
    ]
    ((_, virtual_button_data),) = _get_sequences(label)
    assert virtual_button_data.get_actions()[0] == []


def test_action_can_be_copied_but_not_linked_into_itself(
    ui: UiDriver, empty_profile: pathlib.Path
) -> None:
    label, _ = add_logical_input_with_action(ui, "Button", "Tempo")
    ((tempo,),) = _get_sequences(label)

    def drop_tempo_into_itself(panel: QtQuick.QQuickItem, insertion_mode: str) -> None:
        drag_library_entry(
            ui,
            find_library_row(ui, panel, "Tempo"),
            find_action_list(ui, "short", find_action(ui, "Tempo")),
            position=0,
            insertion_mode=insertion_mode,
        )
        assert _is_shown_as_rejected(ui, "link")
        assert not _is_shown_as_rejected(ui, "copy")
        release_library_entry(ui)

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, f"Logical Device - {label} - Default")

        drop_tempo_into_itself(panel, "link")
        assert tempo.get_actions()[0] == []

        drop_tempo_into_itself(panel, "copy")
        (copied,) = tempo.get_actions("short")[0]
        assert copied.tag == "tempo"
        assert copied.id != tempo.id
        assert copied.get_actions()[0] == []


def test_dropping_on_empty_input_creates_sequence(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_filter.xml")
    label = add_and_select_logical_input(ui, "Button")

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, "Weapons")
        drag_library_entry_to_empty_input(
            ui, find_library_row(ui, panel, "Fire"), insertion_mode="copy"
        )
        release_library_entry(ui)

    ((fire,),) = _get_sequences("Trigger")
    ((copied,),) = _get_sequences(label)
    assert copied.action_label == "Fire"
    assert copied.id != fire.id


def test_dropping_on_divider_creates_sequence_below_it(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_filter.xml")
    select_logical_input(ui, "Pinky")
    ui.click(find_new_sequence_divider(ui, 0))
    ui.wait_for_value(lambda: len(_get_sequences("Pinky")), 2)

    with open_library_panel(ui) as panel:
        expand_library_row(ui, panel, "Weapons")
        drag_library_entry_to_new_sequence_divider(
            ui,
            find_library_row(ui, panel, "Fire"),
            sequence_index=0,
            insertion_mode="copy",
        )
        release_library_entry(ui)

    ((fire,),) = _get_sequences("Trigger")
    ((lights,), (copied,), last) = _get_sequences("Pinky")
    assert lights.action_label == "Lights"
    assert copied.action_label == "Fire"
    assert copied.id != fire.id
    assert last == []


def test_unlinking_action_sequence_keeps_its_other_uses(
    ui: UiDriver, load_profile: Callable[[str], None], tmp_path: pathlib.Path
) -> None:
    load_profile("linked_sequences.xml")
    select_logical_input(ui, "Pinky")
    tempo = find_action(ui, "Tempo")
    linked_group = find_action(ui, "Root", find_action_list(ui, "short", tempo))

    ui.click(ui.find_item("unlinkButton", linked_group))

    tempo = find_rebuilt_action(ui, "Tempo", tempo)
    assert get_action_order(ui, find_action_list(ui, "short", tempo)) == []
    assert get_action_order(ui, find_action_list(ui, "long", tempo)) == ["Root"]
    save_and_reload(ui, tmp_path / "linked_sequences.xml")
    ((tempo_data,),) = _get_sequences("Pinky")
    ((fire,),) = _get_sequences("Trigger")
    (linked_root,) = tempo_data.get_actions("long")[0]
    assert tempo_data.get_actions("short")[0] == []
    assert linked_root.get_actions()[0] == [fire]
