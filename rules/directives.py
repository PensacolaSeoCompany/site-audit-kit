"""Robots directives and canonical tags of one crawl row, read one way for every rule.

directives(p)      -> [(source, name, value)] for directives that apply to Google:
                      source 'meta:robots' | 'meta:googlebot' | 'header' (X-Robots-Tag with no agent or
                      'googlebot:'); name lower case ('noindex', 'max-snippet', 'unavailable_after' ...);
                      value the text after ':' ('' when none). A header for another agent ('bingbot: noindex')
                      is left out. Crawls before extract schema 2 have no robots_meta_raw: the page's own tags
                      come from meta_robots_tag, or from meta_robots (tags and headers joined) as the last resort.
canonical_hrefs(p) -> (hrefs as written, source) from the best field the crawl recorded:
                      canonical_tags (schema 3) > canonical_all (schema 2) > canonical (first only).
                      None in hrefs = a canonical element with no href attribute (schema 3 only).
"""
import re

KNOWN = {"all", "noindex", "index", "nofollow", "follow", "none", "noarchive", "nocache", "nosnippet",
         "noimageindex", "notranslate", "indexifembedded", "max-snippet", "max-image-preview",
         "max-video-preview", "unavailable_after", "noodp", "noydir", "noyaca"}
_GOOGLE_NAMES = {"robots", "googlebot"}
_DAY = re.compile(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*$", re.I)


def split_directives(text):
    """'noindex, unavailable_after: Wed, 25 Jun 2026 15:00:00 GMT' -> [('noindex',''), ('unavailable_after', 'Wed, 25 ...')]."""
    out = []
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if out and out[-1][0] == "unavailable_after" and _DAY.match(out[-1][1] or ""):
            out[-1] = (out[-1][0], out[-1][1] + ", " + part)      # the date's own comma
            continue
        k, sep, v = part.partition(":")
        out.append((k.strip().lower(), v.strip() if sep else ""))
    return out


def header_directives(h):
    """One X-Robots-Tag value -> (agent or None, [(name, value)]). 'googlebot: noindex' names an agent;
    'max-snippet: 0' and 'unavailable_after: ...' do not (their prefix is a directive)."""
    h = (h or "").strip()
    m = re.match(r"^([A-Za-z][\w-]*)\s*:\s*(.*)$", h)
    if m and m.group(1).lower() not in KNOWN:
        return m.group(1).lower(), split_directives(m.group(2))
    return None, split_directives(h)


def directives(p):
    out = []
    raw = p.get("robots_meta_raw")
    if isinstance(raw, list):
        for m in raw:
            nm = (m.get("name") or "").strip().lower()
            if nm in _GOOGLE_NAMES:
                out += [("meta:" + nm, k, v) for k, v in split_directives(m.get("content"))]
    elif "meta_robots_tag" in p:
        out += [("meta:robots", k, v) for k, v in split_directives(p.get("meta_robots_tag"))]
    else:
        out += [("meta:robots", k, v) for k, v in split_directives(p.get("meta_robots"))]
        return out                                 # headers are already inside meta_robots
    for h in p.get("xrobots_headers") or []:
        agent, ds = header_directives(h)
        if agent in (None, "googlebot"):
            out += [("header", k, v) for k, v in ds]
    return out


def names(p, where=None):
    """Directive names that apply to Google; where = 'meta' | 'header' limits the source."""
    return {k for s, k, _ in directives(p) if where is None or s.startswith(where)}


def snippet_blocked(p):
    """-> the directive text when Google may show no text snippet (nosnippet or max-snippet:0), else ''."""
    for s, k, v in directives(p):
        if k == "nosnippet":
            return f"nosnippet ({s})"
        if k == "max-snippet" and v.strip() == "0":
            return f"max-snippet:0 ({s})"
    return ""


def canonical_hrefs(p):
    tags = p.get("canonical_tags")
    if isinstance(tags, list):
        return [t.get("href") for t in tags], "canonical_tags"
    if isinstance(p.get("canonical_all"), list):
        return list(p["canonical_all"]), "canonical_all"
    c = (p.get("canonical") or "").strip()
    return ([c] if c else []), "canonical"
