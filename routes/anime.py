from flask import render_template, request
from flask_login import current_user
from extensions import db
from models import Movie, Watchlist, WatchHistory
from forms import SearchForm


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


def register_anime_routes(app):
    @app.route('/anime')
    def anime_home():
        return render_anime_home()
