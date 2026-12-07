# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import dataclasses
import gc
import logging
import os
import sys
import uuid
from pathlib import Path
from xml.etree import ElementTree

from PySide6 import QtCore

import dill
import gremlin.ui.type_aliases as ta
from gremlin import (
    audio_player,
    code_runner,
    common,
    config,
    device_helpers,
    device_initialization,
    error,
    event_handler,
    mode_manager,
    process_monitor,
    profile,
    shared_state,
    types,
    util,
)
from gremlin.logical_device import LogicalDevice
from gremlin.signal import (
    display_error,
    signal,
)
from gremlin.ui.device import InputIdentifier
from gremlin.ui.profile import InputItemModel
from gremlin.ui.script import ScriptListModel
from gremlin.ui.util import (
    read_release_notes,
    to_local_path,
    updated_recent_profiles,
)

QML_IMPORT_NAME = "Gremlin.UI"
QML_IMPORT_MAJOR_VERSION = 1

_max_recent_profiles = 5


@dataclasses.dataclass(frozen=True)
class InputSelection:
    """Input selected on a device together with its index in the input list."""

    identifier: InputIdentifier
    index: int


def _is_legacy_profile(path: Path) -> bool:
    """Returns whether the given file is an R13 profile.

    Args:
        path: file path of the profile to check

    Returns:
        True if the file is an R13 profile, False otherwise
    """
    from gremlin import profile_converter

    try:
        version = profile_converter.profile_version(path)
    except (OSError, ElementTree.ParseError):
        # Loading reports missing or broken files.
        return False
    return version == profile_converter.LEGACY_VERSION


@ta.QmlElement
class UIState(QtCore.QObject):
    """Holds the state of the UI to simplify complex interactions.

    The various UI elements retrieve the state they should be in from this
    instance while being able to set state only via method calls.
    """

    deviceChanged = QtCore.Signal()
    inputChanged = QtCore.Signal()
    modeChanged = QtCore.Signal()
    tabChanged = QtCore.Signal()
    selectIndex = QtCore.Signal(int)

    _NO_SELECTION = InputSelection(InputIdentifier(), 0)

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._current_device = dill.UUID_Invalid
        self._selection_by_device: dict[uuid.UUID | None, InputSelection] = {}
        self._current_mode = "Default"
        self._current_tab = "physical"

        event_handler.EventListener().device_change_event.connect(self._device_change)
        signal.profileChanged.connect(self._device_change)
        signal.modeRenamed.connect(self._mode_renamed)
        signal.modesChanged.connect(self._modes_changed)

    @QtCore.Slot(str, str)
    def _mode_renamed(self, old_name: str, new_name: str) -> None:
        if old_name == self._current_mode:
            self.setCurrentMode(new_name)

    @QtCore.Slot()
    def _modes_changed(self) -> None:
        modes = shared_state.current_profile.modes
        if not modes.mode_exists(self._current_mode):
            self.setCurrentMode(modes.first_mode)

    @QtCore.Slot()
    def _device_change(self) -> None:
        # We only care about this in case we've selected a physical device
        if self._current_tab != "physical":
            return

        devices = device_initialization.physical_devices()
        selection_valid = False
        for dev in devices:
            if dev.device_guid.uuid == self._current_device:
                selection_valid = True
                break

        if not selection_valid:
            if len(devices) > 0:
                self.setCurrentDevice(str(devices[0].device_guid))
            else:
                self.setCurrentDevice(str(dill.UUID_Invalid))
                self.setCurrentTab("logical")

    @QtCore.Slot(str)
    def setCurrentDevice(self, device_name: str) -> None:
        device_uuid = uuid.UUID(device_name)
        if device_uuid != self._current_device:
            self._current_device = device_uuid
            self.deviceChanged.emit()
            self.inputChanged.emit()

    @QtCore.Slot(InputIdentifier, int)
    def setCurrentInput(self, input: InputIdentifier, index: int) -> None:
        # Takes ownership of the identifier.
        previous = self._selection_by_device.get(input.device_guid)
        if (
            previous is not None
            and previous.identifier == input
            and previous.index == index
        ):
            input.deleteLater()
        else:
            input.setParent(self)
            if previous is not None:
                previous.identifier.deleteLater()
            self._selection_by_device[input.device_guid] = InputSelection(input, index)
            self.inputChanged.emit()

    @QtCore.Slot(str)
    def setCurrentMode(self, mode_name: str) -> None:
        if mode_name != self._current_mode:
            self._current_mode = mode_name
            self.modeChanged.emit()
            self.inputChanged.emit()

    def reset_mode(self, mode_name: str) -> None:
        # Emits even if unchanged, as the profile's mode list may have changed.
        self._current_mode = mode_name
        self.modeChanged.emit()
        self.inputChanged.emit()

    @QtCore.Slot(str)
    def setCurrentTab(self, tab: str) -> None:
        if tab != self._current_tab:
            self._current_tab = tab
            self.tabChanged.emit()

    @QtCore.Property(str, notify=deviceChanged)
    def currentDevice(self) -> str:
        return str(self._current_device).upper()

    @QtCore.Property(InputIdentifier, notify=inputChanged)
    def currentInput(self) -> InputIdentifier:
        return self._current_selection().identifier

    @QtCore.Property(int, notify=inputChanged)
    def currentInputIndex(self) -> int:
        return self._current_selection().index

    @QtCore.Property(str, notify=modeChanged)
    def currentMode(self) -> str:
        return self._current_mode

    @QtCore.Property(str, notify=tabChanged)
    def currentTab(self) -> str:
        return self._current_tab

    def _current_selection(self) -> InputSelection:
        return self._selection_by_device.get(self._current_device, self._NO_SELECTION)

    def __str__(self) -> str:
        selection = self._current_selection()
        return (
            f"{self._current_device} {selection.identifier.input_id} "
            + f"{selection.index}  {self._current_tab}"
        )


