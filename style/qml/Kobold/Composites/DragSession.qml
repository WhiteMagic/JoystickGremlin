// -*- coding: utf-8; -*-
// SPDX-License-Identifier: GPL-3.0-only

pragma Singleton

import QtQuick

import Gremlin.ActionPlugins
import Gremlin.Profile
import Kobold.Foundation

// Holds information about the active drag event.
//
// There is only ever one active drag event. However, the drag may hit multiple drop
// areas at the same time due to the nesting of actions. This is resolved by picking
// the drop area that's the closest to the mouse cursor with hysteresis prevention.
//
// As Qt does not emit a drop event for Drag.Internal drag mode, the drop event is
// internally cached here to dispatch to the model once the drag ends successfully.
//
// A drag either moves an action within its ActionList ("actionList") or inserts an
// action from the library ("library"), linked or copied.
QtObject {
    id: root

    // Action item being dragged.
    property Item draggedEntry: null

    // Item following the cursor. For moves draggedEntry stays behind in its ActionList.
    property Item draggedItem: null

    // Indicates if a drag is active.
    readonly property bool active: draggedEntry !== null

    // Where the drag originated from, "actionList" or "library".
    property string dragSource: "actionList"
    // Model of the dragged action, set for moves within an action sequence only.
    property ActionModel draggedAction: null
    // Id of the dragged action, set for library drags only.
    property string actionId: ""

    // Insertion mode, "copy" or "link", of the drop slot half under the cursor.
    property string insertionMode: "link"
    // Insertion modes the active drop slot accepts.
    property var acceptedInsertionModes: []
    readonly property bool isInsertionModeAccepted:
        acceptedInsertionModes.includes(insertionMode)

    // Input that receives a new sequence when the action is dropped on it.
    property InputItemModel newSequenceTarget: null
    // Index of the new sequence among the sequences of newSequenceTarget.
    property int newSequenceIndex: -1

    // Holds the ActionList that holds the currently active drop area.
    property ActionList activeList: null
    property int activeIndex: -1

    // Holds the drop areas from which the activeList and activeIndex are derived.
    property var _dropAreaCandidates: []

    // Model call performing the drop, run once the drag event ends successfully.
    property var _dropAction: null

    // Start a drag session moving an action shown in the editor.
    function beginMove(entry, item, actionModel) {
        dragSource = "actionList"
        draggedAction = actionModel
        draggedItem = item
        draggedEntry = entry
    }

    // Start a drag session inserting an action from the library.
    function beginInsertion(entry, draggedActionId) {
        dragSource = "library"
        actionId = draggedActionId
        draggedItem = entry
        draggedEntry = entry
    }

    // Update the active drop area after the drop areas moved below the cursor.
    function refreshDropAreas() {
        if (!draggedItem) {
            return
        }
        draggedItem.y += 1
        draggedItem.y -= 1
    }

    function drop() {
        // Ensure the selection of the active drop area is up to date, then record the
        // drop action. Argumens are bound to the function as end() resets the session.
        _updateActiveDropArea()
        if (!draggedEntry) {
            return
        }
        if (dragSource === "library" && !isInsertionModeAccepted) {
            return
        }
        if (dragSource === "library" && newSequenceTarget) {
            _dropAction =
                newSequenceTarget.createActionSequenceFromExistingActionAtIndex.bind(
                    newSequenceTarget, actionId, insertionMode, newSequenceIndex)
            return
        }

        // Run after checking for creation of a new action sequence.
        if (!activeList || activeIndex < 0) {
            return
        }
        const containerOwner = activeList.containerOwner
        _dropAction = dragSource === "actionList"
            ? containerOwner.dropAction.bind(
                containerOwner, draggedAction.sequenceIndex,
                activeList.containerName, activeIndex)
            : containerOwner.insertAction.bind(
                containerOwner, actionId, activeList.containerName, activeIndex,
                insertionMode)
    }

    function end() {
        if (_dropAction) {
            Qt.callLater(_dropAction)
        }

        // Reset the drag session state.
        draggedEntry = null
        draggedItem = null
        dragSource = "actionList"
        draggedAction = null
        actionId = ""
        insertionMode = "link"
        acceptedInsertionModes = []
        newSequenceTarget = null
        newSequenceIndex = -1
        _dropAreaCandidates = []
        activeList = null
        activeIndex = -1
        _dropAction = null
    }

    // Multiple drop areas may fire drag events at the same time. They are recorded to
    // pick the best one once all drag events are processed.
    function addDropAreaCandidate(distance, list, index, candidateInsertionMode) {
        _dropAreaCandidates.push({
            distance,
            list,
            index,
            insertionMode: candidateInsertionMode
        })
        Qt.callLater(_updateActiveDropArea)
    }

    // Removes a drop area candidate by unsetting it in case it was the active one. This
    // works as the next update will invalidate the candidate list.
    function removeDropAreaCandidate(list, index) {
        if (activeList === list && activeIndex === index) {
            activeList = null
            activeIndex = -1
        }
    }

    // Determine the best drop area based on the distance of the mouse cursor to
    // available candidates.
    function _updateActiveDropArea() {
        // The drop area at the end of an ActionList overlaps the new sequence divider
        // below it.
        if (newSequenceTarget) {
            _dropAreaCandidates = []
            activeList = null
            activeIndex = -1
            return
        }

        // Find the entries corresponding to the current slot and the best slot based
        // on distance.
        let bestChoice = null
        let currentChoice = null
        for (const entry of _dropAreaCandidates) {
            if (!bestChoice || entry.distance < bestChoice.distance) {
                bestChoice = entry
            }
            if (entry.list === activeList && entry.index === activeIndex) {
                currentChoice = entry
            }
        }
        _dropAreaCandidates = []
        if (!bestChoice) {
            return
        }

        // Handle hysteresis by only switching to a new drop area once the current
        // selection is worse by an amount of switchMargin. The half under the cursor
        // follows the kept slot.
        const switchMargin = Metrics.gapS
        if (currentChoice && bestChoice.distance > currentChoice.distance - switchMargin) {
            insertionMode = currentChoice.insertionMode
            return
        }
        activeList = bestChoice.list
        activeIndex = bestChoice.index
        insertionMode = bestChoice.insertionMode
        acceptedInsertionModes = bestChoice.list.acceptedInsertionModes
    }
}
