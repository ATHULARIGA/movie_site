import os
import requests


def strip_season_suffix(title: str) -> str:
    """Strip common anime season/part suffixes so AniList titles match TMDB shows."""
    import re
    t = (title or '').strip()
    t = re.sub(r'\s*[:\-–]\s*(season\s*\d+|part\s*\d+|\d+(st|nd|rd|th)\s+season|final\s+season).*$', '', t, flags=re.I)
    t = re.sub(r'\s+(season\s*\d+|part\s*\d+|\d+(st|nd|rd|th)\s+season|final\s+season|cour\s*\d+|s\d+)\s*$', '', t, flags=re.I)
    return t.strip() or (title or '').strip()


def detect_season_number(title: str) -> int | None:
    """Extract explicit season number from anime titles like 'Black Clover Season 2' or '2nd Season'."""
    import re
    t = (title or '').strip()
    for pat in (
        r'\bseason\s*(\d+)\b',
        r'\b(\d+)(?:st|nd|rd|th)\s+season\b',
        r'\bs(\d+)\s*$',
    ):
        m = re.search(pat, t, flags=re.I)
        if m:
            val = int(m.group(1))
            if val >= 1:
                return val
    return None


def resolve_tmdb_id_for_title(title: str, is_tv: bool = True, timeout: int = 3) -> int | None:
    """Find best matching animated/JP TMDB ID for a title (retries with season suffix stripped)."""
    if not get_tmdb_api_key() or not title:
        return None
    want_kind = 'tv' if is_tv else 'movie'
    candidates = [title.strip()]
    base = strip_season_suffix(title)
    if base.lower() != title.strip().lower():
        candidates.append(base)
    for query in candidates:
        try:
            matches = [
                c for c in search_tmdb_multi(query, timeout=timeout)
                if c.get('media_type') == want_kind and c.get('id')
            ]
            if not matches:
                continue

            def _score(c):
                genres = c.get('genre_ids') or []
                countries = c.get('origin_country') or []
                is_anim = 1 if 16 in genres else 0
                is_jp = 1 if 'JP' in countries else 0
                exact = 1 if (c.get('title') or '').strip().lower() == query.lower() else 0
                return (is_anim, is_jp, exact)

            matches.sort(key=_score, reverse=True)
            return int(matches[0]['id'])
        except Exception:
            continue
    return None


def get_tmdb_api_key():
    return os.getenv('TMDB_API_KEY')


def build_movie_fields_from_tmdb(item_data: dict, tmdb_id: int, is_tv: bool, force_anime: bool = False) -> dict:
    """Normalize a TMDB movie/tv detail JSON payload into Movie model kwargs."""
    title = item_data.get('name') if is_tv else item_data.get('title')
    if not title:
        raise ValueError('Invalid title data from TMDB')

    genre_list = [g['name'] for g in item_data.get('genres', [])]
    countries = item_data.get('origin_country') or [
        c.get('iso_3166_1') for c in (item_data.get('production_countries') or [])
    ]
    is_jp_anime = force_anime or (('JP' in (countries or [])) and ('Animation' in genre_list))

    if is_jp_anime and 'Anime' not in genre_list:
        genre_list.insert(0, 'Anime')
    if is_jp_anime and not is_tv and 'Movie' not in genre_list:
        genre_list.append('Movie')

    genres = ', '.join(genre_list) or ('TV Show' if is_tv else 'Movie')
    stored_type = 'anime' if (is_jp_anime and is_tv) else ('tv' if is_tv else 'movie')
    date_str = item_data.get('first_air_date') if is_tv else item_data.get('release_date')

    return {
        'title': title,
        'year': int(date_str[:4]) if date_str else 2025,
        'genre': genres,
        'description': item_data.get('overview') or 'No description available.',
        'poster_url': (
            f"https://image.tmdb.org/t/p/w500{item_data['poster_path']}"
            if item_data.get('poster_path')
            else None
        ),
        'tmdb_id': tmdb_id,
        'rating': item_data.get('vote_average', 0.0),
        'media_type': stored_type,
    }


def search_tmdb_multi(query: str, timeout: int = 10) -> list[dict]:
    """Search TMDB across movies, TV series, and anime (excludes people)."""
    api_key = get_tmdb_api_key()
    if not api_key or not query:
        return []
    resp = requests.get(
        'https://api.themoviedb.org/3/search/multi',
        params={'api_key': api_key, 'query': query},
        timeout=timeout,
    )
    resp.raise_for_status()
    filtered = []
    for item in (resp.json().get('results') or []):
        mt = item.get('media_type')
        if mt not in ('movie', 'tv'):
            continue
        filtered.append({
            'id': item.get('id'),
            'media_type': mt,
            'title': item.get('title') or item.get('name') or 'Untitled',
            'release_date': item.get('release_date') or item.get('first_air_date') or '',
            'overview': item.get('overview') or '',
            'poster_path': item.get('poster_path'),
            'vote_average': item.get('vote_average', 0.0),
            'genre_ids': item.get('genre_ids') or [],
            'origin_country': item.get('origin_country') or [],
        })
    return filtered


