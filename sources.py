"""Every call to an outside service lives here. The TMDB key never reaches the browser."""
import os
import threading
import time
from urllib.parse import urlencode

import requests

TMDB = os.getenv("TMDB_BASE", "https://api.themoviedb.org/3")
IMAGES = os.getenv("TMDB_IMAGE_BASE", "https://image.tmdb.org/t/p")
WIKIDATA = os.getenv("WIKIDATA_BASE", "https://www.wikidata.org/w/api.php")
OPENLIB = os.getenv("OPENLIB_BASE", "https://openlibrary.org")

TTL = 3600  # seconds (TMDB's terms cap caching at six months)
_cache, _lock = {}, threading.Lock()


class UpstreamError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


class SetupError(Exception):
    pass


def _agent():
    return {"User-Agent": f"Chitrakatha/0.2 ({os.getenv('CONTACT', 'no-contact-set')})"}


def get_json(url, params=None, headers=None):
    key = url + "?" + urlencode(sorted((params or {}).items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        res = requests.get(url, params=params, headers={**_agent(), **(headers or {})}, timeout=10)
        res.raise_for_status()
        data = res.json()
    except requests.HTTPError as err:
        # Never put the URL in the message: it can contain the API key.
        raise UpstreamError(f"upstream answered {err.response.status_code}", err.response.status_code) from None
    except (requests.RequestException, ValueError) as err:
        raise UpstreamError(f"upstream unreachable ({type(err).__name__})") from None
    with _lock:
        if len(_cache) >= 2000:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (time.time(), data)
    return data


def has_key():
    return os.getenv("TMDB_API_KEY", "").strip() not in ("", "paste_your_key_here")


def tmdb(path, **params):
    if not has_key():
        raise SetupError("TMDB key missing. Copy .env.example to .env, add your key, and restart.")
    key = os.environ["TMDB_API_KEY"].strip()
    params = {k: v for k, v in params.items() if v not in (None, "")}
    headers = {}
    if key.startswith("eyJ"):  # v4 read access token
        headers["Authorization"] = f"Bearer {key}"
    else:                      # v3 API key
        params["api_key"] = key
    return get_json(TMDB + path, params, headers)


def wikidata(**params):
    return get_json(WIKIDATA, {"format": "json", **params})


def open_library(query):
    return get_json(OPENLIB + "/search.json", {
        "q": query, "limit": 5, "fields": "title,author_name,first_publish_year,subject"})


def poster(size, name):
    try:
        res = requests.get(f"{IMAGES}/{size}/{name}", headers=_agent(), timeout=10)
        res.raise_for_status()
    except requests.RequestException:
        raise UpstreamError("poster unavailable", 404) from None
    return res.content, res.headers.get("Content-Type", "image/jpeg")
