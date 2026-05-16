"""Abstract base for source adapters.

Every adapter implements two methods:
  - resolve(game_name): return candidate matches for identity resolution
  - collect(source_id, ...): stream normalized Records

Adapters set `available` to False when credentials/config are missing.
The orchestrator skips unavailable adapters without crashing.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator

from .models import Candidate, CollectLimits, Record


class Scraper(ABC):
    # Subclasses override these.
    source_name: str = ""              # e.g. "steam_review", "reddit_post"
    needs_credentials: bool = False

    @property
    def available(self) -> bool:
        """Whether this adapter can run right now (credentials present, etc.)."""
        return True

    @abstractmethod
    def resolve(self, game_name: str, *, limit: int = 5) -> list[Candidate]:
        """Return candidate identities matching this name. Empty list if no matches."""

    @abstractmethod
    def collect(
        self,
        source_id: str,
        *,
        game_canonical: str,
        limits: CollectLimits,
    ) -> Iterator[Record]:
        """Stream normalized records for the resolved source_id."""
