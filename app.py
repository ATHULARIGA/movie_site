from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from flask_wtf.csrf import CSRFProtect
from wtforms import StringField, PasswordField, SelectField, TextAreaField, IntegerField, SubmitField
from wtforms.validators import DataRequired, Email, Length
from werkzeug.security import generate_password_hash, check_password_hash
import requests
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
# Require SECRET_KEY from environment - no weak fallback
secret_key = os.getenv('SESSION_SECRET')
if not secret_key:
    raise ValueError(
        'SESSION_SECRET environment variable is required for security. Please set it to a strong, random value.'
    )
app.config['SECRET_KEY'] = secret_key
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///movies.db'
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
    password_hash = db.Column(db.String(120), nullable=False)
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
    submit = SubmitField('Add Movie')


class SearchForm(FlaskForm):
    query = StringField('Search Movies', validators=[DataRequired()])
    submit = SubmitField('Search')


# Routes
@app.route('/')
def index():
    search_form = SearchForm()
    page = request.args.get('page', 1, type=int)
    search_query = request.args.get('search', '')

    if search_query:
        movies = Movie.query.filter(
            Movie.title.contains(search_query)).order_by(
                Movie.year.desc(), Movie.id.desc()).paginate(page=page,
                                                             per_page=12,
                                                             error_out=False)
    else:
        movies = Movie.query.order_by(
            Movie.year.desc(), Movie.id.desc()).paginate(page=page,
                                                         per_page=12,
                                                         error_out=False)

    return render_template('index.html',
                           movies=movies,
                           search_form=search_form,
                           search_query=search_query)


@app.route('/movie/<int:id>')
def movie_detail(id):
    movie = Movie.query.get_or_404(id)
    return render_template('movie_detail.html', movie=movie)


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
        movie = Movie(title=form.title.data,
                      year=form.year.data,
                      genre=form.genre.data,
                      description=form.description.data,
                      poster_url=form.poster_url.data)
        db.session.add(movie)
        db.session.commit()
        flash('Movie added successfully')
        return redirect(url_for('admin'))

    return render_template('admin/add_movie.html', form=form)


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
        response = requests.get(f'https://api.themoviedb.org/3/search/movie',
                                params={
                                    'api_key': tmdb_api_key,
                                    'query': query
                                },
                                timeout=10)
        response.raise_for_status()
        data = response.json()
        return jsonify(data)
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
    if not tmdb_id:
        return jsonify({'error': 'No TMDB ID provided'}), 400

    tmdb_api_key = os.getenv('TMDB_API_KEY')
    if not tmdb_api_key:
        return jsonify({'error': 'TMDB API key not configured'}), 500

    try:
        # Check if movie already exists
        existing_movie = Movie.query.filter_by(tmdb_id=tmdb_id).first()
        if existing_movie:
            return jsonify({'error': 'Movie already exists in database'}), 400

        # Fetch movie details from TMDB
        response = requests.get(
            f'https://api.themoviedb.org/3/movie/{tmdb_id}',
            params={'api_key': tmdb_api_key},
            timeout=10)
        response.raise_for_status()
        movie_data = response.json()

        # Check if the response contains valid movie data
        if not movie_data.get('title'):
            return jsonify({'error': 'Invalid movie data from TMDB'}), 400

        # Extract genres
        genres = ', '.join(
            [genre['name'] for genre in movie_data.get('genres', [])])

        # Create new movie
        movie = Movie(
            title=movie_data['title'],
            year=int(movie_data['release_date'][:4])
            if movie_data.get('release_date') else 2024,
            genre=genres or 'Unknown',
            description=movie_data.get('overview', 'No description available'),
            poster_url=
            f"https://image.tmdb.org/t/p/w500{movie_data['poster_path']}"
            if movie_data.get('poster_path') else None,
            tmdb_id=tmdb_id,
            rating=movie_data.get('vote_average', 0.0))

        db.session.add(movie)
        db.session.commit()

        return jsonify({
            'success': True,
            'message': 'Movie added successfully'
        })

    except Exception as e:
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


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        create_admin_user()
    app.run(host='0.0.0.0', port=5000, debug=True)
