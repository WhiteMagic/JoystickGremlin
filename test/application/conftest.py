# SPDX-License-Identifier: GPL-3.0-only

import pathlib
import shutil
from collections.abc import (
    Callable,
    Generator,
)
from unittest import mock

import pytest
import pytestqt.qtbot
from PySide6 import (
    QtCore,
    QtGui,
    QtWidgets,
)

import dill
import gremlin.device_initialization
import gremlin.event_handler
import gremlin.keyboard
import gremlin.macro
import gremlin.sendinput
import gremlin.ui.backend
import gremlin.util
from action_plugins.map_to_vjoy import MapToVjoyData
from gremlin import windows_event_hook
from gremlin.audio_player import AudioPlayer
from gremlin.tts import TTSManager
from test.application.fakes import (
    STICK,
    THROTTLE,
    KeyboardInjector,
    MouseInjector,
    Outputs,
    PhysicalInjector,
)
from test.application.ui_driver import UiDriver
from test.fake_devices import (
    make_fake_device,
    patch_devices,
)
from test.logical_injector import LogicalInjector
from vjoy import vjoy


@pytest.fixture(scope="session")
def stub_input_hooks() -> Generator[None]:
    """Keeps the user's real keys and mouse buttons out of the event listener."""
    with (
        mock.patch.object(windows_event_hook.KeyboardHook, "start"),
        mock.patch.object(windows_event_hook.MouseHook, "start"),
    ):
        yield


@pytest.fixture(scope="session")
def stub_update_check() -> Generator[None]:
    """Keeps the version check off the network."""
    with mock.patch.object(gremlin.util, "latest_gremlin_version", return_value=None):
        yield


@pytest.fixture(scope="session")
def stub_vjoy_plugin_check() -> Generator[None]:
    """Registers Map to vJoy at startup, before fake_devices adds its vJoy device."""
    with mock.patch.object(MapToVjoyData, "can_create", return_value=True):
        yield


@pytest.fixture(scope="session")
def qapp_args(
    pytestconfig: pytest.Config,
    stub_input_hooks: None,
    stub_update_check: None,
    stub_vjoy_plugin_check: None,
) -> list[str]:
    """Configures the qapp fixture to run in offscreen mode."""
    return [pytestconfig.getini("qt_qapp_name"), "-platform", "offscreen"]


@pytest.fixture(scope="package", autouse=True)
def fake_devices(qapp: QtWidgets.QApplication) -> Generator[None]:
    """Exposes a fixed set of fake devices, one vJoy and two physical."""
    with (
        # Keeps real devices from sending input.
        mock.patch.object(dill.DILL, "input_event_handler", lambda *_: None),
        mock.patch.object(dill.DILL, "device_change_handler", lambda *_: None),
        patch_devices([make_fake_device(is_virtual=True), STICK, THROTTLE]),
    ):
        gremlin.device_initialization.joystick_devices_initialization()
        # Loads the calibration of the physical axes.
        gremlin.event_handler.EventListener()._init_joysticks()
        yield
    gremlin.device_initialization.joystick_devices_initialization()


@pytest.fixture(scope="package", autouse=True)
def package_outputs() -> Generator[Outputs]:
    """Mock several 'physical' outputs."""
    with (
        mock.patch.object(gremlin.macro, "send_key_down") as key_down,
        mock.patch.object(gremlin.macro, "send_key_up") as key_up,
        mock.patch.object(gremlin.keyboard, "send_key_down", key_down),
        mock.patch.object(gremlin.keyboard, "send_key_up", key_up),
        mock.patch.object(gremlin.sendinput, "_send_input") as send_input,
        mock.patch.multiple(
            AudioPlayer, start=mock.DEFAULT, stop=mock.DEFAULT, enqueue=mock.DEFAULT
        ) as audio,
        mock.patch.multiple(
            TTSManager, start=mock.DEFAULT, stop=mock.DEFAULT, enqueue=mock.DEFAULT
        ) as tts,
        mock.patch.object(QtCore.QProcess, "startDetached") as start_detached,
    ):
        outputs = Outputs(
            key_down=key_down,
            key_up=key_up,
            send_input=send_input,
            audio=audio,
            tts=tts,
            start_detached=start_detached,
        )
        with mock.patch.object(
            vjoy.VJoyProxy,
            "__getitem__",
            lambda _proxy, vjoy_id: outputs.vjoy[vjoy_id],
        ):
            yield outputs


@pytest.fixture
def outputs(package_outputs: Outputs) -> Outputs:
    package_outputs.reset()
    return package_outputs


@pytest.fixture
def backend() -> gremlin.ui.backend.Backend:
    return gremlin.ui.backend.Backend()


@pytest.fixture
def ui(
    qtbot: pytestqt.qtbot.QtBot, qapp: QtWidgets.QApplication
) -> Generator[UiDriver]:
    # qapp_args only applies when this folder creates the session's app.
    assert QtGui.QGuiApplication.platformName() == "offscreen", (
        "Run test/application in its own pytest session"
    )
    main_window = qapp.main_window
    main_window.showNormal()
    main_window.raise_()
    main_window.requestActivate()
    qtbot.waitExposed(main_window)
    # Ensure the main window is active as others key events don't reach it.
    qtbot.waitActive(main_window)
    driver = UiDriver(qtbot)
    yield driver
    # Ensure failures properly tear down everything.
    driver.reset(main_window)


@pytest.fixture
def empty_profile(
    backend: gremlin.ui.backend.Backend, tmp_path: pathlib.Path
) -> Generator[pathlib.Path]:
    """Starts from an empty profile that already has a file to save into."""
    path = tmp_path / "profile.xml"
    backend.newProfile()
    backend.saveProfile(str(path))
    yield path
    backend.newProfile()


@pytest.fixture(scope="session")
def profile_dir() -> pathlib.Path:
    return pathlib.Path(__file__).parent / "profiles"


@pytest.fixture
def load_profile(
    backend: gremlin.ui.backend.Backend,
    profile_dir: pathlib.Path,
    tmp_path: pathlib.Path,
) -> Generator[Callable[[str], None]]:
    """Loads a copy of a stored profile, so saving leaves the stored file untouched."""

    def load(name: str) -> None:
        path = tmp_path / name
        shutil.copy(profile_dir / name, path)
        backend.loadProfile(str(path))

    yield load
    backend.newProfile()


@pytest.fixture
def inject_logical() -> LogicalInjector:
    return LogicalInjector()


@pytest.fixture
def inject_physical() -> PhysicalInjector:
    return PhysicalInjector()


@pytest.fixture
def inject_keyboard() -> KeyboardInjector:
    return KeyboardInjector()


@pytest.fixture
def inject_mouse() -> MouseInjector:
    return MouseInjector()