@common.SingletonDecorator
class Backend(QtCore.QObject):
    """Allows interfacing between the QML frontend and the Python backend."""

    windowTitleChanged = QtCore.Signal()
    profileChanged = QtCore.Signal()
    recentProfilesChanged = QtCore.Signal()
    inputConfigurationChanged = QtCore.Signal()
    activityChanged = QtCore.Signal()
    propertyChanged = QtCore.Signal()
    uiChanged = QtCore.Signal()
    quitRequested = QtCore.Signal()
    legacyProfileDetected = QtCore.Signal(str)

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self.config = config.Configuration()
        self._show_release_notes = self._update_last_run_version()
        self.profile = profile.Profile()
        shared_state.current_profile = self.profile
        self._last_error = ""
        self.runner = code_runner.CodeRunner()
        self.ui_state = UIState(self)
        self.process_monitor = process_monitor.ProcessMonitor()
        self.process_monitor.start()

        self.joystick_change_monitor = device_helpers.JoystickInputSignificant()

        self._current_input_item_model: InputItemModel | None = None
        self._script_list_model = ScriptListModel(self.profile.scripts, self)

        # Hookup various mode change related callbacks
        mm = mode_manager.ModeManager()
        mm.modeChanged.connect(self._emit_change)
        self.profileChanged.connect(self._profile_change_handler)
        self.process_monitor.process_changed.connect(self._active_process_changed_cb)

        event_handler.EventHandler().is_active.connect(
            lambda: self.activityChanged.emit()
        )
        event_handler.EventListener().device_change_event.connect(self._device_change)
        event_handler.EventListener().joystick_event.connect(self._highlight_input)

        self.profileChanged.emit()

    @QtCore.Slot(types.Event)
    def _highlight_input(self, event: types.Event) -> None:
        if (
            not self.config.value("global", "behavior", "input-highlighting")
            or shared_state.suspend_input_highlighting()
        ):
            return

        current_input = self.ui_state.currentInput
        if (
            self.ui_state.currentTab == "physical"
            and current_input.device_guid == event.device_guid
            and self.joystick_change_monitor.should_process(event)
        ):
            new_input = InputIdentifier(
                event.device_guid, event.event_type, event.identifier
            )
            if current_input.linear_index != new_input.linear_index:
                signal.setInputIndex.emit(new_input.linear_index)

    @QtCore.Slot()
    def _profile_change_handler(self) -> None:
        # Update shared state before any other parts update.
        shared_state.current_profile = self.profile
        mode_manager.ModeManager().reset()
        self._script_list_model.set_script_manager(self.profile.scripts)

        # Emit signals for various parts of the system.
        self.windowTitleChanged.emit()
        signal.reloadUi.emit()
        signal.profileChanged.emit()
        self.ui_state.reset_mode(mode_manager.ModeManager().current.name)

    @QtCore.Slot()
    def _device_change(self) -> None:
        behavior = self.config.value("global", "behavior", "device-change-behavior")
        match behavior:
            case "Disable":
                self.activate_gremlin(False)
            case "Ignore":
                pass
            case "Reload":
                if self.gremlinActive:
                    self.activate_gremlin(False)
                    self.activate_gremlin(True)

    @QtCore.Slot()
    def _emit_change(self) -> None:
        """Emits the signal required for property changes to propagate."""
        self.propertyChanged.emit()

    @QtCore.Slot()
    def emitConfigChanged(self) -> None:
        signal.configChanged.emit()
        audio_player.AudioPlayer().refresh()

    def check_for_updates(self) -> None:
        if self.config.value("global", "general", "check-for-updates"):
            # Attempt to retrieve the latest version information, if this fails
            # silently abort.
            version_string = util.latest_gremlin_version()
            if version_string is None:
                return

            # Parse version strings into semantic versions and compare them. If
            # a newer version is available show a notification. Store the new
            # version so the user is only ever notified once.
            version = util.parse_version(version_string)
            last_version = util.parse_version(
                self.config.value("global", "internal", "last-known-version")
            )
            if last_version < version:
                version_string = ".".join(str(x) for x in version)
                signal.showNotification.emit(
                    "New version available",
                    f"A newer version of Joystick Gremlin, {version_string} "
                    f"is available.",
                )
                self.config.set(
                    "global", "internal", "last-known-version", version_string
                )

    def _update_last_run_version(self) -> bool:
        """Records the running version and reports if release notes are due.

        Returns:
            True if the release notes should be shown on startup.
        """
        current_version = util.get_code_version()
        show_notes = util.should_show_release_notes(
            self.config.value("global", "internal", "last-run-version"),
            current_version,
        )
        self.config.set("global", "internal", "last-run-version", current_version)
        return show_notes

    @QtCore.Property(bool, constant=True)
    def showReleaseNotesOnStartup(self) -> bool:
        return self._show_release_notes and read_release_notes().strip() != ""

    @QtCore.Slot(str)
    def _active_process_changed_cb(self, path: str) -> None:
        """Handles changes to the active process.

        If the profile auto-loading option is disabled nothing is done. Otherwise the
        profile associated with the newly active process is loaded and then activated.
        If no matching process is found the configured focus loss behavior is used.
        """
        if not self.config.value("profile", "automation", "enable-auto-loading"):
            return

        profile_path = config.get_profile_with_regex(path)
        # Found a valid profile to load.
        if profile_path:
            self._auto_load_profile(profile_path)
        # No valid profile specified for the new execuable.
        else:
            match self.config.value("profile", "automation", "focus-loss-behavior"):
                case "Deactivate":
                    self.activate_gremlin(False)
                case "Remain active":
                    pass
                case "Load default":
                    self._load_default_profile()

    def _load_default_profile(self) -> None:
        """Loads the default profile unless that would disrupt editing a profile."""
        default_path = config.get_default_profile()
        # Attempt to load the default profile if Gremlin is not the active process.
        if default_path and self.process_monitor.current_pid != os.getpid():
            if not os.path.isfile(default_path):
                logging.getLogger("system").warning(
                    f"Default profile '{default_path}' does not exist."
                )
            elif not self.profile.has_unsaved_changes():
                self._auto_load_profile(default_path)

    def _auto_load_profile(self, profile_path: str) -> None:
        """Ensures the given profile is loaded and active.

        These loads do not end up in the recent profiles list, as they were not loaded
        manually. R13 profiles are converted without asking.

        Args:
            profile_path: file path of the profile to load
        """
        local_path = to_local_path(profile_path)
        if not self._is_loaded_profile(local_path):
            self.activate_gremlin(False)
            self._load_profile_path(local_path, ask_to_convert=False, record_use=False)
        if not self.gremlinActive:
            self.activate_gremlin(True)

    @QtCore.Property(str, notify=propertyChanged)
    def gremlinVersion(self) -> str:
        """Returns the current version of Gremlin.

        Returns:
            The current version of Gremlin.
        """
        return util.get_code_release()

    @QtCore.Property(UIState, notify=uiChanged)
    def uiState(self) -> UIState:
        return self.ui_state

    @QtCore.Property(bool, notify=activityChanged)
    def gremlinPaused(self) -> bool:
        """Returns True if Gremlin is paused, False otherwise.

        Returns:
            True if Gremlin is paused, False otherwise.
        """
        return not event_handler.EventHandler().process_callbacks

    @QtCore.Property(bool, notify=activityChanged)
    def gremlinActive(self) -> bool:
        """Returns whether or not a Gremlin profile is active.

        Returns:
            True if a profile is active, False otherwise
        """
        return self.runner.is_running()

    @QtCore.Slot()
    def toggleActiveState(self) -> None:
        """Toggles Gremlin between active and inactive."""
        self.activate_gremlin(not self.runner.is_running())

    def activate_gremlin(self, activate: bool) -> None:
        """Sets the activity state of Gremlin.

        Args:
            activate: If True activates the profile, if False deactivates
                the profile if one is active
        """
        if activate:
            # Generate the code for the profile and run it
            shared_state.set_suspend_input_highlighting(True)
            self.runner.start(self.profile)
        else:
            # Stop running the code
            self.runner.stop()
            if self.config.value("global", "behavior", "input-highlighting"):
                shared_state.set_suspend_input_highlighting(False)
        self.activityChanged.emit()

    @QtCore.Slot(InputIdentifier, result=int)
    def getActionCount(self, identifier: InputIdentifier) -> int:
        """Returns the number of actions associated with an input.

        Args:
            identifier: Identifier of a specific InputItem

        Returns:
            Number of actions associated with the InputItem specified by
            the provided identifier
        """
        if identifier is None:
            return 0

        try:
            item = self.profile.get_input_item(
                identifier.device_guid,
                identifier.input_type,
                identifier.input_id,
                self.ui_state.currentMode,
                False,
            )
            return len(item.action_sequences)
        except error.ProfileError:
            return 0

    @QtCore.Slot(InputIdentifier, int, result=InputItemModel)
    def getInputItem(
        self, identifier: InputIdentifier, enumeration_index: int
    ) -> InputItemModel | None:
        """Returns a model for a specified InputItem.

        Args:
            identifier: Identifier of a specific InputItem
            enumeration_index: Index of the model in the device input listing

        Returns:
            Model instance representing the specified InputItem
        """
        if identifier is None or not identifier.isValid:
            return
        try:
            item = self.profile.get_input_item(
                identifier.device_guid,
                identifier.input_type,
                identifier.input_id,
                self.ui_state.currentMode,
                True,
            )
            if self._current_input_item_model is not None:
                self._current_input_item_model.dispose()
                self._current_input_item_model.deleteLater()
            model = InputItemModel(item, enumeration_index, self)
            self._current_input_item_model = model
            return model
        except error.ProfileError:
            pass

    @QtCore.Slot()
    def pauseInputHighlighting(self) -> None:
        shared_state.set_suspend_input_highlighting(True)

    @QtCore.Slot()
    def resumeInputHighlighting(self) -> None:
        shared_state.set_suspend_input_highlighting(False)

    @QtCore.Property(type=list, notify=recentProfilesChanged)
    def recentProfiles(self) -> list[str]:
        """Returns a list of recently used profiles.

        Returns:
            List of recently used profiles
        """
        return self.config.value("global", "internal", "recent-profiles")

    @QtCore.Slot()
    def newProfile(self) -> None:
        """Creates a new profile."""
        self.activate_gremlin(False)
        self.profile = profile.Profile()
        self.profileChanged.emit()
        signal.reloadCurrentInputItem.emit()
        signal.reloadUi.emit()

    @QtCore.Slot(str)
    def saveProfile(self, qml_url: str) -> None:
        """Saves the current profile in the given path.

        Args:
            qml_url: QML url to the path to store the current profile in
        """
        path = to_local_path(qml_url)
        self.profile.fpath = path
        self.profile.to_xml(self.profile.fpath)
        self._record_profile_use(path)
        self.windowTitleChanged.emit()

    @QtCore.Slot(result=str)
    def profilePath(self) -> str:
        """Returns the current profile's path.

        Returns:
            File path of the current profile
        """
        path = self.profile.fpath
        return "" if path is None else str(path)

    @QtCore.Slot(str)
    def loadProfile(self, fpath: str) -> None:
        """Loads a profile from the specified path.

        Loading an R13 profile asks the user, via legacyProfileDetected,
        whether to convert it, unless an up to date conversion exists.

        Args:
            fpath: File path to the profile file to load
        """
        self._load_profile_path(
            to_local_path(fpath), ask_to_convert=True, record_use=True
        )

    def load_profile_unattended(self, fpath: str) -> None:
        """Loads a profile, converting R13 profiles without asking.

        Args:
            fpath: File path to the profile file to load
        """
        self._load_profile_path(
            to_local_path(fpath), ask_to_convert=False, record_use=True
        )

    @QtCore.Slot(str)
    def convertLegacyProfile(self, fpath: str) -> None:
        """Converts an R13 profile to an R16 one and loads the result.

        Args:
            fpath: File path to the R13 profile
        """
        converted = self._convert_legacy_profile(to_local_path(fpath))
        if converted is not None:
            self._load_profile_path(converted, ask_to_convert=False, record_use=True)

    def _notify_profile_loaded(self) -> None:
        """Updates the system after a load attempt replaced the current profile."""
        self.profileChanged.emit()
        signal.reloadCurrentInputItem.emit()
        # Need to defer the gc run to ensure the previous profile is cleaned up.
        QtCore.QTimer.singleShot(0, gc.collect)

    @QtCore.Slot(str)
    def loadProfileAndActivate(self, fpath: str) -> None:
        """Loads a profile from the specified path and ensures it is active.

        R13 profiles are converted without asking.

        Args:
            fpath: File path to the profile file to load
        """
        self.load_profile_unattended(fpath)
        self.activate_gremlin(False)
        self.activate_gremlin(True)

    @QtCore.Property(bool, notify=propertyChanged)
    def profileContainsUnsavedChanges(self) -> bool:
        """Returns whether or not the current profile contains unsaved changes.

        Returns:
            True if the current profile contains unsaved changes, False
            otherwise
        """
        return self.profile.has_unsaved_changes()

    @QtCore.Property(type=ScriptListModel, constant=True)
    def scriptListModel(self) -> ScriptListModel:
        return self._script_list_model

    @QtCore.Property(type=str, notify=propertyChanged)
    def currentMode(self) -> str:
        return mode_manager.ModeManager().current.name

    @QtCore.Property(type=str, notify=windowTitleChanged)
    def windowTitle(self) -> str:
        """Returns the current window title.

        Returns:
            String to use as window title
        """
        if self.profile and self.profile.fpath:
            return str(self.profile.fpath)
        else:
            return ""

    def _record_profile_use(self, path: Path) -> None:
        """Records the given profile as the most recently used one.

        Args:
            path: file path of the profile that was loaded or saved
        """
        self.config.set("global", "internal", "last-profile", str(path))
        self.config.set(
            "global",
            "internal",
            "recent-profiles",
            updated_recent_profiles(
                self.config.value("global", "internal", "recent-profiles"),
                path,
                _max_recent_profiles,
            ),
        )
        self.recentProfilesChanged.emit()

    def _is_loaded_profile(self, path: Path) -> bool:
        """Returns whether the given profile, or its conversion, is loaded.

        Args:
            path: file path of the profile to check

        Returns:
            True if the profile is the currently loaded one, False otherwise
        """
        from gremlin import profile_converter

        if self.profile.fpath is None:
            return False
        loaded = Path(self.profile.fpath)
        return loaded in (path, profile_converter.converted_path(path))

    def _load_profile_path(
        self, path: Path, ask_to_convert: bool, record_use: bool
    ) -> None:
        """Loads the given profile, handling R13 profiles.

        Args:
            path: file path of the profile to load
            ask_to_convert: if True an R13 profile is only converted once the
                user agrees, otherwise it is converted right away
            record_use: if True a successful load is added to the recent profiles
        """
        # Imported here as the converter pulls in all action plugins.
        from gremlin import profile_converter

        if _is_legacy_profile(path):
            converted = profile_converter.converted_path(path)
            if converted.is_file() and (
                converted.stat().st_mtime >= path.stat().st_mtime
            ):
                path = converted
            elif ask_to_convert:
                self.legacyProfileDetected.emit(str(path))
                return
            else:
                new_path = self._convert_legacy_profile(path)
                if new_path is None:
                    return
                path = new_path

        if self._load_profile(str(path)) and record_use:
            self._record_profile_use(path)
        self._notify_profile_loaded()

    def _convert_legacy_profile(self, path: Path) -> Path | None:
        """Converts an R13 profile, saving the result next to it.

        The user is told where the converted profile was saved.

        Args:
            path: file path of the R13 profile

        Returns:
            File path of the converted profile, None if conversion failed
        """
        from gremlin import profile_converter

        self.activate_gremlin(False)
        dst = profile_converter.converted_path(path)
        report_file = profile_converter.report_path(dst)
        try:
            report = profile_converter.convert_file(path, dst)
            report.write(report_file)
        except Exception as e:
            # Conversion resets global state the current profile relies on.
            logging.getLogger("system").exception(f"Failed to convert {path}")
            self.newProfile()
            display_error(f"Failed to convert the R13 profile {path}.", str(e))
            return None

        message = (
            f"The R13 profile\n\n{path}\n\nwas converted and saved as\n\n{dst}\n\n"
            "The original profile was not modified, the converted one is loaded."
        )
        if len(report) > 0:
            message += (
                f"\n\n{len(report)} item(s) could not be converted exactly, "
                f"see\n\n{report_file}\n\nfor details."
            )
        logging.getLogger("system").info(message)
        signal.showNotification.emit("Profile converted", message)
        return dst

    def _load_profile(self, fpath: str) -> bool:
        """Attempts to load the profile at the provided path.

        Args:
            fpath: The file path from which to load the profile

        Returns:
            True if the profile was loaded, False otherwise
        """
        # Check if there exists a file with this path.
        if not os.path.isfile(fpath):
            display_error(f"Unable to load profile '{fpath}', no such file.")
            return False

        # Disable the program if it is running when we're loading a
        # new profile.
        self.activate_gremlin(False)

        # Attempt to load the new profile.
        try:
            LogicalDevice().reset()
            new_profile = profile.Profile()
            profile_was_converted = new_profile.from_xml(fpath)

            profile_folder = os.path.normcase(os.path.abspath(os.path.dirname(fpath)))
            if profile_folder not in [
                os.path.normcase(os.path.abspath(path)) for path in sys.path
            ]:
                sys.path.insert(0, profile_folder)

            self.profile = new_profile

            # Save the profile at this point if it was converted from a prior
            # profile version, as otherwise the change detection logic will
            # trip over insignificant input item additions.
            if profile_was_converted:
                self.profile.to_xml(fpath)
        except (KeyError, TypeError) as e:
            # An error occurred while parsing an existing profile, creating
            # an empty profile instead.
            logging.getLogger("system").exception(f"Invalid profile content: {e}")
            self.newProfile()
            return False
        except error.ProfileError as e:
            # Parsing the profile went wrong, stop loading and start with an
            # empty profile.
            self.newProfile()
            display_error(f"Failed to load the profile {fpath}.", str(e))
            return False
        return True
