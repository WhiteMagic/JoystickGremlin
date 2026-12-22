# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import argparse
import ctypes
import logging
import logging.handlers
import os
import sys
import time
import traceback
import types
from pathlib import Path
from typing import Any

import shiboken6

# Import QtMultimedia so pyinstaller doesn't miss it.
from PySide6 import (
    QtCore,
    QtGui,
    QtQml,
    QtQuick,
    QtWidgets,
)
from PySide6.QtQuickControls2 import QQuickStyle

import dill
import resources  # noqa: F401 - registers Qt resources (fonts, icons) as a side effect
import vjoy.vjoy
from gremlin.config import Configuration

# Figure out the location of the code / executable and change the working
# directory accordingly.
install_path = os.path.normcase(os.path.dirname(os.path.abspath(sys.argv[0])))
os.chdir(install_path)

# Disable high-dpi scaling as it messes with the UI which provides its own scaling.
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
# Setting some global QT configurations.
# os.environ["QML_IMPORT_TRACE"] = "1"
# os.environ["QSG_RHI"] = "1"

import gremlin.single_instance

# The imports below write to the configuration file, which a second instance must
# not do. The lock is held until the process ends.
if __name__ == "__main__":
    _instance_lock = gremlin.single_instance.acquire_instance_lock()
    if _instance_lock is None:
        gremlin.single_instance.show_running_instance()
        sys.exit(0)

# Path mangling to ensure Gremlin can run indepent of the CWD and
# ensure configuration folder is created in time.
import gremlin.util

sys.path.insert(0, gremlin.util.userprofile_path())
gremlin.util.setup_userprofile()

import gremlin.audio_player
import gremlin.config
import gremlin.config_registry
import gremlin.device_initialization
import gremlin.error
import gremlin.event_handler
import gremlin.mode_manager
import gremlin.plugin_manager
import gremlin.signal
import gremlin.tts
import gremlin.types
import gremlin.ui.backend
import gremlin.ui.icon_provider
import gremlin.ui.log_viewer
import gremlin.ui.model_factory
import gremlin.ui.option
import gremlin.ui.system_tray
import gremlin.ui.theme_manager
import gremlin.ui.tools


def configure_logger(config: dict[str, Any]) -> None:
    """Creates a new logger instance.

    Args:
        config: configuration information for the new logger
    """
    logger = logging.getLogger(config["name"])
    logger.setLevel(config["level"])
    if config["mode"] == "rotate":
        handler = logging.handlers.RotatingFileHandler(
            config["logfile"], maxBytes=1 * 1024 * 1024, backupCount=1
        )
    elif config["mode"] == "session":
        handler = logging.FileHandler(config["logfile"], mode="w")
    else:
        raise gremlin.error.GremlinError(f"Invalid logging mode: {config['mode']}")
    handler.setLevel(config["level"])
    formatter = logging.Formatter(config["format"], "%Y-%m-%d %H:%M:%S")
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    if config.get("viewer", False):
        viewer_handler = gremlin.ui.log_viewer.LogViewerHandler()
        viewer_handler.setLevel(config["level"])
        viewer_handler.setFormatter(formatter)
        logger.addHandler(viewer_handler)

    if config["mode"] != "session":
        logger.debug("-" * 80)
        logger.debug(time.strftime("%Y-%m-%d %H:%M"))
        logger.debug(f"Starting Joystick Gremlin {gremlin.util.get_code_release()}")
        logger.debug("-" * 80)


def exception_hook(
    exception_type: type[BaseException],
    value: BaseException,
    trace: types.TracebackType | None,
) -> None:
    """Logs any uncaught exceptions.

    Args:
        exception_type: type of exception being caught
        value: content of the exception
        trace: the stack trace which produced the exception
    """
    msg = " ".join(traceback.format_exception(exception_type, value, trace))
    logging.getLogger("system").error(f"Unhandled exception: {msg}")
    gremlin.signal.display_error("An unhandled exception occured.", msg)


def shutdown_cleanup() -> None:
    """Handles cleanup before terminating Gremlin."""
    # Terminate potentially running EventListener loop.
    gremlin.event_handler.EventListener().terminate()

    # Terminate profile runner.
    backend = gremlin.ui.backend.Backend()
    backend.runner.stop()
    backend.process_monitor.stop()

    # Relinquish control over all VJoy devices used.
    vjoy.vjoy.VJoyProxy.reset()

    gremlin.audio_player.AudioPlayer().stop()
    gremlin.tts.TTSManager().stop()


