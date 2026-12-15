# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

from collections.abc import Callable

from PySide6 import QtQuick

from test.application.ui_driver import UiDriver
from test.application.ui_interaction import (
    add_action,
    expand_library_row,
    find_library_row,
    library_panel,
    select_logical_input,
)


def _expanded_by_label(ui: UiDriver, panel: QtQuick.QQuickItem) -> dict[str, bool]:
    return {
        row.property("label"): row.property("expanded")
        for row in ui.find_where(lambda item: item.objectName() == "libraryRow", panel)
    }


def test_delete_not_assigned_action_keeps_collapse_state(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with library_panel(ui) as panel:
        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel)
                == {"Logical Device - Trigger - Default": False, "Not Assigned": False}
            )
        )
        expand_library_row(ui, panel, "Not Assigned")
        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel)
                == {
                    "Logical Device - Trigger - Default": False,
                    "Not Assigned": True,
                    "Boost · Keyboard": False,
                    "Landing gear": False,
                    "Lights": False,
                }
            )
        )
        row = find_library_row(ui, panel, "Lights")
        ui.hover(row)
        ui.click(ui.find_item("libraryDeleteButton", row))

        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel)
                == {
                    "Logical Device - Trigger - Default": False,
                    "Not Assigned": True,
                    "Landing gear": False,
                    "Boost · Keyboard": False,
                }
            )
        )


def test_library_filter_hides_unmatched_rows_on_typing(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_filter.xml")

    with library_panel(ui) as panel:
        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel).keys()
                == {"Weapons", "Utility", "Not Assigned"}
            )
        )

        ui.type_text(ui.find_item("libraryFilterField", panel), "fire")

        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel).keys()
                == {"Weapons", "Fire", "Not Assigned"}
            )
        )
        # The panel outlives the test, a filter left behind hides rows from later ones.
        ui.click(ui.find_item("libraryClearFilterButton", panel))


def test_library_panel_drops_unconfigured_action_on_save(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with library_panel(ui) as panel:
        expand_library_row(ui, panel, "Not Assigned")
        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel).keys()
                == {
                    "Logical Device - Trigger - Default",
                    "Not Assigned",
                    "Boost · Keyboard",
                    "Landing gear",
                    "Lights",
                }
            )
        )

        ui.click(ui.find_item("saveProfileButton"))

        # Waiting for the remaining rows rules out the gap while the tree rebuilds.
        ui.wait_until(
            lambda: (
                _expanded_by_label(ui, panel).keys()
                == {
                    "Logical Device - Trigger - Default",
                    "Not Assigned",
                    "Landing gear",
                    "Lights",
                }
            )
        )


def test_expanded_sequence_stays_expanded_after_edit(
    ui: UiDriver, load_profile: Callable[[str], None]
) -> None:
    load_profile("library_panel.xml")
    select_logical_input(ui, "Trigger")

    with library_panel(ui) as panel:
        ui.wait_for_value(
            lambda: _expanded_by_label(ui, panel),
            {"Logical Device - Trigger - Default": False, "Not Assigned": False},
        )
        expand_library_row(ui, panel, "Logical Device - Trigger - Default")

    # The open panel covers the input editor. Reopening re-inserts the changed rows.
    add_action(ui, "Map to Keyboard")

    with library_panel(ui) as panel:
        ui.wait_for_value(
            lambda: _expanded_by_label(ui, panel),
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

    with library_panel(ui) as panel:
        expand_library_row(ui, panel, "Not Assigned")
        collapse_state = {
            "Logical Device - Trigger - Default": False,
            "Not Assigned": True,
            "Boost · Keyboard": False,
            "Landing gear": False,
            "Lights": False,
        }
        ui.wait_for_value(lambda: _expanded_by_label(ui, panel), collapse_state)

        # Hides Boost, so clearing the filter re-creates its row.
        ui.type_text(ui.find_item("libraryFilterField", panel), "i")
        # A filter expands every row, so this shows the filter has applied.
        ui.wait_until(
            lambda: _expanded_by_label(ui, panel).get(
                "Logical Device - Trigger - Default", False
            )
        )
        ui.click(ui.find_item("libraryClearFilterButton", panel))

        ui.wait_for_value(lambda: _expanded_by_label(ui, panel), collapse_state)
