from __future__ import annotations

from typing import Final

PAGING_ARGUMENTS: Final = frozenset({"page", "limit"})
"""The argument names a list read cannot declare, which spec-mcp and spec-agents refuse."""
