# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import Callable
from pathlib import Path

from gremlin.code_runner import resolve_start_mode
from gremlin.profile import Profile


def test_settings_modifications_roundtrip(
    save_and_reload_profile: Callable[[Profile], Profile],
) -> None:
    p = Profile()
    p.settings.startup_mode = "Default"
    p.settings.macro_default_delay = 0.1
    p.settings.vjoy_as_input = {1: True, 2: False}
    p.settings.set_initial_vjoy_axis_value(1, 0, 0.25)
    p.settings.set_initial_vjoy_axis_value(1, 1, -0.5)
    p.settings.set_initial_vjoy_axis_value(2, 0, 1.0)

    p2 = save_and_reload_profile(p)
    assert p2.settings.startup_mode == "Default"
    assert p2.settings.macro_default_delay == 0.1
    assert p2.settings.vjoy_as_input.get(1) is True
    assert 2 not in p2.settings.vjoy_as_input
    assert p2.settings.get_initial_vjoy_axis_value(1, 0) == 0.25
    assert p2.settings.get_initial_vjoy_axis_value(1, 1) == -0.5
    assert p2.settings.get_initial_vjoy_axis_value(2, 0) == 1.0


def test_vjoy_initial_values_container_behavior() -> None:
    p = Profile()

    assert p.settings.get_initial_vjoy_axis_value(3, 5) == 0.0

    p.settings.set_initial_vjoy_axis_value(3, 5, 0.75)
    assert p.settings.get_initial_vjoy_axis_value(3, 5) == 0.75

    p.settings.set_initial_vjoy_axis_value(3, 5, -0.25)
    assert p.settings.get_initial_vjoy_axis_value(3, 5) == -0.25


def test_startup_mode_follows_rename() -> None:
    p = Profile()
    p.modes.add_mode("Flight")
    p.settings.startup_mode = "Flight"

    p.modes.rename_mode("Flight", "Cruise")
    assert p.settings.startup_mode == "Cruise"


def test_startup_mode_reset_on_delete() -> None:
    p = Profile()
    p.modes.add_mode("Flight")
    p.settings.startup_mode = "Flight"

    p.modes.delete_mode("Flight")
    assert p.settings.startup_mode == "Use Heuristic"


def _create_profile_with_modes() -> Profile:
    p = Profile()
    p.modes.add_mode("Alpha")
    p.modes.add_mode("Bravo")
    p.fpath = Path("C:/profiles/test.xml")
    return p


def test_resolve_start_mode_explicit() -> None:
    p = _create_profile_with_modes()
    p.settings.startup_mode = "Bravo"
    assert resolve_start_mode(p) == "Bravo"


def test_resolve_start_mode_heuristic(
    set_config_option: Callable[[str, str, str, object], None],
) -> None:
    p = _create_profile_with_modes()
    p.settings.startup_mode = "Use Heuristic"
    set_config_option(
        "global", "internal", "last-mode-per-profile", {str(p.fpath): "Bravo"}
    )
    assert resolve_start_mode(p) == "Alpha"


def test_resolve_start_mode_last_active(
    set_config_option: Callable[[str, str, str, object], None],
) -> None:
    p = _create_profile_with_modes()
    p.settings.startup_mode = "Last Active"
    set_config_option(
        "global", "internal", "last-mode-per-profile", {str(p.fpath): "Bravo"}
    )
    assert resolve_start_mode(p) == "Bravo"


def test_resolve_start_mode_last_active_fallbacks(
    set_config_option: Callable[[str, str, str, object], None],
) -> None:
    p = _create_profile_with_modes()
    p.settings.startup_mode = "Last Active"
    set_config_option("global", "internal", "last-mode-per-profile", {})
    assert resolve_start_mode(p) == "Alpha"

    set_config_option(
        "global", "internal", "last-mode-per-profile", {str(p.fpath): "Deleted"}
    )
    assert resolve_start_mode(p) == "Alpha"

    set_config_option("global", "internal", "last-mode-per-profile", {"None": "Bravo"})
    p.fpath = None
    assert resolve_start_mode(p) == "Alpha"


def test_load_profile_settings_from_existing_xml(
    load_profile: Callable[[str], Profile],
) -> None:
    p = load_profile("profile_realistic.xml")

    assert p.settings.startup_mode == "Default"
