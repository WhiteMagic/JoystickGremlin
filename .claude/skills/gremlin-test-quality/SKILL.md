---
name: gremlin-test-quality
description: Assess and improve how well Joystick Gremlin tests are written (Python, PySide6/QML, pytest, pytest-qt) - clarity, assertion quality, determinism and timing, fixture use, parametrization, speed, and incidental coupling such as positional arguments or values copied from profiles. Use when asked to polish, tidy, harden, de-flake or improve existing tests, when asked whether tests are well written, and when gremlin-test-review hands over kept tests or an agent has just written a test that passed the gate. Does not decide whether a test should exist; that is gremlin-test-review.
---

# Gremlin test quality

This skill judges how a test is written, never whether it should exist. Every
test it is pointed at is treated as worth keeping: deciding existence and level
is `gremlin-test-review`'s job, and the user calls that skill when they want it.
Do not report duplicates, suggest deletions, or question the test's level.

A badly written test that is worth keeping still costs time: it breaks on
harmless changes, fails without saying why, flakes on timing, or hides what it
checks. The aim is to remove those costs without changing what the test
protects.

The same over-generation risk that applies to tests applies to suggestions: a
reviewer can always find something. **Report a finding only if it has a
concrete maintenance or diagnosis cost that can be stated in one line.** There
is no nit or style tier. A test with no such finding is counted as fine and not
commented on.

Leave anything ruff or ty enforces (import order, annotations, line
length, SPDX header, unused imports) to those tools. Do not report it; a single
closing line may point to `poetry run ruff check` if such issues are visible.

## Modes and invocation

| Invocation | Who | Behavior |
|---|---|---|
| `/gremlin-test-quality <target>` | user | assess, report, wait for decisions |
| `/gremlin-test-quality --auto <target>` | gremlin-test-review or another agent | assess, apply every finding that does not change meaning, report |

`<target>` is a file, directory, test id, or a diff/branch. If no target is
given, ask what to assess. Do not guess a scope.

No mutation testing to judge a test, not even in a copy, unless the user asks for it.

## Output style

Plain and professional. No emoji, no decorative symbols, no headings beyond
what the report format below uses, no praise or filler. One line per reason.

## Test levels (project taxonomy)

Needed to judge which harness and fixtures a test should use. The level itself
is not questioned here.

| Level | Location | Harness |
|---|---|---|
| 1. Unit | `test/unit/` | public API of one module/class; `xml_dir` for profile XML; `qtbot` for Qt models/signals |
| 2. Simulated system | `test/action_interaction/` (and legacy `test/integration/action_plugins/`) | `jgbot`, `profile_dir`, profiles based on `template.xml`, inputs addressed by their profile label (naming rules in `test/action_interaction/README.md`) |
| 3. E2E (legacy) | `test/integration/` | vJoy loopback; `tester`, `vjoy_control_device`, `vjoy_di_device`; one profile per module from `test/integration/xml/` |
| 4. Automated ui test | `test/application/` | `ui` driver and the helpers in `ui_interaction.py`; `empty_profile` or `load_profile`; `inject_*` fixtures for inputs, `outputs` for results |

## Quality dimensions

Use these names in the `dimension` column. Sources are listed at the end.
[examples.md](examples.md) has bad/good pairs of real tests from this
repository for several of them.

1. **intent clarity** - The name states the behavior and the expected outcome.
   Arrange, act, and assert are visible. The test can be understood without
   opening helpers: essential inputs are in the test body, only irrelevant
   setup is factored out (DAMP over DRY) [SWE-Google-12]. Name the public
   function or class under test, then the observable outcome, in the API's
   own terms (its parameter names and values) rather than the vocabulary of
   one caller's use case. Comments state what the reader can check against
   the code; claims about platforms or libraries with no source read as
   invented and are a finding.
2. **assertion quality** - Asserts observable behavior (emitted events, output
   state, returned values, saved XML, model data) through public APIs, not
   private attributes or harness internals [SWE-Google-12, ToTT-Behavior,
   Khorikov]. One behavior per test [SWE-Google-12]. The assertion actually
   checks what the name claims (watch for `==` on objects whose equality
   ignores the field of interest, and for inputs that cannot tell fields apart,
   such as giving `value` and `raw_value` the same number so a mixed-up copy
   still passes). A test that counts or collects events checks each of them
   and, at level 2, ends with the no-further-event check; adding those
   assertions changes meaning. Failure output shows expected and actual
   [SWE-Google-12]; with `qtbot.waitUntil`, a callback that asserts shows
   the actual values on timeout, one returning a bool only reports the
   timeout. Compare objects directly; wrapping them in `id()`, `str()` or
   similar when they already compare as needed adds noise and hides the
   values on failure. No loops or conditionals computing expected values
   [SWE-Google-12]; taking rows named in the case out of a shared constant,
   or comparing with a freshly built model, is not computing them (see
   Project principles).
