import time
import requests
from flask import render_template, request, jsonify, url_for, redirect, flash
from flask_login import current_user
from extensions import db
from models import Movie, Watchlist, WatchHistory
from forms import SearchForm
from services.anilist import (
    fetch_anilist_trending,
    fetch_anilist_by_id,
    fetch_anilist_home,
    fetch_anilist_by_genre,
    fetch_anilist_by_studio,
    fetch_anilist_browse,
    fetch_anilist_schedule,
    BROWSE_GENRES,
)
from services.tmdb import get_tmdb_api_key, resolve_tmdb_id_for_title

_FILLER_CACHE: dict[tuple[int, int], tuple[float, dict]] = {}
_FILLER_TTL = 86400  # 24 hours

# Verified fallback filler episode numbers used if Jikan API is slow or unreachable
_FALLBACK_FILLERS: dict[int, set[int]] = {
    21: {  # One Piece
        50, 51, 54, 55, 56, 57, 58, 59, 60, 61, 98, 99, 101, 102,
        131, 132, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143,
        196, 197, 198, 199, 200, 201, 202, 203, 204, 205, 206,
        213, 214, 215, 216, 220, 221, 222, 223, 224, 225, 226, 279, 280, 281, 282, 283,
        291, 292, 303, 317, 318, 319, 326, 327, 328, 329, 330, 331, 332, 333, 334, 335, 336,
        382, 383, 384, 406, 407, 426, 427, 428, 429, 457, 458, 492, 542, 575, 576, 577, 578,
        590, 626, 627, 628, 747, 748, 749, 750, 780, 781, 782, 895, 896, 907, 1029, 1030,
    },
    20: {  # Naruto
        26, 97, 101, 102, 103, 104, 105, 106,
        *range(136, 220),
    },
}


def render_anime_home():
    """Render the dedicated Japanese KAGE Anime home view (templates/anime/home.html)."""
    search_form = SearchForm()
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').strip()
    active_genre = request.args.get('genre', '').strip()
    active_decade = request.args.get('decade', '').strip()
    active_type = request.args.get('type', '').strip()
    sort_by = request.args.get('sort', 'newest').strip()

    all_movies = Movie.query.order_by(Movie.year.desc(), Movie.id.desc()).all()
    mode_movies = [m for m in all_movies if m.is_anime]

    genre_set = set()
    for m in mode_movies:
        for g in (m.genre or '').split(','):
            g_clean = g.strip()
            if g_clean and g_clean.lower() not in ('anime', 'movie'):
                genre_set.add(g_clean)
    genres = sorted(genre_set)

    query = Movie.query.filter((Movie.media_type == 'anime') | (Movie.genre.contains('Anime')))
    if search_query:
        query = query.filter(Movie.title.contains(search_query))
    if active_genre:
        query = query.filter(Movie.genre.contains(active_genre))
    if active_type == 'movie':
        query = query.filter(Movie.genre.contains('Movie') | (Movie.media_type == 'movie'))
    elif active_type == 'tv':
        query = query.filter(Movie.media_type.in_(['tv', 'anime']))

    if active_decade == '2020s':
        query = query.filter(Movie.year >= 2020)
    elif active_decade == '2010s':
        query = query.filter(Movie.year >= 2010, Movie.year < 2020)
    elif active_decade == '2000s':
        query = query.filter(Movie.year >= 2000, Movie.year < 2010)
    elif active_decade == '1990s':
        query = query.filter(Movie.year >= 1990, Movie.year < 2000)

    if sort_by == 'rating':
        query = query.order_by(Movie.rating.desc(), Movie.year.desc())
    elif sort_by == 'title':
        query = query.order_by(Movie.title.asc())
    else:
        sort_by = 'newest'
        query = query.order_by(Movie.year.desc(), Movie.id.desc())

    movies = query.paginate(page=page, per_page=12, error_out=False)

    rated_vals = [m.rating for m in mode_movies if (m.rating or 0) > 0]
    anime_stats = {
        'total': len(mode_movies),
        'series': sum(1 for m in mode_movies if m.media_type in ('anime', 'tv')),
        'movies': sum(1 for m in mode_movies if m.media_type == 'movie' or 'Movie' in (m.genre or '')),
        'avg_rating': round(sum(rated_vals) / len(rated_vals), 1) if rated_vals else 0.0,
    }

    featured_movies = mode_movies[:5]
    top_rated = sorted(mode_movies, key=lambda m: m.rating or 0, reverse=True)[:10]

    genre_rows = {}
    if not search_query and not active_genre and page == 1:
        for g in genres:
            items = [m for m in mode_movies if g.lower() in (m.genre or '').lower()]
            if items:
                genre_rows[g] = items

    watchlist_ids = set()
    if current_user.is_authenticated:
        try:
            watchlist_ids = {w.movie_id for w in Watchlist.query.filter_by(user_id=current_user.id).all()}
        except Exception:
            db.session.rollback()

    return render_template(
        'anime/home.html',
        movies=movies,
        search_form=search_form,
        search_query=search_query,
        active_genre=active_genre,
        active_decade=active_decade,
        active_type=active_type,
        active_mode='anime',
        is_anime_mode=True,
        anime_stats=anime_stats,
        sort_by=sort_by,
        genres=genres,
        featured_movies=featured_movies,
        top_rated=top_rated,
        genre_rows=genre_rows,
        watchlist_ids=watchlist_ids,
    )


