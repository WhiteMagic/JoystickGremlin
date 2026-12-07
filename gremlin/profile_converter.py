# SPDX-License-Identifier: GPL-3.0-only

"""Converts a Joystick Gremlin R13 profile (version 9) to the current R16 format.

The profile is rebuilt using R16's own classes and written by Profile.to_xml(),
so the output is always in exactly the shape R16 itself would save.

R13 shape: mappings live inside each device/mode, a control holds one or more
<container>, each with one or more <action-set>:

    <device device-guid="{...}" name="Twin J" label="Front">
        <mode name="AA" inherit="BSB">
            <button description="ECM POWER UP" id="7">
                <container type="basic">          (or tempo, smart_toggle, ...)
                    <action-set>
                        <remap button="119" vjoy="1"/>
                    </action-set>
                </container>
            </button>

R16 shape: one flat <input> per (device, mode, input) whose <root-action>
entries point at "root" actions in a shared <library>; each root is one action
sequence and lists its child actions by id, containers (tempo, chain, ...) list
theirs in named sub-lists. Modes are a single global tree:

    <inputs><input>
        <device-id>0010ffd0-...</device-id><input-type>button</input-type>
        <mode>BSB</mode><input-id>7</input-id>
        <root-action>{uuid}</root-action>
    </input></inputs>
    <library><action id="{uuid}" type="root">...</action>...</library>
    <modes><mode>BSB</mode><mode parent="BSB">AA</mode></modes>

Mapping of R13 constructs:

    container basic / tempo / smart_toggle / hat_buttons / chain
                                -> one action sequence each; non-basic containers
                                   become the matching R16 container action
    remap                       -> map-to-vjoy
    switch-mode / temporary-mode-switch / previous-mode / cycle-modes
                                -> change-mode (Switch / Temporary / Previous / Cycle)
    macro, map-to-keyboard, map-to-mouse, response-curve, play-sound,
    text-to-speech, load-profile, pause / resume / toggle-pause
                                -> the R16 action of the same name
    activation-condition        -> "action" pressed/released becomes the
                                   action's activation mode; joystick / vjoy /
                                   keyboard conditions wrap the action in a
                                   condition action
    virtual-button              -> virtual button action under the root, holding
                                   the sequence's actions
    control description         -> description action at the top of the root
    noop-only container         -> empty action sequence (still overrides
                                   inheritance)

R13 runs response curves before everything else in an action-set regardless
of where they appear; R16 runs a sequence in order, so curves are moved to the
front. Anything that cannot be converted is listed in the report rather than
dropped silently.
"""

from __future__ import annotations

import collections
import contextlib
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

import gremlin.ui.backend  # noqa: F401  (resolves action plugin import cycles)
from action_plugins.chain import ChainData
from action_plugins.change_mode import ChangeModeData, ChangeType
from action_plugins.condition import ConditionData
from action_plugins.condition import comparator as cmp
from action_plugins.condition import condition as cond
from action_plugins.description import DescriptionData
from action_plugins.hat_buttons import HatButtonsData
from action_plugins.load_profile import LoadProfileData
from action_plugins.macro import MacroData, MacroRepeatModes
from action_plugins.map_to_keyboard import MapToKeyboardData
from action_plugins.map_to_mouse import MapToMouseData, MapToMouseMode
from action_plugins.map_to_vjoy import MapToVjoyData
from action_plugins.pause_resume import PauseResumeData, PauseResumeType
from action_plugins.play_sound import PlaySoundData
from action_plugins.response_curve import ResponseCurveData
from action_plugins.root import RootData
from action_plugins.smart_toggle import SmartToggleData
from action_plugins.tempo import TempoData
from action_plugins.text_to_speech import TextToSpeechData
from action_plugins.virtual_button import VirtualButtonData
from gremlin import (
    error,
    keyboard,
    macro,
    profile,
    shared_state,
    spline,
)
from gremlin.base_classes import AbstractActionData
from gremlin.types import (
    ActionActivationMode,
    AxisButtonDirection,
    AxisMode,
    DataInsertionMode,
    HatDirection,
    InputType,
    LogicalOperator,
    MouseButton,
)

LEGACY_VERSION = 9
CONTROL_KINDS = ("axis", "button", "hat", "key")