3. **determinism and timing** - No fixed sleeps where a signal, event, or
   condition can be awaited (`qtbot.waitSignal`, `qtbot.waitUntil`,
   `jgbot.next_event`, which already waits) [pytest-qt]. Where a fixed
   duration is the point (holding past a window), use `jgbot.wait` /
   `qtbot.wait`, which process Qt events while waiting; `time.sleep` does
   not [pytest-qt: reference, `QtBot.wait`]. Timing margins are stated relative to
   the configured window. Durations and timeouts are named module constants;
   arithmetic on intervals inside a test (`INTERVAL // 3`, `2 * X // 3`) is
   unreadable and a finding. Where a constant only works in a certain relation
   to a value in the code, its comment states that relation and nothing else.
   `@pytest.mark.flaky` is a symptom; find and fix the
   cause. No state leaked through session-wide singletons (`EventListener`,
   `Backend`, `ModeManager`, `Configuration`) or any other singleton the test
   touches; a fixture that resets shared state does so before the test as well
   as after, since earlier tests may not have cleaned up [Beck: deterministic,
   isolated].
4. **fixture use** - Uses the existing fixtures and helpers (`jgbot`,
   `profile_dir`, `xml_dir`, `ldev`, `tester`, `get_fake_device_guid`, ...)
   instead of reimplementing them or hardcoding paths. Public harness methods
   over private ones (`jgbot.event_count()` over `jgbot._event_logger`).
5. **parametrization** - Each case covers a distinct kind of input, outcome or
   boundary; cases that take the same path are padding. The path runs from the
   public call to the asserted result: cases of a different kind of input that
   share only a part of it, such as a helper, are not padding. Ids say what the case is
   (`ids=["north", ...]` or `pytest.param(..., id=...)`), not `0`, `1`, `2`.
   Parametrize the data the test consumes, not a flag that picks a branch:
   an `if`/`else` on a parameter in the body is a finding, as is splitting
   into near-identical tests to avoid one. Varying order or a sequence of
   inputs becomes a list parameter applied with
   `for item, value in zip(items, values, strict=True)` in the act step;
   parallel parameters named `first_x` / `second_x` signal that a list fits
   better. A loop that only applies inputs is fine; the no-loops rule above
   is about computing expected values. See "Branching on a parameter" in
   [examples.md](examples.md).
6. **speed** - No avoidable profile loads, waits longer than the behavior
   requires, or heavy setup for a light check [Khorikov: fast feedback; Beck:
   fast].
7. **incidental coupling** - The test hardcodes something that will change for
   reasons unrelated to the behavior under test:
   - positional arguments to constructors or functions with several
     parameters (adding or reordering a parameter breaks or silently shifts
     values); use keyword arguments, or a helper that supplies irrelevant
     defaults
   - values copied from configuration or profiles with no stated link
     (e.g. waiting `0.2` s against the `0.1` s threshold in `double_tap.xml`)
   - raw ids or paths where named constants, labels or fixtures exist
     (profile input labels, `profile_dir`)
   - full object or tuple literals compared when only one field is the point
     of the test

   Not a defect: literal expected values for the behavior under test. Those
   stay literal; computing them reintroduces implementation logic into the
   test [SWE-Google-12]. Choose the fix per case (keyword argument, named
   constant next to the profile, fixture, or a comment tying the value to its
   source); do not add derivation logic to the test.

## Assessment

1. Read the target tests, the code under test, and the conftest fixtures the
   tests use or should use. For profile-driven tests, read the profile.
2. For each test, check the seven dimensions, comparing against the pairs in
   [examples.md](examples.md). Keep a finding only if its cost fits in one
   line.
3. For each finding, decide whether the fix **changes meaning**: it alters
   what the test asserts or how many tests there are (splitting a test,
   changing expected values, adding or removing assertions on new behavior).
   Renames, keyword arguments, fixtures, replacing sleeps with waits, adding
   failure messages, and readable ids do not change meaning.

