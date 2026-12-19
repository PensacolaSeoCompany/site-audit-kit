#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records) next to this file:
  good-crawl.json   markupgood.example: every Structured Data / HTML Validation / Content rule passes
  bad-crawl.json    markupbad.example: every one fails or warns, one page per case (the page path names the case)
Run: python3 -I tests/fixtures/rules/markup/make-fixtures.py   (tests/test_rules_markup_content.py reads the JSON files only)
"""
import copy, hashlib, json, os

HERE = os.path.dirname(os.path.abspath(__file__))


def sh(u):
    return hashlib.md5(u.encode()).hexdigest()[:16]


def page(host, path, brand, **kw):
    u = f"https://{host}{path}"
    t = f"Page about {path.strip('/') or 'home'} | {brand}"
    biz = {"@type": "Plumber", "@id": f"https://{host}/#business", "name": brand,
           "address": {"@type": "PostalAddress", "streetAddress": "1 Main St", "addressLocality": "Austin",
                       "addressRegion": "TX", "postalCode": "78701", "addressCountry": "US"},
           "telephone": "+1 512 555 0100", "geo": {"@type": "GeoCoordinates", "latitude": 30.27, "longitude": -97.74},
           "logo": f"https://{host}/logo.png"}
    crumbs = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": f"https://{host}/"},
        {"@type": "ListItem", "position": 2, "name": path.strip('/') or 'home'}]}
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "meta_robots_tag": "", "xrobots_headers": [], "robots_meta_raw": [], "canonical": u, "canonical_all": [u],
         "canonical_tags": [{"href": u, "in_head": True, "extra": []}], "title": t, "title_outside_svg": t,
         "meta_description": f"What you get on {path} from {brand}.", "viewport": "width=device-width, initial-scale=1",
         "lang": "en", "charset": "utf-8",
         "headings": {"h1": [f"Heading for {path}"], "h2": [f"Section one of {path}", f"Section two of {path}"]},
         "heading_counts": {"h1": 1, "h2": 2}, "word_count": 600,
         "html_tag_inventory": {"html": 1, "head": 1, "body": 1, "title": 1, "p": 12},
         "jsonld_types": ["Plumber", "BreadcrumbList", "WebSite"], "internal_links": [], "external_links": [],
         "rel_next": [], "rel_prev": [], "hreflang": [], "jsonld_date_modified": [],
         "resources": {"css": [], "js": [], "img": []}, "content_length": None, "link_header_canonical": [],
         "refresh_header": None, "http_equiv": [], "js_redirects": [], "http_resources": {"css": [], "js": [], "img": []},
         "icon_links": [{"rel": "icon", "href": "/favicon.ico"}], "amphtml": [], "forms": [], "body_bytes": 20000,
         "response_ms": 300, "fetch_error": None,
         # header block size; past_cut is recorded only over Google's 2,000,000 bytes
         "header_bytes": 400, "past_cut": None,
         # (extract schema 4)
         "jsonld_blocks": [{"ok": True, "error": None, "lenient": False, "bytes": 900, "in_head": True}],
         "jsonld_data": [{"@context": "https://schema.org", "@graph": [
             biz, {"@type": "WebSite", "@id": f"https://{host}/#site", "name": brand, "url": f"https://{host}/",
                   "publisher": {"@id": f"https://{host}/#business"}}] + ([] if path == "/" else [crumbs])}],
         "microdata_types": [], "rdfa_types": [], "markup_breadcrumb_items": None, "doctype": "html",
         "charset_meta": [{"charset": "utf-8", "offset": 20, "how": "charset"}],
         "head_scan": {"heads": 1, "bodies": 1, "htmls": 1, "explicit_head": True, "body_before_html": False,
                       "before_head": [], "invalid_in_head": [], "moved": [], "noscript_bad": []},
         "title_tags": [{"in_head": True, "text": t}],
         "meta_descriptions": [{"content": f"What you get on {path} from {brand}.", "in_head": True}],
         "base_tags": [], "body_head_tags": [], "heading_seq": [1, 2, 3, 2], "visible_words": 600, "visible_chars": 3600,
         "text_hash": sh("text" + u), "text_simhash": sh("sim" + u),
         "readability": {"flesch": 65.0, "words": 600, "sentences": 40}, "top_words": [["pipes", 10]],
         "text_markers": {"mojibake": [], "template": [], "todo": [], "markdown": [], "lorem": 0},
         "client_template": False, "copyright_years": [2026], "time_first": None,
         "hidden_text": {"count": 0, "samples": []}, "id_dupes": []}
    for k, v in kw.items():
        p[k] = v
    if "title" in kw and "title_outside_svg" not in kw:
        p["title_outside_svg"] = kw["title"]
        p["title_tags"] = [{"in_head": True, "text": kw["title"]}]
    if "meta_description" in kw and "meta_descriptions" not in kw:
        p["meta_descriptions"] = [{"content": kw["meta_description"], "in_head": True}]
    return p


def graph(p, *nodes, keep=True):
    g = p["jsonld_data"][0]["@graph"] if keep else []
    p["jsonld_data"] = [{"@context": "https://schema.org", "@graph": g + list(nodes)}]
    p["jsonld_types"] = sorted({t for n in p["jsonld_data"][0]["@graph"]
                                for t in (n["@type"] if isinstance(n["@type"], list) else [n["@type"]])})
    return p


def crawl(host, pages, doc):
    return {"site": host, "seed": f"https://{host}/", "pages_crawled": len(pages), "extract_schema": 4,
            "extract_oids": ["20261206T120000Z-b2fixture"], "max_pages": 1000,
            "stage_counters": {"stage4.rows": len(pages)},
            "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6},
            "_doc": doc, "pages": pages}


# ------------------------------------------------------------------------------------------- good
G, GB = "markupgood.example", "Good Plumbing"
good = [page(G, "/", GB, heading_seq=[1, 2, 2])]
for x in ("a", "b", "c"):
    good.append(page(G, f"/{x}/", GB))
art = page(G, "/blog/2026/fix-a-leak/", GB, time_first="2026-01-05")
graph(art, {"@type": "BlogPosting", "headline": "Fix a leak", "author": {"@type": "Person", "name": "Ann"},
            "datePublished": "2026-01-05", "dateModified": "2026-02-01T09:30:00+00:00",
            "image": f"https://{G}/leak.jpg", "publisher": {"@id": f"https://{G}/#business"}})
art["internal_links"] = [{"href": f"https://{G}/a/", "anchor": "a", "rel": "", "pos": "body"}] * 5
good.append(art)
good.append(graph(page(G, "/product/", GB), {"@type": "Product", "name": "Valve", "offers": {
    "@type": "Offer", "price": "19.00", "priceCurrency": "USD", "availability": "https://schema.org/InStock"}}))
good.append(graph(page(G, "/video/", GB), {"@type": "VideoObject", "name": "How to", "thumbnailUrl": f"https://{G}/t.jpg",
                                           "uploadDate": "2026-01-01", "duration": "PT1M30S"}))
good.append(graph(page(G, "/event/", GB), {"@type": "Event", "name": "Open day", "startDate": "2026-05-01",
                                           "location": {"@type": "Place", "name": "Shop"}}))
good.append(graph(page(G, "/faq/", GB), {"@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": "Do you?", "acceptedAnswer": {"@type": "Answer", "text": "Yes."}}]}))
good.append(graph(page(G, "/about/", GB), {"@type": "Organization", "@id": "https://parent.example/#org",
                                           "name": "Parent Co", "logo": "https://parent.example/l.png",
                                           "url": "https://parent.example/", "sameAs": ["https://x.com/parent"]}))
h = good[0]["jsonld_data"][0]["@graph"][1]
h["potentialAction"] = {"@type": "SearchAction", "target": f"https://{G}/?s={{search_term_string}}",
                        "query-input": "required name=search_term_string"}
good.append(page(G, "/micro/", GB, jsonld_blocks=[], jsonld_data=[], jsonld_types=[],
                 microdata_types=["BreadcrumbList", "LocalBusiness"], markup_breadcrumb_items=2))
# a JavaScript-framework page: its {{ }} are filled in the browser, not judged
good.append(page(G, "/vue-app/", GB, client_template=True,
                 text_markers={"mojibake": [], "template": ["Hello {{ user.name }}"], "todo": [], "markdown": [], "lorem": 0}))
with open(os.path.join(HERE, "good-crawl.json"), "w") as f:
    json.dump(crawl(G, good, "Fixture: every Structured Data / HTML Validation / Content rule passes "
                             "(tests/test_rules_markup_content.py; written by make-fixtures.py)."), f, indent=1)

# -------------------------------------------------------------------------------------------- bad
B, BB = "markupbad.example", "Bad Plumbing"
bad = []
home = page(B, "/", BB, copyright_years=[2019])
hg = home["jsonld_data"][0]["@graph"]
hg[0]["address"] = "1 Main St, Austin TX"                        # sd-local-business: plain-text address
hg[1]["potentialAction"] = {"@type": "SearchAction", "target": f"https://{B}/?s=", "query-input": "required"}
bad.append(home)
for x in ("a", "b", "c"):
    bad.append(page(B, f"/{x}/", BB))
# Structured Data
bad.append(page(B, "/no-schema/", BB, jsonld_blocks=[], jsonld_data=[], jsonld_types=[]))
bad.append(page(B, "/broken-json/", BB, jsonld_blocks=[
    {"ok": False, "error": "JSONDecodeError: Expecting ',' delimiter: line 3 column 5 (char 40)", "lenient": False,
     "bytes": 300, "in_head": True}], jsonld_data=[], jsonld_types=[]))
bad.append(page(B, "/empty-json/", BB, jsonld_blocks=[{"ok": True, "error": None, "lenient": False, "bytes": 900, "in_head": True},
                                                     {"ok": False, "error": "empty", "lenient": False, "bytes": 0, "in_head": True}]))
bad.append(page(B, "/untyped/", BB, jsonld_data=[{"@context": "https://schema.org", "name": "No type", "url": f"https://{B}/"}],
                jsonld_types=[]))
bad.append(graph(page(B, "/event-bad/", BB), {"@type": "Event", "name": "Open day", "location": "Shop"}))
bad.append(graph(page(B, "/article-bad/", BB), {"@type": "Article", "headline": "H", "author": {"@type": "Person", "name": "A"},
                                              "datePublished": "05/01/2026", "image": "x.jpg"}))
bad.append(graph(page(B, "/article-warn/", BB), {"@type": "NewsArticle", "headline": "H", "author": "Ann Smith",
                                               "datePublished": "2026-01-01", "image": "x.jpg"}))
cb = page(B, "/crumb-bad/", BB)
cb["jsonld_data"][0]["@graph"][2]["itemListElement"] = [{"@type": "ListItem", "name": "Home", "item": f"https://{B}/"},
                                                         {"@type": "ListItem", "position": 2, "name": "Here"}]
bad.append(cb)
bad.append(graph(page(B, "/faq-bad/", BB), {"@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": "Q1", "acceptedAnswer": {"@type": "Answer", "text": "A1"}},
    {"@type": "Question", "name": "Q2"}]}))
bad.append(graph(page(B, "/org-bad/", BB), {"@type": "Organization", "@id": "#org", "name": "Other Org",
                                          "url": "https://other.example/"}))
bad.append(graph(page(B, "/product-bad/", BB), {"@type": "Product", "name": "Valve", "offers": {"@type": "Offer", "priceCurrency": "USD"}}))
bad.append(graph(page(B, "/video-bad/", BB), {"@type": "VideoObject", "name": "How to", "uploadDate": "2026-01-01"}))
ph = page(B, "/phone2/", BB)
ph["jsonld_data"][0]["@graph"][0]["telephone"] = "(512) 555-0199"
bad.append(ph)
bad.append(graph(page(B, "/dangling/", BB), {"@type": "Article", "headline": "D", "author": {"@type": "Person", "name": "A"},
                                           "datePublished": "2026-01-01", "image": "x.jpg",
                                           "publisher": {"@id": f"https://{B}/#nobody"}}))
dr = page(B, "/drift/", BB)
dr["jsonld_data"][0]["@graph"][1]["@type"] = "WebPage"
bad.append(dr)
bad.append(graph(page(B, "/split/", BB), {"@type": "Plumber", "@id": f"https://{B}/other#biz", "name": "bad  plumbing",
                                        "address": {"@type": "PostalAddress", "addressLocality": "Austin"},
                                        "telephone": "+1 512 555 0100", "geo": {"latitude": 1, "longitude": 2}}))
# HTML Validation
bad.append(page(B, "/no-doctype/", BB, doctype=""))
bad.append(page(B, "/late-charset/", BB, content_type="text/html", charset_meta=[{"charset": "utf-8", "offset": 2048, "how": "charset"}]))
HS = {"heads": 1, "bodies": 1, "htmls": 1, "explicit_head": True, "body_before_html": False, "before_head": [],
      "invalid_in_head": [], "moved": [], "noscript_bad": []}
bad.append(page(B, "/img-head/", BB, head_scan=dict(HS, invalid_in_head=["img"], moved=["robots", "description", "canonical"]),
                body_head_tags=[{"tag": "meta", "what": "description"}, {"tag": "meta", "what": "robots"}]))
bad.append(page(B, "/img-head-canon/", BB, head_scan=dict(HS, invalid_in_head=["iframe"], moved=["canonical"])))
bad.append(page(B, "/noscript-head/", BB, head_scan=dict(HS, noscript_bad=["img"])))
bad.append(page(B, "/two-heads/", BB, head_scan=dict(HS, heads=2)))
# over Google's 2,000,000-byte cut (body + headers) with only scripts past it: a warning
bad.append(page(B, "/big/", BB, body_bytes=2_100_000, header_bytes=400, past_cut={
    "cut_at": 1_999_600, "total": 2_100_400, "headers_known": True, "links_n": 0, "links": [], "links_only_here_n": 0,
    "jsonld_n": 0, "head_close": False, "head_tags": {"canonical": 0, "robots": 0, "hreflang": 0}, "words": 0,
    "scripts_n": 2}))
bad.append(page(B, "/lorem/", BB, text_markers={"mojibake": [], "template": [], "todo": [], "markdown": [], "lorem": 2}))
bad.append(page(B, "/two-titles/", BB, title_tags=[{"in_head": True, "text": "One | Bad Plumbing"},
                                                   {"in_head": True, "text": "Two | Bad Plumbing"}]))
bad.append(page(B, "/two-descs/", BB, meta_descriptions=[{"content": "First.", "in_head": True},
                                                         {"content": "Second.", "in_head": True}]))
bad.append(page(B, "/title-body/", BB, title_tags=[{"in_head": False, "text": "Body title | Bad Plumbing"}]))
bad.append(page(B, "/base-other/", BB, base_tags=[{"href": "https://elsewhere.example/", "in_head": True}]))
bad.append(page(B, "/php-warning/", BB, head_scan=dict(HS, before_head=["#text"])))
# Content
bad.append(page(B, "/dup-desc-a/", BB, meta_description="Shared description text."))
bad.append(page(B, "/dup-desc-b/", BB, meta_description="Shared  description TEXT."))
bad.append(page(B, "/dup-h1-a/", BB, headings={"h1": ["Our Services"], "h2": ["Section one here"]}))
bad.append(page(B, "/dup-h1-b/", BB, headings={"h1": ["our services"], "h2": ["Section two here"]}))
bad.append(page(B, "/copy-a/", BB, text_hash="c0ffee", headings={"h1": ["Copy page"], "h2": []}))
bad.append(page(B, "/copy-b/", BB, text_hash="c0ffee", headings={"h1": ["Copy page"], "h2": []}))
bad.append(page(B, "/same-title-desc/", BB, title="Drain cleaning | Bad Plumbing", meta_description="Drain cleaning | Bad Plumbing"))
bad.append(page(B, "/mojibake/", BB, text_markers={"mojibake": ["Donâ€™t wait"], "template": [], "todo": [], "markdown": [], "lorem": 0}))
bad.append(page(B, "/markdown/", BB, text_markers={"mojibake": [], "template": [], "todo": [], "markdown": ["**Call now**"], "lorem": 0}))
bad.append(page(B, "/template/", BB, text_markers={"mojibake": [], "template": ["Hello {{ first_name }}"], "todo": [], "markdown": [], "lorem": 0}))
bad.append(page(B, "/todo/", BB, text_markers={"mojibake": [], "template": [], "todo": ["TODO: add prices"], "markdown": [], "lorem": 0}))
bad.append(page(B, "/meta-body/", BB, body_head_tags=[{"tag": "meta", "what": "robots"}, {"tag": "meta", "what": "og:title"}]))
bad.append(page(B, "/og-body/", BB, body_head_tags=[{"tag": "meta", "what": "og:title"}]))
bad.append(graph(page(B, "/blog/2019/old-post/", BB, time_first="2021-03-01"),
                 {"@type": "BlogPosting", "headline": "Old", "author": {"@type": "Person", "name": "A"},
                  "datePublished": "2019-02-01", "image": "x.jpg"}))
# operator notes
bad.append(page(B, "/short/", BB, word_count=80, visible_words=80, text_simhash=sh("sim-short")))
bad.append(page(B, "/hard-read/", BB, readability={"flesch": 30.0, "words": 600, "sentences": 10}))
bad.append(page(B, "/stuffed/", BB, top_words=[["plumber", 60]]))
lk = graph(page(B, "/blog/2026/links/", BB), {"@type": "BlogPosting", "headline": "Links", "author": {"@type": "Person", "name": "A"},
                                            "datePublished": "2026-01-01", "image": "x.jpg"})
lk["internal_links"] = [{"href": f"https://{B}/a/", "anchor": "a", "rel": "", "pos": "body"}] * 80
bad.append(lk)
bad.append(page(B, "/dup-ids/", BB, id_dupes=[["menu", 2]]))
bad.append(page(B, "/skip/", BB, heading_seq=[1, 2, 4]))
bad.append(page(B, "/short-heading/", BB, headings={"h1": ["Heading for /short-heading/"], "h2": ["FAQ"]}))
bad.append(page(B, "/repeat-heading/", BB, headings={"h1": ["Heading for /repeat-heading/"], "h2": ["Call us today", "call us  TODAY"]}))
bad.append(page(B, "/title-h1/", BB, title="Same words here", headings={"h1": ["Same words here"], "h2": ["Section one of it"]}))
bad.append(page(B, "/near-a/", BB, text_simhash="00000000000000ff"))
bad.append(page(B, "/near-b/", BB, text_simhash="00000000000000fe"))
bad.append(page(B, "/hidden/", BB, hidden_text={"count": 1, "samples": [{"chars": 300, "how": "display:none", "tag": "div"}]}))
with open(os.path.join(HERE, "bad-crawl.json"), "w") as f:
    json.dump(crawl(B, bad, "Fixture: every Structured Data / HTML Validation / Content rule fails or "
                            "warns, one page per case (tests/test_rules_markup_content.py; written by make-fixtures.py)."), f, indent=1)
print(f"good: {len(good)} pages, bad: {len(bad)} pages")
