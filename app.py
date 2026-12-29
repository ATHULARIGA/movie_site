from flask import Flask, request, redirect, url_for, jsonify
from flask_login import current_user
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from extensions import db, csrf, login_manager
from models import User, Movie, Watchlist, WatchHistory, Review, FriendCircle, CircleMember, BrokenReport, WatchRoom, WatchRoomMember, WatchRoomMessage
from services.seed import ensure_schema, create_admin_user
from routes.movies import register_movie_routes
from routes.anime import register_anime_routes
from routes.auth import register_auth_routes
from routes.circles import register_circle_routes
from routes.admin import register_admin_routes
from routes.watch_together import register_watch_together_routes

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config.from_object(Config)

db.init_app(app)
csrf.init_app(app)
login_manager.init_app(app)


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


register_movie_routes(app)
register_anime_routes(app)
register_auth_routes(app)
register_circle_routes(app)
register_admin_routes(app)
register_watch_together_routes(app)

PUBLIC_ENDPOINTS = {
    'login',
    'register',
    'google_login',
    'google_callback',
    'logout',
    'static',
    'manifest',
    'favicon',
}


@app.before_request
def require_login_sitewide():
    if current_user.is_authenticated or request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if request.path.startswith('/api/'):
        return jsonify({'error': 'Authentication required'}), 401
    next_url = request.full_path.rstrip('?')
    return redirect(url_for('login', next=next_url))

with app.app_context():
    ensure_schema()
    create_admin_user()

__all__ = [
    'app',
    'db',
    'csrf',
    'login_manager',
    'User',
    'Movie',
    'Watchlist',
    'WatchHistory',
    'Review',
    'FriendCircle',
    'CircleMember',
    'BrokenReport',
    'WatchRoom',
    'WatchRoomMember',
    'WatchRoomMessage',
]

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
