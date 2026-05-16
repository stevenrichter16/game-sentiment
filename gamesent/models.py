"""Core data models. Every adapter speaks in these types.

The Record dataclass is the centerpiece — it's what collect() yields
and what sentiment analysis will consume. Keep it stable; everything
downstream depends on its shape.
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Candidate:
    """A possible game match returned by an adapter's resolve()."""
    source: str                                          # "steam", "reddit", "youtube", "metacritic"
    source_id: str                                       # appid, subreddit name, video id, slug
    display_name: str
    extra: dict[str, Any] = field(default_factory=dict)  # icon url, subscriber count, channel, etc.


@dataclass
class GameIdentity:
    """A game resolved across sources. The key for everything downstream."""
    canonical_name: str
    sources: dict[str, str] = field(default_factory=dict)  # adapter source_name -> source_id

    def to_dict(self) -> dict:
        return {"canonical_name": self.canonical_name, "sources": dict(self.sources)}


@dataclass
class Record:
    """Normalized record yielded by every adapter's collect().

    player_confidence (0.0-1.0) lets sentiment analysis filter or weight noisy sources.
    Steam reviews are ~1.0; YouTube comments on a launch trailer are ~0.6.
    Each adapter assigns its own confidence based on per-record heuristics.
    """
    source: str                                       # "steam_review", "reddit_post", "reddit_comment", "youtube_comment", ...
    source_id: str                                    # stable id within that source
    game_canonical: str
    game_source_id: str
    created_utc: float
    text: str
    author_hash: str | None = None
    parent_id: str | None = None
    score: int | None = None
    player_confidence: float = 0.5
    source_metadata: dict[str, Any] = field(default_factory=dict)

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CollectLimits:
    """Per-source caps passed to adapters."""
    max_records: int | None = None
    since_utc: float | None = None
    until_utc: float | None = None


def hash_author(handle: str | None) -> str | None:
    """Privacy-preserving author identifier. Stable across runs, not reversible."""
    if not handle or handle == "[deleted]":
        return None
    return hashlib.sha256(handle.encode("utf-8")).hexdigest()[:16]
