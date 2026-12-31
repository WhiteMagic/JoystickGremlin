# SPDX-License-Identifier: GPL-3.0-only

import logging
import logging.handlers
import os
import time
from typing import Any

import gremlin.error
import gremlin.ui.log_viewer
import gremlin.util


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