def configure_loggers() -> None:
    """Configures logging for system and user events."""
    configure_logger(
        {
            "name": "system",
            "level": logging.DEBUG,
            "logfile": os.path.join(gremlin.util.userprofile_path(), "system.log"),
            "format": "%(asctime)s %(levelname)10s %(message)s",
            "mode": "rotate",
            "viewer": True,
        }
    )
    configure_logger(
        {
            "name": "user",
            "level": logging.DEBUG,
            "logfile": os.path.join(gremlin.util.userprofile_path(), "user.log"),
            "format": "%(asctime)s %(message)s",
            "mode": "rotate",
            "viewer": True,
        }
    )
    configure_logger(
        {
            "name": "event",
            "level": logging.DEBUG,
            "logfile": os.path.join(gremlin.util.userprofile_path(), "event.log"),
            "format": "%(asctime)s,%(levelname)s,%(message)s",
            "mode": "session",
        }
    )


def update_action_priorities() -> None:
    cfg = gremlin.config.Configuration()
    key = ["action", "action-priorities", "action-priorities"]
    priorities = []
    if cfg.exists(*key):
        priorities = cfg.value(*key)
    priority_names = [v[0] for v in priorities]

    # Obtain the list of currently available plugins with an alphabetical
    # order for all but the most important actions.
    priority_actions = ["Map to vJoy", "Macro", "Response Curve"]
    plugin_names = [
        p.name for p in gremlin.plugin_manager.PluginManager().repository.values()
    ]
    plugin_names = [n for n in priority_actions if n in plugin_names] + sorted(
        [n for n in plugin_names if n not in priority_actions]
    )

    for tag in plugin_names:
        if tag not in priority_names:
            priorities.append((tag, True))
    to_delete = []
    for i, tag in enumerate(priority_names):
        if tag not in plugin_names:
            to_delete.append(i)
    for idx in reversed(to_delete):
        del priorities[idx]

    cfg.set(*key, priorities)


