# SPDX-License-Identifier: GPL-3.0-only

"""Generates qmltypes files for the QML modules registered from Python.

qmllint and qmlls only know types described by qmltypes files, which Python
registrations never produce, so every `Gremlin.*` import fails without them.
The registrations are captured while importing the UI modules in the order
joystick_gremlin.py uses, and each type is described from its metaobject.

Usage:
    poetry run python scripts/generate_qmltypes.py [--output DIR]
"""

from __future__ import annotations

import argparse
import importlib
import sys
import types
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6 import (
    QtCore,
    QtQml,
)

ROOT = Path(__file__).resolve().parent.parent

# The repo root isn't an installed package.
sys.path.insert(0, str(ROOT))

# Importing the UI modules writes the configuration file.
import test.redirect_user_profile  # noqa: F401

# Same order as joystick_gremlin.py, which avoids circular import failures.
UI_MODULES = [
    "gremlin.ui.backend",
    "gremlin.ui.icon_provider",
    "gremlin.ui.library",
    "gremlin.ui.log_viewer",
    "gremlin.ui.model_factory",
    "gremlin.ui.option",
    "gremlin.ui.system_tray",
    "gremlin.ui.theme_manager",
    "gremlin.ui.tools",
]

# Modules backed by a qmldir in style/qml, which qmllint reads instead.
SOURCE_MODULE_PREFIX = "Kobold"

# Metaobject type names that QML only sees as an opaque value.
OPAQUE_TYPE_NAMES = {"PyObject", "PySide::PyObjectWrapper"}


@dataclass
class Registration:
    uri: str
    qml_name: str
    cls: type[QtCore.QObject]
    major_version: int
    minor_version: int
    is_singleton: bool


class RegistrationRecorder:
    """Replaces the QML registration entry points with recording versions.

    Registrations still go through to Qt, as later classes can only use a
    registered type as a property type.
    """

    def __init__(self) -> None:
        self.registrations: list[Registration] = []
        self._singletons: set[type] = set()
        # The stub types the name as bytes, but only str is accepted.
        self._qt_register_type: Callable[..., int] = QtQml.qmlRegisterType

    def install(self) -> None:
        QtQml.qmlRegisterType = self._register_type  # ty: ignore[invalid-assignment]
        QtQml.QmlElement = self._qml_element  # ty: ignore[invalid-assignment]
        QtQml.QmlSingleton = self._qml_singleton  # ty: ignore[invalid-assignment]

    def _register_type(
        self,
        cls: type[QtCore.QObject],
        uri: str,
        major_version: int,
        minor_version: int,
        qml_name: str,
    ) -> int:
        self.registrations.append(
            Registration(
                uri,
                qml_name,
                cls,
                major_version,
                minor_version,
                cls in self._singletons,
            )
        )
        return self._qt_register_type(cls, uri, major_version, minor_version, qml_name)

    def _qml_element(self, cls: type[QtCore.QObject]) -> type[QtCore.QObject]:
        module_globals = sys._getframe(1).f_globals
        self._register_type(
            cls,
            module_globals["QML_IMPORT_NAME"],
            module_globals.get("QML_IMPORT_MAJOR_VERSION", 1),
            module_globals.get("QML_IMPORT_MINOR_VERSION", 0),
            cls.__name__,
        )
        return cls

    def _qml_singleton(self, cls: type[QtCore.QObject]) -> type[QtCore.QObject]:
        self._singletons.add(cls)
        return cls


def collect_registrations() -> list[Registration]:
    recorder = RegistrationRecorder()
    recorder.install()
    for name in UI_MODULES:
        importlib.import_module(name)
    # The plugin manager reads the plugin directory from the configuration.
    importlib.import_module("gremlin.config_registry").register_config_options()
    # Action plugin models are registered while the plugins are discovered.
    importlib.import_module("gremlin.plugin_manager").PluginManager()
    return [
        registration
        for registration in recorder.registrations
        if not registration.uri.startswith(SOURCE_MODULE_PREFIX)
    ]


def python_qobject_classes(cls: type) -> list[type[QtCore.QObject]]:
    """Returns cls and its bases that define their own metaobject in Python."""
    return [
        base
        for base in cls.__mro__
        if issubclass(base, QtCore.QObject)
        and not base.__module__.startswith("PySide6")
    ]


