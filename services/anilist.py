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
    description(asHtml: false)
    studios(isMain: true) { nodes { name } }
    coverImage { large extraLarge }
    bannerImage
    relations {
      edges {
        relationType
        node {
          id
          type
          format
          title { english romaji }
          coverImage { medium }
        }
      }
    }
  }
}
"""

_QUERY_BY_ID = """
query ($id: Int) {
  Media(id: $id, type: ANIME) {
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
    description(asHtml: false)
    studios(isMain: true) { nodes { name } }
    coverImage { large extraLarge }
    bannerImage
    relations {
      edges {
        relationType
        node {
          id
          type
          format
          title { english romaji }
          coverImage { medium }
        }
      }
    }
  }
}
"""


def _format_media(media: dict, fallback_title: str = '') -> dict:
    import re
    next_obj = media.get('nextAiringEpisode') or {}
    next_ep = next_obj.get('episode')
    next_airing_at = next_obj.get('airingAt')
    total_eps = media.get('episodes')
    if not total_eps and isinstance(next_ep, int) and next_ep > 1:
        total_eps = next_ep - 1

    relations = []
    allowed_rels = {'PREQUEL', 'SEQUEL', 'SIDE_STORY', 'PARENT'}
    for edge in ((media.get('relations') or {}).get('edges') or []):
        rel_type = edge.get('relationType') or ''
        node = edge.get('node') or {}
        if rel_type not in allowed_rels or node.get('type') != 'ANIME' or not node.get('id'):
            continue
        nt = node.get('title') or {}
        relations.append({
            'anilist_id': node.get('id'),
            'relation': rel_type.replace('_', ' ').title(),
            'format': node.get('format') or 'TV',
            'title': nt.get('english') or nt.get('romaji') or 'Untitled',
            'cover_url': (node.get('coverImage') or {}).get('medium'),
        })

    studios = [
        s.get('name') for s in ((media.get('studios') or {}).get('nodes') or [])
        if s.get('name')
    ]
    season = media.get('season')
    season_year = media.get('seasonYear')
    premiered = f"{season.title()} {season_year}" if (season and season_year) else (str(season_year) if season_year else None)
    score_raw = media.get('averageScore')
    cover = media.get('coverImage') or {}
    raw_desc = media.get('description') or ''
    clean_desc = re.sub(r'<[^>]+>', '', raw_desc).strip() or 'No description available.'
    t_obj = media.get('title') or {}

    return {
        'anilist_id': media.get('id'),
        'mal_id': media.get('idMal'),
        'title': t_obj.get('english') or t_obj.get('romaji') or fallback_title or 'Untitled',
        'romaji': t_obj.get('romaji') or '',
        'format': media.get('format'),
        'status': media.get('status'),
        'year': int(season_year) if season_year else 2025,
        'premiered': premiered,
        'duration': f"{media['duration']} min" if media.get('duration') else None,
        'score': round(score_raw / 10.0, 1) if score_raw else None,
        'country': media.get('countryOfOrigin'),
        'genres': media.get('genres') or [],
        'description': clean_desc,
        'studios': ', '.join(studios) if studios else None,
        'total_episodes': int(total_eps) if total_eps else 0,
        'next_airing_ep': int(next_ep) if next_ep else None,
        'next_airing_at': int(next_airing_at) if next_airing_at else None,
        'relations': relations[:8],
        'cover_url': cover.get('extraLarge') or cover.get('large'),
        'banner_url': media.get('bannerImage'),
    }


def fetch_anilist_by_id(anilist_id: int, timeout: int = 6) -> dict | None:
    """Fetch anime metadata by AniList ID (no API key required)."""
    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _QUERY_BY_ID, 'variables': {'id': int(anilist_id)}},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        media = (resp.json().get('data') or {}).get('Media')
        if not media:
            return None
        result = _format_media(media)
        _CACHE[result['title'].strip().lower()] = (time.time(), result)
        return result
    except Exception:
        return None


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

        result = _format_media(media, fallback_title=title)
        _CACHE[key] = (now, result)
        return result
    except Exception:
        return None


_TRENDING_CACHE: dict[str, tuple[float, list[dict]]] = {}
_TRENDING_TTL = 1800  # 30 minutes

_TRENDING_QUERY = """
query ($sort: [MediaSort], $status: MediaStatus) {
  Page(page: 1, perPage: 10) {
    media(type: ANIME, sort: $sort, status: $status, isAdult: false) {
      id
      idMal
      title { romaji english }
      format
      seasonYear
      episodes
      nextAiringEpisode { episode }
      averageScore
      coverImage { large }
      bannerImage
    }
  }
}
"""


_HOME_CACHE: dict[str, tuple[float, dict]] = {}
_HOME_TTL = 300  # 5 minutes

_HOME_QUERY = """
fragment mediaFields on Media {
  id
  idMal
  title { romaji english }
  coverImage { large extraLarge }
  bannerImage
  episodes
  duration
  averageScore
  format
  seasonYear
  nextAiringEpisode { episode }
}
query ($perPage: Int) {
  trending: Page(perPage: $perPage) {
    media(type: ANIME, sort: TRENDING_DESC, status_in: [RELEASING, FINISHED], isAdult: false) { ...mediaFields }
  }
  popular: Page(perPage: $perPage) {
    media(type: ANIME, sort: POPULARITY_DESC, status_in: [RELEASING, FINISHED], isAdult: false) { ...mediaFields }
  }
  topRated: Page(perPage: $perPage) {
    media(type: ANIME, sort: SCORE_DESC, status_in: [RELEASING, FINISHED], isAdult: false) { ...mediaFields }
  }
}
"""


def fetch_anilist_home(per_page: int = 12, timeout: int = 6) -> dict:
    """Single-query AniList home feed inspired by AnimeZone (cached 5 min)."""
    now = time.time()
    cached = _HOME_CACHE.get('home')
    if cached and (now - cached[0]) < _HOME_TTL:
        return cached[1]
    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _HOME_QUERY, 'variables': {'perPage': per_page}},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {'trending': [], 'popular': [], 'topRated': []}
        data = resp.json().get('data') or {}

        def _norm(items):
            out = []
            for idx, m in enumerate(items or [], start=1):
                t = m.get('title') or {}
                ne = (m.get('nextAiringEpisode') or {}).get('episode')
                eps = m.get('episodes') or (ne - 1 if isinstance(ne, int) and ne > 1 else None)
                sr = m.get('averageScore')
                out.append({
                    'rank': idx,
                    'anilist_id': m.get('id'),
                    'mal_id': m.get('idMal'),
                    'title': t.get('english') or t.get('romaji') or 'Untitled',
                    'format': m.get('format') or 'TV',
                    'year': m.get('seasonYear') or '',
                    'episodes': int(eps) if eps else None,
                    'score': round(sr / 10.0, 1) if sr else 0.0,
                    'cover': (m.get('coverImage') or {}).get('extraLarge') or (m.get('coverImage') or {}).get('large'),
                    'banner': m.get('bannerImage'),
                })
            return out

        result = {
            'trending': _norm((data.get('trending') or {}).get('media')),
            'popular': _norm((data.get('popular') or {}).get('media')),
            'topRated': _norm((data.get('topRated') or {}).get('media')),
        }
        _HOME_CACHE['home'] = (now, result)
        return result
    except Exception:
        return {'trending': [], 'popular': [], 'topRated': []}


_CATALOG_CACHE: dict[tuple, tuple[float, dict]] = {}
_CATALOG_TTL = 600  # 10 minutes

_GENRE_QUERY = """
query ($genre: String, $page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { hasNextPage currentPage lastPage }
    media(type: ANIME, genre: $genre, sort: POPULARITY_DESC, isAdult: false) {
      id
      idMal
      title { romaji english }
      coverImage { large extraLarge }
      bannerImage
      episodes
      averageScore
      format
      seasonYear
      nextAiringEpisode { episode }
    }
  }
}
"""

_STUDIO_QUERY = """
query ($search: String, $page: Int, $perPage: Int) {
  Studio(search: $search) {
    name
    media(page: $page, perPage: $perPage, sort: POPULARITY_DESC, isMain: true) {
      pageInfo { hasNextPage currentPage lastPage }
      nodes {
        id
        idMal
        type
        isAdult
        title { romaji english }
        coverImage { large extraLarge }
        bannerImage
        episodes
        averageScore
        format
        seasonYear
        nextAiringEpisode { episode }
      }
    }
  }
}
"""


def fetch_anilist_by_genre(genre: str, page: int = 1, per_page: int = 24, timeout: int = 6) -> dict:
    key = ('genre', genre.lower(), page)
    now = time.time()
    cached = _CATALOG_CACHE.get(key)
    if cached and (now - cached[0]) < _CATALOG_TTL:
        return cached[1]
    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _GENRE_QUERY, 'variables': {'genre': genre, 'page': page, 'perPage': per_page}},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {'items': [], 'has_next': False, 'page': page}
        pg = (resp.json().get('data') or {}).get('Page') or {}
        items = []
        for m in (pg.get('media') or []):
            t = m.get('title') or {}
            ne = (m.get('nextAiringEpisode') or {}).get('episode')
            eps = m.get('episodes') or (ne - 1 if isinstance(ne, int) and ne > 1 else None)
            sr = m.get('averageScore')
            items.append({
                'anilist_id': m.get('id'),
                'title': t.get('english') or t.get('romaji') or 'Untitled',
                'format': m.get('format') or 'TV',
                'year': m.get('seasonYear') or '',
                'episodes': int(eps) if eps else None,
                'score': round(sr / 10.0, 1) if sr else 0.0,
                'cover': (m.get('coverImage') or {}).get('extraLarge') or (m.get('coverImage') or {}).get('large'),
            })
        res = {'items': items, 'has_next': bool((pg.get('pageInfo') or {}).get('hasNextPage')), 'page': page}
        _CATALOG_CACHE[key] = (now, res)
        return res
    except Exception:
        return {'items': [], 'has_next': False, 'page': page}


def fetch_anilist_by_studio(studio: str, page: int = 1, per_page: int = 24, timeout: int = 6) -> dict:
    key = ('studio', studio.lower(), page)
    now = time.time()
    cached = _CATALOG_CACHE.get(key)
    if cached and (now - cached[0]) < _CATALOG_TTL:
        return cached[1]
    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _STUDIO_QUERY, 'variables': {'search': studio, 'page': page, 'perPage': per_page}},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {'name': studio, 'items': [], 'has_next': False, 'page': page}
        st = (resp.json().get('data') or {}).get('Studio') or {}
        media = st.get('media') or {}
        items = []
        for m in (media.get('nodes') or []):
            if m.get('type') != 'ANIME' or m.get('isAdult'):
                continue
            t = m.get('title') or {}
            ne = (m.get('nextAiringEpisode') or {}).get('episode')
            eps = m.get('episodes') or (ne - 1 if isinstance(ne, int) and ne > 1 else None)
            sr = m.get('averageScore')
            items.append({
                'anilist_id': m.get('id'),
                'title': t.get('english') or t.get('romaji') or 'Untitled',
                'format': m.get('format') or 'TV',
                'year': m.get('seasonYear') or '',
                'episodes': int(eps) if eps else None,
                'score': round(sr / 10.0, 1) if sr else 0.0,
                'cover': (m.get('coverImage') or {}).get('extraLarge') or (m.get('coverImage') or {}).get('large'),
            })
        res = {
            'name': st.get('name') or studio,
            'items': items,
            'has_next': bool((media.get('pageInfo') or {}).get('hasNextPage')),
            'page': page,
        }
        _CATALOG_CACHE[key] = (now, res)
        return res
    except Exception:
        return {'name': studio, 'items': [], 'has_next': False, 'page': page}


_BROWSE_QUERY = """
query (
  $page: Int,
  $perPage: Int,
  $search: String,
  $genre: String,
  $format: MediaFormat,
  $status: MediaStatus,
  $season: MediaSeason,
  $seasonYear: Int,
  $sort: [MediaSort]
) {
  Page(page: $page, perPage: $perPage) {
    pageInfo {
      hasNextPage
      currentPage
    }
    media(
      type: ANIME,
      isAdult: false,
      search: $search,
      genre: $genre,
      format: $format,
      status: $status,
      season: $season,
      seasonYear: $seasonYear,
      sort: $sort
    ) {
      id
      idMal
      title { english romaji }
      format
      status
      season
      seasonYear
      episodes
      averageScore
      genres
      nextAiringEpisode { episode }
      coverImage { extraLarge large }
    }
  }
}
"""

BROWSE_GENRES = [
    'Action', 'Adventure', 'Comedy', 'Drama', 'Ecchi', 'Fantasy',
    'Horror', 'Mahou Shoujo', 'Mecha', 'Music', 'Mystery',
    'Psychological', 'Romance', 'Sci-Fi', 'Slice of Life', 'Sports',
    'Supernatural', 'Thriller',
]


def fetch_anilist_browse(
    search: str = '',
    genre: str = '',
    fmt: str = '',
    status: str = '',
    season: str = '',
    year: int | None = None,
    sort: str = 'TRENDING_DESC',
    page: int = 1,
    per_page: int = 24,
    timeout: int = 7,
) -> dict:
    """Query AniList catalog with multi-facet browse filters and caching."""
    valid_sorts = {'TRENDING_DESC', 'POPULARITY_DESC', 'SCORE_DESC', 'START_DATE_DESC', 'FAVOURITES_DESC'}
    valid_formats = {'TV', 'MOVIE', 'OVA', 'ONA', 'SPECIAL'}
    valid_statuses = {'RELEASING', 'FINISHED', 'NOT_YET_RELEASED'}
    valid_seasons = {'WINTER', 'SPRING', 'SUMMER', 'FALL'}

    sort = sort if sort in valid_sorts else 'TRENDING_DESC'
    page = max(1, int(page or 1))
    search_clean = (search or '').strip()
    genre_clean = (genre or '').strip()
    fmt_clean = (fmt or '').strip().upper()
    status_clean = (status or '').strip().upper()
    season_clean = (season or '').strip().upper()

    key = ('browse', search_clean.lower(), genre_clean.lower(), fmt_clean, status_clean, season_clean, year, sort, page)
    now = time.time()
    cached = _CATALOG_CACHE.get(key)
    if cached and (now - cached[0]) < _CATALOG_TTL:
        return cached[1]

    variables: dict = {
        'page': page,
        'perPage': per_page,
        'sort': [sort],
    }
    if search_clean:
        variables['search'] = search_clean
    if genre_clean:
        variables['genre'] = genre_clean
    if fmt_clean in valid_formats:
        variables['format'] = fmt_clean
    if status_clean in valid_statuses:
        variables['status'] = status_clean
    if season_clean in valid_seasons:
        variables['season'] = season_clean
    if year and 1970 <= int(year) <= 2030:
        variables['seasonYear'] = int(year)

    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _BROWSE_QUERY, 'variables': variables},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {'items': [], 'has_next': False, 'page': page}
        pg = (resp.json().get('data') or {}).get('Page') or {}
        items = []
        for m in (pg.get('media') or []):
            t = m.get('title') or {}
            ne = (m.get('nextAiringEpisode') or {}).get('episode')
            eps = m.get('episodes') or (ne - 1 if isinstance(ne, int) and ne > 1 else None)
            sr = m.get('averageScore')
            items.append({
                'anilist_id': m.get('id'),
                'mal_id': m.get('idMal'),
                'title': t.get('english') or t.get('romaji') or 'Untitled',
                'format': m.get('format') or 'TV',
                'status': (m.get('status') or '').replace('_', ' ').title(),
                'year': m.get('seasonYear') or '',
                'episodes': int(eps) if eps else None,
                'score': round(sr / 10.0, 1) if sr else 0.0,
                'genres': (m.get('genres') or [])[:3],
                'cover': (m.get('coverImage') or {}).get('extraLarge') or (m.get('coverImage') or {}).get('large'),
            })
        res = {
            'items': items,
            'has_next': bool((pg.get('pageInfo') or {}).get('hasNextPage')),
            'page': page,
        }
        _CATALOG_CACHE[key] = (now, res)
        return res
    except Exception:
        return {'items': [], 'has_next': False, 'page': page}


_SCHEDULE_QUERY = """
query ($start: Int, $end: Int, $page: Int, $perPage: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { hasNextPage }
    airingSchedules(airingAt_greater: $start, airingAt_lesser: $end, sort: TIME) {
      id
      airingAt
      episode
      media {
        id
        idMal
        type
        isAdult
        title { english romaji }
        format
        averageScore
        coverImage { extraLarge large }
      }
    }
  }
}
"""

_SCHEDULE_CACHE: dict[str, tuple[float, list[dict]]] = {}
_SCHEDULE_TTL = 1800  # 30 minutes


def fetch_anilist_schedule(days: int = 7, timeout: int = 7) -> list[dict]:
    """Fetch upcoming 7-day anime airing schedule from AniList."""
    now = time.time()
    cached = _SCHEDULE_CACHE.get('week')
    if cached and (now - cached[0]) < _SCHEDULE_TTL:
        return cached[1]

    start_ts = int(now) - 6 * 3600  # include recent episodes from today
    end_ts = int(now) + days * 86400
    items: list[dict] = []
    seen: set[tuple[int, int]] = set()

    for page in (1, 2, 3):
        try:
            resp = requests.post(
                ANILIST_URL,
                json={
                    'query': _SCHEDULE_QUERY,
                    'variables': {'start': start_ts, 'end': end_ts, 'page': page, 'perPage': 50},
                },
                timeout=timeout,
            )
            if resp.status_code != 200:
                break
            pg = (resp.json().get('data') or {}).get('Page') or {}
            rows = pg.get('airingSchedules') or []
            for row in rows:
                media = row.get('media') or {}
                if media.get('type') != 'ANIME' or media.get('isAdult'):
                    continue
                aid = media.get('id')
                ep = int(row.get('episode') or 0)
                if not aid or not ep or (aid, ep) in seen:
                    continue
                seen.add((aid, ep))
                t = media.get('title') or {}
                sr = media.get('averageScore')
                items.append({
                    'anilist_id': aid,
                    'mal_id': media.get('idMal'),
                    'title': t.get('english') or t.get('romaji') or 'Untitled',
                    'format': media.get('format') or 'TV',
                    'episode': ep,
                    'airing_at': int(row.get('airingAt') or 0),
                    'score': round(sr / 10.0, 1) if sr else 0.0,
                    'cover': (media.get('coverImage') or {}).get('extraLarge') or (media.get('coverImage') or {}).get('large'),
                })
            if not (pg.get('pageInfo') or {}).get('hasNextPage'):
                break
        except Exception:
            break

    items.sort(key=lambda x: x['airing_at'])
    if items:
        _SCHEDULE_CACHE['week'] = (now, items)
    return items


def fetch_anilist_trending(period: str = 'day', timeout: int = 5) -> list[dict]:
    """Fetch Top 10 trending anime from public AniList GraphQL API."""
    period = period if period in ('day', 'week', 'month') else 'day'
    now = time.time()
    cached = _TRENDING_CACHE.get(period)
    if cached and (now - cached[0]) < _TRENDING_TTL:
        return cached[1]

    if period == 'day':
        variables = {'sort': ['TRENDING_DESC']}
    elif period == 'week':
        variables = {'sort': ['POPULARITY_DESC'], 'status': 'RELEASING'}
    else:
        variables = {'sort': ['SCORE_DESC']}

    try:
        resp = requests.post(
            ANILIST_URL,
            json={'query': _TRENDING_QUERY, 'variables': variables},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return []
        raw_list = ((resp.json().get('data') or {}).get('Page') or {}).get('media') or []
        results = []
        for idx, m in enumerate(raw_list, start=1):
            t_obj = m.get('title') or {}
            title = t_obj.get('english') or t_obj.get('romaji') or 'Untitled'
            next_ep = (m.get('nextAiringEpisode') or {}).get('episode')
            eps = m.get('episodes') or (next_ep - 1 if isinstance(next_ep, int) and next_ep > 1 else None)
            score_raw = m.get('averageScore')
            results.append({
                'rank': idx,
                'anilist_id': m.get('id'),
                'mal_id': m.get('idMal'),
                'title': title,
                'format': m.get('format') or 'TV',
                'year': m.get('seasonYear') or '',
                'episodes': int(eps) if eps else None,
                'score': round(score_raw / 10.0, 1) if score_raw else 0.0,
                'image': m.get('bannerImage') or (m.get('coverImage') or {}).get('large'),
            })
        _TRENDING_CACHE[period] = (now, results)
        return results
    except Exception:
        return []
