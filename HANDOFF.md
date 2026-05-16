# Handoff — gamesent scraper (for a new Claude Code session)

> Read this first, then `README.md`. You are continuing a paused, multi-phase
> TDD implementation. Everything below is verified true as of the last session.

---

## TL;DR

`gamesent` is a phase-1 player-text **collection** pipeline (resolve a game's
identity across sources → collect normalized `Record`s into SQLite for a
*separate* downstream sentiment phase). Scaffolding, identity resolution, and
**Steam `collect()`** work and are verified. A phased TDD build-out of the
remaining adapters/features is **in progress and paused mid-Phase-2**.

**DO THIS NEXT:** finish Phase 2 — refactor `gamesent/adapters/steam.py` to use
`gamesent/http.py` (`get_json`) for both `resolve()` and `collect()`, keeping
`tests/test_steam.py` green (it's a refactor-under-test). Then proceed to
Phase 3 (Reddit `collect()`), strict red→green.

---

## Environment & how to run things

- **Working dir:** `/Users/steven/Downloads/files 2` (note the space in the path).
- **Deps are NOT global.** They live in a project-local `.venv`. System
  `python3` has neither `requests` nor `praw`. **Always** use:
  - Tests: `./.venv/bin/python -m pytest -q`
  - CLI: `./.venv/bin/python -m gamesent <args>`
  - Reinstall if needed: `./.venv/bin/pip install -r requirements-dev.txt`
- **GitHub:** pushed to `https://github.com/stevenrichter16/game-sentiment`
  (public), branch `main`, initial commit `414786b`. `gh` is authed as
  `stevenrichter16` (repo scope); git identity is set. **Push/commit only when
  the user explicitly asks.**
- `.gitignore` excludes `.venv/`, `*.db`, `__pycache__`, `.pytest_cache/`,
  `.claude/`. The pipeline's output DB (`gamesent.db`) is intentionally ignored.
- This file (`HANDOFF.md`) is **untracked/local** — not committed. Leave it that
  way unless the user asks to commit it.

Verify state quickly:
```
cd "/Users/steven/Downloads/files 2"
./.venv/bin/python -m pytest -q          # expect: 18 passed
./.venv/bin/python -m gamesent resolve "Caves of Qud" --no-interactive
```

---

## The plan (phased, TDD red→green)

| # | Phase | Status |
|---|-------|--------|
| 0 | Test harness (pytest/responses, conftest, fixtures, pytest.ini) | ✅ done |
| 1 | `gamesent/http.py` retry/backoff client | ✅ done — `tests/test_http.py` 8 green |
| 2 | Steam: characterization tests **+ refactor onto http.py** | ⏳ tests done (10 green); **refactor NOT done** |
| 3 | Reddit `collect()` | ⬜ pending (true red→green) |
| 4 | YouTube `collect()` | ⬜ pending (true red→green) |
| 5 | Console-exclusive resolve + `--canonical` override | ⬜ pending |
| 6 | Storage: `collection_state` checkpoint + `iter_records()` | ⬜ pending |
| 7 | `Orchestrator.collect()` + incremental/resume | ⬜ pending |
| 8 | CLI: wire `collect`, add `stats` + `export` | ⬜ pending |
| 9 | Finalize Metacritic permanent-stub (docstring + README + test) | ⬜ pending |
| 10 | README/docs rewrite, full suite green, live end-to-end smoke | ⬜ pending |

---

## Locked decisions (do not relitigate — user already chose these)

- **Metacritic stays permanently stubbed** (ToS). `available` remains `False`.
  Phase 9 is only: finalize the docstring + record the decision in README +
  add a test asserting `MetacriticAdapter().available is False` and
  `resolve()` returns `[]`. No scraping.
- **All three extras are in scope:** resumable/incremental collect, shared HTTP
  retry/backoff (already built as `http.py`), and `export` + `stats` commands.
- **Incremental/resume = `created_utc` watermark per `(game_canonical, source)`**,
  NOT mid-cursor resume. This keeps the `Scraper.collect()` signature stable
  (README "architectural choices to preserve"). Re-runs set
  `limits.since_utc = checkpoint watermark`; works generically for every adapter
  via the `since_utc` support they already honor.
- **Retry policy** (in `gamesent/http.py`): retry 429 / 5xx / connection /
  timeout with exponential backoff (honor `Retry-After`, capped 60s); every
  other 4xx is terminal and fails fast (notably YouTube 403 quota). `sleep` is
  injected for tests.
- **Sentiment analysis is OUT of scope** — README defines it as a separate
  phase. Do not create a `sentiments` table.

---

## TDD workflow expected for the remaining phases

For each new phase: **write failing tests first, run them, confirm RED, then
implement to GREEN, run again.** Steam (Phase 2) is the one exception — its code
predated the suite, so its tests are characterization (green from the start) and
the pending refactor must keep them green.

Tests are **hermetic**: no network, no credentials.
- `requests`-based code (Steam, YouTube, `http.py`): mock with `responses`.
- PRAW (Reddit): never import praw in tests — inject a fake into
  `adapter._reddit` (the adapter returns it without importing praw). Set
  `adapter._client_id`/`_client_secret` so `available` is `True`.
  `conftest.py` provides `make_fake_reddit`, `fake_submission`, `fake_comment`.
- A live end-to-end smoke is a **separate** step: marked `@pytest.mark.live`,
  deselected by default (`pytest.ini` has `addopts = -q -m "not live"`); run
  explicitly with `-m live`.

**`responses` gotcha:** `@responses.activate` defaults to
`assert_all_requests_are_fired=True`. For failure-path tests that don't consume
every registered response (retries change attempt counts), use
`@responses.activate(assert_all_requests_are_fired=False)` — see examples in
`tests/test_steam.py`.

---

## Invariants to preserve (from README "architectural choices")

- Adapters are independent — share only the `Scraper` ABC and `Record`. No
  cross-adapter imports/deps.
- Graceful degradation: missing creds → `available = False`, never raise.
  Orchestrator logs + skips. A failing source must not kill the whole run.
- Lazy-import heavy optional deps (`praw` is lazily imported in `reddit.py`;
  keep it that way — the suite must run without praw being needed).
- `player_confidence` is per-record; **never filter at collect time** — tag and
  let downstream decide.
- **Privacy is a hard requirement:** only `models.hash_author()` output, never
  raw handles. Also: the repo is **public** — keep test fixtures scrubbed of
  raw identifiers. The Steam `appreviews` fixtures already have **synthetic**
  steamids (`7656119` + zero-padded index); preserve that if you recapture.
- `Scraper.collect(source_id, *, game_canonical, limits)` signature is **fixed**.
  Don't add params for resume — use the watermark mechanism instead.
- SQLite `INSERT OR REPLACE` is the dedup strategy; one collector per DB file.

---

## What's new this effort (file map)

```
gamesent/http.py                     NEW  shared retry/backoff get_json + FetchError
gamesent/adapters/steam.py           MOD  collect() implemented (pre-suite); NOT yet on http.py
gamesent/adapters/__init__.py        NEW  (was missing; package was broken before)
requirements-dev.txt                 NEW  -r gamesent/requirements.txt + pytest + responses
pytest.ini                           NEW  testpaths=tests, pythonpath=., -m "not live", live marker
tests/conftest.py                    NEW  store/tmp_db/make_record/load_fixture + fake PRAW graph
tests/test_http.py                   NEW  8 tests, GREEN
tests/test_steam.py                  NEW  10 characterization tests, GREEN
tests/fixtures/steam_*.json          NEW  real storesearch + appreviews p1/p2 (steamids scrubbed)
tests/fixtures/youtube_*.json        NEW  crafted, schema-accurate search + commentThreads p1/p2
```
Prior session also: fixed the broken flat→package layout, created `.venv`,
wrote two memories (see `~/.claude/projects/-Users-steven-Downloads-files-2/memory/`,
indexed in `MEMORY.md`).

---

## Implementation notes for the pending phases

**Phase 2 finish (immediate):** Add `from ..http import FetchError, get_json` to
`steam.py`. Give `SteamAdapter` a `requests.Session` (add `__init__`). Replace
the inline `requests.get` + `raise_for_status` blocks in `resolve()` (both
storesearch and community fallback) and in `collect()` with `get_json(...)`,
catching `FetchError` where the old code caught `requests.RequestException`.
Behavior must be identical; `tests/test_steam.py` stays green. Note: the
community fallback returns a JSON *list*; `get_json` returns whatever `.json()`
yields, so that's fine at runtime.

**Phase 3 Reddit `collect()`** (README §"Wire Reddit collect()"):
- `reddit.subreddit(source_id)`, iterate `.new(limit=...)` (or `.hot`); per
  submission: `submission.comments.replace_more(limit=0)` then `.comments.list()`.
- Post → `source="reddit_post"`, `player_confidence=0.9`. Each comment →
  `source="reddit_comment"`, `parent_id=comment.parent_id`,
  `player_confidence=0.85`.
- Lower confidence when the subreddit is general vs game-specific — define a
  small heuristic (e.g. a `GENERAL_SUBS` set like `{"Games","gaming","pcgaming"}`,
  case-insensitive) and test it.
- `author_hash = hash_author(author.name)`; deleted author (`None`) → `None`.
- Honor `CollectLimits` (max_records; since/until on `created_utc`).
- `available is False` → yield nothing (no raise).
- `source_metadata`: subreddit, permalink, num_comments, link_flair_text,
  is_self, over_18, is_submitter, etc.

**Phase 4 YouTube `collect()`** (README §"Wire YouTube collect()"):
- `commentThreads.list?part=snippet,replies&videoId=<id>&maxResults=100`,
  paginate via `nextPageToken`. Use `gamesent/http.py` `get_json`.
- Top-level comment + each reply → `source="youtube_comment"`; reply
  `parent_id` = the top-level comment id.
- `created_utc` = parse ISO `publishedAt` → epoch. `score` = `likeCount`.
- `player_confidence` ≈ 0.5 default; lower (~0.2) on a "haven't played /
  never played / didn't play / no intention of playing" heuristic.
- 403 quota → `get_json` raises `FetchError` (terminal) → catch, log, stop.
- **Open design point:** README says YouTube `source_id` is a *comma-separated
  list* of video IDs that `collect()` iterates, but
  `Orchestrator.resolve()` currently stores only the single top candidate's
  `source_id`. Reconcile in Phase 4/7: either have `collect()` split on `,`
  (forward-compatible) and/or have YouTube resolve store top-N joined by `,`.

**Phase 6 Storage:** add `collection_state(game_canonical, source,
last_created_utc, last_cursor, updated_utc, PRIMARY KEY(game_canonical,
source))` to `SCHEMA` (it's `CREATE TABLE IF NOT EXISTS` via `executescript`, so
additive and safe on existing DBs). Add `save_checkpoint`/`get_checkpoint` and
`iter_records(game=None, source=None, since=None)` (generator for export). Keep
watermark = `last_created_utc`; `last_cursor` can be stored but is unused given
the contract-stability decision.

**Phase 7 `Orchestrator.collect()`:** iterate `identity.sources`
(`{adapter.source_name: source_id}`); for each, find the adapter by
`source_name`, call `adapter.collect(source_id, game_canonical=..., limits=...)`,
batch-write to `Store`, advance the checkpoint to max `created_utc` seen,
per-source `try/except` (one source failing logs + continues), return per-source
counts. Incremental/resume → set `limits.since_utc` to the checkpoint watermark.
Adapter `source_name`s: `steam_review`, `reddit_post`, `youtube_comment`,
`metacritic_user_review`.

**Phase 8 CLI:** wire `cmd_collect` (currently a stub that just prints): load
cached identity (error if absent → tell user to `resolve` first), build
`CollectLimits` from `--max-per-source`/`--since`/`--until`, add
`--source`/`--resume`/`--incremental`, call `Orchestrator.collect`, print
counts. Add `stats` (uses `Store.count_records`) and `export`
(JSONL default, `--format csv`, `-o FILE`, `--source`/`--since` filters via
`Store.iter_records`). `--since`/`--until` should accept ISO date or epoch.
README usage already advertises `collect "<game>" --max-per-source 1000`.

---

## Gotchas / landmines

- README "Next work" says to port `steam_reviews_scraper.py` /
  `reddit_scraper.py` "from prior conversation" — **those files do not exist
  anywhere**. Reconstruct from the README spec + API docs (Steam was).
- `python3` ≠ `.venv` python. Wrong interpreter → `ModuleNotFoundError`.
- Steam `collect()` cursor end-guard: Steam echoes the last cursor at
  end-of-stream; loop stops when `next_cursor == used_cursor` OR `reviews` empty.
- Public repo: never commit secrets; keep fixtures privacy-scrubbed.
- The two saved memories already capture the venv + missing-scrapers facts;
  they'll auto-load. This doc supersedes them in detail.

---

## Suggested first message for the new session

> Read HANDOFF.md and README.md. Resume the TDD plan: finish Phase 2 (refactor
> gamesent/adapters/steam.py onto gamesent/http.py, keeping tests/test_steam.py
> green), then continue red→green through Phases 3–10. Don't push unless I ask.