def _attach_local_urls(items: list[dict]) -> list[dict]:
    if not items:
        return []
    local_anime = Movie.query.filter((Movie.media_type == 'anime') | (Movie.genre.contains('Anime'))).all()
    by_title = {(m.title or '').strip().lower(): m for m in local_anime}
    out = []
    for item in items:
        entry = dict(item)
        match = by_title.get((item.get('title') or '').strip().lower())
        if match:
            entry['url'] = url_for('movie_detail', id=match.id)
        elif item.get('anilist_id'):
            entry['url'] = url_for('open_anilist_anime', anilist_id=item['anilist_id'])
        else:
            entry['url'] = url_for('search', q=item.get('title') or '')
        out.append(entry)
    return out


def register_anime_routes(app):
    @app.route('/anime')
    def anime_home():
        return render_anime_home()

    @app.route('/anime/open/<int:anilist_id>')
    def open_anilist_anime(anilist_id):
        info = fetch_anilist_by_id(anilist_id)
        if not info:
            flash('Could not load anime from AniList. Please try again.')
            return redirect(url_for('anime_home'))

        title_candidates = [info['title'].strip().lower()]
        if info.get('romaji'):
            title_candidates.append(info['romaji'].strip().lower())

        existing = None
        for m in Movie.query.filter((Movie.media_type == 'anime') | (Movie.genre.contains('Anime'))).all():
            if (m.title or '').strip().lower() in title_candidates:
                existing = m
                break
        if existing:
            return redirect(url_for('movie_detail', id=existing.id))

        genre_list = ['Anime'] + [g for g in (info.get('genres') or []) if g.lower() != 'anime']
        is_movie = (info.get('format') or '').upper() == 'MOVIE'
        if is_movie and 'Movie' not in genre_list:
            genre_list.append('Movie')

        tmdb_id = None
        if get_tmdb_api_key():
            found_id = resolve_tmdb_id_for_title(info['title'], is_tv=not is_movie, timeout=4)
            if found_id and not Movie.query.filter_by(tmdb_id=found_id).first():
                tmdb_id = found_id

        new_anime = Movie(
            title=info['title'][:200],
            year=info.get('year') or 2025,
            genre=', '.join(genre_list)[:100],
            description=info.get('description') or 'No description available.',
            poster_url=info.get('cover_url'),
            tmdb_id=tmdb_id,
            rating=info.get('score') or 0.0,
            media_type='movie' if is_movie else 'anime',
        )
        try:
            db.session.add(new_anime)
            db.session.commit()
            return redirect(url_for('movie_detail', id=new_anime.id))
        except Exception:
            db.session.rollback()
            flash('Could not open anime right now.')
            return redirect(url_for('anime_home'))

    @app.route('/api/anime/home')
    def api_anime_home():
        home_data = fetch_anilist_home()
        return jsonify({
            'trending': _attach_local_urls(home_data.get('trending') or []),
            'popular': _attach_local_urls(home_data.get('popular') or []),
            'topRated': _attach_local_urls(home_data.get('topRated') or []),
        })

    @app.route('/anime/schedule')
    def anime_schedule():
        raw_items = fetch_anilist_schedule(days=7)
        items = _attach_local_urls(raw_items)

        my_titles = set()
        if current_user.is_authenticated:
            try:
                wl_rows = (
                    Watchlist.query.filter(
                        Watchlist.user_id == current_user.id,
                        Watchlist.status.in_(['watching', 'completed']),
                    ).all()
                )
                for w in wl_rows:
                    if w.movie and w.movie.title:
                        my_titles.add(w.movie.title.strip().lower())
                wh_rows = WatchHistory.query.filter_by(user_id=current_user.id).all()
                for h in wh_rows:
                    if h.movie and h.movie.title:
                        my_titles.add(h.movie.title.strip().lower())
            except Exception:
                db.session.rollback()

        my_count = 0
        for item in items:
            matched = (item.get('title') or '').strip().lower() in my_titles
            item['in_my_list'] = matched
            if matched:
                my_count += 1

        return render_template('anime/schedule.html', schedule_items=items, my_list_count=my_count)

    @app.route('/anime/browse')
    def anime_browse():
        q = request.args.get('q', '').strip()
        genre = request.args.get('genre', '').strip()
        fmt = request.args.get('format', '').strip().upper()
        status = request.args.get('status', '').strip().upper()
        season = request.args.get('season', '').strip().upper()
        year = request.args.get('year', type=int)
        sort = request.args.get('sort', 'TRENDING_DESC').strip().upper()
        page = max(1, request.args.get('page', 1, type=int))

        data = fetch_anilist_browse(
            search=q,
            genre=genre,
            fmt=fmt,
            status=status,
            season=season,
            year=year,
            sort=sort,
            page=page,
            per_page=24,
        )
        items = _attach_local_urls(data.get('items') or [])
        years = list(range(2027, 1989, -1))
        return render_template(
            'anime/browse.html',
            items=items,
            q=q,
            active_genre=genre,
            active_format=fmt,
            active_status=status,
            active_season=season,
            active_year=year,
            active_sort=sort,
            page=page,
            has_next=data.get('has_next', False),
            genres=BROWSE_GENRES,
            years=years,
        )

    @app.route('/anime/genre/<genre_name>')
    def anime_genre(genre_name):
        page = max(1, request.args.get('page', 1, type=int))
        data = fetch_anilist_by_genre(genre_name, page=page)
        items = _attach_local_urls(data.get('items') or [])
        return render_template(
            'anime/catalog.html',
            heading=f'{genre_name} Anime',
            subtitle='Curated via AniList',
            items=items,
            page=page,
            has_next=data.get('has_next', False),
            endpoint='anime_genre',
            route_kw={'genre_name': genre_name},
        )

    @app.route('/anime/studio/<studio_name>')
    def anime_studio(studio_name):
        page = max(1, request.args.get('page', 1, type=int))
        data = fetch_anilist_by_studio(studio_name, page=page)
        items = _attach_local_urls(data.get('items') or [])
        return render_template(
            'anime/catalog.html',
            heading=data.get('name') or studio_name,
            subtitle='Studio Filmography · AniList',
            items=items,
            page=page,
            has_next=data.get('has_next', False),
            endpoint='anime_studio',
            route_kw={'studio_name': studio_name},
        )

    @app.route('/api/anime/themes')
    def api_anime_themes():
        title = request.args.get('title', '').strip()
        if not title:
            return jsonify({'openings': [], 'endings': []})
        try:
            s_resp = requests.get(
                'https://api.animethemes.moe/search',
                params={'q': title},
                timeout=6,
            )
            if s_resp.status_code != 200:
                return jsonify({'openings': [], 'endings': []})
            matches = ((s_resp.json().get('search') or {}).get('anime')) or []
            if not matches:
                return jsonify({'openings': [], 'endings': []})
            tl = title.lower()
            slug = next((a.get('slug') for a in matches if (a.get('name') or '').lower().strip() == tl), matches[0].get('slug'))
            if not slug:
                return jsonify({'openings': [], 'endings': []})

            d_resp = requests.get(
                f'https://api.animethemes.moe/anime/{slug}',
                params={'include': 'animethemes.song.artists,animethemes.animethemeentries.videos'},
                timeout=6,
            )
            if d_resp.status_code != 200:
                return jsonify({'openings': [], 'endings': []})
            themes = ((d_resp.json().get('anime') or {}).get('animethemes')) or []
            openings, endings = [], []
            for th in themes:
                song = th.get('song') or {}
                artists = ', '.join(a.get('name', '') for a in (song.get('artists') or []) if a.get('name'))
                video_url = None
                for ent in (th.get('animethemeentries') or []):
                    for v in (ent.get('videos') or []):
                        if v.get('link'):
                            video_url = v['link']
                            break
                    if video_url:
                        break
                entry = {
                    'slug': th.get('slug') or '',
                    'title': song.get('title') or 'Untitled',
                    'artists': artists,
                    'url': video_url,
                }
                if th.get('type') == 'OP':
                    openings.append(entry)
                elif th.get('type') == 'ED':
                    endings.append(entry)
            return jsonify({'openings': openings[:8], 'endings': endings[:8]})
        except Exception:
            return jsonify({'openings': [], 'endings': []})

    @app.route('/api/anime/trending')
    def api_anime_trending():
        period = request.args.get('period', 'day').strip().lower()
        if period not in ('day', 'week', 'month'):
            period = 'day'
        items = fetch_anilist_trending(period)
        return jsonify({'period': period, 'items': _attach_local_urls(items)})

    @app.route('/api/anime/fillers/<int:mal_id>/<int:page>')
    def api_anime_fillers(mal_id, page):
        page = max(1, page)
        key = (mal_id, page)
        now = time.time()
        cached = _FILLER_CACHE.get(key)
        if cached and (now - cached[0]) < _FILLER_TTL:
            return jsonify(cached[1])

        data = {'fillers': [], 'recaps': []}
        try:
            resp = requests.get(
                f'https://api.jikan.moe/v4/anime/{mal_id}/episodes',
                params={'page': page},
                timeout=4,
            )
            if resp.status_code == 200:
                items = resp.json().get('data') or []
                data['fillers'] = [int(e['mal_id']) for e in items if e.get('filler') and e.get('mal_id')]
                data['recaps'] = [int(e['mal_id']) for e in items if e.get('recap') and e.get('mal_id')]
                _FILLER_CACHE[key] = (now, data)
                return jsonify(data)
        except Exception:
            pass

        # Fallback to verified list if Jikan is unreachable/slow
        fb = _FALLBACK_FILLERS.get(mal_id)
        if fb:
            start = (page - 1) * 100 + 1
            end = page * 100
            data['fillers'] = sorted(ep for ep in fb if start <= ep <= end)
        return jsonify(data)
