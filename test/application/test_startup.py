# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import argparse
import pathlib
from collections.abc import Generator

import pytest

import gremlin.ui.backend
import joystick_gremlin
from gremlin.config import Configuration

AUTO_ACTIVATE_KEY = ("global", "behavior", "auto-activate-on-start")


@pytest.fixture
def auto_activate(backend: gremlin.ui.backend.Backend) -> Generator[None]:
    config = Configuration()
    config.set(*AUTO_ACTIVATE_KEY, True)
    yield
    config.set(*AUTO_ACTIVATE_KEY, False)
    backend.activate_gremlin(False)


def test_auto_activate_runs_last_profile(
    qapp: joystick_gremlin.JoystickGremlinApp,
    backend: gremlin.ui.backend.Backend,
    empty_profile: pathlib.Path,
    auto_activate: None,
) -> None:
    # Saving recorded the profile as the last used one, start without it loaded.
    backend.newProfile()

    qapp.process_cmd_args(argparse.Namespace(profile=None, enable=False))

    assert backend.gremlinActive
    assert pathlib.Path(backend.profilePath()) == empty_profile
