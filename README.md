# gamesent — Game Sentiment Scraper Suite

A pipeline for collecting player-generated text about a video game from across the internet, normalizing it into a uniform schema, and storing it in SQLite for downstream sentiment analysis.

**Status:** scaffolding complete. Identity resolution works end-to-end. Record collection (`collect()`) is stubbed in every adapter and is the next work item.

---

## What this project is for

The end goal is a corpus of player posts about a given game, ready to be fed into an LLM (or a smaller model distilled from LLM judgments) for sentiment analysis. Specific downstream uses imagined:

- Mining common criticism / praise patterns across a game's player base
- Training data for game-design ML systems (e.g. distilling LLM judgments of "what makes a complaint constructive" into a runtime classifier)
- Comparative analysis across similar games

This repo handles **phase 1 — data collection only**. Sentiment analysis is a separate phase that will read from the SQLite store this produces.

---

## How it works

```
        game name (string)
                ↓
        ┌───────────────────┐
        │ Identity resolver │   Steam first; locks canonical name + appid.
        └─────────┬─────────┘
                  ↓ (canonical name)
   ┌──────────┬───┴────┬───────────┬──────────────┐
   ↓          ↓        ↓           ↓              ↓
 Steam     Reddit   YouTube   Metacritic    (future sources)
 reviews   posts    comments   user reviews
   ↓          ↓        ↓           ↓
        ┌───────────────────┐
        │    Normalizer     │   All adapters produce Record(...)
        └─────────┬─────────┘
                  ↓
        ┌───────────────────┐
        │   SQLite store    │   gamesent.db: records + identities
        └───────────────────┘
                  ↓
            sentiment analysis (separate phase)
```

### Why Steam-first

Steam's appid is the most reliable primary key for game identity on PC. The display name returned by Steam's search becomes the `canonical_name` that all other adapters then use as their search string. Console-exclusive games hit a `RuntimeError` in the orchestrator today and need a manual resolution path (TODO).

### Why a normalized `Record`

Downstream sentiment analysis should not care which source a record came from. Every adapter's `collect()` yields the same dataclass shape, so analysis code can run uniformly over the corpus, filter by source, or weight by confidence.

### `player_confidence` (0.0–1.0)

A per-record tag set by the adapter, indicating how likely the author actually played the game. Examples:

| Source                                | Confidence |
| ------------------------------------- | ---------- |
| Steam review (verified owner)         | 1.0        |
| Reddit post in game's own subreddit   | 0.9        |
| Reddit comment in r/Games on a thread | 0.5        |
| YouTube comment on launch trailer     | 0.6        |
| YouTube "haven't played but…" comment | 0.1        |
| Metacritic user review                | 0.85       |

This is **not** a hard filter — noisy records are kept and tagged. Sentiment analysis decides whether to threshold, weight, or stratify by confidence. The point is to keep signal without polluting the corpus.

---

## File structure

```
gamesent/
├── __init__.py
├── __main__.py              # python -m gamesent → cli.main
├── cli.py                   # argparse entry point; resolve / collect subcommands
├── models.py                # Record, Candidate, GameIdentity, CollectLimits, hash_author
├── base.py                  # Scraper ABC — the contract every adapter implements
├── orchestrator.py          # Steam-first resolution flow with parallel secondary adapters
├── storage.py               # SQLite schema + Store wrapper
├── requirements.txt         # requests, praw
└── adapters/
    ├── __init__.py
    ├── steam.py             # WORKING resolver (storesearch API + SearchApps fallback); collect() stub
    ├── reddit.py            # WORKING resolver via PRAW subreddit search; collect() stub
    ├── youtube.py           # WORKING resolver via YouTube Data API v3; collect() stub
    └── metacritic.py        # FULLY STUBBED — no public API, ToS concerns
```

---

## The Scraper contract

Every adapter implements:

