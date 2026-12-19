#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records, extract schema 9) next to this file.
tests/test_rules_limits.py reads them; small variants (robots.txt answers, a capped crawl, a saved crawl without the new
fields) are made in the test by changing a few fields. No network.
Run: python3 -I tests/fixtures/rules/limit-edges/make-fixtures.py

  site.json            c.example: three healthy pages, robots.txt answered 200 once (the base of the robots cases)
  onclick-fail.json    the home page has <button onclick="location.href='/services/roofing'"> and no <a href> to it
  onclick-pass.json    the same button plus <a href="/services/roofing"> in the menu
  onclick-edge.json    <span onclick="location.href='/about'"> is the only path to /about (a warning)
  size-fail.json       a 2,100,000-byte page whose footer links and JSON-LD start after the cut
  size-pass.json       a 40,000-byte page
  size-edge.json       a 2,050,000-byte page with only an inline script past the cut (warning), and a 1,999,600-byte
                       body with 800 bytes of headers (over the limit, words past the cut)
  size-band.json       one page of 1,600,000 bytes, nothing over the limit (a warning)
  slash-fail.json      the menu on every page (10 pages) links /about, which answers 301 to /about/
  slash-pass.json      the menu links /about/, which answers 200
  slash-edge.json      a link to https://c.example (no path) recorded with no redirect hop: not counted
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
H = "c.example"


def U(path):
    return f"https://{H}{path}"


def L(path, anchor="link", rel=""):
    return {"href": path if path.startswith("http") else U(path), "anchor": anchor, "rel": rel, "pos": "body"}


def page(path, links=(), **kw):
    u = U(path)
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [], "redirect_hops_n": 0,
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "canonical": u, "title": f"Page {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 400,
         "internal_links": list(links), "external_links": [], "body_bytes": 30000, "body_bytes_raw": 30000,
         "header_bytes": 320, "past_cut": None,
         "onclick_nav": [], "onclick_nav_n": 0, "click_attr_urls": [], "click_attr_urls_n": 0,
         "href_odd": [], "href_odd_n": {}, "contact_links": [], "contact_links_n": 0,
         "fragment_links": {"n": 0, "missing": []}, "local_file_refs": [],
         "resp_headers": {"server": "nginx"}}
    p.update(kw)
    return p


def redirect(path, final, status=200):
    return {"url": U(path), "final_url": final, "status": status, "redirected": True,
            "redirect_hops": [{"url": U(path), "status": 301}], "redirect_hops_n": 1,
            "content_type": "text/html", "internal_links": [], "external_links": []}


def past(cut_at, total, links=0, only=0, jsonld=0, words=0, scripts=0):
    return {"cut_at": cut_at, "total": total, "headers_known": True, "links_n": links,
            "links": [U(f"/tail-{i}") for i in range(min(links, 20))], "links_only_here_n": only, "jsonld_n": jsonld,
            "head_close": False, "head_tags": {"canonical": 0, "robots": 0, "hreflang": 0}, "words": words,
            "scripts_n": scripts}


def crawl(pages, doc):
    return {"site": H, "seed": U("/"), "pages_crawled": len(pages), "extract_schema": 9,
            "extract_oids": ["20261217T150000Z-fixture"], "max_pages": 1000, "stage_counters": {"stage4.rows": len(pages)},
            "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6,
                          "max_redirects": 25},
            "robots_txt": {"url": U("/robots.txt"), "status": 200, "text": "User-agent: *\nAllow: /\n",
                           "truncated": False, "bytes": 23},
            "robots_attempts": [{"status": 200, "at": "2026-12-17T15:00:00Z"}],
            "sitemaps": {"files": [{"url": U("/sitemap.xml"), "status": 200, "kind": "urlset", "n_entries": 1,
                                    "bytes": 200, "xml_error": None}],
                         "entries": {U("/sitemap.xml"): [[U("/"), None]]}, "entries_truncated": False,
                         "walk": {"roots": [U("/sitemap.xml")], "truncated": False, "any_ok": True, "n_urls": 1,
                                  "transient": {}, "robots_status": 200}, "errors": []},
            "external_checked": True, "external_links": [], "image_checks": None,
            "_doc": f"Fixture: {doc} (tests/test_rules_limits.py; written by make-fixtures.py).",
            "pages": pages}


