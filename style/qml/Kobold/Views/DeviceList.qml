// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window

import Gremlin.Device
import Gremlin.Profile
import Kobold.Foundation

// Horizontal bar showing all available physical inputs as well as the logical device
// and keyboard.
Item {
    id: _root

    property DeviceListModel deviceListModel

    readonly property alias canScrollBackward: _deviceList.canScrollBackward
    readonly property alias canScrollForward: _deviceList.canScrollForward

    function nextTab() {
        _deviceList.itemAt(_deviceList.currentIndex + 1)?.clicked()
    }

    function previousTab() {
        _deviceList.itemAt(_deviceList.currentIndex - 1)?.clicked()
    }

    DeviceTabBar {
        id: _deviceList

        anchors.fill: parent

        // Show joystick devices used as inputs.
        Repeater {
            id: _physicalInputs
            model: deviceListModel

            TabButton {
                id: _button
                objectName: "physicalDeviceTab"

                text: name
                width: Metrics.paddedTabButtonWidth(_metric.width)
                checked: uiState.currentTab === "physical" &&
                    uiState.currentDevice === model.guid

                onClicked: () => {
                    uiState.setCurrentTab("physical")
                    uiState.setCurrentDevice(model.guid)
                }

                TextMetrics {
                    id: _metric

                    font: _button.font
                    text: _button.text
                }
            }
        }

        // Keyboard and logical device buttons.
        TabButton {
            id: _keyboardButton
            objectName: "keyboardDeviceTab"

            text: "Keyboard"
            width: Metrics.paddedTabButtonWidth(_metricKeyboard.width)
            checked: uiState.currentTab === "keyboard"

            onClicked: () => {
                uiState.setCurrentTab("keyboard")
                uiState.setCurrentDevice("6f1d2b61-d5a0-11cf-bfc7-444553540000")
            }

            TextMetrics {
                id: _metricKeyboard

                font: _keyboardButton.font
                text: _keyboardButton.text
            }
        }

        TabButton {
            id: _logicalButton
            objectName: "logicalDeviceTab"

            text: "Logical Device"
            width: Metrics.paddedTabButtonWidth(_metricIO.width)
            checked: uiState.currentTab === "logical"

            onClicked: () => {
                uiState.setCurrentTab("logical")
                uiState.setCurrentDevice("f0af472f-8e17-493b-a1eb-7333ee8543f2")
            }

            TextMetrics {
                id: _metricIO

                font: _logicalButton.font
                text: _logicalButton.text
            }
        }
    }
}
