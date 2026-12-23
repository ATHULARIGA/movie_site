# CineStream TV

An Apple TV-styled movie and TV streaming web application built with **Flask**, **SQLAlchemy**, **Supabase Postgres**, **TMDB API**, and **Vercel**.

## Live Site
- Production URL: **https://movie-site-gamma-two.vercel.app/**

## Features
- **Apple TV Dark-Glass UI**: Sticky frosted-glass navbar, auto-rotating hero banner carousel, horizontal genre carousels, and ambient color glow behind the player.
- **Discovery & Search**: Live search dropdown (`/api/search`), genre & decade filter chips, mood filters, sort options (`Newest`, `Top Rated`, `A–Z`), and **Surprise Me** (`/surprise`).
- **Personalization**: **My List** (with shareable `/list/<username>` URL), **Continue Watching**, **Because You Watched...** row, 1–5 star ratings & reviews, and user **Profile** with watch stats and password change.
- **Streaming**: Movie & TV show support (`media_type` + season/episode picker), **Server 1 / Server 2** switcher, **Lights Off** theater mode, and **Watch Trailer**.
- **Admin Dashboard**: Full CRUD (add/edit/delete titles), review moderation, TMDB search & import, and one-click sync for **Popular Movies**, **Top Rated**, and **Popular TV Shows**.
- **Keyboard Shortcuts**: `/` search · `R` Surprise Me · `L` Lights Off · `Esc` close overlay/search.
- **PWA Ready**: Includes `/manifest.json` and SVG `tv` favicon.

## Local Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # or create .env with SESSION_SECRET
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
