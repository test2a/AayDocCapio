"""core/drafting — Qt-free drafting workspace core (document model + store)."""

from core.drafting.document import (
    BLOCK_KINDS,
    PAGE_BREAK_MARKER,
    SCHEMA_VERSION,
    Block,
    DraftDocument,
    Section,
    new_document,
    new_id,
)
from core.drafting.store import DraftStore, SCHEMA_VERSION as STORE_SCHEMA_VERSION

__all__ = [
    "BLOCK_KINDS",
    "PAGE_BREAK_MARKER",
    "SCHEMA_VERSION",
    "STORE_SCHEMA_VERSION",
    "Block",
    "DraftDocument",
    "Section",
    "new_document",
    "new_id",
    "DraftStore",
]
