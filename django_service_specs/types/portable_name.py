from __future__ import annotations

import re
from typing import Final

PORTABLE_NAME: Final = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
"""The tool names spec-agents accepts: letters, digits, underscore and hyphen, up to 64."""
