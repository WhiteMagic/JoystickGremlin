# SPDX-License-Identifier: GPL-3.0-only

"""Converts a Joystick Gremlin R13 profile (version 9) to the current format.

The converter writes a profile in the R14 format (profile version 14) as plain
XML and lets profile_migration bring it up to the current version. It does not
use any action or profile class, so changes to those cannot break it, a new
profile version only needs a migration step.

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

R14 shape: one flat <input> per (device, mode, input) whose
<action-configuration> entries point at "root" actions in a shared <library>;
each root is one action sequence and lists its child actions by id, containers
(tempo, chain, ...) list theirs in named sub-lists. Modes are a single global
tree:

    <inputs><input>
        <device-id>0010ffd0-...</device-id><input-type>button</input-type>
        <mode>BSB</mode><input-id>7</input-id>
        <action-configuration>
            <root-action>{uuid}</root-action><behavior>button</behavior>
        </action-configuration>
    </input></inputs>
    <library><action id="{uuid}" type="root">...</action>...</library>
    <modes><mode>BSB</mode><mode parent="BSB">AA</mode></modes>

Mapping of R13 constructs:

    container basic / tempo / smart_toggle / hat_buttons / chain
                                -> one action sequence each; non-basic containers
                                   become the matching container action
    remap                       -> map-to-vjoy
    switch-mode / temporary-mode-switch / previous-mode / cycle-modes
                                -> change-mode (Switch / Temporary / Previous / Cycle)
    macro, map-to-keyboard, map-to-mouse, response-curve, play-sound,
    text-to-speech, load-profile, pause / resume / toggle-pause
                                -> the action of the same name
    activation-condition        -> "action" pressed/released becomes the
                                   action's activation mode; joystick / vjoy /
                                   keyboard conditions wrap the action in a
                                   condition action
    virtual-button              -> virtual button of the action configuration
    control description         -> description action at the top of the sequence
    noop-only container         -> empty action sequence (still overrides
                                   inheritance)

R13 runs response curves before everything else in an action-set regardless
of where they appear; a sequence runs in order, so curves are moved to the
front. Anything that cannot be converted is listed in the report rather than
dropped silently.

Text to speech did not exist in R14, its action is written in the current
format.
"""

from __future__ import annotations

import collections
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from xml.dom import minidom
from xml.etree import ElementTree

from gremlin import error, profile_migration, util

LEGACY_VERSION = 9
OUTPUT_VERSION = 14
CONTROL_KINDS = ("axis", "button", "hat", "key")

# Names used by the R14 format.
_HAT_DIRECTIONS = (
    "center",
    "north",
    "north-east",
    "east",
    "south-east",
    "south",
    "south-west",
    "west",
    "north-west",
)
_HAT_VALUES = {
    (0, 0): "center",
    (0, 1): "north",
    (1, 1): "north-east",
    (1, 0): "east",
    (1, -1): "south-east",
    (0, -1): "south",
    (-1, -1): "south-west",
    (-1, 0): "west",
    (-1, 1): "north-west",
}
_AXIS_BUTTON_DIRECTIONS = ("anywhere", "below", "above")
_MOUSE_BUTTONS = {
    1: "Left",
    2: "Right",
    3: "Middle",
    4: "Forward",
    5: "Back",
    10: "Wheel Up",
    11: "Wheel Down",
}
_MACRO_REPEAT_MODES = {
    "single": "Single",
    "count": "Count",
    "toggle": "Toggle",
    "hold": "Hold",
}
_HAT_BUTTON_NAMES = {
    4: ["North", "East", "South", "West", "Center"],
    8: [
        "North",
        "North-East",
        "East",
        "South-East",
        "South",
        "South-West",
        "West",
        "North-West",
        "Center",
    ],
}
_DEFAULT_START_MODE = "Use Heuristic"
_DEFAULT_MACRO_DELAY = 0.05
_TTS_DEFAULT_QUEUE_MODE = "queue-back"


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


