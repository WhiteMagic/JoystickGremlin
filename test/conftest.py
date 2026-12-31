# SPDX-License-Identifier: GPL-3.0-only

import pathlib
from collections.abc import (
    Callable,
    Generator,
)

import pytest
import shiboken6
from PySide6 import QtCore

# Has to come before all other Gremlin imports.
import test.redirect_user_profile  # noqa: F401  # isort: skip

import gremlin.event_handler
import gremlin.ui.backend
import joystick_gremlin
from gremlin.config import Configuration
from gremlin.logical_device import LogicalDevice


@pytest.fixture(scope="session")
def qapp_cls() -> type[joystick_gremlin.JoystickGremlinApp]:
    return joystick_gremlin.JoystickGremlinApp


@pytest.fixture(scope="session", autouse=True)
def _terminate_event_listener_and_monitor(
    request: pytest.FixtureRequest,
) -> None:
    """Terminates session-wide singletons once, after the entire run."""

    # EventListener/Backend set up their DILL callback and process-monitor
    # thread once per session with nothing to restart them; must not
    # terminate them mid-session, only here. Skip ones this session never
    # created.
    def _finalize() -> None:
        if gremlin.event_handler.EventListener.instance is not None:
            gremlin.event_handler.EventListener.instance.terminate()
        if gremlin.ui.backend.Backend.instance is not None:
            gremlin.ui.backend.Backend.instance.process_monitor.stop()
            app = QtCore.QCoreApplication.instance()
            if isinstance(app, joystick_gremlin.JoystickGremlinApp):
                # Ensure proper cleanup of Qt bindings.
                shiboken6.delete(app.engine)

    request.addfinalizer(_finalize)


@pytest.fixture(scope="session")
def test_root_dir() -> pathlib.Path:
    return pathlib.Path(__file__).parent


@pytest.fixture
def reset_logical() -> Generator[None]:
    """Removes all inputs of the logical device before and after the test."""
    LogicalDevice().reset()
    yield
    LogicalDevice().reset()


@pytest.fixture
def set_config_option() -> Generator[Callable[[str, str, str, object], None]]:
    """Returns a function setting an option, whose value is restored after the test."""
    config = Configuration()
    original_values: dict[tuple[str, str, str], object] = {}

    def set_option(section: str, group: str, name: str, value: object) -> None:
        key = (section, group, name)
        original_values.setdefault(key, config.value(*key))
        config.set(*key, value)

    yield set_option

    for key, value in original_values.items():
        config.set(*key, value)
