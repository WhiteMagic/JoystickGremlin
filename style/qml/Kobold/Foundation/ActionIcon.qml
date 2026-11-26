// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick

import Kobold.Foundation

// An action plugin's type icon, tinted to the theme's foreground color.
Image {
    id: root

    property string path
    property color color: Theme.fg

    // Hidden items take no space or spacing in layouts.
    visible: path !== ""
    sourceSize.width: Metrics.icon
    sourceSize.height: Metrics.icon
    width: Metrics.icon
    height: Metrics.icon
    fillMode: Image.PreserveAspectFit
    smooth: true
    source: path === "" ? "" : "image://action-icon/" + path
        + "?c=" + color.toString().slice(-6) + "&px=" + Metrics.icon
}
