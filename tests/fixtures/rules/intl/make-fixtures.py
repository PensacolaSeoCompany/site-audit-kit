#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records, extract schema 8, robots.txt inside the record) next to this
file:
  good-crawl.json   intlgood.example: every Internationalization, Social, E-E-A-T and AI/GEO rule passes
  bad-crawl.json    intlbad.example: every one of them fails or warns; the page path names the case
                    (/h-* hreflang, /s-* social, /e-* E-E-A-T, /g-* AI/GEO, /c-* the page language)
Run: python3 -I tests/fixtures/rules/intl/make-fixtures.py   (tests/test_rules_i18n_social_geo.py reads the JSON files only)
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
WHEN = "2026-12-06T12:00:00Z"
INV = {"html": 1, "head": 1, "body": 1, "main": 1, "header": 1, "footer": 1, "nav": 1, "div": 12, "p": 6, "h1": 1, "h2": 2}


def page(host, path, title=None, **kw):
    u = f"https://{host}{path}"
    t = title or f"Page {path.strip('/') or 'home'} of {host}"
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "meta_robots_tag": "", "robots_meta_raw": [], "xrobots_headers": [], "canonical": u, "title": t,
         "meta_description": f"About {t}", "headings": {"h1": [t]}, "heading_counts": {"h1": 1, "h2": 2},
         "word_count": 500, "visible_words": 480, "html_tag_inventory": dict(INV), "lang": "en",
         "internal_links": [{"href": f"https://{host}/", "anchor": "Home", "rel": "", "pos": "header"}],
         "external_links": [], "contact_links": [], "forms": [], "jsonld_types": [], "jsonld_data": [],
         "jsonld_street_address": False, "hreflang": [], "time_first": None, "img_tags": [],
         "open_graph": {"og:title": t, "og:description": f"About {t}", "og:image": f"https://{host}/img/share.jpg",
                        "og:url": u, "og:image:width": "1200", "og:image:height": "630"},
         "twitter": {"twitter:card": "summary_large_image"},
         "social_meta": None, "social_meta_n": 0, "link_header_hreflang": [], "geo_meta": {}, "llms_refs": [],
         "author_signals": {"meta": None, "rel_author": 0, "byline": 0},
         "text_flags": {"affiliate_disclosure": False, "disclaimer": False}}
    p.update(kw)
    if p["social_meta"] is None:
        p["social_meta"] = ([{"attr": "property", "key": k, "content": v} for k, v in p["open_graph"].items()]
                            + [{"attr": "name", "key": k, "content": v} for k, v in p["twitter"].items()])
        p["social_meta_n"] = len(p["social_meta"])
    return p


def row(host, path, status=200, ct="text/html; charset=utf-8", **kw):
    u = f"https://{host}{path}"
    r = {"url": u, "final_url": u, "status": status, "redirected": False, "content_type": ct}
    if "html" not in ct or status != 200:
        r["non_html"] = "html" not in ct
    r.update(kw)
    return r


def crawl(host, pages, robots, image_checks=None):
    return {"site": host, "seed": f"https://{host}/", "pages_crawled": len(pages), "extract_schema": 8,
            "extract_oids": ["20261206T120000Z-b7fixture"], "max_pages": 1000, "crawled_at": WHEN,
            "stage_counters": {"stage4.rows": len(pages)},
            "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6},
            "robots_txt": {"url": f"https://{host}/robots.txt", "status": 200, "text": robots, "truncated": False,
                           "bytes": len(robots)},
            "sitemaps": {"files": [], "entries": {}, "entries_truncated": False, "errors": [],
                         "walk": {"roots": [], "truncated": False, "any_ok": False, "n_urls": 0, "transient": {},
                                  "robots_status": 200}},
            "image_checks": image_checks, "pages": pages}


def biz(host, phone="+1 850 555 2001", street="1 Main St"):
    return {"@context": "https://schema.org", "@type": "Plumber", "name": "Example Plumbing", "telephone": phone,
            "address": {"@type": "PostalAddress", "streetAddress": street, "addressLocality": "Springfield"}}


