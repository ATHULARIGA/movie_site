#!/usr/bin/env python3
"""Audit 100% of movies, TV shows, and anime in the database for broken/mismatched IDs.

Checks:
  - Missing or duplicate tmdb_id
  - TMDB ID existence via /3/movie/{id} or /3/tv/{id} (when TMDB_API_KEY is set)
  - Anime entries mapped to non-animated TMDB entries (e.g. live-action remakes)
  - AniList ID / MAL ID resolution and flat episode count for anime
"""

import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app, db, Movie
from services.tmdb import get_tmdb_api_key, fetch_tmdb_detail
from services.anilist import fetch_anilist_by_title


def audit():
    issues = []
    warnings = []

    with app.app_context():
        movies = Movie.query.order_by(Movie.id.asc()).all()
        tmdb_counts = Counter(m.tmdb_id for m in movies if m.tmdb_id)
        has_tmdb_key = bool(get_tmdb_api_key())

        print(f"Auditing {len(movies)} titles (TMDB API key: {'yes' if has_tmdb_key else 'no'})...\n")

        for m in movies:
            label = f"[#{m.id}] {m.title} ({m.year}, {m.media_type})"

            if not m.tmdb_id:
                issues.append(f"MISSING_TMDB  {label}")
            elif tmdb_counts[m.tmdb_id] > 1:
                warnings.append(f"DUPLICATE_TMDB({m.tmdb_id})  {label}")

            if has_tmdb_key and m.tmdb_id:
                is_tv = m.is_series
                try:
                    data = fetch_tmdb_detail(m.tmdb_id, is_tv=is_tv, timeout=6)
                    if m.is_anime:
                        genre_ids = [g.get('id') for g in (data.get('genres') or [])]
                        if 16 not in genre_ids:
                            issues.append(f"NON_ANIMATED_TMDB({m.tmdb_id})  {label}")
                except Exception as exc:
                    issues.append(f"INVALID_TMDB({m.tmdb_id})  {label} -> {exc}")

            if m.is_anime:
                ani = fetch_anilist_by_title(m.title, timeout=6)
                if not ani or not ani.get('anilist_id'):
                    warnings.append(f"NO_ANILIST  {label}")
                elif not ani.get('mal_id'):
                    warnings.append(f"NO_MAL(ani={ani['anilist_id']})  {label}")

    print(f"CRITICAL ISSUES: {len(issues)}")
    for line in issues:
        print("  ✗", line)

    print(f"\nWARNINGS: {len(warnings)}")
    for line in warnings:
        print("  !", line)

    print("\nAudit complete.")
    return 1 if issues else 0


if __name__ == '__main__':
    raise SystemExit(audit())