```python
class Scraper(ABC):
    source_name: str = ""              # e.g. "steam_review", "reddit_post"
    needs_credentials: bool = False

    @property
    def available(self) -> bool:       # False = orchestrator skips this adapter
        return True

    @abstractmethod
    def resolve(self, game_name: str, *, limit: int = 5) -> list[Candidate]: ...

    @abstractmethod
    def collect(
        self, source_id: str, *, game_canonical: str, limits: CollectLimits
    ) -> Iterator[Record]: ...
```

Missing credentials should flip `available` to False, not raise. The orchestrator logs and skips unavailable adapters without crashing the run.

---

## The Record schema

```python
@dataclass
class Record:
    source: str               # "steam_review", "reddit_post", "reddit_comment", "youtube_comment", ...
    source_id: str            # stable id within that source
    game_canonical: str       # e.g. "Caves of Qud"
    game_source_id: str       # e.g. "333640" (Steam appid) or "cavesofqud" (subreddit)
    created_utc: float
    text: str
    author_hash: str | None   # sha256(handle)[:16], never raw username
    parent_id: str | None     # for threaded sources (Reddit comments, YT replies)
    score: int | None         # upvotes / helpful count
    player_confidence: float  # 0.0-1.0, set per-record by adapter
    source_metadata: dict     # JSON blob: playtime, voted_up, channel name, etc.
```

SQLite schema mirrors this — see `storage.py`. Records are unique on `(source, source_id)`.

---

## Source-by-source status

### Steam — fully working resolver, collect stubbed

- Resolver hits `https://store.steampowered.com/api/storesearch/?term=<q>&l=english&cc=US`
- Falls back to `https://steamcommunity.com/actions/SearchApps/<q>` on 403 / failure
- No authentication required
- collect() needs to be wired in — see "Next work" below

### Reddit — working resolver (with creds), collect stubbed