def as_text(value: str | bytes | bytearray | memoryview | QtCore.QByteArray) -> str:
    """Metaobject accessors return str or QByteArray, unlike their stubs say."""
    if isinstance(value, str):
        return value
    if isinstance(value, QtCore.QByteArray):
        return bytes(value.data()).decode()
    return bytes(value).decode()


def meta_object_of(cls: type) -> QtCore.QMetaObject:
    """PySide's stubs don't declare staticMetaObject."""
    return cls.staticMetaObject  # ty: ignore[missing-attribute]


def qml_type(type_name: str) -> tuple[str, bool]:
    """Returns the qmltypes type name and whether it is a pointer."""
    if type_name in OPAQUE_TYPE_NAMES:
        return "QVariant", False
    if type_name.endswith("*"):
        return type_name[:-1], True
    return type_name, False


def annotated_return(function: types.FunctionType) -> object:
    """Returns the object the return annotation names, resolving strings."""
    annotation = function.__annotations__.get("return")
    if isinstance(annotation, str) and all(
        part.isidentifier() for part in annotation.split(".")
    ):
        first, *rest = annotation.split(".")
        value = function.__globals__.get(first)
        for part in rest:
            value = getattr(value, part, None)
        return value
    return annotation


def slot_return_type(cls: type, method: QtCore.QMetaMethod) -> str:
    """Returns the slot's return type, taken from its annotation if more exact.

    PySide narrows a Python class given as `result=` to its closest Qt class.
    """
    type_name = as_text(method.typeName())
    function = getattr(cls, as_text(method.name()), None)
    if type_name.endswith("*") and isinstance(function, types.FunctionType):
        returned = annotated_return(function)
        if isinstance(returned, type) and issubclass(returned, QtCore.QObject):
            return f"{meta_object_of(returned).className()}*"
    return type_name


def quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def parameter_lines(method: QtCore.QMetaMethod, indent: str) -> list[str]:
    lines = []
    names = [as_text(name) for name in method.parameterNames()]
    raw_types = [as_text(raw_type) for raw_type in method.parameterTypes()]
    for position, (name, raw_type) in enumerate(zip(names, raw_types)):
        type_name, is_pointer = qml_type(raw_type)
        fields = [
            f"name: {quoted(name or f'arg{position}')}",
            f"type: {quoted(type_name)}",
        ]
        if is_pointer:
            fields.append("isPointer: true")
        lines.append(f"{indent}Parameter {{ {'; '.join(fields)} }}")
    return lines


def method_lines(
    cls: type, method: QtCore.QMetaMethod, element: str, indent: str
) -> list[str]:
    lines = [
        f"{indent}{element} {{",
        f"{indent}    name: {quoted(as_text(method.name()))}",
    ]
    if element == "Method":
        return_type = slot_return_type(cls, method)
        if return_type != "void":
            type_name, is_pointer = qml_type(return_type)
            lines.append(f"{indent}    type: {quoted(type_name)}")
            if is_pointer:
                lines.append(f"{indent}    isPointer: true")
    lines.extend(parameter_lines(method, indent + "    "))
    lines.append(f"{indent}}}")
    return lines


def property_lines(prop: QtCore.QMetaProperty, index: int, indent: str) -> list[str]:
    type_name, is_pointer = qml_type(as_text(prop.typeName()))
    fields = [
        f"name: {quoted(as_text(prop.name()))}",
        f"type: {quoted(type_name)}",
        f"index: {index}",
    ]
    if is_pointer:
        fields.append("isPointer: true")
    if not prop.isWritable():
        fields.append("isReadonly: true")
    if prop.isConstant():
        fields.append("isPropertyConstant: true")
    if prop.hasNotifySignal():
        fields.append(f"notify: {quoted(as_text(prop.notifySignal().name()))}")
    return [f"{indent}Property {{ {'; '.join(fields)} }}"]


