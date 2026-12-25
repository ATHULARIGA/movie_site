import os
import re
import secrets
from urllib.parse import urlencode
import requests
from flask import render_template, request, redirect, url_for, flash, session
from flask_login import login_user, login_required, logout_user, current_user
from extensions import db
from models import User, Watchlist, WatchHistory, Review
from forms import LoginForm, RegisterForm


def _safe_next_url(target: str | None) -> str | None:
    if target and target.startswith('/') and not target.startswith('//'):
        return target
    return None


def register_auth_routes(app):
    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for('index'))
        form = LoginForm()
        if form.validate_on_submit():
            user = User.query.filter_by(username=form.username.data).first()
            if user and user.check_password(form.password.data):
                login_user(user)
                next_page = _safe_next_url(request.args.get('next'))
                return redirect(next_page) if next_page else redirect(url_for('index'))
            flash('Invalid username or password')
        return render_template('auth/login.html', form=form)

    @app.route('/login/google')
    def google_login():
        client_id = os.getenv('GOOGLE_CLIENT_ID')
        client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
        if not client_id or not client_secret:
            flash(
                'Google Sign-In is not configured yet. '
                'Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in environment variables.'
            )
            return redirect(url_for('login'))

        state = secrets.token_urlsafe(24)
        session['google_oauth_state'] = state
        next_page = _safe_next_url(request.args.get('next'))
        if next_page:
            session['post_login_next'] = next_page
        params = {
            'client_id': client_id,
            'redirect_uri': url_for('google_callback', _external=True),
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
                base_name = re.sub(
                    r'[^a-zA-Z0-9_]+',
                    '',
                    (info.get('name') or email.split('@')[0]).replace(' ', '_'),
                )[:16] or 'user'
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
            next_page = _safe_next_url(session.pop('post_login_next', None))
            return redirect(next_page) if next_page else redirect(url_for('index'))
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
        return redirect(url_for('login'))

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
