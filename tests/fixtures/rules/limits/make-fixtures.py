#!/usr/bin/env python3
"""Writes the fixture (a hand-made crawl record, extract schema 9) next to this file:
  new-crawl.json   f.example: one page per case (the path names the case)
tests/test_rules_google_limits.py reads the JSON; it builds the "saved crawl made before schema 9" variant itself by removing
the schema 9 fields. Run: python3 -I tests/fixtures/rules/limits/make-fixtures.py
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
H = "f.example"


def U(path, host=H):
    return f"https://{host}{path}"


def L(path, anchor="link", rel="", host=H):
    return {"href": U(path, host), "anchor": anchor, "rel": rel, "pos": "body"}


def page(path, links=(), **kw):
    u = U(path)
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [], "redirect_hops_n": 0,
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "canonical": u, "title": f"Page {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 400,
         "internal_links": list(links), "external_links": [], "body_bytes": 30000, "body_bytes_raw": 30000,
         "header_bytes": 320, "past_cut": None,
         "onclick_nav": [], "onclick_nav_n": 0, "click_attr_urls": [], "click_attr_urls_n": 0,
         "href_odd": [], "href_odd_n": {}, "contact_links": [], "contact_links_n": 0,
         "fragment_links": {"n": 0, "missing": []}, "local_file_refs": []}
    p.update(kw)
    return p


def redirect(path, final, hops, status=200, **kw):
    """A row requested at path that redirected (hops = the addresses passed, the first one = path)."""
    return dict({"url": U(path) if path.startswith("/") else path, "final_url": final, "status": status,
                 "redirected": True, "redirect_hops": [{"url": h, "status": 301} for h in hops],
                 "redirect_hops_n": len(hops), "content_type": "text/html", "internal_links": [],
                 "external_links": []}, **kw)


def failed(path, loop_hops, err):
    return {"url": U(path), "final_url": U(path), "status": None, "redirected": False, "redirect_hops": None,
            "loop_hops": [{"url": h, "status": 301} for h in loop_hops], "redirect_hops_n": len(loop_hops),
            "fetch_error": err, "content_type": "", "non_html": True, "internal_links": [], "external_links": []}


def past(cut_at, total, links=0, only=0, jsonld=0, words=0, head_close=False, scripts=0):
    return {"cut_at": cut_at, "total": total, "headers_known": True, "links_n": links,
            "links": [U(f"/tail-{i}") for i in range(min(links, 20))], "links_only_here_n": only, "jsonld_n": jsonld,
            "head_close": head_close, "head_tags": {"canonical": 0, "robots": 0, "hreflang": 0}, "words": words,
            "scripts_n": scripts}


home_links = ([L("/about", "About"), L("/blog/", "Blog"), L("/financing", "Financing", rel="sponsored"),
               L("/ugc-only", "Forum", rel="ugc"), L("/textonly", "Text only"),
               L("/out/partner", "Partner", rel="sponsored noopener"), L("/deals", "Deals", rel="sponsored"),
               L("/contact", "Contact", host="www." + H)]
              + [L("/team", "Team")] * 10
              + [L(p, p) for p in ("/big", "/big-scripts", "/just-under", "/edge", "/cap", "/size-300k",
                                   "/big-close", "/oc-assets",
                                   "/oc-button", "/oc-span", "/oc-data", "/oc-value", "/oc-linked", "/about/",
                                   "/team/", "/contact", "/svc/")])
pages = [
    page("/", home_links),
    # ---- slash or www redirects (a real 301 recorded) ----
    redirect("/about", U("/about/"), [U("/about")]),                        # linked once: warning
    page("/about/"),
    redirect("/team", U("/team/"), [U("/team")]),                           # linked 10 times: template, problem
    page("/team/"),
    redirect(U("/contact", "www." + H), U("/contact"), [U("/contact", "www." + H)]),   # www removed: check 6's
    page("/contact"),
    redirect("/svc", U("/svc/"), [U("/svc")]),                              # only in the sitemap: problem
    redirect(U("/svc-www", "www." + H), U("/svc-www"), [U("/svc-www", "www." + H)]),   # sitemap, other www form
    page("/svc-www"),
    page("/svc/"),
    redirect("/blog", U("/blog/"), [U("/blog")]),                           # canonical of /blog/: problem
    page("/blog/", canonical=U("/blog")),
    # no hop recorded: the crawler's own spelling, never counted
    dict(page("/textonly"), final_url=U("/textonly/"), redirected=True, redirect_hops=[]),
    # ---- size ----
    page("/big", body_bytes=2_100_000, body_bytes_raw=2_100_000, header_bytes=300,
         past_cut=past(1_999_700, 2_100_300, links=3, only=2, jsonld=1, words=40)),
    page("/big-scripts", body_bytes=2_050_000, body_bytes_raw=2_050_000, header_bytes=300,
         past_cut=past(1_999_700, 2_050_300, scripts=1)),                    # only a script past the cut: warning
    page("/big-close", body_bytes=2_000_100, body_bytes_raw=2_000_100, header_bytes=300,
         past_cut=past(1_999_700, 2_000_400)),                               # only closing markup: nothing lost
    page("/just-under", body_bytes=1_999_600, body_bytes_raw=1_999_600, header_bytes=300),
    page("/edge", body_bytes=1_999_600, body_bytes_raw=1_999_600, header_bytes=800,
         past_cut=past(1_999_200, 2_000_400, words=12)),
    page("/cap", body_bytes=15_728_640, body_bytes_raw=15_794_176, header_bytes=300, body_cut="cap",
         past_cut=past(1_999_700, 15_794_476, links=500, only=480, words=90000)),
    page("/size-300k", body_bytes=300_000, body_bytes_raw=300_000),          # 300 KB is no limit
    # ---- loops and long chains ----
    failed("/loop1", [U("/loop1"), U("/loop2")] * 12 + [U("/loop1")], "too many redirects (25 hops)"),
    failed("/long0", [U(f"/long{i}") for i in range(25)], "too many redirects (25 hops)"),
    redirect("/curl-long0", U("/curl-long25"), [U(f"/curl-long{i}") for i in range(25)], status=301),
    redirect("/chain12", U("/end"), [U(f"/c{i}") for i in range(12)]),     # reached its end: not a loop
    page("/end"),
    # ---- click-only navigation ----
    page("/oc-button", onclick_nav=[{"tag": "button", "href": None, "target": "/btn-only", "text": "Go"}],
         onclick_nav_n=1),
    page("/oc-span", onclick_nav=[{"tag": "span", "href": None, "target": "/span-only", "text": "Go"}],
         onclick_nav_n=1),
    page("/oc-data", click_attr_urls=[{"tag": "div", "attr": "data-href", "target": "/data-only", "text": "Go"}],
         click_attr_urls_n=1),
    page("/oc-value", click_attr_urls=[{"tag": "button", "attr": "value", "target": "/value-only", "text": "Go"}],
         click_attr_urls_n=1),
    # addresses that are not pages: a PDF in an onclick, an image and a CMS API in data-url (never items)
    page("/oc-assets", onclick_nav=[{"tag": "button", "href": None, "target": "/files/menu.pdf", "text": "Menu"}],
         onclick_nav_n=1, click_attr_urls=[{"tag": "div", "attr": "data-url", "target": "/wp-content/uploads/a.jpg",
                                            "text": ""},
                                           {"tag": "form", "attr": "data-url", "target": "/wp-json/cf7/v1/feedback",
                                            "text": ""},
                                           {"tag": "div", "attr": "data-url", "target": "/api/items", "text": ""}],
         click_attr_urls_n=3),
    page("/oc-linked", onclick_nav=[{"tag": "button", "href": None, "target": "/about/", "text": "About"}],
         onclick_nav_n=1),                                                    # also linked normally: not listed
    # ---- sponsored ----
    page("/financing"),
    # rel=sponsored on links that leave the site: the right mark, never counted
    redirect("/out/partner", "https://partner.example/offer", [U("/out/partner")]),
    redirect("/deals", "https://shop.example/deal", [U("/deals")]),
    page("/ugc-only"),
]
crawl = {"site": H, "seed": U("/"), "pages_crawled": len(pages), "extract_schema": 9,
         "extract_oids": ["20261217T120000Z-fixture"], "max_pages": 1000, "stage_counters": {"stage4.rows": len(pages)},
         "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6, "max_redirects": 25},
         "robots_txt": {"url": U("/robots.txt"), "status": 200, "text": "User-agent: *\nAllow: /\n",
                        "truncated": False, "bytes": 23},
         "robots_attempts": [{"status": 200, "at": "2026-12-17T12:00:00Z"}],
         "sitemaps": {"files": [{"url": U("/sitemap.xml"), "status": 200, "kind": "urlset", "n_entries": 3,
                                 "bytes": 300, "xml_error": None}],
                      "entries": {U("/sitemap.xml"): [[U("/"), None], [U("/svc"), None], [U("/svc-www", "www." + H), None]]},
                      "entries_truncated": False,
                      "walk": {"roots": [U("/sitemap.xml")], "truncated": False, "any_ok": True, "n_urls": 3,
                               "transient": {}, "robots_status": 200}, "errors": []},
         "external_checked": True, "external_links": [], "image_checks": None,
         "_doc": "Fixture (tests/test_rules_google_limits.py; written by make-fixtures.py).", "pages": pages}
with open(os.path.join(HERE, "new-crawl.json"), "w") as f:
    json.dump(crawl, f, indent=1)
print("wrote new-crawl.json", len(pages), "pages")
