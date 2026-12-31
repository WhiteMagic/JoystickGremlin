# SPDX-License-Identifier: GPL-3.0-only

import pathlib
import uuid
from collections.abc import Callable

import pytest

from gremlin.config import Configuration
from gremlin.error import GremlinError
from gremlin.mode_manager import (
    Mode,
    ModeManager,
)
from gremlin.profile import (
    ModeHierarchy,
    Profile,
)


class TestModeHierarchy:
    def test_ctor(self) -> None:
        p = Profile()
        mh = ModeHierarchy(p)

        assert mh.first_mode == "Default"
        assert mh.mode_names() == ["Default"]
        assert mh.mode_list()[0].value == "Default"
        assert mh.valid_parents("Default") == []
        assert mh.find_mode("Default") == mh.mode_list()[0]
        with pytest.raises(GremlinError):
            mh.find_mode("not there")

    def test_add(self) -> None:
        p = Profile()
        mh = ModeHierarchy(p)

        mh.add_mode("Second")
        mh.add_mode("Third")
        with pytest.raises(GremlinError):
            mh.add_mode("Second")

        assert set(mh.mode_names()) == {"Default", "Second", "Third"}
        assert mh.find_mode("Second").value == "Second"
        with pytest.raises(GremlinError):
            mh.find_mode("not there")

        assert mh.mode_exists("Second")
        assert not mh.mode_exists("Other")

    def test_delete(self) -> None:
        p = Profile()
        mh = ModeHierarchy(p)

        mh.add_mode("Second")
        mh.add_mode("Third")
        assert set(mh.mode_names()) == {"Default", "Second", "Third"}

        mh.delete_mode("Second")
        assert set(mh.mode_names()) == {"Default", "Third"}

        mh.add_mode("Second")
        assert set(mh.mode_names()) == {"Default", "Second", "Third"}

    def test_delete_moves_all_children_to_grandparent(
        self, save_and_reload_profile: Callable[[Profile], Profile]
    ) -> None:
        p = Profile()
        for name in ["Top", "Middle", "First", "Second"]:
            p.modes.add_mode(name)
        p.modes.set_parent("Middle", "Top")
        p.modes.set_parent("First", "Middle")
        p.modes.set_parent("Second", "Middle")

        p.modes.delete_mode("Middle")

        reloaded = save_and_reload_profile(p)

        assert set(reloaded.modes.mode_names()) == {
            "Default",
            "Top",
            "First",
            "Second",
        }
        assert reloaded.modes.find_mode("First").parent.value == "Top"
        assert reloaded.modes.find_mode("Second").parent.value == "Top"

    def test_parents_survive_round_trip(
        self,
        load_profile: Callable[[str], Profile],
        save_and_reload_profile: Callable[[Profile], Profile],
    ) -> None:
        p = load_profile("profile_mode_hierarchy.xml")

        reloaded = save_and_reload_profile(p)

        assert {
            node.value: node.parent.value for node in reloaded.modes.mode_list()
        } == {
            "Default": "",
            "Child": "Default",
            "Separate": "",
            "Three": "",
            "Levels": "Three",
            "Deep": "Levels",
        }

    def test_valid_parents_excludes_self_and_descendants(self) -> None:
        p = Profile()
        for name in ["Top", "Middle", "Leaf", "Other"]:
            p.modes.add_mode(name)
        p.modes.set_parent("Middle", "Top")
        p.modes.set_parent("Leaf", "Middle")

        assert p.modes.valid_parents("Middle") == ["Default", "Other", "Top"]

    def test_rename(self) -> None:
        p = Profile()
        mh = ModeHierarchy(p)

        mh.add_mode("Second")
        mh.add_mode("Third")
        assert set(mh.mode_names()) == {"Default", "Second", "Third"}

        mh.rename_mode("Default", "Zeta")
        assert set(mh.mode_names()) == {"Zeta", "Second", "Third"}
        assert mh.first_mode == "Second"

    def test_first_mode_is_alphabetical_root(self) -> None:
        p = Profile()
        mh = ModeHierarchy(p)

        mh.add_mode("Charlie")
        mh.add_mode("Bravo")
        assert mh.first_mode == "Bravo"

        mh.add_mode("Alpha")
        mh.set_parent("Alpha", "Charlie")
        assert mh.first_mode == "Bravo"

    def test_parent(self) -> None:
        p = Profile()
        mh = ModeHierarchy(p)

        mh.add_mode("Second")
        mh.add_mode("Third")
        assert set(mh.mode_names()) == {"Default", "Second", "Third"}

        mh.set_parent("Default", "Second")
        assert mh.first_mode == "Second"
        assert mh.find_mode("Default").parent.value == "Second"
        assert mh.find_mode("Default").parent == mh.find_mode("Second")

    def test_complex_modifications(
        self, load_profile: Callable[[str], Profile]
    ) -> None:
        p = load_profile("profile_realistic.xml")
        mh = p.modes

        assert set(mh.mode_names()) == {"Default", "Second", "Child"}
        assert mh.find_mode("Child").parent == mh.find_mode("Default")

        child_input = p.inputs[uuid.UUID("684e9af0-03c4-11ef-8005-444553540000")][0]
        assert child_input.mode == "Child"
        assert len(p.inputs[uuid.UUID("684e9af0-03c4-11ef-8005-444553540000")]) == 3

        mh.rename_mode("Child", "Zeta")
        assert child_input.mode == "Zeta"

        mh.delete_mode("Zeta")
        assert len(p.inputs[uuid.UUID("684e9af0-03c4-11ef-8005-444553540000")]) == 2


