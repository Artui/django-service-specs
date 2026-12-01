from __future__ import annotations

from typing import Literal

DenialStage = Literal["caller", "target", "scope"]
"""Which of the three questions a declared check answered ``False`` to.

``"caller"`` is ``has_permission``, asked of the caller and the spec before
anything runs; ``"target"`` is ``has_object_permission``, asked of the row a
call acts on; ``"scope"`` is ``has_scope_permission``, asked of the collection
a call reads. Only a caller's denial cannot reveal that a row exists, since it
is answered before any row is looked up.
"""
