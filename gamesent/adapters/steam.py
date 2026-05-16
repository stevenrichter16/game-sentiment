"""Steam adapter.

Resolve: hits the public storefront search endpoint (no auth needed).
        Falls back to the community SearchApps endpoint if storesearch fails.
Collect: streams reviews from the public appreviews endpoint with cursor
        pagination (no auth). Newest-first; honors CollectLimits.
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from urllib.parse import quote

import requests

from ..base import Scraper
from ..models import Candidate, CollectLimits, Record, hash_author


class SteamAdapter(Scraper):
    source_name = "steam_review"

    STORE_SEARCH = "https://store.steampowered.com/api/storesearch/"
    COMMUNITY_SEARCH = "https://steamcommunity.com/actions/SearchApps/{q}"
    APPREVIEWS = "https://store.steampowered.com/appreviews/{appid}"
    HEADERS = {"User-Agent": "gamesent/0.1"}

    NUM_PER_PAGE = 100   # Steam's max page size for appreviews
    PAGE_PAUSE = 0.3     # politeness delay between paginated requests

    def resolve(self, game_name: str, *, limit: int = 5) -> list[Candidate]:
        # Try the storefront API first — richer metadata, more reliable.
        try:
            resp = requests.get(
                self.STORE_SEARCH,
                params={"term": game_name, "l": "english", "cc": "US"},
                timeout=15,
                headers=self.HEADERS,
            )
            resp.raise_for_status()
            data = resp.json()
            items = data.get("items", [])[:limit]
            if items:
                return [
                    Candidate(
                        source="steam",
                        source_id=str(it["id"]),
                        display_name=it.get("name", "<unknown>"),
                        extra={
                            "tiny_image": it.get("tiny_image"),
                            "price": it.get("price"),
                            "platforms": it.get("platforms"),
                        },
                    )
                    for it in items
                ]
        except (requests.RequestException, ValueError) as e:
            print(f"[steam] storesearch failed, falling back: {e}")

        # Fallback: community SearchApps endpoint
        try:
            resp = requests.get(
                self.COMMUNITY_SEARCH.format(q=quote(game_name)),
                timeout=15,
                headers=self.HEADERS,
            )
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            print(f"[steam] community fallback failed: {e}")
            return []

        return [
            Candidate(
                source="steam",
                source_id=str(item["appid"]),
                display_name=item.get("name", "<unknown>"),
                extra={"icon": item.get("icon"), "logo": item.get("logo")},
            )
            for item in data[:limit]
        ]

    def collect(
        self,
        source_id: str,
        *,
        game_canonical: str,
        limits: CollectLimits,
    ) -> Iterator[Record]:
        """Stream Steam reviews for an appid, newest first, via cursor paging.

        ``filter=recent`` is the only filter that pages through the *entire*
        review history (``all`` is weighted and capped) and it returns reviews
        newest-first. That ordering lets us stop the moment we drop below
        ``since_utc`` instead of walking every review ever written;
        ``until_utc`` simply skips the too-new head of the stream.
        """
        appid = str(source_id)
        session = requests.Session()
        cursor = "*"
        emitted = 0

        while True:
            try:
                resp = session.get(
                    self.APPREVIEWS.format(appid=appid),
                    params={
                        "json": 1,
                        "filter": "recent",             # full-history, newest-first
                        "language": "all",              # keep all langs; tag, don't filter
                        "review_type": "all",
                        "purchase_type": "all",
                        "filter_offtopic_activity": 0,  # keep review-bomb posts too
                        "num_per_page": self.NUM_PER_PAGE,
                        "cursor": cursor,
                    },
                    timeout=20,
                    headers=self.HEADERS,
                )
                resp.raise_for_status()
                data = resp.json()
            except (requests.RequestException, ValueError) as e:
                print(f"[steam] appreviews fetch failed (appid {appid}): {e}")
                return

            if data.get("success") != 1:
                print(f"[steam] appreviews success={data.get('success')} (appid {appid}); stopping")
                return

            reviews = data.get("reviews") or []
            if not reviews:
                return  # end of stream

            for rv in reviews:
                rec_id = rv.get("recommendationid")
                if not rec_id:
                    continue

                created = float(rv.get("timestamp_created") or 0)
                if limits.until_utc is not None and created > limits.until_utc:
                    continue                       # still in the too-new head
                if limits.since_utc is not None and created < limits.since_utc:
                    return                          # past the window; rest are older

                author = rv.get("author") or {}
                yield Record(
                    source="steam_review",
                    source_id=str(rec_id),
                    game_canonical=game_canonical,
                    game_source_id=appid,
                    created_utc=created,
                    text=rv.get("review", ""),
                    author_hash=hash_author(author.get("steamid")),
                    parent_id=None,
                    score=rv.get("votes_up"),
                    player_confidence=1.0,          # verified owner
                    source_metadata={
                        "voted_up": rv.get("voted_up"),
                        "votes_funny": rv.get("votes_funny"),
                        "weighted_vote_score": rv.get("weighted_vote_score"),
                        "comment_count": rv.get("comment_count"),
                        "language": rv.get("language"),
                        "steam_purchase": rv.get("steam_purchase"),
                        "received_for_free": rv.get("received_for_free"),
                        "written_during_early_access": rv.get("written_during_early_access"),
                        "timestamp_updated": rv.get("timestamp_updated"),
                        "playtime_forever": author.get("playtime_forever"),
                        "playtime_at_review": author.get("playtime_at_review"),
                        "num_games_owned": author.get("num_games_owned"),
                        "num_reviews": author.get("num_reviews"),
                    },
                )
                emitted += 1
                if limits.max_records is not None and emitted >= limits.max_records:
                    return

            next_cursor = data.get("cursor")
            if not next_cursor or next_cursor == cursor:
                return  # Steam echoes the last cursor at end-of-stream
            cursor = next_cursor
            time.sleep(self.PAGE_PAUSE)
