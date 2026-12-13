# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

from PySide6 import QtCore

from gremlin import common


def display_error(message: str, details: str = "") -> None:
    """Display an error message in the UI.

    Args:
        message (str): The error message to display.
    """
    signal.showError.emit(message, details)


@common.SingletonDecorator
class Signal(QtCore.QObject):
    reloadUi = QtCore.Signal()

    reloadCurrentInputItem = QtCore.Signal()

    # Payload is the gremlin.profile.InputItem whose actions changed. Emit through
    # gremlin.ui.input_item_notifier.
    inputItemChanged = QtCore.Signal(object)

    actionTextChanged = QtCore.Signal()

    setInputIndex = QtCore.Signal(int)

    modesChanged = QtCore.Signal()

    modeRenamed = QtCore.Signal(str, str)

    profileChanged = QtCore.Signal()

    logicalDeviceModified = QtCore.Signal()

    configChanged = QtCore.Signal()

    showError = QtCore.Signal(str, str)

    showNotification = QtCore.Signal(str, str)


signal = Signal()
