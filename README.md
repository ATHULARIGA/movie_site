# CineStream TV

A modern, dual-experience streaming discovery platform built with **Flask**, **SQLAlchemy**, **Supabase Postgres**, **TMDB API**, **AniList GraphQL API**, **Jikan API**, **Anime.js**, and **Vercel**.

- **Production URL:** https://movie-site-gamma-two.vercel.app/
- **Repository:** https://github.com/ATHULARIGA/movie_site

---

## Dual Experiences

CineStream TV separates **Movies / TV Series** and **Anime** cleanly across backend routes, templates, navigation, and design systems with zero cross-bleed:

| Mode | URL | Aesthetic | Key Layouts |
| --- | --- | --- | --- |
| **CineStream TV** | `/` | Apple TV+ obsidian (`#000000`, `#1C1C1E`, frosted glass, white pills) | Auto-rotating hero carousel, 16:9 rails, Top 10 numbered rail, Cineby-style TV series page with muted auto-playing trailer hero & dedicated `/watch/<id>` player |
| **Anime** | `/anime` | Japanese night-shrine **KAGE** (`#060509`, crimson `#e63946`, warm gold `#f4c97a`, `Noto Serif JP` typography) | Kyoto shrine Chapter 00–04 editorial showcase, live AniList **Top Trending** (`DAY / WEEK / MONTH`) sidebar, 3-column Anime watch page, 100-episode chamfered tile grid with amber filler highlights |

---

## Project Structure

```text
CineStreamHub/
├── app.py                        # Thin Flask entrypoint (Vercel target & model re-exports)
├── config.py                     # Env config & Supabase Postgres URL normalization
├── extensions.py                 # Shared db, csrf, and login_manager instances
├── models.py                     # SQLAlchemy models (User, Movie, Watchlist, WatchHistory, Review, FriendCircle, CircleMember)
├── forms.py                      # WTForms (Login, Register, Movie, Search)
├── setup_db.py                   # Standalone DB initialization & admin bootstrap script
├── vercel.json                   # Vercel Python serverless routing config
├── pyproject.toml                # Python dependencies (used by Vercel uv build)
├── requirements.txt              # Pip dependencies for local development
├── services/
│   ├── tmdb.py                   # TMDB multi-search, season-suffix stripping, animated/JP scoring, extras & cumulative ep mapping
│   ├── anilist.py                # Public AniList GraphQL client (IDs, flat ep count, trending, cover/banner, TTL cache)
│   └── seed.py                   # Schema guard, admin user bootstrap & starter catalog seeds
├── routes/
│   ├── movies.py                 # /, /api/search, /tmdb/<kind>/<id>, /movie/<id>, /watch/<id>, downloads, watchlist, reviews, /search
│   ├── anime.py                  # /anime, /anime/open/<anilist_id>, /api/anime/trending, /api/anime/fillers/<mal_id>/<page>
│   ├── auth.py                   # /login, /login/google, /login/google/callback, /register, /logout, /profile
│   ├── circles.py                # Friend Circles CRUD, invite codes, Watch Together overlap & member watchlists
│   └── admin.py                  # Admin Studio CRUD, review moderation, TMDB search/import & paginated one-click sync
├── templates/
│   ├── base.html                 # Shared shell, frosted glass nav, mode switch, live search & Anime.js engine
│   ├── movies/
│   │   ├── home.html             # Apple TV+ Movies & TV home
│   │   ├── series_watch.html     # Cineby-style TV series page (trailer hero, episode rows, portrait cast, overlay similar)
│   │   └── player.html           # Dedicated fullscreen /watch/<id> player
│   ├── anime/
│   │   ├── home.html             # KAGE Anime home + live AniList Top Trending sidebar
│   │   └── watch.html            # 3-column Anime watch page (AniFlow player, 100-ep chamfered grid, filler highlights)
│   ├── circles/                  # Friend Circles templates
│   ├── auth/                     # Login & Register templates
│   ├── admin/                    # Admin dashboard & title forms
│   ├── movie_detail.html         # Feature film detail & player page
│   ├── search_results.html       # Full search & filter results
│   ├── watchlist.html            # Personal & shareable /list/<username> page
│   ├── profile.html              # User stats & account settings
│   └── error.html                # Custom 404 / 500 error pages
└── static/anime/                 # Bespoke KAGE Kyoto night shrine & maple garden artwork
```

