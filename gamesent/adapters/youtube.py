"""YouTube adapter.

Resolve: searches for top "<game> review" videos via YouTube Data API v3.
         source_id is a comma-separated list of video IDs that collect() will iterate.
Collect: stub — fetch comment threads for each video.

Requires:
  YOUTUBE_API_KEY  (https://console.cloud.google.com — enable YouTube Data API v3)
"""
from __future__ import annotations

import os
from collections.abc import Iterator

import requests

from ..base import Scraper
from ..models import Candidate, CollectLimits, Record


class YouTubeAdapter(Scraper):
    source_name = "youtube_comment"
    needs_credentials = True

    SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"

    def __init__(self) -> None:
        self._api_key = os.getenv("YOUTUBE_API_KEY")

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    def resolve(self, game_name: str, *, limit: int = 5) -> list[Candidate]:
        """Returns top videos for '<game> review'. Each is a collect() target."""
        if not self.available:
            print("[youtube] YOUTUBE_API_KEY missing; skipping resolve")
            return []

        params = {
            "key": self._api_key,
            "part": "snippet",
            "q": f"{game_name} review",
            "type": "video",
            "order": "relevance",
            "maxResults": limit,
        }
        try:
            resp = requests.get(self.SEARCH_URL, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            print(f"[youtube] resolve error: {e}")
            return []

        out: list[Candidate] = []
        for item in data.get("items", []):
            vid = item.get("id", {}).get("videoId")
            if not vid:
                continue
            snip = item.get("snippet", {})
            out.append(Candidate(
                source="youtube",
                source_id=vid,
                display_name=snip.get("title", "<no title>"),
                extra={
                    "channel": snip.get("channelTitle"),
                    "published": snip.get("publishedAt"),
                },
            ))
        return out

    def collect(
        self,
        source_id: str,
        *,
        game_canonical: str,
        limits: CollectLimits,
    ) -> Iterator[Record]:
        # TODO: implement commentThreads.list pagination.
        # https://www.googleapis.com/youtube/v3/commentThreads?part=snippet,replies&videoId=<id>&maxResults=100
        # Each top-level comment + each reply -> Record(source="youtube_comment", player_confidence=0.4-0.6)
        # Lower confidence than Steam/Reddit since YouTube commenters often haven't played.
        raise NotImplementedError("YouTube collect not wired in yet.")
