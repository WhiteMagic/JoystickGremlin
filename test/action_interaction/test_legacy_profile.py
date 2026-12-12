# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

import gremlin.ui.backend
import joystick_gremlin
from gremlin import mode_manager, profile_converter
from gremlin.signal import signal
from test.action_interaction.conftest import JoystickGremlinBot

_R13_PROFILE = Path(__file__).parents[1] / "unit" / "xml" / "R13-profile.xml"


@pytest.fixture(autouse=True)
def _no_conversion_dialogs(
    jgbot: JoystickGremlinBot, qapp: joystick_gremlin.JoystickGremlinApp
) -> Iterator[None]:
    """Keeps the modal conversion dialogs from opening during the tests."""
    qapp.main_window.setProperty("showDialogs", False)
    yield
    qapp.main_window.setProperty("showDialogs", True)


@pytest.fixture
def r13_profile(tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "R13-profile.xml"
    shutil.copyfile(_R13_PROFILE, path)
    yield path
    # Do not leave the converted profile or its modes around for other tests.
    gremlin.ui.backend.Backend().newProfile()
    mode_manager.ModeManager().reset()


def _assert_conversion_notification(
    args: list[str] | None, src: Path, dst: Path
) -> None:
    assert args is not None
    title, message = args
    assert title == "Profile converted"
    assert str(src) in message
    assert str(dst) in message


def test_load_asks_before_converting(
    jgbot: JoystickGremlinBot, r13_profile: Path
) -> None:
    backend = gremlin.ui.backend.Backend()
    converted = profile_converter.converted_path(r13_profile)

    with jgbot.qtbot.waitSignal(backend.legacyProfileDetected) as blocker:
        backend.loadProfile(str(r13_profile))
    assert blocker.args == [str(r13_profile)]
    assert not converted.exists()

    original = r13_profile.read_bytes()
    with jgbot.qtbot.waitSignal(signal.showNotification) as blocker:
        backend.convertLegacyProfile(str(r13_profile))
    _assert_conversion_notification(blocker.args, r13_profile, converted)
    assert converted.is_file()
    assert profile_converter.report_path(
        profile_converter.converted_path(r13_profile)
    ).is_file()
    assert r13_profile.read_bytes() == original
    assert Path(backend.profile.fpath) == converted
    assert backend.profile.modes.mode_exists("BSB")

    # An up to date conversion is reused without asking again.
    with jgbot.qtbot.assertNotEmitted(backend.legacyProfileDetected):
        backend.loadProfile(str(r13_profile))
    assert Path(backend.profile.fpath) == converted


def test_unattended_load_converts(jgbot: JoystickGremlinBot, r13_profile: Path) -> None:
    backend = gremlin.ui.backend.Backend()

    converted = profile_converter.converted_path(r13_profile)

    with (
        jgbot.qtbot.assertNotEmitted(backend.legacyProfileDetected),
        jgbot.qtbot.waitSignal(signal.showNotification) as blocker,
    ):
        backend.load_profile_unattended(str(r13_profile))
    _assert_conversion_notification(blocker.args, r13_profile, converted)
    assert converted.is_file()
    assert Path(backend.profile.fpath) == converted
