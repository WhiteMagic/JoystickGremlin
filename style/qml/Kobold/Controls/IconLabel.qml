// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import Kobold.Foundation

// Icon followed by a text, both drawn in the same color.
RowLayout {
    id: root

    required property string iconName
    // Color role as used by AppIcon.
    required property string role
    required property string text
    property alias font: _label.font

    spacing: Metrics.gapS

    AppIcon {
        name: root.iconName
        role: root.role
    }

    Label {
        id: _label

        text: root.text
        color: Theme[root.role]
    }
}
