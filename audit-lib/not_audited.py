"""audit-lib/not_audited.py: why no page could be read, in plain words (one wording for every output, every mode).

  python not_audited.py <crawl-dir>/<slug>-full.json

Prints one line, or nothing when the crawl read at least one page. This is the audit's own outcome, never a finding
about the site: when robots.txt fails on every try, or every address refuses us, the audit cannot tell a fault of the
site from a firewall that refuses only the audit. A page is "read" when it answered 200 with HTML that is not a bot
check, so a client-rendered site (a thin 200 page) still counts as read. Used by run-full-audit.sh and audit.sh. Makes no requests.
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crawl_io
import crawl_transport as tx


def page_read(p):
    return (p.get("status") == 200 and not p.get("non_html") and "html" in (p.get("content_type") or "html").lower()
            and not tx.CHALLENGE_RE.search(str(p.get("title") or "")))


def no_page_read(pages):
    if any(page_read(p) for p in pages):
        return ""
    seen = Counter("a bot check" if tx.CHALLENGE_RE.search(str(p.get("title") or "")) else str(p.get("status") or "no answer")
                   for p in pages)
    text = (f"the site was not audited: no page could be read. {len(pages)} address(es) asked, answers: "
            + ", ".join(f"{k} ({n}x)" for k, n in seen.most_common(6)))
    if any(k in ("a bot check", "401", "403", "406", "429") for k in seen):
        text += ". The site refused this audit (a bot block, a captcha or a login); visitors and Google may see it fine"
    return text


def reason(d):
    if d.get("pages"):
        return no_page_read(d["pages"])
    if (d.get("summary") or {}).get("robots_txt") == "unreachable":
        tries = [a.get("status") for a in d.get("robots_attempts") or [] if isinstance(a, dict)]
        if not any(tries):
            return ("the site was not audited: robots.txt gave no answer on any try, so the site may be down or out of "
                    "reach from this computer")
        return ("the site was not audited: robots.txt answered " + ", ".join(str(s or "no answer") for s in tries)
                + " on every try, and this audit obeys robots.txt, so it read no page. Search engines stop crawling a site "
                  "whose robots.txt keeps failing. Check the server log or the host status in Search Console first: a "
                  "firewall may be refusing only this audit")
    if d.get("robots_disallowed"):
        return "the site was not audited: its robots.txt asks this audit to stay out, so it read no page"
    return ""


if __name__ == "__main__":
    try:
        text = reason(crawl_io.load_crawl(sys.argv[1]))
    except Exception:
        text = ""      # no readable crawl: the caller has its own message
    if text:
        print(text)