_KIND_TO_TYPE = {
    "axis": InputType.JoystickAxis,
    "button": InputType.JoystickButton,
    "hat": InputType.JoystickHat,
    "key": InputType.Keyboard,
}
_TYPE_TO_KIND = {v: k for k, v in _KIND_TO_TYPE.items()}


def profile_version(fpath: Path) -> int:
    """Returns the version of the profile stored in the given file.

    Only the root element is parsed, so this is cheap even for large profiles.

    Args:
        fpath: path to the profile file

    Returns:
        Profile version, 0 if the file has none
    """
    for _, elem in ElementTree.iterparse(str(fpath), events=("start",)):
        return int(elem.get("version", "0"))
    return 0


def converted_path(src: Path) -> Path:
    """Returns the path a converted copy of the given R13 profile is saved to."""
    return src.with_name(f"{src.stem}-R16{src.suffix}")


def report_path(dst: Path) -> Path:
    """Returns the path of the report accompanying a converted profile."""
    return dst.with_name(f"{dst.stem}.report.txt")


def convert_file(src: Path, dst: Path, block_uninherited: bool = True) -> Report:
    """Converts an R13 profile into an R16 one.

    Args:
        src: R13 profile to convert
        dst: path to write the R16 profile to
        block_uninherited: add empty action sequences where R13's per-device
            inheritance did not inherit but the global mode tree would

    Returns:
        Report listing everything that could not be converted
    """
    src_root = ElementTree.parse(str(src)).getroot()
    version = int(src_root.get("version", "0"))
    if version != LEGACY_VERSION:
        raise error.ProfileError(
            f"Expected profile version {LEGACY_VERSION}, got {version}."
        )

    report = Report()
    new_profile = Converter(src_root, report).convert(block_uninherited)
    with _current_profile(new_profile):
        new_profile.to_xml(dst)
    return report


@contextlib.contextmanager
def _current_profile(target: profile.Profile) -> Iterator[None]:
    """Temporarily makes the given profile the current one.

    Some actions look at the current profile when they are created, this
    keeps that from touching the profile loaded in the UI.
    """
    previous = shared_state.current_profile
    shared_state.current_profile = target
    try:
        yield
    finally:
        shared_state.current_profile = previous


def guid(text: str) -> uuid.UUID:
    return uuid.UUID(text.strip("{}"))


def as_bool(text: str | None) -> bool:
    return str(text).lower() == "true"


@dataclass
class Report:
    issues: list[str] = field(default_factory=list)
    counts: collections.Counter[str] = field(default_factory=collections.Counter)

    def __len__(self) -> int:
        return len(self.issues)

    def add(self, where: str, msg: str) -> None:
        self.issues.append(f"{where}: {msg}")

    def lines(self) -> list[str]:
        return [f"{len(self.issues)} issue(s)"] + self.issues

    def write(self, fpath: Path) -> None:
        fpath.write_text("\n".join(self.lines()) + "\n", encoding="utf-8")


@dataclass
class Ctx:
    """Where we are in the R13 profile, for report lines."""

    device: str
    mode: str
    kind: str
    input_id: str
    description: str

    def __str__(self) -> str:
        desc = f" ({self.description})" if self.description else ""
        return f"{self.device} / {self.mode} / {self.kind} {self.input_id}{desc}"


@dataclass
class AxisButtonSpec:
    """Settings of a virtual button on an axis."""

    lower_limit: float
    upper_limit: float
    direction: AxisButtonDirection


@dataclass
class HatButtonSpec:
    """Settings of a virtual button on a hat."""

    directions: list[HatDirection]


type VirtualButtonSpec = AxisButtonSpec | HatButtonSpec


@dataclass
class Sequence:
    """An action sequence under construction.

    Actions are added to target, which is the root itself or, for virtual
    buttons, the virtual button action directly below the root.
    """

    root: RootData
    target: RootData | VirtualButtonData


def _input_id(ctrl: ElementTree.Element) -> int | tuple[int, bool]:
    if ctrl.tag == "key":
        return (int(ctrl.get("id", "0")), as_bool(ctrl.get("extended")))
    return int(ctrl.get("id", "0"))


