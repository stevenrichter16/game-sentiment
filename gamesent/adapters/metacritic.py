"""Metacritic adapter — STUB.

Metacritic has no public API. Their ToS restricts automated scraping.
Implement only after reviewing their terms for your use case.

If you proceed, the resolver should hit:
  https://www.metacritic.com/search/<urlencoded>/?category=13
Then parse anchor tags matching /game/<platform>/<slug> to extract candidates.
"""
from __future__ import annotations

from collections.abc import Iterator

from ..base import Scraper
from ..models import Candidate, CollectLimits, Record


class MetacriticAdapter(Scraper):
    source_name = "metacritic_user_review"

    @property
    def available(self) -> bool:
        return False  # flip to True once you've reviewed ToS and implemented

    def resolve(self, game_name: str, *, limit: int = 5) -> list[Candidate]:
        return []

    def collect(
        self,
        source_id: str,
        *,
        game_canonical: str,
        limits: CollectLimits,
    ) -> Iterator[Record]:
        raise NotImplementedError("Metacritic adapter is a stub.")
