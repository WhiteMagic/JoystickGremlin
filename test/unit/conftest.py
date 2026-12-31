# SPDX-License-Identifier: GPL-3.0-only

import pathlib
from collections.abc import (
    Callable,
    Iterator,
)
from xml.etree import ElementTree

import pytest

import dill
import gremlin.config_registry
import gremlin.device_initialization
import gremlin.input_cache

# Import creates required user profile directory.
import joystick_gremlin  # noqa: F401
from gremlin import shared_state
from gremlin.base_classes import AbstractActionData
from gremlin.profile import (
    InputItem,
    Library,
    Profile,
)
from gremlin.sendinput import MouseMotionManager
from gremlin.signal import signal
from gremlin.ui.input_item_notifier import InputItemNotifier
from gremlin.ui.profile import InputItemModel
from test.fake_devices import (
    make_fake_device,
    patch_devices,
)

pytest.register_assert_rewrite("test.unit.helpers")


@pytest.fixture(scope="package", autouse=True)
def register_config_options() -> None:
    gremlin.config_registry.register_config_options()


@pytest.fixture(scope="package", autouse=True)
def joystick_init() -> Iterator[None]:
    dill.DILL.init()
    devices = [make_fake_device(is_virtual=False), make_fake_device(is_virtual=True)]
    with patch_devices(devices):
        gremlin.device_initialization.joystick_devices_initialization()
        # Cache entries are created on first access, which needs the mocks above.
        for device in devices:
            gremlin.input_cache.Joystick()[device.device_guid.uuid]
        # Device change callbacks re-run initialization, which must see the stubs too.
        yield


@pytest.fixture(scope="package")
def xml_dir(test_root_dir: pathlib.Path) -> pathlib.Path:
    """Returns the path for the directory with XML files for unit tests."""
    return test_root_dir / "unit" / "xml"


@pytest.fixture
def current_profile(monkeypatch: pytest.MonkeyPatch) -> Profile:
    """Returns an empty profile, which is the current one during the test."""
    profile = Profile()
    monkeypatch.setattr(shared_state, "current_profile", profile)
    return profile


@pytest.fixture
def load_profile(
    xml_dir: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[str], Profile]]:
    """Returns a function loading a profile file from the XML directory.

    The loaded profile is the current one until the test ends.
    """

    def load(file_name: str) -> Profile:
        profile = Profile()
        # Has to be set first, as Change Mode actions read it when created.
        monkeypatch.setattr(shared_state, "current_profile", profile)
        profile.from_xml(xml_dir / file_name)
        return profile

    # Keeps pending changes of one test's profile from reaching the next test.
    InputItemNotifier().flush()
    yield load
    InputItemNotifier().flush()


@pytest.fixture
def save_and_reload_profile(tmp_path: pathlib.Path) -> Callable[[Profile], Profile]:
    """Returns a function saving a profile and returning what loading it gives."""

    def save_and_reload(profile: Profile) -> Profile:
        path = tmp_path / "saved_profile.xml"
        profile.to_xml(path)
        reloaded = Profile()
        reloaded.from_xml(path)
        return reloaded

    return save_and_reload


@pytest.fixture
def load_action(xml_dir: pathlib.Path) -> Callable[[str, AbstractActionData], None]:
    """Returns a function filling an action from a file holding a single action."""

    def load(file_name: str, action: AbstractActionData) -> None:
        action.from_xml(ElementTree.parse(xml_dir / file_name).getroot(), Library())

    return load


@pytest.fixture
def create_input_item_model() -> Iterator[Callable[[InputItem], InputItemModel]]:
    """Returns a factory for input item models, disposed when the test ends."""
    models: list[InputItemModel] = []

    def create(input_item: InputItem) -> InputItemModel:
        models.append(InputItemModel(input_item))
        return models[-1]

    yield create
    for model in models:
        model.dispose()


@pytest.fixture
def notified_input_items() -> Iterator[list[InputItem]]:
    """Collects the input items inputItemChanged is emitted for."""
    InputItemNotifier().flush()
    input_items: list[InputItem] = []
    signal.inputItemChanged.connect(input_items.append)
    yield input_items
    signal.inputItemChanged.disconnect(input_items.append)
    InputItemNotifier().flush()


@pytest.fixture
def mouse_motion_manager() -> Iterator[MouseMotionManager]:
    """Returns the motion manager without contributions of other tests."""
    manager = MouseMotionManager()
    manager.reset()
    yield manager
    manager.reset()
