# JoystickGremlin Agents Guide

JoystickGremlin is a Windows application (Python 3.14, PySide6/QML) for configuring joystick devices.
It maps physical inputs to vJoy virtual joysticks, keyboard, and mouse, and supports macros, modes, and user scripts.

## Working Rules

- Don't stop at the first obvious solution, find the simplest solution that solves the general problem.
- When planning, always answer the feedback given, never only make changes.
- Don't add defensive guards without a concrete reason, such as a required pre-condition that nothing ensures.
  "It might happen" is not a reason.

## Commands

Dependencies are managed by poetry.
Every Python call goes through `poetry run`.

```powershell
# Run the application
poetry run python joystick_gremlin.py

# Tests, one pytest session per suite
poetry run pytest test/unit
poetry run pytest test/action_interaction
poetry run pytest test/application

# Lint, format, type check
poetry run ruff check --fix <files>
poetry run ruff format <files>
poetry run ty check <files>

# QML checks
poetry run python scripts/lint_style.py
poetry run pyside6-qmllint -I style/qml -I build/qmltypes <files>

# Generate artefacts
poetry run python scripts/generate_qmltypes.py
poetry run pyside6-rcc resources.qrc -o resources.py
```

- Never run plain `poetry run pytest`: `test/application` fails when it shares a session with a suite that already created the application.
- Code that imports Gremlin outside pytest, such as a `python -c` snippet, has to import `test.redirect_user_profile` first.
  Otherwise it writes the user's real configuration file.
- Let ruff change the files.
  Never turn its output into manual edits.
- Generated files are never edited by hand:
  - `build/qmltypes` (git-ignored) holds the type information qmllint needs for `Gremlin.*` imports.
    Regenerate it after changing a Python class exposed to QML.
  - `resources.py` is regenerated after changing `resources.qrc` or a file it lists.

## Before Finishing

Run the checks for what changed, and nothing beyond them unless asked.

- **Python:** ruff check, ruff format, and ty on the changed files, then the three test suites above.
  The suites are independent and can run at the same time.
- **QML:** `lint_style.py`, qmllint on the changed files, and `test/application`.
- **Documentation only:** no checks.

ty reports many existing problems.
Add no new ones compared to a run before the change, and don't fix existing ones unasked.

## Project Map

- `joystick_gremlin.py`: entry point, initializes devices, Qt engine, and plugins
- `gremlin/`: core application logic
- `gremlin/ui/`: Python side of the UI
- `style/qml/Kobold/`: QML user interface and its style
- `action_plugins/`: one directory per action, containing its Python and QML code
- `vjoy/`, `dill/`: wrappers of the native vJoy output and device input libraries
- `test/`: test suites

Profiles are XML files.
`gremlin.profile.Profile` owns loading and saving, dispatched through chains of `from_xml` and `to_xml` calls.

| Singleton | Module | Purpose |
|---|---|---|
| `Configuration` | `gremlin.config` | Persistent application configuration |
| `EventListener` | `gremlin.event_handler` | Raw input capture and routing |
| `ModeManager` | `gremlin.mode_manager` | Mode stack and switching while Gremlin is active |
| `Backend` | `gremlin.ui.backend` | Main QML <-> Python bridge |

Read before working on:
- an action: `action_plugins/AGENTS.md`
- the UI: `doc/kobold_style.md`
- action interaction tests: `test/action_interaction/README.md`

## Python Conventions

### Structure and Style

- Every file starts with `# SPDX-License-Identifier: GPL-3.0-only`.
- Keep related functionality together and follow the existing module organization.
- Use absolute imports, sorted into stdlib, third-party, and local groups.
- Never use function-local imports.
- Put imports only needed for type hints under `if TYPE_CHECKING:`.
- Annotate all function signatures.
  Use `list[str]` and `X | None`, not `List` and `Optional`.
  Fix a wrong declaration instead of using `cast`, and use `assert` for facts the types cannot express.
- Use `dataclasses` for simple data containers, `ElementTree` for XML, and `pathlib.Path` for file paths.

### Naming