def app_release() -> int:
    """Returns the release of the running application, e.g. 16 for 16.2.0."""
    return util.parse_version(util.get_code_version())[0]


def converted_path(src: Path) -> Path:
    """Returns the path a converted copy of the given R13 profile is saved to."""
    return src.with_name(f"{src.stem}-R{app_release()}{src.suffix}")


def report_path(dst: Path) -> Path:
    """Returns the path of the report accompanying a converted profile."""
    return dst.with_name(f"{dst.stem}.report.txt")


def convert_file(src: Path, dst: Path, block_uninherited: bool = True) -> Report:
    """Converts an R13 profile into one of the current version.

    Args:
        src: R13 profile to convert
        dst: path to write the converted profile to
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
    root = Converter(src_root, report).convert(block_uninherited)
    # The converted file is not a user's profile to back up.
    profile_migration.migrate_profile(root, dst, backup=False)

    ugly_xml = ElementTree.tostring(root, encoding="utf-8")
    dom_xml = minidom.parseString(ugly_xml)
    with open(dst, "w", encoding="utf-8-sig") as out:
        out.write(dom_xml.toprettyxml(indent="    "))
    return report


def guid(text: str) -> uuid.UUID:
    return uuid.UUID(text.strip("{}"))


def as_bool(text: str | None) -> bool:
    return str(text).lower() == "true"


def hat_name(text: str) -> str:
    """Returns the R14 name of a hat direction given by name or as "(x, y)"."""
    name = text.strip().lower()
    if name in _HAT_DIRECTIONS:
        return name
    try:
        x, y = (int(v) for v in name.strip("()").split(","))
        return _HAT_VALUES[x, y]
    except (ValueError, KeyError):
        raise error.ProfileError(f"Invalid hat direction '{text}'") from None


# -- XML building blocks of the R14 format ----------------------------------


def _text_element(name: str, text: str) -> ElementTree.Element:
    elem = ElementTree.Element(name)
    elem.text = text
    return elem


def _prop(name: str, value: object, type_name: str) -> ElementTree.Element:
    node = ElementTree.Element("property", {"type": type_name})
    node.append(_text_element("name", name))
    node.append(_text_element("value", str(value)))
    return node


def _str(name: str, value: str) -> ElementTree.Element:
    return _prop(name, value, "string")


def _int(name: str, value: int) -> ElementTree.Element:
    return _prop(name, int(value), "int")


def _float(name: str, value: float) -> ElementTree.Element:
    return _prop(name, float(value), "float")


def _bool(name: str, value: bool) -> ElementTree.Element:
    return _prop(name, bool(value), "bool")


def _hat(name: str, value: str) -> ElementTree.Element:
    return _prop(name, hat_name(value), "hat_direction")


def _kind(name: str, kind: str) -> ElementTree.Element:
    return _prop(name, kind, "input_type")


def _node(name: str, *children: ElementTree.Element) -> ElementTree.Element:
    node = ElementTree.Element(name)
    node.extend(children)
    return node


def _ids(name: str, ids: list[uuid.UUID]) -> ElementTree.Element:
    return _node(name, *(_text_element("action-id", str(i)) for i in ids))


def _axis_mode(step: ElementTree.Element) -> str:
    return "relative" if step.get("axis-type") == "relative" else "absolute"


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
class Sequence:
    """An action sequence under construction."""

    children: list[uuid.UUID] = field(default_factory=list)
    virtual_button: ElementTree.Element | None = None


def _input_id(ctrl: ElementTree.Element) -> int:
    """Returns the id of an input as stored in the R14 <input-id> element."""
    if ctrl.tag == "key":
        scan_code = int(ctrl.get("id", "0"))
        return (int(as_bool(ctrl.get("extended"))) << 8) | scan_code
    return int(ctrl.get("id", "0"))


class Converter:
    """Builds the R14 profile XML from the root element of an R13 profile."""

    def __init__(self, src: ElementTree.Element, report: Report) -> None:
        self.src = src
        self.report = report
        self.library = ElementTree.Element("library")
        self.actions: dict[uuid.UUID, ElementTree.Element] = {}
        self.items: dict[tuple[uuid.UUID, str, str, int], ElementTree.Element] = {}

    # -- XML factories ------------------------------------------------------

    def new_action(
        self,
        tag: str,
        label: str,
        activation: str,
        *content: ElementTree.Element,
    ) -> uuid.UUID:
        """Adds an action to the library.

        Args:
            tag: type of the action
            label: label the UI gives a freshly created action of this type
            activation: activation mode a freshly created action of this type has
            content: type specific child nodes, the shared ones are appended
        """
        action_id = uuid.uuid4()
        node = ElementTree.Element("action", {"id": str(action_id), "type": tag})
        node.extend(content)
        node.append(_str("action-label", label))
        node.append(_prop("activation-mode", activation, "activation-mode"))
        self.library.append(node)
        self.actions[action_id] = node
        self.report.counts[tag] += 1
        return action_id

    def set_activation(self, action_id: uuid.UUID, activation: str) -> None:
        for prop in self.actions[action_id].findall("property"):
            if prop.findtext("name") == "activation-mode":
                value = prop.find("value")
                assert value is not None
                value.text = activation

    def input_item(
        self, dev_id: uuid.UUID, kind: str, input_id: int, mode: str
    ) -> ElementTree.Element:
        key = (dev_id, mode, kind, input_id)
        if key not in self.items:
            self.items[key] = _node(
                "input",
                _text_element("device-id", str(dev_id)),
                _text_element("input-type", kind),
                _text_element("mode", mode),
                _text_element("input-id", str(input_id)),
            )
        return self.items[key]

    def add_sequence(self, item: ElementTree.Element, kind: str, seq: Sequence) -> None:
        """Adds the sequence to the item, with its root action."""
        root_id = self.new_action(
            "root", "Root", "disallowed", _ids("actions", seq.children)
        )
        config = _node(
            "action-configuration",
            _text_element("root-action", str(root_id)),
            _text_element(
                "behavior", "button" if seq.virtual_button is not None else kind
            ),
        )
        if seq.virtual_button is not None:
            config.append(seq.virtual_button)
        item.append(config)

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

    def modes_node(self, tree: dict[str, str | None]) -> ElementTree.Element:
        parents: dict[str, str | None] = {}
        for name, parent in tree.items():
            if parent and parent not in tree:
                self.report.add(name, f"inherits from unknown mode '{parent}'")
                parent = None
            parents[name] = parent

        # Parents come before their children.
        node = ElementTree.Element("modes")

        def add(parent: str | None) -> None:
            for name, mode_parent in parents.items():
                if mode_parent != parent:
                    continue
                mode = _text_element("mode", name)
                if parent:
                    mode.set("parent", parent)
                node.append(mode)
                add(name)

        add(None)
        return node

    def settings_node(self) -> ElementTree.Element:
        startup_mode = _DEFAULT_START_MODE
        macro_delay = _DEFAULT_MACRO_DELAY
        if (s := self.src.find("settings")) is not None:
            startup_mode = s.findtext("startup-mode") or startup_mode
            if default_delay := s.findtext("default-delay"):
                macro_delay = float(default_delay)
        return _node(
            "settings",
            _text_element("startup-mode", startup_mode),
            _text_element("macro-default-delay", str(macro_delay)),
        )

    def devices_node(self) -> ElementTree.Element:
        node = ElementTree.Element("devices")
        for dev in self._devices():
            node.append(
                _node(
                    "device",
                    _text_element("device-id", str(guid(dev.get("device-guid", "")))),
                    _text_element("device-name", dev.get("name", "").strip()),
                )
            )
        return node

    def _devices(self) -> list[ElementTree.Element]:
        devices = self.src.find("devices")
        return list(devices) if devices is not None else []

    # -- main loop ----------------------------------------------------------

    def convert(self, block_uninherited: bool) -> ElementTree.Element:
        tree = self.mode_tree()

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

        # vJoy-as-input mappings; the current format configures those
        # differently, so only list them.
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

        root = ElementTree.Element("profile", {"version": str(OUTPUT_VERSION)})
        inputs = ElementTree.SubElement(root, "inputs")
        inputs.extend(
            item
            for item in self.items.values()
            if item.find("action-configuration") is not None
        )
        root.append(self.settings_node())
        root.append(ElementTree.Element("logical-device"))
        root.append(self.library)
        root.append(self.modes_node(tree))
        root.append(self.devices_node())
        return root

    def convert_control(
        self, dev_id: uuid.UUID, ctrl: ElementTree.Element, ctx: Ctx
    ) -> None:
        item = self.input_item(dev_id, ctrl.tag, _input_id(ctrl), ctx.mode)
        first = True
        for container in ctrl.findall("container"):
            seq = self.convert_container(container, ctx)
            if seq is not None and first and ctx.description:
                desc = self.new_action(
                    "description",
                    "Description",
                    "disallowed",
                    _str("description", ctx.description),
                )
                seq.children.insert(0, desc)
            if seq is not None:
                self.add_sequence(item, ctrl.tag, seq)
            first = first and seq is None

    # -- containers ---------------------------------------------------------

    def convert_container(
        self, container: ElementTree.Element, ctx: Ctx
    ) -> Sequence | None:
        ctype = container.get("type", "basic")
        sets = container.findall("action-set")
        if container.find("activation-condition") is not None:
            self.report.add(
                str(ctx), f"container-level activation-condition on '{ctype}' ignored"
            )

        seq = Sequence(virtual_button=self.virtual_button(container, ctx))

        def first_set(index: int) -> ElementTree.Element | None:
            return sets[index] if len(sets) > index else None

        if ctype == "basic":
            actions = self.convert_set(first_set(0), ctx)
            only_noop = sets and all(a.tag == "noop" for s in sets for a in s)
            if not actions and not only_noop:
                return None
            seq.children = actions
            return seq

        if ctype == "tempo":
            seq.children = [
                self.new_action(
                    "tempo",
                    "Tempo",
                    "disallowed",
                    _ids("short-actions", self.convert_set(first_set(0), ctx)),
                    _ids("long-actions", self.convert_set(first_set(1), ctx)),
                    _float("threshold", round(float(container.get("delay", "0.5")), 4)),
                    _str("activate-on", container.get("activate-on", "release")),
                )
            ]
            return seq

        if ctype == "smart_toggle":
            seq.children = [
                self.new_action(
                    "smart-toggle",
                    "Smart Toggle",
                    "disallowed",
                    _ids("actions", self.convert_set(first_set(0), ctx)),
                    _float("delay", round(float(container.get("delay", "0.5")), 4)),
                )
            ]
            return seq

        if ctype == "hat_buttons":
            count = int(container.get("button-count", "4"))
            names = _HAT_BUTTON_NAMES[count]
            directions = {n: [] for n in names}
            for name, s in zip(names, sets, strict=False):
                directions[name] = self.convert_set(s, ctx)
            seq.virtual_button = None
            seq.children = [
                self.new_action(
                    "hat-buttons",
                    "Hat as Buttons",
                    "disallowed",
                    _int("button-count", count),
                    *(_ids(name, ids) for name, ids in directions.items()),
                )
            ]
            return seq

        if ctype == "chain":
            chains = [self.convert_set(s, ctx) for s in sets] or [[]]
            seq.children = [
                self.new_action(
                    "chain",
                    "Chain",
                    "disallowed",
                    *(_ids(f"chain-{i}", ids) for i, ids in enumerate(chains)),
                    _float("timeout", float(container.get("timeout", "0.0"))),
                )
            ]
            return seq

        self.report.add(str(ctx), f"container type '{ctype}' not supported, skipped")
        return None

    def virtual_button(
        self, container: ElementTree.Element, ctx: Ctx
    ) -> ElementTree.Element | None:
        """Returns the <virtual-button> node for the container's virtual button."""
        vb = container.find("virtual-button")
        if vb is None:
            return None

        if ctx.kind == "axis":
            lo, hi = sorted(
                (float(vb.get("lower-limit", "-1")), float(vb.get("upper-limit", "1")))
            )
            direction = vb.get("direction", "anywhere")
            if direction not in _AXIS_BUTTON_DIRECTIONS:
                direction = "anywhere"
            return _node(
                "virtual-button",
                _text_element("lower-limit", str(lo)),
                _text_element("upper-limit", str(hi)),
                _text_element("axis-button-direction", direction),
            )
        if ctx.kind == "hat":
            names = [hat_name(d.get("direction") or d.text or "") for d in vb]
            # Drop repeated directions, keeping their order.
            return _node(
                "virtual-button",
                *(_text_element("hat-direction", n) for n in dict.fromkeys(names)),
            )
        return None

    # -- action sets --------------------------------------------------------

    def convert_set(
        self, aset: ElementTree.Element | None, ctx: Ctx
    ) -> list[uuid.UUID]:
        if aset is None:
            return []
        # R13 applies response curves first regardless of their position.
        elems = [a for a in aset if a.tag == "response-curve"] + [
            a for a in aset if a.tag != "response-curve"
        ]
        out = []
        for elem in elems:
            fn: Callable[..., uuid.UUID | None] | None = getattr(
                self, "a_" + elem.tag.replace("-", "_"), None
            )
            if fn is None:
                self.report.add(str(ctx), f"action '{elem.tag}' not supported, skipped")
                continue
            action_id = fn(elem, ctx)
            if action_id is None:
                continue
            out.append(self.apply_condition(elem, action_id, ctx))
        return out

    def apply_condition(
        self, elem: ElementTree.Element, action_id: uuid.UUID, ctx: Ctx
    ) -> uuid.UUID:
        ac = elem.find("activation-condition")
        if ac is None or len(ac) == 0:
            return action_id

        conds = list(ac)
        action_conds = [c for c in conds if c.get("condition-type") == "action"]
        other = [c for c in conds if c.get("condition-type") != "action"]

        if action_conds:
            comps = {c.get("comparison") for c in action_conds}
            if comps == {"pressed"}:
                self.set_activation(action_id, "press")
            elif comps == {"released"}:
                self.set_activation(action_id, "release")
            else:
                self.report.add(
                    str(ctx),
                    f"'{elem.tag}' action condition {sorted(map(str, comps))} "
                    "not converted",
                )

        if not other:
            return action_id

        built = [self.build_condition(c, ctx) for c in other]
        return self.new_action(
            "condition",
            "Condition",
            "both",
            _str("logical-operator", "any" if ac.get("rule") == "any" else "all"),
            *(node for node in built if node is not None),
            _ids("true-actions", [action_id]),
            _ids("false-actions", []),
        )

    def build_condition(
        self, c: ElementTree.Element, ctx: Ctx
    ) -> ElementTree.Element | None:
        ctype = c.get("condition-type")
        input_kind = c.get("input", "")
        comparison = c.get("comparison")

        comparator: ElementTree.Element | None = None
        if input_kind == "button" or ctype == "keyboard":
            comparator = _node(
                "comparator",
                _str("comparator-type", "pressed"),
                _bool("is-pressed", comparison == "pressed"),
            )
        elif input_kind == "axis":
            lo, hi = sorted(
                (float(c.get("range-low", -1.0)), float(c.get("range-high", 1.0)))
            )
            comparator = _node(
                "comparator",
                _str("comparator-type", "range"),
                _float("lower-limit", lo),
                _float("upper-limit", hi),
            )
        elif input_kind == "hat":
            comparator = _node(
                "comparator",
                _str("comparator-type", "direction"),
                _hat("direction", comparison or ""),
            )
        if comparator is None:
            self.report.add(
                str(ctx), f"condition on '{input_kind}' input not converted"
            )
            return None

        condition = _node("condition")
        if ctype == "joystick":
            condition.append(_str("condition-type", "joystick"))
            condition.append(comparator)
            condition.append(
                _node(
                    "input",
                    _prop("device-guid", guid(c.get("device-guid", "")), "uuid"),
                    _kind("input-type", input_kind),
                    _int("input-id", int(c.get("id", "0"))),
                )
            )
        elif ctype == "vjoy":
            condition.append(_str("condition-type", "vjoy"))
            condition.append(comparator)
            condition.extend(
                [
                    _int("vjoy-id", int(c.get("vjoy-id", "1"))),
                    _kind("input-type", input_kind),
                    _int("input-id", int(c.get("id", "0"))),
                ]
            )
        elif ctype == "keyboard":
            condition.append(_str("condition-type", "keyboard"))
            condition.append(comparator)
            condition.append(
                _node(
                    "input",
                    _int("scan-code", int(c.get("scan-code", "0"))),
                    _bool("is-extended", as_bool(c.get("extended"))),
                )
            )
        else:
            self.report.add(str(ctx), f"condition type '{ctype}' not converted")
            return None
        return condition

    # -- individual actions (a_<r13 tag>) -----------------------------------

    def a_noop(self, e: ElementTree.Element, ctx: Ctx) -> None:
        return None

    def a_remap(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        content = [_int("vjoy-device-id", int(e.get("vjoy", "1")))]
        if (axis := e.get("axis")) is not None:
            content += [
                _int("vjoy-input-id", int(axis)),
                _kind("vjoy-input-type", "axis"),
                _prop("axis-mode", _axis_mode(e), "axis_mode"),
                _float("axis-scaling", float(e.get("axis-scaling", "1.0"))),
            ]
        elif (hat := e.get("hat")) is not None:
            content += [
                _int("vjoy-input-id", int(hat)),
                _kind("vjoy-input-type", "hat"),
            ]
        else:
            content += [
                _int("vjoy-input-id", int(e.get("button", "1"))),
                _kind("vjoy-input-type", "button"),
                _bool("button-inverted", False),
            ]
        return self.new_action("map-to-vjoy", "Map to vJoy", "both", *content)

    def _change_mode(self, change_type: str, targets: list[str]) -> uuid.UUID:
        return self.new_action(
            "change-mode",
            "Change Mode",
            "press",
            _str("change-type", change_type),
            *(_node("target-mode", _str("name", name)) for name in targets),
        )

    def a_switch_mode(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._change_mode("Switch", [e.get("name", "")])

    def a_temporary_mode_switch(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._change_mode("Temporary", [e.get("name", "")])

    def a_previous_mode(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._change_mode("Previous", [])

    def a_cycle_modes(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._change_mode("Cycle", [m.get("name", "") for m in e.iter("mode")])

    def a_play_sound(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID | None:
        filename = e.get("file", "")
        # A profile with a missing sound file does not load.
        if not util.file_exists_and_is_accessible(filename):
            self.report.add(str(ctx), f"sound file {filename!r} not found, skipped")
            return None
        return self.new_action(
            "play-sound",
            "Play Sound",
            "press",
            _str("filename", filename),
            _int("volume", int(e.get("volume", "50"))),
        )

    def a_text_to_speech(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID | None:
        if not e.get("text", "").strip():
            self.report.add(str(ctx), "text to speech without text, skipped")
            return None
        return self.new_action(
            "text-to-speech",
            "Text to Speech",
            "press",
            _str("text", e.get("text", "")),
            _str("queue-mode", _TTS_DEFAULT_QUEUE_MODE),
            _float("playback-rate", 0.0),
            _float("playback-volume", 1.0),
            _float("playback-pitch", 0.0),
        )

    def a_load_profile(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID | None:
        filename = e.get("file", "")
        if not util.file_exists_and_is_accessible(filename):
            self.report.add(str(ctx), f"profile {filename!r} not found, skipped")
            return None
        return self.new_action(
            "load-profile",
            "Load Profile",
            "press",
            _str("load-profile", filename),
        )

    def _pause_resume(self, operation: str) -> uuid.UUID:
        return self.new_action(
            "pause-resume",
            "Pause and Resume",
            "press",
            _str("operation", operation),
        )

    def a_pause(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._pause_resume("Pause")

    def a_resume(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._pause_resume("Resume")

    def a_toggle_pause(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        return self._pause_resume("Toggle")

    def a_map_to_keyboard(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID | None:
        if e.find(".//key") is None:
            self.report.add(str(ctx), "map to keyboard without keys, skipped")
            return None
        return self.new_action(
            "map-to-keyboard",
            "Map to Keyboard",
            "both",
            *(
                _node(
                    "input",
                    _int("scan-code", int(k.get("scan-code", "0"))),
                    _bool("is-extended", as_bool(k.get("extended"))),
                )
                for k in e.iter("key")
            ),
        )

    def a_map_to_mouse(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        if as_bool(e.get("motion-input")):
            content = [
                _str("mode", "Motion"),
                _int("direction", int(float(e.get("direction", "0")))),
                _int("min-speed", int(float(e.get("min-speed", "5")))),
                _int("max-speed", int(float(e.get("max-speed", "15")))),
                _float("time-to-max-speed", float(e.get("time-to-max-speed", "1.0"))),
            ]
        else:
            button = int(e.get("button-id", "1"))
            if button not in _MOUSE_BUTTONS:
                raise error.ProfileError(f"Invalid mouse button {button}")
            content = [_str("mode", "Button"), _str("button", _MOUSE_BUTTONS[button])]
        return self.new_action("map-to-mouse", "Map to Mouse", "both", *content)

    def a_response_curve(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        deadzone = [-1.0, 0.0, 0.0, 1.0]
        if (dz := e.find("deadzone")) is not None:
            deadzone = [
                float(dz.get(k, "0"))
                for k in ("low", "center-low", "center-high", "high")
            ]

        points = [(-1.0, -1.0), (1.0, 1.0)]
        curve_type = "PiecewiseLinear"
        if (mapping := e.find("mapping")) is not None:
            raw = [
                (float(p.get("x", "0")), float(p.get("y", "0")))
                for p in mapping.iter("control-point")
            ]
            mtype = mapping.get("type")
            if mtype == "cubic-bezier-spline":
                curve_type = "CubicBezierSpline"
                points = _sorted_bezier_points(raw)
            elif mtype == "cubic-spline":
                curve_type = "CubicSpline"
                points = sorted(raw)
            elif mtype in ("piecewise-linear", "linear"):
                points = sorted(raw)
            else:
                self.report.add(
                    str(ctx), f"response curve type '{mtype}' unknown, kept as linear"
                )

        return self.new_action(
            "response-curve",
            "Response Curve",
            "disallowed",
            _node(
                "deadzone",
                *(
                    _float(name, value)
                    for name, value in zip(
                        ("low", "center-low", "center-high", "high"),
                        deadzone,
                        strict=True,
                    )
                ),
            ),
            _node(
                "control-points",
                *(_prop("point", f"{x},{y}", "point2d") for x, y in points),
            ),
            _str("curve-type", curve_type),
        )

    def a_macro(self, e: ElementTree.Element, ctx: Ctx) -> uuid.UUID:
        exclusive = False
        repeat_mode = "Single"
        repeat_delay = 0.1
        repeat_count = 1
        if (props := e.find("properties")) is not None:
            exclusive = props.find("exclusive") is not None
            if (rep := props.find("repeat")) is not None:
                rtype = rep.get("type", "single").lower()
                if rtype not in _MACRO_REPEAT_MODES:
                    raise error.ProfileError(f"Invalid macro repeat mode: {rtype}")
                repeat_mode = _MACRO_REPEAT_MODES[rtype]
                repeat_delay = float(rep.get("delay", "0.1"))
                if count := rep.get("count"):
                    repeat_count = int(count)

        steps = []
        actions = e.find("actions")
        for step in actions if actions is not None else []:
            if (node := self.macro_step(step, ctx)) is not None:
                steps.append(node)

        return self.new_action(
            "macro",
            "Macro",
            "press",
            _bool("is-exclusive", exclusive),
            _str("repeat-mode", repeat_mode),
            _int("repeat-count", repeat_count),
            _float("repeat-delay", repeat_delay),
            *steps,
        )

    def macro_step(
        self, step: ElementTree.Element, ctx: Ctx
    ) -> ElementTree.Element | None:
        tag = step.tag
        node = ElementTree.Element("macro-action")
        if tag == "key":
            node.set("type", "key")
            node.extend(
                [
                    _int("scan-code", int(step.get("scan-code", "0"))),
                    _bool("is-extended", as_bool(step.get("extended"))),
                    _bool("is-pressed", as_bool(step.get("press"))),
                ]
            )
        elif tag == "pause":
            node.set("type", "pause")
            node.append(_float("duration", float(step.get("duration", "0"))))
        elif tag in ("vjoy", "joystick"):
            node.set("type", tag)
            kind = step.get("input-type", "")
            if kind not in ("axis", "button", "hat"):
                raise error.ProfileError(f"Invalid macro input type '{kind}'")
            if tag == "vjoy":
                node.append(_int("vjoy-id", int(step.get("vjoy-id", "1"))))
            else:
                node.append(
                    _prop("device-guid", guid(step.get("device-guid", "")), "uuid")
                )
            node.extend(
                [
                    _kind("input-type", kind),
                    _int("input-id", int(step.get("input-id", "1"))),
                ]
            )
            raw = step.get("value", "")
            if kind == "axis":
                node.append(_float("value", float(raw)))
                node.append(_prop("axis-mode", _axis_mode(step), "axis_mode"))
            elif kind == "hat":
                node.append(_hat("value", raw))
            else:
                node.append(_bool("value", as_bool(raw)))
        elif tag == "mouse":
            if (button := step.get("button")) is not None:
                if int(button) not in _MOUSE_BUTTONS:
                    raise error.ProfileError(f"Invalid mouse button {button}")
                node.set("type", "mouse-button")
                node.extend(
                    [
                        _str("button", _MOUSE_BUTTONS[int(button)]),
                        _bool("is-pressed", as_bool(step.get("press"))),
                    ]
                )
            else:
                node.set("type", "mouse-motion")
                node.extend(
                    [
                        _int("dx", int(float(step.get("dx", 0)))),
                        _int("dy", int(float(step.get("dy", 0)))),
                    ]
                )
        else:
            self.report.add(str(ctx), f"macro step '{tag}' not supported, skipped")
            return None
        return node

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
                        kind,
                        _input_id(ElementTree.Element(kind, id=cid)),
                        name,
                    )
                    if item.find("action-configuration") is None:
                        self.add_sequence(item, kind, Sequence())


def _sorted_bezier_points(
    points: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Returns bezier points ordered by the x of their knots.

    The points are a flat list of knots and their handles, left handle, knot,
    right handle, the first knot has no left and the last no right handle.
    """
    groups = [points[0:2]]
    groups.extend(points[i - 1 : i + 2] for i in range(3, len(points) - 2, 3))
    groups.append(points[-2:])
    # The knot is the first point of the first group, the last of the final
    # group and the middle one of the others.
    knots = [groups[0][0]] + [g[1] for g in groups[1:-1]] + [groups[-1][-1]]
    order = sorted(range(len(groups)), key=lambda i: knots[i][0])
    return [p for i in order for p in groups[i]]
