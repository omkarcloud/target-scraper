"""Configuration for the Target Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

Target answers your own connection, so no proxy is needed.

    PORT           port the API listens on (default 8000)
    TARGET_PROXY   optional proxy URL for every request, e.g. http://user:pass@host:port
                   (default: none, requests go out from your own connection)
    CACHE          0 fetches anew on every call (default 1: an answer is kept in memory for
                   a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

TARGET_PROXY = os.environ.get("TARGET_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
TARGET_BLOCK_COOLDOWN = 900
TARGET_EXIT = TARGET_PROXY      # the exit every session leaves through: your proxy, or direct
TARGET_FALLBACK_EXIT = None
TARGET_SEE_PRICE_IN_CART_PRICES = False
TARGET_SELLER_CONTACT = True
TARGET_STOCK_UNITS = True

# The public keys target.com's own pages carry in their config (window.__CONFIG__,
# read 2026-12-03). They are Target's, not yours: every visitor's browser sends them.
# If Target ever changes one, every call of that service answers HTTP 401 "Invalid Key":
# read the new value from the page source of https://www.target.com and put it here.
TARGET_API_KEY = "9f36aeafbe60771e321a7cc95a78140772ab3e96"       # products, search, stock, stores, suggestions, sellers
TARGET_REVIEWS_KEY = "c6b68aaef0eac4df4931aae70500b7056531cb37"   # reviews and questions
