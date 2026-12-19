#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records and render-check.py render records) next to this file:
  good-crawl.json + good-render.json    rendergood.example: every JavaScript Rendering and Mobile rule passes
  bad-crawl.json  + bad-render.json     renderbad.example: every one fails or warns; the page path names the case
Run: python3 -I tests/fixtures/rules/render/make-fixtures.py   (tests/test_rules_render_mobile.py reads the JSON files only)
The render records have the shape render-check.py --json writes (schema render.v1): per page the facts of its own raw
fetch (raw), of the JS screenshot's render (desktop: + doc_status, requests, console) and of the phone-width render.
"""
import copy, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
WHEN = "2026-12-06T12:00:00Z"
VP = "width=device-width, initial-scale=1"


def page(host, path, **kw):
    u = f"https://{host}{path}"
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "meta_robots_tag": "", "robots_meta_raw": [], "canonical": u, "title": f"Page {path}",
         "meta_description": f"About {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 500,
         "internal_links": [{"href": f"https://{host}/", "anchor": "Home", "rel": "", "pos": "header"},
                            {"href": f"https://{host}/about", "anchor": "About", "rel": "", "pos": "header"}],
         "external_links": [], "viewport": VP, "jsonld_types": ["Organization"],
         # (extract schema 7)
         "viewport_tags": [VP], "image_maps": {"n": 0, "usemap": 0}, "hashbang": {"n": 0, "samples": []},
         "meta_fragment": False, "document_write": 0, "media_alternates": []}
    p.update(kw)
    return p


def crawl(host, pages, **kw):
    d = {"site": host, "seed": f"https://{host}/", "pages_crawled": len(pages), "extract_schema": 7,
         "extract_oids": ["20261206T120000Z-b5fixture"], "max_pages": 1000, "crawled_at": WHEN,
         "stage_counters": {"stage4.rows": len(pages)},
         "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6}, "pages": pages}
    d.update(kw)
    return d


def facts_of(p):
    """render-check.py dom_facts of a page whose code is what the crawl recorded."""
    return {"title": p["title"], "description": p["meta_description"], "has_description": bool(p["meta_description"]),
            "h1": list(p["headings"]["h1"]), "h1_n": len(p["headings"]["h1"]), "canonical": p["canonical"],
            "has_canonical": bool(p["canonical"]),
            "robots": [p["meta_robots_tag"]] if p["meta_robots_tag"] else [], "viewport": list(p["viewport_tags"]),
            "links": len(p["internal_links"]) + len(p["external_links"]), "links_internal": len(p["internal_links"]),
            "words": p["word_count"], "jsonld_blocks": 1, "jsonld_types": list(p["jsonld_types"])}


def rendered(p, status=200, **kw):
    d = dict(facts_of(p), final_url=p["url"], doc_status=status, doc_error=None, doc_hops=0,
             requests={"n": 12, "blocked_n": 0, "failed_n": 0, "failed": [], "redirected_n": 0, "redirected": []},
             console={"exceptions": 0, "errors": 0, "samples": []},

             clock={"verdict_ms": 5000, "load_ms": 300, "read_ms": 5000, "budget_spent": True})
    d.update(kw)
    return d


def phone(p, **kw):
    d = dict(rendered(p), viewport_width=412, scroll_width=412, inner_width=412, scroll_x=0, wide=[],
             text_chars=3000, small_chars=200, overlays=[])
    d["requests"] = {"n": 10, "blocked_n": 0, "failed_n": 0, "redirected_n": 0}
    d.update(kw)
    return d


def rec(p, raw=None, desktop=None, ph=None, **kw):
    """ph defaults to the desktop render seen at phone width (scripts change both renders alike)."""
    if ph is None and desktop is not None:
        ph = phone(p, **{k: v for k, v in desktop.items() if k not in ("requests",)})
    r = {"url": p["url"], "status": "ok", "why": None, "challenge": False, "content": "SSR", "words_ratio": 1.0,
         "links_ratio": 1.0, "vocab": 1.0, "visual": "OK", "paint_coverage": 0.99, "words_raw": p["word_count"],
         "words_rendered": p["word_count"], "phone_status": "rendered", "phone_s": 3.1,
         "raw": raw if raw is not None else facts_of(p), "desktop": desktop if desktop is not None else rendered(p),
         "phone": ph if ph is not None else phone(p)}
    r.update(kw)
    return r


def render(host, recs, **kw):
    d = {"schema": "render.v1", "tool": "render-check.py", "seed": f"https://{host}/", "generated": "2026-12-06T12:20:00Z",
         "complete": True, "transport": {"crawl_proxy": False, "chrome_direct": False},
         "phone": {"max": 10, "budget_s": 240.0, "used_s": 12.0, "done": len(recs), "stopped": None}, "pages": recs}
    d.update(kw)
    return d


def good():
    h = "rendergood.example"
    ps = [page(h, "/"), page(h, "/about"), page(h, "/services"),
          page(h, "/dupe-vp", viewport_tags=[VP, "initial-scale=1, width=device-width"]),   # same settings: passes
          page(h, "/no-scale", viewport="width=device-width", viewport_tags=["width=device-width"]),
          page(h, "/do-nothing", hashbang={"n": 0, "samples": []})]                         # href="#!" is not counted
    recs = [rec(ps[0]), rec(ps[1]), rec(ps[2])]
    # legitimate variants that must not fail: a third-party pixel hopping three times, the CDN's own script
    # redirecting, a 403 from a third-party file, the site's security policy refusing a beacon
    recs[0]["desktop"]["requests"].update(
        blocked_n=1, failed_n=1, redirected_n=2,
        failed=[{"url": "https://maps.other.example/api.js", "type": "Script", "status": 403, "error": None}],
        redirected=[{"url": "https://px.ads.example/sync3.gif", "type": "Image", "status": 200, "error": None,
                     "hops": [{"url": "https://px.ads.example/p.gif", "status": 302},
                              {"url": "https://sync.ads2.example/s", "status": 302},
                              {"url": "https://px.ads.example/sync2.gif", "status": 302}], "loop": False},
                    {"url": "https://rendergood.example/cdn-cgi/challenge-platform/h/g/main.js", "type": "Script",
                     "status": 200, "error": None, "loop": False,
                     "hops": [{"url": "https://rendergood.example/cdn-cgi/challenge-platform/main.js", "status": 302},
                              {"url": "https://rendergood.example/cdn-cgi/challenge-platform/h/main.js", "status": 302}]}])
    recs[1]["desktop"]["requests"].update(redirected_n=1, redirected=[
        {"url": "https://rendergood.example/css/site.css", "type": "Stylesheet", "status": 200, "error": None,
         "hops": [{"url": "http://rendergood.example/css/site.css", "status": 301}], "loop": False}])   # one hop passes
    # the phone renders: a cookie box covering the screen is left out; text sizes fine
    recs[2]["phone"]["overlays"] = [{"el": "div#cookie-consent", "cover": 0.5, "label": "We use cookies Accept"}]
    return crawl(h, ps), render(h, recs)


def bad():
    h = "renderbad.example"
    ps = [page(h, "/"),
          page(h, "/hashbang", hashbang={"n": 2, "samples": ["/#!/shop", "#!/about"]}),
          page(h, "/fragment-meta", meta_fragment=True),
          page(h, "/docwrite", document_write=1),
          page(h, "/vp-fixed", viewport="width=1024", viewport_tags=["width=1024"]),
          page(h, "/vp-several", viewport=VP, viewport_tags=[VP, "width=1200, initial-scale=0.5"]),
          page(h, "/vp-settings", viewport="initial-scale=2", viewport_tags=["initial-scale=2"]),
          page(h, "/imagemap", image_maps={"n": 1, "usemap": 1}),
          page(h, "/m-alt-404", media_alternates=[{"href": "https://m.renderbad.example/m-alt-404",
                                                    "media": "only screen and (max-width: 640px)"}]),
          page(h, "/m-alt-nocanon", media_alternates=[{"href": "https://m.renderbad.example/m-alt-nocanon",
                                                        "media": "only screen and (max-width: 640px)"}]),
          dict(page("m.renderbad.example", "/m-alt-404"), status=404, indexable=False),
          page("m.renderbad.example", "/m-alt-nocanon"),
          # render cases (crawl = raw HTML)
          page(h, "/r-empty", title="", meta_description="", headings={"h1": []}, canonical=""),
          page(h, "/r-title", title="Raw title"),
          page(h, "/r-canon"),
          page(h, "/r-noindex"),
          page(h, "/r-desc"),
          page(h, "/r-h1"),
          page(h, "/r-csr", word_count=12),
          page(h, "/r-links"),
          page(h, "/r-console"),
          page(h, "/r-failed"),
          page(h, "/r-redirects"),
          page(h, "/r-phone", jsonld_types=["Organization", "Product"])]
    by = {p["url"].split(h, 1)[-1]: p for p in ps if p["url"].startswith(f"https://{h}")}
    R = []
    p = by["/r-empty"]
    R.append(rec(p, desktop=rendered(p, title="", description="", has_description=False, h1=[], h1_n=0, canonical="",
                                     has_canonical=False)))
    p = by["/r-title"]
    R.append(rec(p, desktop=rendered(p, title="Rewritten by a script")))
    p = by["/r-canon"]
    R.append(rec(p, desktop=rendered(p, canonical="https://renderbad.example/other")))
    p = by["/r-noindex"]
    R.append(rec(p, desktop=rendered(p, robots=["noindex, follow"])))
    p = by["/r-desc"]
    R.append(rec(p, desktop=rendered(p, description="A description written by a script")))
    p = by["/r-h1"]
    R.append(rec(p, desktop=rendered(p, h1=["Typed by a script"])))
    p = by["/r-csr"]
    R.append(rec(p, content="CSR", words_ratio=0.02, words_raw=12, words_rendered=640,
                 desktop=rendered(p, words=640), ph=phone(p, words=640)))
    p = by["/r-links"]
    R.append(rec(p, desktop=rendered(p, links=40, links_internal=40), ph=phone(p, links=40)))
    p = by["/r-console"]
    R.append(rec(p, desktop=rendered(p, console={"exceptions": 1, "errors": 2,
                                                  "samples": ["uncaught: TypeError: x is undefined"]})))
    p = by["/r-failed"]
    d = rendered(p)
    d["requests"].update(failed_n=3, failed=[
        {"url": "https://renderbad.example/js/app.js", "type": "Script", "status": 404, "error": None},
        {"url": "https://fonts.other.example/x.woff2", "type": "Font", "status": None, "error": "net::ERR_NAME_NOT_RESOLVED"},
        # an own script refused (429) is js-own-files-refused's warning, never a failed file
        {"url": "https://renderbad.example/js/vendor.js", "type": "Script", "status": 429, "error": None}])
    R.append(rec(p, desktop=d))
    p = by["/r-redirects"]
    d = rendered(p)
    d["requests"].update(redirected_n=3, failed_n=1, redirected=[
        {"url": "https://renderbad.example/css/c.css", "type": "Stylesheet", "status": 200, "error": None, "loop": False,
         "hops": [{"url": "https://renderbad.example/css/a.css", "status": 301},
                  {"url": "https://renderbad.example/css/b.css", "status": 301}]},
        {"url": "https://renderbad.example/img/missing.png", "type": "Image", "status": 404, "error": None, "loop": False,
         "hops": [{"url": "https://renderbad.example/img/gone.png", "status": 301}]},
        {"url": "https://renderbad.example/img/loop.png", "type": "Image", "status": None, "loop": True,
         "error": "net::ERR_TOO_MANY_REDIRECTS",
         "hops": [{"url": "https://renderbad.example/img/loop.png", "status": 302},
                  {"url": "https://renderbad.example/img/loop2.png", "status": 302}]}],
        failed=[{"url": "https://renderbad.example/img/missing.png", "type": "Image", "status": 404, "error": None}])
    R.append(rec(p, desktop=d))
    p = by["/r-phone"]
    R.append(rec(p, ph=phone(p, title="Phone title", canonical="https://renderbad.example/m/r-phone", jsonld_types=["Organization"],
                             words=100, links=0, links_internal=0, scroll_x=388, scroll_width=800,
                             wide=[{"right": 800, "el": "table.prices"}], text_chars=1000, small_chars=700,
                             overlays=[{"el": "div#promo", "cover": 0.8, "label": "Get 10% off Sign up now"}])))
    return crawl(h, ps), render(h, R)


def main():
    for name, (c, r) in (("good", good()), ("bad", bad())):
        for kind, d in (("crawl", c), ("render", r)):
            with open(os.path.join(HERE, f"{name}-{kind}.json"), "w") as f:
                json.dump(d, f, indent=1)
    print("wrote", sorted(x for x in os.listdir(HERE) if x.endswith(".json")))


if __name__ == "__main__":
    main()
