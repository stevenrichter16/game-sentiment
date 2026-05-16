"""Reddit adapter.

Resolve: searches subreddits via PRAW, returns the closest matches.
Collect: stub — wire in the existing reddit_scraper.py logic here.

Requires:
  REDDIT_CLIENT_ID
  REDDIT_CLIENT_SECRET
  REDDIT_USER_AGENT (optional, defaults to "gamesent/0.1")
"""
from __future__ import annotations

import os
from collections.abc import Iterator

from ..base import Scraper
from ..models import Candidate, CollectLimits, Record


class RedditAdapter(Scraper):
    source_name = "reddit_post"
    needs_credentials = True

    def __init__(self) -> None:
        self._reddit = None
        self._client_id = os.getenv("REDDIT_CLIENT_ID")
        self._client_secret = os.getenv("REDDIT_CLIENT_SECRET")
        self._user_agent = os.getenv("REDDIT_USER_AGENT", "gamesent/0.1")

    @property
    def available(self) -> bool:
        return bool(self._client_id and self._client_secret)

    def _client(self):
        if self._reddit is not None:
            return self._reddit
        if not self.available:
            raise RuntimeError("Reddit credentials missing.")
        import praw  # lazy import so the package works without praw installed
        self._reddit = praw.Reddit(
            client_id=self._client_id,
            client_secret=self._client_secret,
            user_agent=self._user_agent,
        )
        self._reddit.read_only = True
        return self._reddit

    def resolve(self, game_name: str, *, limit: int = 5) -> list[Candidate]:
        if not self.available:
            print("[reddit] credentials missing; skipping resolve")
            return []
        try:
            reddit = self._client()
            results = list(reddit.subreddits.search(game_name, limit=limit))
        except Exception as e:
            print(f"[reddit] resolve error: {e}")
            return []

        out: list[Candidate] = []
        for sr in results:
            out.append(Candidate(
                source="reddit",
                source_id=sr.display_name,
                display_name=f"r/{sr.display_name}",
                extra={
                    "subscribers": getattr(sr, "subscribers", None),
                    "description": (getattr(sr, "public_description", "") or "")[:200],
                },
            ))
        # Prefer subs with more subscribers — usually the official game sub
        out.sort(key=lambda c: c.extra.get("subscribers") or 0, reverse=True)
        return out

    def collect(
        self,
        source_id: str,
        *,
        game_canonical: str,
        limits: CollectLimits,
    ) -> Iterator[Record]:
        # TODO: wire in reddit_scraper.py logic.
        # For each submission in the subreddit:
        #   - Post itself -> source="reddit_post", player_confidence=0.9
        #   - Each comment -> source="reddit_comment", player_confidence=0.85
        # Lower confidence if the subreddit is general (r/Games) rather than game-specific.
        raise NotImplementedError("Reddit collect not wired in yet.")
