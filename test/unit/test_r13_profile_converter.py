# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import collections
import pathlib
import uuid
from unittest import mock
from xml.etree import ElementTree

import pytest

from action_plugins.description import DescriptionData
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.smart_toggle import SmartToggleData
from action_plugins.virtual_button import VirtualButtonData
from gremlin import error, profile, profile_converter, shared_state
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
    release = profile_converter.app_release()
    dst = profile_converter.converted_path(pathlib.Path("p/R13-profile.xml"))
    assert dst == pathlib.Path(f"p/R13-profile-R{release}.xml")
    assert profile_converter.report_path(dst) == pathlib.Path(
        f"p/R13-profile-R{release}.report.txt"
    )


def test_release_follows_app_version() -> None:
    with mock.patch.object(profile_converter.util, "get_code_version") as version:
        version.return_value = "17.3.1"
        assert profile_converter.app_release() == 17


@pytest.mark.parametrize("block_uninherited", [False, True])
def test_convert_file(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path, block_uninherited: bool
) -> None:
    src = xml_dir / "R13-profile.xml"
    dst = tmp_path / "converted.xml"
    profile_converter.convert_file(src, dst, block_uninherited)

    # The output is in the current format, without a backup of an older one.
    assert profile_converter.profile_version(dst) == profile.Profile.current_version
    assert [p.name for p in tmp_path.iterdir()] == [dst.name]

    want = r13_remaps(ElementTree.parse(str(src)).getroot())
    got, tags = r16_remaps(_load(dst))
    assert got == want
    assert tags["map-to-vjoy"] == 39

    # The reference is the conversion without blocking.
    reference = xml_dir / "R13-profile-R16.xml"
    assert _modes(dst) == _modes(reference)
    if block_uninherited:
        assert len(_inputs(dst)) > len(_inputs(reference))
    else:
        assert _inputs(dst) == _inputs(reference)


def test_convert_file_rejects_current_version(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    with pytest.raises(error.ProfileError):
        profile_converter.convert_file(
            xml_dir / "R13-profile-R16.xml", tmp_path / "out.xml"
        )


def test_axis_virtual_button_becomes_action(
    xml_dir: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    dst = tmp_path / "converted.xml"
    profile_converter.convert_file(xml_dir / "R13-profile.xml", dst)
    converted = _load(dst)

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


_DEVICE = "{4DCB3090-97EC-11EB-8003-444553540000}"
_ALL_ACTIONS = f"""<?xml version="1.0"?>
<profile version="9">
<settings><startup-mode>B</startup-mode><default-delay>0.07</default-delay></settings>
<devices>
<device device-guid="{_DEVICE}" name="Dev One" label="L">
 <mode name="A">
  <button id="1"><container type="tempo" delay="0.3" activate-on="press">
    <action-set><remap vjoy="1" button="3"/>
      <play-sound file="missing.wav"/></action-set>
    <action-set><text-to-speech text="hi"/><text-to-speech text=" "/>
      <load-profile file="missing.xml"/></action-set></container></button>
  <button id="2"><container type="chain" timeout="1.5">
    <action-set><pause/></action-set><action-set><resume/></action-set>
    </container></button>
  <hat id="1"><container type="hat_buttons" button-count="8">
    <action-set><remap vjoy="1" button="1"/></action-set><action-set/>
    <action-set><remap vjoy="1" button="4"/></action-set></container></hat>
  <hat id="2"><container type="basic"><virtual-button>
    <direction direction="north"/><direction direction="north-east"/>
    <direction direction="north"/></virtual-button>
    <action-set><remap vjoy="1" button="7"/></action-set></container></hat>
  <axis id="1"><container type="basic"><action-set>
    <remap vjoy="1" axis="2" axis-type="relative" axis-scaling="0.5"/>
    <response-curve>
      <deadzone low="-0.9" center-low="-0.1" center-high="0.1" high="0.9"/>
      <mapping type="cubic-bezier-spline">
        <control-point x="-1" y="-1"/><control-point x="-0.8" y="-0.8"/>
        <control-point x="-0.2" y="-0.2"/><control-point x="0" y="0"/>
        <control-point x="0.2" y="0.2"/><control-point x="0.8" y="0.8"/>
        <control-point x="1" y="1"/></mapping></response-curve>
    </action-set></container></axis>
  <key id="30" extended="true"><container type="basic"><action-set>
    <map-to-keyboard><key scan-code="30" extended="false"/></map-to-keyboard>
    <map-to-keyboard/>
    <map-to-mouse button-id="2"/>
    <map-to-mouse motion-input="True" direction="90" min-speed="3" max-speed="30"/>
    </action-set></container></key>
  <button id="4"><container type="basic"><action-set>
    <macro><properties><exclusive/><repeat type="count" delay="0.2" count="3"/>
    </properties><actions>
      <key scan-code="30" extended="true" press="true"/><pause duration="0.5"/>
      <vjoy vjoy-id="1" input-type="axis" input-id="2" value="0.5"/>
      <vjoy vjoy-id="1" input-type="hat" input-id="1" value="(1, 1)"/>
      <joystick device-guid="{_DEVICE}" input-type="button" input-id="2" value="true"/>
      <mouse button="3" press="true"/><mouse dx="4" dy="-5"/></actions></macro>
    <remap vjoy="1" button="5"><activation-condition rule="any">
      <condition condition-type="joystick" input="axis" device-guid="{_DEVICE}"
        id="2" comparison="" range-low="0.5" range-high="-0.5"/>
      <condition condition-type="vjoy" input="hat" vjoy-id="2" id="1"
        comparison="north"/>
      <condition condition-type="keyboard" input="key" scan-code="30"
        extended="true" comparison="pressed"/>
      <condition condition-type="action" comparison="pressed"/>
    </activation-condition></remap>
    <switch-mode name="B"/><temporary-mode-switch name="B"/><previous-mode/>
    <cycle-modes><mode name="A"/><mode name="B"/></cycle-modes>
  </action-set></container></button>
 </mode>
 <mode name="B" inherit="A"/>
</device>
</devices>
</profile>
"""


def test_convert_all_actions(tmp_path: pathlib.Path) -> None:
    src = tmp_path / "all.xml"
    src.write_text(_ALL_ACTIONS)
    dst = tmp_path / "converted.xml"
    report = profile_converter.convert_file(src, dst)

    # Actions that would keep the profile from loading are reported and left out.
    assert [issue.split(": ", 1)[1] for issue in report.issues] == [
        "sound file 'missing.wav' not found, skipped",
        "text to speech without text, skipped",
        "profile 'missing.xml' not found, skipped",
        "map to keyboard without keys, skipped",
    ]

    _, tags = r16_remaps(_load(dst))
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