def fetch_tmdb_detail(tmdb_id: int, is_tv: bool, timeout: int = 10) -> dict:
    api_key = get_tmdb_api_key()
    if not api_key:
        raise RuntimeError('TMDB API key not configured')
    endpoint = 'tv' if is_tv else 'movie'
    resp = requests.get(
        f'https://api.themoviedb.org/3/{endpoint}/{tmdb_id}',
        params={'api_key': api_key},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def fetch_tmdb_extras(tmdb_id, is_series: bool, season: int = 1, abs_ep=None) -> dict:
    """Fetch cast, title logo, trailer key, runtime, cumulative seasons, and episodes from TMDB."""
    extras = {
        'cast': [],
        'trailer_key': None,
        'logo_url': None,
        'backdrop_url': None,
        'runtime': None,
        'seasons': [],
        'episodes': [],
        'total_episodes': 0,
        'resolved_season': season,
        'resolved_rel_ep': 1,
        'resolved_abs_ep': abs_ep or 1,
    }
    api_key = get_tmdb_api_key()
    if not api_key or not tmdb_id:
        return extras

    kind = 'tv' if is_series else 'movie'
    try:
        resp = requests.get(
            f'https://api.themoviedb.org/3/{kind}/{tmdb_id}',
            params={
                'api_key': api_key,
                'append_to_response': 'credits,videos,images',
                'include_image_language': 'en,null',
            },
            timeout=5,
        )
        if resp.status_code != 200:
            return extras
        data = resp.json()

        if is_series:
            last_aired = data.get('last_episode_to_air') or {}
            last_season = last_aired.get('season_number')
            last_ep_num = last_aired.get('episode_number')

            raw_seasons = sorted(
                [
                    s for s in (data.get('seasons') or [])
                    if s.get('season_number', 0) >= 1 and (s.get('episode_count') or 0) > 0
                ],
                key=lambda s: s['season_number'],
            )
            running = 1
            for s in raw_seasons:
                snum = int(s['season_number'])
                cnt = int(s.get('episode_count') or 0)
                if isinstance(last_season, int) and last_season >= 1:
                    if snum > last_season:
                        # Skip future unaired seasons completely
                        continue
                    if snum == last_season and isinstance(last_ep_num, int) and 1 <= last_ep_num < cnt:
                        # Cap current airing season to actually aired episodes
                        cnt = last_ep_num
                start_ep = running
                end_ep = running + cnt - 1
                extras['seasons'].append({
                    'number': snum,
                    'name': s.get('name') or f"Season {snum}",
                    'episode_count': cnt,
                    'start_ep': start_ep,
                    'end_ep': end_ep,
                })
                running += cnt
            extras['total_episodes'] = running - 1

            if abs_ep is not None and extras['total_episodes'] > 0:
                clamped = max(1, min(int(abs_ep), extras['total_episodes']))
                extras['resolved_abs_ep'] = clamped
                for s in extras['seasons']:
                    if s['start_ep'] <= clamped <= s['end_ep']:
                        extras['resolved_season'] = s['number']
                        extras['resolved_rel_ep'] = clamped - s['start_ep'] + 1
                        break
            elif extras['seasons']:
                season_obj = next(
                    (s for s in extras['seasons'] if s['number'] == season),
                    extras['seasons'][0],
                )
                extras['resolved_season'] = season_obj['number']
        else:
            rt = data.get('runtime')
            if rt:
                h, m = divmod(int(rt), 60)
                extras['runtime'] = f'{h}h {m}m' if h else f'{m}m'

        if data.get('backdrop_path'):
            extras['backdrop_url'] = f"https://image.tmdb.org/t/p/w1280{data['backdrop_path']}"

        for lg in ((data.get('images') or {}).get('logos') or []):
            if lg.get('file_path'):
                extras['logo_url'] = f"https://image.tmdb.org/t/p/w500{lg['file_path']}"
                break

        videos = (data.get('videos') or {}).get('results') or []
        for vtype in ('Trailer', 'Teaser', 'Clip'):
            for v in videos:
                if v.get('site') == 'YouTube' and v.get('type') == vtype and v.get('key'):
                    extras['trailer_key'] = v['key']
                    break
            if extras['trailer_key']:
                break

        for person in ((data.get('credits') or {}).get('cast') or [])[:12]:
            extras['cast'].append({
                'name': person.get('name', ''),
                'character': person.get('character', ''),
                'profile_url': (
                    f"https://image.tmdb.org/t/p/w185{person['profile_path']}"
                    if person.get('profile_path')
                    else None
                ),
            })

        if is_series:
            target_season = extras['resolved_season']
            ep_resp = requests.get(
                f'https://api.themoviedb.org/3/tv/{tmdb_id}/season/{target_season}',
                params={'api_key': api_key},
                timeout=4,
            )
            if ep_resp.status_code == 200:
                s_meta = next((s for s in extras['seasons'] if s['number'] == target_season), None)
                s_start = s_meta['start_ep'] if s_meta else 1
                for idx, ep in enumerate(ep_resp.json().get('episodes') or []):
                    extras['episodes'].append({
                        'number': ep.get('episode_number'),
                        'rel_number': idx + 1,
                        'abs_number': s_start + idx,
                        'name': ep.get('name') or f"Episode {ep.get('episode_number')}",
                        'overview': ep.get('overview') or '',
                        'runtime': f"{ep['runtime']}m" if ep.get('runtime') else '',
                        'still_url': (
                            f"https://image.tmdb.org/t/p/w300{ep['still_path']}"
                            if ep.get('still_path')
                            else None
                        ),
                    })
    except Exception:
        pass
    return extras


def build_episode_ranges(total_episodes: int, chunk_size: int = 100) -> list[dict]:
    if total_episodes <= chunk_size:
        return []
    ranges = []
    for start in range(1, total_episodes + 1, chunk_size):
        end = min(start + chunk_size - 1, total_episodes)
        ranges.append({'start': start, 'end': end, 'label': f'{start}–{end}'})
    return ranges