- Classes are `PascalCase`, functions and methods `snake_case`, constants `SCREAMING_SNAKE_CASE`, private members `_leading_underscore`.
- Signals, slots, and properties used by QML follow the Qt convention (`imageReady`, `requestImage`).
  Internal slots stay `_snake_case` (`_update_choices`).

### Singletons

- Plain classes use `metaclass=common.SingletonMetaclass`.
- `QObject` subclasses use `@common.SingletonDecorator`, as the metaclass conflicts with Qt's own.

### Errors and Logging

- Raise the most specific exception from `gremlin.error`, with a meaningful message.
  All of them derive from `GremlinError`.
- `GremlinError` logs its message when constructed, so don't log it again.
- Log to `logging.getLogger("system")`.
  Problems while executing actions go to `"event"`; `"user"` is for user scripts.

```python
try:
    index = int(text)
except ValueError:
    raise ProfileError(f"Invalid device index: {text}")
```

### Documentation

- Use concise docstrings for classes and complex functions, describing purpose and parameters.
- Comments explain non-obvious aspects.
  They never justify the code or restate it.

## Qt and QML

- Never use Qt GUI classes outside the main thread.
  Background threads are fine for other work, such as device polling or file monitoring.
- Classes exposed to QML derive from `QtCore.QObject`, or a more specialized Qt class such as `QtCore.QAbstractListModel`, and are registered with `@ta.QmlElement` from `gremlin.ui.type_aliases`.
  It keeps the type information `@QtQml.QmlElement` loses.
  The module has to define `QML_IMPORT_NAME`.
- Use the other aliases in `gremlin.ui.type_aliases` (imported as `ta`) for Qt types in signatures.
- Python models that QML creates are never freed (PYSIDE-1407).
  Add a slot for each one to `gremlin/ui/model_factory.py` and create it in QML with `ModelFactory.<name>(_root)`, never as a declared `SomeModel { }` element.
- Signals are class attributes.
  Properties use `QtCore.Property`.
- Every method of a `QObject` subclass that is connected to a signal gets `@QtCore.Slot(<types>)`.
- Add context properties with `setContextProperty()` only in exceptional circumstances.
- In QML, use data binding where possible and `Connections` where it is not.
- QML ids start with `_` (`_label`, `_actionModel`).
  The exceptions are `root` for the root item of a component and `control` in Kobold controls.

```python
@ta.QmlElement
class DataProvider(QtCore.QObject):
    valueChanged = QtCore.Signal()

    def __init__(self, parent: ta.OQO = None) -> None:
        super().__init__(parent)

        self._value = ""

    def _get_value(self) -> str:
        return self._value

    def _set_value(self, value: str) -> None:
        if value != self._value:
            self._value = value
            self.valueChanged.emit()

    value = QtCore.Property(str, fget=_get_value, fset=_set_value, notify=valueChanged)
```

## Action Plugins

Each action consists of a data class (`AbstractActionData`), a functor executing it (`AbstractFunctor`), and a model exposing the data to QML (`ActionModel`).
`action_plugins/AGENTS.md` lists the fields and methods each has to define.
An action is invalid when its `user_feedback()` contains an error, so don't override `is_valid()`.

## Tests

| Location | Use for |
|---|---|
| `test/unit/` | One module or class through its public API |
| `test/action_interaction/` | Action behavior, executing real profiles through the `jgbot` fixture |
| `test/application/` | Behavior only visible in the UI, driving the real QML with fake devices and outputs |
| `test/integration/` | Legacy, needs vJoy. Fix existing tests, never add new ones |

- Use the fixtures in `test/conftest.py` and the `conftest.py` of each suite.
  Plain helpers live in `test/unit/helpers.py`, `test/application/ui_interaction.py` and the modules directly in `test/`.
- Keep a helper in the test file that uses it, move it to the suite once a second file needs it, and to `test/` once a second suite does.
- Don't add fixtures or helpers that only call another one with fixed arguments.
  Every test names the profile it loads in its own body.
- Use `pytest.raises()` for exceptions.
- Before adding a new test, run `/gremlin-test-review gate` with the behavior to test, the intended level, and the draft test.
  Follow its verdict.
- After writing or changing tests, run `/gremlin-test-review --auto <changed test files>`.
