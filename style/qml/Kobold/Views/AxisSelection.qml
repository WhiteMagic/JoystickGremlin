// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick

// Selected axes of a single widget of the input viewer. Every selected axis occupies
// one of the chart colors, which limits how many can be selected.
QtObject {
    id: root

    property bool isLogicalDevice: false

    readonly property var colors: themeManager.chartSeriesColors
    readonly property int maximumCount: Math.min(colors.length, _axes.length)
    readonly property int count: _axisByColor.filter((axis) => axis !== null).length
    readonly property bool isFull: count >= maximumCount

    // Identifiers of all axes of the device, in display order.
    property var _axes: []
    // Identifier of the axis using the color with the same index, null if unused.
    property var _axisByColor: []

    Component.onCompleted: () => { _axisByColor = colors.map(() => null) }

    // The device reports its axes after this handler ran, all of them are then new.
    readonly property Connections _profileConnection: Connections {
        target: signal
        enabled: root.isLogicalDevice

        function onProfileChanged() {
            root._axes = []
            root._axisByColor = root.colors.map(() => null)
        }
    }

    function isSelected(axis) {
        return _axisByColor.includes(axis)
    }

    function color(axis) {
        return colors[_axisByColor.indexOf(axis)]
    }

    function setSelected(axis, selected) {
        if (selected) {
            _axisByColor = _withAdded(_axisByColor, [axis])
        } else {
            _axisByColor = _axisByColor.map((e) => e === axis ? null : e)
        }
    }

    // Selects as many axes as possible, or none if that is already the case.
    function toggleAll() {
        _axisByColor = isFull
            ? colors.map(() => null)
            : _withAdded(_axisByColor, _axes.filter((axis) => !isSelected(axis)))
    }

    // Removes axes that no longer exist and selects new ones while there is space.
    function updateAxes(axes) {
        const added = axes.filter((axis) => !_axes.includes(axis))
        const remaining = _axisByColor.map((e) => axes.includes(e) ? e : null)
        _axes = axes
        _axisByColor = _withAdded(remaining, added)
    }

    function _withAdded(axisByColor, added) {
        const pending = added.slice()
        return axisByColor.map((e) => e === null ? pending.shift() ?? null : e)
    }
}
