"""Verified Public-Domain / CC0 Visual Anchors (Phase 10).

Fetches optional historical/scientific visual anchors from:
- NASA Image and Video Library API (`images-api.nasa.gov`, US Government Public Domain)
- Wikimedia Commons API (`commons.wikimedia.org`, strictly filtered to CC0 / Public domain)

Every anchor carries explicit `license`, `attribution`, and `source_url` so credits are
recorded automatically in video descriptions and `sources`.
"""
import html
import json
import os
import re
import urllib.parse
import urllib.request

UA = os.environ.get(
    "WIKI_USER_AGENT",
    "FPHouse-research/1.0 (https://github.com/solcredio-admin/faceless-production-house; low-volume research bot)",
)

ALLOWED_LICENSES = ("public domain", "cc0", "cc-zero", "pd-usgov", "pd-old", "pd-self", "pd-author")


def is_public_domain_license(license_name: str) -> bool:
    """True only for verified CC0 or Public Domain licenses. Pure."""
    low = (license_name or "").strip().lower()
    return any(tok in low for tok in ALLOWED_LICENSES)


def _strip_html(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _get_json(url: str, timeout: int = 12) -> dict:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(1_500_000))
    except Exception:
        return {}


def parse_nasa_results(payload: dict, limit: int = 3) -> list[dict]:
    """Extract verified public-domain NASA media anchors from images-api.nasa.gov JSON. Pure."""
    out = []
    for item in (payload or {}).get("collection", {}).get("items", []):
        data = (item.get("data") or [{}])[0]
        links = item.get("links") or []
        img = next((l.get("href") for l in links if l.get("render") == "image" and l.get("href")), "")
        if not img or not img.startswith("https://"):
            continue
        nasa_id = data.get("nasa_id") or ""
        title = (data.get("title") or "").strip()
        center = (data.get("center") or "NASA").strip()
        out.append({
            "provider": "nasa",
            "title": title[:160],
            "image_url": img,
            "source_url": f"https://images.nasa.gov/details/{urllib.parse.quote(nasa_id)}" if nasa_id else img,
            "license": "Public Domain (NASA / US Gov)",
            "attribution": f"Image: {center} / NASA (Public Domain)",
        })
        if len(out) >= limit:
            break
    return out


def parse_wikimedia_results(payload: dict, limit: int = 3) -> list[dict]:
    """Extract strictly CC0 / Public Domain images from Wikimedia Commons API JSON. Pure."""
    out = []
    pages = (payload or {}).get("query", {}).get("pages", {})
    iterable = pages.values() if isinstance(pages, dict) else pages
    for page in iterable or []:
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        ext = info.get("extmetadata") or {}
        lic = _strip_html((ext.get("LicenseShortName") or {}).get("value") or "")
        if not is_public_domain_license(lic):
            continue
        url = (info.get("thumburl") or info.get("url") or "").strip()
        if not url.startswith("https://") or url.lower().endswith(".svg"):
            continue
        artist = _strip_html((ext.get("Artist") or {}).get("value") or "")
        desc_url = (info.get("descriptionurl") or url).strip()
        title = (page.get("title") or "").removeprefix("File:").strip()
        attr = f"Image: {artist} via Wikimedia Commons ({lic})" if artist else f"Image: Wikimedia Commons ({lic})"
        out.append({
            "provider": "wikimedia_commons",
            "title": title[:160],
            "image_url": url,
            "source_url": desc_url,
            "license": lic,
            "attribution": attr[:200],
        })
        if len(out) >= limit:
            break
    return out


def search_anchors(query: str, niche: str = "", limit: int = 3) -> list[dict]:
    """Search NASA (for space/science) and Wikimedia Commons for verified PD/CC0 visual anchors."""
    q = (query or "").strip()
    if not q:
        return []
    anchors = []
    if any(k in (niche or "").lower() for k in ("space", "science", "physics", "tech", "ai")):
        nasa_url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode({"q": q, "media_type": "image"})
        anchors.extend(parse_nasa_results(_get_json(nasa_url), limit=limit))
    if len(anchors) < limit:
        wm_url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": q,
            "gsrlimit": "8",
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": "1080",
            "format": "json",
        })
        anchors.extend(parse_wikimedia_results(_get_json(wm_url), limit=limit - len(anchors)))
    return anchors[:limit]


def attribution_lines(anchors: list[dict]) -> list[str]:
    """Deduplicated attribution credit lines suitable for video descriptions. Pure."""
    seen, out = set(), []
    for a in anchors or []:
        line = (a.get("attribution") or "").strip()
        if line and line not in seen:
            seen.add(line)
            out.append(line)
    return out