---

## Features

### Discovery & Catalog
- **Global Live Search (`/api/search`)** combining local catalog matches with live TMDB `/search/multi` results and on-demand auto-import (`/tmdb/<kind>/<tmdb_id>`).
- **Mode-Scoped Filtering:** Separate `Movies` / `TV Series` and `Anime Films` / `Anime Series` views, genre rail, decade/mood filters, and sorting (`Newest`, `Top Rated`, `A–Z`).
- **Live AniList Top Trending:** `DAY` (`TRENDING_DESC`), `WEEK` (`POPULARITY_DESC`, releasing), and `MONTH` (`SCORE_DESC`) sidebar on `/anime`. Clicking any title auto-imports it via `/anime/open/<anilist_id>` and opens its watch page directly.
- **Smart TMDB Matching:** Strips suffixes (`Season 2`, `2nd Season`, `Part 2`, `Final Season`, `Cour 2`) and ranks **Animation (`genre_id=16`) + `JP` origin** first to prevent live-action remakes from hijacking anime lookups.

### Streaming & Episode Experience
- **TV Series (Cineby-style):** Full-bleed widescreen TMDB backdrop + muted auto-playing YouTube trailer hero, TMDB title logo PNG, inline metadata, vertical portrait cast, overlay similar poster rail, horizontal episode rows with season dropdown and live title/synopsis search, and a dedicated fullscreen `/watch/<id>` route.
- **Anime (3-Column Theater Layout):**
  - Left sidebar: AniList CDN artwork, episode/status/MAL badges, metadata table (`Premiered`, `Country`, `Format`, `Genres`, `Duration`, `Score`, `Studios`, `AniList #ID`), watchlist/trailer/download/share actions, and rating widget.
  - Center column: **AniFlow** default 1080p HLS player (`ani` & `mal` IDs), **Server 3 (`vidlink.pro`)** & **Server 4 (`vidsrc.me`)** TMDB fallbacks, `SUB / DUB` preference toggle, `Lights Off` theater mode, and **8-second automatic failover** from hung `HD-1` → `Server 3`.
  - Right sidebar: Sticky **10-column chamfered episode grid** with live count badge, `1–100` range dropdown (auto-populates as new episodes air on AniList), episode jump/search, and **amber filler highlights** (live Jikan API with 24h cache + built-in fallback for *One Piece* and *Naruto*).
- **Download Modal:** Supports admin-configured direct `download_url` (validated HTTP/HTTPS), downloadable `.txt` info card (`/movie/<id>/download_info`), and poster artwork link.

### Social, Auth & Admin
- **Google Sign-In (OAuth 2.0):** CSRF `state` verification, verified-email check, `ProxyFix` HTTPS callback handling, and automatic unique username generation.
- **Friend Circles:** Create private groups, share invite codes, browse each member's watchlist, and surface **Watch Together** overlapping picks.
- **My List & Personalization:** Personal watchlist with shareable `/list/<username>` link, **Continue Watching**, **Because You Watched…**, 1–5 star ratings & reviews, and user **Profile**.
- **Admin Studio (`/admin`):** Full title CRUD, review moderation, TMDB multi-search import (Movies, TV, and auto-tagged JP Anime), and paginated one-click sync (`Popular`, `Top Rated`, `TV Shows`, `Anime`).

### UI & Motion Engine
- Powered by **Anime.js `3.2.2`**: sliding `CineStream TV | Anime` mode pill, scroll progress hairline, staggered scroll reveals, magnetic spring buttons, 3D poster tilt + specular glare, ambient player glow, and subtle drifting sakura petals in Anime mode.
- PWA-ready with `/manifest.json` and inline SVG favicon.

---

## Key Routes & API Endpoints

