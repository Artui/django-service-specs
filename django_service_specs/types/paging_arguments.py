from __future__ import annotations

from typing import Final

PAGING_ARGUMENTS: Final = frozenset({"page", "limit"})
"""Names a list read cannot declare: spec-mcp refuses them on a paged tool, agents on a list."""
