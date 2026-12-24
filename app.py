from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from flask_wtf.csrf import CSRFProtect
from wtforms import StringField, PasswordField, SelectField, TextAreaField, IntegerField, SubmitField
from wtforms.validators import DataRequired, Email, Length
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from sqlalchemy import text
from datetime import datetime
import secrets
import requests
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
# Require SECRET_KEY from environment - no weak fallback
secret_key = os.getenv('SESSION_SECRET')
if not secret_key:
    raise ValueError(
        'SESSION_SECRET environment variable is required for security. Please set it to a strong, random value.'
    )
app.config['SECRET_KEY'] = secret_key

from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

# Use DATABASE_URL or POSTGRES_URL (Supabase/Neon on Vercel) if provided, else SQLite
database_url = os.getenv('DATABASE_URL') or os.getenv('POSTGRES_URL') or 'sqlite:///movies.db'
if database_url.startswith('postgres://'):
    database_url = database_url.replace('postgres://', 'postgresql+psycopg2://', 1)
elif database_url.startswith('postgresql://'):
    database_url = database_url.replace('postgresql://', 'postgresql+psycopg2://', 1)
if database_url.startswith('postgresql+psycopg2://'):
    parsed = urlparse(database_url)
    qs = parse_qs(parsed.query)
    qs.pop('supa', None)
    database_url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