| Route | Method | Description |
| --- | --- | --- |
| `/` | `GET` | CineStream TV (Movies & TV Series) home (`?type=movie\|tv`, `?genre=`, `?decade=`, `?sort=`) |
| `/anime` | `GET` | KAGE Anime home (`?type=movie\|tv`, `?genre=`, `?decade=`, `?sort=`) |
| `/anime/open/<anilist_id>` | `GET` | Auto-import AniList anime (with smart TMDB ID lookup) and open watch page |
| `/api/anime/trending` | `GET` | Top 10 AniList trending anime (`?period=day\|week\|month`) |
| `/api/anime/fillers/<mal_id>/<page>` | `GET` | Filler & recap episode numbers for a 100-episode page (Jikan + fallback) |
| `/api/search` | `GET` | Combined local + TMDB multi-search JSON (`?q=`) |
| `/tmdb/<kind>/<tmdb_id>` | `GET` | Auto-import TMDB movie or TV show and redirect to detail page |
| `/movie/<id>` | `GET` | Renders `anime/watch.html` (Anime), `movies/series_watch.html` (TV), or `movie_detail.html` (Movie) |
| `/watch/<id>` | `GET` | Dedicated fullscreen player (`?season=S&episode=E`) |
| `/movie/<id>/download` | `GET` | Redirects to configured safe `download_url` |
| `/movie/<id>/download_info` | `GET` | Downloads a formatted `.txt` title info card |
| `/circles`, `/circles/<id>` | `GET` | Friend Circles dashboard, invite codes, and shared watchlists |
| `/login/google`, `/login/google/callback` | `GET` | Google OAuth 2.0 sign-in flow |
| `/admin`, `/admin/add_movie`, `/admin/edit_movie/<id>` | `GET/POST` | Admin Studio management routes |
| `/admin/fetch_tmdb`, `/admin/add_from_tmdb`, `/admin/sync_tmdb_popular` | `POST` | Admin TMDB import & paginated catalog sync |

---

## Tech Stack

- **Backend:** Python, Flask, Flask-SQLAlchemy, Flask-Login, Flask-WTF (CSRF), Werkzeug
- **Database:** Supabase Postgres (production via `psycopg2-binary`), SQLite (local fallback)
- **APIs:** TMDB v3 API, AniList GraphQL API, Jikan v4 (MyAnimeList) API, Google OAuth 2.0
- **Frontend:** Jinja2 templates, CSS variables / glassmorphism, `Noto Serif JP` (Google Fonts), Anime.js `3.2.2`
- **Hosting:** Vercel Python Serverless Functions (auto-deploy on push to `main`)

---

## Local Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the project root:

```env
SESSION_SECRET=replace-with-a-random-secret
TMDB_API_KEY=your-tmdb-api-key
# Optional local admin bootstrap
ADMIN_USERNAME=admin
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=your-strong-password
# Optional Google Sign-In
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret
```

Run the development server (port `5001` avoids macOS AirPlay Receiver on `5000`):

```bash
flask --app app run --host 127.0.0.1 --port 5001 --debug
```

---

## Environment Variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `SESSION_SECRET` | **Yes** | Flask session signing & CSRF protection |
| `POSTGRES_URL` / `DATABASE_URL` | On Vercel | Supabase/Postgres connection string (`config.py` normalizes `postgres://` → `postgresql+psycopg2://` and strips `?supa=`) |
| `TMDB_API_KEY` | Optional | Enables TMDB search, auto-import, trailers, cast, logos, episodes & one-click sync |
| `ADMIN_USERNAME` | Optional | Auto-creates an admin account on startup |
| `ADMIN_EMAIL` | Optional | Admin email address |
| `ADMIN_PASSWORD` | Optional | Admin password |
| `GOOGLE_CLIENT_ID` | Optional | Google OAuth 2.0 Client ID |
| `GOOGLE_CLIENT_SECRET` | Optional | Google OAuth 2.0 Client Secret |

---

## Deployment Notes (Vercel + Supabase + Google OAuth)

1. **Database:** Vercel's Supabase integration provides `POSTGRES_URL`. `config.py` automatically converts the scheme to `postgresql+psycopg2://` and strips unsupported `supa` query parameters.
2. **Schema & Admin Bootstrap:** `ensure_schema()` and `create_admin_user()` execute at module import time in `app.py` so serverless cold starts stay ready without manual migration steps.
3. **Google OAuth Redirect URI:** In **Google Cloud Console → Credentials → OAuth 2.0 Client**, add:
   - Authorized JavaScript origin: `https://movie-site-gamma-two.vercel.app`
   - Authorized redirect URI: `https://movie-site-gamma-two.vercel.app/login/google/callback`
   - Redeploy on Vercel after adding or updating environment variables so new values take effect.
4. **Third-Party Embed Availability:** Playback streams are served by external embed hosts (`api.aniflow.cc`, `vidlink.pro`, `vidsrc.me`). Individual episode availability is controlled by those providers.
