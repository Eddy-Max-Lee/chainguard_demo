"""Localize generated prose while keeping evidence and identifiers verbatim.

Normalize copies at presentation boundaries, including persisted analysis, rather
than rewriting the raw text against which signal quotes were validated.
"""

import re
from copy import deepcopy
from functools import lru_cache

from opencc import OpenCC

_GENERATED_FIELDS = frozenset({
    "summary", "title", "notice", "final_summary", "feedback", "reply", "label",
    "context_role", "data_gaps", "pending_checks",
})
# These containers originate outside generated analysis, even when their fields
# happen to share a name (such as a citation's title or a metadata label).
_OPAQUE_FIELDS = frozenset({
    "sources", "source", "public_source", "metadata", "meta", "cache",
    "analyzed_text", "original_text", "quote", "content",
})
_LITERAL_FIELDS = frozenset({
    "quote", "mention", "canonical_name", "name", "address", "value", "url",
})
_PROTECTED_TEXT = re.compile(
    r"```[\s\S]*?```|`[^`\n]*`"
    r"|https?://[^\s<>\x22\x27`「」『』“”，。；！？]+"
    r"|@[\w.]+"
    r"|\b0x[a-fA-F0-9]{40}\b"
    r"|\b(?:bc1|[13])[a-zA-HJ-NP-Z0-9]{25,90}\b"
    r"|\bT[1-9A-HJ-NP-Za-km-z]{33}\b"
    r"|「[^」]*」|『[^』]*』|“[^”]*”"
)


@lru_cache(maxsize=1)
def _converter():
    # Initialization or conversion failures must be visible: silently returning
    # Simplified prose would conceal a broken output-language guarantee.
    return OpenCC("s2twp")


def to_traditional(text: str, protected=()) -> str:
    """Convert prose to Taiwan Traditional Chinese, preserving literal spans."""
    # Keep evidence verdict terminology: Taiwan vocabulary conversion can turn
    # "證據支持" into software-style "證據支援", changing its intended meaning.
    protected = (*protected, '證據支持', '證據大致支持', '支持與反駁證據並存')
    spans = [match.span() for match in _PROTECTED_TEXT.finditer(text)]
    for literal in protected:
        if not isinstance(literal, str) or not literal:
            continue
        start = 0
        while (start := text.find(literal, start)) >= 0:
            spans.append((start, start + len(literal)))
            start += len(literal)
    # Merge overlaps so a raw quote containing a URL or another quote is intact.
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    parts = []
    position = 0
    converter = _converter()
    for start, end in merged:
        parts.extend((converter.convert(text[position:start]).replace("賬", "帳").replace("證據支援", "證據支持"), text[start:end]))
        position = end
    parts.append(converter.convert(text[position:]).replace("賬", "帳").replace("證據支援", "證據支持"))
    return "".join(parts)


def _literals(value):
    """Collect source quotes and identity strings before converting any prose."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key in _LITERAL_FIELDS and isinstance(item, str) and item:
                yield item
            elif isinstance(item, (dict, list)):
                yield from _literals(item)
    elif isinstance(value, list):
        for item in value:
            yield from _literals(item)


def _localize(value, protected, generated=False):
    if isinstance(value, str):
        return to_traditional(value, protected) if generated else value
    if isinstance(value, list):
        return [_localize(item, protected, generated) for item in value]
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "content" and value.get("role") == "assistant":
                value[key] = _localize(item, protected, generated=True)
            elif key not in _OPAQUE_FIELDS:
                value[key] = _localize(item, protected, key in _GENERATED_FIELDS)
    return value


def localize_analysis(payload: dict) -> dict:
    """Return an independent presentation copy with only generated prose converted."""
    return _localize(deepcopy(payload), tuple(set(_literals(payload))))


def localize_reply(result: dict) -> dict:
    """Normalize chatbot reply prose while retaining sources and evidence verbatim."""
    return localize_analysis(result)


def traditional_output(function):
    """Normalize generated results, including a reused legacy cache result."""
    from functools import wraps
    @wraps(function)
    def wrapped(*args, **kwargs):
        return localize_analysis(function(*args, **kwargs))
    return wrapped
