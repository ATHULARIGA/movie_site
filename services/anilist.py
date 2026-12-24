import time
import requests

ANILIST_URL = 'https://graphql.anilist.co'
_CACHE: dict[str, tuple[float, dict | None]] = {}
_CACHE_TTL = 900  # 15 minutes

_QUERY = """
query ($search: String) {
  Media(search: $search, type: ANIME, sort: POPULARITY_DESC) {
    id
    idMal
    title { romaji english native }
    format
    status
    season
    seasonYear
    episodes
    nextAiringEpisode { episode airingAt }
    duration
    averageScore
    countryOfOrigin
    genres
    studios(isMain: true) { nodes { name } }
    coverImage { large extraLarge }
    bannerImage
  }
}
"""


def fetch_anilist_by_title(title: str, timeout: int = 5) -> dict | None:
    """Fetch anime metadata from the public AniList GraphQL API (no API key required)."""
    key = (title or '').strip().lower()
    if not key:
        return None

    now = time.time()
    cached = _CACHE.get(key)
    if cached and (now - cached[0]) < _CACHE_TTL:
        return cached[1]

    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _QUERY, 'variables': {'search': title.strip()}},
            timeout=timeout,
        )
        if resp.status_code != 200:
            _CACHE[key] = (now, None)
            return None
        media = (resp.json().get('data') or {}).get('Media')
        if not media:
            _CACHE[key] = (now, None)
            return None

        next_ep = (media.get('nextAiringEpisode') or {}).get('episode')
        total_eps = media.get('episodes')
        if not total_eps and isinstance(next_ep, int) and next_ep > 1:
            total_eps = next_ep - 1

        studios = [
            s.get('name') for s in ((media.get('studios') or {}).get('nodes') or [])
            if s.get('name')
        ]
        season = media.get('season')
        season_year = media.get('seasonYear')
        premiered = f"{season.title()} {season_year}" if (season and season_year) else (str(season_year) if season_year else None)
        score_raw = media.get('averageScore')
        cover = media.get('coverImage') or {}

        result = {
            'anilist_id': media.get('id'),
            'mal_id': media.get('idMal'),
            'title': (media.get('title') or {}).get('english') or (media.get('title') or {}).get('romaji') or title,
            'format': media.get('format'),
            'status': media.get('status'),
            'premiered': premiered,
            'duration': f"{media['duration']} min" if media.get('duration') else None,
            'score': round(score_raw / 10.0, 1) if score_raw else None,
            'country': media.get('countryOfOrigin'),
            'genres': media.get('genres') or [],
            'studios': ', '.join(studios) if studios else None,
            'total_episodes': int(total_eps) if total_eps else 0,
            'next_airing_ep': int(next_ep) if next_ep else None,
            'cover_url': cover.get('extraLarge') or cover.get('large'),
            'banner_url': media.get('bannerImage'),
        }
        _CACHE[key] = (now, result)
        return result
    except Exception:
        return None
