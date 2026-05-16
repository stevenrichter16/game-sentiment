"""Shared test fixtures.

The whole suite is hermetic: no network, no credentials. `requests` is
mocked with the `responses` library; PRAW is faked by injecting a
`FakeReddit` into `adapter._reddit` (the adapter returns it without ever
importing praw).
"""
from __future__ import annotations

import json
import pathlib

import pytest

from gamesent.models import Record
from gamesent.storage import Store

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> pathlib.Path:
    return FIXTURES


@pytest.fixture
def load_fixture():
    def _load(name: str):
        return json.loads((FIXTURES / name).read_text())

    return _load


@pytest.fixture
def tmp_db(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def store(tmp_db):
    s = Store(tmp_db)
    yield s
    s.close()


@pytest.fixture
def make_record():
    """Factory for a Record with sensible defaults; override any field."""

    def _mk(**kw) -> Record:
        base = dict(
            source="steam_review",
            source_id="rec1",
            game_canonical="Caves of Qud",
            game_source_id="333640",
            created_utc=1000.0,
            text="great game",
            author_hash="0123456789abcdef",
            parent_id=None,
            score=1,
            player_confidence=1.0,
            source_metadata={},
        )
        base.update(kw)
        return Record(**base)

    return _mk


# --------------------------------------------------------------------------
# Fake PRAW object graph (reddit.subreddit(name).new()/.hot() -> submissions,
# submission.comments.replace_more()/.list() -> comments)
# --------------------------------------------------------------------------


class FakeAuthor:
    def __init__(self, name: str):
        self.name = name


class FakeCommentForest:
    def __init__(self, comments):
        self._comments = comments
        self.replace_more_calls: list[int] = []

    def replace_more(self, limit=0):
        self.replace_more_calls.append(limit)

    def list(self):
        return list(self._comments)


class FakeComment:
    def __init__(self, id, body, score=0, created_utc=0.0, parent_id=None,
                 author="redditor", permalink="/r/x/c/1", is_submitter=False):
        self.id = id
        self.body = body
        self.score = score
        self.created_utc = created_utc
        self.parent_id = parent_id
        self.author = FakeAuthor(author) if author else None
        self.permalink = permalink
        self.is_submitter = is_submitter


class FakeSubmission:
    def __init__(self, id, title="title", selftext="post body", score=0,
                 created_utc=0.0, num_comments=0, permalink="/r/x/p/1",
                 author="redditor", is_self=True, link_flair_text=None,
                 over_18=False, url="", comments=None):
        self.id = id
        self.title = title
        self.selftext = selftext
        self.score = score
        self.created_utc = created_utc
        self.num_comments = num_comments
        self.permalink = permalink
        self.author = FakeAuthor(author) if author else None
        self.is_self = is_self
        self.link_flair_text = link_flair_text
        self.over_18 = over_18
        self.url = url
        self.comments = FakeCommentForest(comments or [])


class FakeSubreddit:
    def __init__(self, display_name, submissions):
        self.display_name = display_name
        self._subs = submissions

    def new(self, limit=None):
        return iter(self._subs if limit is None else self._subs[:limit])

    def hot(self, limit=None):
        return iter(self._subs if limit is None else self._subs[:limit])


class FakeReddit:
    def __init__(self, mapping):
        self._map = mapping
        self.read_only = False

    def subreddit(self, name):
        return self._map[name]


@pytest.fixture
def fake_comment():
    return FakeComment


@pytest.fixture
def fake_submission():
    return FakeSubmission


@pytest.fixture
def make_fake_reddit():
    def _mk(display_name: str, submissions) -> FakeReddit:
        return FakeReddit({display_name: FakeSubreddit(display_name, submissions)})

    return _mk