def article(host, path, **kw):
    n = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": kw.pop("headline", f"Gutter guide {path}"),
         "image": f"https://{host}/img/a.jpg"}
    n.update(kw)
    return n


# ============================================================================================================ good
G = "intlgood.example"
GL = lambda path, anchor, pos="footer": {"href": f"https://{G}{path}", "anchor": anchor, "rel": "", "pos": pos}
FOOT = [GL("/about/", "About us"), GL("/contact/", "Contact"), GL("/privacy-policy/", "Privacy policy"),
        GL("/terms/", "Terms of service"), GL("/editorial-policy/", "Editorial policy"),
        GL("/llms.txt", "llms.txt")]
EXT_FOOT = [{"href": "https://www.facebook.com/b7plumbing", "anchor": "Facebook", "rel": "", "pos": "footer"},
            {"href": "https://www.bbb.org/us/il/springfield/profile/x", "anchor": "BBB accredited", "rel": "", "pos": "footer"}]
SHARE = [{"href": "https://www.facebook.com/sharer/sharer.php?u=x", "anchor": "Share", "rel": "", "pos": "body"},
         {"href": "https://www.cdc.gov/healthy-homes/", "anchor": "CDC", "rel": "", "pos": "body"}]
GEO = {"geo.position": "30.42;-87.21", "geo.region": "US-FL"}


def gpage(path, title=None, **kw):
    kw.setdefault("internal_links", [GL("/", "Home", "header")] + FOOT)
    kw.setdefault("external_links", list(EXT_FOOT))
    kw.setdefault("jsonld_types", ["Plumber"])
    kw.setdefault("jsonld_data", [biz(G)])
    kw.setdefault("jsonld_street_address", True)
    kw.setdefault("geo_meta", dict(GEO))
    kw.setdefault("contact_links", [{"href": "tel:+18505552001", "text": "Call"}])
    return page(G, path, title, **kw)


def hl(*pairs):
    return [{"lang": l, "href": f"https://{G}{p}" if p.startswith("/") else p} for l, p in pairs]


SET = hl(("en", "/en/pipes/"), ("fr", "/fr/pipes/"), ("x-default", "/choose/"))
good_pages = [
    gpage("/", "Example Plumbing in Springfield"),
    gpage("/about/", "About Example Plumbing"),
    gpage("/contact/", "Contact Example Plumbing"),
    gpage("/privacy-policy/", "Privacy policy"),
    gpage("/terms/", "Terms of service"),
    gpage("/editorial-policy/", "Editorial policy"),
    gpage("/en/pipes/", "Pipe repair", hreflang=SET, link_header_hreflang=[]),
    gpage("/fr/pipes/", "Reparation de tuyaux", lang="fr", hreflang=SET),
    gpage("/choose/", "Choose your language", hreflang=SET),
    gpage("/blog/gutters/", "Gutter cleaning guide",
          jsonld_types=["Plumber", "BlogPosting"],
          jsonld_data=[biz(G), article(G, "/blog/gutters/", headline="Gutter cleaning guide for homeowners",
                                       author={"@type": "Person", "name": "Ann Lee", "url": f"https://{G}/about/"},
                                       datePublished="2026-11-01")],
          external_links=EXT_FOOT + SHARE, author_signals={"meta": "Ann Lee", "rel_author": 1, "byline": 1}),
    gpage("/mortgage-plumbing-loans/", "Mortgage loans for plumbing repairs",
          text_flags={"affiliate_disclosure": True, "disclaimer": True},
          external_links=EXT_FOOT + [{"href": "https://amzn.to/abc", "anchor": "pipe wrench", "rel": "sponsored", "pos": "body"}]),
    gpage("/long-guide/", "Long guide to drains", visible_words=900, heading_counts={"h1": 1, "h2": 4}),
    row(G, "/AGENTS.md", ct="text/plain; charset=utf-8"),
    row(G, "/.well-known/agent.json", ct="application/json"),
    row(G, "/index.md", ct="text/markdown; charset=utf-8"),
    row(G, "/docs/pipes.md", ct="text/markdown; charset=utf-8"),
    row(G, "/license.xml", ct="application/xml"),
]
good_robots = ("User-agent: *\nDisallow: /cart/\nContent-Signal: search=yes, ai-input=yes, ai-train=no\n\n"
               "User-agent: GPTBot\nDisallow: /\n\nLicense: https://intlgood.example/license.xml\n"
               "Sitemap: https://intlgood.example/sitemap.xml\n")
