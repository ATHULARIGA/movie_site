# Movie Streaming Website

## Overview
A Flask-based movie streaming web application that allows users to browse, search, and watch movies. Features user authentication, admin panel for movie management, TMDB API integration for automatic movie data fetching, and Vidsrc.to embeds for streaming.

## Current State
✅ **Completed Features:**
- User registration and login system with Flask-Login
- Admin authentication with environment-based credentials
- SQLite database with SQLAlchemy ORM (users and movies tables)
- Movie catalog with pagination and search functionality
- TMDB API integration for automatic movie data import
- Admin panel for manual movie addition and TMDB search
- Responsive HTML templates with clean CSS design
- Movie streaming via Vidsrc.to embeds (requires TMDB ID)
- Security hardening (no hardcoded credentials, required env vars)

## Recent Changes (September 15, 2025)
- Implemented complete Flask application structure
- Added Flask authentication integration
- Created SQLAlchemy models for User and Movie entities
- Built responsive web templates with Jinja2
- Integrated TMDB API for movie data fetching
- Implemented Vidsrc.to streaming functionality
- Enhanced security by requiring environment variables for admin credentials
- Fixed streaming bug for manually added movies without TMDB IDs

## Project Architecture
```
├── app.py                 # Main Flask application
├── setup_db.py          # Database initialization script
├── templates/
│   ├── base.html         # Base template with navigation
│   ├── index.html        # Home page with movie grid
│   ├── movie_detail.html # Movie detail and streaming page
│   ├── search_results.html # Search results page
│   ├── auth/
│   │   ├── login.html    # User login form
│   │   └── register.html # User registration form
│   └── admin/
│       ├── dashboard.html # Admin panel
│       └── add_movie.html # Manual movie addition form
└── movies.db            # SQLite database (auto-created)
```

## Environment Variables Required
- `SESSION_SECRET`: Flask session secret key
- `TMDB_API_KEY`: The Movie Database API key
- `ADMIN_USERNAME`: Admin login username
- `ADMIN_PASSWORD`: Admin login password  
- `ADMIN_EMAIL`: Admin email address

## User Preferences
- Clean, responsive design prioritized
- Security-first approach with no hardcoded credentials
- Production-ready configuration
- Comprehensive movie management features

## Technology Stack
- **Backend**: Flask, SQLAlchemy, SQLite
- **Frontend**: HTML, CSS, Jinja2 templates
- **APIs**: TMDB API, Vidsrc.to embeds
- **Authentication**: Flask-Login with password hashing