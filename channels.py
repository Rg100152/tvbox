"""channels.py - Playlist engine for tvbox.

Fetches public, legal free-to-air M3U playlists, de-duplicates them, caches
them locally for instant startup and keeps built-in Prasar Bharati fallbacks.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(BASE_DIR, "channels_cache.json")
CUSTOM_FILE = os.path.join(BASE_DIR, "custom_playlists.json")
USER_DATA_FILE = os.path.join(BASE_DIR, "user_data.json")

PLAYLIST_URLS = (
    "https://iptv-org.github.io/iptv/countries/in.m3u",
    "https://iptv-org.github.io/iptv/languages/hin.m3u",
    "https://iptv-org.github.io/iptv/languages/eng.m3u",
)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 tvbox/1.0"
)

CATEGORIES = [
    "All",
    "★ Favorites",
    "🕒 Recent",
    "News",
    "Entertainment",
    "Movies",
    "Music",
    "Sports",
    "Kids",
    "Documentary",
    "Devotional",
    "Other",
]

CATEGORY_KEYWORDS = (
    ("News", ("news", "now", "info", "politics", "business")),
    ("Sports", ("sport", "cricket", "football", "tennis")),
    ("Movies", ("movie", "film", "cinema")),
    ("Music", ("music", "radio", "audio")),
    ("Kids", ("kids", "children", "cartoon", "anime", "baby")),
    ("Documentary", ("documentary", "docu", "nature", "science", "education", "culture")),
    ("Devotional", ("devotional", "religious", "spiritual", "temple", "bhakti")),
    ("Entertainment", ("entertainment", "general", "drama", "comedy", "lifestyle", "variety")),
)

# Official Prasar Bharati / DD Free-to-Air streams used when offline or as a
# guaranteed first page of channels. Sources: iptv-org public India playlist.
FALLBACK_CHANNELS = (
    ("DD National", "Entertainment", "https://fta.ektv.in/live/15/master.m3u8"),
    ("DD News", "News", "https://mumbai-edge.smartplaytv.in/DDNews/index.m3u8"),
    ("DD Sports", "Sports", "https://d3qs3d2rkhfqrt.cloudfront.net/out/v1/b17adfe543354fdd8d189b110617cddd/index.m3u8"),
    ("DD India", "News", "https://fta.ektv.in/live/119/119_0.m3u8"),
    ("DD Bharati", "Documentary", "https://cdn.pishow.tv/ott/live/10/master.m3u8"),
    ("DD Kisan", "Documentary", "https://mumbai-edge.smartplaytv.in/DDKisan/index.m3u8"),
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _uid(url: str) -> str:
    """Stable short id derived from the stream URL (keeps favourites valid)."""
    return hashlib.md5(url.encode("utf-8", "ignore")).hexdigest()[:12]


def _read_json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return default


def _write_json(path: str, payload: Any) -> bool:
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def normalise_group(group: str) -> str:
    """Map an M3U group-title onto one of the UI categories."""
    text = (group or "").lower()
    for category, keywords in CATEGORY_KEYWORDS:
        for word in keywords:
            if word in text:
                return category
    return "Other"


def clean_name(name: str) -> str:
    """Remove trailing technical resolution tags such as (1080p)."""
    name = (name or "Unknown channel").strip()
    name = re.sub(r"\s*\((?:\d{3,4}[pi]|HD|SD)\)\s*$", "", name, flags=re.IGNORECASE)
    return name.strip() or "Unknown channel"


def _attribute(info: str, key: str) -> str:
    match = re.search(r'%s="([^"]*)"' % re.escape(key), info)
    return match.group(1).strip() if match else ""


def make_channel(name: str, url: str, group: str = "Entertainment", logo: str = "") -> Dict[str, Any]:
    url = (url or "").strip()
    return {
        "id": _uid(url),
        "name": clean_name(name),
        "group": normalise_group(group),
        "url": url,
        "logo": logo,
        "number": 0,
    }


def fallback_channels() -> List[Dict[str, Any]]:
    return [make_channel(name, url, group) for name, group, url in FALLBACK_CHANNELS]


# --------------------------------------------------------------------------- #
# M3U parsing
# --------------------------------------------------------------------------- #
def parse_m3u(text: str) -> List[Dict[str, Any]]:
    """Parse EXTINF-tagged M3U/M3U8 text into channel dictionaries."""
    channels: List[Dict[str, Any]] = []
    pending: Optional[Dict[str, Any]] = None

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF:"):
            info = line[len("#EXTINF:"):]
            name = info.split(",", 1)[1].strip() if "," in info else info.strip()
            pending = {
                "name": clean_name(name),
                "group": normalise_group(_attribute(info, "group-title")),
                "logo": _attribute(info, "tvg-logo"),
            }
            continue

        if line.startswith("#EXTGRP:") and pending is not None:
            pending["group"] = normalise_group(line.split(":", 1)[1])
            continue

        if line.startswith("#"):
            # #EXTVLCOPT and other tags are intentionally skipped so the next
            # non-comment line is still treated as the stream URL.
            continue

        if pending is not None:
            if line.lower().startswith(("http://", "https://", "rtmp://", "rtsp://", "udp://")):
                channel = dict(pending)
                channel["url"] = line
                channel["id"] = _uid(line)
                channels.append(channel)
            pending = None

    return channels


def merge_channels(groups: Iterable[Iterable[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """De-duplicate by URL, keep DD fallbacks first and assign 3-digit numbers."""
    ordered: List[Dict[str, Any]] = list(fallback_channels())
    for group in groups:
        ordered.extend(group or [])

    seen = set()
    result: List[Dict[str, Any]] = []
    for channel in ordered:
        url = channel.get("url", "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        item = {
            "id": channel.get("id") or _uid(url),
            "name": clean_name(channel.get("name", "Unknown channel")),
            "group": channel.get("group") or "Other",
            "url": url,
            "logo": channel.get("logo", ""),
            "number": 0,
        }
        result.append(item)

    for number, channel in enumerate(result, start=1):
        channel["number"] = number
    return result


# --------------------------------------------------------------------------- #
# Network, cache and custom playlists
# --------------------------------------------------------------------------- #
def fetch_all_channels(timeout: int = 8) -> List[Dict[str, Any]]:
    """Fetch and merge the public iptv-org FTA playlists."""
    collected: List[Dict[str, Any]] = []
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    for url in PLAYLIST_URLS:
        try:
            response = session.get(url, timeout=timeout)
            response.raise_for_status()
            collected.extend(parse_m3u(response.text))
        except Exception:
            # One unreachable playlist must never break the other sources.
            continue
    return merge_channels([collected]) if collected else []


def cache_age() -> Optional[float]:
    cache = _read_json(CACHE_FILE, None)
    if not isinstance(cache, dict):
        return None
    try:
        return max(0.0, time.time() - float(cache.get("updated", 0)))
    except (TypeError, ValueError):
        return None


def read_cache() -> List[Dict[str, Any]]:
    cache = _read_json(CACHE_FILE, None)
    if not isinstance(cache, dict) or not isinstance(cache.get("channels"), list):
        return []
    return [item for item in cache["channels"] if isinstance(item, dict) and item.get("url")]


def write_cache(channels: List[Dict[str, Any]]) -> None:
    _write_json(CACHE_FILE, {"updated": time.time(), "channels": channels})


def read_custom_channels() -> List[Dict[str, Any]]:
    data = _read_json(CUSTOM_FILE, [])
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict) and item.get("url")]


def load_channels(force: bool = False) -> List[Dict[str, Any]]:
    """Fast startup: use the cache; only hit the network when asked or empty."""
    cached = read_cache()
    if cached and not force:
        return merge_channels([cached, read_custom_channels()])

    fresh = fetch_all_channels()
    data = fresh if fresh else fallback_channels()
    write_cache(data)
    return merge_channels([data, read_custom_channels()])


def refresh_channels_async(callback=None) -> None:
    """Refresh in a daemon thread so the Tk main loop never freezes."""
    def worker() -> None:
        fresh = fetch_all_channels()
        data = fresh if fresh else fallback_channels()
        write_cache(data)
        if callback is not None:
            callback(data)

    threading.Thread(target=worker, name="tvbox-channel-refresh", daemon=True).start()


def add_custom_playlist(source: str, timeout: int = 10) -> int:
    """Add a local .m3u file or a remote M3U URL; returns the number added."""
    source = (source or "").strip()
    if not source:
        raise ValueError("Empty playlist source")

    if os.path.isfile(source):
        with open(source, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    elif source.lower().startswith(("http://", "https://")):
        response = requests.get(source, timeout=timeout, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        text = response.text
    else:
        raise ValueError("Provide a local .m3u file path or an http(s) URL")

    parsed = parse_m3u(text)
    if not parsed:
        raise ValueError("No playable streams were found in that playlist")

    existing = read_custom_channels()
    known = {item["url"] for item in existing}
    added = []
    for channel in parsed:
        if channel["url"] in known:
            continue
        known.add(channel["url"])
        channel["id"] = _uid(channel["url"])
        added.append(channel)

    if added:
        existing.extend(added)
        _write_json(CUSTOM_FILE, existing)
    return len(added)


# --------------------------------------------------------------------------- #
# Persistent favourites and recent history (plain JSON, no database)
# --------------------------------------------------------------------------- #
def load_user_data() -> Dict[str, Any]:
    data = _read_json(USER_DATA_FILE, {})
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("favorites"), list):
        data["favorites"] = []
    if not isinstance(data.get("recent"), list):
        data["recent"] = []
    return data


def save_user_data(data: Dict[str, Any]) -> None:
    _write_json(USER_DATA_FILE, data)


def channel_label(channel: Dict[str, Any], favourite: bool = False) -> str:
    star = "★ " if favourite else "   "
    return "%03d. %s%s" % (channel.get("number", 0), star, channel.get("name", "Unknown"))
