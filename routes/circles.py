import secrets
from flask import render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from extensions import db
from models import Watchlist, FriendCircle, CircleMember


def _generate_invite_code() -> str:
    for _ in range(10):
        code = secrets.token_hex(4).upper()
        if not FriendCircle.query.filter_by(invite_code=code).first():
            return code
    return secrets.token_hex(5).upper()


def register_circle_routes(app):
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
                len({w.movie_id for w in Watchlist.query.filter(Watchlist.user_id.in_(member_ids)).all()})
                if member_ids
                else 0
            )
            circle_cards.append({
                'circle': c,
                'member_count': len(c.members),
                'movie_count': watchlist_total,
                'is_creator': c.created_by == current_user.id,
            })
        return render_template('circles/circles.html', circle_cards=circle_cards)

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
        if CircleMember.query.filter_by(circle_id=circle.id, user_id=current_user.id).first():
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
        if not CircleMember.query.filter_by(circle_id=id, user_id=current_user.id).first():
            flash('You need to join this circle with its invite code first.')
            return redirect(url_for('circles'))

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
            {'movie': movie_by_id[mid], 'count': cnt, 'users': movie_users[mid]}
            for mid, cnt in sorted(
                movie_counts.items(),
                key=lambda x: (-x[1], -(movie_by_id[x[0]].rating or 0)),
            )
            if cnt >= 2
        ]

        return render_template(
            'circles/circle_detail.html',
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
