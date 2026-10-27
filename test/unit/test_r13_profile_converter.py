# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import pathlib
import uuid
from unittest import mock
from xml.etree import ElementTree

import pytest

from action_plugins.description import DescriptionData
from action_plugins.smart_toggle import SmartToggleData
from action_plugins.virtual_button import VirtualButtonData
from gremlin import error, profile, profile_converter, shared_state
from gremlin.types import AxisButtonDirection, InputType


def _inputs(fpath: pathlib.Path) -> set[tuple[str, str, str, str]]:
    root = ElementTree.parse(str(fpath)).getroot()
    return {
        (
            node.findtext("device-id", ""),
            node.findtext("mode", ""),
            node.findtext("input-type", ""),
            node.findtext("input-id", ""),
        )
        for node in root.findall("./inputs/input")
    }


def _modes(fpath: pathlib.Path) -> list[tuple[str | None, str | None]]:
    root = ElementTree.parse(str(fpath)).getroot()
    return [(node.get("parent"), node.text) for node in root.findall("./modes/mode")]


def test_profile_version(xml_dir: pathlib.Path) -> None:
    assert profile_converter.profile_version(xml_dir / "R13-profile.xml") == 9
    assert (
        profile_converter.profile_version(xml_dir / "R13-profile-R16.xml")
        == profile.Profile.current_version
    )


def test_paths() -> None:
    dst = profile_converter.converted_path(pathlib.Path("p/R13-profile.xml"))
    assert dst == pathlib.Path("p/R13-profile-R16.xml")
    assert profile_converter.report_path(dst) == pathlib.Path(
        "p/R13-profile-R16.report.txt"
    )


@pytest.mark.parametrize("block_uninherited", [False, True])
def test_convert_file(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path, block_uninherited: bool
) -> None:
    src = xml_dir / "R13-profile.xml"
    dst = tmp_path / "R13-profile-R16.xml"
    report = profile_converter.convert_file(src, dst, block_uninherited)

    src_root = ElementTree.parse(str(src)).getroot()
    ok, tags = profile_converter.verify(src_root, dst, report)
    assert ok
    assert tags["map-to-vjoy"] == 646

    reference = xml_dir / "R13-profile-R16.xml"
    assert _modes(dst) == _modes(reference)
    # The reference was edited after conversion, so it holds a few more inputs.
    plain = _inputs(dst)
    if block_uninherited:
        assert len(plain) > len(_inputs(reference))
    else:
        assert plain <= _inputs(reference)


def test_convert_file_rejects_current_version(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    with pytest.raises(error.ProfileError):
        profile_converter.convert_file(
            xml_dir / "R13-profile-R16.xml", tmp_path / "out.xml"
        )


def test_conversion_keeps_current_profile(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    current = profile.Profile()
    with mock.patch.object(profile_converter.shared_state, "current_profile", current):
        profile_converter.convert_file(
            xml_dir / "R13-profile.xml", tmp_path / "out.xml"
        )
        assert profile_converter.shared_state.current_profile is current


def test_axis_virtual_button_becomes_action(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    dst = tmp_path / "R13-profile-R16.xml"
    profile_converter.convert_file(xml_dir / "R13-profile.xml", dst)
    converted = profile.Profile()
    # Actions look at the current profile while loading.
    with mock.patch.object(shared_state, "current_profile", converted):
        converted.from_xml(dst)

    # MOZA AB9 "VR ZOOM" axis: two smart toggles, each on an axis range.
    item = converted.get_input_item(
        device_guid=uuid.UUID("111CC860-725D-11F1-8001-444553540000"),
        input_type=InputType.JoystickAxis,
        input_id=5,
        mode="BSB",
    )
    assert item is not None
    # The control's description goes to the top of the first sequence only.
    assert [[type(a) for a in root.children] for root in item.action_sequences] == [
        [DescriptionData, VirtualButtonData],
        [VirtualButtonData],
    ]
    ranges = []
    for root in item.action_sequences:
        vb = root.children[-1]
        assert isinstance(vb, VirtualButtonData)
        assert vb.direction == AxisButtonDirection.Anywhere
        assert [type(action) for action in vb.children] == [SmartToggleData]
        ranges.append((vb.lower_limit, vb.upper_limit))
    # R13 stored the first range with its limits reversed.
    assert ranges == [(-1.0, -0.5), (0.5, 1.0)]