def enum_lines(enum: QtCore.QMetaEnum, indent: str) -> list[str]:
    values = ", ".join(quoted(as_text(enum.key(i))) for i in range(enum.keyCount()))
    lines = [f"{indent}Enum {{", f"{indent}    name: {quoted(as_text(enum.name()))}"]
    if enum.isFlag():
        lines.append(f"{indent}    isFlag: true")
    if enum.isScoped():
        lines.append(f"{indent}    isScoped: true")
    lines.append(f"{indent}    values: [{values}]")
    lines.append(f"{indent}}}")
    return lines


def source_file(cls: type) -> str:
    path = Path(sys.modules[cls.__module__].__file__ or "")
    if path.is_relative_to(ROOT):
        return path.relative_to(ROOT).as_posix()
    return path.as_posix()


def component_lines(cls: type, registration: Registration | None) -> list[str]:
    meta_object = meta_object_of(cls)
    indent = "        "
    lines = [
        "    Component {",
        f"{indent}file: {quoted(source_file(cls))}",
        f"{indent}name: {quoted(meta_object.className())}",
        f'{indent}accessSemantics: "reference"',
        f"{indent}prototype: {quoted(meta_object.superClass().className())}",
    ]
    if registration:
        version = f"{registration.major_version}.{registration.minor_version}"
        revision = registration.major_version * 256 + registration.minor_version
        lines.append(
            f"{indent}exports: "
            f"[{quoted(f'{registration.uri}/{registration.qml_name} {version}')}]"
        )
        lines.append(f"{indent}exportMetaObjectRevisions: [{revision}]")
        if registration.is_singleton:
            lines.append(f"{indent}isCreatable: false")
            lines.append(f"{indent}isSingleton: true")
    for index in range(meta_object.enumeratorOffset(), meta_object.enumeratorCount()):
        lines.extend(enum_lines(meta_object.enumerator(index), indent))
    for index in range(meta_object.propertyOffset(), meta_object.propertyCount()):
        lines.extend(
            property_lines(
                meta_object.property(index),
                index - meta_object.propertyOffset(),
                indent,
            )
        )
    for index in range(meta_object.methodOffset(), meta_object.methodCount()):
        method = meta_object.method(index)
        match method.methodType():
            case QtCore.QMetaMethod.MethodType.Signal:
                lines.extend(method_lines(cls, method, "Signal", indent))
            case (
                QtCore.QMetaMethod.MethodType.Slot
                | QtCore.QMetaMethod.MethodType.Method
            ):
                lines.extend(method_lines(cls, method, "Method", indent))
    lines.append("    }")
    return lines


def qmltypes_content(registrations: list[Registration]) -> str:
    """Describes the registered types plus the Python bases they inherit from."""
    by_class = {registration.cls: registration for registration in registrations}
    classes: list[type] = []
    for registration in registrations:
        for cls in python_qobject_classes(registration.cls):
            if cls not in classes:
                classes.append(cls)
    lines = [
        "// Generated by scripts/generate_qmltypes.py, do not edit.",
        "import QtQuick.tooling 1.2",
        "",
        "Module {",
    ]
    for cls in classes:
        lines.extend(component_lines(cls, by_class.get(cls)))
    lines.append("}")
    return "\n".join(lines) + "\n"


def write_if_changed(path: Path, content: str) -> bool:
    """Writes the file unless identical, so qmlls doesn't reload for nothing."""
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def write_modules(registrations: list[Registration], output: Path) -> None:
    uris = sorted({registration.uri for registration in registrations})
    for uri in uris:
        module_registrations = [r for r in registrations if r.uri == uri]
        module_dir = output.joinpath(*uri.split("."))
        qmldir = "\n".join(
            [f"module {uri}", "typeinfo plugins.qmltypes"]
            + [f"depends {other}" for other in uris if other != uri]
            + ["depends QtQuick", ""]
        )
        changed = write_if_changed(module_dir / "qmldir", qmldir)
        changed |= write_if_changed(
            module_dir / "plugins.qmltypes", qmltypes_content(module_registrations)
        )
        status = "updated" if changed else "unchanged"
        print(f"{uri}: {len(module_registrations)} types, {status}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "qmltypes",
        help="Import path the module folders are written into.",
    )
    args = parser.parse_args()

    write_modules(collect_registrations(), args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
