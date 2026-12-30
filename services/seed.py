import os
from sqlalchemy import text
from extensions import db
from models import User, Movie

MOVIES_SEED = [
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

ANIME_SERIES_SEED = [
    {'title': 'Attack on Titan', 'year': 2013, 'genre': 'Anime, Action, Drama', 'description': 'After his hometown is destroyed and his mother is killed, young Eren Jaeger vows to cleanse the earth of the giant humanoid Titans.', 'tmdb_id': 1429, 'rating': 8.7, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/hTP1DtLGFamjfu8WqjnuQdP1n4i.jpg'},
    {'title': 'Demon Slayer: Kimetsu no Yaiba', 'year': 2019, 'genre': 'Anime, Action, Fantasy', 'description': 'It is the Taisho Period in Japan. Tanjiro, a kindhearted boy who sells charcoal for a living, finds his family slaughtered by a demon.', 'tmdb_id': 85937, 'rating': 8.7, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/xUfRZu2mi8jH6SzQEJGP6tjBuYj.jpg'},
    {'title': 'Death Note', 'year': 2006, 'genre': 'Anime, Mystery, Thriller', 'description': 'Light Yagami is an ace student with great prospects—and he’s bored out of his mind. Until he finds the Death Note.', 'tmdb_id': 13916, 'rating': 8.6, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/tCZFfYTIwrR7n94J6G14Y4hAFU6.jpg'},
    {'title': 'Jujutsu Kaisen', 'year': 2020, 'genre': 'Anime, Action, Fantasy', 'description': 'Yuji Itadori is a boy with tremendous physical strength, though he lives a completely ordinary high school life.', 'tmdb_id': 95479, 'rating': 8.6, 'media_type': 'anime', 'poster_url': 'https://image.tmdb.org/t/p/w500/hFWP5HkbVEe40hrXgtCeQxoccHE.jpg'},
]

ANIME_MOVIES_SEED = [
    {'title': 'Spirited Away', 'year': 2001, 'genre': 'Anime, Movie, Fantasy', 'description': 'A young girl, Chihiro, becomes trapped in a strange new world of spirits. When her parents undergo a mysterious transformation, she must call upon the courage she never knew she had.', 'tmdb_id': 129, 'rating': 8.5, 'media_type': 'movie', 'poster_url': 'https://image.tmdb.org/t/p/w500/39wmItIWsg5sZMyRUHLkWBcuVCM.jpg'},
    {'title': 'Your Name.', 'year': 2016, 'genre': 'Anime, Movie, Romance, Drama', 'description': 'High schoolers Mitsuha and Taki are complete strangers living separate lives. But one night, they suddenly switch places.', 'tmdb_id': 372058, 'rating': 8.5, 'media_type': 'movie', 'poster_url': 'https://image.tmdb.org/t/p/w500/q719jXXEzOoYaps6babgKnONONX.jpg'},
    {'title': 'Suzume', 'year': 2022, 'genre': 'Anime, Movie, Adventure, Fantasy', 'description': 'Suzume, 17, lost her mother as a little girl. On her way to school, she meets a mysterious young man who sets her on a journey across Japan closing mystical doors.', 'tmdb_id': 916224, 'rating': 7.9, 'media_type': 'movie', 'poster_url': 'https://image.tmdb.org/t/p/w500/vIeu8WysZrTSFb2uhPViKjX9EcC.jpg'},
]


def ensure_schema():
    """Safely ensure tables, columns, and initial Movie/Anime seed records exist."""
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
            wl_cols = [row[1] for row in db.session.execute(text("PRAGMA table_info(watchlist)")).fetchall()]
            if 'status' not in wl_cols:
                db.session.execute(text("ALTER TABLE watchlist ADD COLUMN status VARCHAR(20) DEFAULT 'plan_to_watch'"))
            if 'watched_episodes' not in wl_cols:
                db.session.execute(text("ALTER TABLE watchlist ADD COLUMN watched_episodes INTEGER DEFAULT 0"))
            if 'user_score' not in wl_cols:
                db.session.execute(text("ALTER TABLE watchlist ADD COLUMN user_score INTEGER"))
            if 'notes' not in wl_cols:
                db.session.execute(text("ALTER TABLE watchlist ADD COLUMN notes VARCHAR(240)"))
            if 'updated_at' not in wl_cols:
                db.session.execute(text("ALTER TABLE watchlist ADD COLUMN updated_at DATETIME"))
            db.session.commit()
        elif db.engine.dialect.name == 'postgresql':
            db.session.execute(text('ALTER TABLE "user" ALTER COLUMN password_hash TYPE VARCHAR(256)'))
            db.session.execute(text('ALTER TABLE movie ADD COLUMN IF NOT EXISTS download_url VARCHAR(500)'))
            db.session.execute(text("ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'plan_to_watch'"))
            db.session.execute(text("ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS watched_episodes INTEGER DEFAULT 0"))
            db.session.execute(text("ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS user_score INTEGER"))
            db.session.execute(text("ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS notes VARCHAR(240)"))
            db.session.execute(text("ALTER TABLE watchlist ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP"))
            db.session.commit()

        if Movie.query.count() == 0:
            for item in MOVIES_SEED:
                db.session.add(Movie(**item))
            db.session.commit()

        if Movie.query.filter_by(media_type='anime').count() == 0:
            for item in ANIME_SERIES_SEED:
                if not Movie.query.filter_by(tmdb_id=item['tmdb_id']).first():
                    db.session.add(Movie(**item))
            db.session.commit()

        added_am = False
        for item in ANIME_MOVIES_SEED:
            if not Movie.query.filter_by(tmdb_id=item['tmdb_id']).first():
                db.session.add(Movie(**item))
                added_am = True
        if added_am:
            db.session.commit()
    except Exception:
        db.session.rollback()


def create_admin_user():
    admin_username = os.getenv('ADMIN_USERNAME')
    admin_password = os.getenv('ADMIN_PASSWORD')
    admin_email = os.getenv('ADMIN_EMAIL')

    if not all([admin_username, admin_password, admin_email]):
        print(
            "WARNING: Admin user not created. Please set ADMIN_USERNAME, "
            "ADMIN_PASSWORD, and ADMIN_EMAIL environment variables."
        )
        return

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
