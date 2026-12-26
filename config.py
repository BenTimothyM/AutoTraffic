"""
AutoTraffic - config.py
Description : Central constants, defaults, exit codes, and curated header pools.
Version     : 1.0.0
Author      : Ben Timothy
GitHub      : https://github.com/BenTimothyM
Portfolio   : http://nneb.is-a.dev/
License     : MIT
"""

APP_NAME = "AutoTraffic"
APP_VERSION = "1.0.0"
APP_TAGLINE = "HTTP Load Testing & Synthetic Traffic Simulator"
APP_AUTHOR = "Ben Timothy"
APP_GITHUB = "https://github.com/BenTimothyM"
APP_PORTFOLIO = "http://nneb.is-a.dev/"
APP_LICENSE = "MIT"
APP_NOTICE = "Authorized testing & benchmarking only."

# Exit codes
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130

# Defaults and operational limits
DEFAULT_REQUESTS = 20
DEFAULT_THREADS = 3
MAX_RECOMMENDED_THREADS = 50
DEFAULT_DELAY = "1-3"
DEFAULT_METHOD = "GET"
SUPPORTED_METHODS = ("GET", "HEAD")
DEFAULT_TIMEOUT = 10.0
DEFAULT_RETRIES = 0
MAX_RETRIES = 5
DEFAULT_USER_AGENT = "random"
DEFAULT_REFERER = "random"
SUPPORTED_FORMATS = ("txt", "json")

RETRYABLE_STATUS_CODES = frozenset({502, 503, 504})
RETRY_BACKOFF_BASE_SECONDS = 0.5
RETRY_BACKOFF_MAX_SECONDS = 4.0
STREAM_CHUNK_SIZE = 16384

USER_AGENTS: tuple[str, ...] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.7; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.6778.104 Mobile Safari/537.36",
)

REFERERS: tuple[str, ...] = (
    "https://www.google.com/",
    "https://www.bing.com/",
    "https://duckduckgo.com/",
    "https://search.yahoo.com/",
    "https://www.linkedin.com/",
    "https://github.com/",
    "https://news.ycombinator.com/",
)
