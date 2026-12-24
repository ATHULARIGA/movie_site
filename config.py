import os
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from dotenv import load_dotenv

load_dotenv()


def _normalize_database_url(raw_url: str) -> str:
    if raw_url.startswith('postgres://'):
        raw_url = raw_url.replace('postgres://', 'postgresql+psycopg2://', 1)
    elif raw_url.startswith('postgresql://'):
        raw_url = raw_url.replace('postgresql://', 'postgresql+psycopg2://', 1)
    if raw_url.startswith('postgresql+psycopg2://'):
        parsed = urlparse(raw_url)
        qs = parse_qs(parsed.query)
        qs.pop('supa', None)
        raw_url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))
    return raw_url


class Config:
    SECRET_KEY = os.getenv('SESSION_SECRET')
    if not SECRET_KEY:
        raise ValueError(
            'SESSION_SECRET environment variable is required for security. '
            'Please set it to a strong, random value.'
        )
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.getenv('DATABASE_URL') or os.getenv('POSTGRES_URL') or 'sqlite:///movies.db'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
