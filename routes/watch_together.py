import re
import secrets
from datetime import datetime, timedelta, timezone
from markupsafe import escape
from flask import render_template, request, jsonify, redirect, url_for
from flask_login import login_required, current_user

from extensions import db
from models import Movie, WatchRoom, WatchRoomMember, WatchRoomMessage
from services.anilist import fetch_anilist_by_title
from services.tmdb import resolve_tmdb_id_for_title, detect_season_number, strip_season_suffix

ROOM_TTL_SECONDS = 6 * 60 * 60
MEMBER_TTL_SECONDS = 90
MAX_ROOM_MEMBERS = 20
MAX_CHAT_MESSAGES = 200
ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
VALID_SERVERS = ("HD-1", "HD-2", "Server 3", "Server 4")


def _utcnow() -> datetime:
    return datetime.utcnow()


def _iso(dt):
    if not dt:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.isoformat()


def _epoch(dt):
    if not dt:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).timestamp()
    return dt.timestamp()


def _clean_room_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(code or "").upper())[:12]


def _new_room_code() -> str:
    for _ in range(15):
        code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(8))
        if not WatchRoom.query.filter_by(room_code=code).first():
            return code
    return secrets.token_hex(4).upper()


def _json_error(message: str, status: int = 400):
    return jsonify({"success": False, "message": message, "error": message}), status


def _get_active_room(room_code: str):
    code = _clean_room_code(room_code)
    if not code:
        return None
    room = WatchRoom.query.filter_by(room_code=code).first()
    if not room:
        return None
    if room.expires_at and room.expires_at <= _utcnow():
        db.session.delete(room)
        db.session.commit()
        return None
    return room


def _prune_members(room: WatchRoom):
    now = _utcnow()
    cutoff = now - timedelta(seconds=MEMBER_TTL_SECONDS)
    stale = [m for m in room.members if not m.last_seen or m.last_seen < cutoff]
    if stale:
        for m in stale:
            db.session.delete(m)
        db.session.flush()
    remaining = WatchRoomMember.query.filter_by(room_id=room.id).order_by(WatchRoomMember.joined_at.asc()).all()
    if remaining and all(m.user_id != room.host_user_id for m in remaining):
        room.host_user_id = remaining[0].user_id


def _touch_room(room: WatchRoom, user=None):
    now = _utcnow()
    room.updated_at = now
    room.expires_at = now + timedelta(seconds=ROOM_TTL_SECONDS)
    if user:
        existing = WatchRoomMember.query.filter_by(room_id=room.id, user_id=user.id).first()
        if existing:
            existing.last_seen = now
            existing.display_name = (user.username or "Viewer")[:80]
        else:
            current_count = WatchRoomMember.query.filter_by(room_id=room.id).count()
            if current_count < MAX_ROOM_MEMBERS:
                db.session.add(WatchRoomMember(
                    room_id=room.id,
                    user_id=user.id,
                    display_name=(user.username or "Viewer")[:80],
                    joined_at=now,
                    last_seen=now,
                ))
    _prune_members(room)
    db.session.commit()
    return room


def _resolve_stream_context(movie: Movie):
    """Return metadata needed to build iframe URLs matching templates/anime/watch.html."""
    anilist = None
    if movie.is_anime:
        try:
            anilist = fetch_anilist_by_title(movie.title)
        except Exception:
            anilist = None

    effective_tmdb_id = movie.tmdb_id
    if movie.is_anime and not effective_tmdb_id:
        try:
            base = strip_season_suffix(movie.title)
            resolved = resolve_tmdb_id_for_title(base, is_tv=movie.is_series)
            if resolved:
                effective_tmdb_id = resolved
        except Exception:
            pass

    season_hint = detect_season_number(movie.title) if movie.is_anime else None
    is_season_entry = bool(season_hint and season_hint >= 1)
    mal_id = anilist.get("mal_id") if anilist else None
    anilist_id = anilist.get("anilist_id") if anilist else None
    return {
        "tmdb_id": effective_tmdb_id,
        "mal_id": mal_id,
        "anilist_id": anilist_id,
        "is_series": movie.is_series,
        "is_season_entry": is_season_entry,
        "default_season": season_hint or 1,
        "poster": (anilist.get("cover_url") if anilist and anilist.get("cover_url") else None) or movie.poster_url or "",
        "banner": (anilist.get("banner_url") if anilist and anilist.get("banner_url") else None) or movie.poster_url or "",
        "total_episodes": (anilist.get("episodes") if anilist and anilist.get("episodes") else None) or 0,
    }


