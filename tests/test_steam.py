"""Phase 2: Steam adapter — locks resolve + collect behavior against real
captured JSON, then guards the refactor onto gamesent.http.

Steam's collect() already existed before the test suite, so these are
characterization tests (green from the start); they exist to make the
http.py refactor safe and to keep the behavior locked going forward. Tests
that exercise failure paths set assert_all_requests_are_fired=False so they
don't couple to the exact retry count (which changes in the refactor).
"""
import re

import responses

from gamesent.adapters.steam import SteamAdapter
from gamesent.models import CollectLimits, hash_author

APPREVIEWS = "https://store.steampowered.com/appreviews/333640"
STORESEARCH = "https://store.steampowered.com/api/storesearch/"
COMMUNITY = re.compile(r"https://steamcommunity\.com/actions/SearchApps/.*")


# ---- resolve ----

@responses.activate
def test_resolve_storesearch_happy(load_fixture):
    responses.add(responses.GET, STORESEARCH, json=load_fixture("steam_storesearch.json"))
    cands = SteamAdapter().resolve("Caves of Qud", limit=5)
    assert cands and cands[0].source == "steam"
    assert any(c.display_name == "Caves of Qud" for c in cands)
    assert all(c.source_id.isdigit() for c in cands)


@responses.activate(assert_all_requests_are_fired=False)
def test_resolve_falls_back_to_community_on_storesearch_failure():
    for _ in range(5):
        responses.add(responses.GET, STORESEARCH, status=500)
    responses.add(responses.GET, COMMUNITY, json=[
        {"appid": 333640, "name": "Caves of Qud", "icon": "i", "logo": "l"},
    ])
    cands = SteamAdapter().resolve("Caves of Qud")
    assert [c.source_id for c in cands] == ["333640"]


# ---- collect: mapping ----

@responses.activate
def test_collect_maps_fields_from_real_fixture(load_fixture):
    p1 = load_fixture("steam_appreviews_p1.json")
    responses.add(responses.GET, APPREVIEWS, json=p1)
    recs = list(SteamAdapter().collect(
        "333640", game_canonical="Caves of Qud",
        limits=CollectLimits(max_records=1)))
    r, rv = recs[0], p1["reviews"][0]
    assert r.source == "steam_review"
    assert r.source_id == str(rv["recommendationid"])
    assert r.game_source_id == "333640"
    assert r.created_utc == float(rv["timestamp_created"])
    assert r.text == rv["review"]
    assert r.author_hash == hash_author(rv["author"]["steamid"])
    assert re.fullmatch(r"[0-9a-f]{16}", r.author_hash)
    assert r.score == rv["votes_up"]
    assert r.player_confidence == 1.0
    assert {"voted_up", "playtime_forever", "language"} <= set(r.source_metadata)


# ---- collect: pagination ----

@responses.activate
def test_collect_paginates_until_empty(load_fixture):
    p1 = load_fixture("steam_appreviews_p1.json")
    p2 = load_fixture("steam_appreviews_p2.json")
    responses.add(responses.GET, APPREVIEWS, json=p1)
    responses.add(responses.GET, APPREVIEWS, json=p2)
    responses.add(responses.GET, APPREVIEWS, json={"success": 1, "reviews": [], "cursor": "END"})
    recs = list(SteamAdapter().collect(
        "333640", game_canonical="Caves of Qud", limits=CollectLimits()))
    assert len(recs) == len(p1["reviews"]) + len(p2["reviews"])
    assert len({r.source_id for r in recs}) == len(recs)


@responses.activate
def test_collect_respects_max_records(load_fixture):
    responses.add(responses.GET, APPREVIEWS, json=load_fixture("steam_appreviews_p1.json"))
    recs = list(SteamAdapter().collect(
        "333640", game_canonical="Caves of Qud",
        limits=CollectLimits(max_records=5)))
    assert len(recs) == 5


# ---- collect: window logic + cursor end-guard (deterministic synthetic data) ----

def _rev(rid, ts):
    return {"recommendationid": rid, "timestamp_created": ts, "timestamp_updated": ts,
            "review": f"t{rid}", "voted_up": True, "votes_up": 0, "votes_funny": 0,
            "weighted_vote_score": "0", "comment_count": 0, "language": "english",
            "steam_purchase": True, "received_for_free": False,
            "written_during_early_access": False,
            "author": {"steamid": f"s{rid}", "playtime_forever": 1}}


def _ids(limits):
    return [r.source_id for r in SteamAdapter().collect(
        "333640", game_canonical="g", limits=limits)]


@responses.activate
def test_collect_since_utc_stops_below_window():
    # cursor "*" == the first request's cursor, so the end-guard halts paging
    responses.add(responses.GET, APPREVIEWS, json={
        "success": 1, "cursor": "*",
        "reviews": [_rev("a", 1000), _rev("b", 900), _rev("c", 800), _rev("d", 700)]})
    assert _ids(CollectLimits(since_utc=850)) == ["a", "b"]


@responses.activate
def test_collect_until_utc_skips_too_new_head():
    responses.add(responses.GET, APPREVIEWS, json={
        "success": 1, "cursor": "*",
        "reviews": [_rev("a", 1000), _rev("b", 900), _rev("c", 800), _rev("d", 700)]})
    assert _ids(CollectLimits(until_utc=950)) == ["b", "c", "d"]


@responses.activate
def test_collect_cursor_endguard_prevents_infinite_loop():
    responses.add(responses.GET, APPREVIEWS, json={
        "success": 1, "cursor": "DUP",
        "reviews": [_rev("a", 4), _rev("b", 3), _rev("c", 2), _rev("d", 1)]})
    responses.add(responses.GET, APPREVIEWS, json={
        "success": 1, "cursor": "DUP", "reviews": [_rev("x", 0)]})
    assert _ids(CollectLimits()) == ["a", "b", "c", "d", "x"]
    assert len(responses.calls) == 2  # stops; no third request


@responses.activate
def test_collect_stops_on_success_zero():
    responses.add(responses.GET, APPREVIEWS, json={"success": 0, "reviews": []})
    assert _ids(CollectLimits()) == []


@responses.activate(assert_all_requests_are_fired=False)
def test_collect_stops_gracefully_on_fetch_failure():
    for _ in range(8):
        responses.add(responses.GET, APPREVIEWS, status=503)
    assert _ids(CollectLimits()) == []  # no exception escapes