- Uses PRAW (`praw>=7.7`)
- Resolver calls `reddit.subreddits.search(game_name)`, sorts by subscriber count (favors the game's own sub)
- Requires env vars: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, optionally `REDDIT_USER_AGENT`
- Get credentials by registering a "script" app at https://www.reddit.com/prefs/apps
- Lazy-imports praw so the package works without praw installed when Reddit isn't used

### YouTube — working resolver (with API key), collect stubbed

- Hits `https://www.googleapis.com/youtube/v3/search?type=video&q=<game>+review`
- Requires env var `YOUTUBE_API_KEY` (Google Cloud Console → YouTube Data API v3)
- Returns top videos by relevance; each video ID becomes a collect() target
- Quota: 10,000 units/day on free tier; search costs 100 units per call

### Metacritic — fully stubbed

- No public API; HTML scraping has ToS risk
- `available` is hardcoded to False
- If implementing: search URL is `https://www.metacritic.com/search/<urlencoded>/?category=13`
- Decide on the ToS/scraping question first before writing code

### Explicitly excluded sources

- **Twitter/X**: API became paid in 2023 (~$100/mo minimum), not viable for a hobby pipeline
- **Discord**: scraping violates their ToS
- **TikTok / Instagram**: no usable comment API

---

## Setup

```bash
pip install -r gamesent/requirements.txt

# Required for Reddit adapter:
export REDDIT_CLIENT_ID=...
export REDDIT_CLIENT_SECRET=...
export REDDIT_USER_AGENT="gamesent/0.1 by u/yourname"

# Required for YouTube adapter:
export YOUTUBE_API_KEY=...
```

Adapters without credentials report `available=False` and are silently skipped — you can run with Steam only and add others later.

---

## Usage

```bash
# Resolve a game name across all available adapters
python -m gamesent resolve "Caves of Qud"

# Non-interactive: auto-pick top Steam match instead of prompting
python -m gamesent resolve "Caves of Qud" --no-interactive

# After resolve, identity is cached in gamesent.db
# Collect is currently a stub — see "Next work" below
python -m gamesent collect "Caves of Qud"
```

Resolved identities persist in the `identities` table. Subsequent runs read the cache instead of re-resolving.

---

## Next work — in priority order

### 1. Wire Steam `collect()` (highest priority)

The standalone `steam_reviews_scraper.py` from prior conversation contains the working logic. Port it into `adapters/steam.py:SteamAdapter.collect()`:

- Endpoint: `https://store.steampowered.com/appreviews/{appid}?json=1`
- Use `filter=recent` and the cursor for deep pagination
- Map each review JSON to a Record:
  - `source = "steam_review"`
  - `source_id = review["recommendationid"]`
  - `author_hash = hash_author(review["author"]["steamid"])`
  - `text = review["review"]`
  - `score = review["votes_up"]`
  - `player_confidence = 1.0`
  - `source_metadata = {"voted_up": bool, "playtime_forever": int, "votes_funny": int, ...}`
- Honor `CollectLimits.max_records`, `since_utc`, `until_utc`

### 2. Wire Reddit `collect()`

Standalone `reddit_scraper.py` has the working logic. Port into `adapters/reddit.py:RedditAdapter.collect()`:

- Subreddit listing (sort=hot or new), then expand `submission.comments.replace_more(limit=0)`
- Emit two record types per submission:
  - Post: `source = "reddit_post"`, `player_confidence = 0.9`
  - Each comment: `source = "reddit_comment"`, `parent_id = comment.parent_id`, `player_confidence = 0.85`
- Lower confidence if the subreddit is general (r/Games rather than r/<gamename>)

### 3. Wire YouTube `collect()`

- Endpoint: `https://www.googleapis.com/youtube/v3/commentThreads?part=snippet,replies&videoId=<vid>&maxResults=100`
- Paginate via `nextPageToken`
- Emit top-level comment + each reply
- Default `player_confidence = 0.5`; consider a simple heuristic ("never played" / "haven't tried" → 0.2)
- Watch quota: each commentThreads.list call is 1 unit, but 5 videos × ~20 paginated pages = 100 units/game

### 4. Console-exclusive games path

Today `orchestrator.resolve()` raises if Steam returns no matches. Add a fallback: prompt the user to manually supply a canonical name, skip the Steam adapter, and proceed with whatever other adapters can resolve.

### 5. Metacritic decision

Either implement HTML scraping (review ToS first) or leave the stub in place permanently.

### 6. Then: sentiment analysis layer (separate phase)

Reads from `gamesent.db`, runs sentiment classification (probably an LLM call per record or per batch, possibly distilled into a smaller model later), writes results to a new `sentiments` table joined on `(source, source_id)`.

---

## Architectural choices to preserve

- **Adapters are independent**. They share an ABC and a Record schema, nothing else. Don't introduce cross-adapter dependencies.
- **Graceful degradation**. An adapter that can't run should report `available=False`, never crash the whole pipeline.
- **Lazy import** any heavyweight optional deps (like `praw` in `adapters/reddit.py`) so the package works for users who don't need them.
- **`player_confidence` stays per-record**. Don't filter at collect time — let downstream consumers decide.
- **`author_hash`, never raw usernames**. Use `models.hash_author()`. Privacy is a hard requirement.
- **Identity cache** in SQLite means subsequent runs are cheap. Re-resolving overwrites; that's fine.

---

## Testing recommendations

- The resolver is HTTP-bound but each adapter's resolve is mockable via `requests_mock` or `responses`
- For Steam, capture a real storesearch JSON response and replay against the parser
- For Reddit, mock praw's `subreddits.search` to return fixture Subreddit objects
- collect() implementations should be tested with paginated fixture data to verify cursor handling

---

## Known limitations / sharp edges

- The Steam storesearch endpoint sometimes returns unrelated DLC or soundtrack apps in the top results — the orchestrator's interactive prompt is meant to catch this. Non-interactive mode trusts the top result.
- Reddit's subreddit search ranks by relevance, not subscriber count; we resort post-fetch. This can occasionally promote a more popular but unrelated sub. Add a name-similarity tiebreaker if it becomes a problem.
- YouTube's relevance ordering depends on the API key's region; results may drift for the same query over time. Cache video IDs in the identity record if reproducibility matters.
- SQLite `INSERT OR REPLACE` is the dedup strategy for both records and identities. Concurrent writers from multiple processes are not supported — one collector at a time per DB file.