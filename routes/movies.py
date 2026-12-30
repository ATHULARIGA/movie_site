import re
from datetime import datetime
from urllib.parse import urlparse
from flask import render_template, request, redirect, url_for, flash, jsonify, Response
from flask_login import login_required, current_user
from extensions import db
from models import User, Movie, Watchlist, WatchHistory, Review, BrokenReport
from forms import SearchForm
from services.tmdb import (
    get_tmdb_api_key,
    search_tmdb_multi,
    resolve_tmdb_id_for_title,
    detect_season_number,
    fetch_tmdb_detail,
    build_movie_fields_from_tmdb,
    fetch_tmdb_extras,
    build_episode_ranges,
)
from services.anilist import fetch_anilist_by_title
from routes.anime import render_anime_home


def _is_safe_http_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


def register_movie_routes(app):
    @app.route('/')
    def index():
        active_mode = request.args.get('mode', '').strip()
        active_type = request.args.get('type', '').strip()
        if active_mode == 'anime' or active_type == 'anime':
            return render_anime_home()

        search_form = SearchForm()
        page = request.args.get('page', 1, type=int)
        search_query = request.args.get('search', '').strip()
        active_genre = request.args.get('genre', '').strip()
        active_decade = request.args.get('decade', '').strip()
        sort_by = request.args.get('sort', 'newest').strip()

        all_movies = Movie.query.order_by(Movie.year.desc(), Movie.id.desc()).all()
        mode_movies = [m for m in all_movies if not m.is_anime]

        genre_set = set()
        for m in mode_movies:
            for g in (m.genre or '').split(','):
                g_clean = g.strip()
                if g_clean:
                    genre_set.add(g_clean)
        genres = sorted(genre_set)

        query = Movie.query.filter(Movie.media_type != 'anime', ~Movie.genre.contains('Anime'))
        if search_query:
            query = query.filter(Movie.title.contains(search_query))
        if active_genre:
            query = query.filter(Movie.genre.contains(active_genre))
        if active_type in ('movie', 'tv'):
            query = query.filter(Movie.media_type == active_type)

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
        featured_movies = mode_movies[:5]
        top_rated = sorted(mode_movies, key=lambda m: m.rating or 0, reverse=True)[:10]

        genre_rows = {}
        if not search_query and not active_genre and page == 1:
            for g in genres:
                items = [m for m in mode_movies if g.lower() in (m.genre or '').lower()]
                if items:
                    genre_rows[g] = items

        continue_watching = []
        because_you_watched = []
        because_title = None
        watchlist_ids = set()
        mode_movie_ids = {m.id for m in mode_movies}
        if current_user.is_authenticated:
            try:
                history = (
                    WatchHistory.query.filter_by(user_id=current_user.id)
                    .order_by(WatchHistory.watched_at.desc())
                    .limit(20)
                    .all()
                )
                continue_watching = [h.movie for h in history if h.movie and h.movie.id in mode_movie_ids][:10]
                if continue_watching:
                    last_m = continue_watching[0]
                    because_title = last_m.title
                    last_genre = (last_m.genre or '').split(',')[0].strip()
                    if last_genre:
                        because_you_watched = [
                            m for m in sorted(mode_movies, key=lambda x: x.rating or 0, reverse=True)
                            if m.id != last_m.id and last_genre.lower() in (m.genre or '').lower()
                        ][:8]
                watchlist_ids = {w.movie_id for w in Watchlist.query.filter_by(user_id=current_user.id).all()}
            except Exception:
                db.session.rollback()

        return render_template(
            'movies/home.html',
            movies=movies,
            search_form=search_form,
            search_query=search_query,
            active_genre=active_genre,
            active_decade=active_decade,
            active_type=active_type,
            active_mode='',
            is_anime_mode=False,
            sort_by=sort_by,
            genres=genres,
            featured_movies=featured_movies,
            top_rated=top_rated,
            genre_rows=genre_rows,
            continue_watching=continue_watching,
            because_you_watched=because_you_watched,
            because_title=because_title,
            watchlist_ids=watchlist_ids,
        )

    @app.route('/api/search')
    def api_search():
        q = request.args.get('q', '').strip()
        if len(q) < 2:
            return jsonify([])
        matches = (
            Movie.query.filter(Movie.title.contains(q))
            .order_by(Movie.rating.desc())
            .limit(5)
            .all()
        )
        results = [
            {
                'id': m.id,
                'title': m.title,
                'year': m.year,
                'genre': m.genre,
                'rating': round(m.rating or 0, 1),
                'poster_url': m.poster_url,
                'url': url_for('movie_detail', id=m.id),
            }
            for m in matches
        ]
        seen_tmdb = {m.tmdb_id for m in matches if m.tmdb_id}

        if get_tmdb_api_key() and len(results) < 8:
            try:
                for item in search_tmdb_multi(q, timeout=3):
                    if len(results) >= 8:
                        break
                    tid = item.get('id')
                    mt = item.get('media_type')
                    if not tid or tid in seen_tmdb:
                        continue
                    seen_tmdb.add(tid)
                    date_str = item.get('release_date') or ''
                    label = 'TV Series' if mt == 'tv' else 'Movie'
                    results.append({
                        'id': tid,
                        'title': item.get('title') or 'Untitled',
                        'year': date_str[:4] if date_str else '',
                        'genre': f'{label} · TMDB',
                        'rating': round(item.get('vote_average') or 0, 1),
                        'poster_url': (
                            f"https://image.tmdb.org/t/p/w185{item['poster_path']}"
                            if item.get('poster_path')
                            else None
                        ),
                        'url': url_for('open_tmdb_title', kind=mt, tmdb_id=tid),
                    })
            except Exception:
                pass
        return jsonify(results)

    @app.route('/tmdb/<kind>/<int:tmdb_id>')
    def open_tmdb_title(kind, tmdb_id):
        if kind not in ('movie', 'tv'):
            return render_template('error.html', code=404, message='Invalid media type.'), 404

        existing = Movie.query.filter_by(tmdb_id=tmdb_id).first()
        if existing:
            return redirect(url_for('movie_detail', id=existing.id))

        if not get_tmdb_api_key():
            flash('TMDB API key is not configured.')
            return redirect(url_for('index'))

        try:
            item_data = fetch_tmdb_detail(tmdb_id, is_tv=(kind == 'tv'), timeout=8)
            fields = build_movie_fields_from_tmdb(item_data, tmdb_id, is_tv=(kind == 'tv'))
            movie = Movie(**fields)
            db.session.add(movie)
            db.session.commit()
            return redirect(url_for('movie_detail', id=movie.id))
        except Exception:
            db.session.rollback()
            existing = Movie.query.filter_by(tmdb_id=tmdb_id).first()
            if existing:
                return redirect(url_for('movie_detail', id=existing.id))
            flash('Could not load title from TMDB. Please try again.')
            return redirect(url_for('index'))

    @app.route('/movie/<int:id>')
    def movie_detail(id):
        movie = Movie.query.get_or_404(id)
        abs_ep = request.args.get('ep', type=int)
        season_param = request.args.get('season', type=int)
        episode_param = request.args.get('episode', type=int)
        season = season_param if season_param and season_param >= 1 else 1
        episode = episode_param if episode_param and episode_param >= 1 else 1
        is_series = movie.is_series
        resolved_tmdb_id = movie.tmdb_id
        if movie.is_anime and not resolved_tmdb_id and get_tmdb_api_key():
            found_id = resolve_tmdb_id_for_title(movie.title, is_tv=is_series, timeout=3)
            if found_id:
                resolved_tmdb_id = found_id
                if not Movie.query.filter_by(tmdb_id=found_id).first():
                    try:
                        movie.tmdb_id = found_id
                        db.session.commit()
                    except Exception:
                        db.session.rollback()
        anilist_data = fetch_anilist_by_title(movie.title) if movie.is_anime else None

        title_season = detect_season_number(movie.title) if (movie.is_anime and is_series) else None
        use_season_wise = bool(movie.is_anime and is_series)

        if use_season_wise:
            if season_param is not None and season_param >= 1:
                season = season_param
                local_ep = abs_ep or episode_param or 1
                tmdb_extras = fetch_tmdb_extras(resolved_tmdb_id, is_series, season=season, abs_ep=None)
            elif title_season is not None:
                season = title_season
                local_ep = abs_ep or episode_param or 1
                tmdb_extras = fetch_tmdb_extras(resolved_tmdb_id, is_series, season=season, abs_ep=None)
            elif abs_ep is not None:
                # Backward compatibility for legacy links like /movie/109?ep=1180
                tmdb_extras = fetch_tmdb_extras(resolved_tmdb_id, is_series, season=season, abs_ep=abs_ep)
                if tmdb_extras['seasons']:
                    season = tmdb_extras['resolved_season']
                    local_ep = tmdb_extras['resolved_rel_ep']
                else:
                    local_ep = abs_ep
            else:
                local_ep = episode_param or 1
                tmdb_extras = fetch_tmdb_extras(resolved_tmdb_id, is_series, season=season, abs_ep=None)
        else:
            tmdb_extras = fetch_tmdb_extras(resolved_tmdb_id, is_series, season=season, abs_ep=abs_ep)
            local_ep = episode

        episode_ranges = []
        current_abs_ep = abs_ep
        season_ep_count = 0

        if is_series and tmdb_extras['seasons']:
            if use_season_wise:
                s_meta = next((s for s in tmdb_extras['seasons'] if s['number'] == season), None)
                if not s_meta:
                    s_meta = tmdb_extras['seasons'][-1]
                    season = s_meta['number']
                season_ep_count = int(s_meta['episode_count'])
                embed_episode = max(1, min(local_ep, season_ep_count))
                current_abs_ep = s_meta['start_ep'] + embed_episode - 1
                episode = embed_episode
                episode_ranges = build_episode_ranges(season_ep_count)
            else:
                if abs_ep is not None:
                    season = tmdb_extras['resolved_season']
                    embed_episode = tmdb_extras['resolved_rel_ep']
                    current_abs_ep = tmdb_extras['resolved_abs_ep']
                    episode = current_abs_ep
                else:
                    season = tmdb_extras['resolved_season']
                    embed_episode = episode
                    s_meta = next((s for s in tmdb_extras['seasons'] if s['number'] == season), None)
                    if tmdb_extras['episodes']:
                        for ep_item in tmdb_extras['episodes']:
                            if ep_item['number'] == episode or ep_item['rel_number'] == episode:
                                embed_episode = ep_item['rel_number']
                                current_abs_ep = ep_item['abs_number']
                                break
                    if current_abs_ep is None and s_meta:
                        clamped_rel = max(1, min(episode, s_meta['episode_count']))
                        embed_episode = clamped_rel
                        current_abs_ep = s_meta['start_ep'] + clamped_rel - 1
                season_ep_count = tmdb_extras['total_episodes']
                episode_ranges = build_episode_ranges(tmdb_extras['total_episodes'])
        else:
            if use_season_wise and anilist_data and anilist_data.get('total_episodes'):
                season_ep_count = int(anilist_data['total_episodes'])
                embed_episode = max(1, min(local_ep, season_ep_count))
                episode = embed_episode
                current_abs_ep = embed_episode
                episode_ranges = build_episode_ranges(season_ep_count)
            else:
                embed_episode = local_ep
                season_ep_count = len(tmdb_extras['episodes']) if is_series else 0
                if is_series and tmdb_extras['episodes']:
                    for ep_item in tmdb_extras['episodes']:
                        if ep_item['number'] == episode:
                            embed_episode = ep_item['rel_number']
                            break

        if current_abs_ep is None:
            current_abs_ep = episode

        active_range_start = 1
        if episode_ranges:
            target_for_range = embed_episode if use_season_wise else current_abs_ep
            for r in episode_ranges:
                if r['start'] <= target_for_range <= r['end']:
                    active_range_start = r['start']
                    break

        is_watchlisted = False
        user_review = None
        if current_user.is_authenticated:
            try:
                is_watchlisted = (
                    Watchlist.query.filter_by(user_id=current_user.id, movie_id=movie.id).first() is not None
                )
                hist = WatchHistory.query.filter_by(user_id=current_user.id, movie_id=movie.id).first()
                if hist:
                    hist.watched_at = datetime.utcnow()
                else:
                    db.session.add(WatchHistory(user_id=current_user.id, movie_id=movie.id))
                db.session.commit()
                user_review = Review.query.filter_by(user_id=current_user.id, movie_id=movie.id).first()
            except Exception:
                db.session.rollback()

        primary_genre = (movie.genre or '').split(',')[0].strip()
        related_movies = []
        if primary_genre:
            related_movies = (
                Movie.query.filter(Movie.id != movie.id, Movie.genre.contains(primary_genre))
                .order_by(Movie.rating.desc())
                .limit(8)
                .all()
            )
        if not related_movies:
            related_movies = Movie.query.filter(Movie.id != movie.id).order_by(Movie.rating.desc()).limit(8).all()

        reviews = Review.query.filter_by(movie_id=movie.id).order_by(Review.created_at.desc()).all()
        avg_rating = round(sum(r.rating for r in reviews) / len(reviews), 1) if reviews else 0

        if movie.is_anime:
            detail_template = 'anime/watch.html'
        elif is_series:
            detail_template = 'movies/series_watch.html'
        else:
            detail_template = 'movie_detail.html'
        return render_template(
            detail_template,
            movie=movie,
            effective_tmdb_id=resolved_tmdb_id,
            anilist=anilist_data,
            is_season_entry=bool(title_season is not None and season == title_season),
            is_watchlisted=is_watchlisted,
            related_movies=related_movies,
            reviews=reviews,
            user_review=user_review,
            avg_rating=avg_rating,
            season=season,
            episode=episode,
            embed_episode=embed_episode,
            season_ep_count=season_ep_count,
            current_abs_ep=current_abs_ep,
            episode_ranges=episode_ranges,
            active_range_start=active_range_start,
            is_series=is_series,
            tmdb_extras=tmdb_extras,
        )

    @app.route('/watch/<int:id>')
    def watch_title(id):
        movie = Movie.query.get_or_404(id)
        season = request.args.get('season', 1, type=int)
        episode = request.args.get('episode', 1, type=int)
        return render_template(
            'movies/player.html',
            movie=movie,
            season=max(1, season),
            episode=max(1, episode),
            is_series=movie.is_series,
        )

    @app.route('/api/report_broken', methods=['POST'])
    @login_required
    def report_broken():
        data = request.get_json(silent=True) or {}
        movie_id = data.get('movie_id')
        if not movie_id:
            return jsonify({'error': 'movie_id is required'}), 400
        movie = Movie.query.get(movie_id)
        if not movie:
            return jsonify({'error': 'Title not found'}), 404
        season = data.get('season')
        episode = data.get('episode')
        server = str(data.get('server') or 'HD-1')[:40]
        audio = str(data.get('audio') or '')[:16] or None
        note = str(data.get('note') or '').strip()[:240] or None
        report = BrokenReport(
            movie_id=movie.id,
            user_id=current_user.id,
            season=int(season) if str(season or '').isdigit() else None,
            episode=int(episode) if str(episode or '').isdigit() else None,
            server=server,
            audio=audio,
            note=note,
        )
        db.session.add(report)
        db.session.commit()
        return jsonify({'ok': True, 'id': report.id})

    @app.route('/movie/<int:id>/download')
    def download_movie(id):
        movie = Movie.query.get_or_404(id)
        if movie.download_url and _is_safe_http_url(movie.download_url):
            return redirect(movie.download_url.strip())
        flash('No direct download link is available for this title.')
        return redirect(url_for('movie_detail', id=id))

    @app.route('/movie/<int:id>/download_info')
    def download_movie_info(id):
        movie = Movie.query.get_or_404(id)
        safe_name = re.sub(r'[^a-zA-Z0-9_-]+', '-', movie.title).strip('-') or f'title-{movie.id}'
        filename = f'{safe_name}-{movie.year}.txt'
        lines = [
            f'{movie.title} ({movie.year})',
            '=' * max(12, len(movie.title) + 7),
            f'Type: {(movie.media_type or "movie").upper()}',
            f'Genre: {movie.genre}',
            f'Rating: {movie.rating:.1f}/10' if (movie.rating or 0) > 0 else 'Rating: N/A',
        ]
        if movie.tmdb_id:
            lines.append(f'TMDB ID: {movie.tmdb_id}')
        if movie.poster_url:
            lines.append(f'Poster: {movie.poster_url}')
        lines.extend(['', 'Synopsis:', movie.description or 'No description available.'])
        return Response(
            '\n'.join(lines) + '\n',
            mimetype='text/plain; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'},
        )

    @app.route('/movie/<int:id>/watchlist', methods=['POST'])
    @login_required
    def toggle_watchlist(id):
        Movie.query.get_or_404(id)
        existing = Watchlist.query.filter_by(user_id=current_user.id, movie_id=id).first()
        if existing:
            db.session.delete(existing)
            db.session.commit()
            flash('Removed from My List.')
        else:
            db.session.add(Watchlist(user_id=current_user.id, movie_id=id))
            db.session.commit()
            flash('Added to My List.')
        return redirect(url_for('movie_detail', id=id))

    @app.route('/movie/<int:id>/review', methods=['POST'])
    @login_required
    def add_review(id):
        Movie.query.get_or_404(id)
        rating = request.form.get('rating', type=int)
        comment = request.form.get('comment', '').strip()
        if not rating or rating < 1 or rating > 5:
            flash('Please select a rating between 1 and 5.')
            return redirect(url_for('movie_detail', id=id))
        existing = Review.query.filter_by(user_id=current_user.id, movie_id=id).first()
        if existing:
            existing.rating = rating
            existing.comment = comment
            existing.created_at = datetime.utcnow()
        else:
            db.session.add(Review(user_id=current_user.id, movie_id=id, rating=rating, comment=comment))
        db.session.commit()
        flash('Review saved.')
        return redirect(url_for('movie_detail', id=id))

    VALID_WL_STATUSES = ('watching', 'plan_to_watch', 'completed', 'on_hold', 'dropped')

    def _build_watchlist_context(owner_id: int):
        items = (
            Watchlist.query.filter_by(user_id=owner_id)
            .order_by(Watchlist.created_at.desc())
            .all()
        )
        entries = []
        counts = {s: 0 for s in VALID_WL_STATUSES}
        total_eps = 0
        for item in items:
            if not item.movie:
                continue
            status = item.status if item.status in VALID_WL_STATUSES else 'plan_to_watch'
            counts[status] += 1
            ep = int(item.watched_episodes or 0)
            total_eps += ep
            entries.append({
                'id': item.id,
                'movie': item.movie,
                'status': status,
                'watched_episodes': ep,
                'user_score': item.user_score,
                'notes': item.notes or '',
            })
        stats = {
            'total': len(entries),
            'watching': counts['watching'],
            'plan_to_watch': counts['plan_to_watch'],
            'completed': counts['completed'],
            'on_hold': counts['on_hold'],
            'dropped': counts['dropped'],
            'watched_episodes': total_eps,
            'days_watched': round((total_eps * 24) / 1440.0, 1),
        }
        return entries, stats

    @app.route('/watchlist')
    @login_required
    def watchlist():
        entries, stats = _build_watchlist_context(current_user.id)
        return render_template(
            'watchlist.html',
            entries=entries,
            movies=[e['movie'] for e in entries],
            stats=stats,
            is_owner=True,
        )

    @app.route('/list/<username>')
    def shared_watchlist(username):
        owner = User.query.filter_by(username=username).first_or_404()
        entries, stats = _build_watchlist_context(owner.id)
        return render_template(
            'watchlist.html',
            entries=entries,
            movies=[e['movie'] for e in entries],
            stats=stats,
            list_owner=owner.username,
            is_owner=(current_user.is_authenticated and current_user.id == owner.id),
        )

    @app.route('/api/watchlist/update', methods=['POST'])
    @login_required
    def api_watchlist_update():
        data = request.get_json(silent=True) or {}
        try:
            movie_id = int(data.get('movie_id') or 0)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Invalid title ID'}), 400
        movie = Movie.query.get(movie_id)
        if not movie:
            return jsonify({'success': False, 'message': 'Title not found'}), 404

        entry = Watchlist.query.filter_by(user_id=current_user.id, movie_id=movie_id).first()
        if not entry:
            entry = Watchlist(user_id=current_user.id, movie_id=movie_id)
            db.session.add(entry)

        if 'status' in data:
            st = str(data.get('status') or '').strip().lower()
            if st in VALID_WL_STATUSES:
                entry.status = st
        if 'watched_episodes' in data:
            try:
                entry.watched_episodes = max(0, int(data.get('watched_episodes') or 0))
            except (TypeError, ValueError):
                pass
        if 'user_score' in data:
            raw_score = data.get('user_score')
            if raw_score in (None, '', 0, '0'):
                entry.user_score = None
            else:
                try:
                    entry.user_score = min(10, max(1, int(raw_score)))
                except (TypeError, ValueError):
                    pass
        if 'notes' in data:
            entry.notes = str(data.get('notes') or '').strip()[:240] or None
        entry.updated_at = datetime.utcnow()
        db.session.commit()

        _, stats = _build_watchlist_context(current_user.id)
        return jsonify({
            'success': True,
            'entry': {
                'movie_id': entry.movie_id,
                'status': entry.status,
                'watched_episodes': entry.watched_episodes,
                'user_score': entry.user_score,
                'notes': entry.notes or '',
            },
            'stats': stats,
        })

    @app.route('/api/watchlist/remove', methods=['POST'])
    @login_required
    def api_watchlist_remove():
        data = request.get_json(silent=True) or {}
        try:
            movie_id = int(data.get('movie_id') or 0)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Invalid title ID'}), 400
        entry = Watchlist.query.filter_by(user_id=current_user.id, movie_id=movie_id).first()
        if entry:
            db.session.delete(entry)
            db.session.commit()
        _, stats = _build_watchlist_context(current_user.id)
        return jsonify({'success': True, 'stats': stats})

    @app.route('/search')
    def search():
        query = request.args.get('q', '')
        genre = request.args.get('genre', '')
        year = request.args.get('year', '')
        page = request.args.get('page', 1, type=int)

        movies_query = Movie.query
        if query:
            movies_query = movies_query.filter(Movie.title.contains(query))
        if genre:
            movies_query = movies_query.filter(Movie.genre.contains(genre))
        if year:
            try:
                movies_query = movies_query.filter(Movie.year == int(year))
            except (ValueError, TypeError):
                flash('Invalid year format')
                year = ''

        movies = movies_query.paginate(page=page, per_page=12, error_out=False)
        return render_template('search_results.html', movies=movies, query=query, genre=genre, year=year)

    @app.route('/manifest.json')
    def manifest():
        return jsonify({
            'name': 'CineStream TV',
            'short_name': 'CineStream',
            'start_url': '/',
            'display': 'standalone',
            'background_color': '#000000',
            'theme_color': '#000000',
            'icons': [
                {
                    'src': "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 192 192'><rect width='192' height='192' rx='40' fill='%23000'/><text x='50%25' y='56%25' text-anchor='middle' fill='%23fff' font-family='system-ui,sans-serif' font-weight='800' font-size='84'>tv</text></svg>",
                    'sizes': '192x192',
                    'type': 'image/svg+xml',
                }
            ],
        })

    @app.route('/favicon.ico')
    def favicon():
        return '', 204

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template('error.html', code=404, message='The page you are looking for could not be found.'), 404

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        return render_template('error.html', code=500, message='Something went wrong on our side. Please try again.'), 500
