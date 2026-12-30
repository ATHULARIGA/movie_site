from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db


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

    @property
    def is_anime(self) -> bool:
        return self.media_type == 'anime' or 'Anime' in (self.genre or '')

    @property
    def is_series(self) -> bool:
        return self.media_type in ('tv', 'anime') and 'Movie' not in (self.genre or '')


class Watchlist(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='plan_to_watch')
    watched_episodes = db.Column(db.Integer, nullable=False, default=0)
    user_score = db.Column(db.Integer, nullable=True)
    notes = db.Column(db.String(240), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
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


class BrokenReport(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    season = db.Column(db.Integer, nullable=True)
    episode = db.Column(db.Integer, nullable=True)
    server = db.Column(db.String(40), nullable=False, default='HD-1')
    audio = db.Column(db.String(16), nullable=True)
    note = db.Column(db.String(240), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    movie = db.relationship('Movie')
    user = db.relationship('User')


class WatchRoom(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_code = db.Column(db.String(12), unique=True, nullable=False, index=True)
    movie_id = db.Column(db.Integer, db.ForeignKey('movie.id'), nullable=False)
    season = db.Column(db.Integer, nullable=False, default=1)
    episode = db.Column(db.Integer, nullable=False, default=1)
    language = db.Column(db.String(8), nullable=False, default='sub')
    server = db.Column(db.String(24), nullable=False, default='HD-1')
    host_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    is_paused = db.Column(db.Boolean, nullable=False, default=True)
    position_sec = db.Column(db.Float, nullable=False, default=0.0)
    playback_rate = db.Column(db.Float, nullable=False, default=1.0)
    playback_seq = db.Column(db.Integer, nullable=False, default=1)
    playback_event = db.Column(db.String(24), nullable=False, default='created')
    playback_updated_by = db.Column(db.String(80), nullable=True)
    playback_updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    state_seq = db.Column(db.Integer, nullable=False, default=1)
    chat_seq = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    movie = db.relationship('Movie')
    host = db.relationship('User')
    members = db.relationship('WatchRoomMember', backref='room', cascade='all, delete-orphan')
    messages = db.relationship('WatchRoomMessage', backref='room', cascade='all, delete-orphan')


class WatchRoomMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('watch_room.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    display_name = db.Column(db.String(80), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')
    __table_args__ = (db.UniqueConstraint('room_id', 'user_id', name='uq_watch_room_user'),)


class WatchRoomMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey('watch_room.id'), nullable=False)
    seq = db.Column(db.Integer, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    author = db.Column(db.String(80), nullable=False)
    body = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User')
