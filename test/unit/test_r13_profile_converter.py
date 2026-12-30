# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import collections
import logging
import pathlib
import shutil
import uuid
from unittest import mock
from xml.etree import ElementTree

import pytest

from action_plugins.description import DescriptionData
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.smart_toggle import SmartToggleData
from action_plugins.virtual_button import VirtualButtonData
from gremlin import profile, profile_converter, profile_migration, shared_state
from gremlin.base_classes import AbstractActionData
from gremlin.types import AxisButtonDirection, InputType

type RemapKey = tuple[uuid.UUID, str, str, str, int, str, int]

_KIND_TO_TYPE = {
    "axis": InputType.JoystickAxis,
    "button": InputType.JoystickButton,
    "hat": InputType.JoystickHat,
    "key": InputType.Keyboard,
}
_TYPE_TO_KIND = {v: k for k, v in _KIND_TO_TYPE.items()}


def r13_remaps(src: ElementTree.Element) -> collections.Counter[RemapKey]:
    """Counts every vJoy remap in an R13 profile."""
    out: collections.Counter[RemapKey] = collections.Counter()
    devices = src.find("devices")
    for dev in devices if devices is not None else []:
        dev_id = profile_converter.guid(dev.get("device-guid", ""))
        for m in dev.findall("mode"):
            for ctrl in m:
                if ctrl.tag not in profile_converter.CONTROL_KINDS:
                    continue
                for r in ctrl.iter("remap"):
                    kind = (
                        "axis" if r.get("axis") else "hat" if r.get("hat") else "button"
                    )
                    key = (
                        dev_id,
                        m.get("name", ""),
                        ctrl.tag,
                        ctrl.get("id", ""),
                        int(r.get("vjoy", "1")),
                        kind,
                        int(r.get(kind, "0")),
                    )
                    out[key] += 1
    return out


def r16_remaps(
    prof: profile.Profile,
) -> tuple[collections.Counter[RemapKey], collections.Counter[str]]:
    """Counts every vJoy remap, and every action by tag, in a loaded profile."""
    remaps: collections.Counter[RemapKey] = collections.Counter()
    tags: collections.Counter[str] = collections.Counter()

    def walk(action: AbstractActionData, key: tuple[uuid.UUID, str, str, str]) -> None:
        tags[action.tag] += 1
        if isinstance(action, MapToVjoyData):
            remaps[
                (
                    *key,
                    action.vjoy_device_id,
                    _TYPE_TO_KIND[action.vjoy_input_type],
                    action.vjoy_input_id,
                )
            ] += 1
        for sel in action._valid_selectors():
            for child in action.get_actions(sel)[0]:
                walk(child, key)

    for dev_id, items in prof.inputs.items():
        for item in items:
            iid = (
                item.input_id[0] if isinstance(item.input_id, tuple) else item.input_id
            )
            kind = _TYPE_TO_KIND.get(item.input_type, "") if item.input_type else ""
            key = (dev_id, item.mode or "", kind, str(iid))
            for root in item.action_sequences:
                walk(root, key)
    return remaps, tags


def _load(fpath: pathlib.Path) -> profile.Profile:
    loaded = profile.Profile()
    # Actions look at the current profile while loading.
    with mock.patch.object(shared_state, "current_profile", loaded):
        loaded.from_xml(fpath)
    return loaded


def _convert(fpath: pathlib.Path) -> ElementTree.Element:
    root = ElementTree.parse(str(fpath)).getroot()
    profile_migration.migrate_profile(root, fpath)
    return root


def _inputs(root: ElementTree.Element) -> set[tuple[str, str, str, str]]:
    return {
        (
            node.findtext("device-id", ""),
            node.findtext("mode", ""),
            node.findtext("input-type", ""),
            node.findtext("input-id", ""),
        )
        for node in root.findall("./inputs/input")
    }


def _modes(root: ElementTree.Element) -> list[tuple[str | None, str | None]]:
    return [(node.get("parent"), node.text) for node in root.findall("./modes/mode")]


def test_load_r13_profile(xml_dir: pathlib.Path, tmp_path: pathlib.Path) -> None:
    src = tmp_path / "R13-profile.xml"
    shutil.copyfile(xml_dir / "R13-profile.xml", src)
    original = src.read_bytes()

    loaded = _load(src)

    # Loading leaves the file alone and keeps a backup of the old version.
    assert src.read_bytes() == original
    assert src.with_suffix(".xml.r9").read_bytes() == original

    want = r13_remaps(ElementTree.parse(str(src)).getroot())
    got, tags = r16_remaps(loaded)
    assert got == want
    assert tags["map-to-vjoy"] == 39


def test_converted_structure(xml_dir: pathlib.Path, tmp_path: pathlib.Path) -> None:
    src = tmp_path / "R13-profile.xml"
    shutil.copyfile(xml_dir / "R13-profile.xml", src)
    converted = _convert(src)
    reference = ElementTree.parse(str(xml_dir / "R13-profile-R16.xml")).getroot()

    assert converted.get("version") == str(profile.Profile.current_version)
    assert _modes(converted) == _modes(reference)
    # The reference lacks the empty sequences which block mode inheritance.
    assert _inputs(reference) < _inputs(converted)


def test_axis_virtual_button_becomes_action(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    src = tmp_path / "R13-profile.xml"
    shutil.copyfile(xml_dir / "R13-profile.xml", src)
    converted = _load(src)

    # MOZA AB9 "VR ZOOM" axis: two smart toggles, each on an axis range.
    item = converted.get_input_item(
        device_guid=uuid.UUID("111CC860-725D-11F1-8001-444553540000"),
        input_type=InputType.JoystickAxis,
        input_id=5,
        mode="BSB",
    )
    assert item is not None
    assert [[type(a) for a in root.children] for root in item.action_sequences] == [
        [VirtualButtonData],
        [VirtualButtonData],
    ]
    ranges = []
    contents = []
    for root in item.action_sequences:
        vb = root.children[0]
        assert isinstance(vb, VirtualButtonData)
        assert vb.direction == AxisButtonDirection.Anywhere
        ranges.append((vb.lower_limit, vb.upper_limit))
        contents.append([type(a) for a in vb.children])
    # The control description goes to the top of the first sequence only.
    assert contents == [[DescriptionData, SmartToggleData], [SmartToggleData]]
    # R13 stored the first range with its limits reversed.
    assert ranges == [(-1.0, -0.5), (0.5, 1.0)]


def test_convert_all_actions(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path, caplog: pytest.LogCaptureFixture
) -> None:
    src = tmp_path / "R13-all-actions.xml"
    shutil.copyfile(xml_dir / "R13-all-actions.xml", src)
    with caplog.at_level(logging.WARNING, logger="system"):
        loaded = _load(src)

    # Actions that would keep the profile from loading are logged and left out.
    messages = [r.getMessage() for r in caplog.records]
    assert [
        m.split(": ", 1)[1] for m in messages if m.startswith("R13 profile conversion")
    ] == [
        "sound file 'missing.wav' not found, skipped",
        "text to speech without text, skipped",
        "profile 'missing.xml' not found, skipped",
        "map to keyboard without keys, skipped",
    ]

    _, tags = r16_remaps(loaded)
    assert tags == {
        "root": 7,
        "tempo": 1,
        "map-to-vjoy": 6,
        "text-to-speech": 1,
        "chain": 1,
        "pause-resume": 2,
        "hat-buttons": 1,
        "virtual-button": 1,
        "response-curve": 1,
        "map-to-keyboard": 1,
        "map-to-mouse": 2,
        "macro": 1,
        "condition": 1,
        "change-mode": 4,
    }
