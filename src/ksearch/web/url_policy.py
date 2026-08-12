"""URL-level web extraction policies."""

from urllib.parse import urlparse

SKIP_URL_PATTERNS = [
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "tiktok.com",
    "dailymotion.com",
    "twitch.tv",
    "sputniknews.cn",
]


def _domain_matches(domain: str, pattern: str) -> bool:
    """Check if domain matches pattern or is a subdomain of it."""
    return domain == pattern or domain.endswith("." + pattern)


def should_skip_url(url: str) -> bool:
    """Check if URL should be skipped based on domain matching."""
    try:
        netloc = urlparse(url).netloc.lower()
    except Exception:
        return False
    # Strip www. prefix for matching
    if netloc.startswith("www."):
        netloc = netloc[4:]
    for pattern in SKIP_URL_PATTERNS:
        if _domain_matches(netloc, pattern):
            return True
    return False
