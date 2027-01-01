# SPDX-License-Identifier: GPL-3.0-only

from __future__ import annotations

import uuid

from gremlin.single_instance import acquire_instance_lock


def test_lock_is_exclusive_until_released() -> None:
    # Unique name so that a Gremlin instance running on this machine has no effect.
    name = f"JoystickGremlinTest-{uuid.uuid4()}"

    lock = acquire_instance_lock(name)
    assert lock is not None
    assert acquire_instance_lock(name) is None

    lock.Close()
    assert acquire_instance_lock(name) is not None