class Converter:
    """Builds an R16 profile from the root element of an R13 profile."""

    def __init__(self, src: ElementTree.Element, report: Report) -> None:
        self.src = src
        self.report = report
        self.profile = profile.Profile()
        self.library = self.profile.library

    # -- action factory -----------------------------------------------------

    def new[T: AbstractActionData](self, cls: type[T], behavior: InputType) -> T:
        """Create an action the way PluginManager.create_instance does."""
        action = cls(behavior)
        action.action_label = cls.name
        self.library.add_action(action)
        self.report.counts[cls.tag] += 1
        return action

    def new_sequence(
        self,
        item: profile.InputItem,
        virtual_button: VirtualButtonSpec | None = None,
    ) -> Sequence:
        """Add an action sequence to the item, the shape profile_migration
        gives virtual buttons."""
        assert item.input_type is not None
        root = self.new(RootData, item.input_type)
        item.action_sequences.append(root)
        if virtual_button is None:
            return Sequence(root, root)

        vb = self.new(VirtualButtonData, item.input_type)
        if isinstance(virtual_button, AxisButtonSpec):
            vb.lower_limit = virtual_button.lower_limit
            vb.upper_limit = virtual_button.upper_limit
            vb.direction = virtual_button.direction
        else:
            vb.hat_directions = list(virtual_button.directions)
        root.insert_action(vb, "children")
        return Sequence(root, vb)

    def input_item(
        self,
        dev_id: uuid.UUID,
        input_type: InputType,
        input_id: int | tuple[int, bool],
        mode: str,
    ) -> profile.InputItem:
        item = self.profile.get_input_item(
            dev_id, input_type, input_id, mode, create_if_missing=True
        )
        assert item is not None
        return item

    @staticmethod
    def add_child(
        seq: Sequence,
        action: AbstractActionData,
        mode: DataInsertionMode = DataInsertionMode.Append,
    ) -> None:
        seq.target.insert_action(action, "children", mode)

    # -- modes / settings / devices -----------------------------------------

    def mode_tree(self) -> dict[str, str | None]:
        """Global parent per mode: the most common non-empty R13 inherit."""
        votes: dict[str, collections.Counter[str]] = collections.defaultdict(
            collections.Counter
        )
        order: list[str] = []
        for dev in self._devices():
            for m in dev.findall("mode"):
                name = m.get("name", "")
                if name not in order:
                    order.append(name)
                if m.get("inherit"):
                    votes[name][m.get("inherit", "")] += 1
        return {
            name: (votes[name].most_common(1)[0][0] if votes[name] else None)
            for name in order
        }

    def setup_modes(self, tree: dict[str, str | None]) -> None:
        modes = self.profile.modes
        for name in tree:
            if not modes.mode_exists(name):
                modes.add_mode(name)
        for name, parent in tree.items():
            if parent:
                modes.set_parent(name, parent)
        if "Default" not in tree and modes.mode_exists("Default"):
            modes.delete_mode("Default")

    def setup_settings(self) -> None:
        s = self.src.find("settings")
        if s is None:
            return
        if startup_mode := s.findtext("startup-mode"):
            self.profile.settings.startup_mode = startup_mode
        if default_delay := s.findtext("default-delay"):
            self.profile.settings.macro_default_delay = float(default_delay)

    def setup_devices(self) -> None:
        for dev in self._devices():
            dev_id = guid(dev.get("device-guid", ""))
            name = dev.get("name", "").strip()
            self.profile.device_database.devices[dev_id] = profile.DeviceInfo(
                dev_id, name
            )

    def _devices(self) -> list[ElementTree.Element]:
        devices = self.src.find("devices")
        return list(devices) if devices is not None else []

    # -- main loop ----------------------------------------------------------

    def convert(self, block_uninherited: bool) -> profile.Profile:
        with _current_profile(self.profile):
            self._convert(block_uninherited)
        return self.profile

    def _convert(self, block_uninherited: bool) -> None:
        tree = self.mode_tree()
        self.setup_modes(tree)
        self.setup_settings()
        self.setup_devices()

        for dev in self._devices():
            dev_id = guid(dev.get("device-guid", ""))
            dev_name = " ".join(
                x for x in (dev.get("name", "").strip(), dev.get("label")) if x
            )
            for m in dev.findall("mode"):
                for ctrl in m:
                    if ctrl.tag not in CONTROL_KINDS or ctrl.find("container") is None:
                        continue
                    ctx = Ctx(
                        dev_name,
                        m.get("name", ""),
                        ctrl.tag,
                        ctrl.get("id", ""),
                        ctrl.get("description", ""),
                    )
                    self.convert_control(dev_id, ctrl, ctx)
            self.check_inheritance(dev, dev_id, dev_name, tree, block_uninherited)

        # vJoy-as-input mappings; R16 configures those differently, so only
        # list them.
        vjoy_devices = self.src.find("vjoy-devices")
        for dev in vjoy_devices if vjoy_devices is not None else []:
            for m in dev.findall("mode"):
                for ctrl in m:
                    if ctrl.find("container") is None:
                        continue
                    tags = sorted({a.tag for s in ctrl.iter("action-set") for a in s})
                    ctx = Ctx(
                        f"vJoy {dev.get('label')}",
                        m.get("name", ""),
                        ctrl.tag,
                        ctrl.get("id", ""),
                        ctrl.get("description", ""),
                    )
                    self.report.add(
                        str(ctx),
                        f"vJoy-as-input mapping not converted: {', '.join(tags)}",
                    )

    def convert_control(
        self, dev_id: uuid.UUID, ctrl: ElementTree.Element, ctx: Ctx
    ) -> None:
        input_type = _KIND_TO_TYPE[ctrl.tag]
        item = self.input_item(dev_id, input_type, _input_id(ctrl), ctx.mode)
        first = True
        for container in ctrl.findall("container"):
            seq = self.convert_container(item, input_type, container, ctx)
            if seq is not None and first and ctx.description:
                desc = self.new(DescriptionData, input_type)
                desc.description = ctx.description
                seq.root.insert_action(desc, "children", DataInsertionMode.Prepend)
            first = first and seq is None

    # -- containers ---------------------------------------------------------

    def convert_container(
        self,
        item: profile.InputItem,
        input_type: InputType,
        container: ElementTree.Element,
        ctx: Ctx,
    ) -> Sequence | None:
        ctype = container.get("type", "basic")
        sets = container.findall("action-set")
        if container.find("activation-condition") is not None:
            self.report.add(
                str(ctx), f"container-level activation-condition on '{ctype}' ignored"
            )

        behavior = input_type
        virtual_button: VirtualButtonSpec | None = None
        vb = container.find("virtual-button")
        if vb is not None and input_type == InputType.JoystickAxis:
            lo, hi = sorted(
                (float(vb.get("lower-limit", "-1")), float(vb.get("upper-limit", "1")))
            )
            virtual_button = AxisButtonSpec(
                lo,
                hi,
                {
                    "anywhere": AxisButtonDirection.Anywhere,
                    "below": AxisButtonDirection.Below,
                    "above": AxisButtonDirection.Above,
                }.get(vb.get("direction", "anywhere"), AxisButtonDirection.Anywhere),
            )
            behavior = InputType.JoystickButton
        elif vb is not None and input_type == InputType.JoystickHat:
            dirs = [
                HatDirection.to_enum(d.get("direction") or d.text or "") for d in vb
            ]
            # Drop repeated directions, keeping their order.
            virtual_button = HatButtonSpec(list(dict.fromkeys(dirs)))
            behavior = InputType.JoystickButton

        def first_set(index: int) -> ElementTree.Element | None:
            return sets[index] if len(sets) > index else None

        if ctype == "basic":
            actions = self.convert_set(first_set(0), behavior, ctx)
            only_noop = sets and all(a.tag == "noop" for s in sets for a in s)
            if not actions and not only_noop:
                return None
            seq = self.new_sequence(item, virtual_button)
            for a in actions:
                self.add_child(seq, a)
            return seq

        if ctype == "tempo":
            tempo = self.new(TempoData, behavior)
            tempo.short_actions = self.convert_set(first_set(0), behavior, ctx)
            tempo.long_actions = self.convert_set(first_set(1), behavior, ctx)
            tempo.threshold = round(float(container.get("delay", "0.5")), 4)
            tempo.activate_on = container.get("activate-on", "release")
            return self.wrap(item, virtual_button, tempo)

        if ctype == "smart_toggle":
            toggle = self.new(SmartToggleData, behavior)
            toggle.children = self.convert_set(first_set(0), behavior, ctx)
            toggle.delay = round(float(container.get("delay", "0.5")), 4)
            return self.wrap(item, virtual_button, toggle)

        if ctype == "hat_buttons":
            count = int(container.get("button-count", "4"))
            hb = self.new(HatButtonsData, input_type)
            hb.button_count = count
            names = HatButtonsData.name_list[count]
            hb.direction = {n: [] for n in names}
            for name, s in zip(names, sets, strict=False):
                hb.direction[name] = self.convert_set(s, InputType.JoystickButton, ctx)
            return self.wrap(item, None, hb)

        if ctype == "chain":
            chain = self.new(ChainData, behavior)
            chain.chain_sequences = [
                self.convert_set(s, behavior, ctx) for s in sets
            ] or [[]]
            chain.timeout = float(container.get("timeout", "0.0"))
            return self.wrap(item, virtual_button, chain)

        self.report.add(str(ctx), f"container type '{ctype}' not supported, skipped")
        return None

    def wrap(
        self,
        item: profile.InputItem,
        virtual_button: VirtualButtonSpec | None,
        action: AbstractActionData,
    ) -> Sequence:
        seq = self.new_sequence(item, virtual_button)
        self.add_child(seq, action)
        return seq

    # -- action sets --------------------------------------------------------

    def convert_set(
        self, aset: ElementTree.Element | None, behavior: InputType, ctx: Ctx
    ) -> list[AbstractActionData]:
        if aset is None:
            return []
        # R13 applies response curves first regardless of their position.
        elems = [a for a in aset if a.tag == "response-curve"] + [
            a for a in aset if a.tag != "response-curve"
        ]
        out = []
        for elem in elems:
            fn: Callable[..., AbstractActionData | None] | None = getattr(
                self, "a_" + elem.tag.replace("-", "_"), None
            )
            if fn is None:
                self.report.add(str(ctx), f"action '{elem.tag}' not supported, skipped")
                continue
            action = fn(elem, behavior, ctx)
            if action is None:
                continue
            out.append(self.apply_condition(elem, action, behavior, ctx))
        return out

    def apply_condition(
        self,
        elem: ElementTree.Element,
        action: AbstractActionData,
        behavior: InputType,
        ctx: Ctx,
    ) -> AbstractActionData:
        ac = elem.find("activation-condition")
        if ac is None or len(ac) == 0:
            return action

        conds = list(ac)
        action_conds = [c for c in conds if c.get("condition-type") == "action"]
        other = [c for c in conds if c.get("condition-type") != "action"]

        if action_conds:
            comps = {c.get("comparison") for c in action_conds}
            if comps == {"pressed"}:
                action.activation_mode = ActionActivationMode.Press
            elif comps == {"released"}:
                action.activation_mode = ActionActivationMode.Release
            else:
                self.report.add(
                    str(ctx),
                    f"'{elem.tag}' action condition {sorted(map(str, comps))} "
                    "not converted",
                )

        if not other:
            return action

        wrapper = self.new(ConditionData, behavior)
        wrapper.logical_operator = (
            LogicalOperator.Any if ac.get("rule") == "any" else LogicalOperator.All
        )
        for c in other:
            built = self.build_condition(c, ctx)
            if built is not None:
                wrapper.conditions.append(built)
        wrapper.true_actions = [action]
        return wrapper

    def build_condition(
        self, c: ElementTree.Element, ctx: Ctx
    ) -> cond.AbstractCondition | None:
        ctype = c.get("condition-type")
        input_kind = c.get("input", "")
        comparison = c.get("comparison")

        comp: cmp.AbstractComparator | None = None
        if input_kind == "button" or ctype == "keyboard":
            comp = cmp.PressedComparator(comparison == "pressed")
        elif input_kind == "axis":
            comp = cmp.RangeComparator(
                float(c.get("range-low", -1.0)), float(c.get("range-high", 1.0))
            )
        elif input_kind == "hat":
            comp = cmp.DirectionComparator([HatDirection.to_enum(comparison or "")])
        if comp is None:
            self.report.add(
                str(ctx), f"condition on '{input_kind}' input not converted"
            )
            return None

        obj: cond.AbstractCondition
        if ctype == "joystick":
            obj = cond.JoystickCondition()
            obj._states = [
                cond.JoystickCondition.State(
                    guid(c.get("device-guid", "")),
                    _KIND_TO_TYPE[input_kind],
                    int(c.get("id", "0")),
                )
            ]
        elif ctype == "vjoy":
            obj = cond.VJoyCondition()
            obj._states = [
                cond.VJoyCondition.State(
                    int(c.get("vjoy-id", "1")),
                    _KIND_TO_TYPE[input_kind],
                    int(c.get("id", "0")),
                )
            ]
        elif ctype == "keyboard":
            obj = cond.KeyboardCondition()
            obj._states = [
                cond.KeyboardCondition.State(
                    int(c.get("scan-code", "0")), as_bool(c.get("extended"))
                )
            ]
        else:
            self.report.add(str(ctx), f"condition type '{ctype}' not converted")
            return None
        obj._comparator = comp
        return obj

    # -- individual actions (a_<r13 tag>) -----------------------------------

    def a_noop(self, e: ElementTree.Element, behavior: InputType, ctx: Ctx) -> None:
        return None

    def a_remap(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> MapToVjoyData:
        a = self.new(MapToVjoyData, behavior)
        a.vjoy_device_id = int(e.get("vjoy", "1"))
        if (axis := e.get("axis")) is not None:
            a.vjoy_input_type = InputType.JoystickAxis
            a.vjoy_input_id = int(axis)
            a.axis_mode = (
                AxisMode.Relative
                if e.get("axis-type") == "relative"
                else AxisMode.Absolute
            )
            a.axis_scaling = float(e.get("axis-scaling", "1.0"))
        elif (hat := e.get("hat")) is not None:
            a.vjoy_input_type = InputType.JoystickHat
            a.vjoy_input_id = int(hat)
        else:
            a.vjoy_input_type = InputType.JoystickButton
            a.vjoy_input_id = int(e.get("button", "1"))
        return a

    def _change_mode(
        self, behavior: InputType, change_type: ChangeType, targets: list[str]
    ) -> ChangeModeData:
        a = self.new(ChangeModeData, behavior)
        a._change_type = change_type
        a._target_modes = list(targets)
        return a

    def a_switch_mode(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> ChangeModeData:
        return self._change_mode(behavior, ChangeType.Switch, [e.get("name", "")])

    def a_temporary_mode_switch(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> ChangeModeData:
        return self._change_mode(behavior, ChangeType.Temporary, [e.get("name", "")])

    def a_previous_mode(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> ChangeModeData:
        return self._change_mode(behavior, ChangeType.Previous, [])

    def a_cycle_modes(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> ChangeModeData:
        return self._change_mode(
            behavior, ChangeType.Cycle, [m.get("name", "") for m in e.iter("mode")]
        )

    def a_play_sound(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> PlaySoundData:
        a = self.new(PlaySoundData, behavior)
        a.sound_filename = e.get("file", "")
        a.sound_volume = int(e.get("volume", "50"))
        return a

    def a_text_to_speech(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> TextToSpeechData:
        a = self.new(TextToSpeechData, behavior)
        a.text = e.get("text", "")
        return a

    def a_load_profile(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> LoadProfileData:
        a = self.new(LoadProfileData, behavior)
        a.profile_filename = e.get("file", "")
        return a

    def _pause_resume(self, behavior: InputType, op: str) -> PauseResumeData:
        a = self.new(PauseResumeData, behavior)
        a.operation = getattr(PauseResumeType, op)
        return a

    def a_pause(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> PauseResumeData:
        return self._pause_resume(behavior, "Pause")

    def a_resume(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> PauseResumeData:
        return self._pause_resume(behavior, "Resume")

    def a_toggle_pause(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> PauseResumeData:
        return self._pause_resume(behavior, "Toggle")

    def a_map_to_keyboard(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> MapToKeyboardData:
        a = self.new(MapToKeyboardData, behavior)
        a.keys = [
            keyboard.key_from_code(
                int(k.get("scan-code", "0")), as_bool(k.get("extended"))
            )
            for k in e.iter("key")
        ]
        return a

    def a_map_to_mouse(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> MapToMouseData:
        a = self.new(MapToMouseData, behavior)
        if as_bool(e.get("motion-input")):
            a.mode = MapToMouseMode.Motion
            a.direction = int(float(e.get("direction", "0")))
            a.min_speed = int(float(e.get("min-speed", "5")))
            a.max_speed = int(float(e.get("max-speed", "15")))
            a.time_to_max_speed = float(e.get("time-to-max-speed", "1.0"))
        else:
            a.mode = MapToMouseMode.Button
            a.button = MouseButton(int(e.get("button-id", "1")))
        return a

    def a_response_curve(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> ResponseCurveData:
        a = self.new(ResponseCurveData, behavior)
        dz = e.find("deadzone")
        if dz is not None:
            a.deadzone = [
                float(dz.get(k, "0"))
                for k in ("low", "center-low", "center-high", "high")
            ]
        mapping = e.find("mapping")
        if mapping is None:
            return a
        points = [
            (float(p.get("x", "0")), float(p.get("y", "0")))
            for p in mapping.iter("control-point")
        ]
        mtype = mapping.get("type")
        if mtype == "cubic-bezier-spline":
            a.curve = spline.CubicBezierSpline(points)
        elif mtype == "cubic-spline":
            a.curve = spline.CubicSpline(sorted(points))
        elif mtype in ("piecewise-linear", "linear"):
            a.curve = spline.PiecewiseLinear(sorted(points))
        else:
            self.report.add(
                str(ctx), f"response curve type '{mtype}' unknown, kept as linear"
            )
        return a

    def a_macro(
        self, e: ElementTree.Element, behavior: InputType, ctx: Ctx
    ) -> MacroData:
        a = self.new(MacroData, behavior)
        props = e.find("properties")
        if props is not None:
            a.is_exclusive = props.find("exclusive") is not None
            rep = props.find("repeat")
            if rep is not None:
                a.repeat_mode = MacroRepeatModes.lookup(rep.get("type", "single"))
                a.repeat_data.delay = float(rep.get("delay", "0.1"))
                if count := rep.get("count"):
                    a.repeat_data.count = int(count)
        actions = e.find("actions")
        for step in actions if actions is not None else []:
            tag = step.tag
            if tag == "key":
                key = keyboard.key_from_code(
                    int(step.get("scan-code", "0")), as_bool(step.get("extended"))
                )
                a.actions.append(macro.KeyAction(key, as_bool(step.get("press"))))
            elif tag == "pause":
                a.actions.append(macro.PauseAction(float(step.get("duration", "0"))))
            elif tag == "vjoy":
                itype = _KIND_TO_TYPE[step.get("input-type", "")]
                a.actions.append(
                    macro.VJoyAction(
                        int(step.get("vjoy-id", "1")),
                        itype,
                        int(step.get("input-id", "1")),
                        _macro_value(itype, step),
                        _axis_mode(step),
                    )
                )
            elif tag == "joystick":
                itype = _KIND_TO_TYPE[step.get("input-type", "")]
                a.actions.append(
                    macro.JoystickAction(
                        guid(step.get("device-guid", "")),
                        itype,
                        int(step.get("input-id", "1")),
                        _macro_value(itype, step),
                        _axis_mode(step),
                    )
                )
            elif tag == "mouse":
                if (button := step.get("button")) is not None:
                    a.actions.append(
                        macro.MouseButtonAction(
                            MouseButton(int(button)), as_bool(step.get("press"))
                        )
                    )
                else:
                    a.actions.append(
                        macro.MouseMotionAction(
                            float(step.get("dx", 0)), float(step.get("dy", 0))
                        )
                    )
            else:
                self.report.add(str(ctx), f"macro step '{tag}' not supported, skipped")
        return a

    # -- inheritance differences --------------------------------------------

    def check_inheritance(
        self,
        dev: ElementTree.Element,
        dev_id: uuid.UUID,
        dev_name: str,
        tree: dict[str, str | None],
        block: bool,
    ) -> None:
        """Report (or block) inputs a global mode tree would newly inherit."""
        modes = {m.get("name", ""): m for m in dev.findall("mode")}

        def mapped(mode_name: str) -> dict[tuple[str, str], ElementTree.Element]:
            m = modes.get(mode_name)
            if m is None:
                return {}
            return {
                (c.tag, c.get("id", "")): c
                for c in m
                if c.tag in CONTROL_KINDS and c.find("container") is not None
            }

        def r13_parent(mode_name: str) -> str | None:
            m = modes.get(mode_name)
            return m.get("inherit") if m is not None else None

        def inherited(
            start: str, parent: Callable[[str], str | None]
        ) -> dict[tuple[str, str], ElementTree.Element]:
            out: dict[tuple[str, str], ElementTree.Element] = {}
            p = parent(start)
            while p:
                for k, v in mapped(p).items():
                    out.setdefault(k, v)
                p = parent(p)
            return out

        for name, m in modes.items():
            if m.get("inherit") == tree.get(name):
                continue
            own = mapped(name)
            via_global = inherited(name, tree.get)
            via_r13 = inherited(name, r13_parent)
            leaks = [k for k in via_global if k not in own and k not in via_r13]
            if not leaks:
                continue
            ids = ", ".join(
                f"{k} {i}" for k, i in sorted(leaks, key=lambda x: (x[0], int(x[1])))
            )
            action = (
                "blocked with empty action sequences"
                if block
                else "may inherit via the global mode tree"
            )
            self.report.add(
                f"{dev_name} / {name}",
                f"R13 inherit={m.get('inherit')!r}, global parent={tree.get(name)!r}; "
                f"{len(leaks)} inputs {action}: {ids}",
            )
            if block:
                for kind, cid in leaks:
                    item = self.input_item(
                        dev_id,
                        _KIND_TO_TYPE[kind],
                        _input_id(ElementTree.Element(kind, id=cid)),
                        name,
                    )
                    if not item.action_sequences:
                        self.new_sequence(item)


def _macro_value(
    itype: InputType, step: ElementTree.Element
) -> float | tuple[int, int] | bool:
    raw = step.get("value", "")
    if itype == InputType.JoystickAxis:
        return float(raw)
    if itype == InputType.JoystickHat:
        x, y = (int(v) for v in raw.strip("()").split(","))
        return (x, y)
    return as_bool(raw)


def _axis_mode(step: ElementTree.Element) -> AxisMode:
    return (
        AxisMode.Relative if step.get("axis-type") == "relative" else AxisMode.Absolute
    )


# ---------------------------------------------------------------------------
# Verification

type RemapKey = tuple[uuid.UUID, str, str, str, int, str, int]


def r13_remaps(src: ElementTree.Element) -> collections.Counter[RemapKey]:
    """Counts every vJoy remap in an R13 profile."""
    out: collections.Counter[RemapKey] = collections.Counter()
    devices = src.find("devices")
    for dev in devices if devices is not None else []:
        dev_id = guid(dev.get("device-guid", ""))
        for m in dev.findall("mode"):
            for ctrl in m:
                if ctrl.tag not in CONTROL_KINDS:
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
    """Counts every vJoy remap, and every action by tag, in an R16 profile."""
    remaps: collections.Counter[RemapKey] = collections.Counter()
    tags: collections.Counter[str] = collections.Counter()

    def walk(action: AbstractActionData, key: tuple[uuid.UUID, str, str, str]) -> None:
        tags[action.tag] += 1
        if isinstance(action, MapToVjoyData):
            remaps[
                key
                + (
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


def verify(
    src: ElementTree.Element, dst: Path, report: Report
) -> tuple[bool, collections.Counter[str]]:
    """Reloads a converted profile and checks every R13 remap survived.

    Returns:
        Whether all remaps match, and the action count by tag of the output
    """
    prof = profile.Profile()
    with _current_profile(prof):
        prof.from_xml(dst)
    want = r13_remaps(src)
    got, tags = r16_remaps(prof)
    missing = want - got
    extra = got - want
    for k in missing:
        report.add("verify", f"remap missing in output: {k}")
    for k in extra:
        report.add("verify", f"unexpected remap in output: {k}")
    return not (missing or extra), tags
