"""One card per link in "Links and services": no call links, no repeated or OCR-variant URLs."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

URL_RE = re.compile(
    r"(?i)(?:https?://|www\.)[^\s<>'\"\])}]+|"
    r"(?<![@\w])(?:[a-z0-9-]+\.)+(?:com|io|ai|app|dev|net|org|ru|me|co|us)"
    r"(?:/[^\s<>'\"\])}]*)?"
)
# The call itself (join, meeting and web-client pages) is never a meeting resource.
# Hosts that serve only calls are dropped whole; product sites only on meeting routes.
CALL_LINK_HOSTS = (
    "zoom.us", "zoomgov.com",
    "meet.google.com",
    "teams.microsoft.com", "teams.live.com",
    "telemost.yandex.ru", "telemost.yandex.com", "telemost.360.yandex.ru",
    "whereby.com", "meet.jit.si", "join.skype.com",
    "gotomeeting.com", "meet.goto.com", "bluejeans.com", "chime.aws", "jazz.sber.ru",
)
CALL_ROUTE_RE = re.compile(
    r"(?i)^(?:(?:[\w-]+\.)?zoom\.com/(?:j|wc|s|my|w)/"
    r"|[\w-]+\.webex\.com/(?:meet/|join/|wbxmjs/|[^/]+/j\.php)"
    r"|[\w-]+\.ktalk\.ru/)"
)
LINK_CATEGORIES = {"URL", "SERVICE", "PRODUCT"}
# Characters screen OCR swaps for one another (forms -> torms, FAIp -> FAlp).
OCR_CONFUSABLE = ("ft", "il1|", "o0", "s5", "b8", "gq9", "z2", "uv")


def call_link(host: str, path: str = "") -> bool:
    host = host.lower().removeprefix("www.")
    return (any(host == domain or host.endswith("." + domain) for domain in CALL_LINK_HOSTS)
            or bool(CALL_ROUTE_RE.match(host + path)))


def site_key(name: str) -> str:
    return re.sub(r"[^\w+#]|_", "", name.casefold().replace("ё", "е"))


def _parts(raw: str, *, structured=False) -> tuple[str, str] | None:
    value = raw if structured else raw.strip().rstrip(".,;:!?)]}>")
    if not re.match(r"(?i)^https?://", value):
        value = "https://" + value
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().removeprefix("www.")
    except ValueError:
        return None
    return (host, parsed.path.rstrip("/")) if host else None


def _ocr_variant(a: str, b: str) -> bool:
    if len(a) != len(b):
        return False
    diffs = [(x.lower(), y.lower()) for x, y in zip(a, b) if x != y]
    return len(diffs) <= 1 and all(
        x == y or any(x in group and y in group for group in OCR_CONFUSABLE) for x, y in diffs
    )


def collapse_links(items: list[dict], *, merge_names=True, final_segments=None) -> list[dict]:
    """Chronological items in, same order out, without call links and repeated links.

    A repeated link (same host and path, or one OCR misread apart when either
    side was read from the screen) keeps its earliest card, unless a later
    single-link card adds a label or verifies a product site. A card with several
    links stays while any of them is new. Merge named cards only for display,
    since released reports signed both the SERVICE and PRODUCT rows.
    """
    kept: list[dict] = []
    speech = None
    mentions = {}
    groups: list[tuple[str, list[tuple[str, bool]], int]] = []  # host, (path, from OCR), index in kept
    for item in items:
        if item.get("category") not in LINK_CATEGORIES:
            kept.append(item)
            continue
        text = str(item.get("text", ""))
        verified = item.get("url_source") == "web" and bool(item.get("url"))
        urls = [item["url"]] if verified else URL_RE.findall(text)
        links = [parts for raw in urls if (parts := _parts(raw, structured=verified))]
        own = list(dict.fromkeys(parts for parts in links if not call_link(*parts)))
        if links and not own:
            continue
        # Only an address the recogniser wrote itself. A product named in Russian speech and its looked-up site stay.
        if final_segments is not None and own and not verified and item.get("source") == "transcript":
            if speech is None:
                speech = " ".join(str(s.get("text") or "") for s in final_segments)
            name = URL_RE.sub("", text).strip(" ,:—–-")
            candidates = [host for host, _ in own] + [name]
            if not any(value and re.search(r"(?<![\w-])" + re.escape(value) + r"(?![\w-]|\.\w)", speech, re.I)
                       for value in candidates):
                continue
        if merge_names and item.get("category") in {"PRODUCT", "SERVICE"} and (verified or not own):
            key = site_key(text)
            if key in mentions:
                if not verified or mentions[key].get("url_source") == "web":
                    continue
            mentions[key] = item
        if not own:
            kept.append(item)  # A named mention without a URL.
            continue
        ocr = item.get("source") == "screen"
        # ponytail: linear scan over the meeting's links; index by host if journals grow large.
        matches = [next((g for g in groups if g[0] == host and any(
            path == seen or ((ocr or seen_ocr) and _ocr_variant(path, seen)) for seen, seen_ocr in g[1]
        )), None) for host, path in own]
        for group, (host, path) in zip(matches, own):
            if group:
                group[1].append((path, ocr))
        if all(matches):
            first = matches[0]
            earlier = kept[first[2]]
            adds_label = earlier.get("category") == "URL" and item.get("category") != "URL"
            verifies = (item.get("url_source") == "web" and not earlier.get("url_source")
                        and len(URL_RE.findall(str(earlier.get("text", "")))) == 1)
            if len(own) == 1 and (adds_label or verifies):
                kept[first[2]] = item
            continue
        for group, (host, path) in zip(matches, own):
            if not group:
                groups.append((host, [(path, ocr)], len(kept)))
        kept.append(item)
    if not mentions:
        return kept
    return [item for item in kept if item.get("category") not in {"PRODUCT", "SERVICE"}
            or mentions.get(site_key(str(item.get("text", ""))), item) is item]