def write(name, pages, doc):
    with open(os.path.join(HERE, name), "w") as f:
        json.dump(crawl(pages, doc), f, indent=1)
    print("wrote", name, len(pages), "rows")


menu = [L("/", "Home"), L("/a/", "A"), L("/b/", "B")]
write("site.json", [page("/", menu), page("/a/", menu), page("/b/", menu)], "a tiny healthy site")

btn = {"tag": "button", "href": None, "target": "/services/roofing", "text": "Roofing"}
write("onclick-fail.json", [page("/", menu, onclick_nav=[btn], onclick_nav_n=1), page("/a/", menu), page("/b/", menu)],
      "a button onclick is the only path to /services/roofing")
write("onclick-pass.json", [page("/", menu + [L("/services/roofing", "Roofing")], onclick_nav=[btn], onclick_nav_n=1),
                            page("/a/", menu), page("/b/", menu), page("/services/roofing", menu)],
      "the same button plus a plain link")
span = {"tag": "span", "href": None, "target": "/about", "text": "About"}
write("onclick-edge.json", [page("/", menu, onclick_nav=[span], onclick_nav_n=1), page("/a/", menu), page("/b/", menu)],
      "a span onclick is the only path to /about")

write("size-fail.json", [page("/", menu + [L("/big", "Big")]), page("/a/", menu), page("/b/", menu),
                         page("/big", menu, body_bytes=2_100_000, body_bytes_raw=2_100_000, header_bytes=300,
                              past_cut=past(1_999_700, 2_100_300, links=3, only=3, jsonld=1))],
      "footer links and JSON-LD past byte 2,000,000")
write("size-pass.json", [page("/", menu, body_bytes=40_000, body_bytes_raw=40_000), page("/a/", menu),
                         page("/b/", menu)], "a 40,000-byte page")
write("size-edge.json", [page("/", menu + [L("/script-tail", "S"), L("/hdr-edge", "E")]), page("/a/", menu),
                         page("/b/", menu),
                         page("/script-tail", menu, body_bytes=2_050_000, body_bytes_raw=2_050_000, header_bytes=300,
                              past_cut=past(1_999_700, 2_050_300, scripts=1)),
                         page("/hdr-edge", menu, body_bytes=1_999_600, body_bytes_raw=1_999_600, header_bytes=800,
                              past_cut=past(1_999_200, 2_000_400, words=12))],
      "only a script past the cut; and 1,999,600 body bytes + 800 header bytes")
write("size-band.json", [page("/", menu + [L("/near", "Near")]), page("/a/", menu), page("/b/", menu),
                         page("/near", menu, body_bytes=1_600_000, body_bytes_raw=1_600_000, header_bytes=300)],
      "one page between 1,500,000 and 2,000,000 bytes")

paths = ["/", "/a/", "/b/"] + [f"/p{i}/" for i in range(7)]
write("slash-fail.json", [page(p, [L(x) for x in paths] + [L("/about", "About")]) for p in paths]
      + [redirect("/about", U("/about/")), page("/about/")], "the menu links /about on 10 pages; /about answers 301")
write("slash-pass.json", [page(p, [L(x) for x in paths] + [L("/about/", "About")]) for p in paths]
      + [page("/about/")], "the menu links /about/, which answers 200")
bare = dict(page("/", menu + [L("https://" + H, "Home")]))
write("slash-edge.json", [bare, page("/a/", menu), page("/b/", menu),
                          {"url": "https://" + H, "final_url": U("/"), "status": 200, "redirected": True,
                           "redirect_hops": [], "redirect_hops_n": 0, "content_type": "text/html",
                           "internal_links": [], "external_links": []}],
      "a bare-host link, no redirect hop recorded")
