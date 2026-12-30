# Pairs of Bad and Good Tests

## Parametrized for no benefit

- Parametrized without benefit, balooning test size
- Tests repeats similar tests and fails to exerciuse entire function surface

### Bad

```python
@pytest.mark.parametrize(
    ("container_type", "action_type", "expected"),
    [
        pytest.param(
            types.InputType.JoystickAxis,
            types.InputType.JoystickAxis,
            True,
            id="axis_in_axis",
        ),
        pytest.param(
            types.InputType.Keyboard,
            types.InputType.JoystickButton,
            True,
            id="button_in_keyboard",
        ),
        pytest.param(
            types.InputType.JoystickButton,
            types.InputType.Keyboard,
            True,
            id="keyboard_in_button",
        ),
        pytest.param(
            types.InputType.JoystickAxis,
            types.InputType.JoystickButton,
            False,
            id="button_in_axis",
        ),
    ],
)
def test_are_types_compatible_works(
    container_type: types.InputType, action_type: types.InputType, expected: bool
) -> None:
    assert types.are_types_compatible(container_type, action_type) == expected
```

### Good

```python
def test_are_types_compatible_works() -> None:
    assert are_types_compatible(InputType.JoystickAxis, InputType.JoystickAxis) is True
    assert are_types_compatible(InputType.Keyboard, InputType.JoystickButton) is True
    assert (
        are_types_compatible(InputType.JoystickHat, InputType.JoystickButton) is False
    )
```

## Failing to test at the right level

- Convoluted test starting across library boundaries
- Failing to test at the most simple level
- Large complex hard to read test with mostly setup

### Bad

```python
def test_delete_action_sequence_removes_root_and_unused_children_from_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gremlin.plugin_manager.PluginManager()
    p = Profile()
    # Sequence creation adds the Root to the current profile's library.
    monkeypatch.setattr(shared_state, "current_profile", p)
    input_item = p.get_input_item(
        device_guid=get_fake_device_guid(is_virtual=False).uuid,
        input_type=InputType.JoystickButton,
        input_id=1,
        mode="Default",
        create_if_missing=True,
    )
    model = InputItemModel(input_item=input_item, enumeration_index=0)
    model.createActionSequenceAtIndex(0)
    model.createActionSequenceAtIndex(1)
    deleted, kept = input_item.action_sequences
    private = DescriptionData()
    shared = DescriptionData()
    for action in [private, shared]:
        p.library.add_action(action)
    deleted.insert_action(private, "children")
    deleted.insert_action(shared, "children")
    kept.insert_action(shared, "children")
    deleted_sequence = model.sequences[0]
    assert deleted_sequence.root_action is deleted

    model.deleteActionSequence(deleted_sequence)

    assert not p.library.has_action(deleted.id)
    assert not p.library.has_action(private.id)
    assert p.library.has_action(shared.id)
    assert p.library.has_action(kept.id)
```

### Good

```python
def test_library_remove_unused_keeps_child_shared_with_other_root() -> None:
    library = profile.Library()
    private = DescriptionData()
    shared = DescriptionData()
    removed_root = RootData()
    removed_root.insert_action(private, "children")
    removed_root.insert_action(shared, "children")
    kept_root = RootData()
    kept_root.insert_action(shared, "children")
    for action in [private, shared, removed_root, kept_root]:
        library.add_action(action)

    library.remove_unused(removed_root, recursive=True)

    assert not library.has_action(removed_root.id)
    assert not library.has_action(private.id)
    assert library.has_action(shared.id)
    assert library.has_action(kept_root.id)
```

## Needless names and exhaustive cases

- Temporary variable read only once
- Every candidate listed when one or two representatives exercise the behavior

### Bad

```python
def test_invalid_actions_survive_save_and_load(tmp_path: pathlib.Path) -> None:
    p = Profile()
    root = p.inputs[guid][0].action_sequences[0].root_action
    unconfigured = [
        RunCommandData(),
        MapToKeyboardData(),
        PlaySoundData(),
        LoadProfileData(),
    ]
    for action in unconfigured:
        root.insert_action(action, "children")
    p.to_xml(tmp_path / "profile.xml")
    ...
```

### Good