good_img = {"cap": 20, "candidates": 1, "stopped": None,
            "checked": [{"url": f"https://{G}/img/share.jpg", "status": 200, "content_type": "image/jpeg", "bytes": 80000,
                         "final": f"https://{G}/img/share.jpg"}]}

# ============================================================================================================= bad
B = "intlbad.example"
BU = lambda path: f"https://{B}{path}"
NO_INV = {"html": 1, "head": 1, "body": 1, "div": 20, "p": 4, "h1": 1}
BIZ1 = {"@context": "https://schema.org", "@type": "Plumber", "name": "Bad Plumbing", "telephone": "850-555-2001"}
BIZ2 = {"@context": "https://schema.org", "@type": "Plumber", "name": "Bad Plumbing", "telephone": "850-555-2002"}


def bpage(path, title=None, **kw):
    kw.setdefault("jsonld_types", ["Plumber"])
    kw.setdefault("jsonld_data", [BIZ1])
    kw.setdefault("html_tag_inventory", dict(NO_INV))
    return page(B, path, title, **kw)


def bhl(*pairs):
    return [{"lang": l, "href": BU(p) if p.startswith("/") else p} for l, p in pairs]


def og(path, **kw):
    t = kw.pop("title", f"Share {path}")
    d = {"og:title": t, "og:description": f"About {t}", "og:image": BU("/img/share.jpg"), "og:url": BU(path)}
    d.update(kw)
    return {k: v for k, v in d.items() if v is not None}