class TestModeManager:
    def test_last_mode_skips_temporary(
        self,
        current_profile: Profile,
        set_config_option: Callable[[str, str, str, object], None],
    ) -> None:
        current_profile.fpath = pathlib.Path("C:/profiles/test.xml")

        set_config_option("global", "internal", "last-mode-per-profile", {})

        mm = ModeManager()
        mm.reset()
        mm.switch_to(Mode("A", mm.current.name))
        assert Configuration().value("global", "internal", "last-mode-per-profile") == {
            str(current_profile.fpath): "A"
        }

        mm.temporary(Mode("B", "A"))
        assert Configuration().value("global", "internal", "last-mode-per-profile") == {
            str(current_profile.fpath): "A"
        }

    def test_mode_changed_reports_previous_mode(self, current_profile: Profile) -> None:
        mm = ModeManager()
        mm.reset()
        changes: list[tuple[str, str]] = []

        def record(mode_name: str, previous_mode: str) -> None:
            changes.append((mode_name, previous_mode))

        mm.modeChanged.connect(record)
        try:
            mm.switch_to(Mode("A", "Default"))
            mm.switch_to(Mode("B", "A"))
            mm.previous()
            mm.unwind()
        finally:
            mm.modeChanged.disconnect(record)

        assert changes == [("A", "Default"), ("B", "A"), ("A", "B"), ("B", "A")]

    def test_cycling(
        self,
        current_profile: Profile,
        set_config_option: Callable[[str, str, str, object], None],
    ) -> None:
        mm = ModeManager()
        set_config_option("action", "change-mode", "resolution-mode", "Oldest")
        mm.reset()
        mm.switch_to(Mode("A", None))
        mm.switch_to(Mode("B", "A"))
        mm.switch_to(Mode("C", "B"))
        mm.switch_to(Mode("A", "C"))
        mm.switch_to(Mode("B", "A"))

        ml = mm._mode_stack
        assert ml[1].name == "A"
        assert ml[2].name == "B"

        set_config_option("action", "change-mode", "resolution-mode", "Newest")
        mm.reset()
        mm.switch_to(Mode("A", None))
        mm.switch_to(Mode("B", "A"))
        mm.switch_to(Mode("C", "B"))
        mm.switch_to(Mode("A", "C"))
        mm.switch_to(Mode("B", "A"))

        ml = mm._mode_stack
        assert ml[0].name == "C"
        assert ml[1].name == "A"
        assert ml[2].name == "B"

    def test_temporaries(
        self,
        current_profile: Profile,
        set_config_option: Callable[[str, str, str, object], None],
    ) -> None:
        mm = ModeManager()

        # Simple case with oldest mode retainment
        set_config_option("action", "change-mode", "resolution-mode", "Oldest")
        mm.reset()
        mm.switch_to(Mode("A", None))
        mm.switch_to(Mode("B", "A"))
        mm.switch_to(Mode("C", "B", True))
        mm.switch_to(Mode("D", "C", True))
        mm.switch_to(Mode("E", "D", True))
        mm.switch_to(Mode("C", "E", True))
        mm.switch_to(Mode("D", "C", True))

        ml = mm._mode_stack
        assert len(ml) == 5
        assert ml[1].name == "A"
        assert ml[2].name == "B"
        assert ml[3].name == "C"
        assert ml[4].name == "D"
        assert ml[3].is_temporary
        assert ml[4].is_temporary

        # Newest mode retainment with requirement to keep some older modes
        set_config_option("action", "change-mode", "resolution-mode", "Newest")
        mm.reset()
        mm.switch_to(Mode("A", None))
        mm.switch_to(Mode("B", "A"))
        mm.switch_to(Mode("C", "B", True))
        mm.switch_to(Mode("D", "C", True))
        mm.switch_to(Mode("E", "D", True))
        mm.switch_to(Mode("C", "E", True))
        mm.switch_to(Mode("D", "C", True))

        ml = mm._mode_stack
        assert len(ml) == 5
        assert ml[0].name == "B"
        assert ml[1].name == "C"
        assert ml[2].name == "E"
        assert ml[3].name == "C"
        assert ml[4].name == "D"
        assert ml[1].is_temporary
        assert ml[2].is_temporary
        assert ml[3].is_temporary
        assert ml[4].is_temporary