class JoystickGremlinApp(QtWidgets.QApplication):
    def __init__(self, argv: list[str]) -> None:
        # Parse command line arguments.
        parser = argparse.ArgumentParser()
        parser.add_argument(
            "--profile",
            help="Path to the profile to load on startup",
        )
        parser.add_argument(
            "--enable", help="Enable Joystick Gremlin upon launch", action="store_true"
        )
        parser.add_argument(
            "--start-minimized",
            help="Start Joystick Gremlin minimized",
            action="store_true",
        )
        cmd_args, qt_argv = parser.parse_known_args(argv)

        # Run the parent constructor with remaining arguments.
        super().__init__(qt_argv)

        # Initialize various components.
        configure_loggers()
        self.syslog = logging.getLogger("system")
        gremlin.config_registry.register_config_options()

        # Ensure unhandled exceptions are shown to the user when running a
        # compiled version of Joystick Gremlin.
        executable_name = os.path.split(sys.executable)[-1]
        if executable_name == "joystick_gremlin.exe":
            sys.excepthook = exception_hook
        sys.excepthook = exception_hook

        # Initialize joystick device handling.
        dill.DILL.load(Configuration().value("global", "general", "use-legacy-dill"))
        self.syslog.info(f"Using DILL library {dill.DILL._dll_path}")
        dill.DILL.init()
        device_initialization_error = None
        try:
            gremlin.device_initialization.joystick_devices_initialization()
        except gremlin.error.GremlinError as e:
            device_initialization_error = str(e)[1:-1]

        self.initialize_qt()

        # If an error was detected during device initialization, the error
        # will be displayed before Gremlin quits.
        if device_initialization_error is not None:
            self.engine.rootContext().setContextProperty(
                "errorString", device_initialization_error
            )
            self.engine.loadFromModule("Kobold.Views", "MainFailure")

            self.aboutToQuit.connect(shutdown_cleanup)
            return

        # Load plugin code and UI elements
        self.syslog.info("Initializing plugins")
        gremlin.plugin_manager.PluginManager()

        # Purge configuration options that have not been registered and update
        # the action priority information.
        self.cfg.purge_unused()
        update_action_priorities()

        # Initialize main UI.
        self.engine.setInitialProperties(
            {
                "startMinimized": cmd_args.start_minimized
                or self.cfg.value("global", "behavior", "start-minimized")
            }
        )
        self.engine.loadFromModule("Kobold.Views", "Main")
        if not self.engine.rootObjects():
            sys.exit(-1)

        self.process_cmd_args(cmd_args)
        self.backend.check_for_updates()

        self.main_window = self.engine.rootObjects()[0]

        self.tray_icon = gremlin.ui.system_tray.SystemTrayIcon(self.main_window)

        # Run UI.
        self.syslog.info("Gremlin UI launching")
        self.aboutToQuit.connect(self.tray_icon.release_resources)
        self.aboutToQuit.connect(shutdown_cleanup)

    def process_cmd_args(self, args: argparse.Namespace) -> None:
        # Load the profile specified by the user on the command line, otherwise
        # attempt to load the previously loaded profile
        if args.profile is not None and os.path.isfile(args.profile):
            self.backend.loadProfile(args.profile)
        else:
            last_profile = Path(
                Configuration().value("global", "internal", "last-profile")
            )
            if last_profile.is_file():
                self.backend.loadProfile(str(last_profile))

        if args.enable or Configuration().value(
            "global", "behavior", "auto-activate-on-start"
        ):
            self.backend.activate_gremlin(True)

    def minimize(self) -> None:
        """Minimizes the application to the taskbar."""
        root_window = self.engine.rootObjects()[0]
        root_window.setVisibility(QtGui.QWindow.Visibility.Minimized)

    def initialize_qt(self) -> None:
        QtCore.QLoggingCategory.setFilterRules("qt.qml.binding.removal.info=true")

        # Prevent blurry fonts that Qt seems to like
        QtQuick.QQuickWindow.setTextRenderType(QtQuick.QQuickWindow.NativeTextRendering)
        # Use software rendering to prevent flickering on variable refresh rate
        # displays.
        # QtQuick.QQuickWindow.setSceneGraphBackend("software")
        # QtQuick.QQuickWindow.setGraphicsApi(QtQuick.QSGRendererInterface.OpenGL)

        # Set application information.
        app_id = "joystick.gremlin"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        self.setWindowIcon(QtGui.QIcon(gremlin.util.resource_path("gfx/icon.png")))
        self.setApplicationDisplayName(
            f"Joystick Gremlin {gremlin.util.get_code_release()}"
        )
        self.setOrganizationName("H2IK")
        self.setOrganizationDomain("https://whitemagic.github.io/JoystickGremlin/")
        self.setApplicationName("Joystick Gremlin")

        # Load font used for icons.
        if QtGui.QFontDatabase.addApplicationFont(":/BootstrapIcons") < 0:
            self.syslog.error("Failed to load BootstrapIcons")

        # Load fonts used by the style, set default application font and set style.
        gremlin.ui.theme_manager.load_fonts()
        self.setFont(QtGui.QFont("IBM Plex Sans"))
        QQuickStyle.setStyle("Kobold")
        QQuickStyle.setFallbackStyle("Basic")

        # Create application and UI engine.
        self.engine = QtQml.QQmlApplicationEngine(parent=self)
        self.engine.addImportPath(gremlin.util.resource_path("style/qml"))

        QtCore.QDir.addSearchPath(
            "core_plugins", gremlin.util.resource_path("action_plugins/")
        )

        self.cfg = Configuration()
        user_plugins_path = Path(
            self.cfg.value("global", "general", "plugin-directory")
        )
        if user_plugins_path.is_dir():
            QtCore.QDir.addSearchPath("user_plugins", str(user_plugins_path))

        # Register image providers.
        self.engine.addImageProvider("icon", gremlin.ui.icon_provider.IconProvider())
        self.engine.addImageProvider(
            "action-icon", gremlin.ui.icon_provider.ActionIconProvider()
        )

        # Create and register singleton instances.
        self.backend = gremlin.ui.backend.Backend()
        self.backend.newProfile()
        self.theme_manager = gremlin.ui.theme_manager.ThemeManager()

        self.engine.rootContext().setContextProperty("backend", self.backend)
        self.engine.rootContext().setContextProperty("uiState", self.backend.ui_state)
        self.engine.rootContext().setContextProperty("signal", gremlin.signal.signal)
        self.engine.rootContext().setContextProperty("themeManager", self.theme_manager)


def main() -> int:
    # Create Joystick Gremlin instance and run it.
    app = JoystickGremlinApp(sys.argv)
    app.exec()

    # Terminate Qt before Gremlin exits.
    shiboken6.delete(app.engine)
    logging.getLogger("system").info("Terminating Gremlin")

    return 0


if __name__ == "__main__":
    sys.exit(main())
