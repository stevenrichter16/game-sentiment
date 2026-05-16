"""Orchestrates identity resolution and (eventually) collection across all adapters.

Resolution strategy:
  1. Steam resolves first — most authoritative identity provider for PC/Steam games.
  2. User picks if multiple matches (or auto-picks top in non-interactive mode).
  3. Other adapters resolve in parallel using the chosen canonical name.
  4. Top match from each secondary adapter wins automatically.
  5. Identity is cached in SQLite so future collect() runs skip resolution.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .base import Scraper
from .models import Candidate, GameIdentity
from .storage import Store


class Orchestrator:
    def __init__(self, adapters: list[Scraper], store: Store) -> None:
        self.adapters = adapters
        self.store = store

    def resolve(self, game_name: str, *, interactive: bool = True) -> GameIdentity:
        # --- Step 1: Steam anchors the identity ---
        steam = self._find_adapter("steam_review")
        if steam is None or not steam.available:
            raise RuntimeError("Steam adapter required for resolution.")

        steam_candidates = steam.resolve(game_name, limit=5)
        if not steam_candidates:
            raise RuntimeError(
                f"No Steam matches for '{game_name}'. "
                "Game may be console-exclusive; manual resolution path is TODO."
            )

        chosen = self._pick(steam_candidates, interactive=interactive)
        canonical = chosen.display_name
        identity = GameIdentity(canonical_name=canonical)
        identity.sources["steam_review"] = chosen.source_id
        print(f"[steam] resolved → {canonical} (appid {chosen.source_id})")

        # --- Step 2: Other adapters resolve in parallel using canonical name ---
        others = [
            a for a in self.adapters
            if a.source_name != "steam_review" and a.available
        ]
        skipped = [
            a.source_name for a in self.adapters
            if a.source_name != "steam_review" and not a.available
        ]
        if skipped:
            print(f"Skipping unavailable adapters: {', '.join(skipped)}")

        if others:
            with ThreadPoolExecutor(max_workers=len(others)) as ex:
                futures = {ex.submit(a.resolve, canonical, limit=3): a for a in others}
                for fut in as_completed(futures):
                    adapter = futures[fut]
                    try:
                        cands = fut.result()
                    except Exception as e:
                        print(f"[{adapter.source_name}] resolve failed: {e}")
                        continue
                    if not cands:
                        print(f"[{adapter.source_name}] no matches")
                        continue
                    top = cands[0]
                    identity.sources[adapter.source_name] = top.source_id
                    print(f"[{adapter.source_name}] resolved → {top.display_name} (id {top.source_id})")

        # Cache for future runs
        self.store.save_identity(canonical, identity.sources, time.time())
        return identity

    # ---- helpers ----

    def _find_adapter(self, source_name: str) -> Scraper | None:
        return next((a for a in self.adapters if a.source_name == source_name), None)

    def _pick(self, candidates: list[Candidate], *, interactive: bool) -> Candidate:
        if len(candidates) == 1:
            return candidates[0]

        print("\nMultiple Steam matches:")
        for i, c in enumerate(candidates, 1):
            print(f"  {i}. {c.display_name}  (appid {c.source_id})")

        if not interactive:
            print(f"Non-interactive mode: picking #1 ({candidates[0].display_name})")
            return candidates[0]

        while True:
            raw = input("\nPick a number (or 'q' to abort): ").strip()
            if raw.lower() == "q":
                raise SystemExit("Resolution aborted.")
            try:
                idx = int(raw)
                if 1 <= idx <= len(candidates):
                    return candidates[idx - 1]
            except ValueError:
                pass
            print(f"Enter 1-{len(candidates)} or 'q'.")