bad_pages = [
    bpage("/", "Bad Plumbing", jsonld_data=[BIZ2]),
    # page language
    bpage("/c-lang-unknown", lang="gb"),
    bpage("/c-lang-region", lang="en-UK"),
    # hreflang
    bpage("/h-badcode", hreflang=bhl(("en_US", "/h-badcode"), ("english", "/target-x"))),
    bpage("/h-relative", hreflang=[{"lang": "en", "href": "/h-relative"}, {"lang": "fr", "href": "/fr/h-relative"}]),
    bpage("/h-broken", hreflang=bhl(("en", "/h-broken"), ("fr", "/fr/missing"))),
    row(B, "/fr/missing", status=404),
    bpage("/h-redirect", hreflang=bhl(("en", "/h-redirect"), ("fr", "/fr/old"))),
    row(B, "/fr/old", status=200, redirected=True, final_url=BU("/fr/new"), redirect_hops=[[301, BU("/fr/new")]]),
    bpage("/h-conflict", hreflang=bhl(("en", "/h-conflict"), ("en", "/other"))),
    bpage("/h-noself", hreflang=bhl(("fr", "/fr/x"), ("de", "/de/x"))),
    bpage("/h-noindex", noindex=True, indexable=False, meta_robots="noindex", meta_robots_tag="noindex",
          hreflang=bhl(("en", "/h-noindex"), ("fr", "/fr/h-noindex"))),
    bpage("/h-noncanon", hreflang=bhl(("en", "/h-noncanon"), ("fr", "/fr/copy"))),
    bpage("/fr/copy", lang="fr", canonical=BU("/fr/real")),
    bpage("/h-langmismatch", hreflang=bhl(("fr", "/h-langmismatch"))),
    bpage("/h-xdshared", hreflang=bhl(("en", "/h-xdshared"), ("x-default", "/h-xdshared"))),
    bpage("/h-twomethods", hreflang=bhl(("en", "/h-twomethods")), link_header_hreflang=bhl(("en", "/h-twomethods"))),
    bpage("/en/docs/guide", internal_links=[{"href": BU("/fr/docs/guide"), "anchor": "Francais", "rel": "", "pos": "header"}]),
    # social
    bpage("/s-noog", open_graph={}, twitter={}),
    bpage("/s-relimg", open_graph=og("/s-relimg", **{"og:image": "/img/share.jpg"})),
    bpage("/s-deadimg", open_graph=og("/s-deadimg", **{"og:image": BU("/img/gone.jpg")})),
    bpage("/s-ogurl", open_graph=og("/s-ogurl", **{"og:url": BU("/other-page")})),
    bpage("/s-dup1", open_graph=og("/s-dup1", title="Same share title")),
    bpage("/s-dup2", open_graph=og("/s-dup2", title="Same share title")),
    bpage("/s-size", open_graph=og("/s-size", **{"og:image:width": "1200px"})),
    bpage("/s-repeat", open_graph=og("/s-repeat"),
          social_meta=[{"attr": "property", "key": "og:title", "content": "One"},
                       {"attr": "property", "key": "og:title", "content": "Two"}]),
    bpage("/s-twprop", open_graph=og("/s-twprop"),
          social_meta=[{"attr": "property", "key": "twitter:card", "content": "summary"}]),
    bpage("/s-badcard", open_graph=og("/s-badcard"), twitter={"twitter:card": "large"}),
    # E-E-A-T
    bpage("/blog/post-1", "Post one about gutters",
          jsonld_types=["Plumber", "BlogPosting"],
          jsonld_data=[BIZ1, article(B, "/blog/post-1", headline="Completely unrelated words")],
          external_links=[{"href": "https://example.org/x", "anchor": "a source", "rel": "", "pos": "body"}]),
    bpage("/blog/post-2", "Post two about drains",
          jsonld_types=["Plumber", "BlogPosting"],
          jsonld_data=[BIZ1, article(B, "/blog/post-2", headline="Post two about drains", author="Jane",
                                     datePublished="2026-10-01")]),
    bpage("/e-aff", "Best pipe wrenches",
          external_links=[{"href": "https://amzn.to/xyz", "anchor": "buy", "rel": "", "pos": "body"}]),
    bpage("/e-ymyl", "Mortgage loan refinancing for repairs"),
    # AI/GEO
    bpage("/g-noai", meta_robots="noai, noimageai", meta_robots_tag="noai, noimageai"),
    bpage("/g-long", visible_words=800, heading_counts={"h1": 1, "h2": 0}),
    row(B, "/AGENTS.md", title="Bad Plumbing"),
    row(B, "/.well-known/agent.json", status=404),
    row(B, "/index.md", title="Bad Plumbing"),
    row(B, "/docs/page.md", status=404),
    row(B, "/license.xml", status=404),
    row(B, "/paid", status=402),
]
ANS = ("OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Perplexity-User", "Claude-SearchBot", "Claude-User",
       "DuckAssistBot", "MistralAI-User", "YouBot", "Applebot", "GPTBot")
bad_robots = ("".join(f"User-agent: {a}\n" for a in ANS) + "Disallow: /\n\n"
              "User-agent: *\nDisallow: /tmp/\nContent-Signal: search=yes, ai-train=yes, ai-input=maybe\n\n"
              "License: https://intlbad.example/license.xml\n")
bad_img = {"cap": 20, "candidates": 1, "stopped": None,
           "checked": [{"url": BU("/img/gone.jpg"), "status": 404, "content_type": "text/html", "bytes": None,
                        "final": BU("/img/gone.jpg")}]}

if __name__ == "__main__":
    for name, c in (("good-crawl.json", crawl(G, good_pages, good_robots, good_img)),
                    ("bad-crawl.json", crawl(B, bad_pages, bad_robots, bad_img))):
        with open(os.path.join(HERE, name), "w") as f:
            json.dump(c, f, indent=1)
        print("wrote", name, len(c["pages"]), "rows")
