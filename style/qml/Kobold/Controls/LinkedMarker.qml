// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick

import Kobold.Foundation

// Shows in how many places an action or action sequence is used, hidden if there is only
// one.
IconLabel {
    id: root
    objectName: "linkedMarker"

    property int occurrenceCount: 1

    visible: occurrenceCount > 1
    spacing: Metrics.gapS / 2

    iconName: "link"
    role: "fgMuted"
    text: root.occurrenceCount
    font.pixelSize: Metrics.textDetail
}