def _serialize_room(room: WatchRoom, current_user_id: int = None, since_chat_seq: int = 0):
    members_q = WatchRoomMember.query.filter_by(room_id=room.id).all()
    members = [
        {
            "user_id": m.user_id,
            "name": m.display_name,
            "is_host": m.user_id == room.host_user_id,
            "is_self": m.user_id == current_user_id,
            "last_seen": _iso(m.last_seen),
        }
        for m in members_q
    ]
    members.sort(key=lambda item: (not item["is_host"], item["name"].lower()))

    msg_q = WatchRoomMessage.query.filter_by(room_id=room.id)
    if since_chat_seq:
        msgs = msg_q.filter(WatchRoomMessage.seq > since_chat_seq).order_by(WatchRoomMessage.seq.asc()).limit(MAX_CHAT_MESSAGES).all()
    else:
        msgs = msg_q.order_by(WatchRoomMessage.seq.desc()).limit(MAX_CHAT_MESSAGES).all()
        msgs.reverse()

    messages = [
        {
            "seq": msg.seq,
            "author": msg.author,
            "user_id": msg.user_id,
            "body": msg.body,
            "created_at": _iso(msg.created_at),
        }
        for msg in msgs
    ]

    movie = room.movie
    return {
        "room_code": room.room_code,
        "movie_id": room.movie_id,
        "movie_title": movie.title if movie else "Watch Together",
        "poster": movie.poster_url if movie else "",
        "is_series": movie.is_series if movie else True,
        "season": room.season,
        "episode": room.episode,
        "language": room.language,
        "server": room.server,
        "servers": list(VALID_SERVERS),
        "host_user_id": room.host_user_id,
        "is_host": room.host_user_id == current_user_id,
        "state_seq": room.state_seq,
        "chat_seq": room.chat_seq,
        "server_time": _epoch(_utcnow()),
        "expires_at": _iso(room.expires_at),
        "playback": {
            "paused": bool(room.is_paused),
            "position": float(room.position_sec or 0.0),
            "rate": float(room.playback_rate or 1.0),
            "seq": int(room.playback_seq or 1),
            "event": room.playback_event or "sync",
            "updated_by": room.playback_updated_by or "",
            "updated_at": _epoch(room.playback_updated_at),
        },
        "members": members,
        "messages": messages,
    }


