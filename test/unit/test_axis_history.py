# SPDX-License-Identifier: GPL-3.0-only

import pytest

from gremlin import device_initialization
from gremlin.input_cache import Joystick
from gremlin.ui.device import (
    AxisHistory,
    DeviceAxisSeries,
)


def _line_points(history: AxisHistory) -> list[tuple[float, float]]:
    """Returns the outline's points, which lie on the line as it has no thickness."""
    outline = history.outline()
    return list(zip(outline[0::2], outline[1::2], strict=True))


def test_short_spikes_are_drawn() -> None:
    history = AxisHistory(window_size=20.0, time=0.0, value=0.0)
    # Exact in single precision, roughly a tenth of a millisecond.
    spike_duration = 2**-13
    history.add(1.0, 0.75)
    history.add(1.0 + spike_duration, -0.25)

    points = _line_points(history)
    assert (1.0, 0.75) in points
    assert (1.0 + spike_duration, 0.75) in points
    assert (1.0 + spike_duration, -0.25) in points


def test_line_starts_with_last_event_before_window() -> None:
    history = AxisHistory(window_size=20.0, time=0.0, value=0.0)
    history.add(1.0, 0.25)
    history.add(2.0, 0.5)
    history.add(10.0, 0.75)
    history.add(25.0, 1.0)

    # The 20 second window starts at 5.0, the last two points extend the line past it.
    # Without thickness both sides of the line coincide, giving every point twice.
    points = _line_points(history)[:-2]
    assert list(dict.fromkeys(points)) == [
        (2.0, 0.25),
        (2.0, 0.5),
        (10.0, 0.5),
        (10.0, 0.75),
        (25.0, 0.75),
        (25.0, 1.0),
    ]


def test_oldest_events_are_dropped_at_limit() -> None:
    history = AxisHistory(window_size=20.0, time=0.0, value=0.0)
    # All events fit into the visualization time window, but there are too many events
    # to render, thus requiring some to be dropped.
    event_count = 2 * AxisHistory.MAX_EVENTS
    for index in range(event_count):
        history.add(index / 2048, 0.0)

    points = _line_points(history)
    assert points[0][0] == (event_count - AxisHistory.MAX_EVENTS) / 2048
    # Qt locks up when drawing more points than this.
    assert len(points) <= 65_535


def test_series_starts_at_last_known_value(request: pytest.FixtureRequest) -> None:
    device = device_initialization.physical_devices()[0]
    axis = Joystick()[device.device_guid.uuid].axis(6)
    axis.update(-0.25)
    request.addfinalizer(lambda: axis.update(0.0))

    series = DeviceAxisSeries()
    series.guid = str(device.device_guid.uuid)

    assert {value for _, value in _line_points(series.history(3))} == {-0.25}