app.config['SQLALCHEMY_DATABASE_URI'] = database_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
csrf = CSRFProtect(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'  # type: ignore


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# Database Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Movie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    genre = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    poster_url = db.Column(db.String(500), nullable=True)
    tmdb_id = db.Column(db.Integer, unique=True, nullable=True)
    rating = db.Column(db.Float, default=0.0)
    media_type = db.Column(db.String(10), default='movie')
    download_url = db.Column(db.String(500), nullable=True)


class Watchlist(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    movie = db.relationship('Movie')


class WatchHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    watched_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    movie = db.relationship('Movie')


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)  # 1-5
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')


class FriendCircle(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(240), nullable=True)
    invite_code = db.Column(db.String(12), unique=True, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    creator = db.relationship('User')
    members = db.relationship('CircleMember', backref='circle', cascade='all, delete-orphan')


class CircleMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    circle_id = db.Column(db.Integer, db.ForeignKey('friend_circle.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')
    __table_args__ = (db.UniqueConstraint('circle_id', 'user_id', name='uq_circle_user'),)


def ensure_schema():
    """Safely ensure new tables and columns exist (works with existing SQLite DBs)."""
    try:
        db.create_all()
        if db.engine.dialect.name == 'sqlite':
            cols = [row[1] for row in db.session.execute(text("PRAGMA table_info(movie)")).fetchall()]
            if 'media_type' not in cols:
                db.session.execute(text("ALTER TABLE movie ADD COLUMN media_type VARCHAR(10) DEFAULT 'movie'"))
                db.session.commit()
            if 'download_url' not in cols:
                db.session.execute(text("ALTER TABLE movie ADD COLUMN download_url VARCHAR(500)"))
                db.session.commit()
        elif db.engine.dialect.name == 'postgresql':
            db.session.execute(text('ALTER TABLE "user" ALTER COLUMN password_hash TYPE VARCHAR(256)'))
            db.session.execute(text('ALTER TABLE movie ADD COLUMN IF NOT EXISTS download_url VARCHAR(500)'))
            db.session.commit()
        if Movie.query.count() == 0:
            seed_movies = [
                {'title': 'The Conjuring: Last Rites', 'year': 2025, 'genre': 'Horror', 'description': 'Paranormal investigators Ed and Lorraine Warren take on one last terrifying case involving mysterious entities they must confront.', 'tmdb_id': 1038392, 'rating': 6.7, 'poster_url': 'https://image.tmdb.org/t/p/w500/wVYREutTvI2tmxr6ujrHT704wGF.jpg'},
                {'title': 'Dune: Part Two', 'year': 2024, 'genre': 'Sci-Fi, Adventure', 'description': 'Follow the mythic journey of Paul Atreides as he unites with Chani and the Fremen while on a path of revenge against the conspirators who destroyed his family.', 'tmdb_id': 693134, 'rating': 8.2, 'poster_url': 'https://image.tmdb.org/t/p/w500/1pdfLvkbY9ohJlCjQH2CZjjYVvJ.jpg'},
                {'title': 'Oppenheimer', 'year': 2023, 'genre': 'Drama, History', 'description': 'The story of J. Robert Oppenheimer’s role in the development of the atomic bomb during World War II.', 'tmdb_id': 872585, 'rating': 8.1, 'poster_url': 'https://image.tmdb.org/t/p/w500/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg'},
                {'title': 'Spider-Man: Across the Spider-Verse', 'year': 2023, 'genre': 'Animation, Action', 'description': 'After reuniting with Gwen Stacy, Brooklyn’s full-time, friendly neighborhood Spider-Man is catapulted across the Multiverse, where he encounters the Spider Society.', 'tmdb_id': 569094, 'rating': 8.3, 'poster_url': 'https://image.tmdb.org/t/p/w500/8Vt6mWEReuy4Of61Lnj5Xj704m8.jpg'},
                {'title': 'Parasite', 'year': 2019, 'genre': 'Thriller, Drama', 'description': 'All unemployed, Ki-taek’s family takes peculiar interest in the wealthy and glamorous Parks for their livelihood until they get entangled in an unexpected incident.', 'tmdb_id': 496243, 'rating': 8.5, 'poster_url': 'https://image.tmdb.org/t/p/w500/7IiTTgloJzvGI1TAYymCfbfl3vT.jpg'},
                {'title': 'Blade Runner 2049', 'year': 2017, 'genre': 'Sci-Fi, Mystery', 'description': 'Thirty years after the events of the first film, a new blade runner, LAPD Officer K, unearths a long-buried secret that has the potential to plunge what is left of society into chaos.', 'tmdb_id': 335984, 'rating': 7.6, 'poster_url': 'https://image.tmdb.org/t/p/w500/gajva2L0rPYkEWjzgFlBXCAVBE5.jpg'},
                {'title': 'Arrival', 'year': 2016, 'genre': 'Sci-Fi, Drama', 'description': 'Taking place after alien crafts land around the world, an expert linguist is recruited by the military to determine whether they come in peace or are a threat.', 'tmdb_id': 329865, 'rating': 7.6, 'poster_url': 'https://image.tmdb.org/t/p/w500/x2FJsf1ElAgr63Y3PNPtJrcmpoe.jpg'},
                {'title': 'Interstellar', 'year': 2014, 'genre': 'Sci-Fi, Drama', 'description': 'When Earth becomes uninhabitable in the future, a farmer and ex-NASA pilot is tasked to pilot a spacecraft, along with a team of researchers, to find a new planet for humans.', 'tmdb_id': 157336, 'rating': 8.4, 'poster_url': 'https://image.tmdb.org/t/p/w500/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg'},
                {'title': 'Whiplash', 'year': 2014, 'genre': 'Drama, Music', 'description': 'Under the direction of a ruthless instructor, a talented young drummer begins to pursue perfection at any cost, even his humanity.', 'tmdb_id': 244786, 'rating': 8.4, 'poster_url': 'https://image.tmdb.org/t/p/w500/7fn624j5lj3xTme2SgiLCeuedmO.jpg'},
                {'title': 'Inception', 'year': 2010, 'genre': 'Action, Sci-Fi', 'description': 'Cobb, a skilled thief who commits corporate espionage by infiltrating the subconscious of his targets, is offered a chance to regain his old life as payment for a task considered impossible.', 'tmdb_id': 27205, 'rating': 8.4, 'poster_url': 'https://image.tmdb.org/t/p/w500/oYuLEt3zVCKq57qu2F8dT7NIa6f.jpg'},
                {'title': 'The Dark Knight', 'year': 2008, 'genre': 'Action, Crime', 'description': 'Batman raises the stakes in his war on crime. With the help of Lt. Jim Gordon and District Attorney Harvey Dent, Batman sets out to dismantle the remaining criminal organizations.', 'tmdb_id': 155, 'rating': 8.5, 'poster_url': 'https://image.tmdb.org/t/p/w500/qJ2tW6WMUDux911r6m7haRef0WH.jpg'},
                {'title': 'The Shawshank Redemption', 'year': 1994, 'genre': 'Drama', 'description': 'Imprisoned in the 1940s for the double murder of his wife and her lover, upstanding banker Andy Dufresne begins a new life at the Shawshank prison.', 'tmdb_id': 278, 'rating': 8.7, 'poster_url': 'https://image.tmdb.org/t/p/w500/9cqNxx0GxF0bflZmeSMuL5tnGzr.jpg'},
            ]
            for m in seed_movies:
                db.session.add(Movie(**m))
            db.session.commit()
        if Movie.query.filter_by(media_type='anime').count() == 0:
            anime_seed = [
                {'title': 'Attack on Titan', 'year': 2013, 'genre': 'Anime, Action, Drama', 'description': 'After his hometown is destroyed and his mother is killed, young Eren Jaeger vows to cleanse the earth of the giant humanoid Titans.', 'tmdb_id': 1429, 'rating': 8.7, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/hTP1DtLGFamjfu8WqjnuQdP1n4i.jpg'},
                {'title': 'Demon Slayer: Kimetsu no Yaiba', 'year': 2019, 'genre': 'Anime, Action, Fantasy', 'description': 'It is the Taisho Period in Japan. Tanjiro, a kindhearted boy who sells charcoal for a living, finds his family slaughtered by a demon.', 'tmdb_id': 85937, 'rating': 8.7, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/xUfRZu2mi8jH6SzQEJGP6tjBuYj.jpg'},
                {'title': 'Death Note', 'year': 2006, 'genre': 'Anime, Mystery, Thriller', 'description': 'Light Yagami is an ace student with great prospects—and he’s bored out of his mind. Until he finds the Death Note.', 'tmdb_id': 13916, 'rating': 8.6, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/tCZFfYTIwrR7n94J6G14Y4hAFU6.jpg'},
                {'title': 'Jujutsu Kaisen', 'year': 2020, 'genre': 'Anime, Action, Fantasy', 'description': 'Yuji Itadori is a boy with tremendous physical strength, though he lives a completely ordinary high school life.', 'tmdb_id': 95479, 'rating': 8.6, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/hFWP5HkbVEe40hrXgtCeQxoccHE.jpg'},
            ]
            for a in anime_seed:
                if not Movie.query.filter_by(tmdb_id=a['tmdb_id']).first():
                    db.session.add(Movie(**a))
            db.session.commit()
        anime_movies_seed = [
            {'title': 'Spirited Away', 'year': 2001, 'genre': 'Anime, Movie, Fantasy', 'description': 'A young girl, Chihiro, becomes trapped in a strange new world of spirits. When her parents undergo a mysterious transformation, she must call upon the courage she never knew she had.', 'tmdb_id': 129, 'rating': 8.5, 'media_type': 'movie', 'poster_url': 'https://image.tmdb.org/t/p/w500/39wmItIWsg5sZMyRUHLkWBcuVCM.jpg'},
            {'title': 'Your Name.', 'year': 2016, 'genre': 'Anime, Movie, Romance, Drama', 'description': 'High schoolers Mitsuha and Taki are complete strangers living separate lives. But one night, they suddenly switch places.', 'tmdb_id': 372058, 'rating': 8.5, 'media_type': 'movie', 'poster_url': 'https://image.tmdb.org/t/p/w500/q719jXXEzOoYaps6babgKnONONX.jpg'},
            {'title': 'Suzume', 'year': 2022, 'genre': 'Anime, Movie, Adventure, Fantasy', 'description': 'Suzume, 17, lost her mother as a little girl. On her way to school, she meets a mysterious young man who sets her on a journey across Japan closing mystical doors.', 'tmdb_id': 916224, 'rating': 7.9, 'media_type': 'movie', 'poster_url': 'https://image.tmdb.org/t/p/w500/vIeu8WysZrTSFb2uhPViKjX9EcC.jpg'},
        ]
        added_am = False
        for am in anime_movies_seed:
            if not Movie.query.filter_by(tmdb_id=am['tmdb_id']).first():
                db.session.add(Movie(**am))
                added_am = True
        if added_am:
            db.session.commit()
    except Exception:
        db.session.rollback()


# Forms
class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')


class RegisterForm(FlaskForm):
    username = StringField('Username',
                           validators=[DataRequired(),
                                       Length(min=4, max=20)])
    email = StringField('Email', validators=[DataRequired(), Email()])
    password = PasswordField('Password',
                             validators=[DataRequired(),
                                         Length(min=6)])
    submit = SubmitField('Register')


class MovieForm(FlaskForm):
    title = StringField('Title', validators=[DataRequired()])
    year = IntegerField('Year', validators=[DataRequired()])
    genre = StringField('Genre', validators=[DataRequired()])
    description = TextAreaField('Description', validators=[DataRequired()])
    poster_url = StringField('Poster URL')
    media_type = SelectField('Type', choices=[('movie', 'Movie'), ('tv', 'TV Show'), ('anime', 'Anime')], default='movie')
    download_url = StringField('Download URL (Optional)')
    submit = SubmitField('Add Movie')


class SearchForm(FlaskForm):
    query = StringField('Search Movies', validators=[DataRequired()])
    submit = SubmitField('Search')


# Routes
@app.route('/')
def index():
    search_form = SearchForm()
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '').strip()
    active_genre = request.args.get('genre', '').strip()
    active_decade = request.args.get('decade', '').strip()
    active_type = request.args.get('type', '').strip()
    active_mode = request.args.get('mode', '').strip()
    sort_by = request.args.get('sort', 'newest').strip()

    all_movies = Movie.query.order_by(Movie.year.desc(), Movie.id.desc()).all()
    is_anime_mode = (active_mode == 'anime' or active_type == 'anime')

    # Scope pool to active mode so genres, hero, and carousels never bleed across modes
    if is_anime_mode:
        mode_movies = [m for m in all_movies if m.media_type == 'anime' or 'Anime' in (m.genre or '')]
    else:
        mode_movies = [m for m in all_movies if m.media_type != 'anime' and 'Anime' not in (m.genre or '')]

    # Collect unique genres for filter chips
    genre_set = set()
    for m in mode_movies:
        for g in (m.genre or '').split(','):
            g_clean = g.strip()
            if g_clean and (not is_anime_mode or g_clean.lower() not in ('anime', 'movie')):
                genre_set.add(g_clean)
    genres = sorted(genre_set)

    # Query filtered movies
    query = Movie.query
    if search_query:
        query = query.filter(Movie.title.contains(search_query))
    if active_genre:
        query = query.filter(Movie.genre.contains(active_genre))
    if active_mode == 'anime' or active_type == 'anime':
        query = query.filter((Movie.media_type == 'anime') | (Movie.genre.contains('Anime')))
        if active_type == 'movie':
            query = query.filter(Movie.genre.contains('Movie') | (Movie.media_type == 'movie'))
        elif active_type == 'tv':
            query = query.filter(Movie.media_type.in_(['tv', 'anime']))
    elif active_type in ('movie', 'tv'):
        query = query.filter(Movie.media_type == active_type)
    else:
        # Keep Anime titles strictly inside Anime mode
        query = query.filter(Movie.media_type != 'anime', ~Movie.genre.contains('Anime'))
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

    # Featured hero carousel (top 5 recent in current mode)
    featured_movies = mode_movies[:5]

    # Stats for Anime editorial chapter band
    anime_series_cnt = sum(1 for m in mode_movies if m.media_type == 'anime' or (m.media_type == 'tv'))
    anime_movies_cnt = sum(1 for m in mode_movies if m.media_type == 'movie' or 'Movie' in (m.genre or ''))
    rated_vals = [m.rating for m in mode_movies if (m.rating or 0) > 0]
    anime_stats = {
        'total': len(mode_movies),
        'series': anime_series_cnt,
        'movies': anime_movies_cnt,
        'avg_rating': round(sum(rated_vals) / len(rated_vals), 1) if rated_vals else 0.0,
    }

    # Horizontal carousels for home view (when not filtering/searching)
    genre_rows = {}
    top_rated = sorted(mode_movies, key=lambda m: m.rating or 0, reverse=True)[:10]
    if not search_query and not active_genre and page == 1:
        for g in genres:
            items = [m for m in mode_movies if g.lower() in (m.genre or '').lower()]
            if items:
                genre_rows[g] = items

    # Personalized rows for logged-in users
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
            wl = Watchlist.query.filter_by(user_id=current_user.id).all()
            watchlist_ids = {w.movie_id for w in wl}
        except Exception:
            db.session.rollback()

    return render_template(
        'index.html',
        movies=movies,
        search_form=search_form,
        search_query=search_query,
        active_genre=active_genre,
        active_decade=active_decade,
        active_type=active_type,
        active_mode=active_mode,
        is_anime_mode=is_anime_mode,
        anime_stats=anime_stats,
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

    # Supplement with live TMDB multi-search so any movie/TV/anime can be opened directly
    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if tmdb_api_key and len(results) < 8:
        try:
            resp = requests.get(
                'https://api.themoviedb.org/3/search/multi',
                params={'api_key': tmdb_api_key, 'query': q},
                timeout=3,
            )
            if resp.status_code == 200:
                for item in (resp.json().get('results') or []):
                    if len(results) >= 8:
                        break
                    mt = item.get('media_type')
                    tid = item.get('id')
                    if mt not in ('movie', 'tv') or not tid or tid in seen_tmdb:
                        continue
                    seen_tmdb.add(tid)
                    date_str = item.get('release_date') or item.get('first_air_date') or ''
                    year = date_str[:4] if date_str else ''
                    label = 'TV Series' if mt == 'tv' else 'Movie'
                    results.append({
                        'id': tid,
                        'title': item.get('title') or item.get('name') or 'Untitled',
                        'year': year,
                        'genre': f'{label} · TMDB',
                        'rating': round(item.get('vote_average') or 0, 1),
                        'poster_url': f"https://image.tmdb.org/t/p/w185{item['poster_path']}" if item.get('poster_path') else None,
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

    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if not tmdb_api_key:
        flash('TMDB API key is not configured.')
        return redirect(url_for('index'))

    is_tv = kind == 'tv'
    try:
        resp = requests.get(
            f'https://api.themoviedb.org/3/{kind}/{tmdb_id}',
            params={'api_key': tmdb_api_key},
            timeout=8,
        )
        resp.raise_for_status()
        item_data = resp.json()
        title = item_data.get('name') if is_tv else item_data.get('title')
        if not title:
            flash('Title not found on TMDB.')
            return redirect(url_for('index'))

        genre_list = [g['name'] for g in item_data.get('genres', [])]
        countries = item_data.get('origin_country') or [c.get('iso_3166_1') for c in (item_data.get('production_countries') or [])]
        is_jp_anime = ('JP' in (countries or [])) and ('Animation' in genre_list)
        if is_jp_anime and 'Anime' not in genre_list:
            genre_list.insert(0, 'Anime')
        genres = ', '.join(genre_list) or ('TV Show' if is_tv else 'Movie')
        stored_type = 'anime' if (is_jp_anime and is_tv) else ('tv' if is_tv else 'movie')
        if is_jp_anime and not is_tv and 'Movie' not in genres:
            genres = f'{genres}, Movie'

        date_str = item_data.get('first_air_date') if is_tv else item_data.get('release_date')
        movie = Movie(
            title=title,
            year=int(date_str[:4]) if date_str else 2025,
            genre=genres,
            description=item_data.get('overview') or 'No description available.',
            poster_url=f"https://image.tmdb.org/t/p/w500{item_data['poster_path']}" if item_data.get('poster_path') else None,
            tmdb_id=tmdb_id,
            rating=item_data.get('vote_average', 0.0),
            media_type=stored_type,
        )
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


def _fetch_tmdb_extras(tmdb_id, is_series, season=1, abs_ep=None):
    """Fetch cast, title logo, trailer key, runtime, seasons, cumulative episode mapping, and episodes from TMDB."""
    extras = {
        'cast': [],
        'trailer_key': None,
        'logo_url': None,
        'runtime': None,
        'seasons': [],
        'episodes': [],
        'total_episodes': 0,
        'resolved_season': season,
        'resolved_rel_ep': 1,
        'resolved_abs_ep': abs_ep or 1,
    }
    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if not tmdb_api_key or not tmdb_id:
        return extras

    kind = 'tv' if is_series else 'movie'
    try:
        resp = requests.get(
            f'https://api.themoviedb.org/3/{kind}/{tmdb_id}',
            params={
                'api_key': tmdb_api_key,
                'append_to_response': 'credits,videos,images',
                'include_image_language': 'en,null',
            },
            timeout=5,
        )
        if resp.status_code != 200:
            return extras
        data = resp.json()

        # Runtime (movie) or cumulative seasons list (TV / Anime)
        if is_series:
            raw_seasons = sorted(
                [s for s in (data.get('seasons') or []) if s.get('season_number', 0) >= 1 and (s.get('episode_count') or 0) > 0],
                key=lambda s: s['season_number'],
            )
            running = 1
            for s in raw_seasons:
                cnt = int(s.get('episode_count') or 0)
                start_ep = running
                end_ep = running + cnt - 1
                extras['seasons'].append({
                    'number': s['season_number'],
                    'name': s.get('name') or f"Season {s['season_number']}",
                    'episode_count': cnt,
                    'start_ep': start_ep,
                    'end_ep': end_ep,
                })
                running += cnt
            extras['total_episodes'] = running - 1

            # Resolve absolute episode -> exact (season_number, rel_episode)
            if abs_ep is not None and extras['total_episodes'] > 0:
                clamped = max(1, min(int(abs_ep), extras['total_episodes']))
                extras['resolved_abs_ep'] = clamped
                for s in extras['seasons']:
                    if s['start_ep'] <= clamped <= s['end_ep']:
                        extras['resolved_season'] = s['number']
                        extras['resolved_rel_ep'] = clamped - s['start_ep'] + 1
                        break
            elif extras['seasons']:
                season_obj = next((s for s in extras['seasons'] if s['number'] == season), extras['seasons'][0])
                extras['resolved_season'] = season_obj['number']
        else:
            rt = data.get('runtime')
            if rt:
                h, m = divmod(int(rt), 60)
                extras['runtime'] = f'{h}h {m}m' if h else f'{m}m'

        # Title logo (English PNG via TMDB)
        logos = (data.get('images') or {}).get('logos') or []
        for lg in logos:
            if lg.get('file_path'):
                extras['logo_url'] = f"https://image.tmdb.org/t/p/w500{lg['file_path']}"
                break

        # Trailer YouTube key
        videos = (data.get('videos') or {}).get('results') or []
        for vtype in ('Trailer', 'Teaser'):
            for v in videos:
                if v.get('site') == 'YouTube' and v.get('type') == vtype and v.get('key'):
                    extras['trailer_key'] = v['key']
                    break
            if extras['trailer_key']:
                break

        # Top cast portraits
        cast_list = (data.get('credits') or {}).get('cast') or []
        for person in cast_list[:12]:
            extras['cast'].append({
                'name': person.get('name', ''),
                'character': person.get('character', ''),
                'profile_url': f"https://image.tmdb.org/t/p/w185{person['profile_path']}" if person.get('profile_path') else None,
            })

        # Season episodes for TV / Anime series (using resolved season)
        if is_series:
            target_season = extras['resolved_season']
            ep_resp = requests.get(
                f'https://api.themoviedb.org/3/tv/{tmdb_id}/season/{target_season}',
                params={'api_key': tmdb_api_key},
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
                        'still_url': f"https://image.tmdb.org/t/p/w300{ep['still_path']}" if ep.get('still_path') else None,
                    })
    except Exception:
        pass
    return extras


@app.route('/movie/<int:id>')
def movie_detail(id):
    movie = Movie.query.get_or_404(id)
    abs_ep = request.args.get('ep', type=int)
    season = request.args.get('season', 1, type=int)
    episode = request.args.get('episode', 1, type=int)
    is_series = (movie.media_type in ('tv', 'anime') and 'Movie' not in (movie.genre or ''))
    tmdb_extras = _fetch_tmdb_extras(movie.tmdb_id, is_series, season=season, abs_ep=abs_ep)

    # Resolve exact (season, embed_episode, current_abs_ep) cleanly
    episode_ranges = []
    current_abs_ep = abs_ep
    if is_series and tmdb_extras['seasons']:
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

        total_eps = tmdb_extras['total_episodes']
        if total_eps > 100:
            for r_start in range(1, total_eps + 1, 100):
                r_end = min(r_start + 99, total_eps)
                episode_ranges.append({
                    'start': r_start,
                    'end': r_end,
                    'label': f'{r_start}–{r_end}',
                })
    else:
        embed_episode = episode
        if is_series and tmdb_extras['episodes']:
            for ep_item in tmdb_extras['episodes']:
                if ep_item['number'] == episode:
                    embed_episode = ep_item['rel_number']
                    break

    if current_abs_ep is None:
        current_abs_ep = episode

    # Determine which 100-episode range is active (or default to the one containing current_abs_ep)
    active_range_start = 1
    if episode_ranges:
        for r in episode_ranges:
            if r['start'] <= current_abs_ep <= r['end']:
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

    # Related movies matching primary genre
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

    return render_template(
        'movie_detail.html',
        movie=movie,
        is_watchlisted=is_watchlisted,
        related_movies=related_movies,
        reviews=reviews,
        user_review=user_review,
        avg_rating=avg_rating,
        season=season,
        episode=episode,
        embed_episode=embed_episode,
        current_abs_ep=current_abs_ep,
        episode_ranges=episode_ranges,
        active_range_start=active_range_start,
        is_series=is_series,
        tmdb_extras=tmdb_extras,
    )


@app.route('/watchlist')
@login_required
def watchlist():
    items = (
        Watchlist.query.filter_by(user_id=current_user.id)
        .order_by(Watchlist.created_at.desc())
        .all()
    )
    movies = [item.movie for item in items if item.movie]
    return render_template('watchlist.html', movies=movies)


def _generate_invite_code():
    import secrets
    for _ in range(10):
        code = secrets.token_hex(4).upper()
        if not FriendCircle.query.filter_by(invite_code=code).first():
            return code
    return secrets.token_hex(5).upper()


@app.route('/circles')
@login_required
def circles():
    memberships = (
        CircleMember.query.filter_by(user_id=current_user.id)
        .order_by(CircleMember.joined_at.desc())
        .all()
    )
    circle_cards = []
    for m in memberships:
        c = m.circle
        member_ids = [cm.user_id for cm in c.members]
        watchlist_total = (
            Watchlist.query.filter(Watchlist.user_id.in_(member_ids))
            .distinct(Watchlist.movie_id)
            .count()
            if member_ids and db.engine.dialect.name == 'postgresql'
            else len({w.movie_id for w in Watchlist.query.filter(Watchlist.user_id.in_(member_ids)).all()}) if member_ids else 0
        )
        circle_cards.append({
            'circle': c,
            'member_count': len(c.members),
            'movie_count': watchlist_total,
            'is_creator': c.created_by == current_user.id,
        })
    return render_template('circles.html', circle_cards=circle_cards)


@app.route('/circles/create', methods=['POST'])
@login_required
def create_circle():
    name = (request.form.get('name') or '').strip()
    description = (request.form.get('description') or '').strip()
    if len(name) < 2:
        flash('Circle name must be at least 2 characters.')
        return redirect(url_for('circles'))
    circle = FriendCircle(
        name=name[:80],
        description=description[:240] or None,
        invite_code=_generate_invite_code(),
        created_by=current_user.id,
    )
    db.session.add(circle)
    db.session.flush()
    db.session.add(CircleMember(circle_id=circle.id, user_id=current_user.id))
    db.session.commit()
    flash(f'Created Friend Circle "{circle.name}". Share invite code {circle.invite_code} with friends!')
    return redirect(url_for('circle_detail', id=circle.id))


@app.route('/circles/join', methods=['POST'])
@login_required
def join_circle():
    code = (request.form.get('invite_code') or '').strip().upper()
    if not code:
        flash('Please enter an invite code.')
        return redirect(url_for('circles'))
    circle = FriendCircle.query.filter_by(invite_code=code).first()
    if not circle:
        flash('No Friend Circle found with that invite code.')
        return redirect(url_for('circles'))
    existing = CircleMember.query.filter_by(circle_id=circle.id, user_id=current_user.id).first()
    if existing:
        flash(f'You are already a member of "{circle.name}".')
        return redirect(url_for('circle_detail', id=circle.id))
    db.session.add(CircleMember(circle_id=circle.id, user_id=current_user.id))
    db.session.commit()
    flash(f'Joined "{circle.name}"!')
    return redirect(url_for('circle_detail', id=circle.id))


@app.route('/circles/<int:id>')
@login_required
def circle_detail(id):
    circle = FriendCircle.query.get_or_404(id)
    is_member = CircleMember.query.filter_by(circle_id=id, user_id=current_user.id).first() is not None
    if not is_member:
        flash('You need to join this circle with its invite code first.')
        return redirect(url_for('circles'))

    # Put current user first, then everyone else alphabetically
    sorted_members = sorted(
        circle.members,
        key=lambda cm: (0 if cm.user_id == current_user.id else 1, (cm.user.username or '').lower()),
    )

    member_watchlists = []
    movie_counts = {}
    movie_by_id = {}
    movie_users = {}

    for cm in sorted_members:
        wl_items = (
            Watchlist.query.filter_by(user_id=cm.user_id)
            .order_by(Watchlist.created_at.desc())
            .all()
        )
        movies = [item.movie for item in wl_items if item.movie]
        member_watchlists.append({
            'user': cm.user,
            'is_you': cm.user_id == current_user.id,
            'movies': movies,
        })
        for mv in movies:
            movie_by_id[mv.id] = mv
            movie_counts[mv.id] = movie_counts.get(mv.id, 0) + 1
            movie_users.setdefault(mv.id, []).append(cm.user.username)

    shared_picks = [
        {
            'movie': movie_by_id[mid],
            'count': cnt,
            'users': movie_users[mid],
        }
        for mid, cnt in sorted(movie_counts.items(), key=lambda x: (-x[1], -(movie_by_id[x[0]].rating or 0)))
        if cnt >= 2
    ]

    return render_template(
        'circle_detail.html',
        circle=circle,
        member_watchlists=member_watchlists,
        shared_picks=shared_picks,
        total_unique_movies=len(movie_by_id),
        is_creator=circle.created_by == current_user.id,
    )


@app.route('/circles/<int:id>/leave', methods=['POST'])
@login_required
def leave_circle(id):
    circle = FriendCircle.query.get_or_404(id)
    membership = CircleMember.query.filter_by(circle_id=id, user_id=current_user.id).first()
    if not membership:
        return redirect(url_for('circles'))
    if circle.created_by == current_user.id:
        db.session.delete(circle)
        db.session.commit()
        flash(f'Deleted Friend Circle "{circle.name}".')
    else:
        db.session.delete(membership)
        db.session.commit()
        flash(f'Left "{circle.name}".')
    return redirect(url_for('circles'))


def _is_safe_http_url(url):
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ('http', 'https') and bool(parsed.netloc)


@app.route('/movie/<int:id>/download')
def download_movie(id):
    movie = Movie.query.get_or_404(id)
    if movie.download_url and _is_safe_http_url(movie.download_url):
        return redirect(movie.download_url.strip())
    flash('No direct download link is available for this title.')
    return redirect(url_for('movie_detail', id=id))


@app.route('/movie/<int:id>/download_info')
def download_movie_info(id):
    import re
    from flask import Response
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
    body = '\n'.join(lines) + '\n'
    return Response(
        body,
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


@app.route('/admin/delete_review/<int:id>', methods=['POST'])
@login_required
def delete_review(id):
    if not current_user.is_admin:
        flash('Access denied')
        return redirect(url_for('index'))
    review = Review.query.get_or_404(id)
    movie_id = review.movie_id
    db.session.delete(review)
    db.session.commit()
    flash('Review deleted.')
    return redirect(url_for('movie_detail', id=movie_id))


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_pw = request.form.get('current_password', '')
        new_pw = request.form.get('new_password', '')
        if not current_user.check_password(current_pw):
            flash('Current password is incorrect.')
        elif len(new_pw) < 6:
            flash('New password must be at least 6 characters.')
        else:
            current_user.set_password(new_pw)
            db.session.commit()
            flash('Password updated successfully.')
        return redirect(url_for('profile'))

    watchlist_count = Watchlist.query.filter_by(user_id=current_user.id).count()
    review_count = Review.query.filter_by(user_id=current_user.id).count()
    history_items = (
        WatchHistory.query.filter_by(user_id=current_user.id)
        .order_by(WatchHistory.watched_at.desc())
        .limit(8)
        .all()
    )
    history_movies = [h.movie for h in history_items if h.movie]
    genre_counts = {}
    for hm in history_movies:
        for g in (hm.genre or '').split(','):
            g_clean = g.strip()
            if g_clean:
                genre_counts[g_clean] = genre_counts.get(g_clean, 0) + 1
    top_genre = max(genre_counts, key=genre_counts.get) if genre_counts else None
    return render_template(
        'profile.html',
        watchlist_count=watchlist_count,
        review_count=review_count,
        history_movies=history_movies,
        top_genre=top_genre,
        explored_genres=len(genre_counts),
    )


@app.route('/list/<username>')
def shared_watchlist(username):
    owner = User.query.filter_by(username=username).first_or_404()
    items = (
        Watchlist.query.filter_by(user_id=owner.id)
        .order_by(Watchlist.created_at.desc())
        .all()
    )
    movies = [item.movie for item in items if item.movie]
    return render_template('watchlist.html', movies=movies, list_owner=owner.username)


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


@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            next_page = request.args.get('next')
            return redirect(next_page) if next_page else redirect(
                url_for('index'))
        flash('Invalid username or password')
    return render_template('auth/login.html', form=form)


@app.route('/login/google')
def google_login():
    client_id = os.getenv('GOOGLE_CLIENT_ID')
    client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
    if not client_id or not client_secret:
        flash('Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in environment variables.')
        return redirect(url_for('login'))

    state = secrets.token_urlsafe(24)
    session['google_oauth_state'] = state
    redirect_uri = url_for('google_callback', _external=True)
    params = {
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'prompt': 'select_account',
    }
    return redirect(f'https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}')


@app.route('/login/google/callback')
def google_callback():
    expected_state = session.pop('google_oauth_state', None)
    received_state = request.args.get('state', '')
    if not expected_state or not secrets.compare_digest(expected_state, received_state):
        flash('Invalid login state. Please try signing in with Google again.')
        return redirect(url_for('login'))

    if request.args.get('error'):
        flash('Google Sign-In was cancelled or failed.')
        return redirect(url_for('login'))

    code = request.args.get('code')
    client_id = os.getenv('GOOGLE_CLIENT_ID')
    client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
    if not code or not client_id or not client_secret:
        flash('Google Sign-In could not be completed.')
        return redirect(url_for('login'))

    try:
        token_resp = requests.post(
            'https://oauth2.googleapis.com/token',
            data={
                'code': code,
                'client_id': client_id,
                'client_secret': client_secret,
                'redirect_uri': url_for('google_callback', _external=True),
                'grant_type': 'authorization_code',
            },
            timeout=10,
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get('access_token')
        if not access_token:
            flash('Could not retrieve Google access token.')
            return redirect(url_for('login'))

        userinfo_resp = requests.get(
            'https://www.googleapis.com/oauth2/v3/userinfo',
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=10,
        )
        userinfo_resp.raise_for_status()
        info = userinfo_resp.json()
        email = (info.get('email') or '').strip().lower()
        if not email or not info.get('email_verified'):
            flash('Your Google account email must be verified to sign in.')
            return redirect(url_for('login'))

        user = User.query.filter_by(email=email).first()
        if not user:
            import re
            base_name = re.sub(r'[^a-zA-Z0-9_]+', '', (info.get('name') or email.split('@')[0]).replace(' ', '_'))[:16] or 'user'
            candidate = base_name
            suffix = 1
            while User.query.filter_by(username=candidate).first():
                suffix += 1
                candidate = f'{base_name[:14]}{suffix}'
            user = User(username=candidate, email=email)
            user.set_password(secrets.token_urlsafe(32))
            db.session.add(user)
            db.session.commit()

        login_user(user)
        return redirect(url_for('index'))
    except Exception:
        db.session.rollback()
        flash('Google Sign-In failed. Please try again.')
        return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegisterForm()
    if form.validate_on_submit():
        if User.query.filter_by(username=form.username.data).first():
            flash('Username already exists')
            return redirect(url_for('register'))
        if User.query.filter_by(email=form.email.data).first():
            flash('Email already registered')
            return redirect(url_for('register'))

        user = User(username=form.username.data, email=form.email.data)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        flash('Registration successful')
        return redirect(url_for('login'))
    return render_template('auth/register.html', form=form)


@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('index'))


@app.route('/admin')
@login_required
def admin():
    if not current_user.is_admin:
        flash('Access denied')
        return redirect(url_for('index'))

    movies = Movie.query.all()
    return render_template('admin/dashboard.html', movies=movies)


@app.route('/admin/add_movie', methods=['GET', 'POST'])
@login_required
def add_movie():
    if not current_user.is_admin:
        flash('Access denied')
        return redirect(url_for('index'))

    form = MovieForm()
    if form.validate_on_submit():
        raw_dl = (form.download_url.data or '').strip()
        if raw_dl and not _is_safe_http_url(raw_dl):
            flash('Download URL must start with http:// or https://')
            return render_template('admin/add_movie.html', form=form)
        movie = Movie(title=form.title.data,
                      year=form.year.data,
                      genre=form.genre.data,
                      description=form.description.data,
                      poster_url=form.poster_url.data,
                      media_type=form.media_type.data or 'movie',
                      download_url=raw_dl or None)
        db.session.add(movie)
        db.session.commit()
        flash('Title added successfully')
        return redirect(url_for('admin'))

    return render_template('admin/add_movie.html', form=form)


@app.route('/admin/edit_movie/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_movie(id):
    if not current_user.is_admin:
        flash('Access denied')
        return redirect(url_for('index'))

    movie = Movie.query.get_or_404(id)
    form = MovieForm(obj=movie)
    if form.validate_on_submit():
        raw_dl = (form.download_url.data or '').strip()
        if raw_dl and not _is_safe_http_url(raw_dl):
            flash('Download URL must start with http:// or https://')
            return render_template('admin/edit_movie.html', form=form, movie=movie)
        movie.title = form.title.data
        movie.year = form.year.data
        movie.genre = form.genre.data
        movie.description = form.description.data
        movie.poster_url = form.poster_url.data
        movie.media_type = form.media_type.data or 'movie'
        movie.download_url = raw_dl or None
        tmdb_raw = request.form.get('tmdb_id', '').strip()
        if tmdb_raw.isdigit():
            movie.tmdb_id = int(tmdb_raw)
        rating_raw = request.form.get('rating', '').strip()
        try:
            if rating_raw:
                movie.rating = float(rating_raw)
        except ValueError:
            pass
        db.session.commit()
        flash('Title updated successfully.')
        return redirect(url_for('admin'))

    return render_template('admin/edit_movie.html', form=form, movie=movie)


@app.route('/admin/delete_movie/<int:id>', methods=['POST'])
@login_required
def delete_movie(id):
    if not current_user.is_admin:
        flash('Access denied')
        return redirect(url_for('index'))

    movie = Movie.query.get_or_404(id)
    Watchlist.query.filter_by(movie_id=id).delete()
    WatchHistory.query.filter_by(movie_id=id).delete()
    Review.query.filter_by(movie_id=id).delete()
    db.session.delete(movie)
    db.session.commit()
    flash('Title deleted.')
    return redirect(url_for('admin'))


@app.route('/admin/fetch_tmdb', methods=['POST'])
@login_required
def fetch_tmdb():
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403

    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if not tmdb_api_key:
        return jsonify({'error': 'TMDB API key not configured'}), 500

    if not request.json:
        return jsonify({'error': 'Invalid JSON request'}), 400

    query = request.json.get('query', '')
    if not query:
        return jsonify({'error': 'No search query provided'}), 400

    try:
        response = requests.get('https://api.themoviedb.org/3/search/multi',
                                params={
                                    'api_key': tmdb_api_key,
                                    'query': query
                                },
                                timeout=10)
        response.raise_for_status()
        raw = response.json()
        filtered = []
        for item in raw.get('results', []):
            mt = item.get('media_type')
            if mt not in ('movie', 'tv'):
                continue
            filtered.append({
                'id': item.get('id'),
                'media_type': mt,
                'title': item.get('title') or item.get('name') or 'Untitled',
                'release_date': item.get('release_date') or item.get('first_air_date') or '',
                'overview': item.get('overview') or '',
                'vote_average': item.get('vote_average', 0.0),
            })
        return jsonify({'results': filtered})
    except requests.exceptions.Timeout:
        return jsonify({'error': 'TMDB API request timed out'}), 500
    except requests.exceptions.RequestException as e:
        return jsonify({'error': f'TMDB API error: {str(e)}'}), 500
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/admin/add_from_tmdb', methods=['POST'])
@login_required
def add_from_tmdb():
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403

    if not request.json:
        return jsonify({'error': 'Invalid JSON request'}), 400

    tmdb_id = request.json.get('tmdb_id')
    req_type = request.json.get('media_type', 'movie')
    is_tv = req_type == 'tv'
    if not tmdb_id:
        return jsonify({'error': 'No TMDB ID provided'}), 400

    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if not tmdb_api_key:
        return jsonify({'error': 'TMDB API key not configured'}), 500

    try:
        # Check if title already exists
        existing_movie = Movie.query.filter_by(tmdb_id=tmdb_id).first()
        if existing_movie:
            return jsonify({'error': 'Title already exists in database'}), 400

        # Fetch movie or TV details from TMDB
        endpoint = 'tv' if is_tv else 'movie'
        response = requests.get(
            f'https://api.themoviedb.org/3/{endpoint}/{tmdb_id}',
            params={'api_key': tmdb_api_key},
            timeout=10)
        response.raise_for_status()
        item_data = response.json()

        title = item_data.get('name') if is_tv else item_data.get('title')
        if not title:
            return jsonify({'error': 'Invalid title data from TMDB'}), 400

        genre_list = [genre['name'] for genre in item_data.get('genres', [])]
        countries = item_data.get('origin_country') or [c.get('iso_3166_1') for c in (item_data.get('production_countries') or [])]
        is_jp_anime = ('JP' in (countries or [])) and ('Animation' in genre_list)
        if is_jp_anime and 'Anime' not in genre_list:
            genre_list.insert(0, 'Anime')
        genres = ', '.join(genre_list) or ('TV Show' if is_tv else 'Movie')

        date_str = item_data.get('first_air_date') if is_tv else item_data.get('release_date')
        stored_type = 'anime' if (is_jp_anime and is_tv) else ('tv' if is_tv else 'movie')
        if is_jp_anime and not is_tv and 'Movie' not in genres:
            genres = f'{genres}, Movie'

        movie = Movie(
            title=title,
            year=int(date_str[:4]) if date_str else 2025,
            genre=genres,
            description=item_data.get('overview') or 'No description available',
            poster_url=f"https://image.tmdb.org/t/p/w500{item_data['poster_path']}" if item_data.get('poster_path') else None,
            tmdb_id=tmdb_id,
            rating=item_data.get('vote_average', 0.0),
            media_type=stored_type,
        )

        db.session.add(movie)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': f'{title} added successfully as {stored_type.upper()}'
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@app.route('/admin/sync_tmdb_popular', methods=['POST'])
@login_required
def sync_tmdb_popular():
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403

    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if not tmdb_api_key:
        return jsonify({'error': 'TMDB API key not configured'}), 500

    category = request.args.get('category', 'popular')
    is_anime = category == 'anime'
    is_tv = category in ('tv', 'anime')
    if is_anime:
        endpoint = 'discover/tv'
        extra_params = {'with_genres': '16', 'with_origin_country': 'JP', 'sort_by': 'popularity.desc'}
    elif category == 'tv':
        endpoint = 'tv/popular'
        extra_params = {}
    elif category == 'top_rated':
        endpoint = 'movie/top_rated'
        extra_params = {}
    else:
        endpoint = 'movie/popular'
        extra_params = {}

    try:
        added = 0
        for page_num in range(1, 6):
            if added >= 10:
                break
            req_params = {'api_key': tmdb_api_key, 'page': page_num, **extra_params}
            res = requests.get(
                f'https://api.themoviedb.org/3/{endpoint}',
                params=req_params,
                timeout=10,
            )
            res.raise_for_status()
            results = res.json().get('results', [])
            if not results:
                break
            for item in results:
                if added >= 10:
                    break
                tmdb_id = item.get('id')
                if not tmdb_id or Movie.query.filter_by(tmdb_id=tmdb_id).first():
                    continue
                detail_path = f'tv/{tmdb_id}' if is_tv else f'movie/{tmdb_id}'
                detail = requests.get(
                    f'https://api.themoviedb.org/3/{detail_path}',
                    params={'api_key': tmdb_api_key},
                    timeout=10,
                ).json()
                genres = ', '.join([g['name'] for g in detail.get('genres', [])]) or ('TV Show' if is_tv else 'Movie')
                if is_anime and 'Anime' not in genres:
                    genres = f'Anime, {genres}'
                date_str = detail.get('first_air_date') if is_tv else detail.get('release_date')
                title = detail.get('name') if is_tv else detail.get('title')
                movie = Movie(
                    title=title or item.get('title') or item.get('name') or 'Untitled',
                    year=int(date_str[:4]) if date_str else 2025,
                    genre=genres,
                    description=detail.get('overview') or 'No description available.',
                    poster_url=f"https://image.tmdb.org/t/p/w500{detail['poster_path']}" if detail.get('poster_path') else None,
                    tmdb_id=tmdb_id,
                    rating=detail.get('vote_average', 0.0),
                    media_type='anime' if is_anime else ('tv' if is_tv else 'movie'),
                )
                db.session.add(movie)
                added += 1
        db.session.commit()
        return jsonify({'success': True, 'added': added, 'category': category})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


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
            year_int = int(year)
            movies_query = movies_query.filter(Movie.year == year_int)
        except (ValueError, TypeError):
            flash('Invalid year format')
            year = ''

    movies = movies_query.paginate(page=page, per_page=12, error_out=False)
    return render_template('search_results.html',
                           movies=movies,
                           query=query,
                           genre=genre,
                           year=year)


def create_admin_user():
    # Get admin credentials from environment variables
    admin_username = os.getenv('ADMIN_USERNAME')
    admin_password = os.getenv('ADMIN_PASSWORD')
    admin_email = os.getenv('ADMIN_EMAIL')

    if not all([admin_username, admin_password, admin_email]):
        print(
            "WARNING: Admin user not created. Please set ADMIN_USERNAME, ADMIN_PASSWORD, and ADMIN_EMAIL environment variables."
        )
        return

    # Check if admin already exists (by username or admin status)
    admin = User.query.filter_by(username=admin_username).first()
    if not admin:
        admin = User.query.filter_by(is_admin=True).first()

    if not admin:
        admin = User(username=admin_username, email=admin_email, is_admin=True)
        admin.set_password(admin_password)
        db.session.add(admin)
        db.session.commit()
        print(f"Admin user created successfully: {admin_username}")
    else:
        print(f"Admin user already exists: {admin.username}")


with app.app_context():
    ensure_schema()
    create_admin_user()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