## Report

```
<target>: N tests - fine F, findings in K

| # | test id | dimension | issue | fix | changes meaning |
|---|---------|-----------|-------|-----|-----------------|
| 1 | test_x.py::test_a | incidental coupling | waits 0.2 s with no link to the 0.1 s threshold in double_tap.xml | named constant beside the profile reference, or comment tying it to the threshold | no |
| 2 | test_x.py::test_b | assertion quality | checks single and double tap in one test | split into two tests | yes |
```

One row per finding; a test may have several rows. Fine tests appear only in
the count.

**User mode:** stop after the report. The user replies with decisions
("apply all", "apply 1, 3"); apply only those.

**Auto mode:** apply every `no` row, then output the report with an `applied`
column, followed by the `yes` rows listed as awaiting confirmation. Never apply
a `yes` row in auto mode.

## Applying changes

1. Run the affected tests before editing: `poetry run pytest <test ids>`.
   Record pass/fail per test.
2. Apply the changes. Follow `AGENTS.md` conventions (SPDX header,
   `from __future__ import annotations`, annotations, absolute imports, no
   function-local imports).
3. Run the same tests again. If a test that passed before now fails, revert
   that test's changes and report it as not applied, with the failure output.
4. Report the before/after result in one line per file.

## Project principles

Short, general principles for this project. They take precedence over the
dimensions above when they conflict; say so in the issue column when one
decides a finding. One line plus a short rationale each.

- `jgbot.next_event()` is the wait in level 2 tests; an extra sleep before it
  is always a finding. - It already blocks until an event or a timeout.
- Timing values in a test are tied to the profile value they depend on, by
  name or comment. - Profile thresholds change; unlinked waits silently stop
  testing the window.
- `jgbot.load_profile` is called at most once per test. - It starts the code
  runner without stopping the previous one, so a second call leaves the first
  profile's callbacks and signal connections active.
- No assertions on the starting state the profile or setup already
  determines; the only exception is a check without which the final assertion
  would pass vacuously (an empty list, an unchanged tree). - They restate the
  profile, break when it changes, and test nothing.
- A test that undoes something (clearing a filter, a selection, a setting)
  compares the result with the state before, plus one check that the state
  in between differed; it does not write out the state in between. - That
  state is another test's job, and writing it out again duplicates that
  test's expected result.
- An expected result used by several tests, or longer than a few lines, is
  one module constant next to the profile it describes; cases state only how
  they differ from it, e.g. the rows a filter removes. - A profile change is
  then one edit, and each case shows only what it is about.
- When a change should leave a model as if built fresh, assert it equals a
  freshly built one instead of writing out the result; one literal test
  anchors what a fresh build shows. - The expected result then cannot go
  stale, and the test fails exactly when the incremental update and the
  build differ.
- Data a test needs goes into its profile, not into setup steps in the test
  body; only the action under test is in the body. - Setup in the body is
  repeated across tests and hides the act step.

### Adding principles

In user mode, when the user overrules a finding, consider whether the override
generalizes into a principle (not a case-specific exemption). If it does, offer
once to add it here, showing the exact wording and rationale before writing.
Never add principles in auto mode.

## Sources

- [Khorikov] Vladimir Khorikov, *Unit Testing: Principles, Practices, and
  Patterns*, Manning, 2020. https://manning.com/books/unit-testing
- [Beck] Kent Beck, *Test Desiderata*.
  https://medium.com/@kentbeck_7670/test-desiderata-94150638a4b3
- [SWE-Google-12] *Software Engineering at Google*, ch. 12 "Unit Testing".
  https://abseil.io/resources/swe-book/html/ch12.html
- [ToTT-Behavior] Google Testing Blog, "Testing on the Toilet: Test Behavior,
  Not Implementation", 2013-08-05.
  https://testing.googleblog.com/2013/08/testing-on-toilet-test-behavior-not.html
- [pytest-qt] pytest-qt documentation: signals
  https://pytest-qt.readthedocs.io/en/latest/signals.html, waitUntil
  https://pytest-qt.readthedocs.io/en/latest/wait_until.html, reference
  https://pytest-qt.readthedocs.io/en/latest/reference.html
- [Project] `AGENTS.md`, `test/integration/README.md`,
  `test/action_interaction/README.md`.