```python
def test_invalid_actions_survive_save_and_load(tmp_path: pathlib.Path) -> None:
    p = Profile()
    unconfigured = [RunCommandData(), MapToKeyboardData()]
    for action in unconfigured:
        p.inputs[guid][0].action_sequences[0].root_action.insert_action(
            action, "children"
        )
    p.to_xml(tmp_path / "profile.xml")
    ...
```
## Branching on a parameter

- Parameter only selects a branch, so the body has an `if`/`else`
- Reader has to run both branches in their head to see what each case does
- Splitting into two near-identical tests instead duplicates the body

### Bad

```python
@pytest.mark.parametrize(
    "debounced_first", [True, False], ids=["debounced_first", "immediate_first"]
)
def test_notify_input_item_changed_mixed_debounce_emits_both_immediately(
    received_events: list[InputItem], qtbot: QtBot, debounced_first: bool
) -> None:
    profile = Profile()
    debounced = _create_button(profile, 1)
    immediate = _create_button(profile, 2)

    if debounced_first:
        notify_input_item_changed(debounced, debounce=True)
        notify_input_item_changed(immediate)
    else:
        notify_input_item_changed(immediate)
        notify_input_item_changed(debounced, debounce=True)

    qtbot.waitUntil(
        lambda: set(received_events) == {debounced, immediate},
        timeout=IMMEDIATE_EMIT_TIMEOUT_MS,
    )
```

### Good

```python
@pytest.mark.parametrize(
    "debounce_flags",
    [[True, False], [False, True]],
    ids=[
        "immediate_emit_processes_debounced_as_well",
        "debounced_does_not_delay_pending_immediate",
    ],
)
def test_notify_input_item_changed_mixed_debounce_emits_both_immediately(
    received_events: list[InputItem], qtbot: QtBot, debounce_flags: list[bool]
) -> None:
    profile = Profile()
    input_items = [_create_button(profile, 1), _create_button(profile, 2)]

    for input_item, debounce in zip(input_items, debounce_flags, strict=True):
        notify_input_item_changed(input_item, debounce=debounce)

    qtbot.waitUntil(
        lambda: set(received_events) == set(input_items),
        timeout=IMMEDIATE_EMIT_TIMEOUT_MS,
    )
```

## Repeated expected trees

- Two tests check the same behavior, one through a role and one through visibility
- Asserts the starting state the profile already determines
- Writes out a long tree per test, so a profile change means editing every copy

### Bad

```python
def test_library_input_selection_marks_type_matching_rows(load_library) -> None:
    profile, model, view = load_library("library_compatibility.xml")
    model.hideIncompatible = False
    assert _get_tree_representation(
        view, role="typeMatchesCurrentInput"
    ) == _get_tree_representation(view)

    model.inputItem = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )

    assert _get_tree_representation(view, role="typeMatchesCurrentInput") == [
        "Gear up",
        "  Gear",
        "    Afterburner · vJoy 1 B3",
        "Not Assigned",
    ]


def test_library_input_selection_hides_incompatible_rows(load_library) -> None:
    profile, model, view = load_library("library_compatibility.xml")
    assert "  Throttle curve" in _get_tree_representation(view)

    model.inputItem = InputItemModel(
        _get_physical_input(profile, InputType.JoystickButton, 1)
    )

    assert _get_tree_representation(view) == [
        "Gear up",
        "  Gear",
        "Throttle",
        "  Throttle detent",
        "    Afterburner · vJoy 1 B3",
        "Not Assigned",
    ]
```

### Good

```python
# Rows of library_filter.xml while no input item is selected and no filter is set.
_FILTER_PROFILE_ROWS = [...]


@pytest.mark.parametrize(
    ("input_type", "input_id", "hidden_rows"),
    [
        (InputType.JoystickButton, 1, ["  Throttle curve"]),
        (InputType.JoystickAxis, 2, ["Gear up", "  Gear", ...]),
    ],
    ids=["button", "axis"],
)
def test_library_input_selection_hides_incompatible_rows(
    load_library, input_type, input_id, hidden_rows
) -> None:
    profile, model, view = load_library("library_filter.xml")

    model.inputItem = InputItemModel(_get_physical_input(profile, input_type, input_id))

    assert _get_tree_representation(view) == _get_rows_without(
        _FILTER_PROFILE_ROWS, hidden_rows
    )
```
