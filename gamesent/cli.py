"""Command-line interface for gamesent.

Examples:
    # Resolve a game name to source IDs across all available adapters
    python -m gamesent resolve "Hades II"

    # Same, but auto-pick the top match (for scripts)
    python -m gamesent resolve "Hades II" --no-interactive

    # (Once collect adapters are wired) collect records for a resolved game
    python -m gamesent collect "Hades II" --max-per-source 1000
"""
from __future__ import annotations

import argparse

from .adapters.metacritic import MetacriticAdapter
from .adapters.reddit import RedditAdapter
from .adapters.steam import SteamAdapter
from .adapters.youtube import YouTubeAdapter
from .orchestrator import Orchestrator
from .storage import Store


def build_adapters() -> list:
    return [
        SteamAdapter(),
        RedditAdapter(),
        YouTubeAdapter(),
        MetacriticAdapter(),
    ]


def cmd_resolve(args: argparse.Namespace) -> None:
    store = Store(args.db)
    try:
        orch = Orchestrator(build_adapters(), store)
        identity = orch.resolve(args.game_name, interactive=not args.no_interactive)

        print("\n--- Resolved identity ---")
        print(f"Canonical: {identity.canonical_name}")
        for src, sid in identity.sources.items():
            print(f"  {src:<26}  {sid}")
        print(f"\nCached in {args.db}.")
    finally:
        store.close()


def cmd_collect(args: argparse.Namespace) -> None:
    store = Store(args.db)
    try:
        cached = store.get_identity(args.game_name)
        if cached is None:
            print(f"No cached identity for '{args.game_name}'. Run `resolve` first.")
            return
        print(f"Identity for '{args.game_name}':")
        for src, sid in cached["sources"].items():
            print(f"  {src:<26}  {sid}")
        print("\ncollect: not wired yet. Plug existing scrapers into each adapter's collect() method.")
    finally:
        store.close()


def main() -> None:
    p = argparse.ArgumentParser(prog="gamesent", description="Game sentiment scraper.")
    p.add_argument("--db", default="gamesent.db", help="SQLite path (default: gamesent.db)")
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("resolve", help="Resolve a game name to source IDs across all adapters.")
    pr.add_argument("game_name")
    pr.add_argument("--no-interactive", action="store_true",
                    help="Auto-pick top Steam match instead of prompting.")
    pr.set_defaults(func=cmd_resolve)

    pc = sub.add_parser("collect", help="Collect records for a resolved game (TODO).")
    pc.add_argument("game_name", help="Canonical name from a prior resolve.")
    pc.set_defaults(func=cmd_collect)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
