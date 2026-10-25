#config.py
import os
from urllib.parse import quote
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Telegram Bot settings
TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')

# Spotify API settings
SPOTIFY_CLIENT_ID = os.getenv('SPOTIFY_CLIENT_ID')
SPOTIFY_CLIENT_SECRET = os.getenv('SPOTIFY_CLIENT_SECRET')
SPOTIFY_REDIRECT_URI = os.getenv('SPOTIFY_REDIRECT_URI')
# Refresh token for the bot's own Spotify account; print one with scripts/spotify_auth.py
SPOTIFY_REFRESH_TOKEN = os.getenv('SPOTIFY_REFRESH_TOKEN')

# Add authentication scope
SPOTIFY_SCOPE = 'playlist-modify-public playlist-modify-private user-read-private'

# Spotify credentials are checked where a Spotify client is built, not at import,
# so code that only needs the DB settings (Alembic, the gateway, tests) can import config.
# Callers name any settings they need beyond the client ID and secret.
def require_spotify_credentials(*extra):
    missing = [name for name in ('SPOTIFY_CLIENT_ID', 'SPOTIFY_CLIENT_SECRET', *extra) if not globals()[name]]
    if missing:
        raise ValueError(f"Missing required Spotify credentials: {', '.join(missing)}")

# Database settings (DB_* is the only supported scheme)
DB_HOST = os.getenv('DB_HOST')
DB_PORT = os.getenv('DB_PORT', '3306')
DB_NAME = os.getenv('DB_NAME')
DB_USER = os.getenv('DB_USER')
DB_PASSWORD = os.getenv('DB_PASSWORD')
SERVER_PORT = int(os.getenv('SERVER_PORT', 8000))

_missing_db_vars = [name for name in ('DB_HOST', 'DB_NAME', 'DB_USER', 'DB_PASSWORD') if not os.getenv(name)]
if _missing_db_vars:
    raise ValueError(f"Missing required database settings: {', '.join(_missing_db_vars)}")

# SQLAlchemy database URL shared by the bot, the gateway and Alembic
DATABASE_URL = (
    f"mysql+pymysql://{quote(DB_USER, safe='')}:{quote(DB_PASSWORD, safe='')}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# Other configuration settings
DEBUG = os.getenv('DEBUG', 'False').lower() in ('true', '1', 't')