import requests
from flask import render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from extensions import db
from models import Movie, Watchlist, WatchHistory, Review, BrokenReport
from forms import MovieForm
from routes.movies import _is_safe_http_url
from services.tmdb import (
    get_tmdb_api_key,
    search_tmdb_multi,
    fetch_tmdb_detail,
    build_movie_fields_from_tmdb,
)


def register_admin_routes(app):
    @app.route('/admin')
    @login_required
    def admin():
        if not current_user.is_admin:
            flash('Access denied')
            return redirect(url_for('index'))
        movies = Movie.query.order_by(Movie.year.desc(), Movie.id.desc()).all()
        reports = BrokenReport.query.order_by(BrokenReport.created_at.desc()).limit(50).all()
        return render_template('admin/dashboard.html', movies=movies, reports=reports)

    @app.route('/admin/reports/<int:id>/resolve', methods=['POST'])
    @login_required
    def resolve_report(id):
        if not current_user.is_admin:
            flash('Access denied')
            return redirect(url_for('index'))
        report = BrokenReport.query.get_or_404(id)
        db.session.delete(report)
        db.session.commit()
        flash('Report marked as resolved.')
        return redirect(url_for('admin'))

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
            movie = Movie(
                title=form.title.data,
                year=form.year.data,
                genre=form.genre.data,
                description=form.description.data,
                poster_url=form.poster_url.data,
                media_type=form.media_type.data or 'movie',
                download_url=raw_dl or None,
            )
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
        BrokenReport.query.filter_by(movie_id=id).delete()
        db.session.delete(movie)
        db.session.commit()
        flash('Title deleted.')
        return redirect(url_for('admin'))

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

    @app.route('/admin/fetch_tmdb', methods=['POST'])
    @login_required
    def fetch_tmdb():
        if not current_user.is_admin:
            return jsonify({'error': 'Access denied'}), 403
        if not get_tmdb_api_key():
            return jsonify({'error': 'TMDB API key not configured'}), 500
        if not request.json:
            return jsonify({'error': 'Invalid JSON request'}), 400
        query = request.json.get('query', '').strip()
        if not query:
            return jsonify({'error': 'No search query provided'}), 400
        try:
            return jsonify({'results': search_tmdb_multi(query)})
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
        is_tv = request.json.get('media_type', 'movie') == 'tv'
        if not tmdb_id:
            return jsonify({'error': 'No TMDB ID provided'}), 400
        if not get_tmdb_api_key():
            return jsonify({'error': 'TMDB API key not configured'}), 500

        try:
            if Movie.query.filter_by(tmdb_id=tmdb_id).first():
                return jsonify({'error': 'Title already exists in database'}), 400
            item_data = fetch_tmdb_detail(tmdb_id, is_tv=is_tv)
            fields = build_movie_fields_from_tmdb(item_data, tmdb_id, is_tv=is_tv)
            movie = Movie(**fields)
            db.session.add(movie)
            db.session.commit()
            return jsonify({
                'success': True,
                'message': f"{movie.title} added successfully as {movie.media_type.upper()}",
            })
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': str(e)}), 500

    @app.route('/admin/sync_tmdb_popular', methods=['POST'])
    @login_required
    def sync_tmdb_popular():
        if not current_user.is_admin:
            return jsonify({'error': 'Access denied'}), 403
        api_key = get_tmdb_api_key()
        if not api_key:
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
                res = requests.get(
                    f'https://api.themoviedb.org/3/{endpoint}',
                    params={'api_key': api_key, 'page': page_num, **extra_params},
                    timeout=10,
                )
                res.raise_for_status()
                results = res.json().get('results') or []
                if not results:
                    break
                for item in results:
                    if added >= 10:
                        break
                    tmdb_id = item.get('id')
                    if not tmdb_id or Movie.query.filter_by(tmdb_id=tmdb_id).first():
                        continue
                    detail = fetch_tmdb_detail(tmdb_id, is_tv=is_tv)
                    fields = build_movie_fields_from_tmdb(detail, tmdb_id, is_tv=is_tv, force_anime=is_anime)
                    db.session.add(Movie(**fields))
                    added += 1
            db.session.commit()
            return jsonify({'success': True, 'added': added, 'category': category})
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': str(e)}), 500
