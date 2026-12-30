// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

import QtQuick
import QtQuick.Layouts

import Kobold.Foundation

// Visual guide to the left of action rows, visualizing indentation levels similar to
// a file system tree. The guide is only shown for actions that have children and for
// all but the inner-most level. The guide line itself is aligned with the collapse /
// expand icon of the action.
RowLayout {
    id: root

    property bool hasChildren: false
    // When false the content lines up with the row above it.
    property bool indented: true
    default property alias content: _content.data

    spacing: 0

    Item {
        visible: root.indented
        Layout.preferredWidth: Metrics.indent
        Layout.fillHeight: true

        Rectangle {
            width: Metrics.hairline
            height: parent.height
            anchors.horizontalCenter: parent.horizontalCenter
            color: root.hasChildren ? Theme.line : "transparent"
        }
    }

    ColumnLayout {
        id: _content

        Layout.fillWidth: true
        Layout.topMargin: root.indented ? Metrics.gapM - Metrics.actionRowInset : 0
        spacing: Metrics.gapM
    }
}
