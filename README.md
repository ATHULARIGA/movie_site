# CineStream TV

An Apple TV-styled movie, TV series, and Japanese **KAGE** anime streaming web application built with **Flask**, **SQLAlchemy**, **Supabase Postgres**, **TMDB API**, **Anime.js**, and **Vercel**.

## Live Site
- Production URL: **https://movie-site-gamma-two.vercel.app/**

## Project Structure
```text
CineStreamHub/
├── app.py                  # Thin Flask entrypoint (Vercel target & re-exports)
├── config.py               # Environment config & Postgres URL normalization
├── extensions.py           # Shared db, csrf, and login_manager instances
├── models.py               # SQLAlchemy models (User, Movie, Watchlist, FriendCircle, ...)
├── forms.py                # WTForms (Login, Register, Movie, Search)
├── services/
│   ├── tmdb.py             # TMDB search, details, extras & episode range mapping
│   └── seed.py             # Schema guard, admin bootstrap & catalog seeds
├── routes/
│   ├── movies.py           # Movies/TV home, live search, detail, downloads, watchlist
│   ├── anime.py            # Dedicated KAGE Anime home (/anime & /?mode=anime)
│   ├── auth.py             # Login, Register, Google OAuth 2.0, Profile
│   ├── circles.py          # Friend Circles & shared watchlists
│   └── admin.py            # Admin studio, CRUD, review moderation, TMDB sync
├── templates/
│   ├── base.html           # Shared shell, glass nav, Anime.js reactive engine
│   ├── movies/home.html    # Apple TV+ obsidian Movies & TV home
│   ├── anime/home.html     # Japanese KAGE Anime home
│   ├── circles/            # Friend Circles templates
│   ├── auth/               # Login & Register templates
│   ├── admin/              # Admin dashboard & forms
│   └── movie_detail.html   # Player, servers, trailer, cast, 100-ep picker
└── static/anime/           # Bespoke KAGE Kyoto shrine & maple garden artwork
```

## Features
- **Separated Experiences**: Pure Apple TV+ obsidian canvas for **CineStream TV** (`/`) and Japanese night-shrine **KAGE** editorial experience for **Anime** (`/anime`).
- **Discovery & Search**: Global live search (`/api/search` combining local DB + TMDB multi-search with on-demand import), genre & decade filters, and sort options (`Newest`, `Top Rated`, `A–Z`).
- **Personalization**: **My List** (with shareable `/list/<username>` URL), **Continue Watching**, **Because You Watched...**, **Friend Circles**, 1–5 star ratings & reviews, and **Profile** stats.
- **Streaming**: Movie, TV series, and Anime episode support with **100-episode range picker** (`1-100`, `101-200`, ...), **Server 1–4** switcher, **Lights Off** theater mode, **Watch Trailer**, and **Download** modal.
- **Auth & Admin**: Local accounts + optional **Google Sign-In (OAuth 2.0)**, Admin CRUD, review moderation, and paginated TMDB one-click sync for Popular Movies, Top Rated, TV Shows, and Anime.
- **PWA Ready**: Includes `/manifest.json` and SVG `tv` favicon.

## Local Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# create .env with SESSION_SECRET (and optional TMDB_API_KEY)
flask --app app run --host 127.0.0.1 --port 5001 --debug
```

## Environment Variables
| Variable | Required | Description |
| --- | --- | --- |
| `SESSION_SECRET` | Yes | Secret key for Flask sessions & CSRF |
| `POSTGRES_URL` / `DATABASE_URL` | On Vercel | Supabase/Postgres connection string (defaults to local SQLite) |
| `TMDB_API_KEY` | Optional | Enables TMDB search, import, and one-click catalog sync |
| `ADMIN_USERNAME` | Optional | Auto-creates admin user on startup |
| `ADMIN_EMAIL` | Optional | Admin email address |
| `ADMIN_PASSWORD` | Optional | Admin password |
| `GOOGLE_CLIENT_ID` | Optional | Enables Google Sign-In (OAuth 2.0) |
| `GOOGLE_CLIENT_SECRET` | Optional | Google OAuth client secret |