def register_watch_together_routes(app):
    @app.route('/watch-together/create')
    @login_required
    def watch_together_create():
        movie_id = request.args.get('movie_id', type=int)
        season = max(1, request.args.get('season', 1, type=int))
        episode = max(1, request.args.get('ep', 1, type=int))
        language = request.args.get('lang', 'sub').lower()
        if language not in ('sub', 'dub'):
            language = 'sub'
        server = request.args.get('server', 'HD-1')
        if server not in VALID_SERVERS:
            server = 'HD-1'

        selected_movie = Movie.query.get(movie_id) if movie_id else None
        anime_movies = (
            Movie.query.filter((Movie.media_type == 'anime') | (Movie.genre.ilike('%Anime%')))
            .order_by(Movie.rating.desc(), Movie.title.asc())
            .limit(40)
            .all()
        )
        now = _utcnow()
        active_rooms = (
            WatchRoom.query.filter(WatchRoom.expires_at > now)
            .order_by(WatchRoom.updated_at.desc())
            .limit(12)
            .all()
        )
        return render_template(
            'anime/watch_together_create.html',
            selected_movie=selected_movie,
            anime_movies=anime_movies,
            active_rooms=active_rooms,
            prefill_season=season,
            prefill_ep=episode,
            prefill_lang=language,
            prefill_server=server,
            valid_servers=VALID_SERVERS,
        )

    @app.route('/watch-together/<room_code>')
    @login_required
    def watch_together_room(room_code):
        room = _get_active_room(room_code)
        if not room:
            return redirect(url_for('watch_together_create'))
        _touch_room(room, current_user)
        stream_ctx = _resolve_stream_context(room.movie)
        return render_template(
            'anime/watch_together_room.html',
            room_data=_serialize_room(room, current_user.id, 0),
            stream_ctx=stream_ctx,
            movie=room.movie,
        )

    @app.route('/api/watch-together/rooms', methods=['POST'])
    @login_required
    def api_wt_create_room():
        data = request.get_json(silent=True) or {}
        try:
            movie_id = int(data.get('movie_id') or 0)
        except (TypeError, ValueError):
            return _json_error('Invalid title ID')

        movie = Movie.query.get(movie_id)
        if not movie:
            return _json_error('Title not found', 404)

        try:
            season = max(1, int(data.get('season') or 1))
            episode = max(1, int(data.get('episode') or 1))
        except (TypeError, ValueError):
            return _json_error('Invalid season or episode number')

        language = str(data.get('language') or 'sub').lower()
        if language not in ('sub', 'dub'):
            language = 'sub'
        server = str(data.get('server') or 'HD-1')
        if server not in VALID_SERVERS:
            server = 'HD-1'

        now = _utcnow()
        room = WatchRoom(
            room_code=_new_room_code(),
            movie_id=movie.id,
            season=season,
            episode=episode,
            language=language,
            server=server,
            host_user_id=current_user.id,
            is_paused=True,
            position_sec=0.0,
            playback_rate=1.0,
            playback_seq=1,
            playback_event='created',
            playback_updated_by=(current_user.username or 'Host')[:80],
            playback_updated_at=now,
            state_seq=1,
            chat_seq=0,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(seconds=ROOM_TTL_SECONDS),
        )
        db.session.add(room)
        db.session.flush()
        db.session.add(WatchRoomMember(
            room_id=room.id,
            user_id=current_user.id,
            display_name=(current_user.username or 'Host')[:80],
            joined_at=now,
            last_seen=now,
        ))
        db.session.commit()
        return jsonify({
            'success': True,
            'room_code': room.room_code,
            'room_url': url_for('watch_together_room', room_code=room.room_code, _external=True),
            'room': _serialize_room(room, current_user.id, 0),
        })

    @app.route('/api/watch-together/rooms/<room_code>/join', methods=['POST'])
    @login_required
    def api_wt_join_room(room_code):
        room = _get_active_room(room_code)
        if not room:
            return _json_error('Watch room not found or expired', 404)
        _touch_room(room, current_user)
        return jsonify({'success': True, 'room': _serialize_room(room, current_user.id, 0)})

    @app.route('/api/watch-together/rooms/<room_code>/snapshot')
    @login_required
    def api_wt_snapshot(room_code):
        room = _get_active_room(room_code)
        if not room:
            return _json_error('Watch room not found or expired', 404)
        since_chat_seq = max(0, request.args.get('since_chat_seq', 0, type=int))
        _touch_room(room, current_user)
        return jsonify({'success': True, 'room': _serialize_room(room, current_user.id, since_chat_seq)})

    @app.route('/api/watch-together/rooms/<room_code>/events', methods=['POST'])
    @login_required
    def api_wt_events(room_code):
        room = _get_active_room(room_code)
        if not room:
            return _json_error('Watch room not found or expired', 404)
        data = request.get_json(silent=True) or {}
        event_type = str(data.get('type') or '').strip().lower()
        since_chat_seq = 0
        try:
            since_chat_seq = max(0, int(data.get('since_chat_seq') or 0))
        except (TypeError, ValueError):
            since_chat_seq = 0

        _touch_room(room, current_user)
        is_host = (room.host_user_id == current_user.id)
        now = _utcnow()

        if event_type in ('play', 'pause', 'seek', 'ratechange'):
            if not is_host:
                return _json_error('Only the room host can control playback', 403)
            try:
                pos = max(0.0, float(data.get('position', room.position_sec) or 0.0))
            except (TypeError, ValueError):
                pos = float(room.position_sec or 0.0)
            try:
                rate = float(data.get('rate', room.playback_rate) or 1.0)
            except (TypeError, ValueError):
                rate = 1.0
            if rate <= 0 or rate > 4:
                rate = 1.0
            if event_type == 'play':
                room.is_paused = False
            elif event_type == 'pause':
                room.is_paused = True
            room.position_sec = pos
            room.playback_rate = rate
            room.playback_seq += 1
            room.playback_event = event_type
            room.playback_updated_by = (current_user.username or 'Host')[:80]
            room.playback_updated_at = now
            room.state_seq += 1
            room.updated_at = now
            db.session.commit()

        elif event_type == 'server_change':
            if not is_host:
                return _json_error('Only the room host can change the server', 403)
            server = str(data.get('server') or '')
            if server not in VALID_SERVERS:
                return _json_error('Invalid server', 400)
            room.server = server
            room.playback_seq += 1
            room.playback_event = 'server_change'
            room.playback_updated_by = (current_user.username or 'Host')[:80]
            room.playback_updated_at = now
            room.state_seq += 1
            room.updated_at = now
            db.session.commit()

        elif event_type == 'language_change':
            if not is_host:
                return _json_error('Only the room host can change audio', 403)
            lang = str(data.get('language') or 'sub').lower()
            if lang not in ('sub', 'dub'):
                return _json_error('Invalid language', 400)
            room.language = lang
            room.playback_seq += 1
            room.playback_event = 'language_change'
            room.playback_updated_by = (current_user.username or 'Host')[:80]
            room.playback_updated_at = now
            room.state_seq += 1
            room.updated_at = now
            db.session.commit()

        elif event_type == 'episode_change':
            if not is_host:
                return _json_error('Only the room host can change episodes', 403)
            try:
                ep = max(1, int(data.get('episode') or room.episode))
                season = max(1, int(data.get('season') or room.season))
            except (TypeError, ValueError):
                return _json_error('Invalid episode', 400)
            room.season = season
            room.episode = ep
            room.position_sec = 0.0
            room.is_paused = True
            room.playback_seq += 1
            room.playback_event = 'episode_change'
            room.playback_updated_by = (current_user.username or 'Host')[:80]
            room.playback_updated_at = now
            room.state_seq += 1
            room.updated_at = now
            db.session.commit()

        elif event_type == 'chat':
            body = re.sub(r'\s+', ' ', str(data.get('body') or '')).strip()
            if not body:
                return _json_error('Message is empty')
            if len(body) > 500:
                body = body[:500]
            room.chat_seq += 1
            room.state_seq += 1
            room.updated_at = now
            msg = WatchRoomMessage(
                room_id=room.id,
                seq=room.chat_seq,
                user_id=current_user.id,
                author=(current_user.username or 'Viewer')[:80],
                body=str(escape(body)),
                created_at=now,
            )
            db.session.add(msg)
            db.session.commit()

        return jsonify({'success': True, 'room': _serialize_room(room, current_user.id, since_chat_seq)})

    @app.route('/api/watch-together/rooms/<room_code>/leave', methods=['POST'])
    @login_required
    def api_wt_leave_room(room_code):
        room = _get_active_room(room_code)
        if not room:
            return jsonify({'success': True})
        member = WatchRoomMember.query.filter_by(room_id=room.id, user_id=current_user.id).first()
        if member:
            db.session.delete(member)
            db.session.flush()
        remaining = WatchRoomMember.query.filter_by(room_id=room.id).order_by(WatchRoomMember.joined_at.asc()).all()
        if not remaining:
            db.session.delete(room)
        elif room.host_user_id == current_user.id:
            room.host_user_id = remaining[0].user_id
        db.session.commit()
        return jsonify({'success': True})
