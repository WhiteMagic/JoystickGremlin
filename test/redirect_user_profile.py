# SPDX-License-Identifier: GPL-3.0-only

"""Redirects Gremlin's user profile folder to a temporary one when imported.

Keeps tests and scripts from changing the user's configuration. It has to be imported
before any other Gremlin module, as `gremlin.config` reads the path on import.
"""

import sys
import tempfile
from unittest.mock import Mock

import gremlin.util

if "gremlin.config" in sys.modules:
    raise RuntimeError(
        "The user profile has to be redirected before gremlin.config is imported"
    )

gremlin.util.userprofile_path = Mock(return_value=tempfile.mkdtemp())
