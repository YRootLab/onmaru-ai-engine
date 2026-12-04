"""W7 deterministic query interpretation and plan proposals (no execution)."""
from .categories import DEFAULT_CATEGORY_ENTRIES, resolve_category_code
from .clarify import ClarificationManager, SufficiencyResult
from .dictionary import DICTIONARY_VERSION, RULES_VERSION, CatalogEntry
from .frame import FrameBuilder, build_query_frame, derive_hard_filters
from .grounding import CatalogGrounder, GroundedMatch, GroundingResult
from .llm_parser import (
    LLMParseResult,
    LLMQueryParser,
    LLMQueryParserConfig,
    ParsedTravelSlots,
)
from .normalization import normalize_query
from .planner import QueryPlanner
from .references import ReferenceMatch, ReferenceResolver, ReferenceType

__all__ = [
    "CatalogEntry",
    "CatalogGrounder",
    "ClarificationManager",
    "DEFAULT_CATEGORY_ENTRIES",
    "DICTIONARY_VERSION",
    "FrameBuilder",
    "GroundedMatch",
    "GroundingResult",
    "LLMParseResult",
    "LLMQueryParser",
    "LLMQueryParserConfig",
    "ParsedTravelSlots",
    "QueryPlanner",
    "RULES_VERSION",
    "ReferenceMatch",
    "ReferenceResolver",
    "ReferenceType",
    "SufficiencyResult",
    "build_query_frame",
    "derive_hard_filters",
    "normalize_query",
    "resolve_category_code",
]
